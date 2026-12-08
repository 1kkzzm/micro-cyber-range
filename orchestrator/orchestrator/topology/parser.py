"""Đọc YAML/JSON -> Topology (pydantic) -> validate ngữ nghĩa."""

from __future__ import annotations

import json
from pathlib import Path

import yaml
from pydantic import ValidationError

from ..exceptions import TopologyValidationError
from .schema import Topology
from .validator import validate_assets, validate_semantics

MAX_YAML_EXPANDED_NODES = 20_000
MAX_YAML_ALIASES = 128


def _check_dag_size(root: yaml.Node | None) -> None:
    """Reject cyclic anchors or exponential YAML alias expansion in O(V+E) before construction."""
    if root is None:
        return
    memo: dict[int, int] = {}
    visiting: set[int] = set()
    stack: list[tuple[yaml.Node, bool]] = [(root, False)]
    while stack:
        node, expanded = stack.pop()
        nid = id(node)
        if nid in memo:
            continue
        if expanded:
            visiting.discard(nid)
            if isinstance(node, yaml.SequenceNode):
                size = 1 + sum(memo[id(child)] for child in node.value)
            elif isinstance(node, yaml.MappingNode):
                size = 1 + sum(memo[id(k)] + memo[id(v)] for k, v in node.value)
            else:
                size = 1
            if size > MAX_YAML_EXPANDED_NODES:
                raise yaml.YAMLError("YAML vượt quá kích thước mở rộng cho phép")
            memo[nid] = size
        else:
            if nid in visiting:
                raise yaml.YAMLError("YAML chứa vòng lặp alias")
            visiting.add(nid)
            stack.append((node, True))
            if isinstance(node, yaml.SequenceNode):
                stack.extend((child, False) for child in node.value)
            elif isinstance(node, yaml.MappingNode):
                for k, v in node.value:
                    stack.append((k, False))
                    stack.append((v, False))


class _BoundedSafeLoader(yaml.SafeLoader):
    """SafeLoader enforcing bounded alias count and non-exponential DAG size."""

    def __init__(self, stream):
        super().__init__(stream)
        self._alias_count = 0

    def compose_node(self, parent, index):
        if self.check_event(yaml.AliasEvent):
            self._alias_count += 1
            if self._alias_count > MAX_YAML_ALIASES:
                raise yaml.YAMLError("Quá nhiều YAML alias")
        return super().compose_node(parent, index)

    def compose_document(self):
        root = super().compose_document()
        _check_dag_size(root)
        return root


def _safe_load_bounded(text: str):
    loader = _BoundedSafeLoader(text)
    try:
        return loader.get_single_data()
    finally:
        loader.dispose()


def parse_topology(text: str, *, fmt: str = "yaml", base_dir: Path | None = None) -> Topology:
    """Parse chuỗi YAML/JSON thành Topology đã validate đầy đủ.

    Raises:
        TopologyValidationError: gom TẤT CẢ lỗi (cú pháp + schema + ngữ nghĩa)
        để instructor sửa một lần, thay vì sửa từng lỗi một.
    """
    try:
        raw = _safe_load_bounded(text) if fmt == "yaml" else json.loads(text)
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
