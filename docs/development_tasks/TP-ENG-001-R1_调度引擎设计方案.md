# TP-ENG-001-R1：调度引擎设计方案

- 任务编号：TP-ENG-001-R1
- 设计日期：2026-12-23
- 设计分支：`feature/TP-UI-STD-002-ui004-redesign`
- 盘点基准：`12ce5f7dea8336c1550d8162caa3ef8be28c407d`

## 一、设计目标

在现有调度引擎基础上，补齐任务书 §四-C 要求的缺失状态和 §四-A 的显式控制接口。

## 二、现状评估（摘自盘点报告）

| 模块 | 现状 | 差距 |
|------|------|------|
| 调度引擎 | ✅ 完整 | 缺显式暂停/恢复 |
| 发送引擎 | ✅ 模拟实现 | — |
| 重试机制 | ✅ 完整 | — |
| 人工核验 | ✅ 完整 | — |
| 发送授权 | ✅ 完整 | — |
| 安全存储 | ✅ 完整 | — |
| 数据模型 | ⚠️ 6 态 | 缺 cancelled/intercepted |
| 数据库 | ✅ 9 表 6 级迁移 | 需 v7 迁移 |
| 工作线程 | ✅ 完整 | — |

## 三、增量设计

### 3.1 状态机扩展

**新增状态**：

| 状态值 | 含义 | 终态 | 流转来源 |
|--------|------|------|----------|
| `cancelled` | 已取消 | ✅ | pending/retry_wait → cancelled（用户主动取消） |
| `intercepted` | 已拦截 | ✅ | pending/sending → intercepted（校验不通过） |

**完整状态流转图**：

```
pending ──────┬──→ sending ──────┬──→ simulated (终态)
              │                  ├──→ failed (终态)
              │                  ├──→ retry_wait ──→ sending → ...
              │                  └──→ needs_review (终态)
              │                       ├──→ simulated (确认已发送)
              │                       └──→ pending (确认未发送)
              │
              ├──→ cancelled (终态，用户取消)
              └──→ intercepted (终态，校验拦截)

retry_wait ───┬──→ sending → ...
              ├──→ cancelled (终态)
              └──→ intercepted (终态)

sending ──────┬──→ simulated/failed/retry_wait/needs_review
              └──→ intercepted (校验拦截)
```

**数据库迁移 v7**：
- 无需 DDL（状态为文本字段，直接扩展枚举值）
- 更新 SCHEMA_VERSION = 7
- 添加 `_migrate_6_to_7()` 函数（空操作，仅版本号升级）

### 3.2 调度器暂停/恢复

**接口设计**：

```python
class TaskScheduler:
    def pause(self):
        """暂停调度，不再扫描新任务"""
        self._paused = True

    def resume(self):
        """恢复调度"""
        self._paused = False

    def is_paused(self) -> bool:
        """查询暂停状态"""
        return self._paused
```

**实现要点**：
- `run_due()` 开头检查 `_paused` 标志，暂停时直接返回
- 暂停期间已在执行的任务继续完成
- 暂停状态不持久化（重启后默认恢复）

### 3.3 运行状态查询接口

**新增服务**：`taskpilot/services/scheduler_status.py`

```python
class SchedulerStatusService:
    def get_status(self) -> dict:
        """返回调度引擎运行状态"""
        return {
            "is_paused": self.scheduler.is_paused(),
            "pending_count": self.repo.count_by_status("pending"),
            "sending_count": self.repo.count_by_status("sending"),
            "retry_wait_count": self.repo.count_by_status("retry_wait"),
            "simulated_count": self.repo.count_by_status("simulated"),
            "failed_count": self.repo.count_by_status("failed"),
            "cancelled_count": self.repo.count_by_status("cancelled"),
            "intercepted_count": self.repo.count_by_status("intercepted"),
            "needs_review_count": self.repo.count_by_status("needs_review"),
            "last_run_at": self.scheduler.last_run_at,
            "last_error": self.scheduler.last_error,
        }
```

**Repository 扩展**：

```python
def count_by_status(self, status: str) -> int:
    """统计指定状态的任务数量"""
    with self.db.transaction() as conn:
        row = conn.execute(
            "SELECT COUNT(*) FROM tasks WHERE status = ?", (status,)
        ).fetchone()
        return row[0] if row else 0
```

### 3.4 取消与拦截实现

**取消接口**：

```python
class TaskRepository:
    def cancel_task(self, task_id: int) -> bool:
        """取消 pending/retry_wait 状态的任务"""
        with self.db.transaction() as conn:
            cursor = conn.execute(
                """UPDATE tasks SET status = 'cancelled'
                   WHERE id = ? AND status IN ('pending', 'retry_wait')""",
                (task_id,)
            )
            return cursor.rowcount > 0
```

**拦截逻辑**：

在 `scheduler.py` 的校验环节，校验不通过时置 `intercepted` 而非 `failed`：

```python
# wxid 校验
if not node.validate_task_wxid(row["wxid"]):
    self.repo.finalize_task(task_id, "intercepted", "wxid 不匹配", ...)
    return

# 账号匹配
if not accounts.match_for_task(row):
    self.repo.finalize_task(task_id, "intercepted", "账号未注册或停用", ...)
    return
```

## 四、测试补充

### 4.1 纯空格 wxid 拦截

```python
def test_intercept_whitespace_wxid(self):
    """纯空格 wxid 应被拦截为 intercepted"""
    task_id = self.create_task(wxid="   ")
    self.scheduler.run_due()
    task = self.repo.get(task_id)
    self.assertEqual(task["status"], "intercepted")
    self.assertIn("wxid", task["last_error"].lower())
```

### 4.2 SQLite 写入异常

```python
def test_finalize_db_error(self):
    """终态写入失败时应释放租约"""
    task_id = self.create_and_claim_task()
    # 模拟数据库写入失败
    with patch.object(self.repo.db, 'transaction', side_effect=sqlite3.OperationalError):
        with self.assertRaises(sqlite3.OperationalError):
            self.repo.finalize_task(task_id, "simulated", "ok", ...)
    # 验证租约已释放
    lease = self.repo.get_active_lease(task_id)
    self.assertIsNone(lease)
```

### 4.3 取消与拦截测试

```python
def test_cancel_pending_task(self):
    """取消 pending 任务"""
    task_id = self.create_task()
    result = self.repo.cancel_task(task_id)
    self.assertTrue(result)
    task = self.repo.get(task_id)
    self.assertEqual(task["status"], "cancelled")

def test_intercept_wxid_mismatch(self):
    """wxid 不匹配应被拦截"""
    task_id = self.create_task(wxid="wrong_wxid")
    self.scheduler.run_due()
    task = self.repo.get(task_id)
    self.assertEqual(task["status"], "intercepted")
```

## 五、文件变更清单

| 文件 | 操作 | 说明 |
|------|------|------|
| `taskpilot/database.py` | 修改 | SCHEMA_VERSION = 7 |
| `taskpilot/migrations.py` | 修改 | 添加 `_migrate_6_to_7()` |
| `taskpilot/models.py` | 修改 | 状态枚举添加 cancelled/intercepted |
| `taskpilot/repository.py` | 修改 | 添加 `count_by_status()`、`cancel_task()` |
| `taskpilot/services/scheduler.py` | 修改 | 添加暂停/恢复、拦截逻辑改为 intercepted |
| `taskpilot/services/scheduler_status.py` | 新增 | 运行状态查询服务 |
| `tests/test_scheduler_extended.py` | 新增 | 新增状态和控制接口测试 |

## 六、不修改的部分

- 发送引擎（MockWeComSender + GuardedSender）
- 重试机制
- 发送授权
- 安全存储
- 人工核验
- 工作线程

## 七、实施顺序

1. 数据库迁移 v7（SCHEMA_VERSION + 空迁移函数）
2. models.py 状态枚举扩展
3. repository.py 添加 count_by_status()、cancel_task()
4. scheduler.py 添加暂停/恢复、拦截逻辑
5. scheduler_status.py 新建服务
6. 测试补充
7. 回归测试

## 八、验证标准

- [ ] 数据库迁移 v7 成功
- [ ] cancelled/intercepted 状态可正常流转
- [ ] 调度器暂停/恢复正常
- [ ] 运行状态查询返回完整数据
- [ ] 纯空格 wxid 被拦截为 intercepted
- [ ] 取消 pending 任务成功
- [ ] 现有测试全部通过

---

*设计人：千问Go！*
*设计日期：2026-12-23*
