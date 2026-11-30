"""Serialize host mutations without holding an open database transaction."""

from collections.abc import Iterator
from contextlib import contextmanager
from uuid import UUID

from sqlalchemy import text

from app.db.session import sync_session
from app.services.lab_operations import RUNTIME_LOCK


@contextmanager
def runtime_lock(sandbox_id: UUID | None = None) -> Iterator[bool]:
    with sync_session() as db:
        engine = db.get_bind()
    if engine.dialect.name != "postgresql":
        yield True
        return
    # Lock on a dedicated connection; normal state transactions use other sessions.
    with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
        if sandbox_id is None:
            conn.execute(text("SELECT pg_advisory_lock(:key)"), {"key": RUNTIME_LOCK})
            try:
                yield True
            finally:
                conn.execute(text("SELECT pg_advisory_unlock(:key)"), {"key": RUNTIME_LOCK})
            return
        key = int.from_bytes(sandbox_id.bytes[:4], "big", signed=True)
        conn.execute(text("SELECT pg_advisory_lock_shared(:key)"), {"key": RUNTIME_LOCK})
        try:
            acquired = conn.scalar(
                text("SELECT pg_try_advisory_lock(17319, CAST(:key AS integer))"), {"key": key}
            )
            try:
                yield bool(acquired)
            finally:
                if acquired:
                    conn.execute(
                        text("SELECT pg_advisory_unlock(17319, CAST(:key AS integer))"),
                        {"key": key},
                    )
        finally:
            conn.execute(text("SELECT pg_advisory_unlock_shared(:key)"), {"key": RUNTIME_LOCK})
