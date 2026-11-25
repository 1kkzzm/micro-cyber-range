"""Đo latency terminal qua WebSocket (Spec 3.9 #4: < 100ms).

Phương pháp: gửi 1 ký tự in được bằng frame binary (echo của TTY trả lại đúng ký tự đó),
đo round-trip từ lúc gửi đến lúc nhận lại. Lặp N lần (mặc định 200), tách riêng số mẫu
timeout, báo cáo p50/p95/p99/mean/max và ghi CSV kết quả.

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

import httpx
import pytest
import websockets

pytestmark = pytest.mark.skipif(
    "CR_SANDBOX" not in os.environ, reason="cần stack + sandbox đang chạy"
)

_PROBE_CHARS = "abcdefghijklmnopqrstuvwxyz"
_KEY_TIMEOUT_SEC = 2.0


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
    """Đợi prompt khởi tạo và dọn sạch output dư trước khi bắt đầu vòng đo."""
    buf = b""
    async with asyncio.timeout(5.0):
        while b"#" not in buf and b"$" not in buf:
            data = _to_bytes(await ws.recv())
            await _reply_terminal_queries(ws, data)
            buf += data

    # Gửi newline thử và đọc tới khi im lặng 0.2s để đảm bảo buffer sạch trước lúc đo.
    await ws.send(b"\n")
    while True:
        try:
            async with asyncio.timeout(0.2):
                data = _to_bytes(await ws.recv())
                await _reply_terminal_queries(ws, data)
        except TimeoutError:
            break


async def _drain_backspace_echo(ws: Any) -> None:
    """Đọc bỏ echo backspace để prompt không dài ra và buffer không còn byte thừa."""
    buf = b""
    try:
        async with asyncio.timeout(0.5):
            while b"\x08" not in buf:
                data = _to_bytes(await ws.recv())
                await _reply_terminal_queries(ws, data)
                buf += data
    except TimeoutError:
        return

    # TTY thường trả `\x08 \x08`; xả nốt phần dư nếu tách thành nhiều frame sát nhau.
    while True:
        try:
            async with asyncio.timeout(0.01):
                data = _to_bytes(await ws.recv())
                await _reply_terminal_queries(ws, data)
        except TimeoutError:
            break


async def _measure(
    n_samples: int,
) -> tuple[list[float], int, list[tuple[int, str, str, str]]]:
    base = os.environ.get("CR_BASE", "http://localhost:8080").rstrip("/")
    user = os.environ["CR_USER"]
    passwd = os.environ["CR_PASS"]
    sandbox_id = os.environ["CR_SANDBOX"]
    node = os.environ.get("CR_NODE", "h1")

    login_data = _post(base, "/auth/login", {"username": user, "password": passwd})
    token = login_data["access_token"]
    ticket = _post(base, "/auth/ws-ticket", token=token)["ticket"]
    ws_base = base.replace("http", "ws", 1)
    ws_path = f"/ws/sandboxes/{sandbox_id}/nodes/{node}/terminal?ticket={ticket}"
    ws_url = f"{ws_base}{ws_path}"

    samples: list[float] = []
    rows: list[tuple[int, str, str, str]] = []
    timeouts = 0

    async with websockets.connect(ws_url) as ws:
        await _prepare_terminal(ws)

        for seq in range(n_samples):
            ch = _PROBE_CHARS[seq % len(_PROBE_CHARS)]
            target = ch.encode("ascii")
            buf = b""
            t0 = time.perf_counter()
            await ws.send(target)
            try:
                async with asyncio.timeout(_KEY_TIMEOUT_SEC):
                    while target not in buf:
                        data = _to_bytes(await ws.recv())
                        await _reply_terminal_queries(ws, data)
                        buf += data
            except TimeoutError:
                timeouts += 1
                rows.append((seq, ch, "", "timeout"))
                continue

            latency_ms = (time.perf_counter() - t0) * 1000
            samples.append(latency_ms)
            rows.append((seq, ch, f"{latency_ms:.3f}", "ok"))

            await ws.send(b"\x7f")
            await _drain_backspace_echo(ws)

    return samples, timeouts, rows


def _resolve_csv_out() -> Path:
    custom = os.environ.get("CR_CSV_OUT")
    if custom:
        return Path(custom)
    return Path(__file__).resolve().parents[2] / "docs/report/data/terminal_latency.csv"


def _compute_percentiles(samples: list[float]) -> tuple[float, float, float]:
    if len(samples) == 1:
        return samples[0], samples[0], samples[0]
    q = statistics.quantiles(samples, n=100)
    return q[49], q[94], q[98]


def test_terminal_keystroke_latency() -> None:
    n_samples = int(os.environ.get("CR_SAMPLES", "200"))
    samples, timeouts, rows = asyncio.run(_measure(n_samples))

    out_path = _resolve_csv_out()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with out_path.open("w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["seq", "char", "latency_ms", "status"])
        writer.writerows(rows)

    env_info = f"{platform.platform()} | cpu={os.cpu_count()}"
    if samples:
        p50, p95, p99 = _compute_percentiles(samples)
        mean_ms = statistics.mean(samples)
        max_ms = max(samples)
        print(
            f"\n[{env_info}] n_ok={len(samples)} timeouts={timeouts} "
            f"p50={p50:.2f}ms p95={p95:.2f}ms p99={p99:.2f}ms "
            f"mean={mean_ms:.2f}ms max={max_ms:.2f}ms -> {out_path}"
        )
    else:
        p95 = float("inf")
        print(f"\n[{env_info}] n_ok=0 timeouts={timeouts} -> {out_path}")

    assert timeouts == 0, f"có {timeouts}/{n_samples} lần đo bị timeout"
    assert len(samples) == n_samples, f"chỉ có {len(samples)}/{n_samples} mẫu hợp lệ"
    assert p95 < 100.0, f"p95 {p95:.2f} ms vượt ngưỡng 100.0 ms"
