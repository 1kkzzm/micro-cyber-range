from __future__ import annotations

import uuid
from datetime import date
from typing import Literal

from pydantic import BaseModel

from app.schemas.common import Page
from app.schemas.scenario import ScenarioPublic

PracticeMode = Literal["files", "instance", "network", "defense", "workspace"]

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
    description: str
    difficulty: str
    mode: PracticeMode
    sandbox_id: uuid.UUID | None
    challenges: list[LearningChallenge]


class LearningTopic(BaseModel):
    title: str
    labs: list[LearningLab]


class LearningLabEntry(BaseModel):
    scenario: ScenarioPublic
    action: Literal["resume", "start", "cleanup", "waiting"]
    sandbox_id: uuid.UUID | None = None
    mode: PracticeMode
    can_practice: bool = False
    standalone: dict[str, StandaloneChallenge] = {}


class StandaloneChallenge(BaseModel):
    mode: Literal["file", "prompt", "tcp"]
    filename: str | None = None
    hints: list[str] = []
    solved: bool = False


class TcpInstance(BaseModel):
    host: str
    port: int
    code: str
    expires_in: int
