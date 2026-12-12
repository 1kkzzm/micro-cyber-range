from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated

from pydantic import AwareDatetime, BaseModel, Field, StringConstraints

from app.models.enums import ChallengeType, SandboxStatus

from .common import ORMModel, Timestamp


class ScenarioLearningSettings(BaseModel):
    learning_topic: (
        Annotated[str, StringConstraints(strip_whitespace=True, max_length=80)] | None
    ) = None
    learning_order: int | None = Field(default=None, ge=0, le=10000)


class ScenarioCreate(ScenarioLearningSettings):
    topology_yaml: str = Field(max_length=5 * 1024**2, description="Nội dung file topology (YAML)")
    is_published: bool = False


class ScenarioUpdate(ScenarioLearningSettings):
    topology_yaml: str | None = Field(default=None, max_length=5 * 1024**2)
    is_published: bool | None = None


class ChallengeOut(ORMModel):
    id: uuid.UUID
    key: str
    title: str
    description: str
    points: int
    type: ChallengeType
    order: int


class ScenarioSummary(ORMModel):
    id: uuid.UUID
    slug: str
    title: str
    difficulty: str
    version: int
    is_published: bool
    created_at: datetime


class ScenarioListItem(ScenarioSummary):
    due_at: Timestamp | None = None


class ScenarioPublic(ScenarioSummary):
    description: str
    challenges: list[ChallengeOut] = []


class ScenarioOut(ScenarioPublic):
    topology_yaml: str
    learning_topic: str = "General"
    learning_order: int = 0


class ValidationResult(BaseModel):
    valid: bool
    errors: list[str] = []
    warnings: list[str] = []
    node_count: int | None = None
    network_count: int | None = None


class AssignmentCreate(BaseModel):
    scenario_id: uuid.UUID
    student_ids: list[uuid.UUID] = Field(min_length=1, max_length=200)
    due_at: AwareDatetime | None = None


class AssignmentOut(ORMModel):
    id: uuid.UUID
    scenario_id: uuid.UUID
    student_id: uuid.UUID
    due_at: Timestamp | None
    created_at: datetime


class AssignmentStudent(ORMModel):
    id: uuid.UUID
    username: str
    full_name: str


class ScenarioProgressChallenge(BaseModel):
    key: str
    title: str
    points: int
    type: ChallengeType


class StudentScenarioProgress(BaseModel):
    student_id: uuid.UUID
    username: str
    full_name: str
    due_at: Timestamp | None = None
    sandbox_id: uuid.UUID | None = None
    sandbox_status: SandboxStatus | None = None
    score: int
    solved_keys: list[str]
    solved_count: int
    last_award_at: datetime | None = None


class ScenarioProgressOut(BaseModel):
    scenario_id: uuid.UUID
    title: str
    total_points: int
    challenges: list[ScenarioProgressChallenge]
    students: list[StudentScenarioProgress]
