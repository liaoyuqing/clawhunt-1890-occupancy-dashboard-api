"""AC3：到期分桶边界（第 30、60、90 天）归属正确。

边界规则（与 app/metrics/occupancy.py 的 boundary_rule 一致）：
    delta = (end_date - as_of).days，三桶为闭区间且连续无缝
    0 <= delta <= 30   -> 0-30
    31 <= delta <= 60  -> 31-60
    61 <= delta <= 90  -> 61-90
    delta < 0（已过期）与 delta > 90（超出三个月）都不入桶

验证分三层：
1. 单租约最小站点逐点验证 12 个 delta（-1, 0, 1, 29, 30, 31, 59, 60, 61, 89, 90, 91）
   —— 一个单元一条租约，命中就恰好 2 工位，不会与别的租约混在一起。
2. 边界整体平移：as_of 前移一天后，原 delta=30 的租约必须落到 31-60 桶。
3. 边界夹具整体计数 + 共享空间租约被完全忽略。
"""

from __future__ import annotations

from datetime import date, timedelta

import pytest

from app.metrics.occupancy import expiry_buckets
from app.metrics.registry import evaluate
from app.models.space import (
    Floor,
    Lease,
    LeaseStatus,
    Member,
    SiteSnapshot,
    SpaceType,
    Unit,
)

from tests.conftest import AS_OF, BOUNDARY_AS_OF

AS_OF_BOUNDARY = BOUNDARY_AS_OF
DELTAS = [-1, 0, 1, 29, 30, 31, 59, 60, 61, 89, 90, 91]


def _single_lease_site(end_date: date, *, space_type: SpaceType = SpaceType.PRIVATE_OFFICE, seats: int = 2) -> SiteSnapshot:
    """只含一个单元、一条 ACTIVE 租约的最小站点，用于逐点验证分桶。"""
    unit = Unit(
        unit_id="u-single",
        org_id="org-test",
        site_id="site-test",
        floor_id="f1",
        code="T-1",
        space_type=space_type,
        capacity=seats,
    )
    lease = Lease(
        lease_id="L-single",
        org_id="org-test",
        site_id="site-test",
        unit_id=unit.unit_id,
        member_id="m-01",
        seats=seats,
        start_date=date(2026, 1, 1),
        end_date=end_date,
        status=LeaseStatus.ACTIVE,
    )
    return SiteSnapshot(
        site_id="site-test",
        name="单租约边界样例",
        org_id="org-test",
        city="虚构市",
        floors=(Floor(floor_id="f1", site_id="site-test", code="1F", name="一层", level=1),),
        units=(unit,),
        leases=(lease,),
        members=(Member(member_id="m-01", org_id="org-test", display_code="MB-0001", industry="智能制造"),),
    )


def _bucket_of(delta: int) -> str | None:
    if 0 <= delta <= 30:
        return "0-30"
    if 31 <= delta <= 60:
        return "31-60"
    if 61 <= delta <= 90:
        return "61-90"
    return None


@pytest.mark.parametrize("delta", DELTAS)
def test_single_lease_lands_in_expected_bucket(delta):
    site = _single_lease_site(AS_OF_BOUNDARY + timedelta(days=delta))
    payload = expiry_buckets(site, AS_OF_BOUNDARY)
    expected = _bucket_of(delta)
    seats = {bucket["key"]: bucket["seats"] for bucket in payload["buckets"]}
    if expected is None:
        assert seats == {"0-30": 0, "31-60": 0, "61-90": 0}, f"delta={delta} 不应入桶"
    else:
        assert seats[expected] == 2, f"delta={delta} 应落在 {expected}"
        others = {k: v for k, v in seats.items() if k != expected}
        assert all(v == 0 for v in others.values()), f"delta={delta} 不应被其它桶重复统计"


@pytest.mark.parametrize(
    "delta,expected_key",
    [(30, "0-30"), (31, "31-60"), (60, "31-60"), (61, "61-90"), (90, "61-90")],
)
def test_boundary_values_are_inclusive(delta, expected_key):
    """第 30/60/90 天必须落在靠前那一桶（闭区间上界）。"""
    site = _single_lease_site(AS_OF_BOUNDARY + timedelta(days=delta))
    payload = expiry_buckets(site, AS_OF_BOUNDARY)
    hit = [b for b in payload["buckets"] if b["seats"] > 0]
    assert [b["key"] for b in hit] == [expected_key]


@pytest.mark.parametrize("delta", [29, 59, 89])
def test_day_before_boundary_stays_in_lower_bucket(delta):
    site = _single_lease_site(AS_OF_BOUNDARY + timedelta(days=delta))
    payload = expiry_buckets(site, AS_OF_BOUNDARY)
    assert [b["key"] for b in payload["buckets"] if b["seats"] > 0] == [_bucket_of(delta)]


def test_bucket_totals_on_boundary_fixture(boundary_site):
    payload = expiry_buckets(boundary_site, AS_OF_BOUNDARY)
    by_key = {bucket["key"]: bucket for bucket in payload["buckets"]}
    # 0,1,29,30 -> 4 条；31,59,60 -> 3 条；61,89,90 -> 3 条；-1 与 91 不入桶
    assert by_key["0-30"]["seats"] == 8 and by_key["0-30"]["leases"] == 4
    assert by_key["31-60"]["seats"] == 6 and by_key["31-60"]["leases"] == 3
    assert by_key["61-90"]["seats"] == 6 and by_key["61-90"]["leases"] == 3
    assert payload["cumulative"] == {"within_30": 8, "within_60": 14, "within_90": 20}


def test_expired_and_beyond_window_excluded(boundary_site):
    payload = expiry_buckets(boundary_site, AS_OF_BOUNDARY)
    total = sum(bucket["seats"] for bucket in payload["buckets"])
    assert total == 20
    # delta=-1（已过期）与 delta=91（超出 90 天）各 2 工位都不计入；共享空间 30 工位也不计入
    assert total != 24 and total != 50


def test_bucket_edges_are_mutually_exclusive_and_contiguous(boundary_site):
    payload = expiry_buckets(boundary_site, AS_OF_BOUNDARY)
    edges = [(b["from_day"], b["to_day"]) for b in payload["buckets"]]
    assert edges == [(0, 30), (31, 60), (61, 90)]
    for (_, prev_to), (next_from, _) in zip(edges, edges[1:]):
        assert next_from == prev_to + 1, "桶之间不能留缝也不能重叠"


def test_shift_as_of_moves_boundary(boundary_site):
    """as_of 前移一天 => 所有 delta +1：原 30 落进 31-60，原 90 落进 61-90 之外。"""
    shifted = AS_OF_BOUNDARY - timedelta(days=1)
    payload = expiry_buckets(boundary_site, shifted)
    by_key = {b["key"]: b for b in payload["buckets"]}
    # shifted 下 dely 变为 0,1,2,30 / 31,32,60 / 61,62,90 / 91,92
    assert by_key["0-30"]["leases"] == 4
    assert by_key["31-60"]["leases"] == 3
    assert by_key["61-90"]["leases"] == 3
    assert payload["cumulative"]["within_90"] == 20


def test_shared_space_lease_never_counted(boundary_site):
    """会议室单元上有一条 30 工位的 ACTIVE 租约（delta=10），必须完全不计。"""
    shared = [u for u in boundary_site.units if u.space_type == SpaceType.MEETING_ROOM]
    assert len(shared) == 1 and shared[0].capacity == 30
    payload = expiry_buckets(boundary_site, AS_OF_BOUNDARY)
    assert sum(bucket["seats"] for bucket in payload["buckets"]) == 20


def test_registry_exposes_expiry_metric(boundary_site):
    value = evaluate("DASH-OCC-005", site=boundary_site, day=AS_OF_BOUNDARY)
    assert value["buckets"][0]["key"] == "0-30"
    assert "闭区间" in value["boundary_rule"]


def test_demo_site_expiry_matches_manual_count(demo_site):
    payload = expiry_buckets(demo_site, AS_OF)
    by_key = {bucket["key"]: bucket for bucket in payload["buckets"]}
    # 2026-12-15 到期 L-1001(4) + 2026-12-20 L-1012(4) -> delta 15 / 20
    assert by_key["0-30"]["seats"] == 8 and by_key["0-30"]["leases"] == 2
    # 2026-12-31 到期：L-1005(10) + L-1009(8)，delta 恰为 31
    assert by_key["31-60"]["seats"] == 18 and by_key["31-60"]["leases"] == 2
    # 2027-01-31 L-1008(6,d=62) + 2027-02-15 L-1014(8,d=77) + 2027-02-28 L-1002(6,d=90)
    assert by_key["61-90"]["seats"] == 20 and by_key["61-90"]["leases"] == 3
