"""导出 OpenAPI 3.1 片段到 docs/openapi.json 与 docs/openapi.yaml。

用法：python scripts/export_openapi.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.main import app  # noqa: E402


def main() -> int:
    schema = app.openapi()
    docs = ROOT / "docs"
    docs.mkdir(exist_ok=True)
    (docs / "openapi.json").write_text(json.dumps(schema, ensure_ascii=False, indent=2), encoding="utf-8")

    lines: list[str] = [
        "# 自动生成：python scripts/export_openapi.py",
        'openapi: "3.1.0"',
        "info:",
        f"  title: {schema['info']['title']}",
        f"  version: {schema['info']['version']}",
        "paths:",
    ]
    for path, ops in schema["paths"].items():
        lines.append(f"  {path}:")
        for method, op in ops.items():
            lines.append(f"    {method}:")
            lines.append(f"      summary: {op.get('summary', '')}")
            lines.append(f"      tags: {json.dumps(op.get('tags', []), ensure_ascii=False)}")
            params = op.get("parameters", [])
            if params:
                lines.append("      parameters:")
                for param in params:
                    lines.append(f"        - name: {param['name']}")
                    lines.append(f"          in: {param['in']}")
                    lines.append(f"          required: {str(param.get('required', False)).lower()}")
                    desc = (param.get("description") or "").replace("\n", " ")
                    if desc:
                        lines.append(f"          description: {desc}")
            lines.append("      responses:")
            for status, resp in op.get("responses", {}).items():
                lines.append(f'        "{status}":')
                lines.append(f"          description: {resp.get('description', '')}")
    (docs / "openapi.yaml").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"paths={len(schema['paths'])} schemas={len(schema.get('components', {}).get('schemas', {}))}")
    print("wrote docs/openapi.json docs/openapi.yaml")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
