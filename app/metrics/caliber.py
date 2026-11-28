"""口径库常量：所有驾驶舱面板与业务员工作台共用同一套编码与定义。

口径版本号随「分子/分母定义发生变化」而递增，接口返回体与缓存键都带上它，
两处面板据此判断是否同一口径。
"""

from __future__ import annotations

from app.models.space import SpaceType

CALIBER_VERSION = "2026.11.1"

#: 计入可租工位（分母）的空间类型
RENTABLE_SPACE_TYPES: tuple[SpaceType, ...] = (
    SpaceType.PRIVATE_OFFICE,
    SpaceType.OPEN_DESK,
)

#: 共享空间：不计入分母，也不出现在楼层/类型拆分里
SHARED_SPACE_TYPES: tuple[SpaceType, ...] = (
    SpaceType.MEETING_ROOM,
    SpaceType.NEGOTIATION_ROOM,
    SpaceType.MULTI_FUNCTION_HALL,
    SpaceType.RECORDING_BOOTH,
)

SPACE_TYPE_LABELS = {
    SpaceType.PRIVATE_OFFICE: "独立办公室",
    SpaceType.OPEN_DESK: "开放工位区",
    SpaceType.MEETING_ROOM: "会议室",
    SpaceType.NEGOTIATION_ROOM: "洽谈室",
    SpaceType.MULTI_FUNCTION_HALL: "多功能厅",
    SpaceType.RECORDING_BOOTH: "录音间",
}

#: 出租率保留 4 位小数，四舍五入（ROUND_HALF_UP）
RATE_PLACES = 4

#: 到期分桶窗口（天）
EXPIRY_WINDOWS: tuple[int, ...] = (30, 60, 90)

#: 趋势窗口（月）
TREND_MONTHS = 12

#: 续约率回看窗口（天）
RENEWAL_LOOKBACK_DAYS = 365

DEFINITION_TEXT = "按工位口径：已租工位 ÷ 可租工位，共享空间不计入分母"
CAPACITY_UNIT = "seat"
MONTH_AVERAGE_METHOD = "当月各日已租工位之和 ÷ 当月各日可租工位之和（按日加权）"


def is_rentable(space_type: SpaceType) -> bool:
    return space_type in RENTABLE_SPACE_TYPES
