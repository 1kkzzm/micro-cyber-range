"""Nghiệp vụ Scenario: import YAML, đồng bộ challenges, versioning."""

from __future__ import annotations

import shutil
import tempfile
import uuid
from datetime import datetime
from pathlib import Path

from fastapi import HTTPException
from sqlalchemy import exists, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload
from starlette.concurrency import run_in_threadpool

from app.db.base import utcnow
from app.models import Assignment, Challenge, Sandbox, SandboxStatus, Scenario, User, UserRole
from app.schemas.scenario import (
    ScenarioProgressChallenge,
    ScenarioProgressOut,
    StudentScenarioProgress,
    ValidationResult,
)
from app.services import audit, routing_policy, scenario_bundle, scoring_service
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


def visible_scenarios(user: User):
    stmt = select(Scenario)
    if user.role == UserRole.STUDENT:
        # A student can have at most one assignment per scenario.
        stmt = stmt.join(Assignment, Assignment.scenario_id == Scenario.id).where(
            Scenario.is_published.is_(True), Assignment.student_id == user.id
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


async def list_scenarios(db: AsyncSession, user: User, limit: int, offset: int, q: str = ""):
    # Read just the fields in ScenarioSummary. A single topology may be up to 5 MiB.
    stmt = visible_scenarios(user).with_only_columns(
        Scenario.id,
        Scenario.slug,
        Scenario.title,
        Scenario.difficulty,
        Scenario.version,
        Scenario.is_published,
        Scenario.created_at,
    )
    if user.role == UserRole.STUDENT:
        stmt = stmt.add_columns(Assignment.due_at)
    if q:
        stmt = stmt.where(
            or_(
                Scenario.title.icontains(q, autoescape=True),
                Scenario.slug.icontains(q, autoescape=True),
            )
        )
    total = await db.scalar(select(func.count()).select_from(stmt.subquery()))
    rows = await db.execute(
        stmt.order_by(Scenario.created_at.desc(), Scenario.id).limit(limit).offset(offset)
    )
    items = rows.mappings().all()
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
    if not routing_policy.supports_configured_runtime(topo):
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
        topology_yaml=topology_yaml,
        author_id=author_id,
        is_published=is_published,
        first_published_at=published_at,
        learning_topic=learning_topic or _default_learning_topic(topo),
        learning_order=learning_order or 0,
        assets_dir=assets_dir,
        challenges=challenges_from_topology(topo),
    )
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
    return bool(await db.scalar(select(exists().where(Sandbox.scenario_id == scenario_id))))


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
    original_version = scenario.version
    was_published = scenario.is_published
    topo = None
    published = scenario.is_published if is_published is None else is_published
    if topology_yaml is not None and topology_yaml != scenario.topology_yaml:
        if await was_used(db, scenario.id):
            raise HTTPException(409, "Scenario có lịch sử sandbox; hãy tạo bản mới")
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
        scenario.topology_yaml = topology_yaml
        _set_metadata(scenario, topo)
        scenario.version += 1
    if is_published is not None and is_published != scenario.is_published:
        if is_published and topo is None:
            base_dir = scenario_bundle.assets_path(scenario.assets_dir, scenario.slug)
            _require_publishable(
                await run_in_threadpool(parse_for_storage, scenario.topology_yaml, base_dir)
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


async def scenario_progress(
    db: AsyncSession, scenario_id: uuid.UUID, user: User
) -> ScenarioProgressOut:
    """Instructor matrix of assigned/participating student progress on one scenario."""
    scenario = await load_scenario(db, scenario_id, user)
    challenges = sorted(scenario.challenges, key=lambda c: (c.order, c.key))
    key_by_id = {c.id: c.key for c in challenges}
    order_by_key = {c.key: idx for idx, c in enumerate(challenges)}

    assignments = (
        await db.execute(
            select(User, Assignment.due_at)
            .join(Assignment, Assignment.student_id == User.id)
            .where(Assignment.scenario_id == scenario_id, User.role == UserRole.STUDENT)
        )
    ).all()
    students: dict[uuid.UUID, User] = {u.id: u for u, _ in assignments}
    due_by_student: dict[uuid.UUID, datetime | None] = {u.id: due for u, due in assignments}

    sandboxes = (
        await db.execute(
            select(Sandbox, User)
            .join(User, User.id == Sandbox.owner_id)
            .where(Sandbox.scenario_id == scenario_id, User.role == UserRole.STUDENT)
            .order_by(Sandbox.created_at.desc(), Sandbox.id)
        )
    ).all()
    latest_sandbox: dict[uuid.UUID, Sandbox] = {}
    for sb, student in sandboxes:
        students.setdefault(student.id, student)
        existing = latest_sandbox.get(student.id)
        if existing is None or (
            existing.status == SandboxStatus.DESTROYED and sb.status != SandboxStatus.DESTROYED
        ):
            latest_sandbox[student.id] = sb

    credits = scoring_service.credited_awards(scenario_id=scenario_id)
    award_rows = (
        await db.execute(
            select(
                credits.c.user_id,
                credits.c.challenge_id,
                credits.c.points,
                credits.c.first_award_at,
                User,
            ).join(User, User.id == credits.c.user_id)
        )
    ).all()
    solved_by_student: dict[uuid.UUID, set[str]] = {}
    score_by_student: dict[uuid.UUID, int] = {}
    last_award_by_student: dict[uuid.UUID, datetime] = {}
    for user_id, challenge_id, points, first_award_at, student in award_rows:
        if student.role != UserRole.STUDENT and user_id not in students:
            continue
        students.setdefault(student.id, student)
        score_by_student[user_id] = score_by_student.get(user_id, 0) + int(points or 0)
        key = key_by_id.get(challenge_id)
        if key:
            solved_by_student.setdefault(user_id, set()).add(key)
        if first_award_at is not None:
            prev = last_award_by_student.get(user_id)
            if prev is None or first_award_at > prev:
                last_award_by_student[user_id] = first_award_at

    rows: list[StudentScenarioProgress] = []
    for student_id, student in students.items():
        solved_keys = sorted(
            solved_by_student.get(student_id, ()),
            key=lambda k: order_by_key.get(k, len(order_by_key)),
        )
        sb = latest_sandbox.get(student_id)
        rows.append(
            StudentScenarioProgress(
                student_id=student_id,
                username=student.username,
                full_name=student.full_name,
                due_at=due_by_student.get(student_id),
                sandbox_id=sb.id if sb else None,
                sandbox_status=sb.status if sb else None,
                score=score_by_student.get(student_id, 0),
                solved_keys=solved_keys,
                solved_count=len(solved_keys),
                last_award_at=last_award_by_student.get(student_id),
            )
        )
    rows.sort(key=lambda r: (-r.score, r.username.lower()))

    return ScenarioProgressOut(
        scenario_id=scenario.id,
        title=scenario.title,
        total_points=sum(c.points for c in challenges),
        challenges=[
            ScenarioProgressChallenge(key=c.key, title=c.title, points=c.points, type=c.type)
            for c in challenges
        ],
        students=rows,
    )
