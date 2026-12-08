"""Admin › System (A14): GET /admin/system, POST /admin/cleanup + hàm đọc /proc."""

import json
import time
from pathlib import Path
from types import SimpleNamespace

import docker
import fakeredis
import pytest
from httpx import AsyncClient
from redis.exceptions import ConnectionError as RedisConnectionError

from app.api.routes import admin as admin_routes
from app.core.config import settings
from app.services import system_service

MEMINFO = """MemTotal:        6067200 kB
MemFree:         2083840 kB
MemAvailable:    5352448 kB
Buffers:           70000 kB
Cached:          3200000 kB
"""
STAT_1 = "cpu  1000 0 500 8000 500 0 0 0 0 0\ncpu0 1000 0 500 8000 500 0 0 0 0 0\n"
STAT_2 = "cpu  1300 0 600 8500 600 0 0 0 0 0\ncpu0 1300 0 600 8500 600 0 0 0 0 0\n"


@pytest.fixture
def fake_proc(tmp_path: Path) -> Path:
    (tmp_path / "meminfo").write_text(MEMINFO)
    (tmp_path / "stat").write_text(STAT_1)
    (tmp_path / "loadavg").write_text("0.42 0.30 0.10 1/234 5678\n")
    return tmp_path


# --------------------------------------------------------------------------- #
# Hàm thuần đọc /proc
# --------------------------------------------------------------------------- #
def test_memory_mb_like_free(fake_proc: Path):
    total, used, avail = system_service.memory_mb(fake_proc)
    assert (total, avail) == (6067200 // 1024, 5352448 // 1024)
    assert used == (6067200 - 5352448) // 1024  # procps 4: used = total - available


def test_cpu_percent_between(fake_proc: Path):
    a = system_service.read_cpu_times(fake_proc)
    (fake_proc / "stat").write_text(STAT_2)
    b = system_service.read_cpu_times(fake_proc)
    # tổng tăng 1000, idle(+iowait) tăng 600 -> bận 40%
    assert system_service.cpu_percent_between(a, b) == 40.0
    assert system_service.cpu_percent_between(b, b) == 0.0


async def test_cold_cpu_sample_leaves_time_for_api(fake_proc: Path, monkeypatch):
    async def advance_cpu(seconds: float) -> None:
        assert 0 < seconds <= 0.1
        (fake_proc / "stat").write_text(STAT_2)

    monkeypatch.setattr(system_service, "_last_cpu", None)
    monkeypatch.setattr(system_service, "asyncio", SimpleNamespace(sleep=advance_cpu))

    assert await system_service.cpu_percent(fake_proc) == 40.0


def test_load_avg(fake_proc: Path):
    assert system_service.load_avg(fake_proc) == [0.42, 0.30, 0.10]


def _mem_stats(usage_mb: int, inactive_mb: int) -> dict:
    mb = 1024 * 1024
    return {"memory_stats": {"usage": usage_mb * mb, "stats": {"inactive_file": inactive_mb * mb}}}


class _FakeClient:
    """Docker client giả: 2 service compose đang chạy + stats theo id container."""

    STATS = {"api": _mem_stats(100, 10), "pg": _mem_stats(50, 0), "n1": _mem_stats(30, 5)}

    def __init__(self):
        self.containers = SimpleNamespace(list=self._list)
        self.api = SimpleNamespace(stats=self._stats)
        self.list_filters = None

    def _list(self, *, filters, sparse):
        assert sparse
        self.list_filters = filters
        return [
            SimpleNamespace(id="api", status="running"),
            SimpleNamespace(id="pg", status="running"),
        ]

    def _stats(self, cid, stream, one_shot):
        assert stream is False and one_shot is True
        return self.STATS[cid]


class _FakeRuntime:
    def __init__(self):
        self.client = _FakeClient()

    def list_managed(self):
        return [
            SimpleNamespace(id="n1", status="running"),
            SimpleNamespace(id="n2", status="exited"),
        ]


class _FakeDriver:
    def list_managed(self):
        return {"bridges": ["cbaaaaaa00"], "veths": ["cvaaaaaa000", "cvaaaaaa010"], "rules": []}


class _NoListDriver:
    def list_managed(self):
        raise NotImplementedError


def test_take_snapshot_counts(monkeypatch):
    monkeypatch.setattr(
        system_service, "_snapshot_backends", lambda: (_FakeRuntime(), _FakeDriver())
    )
    snap = system_service.take_snapshot()
    assert (snap["containers"], snap["containers_running"]) == (2, 1)
    assert (snap["bridges"], snap["veths"]) == (1, 2)
    # Chỉ RAM container của Cyber Range, trừ page cache rảnh; container đã dừng không tính.
    assert snap["mem_platform_mb"] == 90 + 50
    assert snap["mem_sandboxes_mb"] == 25


def test_take_snapshot_filters_compose_project(monkeypatch):
    runtime = _FakeRuntime()
    monkeypatch.setattr(system_service, "_snapshot_backends", lambda: (runtime, _FakeDriver()))
    system_service.take_snapshot()
    assert runtime.client.list_filters == {"label": "com.docker.compose.project=cyberrange"}


def test_take_snapshot_with_separate_platform_daemon(monkeypatch):
    runtime = _FakeRuntime()
    runtime.client.STATS = {"n1": _mem_stats(30, 5)}
    platform = _FakeClient()
    platform.STATS = {"api": _mem_stats(100, 10), "pg": _mem_stats(50, 0)}
    host = "unix:///run/platform-metrics/docker.sock"
    monkeypatch.setattr(settings, "platform_docker_host", host)
    monkeypatch.setattr(system_service, "_snapshot_backends", lambda: (runtime, _FakeDriver()))

    def platform_client(configured_host):
        assert configured_host == host
        return platform

    monkeypatch.setattr(system_service, "_platform_client", platform_client)
    snap = system_service.take_snapshot()
    assert snap["mem_platform_mb"] == 140 and snap["mem_sandboxes_mb"] == 25
    assert platform.list_filters == {"label": "com.docker.compose.project=cyberrange"}
    assert runtime.client.list_filters is None

    def unavailable(*, filters, sparse):
        raise docker.errors.DockerException("platform daemon unavailable")

    platform.containers.list = unavailable
    snap = system_service.take_snapshot()
    assert snap["mem_platform_mb"] is None and snap["mem_sandboxes_mb"] == 25
    assert (snap["containers_running"], snap["bridges"], snap["veths"]) == (1, 1, 2)


def test_container_mem_bytes_cgroup_v1_and_empty():
    v1 = {"memory_stats": {"usage": 1000, "stats": {"total_inactive_file": 300}}}
    assert system_service.container_mem_bytes(v1) == 700
    assert system_service.container_mem_bytes({}) == 0


def test_take_snapshot_driver_without_listing(monkeypatch):
    """Driver fallback chưa liệt kê được bridge/veth -> số đếm None, không làm hỏng task."""
    monkeypatch.setattr(
        system_service, "_snapshot_backends", lambda: (_FakeRuntime(), _NoListDriver())
    )
    snap = system_service.take_snapshot()
    assert snap["containers"] == 2 and snap["bridges"] is None and snap["veths"] is None


def test_decode_snapshot_age():
    raw = json.dumps({"ts": 100.0, "containers": 3, "bridges": 2, "veths": 4})
    snap = system_service.decode_snapshot(raw, now=112.5)
    assert snap["age_s"] == 12.5 and snap["bridges"] == 2
    assert system_service.decode_snapshot(None) is None


# --------------------------------------------------------------------------- #
# API
# --------------------------------------------------------------------------- #
@pytest.fixture
def patched_system(monkeypatch):
    """/proc cố định + Redis giả (fakeredis) cho route admin."""
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)

    async def fake_cpu() -> float:
        return 12.5

    monkeypatch.setattr(system_service, "memory_mb", lambda: (5925, 697, 5228))
    monkeypatch.setattr(system_service, "load_avg", lambda: [0.1, 0.2, 0.3])
    monkeypatch.setattr(system_service, "cpu_percent", fake_cpu)
    monkeypatch.setattr(admin_routes, "get_async_redis", lambda: redis)
    return redis


async def test_system_requires_admin(client: AsyncClient, student_headers, instructor_headers):
    for h in (student_headers, instructor_headers):
        r = await client.get("/api/v1/admin/system", headers=h)
        assert r.status_code == 403


async def test_system_stats_with_snapshot(client: AsyncClient, admin_headers, patched_system):
    snap = {
        "ts": time.time() - 3,
        "containers": 5,
        "containers_running": 5,
        "bridges": 2,
        "veths": 6,
        "mem_platform_mb": 640,
        "mem_sandboxes_mb": 210,
    }
    await patched_system.set(system_service.SNAPSHOT_KEY, json.dumps(snap))
    r = await client.get("/api/v1/admin/system", headers=admin_headers)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["mem_total_mb"] == 5925 and body["mem_used_mb"] == 697
    assert body["mem_available_mb"] == 5228
    assert body["cpu_percent"] == 12.5 and body["load_avg"] == [0.1, 0.2, 0.3]
    assert body["active_sandboxes"] == 0
    assert (body["containers"], body["bridges"], body["veths"]) == (5, 2, 6)
    assert (body["app_mem_platform_mb"], body["app_mem_sandboxes_mb"]) == (640, 210)
    assert 2 <= body["snapshot_age_s"] < 30


async def test_system_stats_without_snapshot(client: AsyncClient, admin_headers, patched_system):
    r = await client.get("/api/v1/admin/system", headers=admin_headers)
    assert r.status_code == 200
    body = r.json()
    assert body["containers"] is None and body["bridges"] is None and body["snapshot_age_s"] is None
    assert body["app_mem_platform_mb"] is None and body["app_mem_sandboxes_mb"] is None
    assert body["mem_total_mb"] == 5925  # CPU/RAM vẫn có


async def test_system_stats_redis_down(
    client: AsyncClient, admin_headers, patched_system, monkeypatch
):
    class Broken:
        async def get(self, key):
            raise RedisConnectionError("down")

    monkeypatch.setattr(admin_routes, "get_async_redis", lambda: Broken())
    r = await client.get("/api/v1/admin/system", headers=admin_headers)
    assert r.status_code == 200 and r.json()["bridges"] is None


async def test_cleanup_queues_job(client: AsyncClient, admin_headers, student_headers, monkeypatch):
    from app.workers.tasks import maintenance

    calls = []

    def fake_delay(**kwargs):
        calls.append(kwargs)
        return SimpleNamespace(id="job-123")

    monkeypatch.setattr(maintenance.cleanup_orphans, "delay", fake_delay)

    r = await client.post("/api/v1/admin/cleanup", headers=student_headers)
    assert r.status_code == 403

    r = await client.post("/api/v1/admin/cleanup", headers=admin_headers)
    assert r.status_code == 202
    assert r.json() == {"job_id": "job-123", "status": "queued"}
    r = await client.post(
        "/api/v1/admin/cleanup", json={"prune_storage": True}, headers=admin_headers
    )
    assert r.status_code == 202
    assert calls == [{"prune_storage": False}, {"prune_storage": True}]
