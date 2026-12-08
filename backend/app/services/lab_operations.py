"""Shared admission and operation rules for API and worker."""

import uuid
from datetime import UTC, datetime

from sqlalchemy import or_, select
from sqlalchemy.sql.elements import ColumnElement

from app.db.base import utcnow
from app.models import LabOperation, Sandbox, SandboxStatus
from app.models.enums import ACTIVE_SANDBOX_STATUSES

ADMISSION_LOCK = 782169480301
RUNTIME_LOCK = 782169480302
BUSY = ("queued", "running")
S = SandboxStatus
OPERATION_TRANSITIONS = {
    "start": (frozenset({S.STOPPED}), S.PROVISIONING),
    "stop": (frozenset({S.RUNNING}), S.STOPPING),
    "reset": (frozenset({S.RUNNING, S.STOPPED, S.ERROR}), S.RESETTING),
    "destroy": (frozenset({S.PENDING, S.RUNNING, S.STOPPED, S.ERROR}), S.DESTROYING),
}


def reserves_runtime():
    return or_(
        Sandbox.status.in_(ACTIVE_SANDBOX_STATUSES | {S.DESTROYING}),
        Sandbox.needs_cleanup.is_(True),
    )


def pending_for(sandbox_id: uuid.UUID | ColumnElement[uuid.UUID]):
    return select(LabOperation).where(
        LabOperation.sandbox_id == sandbox_id, LabOperation.status.in_(BUSY)
    )


def can_cancel_for_destroy(sandbox_status: SandboxStatus, operation_status: str) -> bool:
    return sandbox_status == S.PENDING and operation_status == "queued"


def new_operation(sb: Sandbox, action: str, node: str | None = None) -> LabOperation:
    op = LabOperation(id=uuid.uuid4(), sandbox_id=sb.id, action=action, node=node)
    sb.celery_task_id = str(op.id)
    sb.lifecycle_revision += 1
    return op


def is_expired(expires_at: datetime | None) -> bool:
    if expires_at is None:
        return False
    return (expires_at if expires_at.tzinfo else expires_at.replace(tzinfo=UTC)) <= utcnow()
