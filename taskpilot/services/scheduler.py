"""任务调度器（0.1.5 发送安全版 + TP-ENG-001-R1 扩展）。

状态流转（详见 docs/数据库迁移与状态机说明.md）：
    pending ──原子认领+发送授权──▶ sending ──成功──▶ simulated（终态）
    retry_wait ──到期认领+授权──▶ sending ──可重试失败且未达上限──▶ retry_wait
    sending ──不可重试错误/达重试上限──▶ failed（终态，记 last_error）
    sending ──认领超时（崩溃遗留，结果不确定）──▶ needs_review（等人工核验）
    needs_review ──人工确认已发送──▶ simulated（终态，不重发）
    needs_review ──人工确认未发送──▶ pending（重新入队）
    sending ──wxid/账号校验拦截──▶ intercepted（终态，TP-ENG-001-R1 新增）
    pending/retry_wait ──用户取消──▶ cancelled（终态，TP-ENG-001-R1 新增）

一致性保证（0.1.5）：
- 认领为单条条件 UPDATE（SQLite 写锁串行化），多实例/多线程只有一个认领成功；
- 发送前必须取得统一发送授权（SendAuthorizationService）：单事务内检查节点
  修改锁、节点快照+版本标识、wxid 精确匹配，创建唯一执行记录与租约；
  UNIQUE(task_id,attempt) 保证重复调度不产生重复授权（本地幂等基础）；
- 终态更新/发送日志/执行记录/租约释放同一事务（finalize_task 扩展），
  以认领凭据做条件校验，被恢复接管后旧执行流程无法覆盖新状态；
- 超时 sending 一律转 needs_review，绝不自动重发：真实发送可能已发出但
  未记录成功，宁可等待人工核验也不冒险重复发送（任务书最终原则）；
  复审 P0-2：接管前确认执行者心跳失联（存活长耗时发送不接管），
  接管轮换隔离令牌，被接管旧执行者无法覆盖新状态（fencing）；
- needs_review 不被 due/retry_ready/claim 任何路径领取，只能人工核验流转。

边界：本轮仍为模拟发送。本地幂等基础不等于端到端 exactly-once；
真实发送结果不确定时仍需人工核验（见 sender.IdempotentSenderAdapter）。

超时说明：本轮实现的是"认领超时检测与恢复"（claimed_at 超过阈值视为执行方
已崩溃/失联）；执行中主动中断未实现（模拟发送毫秒级完成，无此需求）。
"""
import logging
from datetime import datetime, timedelta
from ..repository import TaskRepository
from .account_service import AccountRepository, AccountService
from .license_service import LicenseService
from .node_service import NodeService
from .send_authorization import SendAuthorizationService, REASON_NODE_CHANGE
from .sender import GuardedSender, MockWeComSender, RoutingSender
from .settings_service import SettingsService
from .wxwork_auto import AutoWeComSender

logger = logging.getLogger(__name__)

# 时间约定（0.1.1 起统一）：scheduled_at 一律为本地时间、无时区后缀，
# 格式 "%Y-%m-%dT%H:%M:%S"，与 UI QDateTimeEdit 存储格式一致。
# created_at/updated_at 由 SQLite CURRENT_TIMESTAMP 生成（UTC、空格分隔），语义不同，见 README。
SCHEDULED_AT_FORMAT = "%Y-%m-%dT%H:%M:%S"

def local_now_str() -> str:
    """当前业务时间（Asia/Shanghai）的标准存储字符串（naive 形态）。

    R3 §3：调度口径固定业务时区，不依赖系统时区——同一任务在任何
    系统时区的电脑上到期判定一致（存储值语义＝上海墙上时间）。"""
    from ..time_utils import business_now_str
    return business_now_str()

class TaskScheduler:
    """扫描到期任务：原子认领 → 账号匹配 → 模拟发送 → 终态事务。
    由 UI 后台线程或测试驱动 run_due()；本身不是常驻服务。"""

    def __init__(self, repo: TaskRepository, sender=None, account_service=None, settings=None,
                 node_service=None, license_service=None, events=None):
        self.repo = repo
        self.accounts = account_service or AccountService(AccountRepository(repo.db))
        self.node = node_service or NodeService(repo.db, accounts=self.accounts)
        self.settings = settings or SettingsService(repo)
        # 0.1.4：默认发送器为 GuardedSender（发送入口最后一道节点校验，P0-06）。
        # 真实发送（用户批准新增）：内层换为 RoutingSender——「真实发送」开关关闭
        # （默认）时行为与旧版完全一致（纯模拟）；开启后按群映射解析实际企微群名，
        # 经 AutoWeComSender 模拟人工键鼠真实发送。守卫校验对两种模式一律先行。
        self._task_group = None
        self.sender = sender or GuardedSender(
            RoutingSender(MockWeComSender(), AutoWeComSender(), self.settings,
                          self._resolve_actual_group), self.node)
        # TP-SEC-001：软件授权服务（默认关闭门控；开启强制校验后未授权一律拦截）
        self.license = license_service or LicenseService(repo)
        # 0.1.5：统一发送授权（节点快照+版本+租约+幂等执行记录）
        self.auth = SendAuthorizationService(repo.db)
        self._running = False  # 防重入守卫：同一实例上一轮未结束时跳过本轮
        self._paused = False   # TP-ENG-001-R1：调度暂停/恢复控制
        self.last_run_at = None   # TP-ENG-001-R1：最近一次调度执行时间
        self.last_error = None    # TP-ENG-001-R1：最近一次调度错误
        # TP-CALLBACK-001：可选事件总线（缺省 None＝零行为变化）
        self.events = events

    def _emit(self, event_type: str, payload: dict):
        """TP-CALLBACK-001：发布事件（未注入即空操作；发布异常绝不影响调度主流程）。"""
        if self.events is None:
            return
        try:
            self.events.publish_simple(event_type, "scheduler", payload)
        except Exception as exc:  # noqa: BLE001 —— 事件失败不得破坏任务事务结果
            logger.error("事件发布失败（不影响调度）：%s", exc)

    def _resolve_actual_group(self, external_group_name):
        """外部群名 → 实际企微群名（复用 TaskGroupService 映射，不另建体系）。"""
        if self._task_group is None:
            from .task_group_service import TaskGroupService
            self._task_group = TaskGroupService(self.repo)
        return self._task_group.resolve_group(external_group_name)

    # ---- 崩溃恢复：认领超时的 sending 任务 ----
    def recover_stale(self, now_dt: datetime) -> int:
        """把认领超时（执行方崩溃/异常退出遗留）的 sending 任务接管为 needs_review。

        0.1.5（任务书 P0）：超时任务的实际发送结果无法确认——消息可能已成功
        发出但程序在记录成功前崩溃。一律转 needs_review 等待人工核验，
        绝不自动恢复为 retry_wait/failed 后重发。恢复同事务联动执行记录
        置 needs_review、活跃租约释放、隔离令牌轮换、恢复日志写入。返回接管数量。

        复审 P0-2：接管前必须确认执行者已失联——活跃租约心跳仍在超时阈值内
        （执行者存活，可能正在长耗时真实发送）时不接管、不释放租约；
        只有心跳陈旧（执行者崩溃/失联）才接管。被接管旧执行者凭旧隔离令牌
        无法续租或覆盖新状态（fencing）。"""
        timeout = self.settings.get_claim_timeout()
        cutoff = (now_dt - timedelta(seconds=timeout)).strftime(SCHEDULED_AT_FORMAT)
        # 崩溃遗留的节点修改锁一并清理（持有超时说明修改方已崩溃）
        self.auth.cleanup_stale_lock(now_dt, timeout)
        recovered = 0
        for task in self.repo.stale_sending(cutoff):
            token = task["claimed_at"]
            with self.repo.db.transaction() as c:
                alive = self.auth.lease_alive(c, task["id"], now_dt, timeout)
            if alive:
                logger.info("任务 %s 认领超时但执行者心跳存活（长耗时发送），不接管、不释放租约",
                            task["id"])
                continue
            reason = ("执行超时或异常中断（认领超时且执行者心跳失联），实际发送结果无法确认，"
                      "已转人工核验；确认未发送后方可重新入队")
            ok = self.repo.recover_stale_task(task["id"], token, "needs_review",
                                              last_error=reason, retry_increment=False,
                                              log_detail=reason, review_reason=reason)
            if ok:
                recovered += 1
                logger.warning("任务 %s 认领超时，转 needs_review 等待人工核验（不自动重发）", task["id"])
        return recovered

    # ---- TP-ENG-001-R1：调度控制接口 ----

    def pause(self) -> None:
        """暂停调度，不再扫描新任务。已在执行的任务继续完成。"""
        self._paused = True
        logger.info("调度器已暂停")

    def resume(self) -> None:
        """恢复调度。"""
        self._paused = False
        logger.info("调度器已恢复")

    def is_paused(self) -> bool:
        """查询暂停状态。"""
        return self._paused

    # ---- TP-SEC-001：授权失效执行门控（开关默认关闭，行为与历史版本一致） ----

    def _license_gate(self):
        """强制授权校验开启时的执行门控。返回 (allowed, reason)。

        - 开关关闭 → 放行（开发测试模式，占位/未激活不拦截，与既有行为零变化）；
        - 开关开启 → 实时读取授权状态（只读模式不落库），未授权一律拦截；
        - 授权服务自身异常 → fail closed 拦截（无法确认授权时绝不放行发送）。
        """
        if not self.settings.get_enforce_license():
            return True, ""
        try:
            st = self.license.status(persist=False)
        except Exception as exc:  # noqa: BLE001 —— 授权不可判定即拒绝执行
            logger.error("授权门控：授权状态校验异常，按 fail closed 拦截：%s", exc)
            return False, "授权状态校验异常，已拦截执行（请检查授权配置）"
        if st.get("licensed"):
            return True, ""
        reason = st.get("reason") or "unknown"
        return False, "软件授权未生效（%s），已拦截执行" % reason

    def run_due(self, now=None):
        if self._running:
            logger.warning("调度跳过：上一轮 run_due 尚未结束")
            return []
        if self._paused:
            logger.info("调度跳过：调度器已暂停")
            return []
        self._running = True
        try:
            now_str = now.strftime(SCHEDULED_AT_FORMAT) if isinstance(now, datetime) else (now or local_now_str())
            self.last_run_at = now_str
            now_dt = datetime.strptime(now_str, SCHEDULED_AT_FORMAT)

            # ⓪ 0.1.4 单机单节点入口门控：未配置/待确认节点时禁止一切执行
            #    （不认领、不发送；任务保持原状态，待节点配置完成后恢复调度）
            if not self.node.is_active():
                node = self.node.get_node()
                logger.warning("调度门控：节点状态=%s，未配置有效节点 wxid，本轮不执行任何任务", node["state"])
                self._emit("system.error", {"where": "run_due.node_gate",
                                            "reason": f"节点状态={node['state']}，本轮不执行任何任务"})
                return []

            # ⓪b TP-SEC-001 授权门控（仅当设置开启强制授权校验时生效）：
            #     授权失效/未激活/校验异常 → 本轮不执行任何任务（fail closed），
            #     任务保持原状态，重新激活后自动恢复调度。
            allowed, block_reason = self._license_gate()
            if not allowed:
                logger.warning("调度门控：%s，本轮不执行任何任务", block_reason)
                self.last_error = block_reason
                self._emit("system.error", {"where": "run_due.license_gate", "reason": block_reason})
                return []

            # ① 先恢复崩溃遗留的 sending 任务，再扫描可执行任务
            self.recover_stale(now_dt)

            # ② 候选 = 到期的 pending + 重试时间已到的 retry_wait
            candidates = self.repo.due_tasks(now_str) + self.repo.retry_ready_tasks(now_str)
            max_retries = self.settings.get_max_retries()
            backoff = self.settings.get_retry_backoff()
            outcomes = []
            sent_ids = set()  # TP-CALLBACK-001：已进入发送环节的任务（发送结果事件依据）
            for task in candidates:
                task_id = task["id"]
                # ③ 原子认领：多实例并发时只有一个成功，失败即跳过（防重复发送）
                token = self.repo.claim_task(task_id, now_str)
                if token is None:
                    logger.info("任务 %s 认领失败（已被其他实例处理或未到期），跳过", task_id)
                    continue
                row = self.repo.get(task_id)
                retry_count = row["retry_count"] or 0
                attempt = retry_count + 1

                # ④ 0.1.4 发送前再校验（P0-05）：节点已配置、任务 wxid 非空且精确一致；
                #    通过后再做账号档案匹配（未注册/停用 → 明确错误终态，绝不静默分配）
                ok, reason = self.node.validate_task_wxid(row["wxid"])
                if ok:
                    ok, reason, _account = self.accounts.match_for_task(row["wxid"])
                if not ok:
                    self.repo.finalize_task(task_id, token, "intercepted", success=False,
                                            detail=reason, attempt=attempt, last_error=reason)
                    self.last_error = f"任务 {task_id} 拦截：{reason}"
                    logger.error("任务 %s 账号匹配失败（已拦截）：%s", task_id, reason)
                    outcomes.append({"task_id": task_id, "success": False, "detail": reason,
                                     "simulated": True, "status": "intercepted"})
                    continue

                # ⑤ 0.1.5 统一发送授权：单事务内检查节点修改锁+节点快照/版本+
                #    wxid 精确匹配，创建唯一执行记录与租约（幂等防重）。
                #    授权与节点修改由 SQLite 写锁串行化，竞态窗口消除。
                ok, reason, grant = self.auth.authorize(task_id, token, row["wxid"])
                if not ok:
                    if reason.startswith(REASON_NODE_CHANGE):
                        # 复审 P0-3：节点修改是正常运维操作，已认领未授权任务
                        # 安全恢复 pending（不计失败不增重试），修改完成后正常调度；
                        # wxid 不匹配的任务由 change_node 事务B统一清扫为 failed。
                        self.repo.release_claim_to_pending(task_id, token, reason)
                        logger.info("任务 %s 授权被拒（%s），已安全回队等待节点修改完成", task_id, reason)
                        outcomes.append({"task_id": task_id, "success": False, "detail": reason,
                                         "simulated": True, "status": "pending"})
                        continue
                    self.repo.finalize_task(task_id, token, "failed", success=False,
                                            detail=reason, attempt=attempt, last_error=reason)
                    self.last_error = f"任务 {task_id} 授权被拒：{reason}"
                    logger.error("任务 %s 发送授权被拒绝：%s", task_id, reason)
                    outcomes.append({"task_id": task_id, "success": False, "detail": reason,
                                     "simulated": True, "status": "failed"})
                    continue

                # ⑥ 模拟发送（当前仅 MockWeComSender，未接入真实企业微信）。
                #    异常安全：任何异常都释放租约；发送器抛异常视为结果不确定
                #    → needs_review（可能已发出但未记录，宁可核验不冒险重发）。
                self.auth.mark_sending(grant["execution_id"])
                # 复审 P0-2：发送期间心跳续租证明执行者存活（长耗时真实发送
                # 不被超时恢复误接管）；发送结束/异常必须停止心跳。
                stop_hb = self.auth.start_heartbeat(grant["lease_id"], grant["fence_token"])
                try:
                    result = self.sender.send(row["wxid"], row["group_name"], row["message"])
                except Exception as exc:  # noqa: BLE001 —— 发送器异常必须兜底释放授权
                    stop_hb.set()
                    reason = f"发送器异常，实际发送结果不确定：{exc}；已转人工核验"
                    self.last_error = f"任务 {task_id} 发送异常：{exc}"
                    logger.exception("任务 %s 发送异常，转人工核验", task_id)
                    self.repo.finalize_task(task_id, token, "needs_review", success=False,
                                            detail=reason, attempt=grant["attempt"], last_error=reason,
                                            execution_id=grant["execution_id"],
                                            execution_status="needs_review",
                                            lease_id=grant["lease_id"], lease_reason="aborted_exception",
                                            review_reason=reason, fence_token=grant["fence_token"])
                    outcomes.append({"task_id": task_id, "success": False, "detail": reason,
                                     "simulated": True, "status": "needs_review"})
                    sent_ids.add(task_id)  # 发送器异常：结果不确定，仍属已尝试发送
                    continue
                stop_hb.set()
                detail = result.detail
                sent_ids.add(task_id)  # TP-CALLBACK-001：已进入发送环节（正常返回）

                # ⑦ 终态事务：任务状态+日志+执行记录+租约释放同事务提交，凭据条件防覆盖
                # last_error 记录发送器原始失败原因
                if result.success:
                    # 真实发送成功落 completed，模拟成功保持 simulated
                    status = "completed" if not result.simulated else "simulated"
                    next_at, last_error, incr = None, None, False
                elif not getattr(result, "retryable", True) or retry_count >= max_retries:
                    status, next_at, last_error, incr = "failed", None, result.detail, False
                else:
                    next_at = (now_dt + timedelta(seconds=backoff * (retry_count + 1))).strftime(SCHEDULED_AT_FORMAT)
                    status, last_error, incr = "retry_wait", result.detail, True
                finalized = self.repo.finalize_task(task_id, token, status, success=result.success,
                                                    detail=detail, simulated=result.simulated,
                                                    attempt=grant["attempt"], next_retry_at=next_at,
                                                    last_error=last_error, retry_increment=incr,
                                                    execution_id=grant["execution_id"],
                                                    execution_status=status,
                                                    lease_id=grant["lease_id"],
                                                    fence_token=grant["fence_token"])
                if status == "failed":
                    self.last_error = f"任务 {task_id} 发送失败：{result.detail}"
                if not finalized:
                    self.last_error = f"任务 {task_id} 终态写入失败（已被接管）"
                    # 已被恢复扫描/节点修改接管：兜底释放在途记录（令牌条件更新，
                    # 不覆盖新状态、不误释新执行者租约）
                    self.auth.release_abandoned(grant["execution_id"], grant["lease_id"],
                                                "终态写入失败（任务已被接管），释放授权",
                                                fence_token=grant["fence_token"])
                    logger.warning("任务 %s 终态写入失败（已被恢复扫描接管），丢弃本次结果", task_id)
                    continue
                logger.info("任务 %s 执行完成：status=%s attempt=%s simulated=%s execution=%s",
                            task_id, status, grant["attempt"], result.simulated, grant["execution_id"])
                outcomes.append({"task_id": task_id, "success": result.success, "detail": detail,
                                 "simulated": result.simulated, "status": status})
            # TP-CALLBACK-001：终态事务全部提交后统一发布（发布失败不影响返回）。
            # 每个已定终态的任务发 task.status_changed；实际进入过发送环节
            # （含结果不确定的异常路径）的任务额外发 task.send.result。
            for oc in outcomes:
                payload = {"task_id": oc["task_id"], "status": oc["status"],
                           "success": oc["success"], "simulated": oc["simulated"],
                           "detail": str(oc["detail"] or "")[:200]}
                try:
                    row = self.repo.get(oc["task_id"])
                    if row:
                        payload["attempt"] = (row.get("retry_count") or 0) + 1
                except Exception:  # noqa: BLE001 —— 诊断字段读取失败不影响事件发布
                    pass
                self._emit("task.status_changed", payload)
                if oc["task_id"] in sent_ids:
                    send_payload = dict(payload)
                    send_payload.pop("status", None)
                    send_payload["send_status"] = oc["status"]
                    self._emit("task.send.result", send_payload)
            return outcomes
        finally:
            self._running = False
