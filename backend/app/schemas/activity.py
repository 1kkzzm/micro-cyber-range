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


class DefenseRoundOut(ORMModel):
    round_no: int
    status: str
    started_at: datetime
    finished_at: datetime | None
    sla_passed: bool | None
    defense_passed: bool | None
    points: int
    detail: str


class DefenseStatus(BaseModel):
    enabled: bool
    rounds: int = 0
    round_seconds: int = 0
    points_sla: int = 0
    points_defense: int = 0
    total_points: int = 0
    history: list[DefenseRoundOut] = []


class SystemStats(BaseModel):
    """Admin › System. CPU/load và mem_* đọc từ /proc (cả host); container/bridge/veth và app_mem_*
    (RAM riêng của Cyber Range) từ snapshot của worker (None khi chưa có hoặc snapshot quá hạn)."""

    cpu_percent: float
    mem_total_mb: int
    mem_used_mb: int  # = total - available (giống `free -m`)
    mem_available_mb: int
    load_avg: list[float]  # 1, 5, 15 phút
    active_sandboxes: int
    reserved_sandboxes: int
    blocked_sandbox_cleanups: int
    containers: int | None
    containers_running: int | None
    bridges: int | None
    veths: int | None
    app_mem_platform_mb: int | None = None  # service compose: api, worker, postgres, redis, web...
    app_mem_sandboxes_mb: int | None = None  # node của các sandbox
    snapshot_age_s: float | None  # độ trễ số liệu của worker (giây)


class CleanupRequest(BaseModel):
    prune_storage: bool = False  # thêm: xóa image <none> (dangling) + build cache không dùng


class AuditLogOut(ORMModel):
    id: uuid.UUID
    user_id: uuid.UUID | None
    action: str
    target_type: str
    target_id: str
    detail: dict
    created_at: datetime
