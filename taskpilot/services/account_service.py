"""wxid 账号管理（0.1.2 新增）。

真实性说明：本模块只做账号信息管理与任务匹配逻辑，
不代表已实现真实企业微信账号识别或多账号切换。
instance_tag 字段为未来多企微实例/多账号管理预留。
"""
import logging
import sqlite3
from typing import Optional

from ..database import Database
from ..models import WxAccount

logger = logging.getLogger(__name__)

class AccountRepository:
    def __init__(self, db: Database):
        self.db = db

    def add(self, account: WxAccount) -> int:
        with self.db.transaction() as c:
            cur = c.execute("""INSERT INTO wx_accounts(wxid,display_name,enabled,note,instance_tag)
                VALUES(?,?,?,?,?)""",
                (account.wxid, account.display_name, int(account.enabled), account.note, account.instance_tag))
            return int(cur.lastrowid)

    def update(self, account: WxAccount) -> None:
        if account.id is None:
            raise ValueError("更新账号必须提供 id")
        with self.db.transaction() as c:
            c.execute("""UPDATE wx_accounts SET wxid=?,display_name=?,enabled=?,note=?,instance_tag=?,
                updated_at=CURRENT_TIMESTAMP WHERE id=?""",
                (account.wxid, account.display_name, int(account.enabled), account.note, account.instance_tag, account.id))

    def set_enabled(self, account_id: int, enabled: bool) -> None:
        with self.db.transaction() as c:
            c.execute("UPDATE wx_accounts SET enabled=?,updated_at=CURRENT_TIMESTAMP WHERE id=?",
                      (int(enabled), account_id))

    def get(self, account_id: int) -> Optional[dict]:
        with self.db.transaction() as c:
            row = c.execute("SELECT * FROM wx_accounts WHERE id=?", (account_id,)).fetchone()
        return dict(row) if row else None

    def find_by_wxid(self, wxid: str) -> Optional[dict]:
        with self.db.transaction() as c:
            row = c.execute("SELECT * FROM wx_accounts WHERE wxid=?", (wxid,)).fetchone()
        return dict(row) if row else None

    def list_all(self) -> list[dict]:
        with self.db.transaction() as c:
            rows = c.execute("SELECT * FROM wx_accounts ORDER BY id").fetchall()
        return [dict(r) for r in rows]

class AccountService:
    """账号信息管理与任务匹配。匹配失败返回明确错误，绝不静默分配给其他账号。"""

    def __init__(self, repo: AccountRepository):
        self.repo = repo

    def add(self, wxid: str, display_name: str = "", note: str = "", instance_tag: str = "") -> int:
        wxid = (wxid or "").strip()
        if not wxid:
            raise ValueError("账号标识 wxid 不能为空")
        if self.repo.find_by_wxid(wxid):
            raise ValueError(f"账号标识已存在：{wxid}")
        account_id = self.repo.add(WxAccount(wxid=wxid, display_name=display_name.strip(),
                                             note=note.strip(), instance_tag=instance_tag.strip()))
        logger.info("账号新增：id=%s wxid=%s", account_id, wxid)
        return account_id

    def update(self, account_id: int, wxid: str, display_name: str = "",
               note: str = "", instance_tag: str = "") -> None:
        wxid = (wxid or "").strip()
        if not wxid:
            raise ValueError("账号标识 wxid 不能为空")
        existing = self.repo.get(account_id)
        if existing is None:
            raise ValueError(f"账号不存在：id={account_id}")
        conflict = self.repo.find_by_wxid(wxid)
        if conflict and conflict["id"] != account_id:
            raise ValueError(f"账号标识已存在：{wxid}")
        account = WxAccount(id=account_id, wxid=wxid, display_name=display_name.strip(),
                            enabled=bool(existing["enabled"]), note=note.strip(), instance_tag=instance_tag.strip())
        self.repo.update(account)
        logger.info("账号修改：id=%s wxid=%s", account_id, wxid)

    def set_enabled(self, account_id: int, enabled: bool) -> None:
        if self.repo.get(account_id) is None:
            raise ValueError(f"账号不存在：id={account_id}")
        self.repo.set_enabled(account_id, enabled)
        logger.info("账号%s：id=%s", "启用" if enabled else "停用", account_id)

    def list_all(self) -> list[dict]:
        return self.repo.list_all()

    def match_for_task(self, wxid: str) -> tuple[bool, str, Optional[dict]]:
        """任务执行前的账号匹配。

        返回 (可执行, 原因, 账号行)：
        - wxid 为空：拒绝执行（0.1.4 单机单节点规则，0.1.3 的兼容放行已废除）；
        - wxid 未注册：不可执行，明确错误；
        - 账号已停用：不可执行，明确错误。
        """
        wxid = (wxid or "").strip()
        if not wxid:
            return False, "任务 wxid 为空，拒绝执行（单机单节点规则，不再兼容放行）", None
        account = self.repo.find_by_wxid(wxid)
        if account is None:
            return False, f"wxid 未注册：{wxid}（请先在账号管理中添加）", None
        if not account["enabled"]:
            return False, f"账号已停用：{wxid}", account
        return True, "", account