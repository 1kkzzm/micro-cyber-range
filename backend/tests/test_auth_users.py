from httpx import AsyncClient


async def test_health(client: AsyncClient):
    r = await client.get("/api/v1/health")
    assert r.status_code == 200
    assert r.json() == {"status": "ok"}


async def test_login_wrong_password(client: AsyncClient, admin_headers):
    r = await client.post("/api/v1/auth/login", json={"username": "admin", "password": "nope"})
    assert r.status_code == 401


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

    r = await client.delete(f"/api/v1/users/{uid}", headers=admin_headers)
    assert r.status_code == 204
    r = await client.get(f"/api/v1/users/{uid}", headers=admin_headers)
    assert r.json()["is_active"] is False


async def test_student_cannot_list_users(client: AsyncClient, student_headers):
    r = await client.get("/api/v1/users", headers=student_headers)
    assert r.status_code == 403


async def test_update_user_preserves_fields_and_handles_conflicts(
    client, admin_headers, student_headers
):
    admin = (await client.get("/api/v1/auth/me", headers=admin_headers)).json()
    student = (await client.get("/api/v1/auth/me", headers=student_headers)).json()
    path = f"/api/v1/users/{student['id']}"
    # PATCH accepts null for optional fields, including when changing a different field.
    changed = await client.patch(
        path,
        json={"email": None, "password": None, "is_active": None, "full_name": "Student"},
        headers=admin_headers,
    )
    assert changed.status_code == 200
    assert changed.json() == {**student, "full_name": "Student"}
    # Use a public TLD so email validation reaches the database uniqueness check.
    admin_path = f"/api/v1/users/{admin['id']}"
    email = "someone@example.edu"
    assert (
        await client.patch(admin_path, json={"email": email}, headers=admin_headers)
    ).status_code == 200
    assert (
        await client.patch(path, json={"email": email}, headers=admin_headers)
    ).status_code == 409
    assert (await client.get(path, headers=admin_headers)).json() == changed.json()
    assert (
        await client.patch(admin_path, json={"is_active": False}, headers=admin_headers)
    ).status_code == 400
    for role in ("student", "instructor"):
        response = await client.patch(admin_path, json={"role": role}, headers=admin_headers)
        assert response.status_code == 400
    assert (await client.get(admin_path, headers=admin_headers)).json()["role"] == "admin"
    assert (await client.get("/api/v1/users", headers=admin_headers)).status_code == 200


async def test_password_limit_counts_utf8_bytes(client, admin_headers):
    body = {"username": "limit", "email": "limit@example.edu", "password": "é" * 36}
    created = await client.post("/api/v1/users", json=body, headers=admin_headers)
    assert created.status_code == 201
    too_long = body["password"] + "x"
    for path, method, data in [
        ("/api/v1/users", "post", {**body, "password": too_long}),
        (f"/api/v1/users/{created.json()['id']}", "patch", {"password": too_long}),
    ]:
        assert (
            await client.request(method, path, json=data, headers=admin_headers)
        ).status_code == 422
    login = await client.post(
        "/api/v1/auth/login", json={"username": "limit", "password": body["password"]}
    )
    assert login.status_code == 200
