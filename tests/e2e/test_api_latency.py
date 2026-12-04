"""Đo latency REST API qua Nginx/backend (Spec 3.9 / docs/09 §2: p95 < 200 ms).

Đăng nhập một lần, warm-up theo endpoint rồi đo CR_SAMPLES request GET chia đều
qua CR_ENDPOINTS dưới /api/v1. Ghi mẫu đo vào CSV, báo lỗi và p50/p95/p99/max
theo endpoint.

Chạy (stack đang chạy, mặc định có endpoint admin nên cần tài khoản admin):
    CR_BASE=http://localhost:8080 CR_USER=admin CR_PASS=... \
        uv run --package cyberrange-backend pytest tests/e2e/test_api_latency.py -s
"""

from __future__ import annotations

import csv
import os
import platform
import statistics
import time
from collections import Counter
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import unquote, urlsplit

import httpx
import pytest

pytestmark = pytest.mark.skipif(
    "CR_BASE" not in os.environ or "CR_USER" not in os.environ or "CR_PASS" not in os.environ,
    reason="cần stack đang chạy (CR_BASE, CR_USER, CR_PASS)",
)

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_SAMPLES = "500"
DEFAULT_WARMUP = "5"
DEFAULT_ENDPOINTS = "/auth/me,/users,/health,/health/ready,/admin/system"
DEFAULT_CSV_OUT = "docs/report/data/api_latency.csv"


def _parse_base(raw: str) -> str:
    origin = urlsplit(raw.strip())
    assert (
        origin.scheme in {"http", "https"}
        and origin.hostname
        and origin.path in {"", "/"}
        and not origin.query
        and not origin.fragment
        and origin.username is None
    ), "CR_BASE phải là origin HTTP(S) của gateway"
    return f"{origin.scheme}://{origin.netloc}"


def _parse_endpoints(raw: str) -> list[str]:
    endpoints: list[str] = []
    for item in raw.split(","):
        cleaned = item.strip()
        if not cleaned:
            continue
        target = urlsplit(cleaned)
        path = unquote(target.path)
        assert (
            not target.scheme
            and not target.netloc
            and "#" not in cleaned
            and path.strip("/")
            and not path.startswith("//")
            and "\\" not in path
            and not {".", ".."}.intersection(path.split("/"))
        ), "CR_ENDPOINTS chỉ nhận đường dẫn dưới /api/v1 và query tùy chọn"
        endpoint = f"/{target.path.lstrip('/')}"
        if target.query:
            endpoint += f"?{target.query}"
        assert endpoint not in endpoints, f"CR_ENDPOINTS trùng đường dẫn: {endpoint}"
        endpoints.append(endpoint)
    return endpoints


def _summarize(values: list[float]) -> tuple[float, float, float, float]:
    """Trả về (p50, p95, p99, max) theo ms; an toàn khi có ít hơn 2 mẫu."""
    if len(values) == 1:
        v = values[0]
        return v, v, v, v
    q = statistics.quantiles(values, n=100, method="inclusive")
    return q[49], q[94], q[98], max(values)


def _sample(client: httpx.Client, url: str, headers: dict[str, str]) -> tuple[int, float, str]:
    started = time.perf_counter()
    try:
        response = client.get(url, headers=headers)
    except httpx.TimeoutException:
        status, error = 0, "timeout"
    except httpx.RequestError:
        status, error = 0, "transport"
    else:
        status = response.status_code
        error = "" if response.is_success else f"http_{status}"
    return status, (time.perf_counter() - started) * 1000.0, error


def _samples(
    client: httpx.Client,
    base: str,
    endpoints: list[str],
    headers: dict[str, str],
    samples: int,
    concurrency: int,
) -> Iterator[tuple[str, int, float, str]]:
    def read(seq: int) -> tuple[str, int, float, str]:
        ep = endpoints[seq % len(endpoints)]
        return (ep, *_sample(client, f"{base}/api/v1{ep}", headers))

    if concurrency == 1:
        yield from map(read, range(samples))
    else:
        with ThreadPoolExecutor(max_workers=concurrency) as workers:
            yield from workers.map(read, range(samples))


def test_rest_api_latency() -> None:
    base = _parse_base(os.environ["CR_BASE"])
    user = os.environ["CR_USER"]
    password = os.environ["CR_PASS"]
    samples = int(os.environ.get("CR_SAMPLES", DEFAULT_SAMPLES))
    warmup = int(os.environ.get("CR_WARMUP", DEFAULT_WARMUP))
    endpoints = _parse_endpoints(os.environ.get("CR_ENDPOINTS", DEFAULT_ENDPOINTS))
    concurrency = int(os.environ.get("CR_CONCURRENCY", "1"))
    assert 1 <= concurrency <= 4, "CR_CONCURRENCY phải từ 1 đến 4"
    default_out = DEFAULT_CSV_OUT
    if concurrency > 1:
        assert urlsplit(base).hostname in {
            "localhost",
            "127.0.0.1",
            "::1",
        }, "Phép đo đồng thời chỉ áp dụng cho gateway trên localhost"
        assert concurrency <= samples <= 1000, "Cần từ CR_CONCURRENCY đến 1000 mẫu"
        default_out = f"docs/report/data/api_latency_c{concurrency}.csv"
    out_path = REPO_ROOT / os.environ.get("CR_CSV_OUT", default_out)

    assert endpoints, "CR_ENDPOINTS không được rỗng"
    assert samples >= len(endpoints), "CR_SAMPLES phải đủ ít nhất một mẫu cho mỗi endpoint"
    assert warmup >= 0, "CR_WARMUP phải >= 0"

    rows: list[tuple[int, str, int, str, bool, str]] = []
    ok_latencies: dict[str, list[float]] = {ep: [] for ep in endpoints}
    warmup_errors: dict[str, Counter[str]] = {ep: Counter() for ep in endpoints}
    error_counts: dict[str, Counter[str]] = {ep: Counter() for ep in endpoints}

    with httpx.Client(timeout=10.0, follow_redirects=False, trust_env=concurrency == 1) as client:
        login_resp = client.post(
            f"{base}/api/v1/auth/login",
            json={"username": user, "password": password},
        )
        login_resp.raise_for_status()
        headers = {"Authorization": f"Bearer {login_resp.json()['access_token']}"}

        for _ in range(warmup):
            for ep in endpoints:
                _, _, error = _sample(client, f"{base}/api/v1{ep}", headers)
                if error:
                    warmup_errors[ep][error] += 1

        measured = _samples(client, base, endpoints, headers, samples, concurrency)
        for seq, (ep, status, latency_ms, error) in enumerate(measured):
            rows.append((seq, ep, status, f"{latency_ms:.3f}", not error, error))
            if error:
                error_counts[ep][error] += 1
            else:
                ok_latencies[ep].append(latency_ms)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    with out_path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(
            ["seq", "endpoint", "status_code", "latency_ms", "ok", "error", "concurrency"]
        )
        writer.writerows((*row, concurrency) for row in rows)

    print(
        f"\nEnv: {platform.platform()} | cpus={os.cpu_count()} | target={base}"
        f" | samples={samples} | warmup_per_endpoint={warmup} | concurrency={concurrency} | csv={out_path}"
    )
    for ep in endpoints:
        ok_vals = ok_latencies[ep]
        errs = sum(error_counts[ep].values())
        warmup_failures = dict(warmup_errors[ep])
        failures = dict(error_counts[ep])
        print(f"{ep} warmup_errors={warmup_failures} sample_errors={failures}")
        if ok_vals:
            p50, p95, p99, vmax = _summarize(ok_vals)
            print(
                f"{ep:<16} n_ok={len(ok_vals):>3} errors={errs:>2}"
                f" p50={p50:6.2f}ms p95={p95:6.2f}ms p99={p99:6.2f}ms max={vmax:6.2f}ms"
            )
        else:
            print(f"{ep:<16} n_ok=  0 errors={errs:>2} p50=   n/a p95=   n/a p99=   n/a max=   n/a")

    assert not any(warmup_errors.values()), f"warm-up có request lỗi: {warmup_errors}"
    assert not any(error_counts.values()), f"lượt đo có request lỗi: {error_counts}"
    for ep in endpoints:
        ok_vals = ok_latencies[ep]
        assert ok_vals, f"{ep}: không có mẫu thành công"
        _, p95, _, _ = _summarize(ok_vals)
        assert p95 < 200.0, f"{ep}: p95={p95:.2f}ms vượt ngưỡng 200.0ms"
