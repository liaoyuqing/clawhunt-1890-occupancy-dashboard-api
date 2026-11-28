"""GET /api/dash/occupancy 与口径目录接口。"""

from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query, Request

from app.adapters.ports import SiteNotFound
from app.api.deps import get_cache, get_space_repo, parse_date
from app.core.cache import TTLCache
from app.core.envelope import ok, request_meta, timer
from app.core.permissions import Actor, occupancy_reader
from app.metrics import catalog
from app.metrics.caliber import (
    CALIBER_VERSION,
    CAPACITY_UNIT,
    DEFINITION_TEXT,
    MONTH_AVERAGE_METHOD,
    SHARED_SPACE_TYPES,
    SPACE_TYPE_LABELS,
)
from app.metrics.occupancy import build_payload

router = APIRouter(prefix="/api/dash", tags=["dashboard"])


@router.get(
    "/occupancy",
    summary="出租率面板聚合数据（按工位口径）",
    response_description="统一信封包裹的出租率面板数据",
)
def get_occupancy(
    request: Request,
    site_id: str = Query(..., description="站点 UUID"),
    day: date = Depends(parse_date),
    actor: Actor = Depends(occupancy_reader),
    repo=Depends(get_space_repo),
    cache: TTLCache = Depends(get_cache),
):
    site = repo.get_site(site_id)
    if site is None:
        raise HTTPException(status_code=404, detail={"code": "site_not_found", "message": f"站点不存在：{site_id}"})

    cache_key = cache.key("occupancy", CALIBER_VERSION, site_id, day.isoformat())
    with timer() as box:
        payload, cache_state = cache.get_or_set(cache_key, lambda: build_payload(site, day))
    return ok(
        payload,
        meta=request_meta(
            request,
            caliber_version=CALIBER_VERSION,
            capacity_unit=CAPACITY_UNIT,
            cache=cache_state,
            elapsed_ms=box.get("elapsed_ms"),
            actor=actor.subject,
        ),
    )


@router.get("/occupancy/caliber", summary="出租率口径目录（驾驶舱与业务员工作台共用）")
def get_caliber(request: Request, actor: Actor = Depends(occupancy_reader)):
    return ok(
        {
            "caliber_version": CALIBER_VERSION,
            "definition": DEFINITION_TEXT,
            "capacity_unit": CAPACITY_UNIT,
            "month_average_method": MONTH_AVERAGE_METHOD,
            "shared_space_types": [t.value for t in SHARED_SPACE_TYPES],
            "excluded_from_denominator": [SPACE_TYPE_LABELS[t] for t in SHARED_SPACE_TYPES],
            "metrics": catalog(),
        },
        meta=request_meta(request, caliber_version=CALIBER_VERSION, actor=actor.subject),
    )


@router.get("/occupancy/cache-stats", summary="缓存命中情况（运维排查用）")
def cache_stats(request: Request, cache: TTLCache = Depends(get_cache)):
    return ok(cache.stats(), meta=request_meta(request))
