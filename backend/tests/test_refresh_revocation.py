"""C2: dấu vết thu hồi phải sống độc lập với Redis và kết nối DB của API."""

import hashlib
import time
from datetime import UTC, datetime, timedelta

import jwt
import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.exc import OperationalError

from app.api.routes.auth import REFRESH_COOKIE
from app.core.config import settings
from app.core.security import decode_token
from app.db.session import AsyncSessionLocal, async_engine
from app.models import UsedRefreshToken
from app.services import event_bus, refresh_tokens
from tests.test_auth_session import _refresh


async def test_used_token_stays_revoked_after_redis_loss_and_db_reconnect(
    client: AsyncClient, admin_headers
):
    old = client.cookies[REFRESH_COOKIE]
    rotated = await _refresh(client, old)
    assert rotated.status_code == 200
    new = rotated.cookies[REFRESH_COOKIE]
    await event_bus.get_async_redis().flushall()
    await async_engine.dispose()  # Mở kết nối DB mới; dữ liệu không nằm trong bộ nhớ process.
    assert (await _refresh(client, old)).status_code == 401
    assert (await _refresh(client, new)).status_code == 200


async def test_logout_revocation_survives_redis_loss(client: AsyncClient, admin_headers):
    old = client.cookies[REFRESH_COOKIE]
    assert (await client.post("/api/v1/auth/logout")).status_code == 204
    await event_bus.get_async_redis().flushall()
    assert (await _refresh(client, old)).status_code == 401


async def test_failed_commit_does_not_issue_tokens_or_consume_refresh(
    client: AsyncClient, admin_headers, monkeypatch
):
    token = client.cookies[REFRESH_COOKIE]

    async def broken_commit(self):
        raise OperationalError("COMMIT", {}, RuntimeError("database unavailable"))

    with monkeypatch.context() as patch:
        patch.setattr(AsyncSessionLocal.class_, "commit", broken_commit)
        response = await _refresh(client, token)
    assert response.status_code == 503
    assert "set-cookie" not in response.headers
    assert "access_token" not in response.json()
    assert (await _refresh(client, token)).status_code == 200


async def test_database_lookup_failure_returns_503(client: AsyncClient, admin_headers, monkeypatch):
    token = client.cookies[REFRESH_COOKIE]

    async def broken_get(self, *args, **kwargs):
        raise OperationalError("SELECT", {}, RuntimeError("database unavailable"))

    with monkeypatch.context() as patch:
        patch.setattr(AsyncSessionLocal.class_, "get", broken_get)
        response = await _refresh(client, token)
    assert response.status_code == 503
    assert "set-cookie" not in response.headers
    assert (await _refresh(client, token)).status_code == 200


@pytest.mark.parametrize("version", [None, 0, 2, True, "1"])
async def test_legacy_or_wrong_version_refresh_is_rejected(
    client: AsyncClient, admin_headers, version
):
    payload = decode_token(client.cookies[REFRESH_COOKIE], "refresh")
    payload.pop("refresh_version")
    if version is not None:
        payload["refresh_version"] = version
    legacy = jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)
    assert (await _refresh(client, legacy)).status_code == 401
    # Access JWT không bị vô hiệu hóa bởi marker chỉ dành cho refresh.
    assert (await client.get("/api/v1/auth/me", headers=admin_headers)).status_code == 200


async def test_only_hash_is_stored_and_cleanup_preserves_unexpired_revocation():
    now = datetime.now(UTC)
    async with AsyncSessionLocal() as db:
        db.add(UsedRefreshToken(jti_hash="e" * 64, expires_at=now - timedelta(seconds=1)))
        await db.commit()
    payload = {"jti": "never-store-the-raw-jti", "exp": time.time() + 60}
    async with AsyncSessionLocal() as db:
        assert await refresh_tokens.mark_used(db, payload)
        assert await refresh_tokens.mark_used(db, {"jti": "another", "exp": time.time() + 60})
        rows = list((await db.scalars(select(UsedRefreshToken))).all())
    assert {row.jti_hash for row in rows} == {
        hashlib.sha256(payload["jti"].encode()).hexdigest(),
        hashlib.sha256(b"another").hexdigest(),
    }
    async with AsyncSessionLocal() as db:
        assert not await refresh_tokens.mark_used(db, payload)


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"jti": "", "exp": 2**32},
        {"jti": 123, "exp": 2**32},
        {"jti": "bad", "exp": True},
        {"jti": "bad", "exp": "tomorrow"},
        {"jti": "bad", "exp": float("nan")},
        {"jti": "bad", "exp": float("inf")},
        {"jti": "bad", "exp": 10**400},
        {"jti": "expired", "exp": 0},
    ],
)
async def test_invalid_payload_never_creates_revocation(payload):
    async with AsyncSessionLocal() as db:
        assert not await refresh_tokens.mark_used(db, payload)
        assert await db.scalar(select(UsedRefreshToken)) is None


async def test_logout_clears_cookie_when_database_write_fails(
    client: AsyncClient, admin_headers, monkeypatch
):
    async def broken(db, payload):
        raise OperationalError("INSERT", {}, RuntimeError("database unavailable"))

    monkeypatch.setattr(refresh_tokens, "mark_used", broken)
    response = await client.post("/api/v1/auth/logout")
    assert response.status_code == 204
    assert "Max-Age=0" in response.headers["set-cookie"]
