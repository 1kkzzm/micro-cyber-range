# PR: feat/60-ws-ticket

Closes #60 (C3: vé WebSocket dùng một lần, xác thực ở mọi WebSocket)

Nhánh tách từ `main`. **Nên merge sau `feat/58-nginx-gateway`**: filter ẩn vé trong log Uvicorn nằm ở PR đó (xem mục Kiểm chứng). PR C2 (`feat/59`), C4 (`feat/61`) và C5 (`feat/62`) chồng lên nhánh này.

## Thay đổi

| File | Nội dung |
|---|---|
| `backend/app/services/ws_ticket.py` (mới) | `issue(user_id)`: `SET ws:ticket:<vé> <user_id> EX 30 NX`. `consume(vé)`: `GETDEL`, trả user_id đúng một lần |
| `backend/app/api/routes/auth.py` | `POST /auth/ws-ticket` cấp vé thật; Redis lỗi thì 503 |
| `backend/app/api/ws/routes.py` | `_open()`: xác thực vé, kiểm tra tài khoản còn hoạt động, phân quyền sandbox, accept rồi mới đóng 4401/4403. Áp dụng cho cả 3 route |
| `backend/app/services/sandbox_service.py` | `get_sandbox_for_user`: 404 nếu không có, 403 nếu student không phải owner (file của B, làm đúng TODO) |
| `backend/tests/conftest.py` | Fixture `fake_redis` (autouse) |
| `backend/tests/test_ws_auth.py` (mới) | 20 test |

Không đổi hợp đồng API: `/auth/ws-ticket` vẫn trả `WsTicket {ticket, expires_in}` như `docs/07`, và `openapi.json` không đổi.

## Kiểm chứng

**Unit/integration test** (`uv run pytest tests/test_ws_auth.py`): 20 passed.

**Stack thật qua Nginx** (VM Ubuntu 24.04). Script `verify_c3.py` chạy trong container `api`: đăng nhập admin, gọi `/auth/ws-ticket`, rồi mở WebSocket tới `ws://web/...` (đi qua Nginx) bằng thư viện `websockets` 17.4:

```
ws-ticket: expires_in = 30 | độ dài vé = 32
lần 1 (vé mới)   : HTTP 101, kết nối mở (chờ 1.5 s không bị đóng)
lần 2 (dùng lại) : HTTP 101, server đóng với code 4401
không có vé      : HTTP 101, server đóng với code 4401
sandbox không có : HTTP 101, server đóng với code 4403
```

Log Nginx: `"GET /ws/scoreboard HTTP/1.1" 101 4 1.549`. Đây là bằng chứng handshake `101` qua gateway mà PR C1 chưa kiểm được.

**Log có lộ vé không:**
- Chỉ nhánh này (từ `main`): log Uvicorn **vẫn ghi vé** (`"WebSocket /ws/scoreboard?ticket=ZOXM..." [accepted]`), vì filter của C1 chưa có.
- Ghép tạm với `feat/58` (nhánh `tmp/verify-58-60`, đã xóa sau khi thử): `"WebSocket /ws/scoreboard?[redacted]" [accepted]`, đếm vé trong log web và api = **0**. Vì vậy cần merge C1 trước.

**CI cục bộ:** lint, test (36 backend, coverage 89%; 13 orchestrator; 4 frontend), build, openapi, gen:api đều PASS.

**Chưa kiểm chứng ở PR này:** terminal thật (route terminal hiện qua được phân quyền rồi đóng 1011 vì `terminal_proxy` chưa làm, sẽ có ở C5), và phản ứng của frontend với 4401/4403 (C8/C12).

Còn 1 warning của Starlette ("dùng httpx với TestClient là deprecated, nên cài httpx2"). Không sửa ở đây vì phải đổi dependency và `uv.lock` chung của cả nhóm.

### Rà lại trước PR ngày 28/11/2026

Khi PostgreSQL không phản hồi ở bước kiểm tài khoản/quyền, handler giờ đóng
WebSocket với `1011`, giống lỗi Redis, thay vì để trình duyệt nhận ngắt bất thường.
Test sử dụng vé hợp lệ, cho bước đọc DB trả lỗi và xác nhận close code. Tất cả 48
test backend trên nhánh C3 pass, coverage 89,16%. Ruff và OpenAPI pass.

## Giải thích

**Vì sao cần vé thay vì gửi JWT.** API `WebSocket` của browser không cho đặt header `Authorization`. Cách duy nhất là cho vào URL, mà URL thì bị ghi vào log, history và proxy. Vé vừa ngắn hạn (30 giây) vừa dùng được đúng một lần, nên có lộ sau khi dùng thì cũng vô hại (docs/08, mối đe dọa T8).

**Vì sao `SET ... NX EX`.**
- `EX 30`: Redis tự xóa vé chưa dùng.
- `NX`: chỉ ghi khi key chưa tồn tại, nên không bao giờ ghi đè vé của người khác. Trùng vé gần như không thể xảy ra (`token_urlsafe(24)` là 192 bit ngẫu nhiên), nhưng `NX` biến trường hợp đó thành lỗi 503 thay vì lặng lẽ trao vé của người này cho người kia.

**Vì sao `GETDEL`.** Đây là một lệnh nguyên tử: đọc rồi xóa trong cùng một bước. Nếu viết `GET` rồi `DEL` thành hai lệnh, hai kết nối đến cùng lúc có thể cùng đọc được trước khi bất kỳ bên nào xóa, tức một vé dùng được hai lần. Test `test_concurrent_consume_only_one_wins` chạy 5 lần `consume` song song và chỉ đúng 1 lần thành công.

**Vì sao giới hạn độ dài vé 64 ký tự.** Vé thật dài 32 ký tự. Chặn chuỗi dài bất thường từ URL trước khi gửi lệnh sang Redis.

**Vì sao accept rồi mới đóng.** Với Starlette, gọi `close()` trước `accept()` thì handshake bị trả HTTP 403. Khi đó browser chỉ nhận mã 1006 (đóng bất thường), không biết lý do. Accept trước thì browser nhận đúng 4401 hoặc 4403 (bảng mã ở docs/07 §4), nên frontend biết khi nào lấy vé mới thử lại (4401) và khi nào dừng hẳn (4403). Kiểm chứng qua Nginx ở trên cho thấy browser nhận được đúng mã.

**Vì sao "sandbox không tồn tại" cũng trả 4403.** Nếu trả mã khác (4404), một student có thể dò xem ID sandbox nào tồn tại. Gộp hai trường hợp lại thì không lộ thông tin gì.

**Vì sao kiểm tra `is_active` khi tiêu thụ vé.** Vé cấp lúc tài khoản còn hoạt động. Nếu admin khóa tài khoản trong 30 giây đó, kết nối vẫn phải bị từ chối. Test: `test_inactive_user_is_4401`.

**Vì sao dùng `AsyncSessionLocal()` ngắn hạn thay vì `Depends(get_db)`.** Dependency giữ session suốt vòng đời request, mà với WebSocket thì có thể là hàng giờ. Sau truy vấn đầu, session giữ một kết nối DB trong transaction mở. Postgres đang giới hạn `max_connections=50`, nên vài chục terminal mở lâu sẽ làm hết kết nối. Ở đây session chỉ mở trong lúc đọc User và Sandbox rồi đóng ngay.

**Vì sao mọi kiểm tra chạy trước khi subscribe hoặc gọi Docker.** Để kết nối bị từ chối không tốn tài nguyên và không lộ dữ liệu. Test `test_terminal_checks_sandbox_before_proxy`: student khác nhận 4403; owner thì qua được tới `terminal_proxy`.

**`get_sandbox_for_user`.** Làm đúng TODO của B: staff (admin, instructor) xem được mọi sandbox, student chỉ xem sandbox của mình. Hàm trả `HTTPException` để route REST dùng lại được; route WS chuyển lỗi đó thành 4403.

**Redis lỗi.** `/auth/ws-ticket` trả 503 (dịch vụ tạm thời không có, client thử lại được), không phải 500. Ở WebSocket thì đóng 1011.

**Fixture `fake_redis`.** TestClient chạy app trong một thread có event loop riêng, mà kết nối `redis.asyncio` gắn với loop đã tạo ra nó. Fixture vì vậy tạo mỗi loop một client, tất cả dùng chung một `FakeServer` nên thấy cùng dữ liệu và pub/sub. Fixture để autouse, nên không test nào vô tình gọi Redis thật.

**Cách test nhận event.** Pub/sub không giữ message, nên publish lần đầu có thể tới trước khi server kịp subscribe. Helper `_receive` publish lặp lại mỗi 50 ms cho tới khi client nhận được. Test chạy TestClient trong `asyncio.to_thread` để loop của pytest vẫn rảnh xử lý DB.

## Cập nhật sau khi chạy cả chuỗi PR

- `docs/07-api.md`: dòng `/auth/ws-ticket` chuyển sang ✅ (commit `docs(api): mark ws-ticket as implemented`).
- **Ổn định test** (2 commit `test(ws): ...`). Khi chạy cả bộ test (lúc PR C5 đã thêm test terminal), các test nhận event qua WS fail ngẫu nhiên với `CancelledError`, khoảng 3–4/10 lượt. Đo được nguyên nhân: lúc thoát phiên, `WebSocketTestSession.__exit__` của Starlette gửi `websocket.disconnect` rồi **hủy app ngay lập tức** (`portal.call(cs.cancel)`), không chờ handler dọn dẹp. Lệnh hủy rơi đúng lúc handler đang `unsubscribe`/`aclose` pubsub thì `CancelledError` lọt ra khỏi cancel scope. Trên uvicorn thật, client ngắt không làm handler bị hủy, nên đây là vấn đề của bộ test.
  - Helper `_receive` publish trong chính event loop của app (`tc.portal.start_task_soon`), gọi TestClient trực tiếp (không qua `asyncio.to_thread`), rồi `_close_gracefully`: đóng socket và chờ `PUBSUB NUMSUB` về 0 trước khi rời context.
  - Kết quả: 10/10 lượt chạy cả bộ test đều pass (79 test, trên nhánh `feat/62`).
