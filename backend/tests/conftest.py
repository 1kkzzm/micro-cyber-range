"""Fixtures chung: SQLite in-memory, Redis giả, client HTTP, user theo từng role.

Biến môi trường phải được set TRƯỚC khi import app (settings là singleton).
"""

import os

os.environ.setdefault("CR_ENV", "test")
os.environ.setdefault("CR_DATABASE_URL", "sqlite+aiosqlite:///./test.db")
os.environ.setdefault("CR_JWT_SECRET", "test-secret-key-at-least-32-bytes-long!")
os.environ.setdefault("CR_FLAG_SECRET", "test-flag-secret")

import asyncio  # noqa: E402
from collections.abc import AsyncIterator  # noqa: E402

import fakeredis  # noqa: E402
import pytest  # noqa: E402
from httpx import ASGITransport, AsyncClient  # noqa: E402

from app.core.security import hash_password  # noqa: E402
from app.db.base import Base  # noqa: E402
from app.db.session import AsyncSessionLocal, async_engine  # noqa: E402
from app.main import app  # noqa: E402
from app.models import User, UserRole  # noqa: E402
from app.services import event_bus  # noqa: E402

PASSWORD = "Passw0rd!"


@pytest.fixture(autouse=True)
async def _db() -> AsyncIterator[None]:
    async with async_engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)
    yield


@pytest.fixture(autouse=True)
def fake_redis(monkeypatch) -> fakeredis.FakeServer:
    """Redis giả cho mọi test; trả về FakeServer để test tự tạo client kiểm tra dữ liệu.

    Mỗi event loop một client async: TestClient chạy app ở loop riêng trong thread khác, mà
    kết nối redis.asyncio gắn với loop đã tạo ra nó. Các client dùng chung một FakeServer nên
    thấy cùng dữ liệu và pub/sub.
    """
    server = fakeredis.FakeServer()
    clients: dict[asyncio.AbstractEventLoop, fakeredis.FakeAsyncRedis] = {}

    def get_async_redis() -> fakeredis.FakeAsyncRedis:
        loop = asyncio.get_running_loop()
        if loop not in clients:
            clients[loop] = fakeredis.FakeAsyncRedis(server=server, decode_responses=True)
        return clients[loop]

    monkeypatch.setattr(event_bus, "get_async_redis", get_async_redis)
    monkeypatch.setattr(event_bus, "_sync_client", fakeredis.FakeRedis(server=server))
    return server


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
