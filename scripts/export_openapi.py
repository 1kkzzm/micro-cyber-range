"""Xuất hợp đồng FastAPI 3.1 và bản OpenAPI 3.0 dùng khi nộp đồ án."""

from __future__ import annotations

import json
import os
import sys
from copy import deepcopy
from pathlib import Path

import yaml
from openapi_spec_validator import validate

ROOT = Path(__file__).resolve().parents[1]


def schema_30(schema: dict) -> dict:
    """Chuyển các cấu trúc JSON Schema mà FastAPI dùng nhưng OAS 3.0 không có."""
    if schema.get("type") == "null":
        return {**schema, "type": "string", "nullable": True, "enum": [None]}
    schema = dict(schema)
    if schema.get("contentMediaType") == "application/octet-stream":
        del schema["contentMediaType"]
        schema["format"] = "binary"
    if "$ref" in schema and len(schema) > 1:
        schema["allOf"] = [{"$ref": schema.pop("$ref")}]
    if "properties" in schema:
        schema["properties"] = {k: schema_30(v) for k, v in schema["properties"].items()}
    for key in ("items", "additionalProperties", "not"):
        if isinstance(schema.get(key), dict):
            schema[key] = schema_30(schema[key])
    for key in ("allOf", "anyOf", "oneOf"):
        if key in schema:
            schema[key] = [schema_30(v) for v in schema[key]]
    return schema


def openapi_30(original: dict) -> dict:
    spec = deepcopy(original)
    spec["openapi"] = "3.0.3"
    schemas = spec["components"]["schemas"]
    spec["components"]["schemas"] = {name: schema_30(value) for name, value in schemas.items()}

    def convert_inline(value):
        if isinstance(value, dict):
            for key, child in value.items():
                if key == "schema":
                    value[key] = schema_30(child)
                elif key not in {"example", "examples"}:
                    convert_inline(child)
        elif isinstance(value, list):
            for child in value:
                convert_inline(child)

    convert_inline(spec["paths"])
    validate(spec)
    return spec


def main() -> None:
    sys.path.insert(0, str(ROOT / "backend"))
    os.environ.setdefault("CR_ENV", "test")
    os.environ.setdefault("CR_DATABASE_URL", "sqlite+aiosqlite:///:memory:")
    from app.main import app

    spec = app.openapi()
    compatible = openapi_30(spec)
    out = ROOT / "docs/api"
    out.mkdir(parents=True, exist_ok=True)
    (out / "openapi.json").write_text(
        json.dumps(spec, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    for name, doc in [("openapi.yaml", spec), ("openapi-3.0.yaml", compatible)]:
        (out / name).write_text(
            yaml.safe_dump(doc, allow_unicode=True, sort_keys=False, width=100), encoding="utf-8"
        )
    print(
        f"OpenAPI {spec['openapi']} / {compatible['openapi']}: {len(spec['paths'])} paths -> {out}"
    )


if __name__ == "__main__":
    main()
