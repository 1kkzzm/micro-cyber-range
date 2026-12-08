from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated, Literal

from pydantic import AwareDatetime, BaseModel, Field, StringConstraints, model_validator

from .common import ORMModel

LabMode = Literal["ctf", "network", "defense"]


class TrainingLabInput(BaseModel):
    scenario_id: uuid.UUID
    mode: LabMode


class TrainingDraft(BaseModel):
    title: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
    description: str = Field(default="", max_length=3000)
    due_at: AwareDatetime | None = None
    labs: list[TrainingLabInput] = Field(default_factory=list, max_length=24)
    student_ids: list[uuid.UUID] = Field(default_factory=list, max_length=200)

    @model_validator(mode="after")
    def unique_members(self) -> TrainingDraft:
        if len({lab.scenario_id for lab in self.labs}) != len(self.labs):
            raise ValueError("Each scenario can appear only once in a training.")
        if len(set(self.student_ids)) != len(self.student_ids):
            raise ValueError("Each student can appear only once in the roster.")
        return self


class TrainingSummary(ORMModel):
    id: uuid.UUID
    title: str
    description: str
    is_published: bool
    due_at: datetime | None
    lab_count: int


class TrainingLabOut(TrainingLabInput):
    title: str
    difficulty: str
    available: bool
    total: int
    solved: int
    started: bool


class TrainingStudentOut(BaseModel):
    id: uuid.UUID
    username: str
    full_name: str
    complete: int
    started: int
    solved: int


class TrainingOut(TrainingSummary):
    labs: list[TrainingLabOut]
    roster: list[TrainingStudentOut]
