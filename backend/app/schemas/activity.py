from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel

from app.models.enums import JobStatus

from .common import ORMModel


class AttackCatalogItem(BaseModel):
    key: str
    title: str
    source_node: str
    mitre: str | None
    args: dict


class AttackRunCreate(BaseModel):
    args_override: dict[str, str | int] = {}


class AttackRunOut(ORMModel):
    id: uuid.UUID
    attack_key: str
    kind: str
    status: JobStatus
    exit_code: int | None
    output: str
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None


class IdsAlertOut(ORMModel):
    id: uuid.UUID
    ts: datetime
    signature: str
    signature_id: int
    severity: int
    src_ip: str
    src_port: int | None
    dest_ip: str
    dest_port: int | None
    proto: str


class SystemStats(BaseModel):
    cpu_percent: float
    mem_total_mb: int
    mem_used_mb: int
    active_sandboxes: int
    containers: int
    bridges: int
