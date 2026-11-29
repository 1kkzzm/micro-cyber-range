"""Nghiệp vụ Scenario: import YAML, đồng bộ challenges, versioning."""

from __future__ import annotations

import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Challenge, Scenario
from app.schemas.scenario import ValidationResult
from orchestrator.exceptions import TopologyValidationError
from orchestrator.topology import parse_topology
from orchestrator.topology.schema import Topology


def validate_yaml(text: str) -> ValidationResult:
    try:
        topo = parse_topology(text)
    except TopologyValidationError as exc:
        return ValidationResult(valid=False, errors=exc.errors)
    return ValidationResult(
        valid=True, node_count=len(topo.nodes), network_count=len(topo.networks)
    )


def challenges_from_topology(topo: Topology) -> list[Challenge]:
    """Map khối `challenges:` trong YAML -> list Challenge (chưa gắn scenario_id)."""
    out: list[Challenge] = []
    for idx, ch in enumerate(topo.challenges):
        spec: dict = {"hints": ch.hints}
        if ch.flag:
            spec["flag"] = ch.flag.model_dump()
        if ch.check:
            spec["check"] = ch.check.model_dump(by_alias=True, exclude_none=True)
        if ch.hidden_checks:
            spec["hidden_checks"] = [check.model_dump(by_alias=True) for check in ch.hidden_checks]
        out.append(
            Challenge(
                key=ch.key,
                title=ch.title,
                description=ch.description,
                points=ch.points,
                type=ch.type,
                spec=spec,
                order=idx,
            )
        )
    return out


async def create_scenario(
    db: AsyncSession, *, topology_yaml: str, author_id: uuid.UUID, is_published: bool
) -> Scenario:
    # TODO(LAB) [Step 4]:
    #   1. topo = parse_topology(topology_yaml)  (để TopologyValidationError nổi lên -> 422)
    #   2. kiểm tra slug (topo.metadata.name) chưa tồn tại -> 409 nếu trùng
    #   3. Scenario(slug=..., title=..., description=..., difficulty=..., topology_yaml=...,
    #               author_id=..., is_published=...)
    #   4. scenario.challenges = challenges_from_topology(topo)
    #   5. db.add + commit + refresh (selectinload challenges) -> return
    raise NotImplementedError


async def update_scenario(db: AsyncSession, scenario: Scenario, topology_yaml: str) -> Scenario:
    # TODO(LAB) [Step 4]: KHÔNG cho sửa khi có sandbox đang chạy của scenario này;
    #   tăng version, thay toàn bộ challenges (giữ id nếu trùng key để không mất Award).
    raise NotImplementedError
