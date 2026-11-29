"""C2: xoay refresh token, readiness probe, audit log đăng nhập."""

from __future__ import annotations

import asyncio
import time
import uuid

import pytest
from httpx import AsyncClient
from redis.exceptions import ConnectionError as RedisConnectionError

from app.api.routes import health
from app.api.routes.auth import REFRESH_COOKIE
from app.db.session import AsyncSessionLocal
from app.services import event_bus, refresh_tokens
from tests.conftest import PASSWORD


class _BrokenRedis:
    """Redis giả luôn lỗi kết nối."""

    async def set(self, *args, **kwargs):
        raise RedisConnectionError("redis down")

    async def ping(self):
        raise RedisConnectionError("redis down")


async def _login(client: AsyncClient, username: str, password: str = PASSWORD):
    return await client.post(
        "/api/v1/auth/login", json={"username": username, "password": password}
    )


def _cookie(resp) -> str:
    """Refresh token mà server vừa đặt vào cookie `cr_refresh`."""
    return resp.cookies[REFRESH_COOKIE]


async def _refresh(client: AsyncClient, token: str):
    """Gửi đúng `token` trong cookie (bỏ cookie client đang giữ để không gửi nhầm token khác)."""
    client.cookies.clear()
    return await client.post(
        "/api/v1/auth/refresh", headers={"Cookie": f"{REFRESH_COOKIE}={token}"}
    )


# ---- refresh rotation ------------------------------------------------------- #


async def test_refresh_token_is_single_use(client: AsyncClient, admin_headers):
    first = _cookie(await _login(client, "admin"))
    r1 = await _refresh(client, first)
    assert r1.status_code == 200
    r2 = await _refresh(client, first)
    assert r2.status_code == 401
    assert "đã được dùng" in r2.json()["detail"]
    # Token mới nhận được ở lần 1 vẫn dùng được (chuỗi rotation tiếp tục).
    assert (await _refresh(client, _cookie(r1))).status_code == 200


async def test_concurrent_refresh_only_one_succeeds(client: AsyncClient, admin_headers):
    token = _cookie(await _login(client, "admin"))
    results = await asyncio.gather(*(_refresh(client, token) for _ in range(3)))
    codes = sorted(r.status_code for r in results)
    assert codes == [200, 401, 401]


async def test_refresh_works_when_redis_down(client: AsyncClient, admin_headers, monkeypatch):
    token = _cookie(await _login(client, "admin"))
    monkeypatch.setattr(event_bus, "get_async_redis", lambda: _BrokenRedis())
    r = await _refresh(client, token)
    assert r.status_code == 200
    assert (await _refresh(client, token)).status_code == 401


async def test_access_token_cannot_refresh(client: AsyncClient, admin_headers):
    access = (await _login(client, "admin")).json()["access_token"]
    assert (await _refresh(client, access)).status_code == 401


# ---- readiness -------------------------------------------------------------- #


async def test_ready_ok(client: AsyncClient, monkeypatch):
    monkeypatch.setattr(health, "docker_ping", lambda: True)
    r = await client.get("/api/v1/health/ready")
    assert r.status_code == 200
    assert r.json() == {"status": "ready", "db": "ok", "redis": "ok", "docker": "ok"}


async def test_scoring_readiness_checks_redis_without_docker(client: AsyncClient, monkeypatch):
    monkeypatch.setattr(health.settings, "readiness_requires_docker", False)

    def unexpected_docker_ping():
        raise AssertionError("scoring has no Docker endpoint")

    monkeypatch.setattr(health, "docker_ping", unexpected_docker_ping)
    ready = await client.get("/api/v1/health/ready")
    assert ready.status_code == 200
    assert ready.json() == {"status": "ready", "db": "ok", "redis": "ok", "docker": "not_required"}

    monkeypatch.setattr(event_bus, "get_async_redis", lambda: _BrokenRedis())
    unavailable = await client.get("/api/v1/health/ready")
    assert unavailable.status_code == 503
    assert unavailable.json()["redis"] == "error"


async def test_ready_503_when_docker_down(client: AsyncClient, monkeypatch):
    def broken() -> bool:
        raise ConnectionRefusedError("docker-proxy down")

    monkeypatch.setattr(health, "docker_ping", broken)
    r = await client.get("/api/v1/health/ready")
    assert r.status_code == 503
    assert r.json()["docker"] == "error"
    assert r.json()["db"] == "ok"
    assert "docker-proxy" not in r.text  # không lộ chi tiết lỗi ra endpoint công khai


async def test_ready_503_when_redis_down(client: AsyncClient, monkeypatch):
    monkeypatch.setattr(health, "docker_ping", lambda: True)
    monkeypatch.setattr(event_bus, "get_async_redis", lambda: _BrokenRedis())
    r = await client.get("/api/v1/health/ready")
    assert r.status_code == 503
    assert r.json()["redis"] == "error"


async def test_ready_503_when_check_times_out(client: AsyncClient, monkeypatch):
    def slow() -> bool:
        import time

        time.sleep(0.5)
        return True

    monkeypatch.setattr(health, "CHECK_TIMEOUT_SECONDS", 0.1)
    monkeypatch.setattr(health, "docker_ping", slow)
    r = await client.get("/api/v1/health/ready")
    assert r.status_code == 503
    assert r.json()["docker"] == "error"


async def test_liveness_does_not_touch_dependencies(client: AsyncClient, monkeypatch):
    monkeypatch.setattr(event_bus, "get_async_redis", lambda: _BrokenRedis())
    assert (await client.get("/api/v1/health")).status_code == 200


# ---- audit ------------------------------------------------------------------ #


async def test_login_success_and_failure_are_audited(client: AsyncClient, admin_headers):
    assert (await _login(client, "admin", "sai-mat-khau")).status_code == 401
    assert (await _login(client, "khong-co-ai")).status_code == 401
    r = await client.get("/api/v1/admin/audit", headers=admin_headers)
    assert r.status_code == 200
    rows = r.json()
    actions = [row["action"] for row in rows]
    # Mới nhất trước: 2 lần thất bại sau lần login thành công của fixture admin_headers.
    assert actions[:3] == ["auth.login_failed", "auth.login_failed", "auth.login"]
    assert rows[0]["detail"]["username"] == "khong-co-ai"
    assert rows[0]["user_id"] is None
    assert rows[1]["user_id"] == rows[2]["user_id"]  # sai mật khẩu vẫn biết là tài khoản nào
    assert "sai-mat-khau" not in r.text and PASSWORD not in r.text


async def test_audit_is_admin_only(client: AsyncClient, student_headers, instructor_headers):
    for headers in (student_headers, instructor_headers):
        r = await client.get("/api/v1/admin/audit", headers=headers)
        assert r.status_code == 403


@pytest.mark.parametrize(("limit", "code"), [(0, 422), (501, 422), (1, 200), (500, 200)])
async def test_audit_limit_bounds(client: AsyncClient, admin_headers, limit, code):
    r = await client.get(f"/api/v1/admin/audit?limit={limit}", headers=admin_headers)
    assert r.status_code == code
    if code == 200:
        assert len(r.json()) <= limit


async def test_refresh_subsecond_remaining_ttl_still_marks_used():
    payload = {"jti": f"subsec-{uuid.uuid4().hex}", "exp": time.time() + 0.9}
    async with AsyncSessionLocal() as db:
        assert await refresh_tokens.mark_used(db, payload) is True
        assert await refresh_tokens.mark_used(db, payload) is False


async def test_docker_ping_false_makes_ready_503(client: AsyncClient, monkeypatch):
    class _FakeDockerClient:
        def ping(self) -> bool:
            return False

        def close(self) -> None:
            pass

    monkeypatch.setattr(health.docker, "from_env", lambda **kwargs: _FakeDockerClient())
    r = await client.get("/api/v1/health/ready")
    assert r.status_code == 503
    assert r.json()["docker"] == "error"


async def test_login_audit_uses_proxy_appended_ip_not_spoofed_xff(
    client: AsyncClient, admin_headers
):
    r = await client.post(
        "/api/v1/auth/login",
        json={"username": "admin", "password": PASSWORD},
        headers={"X-Forwarded-For": "1.2.3.4, 10.0.0.9"},
    )
    assert r.status_code == 200
    audit_res = await client.get("/api/v1/admin/audit", headers=admin_headers)
    assert audit_res.status_code == 200
    login_rows = [row for row in audit_res.json() if row["action"] == "auth.login"]
    assert login_rows[0]["detail"]["ip"] == "10.0.0.9"
