"""Nghiệp vụ Sandbox: quota, máy trạng thái, đẩy job sang Celery.

Máy trạng thái hợp lệ (mọi chuyển trạng thái PHẢI đi qua `transition`):

    pending ──► provisioning ──► running ◄──► stopping ──► stopped
                     │              │  ▲                      │
                     ▼              ▼  └──── resetting ◄──────┘
                   error ──► destroying ──► destroyed
"""

from __future__ import annotations

import logging
import uuid

from fastapi import HTTPException, status
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import joinedload, selectinload
from starlette.concurrency import run_in_threadpool

from app.core.config import settings
from app.db.base import utcnow
from app.models import Sandbox, SandboxNode, SandboxStatus, User, UserRole
from app.services import audit, lab_operations, routing_policy, scenario_bundle, scenario_service
from orchestrator.naming import short_id

log = logging.getLogger(__name__)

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


def dispatch(job_id: str) -> None:
    from app.workers.tasks.provision import execute_lab_job

    execute_lab_job.apply_async(args=[job_id], task_id=job_id, retry=False)


async def request_dispatch(job_id: str) -> None:
    try:
        await run_in_threadpool(dispatch, job_id)
    except Exception:
        log.warning("Broker unavailable for lab operation %s; will redispatch", job_id)


async def lock_admission(db: AsyncSession) -> None:
    if db.get_bind().dialect.name == "postgresql":
        await db.execute(
            text("SELECT pg_advisory_xact_lock(:key)"), {"key": lab_operations.ADMISSION_LOCK}
        )


async def ensure_slot(db: AsyncSession, owner_id: uuid.UUID) -> list[uuid.UUID]:
    owners = (
        await db.execute(
            select(Sandbox.id, Sandbox.owner_id).where(lab_operations.reserves_runtime())
        )
    ).all()
    if (
        len(owners) >= settings.max_active_sandboxes_total
        or sum(owner == owner_id for _, owner in owners) >= settings.max_active_sandboxes_per_user
    ):
        raise HTTPException(429, "Đã hết quota sandbox")
    return [sandbox_id for sandbox_id, _ in owners]


async def create_sandbox(
    db: AsyncSession,
    *,
    scenario_id: uuid.UUID,
    owner: User,
    requested_by: User,
    practice: bool = False,
) -> Sandbox:
    await lock_admission(db)
    scenario = await scenario_service.load_scenario(db, scenario_id, requested_by, lock=True)
    if scenario.is_archived:
        raise HTTPException(409, "Restore the scenario before creating a sandbox.")
    if practice and (requested_by.role != UserRole.ADMIN or owner.id != requested_by.id):
        raise HTTPException(403, "Admin practice uses the admin's own sandbox.")
    if scenario.challenges and all(
        challenge.spec.get("delivery") in {"file", "prompt", "tcp"}
        for challenge in scenario.challenges
    ):
        raise HTTPException(
            409, "Open this scenario from the learning path to practice without a sandbox."
        )
    if requested_by.role == UserRole.STUDENT and owner.id != requested_by.id:
        raise HTTPException(403, "Chỉ có thể tạo sandbox của mình")
    if owner.role == UserRole.STUDENT:
        assigned = await db.scalar(
            select(scenario_service.student_can_access(owner.id, scenario_id))
        )
        if not assigned or not scenario.is_published:
            raise HTTPException(404, "Không tìm thấy bài lab được giao")
    base_dir = scenario_bundle.assets_path(scenario.assets_dir, scenario.slug)
    topo = await run_in_threadpool(
        scenario_service.parse_for_storage, scenario.topology_yaml, base_dir
    )
    if not routing_policy.supports_configured_runtime(topo):
        raise HTTPException(422, "Topology không thuộc cấu hình lab được hỗ trợ")
    if practice and (
        not scenario.is_published or not routing_policy.supports_guided_practice(topo)
    ):
        raise HTTPException(409, "This scenario is unavailable in admin practice.")
    occupied = {short_id(str(sid)) for sid in await ensure_slot(db, owner.id)}
    sandbox_id = uuid.uuid4()
    while short_id(str(sandbox_id)) in occupied:
        sandbox_id = uuid.uuid4()
    sb = Sandbox(
        id=sandbox_id,
        scenario_id=scenario_id,
        scenario_version=scenario.version,
        owner_id=owner.id,
        status=S.PENDING,
        nodes=[
            SandboxNode(name=n.name, kind=n.kind, student_access=n.student_access)
            for n in topo.nodes
        ],
    )
    db.add(sb)
    await db.flush()
    op = lab_operations.new_operation(sb, "provision")
    db.add(op)
    audit.record(
        db,
        action="sandbox.create",
        user_id=requested_by.id,
        target_type="sandbox",
        target_id=str(sb.id),
    )
    await db.commit()
    await request_dispatch(str(op.id))
    return sb


async def get_sandbox_for_user(
    db: AsyncSession,
    sandbox_id: uuid.UUID,
    user: User,
    *,
    lock=False,
    load_nodes=False,
) -> Sandbox:
    stmt = select(Sandbox).where(Sandbox.id == sandbox_id)
    if lock:
        stmt = stmt.with_for_update()
    if load_nodes and not lock:
        # Read the revision and node statuses from one PostgreSQL snapshot.
        result = await db.execute(stmt.options(joinedload(Sandbox.nodes)))
        sb = result.unique().scalar_one_or_none()
    else:
        if load_nodes:
            stmt = stmt.options(selectinload(Sandbox.nodes))
        sb = await db.scalar(stmt)
    if sb is None:
        raise HTTPException(404, "Không tìm thấy sandbox")
    if user.role == UserRole.STUDENT and sb.owner_id != user.id:
        raise HTTPException(403, "Không có quyền với sandbox này")
    return sb


async def list_sandboxes(
    db, user, *, status_, owner_id, scenario_id, cleanup_blocked, limit, offset
):
    stmt = select(Sandbox)
    if user.role == UserRole.STUDENT:
        stmt = stmt.where(Sandbox.owner_id == user.id)
    elif owner_id is not None:
        stmt = stmt.where(Sandbox.owner_id == owner_id)
    if scenario_id is not None:
        stmt = stmt.where(Sandbox.scenario_id == scenario_id)
    if status_ is not None:
        stmt = stmt.where(Sandbox.status == status_)
    if cleanup_blocked is not None:
        stmt = stmt.where(Sandbox.cleanup_blocked.is_(cleanup_blocked))
    total = await db.scalar(select(func.count()).select_from(stmt.subquery()))
    items = (
        await db.scalars(
            stmt.options(selectinload(Sandbox.nodes))
            .order_by(Sandbox.created_at.desc(), Sandbox.id)
            .limit(limit)
            .offset(offset)
        )
    ).all()
    return {"items": items, "total": total, "limit": limit, "offset": offset}


async def enqueue_action(db, sandbox_id, user, action, *, node=None):
    if action == "reset" and node is None:
        await lock_admission(db)
    sb = await get_sandbox_for_user(db, sandbox_id, user, lock=True, load_nodes=node is not None)
    pending = await db.scalar(lab_operations.pending_for(sb.id))
    if pending is not None:
        if pending.action == action and pending.node == node:
            return pending
        if action == "destroy" and lab_operations.can_cancel_for_destroy(sb.status, pending.status):
            pending.status = "cancelled"
            pending.updated_at = utcnow()
        else:
            raise HTTPException(409, "Sandbox đang xử lý một thao tác")
    if action != "destroy" and lab_operations.is_expired(sb.expires_at):
        raise HTTPException(409, "Sandbox đã hết hạn")
    if node is None:
        allowed, target = lab_operations.OPERATION_TRANSITIONS[action]
        if sb.status not in allowed:
            raise HTTPException(409, f"Không thể {action} khi sandbox {sb.status}")
        if action == "reset" and sb.status == S.ERROR and not sb.needs_cleanup:
            slots = await ensure_slot(db, sb.owner_id)
            if any(short_id(str(other)) == short_id(str(sb.id)) for other in slots):
                raise HTTPException(409, "Sandbox này không thể nhận lại định danh runtime")
        transition(sb, target)
    else:
        if sb.status != S.RUNNING:
            raise HTTPException(409, "Sandbox chưa chạy")
        row = next((entry for entry in sb.nodes if entry.name == node), None)
        if row is None:
            raise HTTPException(404, "Không tìm thấy node")
        if user.role == UserRole.STUDENT and not row.student_access:
            raise HTTPException(403, "Không có quyền điều khiển node này")
    op = lab_operations.new_operation(sb, action, node)
    db.add(op)
    audit.record(
        db,
        action=f"sandbox.{action}",
        user_id=user.id,
        target_type="sandbox",
        target_id=str(sb.id),
        detail={"node": node} if node else {},
    )
    await db.commit()
    await request_dispatch(str(op.id))
    return op
