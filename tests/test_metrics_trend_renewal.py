"""趋势 / 续约率 / 口径注册表 / 缓存 的行为测试。

这几项是需求正文里与「出租率」并列要求的，不能只实现不测。
"""

from __future__ import annotations

from datetime import date

from app.metrics import catalog, codes, evaluate, get
from app.metrics.caliber import CALIBER_VERSION
from app.metrics.occupancy import (
    build_payload,
    month_average_rate,
    occupancy_trend,
    renewal_rate,
)

from tests.conftest import AS_OF


def test_trend_has_twelve_months_ending_at_as_of_month(demo_site):
    series = occupancy_trend(demo_site, AS_OF)
    assert len(series) == 12
    months = [point["month"] for point in series]
    assert months[0] == "2025-12"
    assert months[-1] == "2026-11"
    assert len(set(months)) == 12


def test_trend_months_are_contiguous(demo_site):
    series = occupancy_trend(demo_site, AS_OF)
    for prev, cur in zip(series, series[1:]):
        py, pm = (int(x) for x in prev["month"].split("-"))
        cy, cm = (int(x) for x in cur["month"].split("-"))
        assert (cy, cm) == ((py + 1, 1) if pm == 12 else (py, pm + 1))


def test_trend_last_month_matches_month_average(demo_site):
    series = occupancy_trend(demo_site, AS_OF)
    month_avg = month_average_rate(demo_site, AS_OF)
    assert series[-1]["month"] == month_avg["month"] == "2026-11"
    assert series[-1]["average_rate"] == month_avg["rate"]
    assert series[-1]["days"] == month_avg["days"] == 30


def test_trend_future_days_not_averaged(demo_site):
    """as_of 在月中时当月只累计 1 日至 as_of，未来日期不参与平均。

    2026-11-10 这天 P-2C 仍被上一份租约覆盖（到期日 2026-11-15），因此
    10 天累计已租工位日 = 10 * 110 = 1100；若把 11-11 之后的日期也算进来，
    工位日会变成 30 * 110 的量级，用例会直接失败。
    """
    mid = date(2026, 11, 10)
    month_avg = month_average_rate(demo_site, mid)
    assert month_avg["days"] == 10
    assert month_avg["seat_days"] == 10 * 110 == 1100
    assert month_avg["capacity_seat_days"] == 10 * 124 == 1240
    # 关键：分母只累计了 10 天，不是整月 30 天；整月口径应是它的 3 倍
    full = month_average_rate(demo_site, AS_OF)
    assert full["days"] == 30
    assert full["capacity_seat_days"] == 30 * 124 == 3720
    assert full["capacity_seat_days"] == 3 * month_avg["capacity_seat_days"]


def test_trend_capacity_reflects_soft_delete_date(demo_site):
    """P-6C（8 工位）在 2026-10-01 软删除：此前的月份分母为 132，之后为 124。"""
    series = occupancy_trend(demo_site, AS_OF)
    by_month = {point["month"]: point["capacity"] for point in series}
    assert by_month["2026-09"] == 132
    assert by_month["2026-10"] == 124
    assert by_month["2026-11"] == 124
    assert by_month["2025-12"] == 132


def test_renewal_rate_matches_hand_calc(demo_site):
    """回看 365 天内到期 3 条（ENDED×2、TERMINATED×1），其中 1 条被同单元续约接续 => 1/3。"""
    result = renewal_rate(demo_site, AS_OF)
    assert result["expired_leases"] == 3
    assert result["renewed_leases"] == 1
    assert result["rate"] == 0.3333
    assert result["unit"] == "lease"
    assert result["window"]["from"] == "2025-11-30"
    assert result["window"]["to"] == "2026-11-30"


def test_renewal_counts_only_successor_after_end(demo_site):
    """续约租约的生效日必须紧接上一份租约结束（<= end_date + 1 天），不接受提前很久的重叠。"""
    from dataclasses import replace

    leases = tuple(
        replace(lease, start_date=date(2027, 6, 1)) if lease.renewal_of else lease for lease in demo_site.leases
    )
    late = replace(demo_site, leases=leases)
    result = renewal_rate(late, AS_OF)
    assert result["expired_leases"] == 3
    assert result["renewed_leases"] == 0
    assert result["rate"] == 0.0


def test_renewal_rate_null_when_no_expiry():
    from tests.test_ac3_expiry_buckets import _single_lease_site

    site = _single_lease_site(date(2028, 1, 1))
    result = renewal_rate(site, AS_OF)
    assert result["expired_leases"] == 0
    assert result["rate"] is None


def test_full_payload_contains_all_required_sections(demo_site):
    payload = build_payload(demo_site, AS_OF)
    for key in (
        "site_id",
        "site_name",
        "as_of",
        "caliber",
        "summary",
        "by_floor",
        "by_space_type",
        "expiry",
        "renewal",
        "trend",
    ):
        assert key in payload, key
    assert payload["caliber"]["version"] == CALIBER_VERSION
    assert payload["summary"]["end_of_period"]["rate"] == 0.8871


def test_registry_has_all_seven_metrics():
    assert codes() == (
        "DASH-OCC-001",
        "DASH-OCC-002",
        "DASH-OCC-003",
        "DASH-OCC-004",
        "DASH-OCC-005",
        "DASH-OCC-006",
        "DASH-OCC-007",
    )
    specs = catalog()
    assert len(specs) == 7
    assert all(spec["version"] == CALIBER_VERSION for spec in specs)
    assert get("DASH-OCC-001").unit == "ratio"
    assert get("DASH-OCC-005").unit == "seat"


def test_registry_dispatch_gives_same_numbers_as_direct_call(demo_site):
    direct = build_payload(demo_site, AS_OF)
    via_registry = evaluate("DASH-OCC-001", site=demo_site, day=AS_OF)
    assert via_registry == direct["summary"]["end_of_period"]


def test_registry_duplicate_code_rejected():
    import pytest

    from app.metrics.registry import metric

    with pytest.raises(RuntimeError):
        metric("DASH-OCC-001", "重复登记", unit="ratio", description="x")(lambda **_: None)
