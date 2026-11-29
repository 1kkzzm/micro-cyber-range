"""Đọc YAML/JSON -> Topology (pydantic) -> validate ngữ nghĩa."""

from __future__ import annotations

import json
from pathlib import Path

import yaml
from pydantic import ValidationError

from ..exceptions import TopologyValidationError
from .schema import Topology
from .validator import validate_assets, validate_semantics


def parse_topology(text: str, *, fmt: str = "yaml", base_dir: Path | None = None) -> Topology:
    """Parse chuỗi YAML/JSON thành Topology đã validate đầy đủ.

    Raises:
        TopologyValidationError: gom TẤT CẢ lỗi (cú pháp + schema + ngữ nghĩa)
        để instructor sửa một lần, thay vì sửa từng lỗi một.
    """
    try:
        raw = yaml.safe_load(text) if fmt == "yaml" else json.loads(text)
    except (yaml.YAMLError, json.JSONDecodeError, RecursionError) as exc:
        raise TopologyValidationError([f"Lỗi cú pháp {fmt.upper()}: {exc}"]) from exc

    if not isinstance(raw, dict):
        raise TopologyValidationError(["File topology phải là một object ở cấp gốc"])

    try:
        topo = Topology.model_validate(raw)
    except ValidationError as exc:
        errors = [f"{'.'.join(str(p) for p in e['loc'])}: {e['msg']}" for e in exc.errors()]
        raise TopologyValidationError(errors) from exc

    errors = validate_semantics(topo)
    if base_dir is not None:
        errors.extend(validate_assets(topo, base_dir))
    if errors:
        raise TopologyValidationError(errors)
    return topo


def load_topology(path: str | Path) -> Topology:
    path = Path(path)
    fmt = "json" if path.suffix == ".json" else "yaml"
    return parse_topology(path.read_text(encoding="utf-8"), fmt=fmt, base_dir=path.parent)
