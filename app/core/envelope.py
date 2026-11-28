"""统一响应信封。

成功：{"ok": true, "data": ..., "meta": {"request_id","caliber_version","elapsed_ms","cache"}}
失败：{"ok": false, "error": {"code","message","detail"}, "meta": {...}}
前端只认 ok 字段，不用区分 HTTP 状态以外的分支。
"""

from __future__ import annotations

import time
import uuid
from contextlib import contextmanager
from typing import Any, Iterator

from fastapi import Request
from fastapi.responses import JSONResponse


def new_request_id() -> str:
    return f"req_{uuid.uuid4().hex[:20]}"


def ok(data: Any, *, meta: dict | None = None) -> dict:
    return {"ok": True, "data": data, "meta": meta or {}}


def fail(code: str, message: str, *, detail: Any = None, status: int = 400) -> JSONResponse:
    body = {
        "ok": False,
        "error": {"code": code, "message": message, "detail": detail},
        "meta": {},
    }
    return JSONResponse(status_code=status, content=body)


@contextmanager
def timer() -> Iterator[dict]:
    box: dict[str, Any] = {}
    started = time.perf_counter()
    try:
        yield box
    finally:
        box["elapsed_ms"] = round((time.perf_counter() - started) * 1000, 2)


def request_meta(request: Request, **extra: Any) -> dict:
    meta = {
        "request_id": getattr(request.state, "request_id", None) or new_request_id(),
        "path": request.url.path,
    }
    meta.update({k: v for k, v in extra.items() if v is not None})
    return meta
