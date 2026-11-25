# PR: feat/68-api-latency

Refs #68 (C11 — benchmark latency REST API)

Tách từ `main` (`fe551e6`). Không phụ thuộc code nhánh khác của C; đã chạy thử trên các endpoint sẵn có của platform (phần endpoint lab/sandbox đang chờ B7 và dữ liệu lab thật).

## Thay đổi

| File | Nội dung |
|---|---|
| `tests/e2e/test_api_latency.py` | Chạy `CR_SAMPLES` (mặc định 500) request GET có Bearer token chia đều trên `CR_ENDPOINTS`, tách riêng lỗi HTTP (`status >= 400` / exception) khỏi mẫu thành công, thống kê `n_ok`, `errors`, `p50`, `p95`, `p99`, `max` theo từng endpoint, xuất CSV (`CR_CSV_OUT`), assert `errors == 0` và mọi endpoint `p95 < 200 ms` |

## Kiểm chứng

### 1. Môi trường & điều kiện đo
- CPU: `12th Gen Intel(R) Core(TM) i5-12450H` (4 vCPU trong VM), RAM `7941 MiB`, Ubuntu 24.04 (`Linux 6.8.0-149-generic`), Docker `29.10.0`.
- Stack chạy trên `feat/63-terminal-console` (có đủ `/auth/me`, `/users`, `/health/ready`, `/admin/audit`, `/admin/system`), qua Nginx `http://localhost:8080`, dùng tài khoản admin bootstrap, `500` GET/lượt (`100` mẫu/endpoint/lượt), đo **3 lượt** ở 3 thời điểm cách nhau (`~/c-tools/data/api_latency_run{1,2,3}.csv`).

### 2. Kết quả 3 lượt (0 lỗi trên cả 1500 request)

| Endpoint | n_ok/lượt | Lỗi | p50 TB ± ĐLC (ms) | p95 TB ± ĐLC (ms) | p99 TB ± ĐLC (ms) |
|---|---|---|---|---|---|
| `/auth/me` | 100 | 0 | 6.92 ± 0.86 | 13.23 ± 1.33 | 126.77 ± 169.67 |
| `/users` | 100 | 0 | 10.74 ± 1.00 | 20.91 ± 6.63 | 136.45 ± 187.53 |
| `/health/ready` | 100 | 0 | 20.08 ± 1.70 | 34.46 ± 3.06 | 154.11 ± 136.01 |
| `/admin/audit` | 100 | 0 | 10.23 ± 0.79 | 19.68 ± 1.53 | 68.10 ± 34.34 |
| `/admin/system` | 100 | 0 | 10.14 ± 1.00 | 20.70 ± 3.60 | 130.68 ± 187.05 |

Toàn bộ 5 endpoint đều có `p95` ~13–35 ms, đạt xa ngưỡng `< 200 ms`. (Lượt 1 có 1 nhịp spike ~300–355 ms ở p99/max do warm-up ban đầu, p95 vẫn dưới 35 ms.)

### 3. Unit/lint check
- `ruff check` & `ruff format --check` pass.
- `pytest tests/e2e/test_api_latency.py` skip sạch khi chưa đặt `CR_BASE`.

## Giải thích

- **Vì sao tách riêng lỗi HTTP:** nếu tính request trả 401/500/503 (thường trả rất nhanh) chung vào tập p95 thì lỗi server lại làm số đo trông "nhanh hơn". Tách riêng và assert `errors == 0` đảm bảo chỉ đo request thành công thật.
- **Vì sao báo p95 theo từng endpoint:** tính gộp 500 request dễ che giấu một endpoint chậm (ví dụ `/health/ready` gọi DB + Redis + Docker mất ~20 ms p50 so với `/auth/me` ~7 ms).
- **Chờ Role B (B7):** khi B7 có endpoint `/scenarios`, `/sandboxes`, `/sandboxes/{id}/topology` cùng dữ liệu lab thật, thêm chúng vào `CR_ENDPOINTS` để đo lại trước khi nộp báo cáo cuối.
