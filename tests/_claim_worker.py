"""多进程认领测试辅助脚本（0.1.3 P1）。

由 tests/test_stability.py 通过 subprocess 以独立 Python 进程启动：
两个进程连接同一个 SQLite 文件，经共享就绪目录同步后同时认领同一到期任务，
结果写入各自输出文件。本脚本只做认领，不发送（发送均为模拟语义）。

用法：python tests/_claim_worker.py <db_path> <task_id> <now_str> <ready_dir> <index> <out_file>
"""
import sys
import time
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from taskpilot.database import Database
from taskpilot.repository import TaskRepository


def main():
    db_path, task_id, now_str, ready_dir, index, out_file = sys.argv[1:7]
    repo = TaskRepository(Database(Path(db_path)))
    ready = Path(ready_dir)
    (ready / f"ready_{index}").touch()
    # 等待双方就绪（超时 10 秒），尽量让认领同时发生
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        if (ready / "ready_0").exists() and (ready / "ready_1").exists():
            break
        time.sleep(0.005)
    token = repo.claim_task(int(task_id), now_str)
    Path(out_file).write_text(token or "", encoding="utf-8")


if __name__ == "__main__":
    main()