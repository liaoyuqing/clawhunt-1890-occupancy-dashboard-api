"""把 GET /api/dash/occupancy 的完整响应用 TestClient 打出来，作为可核验的样例输出。

用法：python scripts/dump_payload.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402

SITE_ID = "0b1f2c3d-0000-4000-8000-000000000001"


def main() -> int:
    with TestClient(app) as client:
        response = client.get(
            "/api/dash/occupancy",
            params={"site_id": SITE_ID, "date": "2026-11-30"},
            headers={"X-Dash-Actor": "actor-demo", "X-Dash-Role": "dash_read"},
        )
    print(json.dumps(response.json(), ensure_ascii=False, indent=2))
    return 0 if response.status_code == 200 else 1


if __name__ == "__main__":
    raise SystemExit(main())
