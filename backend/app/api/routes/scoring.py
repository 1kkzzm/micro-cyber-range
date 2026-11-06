from __future__ import annotations

import uuid

from fastapi import APIRouter, status

from app.api.deps import CurrentUser, DbSession, StaffUser, todo
from app.schemas.common import JobAccepted
from app.schemas.scoring import ChallengeStatus, FlagSubmit, Leaderboard, SubmitResult

router = APIRouter(tags=["scoring"])


@router.get("/sandboxes/{sandbox_id}/challenges", response_model=list[ChallengeStatus])
async def sandbox_challenges(sandbox_id: uuid.UUID, db: DbSession, user: CurrentUser):
    todo("Step 8", "SEC", "trạng thái challenge của sandbox")


@router.post("/sandboxes/{sandbox_id}/submissions", response_model=SubmitResult, summary="Nộp flag")
async def submit_flag(sandbox_id: uuid.UUID, body: FlagSubmit, db: DbSession, user: CurrentUser):
    # -> scoring_service.submit_flag(...)
    todo("Step 8", "SEC", "nộp flag")


@router.post(
    "/sandboxes/{sandbox_id}/checks/run",
    response_model=JobAccepted,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Chạy ngay các check tự động",
)
async def run_checks_now(sandbox_id: uuid.UUID, db: DbSession, user: CurrentUser):
    # rate limit 1 lần/10s; -> run_checks.delay(sandbox_id)
    todo("Step 8", "SEC", "trigger check thủ công")


@router.get("/scoreboard", response_model=Leaderboard)
async def scoreboard(db: DbSession, user: CurrentUser, scenario_id: uuid.UUID | None = None):
    todo("Step 8", "SEC", "leaderboard")


@router.post(
    "/sandboxes/{sandbox_id}/grade",
    response_model=SubmitResult,
    summary="Instructor chấm tay / cộng điểm thủ công",
)
async def manual_grade(sandbox_id: uuid.UUID, body: FlagSubmit, db: DbSession, user: StaffUser):
    todo("Step 8", "SEC", "chấm tay (AwardSource.MANUAL)")
