"""Tests for production hardening: config validation, auth rate-limits, timing oracle,
request ID correlation, Redis/broker 503 guards, worker lock scope, and terminal lifecycle.
"""

from __future__ import annotations

import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Event
from unittest.mock import MagicMock, patch

import pytest
from httpx import AsyncClient
from kombu.exceptions import OperationalError as KombuOperationalError
from redis.exceptions import RedisError
from sqlalchemy import func, select
from starlette.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from app.api.routes import auth as auth_routes
from app.core import security
from app.core.config import Settings, settings
from app.db.base import utcnow
from app.db.session import AsyncSessionLocal, sync_session
from app.main import app, create_app
from app.models import (
    Award,
    Challenge,
    ChallengeType,
    CheckResult,
    LabOperation,
    Sandbox,
    SandboxNode,
    SandboxStatus,
    Scenario,
    User,
    UserRole,
)
from app.services import event_bus, ws_ticket
from app.workers.tasks.maintenance import collect_system_snapshot
from app.workers.tasks.scoring import run_checks


def test_prod_settings_fail_fast_on_weak_or_incomplete_secrets():
    strong_jwt = "x" * 32
    strong_flag = "y" * 16

    with pytest.raises(ValueError, match="CR_JWT_SECRET"):
        Settings(_env_file=None, env="prod", jwt_secret="change-me", flag_secret=strong_flag)

    with pytest.raises(ValueError, match="CR_JWT_SECRET"):
        Settings(_env_file=None, env="prod", jwt_secret="short", flag_secret=strong_flag)

    with pytest.raises(ValueError, match="CR_FLAG_SECRET"):
        Settings(_env_file=None, env="prod", jwt_secret=strong_jwt, flag_secret="dev-only-flag")

    with pytest.raises(ValueError, match="CR_DESKTOP_VNC_SECRET"):
        Settings(
            _env_file=None,
            env="prod",
            jwt_secret=strong_jwt,
            flag_secret=strong_flag,
            desktop_vnc_secret="too-short",
        )

    with pytest.raises(ValueError, match="CR_VPN_PUBLIC_HOST"):
        Settings(
            _env_file=None,
            env="prod",
            jwt_secret=strong_jwt,
            flag_secret=strong_flag,
            vpn_public_host="vpn.example.com",
        )

    with pytest.raises(ValueError, match="CR_VPN_PUBLIC_HOST"):
        Settings(
            _env_file=None,
            env="prod",
            jwt_secret=strong_jwt,
            flag_secret=strong_flag,
            vpn_peer_secret="v" * 32,
        )

    with pytest.raises(ValueError, match="CR_VPN_PEER_SECRET"):
        Settings(
            _env_file=None,
            env="prod",
            jwt_secret=strong_jwt,
            flag_secret=strong_flag,
            vpn_public_host="vpn.example.com",
            vpn_peer_secret="change-me",
        )

    prod_ok = Settings(
        _env_file=None,
        env="prod",
        jwt_secret=strong_jwt,
        flag_secret=strong_flag,
        desktop_vnc_secret="d" * 32,
        vpn_public_host="vpn.example.com",
        vpn_peer_secret="v" * 32,
        expose_docs="",
    )
    assert prod_ok.expose_docs is None
    assert prod_ok.docs_exposed is False
    prod_docs = Settings(
        _env_file=None,
        env="prod",
        jwt_secret=strong_jwt,
        flag_secret=strong_flag,
        expose_docs=True,
    )
    assert prod_docs.docs_exposed is True


def test_create_app_hides_docs_when_prod_default(monkeypatch):
    monkeypatch.setattr(settings, "env", "prod")
    monkeypatch.setattr(settings, "expose_docs", None)
    prod_app = create_app()
    assert prod_app.docs_url is None
    assert prod_app.redoc_url is None
    assert prod_app.openapi_url is None


async def test_request_id_middleware_propagates_and_sanitizes(client: AsyncClient):
    res1 = await client.get("/api/v1/health", headers={"X-Request-ID": "req-abc_123.ok"})
    assert res1.status_code == 200
    assert res1.headers["X-Request-ID"] == "req-abc_123.ok"

    res2 = await client.get("/api/v1/health", headers={"X-Request-ID": "bad\r\ninjection"})
    assert res2.status_code == 200
    generated = res2.headers["X-Request-ID"]
    assert len(generated) == 32
    assert generated.isalnum()

    res3 = await client.get("/api/v1/health", headers={"X-Request-ID": "a" * 65})
    assert res3.status_code == 200
    assert res3.headers["X-Request-ID"] != "a" * 65
    assert len(res3.headers["X-Request-ID"]) == 32


async def test_login_rate_limit_blocks_after_threshold_and_clears_on_success(
    client: AsyncClient, student_headers, monkeypatch
):
    monkeypatch.setattr(settings, "auth_rate_limit_account", 2)
    monkeypatch.setattr(settings, "auth_rate_limit_ip", 10)
    monkeypatch.setattr(settings, "auth_rate_limit_window_seconds", 60)

    r1 = await client.post("/api/v1/auth/login", json={"username": "student1", "password": "bad"})
    assert r1.status_code == 401
    # Successful login clears per-account counter before exceeding threshold.
    ok = await client.post(
        "/api/v1/auth/login", json={"username": "student1", "password": "Passw0rd!"}
    )
    assert ok.status_code == 200

    for _ in range(2):
        res = await client.post(
            "/api/v1/auth/login", json={"username": "student1", "password": "bad"}
        )
        assert res.status_code == 401
    blocked = await client.post(
        "/api/v1/auth/login", json={"username": "student1", "password": "Passw0rd!"}
    )
    assert blocked.status_code == 429
    assert blocked.headers.get("Retry-After") == "60"

    # Per-IP limit applies across distinct usernames (via /token too).
    monkeypatch.setattr(settings, "auth_rate_limit_account", 50)
    monkeypatch.setattr(settings, "auth_rate_limit_ip", 5)
    res_ip = await client.post(
        "/api/v1/auth/token", data={"username": "other-user", "password": "bad"}
    )
    assert res_ip.status_code == 429


async def test_login_rate_limit_fails_open_on_redis_outage(
    client: AsyncClient, student_headers, monkeypatch
):
    def broken_redis():
        raise RedisError("redis down")

    monkeypatch.setattr(event_bus, "get_async_redis", broken_redis)
    res = await client.post(
        "/api/v1/auth/login", json={"username": "student1", "password": "Passw0rd!"}
    )
    assert res.status_code == 200


async def test_timing_guard_runs_dummy_verify_for_missing_and_inactive_users(
    client: AsyncClient, monkeypatch
):
    calls: list[tuple[str, str]] = []
    real_verify = security.verify_password_async

    async def spy_verify(password: str, pw_hash: str) -> bool:
        calls.append((password, pw_hash))
        return await real_verify(password, pw_hash)

    monkeypatch.setattr(auth_routes, "verify_password_async", spy_verify)

    res = await client.post(
        "/api/v1/auth/login", json={"username": "does-not-exist", "password": "Secret123!"}
    )
    assert res.status_code == 401
    assert len(calls) == 1
    assert calls[0][1] == auth_routes._DUMMY_HASH

    async with AsyncSessionLocal() as db:
        db.add(
            User(
                username="inactive-user",
                email="inactive@example.com",
                password_hash=security.hash_password("Secret123!"),
                is_active=False,
            )
        )
        await db.commit()

    calls.clear()
    res2 = await client.post(
        "/api/v1/auth/login", json={"username": "inactive-user", "password": "Secret123!"}
    )
    assert res2.status_code == 401
    assert len(calls) == 1
    assert calls[0][1] == auth_routes._DUMMY_HASH


async def test_cloudflare_real_ip_header_requires_explicit_opt_in(
    client: AsyncClient, student_headers, monkeypatch
):
    from app.models import AuditLog

    monkeypatch.setattr(settings, "trust_cloudflare_headers", False)
    r1 = await client.post(
        "/api/v1/auth/login",
        json={"username": "student1", "password": "Passw0rd!"},
        headers={"CF-Connecting-IP": "198.51.100.42", "X-Forwarded-For": "203.0.113.9"},
    )
    assert r1.status_code == 200

    monkeypatch.setattr(settings, "trust_cloudflare_headers", True)
    r2 = await client.post(
        "/api/v1/auth/login",
        json={"username": "student1", "password": "Passw0rd!"},
        headers={"CF-Connecting-IP": "198.51.100.42", "X-Forwarded-For": "203.0.113.9"},
    )
    assert r2.status_code == 200

    # Invalid CF-Connecting-IP falls back safely to X-Forwarded-For.
    r3 = await client.post(
        "/api/v1/auth/login",
        json={"username": "student1", "password": "Passw0rd!"},
        headers={"CF-Connecting-IP": "not-an-ip", "X-Forwarded-For": "203.0.113.9"},
    )
    assert r3.status_code == 200

    async with AsyncSessionLocal() as db:
        logs = (
            await db.scalars(
                select(AuditLog)
                .where(AuditLog.action == "auth.login")
                .order_by(AuditLog.created_at)
            )
        ).all()
    assert [entry.detail["ip"] for entry in logs[-3:]] == [
        "203.0.113.9",
        "198.51.100.42",
        "203.0.113.9",
    ]


async def test_scoring_and_broker_routes_return_503_on_redis_or_celery_outage(
    client: AsyncClient, admin_headers, student_headers, monkeypatch
):
    async with AsyncSessionLocal() as db:
        student = await db.scalar(select(User).where(User.username == "student1"))
        sc = Scenario(slug="outage-lab", title="Outage", topology_yaml="{}")
        db.add(sc)
        await db.flush()
        sb = Sandbox(scenario_id=sc.id, owner_id=student.id, status=SandboxStatus.RUNNING)
        db.add(sb)
        await db.commit()
        sid = str(sb.id)

    monkeypatch.setattr(
        event_bus, "get_async_redis", lambda: (_ for _ in ()).throw(RedisError("down"))
    )

    flag_res = await client.post(
        f"/api/v1/sandboxes/{sid}/submissions",
        json={"challenge_key": "k1", "flag": "CR{x}"},
        headers=student_headers,
    )
    assert flag_res.status_code == 503

    checks_res = await client.post(
        f"/api/v1/sandboxes/{sid}/checks/run",
        headers=student_headers,
    )
    assert checks_res.status_code == 503

    monkeypatch.undo()
    broker_fail = MagicMock(side_effect=KombuOperationalError("broker down"))
    monkeypatch.setattr("app.workers.tasks.scoring.run_checks.delay", broker_fail)
    checks_broker_res = await client.post(
        f"/api/v1/sandboxes/{sid}/checks/run",
        headers=student_headers,
    )
    assert checks_broker_res.status_code == 503

    monkeypatch.setattr("app.workers.tasks.attacks.run_campaign.delay", broker_fail)
    campaign_broker_res = await client.post(
        f"/api/v1/sandboxes/{sid}/campaign/run",
        headers=admin_headers,
    )
    assert campaign_broker_res.status_code == 503

    monkeypatch.setattr("app.workers.tasks.maintenance.cleanup_orphans.delay", broker_fail)
    cleanup_res = await client.post("/api/v1/admin/cleanup", headers=admin_headers)
    assert cleanup_res.status_code == 503


async def test_token_form_rejects_oversized_credentials(client: AsyncClient):
    too_long = await client.post(
        "/api/v1/auth/token", data={"username": "u" * 129, "password": "secret"}
    )
    assert too_long.status_code == 422

    too_long_pw = await client.post(
        "/api/v1/auth/token", data={"username": "student1", "password": "p" * 1025}
    )
    assert too_long_pw.status_code == 422


async def test_node_terminal_closes_4409_when_expired_or_operation_pending():
    async with AsyncSessionLocal() as db:
        owner = User(
            username="term-owner",
            email="term@test.local",
            password_hash=security.hash_password("Passw0rd!"),
            role=UserRole.STUDENT,
        )
        sc = Scenario(
            slug="term-check",
            title="Term",
            topology_yaml=(
                "apiVersion: cyberrange.io/v1\nkind: Lab\nmetadata: { name: t, title: t }\n"
                "networks: [{ name: lan, subnet: 10.0.1.0/24 }]\n"
                "nodes:\n  - name: h1\n    kind: host\n    image: cyberrange/host:latest\n"
                "    interfaces: [{ name: eth1, network: lan, ip: 10.0.1.10/24 }]\n"
            ),
        )
        db.add_all([owner, sc])
        await db.flush()
        sb = Sandbox(
            scenario_id=sc.id,
            owner_id=owner.id,
            status=SandboxStatus.RUNNING,
            expires_at=utcnow() - timedelta(minutes=1),
        )
        db.add(sb)
        await db.flush()
        db.add(
            SandboxNode(
                sandbox_id=sb.id, name="h1", kind="host", status="running", container_name="c1"
            )
        )
        await db.commit()
        owner_id, sandbox_id = owner.id, sb.id

    async def connect_code() -> int:
        tok = await ws_ticket.issue(owner_id)
        with TestClient(app).websocket_connect(
            f"/ws/sandboxes/{sandbox_id}/nodes/h1/terminal?ticket={tok}"
        ) as ws:
            with pytest.raises(WebSocketDisconnect) as exc:
                ws.receive_text()
            return exc.value.code

    # Expired sandbox -> 4409
    assert await connect_code() == 4409

    # Valid expiry but pending operation on node -> 4409
    async with AsyncSessionLocal() as db:
        sb = await db.get(Sandbox, sandbox_id)
        sb.expires_at = utcnow() + timedelta(hours=1)
        db.add(
            LabOperation(
                id=uuid.uuid4(),
                sandbox_id=sandbox_id,
                action="node.restart",
                node="h1",
                status="running",
            )
        )
        await db.commit()

    assert await connect_code() == 4409


def test_run_checks_skips_stale_generation_and_releases_lease():
    with sync_session() as db:
        user = User(username="gen-owner", email="gen@example.org", password_hash="unused")
        sc = Scenario(slug="gen-check", title="Gen check", topology_yaml="{}")
        db.add_all([user, sc])
        db.flush()
        sb = Sandbox(
            scenario_id=sc.id,
            owner_id=user.id,
            status=SandboxStatus.RUNNING,
            runtime_state={"generation": "gen-1"},
            lifecycle_revision=1,
        )
        db.add(sb)
        db.flush()
        sid = sb.id
        db.add_all(
            [
                SandboxNode(sandbox_id=sid, name="pc", kind="host", container_name="fixture-pc"),
                Challenge(
                    scenario_id=sc.id,
                    key="health",
                    title="Health",
                    points=15,
                    type=ChallengeType.CHECK,
                    spec={"check": {"kind": "command", "node": "pc", "command": "true"}},
                ),
            ]
        )

    started = Event()
    release = Event()

    def slow_exec(*args, **kwargs):
        started.set()
        assert release.wait(5)
        return MagicMock(exit_code=0, output="")

    with (
        patch("app.workers.tasks.scoring.DockerRuntime") as runtime,
        patch("app.workers.tasks.scoring.event_bus.publish_sync"),
        ThreadPoolExecutor(max_workers=2) as pool,
    ):
        runtime.return_value.exec.side_effect = slow_exec
        fut = pool.submit(run_checks, str(sid))
        try:
            assert started.wait(5)
            # Duplicate concurrent worker call immediately skips via Redis lease.
            dup = pool.submit(run_checks, str(sid))
            assert dup.result(timeout=5) == []
            # Simulate sandbox reset advancing runtime_generation during exec.
            with sync_session() as db:
                current = db.get(Sandbox, sid)
                current.runtime_state = {"generation": "gen-2"}
                current.lifecycle_revision = 2
        finally:
            release.set()
        assert fut.result(timeout=5) == []

    with sync_session() as db:
        assert (
            db.scalar(select(func.count()).select_from(Award).where(Award.sandbox_id == sid)) == 0
        )
        assert (
            db.scalar(
                select(func.count()).select_from(CheckResult).where(CheckResult.sandbox_id == sid)
            )
            == 0
        )

    # Lease must be released so a subsequent check on gen-2 executes normally.
    with (
        patch("app.workers.tasks.scoring.DockerRuntime") as runtime,
        patch("app.workers.tasks.scoring.event_bus.publish_sync"),
    ):
        runtime.return_value.exec.return_value = MagicMock(exit_code=0, output="")
        assert run_checks(str(sid)) == [
            {"type": "check.result", "challenge": "health", "passed": True}
        ]


def test_collect_system_snapshot_uses_shared_sync_redis(monkeypatch):
    from app.services import system_service

    monkeypatch.setattr(system_service, "take_snapshot", lambda: {"containers": 2, "bridges": 1})
    snap = collect_system_snapshot()
    assert snap["containers"] == 2
    assert event_bus.get_sync_redis().get(system_service.SNAPSHOT_KEY) is not None
