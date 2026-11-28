"""FastAPI 应用入口。

运行：uvicorn app.main:app --port 8000
"""

from __future__ import annotations

import os
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from starlette.exceptions import HTTPException as StarletteHTTPException

from app import __version__
from app.api.deps import set_space_repo
from app.api.occupancy import router as dashboard_router
from app.adapters.fixture_repo import FixtureSpaceRepository
from app.core.envelope import fail, new_request_id
from app.metrics import catalog


@asynccontextmanager
async def lifespan(app: FastAPI):
    dataset = os.environ.get("OCCUPANCY_DATASET", "site_demo")
    set_space_repo(FixtureSpaceRepository(dataset))
    yield


app = FastAPI(
    title="会员空间平台 · 管理驾驶舱出租率聚合服务",
    version=__version__,
    description=(
        "按工位口径统计出租率：已租工位 ÷ 可租工位，会议室/洽谈室/多功能厅/录音间等共享空间不计入分母。"
        "所有指标由口径库统一注册，驾驶舱与业务员工作台共用同一 code。"
    ),
    lifespan=lifespan,
)


@app.middleware("http")
async def attach_request_id(request: Request, call_next):
    request.state.request_id = request.headers.get("X-Request-Id") or new_request_id()
    response = await call_next(request)
    response.headers["X-Request-Id"] = request.state.request_id
    response.headers["X-Caliber-Version"] = os.environ.get("OCCUPANCY_CALIBER_HEADER", "2026.11.1")
    return response


@app.exception_handler(StarletteHTTPException)
async def http_exception_handler(request: Request, exc: StarletteHTTPException):
    detail = exc.detail
    if isinstance(detail, dict):
        code = detail.get("code", "http_error")
        message = detail.get("message", str(detail))
        extra = {k: v for k, v in detail.items() if k not in {"code", "message"}}
    else:
        code = "http_error"
        message = str(detail)
        extra = None
    return fail(code, message, detail=extra, status=exc.status_code)


@app.exception_handler(RequestValidationError)
async def validation_handler(request: Request, exc: RequestValidationError):
    return fail("validation_error", "请求参数校验失败", detail=exc.errors(), status=422)


@app.get("/healthz", tags=["ops"], summary="健康检查")
def healthz():
    return {"ok": True, "version": __version__, "metrics": len(catalog())}


app.include_router(dashboard_router)
