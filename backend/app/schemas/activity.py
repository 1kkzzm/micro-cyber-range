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
    """Admin › System. CPU/RAM đọc từ /proc (cả host); container/bridge/veth từ snapshot của worker
    (None khi worker chưa gửi snapshot hoặc snapshot quá hạn)."""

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
