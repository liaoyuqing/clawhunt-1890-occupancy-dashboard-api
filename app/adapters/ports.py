"""S2-SPACE / S2-CRM 读取端口（只读契约）。

聚合服务只依赖这两个 Protocol，不 import 任何 ORM 会话；
真实接入时用 SQLAlchemy 实现替换（只 SELECT，不写业务表），
当前的 JSON 夹具实现见 app/adapters/fixture_repo.py。
"""

from __future__ import annotations

from datetime import date
from typing import Protocol

from app.models.space import SiteSnapshot


class SpaceRepository(Protocol):
    """S2-SPACE：站点 / 楼层 / 单元 / 租约（只读）。"""

    def get_site(self, site_id: str) -> SiteSnapshot | None:
        ...


class CrmRepository(Protocol):
    """S2-CRM：会员主体（只读）。"""

    def list_members(self, org_id: str) -> list:
        ...


class RepositoryError(RuntimeError):
    pass


class SiteNotFound(RepositoryError):
    def __init__(self, site_id: str) -> None:
        super().__init__(f"site not found: {site_id}")
        self.site_id = site_id


class LeaseQuery(Protocol):
    """按站点 + 日期区间取租约，供报表侧复用（只读）。"""

    def leases_between(self, site_id: str, start: date, end: date) -> list:
        ...
