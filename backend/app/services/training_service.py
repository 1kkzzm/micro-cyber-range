from __future__ import annotations

import uuid
from collections import Counter

from fastapi import HTTPException
from sqlalchemy import delete, exists, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.concurrency import run_in_threadpool

from app.models import (
    Award,
    Challenge,
    Sandbox,
    Scenario,
    Training,
    TrainingEnrollment,
    TrainingLab,
    User,
    UserRole,
)
from app.schemas.training import (
    TrainingDraft,
    TrainingLabOut,
    TrainingOut,
    TrainingStudentOut,
    TrainingSummary,
)
from app.services import audit
from orchestrator.exceptions import TopologyValidationError
from orchestrator.topology import parse_topology
from orchestrator.topology.schema import CheckKind, NodeKind


def enrollment_access(student_id: uuid.UUID, scenario_id):
    return (
        select(TrainingLab.scenario_id)
        .join(Training, Training.id == TrainingLab.training_id)
        .join(TrainingEnrollment, TrainingEnrollment.training_id == Training.id)
        .where(
            Training.is_published.is_(True),
            TrainingEnrollment.student_id == student_id,
            TrainingLab.scenario_id == scenario_id,
        )
        .correlate(Scenario)
        .exists()
    )


def published_training_uses(scenario_id: uuid.UUID):
    return exists(
        select(TrainingLab.scenario_id)
        .join(Training, Training.id == TrainingLab.training_id)
        .where(TrainingLab.scenario_id == scenario_id, Training.is_published.is_(True))
    )


def visible_trainings(user: User):
    stmt = select(Training)
    if user.role == UserRole.STUDENT:
        return stmt.where(
            Training.is_published.is_(True),
            exists().where(
                TrainingEnrollment.training_id == Training.id,
                TrainingEnrollment.student_id == user.id,
            ),
        )
    if user.role == UserRole.INSTRUCTOR:
        return stmt.where(Training.owner_id == user.id)
    return stmt


async def get_training(db: AsyncSession, training_id: uuid.UUID, user: User, *, lock=False):
    stmt = visible_trainings(user).where(Training.id == training_id)
    training = await db.scalar(stmt.with_for_update() if lock else stmt)
    if training is None:
        raise HTTPException(404, "Training not found.")
    return training


def summary(training: Training, lab_count: int) -> TrainingSummary:
    return TrainingSummary(
        id=training.id,
        title=training.title,
        description=training.description,
        is_published=training.is_published,
        due_at=training.due_at,
        lab_count=lab_count,
    )


async def list_trainings(db: AsyncSession, user: User, limit: int, offset: int):
    counts = select(func.count()).where(TrainingLab.training_id == Training.id).scalar_subquery()
    visible = visible_trainings(user)
    total = await db.scalar(select(func.count()).select_from(visible.subquery()))
    rows = await db.execute(
        visible.add_columns(counts)
        .order_by(Training.created_at.desc(), Training.id)
        .limit(limit)
        .offset(offset)
    )
    return {
        "items": [summary(training, count) for training, count in rows],
        "total": total or 0,
        "limit": limit,
        "offset": offset,
    }


async def detail(db: AsyncSession, training: Training, user: User) -> TrainingOut:
    labs = (
        await db.execute(
            select(
                TrainingLab,
                Scenario.title,
                Scenario.difficulty,
                Scenario.is_published,
                func.count(Challenge.id),
            )
            .join(Scenario, Scenario.id == TrainingLab.scenario_id)
            .outerjoin(Challenge, Challenge.scenario_id == Scenario.id)
            .where(TrainingLab.training_id == training.id)
            .group_by(
                TrainingLab.training_id,
                TrainingLab.scenario_id,
                Scenario.title,
                Scenario.difficulty,
                Scenario.is_published,
            )
            .order_by(TrainingLab.position)
        )
    ).all()
    staff = user.role != UserRole.STUDENT
    roster = (
        (
            await db.scalars(
                select(User)
                .join(TrainingEnrollment, TrainingEnrollment.student_id == User.id)
                .where(TrainingEnrollment.training_id == training.id)
                .order_by(User.username, User.id)
            )
        ).all()
        if staff
        else []
    )
    students = [member.id for member in roster] if staff else [user.id]
    scenarios = [lab.scenario_id for lab, *_ in labs]
    awards = await db.execute(
        select(Award.user_id, Challenge.scenario_id, func.count(func.distinct(Award.challenge_id)))
        .join(Challenge, Challenge.id == Award.challenge_id)
        .where(Award.user_id.in_(students), Challenge.scenario_id.in_(scenarios))
        .group_by(Award.user_id, Challenge.scenario_id)
    )
    solved = Counter(
        {(student_id, scenario_id): count for student_id, scenario_id, count in awards}
    )
    sandbox_pairs = await db.execute(
        select(Sandbox.owner_id, Sandbox.scenario_id)
        .distinct()
        .where(Sandbox.owner_id.in_(students), Sandbox.scenario_id.in_(scenarios))
    )
    attempts = {(student_id, scenario_id) for student_id, scenario_id in sandbox_pairs}
    return TrainingOut(
        **summary(training, len(labs)).model_dump(),
        labs=[
            TrainingLabOut(
                scenario_id=lab.scenario_id,
                mode=lab.mode,
                title=title,
                difficulty=difficulty,
                total=total,
                solved=solved[user.id, lab.scenario_id],
                available=available,
                started=(user.id, lab.scenario_id) in attempts,
            )
            for lab, title, difficulty, available, total in labs
        ],
        roster=[
            TrainingStudentOut(
                id=member.id,
                username=member.username,
                full_name=member.full_name,
                complete=sum(
                    total > 0 and solved[member.id, lab.scenario_id] >= total
                    for lab, *_, total in labs
                ),
                started=sum((member.id, lab.scenario_id) in attempts for lab, *_ in labs),
                solved=sum(solved[member.id, scenario_id] for scenario_id in scenarios),
            )
            for member in roster
        ],
    )


async def _validate_students(db: AsyncSession, ids: list[uuid.UUID]) -> None:
    existing = set(
        await db.scalars(
            select(User.id).where(
                User.id.in_(ids), User.role == UserRole.STUDENT, User.is_active.is_(True)
            )
        )
    )
    if existing != set(ids):
        raise HTTPException(422, "The roster must contain active student accounts.")


async def save_draft(
    db: AsyncSession, body: TrainingDraft, user: User, training: Training | None = None
) -> Training:
    if training is not None and training.is_published:
        raise HTTPException(409, "Published training cannot be edited.")
    await _validate_students(db, body.student_ids)
    selected = {lab.scenario_id for lab in body.labs}
    labs = set(
        await db.scalars(
            select(Scenario.id)
            .where(Scenario.id.in_(selected))
            .order_by(Scenario.id)
            .with_for_update()
        )
    )
    if labs != selected:
        raise HTTPException(422, "A selected scenario is no longer available.")
    creating = training is None
    if creating:
        training = Training(owner_id=user.id, is_published=False)
        db.add(training)
    training.title = body.title
    training.description = body.description
    training.due_at = body.due_at
    await db.flush()
    if not creating:
        await db.execute(delete(TrainingLab).where(TrainingLab.training_id == training.id))
        await db.execute(
            delete(TrainingEnrollment).where(TrainingEnrollment.training_id == training.id)
        )
    db.add_all(
        [
            TrainingLab(
                training_id=training.id, scenario_id=lab.scenario_id, mode=lab.mode, position=index
            )
            for index, lab in enumerate(body.labs)
        ]
    )
    db.add_all(
        [
            TrainingEnrollment(training_id=training.id, student_id=student_id)
            for student_id in body.student_ids
        ]
    )
    audit.record(
        db,
        action="training.create" if creating else "training.edit",
        user_id=user.id,
        target_type="training",
        target_id=str(training.id),
    )
    await db.commit()
    return training


def _training_eligible(yaml: str) -> bool:
    try:
        topology = parse_topology(yaml)
    except TopologyValidationError:
        return False
    return (
        bool(topology.challenges)
        and not topology.attacks
        and not any(node.kind == NodeKind.ATTACKER for node in topology.nodes)
        and not any(
            check is not None and check.kind in {CheckKind.ATTACK_BLOCKED, CheckKind.COMMAND}
            for challenge in topology.challenges
            for check in [challenge.check, *challenge.hidden_checks]
        )
        and not any(node.exec for node in topology.nodes)
    )


async def publish(db: AsyncSession, training: Training, user: User) -> None:
    if training.is_published:
        return
    students = list(
        await db.scalars(
            select(TrainingEnrollment.student_id).where(
                TrainingEnrollment.training_id == training.id
            )
        )
    )
    if not students:
        raise HTTPException(422, "Add at least one student before publishing.")
    await _validate_students(db, students)
    scenarios = (
        await db.scalars(
            select(Scenario)
            .join(TrainingLab, TrainingLab.scenario_id == Scenario.id)
            .where(TrainingLab.training_id == training.id)
            .order_by(Scenario.id)
            .with_for_update(of=Scenario)
        )
    ).all()
    if not scenarios:
        raise HTTPException(422, "Add at least one lab before publishing.")
    for scenario in scenarios:
        if not scenario.is_published or not await run_in_threadpool(
            _training_eligible, scenario.topology_yaml
        ):
            raise HTTPException(
                422,
                f"{scenario.title} must be a published CTF, network, or defensive lab with challenges.",
            )
    training.is_published = True
    audit.record(
        db,
        action="training.publish",
        user_id=user.id,
        target_type="training",
        target_id=str(training.id),
    )
    await db.commit()
