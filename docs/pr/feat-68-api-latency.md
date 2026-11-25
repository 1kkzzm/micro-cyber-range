# PR: feat/68-api-latency

Refs #68 (C11 — benchmark latency REST API)

Khung benchmark đo latency REST API qua Nginx/backend theo `docs/09-testing-benchmarks.md` §2–§3 (ngưỡng `p95 < 200 ms`).

## Thay đổi

| File | Nội dung |
|---|---|
| `tests/e2e/test_api_latency.py` (mới) | Harness benchmark REST API: đăng nhập 1 lần lấy JWT, gửi `CR_SAMPLES` request `GET` round-robin qua `CR_ENDPOINTS`, ghi CSV (`CR_CSV_OUT`), tách lỗi khỏi mẫu thành công, thống kê và assert `p95 < 200.0 ms` theo từng endpoint |
| `docs/pr/feat-68-api-latency.md` (mới) | Tài liệu PR nháp mô tả phương pháp đo và các phần chờ stack/B7 |

## Phương pháp đo

**Quy trình lấy mẫu.** Dùng `httpx.Client(timeout=10.0)` đăng nhập 1 lần qua `POST /api/v1/auth/login` để lấy `access_token`, sau đó gửi `CR_SAMPLES` (mặc định `500`) request `GET` chia đều (round-robin) qua `CR_ENDPOINTS` (mặc định `/auth/me,/users,/health/ready,/admin/audit,/admin/system` dưới `/api/v1`). Thời gian từng request được đo bằng `time.perf_counter()` (ms) và ghi đủ các cột `(seq, endpoint, status_code, latency_ms, ok)` vào `CR_CSV_OUT` (mặc định `docs/report/data/api_latency.csv`, đã được `.gitignore` bỏ qua).

**Vì sao tách riêng lỗi HTTP khỏi mẫu thành công.** Các phản hồi lỗi (`status_code >= 400`) hoặc lỗi kết nối/timeout (`httpx.HTTPError`, ghi nhận `status_code=0`) không phản ánh đúng thời gian xử lý bình thường của endpoint: lỗi `401/403/501` thường trả về rất nhanh (làm giả thấp phân vị), còn `500/502` hoặc timeout lại kéo vọt đuôi phân phối. Tách `ok` riêng khỏi `errors` giúp vừa kiểm tra độ tin cậy (`total_errors == 0`), vừa giữ cho `p50/p95/p99/max` phản ánh đúng latency của các request thành công.

**Vì sao báo p95 theo từng endpoint thay vì gộp chung.** Chi phí của các endpoint không đồng nhất: `/health/ready` chỉ chạy `SELECT 1`, `/auth/me` giải mã JWT và nạp user, còn `/users`, `/admin/audit`, `/admin/system` truy vấn danh sách/đọc Redis/thu thập thông số hệ thống. Nếu gộp chung tất cả mẫu thành một con số p95, các endpoint nhẹ có thể che lấp điểm nghẽn ở một endpoint nặng cụ thể. Việc tính `p50/p95/p99/max` và assert `p95 < 200.0 ms` cho từng endpoint (dùng `statistics.quantiles(..., n=100)`, có nhánh an toàn khi chỉ có 1 mẫu) buộc mọi endpoint trong danh sách đều phải đạt ngưỡng.

**Phần đang chờ B7 / dữ liệu lab thật.**
- Bộ `CR_ENDPOINTS` mặc định chỉ gồm các endpoint đọc không phụ thuộc trạng thái sandbox đang chạy để có thể benchmark độc lập phần REST API nền tảng. Khi B7 (luồng tạo/chạy sandbox) hoàn tất và có dữ liệu lab thật, có thể bổ sung các endpoint sandbox (như danh sách sandbox, trạng thái/graph) qua `CR_ENDPOINTS`.
- Trên nhánh `main` (`fe551e6`), `/admin/audit` vẫn đang là stub `501` (`todo`) và các route `/users`, `/admin/audit`, `/admin/system` yêu cầu quyền `AdminUser`; vì vậy lượt chạy benchmark đầy đủ cần thực hiện trên stack đã có audit log với tài khoản admin (`CR_USER=admin`), hoặc truyền `CR_ENDPOINTS` tương ứng.

## Kết quả đo (chờ chạy 3 lượt ở bước sau)

Theo `docs/09-testing-benchmarks.md` §3, sẽ chạy đủ **3 lượt** ở 3 thời điểm khác nhau trên stack thật, ghi kèm thông tin môi trường (`platform.platform()`, `os.cpu_count()`, RAM, OS/kernel, Docker version, cấu hình VM) và báo cáo trung bình ± độ lệch chuẩn.

## Kiểm chứng khung test

- `ruff check tests/e2e/test_api_latency.py`
- `ruff format --check tests/e2e/test_api_latency.py`
- `pytest tests/e2e/test_api_latency.py -v --no-cov` (kiểm tra tự động skip sạch khi chưa đặt `CR_BASE`, `CR_USER`, `CR_PASS`).
