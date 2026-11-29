"""C12: refresh token nằm trong cookie HttpOnly, không bao giờ trong body."""

from __future__ import annotations

from httpx import AsyncClient

from app.api.routes.auth import REFRESH_COOKIE
from app.core.config import settings
from tests.conftest import PASSWORD

LOGIN = "/api/v1/auth/login"
REFRESH = "/api/v1/auth/refresh"
LOGOUT = "/api/v1/auth/logout"


async def _login(client: AsyncClient, headers: dict | None = None):
    return await client.post(
        LOGIN, json={"username": "admin", "password": PASSWORD}, headers=headers or {}
    )


async def test_login_sets_httponly_cookie_and_hides_refresh_token(
    client: AsyncClient, admin_headers
):
    r = await _login(client)
    assert r.status_code == 200
    body = r.json()
    assert set(body) == {"access_token", "token_type", "expires_in"}
    assert body["expires_in"] == settings.access_token_minutes * 60
    cookie = r.headers["set-cookie"]
    assert cookie.startswith(f"{REFRESH_COOKIE}=")
    for attr in ("HttpOnly", "SameSite=strict", "Path=/api/v1/auth", "Max-Age=604800"):
        assert attr in cookie, attr
    assert "Secure" not in cookie  # chạy HTTP thuần (dev/LAN)


async def test_cookie_is_secure_behind_https_proxy(client: AsyncClient, admin_headers):
    r = await _login(client, headers={"X-Forwarded-Proto": "https"})
    assert "Secure" in r.headers["set-cookie"]


async def test_swagger_form_login_also_uses_cookie(client: AsyncClient, admin_headers):
    r = await client.post("/api/v1/auth/token", data={"username": "admin", "password": PASSWORD})
    assert r.status_code == 200
    assert "refresh_token" not in r.json()
    assert REFRESH_COOKIE in r.cookies


async def test_refresh_uses_cookie_jar(client: AsyncClient, admin_headers):
    await _login(client)  # client tự lưu cookie như browser
    r = await client.post(REFRESH)
    assert r.status_code == 200
    assert "access_token" in r.json()
    assert REFRESH_COOKIE in r.cookies  # cookie mới (rotation)


async def test_refresh_without_cookie_is_401(client: AsyncClient):
    client.cookies.clear()
    assert (await client.post(REFRESH)).status_code == 401


async def test_refresh_ignores_token_in_body(client: AsyncClient, admin_headers):
    """Hợp đồng cũ gửi refresh token trong JSON body; giờ chỉ cookie mới được chấp nhận."""
    token = (await _login(client)).cookies[REFRESH_COOKIE]
    client.cookies.clear()
    r = await client.post(REFRESH, json={"refresh_token": token})
    assert r.status_code == 401


async def test_logout_revokes_cookie(client: AsyncClient, admin_headers):
    token = (await _login(client)).cookies[REFRESH_COOKIE]
    r = await client.post(LOGOUT)
    assert r.status_code == 204
    cleared = r.headers["set-cookie"]
    assert cleared.startswith(f'{REFRESH_COOKIE}=""') and "Max-Age=0" in cleared
    client.cookies.clear()
    again = await client.post(REFRESH, headers={"Cookie": f"{REFRESH_COOKIE}={token}"})
    assert again.status_code == 401  # token đã bị thu hồi dù còn hạn


async def test_logout_without_cookie_is_204(client: AsyncClient):
    client.cookies.clear()
    assert (await client.post(LOGOUT)).status_code == 204
