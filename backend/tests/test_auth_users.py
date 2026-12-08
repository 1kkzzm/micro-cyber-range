import asyncio
from threading import Event

import bcrypt
from httpx import AsyncClient
from sqlalchemy import select

from app.core import security
from app.db.session import AsyncSessionLocal
from app.models import User


async def test_health(client: AsyncClient):
    r = await client.get("/api/v1/health")
    assert r.status_code == 200
    assert r.json() == {"status": "ok"}


async def test_login_wrong_password(client: AsyncClient, admin_headers):
    r = await client.post("/api/v1/auth/login", json={"username": "admin", "password": "nope"})
    assert r.status_code == 401


async def test_successful_legacy_login_upgrades_hash(client: AsyncClient, student_headers):
    legacy = bcrypt.hashpw(b"Passw0rd!", bcrypt.gensalt(rounds=12)).decode()
    statement = select(User).where(User.username == "student1")
    async with AsyncSessionLocal() as db:
        student = await db.scalar(statement)
        student.password_hash = legacy
        await db.commit()

    credentials = {"username": "student1", "password": "Passw0rd!"}
    results = await asyncio.gather(
        client.post("/api/v1/auth/login", json=credentials),
        client.post("/api/v1/auth/login", json=credentials),
    )
    assert [result.status_code for result in results] == [200, 200]
    async with AsyncSessionLocal() as db:
        student = await db.scalar(statement)
        assert student.password_hash.startswith("$argon2id$")
    assert (await client.post("/api/v1/auth/login", json=credentials)).status_code == 200


async def test_admin_can_set_a_long_unicode_password(client: AsyncClient, admin_headers):
    credentials = {"username": "unicode-student", "password": "ậ" * 128}
    user = await client.post(
        "/api/v1/users", json={**credentials, "email": "utf8@example.com"}, headers=admin_headers
    )
    assert user.status_code == 201
    response = await client.patch(
        f"/api/v1/users/{user.json()['id']}", json={"password": None}, headers=admin_headers
    )
    assert response.status_code == 200
    assert (await client.post("/api/v1/auth/login", json=credentials)).status_code == 200


async def test_admin_can_disable_an_account_during_password_verification(
    client: AsyncClient, admin_headers, student_headers, monkeypatch
):
    user = await client.get("/api/v1/auth/me", headers=student_headers)
    entered, release = Event(), Event()

    def verify(*_):
        entered.set()
        return release.wait(5)

    monkeypatch.setattr(security, "verify_password", verify)
    login = asyncio.create_task(
        client.post("/api/v1/auth/login", json={"username": "student1", "password": "Passw0rd!"})
    )
    try:
        assert await asyncio.to_thread(entered.wait, 2)
        response = await client.delete(f"/api/v1/users/{user.json()['id']}", headers=admin_headers)
        assert response.status_code == 204
        assert not login.done()
    finally:
        release.set()
        response = await login
    assert response.status_code == 401


async def test_me(client: AsyncClient, student_headers):
    r = await client.get("/api/v1/auth/me", headers=student_headers)
    assert r.status_code == 200
    assert r.json()["role"] == "student"


async def test_protected_requires_token(client: AsyncClient):
    r = await client.get("/api/v1/auth/me")
    assert r.status_code == 401


async def test_refresh_flow(client: AsyncClient, admin_headers):
    r = await client.post("/api/v1/auth/login", json={"username": "admin", "password": "Passw0rd!"})
    # refresh token nằm trong cookie cr_refresh (HttpOnly), client tự gửi lại như browser
    r2 = await client.post("/api/v1/auth/refresh")
    assert r2.status_code == 200
    # access token không được dùng làm refresh token
    access = r.json()["access_token"]
    client.cookies.clear()
    r3 = await client.post("/api/v1/auth/refresh", headers={"Cookie": f"cr_refresh={access}"})
    assert r3.status_code == 401


async def test_admin_crud_user(client: AsyncClient, admin_headers):
    body = {
        "username": "sv001",
        "email": "sv001@uni.edu",
        "password": "Secret123",
        "role": "student",
    }
    r = await client.post("/api/v1/users", json=body, headers=admin_headers)
    assert r.status_code == 201, r.text
    uid = r.json()["id"]

    r = await client.post("/api/v1/users", json=body, headers=admin_headers)
    assert r.status_code == 409

    r = await client.get("/api/v1/users?role=student", headers=admin_headers)
    assert r.json()["total"] == 1

    r = await client.patch(
        f"/api/v1/users/{uid}", json={"full_name": "SV Một"}, headers=admin_headers
    )
    assert r.json()["full_name"] == "SV Một"

    other = {**body, "username": "sv002", "email": "sv002@uni.edu"}
    assert (
        await client.post("/api/v1/users", json=other, headers=admin_headers)
    ).status_code == 201
    r = await client.patch(
        f"/api/v1/users/{uid}", json={"email": other["email"]}, headers=admin_headers
    )
    assert r.status_code == 409
    saved = await client.get(f"/api/v1/users/{uid}", headers=admin_headers)
    assert saved.json()["email"] == body["email"]
    r = await client.patch(
        f"/api/v1/users/{uid}", json={"full_name": "a" * 121}, headers=admin_headers
    )
    assert r.status_code == 422

    admin = (await client.get("/api/v1/auth/me", headers=admin_headers)).json()
    for change in ({"role": "instructor"}, {"is_active": False}):
        r = await client.patch(f"/api/v1/users/{admin['id']}", json=change, headers=admin_headers)
        assert r.status_code == 400

    r = await client.delete(f"/api/v1/users/{uid}", headers=admin_headers)
    assert r.status_code == 204
    r = await client.get(f"/api/v1/users/{uid}", headers=admin_headers)
    assert r.json()["is_active"] is False


async def test_student_cannot_list_users(client: AsyncClient, student_headers):
    r = await client.get("/api/v1/users", headers=student_headers)
    assert r.status_code == 403
