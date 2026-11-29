from __future__ import annotations

from app.workers.celery_app import celery_app


@celery_app.task
def expire_sandboxes() -> int:
    import logging

    from sqlalchemy import and_, or_, select

    from app.db.base import utcnow
    from app.db.session import sync_session
    from app.models import Sandbox, SandboxStatus
    from app.services import lab_operations
    from app.services.sandbox_service import dispatch, transition

    with sync_session() as db:
        now = utcnow()
        expired = db.scalars(
            select(Sandbox)
            .where(
                or_(
                    and_(
                        Sandbox.status.in_({SandboxStatus.RUNNING, SandboxStatus.STOPPED}),
                        Sandbox.expires_at <= now,
                    ),
                    and_(
                        Sandbox.status == SandboxStatus.ERROR,
                        Sandbox.needs_cleanup.is_(True),
                        Sandbox.cleanup_blocked.is_(False),
                        or_(Sandbox.expires_at.is_(None), Sandbox.expires_at <= now),
                    ),
                ),
                ~lab_operations.pending_for(Sandbox.id).exists(),
            )
            .order_by(Sandbox.expires_at, Sandbox.id)
            .limit(64)
            .with_for_update(skip_locked=True)
        ).all()
        ids = []
        for sb in expired:
            if db.scalar(lab_operations.pending_for(sb.id)) is not None:
                continue
            transition(sb, SandboxStatus.DESTROYING)
            operation = lab_operations.new_operation(sb, "destroy")
            db.add(operation)
            ids.append(str(operation.id))
    for job in ids:
        try:
            dispatch(job)
        except Exception:
            logging.getLogger(__name__).warning("Expiry job %s will be redispatched", job)
    return len(ids)


@celery_app.task
def cleanup_orphans(prune_storage: bool = False) -> dict:
    """Dọn container/bridge/veth/rule của sandbox KHÔNG còn active trong DB.

    Chạy định kỳ (beat 10 phút) và khi admin bấm Cleanup. Xảy ra khi worker chết giữa
    provision/teardown (docs/04 §9). `prune_storage=True`: dọn thêm storage Docker (xem _prune_storage).
    Trả số lượng đã xóa (+ dung lượng giải phóng).
    """
    from sqlalchemy import select

    from app.core.config import settings
    from app.db.session import sync_session
    from app.models.sandbox import Sandbox
    from app.services.lab_operations import reserves_runtime
    from app.workers.runtime_locks import runtime_lock
    from orchestrator.engine import Orchestrator
    from orchestrator.network import get_driver

    with runtime_lock():
        with sync_session() as db:
            active = db.scalars(select(Sandbox.id).where(reserves_runtime())).all()
        removed = Orchestrator(network=get_driver(settings.network_driver)).cleanup_orphans(
            keep={str(sid) for sid in active}
        )
    result: dict = {kind: len(names) for kind, names in removed.items()}
    if prune_storage:
        result["storage"] = _prune_storage()
    return result


def _prune_storage() -> dict:
    """Dọn storage Docker CÓ CHỌN LỌC — không bao giờ xóa image node (cyberrange/*) đang có tag.

    - image dangling (<none>, layer cũ sau mỗi lần build lại image node)
    - build cache không còn dùng
    Không prune volume (có thể là dữ liệu postgres) và không prune container ngoài cyberrange.
    """
    import docker

    client = docker.from_env()
    images = client.images.prune(filters={"dangling": True})
    cache = client.api.prune_builds()
    return {
        "images_deleted": len(images.get("ImagesDeleted") or []),
        "reclaimed_mb": round(
            ((images.get("SpaceReclaimed") or 0) + (cache.get("SpaceReclaimed") or 0)) / 1024**2, 1
        ),
    }


@celery_app.task
def collect_system_snapshot() -> dict:
    """Beat 10 s: đếm container/bridge/veth cyberrange (chỉ worker thấy được host netns) -> Redis.

    API đọc key này cho trang Admin › System; TTL 60 s để snapshot cũ tự hết hạn khi worker chết.
    """
    import redis

    from app.core.config import settings
    from app.services import system_service

    snap = system_service.take_snapshot()
    redis.Redis.from_url(settings.redis_url).set(
        system_service.SNAPSHOT_KEY,
        system_service.encode_snapshot(snap),
        ex=system_service.SNAPSHOT_TTL_SECONDS,
    )
    return snap


@celery_app.task
def ingest_ids_alerts() -> int:
    import logging

    import docker
    import redis
    from sqlalchemy import select

    from app.core.config import settings
    from app.db.session import sync_session
    from app.models import Sandbox, SandboxNode, SandboxStatus
    from app.services.ids_service import ingest_node

    with sync_session() as db:
        nodes = db.execute(
            select(SandboxNode.sandbox_id, SandboxNode.container_name)
            .join(Sandbox)
            .where(
                Sandbox.status == SandboxStatus.RUNNING,
                SandboxNode.kind == "ids",
                SandboxNode.container_name.is_not(None),
            )
        ).all()
    count = 0
    client = docker.from_env()
    try:
        with redis.Redis.from_url(settings.redis_url) as cache:
            for sandbox_id, name in nodes:
                try:
                    count += ingest_node(client.containers.get(name), sandbox_id, cache)
                except docker.errors.DockerException:
                    logging.getLogger(__name__).exception("Cannot read IDS node %s", name)
    finally:
        client.close()
    return count
