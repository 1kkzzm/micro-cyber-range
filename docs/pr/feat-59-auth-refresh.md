# PR: feat/59-auth-refresh

Closes #59 (C2: xoay refresh token, `/health/ready`, audit log API)

> **Cập nhật 2026-11-28:** bản sửa trên `fix/59-refresh-revocation` chuyển dấu vết đã dùng
> sang PostgreSQL và vô hiệu hóa refresh token định dạng cũ. Xem
> [thiết kế ADR-0008](../adr/0008-durable-refresh-revocation.md) và
> [kết quả bản sửa](fix-59-refresh-revocation.md). Nội dung và số đo bên dưới là nhật ký
> **phiên bản trước bản sửa**; ca token sống lại sau Redis restart được giữ để đối chiếu.

**Chồng lên `feat/60-ws-ticket`**: dùng fixture `fake_redis` của PR đó. Merge PR C3 trước, rồi rebase nhánh này lên `main`.

## Thay đổi

| File | Nội dung |
|---|---|
| `backend/app/services/refresh_tokens.py` (mới) | `mark_used(payload)`: `SET NX auth:refresh:used:<jti>`, TTL bằng thời gian sống còn lại của token |
| `backend/app/api/routes/auth.py` | `/auth/refresh`: dùng lại thì 401, Redis lỗi thì 503. `_authenticate` ghi audit `auth.login` và `auth.login_failed` (username, IP) |
| `backend/app/services/audit.py` (mới) | `record(db, action=..., ...)` thêm `AuditLog` vào session |
| `backend/app/api/routes/health.py` | `/health/ready` kiểm tra DB, Redis, Docker song song, mỗi phần timeout 2 s; lỗi thì 503. `/health` giữ nguyên |
| `backend/app/api/routes/admin.py`, `schemas/activity.py` | `GET /admin/audit?limit=` (1–500, mặc định 100), mới nhất trước, schema `AuditLogOut` |
| `backend/tests/test_auth_session.py` (mới) | 15 test |
| `docs/07-api.md`, `docs/08-security.md` | Cập nhật trạng thái endpoint; thêm T8b (refresh bị đánh cắp) và giới hạn khi Redis restart |
| `docs/api/openapi.*`, `frontend/src/api/schema.d.ts` | Sinh lại (`make openapi`, `npm run gen:api`) |

## Kiểm chứng

**Test:** `test_auth_session.py` + `test_auth_users.py`: 22 passed. CI cục bộ: lint, test (51 backend, coverage 89%; 13 orchestrator; 4 frontend), build, openapi, gen:api đều PASS.

**Stack thật qua Nginx** (VM Ubuntu 24.04): `curl localhost:8080/api/v1/health/ready` và bật/tắt từng service bằng `docker compose stop/start`:

```
đủ dịch vụ        : {"status":"ready","db":"ok","redis":"ok","docker":"ok"} HTTP 200
tắt docker-proxy  : {"status":"not_ready","db":"ok","redis":"ok","docker":"error"} HTTP 503
tắt redis         : {"status":"not_ready","db":"ok","redis":"error","docker":"ok"} HTTP 503
liveness khi tắt redis: 200
refresh khi tắt redis: 503
bật lại           : {"status":"ready","db":"ok","redis":"ok","docker":"ok"} HTTP 200
```

Script `verify_c2.py` chạy trong container api, gọi `http://web/api/v1` (qua Nginx):

```
login sai mật khẩu   : 401
login đúng           : 200
refresh lần 1        : 200
refresh lần 2 (cũ)   : (401, {'detail': 'Refresh token đã được dùng'})
refresh token mới    : 200
audit (3 bản ghi mới nhất): 200
    auth.login {'username': 'admin', 'ip': '172.18.0.4'}
    auth.login_failed {'username': 'admin', 'ip': '172.18.0.4'}
    auth.login {'username': 'admin', 'ip': '172.18.0.4'}
audit có mật khẩu    : False
```

**Giới hạn đã kiểm chứng: Redis restart** (`docker compose restart redis` giữa hai lần dùng cùng một refresh token):

```
refresh trước restart: 200
dùng lại trước restart: 401
dùng lại SAU restart redis: 503
dùng lại lần nữa: 200
```

- Lần đầu sau restart trả 503: client `redis.asyncio` vẫn giữ kết nối cũ đã chết, lệnh đầu tiên lỗi, rồi client tự kết nối lại. Hành vi này chấp nhận được vì 503 là "thử lại sau" (C12 sẽ xử lý phía frontend).
- Sau đó token cũ **dùng lại được** vì danh sách token đã dùng mất cùng Redis (compose chạy `--save "" --appendonly no`). Đã ghi ở docs/08 T8b kèm hướng khắc phục: thêm cột `token_version` vào bảng `users` (cần migration, thuộc B).

## Giải thích

**Rotation là gì, chống được gì.** Refresh token sống 7 ngày. Nếu bị đánh cắp mà không có rotation, kẻ trộm đổi lấy access token mới mãi trong 7 ngày đó. Với rotation, mỗi refresh token chỉ đổi được **một lần**, và lần đổi đó cấp thêm một refresh token mới. Nếu kẻ trộm dùng token trước, người dùng thật sẽ nhận 401 ở lần refresh kế tiếp và phải đăng nhập lại. Nếu người dùng dùng trước, token kẻ trộm cầm trở nên vô dụng.

**Vì sao `SET NX` thay vì danh sách đen theo kiểu GET rồi SET.** `NX` nghĩa là "chỉ ghi nếu key chưa có". Kiểm tra và đánh dấu xảy ra trong một lệnh nguyên tử, nên hai request đến cùng lúc với cùng một token thì chỉ một request ghi được. Test `test_concurrent_refresh_only_one_succeeds` gửi 3 request song song, kết quả `[200, 401, 401]`.

**Vì sao TTL bằng thời gian sống còn lại.** Sau `exp`, PyJWT đã tự từ chối token, nên key không cần giữ lâu hơn. Đặt TTL như vậy giúp Redis (giới hạn 64 MB) không đầy dần lên.

**Vì sao Redis lỗi thì 503 chứ không phải 401.** 401 khiến frontend đăng xuất người dùng. Khi Redis chỉ chết tạm thời, phiên vẫn hợp lệ, nên 503 cho client biết là thử lại sau.

**Vì sao kiểm tra `jti` và `exp` có mặt.** Hai claim này bắt buộc để đánh dấu token. Mọi token do `create_token` sinh đều có, nhưng token nào thiếu thì từ chối luôn, không để lọt qua bước rotation.

**Readiness và liveness khác nhau.** `/health` trả lời "process còn sống", dùng cho healthcheck của compose; nếu nó kiểm tra cả Redis thì Redis chậm sẽ làm API bị restart oan. `/health/ready` trả lời "có phục vụ được request thật không", nên kiểm tra mọi dependency. Test `test_liveness_does_not_touch_dependencies`.

**Vì sao chạy kiểm tra song song và có timeout.** Nếu một dependency treo, `asyncio.wait_for` cắt ở 2 s. Chạy bằng `gather` nên tổng thời gian tối đa khoảng 2 s thay vì 6 s. Docker SDK là thư viện đồng bộ, nên `docker_ping` chạy trong `asyncio.to_thread` để không chặn event loop; `timeout=2` của client giới hạn luôn cả thread đó.

**Vì sao chỉ trả "ok"/"error".** `/health/ready` là endpoint công khai. Thông điệp lỗi gốc (địa chỉ nội bộ, tên host) chỉ ghi vào log server (`readiness_check_failed`). Test kiểm tra chuỗi `docker-proxy` không xuất hiện trong response.

**Audit đăng nhập.**
- Ghi cả lần thất bại, để phát hiện dò mật khẩu.
- Nếu username tồn tại mà sai mật khẩu thì ghi kèm `user_id`, để biết tài khoản nào đang bị nhắm tới.
- Ghi username (cắt 50 ký tự) và IP. Không bao giờ ghi mật khẩu; test kiểm tra mật khẩu không có trong response của `/admin/audit`.
- IP lấy từ `X-Forwarded-For` mà Nginx đặt (PR C1). Header này chỉ đáng tin khi API nằm sau Nginx, và trong compose thì API không mở cổng ra ngoài.

**`GET /admin/audit`.** Chỉ admin (`AdminUser`). `limit` có cận 1–500 bằng `Query(ge=1, le=500)`, giá trị ngoài khoảng thì FastAPI trả 422. Kết quả sắp `created_at` giảm dần.

## Cập nhật sau review

- **B1 (`backend/app/api/routes/auth.py`)**:
  - `_client_ip`: lấy phần tử cuối cùng trong `X-Forwarded-For` (do Nginx nối `$remote_addr` vào cuối) thay vì phần tử đầu, tránh client gửi header giả mạo IP trong `audit_logs`.
  - `refresh`: kiểm tra chặt kiểu `jti` (`str` khác rỗng) và `exp` (`int | float`, loại trừ `bool`) trước khi gọi `refresh_tokens.mark_used(payload)`.
- **B2 (`backend/app/api/routes/health.py`, `backend/app/services/refresh_tokens.py`)**:
  - `docker_ping`: truyền trực tiếp `timeout=CHECK_TIMEOUT_SECONDS` (không ép `int(...)`) và raise `RuntimeError` nếu `client.ping()` trả `False`.
  - `mark_used`: kiểm tra kiểu `jti`/`exp`, tính `remaining = float(exp) - time.time()` và dùng `ttl = max(1, math.ceil(remaining))` để token còn `< 1s` vẫn được đánh dấu đã dùng.
- **Test & lint (`backend/tests/test_auth_session.py`)**: bổ sung 3 test (`test_login_audit_uses_proxy_appended_ip_not_spoofed_xff`, `test_docker_ping_false_makes_ready_503`, `test_refresh_subsecond_remaining_ttl_still_marks_used`); `ruff check` và `ruff format --check` trên 4 file PASS; `pytest tests/test_auth_session.py tests/test_auth_users.py -q --no-cov` đạt **25 passed in 18.31s**.
