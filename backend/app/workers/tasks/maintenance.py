from __future__ import annotations

from app.workers.celery_app import celery_app


@celery_app.task
def expire_sandboxes() -> int:
    # TODO(BE): sandbox RUNNING/STOPPED có expires_at < now -> DESTROYING -> teardown_sandbox.delay
    raise NotImplementedError


@celery_app.task
def cleanup_orphans() -> dict:
    """Beat 10 phút: dọn container/bridge/veth/rule của sandbox KHÔNG còn active trong DB.

    Xảy ra khi worker chết giữa provision/teardown (docs/04 §9). Trả số lượng đã xóa.
    """
    from sqlalchemy import select

    from app.core.config import settings
    from app.db.session import sync_session
    from app.models.enums import ACTIVE_SANDBOX_STATUSES
    from app.models.sandbox import Sandbox
    from orchestrator.engine import Orchestrator
    from orchestrator.network import get_driver

    with sync_session() as db:
        active = db.scalars(
            select(Sandbox.id).where(Sandbox.status.in_(list(ACTIVE_SANDBOX_STATUSES)))
        ).all()
    removed = Orchestrator(network=get_driver(settings.network_driver)).cleanup_orphans(
        keep={str(sid) for sid in active}
    )
    return {kind: len(names) for kind, names in removed.items()}


@celery_app.task
def ingest_ids_alerts() -> int:
    # TODO(SEC) [Step 7]: với mỗi sandbox RUNNING có IDS:
    #   - đọc phần mới của /var/log/suricata/eve.json trong node ids (lưu offset trong Redis
    #     key ids:offset:<sid>; dùng `tail -c +<offset+1>` qua docker exec)
    #   - parse dòng JSON event_type=="alert" -> IdsAlert
    #   - publish {"type": "ids.alert", ...} để UI hiện realtime
    raise NotImplementedError
