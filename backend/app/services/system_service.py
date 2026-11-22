"""Số liệu tài nguyên host cho trang Admin › System (issue A14, Step 9).

Hai nguồn số liệu, vì API và worker chạy ở hai chỗ khác nhau (docker-compose.yml):

* **API** (container thường) đọc `/proc/meminfo`, `/proc/stat`, `/proc/loadavg`. Các file này KHÔNG bị
  namespace hóa -> trong container vẫn thấy số liệu của cả host, khớp `free -m` / `top` trên host.
* **Worker** (host netns, có Docker socket) mới thấy được bridge/veth và mọi container -> định kỳ
  (Celery beat) chụp `snapshot` và lưu vào Redis key `SNAPSHOT_KEY`; API chỉ việc đọc.
"""

from __future__ import annotations

import asyncio
import functools
import json
import time
from dataclasses import dataclass
from pathlib import Path

SNAPSHOT_KEY = "system:snapshot"
SNAPSHOT_TTL_SECONDS = 60  # worker chết -> snapshot hết hạn -> UI hiện "—" thay vì số cũ
PROC = Path("/proc")


# --------------------------------------------------------------------------- #
# /proc (chạy trong API)
# --------------------------------------------------------------------------- #
def read_meminfo(proc: Path = PROC) -> dict[str, int]:
    """/proc/meminfo -> {"MemTotal": kB, "MemAvailable": kB, ...}."""
    out: dict[str, int] = {}
    for line in (proc / "meminfo").read_text().splitlines():
        key, _, rest = line.partition(":")
        parts = rest.split()
        if parts:
            out[key] = int(parts[0])
    return out


def memory_mb(proc: Path = PROC) -> tuple[int, int, int]:
    """(total, used, available) theo MB. used = total - available — đúng cách `free` (procps 4) tính."""
    mi = read_meminfo(proc)
    total, avail = mi["MemTotal"], mi.get("MemAvailable", mi.get("MemFree", 0))
    return total // 1024, (total - avail) // 1024, avail // 1024


@dataclass(frozen=True)
class CpuTimes:
    idle: int  # idle + iowait
    total: int


def read_cpu_times(proc: Path = PROC) -> CpuTimes:
    """Dòng `cpu` đầu tiên của /proc/stat: user nice system idle iowait irq softirq steal ..."""
    fields = (proc / "stat").read_text().splitlines()[0].split()[1:]
    vals = [int(x) for x in fields[:8]]  # bỏ guest/guest_nice (đã nằm trong user/nice)
    return CpuTimes(idle=vals[3] + vals[4], total=sum(vals))


def cpu_percent_between(a: CpuTimes, b: CpuTimes) -> float:
    """% CPU bận giữa 2 lần đọc (cả host, mọi core)."""
    dt = b.total - a.total
    if dt <= 0:
        return 0.0
    return round(100.0 * (1 - (b.idle - a.idle) / dt), 1)


_last_cpu: tuple[float, CpuTimes] | None = None


async def cpu_percent(proc: Path = PROC, sample_seconds: float = 0.25) -> float:
    """% CPU từ lần gọi trước (UI poll 5 s) hoặc lấy mẫu `sample_seconds` nếu chưa có / quá cũ."""
    global _last_cpu
    now = time.monotonic()
    cur = read_cpu_times(proc)
    if _last_cpu is None or now - _last_cpu[0] > 60:
        prev = cur
        await asyncio.sleep(sample_seconds)
        cur = read_cpu_times(proc)
    else:
        prev = _last_cpu[1]
    _last_cpu = (time.monotonic(), cur)
    return cpu_percent_between(prev, cur)


def load_avg(proc: Path = PROC) -> list[float]:
    return [float(x) for x in (proc / "loadavg").read_text().split()[:3]]


# --------------------------------------------------------------------------- #
# Snapshot (worker ghi, API đọc)
# --------------------------------------------------------------------------- #
@functools.cache
def _snapshot_backends():
    """Docker client + network driver dùng chung trong 1 tiến trình worker.

    Beat gọi snapshot mỗi 10 s: tạo `DockerRuntime()` mới mỗi lần sẽ mở client Docker mới và in lại
    log khởi tạo -> tạo 1 lần cho mỗi tiến trình (prefork: mỗi child tự tạo, không chia sẻ qua fork).
    """
    from app.core.config import settings
    from orchestrator.network import get_driver
    from orchestrator.runtime import DockerRuntime

    return DockerRuntime(), get_driver(settings.network_driver)


def take_snapshot() -> dict:
    """Chạy trong WORKER: đếm container/bridge/veth do cyberrange quản lý."""
    runtime, driver = _snapshot_backends()
    containers = runtime.list_managed()
    try:
        managed = driver.list_managed()
    except NotImplementedError:  # driver chưa hỗ trợ liệt kê (vd docker fallback) -> UI hiện "—"
        managed = None
    return {
        "ts": time.time(),
        "containers": len(containers),
        "containers_running": sum(1 for c in containers if c.status == "running"),
        "bridges": len(managed["bridges"]) if managed else None,
        "veths": len(managed["veths"]) if managed else None,
    }


def encode_snapshot(snap: dict) -> str:
    return json.dumps(snap)


def decode_snapshot(raw: str | bytes | None, now: float | None = None) -> dict | None:
    """Giải mã snapshot + thêm `age_s` (độ trễ so với hiện tại). None nếu chưa có."""
    if not raw:
        return None
    snap = json.loads(raw)
    snap["age_s"] = round((now or time.time()) - snap.get("ts", 0), 1)
    return snap
