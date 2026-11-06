from __future__ import annotations

from fastapi import APIRouter, status

from app.api.deps import AdminUser, DbSession, todo
from app.schemas.activity import SystemStats
from app.schemas.common import JobAccepted

router = APIRouter(prefix="/admin", tags=["admin"])


@router.get("/system", response_model=SystemStats, summary="Tài nguyên host & số sandbox")
async def system_stats(db: DbSession, _: AdminUser):
    # TODO(INFRA): đọc /proc/meminfo, /proc/stat (hoặc psutil) + đếm container/bridge cyberrange
    todo("Step 9", "INFRA", "system stats")


@router.post(
    "/cleanup",
    response_model=JobAccepted,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Dọn tài nguyên mồ côi (container/veth/bridge)",
)
async def cleanup(_: AdminUser):
    todo("Step 3", "INFRA", "cleanup_orphans.delay()")


@router.get("/audit", summary="Audit log")
async def audit_log(db: DbSession, _: AdminUser, limit: int = 100):
    todo("Step 9", "BE", "đọc audit_logs")
