"""OpenAPI 响应模型（与 app/metrics/occupancy.py 的返回结构一一对应）。"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class TotalsOut(BaseModel):
    capacity: int = Field(..., description="可租工位数（分母）")
    leased: int = Field(..., description="已租工位数")
    reserved: int = Field(..., description="预留工位数")
    vacant: int = Field(..., description="空置工位数")
    rate: float | None = Field(None, description="leased / capacity，四舍五入 4 位；分母为 0 时为 null")


class EndOfPeriodOut(TotalsOut):
    date: str
    unit: Literal["seat"] = "seat"


class MonthAverageOut(BaseModel):
    month: str = Field(..., description="YYYY-MM")
    days: int = Field(..., description="参与平均的天数（当月 1 日至 as_of，未来日期不计）")
    seat_days: int = Field(..., description="各日已租工位数之和")
    capacity_seat_days: int = Field(..., description="各日可租工位数之和")
    rate: float | None = None
    method: str


class SummaryOut(BaseModel):
    end_of_period: EndOfPeriodOut
    month_average: MonthAverageOut


class FloorRowOut(TotalsOut):
    floor_id: str
    floor_code: str
    floor_name: str
    level: int
    unit: Literal["seat"] = "seat"


class SpaceTypeRowOut(TotalsOut):
    space_type: str
    label: str
    unit: Literal["seat"] = "seat"


class ExpiryBucketOut(BaseModel):
    key: str = Field(..., description="桶标识，如 0-30")
    from_day: int
    to_day: int
    seats: int
    leases: int


class ExpiryOut(BaseModel):
    date: str
    unit: Literal["seat"] = "seat"
    buckets: list[ExpiryBucketOut]
    cumulative: dict[str, int] = Field(..., description="within_30 / within_60 / within_90 累计工位数")
    boundary_rule: str


class RenewalWindowOut(BaseModel):
    from_: str = Field(..., alias="from")
    to: str
    days: int

    model_config = {"populate_by_name": True}


class RenewalOut(BaseModel):
    window: dict
    expired_leases: int
    renewed_leases: int
    rate: float | None
    unit: Literal["lease"] = "lease"


class TrendPointOut(BaseModel):
    month: str
    days: int
    average_rate: float | None
    capacity: int


class CaliberOut(BaseModel):
    version: str
    definition: str
    capacity_unit: str
    shared_space_types: list[str]
    excluded_from_denominator: list[str]
    month_average_method: str


class OccupancyOut(BaseModel):
    site_id: str
    site_name: str
    as_of: str
    caliber: CaliberOut
    summary: SummaryOut
    by_floor: list[FloorRowOut]
    by_space_type: list[SpaceTypeRowOut]
    expiry: ExpiryOut
    renewal: RenewalOut
    trend: list[TrendPointOut]


class MetricSpecOut(BaseModel):
    code: str
    name: str
    unit: str
    description: str
    dependencies: list[str]
    version: str


class MetricCatalogOut(BaseModel):
    caliber_version: str
    items: list[MetricSpecOut]
