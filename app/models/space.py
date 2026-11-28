"""S2-SPACE / S2-CRM 只读模型（接口桩）。

本仓库不直连 S2-SPACE 的库，只用不可变 dataclass 描述聚合侧需要的最小字段集；
真实环境由 app/adapters/ports.py 的端口实现替换，对接点见 docs/integration.md。
字段命名与业务表约定一致：主键 UUID、org_id、site_id、软删除标记。
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from enum import Enum


class SpaceType(str, Enum):
    """空间类型。前两类计入可租工位，其余为共享空间。"""

    PRIVATE_OFFICE = "PRIVATE_OFFICE"
    OPEN_DESK = "OPEN_DESK"
    MEETING_ROOM = "MEETING_ROOM"
    NEGOTIATION_ROOM = "NEGOTIATION_ROOM"
    MULTI_FUNCTION_HALL = "MULTI_FUNCTION_HALL"
    RECORDING_BOOTH = "RECORDING_BOOTH"


class LeaseStatus(str, Enum):
    """租约状态。

    ACTIVE     已生效，覆盖 [start_date, end_date]。
    RESERVED   已签约/已锁定但未生效，占用区间 [reserved_on, start_date)。
    ENDED      已自然到期结束。
    TERMINATED 提前退租，未走完合同期。
    """

    ACTIVE = "ACTIVE"
    RESERVED = "RESERVED"
    ENDED = "ENDED"
    TERMINATED = "TERMINATED"


@dataclass(frozen=True)
class Floor:
    floor_id: str
    site_id: str
    code: str
    name: str
    level: int


@dataclass(frozen=True)
class Unit:
    """可出租单元。capacity 以「工位（seat）」计。"""

    unit_id: str
    org_id: str
    site_id: str
    floor_id: str
    code: str
    space_type: SpaceType
    capacity: int
    deleted_at: date | None = None


@dataclass(frozen=True)
class Member:
    """S2-CRM 会员（虚构主体，仅展示编号与行业标签）。"""

    member_id: str
    org_id: str
    display_code: str
    industry: str


@dataclass(frozen=True)
class Lease:
    """租约。seats 为该租约占用的工位数。"""

    lease_id: str
    org_id: str
    site_id: str
    unit_id: str
    member_id: str
    seats: int
    start_date: date
    end_date: date
    status: LeaseStatus
    reserved_on: date | None = None
    renewal_of: str | None = None


@dataclass(frozen=True)
class SiteSnapshot:
    """一次读取得到的站点快照（只读）。"""

    site_id: str
    name: str
    org_id: str
    city: str
    floors: tuple[Floor, ...]
    units: tuple[Unit, ...]
    leases: tuple[Lease, ...]
    members: tuple[Member, ...]


@dataclass(frozen=True)
class UnitState:
    """某一天某个可租单元的工位状态。leased + reserved + vacant == capacity。"""

    unit_id: str
    unit_code: str
    floor_id: str
    space_type: SpaceType
    capacity: int
    leased: int
    reserved: int
    vacant: int


@dataclass(frozen=True)
class Totals:
    capacity: int = 0
    leased: int = 0
    reserved: int = 0
    vacant: int = 0

    def add(self, other: "Totals") -> "Totals":
        return Totals(
            capacity=self.capacity + other.capacity,
            leased=self.leased + other.leased,
            reserved=self.reserved + other.reserved,
            vacant=self.vacant + other.vacant,
        )
