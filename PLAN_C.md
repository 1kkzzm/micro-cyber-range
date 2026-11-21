# Kế hoạch chi tiết — Role C (role 3): Remote Access & Realtime

> Phạm vi: 14 issue `role:C-access-realtime` (C1–C14). Step chính **4, 5, 6**, thêm phần hardening ở **Step 9** và bằng chứng cho **Step 10**.
> Mốc đối chiếu code: `main` tại `f12435c`. Nguồn: [backlog và bảng đối chiếu spec](docs/02-project-plan.md), nội dung issue GitHub, [API](docs/07-api.md), [bảo mật](docs/08-security.md), [kiểm thử](docs/09-testing-benchmarks.md) và [ADR terminal](docs/adr/0003-terminal-docker-exec-websocket.md).

Đã rà lại 14 issue C1–C14 ngày 17/11/2026. Repo chứa bản diễn giải đề bài trong `docs/02`; cần đối chiếu file đề gốc khi nhóm có bản đó. C13 và C14 thuộc backlog hiện tại. ADR-0003 và comment trong schema vẫn gọi GUI là tùy chọn, nên cập nhật chúng khi làm C13 theo issue #70.

## Hiện trạng code

| File | Đã có | Chưa làm hoặc cần kiểm chứng |
|---|---|---|
| `deploy/nginx/nginx.conf` | SPA fallback, proxy REST/Swagger, WebSocket Upgrade, timeout và tắt buffer | Kiểm thử qua gateway thật, loại ticket khỏi access log, TLS tùy chọn |
| `backend/app/api/routes/auth.py`, `health.py`, `admin.py` | Login, JWT, refresh, kiểm tra DB, model `AuditLog` | Chặn refresh token dùng lại, kiểm tra Redis/Docker, ghi và đọc audit, cấp WS ticket |
| `backend/app/api/ws/routes.py`, `backend/app/services/event_bus.py` | Ba route WS và Redis pub/sub sync/async | `_auth_ticket()` luôn trả `None`; cần phân quyền sandbox và dọn phiên khi ngắt |
| `backend/app/services/terminal_proxy.py` | Chữ ký `bridge_terminal()` và mô tả giao thức | Cầu nối TTY, resize, cleanup, audit; hiện đóng với `1011` |
| `frontend/src/api/client.ts`, `store/auth.ts`, `components/layout/RequireRole.tsx` | Refresh khi gặp 401, gom yêu cầu refresh đồng thời trong một tab, route guard | Token còn lưu trong localStorage; xử lý phiên hết hạn và phối hợp nhiều tab |
| `frontend/src/lib/ws.ts`, `components/terminal/WebTerminal.tsx`, `pages/LabPage.tsx` | Lấy vé qua API, event WS có backoff, terminal đã resize và giữ mounted khi đổi tab, graph nhận `node.status` | Reconnect terminal, đồng bộ graph sau khi rớt mạng, tiến độ provision và kiểm thử với sandbox thật |
| `docker-compose.yml`, `orchestrator/orchestrator/runtime/docker_runtime.py` | Docker socket proxy cho API; `guacd` có profile `gui`; node mặc định `network_mode="none"` | Kiểm chứng quyền Docker, kết nối GUI theo sandbox, thiết kế đường vào VPN |
| `tests/e2e/test_latency.py`, `docs/09-testing-benchmarks.md` | Khung benchmark terminal và phương pháp đo | Terminal test còn skip; API benchmark chưa có; cần CSV và capture |

## Thứ tự tổng quát

```mermaid
flowchart LR
  C2 --> C12
  C3 --> C4 --> C9
  C3 --> C5 --> C6 --> C8 --> C10
  C1 --> C10
  C5 --> C7
  C5 --> C13
  B7 --> C11
  B8 --> C6
  B8 --> C14
  B8 --> C13
  A6 --> C13
  B12 --> C9
  A6 --> C14
  C4 --> D11
```

| Đợt | Issue | Mục tiêu |
|---|---|---|
| 0 | S1, thử kết nối C13/C14 | Chuẩn bị môi trường; cùng A thử đường GUI/UDP trên container test trước khi viết phần tích hợp |
| 1 | C1, C2, C3, C12; khảo sát C7 | Gateway, phiên đăng nhập và xác thực WS. Test quyền sandbox bằng fixture trước khi B8 sẵn sàng |
| 2 | C4, C5, C6, C8, C9 | Chạy terminal và realtime. Làm C4/C5 với dữ liệu test trong lúc chờ B |
| 3 | C7, C10, C11 | Chốt ACL bằng lời gọi Docker thực tế rồi đo. C11 có thể bắt đầu khi B7 sẵn sàng |
| 4 | C13, C14 | Hoàn thiện UI, API và lifecycle từ kết quả thử ở đợt 0; bắt đầu tích hợp ngay khi A6/B8 sẵn sàng |

C7 xác minh lại các thao tác thật sau C5. C13/C14 chạy song song với đợt 2–3 khi phụ thuộc sẵn sàng. Các mũi tên tới A/B mô tả điều kiện để nghiệm thu trên lab thật, còn test riêng có thể dùng fixture/container test.

## Bắt đầu làm — thứ tự PR

Rà lại ngày 20/11/2026. `origin/main` vẫn là skeleton. Nhánh remote duy nhất ngoài `main` là `claude/affectionate-newton-2vjsga`, chỉ chứa `PLAN_A.md`. B và D chưa có nhánh hay plan. Phần C1 đang làm dở trên `role-3`: log format Nginx bỏ query, filter `_WebSocketQueryFilter` cho log Uvicorn và `backend/tests/test_logging.py`.

### Điểm vướng cần xử lý trước khi viết code

- **Quyền sandbox dùng chung.** C3, C4 và C6 cần `get_sandbox_for_user()` trong `backend/app/services/sandbox_service.py`, hiện vẫn `raise NotImplementedError` (thuộc B7). Chốt với B: B làm hàm này trước, hoặc C viết trong PR C3 và B review.
- **Close code WS không tới được browser.** `backend/app/api/ws/routes.py` gọi `ws.close(4401)` trước `accept()`, nên Starlette trả HTTP 403 ngay lúc handshake. Sửa trong C3: accept trước rồi mới đóng với `4401`/`4403`.
- **Redis trong test.** `event_bus.get_async_redis()` dùng client global. Thêm fixture `fakeredis.aioredis.FakeRedis` vào `backend/tests/conftest.py` để thay client này; C2, C3 và C4 dùng chung fixture.
- **Rủi ro lớn nhất là C5.** API gọi Docker qua `tecnativa/docker-socket-proxy` (HAProxy, `DOCKER_HOST=tcp://docker-proxy:2375`). Cần spike sớm để xác nhận `exec_start(socket=True)` hijack được qua proxy. Nếu không được, cập nhật ADR-0003 trước khi viết C5.
- **Môi trường dev.** C1–C12 làm được trên Windows với uv và Docker Desktop (`make dev-up`). C14 (WireGuard trong netns) cần VM Ubuntu.
- **Đánh đổi trong C1.** `error_log /dev/null` ở `location /ws/` tránh lộ ticket nhưng mất log lỗi upstream của WS; ghi lý do vào PR. Bỏ `add_header` trong `/assets/` vì `add_header` ở cấp location đè mất các header bảo mật khai báo ở cấp server.

### Thứ tự PR

Mỗi PR một nhánh `feat/<số-issue>-<mô-tả>` tách từ `main` theo `docs/10`; B review.

| # | PR | Nội dung chính | Cần trước |
|---|---|---|---|
| 0 | Chuẩn bị | Cài uv, `make install`, `make test` xanh. Push `role-3` hoặc tách `PLAN_C.md` thành PR docs | — |
| 1 | C1 `feat/58-nginx-gateway` | Commit phần WIP. Chạy qua cổng 8080: `/api`, `/docs`, tải lại URL con của SPA, upgrade `/ws/` | — |
| 2 | Spike C5 (không merge) | Script exec TTY qua docker-proxy; ghi kết quả vào #62 | — |
| 3 | C3 `feat/60-ws-ticket` | `POST /auth/ws-ticket` (`SET NX EX`), `_auth_ticket` dùng `GETDEL` và kiểm tra `is_active`, accept rồi close `4401`/`4403`, fixture fakeredis. Test vé dùng hai lần, vé hết hạn, student mở sandbox người khác | hàm quyền sandbox (B) |
| 4 | C2 `feat/59-auth-refresh` | Xoay refresh token (đánh dấu `jti` bằng `SET NX` + TTL), `/health/ready` ping Redis và Docker (503 khi lỗi), audit login, `GET /admin/audit` | PR 3 |
| 5 | C4 `feat/61-ws-events` | Dọn subscription khi ngắt, cách ly hai sandbox, đo publish → nhận | PR 3 |
| 6 | C5 `feat/62-terminal-proxy` | Docker SDK chạy trong thread, input gửi binary và resize gửi JSON text (sửa đồng thời `WebTerminal.tsx` và `docs/07`), hủy hai chiều khi một đầu đóng, audit `terminal.open` | spike thành công |
| 7 | C12 `feat/69-client-session` | Chốt cách lưu token, test `RequireRole`, tách refresh 401 với lỗi mạng/503 | PR 4 |
| 8 | C6, C8, C9 | Route terminal theo `SandboxNode`, nhiều tab và reconnect, graph realtime | B8, B12 |
| 9 | C7, C10, C11 | ACL docker-proxy, đo latency terminal và API, CSV vào `docs/report/data/` | C5, C8, B7 |
| 10 | C13, C14 | Guacamole, WireGuard | A6, B8 |

PR 1–7 không phụ thuộc A6/B8 nên làm được ngay.

### Cần chốt với nhóm ngay

- B: ai viết `get_sandbox_for_user`; nguồn `console.shell/user` vì `SandboxNode` chưa lưu console; schema event `provision.*`.
- D: payload `score.updated` trên kênh `scoreboard`.
- A: theo `PLAN_A.md`, node VPN của C14 nằm trong netns sandbox và A13 test luôn đường VPN; thống nhất thiết kế khi A6 xong.

## Đợt 0 — Chuẩn bị

- [ ] Theo [quy trình dev](docs/10-dev-workflow.md) để dựng Ubuntu 22.04/24.04, Docker, uv và Node 22; chuẩn bị `.env` từ `.env.example` với secret riêng, chạy `make install`, `make test` và ghi các lỗi baseline nếu có. Các lệnh Make/bash chạy trong môi trường Linux của nhóm; kiểm thử netns và WireGuard cần kernel hỗ trợ tương ứng.
- [ ] Dùng `make dev-up` và `make fe` để phát triển. Giữ một lần chạy qua Nginx ở cổng `8080` để kiểm tra đúng đường đi của browser ở môi trường demo.
- [ ] Chốt với B mốc cập nhật `SandboxNode`, nguồn đọc `console.type/shell/user`, schema event và dữ liệu topology dùng khi reconnect. Chốt với A đường vào GUI/VPN và cách giữ cô lập khi hai sandbox dùng cùng subnet.
- [ ] Dùng container test cùng A chứng minh `guacd` mở được VNC đúng sandbox và máy khách gửi UDP tới WireGuard được. Ghi sơ đồ, lệnh tái lập và kết quả cách ly vào phần việc C13/C14 trước khi triển khai API/UI cho chúng.
- [ ] Dùng `role-3` làm nhánh công việc của phần C theo lựa chọn của thành viên. Khi cần tách PR nhỏ theo `docs/10`, có thể dùng nhánh theo issue. B review PR của C. Khi đổi hợp đồng REST, chạy `make openapi` và `npm run gen:api` trong `frontend/`.

## Đợt 1 — Gateway, auth và quyền của API

### C1 [#58](https://github.com/1K-Keem/micro-cyber-range/issues/58) — Nginx gateway

- [ ] Kiểm tra `/api/`, `/docs`, `/ws/` và tải lại một URL con của SPA qua Nginx. Giữ HTTP/1.1, `Upgrade`/`Connection` và `proxy_buffering off` cho WS.
- [ ] Cấu hình log của `/ws/` chỉ ghi path và metadata cần thiết, bỏ query có ticket. Kiểm tra cả log ở API. Nếu bật TLS tự ký cho demo LAN, xác nhận browser tin cậy chứng chỉ và frontend mở `wss://` cùng origin.
- [ ] Thử Upgrade với WS test trước. Khi C6 xong, kiểm tra lại với terminal thật.

**Nghiệm thu** — API và SPA chạy cùng origin; terminal vẫn hoạt động sau hơn 60 giây và log không chứa vé.

### C2 [#59](https://github.com/1K-Keem/micro-cyber-range/issues/59) — Refresh, readiness và audit

- [ ] Dùng `jti` có sẵn để đánh dấu refresh token đã dùng trong Redis với thao tác nguyên tử và TTL đến lúc token hết hạn. Hai request dùng cùng token chỉ một request được cấp cặp mới. Chốt cùng C12 cách phối hợp refresh giữa các tab trước khi áp dụng rotation.
- [ ] Test Redis mất kết nối và khởi động lại. Compose đang tắt persistence nên blacklist sẽ mất sau restart; chọn lưu trạng thái thu hồi bền vững hoặc cơ chế vô hiệu hóa refresh token thuộc phiên cũ, ghi rõ cách khôi phục. Khi kho trạng thái không khả dụng, refresh trả lỗi dịch vụ và frontend giữ trạng thái lỗi để thử lại có kiểm soát.
- [ ] `/health/ready` kiểm tra DB, Redis và Docker qua proxy với timeout, trả 503 nếu dependency cần thiết chưa sẵn sàng. Giữ `/health` là liveness.
- [ ] Ghi audit login và hoàn thiện `GET /admin/audit` với `AdminUser`, giới hạn số bản ghi và thứ tự mới nhất trước. Chỉ ghi metadata cần thiết, tránh ghi mật khẩu, JWT, WS ticket hoặc nội dung terminal.

**Nghiệm thu** — Refresh token cũ trả 401 khi dùng lại, readiness phản ánh dependency lỗi, chỉ admin xem được audit.

### C3 [#60](https://github.com/1K-Keem/micro-cyber-range/issues/60) — Vé WebSocket dùng một lần

- [ ] Cấp vé ngẫu nhiên từ `POST /api/v1/auth/ws-ticket`; lưu Redis với `SET NX EX` và TTL 30 giây theo cấu hình, tiêu thụ bằng `GETDEL`. Test hai lần mở đồng thời bằng cùng một vé, chỉ một kết nối được xác thực.
- [ ] Áp dụng cho sandbox events, terminal và scoreboard. Kiểm tra tài khoản còn hoạt động rồi áp quy tắc quyền của từng route trước khi gửi dữ liệu hoặc gọi Docker. Scoreboard yêu cầu đăng nhập; hai route sandbox kiểm tra owner hoặc staff.
- [ ] Trả `4401`/`4403` theo `docs/07` bằng cách accept rồi đóng ngay khi xác thực hoặc phân quyền thất bại, trước khi subscribe hay gọi Docker. Kiểm tra mã browser nhận qua Nginx để frontend dừng reconnect khi thiếu quyền. Gọi `close()` trước `accept()` của Starlette sẽ trả HTTP 403 khi handshake. [Tài liệu Starlette](https://starlette.dev/websockets/#send-denial-response)

**Nghiệm thu** — Vé hợp lệ chỉ dùng được một lần, vé hết hạn bị từ chối, vé của sinh viên không mở được stream sandbox người khác.

### C7 [#64](https://github.com/1K-Keem/micro-cyber-range/issues/64) — Quyền tối thiểu qua Docker proxy

- [ ] Liệt kê theo HTTP method và path các thao tác API cần cho readiness và terminal `create/start/resize/inspect` nếu có. Kiểm thử từ API container qua proxy, không xuất cổng proxy ra host.
- [ ] Xác minh các nhóm API images, volumes, networks bị chặn. Cấu hình HAProxy v0.3.0 cho phép nhóm `/containers` khi `CONTAINERS=1`, còn `POST=1` mở phương thức ghi. Thêm ca kiểm tra `POST /containers/create`, start và delete trên container test, rồi giới hạn ACL theo method/path cần cho terminal. [Cấu hình proxy upstream](https://raw.githubusercontent.com/Tecnativa/docker-socket-proxy/v0.3.0/haproxy.cfg)
- [ ] Lưu bảng method/path, kết quả mong đợi và kết quả thực vào [tài liệu bảo mật](docs/08-security.md); kiểm tra lại terminal khi thu hẹp quyền.

**Nghiệm thu** — Thao tác terminal và readiness cần thiết chạy được, các thao tác ngoài phạm vi bị từ chối theo bảng kiểm thử.

### C12 [#69](https://github.com/1K-Keem/micro-cyber-range/issues/69) — Bảo mật phiên phía client

- [ ] Chốt cùng C2 cách lưu phiên. Đánh giá access token trong memory và refresh token qua cookie `HttpOnly` với `SameSite`, `Secure` khi dùng HTTPS và kiểm soát CSRF nếu chuyển sang cookie. Ghi quyết định và hợp đồng được chọn trước khi sửa cả backend/frontend.
- [ ] Kiểm tra tải lại trang, refresh khi nhiều API cùng gặp 401, hai tab cùng refresh và việc xóa phiên khi refresh thất bại. Đồng bộ hợp đồng API nếu đổi cách truyền token.
- [ ] Test `RequireRole` với chưa đăng nhập, sai role và lỗi `/auth/me`; bảo đảm màn hình rời trạng thái tải khi phiên đã hết hạn. Refresh 401 thì xóa phiên, lỗi mạng/503 thì hiện trạng thái thử lại để người dùng phục hồi khi dịch vụ trở lại.

**Nghiệm thu** — Luồng login, tải lại, refresh và logout hoạt động nhất quán; test frontend pass.

## Đợt 2 — Terminal và realtime

### C4 [#61](https://github.com/1K-Keem/micro-cyber-range/issues/61) — Redis pub/sub tới WebSocket

- [ ] Dùng `event_bus.py` hiện có cho `sandbox:<id>` và `scoreboard`. Dựa vào quyền ở C3 để chọn kênh từ route; thống nhất payload và `ts` với B/D theo [docs/07](docs/07-api.md#4-websocket).
- [ ] Khi nhận hoặc gửi WS kết thúc, dừng task còn lại và dọn subscription. Test bằng fakeredis cho kênh đúng, cách ly hai sandbox và cleanup khi ngắt.
- [ ] Đo từ lúc worker publish đến lúc client nhận; giữ phép đo này tách với độ trễ render graph ở C9.

**Nghiệm thu** — Event từ worker tới client dưới 200 ms trong phép đo của C4; D có thể dùng kênh scoreboard cho D11.

### C5 [#62](https://github.com/1K-Keem/micro-cyber-range/issues/62) — Cầu nối Docker TTY

- [ ] Hoàn thiện `bridge_terminal()` cho một container test qua Docker proxy. Tách công việc Docker SDK đồng bộ khỏi event loop; chuyển dữ liệu hai chiều, giữ output TTY dạng binary.
- [ ] Chốt khung message phân biệt phím với resize. Skeleton đang gửi cả hai bằng text nên thao tác paste nguyên JSON resize có thể bị hiểu thành điều khiển. Một cách xử lý là gửi input UTF-8 bằng binary và resize bằng text JSON, cập nhật đồng thời frontend, backend và `docs/07`; test Unicode, paste JSON và resize không hợp lệ.
- [ ] Khi một chiều kết thúc, chủ động hủy và await task còn lại, đóng socket cả lúc khởi tạo lỗi. `TaskGroup` cần xử lý trường hợp một task trả về bình thường còn task kia tiếp tục chờ.
- [ ] Theo dõi exec ID và kiểm tra tiến trình sau khi đóng tab. Docker Exec API có create/start/resize/inspect; cần thử và ghi cách kết thúc shell/nhóm tiến trình của phiên khi socket đóng. Test đóng tab khi chạy lệnh kéo dài, kiểm tra phiên terminal khác vẫn hoạt động. [Docker Exec API](https://docs.docker.com/reference/api/engine/version/v1.45/#tag/Exec)
- [ ] Gắn audit `terminal.open` với user, sandbox và node khi nối C6. Kiểm tra proxy qua cấu hình Docker thật vì hành vi Upgrade tới Docker khác với Upgrade ở Nginx.

**Nghiệm thu** — `vtysh`, `top`, `vim` hoạt động trên image có cài công cụ tương ứng, resize đúng, input Unicode và paste JSON giữ nguyên nội dung, đóng tab dọn được phiên đã mở.

### C6 [#63](https://github.com/1K-Keem/micro-cyber-range/issues/63) — Route terminal theo quyền của sandbox

- [ ] Chờ B8 điền `SandboxNode`; trong lúc chờ, seed hai sandbox/node bằng fixture. Tra node theo `sandbox_id` và `name`; lấy `container_name` từ dữ liệu provision. `SandboxNode` chưa lưu console; thống nhất với B đọc `shell/user/type` từ YAML của scenario dùng để provision, cùng quy tắc giữ cấu hình đó ổn định trong vòng đời lab.
- [ ] Kiểm tra quyền với sandbox trước khi tra hoặc trả dữ liệu node. Student phải là owner và node phải cho phép `student_access`; kiểm tra sandbox/node có thể mở phiên và dùng đúng console type. Chốt close code cho node không tồn tại, node chưa chạy và lỗi Docker.
- [ ] Test staff và owner được phép; student khác, node ẩn, node thiếu và node đã dừng bị từ chối. Các ca bị từ chối không gọi Docker.

**Nghiệm thu** — UAT-10 trong [docs/09](docs/09-testing-benchmarks.md) pass, student chỉ mở được terminal node được cấp quyền.

### C8 [#65](https://github.com/1K-Keem/micro-cyber-range/issues/65) — Terminal nhiều tab

- [ ] Tận dụng các tab đang mount trong `LabPage`; chọn tab hợp lệ khi đóng tab đang mở, resize theo panel đang hiển thị.
- [ ] Reconnect có backoff với mỗi lần một vé mới; báo rõ khi mất phiên và khi đang mở shell mới. Dừng retry khi đóng tab, đổi sandbox hoặc thiếu quyền.
- [ ] Với `4401` do vé hết hạn hoặc đã dùng, thử lấy vé mới có giới hạn số lần. Nếu API cấp vé trả 401 sau khi refresh thất bại thì yêu cầu đăng nhập lại, còn 403/WS `4403` thì dừng vì thiếu quyền. Với lỗi mạng/503, thử lại theo backoff. Áp dụng chính sách này cho cả terminal và `useSandboxEvents`; tránh reset số lần thử chỉ vì handshake vừa mở rồi đóng ngay.
- [ ] Dọn socket, timer, observer và xterm cả khi vé trả về sau lúc component đã unmount.

**Nghiệm thu** — Ba terminal hoạt động đồng thời, đổi tab giữ phiên, đứt mạng phục hồi khi được phép và đóng tab không tự mở lại kết nối.

### C9 [#66](https://github.com/1K-Keem/micro-cyber-range/issues/66) — Graph realtime và tiến độ provision

- [ ] Dùng `useSandboxEvents` và `statusOverrides` hiện có. Nối graph thật từ B12 và dùng `provision.step/done/failed` cho tiến độ tại Lab/Dashboard theo luồng B chốt.
- [ ] Redis pub/sub không phát lại event bị lỡ. Sau reconnect, thiết lập subscription trước và lấy snapshot REST. Cùng B chốt thứ tự commit/publish và cơ chế nhận biết cập nhật mới hơn, chẳng hạn revision chung cho snapshot/event, để kết quả REST muộn và event cũ đều không ghi đè trạng thái mới. Bỏ state, timer và kết quả request của sandbox cũ khi đổi lab.
- [ ] Ghi thời điểm publish và lúc graph cập nhật; đo cùng máy hoặc đồng bộ đồng hồ. Kiểm thử chuyển sandbox, provision fail và reconnect trong lúc node đổi trạng thái.

**Nghiệm thu** — p95 từ event tới graph dưới 1 giây; graph sau reconnect khớp trạng thái thật.

## Đợt 3 — Đo và lấy bằng chứng

### C10 [#67](https://github.com/1K-Keem/micro-cyber-range/issues/67) — Latency terminal

- [ ] Hoàn thiện `tests/e2e/test_latency.py`. Qua Nginx, mở terminal test ở chế độ echo phù hợp, dọn output khởi tạo rồi gửi tuần tự 200 ký tự và ghép đúng từng echo để đo round-trip. Ghi timeout và số lần lỗi riêng; báo p50/p95/p99 và môi trường đo.
- [ ] Capture HTTP Upgrade `101`, cờ mask và kích thước frame trên lab test. Dùng tài khoản demo và lọc dữ liệu xác thực trước khi đưa capture vào báo cáo.

**Nghiệm thu** — p95 dưới 100 ms trên LAN; lưu `docs/report/data/terminal_latency.csv`, biểu đồ và ảnh frame cho báo cáo.

### C11 [#68](https://github.com/1K-Keem/micro-cyber-range/issues/68) — Latency REST API

- [ ] Thêm `tests/e2e/test_api_latency.py` sau B7; chạy 500 request GET đại diện có token và dữ liệu thật của lab. Ghi endpoint, số mẫu, mã phản hồi, p50/p95 và cấu hình đo.
- [ ] Tách lỗi HTTP khỏi số đo thành công. Với endpoint vượt ngưỡng, xác định chỗ chậm trước khi đề xuất index hoặc cache với B.

Theo `docs/09` §3, chạy mỗi benchmark C10/C11 ba lần ở ba thời điểm, lưu mẫu thô theo từng lượt và báo trung bình ± độ lệch chuẩn. Báo p95 từng endpoint cùng số lỗi để tránh kết quả gộp che endpoint chậm.

**Nghiệm thu** — p95 dưới 200 ms; lưu `docs/report/data/api_latency.csv` và ghi cấu hình máy, client và dataset.

## Đợt 4 — Remote desktop và VPN

### C13 [#70](https://github.com/1K-Keem/micro-cyber-range/issues/70) — Apache Guacamole

- [ ] Từ kết quả thử ở đợt 0, sau C5 tích hợp image `desktop` (XFCE + VNC), thêm vào `images/build-all.sh` và bật profile `gui`. `NodeKind.DESKTOP` đã có; console hiện mới có `shell/vnc/none`, cần bổ sung cấu hình host/port/credential phía server cho giao thức sử dụng.
- [ ] Cùng A6/B8 gắn đường vào `guacd` với đúng sandbox vì node đang `network_mode="none"` và hai lab có thể trùng IP. Xác minh tuyến và cleanup của đường kết nối đã chọn trước khi nối UI.
- [ ] Tích hợp tunnel guacd qua WebSocket, dùng `guacamole-common-js` trên frontend và chọn client guacd tương thích cho backend như issue #70 yêu cầu. Tái sử dụng xác thực và phân quyền terminal. Đích và thông tin kết nối do server lấy từ sandbox đã kiểm tra quyền; dọn tunnel khi đóng tab hoặc teardown.
- [ ] Demo VNC với desktop node. Kiểm chứng SSH/RDP với node phù hợp khi môi trường có dịch vụ tương ứng; tích hợp RDP vào VM phối hợp với A18 khi VM sẵn sàng. Đo RAM khi bật GUI và giữ profile riêng như Compose hiện tại.

**Nghiệm thu** — Tab desktop mở được từ node hợp lệ; hai sandbox trùng IP vẫn mở đúng desktop và tài khoản ngoài sandbox không mở được phiên. Ghi rõ giao thức đã kiểm chứng.

### C14 [#93](https://github.com/1K-Keem/micro-cyber-range/issues/93) — WireGuard đúng phạm vi sandbox

- [ ] Cùng A6/B8 thiết kế node `vpn` gắn segment theo YAML, một UDP endpoint cho mỗi sandbox. Thử đường UDP trong VM trước vì Docker publish port thông thường cần đường mạng tới container, trong khi node hiện dùng `network_mode="none"`.
- [ ] Thêm `NodeKind.VPN`, cấu hình DSL cần thiết, capability trong `CAPS_BY_KIND`, image `images/vpn/`, danh sách build và hiển thị graph. Cùng B cập nhật validate, dữ liệu runtime, API/types và tài liệu khi thêm field. Chuẩn bị một topology tối giản để kiểm thử xuyên suốt.
- [ ] Chốt cách cấp phát và thu hồi port, peer và key theo vòng đời sandbox. Giới hạn route và rule forward trong netns của node VPN; đồng bộ với cơ chế teardown. Kiểm soát đường vào từ phía máy khách, kể cả khi hai sandbox dùng cùng subnet.
- [ ] Bật `net.ipv4.ip_forward` trong netns VPN và kiểm tra đường hồi đáp từ node đích về IP tunnel của máy khách. Theo topology đã chọn, cấu hình route ngược hoặc SNAT trong netns của node VPN và ghi rõ phương án. Test request/reply với node cùng segment và node qua router trong topology mẫu, sau khi định tuyến nội bộ của lab đã hoạt động.
- [ ] File client chỉ định `AllowedIPs` bằng subnet sandbox. Phía server gắn peer với IP tunnel được cấp và chặn đích ngoài sandbox bằng rule trong netns. Thử client tự sửa `AllowedIPs` sang `0.0.0.0/0` để chứng minh giới hạn truy cập do phía server thực thi. [WireGuard Cryptokey Routing](https://www.wireguard.com/#cryptokey-routing)
- [ ] Dùng API `GET /api/v1/sandboxes/{id}/vpn-config` và nút tải `.conf` dành cho owner. Tránh cache phản hồi chứa key; thu hồi quyền truy cập khi reset/teardown theo hợp đồng chốt với B.
- [ ] Phối hợp A13 kiểm tra Wireshark và isolation với hai sandbox trùng IP. Dùng máy khách hoặc netns riêng khi thử hai tunnel có route trùng. Khi thử chặn host, ép gói đi qua tunnel và capture xác nhận interface để phân biệt với đường LAN đang dùng mở web/API.

**Nghiệm thu** — Máy khách kết nối được node trong sandbox được cấp. Gói đi qua tunnel bị chặn khi nhắm tới sandbox còn lại hoặc mạng quản trị host. Teardown thu hồi peer và port. Lưu log và ảnh handshake đã lọc thông tin xác thực.

## Kiểm tra trước khi đóng issue

Mốc kiểm thử theo cấu hình hiện tại là tối đa bốn sandbox hoạt động (`CR_MAX_ACTIVE_SANDBOXES_TOTAL=4`). C8 kiểm tra ba terminal đồng thời cho một người dùng. Khi tích hợp cả nhóm, thử bốn sandbox cùng mở terminal và nhận event để phát hiện thao tác Docker chặn event loop.

| Phạm vi | Bằng chứng tối thiểu |
|---|---|
| C2/C3 | Test fakeredis cho refresh dùng lại và dùng đồng thời, vé hết hạn và hai lần tiêu thụ đồng thời, tài khoản bị vô hiệu hóa; kiểm thử restart kho thu hồi trên stack thật |
| C4/C5/C6 | Test quyền với hai sandbox, hủy task khi một đầu ngắt, giả lập Docker lỗi, giới hạn resize; xác minh tiến trình và socket trên Docker thật |
| C8/C9/C12 | Vitest cho refresh lỗi, unmount khi đang lấy vé, reconnect và đổi sandbox, tab terminal, snapshot REST trả về chậm hơn event |
| C1/C7/C13/C14 | Kết quả chạy qua Nginx/proxy và Linux thật cho Upgrade, ACL, GUI/VPN, sandbox trùng IP, cleanup sau lỗi và teardown |

- [ ] Chạy test đúng phần thay đổi, `make lint`, `make test` và `cd frontend && npm run build` theo CI. Lệnh build chạy TypeScript check và Vite build, bổ sung phần mà `make test` chưa kiểm tra. Khi đổi API/schema, xuất lại OpenAPI/types và cập nhật tài liệu tương ứng; phối hợp S2 để backend đạt coverage ≥ 70% khi nộp.
- [ ] Đưa lệnh tái lập, kết quả thực và giới hạn đã đo vào PR. Những dòng checklist trong file này thể hiện công việc còn phải thực hiện.

## Phối hợp

| Với | Nội dung cần chốt sớm |
|---|---|
| A (A6, A13, A18) | Đường vào `guacd`/WireGuard, teardown và bằng chứng cách ly, VM cho bài kiểm tra RDP khi có |
| B (B7, B8, B9, B12, B13) | Quyền sandbox dùng chung, cấu hình console, `SandboxNode`, event provision/node, REST snapshot cho reconnect; B review PR của C |
| D (D11, D14) | Hợp đồng `score.updated`, phạm vi kênh theo quyền, CSV và điều kiện đo để tổng hợp benchmark |
| Cả nhóm (S3, S5, S6) | Checkpoint `v0.5-alpha` theo S3 là draft report và CLI 3-node ping. Demo C dùng stack thật cho vòng tổng duyệt và video cuối kỳ |

Backlog hiện tại dùng C1–C14 trong `docs/02-project-plan.md`. Nhãn GitHub còn trả một số issue từ cách chia vai cũ, ví dụ [#15](https://github.com/1K-Keem/micro-cyber-range/issues/15) trùng phần terminal và [#25](https://github.com/1K-Keem/micro-cyber-range/issues/25) tương ứng đầu việc video nay theo S5 [#88](https://github.com/1K-Keem/micro-cyber-range/issues/88). Theo mã mới khi chia việc và mở PR.

## Bằng chứng cho báo cáo & vấn đáp

- [ ] Sơ đồ browser → Nginx → FastAPI → Docker TTY và worker → Redis → WebSocket → graph.
- [ ] Demo login, sandbox lên tiến độ, mở ba terminal, thử truy cập node ẩn, cho thấy trạng thái sau khi reconnect. Quay GUI/VPN với sandbox riêng khi C13/C14 đạt nghiệm thu.
- [ ] Gom CSV terminal/API, số đo graph/event, capture Upgrade/WireGuard đã lọc và bảng quyền Docker cho D14.
- [ ] Giải thích được vì sao ticket dùng một lần, cách dọn hai đầu của phiên terminal, vì sao cần snapshot sau khi mất pub/sub và cách giữ cô lập khi hai sandbox trùng IP.
