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
from sqlalchemy.orm import joinedload, selectinload, with_expression
from starlette.concurrency import run_in_threadpool

from app.core.config import settings
from app.db.base import utcnow
from app.models import (
    Assignment,
    LabOperation,
    Sandbox,
    SandboxNode,
    SandboxStatus,
    Scenario,
    User,
    UserRole,
)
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


DISPATCH_ERROR = (
    "Không gửi được yêu cầu tới worker (Celery/Redis). Kiểm tra container worker rồi thử lại."
)


async def request_dispatch(job_id: str) -> bool:
    """Publish a lifecycle job; False means the worker queue did not accept it.

    Callers must not leave a durable request behind when this returns False,
    otherwise the UI shows an endless pending operation instead of an error.
    """
    try:
        await run_in_threadpool(dispatch, job_id)
    except Exception:
        log.exception("Cannot publish lab operation %s to the worker queue", job_id)
        return False
    return True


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


async def _discard_undispatched(
    db: AsyncSession, sb: Sandbox, op: LabOperation, user_id: uuid.UUID
) -> None:
    """Remove a sandbox whose provision job never reached the worker queue.

    The request is reported as failed, so keeping a pending sandbox would only
    block the owner's quota and show an endless provisioning banner.
    """
    op.status = "failed"
    op.error_message = DISPATCH_ERROR
    op.updated_at = utcnow()
    audit.record(
        db,
        action="sandbox.dispatch_failed",
        user_id=user_id,
        target_type="sandbox",
        target_id=str(sb.id),
        detail={"action": op.action},
    )
    await db.delete(op)
    await db.delete(sb)
    await db.commit()


async def create_sandbox(
    db: AsyncSession, *, scenario_id: uuid.UUID, owner: User, requested_by: User
) -> Sandbox:
    await lock_admission(db)
    scenario = await scenario_service.load_scenario(db, scenario_id, requested_by, lock=True)
    if requested_by.role == UserRole.STUDENT and owner.id != requested_by.id:
        raise HTTPException(403, "Chỉ có thể tạo sandbox của mình")
    if owner.role == UserRole.STUDENT:
        assigned = await db.scalar(
            select(Assignment.id).where(
                Assignment.scenario_id == scenario_id,
                Assignment.student_id == owner.id,
            )
        )
        if not assigned or not scenario.is_published:
            raise HTTPException(404, "Không tìm thấy bài lab được giao")
    occupied = {short_id(str(sid)) for sid in await ensure_slot(db, owner.id)}
    base_dir = scenario_bundle.assets_path(scenario.assets_dir, scenario.slug)
    topo = await run_in_threadpool(
        scenario_service.parse_for_storage, scenario.topology_yaml, base_dir
    )
    if not routing_policy.supports_configured_runtime(topo):
        raise HTTPException(422, "Topology không thuộc cấu hình lab được hỗ trợ")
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
    if not await request_dispatch(str(op.id)):
        await _discard_undispatched(db, sb, op, requested_by.id)
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, DISPATCH_ERROR)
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
    db,
    user,
    *,
    status_,
    owner_id,
    scenario_id,
    cleanup_blocked,
    limit,
    offset,
    include_destroyed=True,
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
    if not include_destroyed:
        stmt = stmt.where(Sandbox.status != S.DESTROYED)
    if cleanup_blocked is not None:
        stmt = stmt.where(Sandbox.cleanup_blocked.is_(cleanup_blocked))
    total = await db.scalar(select(func.count()).select_from(stmt.subquery()))
    items = (
        await db.scalars(
            stmt.join(Scenario, Scenario.id == Sandbox.scenario_id)
            .options(
                selectinload(Sandbox.nodes),
                with_expression(Sandbox.scenario_title, Scenario.title),
            )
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
    previous_status = sb.status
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
    if not await request_dispatch(str(op.id)):
        op.status = "failed"
        op.error_message = DISPATCH_ERROR
        op.updated_at = utcnow()
        sb.celery_task_id = None
        if node is None:
            # Nothing ran, so put the sandbox back into its previous state. The
            # transition table only models forward transitions, hence the direct
            # assignment: the request was never accepted by a worker.
            sb.status = previous_status
        audit.record(
            db,
            action="sandbox.dispatch_failed",
            user_id=user.id,
            target_type="sandbox",
            target_id=str(sb.id),
            detail={"action": action, "node": node} if node else {"action": action},
        )
        await db.commit()
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, DISPATCH_ERROR)
    return op
