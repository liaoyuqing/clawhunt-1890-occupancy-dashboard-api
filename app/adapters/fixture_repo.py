"""JSON 夹具实现：把 data/*.json 读成 SiteSnapshot。

真实环境里这个类会被 SQLAlchemy 只读查询替换，
聚合代码与测试都不需要改动（见 docs/integration.md 的对接点表）。
"""

from __future__ import annotations

import json
from dataclasses import replace
from functools import lru_cache
from pathlib import Path

from app.adapters.ports import SiteNotFound
from app.models.space import (
    Floor,
    Lease,
    LeaseStatus,
    Member,
    SiteSnapshot,
    SpaceType,
    Unit,
)

DATA_DIR = Path(__file__).resolve().parents[2] / "data"


def _parse_date(value: str | None):
    if value is None:
        return None
    return date_from_iso(value)


def date_from_iso(value: str):
    from datetime import date as _date

    year, month, day = (int(part) for part in value.split("-"))
    return _date(year, month, day)


@lru_cache(maxsize=8)
def load_snapshot(path: Path) -> SiteSnapshot:
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    site = raw["site"]
    floors = tuple(
        Floor(
            floor_id=item["floor_id"],
            site_id=site["site_id"],
            code=item["code"],
            name=item["name"],
            level=item["level"],
        )
        for item in raw["floors"]
    )
    units = tuple(
        Unit(
            unit_id=item["unit_id"],
            org_id=site["org_id"],
            site_id=site["site_id"],
            floor_id=item["floor_id"],
            code=item["code"],
            space_type=SpaceType(item["space_type"]),
            capacity=int(item["capacity"]),
            deleted_at=_parse_date(item.get("deleted_at")),
        )
        for item in raw["units"]
    )
    members = tuple(
        Member(
            member_id=item["member_id"],
            org_id=site["org_id"],
            display_code=item["display_code"],
            industry=item["industry"],
        )
        for item in raw["members"]
    )
    leases = tuple(
        Lease(
            lease_id=item["lease_id"],
            org_id=site["org_id"],
            site_id=site["site_id"],
            unit_id=item["unit_id"],
            member_id=item["member_id"],
            seats=int(item["seats"]),
            start_date=date_from_iso(item["start_date"]),
            end_date=date_from_iso(item["end_date"]),
            status=LeaseStatus(item["status"]),
            reserved_on=_parse_date(item.get("reserved_on")),
            renewal_of=item.get("renewal_of"),
        )
        for item in raw["leases"]
    )
    return SiteSnapshot(
        site_id=site["site_id"],
        name=site["name"],
        org_id=site["org_id"],
        city=site["city"],
        floors=floors,
        units=units,
        leases=leases,
        members=members,
    )


class FixtureSpaceRepository:
    """从工作目录下的 data/*.json 读取，可配置数据集名，便于测试注入。"""

    def __init__(self, dataset: str = "site_demo") -> None:
        self._path = DATA_DIR / f"{dataset}.json"
        if not self._path.exists():
            raise SiteNotFound(dataset)

    def get_site(self, site_id: str) -> SiteSnapshot | None:
        snapshot = load_snapshot(self._path)
        if snapshot.site_id != site_id:
            return None
        return snapshot

    def override(self, snapshot: SiteSnapshot) -> "InMemorySpaceRepository":
        return InMemorySpaceRepository(snapshot)


class InMemorySpaceRepository:
    """测试专用：直接持有快照，不读文件。"""

    def __init__(self, snapshot: SiteSnapshot) -> None:
        self._snapshot = snapshot

    def get_site(self, site_id: str) -> SiteSnapshot | None:
        if self._snapshot.site_id != site_id:
            return None
        return self._snapshot

    def with_units(self, units: tuple[Unit, ...]) -> "InMemorySpaceRepository":
        return InMemorySpaceRepository(replace(self._snapshot, units=units))
