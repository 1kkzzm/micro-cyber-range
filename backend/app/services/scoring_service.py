"""Chấm điểm theo sandbox. Bảng awards là nguồn điểm chính thức."""

from __future__ import annotations

import logging
import uuid

from fastapi import HTTPException
from redis.exceptions import RedisError
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.base import utcnow
from app.models import (
    AuditLog,
    Award,
    AwardSource,
    Challenge,
    ChallengeType,
    Sandbox,
    Submission,
    User,
)
from app.schemas.scoring import Leaderboard, LeaderboardEntry, SubmitResult
from app.services import event_bus, flag_service

# Redis time and one atomic operation across all API replicas.
_LIMIT = """
local now = redis.call('TIME')
local ms = now[1] * 1000 + math.floor(now[2] / 1000)
redis.call('ZREMRANGEBYSCORE', KEYS[1], '-inf', ms - 60000)
if redis.call('ZCARD', KEYS[1]) >= 10 then return 0 end
redis.call('ZADD', KEYS[1], ms, ARGV[1])
redis.call('PEXPIRE', KEYS[1], 60000)
return 1
"""


async def _award(db, sandbox, challenge, source):
    statement = (
        insert(Award)
        .values(
            sandbox_id=sandbox.id,
            user_id=sandbox.owner_id,
            challenge_id=challenge.id,
            points=challenge.points,
            source=source,
        )
        .on_conflict_do_nothing(index_elements=["sandbox_id", "challenge_id"])
        .returning(Award.id)
    )
    return await db.scalar(statement) is not None


async def _score(db, sandbox):
    return await db.scalar(
        select(func.coalesce(func.sum(Award.points), 0))
        .join(Sandbox, Sandbox.id == Award.sandbox_id)
        .where(Award.user_id == sandbox.owner_id, Sandbox.scenario_id == sandbox.scenario_id)
    )


async def _notify(sandbox, score):
    try:
        await event_bus.publish(
            event_bus.SCOREBOARD_CHANNEL,
            {
                "type": "score.updated",
                "scenario_id": sandbox.scenario_id,
                "user_id": sandbox.owner_id,
                "score": score,
            },
        )
    except RedisError:
        logging.getLogger(__name__).exception("Score committed; scoreboard notification failed")


async def submit_flag(
    db: AsyncSession, *, sandbox: Sandbox, user: User, challenge_key: str, flag: str
) -> SubmitResult:
    if user.id != sandbox.owner_id:
        raise HTTPException(403, "Sandbox thuộc người dùng khác")
    allowed = await event_bus.get_async_redis().eval(
        _LIMIT, 1, f"flag-attempts:{sandbox.id}", str(uuid.uuid4())
    )
    if not allowed:
        raise HTTPException(429, "Tối đa 10 lượt nộp mỗi phút")
    challenge = await db.scalar(
        select(Challenge).where(
            Challenge.scenario_id == sandbox.scenario_id,
            Challenge.key == challenge_key,
            Challenge.type == ChallengeType.FLAG,
        )
    )
    if challenge is None:
        raise HTTPException(404, "Không tìm thấy challenge flag")
    correct = flag_service.verify_flag(str(sandbox.id), challenge_key, flag)
    db.add(
        Submission(
            sandbox_id=sandbox.id,
            user_id=user.id,
            challenge_id=challenge.id,
            submitted_digest=flag_service.digest(flag),
            is_correct=correct,
        )
    )
    if not correct:
        others = await db.scalars(
            select(Sandbox.id).where(
                Sandbox.scenario_id == sandbox.scenario_id, Sandbox.owner_id != user.id
            )
        )
        for other in others:
            if flag_service.verify_flag(str(other), challenge_key, flag):
                db.add(
                    AuditLog(
                        user_id=user.id,
                        action="integrity.flag_shared",
                        target_type="sandbox",
                        target_id=str(sandbox.id),
                        detail={"source_sandbox_id": str(other), "challenge_key": challenge_key},
                    )
                )
                break
    awarded = correct and await _award(db, sandbox, challenge, AwardSource.FLAG)
    await db.commit()
    total = await _score(db, sandbox)
    if awarded:
        await _notify(sandbox, total)
    return SubmitResult(
        correct=correct,
        points_awarded=challenge.points if awarded else 0,
        already_solved=correct and not awarded,
        total_score=total,
    )


async def manual_grade(
    db: AsyncSession, sandbox_id: uuid.UUID, challenge_key: str, grader: User
) -> SubmitResult:
    sandbox = await db.get(Sandbox, sandbox_id)
    if sandbox is None:
        raise HTTPException(404, "Không tìm thấy sandbox")
    challenge = await db.scalar(
        select(Challenge).where(
            Challenge.scenario_id == sandbox.scenario_id, Challenge.key == challenge_key
        )
    )
    if challenge is None:
        raise HTTPException(404, "Không tìm thấy challenge trong scenario")
    awarded = await _award(db, sandbox, challenge, AwardSource.MANUAL)
    if awarded:
        db.add(
            AuditLog(
                user_id=grader.id,
                action="score.manual_grade",
                target_type="sandbox",
                target_id=str(sandbox.id),
                detail={"challenge_key": challenge.key, "points": challenge.points},
            )
        )
    await db.commit()
    total = await _score(db, sandbox)
    if awarded:
        await _notify(sandbox, total)
    return SubmitResult(
        correct=True,
        already_solved=not awarded,
        total_score=total,
        points_awarded=challenge.points if awarded else 0,
    )


async def award_check(db: AsyncSession, *, sandbox_id: uuid.UUID, challenge_id: uuid.UUID) -> bool:
    sandbox = await db.get(Sandbox, sandbox_id)
    challenge = await db.get(Challenge, challenge_id)
    if (
        not sandbox
        or not challenge
        or challenge.scenario_id != sandbox.scenario_id
        or challenge.type != ChallengeType.CHECK
    ):
        raise ValueError("Challenge check không thuộc scenario của sandbox")
    awarded = await _award(db, sandbox, challenge, AwardSource.CHECK)
    await db.commit()
    if awarded:
        await _notify(sandbox, await _score(db, sandbox))
    return awarded


async def leaderboard(
    db: AsyncSession, scenario_id: uuid.UUID | None, limit: int = 50
) -> Leaderboard:
    score = func.sum(Award.points).label("score")
    last = func.max(Award.awarded_at).label("last_award_at")
    query = (
        select(
            User.id.label("user_id"),
            User.username,
            score,
            func.count(Award.id).label("solved"),
            last,
        )
        .join(Award, Award.user_id == User.id)
        .join(Sandbox, Sandbox.id == Award.sandbox_id)
    )
    if scenario_id is not None:
        query = query.where(Sandbox.scenario_id == scenario_id)
    rows = await db.execute(
        query.group_by(User.id, User.username).order_by(score.desc(), last, User.id).limit(limit)
    )
    return Leaderboard(
        scenario_id=scenario_id,
        generated_at=utcnow(),
        entries=[LeaderboardEntry(rank=i, **row) for i, row in enumerate(rows.mappings(), 1)],
    )
