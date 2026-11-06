"""Đo latency terminal qua WebSocket (Spec 3.9 #4: < 100ms).

Phương pháp: gửi 1 ký tự in được (echo của TTY trả lại đúng ký tự đó), đo round-trip
từ lúc gửi đến lúc nhận lại. Lặp 200 lần, báo cáo p50/p95/p99.

Chạy: CR_BASE=http://localhost:8080 CR_USER=sv01 CR_PASS=... CR_SANDBOX=<id> CR_NODE=attacker \
      uv run pytest tests/e2e/test_latency.py -s
"""

import os
import statistics
import time

import pytest

pytestmark = pytest.mark.skipif("CR_SANDBOX" not in os.environ, reason="cần stack + sandbox đang chạy")


def test_terminal_keystroke_latency():
    # TODO(SEC) tuần 7:
    #   1. login -> access token; POST /auth/ws-ticket -> ticket
    #   2. websockets.connect(ws://.../ws/sandboxes/<id>/nodes/<node>/terminal?ticket=...)
    #   3. đợi prompt; loop 200 lần: t0=perf_counter(); send("x"); recv cho tới khi thấy "x"
    #   4. samples (ms) -> assert p95 < 100; ghi docs/report/data/terminal_latency.csv
    samples: list[float] = []
    _ = (statistics, time)
    pytest.skip("chưa hiện thực")
    assert statistics.quantiles(samples, n=100)[94] < 100
