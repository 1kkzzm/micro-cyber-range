"""Fixtures chung: SQLite in-memory, client HTTP, user theo từng role.

Biến môi trường phải được set TRƯỚC khi import app (settings là singleton).
"""

import os

os.environ.setdefault("CR_ENV", "test")
os.environ.setdefault("CR_DATABASE_URL", "sqlite+aiosqlite:///./test.db")
os.environ.setdefault("CR_JWT_SECRET", "test-secret-key-at-least-32-bytes-long!")
os.environ.setdefault("CR_FLAG_SECRET", "test-flag-secret")

from collections.abc import AsyncIterator  # noqa: E402

import pytest  # noqa: E402
from httpx import ASGITransport, AsyncClient  # noqa: E402

from app.core.security import hash_password  # noqa: E402
from app.db.base import Base  # noqa: E402
from app.db.session import AsyncSessionLocal, async_engine  # noqa: E402
from app.main import app  # noqa: E402
from app.models import User, UserRole  # noqa: E402

PASSWORD = "Passw0rd!"


@pytest.fixture(autouse=True)
async def _db() -> AsyncIterator[None]:
    async with async_engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)
    yield


@pytest.fixture
async def client() -> AsyncIterator[AsyncClient]:
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        yield c


async def _make_user(username: str, role: UserRole) -> User:
    async with AsyncSessionLocal() as db:
        u = User(
            username=username,
            email=f"{username}@test.local",
            password_hash=hash_password(PASSWORD),
            role=role,
        )
        db.add(u)
        await db.commit()
        await db.refresh(u)
        return u


async def _token(client: AsyncClient, username: str) -> dict[str, str]:
    r = await client.post("/api/v1/auth/login", json={"username": username, "password": PASSWORD})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


@pytest.fixture
async def admin_headers(client: AsyncClient) -> dict[str, str]:
    await _make_user("admin", UserRole.ADMIN)
    return await _token(client, "admin")


@pytest.fixture
async def instructor_headers(client: AsyncClient) -> dict[str, str]:
    await _make_user("teacher", UserRole.INSTRUCTOR)
    return await _token(client, "teacher")


@pytest.fixture
async def student_headers(client: AsyncClient) -> dict[str, str]:
    await _make_user("student1", UserRole.STUDENT)
    return await _token(client, "student1")
