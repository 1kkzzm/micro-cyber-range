# End-to-end tests (owner: D — SEC; latency terminal: C — ACCESS; isolation/RAM: A — NET)

Chạy trên máy Ubuntu thật với stack đang chạy (`./setup.sh`). Không chạy trong CI.

| Test | Đo cái gì | Tiêu chí Spec | Lệnh |
|---|---|---|---|
| `scripts/bench_provision.py` | thời gian provision 5 node | < 15s | `make bench` |
| `scripts/bench_resources.sh` | RAM idle | < 2.5GB | `make bench` |
| `scripts/test_isolation.sh` | rò rỉ gói giữa 2 sandbox | 0% leak | `make isolation` |
| `test_latency.py` | latency phím terminal qua WS | < 100ms | `uv run pytest tests/e2e/test_latency.py` |
| `test_api_latency.py` | p95 latency REST | < 200ms | `uv run --package cyberrange-backend pytest tests/e2e/test_api_latency.py -s` |

Kết quả ghi vào `docs/report/data/` để đưa vào báo cáo.

### REST dưới tải đồng thời

`CR_CONCURRENCY` mặc định bằng 1. Trên máy Ubuntu chạy Nginx và API, có thể chọn 2–4 yêu cầu GET đồng thời tới gateway loopback. Ví dụ dưới đây dùng cùng một tài khoản và cùng mã truy cập cho 500 lượt đọc, chia đều cho năm chức năng. Thời gian đăng nhập và làm nóng được loại khỏi phân vị.

```bash
CR_BASE=http://127.0.0.1:8080 CR_USER=admin CR_PASS="$ADMIN_PASSWORD" \
CR_CONCURRENCY=4 CR_SAMPLES=500 \
CR_ENDPOINTS=/health,/health/ready,/auth/me,/users,/scenarios \
uv run --package cyberrange-backend pytest tests/e2e/test_api_latency.py -qs
```

CSV ghi mức đồng thời, mã HTTP và độ trễ từng lượt. Chế độ 4 yêu cầu dùng mặc định `api_latency_c4.csv`. Nghiệm thu yêu cầu mọi lượt thành công và p95 của từng chức năng nhỏ hơn 200 ms. Ghi rõ cấu hình máy, dữ liệu, số tài khoản và mức đồng thời khi trích kết quả.

[Phương pháp và điều kiện đo](../../docs/09-testing-benchmarks.md).
