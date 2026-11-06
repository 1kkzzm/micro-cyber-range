"""Async session cho API (FastAPI) và sync session cho Celery worker.

Cùng một DATABASE_URL `postgresql+psycopg://...` — psycopg3 hỗ trợ cả 2 chế độ.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import contextmanager

from sqlalchemy import create_engine
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import settings

async_engine = create_async_engine(settings.database_url, pool_pre_ping=True)
AsyncSessionLocal = async_sessionmaker(async_engine, expire_on_commit=False)


async def get_db() -> AsyncIterator[AsyncSession]:
    async with AsyncSessionLocal() as session:
        yield session


# ---- sync (Celery) ------------------------------------------------------- #
_sync_engine = None
_SyncSession: sessionmaker[Session] | None = None


@contextmanager
def sync_session():
    """`with sync_session() as db:` — dùng trong Celery task."""
    global _sync_engine, _SyncSession
    if _SyncSession is None:
        url = settings.database_url.replace("+aiosqlite", "")
        _sync_engine = create_engine(url, pool_pre_ping=True)
        _SyncSession = sessionmaker(_sync_engine, expire_on_commit=False)
    db = _SyncSession()
    try:
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()
