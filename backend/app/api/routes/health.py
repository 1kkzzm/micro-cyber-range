"""Probe: `/health` (liveness) và `/health/ready` (readiness).

Liveness chỉ trả lời "process còn chạy", không chạm dependency, để orchestrator không restart
API chỉ vì Redis chậm. Readiness kiểm tra từng dependency có timeout và trả 503 nếu một thành
phần lỗi. Endpoint công khai nên chỉ trả "ok"/"error"; chi tiết lỗi ghi vào log.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable

import docker
import structlog
from fastapi import APIRouter, Response, status
from sqlalchemy import text

from app.api.deps import DbSession
from app.core.config import settings
from app.services import event_bus

router = APIRouter(tags=["health"])
log = structlog.get_logger()

CHECK_TIMEOUT_SECONDS = 2.0


def docker_ping() -> bool:
    """Ping Docker Engine qua `DOCKER_HOST` (docker-socket-proxy trong compose). Hàm đồng bộ."""
    # Không ép int() vì CHECK_TIMEOUT_SECONDS < 1 sẽ bị cắt thành 0 (tắt timeout).
    client = docker.from_env(timeout=CHECK_TIMEOUT_SECONDS)
    try:
        if not client.ping():
            raise RuntimeError("docker ping trả về False")
        return True
    finally:
        client.close()


async def _check(name: str, probe: Awaitable[object]) -> str:
    try:
        await asyncio.wait_for(probe, CHECK_TIMEOUT_SECONDS)
    except Exception as exc:  # mọi lỗi của dependency đều nghĩa là "chưa sẵn sàng"
        log.warning("readiness_check_failed", component=name, error=repr(exc))
        return "error"
    return "ok"


@router.get("/health", summary="Liveness probe")
async def health() -> dict:
    return {"status": "ok"}


@router.get("/health/ready", summary="Readiness probe (DB + Redis + Docker)")
async def ready(db: DbSession, response: Response) -> dict:
    # Chạy song song: tổng thời gian tối đa ~CHECK_TIMEOUT_SECONDS thay vì cộng dồn.
    probes = {
        "db": db.execute(text("SELECT 1")),
        "redis": event_bus.get_async_redis().ping(),
    }
    if settings.readiness_requires_docker:
        probes["docker"] = asyncio.to_thread(docker_ping)
    states = await asyncio.gather(*(_check(name, probe) for name, probe in probes.items()))
    checks = dict(zip(probes, states, strict=True))
    all_ok = all(state == "ok" for state in states)
    checks.setdefault("docker", "not_required")
    if not all_ok:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return {"status": "ready" if all_ok else "not_ready", **checks}
