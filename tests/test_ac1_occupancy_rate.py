"""AC1：虚构房态数据上出租率与手工计算一致，共享空间不计入分母。

手算过程（数据：data/site_demo.json，as_of 2026-11-30）
-----------------------------------------------------
可租单元 = 独立办公室 + 开放工位区，共 12 个：
  2F: P-2A(4) P-2B(6) P-2C(8) D-2(24)      -> 42
  3F: P-3A(6) P-3B(12) D-3(20)              -> 38
  5F: P-5A(10) P-5B(8) D-5(16)              -> 34
  6F: P-6A(4) P-6B(6)                       -> 10（P-6C 已于 2026-10-01 软删除，不计）
  合计可租工位 = 42 + 38 + 34 + 10 = 124

共享空间（不计入分母）：M-4A(12) N-4A(6) H-4A(60) R-4A(4) 合计 82 工位

已租工位（租约状态 ACTIVE 且覆盖 2026-11-30）：
  P-2A 4 + P-2B 6 + P-2C 8 + D-2 10 + D-2 6 = 34
  P-3A 6 + P-3B 8 + P-3B 4 + D-3 12 + D-3 4 = 34
  P-5A 10 + P-5B 8 + D-5 16 = 34
  P-6A 4 + P-6B 4 = 8
  合计 110
预留工位（RESERVED，区间 [reserved_on, start_date)）：D-2 的 5 工位（2026-12-01 生效）
空置 = 124 - 110 - 5 = 9
出租率 = 110 / 124 = 0.887096... -> 四舍五入 4 位 = 0.8871
若误把共享空间算进分母：(110)/(124+82)=110/206=0.5339 —— 与本实现结果不同，可作为反例区分
"""

from __future__ import annotations

from decimal import Decimal

from app.metrics.occupancy import (
    build_payload,
    end_of_period_rate,
    round_rate,
    safe_ratio,
)

from tests.conftest import (
    AS_OF,
    DEMO_EXPECTED,
    DEMO_SITE_ID,
)


def test_capacity_excludes_shared_space(demo_site):
    rate = end_of_period_rate(demo_site, AS_OF)
    assert rate["capacity"] == DEMO_EXPECTED["capacity"] == 124
    # 全部单元工位数 = 可租 124 + 共享 82 = 206
    all_capacity = sum(unit.capacity for unit in demo_site.units if unit.deleted_at is None)
    assert all_capacity == DEMO_EXPECTED["capacity"] + DEMO_EXPECTED["shared_capacity_excluded"] == 206
    assert rate["capacity"] == all_capacity - DEMO_EXPECTED["shared_capacity_excluded"]


def test_leased_reserved_vacant_match_hand_calc(demo_site):
    rate = end_of_period_rate(demo_site, AS_OF)
    assert rate["leased"] == DEMO_EXPECTED["leased"] == 110
    assert rate["reserved"] == DEMO_EXPECTED["reserved"] == 5
    assert rate["vacant"] == DEMO_EXPECTED["vacant"] == 9
    assert rate["leased"] + rate["reserved"] + rate["vacant"] == rate["capacity"]


def test_rate_equals_manual_division(demo_site):
    rate = end_of_period_rate(demo_site, AS_OF)
    manual = Decimal(110) / Decimal(124)
    assert rate["rate"] == round_rate(manual) == 0.8871
    # 与「把共享空间算进分母」的错误口径明确不同
    wrong = round_rate(Decimal(110) / Decimal(206))
    assert wrong == 0.5340 and rate["rate"] != wrong, "把共享空间算进分母会得到 0.5340，本实现必须给出 0.8871"


def test_shared_space_rows_never_appear(demo_site):
    payload = build_payload(demo_site, AS_OF)
    floor_ids = {row["floor_id"] for row in payload["by_floor"]}
    # 4F 只有会议室/洽谈室/多功能厅/录音间
    assert "f4" not in floor_ids
    assert payload["caliber"]["shared_space_types"] == [
        "MEETING_ROOM",
        "NEGOTIATION_ROOM",
        "MULTI_FUNCTION_HALL",
        "RECORDING_BOOTH",
    ]
    type_keys = [row["space_type"] for row in payload["by_space_type"]]
    assert type_keys == ["PRIVATE_OFFICE", "OPEN_DESK"]
    capacity_sum = sum(row["capacity"] for row in payload["by_space_type"])
    assert capacity_sum == 124


def test_name_it_counts_shared_room_lease_as_zero(demo_site):
    """共享空间即便有 ACTIVE 租约（如多功能厅整体包场），也不产生任何已租工位。"""
    shared_units = {u.unit_id for u in demo_site.units if u.space_type.value in {
        "MEETING_ROOM", "NEGOTIATION_ROOM", "MULTI_FUNCTION_HALL", "RECORDING_BOOTH"
    }}
    shared_leases = [lease for lease in demo_site.leases if lease.unit_id in shared_units]
    assert len(shared_leases) == 2, "夹具里应存在 2 条共享空间的 ACTIVE 租约"
    total_shared_seats = sum(lease.seats for lease in shared_leases)
    assert total_shared_seats == 52
    rate = end_of_period_rate(demo_site, AS_OF)
    # 这 52 个工位既不在分子也不在分母
    assert rate["leased"] == 110 and rate["capacity"] == 124


def test_soft_deleted_unit_excluded(demo_site):
    rate = end_of_period_rate(demo_site, AS_OF)
    deleted = [u for u in demo_site.units if u.deleted_at is not None]
    assert [u.code for u in deleted] == ["P-6C"]
    # P-6C 有 ACTIVE 租约 6 工位，但软删除后不计入分母，也不计入分子
    assert rate["capacity"] == 124
    before_delete = end_of_period_rate(demo_site, deleted[0].deleted_at.replace(day=1))
    assert before_delete["capacity"] == 124


def test_zero_denominator_returns_null():
    assert safe_ratio(0, 0) is None
    assert safe_ratio(5, 0) is None


def test_round_rate_is_half_up():
    assert round_rate(Decimal("0.88885")) == 0.8889
    assert round_rate(Decimal("0.1") / Decimal("3")) == 0.0333
    assert round_rate(Decimal(1)) == 1.0


def test_api_endpoint_matches_library(client):
    response = client.get("/api/dash/occupancy", params={"site_id": DEMO_SITE_ID, "date": "2026-11-30"})
    assert response.status_code == 200
    body = response.json()
    assert body["ok"] is True
    summary = body["data"]["summary"]["end_of_period"]
    assert summary["capacity"] == 124
    assert summary["leased"] == 110
    assert summary["reserved"] == 5
    assert summary["vacant"] == 9
    assert summary["rate"] == 0.8871
    assert body["meta"]["caliber_version"] == "2026.11.1"
