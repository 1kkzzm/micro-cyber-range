from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query, status
from kombu.exceptions import OperationalError
from redis.exceptions import RedisError
from sqlalchemy import String, cast, func, or_, select
from starlette.concurrency import run_in_threadpool

from app.api.deps import AdminUser, DbSession
from app.models import AuditLog, User
from app.models.enums import ACTIVE_SANDBOX_STATUSES
from app.models.sandbox import Sandbox
from app.schemas.activity import AuditLogOut, CleanupRequest, SystemStats
from app.schemas.common import JobAccepted, Page
from app.services import lab_operations, system_service
from app.services.event_bus import get_async_redis

router = APIRouter(prefix="/admin", tags=["admin"])


@router.get("/system", response_model=SystemStats, summary="Tài nguyên host & số sandbox")
async def system_stats(db: DbSession, _: AdminUser) -> SystemStats:
    total, used, avail = system_service.memory_mb()
    active = await db.scalar(
        select(func.count())
        .select_from(Sandbox)
        .where(Sandbox.status.in_(list(ACTIVE_SANDBOX_STATUSES)))
    )
    reserved = await db.scalar(
        select(func.count()).select_from(Sandbox).where(lab_operations.reserves_runtime())
    )
    blocked = await db.scalar(
        select(func.count()).select_from(Sandbox).where(Sandbox.cleanup_blocked.is_(True))
    )
    try:
        raw = await get_async_redis().get(system_service.SNAPSHOT_KEY)
    except RedisError:
        raw = None  # Redis lỗi không được làm hỏng trang System: vẫn trả CPU/RAM
    snap = system_service.decode_snapshot(raw) or {}
    return SystemStats(
        cpu_percent=await system_service.cpu_percent(),
        mem_total_mb=total,
        mem_used_mb=used,
        mem_available_mb=avail,
        load_avg=system_service.load_avg(),
        active_sandboxes=active or 0,
        reserved_sandboxes=reserved or 0,
        blocked_sandbox_cleanups=blocked or 0,
        containers=snap.get("containers"),
        containers_running=snap.get("containers_running"),
        bridges=snap.get("bridges"),
        veths=snap.get("veths"),
        app_mem_platform_mb=snap.get("mem_platform_mb"),
        app_mem_sandboxes_mb=snap.get("mem_sandboxes_mb"),
        snapshot_age_s=snap.get("age_s"),
    )


@router.post(
    "/cleanup",
    response_model=JobAccepted,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Dọn tài nguyên mồ côi (container/veth/bridge/rule) + tùy chọn dọn storage Docker",
)
async def cleanup(_: AdminUser, body: CleanupRequest | None = None) -> JobAccepted:
    # Worker (host netns, có Docker socket) mới làm được -> giao qua Celery, trả 202 + job_id.
    from app.workers.tasks.maintenance import cleanup_orphans

    try:
        job = await run_in_threadpool(
            cleanup_orphans.delay, prune_storage=bool(body and body.prune_storage)
        )
    except (OperationalError, RedisError, OSError) as exc:
        raise HTTPException(503, "Không gửi được yêu cầu dọn tài nguyên tới worker") from exc
    return JobAccepted(job_id=job.id)


def _apply_audit_filters(
    stmt,
    *,
    action_prefix: str | None = None,
    target_type: str | None = None,
    q: str | None = None,
):
    if action_prefix and action_prefix.strip():
        stmt = stmt.where(AuditLog.action.startswith(action_prefix.strip(), autoescape=True))
    if target_type and target_type.strip():
        stmt = stmt.where(AuditLog.target_type == target_type.strip())
    if q and q.strip():
        needle = q.strip()
        stmt = stmt.where(
            or_(
                User.username.icontains(needle, autoescape=True),
                AuditLog.action.icontains(needle, autoescape=True),
                AuditLog.target_id.icontains(needle, autoescape=True),
                cast(AuditLog.detail, String).icontains(needle, autoescape=True),
            )
        )
    return stmt


def _to_audit_out(entry: AuditLog, username: str | None) -> AuditLogOut:
    return AuditLogOut(
        id=entry.id,
        user_id=entry.user_id,
        username=username,
        action=entry.action,
        target_type=entry.target_type,
        target_id=entry.target_id,
        detail=entry.detail,
        created_at=entry.created_at,
    )


@router.get("/audit", response_model=list[AuditLogOut], summary="Audit log, mới nhất trước")
async def audit_log(db: DbSession, _: AdminUser, limit: int = Query(100, ge=1, le=500)):
    rows = (
        await db.execute(
            select(AuditLog, User.username)
            .outerjoin(User, AuditLog.user_id == User.id)
            .order_by(AuditLog.created_at.desc(), AuditLog.id)
            .limit(limit)
        )
    ).all()
    return [_to_audit_out(entry, username) for entry, username in rows]


@router.get(
    "/audit/page",
    response_model=Page[AuditLogOut],
    summary="Audit log có phân trang và lọc theo sự kiện/tài khoản",
)
async def audit_log_page(
    db: DbSession,
    _: AdminUser,
    action_prefix: str | None = Query(None, max_length=60),
    target_type: str | None = Query(None, max_length=30),
    q: str | None = Query(None, max_length=100),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
) -> Page[AuditLogOut]:
    count_stmt = _apply_audit_filters(
        select(func.count(AuditLog.id)).outerjoin(User, AuditLog.user_id == User.id),
        action_prefix=action_prefix,
        target_type=target_type,
        q=q,
    )
    total = await db.scalar(count_stmt)
    rows_stmt = _apply_audit_filters(
        select(AuditLog, User.username).outerjoin(User, AuditLog.user_id == User.id),
        action_prefix=action_prefix,
        target_type=target_type,
        q=q,
    )
    rows = (
        await db.execute(
            rows_stmt.order_by(AuditLog.created_at.desc(), AuditLog.id).limit(limit).offset(offset)
        )
    ).all()
    return Page(
        items=[_to_audit_out(entry, username) for entry, username in rows],
        total=total or 0,
        limit=limit,
        offset=offset,
    )
