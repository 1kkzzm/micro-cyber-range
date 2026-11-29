"""Nghiệp vụ Sandbox: quota, máy trạng thái, đẩy job sang Celery.

Máy trạng thái hợp lệ (mọi chuyển trạng thái PHẢI đi qua `transition`):

    pending ──► provisioning ──► running ◄──► stopping ──► stopped
                     │              │  ▲                      │
                     ▼              ▼  └──── resetting ◄──────┘
                   error ──► destroying ──► destroyed
"""

from __future__ import annotations

import uuid

from fastapi import HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Sandbox, SandboxStatus, User, UserRole

S = SandboxStatus
ALLOWED: dict[SandboxStatus, set[SandboxStatus]] = {
    S.PENDING: {S.PROVISIONING, S.DESTROYING, S.ERROR},
    S.PROVISIONING: {S.RUNNING, S.ERROR, S.DESTROYING},
    S.RUNNING: {S.STOPPING, S.RESETTING, S.DESTROYING, S.ERROR},
    S.STOPPING: {S.STOPPED, S.ERROR},
    S.STOPPED: {S.PROVISIONING, S.RUNNING, S.RESETTING, S.DESTROYING},
    S.RESETTING: {S.RUNNING, S.ERROR},
    S.ERROR: {S.DESTROYING, S.RESETTING},
    S.DESTROYING: {S.DESTROYED, S.ERROR},
    S.DESTROYED: set(),
}


def can_transition(src: SandboxStatus, dst: SandboxStatus) -> bool:
    return dst in ALLOWED[src]


def transition(sb: Sandbox, dst: SandboxStatus) -> None:
    if not can_transition(sb.status, dst):
        raise HTTPException(status.HTTP_409_CONFLICT, f"Không thể chuyển {sb.status} -> {dst}")
    sb.status = dst


async def create_sandbox(
    db: AsyncSession, *, scenario_id: uuid.UUID, owner: User, requested_by: User
) -> Sandbox:
    # TODO(LAB) [Step 4]:
    #   1. Scenario tồn tại & is_published (instructor/admin bỏ qua điều kiện published)
    #   2. Student chỉ tạo cho chính mình và phải có Assignment cho scenario đó
    #   3. Quota: số sandbox ACTIVE của owner < settings.max_active_sandboxes_per_user
    #             tổng ACTIVE toàn hệ thống < settings.max_active_sandboxes_total -> 429
    #   4. Tạo Sandbox(status=PENDING, expires_at=now+ttl) + SandboxNode cho từng node
    #   5. commit, rồi enqueue: provision_sandbox.delay(str(sb.id)) -> lưu celery_task_id
    #   6. audit log "sandbox.create"
    raise NotImplementedError


async def get_sandbox_for_user(db: AsyncSession, sandbox_id: uuid.UUID, user: User) -> Sandbox:
    """404 nếu không có; student chỉ xem sandbox của mình (403 nếu khác owner)."""
    sb = await db.get(Sandbox, sandbox_id)
    if sb is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Không tìm thấy sandbox")
    if user.role == UserRole.STUDENT and sb.owner_id != user.id:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Không có quyền với sandbox này")
    return sb
