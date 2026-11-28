"""依赖装配：仓库、缓存、日期解析统一在这里。"""

from __future__ import annotations

from datetime import date

from fastapi import Depends, Query

from app.adapters.fixture_repo import FixtureSpaceRepository
from app.core.cache import occupancy_cache


def get_space_repo() -> FixtureSpaceRepository:
    return _repo()


_repo_instance: FixtureSpaceRepository | None = None


def _repo() -> FixtureSpaceRepository:
    global _repo_instance
    if _repo_instance is None:
        _repo_instance = FixtureSpaceRepository()
    return _repo_instance


def set_space_repo(repo: FixtureSpaceRepository) -> None:
    """测试注入点：替换掉 JSON 夹具仓库。"""
    global _repo_instance
    _repo_instance = repo


def get_cache():
    return occupancy_cache


def parse_date(
    value: str | None = Query(default=None, alias="date", description="YYYY-MM-DD，缺省取服务器当日")
) -> date:
    from fastapi import HTTPException

    if value is None:
        return date.today()
    try:
        year, month, day = (int(part) for part in value.split("-"))
        return date(year, month, day)
    except (ValueError, TypeError) as exc:
        raise HTTPException(status_code=422, detail={"code": "invalid_date", "message": f"日期格式应为 YYYY-MM-DD：{value}"}) from exc
