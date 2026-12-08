"""Xuất OpenAPI 3.1 (JSON/YAML) và bản 3.0.3 (YAML) từ code FastAPI.

    uv run python scripts/export_openapi.py

CI chạy script này và fail nếu file trong repo khác với code (spec luôn đồng bộ).
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
os.environ.setdefault("CR_ENV", "test")
os.environ.setdefault("CR_DATABASE_URL", "sqlite+aiosqlite:///:memory:")

from app.main import app  # noqa: E402


def as_openapi_30(value):
    # ponytail: convert the schema forms used here; use a full converter if the API needs more 3.1 keywords.
    if isinstance(value, list):
        return [as_openapi_30(item) for item in value]
    if not isinstance(value, dict):
        return value
    if value == {"type": "null"}:
        return {"type": "string", "nullable": True, "enum": [None]}
    result = {key: as_openapi_30(item) for key, item in value.items()}
    if (
        result.get("type") == "string"
        and result.get("contentMediaType") == "application/octet-stream"
    ):
        result.pop("contentMediaType")
        result["format"] = "binary"
    return result


out_dir = ROOT / "docs" / "api"
out_dir.mkdir(parents=True, exist_ok=True)
spec = app.openapi()
compat = as_openapi_30(spec)
compat["openapi"] = "3.0.3"
artifacts = {
    "openapi.json": json.dumps(spec, indent=2, ensure_ascii=False) + "\n",
    "openapi.yaml": yaml.safe_dump(spec, allow_unicode=True, sort_keys=False, width=100),
    "openapi-3.0.yaml": yaml.safe_dump(compat, allow_unicode=True, sort_keys=False),
}
for filename, content in artifacts.items():
    (out_dir / filename).write_text(content, encoding="utf-8", newline="\n")
paths = spec["paths"]
n_ops = sum(len(v) for v in paths.values())
print(f"OpenAPI {spec['openapi']} + 3.0.3: {len(paths)} paths, {n_ops} operations -> {out_dir}")
