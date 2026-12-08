from __future__ import annotations

import uuid

import pytest
from httpx import AsyncClient
from sqlalchemy import select

from app.api.ws import routes as ws_routes
from app.core.security import create_token
from app.db.session import AsyncSessionLocal
from app.models import Assignment, Sandbox, SandboxStatus, User, UserRole
from app.services import scenario_bundle
from app.workers.tasks.attacks import resolve_attack_args
from tests.conftest import PASSWORD, _make_user, _token

SAMPLE_YAML = """
apiVersion: cyberrange.io/v1
kind: Lab
metadata:
  name: spec-upgrade-lab
  title: "Spec Upgrade Lab"
networks:
  - { name: lan1, subnet: 10.12.1.0/24 }
nodes:
  - name: h1
    kind: host
    image: cyberrange/host:latest
    interfaces:
      - { name: eth1, network: lan1, ip: 10.12.1.10/24 }
  - name: srv
    kind: server
    image: cyberrange/server:latest
    interfaces:
      - { name: eth1, network: lan1, ip: 10.12.1.20/24 }
challenges:
  - key: ping-check
    title: Reach server
    points: 50
    type: check
    check: { kind: ping, from: h1, target: 10.12.1.20 }
  - key: host-flag
    title: Capture secret
    points: 100
    type: flag
    flag:
      sha256: "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
"""


@pytest.mark.parametrize(
    ("overrides", "error_substr"),
    [
        ({"rhost": "169.254.169.254"}, "đích"),
        ({"rhosts": "192.168.1.1"}, "đích"),
        ({"host": "127.0.0.1"}, "đích"),
        ({"user": "root; id"}, "ký tự"),
        ({"user": "$(whoami)"}, "ký tự"),
        ({"count": True}, "không hợp lệ"),
        ({"count": "999999"}, "số nguyên"),
        ({"count": 90_000}, "giới hạn"),
    ],
)
def test_resolve_attack_args_blocks_destination_and_injection_overrides(
    overrides: dict, error_substr: str
) -> None:
    defaults = {
        "target": "10.0.1.10",
        "rhost": "10.0.1.10",
        "rhosts": "10.0.1.10",
        "host": "10.0.1.10",
        "user": "student",
        "count": 10,
    }
    with pytest.raises(ValueError, match=error_substr):
        resolve_attack_args(defaults, overrides)


def test_resolve_attack_args_allows_valid_non_destination_overrides() -> None:
    defaults = {"rhost": "10.0.1.10", "user": "student", "count": 5}
    resolved = resolve_attack_args(defaults, {"user": "admin", "count": 20})
    assert resolved == {"rhost": "10.0.1.10", "user": "admin", "count": 20}


async def test_validate_and_preview_reject_oversized_and_alias_yaml(
    client: AsyncClient, instructor_headers: dict[str, str]
) -> None:
    oversized = "a" * (scenario_bundle.MAX_UPLOAD + 1)
    for endpoint in ("/api/v1/scenarios/validate", "/api/v1/scenarios/preview"):
        resp = await client.post(
            endpoint,
            content=oversized,
            headers={**instructor_headers, "Content-Type": "text/plain"},
        )
        assert resp.status_code == 422

    alias_yaml = (
        "metadata:\n"
        "  l0: &l0 ['a','a','a','a','a']\n"
        "  l1: &l1 [*l0,*l0,*l0,*l0,*l0]\n"
        "  l2: &l2 [*l1,*l1,*l1,*l1,*l1]\n"
        "  l3: &l3 [*l2,*l2,*l2,*l2,*l2]\n"
        "  l4: &l4 [*l3,*l3,*l3,*l3,*l3]\n"
        "  l5: &l5 [*l4,*l4,*l4,*l4,*l4]\n"
        "  l6: &l6 [*l5,*l5,*l5,*l5,*l5]\n"
    )
    v_resp = await client.post(
        "/api/v1/scenarios/validate",
        content=alias_yaml,
        headers={**instructor_headers, "Content-Type": "text/plain"},
    )
    assert v_resp.status_code == 200
    assert v_resp.json()["valid"] is False

    p_resp = await client.post(
        "/api/v1/scenarios/preview",
        content=alias_yaml,
        headers={**instructor_headers, "Content-Type": "text/plain"},
    )
    assert p_resp.status_code == 422


async def test_change_password_and_admin_reset_revoke_previous_tokens(
    client: AsyncClient, admin_headers: dict[str, str], student_headers: dict[str, str]
) -> None:
    old_token = student_headers["Authorization"]

    bad_pw = await client.post(
        "/api/v1/auth/change-password",
        json={"current_password": "wrong-password", "new_password": "NewPassword123!"},
        headers=student_headers,
    )
    assert bad_pw.status_code == 401

    same_pw = await client.post(
        "/api/v1/auth/change-password",
        json={"current_password": PASSWORD, "new_password": PASSWORD},
        headers=student_headers,
    )
    assert same_pw.status_code == 400

    ok_pw = await client.post(
        "/api/v1/auth/change-password",
        json={"current_password": PASSWORD, "new_password": "NewPassword123!"},
        headers=student_headers,
    )
    assert ok_pw.status_code == 200
    new_headers = {"Authorization": f"Bearer {ok_pw.json()['access_token']}"}

    # Previous access token must now fail against current user dependency.
    assert (
        await client.get("/api/v1/auth/me", headers={"Authorization": old_token})
    ).status_code == 401
    # New token works.
    assert (await client.get("/api/v1/auth/me", headers=new_headers)).status_code == 200
    # Refresh cookie issued from old session must fail if tv mismatched (simulate stale refresh JWT).
    async with AsyncSessionLocal() as db:
        student = await db.scalar(select(User).where(User.username == "student1"))
        assert student is not None
        stale_refresh = create_token(
            str(student.id), student.role.value, "refresh", token_version=0
        )
        student_id = student.id

    client.cookies.set("cr_refresh", stale_refresh)
    stale_refresh_res = await client.post("/api/v1/auth/refresh")
    assert stale_refresh_res.status_code == 401
    client.cookies.clear()

    # Admin resetting student's password immediately invalidates `new_headers`.
    patch_res = await client.patch(
        f"/api/v1/users/{student_id}",
        json={"password": "ResetPassword999!"},
        headers=admin_headers,
    )
    assert patch_res.status_code == 200
    assert (await client.get("/api/v1/auth/me", headers=new_headers)).status_code == 401

    # Re-login with reset password succeeds and carries bumped token_version.
    relogin = await client.post(
        "/api/v1/auth/login",
        json={"username": "student1", "password": "ResetPassword999!"},
    )
    assert relogin.status_code == 200
    fresh_headers = {"Authorization": f"Bearer {relogin.json()['access_token']}"}

    # Deactivating invalidates active sessions as well.
    del_res = await client.delete(f"/api/v1/users/{student_id}", headers=admin_headers)
    assert del_res.status_code == 204
    assert (await client.get("/api/v1/auth/me", headers=fresh_headers)).status_code == 401


async def test_watch_account_detects_token_version_bump(monkeypatch) -> None:
    user = await _make_user("wsuser", UserRole.STUDENT)
    monkeypatch.setattr(ws_routes, "WS_ACCOUNT_CHECK_SECONDS", 0)
    async with AsyncSessionLocal() as db:
        row = await db.get(User, user.id)
        assert row is not None
        row.token_version += 1
        await db.commit()

    with pytest.raises(ws_routes.WebSocketException) as exc:
        await ws_routes._watch_account(user)
    assert exc.value.code == ws_routes.WS_UNAUTHORIZED


async def test_users_and_assignments_emit_sanitized_audit_and_page_filters(
    client: AsyncClient, admin_headers: dict[str, str], instructor_headers: dict[str, str]
) -> None:
    created = await client.post(
        "/api/v1/users",
        json={
            "username": "alice_sec",
            "email": "alice@example.com",
            "full_name": "Alice Sec",
            "password": "SecretValue123!",
            "role": "student",
        },
        headers=admin_headers,
    )
    assert created.status_code == 201
    uid = created.json()["id"]

    updated = await client.patch(
        f"/api/v1/users/{uid}",
        json={"password": "AnotherSecretValue123!", "full_name": "Alice Updated"},
        headers=admin_headers,
    )
    assert updated.status_code == 200

    sc = await client.post(
        "/api/v1/scenarios",
        json={"topology_yaml": SAMPLE_YAML, "is_published": True},
        headers=instructor_headers,
    )
    assert sc.status_code == 201
    sc_id = sc.json()["id"]

    assigned = await client.post(
        "/api/v1/assignments",
        json={"scenario_id": sc_id, "student_ids": [uid]},
        headers=instructor_headers,
    )
    assert assigned.status_code == 201
    assignment_id = assigned.json()[0]["id"]

    unassigned = await client.delete(
        f"/api/v1/assignments/{assignment_id}",
        headers=instructor_headers,
    )
    assert unassigned.status_code == 204

    # Non-admin remains forbidden on /admin/audit/page.
    assert (
        await client.get("/api/v1/admin/audit/page", headers=instructor_headers)
    ).status_code == 403

    page_users = await client.get(
        "/api/v1/admin/audit/page?action_prefix=user.&q=alice_sec",
        headers=admin_headers,
    )
    assert page_users.status_code == 200
    body = page_users.json()
    assert body["total"] >= 2
    assert all(item["action"].startswith("user.") for item in body["items"])
    assert any(item["username"] == "admin" for item in body["items"])
    assert "SecretValue123!" not in page_users.text
    assert "AnotherSecretValue123!" not in page_users.text

    page_assign = await client.get(
        "/api/v1/admin/audit/page?action_prefix=assignment.",
        headers=admin_headers,
    )
    assert page_assign.status_code == 200
    actions = {item["action"] for item in page_assign.json()["items"]}
    assert {"assignment.create", "assignment.delete"} <= actions


async def test_scenario_progress_matrix_and_topology_metadata(
    client: AsyncClient, instructor_headers: dict[str, str], student_headers: dict[str, str]
) -> None:
    sc = await client.post(
        "/api/v1/scenarios",
        json={"topology_yaml": SAMPLE_YAML, "is_published": True},
        headers=instructor_headers,
    )
    assert sc.status_code == 201
    sc_id = sc.json()["id"]

    s2 = await _make_user("student2", UserRole.STUDENT)
    s2_headers = await _token(client, "student2")
    assert s2_headers

    async with AsyncSessionLocal() as db:
        s1 = await db.scalar(select(User).where(User.username == "student1"))
        teacher = await db.scalar(select(User).where(User.username == "teacher"))
        assert s1 is not None and teacher is not None
        db.add(Assignment(scenario_id=uuid.UUID(sc_id), student_id=s1.id, assigned_by=teacher.id))
        db.add(Assignment(scenario_id=uuid.UUID(sc_id), student_id=s2.id, assigned_by=teacher.id))
        sb_student = Sandbox(
            scenario_id=uuid.UUID(sc_id),
            owner_id=s1.id,
            status=SandboxStatus.RUNNING,
        )
        sb_staff = Sandbox(
            scenario_id=uuid.UUID(sc_id),
            owner_id=teacher.id,
            status=SandboxStatus.RUNNING,
        )
        db.add_all([sb_student, sb_staff])
        await db.commit()
        sb_id = sb_student.id

    # Manual grade challenge on student1 sandbox.
    grade = await client.post(
        f"/api/v1/sandboxes/{sb_id}/grade",
        json={"challenge_key": "ping-check"},
        headers=instructor_headers,
    )
    assert grade.status_code == 200

    # Student topology payload includes scenario_title and expires_at.
    topo = await client.get(f"/api/v1/sandboxes/{sb_id}/topology", headers=student_headers)
    assert topo.status_code == 200
    assert topo.json()["scenario_title"] == "Spec Upgrade Lab"
    assert "expires_at" in topo.json()

    # Progress matrix is staff-only.
    assert (
        await client.get(f"/api/v1/scenarios/{sc_id}/progress", headers=student_headers)
    ).status_code == 403

    prog = await client.get(f"/api/v1/scenarios/{sc_id}/progress", headers=instructor_headers)
    assert prog.status_code == 200
    data = prog.json()
    assert data["title"] == "Spec Upgrade Lab"
    assert data["total_points"] == 150
    assert [c["key"] for c in data["challenges"]] == ["ping-check", "host-flag"]
    # Staff test sandbox must not appear in student progress list.
    usernames = [s["username"] for s in data["students"]]
    assert usernames == ["student1", "student2"]
    assert data["students"][0]["score"] == 50
    assert data["students"][0]["solved_keys"] == ["ping-check"]
    assert data["students"][1]["score"] == 0
    assert data["students"][1]["sandbox_id"] is None
