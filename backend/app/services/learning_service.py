from __future__ import annotations

import uuid
from collections import Counter
from datetime import UTC, datetime, timedelta, timezone
from pathlib import PurePosixPath

import yaml
from fastapi import HTTPException
from sqlalchemy import and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload
from starlette.concurrency import run_in_threadpool

from app.db.base import utcnow
from app.models import Award, Challenge, LabOperation, Sandbox, Scenario, User, UserRole
from app.models.enums import ACTIVE_SANDBOX_STATUSES
from app.schemas.learning import (
    ChallengeCatalog,
    LabProgress,
    LearningChallenge,
    LearningLab,
    LearningLabEntry,
    LearningProgress,
    LearningTopic,
    PracticeMode,
    StandaloneChallenge,
)
from app.schemas.scenario import ScenarioPublic
from app.services import lab_operations, routing_policy
from app.services.scenario_service import load_scenario, visible_scenarios
from app.services.scoring_service import credited_awards
from orchestrator.exceptions import TopologyValidationError
from orchestrator.topology import parse_topology

_VIETNAM_TIME = timezone(timedelta(hours=7))
_DAY = timedelta(days=1)


def _local_date(value: datetime):
    return (value if value.tzinfo else value.replace(tzinfo=UTC)).astimezone(_VIETNAM_TIME).date()


def _published_scenarios(user: User):
    return (
        visible_scenarios(user)
        .where(Scenario.is_published.is_(True))
        .with_only_columns(Scenario.id)
    )


async def personal_progress(db: AsyncSession, user: User) -> LearningProgress:
    credits = credited_awards(user_id=user.id)
    awards = (
        await db.execute(
            select(Challenge.scenario_id, credits.c.points, credits.c.first_award_at).join(
                credits, credits.c.challenge_id == Challenge.id
            )
        )
    ).all()
    solved = Counter(award.scenario_id for award in awards)
    days = {_local_date(award.first_award_at) for award in awards}
    day = _local_date(utcnow())
    if day not in days:
        day -= _DAY
    streak = 0
    while day in days:
        streak += 1
        day -= _DAY

    totals = (
        await db.execute(
            select(Scenario.id, func.count(Challenge.id))
            .outerjoin(Challenge, Challenge.scenario_id == Scenario.id)
            .where(Scenario.id.in_(_published_scenarios(user)))
            .group_by(Scenario.id)
        )
    ).all()
    return LearningProgress(
        solved=len(awards),
        points=sum(award.points for award in awards),
        streak_days=streak,
        labs=[
            LabProgress(scenario_id=sid, solved=solved[sid], total=total) for sid, total in totals
        ],
    )


def _resumable_sandbox():
    return and_(
        Sandbox.status.in_(ACTIVE_SANDBOX_STATUSES),
        or_(Sandbox.expires_at.is_(None), Sandbox.expires_at > utcnow()),
    )


def _standalone(challenge: Challenge) -> StandaloneChallenge | None:
    mode = challenge.spec.get("delivery")
    if mode not in {"file", "prompt", "tcp"}:
        return None
    filename = None
    if mode == "file":
        flag = challenge.spec["flag"]
        attachment = flag.get("file")
        filename = (
            attachment["filename"] if attachment else PurePosixPath(flag["inject"]["path"]).name
        )
    return StandaloneChallenge(mode=mode, filename=filename, hints=challenge.spec.get("hints", []))


def _practice_mode(scenario: Scenario) -> PracticeMode:
    modes = {challenge.spec.get("delivery", "workspace") for challenge in scenario.challenges}
    if modes == {"tcp"}:
        return "instance"
    if modes and modes <= {"file", "prompt"}:
        return "files"
    try:
        topology = yaml.safe_load(scenario.topology_yaml) or {}
    except (yaml.YAMLError, RecursionError):
        topology = {}
    if not isinstance(topology, dict):
        topology = {}
    if scenario.lab_category == "defense" or topology.get("defense"):
        return "defense"
    if scenario.lab_category == "network" or topology.get("networks"):
        return "network"
    return "workspace"


def _admin_can_practice(scenario: Scenario, mode: PracticeMode) -> bool:
    if not scenario.is_published or scenario.is_archived:
        return False
    if mode in {"files", "instance"}:
        return True
    try:
        return routing_policy.supports_guided_practice(parse_topology(scenario.authoring_yaml))
    except TopologyValidationError:
        return False


async def load_standalone(db, user, scenario_id, challenge_key, mode=None):
    scenario = await load_scenario(db, scenario_id, user)
    if scenario.is_published and not scenario.is_archived:
        for challenge in scenario.challenges:
            if challenge.key == challenge_key:
                delivery = _standalone(challenge)
                if delivery and (mode is None or delivery.mode == mode):
                    return challenge, delivery
    raise HTTPException(404, "Challenge unavailable")


async def lab_entry(db: AsyncSession, user: User, scenario_id: uuid.UUID) -> LearningLabEntry:
    row = await load_scenario(db, scenario_id, user)
    scenario = ScenarioPublic.model_validate(row)
    standalone = {
        challenge.key: delivery
        for challenge in row.challenges
        if (delivery := _standalone(challenge)) is not None
    }
    if standalone:
        solved = set(
            await db.scalars(
                select(Challenge.key)
                .join(Award, Award.challenge_id == Challenge.id)
                .where(Award.user_id == user.id, Challenge.scenario_id == scenario_id)
            )
        )
        for key in solved.intersection(standalone):
            standalone[key].solved = True
    mode = await run_in_threadpool(_practice_mode, row)
    can_practice = user.role == UserRole.STUDENT or (
        user.role == UserRole.ADMIN and await run_in_threadpool(_admin_can_practice, row, mode)
    )
    entry = LearningLabEntry(
        scenario=scenario,
        action="start",
        standalone=standalone,
        mode=mode,
        can_practice=can_practice,
    )
    if mode in {"files", "instance"}:
        return entry
    resumable = _resumable_sandbox()
    pending_status = (
        lab_operations.pending_for(Sandbox.id)
        .with_only_columns(LabOperation.status)
        .correlate(Sandbox)
        .limit(1)
        .scalar_subquery()
    )
    current = (
        await db.execute(
            select(
                Sandbox.id,
                Sandbox.status,
                resumable.label("resumable"),
                pending_status.label("pending_status"),
            )
            .where(
                Sandbox.scenario_id == scenario_id,
                Sandbox.owner_id == user.id,
                lab_operations.reserves_runtime(),
            )
            .order_by(resumable.desc(), Sandbox.created_at.desc(), Sandbox.id)
            .limit(1)
        )
    ).one_or_none()
    if current is None:
        return entry
    entry.sandbox_id = current.id
    if current.resumable:
        entry.action = "resume"
    elif current.status in lab_operations.OPERATION_TRANSITIONS["destroy"][0] and (
        current.pending_status is None
        or lab_operations.can_cancel_for_destroy(current.status, current.pending_status)
    ):
        entry.action = "cleanup"
    else:
        entry.action = "waiting"
    return entry


def _catalog_query(user: User):
    solves = (
        select(func.count(func.distinct(Award.user_id)))
        .where(Award.challenge_id == Challenge.id)
        .correlate(Challenge)
        .scalar_subquery()
    )
    solved = (
        select(Award.id)
        .where(Award.challenge_id == Challenge.id, Award.user_id == user.id)
        .correlate(Challenge)
        .exists()
    )
    active = (
        select(Sandbox.id)
        .where(
            Sandbox.scenario_id == Scenario.id,
            Sandbox.owner_id == user.id,
            _resumable_sandbox(),
        )
        .order_by(Sandbox.created_at.desc(), Sandbox.id)
        .limit(1)
        .correlate(Scenario)
        .scalar_subquery()
    )
    return (
        select(
            Challenge.id,
            Challenge.key,
            Challenge.title,
            func.coalesce(Challenge.category, Scenario.learning_topic).label("category"),
            func.coalesce(Challenge.difficulty, Scenario.difficulty).label("difficulty"),
            Challenge.rating,
            solves.label("solves"),
            Challenge.first_published_at,
            solved.label("solved"),
            Scenario.id.label("scenario_id"),
            Scenario.title.label("scenario_title"),
            Scenario.learning_topic,
            Scenario.learning_order,
            Challenge.order.label("challenge_order"),
            active.label("sandbox_id"),
        )
        .join(Scenario, Challenge.scenario_id == Scenario.id)
        .where(Scenario.id.in_(_published_scenarios(user)))
    )


def _challenge(row):
    data = dict(row)
    published_at = data.pop("first_published_at")
    return LearningChallenge(
        **data, release_date=_local_date(published_at) if published_at else None
    )


async def challenge_catalog(
    db: AsyncSession, user: User, *, q, category, difficulty, solved, limit, offset
) -> ChallengeCatalog:
    catalog = _catalog_query(user).subquery()
    conditions = []
    if q:
        conditions.append(
            or_(
                catalog.c.title.icontains(q, autoescape=True),
                catalog.c.scenario_title.icontains(q, autoescape=True),
            )
        )
    if category:
        conditions.append(catalog.c.category == category)
    if difficulty:
        conditions.append(catalog.c.difficulty == difficulty)
    if solved is not None:
        conditions.append(catalog.c.solved == solved)
    total = await db.scalar(select(func.count()).select_from(catalog).where(*conditions))
    rows = await db.execute(
        select(catalog)
        .where(*conditions)
        .order_by(catalog.c.first_published_at.desc().nulls_last(), catalog.c.title, catalog.c.id)
        .limit(limit)
        .offset(offset)
    )
    categories = await db.scalars(
        select(catalog.c.category).distinct().order_by(catalog.c.category)
    )
    return ChallengeCatalog(
        items=[_challenge(row) for row in rows.mappings()],
        total=total or 0,
        limit=limit,
        offset=offset,
        categories=list(categories),
    )


async def learning_path(db: AsyncSession, user: User) -> list[LearningTopic]:
    scenarios = await db.scalars(
        select(Scenario)
        .where(Scenario.id.in_(_published_scenarios(user)), Scenario.challenges.any())
        .options(selectinload(Scenario.challenges))
        .order_by(
            func.lower(Scenario.learning_topic),
            Scenario.learning_topic,
            Scenario.learning_order,
            Scenario.title,
            Scenario.id,
        )
    )
    ordered = scenarios.all()
    modes = await run_in_threadpool(lambda: {row.id: _practice_mode(row) for row in ordered})
    catalog = _catalog_query(user).subquery()
    rows = await db.execute(select(catalog).order_by(catalog.c.challenge_order, catalog.c.id))
    objectives: dict[uuid.UUID, list[LearningChallenge]] = {}
    for row in rows.mappings():
        objectives.setdefault(row["scenario_id"], []).append(_challenge(row))
    topics: dict[str, LearningTopic] = {}
    for scenario in ordered:
        title = scenario.learning_topic
        topic = topics.setdefault(title, LearningTopic(title=title, labs=[]))
        challenges = objectives.get(scenario.id, [])
        mode = modes[scenario.id]
        topic.labs.append(
            LearningLab(
                id=scenario.id,
                title=scenario.title,
                description=scenario.description,
                difficulty=scenario.difficulty,
                mode=mode,
                sandbox_id=challenges[0].sandbox_id
                if challenges and mode not in {"files", "instance"}
                else None,
                challenges=challenges,
            )
        )
    return list(topics.values())
