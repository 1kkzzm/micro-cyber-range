"""Chấm điểm theo sandbox. Bảng awards là nguồn điểm chính thức."""

from __future__ import annotations

import asyncio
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


def score_owner_lock(user_id):
    return select(User.id).where(User.id == user_id).with_for_update(key_share=True)


async def _award(db, user_id, sandbox_id, challenge, source) -> int | None:
    # Serialize official credit for different attempts belonging to the same learner.
    await db.execute(score_owner_lock(user_id))
    previous = await db.scalar(
        select(func.max(Award.points)).where(
            Award.user_id == user_id, Award.challenge_id == challenge.id
        )
    )
    conflict = (
        {"index_elements": ["user_id", "challenge_id"], "index_where": Award.sandbox_id.is_(None)}
        if sandbox_id is None
        else {"index_elements": ["sandbox_id", "challenge_id"]}
    )
    statement = (
        insert(Award)
        .values(
            sandbox_id=sandbox_id,
            user_id=user_id,
            challenge_id=challenge.id,
            points=challenge.points,
            source=source,
        )
        .on_conflict_do_nothing(**conflict)
        .returning(Award.id)
    )
    if await db.scalar(statement) is None:
        return None
    return max(0, challenge.points - (previous or 0))


def credited_awards(scenario_id=None, user_id=None):
    query = select(
        Award.user_id,
        Award.challenge_id,
        func.max(Award.points).label("points"),
        func.min(Award.awarded_at).label("first_award_at"),
    )
    if scenario_id is not None:
        query = query.join(Challenge, Challenge.id == Award.challenge_id).where(
            Challenge.scenario_id == scenario_id
        )
    if user_id is not None:
        query = query.where(Award.user_id == user_id)
    return query.group_by(Award.user_id, Award.challenge_id).subquery()


def score_query(sandbox):
    credits = credited_awards(sandbox.scenario_id, sandbox.owner_id)
    return select(func.coalesce(func.sum(credits.c.points), 0))


async def _notify(scenario_id, user_id, sandbox_id, challenge_key, score):
    notifications = [
        (
            event_bus.SCOREBOARD_CHANNEL,
            {
                "type": "score.updated",
                "scenario_id": scenario_id,
                "user_id": user_id,
                "score": score,
            },
        ),
    ]
    if sandbox_id is not None:
        notifications.append(
            (
                event_bus.sandbox_channel(str(sandbox_id)),
                {"type": "challenge.solved", "challenge": challenge_key},
            )
        )
    for channel, event in notifications:
        try:
            await event_bus.publish(channel, event)
        except RedisError:
            logging.getLogger(__name__).exception(
                "Score committed; notification failed for %s", channel
            )


async def _limit_flag_attempts(key: str) -> None:
    try:
        async with asyncio.timeout(1.0):
            allowed = await event_bus.get_async_redis().eval(
                _LIMIT, 1, f"flag-attempts:{key}", str(uuid.uuid4())
            )
    except (RedisError, RuntimeError, TimeoutError) as exc:
        raise HTTPException(503, "Không kiểm tra được giới hạn nộp flag, thử lại sau") from exc
    if not allowed:
        raise HTTPException(429, "Tối đa 10 lượt nộp mỗi phút")


async def submit_standalone_flag(db: AsyncSession, challenge: Challenge, user: User, flag: str):
    await _limit_flag_attempts(f"standalone:{user.id}")
    correct = flag_service.verify_flag(
        f"standalone:{user.id}",
        str(challenge.id),
        flag,
        static_digest=challenge.spec["flag"].get("sha256"),
    )
    db.add(
        Submission(
            user_id=user.id,
            challenge_id=challenge.id,
            submitted_digest=flag_service.digest(flag),
            is_correct=correct,
        )
    )
    credited = await _award(db, user.id, None, challenge, AwardSource.FLAG) if correct else None
    await db.commit()
    credits = credited_awards(challenge.scenario_id, user.id)
    total = await db.scalar(select(func.coalesce(func.sum(credits.c.points), 0)))
    if credited:
        await _notify(challenge.scenario_id, user.id, None, challenge.key, total)
    return SubmitResult(
        correct=correct,
        points_awarded=credited or 0,
        already_solved=correct and not credited,
        total_score=total,
    )


async def submit_flag(
    db: AsyncSession, *, sandbox: Sandbox, user: User, challenge_key: str, flag: str
) -> SubmitResult:
    if user.id != sandbox.owner_id:
        raise HTTPException(403, "Sandbox thuộc người dùng khác")
    await _limit_flag_attempts(str(sandbox.id))
    challenge = await db.scalar(
        select(Challenge).where(
            Challenge.scenario_id == sandbox.scenario_id,
            Challenge.key == challenge_key,
            Challenge.type == ChallengeType.FLAG,
        )
    )
    if challenge is None or challenge.spec.get("delivery") == "tcp":
        raise HTTPException(404, "Không tìm thấy challenge flag")
    static_digest = (challenge.spec.get("flag") or {}).get("sha256")
    correct = flag_service.verify_flag(
        str(sandbox.id), challenge_key, flag, static_digest=static_digest
    )
    db.add(
        Submission(
            sandbox_id=sandbox.id,
            user_id=user.id,
            challenge_id=challenge.id,
            submitted_digest=flag_service.digest(flag),
            is_correct=correct,
        )
    )
    if not correct and static_digest is None:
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
    credited = (
        await _award(db, sandbox.owner_id, sandbox.id, challenge, AwardSource.FLAG)
        if correct
        else None
    )
    await db.commit()
    total = await db.scalar(score_query(sandbox))
    if credited:
        await _notify(sandbox.scenario_id, sandbox.owner_id, sandbox.id, challenge.key, total)
    return SubmitResult(
        correct=correct,
        points_awarded=credited or 0,
        already_solved=correct and not credited,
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
    credited = await _award(db, sandbox.owner_id, sandbox.id, challenge, AwardSource.MANUAL)
    if credited is not None:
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
    total = await db.scalar(score_query(sandbox))
    if credited:
        await _notify(sandbox.scenario_id, sandbox.owner_id, sandbox.id, challenge.key, total)
    return SubmitResult(
        correct=True,
        already_solved=not credited,
        total_score=total,
        points_awarded=credited or 0,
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
    credited = await _award(db, sandbox.owner_id, sandbox.id, challenge, AwardSource.CHECK)
    await db.commit()
    if credited is not None:
        await _notify(
            sandbox.scenario_id,
            sandbox.owner_id,
            sandbox.id,
            challenge.key,
            await db.scalar(score_query(sandbox)),
        )
    return credited is not None


async def leaderboard(
    db: AsyncSession, scenario_id: uuid.UUID | None, limit: int = 50
) -> Leaderboard:
    credits = credited_awards(scenario_id)
    score = func.sum(credits.c.points).label("score")
    last = func.max(credits.c.first_award_at).label("last_award_at")
    query = select(
        User.id.label("user_id"),
        User.username,
        score,
        func.count().label("solved"),
        last,
    ).join(credits, credits.c.user_id == User.id)
    rows = await db.execute(
        query.group_by(User.id, User.username).order_by(score.desc(), last, User.id).limit(limit)
    )
    return Leaderboard(
        scenario_id=scenario_id,
        generated_at=utcnow(),
        entries=[LeaderboardEntry(rank=i, **row) for i, row in enumerate(rows.mappings(), 1)],
    )
