# End-to-end tests (owner: D — SEC; latency terminal: C — ACCESS; isolation/RAM: A — NET)

Chạy trên máy Ubuntu thật với stack đang chạy (`./setup.sh`). Không chạy trong CI.

| Test | Đo cái gì | Tiêu chí Spec | Lệnh |
|---|---|---|---|
| `test_api_flow.py` | Login → tạo sandbox → chờ RUNNING → nộp flag → destroy | luồng demo video | `uv run pytest tests/e2e -v` |
| `scripts/bench_provision.py` | thời gian provision 5 node | < 15s | `make bench` |
| `scripts/bench_resources.sh` | RAM idle | < 2.5GB | `make bench` |
| `scripts/test_isolation.sh` | rò rỉ gói giữa 2 sandbox | 0% leak | `make isolation` |
| `test_latency.py` | latency phím terminal qua WS | < 100ms | `uv run pytest tests/e2e/test_latency.py` |
| `test_api_latency.py` | p95 latency REST | < 200ms | `uv run --package cyberrange-backend pytest tests/e2e/test_api_latency.py -s` |

Kết quả ghi vào `docs/report/data/` để đưa vào báo cáo.

[Tham số và cách đo API](../../docs/pr/feat-68-api-latency.md).
