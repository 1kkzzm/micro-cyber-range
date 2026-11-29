"""Đo latency terminal qua WebSocket (Spec 3.9 #4: < 100ms).

Gửi từng byte bằng frame binary tới một phiên TTY riêng chạy cat ở chế độ raw.
Đo round-trip qua gateway, bỏ warm-up, báo cáo p50/p95/p99/mean/max và ghi CSV.
Yêu cầu một node shell thử có stty và cat.

Chạy: CR_BASE=http://localhost:8080 CR_USER=sv01 CR_PASS=... CR_SANDBOX=<id> CR_NODE=h1 \
      uv run pytest tests/e2e/test_latency.py -s
"""

from __future__ import annotations

import asyncio
import csv
import os
import platform
import statistics
import time
from pathlib import Path
from typing import Any
from urllib.parse import quote, urlencode, urlsplit, urlunsplit

import httpx
import pytest
import websockets

pytestmark = pytest.mark.skipif(
    "CR_SANDBOX" not in os.environ, reason="cần stack + sandbox đang chạy"
)

_PROBE_CHARS = "abcdefghijklmnopqrstuvwxyz"
_KEY_TIMEOUT_SEC = 2.0
_READY = b"cr-latency-ready\n"


def _post(
    base: str,
    path: str,
    body: dict[str, Any] | None = None,
    token: str | None = None,
) -> dict[str, Any]:
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    url = f"{base}/api/v1{path}"
    resp = httpx.post(url, json=body or {}, headers=headers, timeout=10.0)
    resp.raise_for_status()
    return resp.json()


def _to_bytes(chunk: bytes | str) -> bytes:
    if isinstance(chunk, bytes):
        return chunk
    return chunk.encode("utf-8", errors="replace")


async def _reply_terminal_queries(ws: Any, data: bytes) -> None:
    """Trả lời chuỗi hỏi CPR/DA giống xterm.js để shell không chờ phản hồi terminal."""
    if b"\x1b[6n" in data:
        await ws.send(b"\x1b[1;1R")
    if b"\x1b[>c" in data or b"\x1b[c" in data:
        await ws.send(b"\x1b[?1;0c")


async def _prepare_terminal(ws: Any) -> None:
    """Đợi shell, xử lý truy vấn terminal rồi chạy echo byte riêng cho phiên đo."""
    buf = b""
    async with asyncio.timeout(5.0):
        while b"# " not in buf and b"$ " not in buf:
            data = _to_bytes(await ws.recv())
            await _reply_terminal_queries(ws, data)
            buf = (buf + data)[-4096:]

        while True:
            try:
                async with asyncio.timeout(0.2):
                    data = _to_bytes(await ws.recv())
                    await _reply_terminal_queries(ws, data)
            except TimeoutError:
                break

        # Marker được tạo bởi printf, nên echo của dòng lệnh không khớp marker.
        await ws.send(b"stty raw -echo && printf 'cr-%s-ready\\n' latency && exec cat\n")
        buf = b""
        while not buf.endswith(_READY):
            buf = (buf + _to_bytes(await ws.recv()))[-4096:]


async def _measure(
    n_samples: int, warmup: int
) -> tuple[list[float], list[tuple[int, str, str, str]]]:
    base = os.environ.get("CR_BASE", "http://localhost:8080").rstrip("/")
    user = os.environ["CR_USER"]
    passwd = os.environ["CR_PASS"]
    sandbox_id = os.environ["CR_SANDBOX"]
    node = os.environ.get("CR_NODE", "h1")
    gateway = urlsplit(base)
    assert gateway.scheme in {"http", "https"} and gateway.hostname, "CR_BASE phải là URL gateway"
    has_suffix = any((gateway.path, gateway.query, gateway.fragment, gateway.username))
    assert not has_suffix, "CR_BASE chỉ gồm scheme, host và cổng"

    login_data = _post(base, "/auth/login", {"username": user, "password": passwd})
    token = login_data["access_token"]
    ticket = _post(base, "/auth/ws-ticket", token=token)["ticket"]
    ws_path = f"/ws/sandboxes/{quote(sandbox_id, safe='')}/nodes/{quote(node, safe='')}/terminal"
    scheme = "wss" if gateway.scheme == "https" else "ws"
    ws_url = urlunsplit((scheme, gateway.netloc, ws_path, urlencode({"ticket": ticket}), ""))

    samples: list[float] = []
    rows: list[tuple[int, str, str, str]] = []

    async with websockets.connect(ws_url) as ws:
        await _prepare_terminal(ws)

        for seq in range(-warmup, n_samples):
            ch = _PROBE_CHARS[seq % len(_PROBE_CHARS)]
            target = ch.encode("ascii")
            t0 = time.perf_counter()
            status = "ok"
            try:
                async with asyncio.timeout(_KEY_TIMEOUT_SEC):
                    await ws.send(target)
                    if await ws.recv() != target:
                        status = "unexpected_echo"
            except TimeoutError:
                status = "timeout"
            except websockets.ConnectionClosed:
                status = "closed"

            if status != "ok":
                if seq < 0:
                    print(f"Warm-up dừng ở lần {seq + warmup + 1}: {status}")
                else:
                    rows.append((seq, ch, "", status))
                # Echo đến muộn không được tính cho mẫu kế tiếp.
                break

            if seq >= 0:
                latency_ms = (time.perf_counter() - t0) * 1000
                samples.append(latency_ms)
                rows.append((seq, ch, f"{latency_ms:.3f}", "ok"))

    rows.extend(
        (seq, _PROBE_CHARS[seq % len(_PROBE_CHARS)], "", "not_run")
        for seq in range(len(rows), n_samples)
    )
    return samples, rows


def _resolve_csv_out() -> Path:
    custom = os.environ.get("CR_CSV_OUT")
    if custom:
        return Path(custom)
    return Path(__file__).resolve().parents[2] / "docs/report/data/terminal_latency.csv"


def _compute_percentiles(samples: list[float]) -> tuple[float, float, float]:
    if len(samples) == 1:
        return samples[0], samples[0], samples[0]
    q = statistics.quantiles(samples, n=100, method="inclusive")
    return q[49], q[94], q[98]


def test_terminal_keystroke_latency() -> None:
    n_samples = int(os.environ.get("CR_SAMPLES", "200"))
    warmup = int(os.environ.get("CR_WARMUP", "10"))
    assert n_samples > 0 and warmup >= 0, "CR_SAMPLES phải dương, CR_WARMUP không được âm"
    samples, rows = asyncio.run(_measure(n_samples, warmup))
    failures = [status for _, _, _, status in rows if status != "ok"]
    timeouts = failures.count("timeout")

    out_path = _resolve_csv_out()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with out_path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["seq", "char", "latency_ms", "status"])
        writer.writerows(rows)

    env_info = f"{platform.platform()} | cpu={os.cpu_count()}"
    if samples:
        p50, p95, p99 = _compute_percentiles(samples)
        mean_ms = statistics.mean(samples)
        max_ms = max(samples)
        print(
            f"\n[{env_info}] warmup={warmup} n_ok={len(samples)} timeouts={timeouts} "
            f"p50={p50:.2f}ms p95={p95:.2f}ms p99={p99:.2f}ms "
            f"mean={mean_ms:.2f}ms max={max_ms:.2f}ms -> {out_path}"
        )
    else:
        p95 = float("inf")
        print(f"\n[{env_info}] n_ok=0 timeouts={timeouts} -> {out_path}")

    if failures:
        pytest.fail(f"{len(samples)}/{n_samples} mẫu hợp lệ, lỗi đầu tiên: {failures[0]}")
    assert p95 < 100.0, f"p95 {p95:.2f} ms vượt ngưỡng 100.0 ms"
