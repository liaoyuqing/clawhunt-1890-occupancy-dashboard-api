"""出租率聚合计算（口径库主实现）。

设计要点
--------
1. 所有指标都以「某一天(day)的站点快照」为唯一输入，纯函数、无副作用、可单独调用。
2. 每个可租单元每天必须满足 leased + reserved + vacant == capacity；
   该不变量由 unit_state_on() 构造保证，并被测试逐层复核（AC2）。
3. 共享空间（会议室/洽谈室/多功能厅/录音间）在取数阶段就被排除，
   既不计入分母，也不产生空置工位（AC1）。
4. 状态判定只用「租约覆盖区间 + 状态」，不依赖任何运行时时钟。
"""

from __future__ import annotations

from collections import defaultdict
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Iterable, Mapping, Sequence

from app.metrics.caliber import (
    CALIBER_VERSION,
    CAPACITY_UNIT,
    DEFINITION_TEXT,
    EXPIRY_WINDOWS,
    MONTH_AVERAGE_METHOD,
    RATE_PLACES,
    RENEWAL_LOOKBACK_DAYS,
    SHARED_SPACE_TYPES,
    SPACE_TYPE_LABELS,
    TREND_MONTHS,
    is_rentable,
)
from app.metrics.registry import metric
from app.models.space import (
    Lease,
    LeaseStatus,
    SiteSnapshot,
    SpaceType,
    Totals,
    Unit,
    UnitState,
)

#: 计入「已租」的租约状态（且区间必须覆盖 day）。
#: ENDED 也在这里：它表示「截至快照日已自然到期」，但在到期日之前那些天，
#: 这份租约当时确实在占用工位，历史月份的月均值/趋势必须算上它，
#: 否则回看趋势会系统性低估。TERMINATED（提前退租）不进这个集合。
LEASED_STATUSES = frozenset({LeaseStatus.ACTIVE, LeaseStatus.ENDED})
#: 计入「预留」的租约状态（且区间为 [reserved_on, start_date)，不含 start_date 当天）
RESERVED_STATUSES = frozenset({LeaseStatus.RESERVED})
#: 视为「已结束」、可参与续约率统计的状态
CLOSED_STATUSES = frozenset({LeaseStatus.ENDED, LeaseStatus.TERMINATED})

ONE_DAY = timedelta(days=1)


# --------------------------------------------------------------------------
# 基础工具
# --------------------------------------------------------------------------
def round_rate(value: float | Decimal, places: int = RATE_PLACES) -> float:
    """统一四舍五入（ROUND_HALF_UP），避免二进制浮点在 .00005 处抖动。"""
    quant = Decimal(1).scaleb(-places)
    return float(Decimal(str(value)).quantize(quant, rounding=ROUND_HALF_UP))


def safe_ratio(numerator: int, denominator: int, places: int = RATE_PLACES) -> float | None:
    """分母为 0 时返回 None，而不是 0 或 1，避免把「无数据」误报成「全空置」。"""
    if denominator <= 0:
        return None
    return round_rate(Decimal(numerator) / Decimal(denominator), places)


def rentable_units(site: SiteSnapshot, day: date) -> list[Unit]:
    """当日在册、且属于可租空间类型的单元（软删除与共享空间在此一次性排除）。"""
    out: list[Unit] = []
    for unit in site.units:
        if unit.deleted_at is not None and unit.deleted_at <= day:
            continue
        if not is_rentable(unit.space_type):
            continue
        if unit.capacity <= 0:
            continue
        out.append(unit)
    return out


def is_shared(unit: Unit) -> bool:
    return unit.space_type in SHARED_SPACE_TYPES


# --------------------------------------------------------------------------
# 单元级状态（AC2 的原子保证）
# --------------------------------------------------------------------------
def effective_status(lease: Lease, day: date) -> LeaseStatus:
    """把「预留」按时间推进成「已租」。

    RESERVED 只是签约时的瞬时标记：到了 start_date 当天租约就真的生效了，
    不需要等上游把它改成 ACTIVE。否则预留转已租那一天会出现
    「既不是已租也不是预留」的空窗，把工位凭空算成空置。
    """
    if lease.status is LeaseStatus.RESERVED and day >= lease.start_date:
        return LeaseStatus.ACTIVE
    return lease.status


def lease_covers(lease: Lease, day: date) -> bool:
    """租约是否在 day 当天生效（闭区间 [start_date, end_date]）。"""
    return lease.start_date <= day <= lease.end_date


def lease_reserved_on(lease: Lease, day: date) -> bool:
    """预留区间为 [reserved_on 或 start_date, start_date)，start_date 当天已转为已租。"""
    if lease.status not in RESERVED_STATUSES:
        return False
    begin = lease.reserved_on or lease.start_date
    return begin <= day < lease.start_date


def unit_state_on(unit: Unit, leases: Iterable[Lease], day: date) -> UnitState:
    """计算单元在 day 的工位状态，并强制三态之和等于 capacity。

    超出容量的租约（脏数据）直接抛错而不是静默截断——静默截断会让
    「已租 + 预留 + 空置 == 可租」这条不变量在账面上成立、实际上失真。
    """
    leased = 0
    reserved = 0
    for lease in leases:
        if lease.unit_id != unit.unit_id:
            continue
        if effective_status(lease, day) in LEASED_STATUSES and lease_covers(lease, day):
            leased += lease.seats
        elif lease_reserved_on(lease, day):
            reserved += lease.seats
    total = leased + reserved
    if total > unit.capacity:
        raise ValueError(
            f"unit {unit.code} over capacity on {day.isoformat()}: "
            f"leased={leased} reserved={reserved} capacity={unit.capacity}"
        )
    return UnitState(
        unit_id=unit.unit_id,
        unit_code=unit.code,
        floor_id=unit.floor_id,
        space_type=unit.space_type,
        capacity=unit.capacity,
        leased=leased,
        reserved=reserved,
        vacant=unit.capacity - total,
    )


def unit_states_on(site: SiteSnapshot, day: date) -> list[UnitState]:
    by_unit: dict[str, list[Lease]] = defaultdict(list)
    for lease in site.leases:
        by_unit[lease.unit_id].append(lease)
    return [unit_state_on(unit, by_unit.get(unit.unit_id, ()), day) for unit in rentable_units(site, day)]


def sum_states(states: Iterable[UnitState]) -> Totals:
    total = Totals()
    for state in states:
        total = total.add(
            Totals(
                capacity=state.capacity,
                leased=state.leased,
                reserved=state.reserved,
                vacant=state.vacant,
            )
        )
    return total


# --------------------------------------------------------------------------
# 口径：站点级出租率
# --------------------------------------------------------------------------
@metric(
    "DASH-OCC-001",
    "站点期末出租率",
    unit="ratio",
    description="as_of 当日已租工位 ÷ 可租工位；共享空间不计入分母；分母为 0 返回 null",
    dependencies=("S2-SPACE.unit", "S2-SPACE.lease"),
)
def end_of_period_rate(site: SiteSnapshot, day: date) -> dict:
    states = unit_states_on(site, day)
    totals = sum_states(states)
    return {
        "date": day.isoformat(),
        "capacity": totals.capacity,
        "leased": totals.leased,
        "reserved": totals.reserved,
        "vacant": totals.vacant,
        "rate": safe_ratio(totals.leased, totals.capacity),
        "unit": CAPACITY_UNIT,
    }


@metric(
    "DASH-OCC-002",
    "站点月均出租率",
    unit="ratio",
    description=MONTH_AVERAGE_METHOD + "；月末之后的日子不计入（未来不参与平均）",
    dependencies=("S2-SPACE.unit", "S2-SPACE.lease"),
)
def month_average_rate(site: SiteSnapshot, day: date) -> dict:
    first = day.replace(day=1)
    last = _month_end(first)
    end = min(last, day)
    leased_sum = 0
    capacity_sum = 0
    days = 0
    cursor = first
    while cursor <= end:
        totals = sum_states(unit_states_on(site, cursor))
        leased_sum += totals.leased
        capacity_sum += totals.capacity
        days += 1
        cursor += ONE_DAY
    return {
        "month": f"{first.year:04d}-{first.month:02d}",
        "days": days,
        "seat_days": leased_sum,
        "capacity_seat_days": capacity_sum,
        "rate": safe_ratio(leased_sum, capacity_sum),
        "method": MONTH_AVERAGE_METHOD,
    }


def _month_end(first: date) -> date:
    if first.month == 12:
        nxt = date(first.year + 1, 1, 1)
    else:
        nxt = date(first.year, first.month + 1, 1)
    return nxt - ONE_DAY


# --------------------------------------------------------------------------
# 口径：楼层 / 空间类型拆分（AC2 的聚合侧）
# --------------------------------------------------------------------------
@metric(
    "DASH-OCC-003",
    "按楼层拆分工位状态",
    unit="seat",
    description="逐层输出已租/预留/空置/可租，四者每天满足 leased+reserved+vacant==capacity；零可租面积的楼层不出现",
    dependencies=("S2-SPACE.floor", "S2-SPACE.unit", "S2-SPACE.lease"),
)
def floor_breakdown(site: SiteSnapshot, day: date) -> list[dict]:
    states = unit_states_on(site, day)
    buckets: dict[str, Totals] = defaultdict(Totals)
    for state in states:
        buckets[state.floor_id] = buckets[state.floor_id].add(
            Totals(state.capacity, state.leased, state.reserved, state.vacant)
        )
    floor_by_id = {floor.floor_id: floor for floor in site.floors}
    rows: list[dict] = []
    for floor_id, totals in buckets.items():
        if totals.capacity <= 0:
            continue
        floor = floor_by_id.get(floor_id)
        rows.append(
            {
                "floor_id": floor_id,
                "floor_code": floor.code if floor else floor_id,
                "floor_name": floor.name if floor else floor_id,
                "level": floor.level if floor else 0,
                "capacity": totals.capacity,
                "leased": totals.leased,
                "reserved": totals.reserved,
                "vacant": totals.vacant,
                "rate": safe_ratio(totals.leased, totals.capacity),
                "unit": CAPACITY_UNIT,
            }
        )
    rows.sort(key=lambda row: (row["level"], row["floor_code"]))
    return rows


@metric(
    "DASH-OCC-004",
    "按空间类型拆分工位状态",
    unit="seat",
    description="只输出独立办公室、开放工位区两类可租空间；共享空间不出现",
    dependencies=("S2-SPACE.unit", "S2-SPACE.lease"),
)
def space_type_breakdown(site: SiteSnapshot, day: date) -> list[dict]:
    states = unit_states_on(site, day)
    buckets: dict[SpaceType, Totals] = {t: Totals() for t in (SpaceType.PRIVATE_OFFICE, SpaceType.OPEN_DESK)}
    for state in states:
        buckets[state.space_type] = buckets[state.space_type].add(
            Totals(state.capacity, state.leased, state.reserved, state.vacant)
        )
    return [
        {
            "space_type": space_type.value,
            "label": SPACE_TYPE_LABELS[space_type],
            "capacity": totals.capacity,
            "leased": totals.leased,
            "reserved": totals.reserved,
            "vacant": totals.vacant,
            "rate": safe_ratio(totals.leased, totals.capacity),
            "unit": CAPACITY_UNIT,
        }
        for space_type, totals in buckets.items()
    ]


# --------------------------------------------------------------------------
# 口径：30 / 60 / 90 天到期分桶（AC3）
# --------------------------------------------------------------------------
@metric(
    "DASH-OCC-005",
    "到期工位数分桶",
    unit="seat",
    description="delta=(end_date-day).days；0<=delta<=30 / 31..60 / 61..90 三桶互斥，delta<0 与 delta>90 不入桶",
    dependencies=("S2-SPACE.lease",),
)
def expiry_buckets(site: SiteSnapshot, day: date) -> dict:
    bucket_edges = ((0, 30), (31, 60), (61, 90))
    seats = {f"{lo}-{hi}": 0 for lo, hi in bucket_edges}
    leases_count = {f"{lo}-{hi}": 0 for lo, hi in bucket_edges}
    rentable_ids = {unit.unit_id for unit in rentable_units(site, day)}
    ok_statuses = LEASED_STATUSES | RESERVED_STATUSES
    for lease in site.leases:
        if lease.unit_id not in rentable_ids or lease.status not in ok_statuses:
            continue
        delta = (lease.end_date - day).days
        for lo, hi in bucket_edges:
            if lo <= delta <= hi:
                key = f"{lo}-{hi}"
                seats[key] += lease.seats
                leases_count[key] += 1
                break
    within = {}
    for window in EXPIRY_WINDOWS:
        within[f"within_{window}"] = sum(
            seats[f"{lo}-{hi}"] for lo, hi in bucket_edges if lo <= window
        )
    return {
        "date": day.isoformat(),
        "unit": CAPACITY_UNIT,
        "buckets": [{"key": f"{lo}-{hi}", "from_day": lo, "to_day": hi, "seats": seats[f"{lo}-{hi}"], "leases": leases_count[f"{lo}-{hi}"]} for lo, hi in bucket_edges],
        "cumulative": within,
        "boundary_rule": "闭区间：第 30 天(delta=30) 归 0-30；第 31 天归 31-60；第 60 天归 31-60；第 61 天归 61-90；第 90 天归 61-90",
    }


# --------------------------------------------------------------------------
# 口径：续约率
# --------------------------------------------------------------------------
@metric(
    "DASH-OCC-006",
    "续约率",
    unit="ratio",
    description="回看 365 天内已到期租约中，被同单元后续租约接续的比例；到期数为 0 返回 null",
    dependencies=("S2-SPACE.lease",),
)
def renewal_rate(site: SiteSnapshot, day: date) -> dict:
    window_start = day - timedelta(days=RENEWAL_LOOKBACK_DAYS)
    successors: dict[str, list[Lease]] = defaultdict(list)
    for lease in site.leases:
        if lease.renewal_of:
            successors[lease.renewal_of].append(lease)

    expired: list[Lease] = []
    for lease in site.leases:
        if lease.status not in CLOSED_STATUSES and lease.status not in LEASED_STATUSES:
            continue
        if lease.end_date >= day or lease.end_date < window_start:
            continue
        expired.append(lease)

    renewed: list[Lease] = []
    for lease in expired:
        for nxt in successors.get(lease.lease_id, ()):
            if nxt.start_date <= lease.end_date + ONE_DAY:
                renewed.append(lease)
                break

    return {
        "window": {"from": window_start.isoformat(), "to": day.isoformat(), "days": RENEWAL_LOOKBACK_DAYS},
        "expired_leases": len(expired),
        "renewed_leases": len(renewed),
        "rate": safe_ratio(len(renewed), len(expired)),
        "unit": "lease",
    }


# --------------------------------------------------------------------------
# 口径：近 12 个月趋势
# --------------------------------------------------------------------------
@metric(
    "DASH-OCC-007",
    "近 12 个月出租率趋势",
    unit="ratio",
    description="以 as_of 所在月为最后一个月，向前取 12 个自然月；每月值 = 该月各日已租工位之和 ÷ 各日可租工位之和",
    dependencies=("S2-SPACE.unit", "S2-SPACE.lease"),
)
def occupancy_trend(site: SiteSnapshot, day: date) -> list[dict]:
    months = _last_n_months(day, TREND_MONTHS)
    series: list[dict] = []
    for month_first in months:
        leased_sum = 0
        capacity_sum = 0
        days = 0
        cursor = month_first
        end = min(_month_end(month_first), day)
        while cursor <= end:
            totals = sum_states(unit_states_on(site, cursor))
            leased_sum += totals.leased
            capacity_sum += totals.capacity
            days += 1
            cursor += ONE_DAY
        series.append(
            {
                "month": f"{month_first.year:04d}-{month_first.month:02d}",
                "days": days,
                "average_rate": safe_ratio(leased_sum, capacity_sum),
                "capacity": capacity_sum // days if days else 0,
            }
        )
    return series


def _last_n_months(day: date, count: int) -> list[date]:
    months: list[date] = []
    year, month = day.year, day.month
    for _ in range(count):
        months.append(date(year, month, 1))
        month -= 1
        if month == 0:
            year -= 1
            month = 12
    return list(reversed(months))


# --------------------------------------------------------------------------
# 组装完整面板载荷
# --------------------------------------------------------------------------
def build_payload(site: SiteSnapshot, day: date) -> dict:
    """一次装配驾驶舱出租率面板所需的全部指标。"""
    end = end_of_period_rate(site, day)
    return {
        "site_id": site.site_id,
        "site_name": site.name,
        "as_of": day.isoformat(),
        "caliber": {
            "version": CALIBER_VERSION,
            "definition": DEFINITION_TEXT,
            "capacity_unit": CAPACITY_UNIT,
            "shared_space_types": [t.value for t in SHARED_SPACE_TYPES],
            "excluded_from_denominator": [SPACE_TYPE_LABELS[t] for t in SHARED_SPACE_TYPES],
            "month_average_method": MONTH_AVERAGE_METHOD,
        },
        "summary": {
            "end_of_period": end,
            "month_average": month_average_rate(site, day),
        },
        "by_floor": floor_breakdown(site, day),
        "by_space_type": space_type_breakdown(site, day),
        "expiry": expiry_buckets(site, day),
        "renewal": renewal_rate(site, day),
        "trend": occupancy_trend(site, day),
    }


def assert_totals_balanced(rows: Sequence[Mapping[str, object]], label: str) -> None:
    """自检用：任意一行都必须满足 leased + reserved + vacant == capacity。"""
    for row in rows:
        capacity = int(row["capacity"])  # type: ignore[arg-type]
        total = int(row["leased"]) + int(row["reserved"]) + int(row["vacant"])  # type: ignore[arg-type]
        if capacity != total:
            raise AssertionError(f"{label}: {capacity} != {total} in {dict(row)}")
