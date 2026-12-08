from __future__ import annotations

import asyncio
import uuid

from fastapi import APIRouter, HTTPException, status
from kombu.exceptions import OperationalError
from redis.exceptions import RedisError
from sqlalchemy import func, select
from starlette.concurrency import run_in_threadpool

from app.api.deps import CurrentUser, DbSession, StaffUser
from app.models import Award, Challenge, CheckResult, Sandbox, UserRole
from app.schemas.common import JobAccepted
from app.schemas.scoring import ChallengeStatus, FlagSubmit, GradeRequest, Leaderboard, SubmitResult
from app.services import event_bus, scoring_service
from app.workers.tasks.scoring import run_checks

router = APIRouter(tags=["scoring"])


@router.get("/sandboxes/{sandbox_id}/challenges", response_model=list[ChallengeStatus])
async def sandbox_challenges(sandbox_id: uuid.UUID, db: DbSession, user: CurrentUser):
    sandbox = await db.get(Sandbox, sandbox_id)
    if sandbox is None:
        raise HTTPException(404, "Không tìm thấy sandbox")
    if user.role == UserRole.STUDENT and sandbox.owner_id != user.id:
        raise HTTPException(403, "Sandbox thuộc người dùng khác")
    challenges = await db.scalars(
        select(Challenge)
        .where(Challenge.scenario_id == sandbox.scenario_id)
        .order_by(Challenge.order, Challenge.key)
    )
    # Solved state belongs to the learner, not to one sandbox: a new attempt
    # (after destroy/reset) must still show the challenges solved earlier.
    solved = set(
        await db.scalars(
            select(Award.challenge_id)
            .join(Challenge, Challenge.id == Award.challenge_id)
            .where(
                Award.user_id == sandbox.owner_id,
                Challenge.scenario_id == sandbox.scenario_id,
            )
        )
    )
    ranked = (
        select(
            CheckResult.challenge_id,
            CheckResult.checked_at,
            CheckResult.detail,
            func.row_number()
            .over(
                partition_by=CheckResult.challenge_id,
                order_by=(CheckResult.checked_at.desc(), CheckResult.id.desc()),
            )
            .label("position"),
        )
        .where(CheckResult.sandbox_id == sandbox_id)
        .subquery()
    )
    results = await db.execute(select(ranked).where(ranked.c.position == 1))
    latest = {result.challenge_id: result for result in results}
    return [
        ChallengeStatus(
            key=c.key,
            title=c.title,
            description=c.description,
            points=c.points,
            type=c.type,
            solved=c.id in solved,
            hints=c.spec.get("hints", []),
            last_checked_at=latest[c.id].checked_at if c.id in latest else None,
            last_detail=latest[c.id].detail if c.id in latest else None,
        )
        for c in challenges
        if c.spec.get("delivery") != "tcp" or user.role != UserRole.STUDENT
    ]


@router.post("/sandboxes/{sandbox_id}/submissions", response_model=SubmitResult, summary="Nộp flag")
async def submit_flag(sandbox_id: uuid.UUID, body: FlagSubmit, db: DbSession, user: CurrentUser):
    sandbox = await db.get(Sandbox, sandbox_id)
    if sandbox is None:
        raise HTTPException(404, "Không tìm thấy sandbox")
    return await scoring_service.submit_flag(db, sandbox=sandbox, user=user, **body.model_dump())


@router.post(
    "/sandboxes/{sandbox_id}/checks/run",
    response_model=JobAccepted,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Chạy ngay các check tự động",
)
async def run_checks_now(sandbox_id: uuid.UUID, db: DbSession, user: CurrentUser):
    sandbox = await db.get(Sandbox, sandbox_id)
    if sandbox is None:
        raise HTTPException(404, "Không tìm thấy sandbox")
    if user.role == UserRole.STUDENT and sandbox.owner_id != user.id:
        raise HTTPException(403, "Sandbox thuộc người dùng khác")
    if sandbox.status.value != "running":
        raise HTTPException(409, "Sandbox chưa chạy")
    try:
        async with asyncio.timeout(1.0):
            accepted = await event_bus.get_async_redis().set(
                f"checks:request:{sandbox_id}", "1", nx=True, ex=10
            )
    except (RedisError, RuntimeError, TimeoutError) as exc:
        raise HTTPException(
            503, "Không kiểm tra được trạng thái cooldown check, thử lại sau"
        ) from exc
    if not accepted:
        raise HTTPException(429, "Chờ 10 giây trước khi chạy lại")
    try:
        job = await run_in_threadpool(run_checks.delay, str(sandbox_id))
    except (OperationalError, RedisError, OSError) as exc:
        raise HTTPException(503, "Không gửi được yêu cầu chạy check tới worker") from exc
    return JobAccepted(job_id=job.id)


@router.get("/scoreboard", response_model=Leaderboard)
async def scoreboard(db: DbSession, user: CurrentUser, scenario_id: uuid.UUID | None = None):
    return await scoring_service.leaderboard(db, scenario_id)


@router.post(
    "/sandboxes/{sandbox_id}/grade",
    response_model=SubmitResult,
    summary="Instructor chấm tay / cộng điểm thủ công",
)
async def manual_grade(sandbox_id: uuid.UUID, body: GradeRequest, db: DbSession, user: StaffUser):
    return await scoring_service.manual_grade(db, sandbox_id, body.challenge_key, user)
