"""Đo độ trễ event realtime: publish vào Redis -> API -> Nginx -> client WebSocket (C4).

Đo đường truyền Redis -> client bằng event thử. Độ trễ từ worker thật cần đo riêng
khi đã nối publisher của B/D. Không tính thời gian render graph, phần đó đo ở C9.
Publisher và client chạy trên cùng một máy nên dùng
chung một đồng hồ `perf_counter`.

Dùng kênh `scoreboard` vì không cần tạo sandbox. Đường đi giống hệt kênh `sandbox:<id>`.
Lưu ý: client thật đang mở scoreboard sẽ nhận event `latency.probe` (frontend bỏ qua type lạ).

Chạy (stack đang chạy, Redis bind 127.0.0.1:6379):
    CR_BASE=http://localhost:8080 CR_USER=admin CR_PASS=... \
        uv run pytest tests/e2e/test_ws_event_latency.py -s
"""

from __future__ import annotations

import asyncio
import csv
import json
import os
import secrets
import statistics
import time
from pathlib import Path

import httpx
import pytest

pytestmark = pytest.mark.skipif("CR_BASE" not in os.environ, reason="cần stack đang chạy")

SAMPLES = int(os.environ.get("CR_SAMPLES", "200"))
OUT = Path(__file__).resolve().parents[2] / "docs/report/data/ws_event_latency.csv"


def _post(base: str, path: str, body: dict | None = None, token: str | None = None) -> dict:
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    r = httpx.post(f"{base}/api/v1{path}", json=body or {}, headers=headers)
    r.raise_for_status()
    return r.json()


async def _measure() -> list[float]:
    import redis.asyncio as aioredis
    import websockets

    base = os.environ["CR_BASE"].rstrip("/")
    token = _post(
        base,
        "/auth/login",
        {"username": os.environ["CR_USER"], "password": os.environ["CR_PASS"]},
    )["access_token"]
    ticket = _post(base, "/auth/ws-ticket", token=token)["ticket"]
    ws_url = base.replace("http", "ws", 1) + f"/ws/scoreboard?ticket={ticket}"
    redis = aioredis.from_url(os.environ.get("CR_REDIS_URL", "redis://127.0.0.1:6379/0"))

    samples: list[float] = []
    run_id = secrets.token_hex(8)

    def probe(seq: int) -> str:
        return json.dumps({"type": "latency.probe", "run": run_id, "seq": seq})

    def matches(raw: str, seq: int) -> bool:
        msg = json.loads(raw)
        return (
            msg.get("type") == "latency.probe"
            and msg.get("run") == run_id
            and msg.get("seq") == seq
        )

    try:
        async with websockets.connect(ws_url) as ws:
            # Chờ đúng probe của lượt này và giới hạn tổng thời gian chờ subscribe.
            async with asyncio.timeout(10):
                while True:
                    await redis.publish("scoreboard", probe(-1))
                    try:
                        if matches(await asyncio.wait_for(ws.recv(), 0.2), -1):
                            break
                    except TimeoutError:
                        continue
            for seq in range(SAMPLES):
                t0 = time.perf_counter()
                async with asyncio.timeout(5):
                    await redis.publish("scoreboard", probe(seq))
                    while not matches(await ws.recv(), seq):
                        pass
                samples.append((time.perf_counter() - t0) * 1000)
                await asyncio.sleep(0.01)
    finally:
        await redis.aclose()
    return samples


def test_ws_event_latency():
    samples = asyncio.run(_measure())
    q = statistics.quantiles(samples, n=100)
    p50, p95, p99 = q[49], q[94], q[98]
    print(
        f"\nn={len(samples)} p50={p50:.2f}ms p95={p95:.2f}ms p99={p99:.2f}ms"
        f" max={max(samples):.2f}ms"
    )
    OUT.parent.mkdir(parents=True, exist_ok=True)
    with OUT.open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["seq", "latency_ms"])
        w.writerows((i, f"{v:.3f}") for i, v in enumerate(samples))
    assert p95 < 200, f"p95 {p95:.1f} ms vượt ngưỡng 200 ms"
