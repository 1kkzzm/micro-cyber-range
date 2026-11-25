"""Đo latency REST API qua Nginx/backend (Spec 3.9 / docs/09 §2: p95 < 200 ms).

Phương pháp: đăng nhập 1 lần lấy access_token, gửi CR_SAMPLES request GET chia đều
(round-robin) qua danh sách CR_ENDPOINTS dưới /api/v1, ghi từng mẫu vào CSV và báo
p50/p95/p99/max theo từng endpoint (tách riêng request lỗi khỏi mẫu thành công).

Chạy (stack đang chạy, mặc định có endpoint admin nên cần tài khoản admin):
    CR_BASE=http://localhost:8080 CR_USER=admin CR_PASS=... \
        uv run pytest tests/e2e/test_api_latency.py -s
"""

from __future__ import annotations

import csv
import os
import platform
import statistics
import time
from pathlib import Path

import httpx
import pytest

pytestmark = pytest.mark.skipif(
    "CR_BASE" not in os.environ or "CR_USER" not in os.environ or "CR_PASS" not in os.environ,
    reason="cần stack đang chạy (CR_BASE, CR_USER, CR_PASS)",
)

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_SAMPLES = "500"
DEFAULT_ENDPOINTS = "/auth/me,/users,/health/ready,/admin/audit,/admin/system"
DEFAULT_CSV_OUT = "docs/report/data/api_latency.csv"


def _parse_endpoints(raw: str) -> list[str]:
    endpoints: list[str] = []
    for item in raw.split(","):
        cleaned = item.strip()
        if not cleaned:
            continue
        endpoints.append(cleaned if cleaned.startswith("/") else f"/{cleaned}")
    return endpoints


def _summarize(values: list[float]) -> tuple[float, float, float, float]:
    """Trả về (p50, p95, p99, max) theo ms; an toàn khi có ít hơn 2 mẫu."""
    if len(values) == 1:
        v = values[0]
        return v, v, v, v
    q = statistics.quantiles(values, n=100)
    return q[49], q[94], q[98], max(values)


def test_rest_api_latency() -> None:
    base = os.environ["CR_BASE"].rstrip("/")
    user = os.environ["CR_USER"]
    password = os.environ["CR_PASS"]
    samples = int(os.environ.get("CR_SAMPLES", DEFAULT_SAMPLES))
    endpoints = _parse_endpoints(os.environ.get("CR_ENDPOINTS", DEFAULT_ENDPOINTS))
    out_path = REPO_ROOT / os.environ.get("CR_CSV_OUT", DEFAULT_CSV_OUT)

    assert samples > 0, "CR_SAMPLES phải > 0"
    assert endpoints, "CR_ENDPOINTS không được rỗng"

    rows: list[tuple[int, str, int, str, bool]] = []
    ok_latencies: dict[str, list[float]] = {ep: [] for ep in endpoints}
    error_counts: dict[str, int] = {ep: 0 for ep in endpoints}

    with httpx.Client(timeout=10.0) as client:
        login_resp = client.post(
            f"{base}/api/v1/auth/login",
            json={"username": user, "password": password},
        )
        login_resp.raise_for_status()
        headers = {"Authorization": f"Bearer {login_resp.json()['access_token']}"}

        for seq in range(samples):
            ep = endpoints[seq % len(endpoints)]
            url = f"{base}/api/v1{ep}"
            t0 = time.perf_counter()
            try:
                resp = client.get(url, headers=headers)
                latency_ms = (time.perf_counter() - t0) * 1000.0
                status_code = resp.status_code
                ok = status_code < 400
            except httpx.HTTPError:
                # Lỗi mạng/timeout ghi nhận status_code=0 và tách khỏi mẫu thành công.
                latency_ms = (time.perf_counter() - t0) * 1000.0
                status_code = 0
                ok = False

            rows.append((seq, ep, status_code, f"{latency_ms:.3f}", ok))
            if ok:
                ok_latencies[ep].append(latency_ms)
            else:
                error_counts[ep] += 1

    out_path.parent.mkdir(parents=True, exist_ok=True)
    with out_path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["seq", "endpoint", "status_code", "latency_ms", "ok"])
        writer.writerows(rows)

    print(
        f"\nEnv: {platform.platform()} | cpus={os.cpu_count()} | samples={samples} | csv={out_path}"
    )
    for ep in endpoints:
        ok_vals = ok_latencies[ep]
        errs = error_counts[ep]
        if ok_vals:
            p50, p95, p99, vmax = _summarize(ok_vals)
            print(
                f"{ep:<16} n_ok={len(ok_vals):>3} errors={errs:>2}"
                f" p50={p50:6.2f}ms p95={p95:6.2f}ms p99={p99:6.2f}ms max={vmax:6.2f}ms"
            )
        else:
            print(f"{ep:<16} n_ok=  0 errors={errs:>2} p50=   n/a p95=   n/a p99=   n/a max=   n/a")

    total_errors = sum(error_counts.values())
    assert total_errors == 0, f"có {total_errors} request lỗi: {error_counts}"
    for ep in endpoints:
        ok_vals = ok_latencies[ep]
        assert ok_vals, f"{ep}: không có mẫu thành công"
        _, p95, _, _ = _summarize(ok_vals)
        assert p95 < 200.0, f"{ep}: p95={p95:.2f}ms vượt ngưỡng 200.0ms"
