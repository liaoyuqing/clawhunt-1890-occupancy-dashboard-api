"""AC2：各楼层已租、预留、空置之和等于可租工位数。

逐层断言，并给出故意制造的不平衡反例，证明校验真的会报错（不是恒真）：
反例 A —— 构造一条超出单元容量的租约，构造层直接抛 ValueError；
反例 B —— 篡改一行聚合结果后 assert_totals_balanced 必须抛 AssertionError。
"""

from __future__ import annotations

from dataclasses import replace
from datetime import timedelta

import pytest

from app.metrics.occupancy import (
    assert_totals_balanced,
    build_payload,
    floor_breakdown,
    space_type_breakdown,
    unit_state_on,
    unit_states_on,
)
from app.models.space import Lease, LeaseStatus, SpaceType, Unit

from tests.conftest import AS_OF, DEMO_FLOOR_EXPECTED


def test_each_floor_balances(demo_site):
    rows = floor_breakdown(demo_site, AS_OF)
    assert len(rows) == len(DEMO_FLOOR_EXPECTED) == 4
    for row in rows:
        assert row["leased"] + row["reserved"] + row["vacant"] == row["capacity"], row
        expected = DEMO_FLOOR_EXPECTED[row["floor_id"]]
        assert row["capacity"] == expected["capacity"], row
        assert row["leased"] == expected["leased"], row
        assert row["reserved"] == expected["reserved"], row
        assert row["vacant"] == expected["vacant"], row


def test_floor_capacity_sums_to_site_total(demo_site):
    payload = build_payload(demo_site, AS_OF)
    for field in ("capacity", "leased", "reserved", "vacant"):
        total = sum(row[field] for row in payload["by_floor"])
        assert total == payload["summary"]["end_of_period"][field], field


def test_space_type_breakdown_balances(demo_site):
    rows = space_type_breakdown(demo_site, AS_OF)
    assert [row["space_type"] for row in rows] == ["PRIVATE_OFFICE", "OPEN_DESK"]
    for row in rows:
        assert row["leased"] + row["reserved"] + row["vacant"] == row["capacity"]
    for field in ("capacity", "leased", "reserved", "vacant"):
        assert sum(row[field] for row in rows) == sum(r[field] for r in floor_breakdown(demo_site, AS_OF))


def test_every_unit_state_balances(demo_site):
    states = unit_states_on(demo_site, AS_OF)
    assert len(states) == 12
    for state in states:
        assert state.leased + state.reserved + state.vacant == state.capacity


def test_assert_totals_balanced_passes_on_real_rows(demo_site):
    assert_totals_balanced(floor_breakdown(demo_site, AS_OF), "by_floor")
    assert_totals_balanced(space_type_breakdown(demo_site, AS_OF), "by_space_type")


def test_assert_totals_balanced_catches_tampered_row(demo_site):
    """反例 B：把某一层的 vacant 减 1，校验必须报错。"""
    rows = floor_breakdown(demo_site, AS_OF)
    tampered = [dict(row) for row in rows]
    tampered[0]["vacant"] -= 1
    with pytest.raises(AssertionError) as exc:
        assert_totals_balanced(tampered, "by_floor")
    assert "by_floor" in str(exc.value)


def test_over_capacity_lease_raises(demo_site):
    """反例 A：租约工位数超过单元容量时构造层直接抛错，不静默截断。"""
    unit = next(u for u in demo_site.units if u.code == "P-6A")
    too_big = Lease(
        lease_id="L-BAD",
        org_id=unit.org_id,
        site_id=unit.site_id,
        unit_id=unit.unit_id,
        member_id="m-01",
        seats=unit.capacity + 3,
        start_date=AS_OF.replace(year=2026, month=1, day=1),
        end_date=AS_OF.replace(year=2027, month=1, day=1),
        status=LeaseStatus.ACTIVE,
    )
    with pytest.raises(ValueError) as exc:
        unit_state_on(unit, [too_big], AS_OF)
    assert "over capacity" in str(exc.value)


def test_reserved_converts_to_leased_on_start_date(demo_site):
    """预留只在 [reserved_on, start_date) 区间占用，start_date 当天转为已租，绝不双算。"""
    unit = next(u for u in demo_site.units if u.code == "D-2")
    reserved = next(l for l in demo_site.leases if l.lease_id == "L-1007")
    day_before_start = reserved.start_date - timedelta(days=1)
    before = unit_state_on(unit, [reserved], day_before_start)
    assert (before.leased, before.reserved) == (0, 5)
    on_start = unit_state_on(unit, [reserved], reserved.start_date)
    assert (on_start.leased, on_start.reserved) == (5, 0)
    assert on_start.vacant == unit.capacity - 5


def test_shared_floor_has_no_row(demo_site):
    """4F 全是共享空间：既不产生楼层行，也不会凭空多出空置工位。"""
    rows = floor_breakdown(demo_site, AS_OF)
    assert all(row["floor_id"] != "f4" for row in rows)
    assert sum(row["capacity"] for row in rows) == 124


def test_empty_site_returns_no_rows(demo_site):
    emptied = replace(
        demo_site,
        units=tuple(u for u in demo_site.units if u.space_type == SpaceType.MEETING_ROOM),
    )
    assert floor_breakdown(emptied, AS_OF) == []
    assert unit_states_on(emptied, AS_OF) == []
