"""任务调度器（0.1.2 状态机版）。

状态流转（详见 docs/数据库迁移与状态机说明.md）：
    pending ──原子认领──▶ sending ──成功──▶ simulated（终态）
    retry_wait ──到期认领──▶ sending ──可重试失败且未达上限──▶ retry_wait
    sending ──不可重试错误/达重试上限──▶ failed（终态，记 last_error）
    sending ──认领超时（崩溃遗留）──▶ 恢复扫描接管 → retry_wait 或 failed

一致性保证：
- 认领为单条条件 UPDATE（SQLite 写锁串行化），多实例/多线程只有一个认领成功；
- 终态更新与发送日志写入同一事务（finalize_task），并以认领凭据做条件校验，
  任务被超时恢复接管后旧执行流程无法覆盖新状态；
- 语义为 at-least-once：发送成功后、置终态前崩溃仍可能重发（模拟发送无害，
  接入真实发送前必须实现幂等确认，见已知问题清单）。

超时说明：本轮实现的是"认领超时检测与恢复"（claimed_at 超过阈值视为执行方
已崩溃/失联）；执行中主动中断未实现（模拟发送毫秒级完成，无此需求）。
"""
import logging
from datetime import datetime, timedelta
from ..repository import TaskRepository
from .account_service import AccountRepository, AccountService
from .node_service import NodeService
from .sender import GuardedSender, MockWeComSender
from .settings_service import SettingsService

logger = logging.getLogger(__name__)

# 时间约定（0.1.1 起统一）：scheduled_at 一律为本地时间、无时区后缀，
# 格式 "%Y-%m-%dT%H:%M:%S"，与 UI QDateTimeEdit 存储格式一致。
# created_at/updated_at 由 SQLite CURRENT_TIMESTAMP 生成（UTC、空格分隔），语义不同，见 README。
SCHEDULED_AT_FORMAT = "%Y-%m-%dT%H:%M:%S"

def local_now_str() -> str:
    """当前本地时间的标准存储字符串（naive，无时区偏移）。"""
    return datetime.now().strftime(SCHEDULED_AT_FORMAT)

class TaskScheduler:
    """扫描到期任务：原子认领 → 账号匹配 → 模拟发送 → 终态事务。
    由 UI 后台线程或测试驱动 run_due()；本身不是常驻服务。"""

    def __init__(self, repo: TaskRepository, sender=None, account_service=None, settings=None,
                 node_service=None):
        self.repo = repo
        self.accounts = account_service or AccountService(AccountRepository(repo.db))
        self.node = node_service or NodeService(repo.db, accounts=self.accounts)
        # 0.1.4：默认发送器为 GuardedSender（发送入口最后一道节点校验，P0-06）
        self.sender = sender or GuardedSender(MockWeComSender(), self.node)
        self.settings = settings or SettingsService(repo)
        self._running = False  # 防重入守卫：同一实例上一轮未结束时跳过本轮

    # ---- 崩溃恢复：认领超时的 sending 任务 ----
    def recover_stale(self, now_dt: datetime) -> int:
        """把认领超时（执行方崩溃/异常退出遗留）的 sending 任务接管为
        retry_wait（未达重试上限）或 failed（已达上限）。返回接管数量。"""
        timeout = self.settings.get_claim_timeout()
        cutoff = (now_dt - timedelta(seconds=timeout)).strftime(SCHEDULED_AT_FORMAT)
        max_retries = self.settings.get_max_retries()
        backoff = self.settings.get_retry_backoff()
        recovered = 0
        for task in self.repo.stale_sending(cutoff):
            token = task["claimed_at"]
            reason = "执行超时或异常中断（认领超时，已由恢复扫描接管）"
            retry_count = task["retry_count"] or 0
            if retry_count < max_retries:
                next_at = (now_dt + timedelta(seconds=backoff * (retry_count + 1))).strftime(SCHEDULED_AT_FORMAT)
                # 0.1.3：恢复状态与恢复日志同事务原子写入（log_detail），全成全回滚
                ok = self.repo.recover_stale_task(task["id"], token, "retry_wait",
                                                  next_retry_at=next_at, last_error=reason,
                                                  retry_increment=True, log_detail=reason)
                new_status = "retry_wait"
            else:
                ok = self.repo.recover_stale_task(task["id"], token, "failed",
                                                  last_error=reason, retry_increment=False,
                                                  log_detail=reason)
                new_status = "failed"
            if ok:
                recovered += 1
                logger.warning("任务 %s 认领超时，恢复为 %s（retry_count=%s）", task["id"], new_status, retry_count)
        return recovered

    def run_due(self, now=None):
        if self._running:
            logger.warning("调度跳过：上一轮 run_due 尚未结束")
            return []
        self._running = True
        try:
            now_str = now.strftime(SCHEDULED_AT_FORMAT) if isinstance(now, datetime) else (now or local_now_str())
            now_dt = datetime.strptime(now_str, SCHEDULED_AT_FORMAT)

            # ⓪ 0.1.4 单机单节点入口门控：未配置/待确认节点时禁止一切执行
            #    （不认领、不发送；任务保持原状态，待节点配置完成后恢复调度）
            if not self.node.is_active():
                node = self.node.get_node()
                logger.warning("调度门控：节点状态=%s，未配置有效节点 wxid，本轮不执行任何任务", node["state"])
                return []

            # ① 先恢复崩溃遗留的 sending 任务，再扫描可执行任务
            self.recover_stale(now_dt)

            # ② 候选 = 到期的 pending + 重试时间已到的 retry_wait
            candidates = self.repo.due_tasks(now_str) + self.repo.retry_ready_tasks(now_str)
            max_retries = self.settings.get_max_retries()
            backoff = self.settings.get_retry_backoff()
            outcomes = []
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
                    self.repo.finalize_task(task_id, token, "failed", success=False,
                                            detail=reason, attempt=attempt, last_error=reason)
                    logger.error("任务 %s 账号匹配失败：%s", task_id, reason)
                    outcomes.append({"task_id": task_id, "success": False, "detail": reason,
                                     "simulated": True, "status": "failed"})
                    continue

                # ⑤ 模拟发送（当前仅 MockWeComSender，未接入真实企业微信）
                result = self.sender.send(row["wxid"], row["group_name"], row["message"])
                detail = result.detail

                # ⑥ 终态事务：状态 + 日志同事务提交，凭据条件防覆盖
                # last_error 记录发送器原始失败原因
                if result.success:
                    status, next_at, last_error, incr = "simulated", None, None, False
                elif not getattr(result, "retryable", True) or retry_count >= max_retries:
                    status, next_at, last_error, incr = "failed", None, result.detail, False
                else:
                    next_at = (now_dt + timedelta(seconds=backoff * (retry_count + 1))).strftime(SCHEDULED_AT_FORMAT)
                    status, last_error, incr = "retry_wait", result.detail, True
                finalized = self.repo.finalize_task(task_id, token, status, success=result.success,
                                                    detail=detail, simulated=result.simulated,
                                                    attempt=attempt, next_retry_at=next_at,
                                                    last_error=last_error, retry_increment=incr)
                if not finalized:
                    logger.warning("任务 %s 终态写入失败（已被恢复扫描接管），丢弃本次结果", task_id)
                    continue
                logger.info("任务 %s 执行完成：status=%s attempt=%s simulated=%s",
                            task_id, status, attempt, result.simulated)
                outcomes.append({"task_id": task_id, "success": result.success, "detail": detail,
                                 "simulated": result.simulated, "status": status})
            return outcomes
        finally:
            self._running = False
