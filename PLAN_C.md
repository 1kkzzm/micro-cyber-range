# Kế hoạch chi tiết — Role C (role 3): Remote Access & Realtime

> Phạm vi: 14 issue `role:C-access-realtime` (C1–C14). Step chính **4, 5, 6**, thêm phần hardening ở **Step 9** và bằng chứng cho **Step 10**.
> Mốc đối chiếu code: `main` tại `f12435c`. Nguồn: [backlog và bảng đối chiếu spec](docs/02-project-plan.md), nội dung issue GitHub, [API](docs/07-api.md), [bảo mật](docs/08-security.md), [kiểm thử](docs/09-testing-benchmarks.md) và [ADR terminal](docs/adr/0003-terminal-docker-exec-websocket.md).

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
  C7 --> C6
  C5 --> C13
  B7 --> C11
  B8 --> C6
  B8 --> C14
  B12 --> C9
  A6 --> C14
  C4 --> D11
```

| Đợt | Issue | Mục tiêu |
|---|---|---|
| 0 | S1 | Chuẩn bị môi trường và thống nhất hợp đồng với A/B/D |
| 1 | C1, C2, C3, C7, C12 | Gateway, phiên đăng nhập và xác thực WS. Làm được trước khi sandbox hoạt động |
| 2 | C4, C5, C6, C8, C9 | Chạy terminal và realtime. Làm C4/C5 với dữ liệu test trong lúc chờ B |
| 3 | C10, C11 | Đo trên stack thật. C11 có thể bắt đầu khi B7 sẵn sàng |
| 4 | C13, C14 | Remote desktop và VPN. Chốt thiết kế kết nối với A/B từ đợt 0 |

## Đợt 0 — Chuẩn bị

- [ ] Theo [quy trình dev](docs/10-dev-workflow.md) để dựng Ubuntu 22.04/24.04, Docker, uv và Node 22; chạy `make install`, `make test` và ghi các lỗi baseline nếu có.
- [ ] Dùng `make dev-up` và `make fe` để phát triển. Giữ một lần chạy qua Nginx ở cổng `8080` để kiểm tra đúng đường đi của browser ở môi trường demo.
- [ ] Chốt với B mốc cập nhật `SandboxNode`, nguồn đọc `console.type/shell/user`, schema event và dữ liệu topology dùng khi reconnect. Chốt với A đường vào GUI/VPN và cách giữ cô lập khi hai sandbox dùng cùng subnet.
- [ ] Mỗi issue mở nhánh riêng theo `docs/10`; B review PR của C. Khi đổi hợp đồng REST, chạy `make openapi` và `npm run gen:api` trong `frontend/`.

## Đợt 1 — Gateway, auth và quyền của API

### C1 [#58](https://github.com/1K-Keem/micro-cyber-range/issues/58) — Nginx gateway

- [ ] Kiểm tra `/api/`, `/docs`, `/ws/` và tải lại một URL con của SPA qua Nginx. Giữ HTTP/1.1, `Upgrade`/`Connection` và `proxy_buffering off` cho WS.
- [ ] Cấu hình log của `/ws/` chỉ ghi path và metadata cần thiết, bỏ query có ticket. Kiểm tra cả log ở API. Nếu bật TLS tự ký cho demo LAN, xác nhận browser tin cậy chứng chỉ và frontend mở `wss://` cùng origin.
- [ ] Thử Upgrade với WS test trước. Khi C6 xong, kiểm tra lại với terminal thật.

**Nghiệm thu** — API và SPA chạy cùng origin; terminal vẫn hoạt động sau hơn 60 giây và log không chứa vé.

### C2 [#59](https://github.com/1K-Keem/micro-cyber-range/issues/59) — Refresh, readiness và audit

- [ ] Dùng `jti` có sẵn để đánh dấu refresh token đã dùng trong Redis với thao tác nguyên tử và TTL đến lúc token hết hạn. Hai request dùng cùng token chỉ một request được cấp cặp mới. Kiểm tra hành vi khi Redis lỗi và khi khởi động lại vì Compose đang tắt persistence.
- [ ] `/health/ready` kiểm tra DB, Redis và Docker qua proxy với timeout, trả 503 nếu dependency cần thiết chưa sẵn sàng. Giữ `/health` là liveness.
- [ ] Ghi audit login và hoàn thiện `GET /admin/audit` với `AdminUser`, giới hạn số bản ghi và thứ tự mới nhất trước. Chỉ ghi metadata cần thiết, tránh ghi mật khẩu, JWT, WS ticket hoặc nội dung terminal.

**Nghiệm thu** — Refresh token cũ trả 401 khi dùng lại, readiness phản ánh dependency lỗi, chỉ admin xem được audit.

### C3 [#60](https://github.com/1K-Keem/micro-cyber-range/issues/60) — Vé WebSocket dùng một lần

- [ ] Cấp vé ngẫu nhiên từ `POST /api/v1/auth/ws-ticket`; lưu Redis với TTL 30 giây theo cấu hình và tiêu thụ bằng `GETDEL`.
- [ ] Áp dụng cho sandbox events, terminal và scoreboard. Kiểm tra tài khoản còn hoạt động rồi áp quy tắc quyền của từng route trước khi gửi dữ liệu hoặc gọi Docker. Scoreboard yêu cầu đăng nhập; hai route sandbox kiểm tra owner hoặc staff.
- [ ] Chốt với frontend cách hiển thị lỗi handshake. Từ chối trước khi upgrade sẽ hiện như lỗi handshake trên browser; nếu dùng close code `4401` hoặc `4403` theo `docs/07`, kiểm tra hành vi qua gateway thật.

**Nghiệm thu** — Vé hợp lệ chỉ dùng được một lần, vé hết hạn bị từ chối, vé của sinh viên không mở được stream sandbox người khác.

### C7 [#64](https://github.com/1K-Keem/micro-cyber-range/issues/64) — Quyền tối thiểu qua Docker proxy

- [ ] Liệt kê theo HTTP method và path các thao tác API cần cho readiness và terminal `create/start/resize/inspect` nếu có. Kiểm thử từ API container qua proxy, không xuất cổng proxy ra host.
- [ ] Xác minh các nhóm API images, volumes, networks bị chặn. `CONTAINERS=1` đi cùng `POST=1` là quyền theo nhóm endpoint; đối chiếu với các thao tác ghi container ngoài phạm vi terminal và thu hẹp ACL nếu proxy hiện tại cho phép chúng.
- [ ] Lưu bảng method/path, kết quả mong đợi và kết quả thực vào [tài liệu bảo mật](docs/08-security.md); kiểm tra lại terminal khi thu hẹp quyền.

**Nghiệm thu** — Thao tác terminal và readiness cần thiết chạy được, các thao tác ngoài phạm vi bị từ chối theo bảng kiểm thử.

### C12 [#69](https://github.com/1K-Keem/micro-cyber-range/issues/69) — Bảo mật phiên phía client

- [ ] Chốt cùng C2 cách lưu phiên. Đánh giá access token trong memory và refresh token qua cookie `HttpOnly` với `SameSite`, `Secure` khi dùng HTTPS và kiểm soát CSRF nếu chuyển sang cookie.
- [ ] Kiểm tra tải lại trang, refresh khi nhiều API cùng gặp 401, hai tab cùng refresh và việc xóa phiên khi refresh thất bại. Đồng bộ hợp đồng API nếu đổi cách truyền token.
- [ ] Test `RequireRole` với chưa đăng nhập, sai role và lỗi `/auth/me`; bảo đảm màn hình rời trạng thái tải khi phiên đã hết hạn.

**Nghiệm thu** — Luồng login, tải lại, refresh và logout hoạt động nhất quán; test frontend pass.

## Đợt 2 — Terminal và realtime

### C4 [#61](https://github.com/1K-Keem/micro-cyber-range/issues/61) — Redis pub/sub tới WebSocket

- [ ] Dùng `event_bus.py` hiện có cho `sandbox:<id>` và `scoreboard`. Dựa vào quyền ở C3 để chọn kênh từ route; thống nhất payload và `ts` với B/D theo [docs/07](docs/07-api.md#4-websocket).
- [ ] Khi nhận hoặc gửi WS kết thúc, dừng task còn lại và dọn subscription. Test bằng fakeredis cho kênh đúng, cách ly hai sandbox và cleanup khi ngắt.
- [ ] Đo từ lúc worker publish đến lúc client nhận; giữ phép đo này tách với độ trễ render graph ở C9.

**Nghiệm thu** — Event từ worker tới client dưới 200 ms trong phép đo của C4; D có thể dùng kênh scoreboard cho D11.

### C5 [#62](https://github.com/1K-Keem/micro-cyber-range/issues/62) — Cầu nối Docker TTY

- [ ] Hoàn thiện `bridge_terminal()` cho một container test qua Docker proxy. Tách công việc Docker SDK đồng bộ khỏi event loop; chuyển dữ liệu hai chiều, giữ output TTY dạng binary.
- [ ] Phân biệt dữ liệu phím với resize theo hợp đồng frontend/backend; giới hạn kích thước hợp lệ, bỏ qua resize lặp. Đóng WS, socket và hủy task còn lại khi gặp EOF, timeout hoặc ngắt kết nối; xác minh phiên exec kết thúc.
- [ ] Gắn audit `terminal.open` với user, sandbox và node khi nối C6. Kiểm tra proxy qua cấu hình Docker thật vì hành vi Upgrade tới Docker khác với Upgrade ở Nginx.

**Nghiệm thu** — Shell nhận input và trả output tương tác, resize đúng, đóng tab dọn phiên; `vtysh` trên router hoạt động khi lab tích hợp.

### C6 [#63](https://github.com/1K-Keem/micro-cyber-range/issues/63) — Route terminal theo quyền của sandbox

- [ ] Chờ B8 điền `SandboxNode`; trong lúc chờ, seed hai sandbox/node bằng fixture. Tra node theo `sandbox_id` và `name`; lấy `container_name` từ dữ liệu provision và `shell/user` từ cấu hình node của lab.
- [ ] Kiểm tra quyền với sandbox trước khi tra hoặc trả dữ liệu node. Student phải là owner và node phải cho phép `student_access`; kiểm tra sandbox/node có thể mở phiên và dùng đúng console type. Chốt close code cho node không tồn tại, node chưa chạy và lỗi Docker.
- [ ] Test staff và owner được phép; student khác, node ẩn, node thiếu và node đã dừng bị từ chối. Các ca bị từ chối không gọi Docker.

**Nghiệm thu** — UAT-10 trong [docs/09](docs/09-testing-benchmarks.md) pass, student chỉ mở được terminal node được cấp quyền.

### C8 [#65](https://github.com/1K-Keem/micro-cyber-range/issues/65) — Terminal nhiều tab

- [ ] Tận dụng các tab đang mount trong `LabPage`; chọn tab hợp lệ khi đóng tab đang mở, resize theo panel đang hiển thị.
- [ ] Reconnect có backoff với mỗi lần một vé mới; báo rõ khi mất phiên và khi đang mở shell mới. Dừng retry khi đóng tab, đổi sandbox hoặc thiếu quyền.
- [ ] Dọn socket, timer, observer và xterm cả khi vé trả về sau lúc component đã unmount.

**Nghiệm thu** — Ba terminal hoạt động đồng thời, đổi tab giữ phiên, đứt mạng phục hồi khi được phép và đóng tab không tự mở lại kết nối.

### C9 [#66](https://github.com/1K-Keem/micro-cyber-range/issues/66) — Graph realtime và tiến độ provision

- [ ] Dùng `useSandboxEvents` và `statusOverrides` hiện có. Nối graph thật từ B12 và dùng `provision.step/done/failed` cho tiến độ tại Lab/Dashboard theo luồng B chốt.
- [ ] Redis pub/sub không phát lại event bị lỡ. Sau reconnect, lấy lại snapshot topology/sandbox bằng REST và đồng bộ với event mới; bỏ state và timer của sandbox cũ khi đổi lab.
- [ ] Ghi thời điểm publish và lúc graph cập nhật; đo cùng máy hoặc đồng bộ đồng hồ. Kiểm thử chuyển sandbox, provision fail và reconnect trong lúc node đổi trạng thái.

**Nghiệm thu** — p95 từ event tới graph dưới 1 giây; graph sau reconnect khớp trạng thái thật.

## Đợt 3 — Đo và lấy bằng chứng

### C10 [#67](https://github.com/1K-Keem/micro-cyber-range/issues/67) — Latency terminal

- [ ] Hoàn thiện `tests/e2e/test_latency.py`. Qua Nginx, đợi prompt và gửi tuần tự 200 ký tự, đo round-trip từ gửi tới echo tương ứng. Ghi timeout và số lần lỗi riêng; báo p50/p95/p99 và môi trường đo.
- [ ] Capture HTTP Upgrade `101`, cờ mask và kích thước frame trên lab test. Dùng tài khoản demo và lọc dữ liệu xác thực trước khi đưa capture vào báo cáo.

**Nghiệm thu** — p95 dưới 100 ms trên LAN; lưu `docs/report/data/terminal_latency.csv`, biểu đồ và ảnh frame cho báo cáo.

### C11 [#68](https://github.com/1K-Keem/micro-cyber-range/issues/68) — Latency REST API

- [ ] Thêm `tests/e2e/test_api_latency.py` sau B7; chạy 500 request GET đại diện có token và dữ liệu thật của lab. Ghi endpoint, số mẫu, mã phản hồi, p50/p95 và cấu hình đo.
- [ ] Tách lỗi HTTP khỏi số đo thành công. Với endpoint vượt ngưỡng, xác định chỗ chậm trước khi đề xuất index hoặc cache với B.

**Nghiệm thu** — p95 dưới 200 ms; lưu `docs/report/data/api_latency.csv` và ghi cấu hình máy, client và dataset.

## Đợt 4 — Remote desktop và VPN

### C13 [#70](https://github.com/1K-Keem/micro-cyber-range/issues/70) — Apache Guacamole

- [ ] Sau C5, dựng thử `desktop` (XFCE + VNC) với profile `gui` và xác minh đường kết nối từ `guacd` vào một node. Node đang chạy `network_mode="none"`, vì vậy cần chốt đường truy cập giới hạn theo sandbox với A trước khi chọn cách nối.
- [ ] Tích hợp Guacamole vào tab trình duyệt; tái sử dụng xác thực và phân quyền của terminal. Đích và thông tin kết nối phải do server lấy từ sandbox đã được kiểm tra quyền. Dọn tunnel khi đóng tab hoặc teardown.
- [ ] Demo VNC với desktop node. Kiểm chứng SSH/RDP với node phù hợp khi môi trường có dịch vụ tương ứng; tích hợp RDP vào VM phối hợp với A18 khi VM sẵn sàng. Đo RAM khi bật GUI và giữ profile riêng như Compose hiện tại.

**Nghiệm thu** — Tab desktop mở được từ node hợp lệ; hai sandbox trùng IP vẫn mở đúng desktop và tài khoản ngoài sandbox không mở được phiên. Ghi rõ giao thức đã kiểm chứng.

### C14 [#93](https://github.com/1K-Keem/micro-cyber-range/issues/93) — WireGuard đúng phạm vi sandbox

- [ ] Cùng A6/B8 thiết kế node `vpn` gắn segment theo YAML, một UDP endpoint cho mỗi sandbox. Thử đường UDP trong VM trước vì Docker publish port thông thường cần đường mạng tới container, trong khi node hiện dùng `network_mode="none"`.
- [ ] Chốt cách cấp phát và thu hồi port, peer và key theo vòng đời sandbox. Giới hạn route và rule forward trong netns của node VPN; đồng bộ với cơ chế teardown. Kiểm soát đường vào từ phía máy khách, kể cả khi hai sandbox dùng cùng subnet.
- [ ] Dùng API `GET /api/v1/sandboxes/{id}/vpn-config` và nút tải `.conf` dành cho owner. Tránh cache phản hồi chứa key; thu hồi quyền truy cập khi reset/teardown theo hợp đồng chốt với B.
- [ ] Phối hợp A13 kiểm tra Wireshark và isolation với hai sandbox trùng IP. Dùng máy khách hoặc netns riêng khi thử hai tunnel có route trùng.

**Nghiệm thu** — Máy khách kết nối được node trong sandbox được cấp, không vào được sandbox còn lại hoặc mạng quản trị host; teardown thu hồi peer và port. Lưu log và ảnh handshake đã lọc thông tin xác thực.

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
