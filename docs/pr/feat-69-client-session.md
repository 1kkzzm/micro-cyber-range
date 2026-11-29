# PR: feat/69-client-session

Closes #69 (C12: bảo mật phiên phía client)

**Chồng lên `feat/59-auth-refresh`** (cần rotation refresh token của C2). Độc lập với `feat/61`, `feat/62`, `feat/64`.

## Thay đổi hợp đồng API (đã cập nhật docs/07, OpenAPI, `schema.d.ts`)

| Endpoint | Trước | Sau |
|---|---|---|
| `POST /auth/login`, `/auth/token` | trả `TokenPair {access_token, refresh_token}` | trả `AccessToken {access_token, token_type, expires_in}` + `Set-Cookie: cr_refresh=…; HttpOnly; SameSite=strict; Path=/api/v1/auth; Max-Age=604800` (thêm `Secure` khi chạy HTTPS) |
| `POST /auth/refresh` | body `{refresh_token}` | đọc cookie `cr_refresh`, **bỏ qua body**; trả `AccessToken` + cookie mới |
| `POST /auth/logout` | — | mới: thu hồi refresh token trong cookie, xóa cookie, luôn 204 |

Đã kiểm tra những chỗ dùng hợp đồng cũ: chỉ có frontend (`LoginPage`, `client.ts`) và test. `scripts/`, e2e và `seed.py` không dùng `refresh_token`. Swagger UI (`/auth/token`) vẫn chạy vì OAuth2 chỉ cần `access_token` và `token_type`.

## Thay đổi

| File | Nội dung |
|---|---|
| `backend/app/api/routes/auth.py` | `_start_session` đặt cookie; `refresh` đọc cookie; `logout` mới; `_is_https` dựa vào `X-Forwarded-Proto` của Nginx |
| `backend/app/schemas/auth.py` | `AccessToken` thay cho `TokenPair`; bỏ `RefreshRequest` |
| `frontend/src/store/auth.ts` | Bỏ `persist` (localStorage): access token chỉ nằm trong memory |
| `frontend/src/api/client.ts` | `refreshSession()` dùng chung một request trong tab và khóa `navigator.locks` giữa các tab; trả `ok` / `unauthorized` / `unavailable`; `logout()`; `retry: false` cho đăng nhập |
| `frontend/src/components/layout/RequireRole.tsx` | Tải lại trang thì khôi phục phiên qua cookie; 401 về `/login`; lỗi mạng/503 hoặc `/auth/me` lỗi thì hiện nút "Thử lại" |
| `frontend/src/pages/LoginPage.tsx`, `AppLayout.tsx`, `api/types.ts` | Theo hợp đồng mới; nút đăng xuất gọi `POST /auth/logout` |
| Test | `test_auth_cookie.py` (8), cập nhật `test_auth_session.py` và `test_auth_users.py`; Vitest `session.test.tsx` (10), cập nhật test store |
| `docs/07-api.md`, `docs/08-security.md` | Bảng endpoint; thêm T13 (XSS đánh cắp token) |

## Kiểm chứng

**Test.** Backend: `test_auth_cookie.py`, `test_auth_session.py`, `test_auth_users.py` 30 passed. Vitest: 15 passed. Các ca Vitest:
- 3 request cùng gặp 401 thì chỉ gọi refresh 1 lần, cả 3 được gọi lại với token mới.
- Refresh trả 401 thì xóa phiên.
- Refresh trả 503 hoặc lỗi mạng thì giữ phiên, ném 503.
- `retry:false` không kích hoạt refresh.
- `RequireRole`: chưa đăng nhập thì về `/login`; tải lại trang thì khôi phục được; server lỗi thì hiện "Thử lại"; sai role thì về dashboard; `/auth/me` lỗi thì hiện "Thử lại".

CI cục bộ: lint, test (59 backend, coverage 89%; 13 orchestrator; 15 frontend), build, openapi, gen:api đều PASS.

**Qua Nginx** (`curl` trong VM): `set-cookie: cr_refresh=<jwt>; HttpOnly; Max-Age=604800; Path=/api/v1/auth; SameSite=strict`.

**Trình duyệt thật** (trình duyệt tích hợp, mở `http://localhost:18080` qua SSH tunnel tới Nginx trong VM; tài khoản thử `c12test` tạo riêng cho lần kiểm chứng):

| Bước | Kết quả |
|---|---|
| Đăng nhập | vào dashboard; `document.cookie` **không** thấy `cr_refresh`; `localStorage` = `{}`, `sessionStorage` = `{}` |
| Tải lại trang `/scoreboard` | vẫn đăng nhập. Thứ tự request: `/auth/refresh` → `/auth/me` → `/scoreboard` |
| Hai lần refresh song song **không** khóa | `[200, 401]`: tab chậm hơn sẽ bị văng ra vì rotation |
| Hai lần refresh song song **có** `navigator.locks.request('cr-refresh')` | `[200, 200]` |
| Bấm "Đăng xuất" rồi mở lại `/scoreboard` | về `/login`; `POST /auth/refresh` sau đó trả 401 |

**Phạm vi lượt thử ban đầu:** HTTP qua Nginx; lần chạy HTTPS và Vite trên bản ghép mới được ghi ở cuối tài liệu.

## Giải thích

**Vì sao bỏ localStorage.** Script nào chạy được trên trang (XSS, thư viện bị nhiễm mã độc) cũng đọc được localStorage, và mang đi được refresh token sống 7 ngày. Giờ:
- Access token (30 phút) chỉ ở trong biến JS. Vẫn có thể bị đọc trong lúc trang đang mở, nhưng hết hạn nhanh.
- Refresh token nằm trong cookie `HttpOnly`, JavaScript không đọc được (đã kiểm chứng: `document.cookie` không có `cr_refresh`).

**Các thuộc tính cookie.**
- `SameSite=Strict`: trình duyệt không gửi cookie kèm request do trang của site khác khởi tạo, nên site khác không gọi được `/auth/refresh` thay người dùng (CSRF). Dù có gọi được thì response chứa access token cũng không đọc được vì CORS.
- `Path=/api/v1/auth`: cookie chỉ được gửi tới các endpoint auth, không đi kèm mọi request API khác và không lọt vào log của những route đó.
- `Secure` khi request gốc là HTTPS: Nginx đặt `X-Forwarded-Proto`. Chạy HTTP trong LAN thì không đặt `Secure`, nếu đặt thì trình duyệt sẽ bỏ cookie.
- `Max-Age` bằng thời hạn của refresh token (7 ngày).

**Vì sao `/auth/refresh` bỏ qua token trong body.** Nếu vẫn nhận token qua body thì code nào đọc được token cũng dùng được như trước, và lớp bảo vệ HttpOnly mất tác dụng. Test `test_refresh_ignores_token_in_body`.

**Vì sao `logout` trả `Response` riêng.** Khi route trả về một `Response` mới, FastAPI không gộp header của tham số `response`. Muốn xóa cookie thì phải gọi `delete_cookie` trên đúng object được trả về, với cùng `path` và các cờ như lúc đặt, nếu khác thì trình duyệt coi là một cookie khác.

**Tải lại trang.** Access token mất khi tải lại, nên `RequireRole` gọi `refreshSession()` đúng một lần (`useRef` chặn gọi lặp khi React render lại). Kết quả:
- `ok`: tiếp tục gọi `/auth/me`.
- `unauthorized`: về `/login`.
- `unavailable` (mất mạng, 503 khi database lỗi, xem [bản sửa C2](../adr/0008-durable-refresh-revocation.md)): hiện "Thử lại" và giữ người dùng ở trang hiện tại. Refresh không còn phụ thuộc Redis; WS ticket và readiness vẫn phụ thuộc Redis.

**Một tab, nhiều request cùng 401.** Biến `refreshing` giữ promise đang chạy; mọi request gặp 401 đợi chung một promise đó. Nếu không làm vậy, 3 request sẽ gửi 3 lần refresh với cùng một cookie, rotation cho qua 1 lần, 2 lần còn lại nhận 401 và người dùng bị đăng xuất.

**Nhiều tab.** Mỗi tab có access token riêng trong memory nhưng dùng chung cookie. Hai tab refresh cùng lúc thì gửi cùng một refresh token, và rotation từ chối lần thứ hai (đã đo được: `[200, 401]`). `navigator.locks.request("cr-refresh", ...)` xếp hàng các tab: tab sau chỉ gửi khi tab trước xong, lúc đó trình duyệt đã có cookie mới (đo được: `[200, 200]`). Trình duyệt không có Web Locks thì bỏ qua khóa và vẫn chạy như cũ.

**`retry: false` khi đăng nhập.** Sai mật khẩu trả 401. Nếu không chặn, `api()` sẽ coi đó là token hết hạn và gọi refresh vô ích.

**`/auth/me` lỗi.** Bản cũ kẹt ở "Đang tải…" mãi mãi. Giờ hiện lỗi kèm nút thử lại (`me.refetch()`). Nếu `/auth/me` trả 401 thì `api()` đã tự refresh; refresh cũng thất bại thì phiên bị xóa và chuyển về `/login`.

## Cập nhật sau review

Khắc phục vấn đề B7 phát hiện khi review:

- **`frontend/src/api/client.ts` (`doRefresh`)**: bọc `await res.json()` trong `try/catch` trả về `"unavailable"` và kiểm tra `access_token` là chuỗi không rỗng trước khi gọi `setAccessToken`, tránh kẹt `"Đang tải…"` khi proxy/server trả 200 kèm HTML hoặc body lỗi.
- **`frontend/src/components/layout/RequireRole.tsx`**: siết điều kiện `useEffect` thành `if (boot !== "pending" || accessToken || started.current) return;` để không gọi `/auth/refresh` thừa khi `clear()` được gọi sau khi đã đăng nhập (`boot === "ok"`).
- **`frontend/src/components/layout/AppLayout.tsx` & `frontend/src/pages/LoginPage.tsx`**: gọi `queryClient.clear()` khi đăng xuất và sau khi đăng nhập thành công để xóa sạch cache React Query của phiên/người dùng cũ.
- **`frontend/src/__tests__/session.test.tsx`**: bổ sung 3 test cho các ca trên (refresh trả 200 không phải JSON, `clear()` sau khi đã đăng nhập không gọi `/auth/refresh`, bấm đăng xuất xóa cache React Query).

**Kiểm chứng lại sau sửa:**
- `npm run lint`: PASS (`eslint .`).
- `npm test -- --run`: 2 files passed, 18 tests passed (`components.test.tsx`: 5, `session.test.tsx`: 13).
- `npm run build`: PASS (`tsc --noEmit && vite build`).

## Nghiệm thu lại sau khi cập nhật C2 (29/11/2026)

Ghép C12 `542fffe` với C2 `4ce792c`, tree chạy thử `b95f88f`. Ubuntu
24.04.5 LTS, Chromium Headless 159.0.8154.6, Playwright 1.65.1. Dùng Nginx
với chứng chỉ tự ký của project thử và Vite qua HTTP loopback. Hai project
thử dùng PostgreSQL/Redis riêng, đã dọn container, volume và network.

| Ca kiểm | Kết quả |
|---|---|
| Login HTTPS và cookie | Chromium lưu `Secure`, `HttpOnly`, `SameSite=Strict`, path `/api/v1/auth`. Cookie vắng mặt ở route ngoài auth và browser storage rỗng. |
| Reload và hai tab | Cả hai tab mở scoreboard đồng thời, gọi refresh qua Web Locks, đều nhận 200 và render trang có phiên. |
| Refresh tạm lỗi | Giả lập một phản hồi 503 ở trình duyệt. Trang giữ nguyên, hiện Thử lại. Bấm thử lại gửi request thật và phục hồi với 200. |
| Logout, refresh 401 và đổi người dùng | Logout 204, cookie bị xóa, mở lại scoreboard nhận 401 rồi về login. Login tài khoản student trên cùng tab, vào route admin bị đưa về dashboard của student. |
| Vite qua HTTP | Login, reload khôi phục phiên và logout đều qua. Cookie có các cờ dự kiến của HTTP. |
| Migration và Redis thật | `python3 scripts/verify_c2_redis_restart.py --contract cookie` thoát 0. Sau Redis restart, cookie đã xoay và cookie đã logout cùng trả 401. Refresh đồng thời trả 200/401/401. |

Preflight trên Ubuntu: 95 backend (90,38% coverage), 71 orchestrator và 21
frontend. Ruff, ESLint, typecheck, frontend build đều qua. OpenAPI/types sinh
lại khớp từng byte với archive đầu vào. Sau khi PR chuyển base sang main,
chạy lại browser và script trên bản ghép mới.

## Thứ tự refresh và logout sau khi ghép vào main

Refresh xoay cookie, còn logout thu hồi cookie đang có khi request được gửi.
Hai thao tác chạy đồng thời có thể làm logout đến trước khi trình duyệt nhận
cookie mới. Vì vậy cả hai cùng dùng Web Lock `cr-refresh`. Giữ tên khóa
đã dùng để các thao tác refresh đi qua cùng hàng đợi với logout.

Trong một tab, logout từ chối refresh mới và chờ lượt đang chạy trước khi
gửi request. Refresh đến muộn bỏ qua access token khi tab đã bắt đầu logout.
Nhiều lần gọi logout cùng chờ một promise. Nếu mất mạng, tab vẫn xóa phiên
trong bộ nhớ. Phạm vi phối hợp giữa các tab cần trình duyệt hỗ trợ Web Locks.
Các tab khác vẫn dùng access token đã nhận đến khi token hết hạn.

Ubuntu 24.04.5 qua 52 test frontend, gồm ba ca mới cho refresh chồng logout,
hàng đợi Web Locks và lỗi mạng. ESLint, TypeScript và production build đều
qua. Chromium dùng hai tab chung cookie qua Nginx/FastAPI trong Compose
project riêng. Khi lượt refresh đang chờ response, logout đợi khóa. Sau
khi refresh hoàn tất, logout trả 204 và cookie biến mất. Tab mới nhận 401
và về login. PostgreSQL có hai dấu vết thu hồi, một của refresh và một
của logout. Dọn project thử sau khi hoàn tất.
