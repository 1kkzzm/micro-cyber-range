"""Nghiệp vụ Scenario: import YAML, đồng bộ challenges, versioning."""

from __future__ import annotations

import shutil
import tempfile
import uuid
from datetime import datetime
from pathlib import Path

import yaml
from fastapi import HTTPException
from sqlalchemy import exists, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload
from starlette.concurrency import run_in_threadpool

from app.db.base import utcnow
from app.models import Assignment, Challenge, Sandbox, Scenario, User, UserRole
from app.schemas.scenario import LabCategory, ValidationResult
from app.services import audit, lab_operations, routing_policy, scenario_bundle, training_service
from orchestrator.exceptions import TopologyValidationError
from orchestrator.topology import parse_topology
from orchestrator.topology.schema import Topology


def validate_yaml(text: str) -> ValidationResult:
    try:
        topo = parse_topology(text)
    except TopologyValidationError as exc:
        return ValidationResult(valid=False, errors=exc.errors)
    return ValidationResult(
        valid=True,
        node_count=len(topo.nodes),
        network_count=len(topo.networks),
    )


def challenges_from_topology(topo: Topology) -> list[Challenge]:
    """Map khối `challenges:` trong YAML -> list Challenge (chưa gắn scenario_id)."""
    out: list[Challenge] = []
    for idx, ch in enumerate(topo.challenges):
        spec: dict = {"hints": ch.hints}
        if ch.delivery != "workspace":
            spec["delivery"] = ch.delivery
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
                category=ch.category,
                difficulty=ch.difficulty,
                rating=ch.rating,
                release_tracked=True,
            )
        )
    return out


def set_topology_source(scenario: Scenario, text: str, topology: Topology) -> None:
    if topology.nodes and any(
        challenge.delivery != "workspace" for challenge in topology.challenges
    ):
        # The worker still provisions the existing lab artifacts. TCP exercises run at the API.
        runtime = yaml.safe_load(text)
        runtime["challenges"] = [
            {key: value for key, value in challenge.items() if key != "delivery"}
            for challenge in runtime["challenges"]
            if challenge.get("delivery") != "tcp" and not (challenge.get("flag") or {}).get("file")
        ]
        scenario.source_yaml = text
        scenario.topology_yaml = yaml.safe_dump(runtime, sort_keys=False, allow_unicode=True)
    else:
        scenario.source_yaml = None
        scenario.topology_yaml = text


def student_can_access(student_id: uuid.UUID, scenario_id):
    return or_(
        exists().where(Assignment.scenario_id == scenario_id, Assignment.student_id == student_id),
        training_service.enrollment_access(student_id, scenario_id),
    )


def visible_scenarios(user: User):
    stmt = select(Scenario)
    if user.role == UserRole.STUDENT:
        stmt = stmt.where(
            Scenario.is_published.is_(True),
            Scenario.is_archived.is_(False),
            student_can_access(user.id, Scenario.id),
        )
    return stmt


async def load_scenario(db: AsyncSession, scenario_id: uuid.UUID, user: User, *, lock=False):
    stmt = visible_scenarios(user).where(Scenario.id == scenario_id)
    if lock:
        stmt = stmt.with_for_update()
    scenario = await db.scalar(stmt.options(selectinload(Scenario.challenges)))
    if scenario is None:
        raise HTTPException(404, "Không tìm thấy scenario")
    return scenario


async def list_scenarios(
    db: AsyncSession,
    user: User,
    limit: int,
    offset: int,
    category: LabCategory | None = None,
    archived: bool = False,
):
    stmt = visible_scenarios(user).where(Scenario.is_archived.is_(archived))
    if category is not None:
        stmt = stmt.where(Scenario.lab_category == category)
    total = await db.scalar(select(func.count()).select_from(stmt.subquery()))
    items = (
        await db.scalars(
            stmt.order_by(Scenario.created_at.desc(), Scenario.id).limit(limit).offset(offset)
        )
    ).all()
    return {"items": items, "total": total, "limit": limit, "offset": offset}


def parse_for_storage(text: str, base_dir: Path | None = None) -> Topology:
    try:
        topo = parse_topology(text)
        base_dir = base_dir or scenario_bundle.assets_path(None, topo.metadata.name)
        if any(n.files for n in topo.nodes):
            topo = parse_topology(text, base_dir=base_dir)
        return topo
    except TopologyValidationError as exc:
        raise HTTPException(422, exc.errors) from exc


def _set_metadata(scenario: Scenario, topo: Topology) -> None:
    scenario.title = topo.metadata.title
    scenario.description = topo.metadata.description
    scenario.difficulty = topo.metadata.difficulty


def _default_learning_topic(topo: Topology) -> str:
    return (topo.metadata.tags[0].strip()[:80] if topo.metadata.tags else "") or "General"


def _record_challenge_releases(scenario: Scenario, published_at: datetime) -> None:
    for challenge in scenario.challenges:
        if challenge.release_tracked and challenge.first_published_at is None:
            challenge.first_published_at = published_at


def _require_publishable(topo: Topology) -> None:
    if topo.nodes and not routing_policy.supports_configured_runtime(topo):
        raise HTTPException(422, "Topology hợp lệ nhưng cấu hình hiện tại chưa hỗ trợ chạy lab này")


async def create_scenario(
    db: AsyncSession,
    *,
    topology_yaml: str,
    author_id: uuid.UUID,
    is_published: bool,
    assets_dir: str | None = None,
    base_dir: Path | None = None,
    commit: bool = True,
    learning_topic: str | None = None,
    learning_order: int | None = None,
) -> Scenario:
    topo = await run_in_threadpool(parse_for_storage, topology_yaml, base_dir)
    if is_published:
        _require_publishable(topo)
    published_at = utcnow() if is_published else None
    scenario = Scenario(
        id=uuid.uuid4(),
        slug=topo.metadata.name,
        author_id=author_id,
        is_published=is_published,
        first_published_at=published_at,
        learning_topic=learning_topic or _default_learning_topic(topo),
        learning_order=learning_order or 0,
        assets_dir=assets_dir,
        challenges=challenges_from_topology(topo),
    )
    set_topology_source(scenario, topology_yaml, topo)
    _set_metadata(scenario, topo)
    if published_at is not None:
        _record_challenge_releases(scenario, published_at)
    db.add(scenario)
    audit.record(
        db,
        action="scenario.create",
        user_id=author_id,
        target_type="scenario",
        target_id=str(scenario.id),
    )
    try:
        if commit:
            await db.commit()
        else:
            await db.flush()
    except IntegrityError as exc:
        await db.rollback()
        raise HTTPException(409, "Slug scenario đã tồn tại") from exc
    return scenario


async def import_zip(db: AsyncSession, data: bytes, author_id: uuid.UUID) -> Scenario:
    root = scenario_bundle.bundle_root()
    token = uuid.uuid4().hex
    await run_in_threadpool(root.mkdir, parents=True, exist_ok=True)
    staging = Path(await run_in_threadpool(tempfile.mkdtemp, prefix=".stage-", dir=root))
    destination = root / token
    try:
        yaml_text = await run_in_threadpool(scenario_bundle.unpack, data, staging)
        await run_in_threadpool(parse_for_storage, yaml_text, staging)
        await run_in_threadpool(staging.rename, destination)
        return await create_scenario(
            db,
            topology_yaml=yaml_text,
            author_id=author_id,
            is_published=False,
            assets_dir=f"upload:{token}",
            base_dir=destination,
        )
    except Exception:
        await run_in_threadpool(shutil.rmtree, destination, ignore_errors=True)
        raise
    finally:
        await run_in_threadpool(shutil.rmtree, staging, ignore_errors=True)


async def was_used(db: AsyncSession, scenario_id: uuid.UUID) -> bool:
    return bool(
        await db.scalar(
            select(
                or_(
                    exists().where(Sandbox.scenario_id == scenario_id),
                    training_service.published_training_uses(scenario_id),
                )
            )
        )
    )


async def set_archived(db: AsyncSession, scenario: Scenario, value: bool, user: User) -> Scenario:
    if scenario.is_archived == value:
        return scenario
    if value and await db.scalar(
        select(
            or_(
                exists().where(
                    Sandbox.scenario_id == scenario.id, lab_operations.reserves_runtime()
                ),
                training_service.published_training_uses(scenario.id),
            )
        )
    ):
        raise HTTPException(
            409,
            "A scenario with active sandboxes or a published training reference cannot be archived.",
        )
    scenario.is_archived = value
    scenario.is_published = False
    scenario.version += 1
    audit.record(
        db,
        action="scenario.archive" if value else "scenario.restore",
        user_id=user.id,
        target_type="scenario",
        target_id=str(scenario.id),
    )
    await db.commit()
    return scenario


async def fork_scenario(
    db: AsyncSession,
    source: Scenario,
    *,
    topology_yaml: str,
    author_id: uuid.UUID,
    learning_topic: str | None,
    learning_order: int | None,
) -> Scenario:
    assets_dir = source.assets_dir or source.slug
    base_dir = scenario_bundle.assets_path(source.assets_dir, source.slug)
    return await create_scenario(
        db,
        topology_yaml=topology_yaml,
        author_id=author_id,
        is_published=False,
        assets_dir=assets_dir,
        base_dir=base_dir,
        learning_topic=learning_topic if learning_topic is not None else source.learning_topic,
        learning_order=learning_order if learning_order is not None else source.learning_order,
    )


async def update_scenario(
    db: AsyncSession,
    scenario: Scenario,
    *,
    topology_yaml: str | None,
    is_published: bool | None,
    learning_topic: str | None = None,
    learning_order: int | None = None,
) -> Scenario:
    if scenario.is_archived:
        raise HTTPException(409, "Restore the scenario before editing or publishing it.")
    original_version = scenario.version
    was_published = scenario.is_published
    topo = None
    published = scenario.is_published if is_published is None else is_published
    if topology_yaml is not None and topology_yaml != scenario.authoring_yaml:
        if await was_used(db, scenario.id):
            raise HTTPException(
                409, "Scenario đã có sandbox hoặc thuộc training đã xuất bản; hãy tạo bản mới"
            )
        base_dir = scenario_bundle.assets_path(scenario.assets_dir, scenario.slug)
        topo = await run_in_threadpool(parse_for_storage, topology_yaml, base_dir)
        if topo.metadata.name != scenario.slug:
            raise HTTPException(422, "Không thể thay slug của scenario")
        if published:
            _require_publishable(topo)
        old = {row.key: row for row in scenario.challenges}
        revised = []
        for incoming in challenges_from_topology(topo):
            keep = old.get(incoming.key)
            if keep is not None:
                for attr in (
                    "title",
                    "description",
                    "points",
                    "type",
                    "spec",
                    "order",
                    "category",
                    "difficulty",
                    "rating",
                ):
                    setattr(keep, attr, getattr(incoming, attr))
            revised.append(keep or incoming)
        scenario.challenges = revised
        set_topology_source(scenario, topology_yaml, topo)
        _set_metadata(scenario, topo)
        scenario.version += 1
    if is_published is not None and is_published != scenario.is_published:
        if is_published and topo is None:
            base_dir = scenario_bundle.assets_path(scenario.assets_dir, scenario.slug)
            _require_publishable(
                await run_in_threadpool(parse_for_storage, scenario.authoring_yaml, base_dir)
            )
        scenario.is_published = is_published
        if scenario.version == original_version:
            scenario.version += 1
    if published and (not was_published or topo is not None):
        published_at = utcnow()
        if not was_published and scenario.first_published_at is None:
            scenario.first_published_at = published_at
        _record_challenge_releases(scenario, published_at)
    if learning_topic == "":
        if topo is None:
            try:
                topo = await run_in_threadpool(parse_topology, scenario.topology_yaml)
            except TopologyValidationError as exc:
                raise HTTPException(422, exc.errors) from exc
        learning_topic = _default_learning_topic(topo)
    learning_changed = False
    if learning_topic is not None and learning_topic != scenario.learning_topic:
        scenario.learning_topic = learning_topic
        learning_changed = True
    if learning_order is not None and learning_order != scenario.learning_order:
        scenario.learning_order = learning_order
        learning_changed = True
    if learning_changed and scenario.version == original_version:
        scenario.version += 1
    await db.commit()
    return scenario
