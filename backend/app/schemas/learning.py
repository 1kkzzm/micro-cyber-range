from __future__ import annotations

import uuid
from datetime import date
from typing import Literal

from pydantic import BaseModel

from app.schemas.common import Page
from app.schemas.scenario import ScenarioPublic


class LabProgress(BaseModel):
    scenario_id: uuid.UUID
    solved: int
    total: int


class LearningProgress(BaseModel):
    solved: int
    points: int
    streak_days: int
    labs: list[LabProgress]


class LearningChallenge(BaseModel):
    id: uuid.UUID
    key: str
    title: str
    category: str
    difficulty: str
    rating: int | None
    solves: int
    release_date: date | None
    solved: bool
    scenario_id: uuid.UUID
    scenario_title: str
    sandbox_id: uuid.UUID | None


class ChallengeCatalog(Page[LearningChallenge]):
    categories: list[str]


class LearningLab(BaseModel):
    id: uuid.UUID
    title: str
    sandbox_id: uuid.UUID | None
    challenges: list[LearningChallenge]


class LearningTopic(BaseModel):
    title: str
    labs: list[LearningLab]


class LearningLabEntry(BaseModel):
    scenario: ScenarioPublic
    action: Literal["resume", "start", "cleanup", "waiting"]
    sandbox_id: uuid.UUID | None = None
