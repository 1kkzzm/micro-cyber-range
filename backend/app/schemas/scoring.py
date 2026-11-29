from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, Field

from app.models.enums import ChallengeType


class GradeRequest(BaseModel):
    challenge_key: str


class FlagSubmit(GradeRequest):
    flag: str = Field(max_length=128)


class SubmitResult(BaseModel):
    correct: bool
    points_awarded: int = 0
    already_solved: bool = False
    total_score: int


class ChallengeStatus(BaseModel):
    key: str
    title: str
    description: str
    points: int
    type: ChallengeType
    solved: bool
    last_checked_at: datetime | None = None
    last_detail: str | None = None
    hints: list[str] = []


class LeaderboardEntry(BaseModel):
    rank: int
    user_id: uuid.UUID
    username: str
    score: int
    solved: int
    last_award_at: datetime | None


class Leaderboard(BaseModel):
    scenario_id: uuid.UUID | None
    entries: list[LeaderboardEntry]
    generated_at: datetime
