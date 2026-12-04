import csv
import runpy
from pathlib import Path
from threading import Barrier, Lock

import httpx
import pytest

benchmark = runpy.run_path(str(Path(__file__).resolve().parents[1] / "e2e/test_api_latency.py"))


@pytest.fixture
def config(monkeypatch, tmp_path):
    csv_path = tmp_path / "readings.csv"
    for key, value in {
        "BASE": "http://127.0.0.1",
        "USER": "reader",
        "PASS": "fixture",
        "CONCURRENCY": "2",
        "ENDPOINTS": "/health,/auth/me",
        "SAMPLES": "4",
        "WARMUP": "0",
        "CSV_OUT": str(csv_path),
    }.items():
        monkeypatch.setenv(f"CR_{key}", value)
    return csv_path


@pytest.mark.parametrize(
    "key,value",
    [
        ("CONCURRENCY", "0"),
        ("CONCURRENCY", "5"),
        ("BASE", "https://example.org"),
        ("SAMPLES", "1"),
        ("SAMPLES", "1001"),
    ],
)
def test_rejects_invalid_load_before_login(config, monkeypatch, key, value):
    monkeypatch.setenv(f"CR_{key}", value)
    with pytest.raises(AssertionError):
        benchmark["test_rest_api_latency"]()
    assert not config.exists()


def test_concurrent_errors_and_settings_survive_in_csv(config, monkeypatch):
    rendezvous = Barrier(2, timeout=5)
    lock = Lock()
    received = 0

    def respond(request):
        nonlocal received
        if request.url.path.endswith("/login"):
            return httpx.Response(200, json={"access_token": "fixture"})
        assert request.method == "GET"
        assert request.headers["Authorization"] == "Bearer fixture"
        rendezvous.wait()
        with lock:
            received += 1
        return httpx.Response(503 if request.url.path.endswith("/health") else 200)

    original_client = httpx.Client
    monkeypatch.setattr(
        httpx, "Client", lambda **kw: original_client(transport=httpx.MockTransport(respond), **kw)
    )
    with pytest.raises(AssertionError, match="lượt đo có request lỗi"):
        benchmark["test_rest_api_latency"]()
    with config.open(newline="") as file:
        rows = list(csv.DictReader(file))
    assert received == len(rows) == 4
    assert [row["endpoint"] for row in rows] == ["/health", "/auth/me"] * 2
    assert [row["error"] for row in rows] == ["http_503", ""] * 2
    assert {row["concurrency"] for row in rows} == {"2"}
