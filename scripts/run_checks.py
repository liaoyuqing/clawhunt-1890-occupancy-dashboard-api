"""一键产出可粘贴的实测数字（行数、用例数、体积），避免手写。

用法：python scripts/run_checks.py
输出同时写入 reports/summary.json。
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REPORTS = ROOT / "reports"


def run(cmd: list[str]) -> tuple[int, str]:
    env = {**os.environ, "PYTHONIOENCODING": "utf-8", "PYTHONUTF8": "1"}
    proc = subprocess.run(
        cmd, cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace", env=env
    )
    return proc.returncode, (proc.stdout or "") + (proc.stderr or "")


def count_py_lines() -> dict:
    total = 0
    per_dir: dict[str, int] = {}
    for path in sorted(ROOT.rglob("*.py")):
        if any(part in {"__pycache__", ".venv"} for part in path.parts):
            continue
        rel = path.relative_to(ROOT).as_posix()
        lines = len(path.read_text(encoding="utf-8").splitlines())
        total += lines
        key = rel.split("/")[0]
        per_dir[key] = per_dir.get(key, 0) + lines
    return {"total_lines": total, "by_top_dir": per_dir}


def count_tests(text: str) -> dict:
    result_line = ""
    for line in text.splitlines():
        stripped = line.strip().strip("=").strip()
        if ("passed" in stripped or "failed" in stripped) and not stripped.startswith("warnings.warn"):
            if stripped and stripped[0].isdigit() or "passed" in stripped:
                result_line = stripped
    cases = 0
    for path in sorted((ROOT / "tests").glob("test_*.py")):
        cases += path.read_text(encoding="utf-8").count("def test_")
    parametrized = 0
    for path in sorted((ROOT / "tests").glob("test_*.py")):
        text_body = path.read_text(encoding="utf-8")
        parametrized += text_body.count("@pytest.mark.parametrize(")
    return {
        "test_functions": cases,
        "parametrize_decorators": parametrized,
        "runtime_reported": result_line,
    }


def main() -> int:
    REPORTS.mkdir(exist_ok=True)
    code, pytest_out = run([sys.executable, "-m", "pytest", "-v", "--tb=short"])
    (REPORTS / "pytest.log").write_text(pytest_out, encoding="utf-8")

    code_import, import_out = run([sys.executable, "-c", "import app.main; print('import ok')"])
    (REPORTS / "import-check.log").write_text(import_out, encoding="utf-8")

    code_compile, compile_out = run([sys.executable, "-m", "compileall", "-q", "app", "scripts"])
    (REPORTS / "compileall.log").write_text(compile_out or "compileall: no syntax errors\n", encoding="utf-8")

    payload_code, payload_out = run([sys.executable, "scripts/dump_payload.py"])
    (REPORTS / "payload.json").write_text(payload_out, encoding="utf-8")

    files = sorted(p.relative_to(ROOT).as_posix() for p in ROOT.rglob("*") if p.is_file() and "__pycache__" not in p.parts)
    summary = {
        "pytest_exit": code,
        **count_tests(pytest_out),
        "python_source_lines": count_py_lines(),
        "import_exit": code_import,
        "compileall_exit": code_compile,
        "payload_exit": payload_code,
        "payload_bytes": len(payload_out.encode("utf-8")),
        "tracked_file_count": len(files),
        "files": files,
    }
    (REPORTS / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0 if code == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
