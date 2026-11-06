from __future__ import annotations

from app.workers.celery_app import celery_app


@celery_app.task
def expire_sandboxes() -> int:
    # TODO(BE): sandbox RUNNING/STOPPED có expires_at < now -> DESTROYING -> teardown_sandbox.delay
    raise NotImplementedError


@celery_app.task
def cleanup_orphans() -> dict:
    # TODO(INFRA) [Step 3]: tìm container/bridge/veth cyberrange có sandbox_id KHÔNG nằm trong
    #   tập sandbox active của DB -> xóa. Trả {"containers": n, "bridges": m, "veths": k}.
    raise NotImplementedError


@celery_app.task
def ingest_ids_alerts() -> int:
    # TODO(SEC) [Step 7]: với mỗi sandbox RUNNING có IDS:
    #   - đọc phần mới của /var/log/suricata/eve.json trong node ids (lưu offset trong Redis
    #     key ids:offset:<sid>; dùng `tail -c +<offset+1>` qua docker exec)
    #   - parse dòng JSON event_type=="alert" -> IdsAlert
    #   - publish {"type": "ids.alert", ...} để UI hiện realtime
    raise NotImplementedError
