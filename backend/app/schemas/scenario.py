from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, Field

from app.models.enums import ChallengeType

from .common import ORMModel


class ScenarioCreate(BaseModel):
    topology_yaml: str = Field(description="Nội dung file topology (YAML)")
    is_published: bool = False


class ScenarioUpdate(BaseModel):
    topology_yaml: str | None = None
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


class ScenarioOut(ScenarioSummary):
    description: str
    topology_yaml: str
    challenges: list[ChallengeOut] = []


class ValidationResult(BaseModel):
    valid: bool
    errors: list[str] = []
    node_count: int | None = None
    network_count: int | None = None


class AssignmentCreate(BaseModel):
    scenario_id: uuid.UUID
    student_ids: list[uuid.UUID]
    due_at: datetime | None = None


class AssignmentOut(ORMModel):
    id: uuid.UUID
    scenario_id: uuid.UUID
    student_id: uuid.UUID
    due_at: datetime | None
    created_at: datetime
