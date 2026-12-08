"""Read complete EVE lines in bounded batches and persist alerts before advancing the cursor."""

import json
import logging
import uuid
from datetime import datetime

from redis.exceptions import RedisError
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import DataError

from app.db.session import sync_session
from app.models import IdsAlert
from app.services.event_bus import publish_sync, sandbox_channel

EVE = "/var/log/suricata/eve.json"
CURSOR_TTL_SECONDS = 24 * 60 * 60


def ingest_node(container, sandbox_id, redis):
    key = f"ids:offset:{container.id}"
    stat = container.exec_run(["stat", "-c", "%i %s", EVE])
    if stat.exit_code:
        return 0
    inode, size = map(int, stat.output.split())
    saved = redis.get(key)
    offset = 0
    if saved:
        old_inode, old_offset = map(int, saved.split(b":"))
        if old_inode == inode and old_offset <= size:
            offset = old_offset
    if offset == size:
        return 0
    result = container.exec_run(["tail", "-c", f"+{offset + 1}", EVE], stream=True)
    data = bytearray()
    try:
        for chunk in result.output:
            data.extend(chunk)
            if len(data) >= 1024 * 1024 and b"\n" in chunk:
                break
    finally:
        result.output.close()
    events = []
    with sync_session() as db:
        for line in bytes(data).splitlines(keepends=True):
            if not line.endswith(b"\n"):
                break
            position = offset
            offset += len(line)
            try:
                row = json.loads(line)
                if row["event_type"] != "alert":
                    continue
                alert = row["alert"]
                values = dict(
                    ts=datetime.fromisoformat(row["timestamp"]),
                    signature=alert["signature"][:255],
                    signature_id=int(alert["signature_id"]),
                    severity=int(alert["severity"]),
                    src_ip=row["src_ip"],
                    dest_ip=row["dest_ip"],
                    proto=row["proto"],
                    src_port=row.get("src_port"),
                    dest_port=row.get("dest_port"),
                )
            except (KeyError, TypeError, ValueError, AttributeError, OverflowError):
                continue
            event_id = uuid.uuid5(
                sandbox_id, f"{container.id}:{inode}:{position}:{row['timestamp']}"
            )
            statement = insert(IdsAlert).values(
                id=event_id, sandbox_id=sandbox_id, raw=row, **values
            )
            try:
                with db.begin_nested():
                    inserted = db.scalar(statement.on_conflict_do_nothing().returning(IdsAlert.id))
            except DataError:
                # PostgreSQL rejected this record (e.g. an out-of-range integer).
                # Keep valid alerts in the transaction; connection errors must still propagate.
                continue
            if inserted:
                events.append(values)
    redis.set(key, f"{inode}:{offset}", ex=CURSOR_TTL_SECONDS)
    for event in events:
        try:
            publish_sync(sandbox_channel(str(sandbox_id)), {"type": "ids.alert", **event})
        except RedisError:
            logging.getLogger(__name__).exception("Alert committed; notification failed")
    return len(events)
