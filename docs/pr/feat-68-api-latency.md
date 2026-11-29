# PR: feat/68-api-latency

Refs #68 (C11 — benchmark latency REST API)

Tách từ `main` (`fe551e6`). Phần nghiệm thu bằng endpoint lab đang chờ B7/B10
và sandbox do worker cấp phát.

## Thay đổi

| File | Nội dung |
|---|---|
| `tests/e2e/test_api_latency.py` | Xác thực một lần, warm-up và đo GET có Bearer token. Ghi CSV, báo lỗi và thống kê p50/p95/p99/max theo endpoint. |

## Cách đo

Dùng tài khoản thử với quyền đọc endpoint cần đo. Các endpoint mặc định gồm cả
admin. Đặt `CR_BASE` là origin HTTP(S) của gateway và cung cấp `CR_USER` cùng
`CR_PASS` qua môi trường. Chạy từ thư mục gốc repo.

```bash
CR_SAMPLES=500 CR_WARMUP=5 CR_CSV_OUT=docs/report/data/api_latency_run1.csv \
  uv run --package cyberrange-backend pytest tests/e2e/test_api_latency.py -s
```

- `CR_SAMPLES` là tổng GET lấy mẫu mỗi lượt, mặc định 500. Chia tuần tự
  round-robin trên các đường dẫn trong `CR_ENDPOINTS`. Ví dụ
  `/auth/me,/users?limit=20,/health/ready`. Cần ít nhất một mẫu mỗi endpoint.
  Danh sách mặc định dùng các route có sẵn trên main. Thêm `/admin/audit` khi
  C2 đã tích hợp và tài khoản có quyền.
- `CR_WARMUP` mặc định 5 GET mỗi endpoint, chạy ngay sau login. Warm-up nằm
  ngoài 500 mẫu và ngoài CSV. Lỗi warm-up được báo riêng và làm lượt đo fail.
- Chỉ HTTP 2xx được tính vào phân vị. Redirect, lỗi HTTP, lỗi kết nối và
  timeout đều làm lượt đo fail. CSV gồm số thứ tự, endpoint, mã HTTP, latency,
  kết quả và loại lỗi. Mẫu transport/timeout dùng mã 0. Tránh đưa giá trị nhạy
  cảm vào query vì query được lưu trong CSV.
- Đo thời gian từ lúc gửi GET đến lúc đọc xong body qua cùng một HTTP client.
  Tính phân vị bằng nội suy trong khoảng mẫu quan sát. Gate dùng p95 của từng
  endpoint, yêu cầu dưới 200 ms.
- Để lấy số nộp, chạy ba lượt với file CSV khác nhau trên bản tích hợp có
  B7/B10, thêm các endpoint lab đã sẵn sàng và ghi vị trí client, dữ liệu
  seed, SHA và quyền tài khoản.

## Kiểm chứng harness

Trên Ubuntu 24.04.5, fixture HTTP loopback xác nhận 500 mẫu chia 100 mẫu cho
mỗi endpoint, một lần login, Bearer trên từng GET và 25 lượt warm-up riêng.
Các ca thử gồm số mẫu không chia hết, query string, một mẫu thành công,
redirect 307, HTTP 503, mất kết nối, timeout và endpoint chậm hơn 200 ms.
Cấu hình sai dừng trước khi gửi request. CSV phân biệt lỗi của mẫu đo, còn
lỗi warm-up xuất riêng trong log.

Smoke test dùng FastAPI của main với SQLite tạm và Redis giả. Cả 15 GET lấy
mẫu tới năm endpoint mặc định trả 200. Đây là phép kiểm danh sách route và
hợp đồng, dùng máy chủ HTTP loopback.

## Số liệu prototype của harness ban đầu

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

Trong lần thử đó, 5 endpoint có p95 khoảng 13–35 ms. Lượt 1 quan sát giá trị
cao khoảng 300–355 ms ở p99/max. Các số này dùng phương pháp của harness ban
đầu, gồm các GET đầu và dùng phân vị kiểu exclusive.

### 3. Unit/lint check
- `ruff check` & `ruff format --check` pass.
- `pytest tests/e2e/test_api_latency.py` skip sạch khi chưa đặt `CR_BASE`.

## Giải thích

- **Vì sao tách riêng lỗi HTTP:** nếu tính request trả 401/500/503 (thường trả rất nhanh) chung vào tập p95 thì lỗi server lại làm số đo trông "nhanh hơn". Tách riêng và assert `errors == 0` đảm bảo chỉ đo request thành công thật.
- **Vì sao báo p95 theo từng endpoint:** tính gộp 500 request dễ che giấu một endpoint chậm (ví dụ `/health/ready` gọi DB + Redis + Docker mất ~20 ms p50 so với `/auth/me` ~7 ms).
- **Chờ Role B:** khi B7 có endpoint sandbox và B10 có topology cùng dữ liệu lab thật, thêm chúng vào `CR_ENDPOINTS` để đo lại trước khi nộp báo cáo cuối.
