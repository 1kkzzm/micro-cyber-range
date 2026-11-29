# PR: feat/58-nginx-gateway

Closes #58 (C1 — Nginx gateway)

Nhánh tách từ `main`, không phụ thuộc nhánh khác.

## Thay đổi

| File | Nội dung |
|---|---|
| `deploy/nginx/nginx.conf` | `log_format gateway` không ghi query; header `X-Forwarded-*` cho `/ws/`; tắt `error_log` ở `/ws/`; regex `/docs` chặt hơn; bỏ `add_header` trong `/assets/` |
| `backend/app/core/logging.py` | `_WebSocketQueryFilter` thay query của URL `/ws/...` bằng `?[redacted]` trong log Uvicorn |
| `backend/tests/test_logging.py` | Test filter với log handshake WS và log access của Uvicorn |

## Kiểm chứng

Stack thật trong VM Ubuntu 24.04 (Docker 29.10, Compose v5.8): `.env` sinh secret bằng `openssl rand -hex 32`, rồi `docker compose up -d api web`. Script `verify_c1.sh` chạy qua cổng 8080:

```
SPA fallback /labs/x        -> 200 (<div id="root">)
/docs                        -> 200
/docs/oauth2-redirect        -> 200
/openapi.json                -> 200 ({"openapi":"3.1.0","info":{"title":"Micr)
/api/v1/health               -> 200
/docsX (không lọt vào API)   -> 200 (<div id="root">)
Header bảo mật /assets/:
Expires: Sat, 28 Nov 2026 16:18:15 GMT
X-Content-Type-Options: nosniff
X-Frame-Options: DENY
Referrer-Policy: same-origin
WS handshake /ws/scoreboard?ticket=SECRET123:
HTTP/1.1 403 Forbidden
Log web có dòng WS (đã bỏ query):
web-1  | 172.18.0.1 [2026-11-21T16:18:15+00:00] "GET /ws/scoreboard HTTP/1.1" 403 0 0.001
Log api có dòng WS:
api-1  | INFO:     172.18.0.1:0 - "WebSocket /ws/scoreboard?[redacted]" 403
Số lần SECRET123 xuất hiện trong log web+api: 0
```

CI cục bộ: `make lint`, `make test`, `cd frontend && npm run build` — kết quả ở cuối file.

**Phạm vi lượt thử đầu:** Bản C1 đứng riêng kiểm HTTP và log của kết nối bị từ chối.
Kiểm handshake thành công và terminal cần ghép C3/C5/C6. TLS tự ký là phần tùy chọn
và chưa được nghiệm thu trong PR này.

### Rà lại trước PR ngày 28/11/2026

Dựng project thử riêng trên Ubuntu 24.04.5 LTS từ C1 `08a9408` ghép
C6 `3ed8121` (đã chứa C3/C5/C7). Kiểm REST readiness, Swagger, OpenAPI, SPA fallback
và các header trên file asset. WebSocket qua Nginx trả HTTP 101. Vé dùng lần hai
bị đóng `4401` và sandbox không tồn tại bị đóng `4403`. Hai log vẫn hiện
đường dẫn WS và mã trạng thái trong khi các giá trị vé thử không xuất hiện.

Ca terminal dùng một container Alpine riêng, có init và không có network. Seed
scenario/sandbox/node giả vào PostgreSQL của project thử để đi qua route terminal
C6 và Docker proxy. Gửi một lệnh in giá trị, đợi **65,0 giây không gõ**, rồi gửi
lệnh thứ hai trên cùng socket và nhận đúng output. Đây là phép thử gateway/TTY
trên container thử. Ca sandbox do B8 provision sẽ được ghi riêng khi nghiệm thu C5/C6.
Bộ backend của C1 trước commit có 32 test pass, coverage 84,75%.

## Giải thích

**Vì sao log Nginx phải bỏ query.** Browser không gửi được header `Authorization` khi mở WebSocket, nên vé được truyền qua `?ticket=`. Format log mặc định (`combined`) ghi `$request`, tức nguyên dòng request có cả query. Ai đọc được log sẽ thấy vé. `log_format gateway` ghi `$request_method $uri $server_protocol`; biến `$uri` là path đã chuẩn hóa, không có query.

**Vì sao tắt `error_log` trong `location /ws/`.** Khi upstream lỗi, Nginx ghi vào error log một dòng có `request: "GET /ws/...?ticket=..."`, và không có cách định dạng lại dòng này. Đánh đổi: mất log lỗi upstream của riêng `/ws/`. Vẫn theo dõi được bằng mã trạng thái trong access log và log của API. Vé chỉ sống 30 giây và dùng một lần, nhưng vẫn không nên để lọt ra file log tồn tại lâu.

**Vì sao thêm `X-Forwarded-For`/`X-Forwarded-Proto` cho `/ws/`.** Giống `location /api/`, để API biết IP thật của client và client đi bằng `http` hay `https` khi cần ghi audit.

**Vì sao viết lại regex `/docs`.** Regex cũ `^/(docs|redoc|openapi.json)` không có `$`. Vì vậy `/docsX` hay `/docs-anything` cũng bị đẩy sang API, và dấu `.` khớp mọi ký tự. Regex mới chỉ nhận đúng `/docs`, `/docs/oauth2-redirect` (Swagger UI cần đường này cho nút Authorize), `/redoc` và `/openapi.json`. Bằng chứng: `/docsX` giờ do SPA trả về.

**Vì sao bỏ `add_header Cache-Control` trong `/assets/`.** Trong Nginx, một `location` có `add_header` riêng thì **không kế thừa** các `add_header` khai báo ở `server`. Bản cũ làm file JS/CSS mất `X-Content-Type-Options`, `X-Frame-Options`, `Referrer-Policy`. `expires 7d` vẫn tự sinh `Cache-Control: max-age`. Bằng chứng: `curl -I` một file trong `/assets/` thấy đủ 3 header.

**Vì sao cần filter ở phía API.** Uvicorn tự ghi log handshake WS kèm full path, qua logger `uvicorn.error` (dòng `"WebSocket /ws/...?ticket=..." [accepted]`) và `uvicorn.access`. Filter dùng regex `(/ws/[^?\s"']*)\?[^\s"']*` để thay toàn bộ query sau path `/ws/` bằng `?[redacted]`. Filter sửa cả `record.msg` lẫn `record.args`, vì Uvicorn truyền URL qua `args` để `AccessFormatter` tự ghép. Nếu chỉ sửa `msg` thì URL trong `args` vẫn lộ. Filter giữ nguyên kiểu tuple của `args` để `AccessFormatter` vẫn đọc được `request_line` và `status_code`.

**Test.** `test_logging.py` kiểm hai trường hợp:
1. Log handshake với nhiều kiểu query, kể cả `%74icket` (chữ `t` viết dạng mã hóa URL) và ticket nằm sau tham số khác. Filter bỏ cả query nên không phụ thuộc tên tham số.
2. Log access chạy qua chính `AccessFormatter` của Uvicorn vẫn ra đúng request line và status 403.

## Kết quả CI cục bộ

```
PASS lint
PASS test
PASS build
PASS openapi
PASS genapi
TOTAL                               1069    165    85%
21 passed (backend) · 13 passed, 1 deselected (orchestrator) · 4 passed (frontend)
CI: ALL PASS
```
