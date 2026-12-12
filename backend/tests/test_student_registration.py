import secrets

import pytest

from app.api.routes import auth


def student():
    return dict(
        username="learner.1",
        email="learner@example.org",
        full_name="Learner One",
        password=secrets.token_urlsafe(20),
    )


async def test_registration_starts_with_empty_classroom(client, admin_headers):
    data = student()
    url = "/api/v1/auth/register"
    created = await client.post(url, json=data)
    assert created.status_code == 201
    assert created.json() == {"username": data["username"]}
    for duplicate in ({"email": "other@example.org"}, {"username": "other"}):
        assert (await client.post(url, json={**data, **duplicate})).status_code == 409
    login = await client.post(
        "/api/v1/auth/login", json={key: data[key] for key in ("username", "password")}
    )
    assert login.status_code == 200
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
    me = (await client.get("/api/v1/auth/me", headers=headers)).json()
    assert me["role"] == "student" and me["is_active"]
    assert (await client.get("/api/v1/scenarios", headers=headers)).json()["total"] == 0
    assert (await client.get("/api/v1/users", headers=headers)).status_code == 403
    found = await client.get("/api/v1/users?q=learner", headers=admin_headers)
    assert found.json()["total"] == 1


@pytest.mark.parametrize(
    "invalid",
    [
        {"role": "instructor"},
        {"is_active": True},
        {"username": " "},
        {"email": "bad"},
        {"password": "x3k7"},
    ],
)
async def test_invalid_registration(client, invalid):
    body = {**student(), **invalid}
    response = await client.post("/api/v1/auth/register", json=body)
    assert response.status_code == 422
    assert body["password"] not in response.text


async def test_registration_throttled_before_hashing(client, monkeypatch):
    async def full(*args):
        return False

    monkeypatch.setattr(auth, "_sliding_window_allow", full)
    response = await client.post("/api/v1/auth/register", json=student())
    assert response.status_code == 429
    assert int(response.headers["retry-after"]) > 0


async def test_registration_unavailable_without_limiter(client, monkeypatch):
    async def unavailable(*args):
        raise TimeoutError

    monkeypatch.setattr(auth, "_sliding_window_allow", unavailable)
    response = await client.post("/api/v1/auth/register", json=student())
    assert response.status_code == 503
