"""测试夹具：数据集、仓库、FastAPI 客户端。"""

from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.adapters.fixture_repo import FixtureSpaceRepository, InMemorySpaceRepository, load_snapshot  # noqa: E402
from app.api.deps import get_cache, get_space_repo, set_space_repo  # noqa: E402
from app.core.cache import TTLCache  # noqa: E402
from app.main import app  # noqa: E402

DEMO_SITE_ID = "0b1f2c3d-0000-4000-8000-000000000001"
BOUNDARY_SITE_ID = "0b1f2c3d-0000-4000-8000-000000000002"
AS_OF = date(2026, 11, 30)
BOUNDARY_AS_OF = date(2026, 11, 30)

#: 演示数据手工计算基准（见 tests/README-handcalc.md 的算式）
DEMO_EXPECTED = {
    "capacity": 124,
    "leased": 110,
    "reserved": 5,
    "vacant": 9,
    "shared_capacity_excluded": 82,
}
DEMO_FLOOR_EXPECTED = {
    "f2": {"capacity": 42, "leased": 34, "reserved": 5, "vacant": 3},
    "f3": {"capacity": 38, "leased": 34, "reserved": 0, "vacant": 4},
    "f5": {"capacity": 34, "leased": 34, "reserved": 0, "vacant": 0},
    "f6": {"capacity": 10, "leased": 8, "reserved": 0, "vacant": 2},
}


@pytest.fixture()
def demo_repo() -> InMemorySpaceRepository:
    return InMemorySpaceRepository(load_snapshot(ROOT / "data" / "site_demo.json"))


@pytest.fixture()
def boundary_repo() -> InMemorySpaceRepository:
    return InMemorySpaceRepository(load_snapshot(ROOT / "data" / "boundary_site.json"))


@pytest.fixture()
def demo_site(demo_repo):
    return demo_repo.get_site(DEMO_SITE_ID)


@pytest.fixture()
def boundary_site(boundary_repo):
    return boundary_repo.get_site(BOUNDARY_SITE_ID)


@pytest.fixture()
def client(demo_repo):
    set_space_repo(demo_repo)
    cache = TTLCache(ttl=60)
    app.dependency_overrides[get_space_repo] = lambda: demo_repo
    app.dependency_overrides[get_cache] = lambda: cache
    with TestClient(app) as test_client:
        test_client.headers.update({"X-Dash-Actor": "actor-demo", "X-Dash-Role": "dash_read"})
        yield test_client
    app.dependency_overrides.clear()
    set_space_repo(FixtureSpaceRepository("site_demo"))
