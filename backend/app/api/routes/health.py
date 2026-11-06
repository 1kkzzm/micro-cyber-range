from fastapi import APIRouter
from sqlalchemy import text

from app.api.deps import DbSession

router = APIRouter(tags=["health"])


@router.get("/health", summary="Liveness probe")
async def health() -> dict:
    return {"status": "ok"}


@router.get("/health/ready", summary="Readiness probe (DB + Redis)")
async def ready(db: DbSession) -> dict:
    await db.execute(text("SELECT 1"))
    # TODO(ACCESS): ping Redis + Docker (qua socket proxy) và trả trạng thái từng thành phần
    return {"status": "ready", "db": "ok"}
