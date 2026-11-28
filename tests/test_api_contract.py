"""接口契约测试：信封、权限、缓存、错误码、只读保证。"""

from __future__ import annotations

import pytest

from tests.conftest import DEMO_SITE_ID


def test_success_envelope_shape(client):
    response = client.get("/api/dash/occupancy", params={"site_id": DEMO_SITE_ID, "date": "2026-11-30"})
    assert response.status_code == 200
    body = response.json()
    assert set(body) == {"ok", "data", "meta"}
    assert body["ok"] is True
    assert body["meta"]["request_id"].startswith("req_")
    assert response.headers["X-Request-Id"] == body["meta"]["request_id"]


def test_missing_actor_returns_401_with_envelope(client):
    response = client.get(
        "/api/dash/occupancy",
        params={"site_id": DEMO_SITE_ID, "date": "2026-11-30"},
        headers={"X-Dash-Actor": "", "X-Dash-Role": ""},
    )
    assert response.status_code == 401
    body = response.json()
    assert body["ok"] is False
    assert body["error"]["code"] == "missing_actor"


def test_role_not_in_allowlist_returns_403(client):
    response = client.get(
        "/api/dash/occupancy",
        params={"site_id": DEMO_SITE_ID, "date": "2026-11-30"},
        headers={"X-Dash-Role": "visitor"},
    )
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "role_not_allowed"


def test_unknown_site_returns_404(client):
    response = client.get("/api/dash/occupancy", params={"site_id": "not-a-site", "date": "2026-11-30"})
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "site_not_found"


def test_bad_date_returns_422(client):
    response = client.get("/api/dash/occupancy", params={"site_id": DEMO_SITE_ID, "date": "2026-13-45"})
    assert response.status_code == 422
    assert response.json()["ok"] is False


def test_missing_site_id_returns_422(client):
    response = client.get("/api/dash/occupancy", params={"date": "2026-11-30"})
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"


def test_cache_hit_on_second_call(client):
    params = {"site_id": DEMO_SITE_ID, "date": "2026-11-30"}
    first = client.get("/api/dash/occupancy", params=params).json()
    second = client.get("/api/dash/occupancy", params=params).json()
    assert first["meta"]["cache"] == "miss"
    assert second["meta"]["cache"] == "hit"
    assert first["data"] == second["data"]


def test_cache_key_separates_dates(client):
    a = client.get("/api/dash/occupancy", params={"site_id": DEMO_SITE_ID, "date": "2026-11-30"}).json()
    b = client.get("/api/dash/occupancy", params={"site_id": DEMO_SITE_ID, "date": "2026-11-29"}).json()
    assert a["meta"]["cache"] == "miss" and b["meta"]["cache"] == "miss"
    assert a["data"]["summary"]["end_of_period"]["date"] != b["data"]["summary"]["end_of_period"]["date"]


def test_caliber_catalog_lists_metrics(client):
    response = client.get("/api/dash/occupancy/caliber")
    assert response.status_code == 200
    data = response.json()["data"]
    assert data["caliber_version"] == "2026.11.1"
    assert len(data["metrics"]) == 7
    assert data["excluded_from_denominator"] == ["会议室", "洽谈室", "多功能厅", "录音间"]


def test_healthz_and_openapi(client):
    assert client.get("/healthz").json()["ok"] is True
    schema = client.get("/openapi.json").json()
    assert "/api/dash/occupancy" in schema["paths"]
    params = {p["name"] for p in schema["paths"]["/api/dash/occupancy"]["get"]["parameters"]}
    assert {"site_id", "date"} <= params


def test_endpoint_is_read_only(client):
    """接口只注册了 GET，没有任何写方法——这是「只读 S2-SPACE / S2-CRM」的可执行证据。"""
    schema = client.get("/openapi.json").json()
    methods = set(schema["paths"]["/api/dash/occupancy"].keys())
    assert methods == {"get"}
    for path, ops in schema["paths"].items():
        if path.startswith("/api/dash"):
            assert set(ops.keys()) <= {"get"}, path
