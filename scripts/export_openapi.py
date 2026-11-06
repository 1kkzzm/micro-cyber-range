"""Xuất OpenAPI spec từ code FastAPI -> docs/api/openapi.json + openapi.yaml.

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

out_dir = ROOT / "docs" / "api"
out_dir.mkdir(parents=True, exist_ok=True)
spec = app.openapi()
(out_dir / "openapi.json").write_text(json.dumps(spec, indent=2, ensure_ascii=False) + "\n")
(out_dir / "openapi.yaml").write_text(
    yaml.safe_dump(spec, allow_unicode=True, sort_keys=False, width=100)
)
paths = spec["paths"]
n_ops = sum(len(v) for v in paths.values())
print(f"OpenAPI {spec['openapi']}: {len(paths)} paths, {n_ops} operations -> {out_dir}")
