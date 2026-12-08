from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query, status
from kombu.exceptions import OperationalError
from redis.exceptions import RedisError
from sqlalchemy import func, select
from starlette.concurrency import run_in_threadpool

from app.api.deps import AdminUser, DbSession
from app.models import AuditLog
from app.models.enums import ACTIVE_SANDBOX_STATUSES
from app.models.sandbox import Sandbox
from app.schemas.activity import AuditLogOut, CleanupRequest, SystemStats
from app.schemas.common import JobAccepted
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


@router.get("/audit", response_model=list[AuditLogOut], summary="Audit log, mới nhất trước")
async def audit_log(db: DbSession, _: AdminUser, limit: int = Query(100, ge=1, le=500)):
    rows = await db.scalars(select(AuditLog).order_by(AuditLog.created_at.desc()).limit(limit))
    return list(rows)
