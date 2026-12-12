from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel

from app.models.enums import JobStatus, SandboxStatus

from .common import ORMModel, Timestamp


class SandboxCreate(BaseModel):
    scenario_id: uuid.UUID
    owner_id: uuid.UUID | None = None  # instructor tạo hộ student; student để trống


class SandboxNodeOut(ORMModel):
    name: str
    kind: str
    status: str
    student_access: bool


class SandboxOut(ORMModel):
    id: uuid.UUID
    scenario_id: uuid.UUID
    scenario_title: str | None = None
    scenario_version: int = 1
    lifecycle_revision: int = 0
    runtime_generation: str | None = None
    owner_id: uuid.UUID
    status: SandboxStatus
    provision_seconds: float | None
    error_message: str | None
    cleanup_blocked: bool = False
    created_at: datetime
    started_at: datetime | None
    expires_at: Timestamp | None
    nodes: list[SandboxNodeOut] = []


class SandboxAccepted(SandboxOut):
    job_id: uuid.UUID
    status_url: str


class SandboxOperationAccepted(BaseModel):
    job_id: uuid.UUID
    status: JobStatus
    status_url: str


class SandboxOperationOut(ORMModel):
    id: uuid.UUID
    sandbox_id: uuid.UUID
    action: str
    node: str | None
    status: JobStatus
    error_message: str | None
    created_at: datetime
    updated_at: datetime


SandboxAction = Literal["start", "stop", "reset"]
NodeAction = Literal["start", "stop", "restart"]


# ---- Graph cho Cytoscape.js (GET /sandboxes/{id}/topology) ---------------- #
class GraphNode(BaseModel):
    id: str
    label: str
    kind: str  # router | host | server | attacker | ids | traffic | desktop | network
    status: str = "unknown"
    interfaces: list[dict] = []  # [{name, ip, network}]
    console: str = "shell"
    accessible: bool = True


class GraphEdge(BaseModel):
    id: str
    source: str  # node id
    target: str  # network id (mô hình bipartite node <-> segment)
    label: str = ""  # "eth1 10.0.1.10/24"


class TopologyGraph(BaseModel):
    sandbox_id: uuid.UUID | None = None
    scenario_title: str | None = None
    sandbox_status: SandboxStatus | None = None
    lifecycle_revision: int | None = None
    runtime_generation: str | None = None
    provision_seconds: float | None = None
    expires_at: Timestamp | None = None
    layout_key: str | None = None
    vpn_config_status: Literal["pending", "ready", "unavailable"] | None = None
    nodes: list[GraphNode]
    edges: list[GraphEdge]
