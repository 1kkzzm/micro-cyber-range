# ADR-0007: Remote desktop HTML5 qua Apache Guacamole (`guacd`) và cầu nối per-session cho container `network_mode=none`

- Trạng thái: Đề xuất (bản nháp thiết kế cho C13 / issue #70; cập nhật phần GUI của ADR-0003 khi bật `--profile gui`)
- Ngày: 2026-11-25 · Người quyết định: C (ACCESS) — phối hợp A (NET) & B (LAB)

## Bối cảnh

### 1. Cập nhật trạng thái so với ADR-0003
- [ADR-0003](0003-terminal-docker-exec-websocket.md) chốt mô hình web terminal (`xterm.js` ↔ WebSocket ↔ `docker exec`) cho `ConsoleType.SHELL` và ghi *"Guacamole chỉ cho GUI (tùy chọn)"*. Tương ứng trong `orchestrator/orchestrator/topology/schema.py`, `NodeKind.DESKTOP` và `ConsoleType.VNC` vẫn được chú thích là tùy chọn / stretch goal.
- Theo yêu cầu của **C13 (#70)**, nền tảng cần hỗ trợ chính thức remote desktop HTML5 (VNC/RDP/SSH qua `guacd`) khi người vận hành bật profile `gui` (`docker compose --profile gui up -d`).
- **ADR-0007 không thay thế phần shell terminal của ADR-0003**: `ConsoleType.SHELL` tiếp tục đi qua `xterm.js` ↔ `docker exec` (độ trễ thấp, không tốn thêm dịch vụ). ADR-0007 **chuẩn hóa kiến trúc cho nhánh GUI (`--profile gui`)** và cập nhật trạng thái từ "tùy chọn chưa có thiết kế kết nối" sang thiết kế triển khai chính thức cho `kind: desktop`, `kind: vm` (A18) và node hỗ trợ VNC/RDP/SSH. Khi hiện thực C13, cần cập nhật lại ghi chú liên quan trong ADR-0003 và `schema.py`.

### 2. Bài toán cốt lõi: `guacd` ở tầng platform ↔ sandbox `network_mode="none"` và trùng IP
- Theo [ADR-0002](0002-linux-bridge-veth.md) và `orchestrator/orchestrator/runtime/docker_runtime.py`, mọi container sandbox (`kind: desktop`, `kind: vm`, `kind: server`, ...) đều khởi tạo với `network_mode="none"`: không có `eth0`, không nối vào Docker bridge mặc định, và mọi giao diện mạng lab (`eth1`..`eth15`) chỉ gắn vào Linux bridge riêng của từng sandbox qua netlink.
- Hai sandbox khác nhau (hoặc hai sinh viên làm cùng một scenario) **có thể dùng hoàn toàn trùng dải IP** (ví dụ cùng dùng `10.0.10.20/24`).
- Trong `docker-compose.yml`, service `guacd` (`guacamole/guacd:1.5.5`, `profiles: ["gui"]`, `mem_limit: 128m`) chạy ở **tầng platform** (mạng Docker Compose nội bộ cùng `api`, tách biệt khỏi mọi netns của sandbox).
- `guacd` giao tiếp với đích bằng kết nối TCP tới cổng dịch vụ (VNC `5900`, RDP `3389`, SSH `22`). Vì vậy bài toán đặt ra là: **làm sao để `guacd` mở kết nối TCP tới đúng dịch vụ bên trong đúng sandbox được yêu cầu mà:**
  1. Không tạo đường mạng chéo giữa hai sandbox (giữ nguyên cô lập T1 trong `docs/08-security.md`).
  2. Không tạo đường mạng từ sandbox vào platform `api`/`guacd`/`postgres`/`redis` (giữ nguyên cô lập T2).
  3. Không xung đột khi hai sandbox có IP trùng nhau.

## Quyết định

1. **Giữ nguyên `network_mode="none"`** cho toàn bộ sandbox container (`desktop`, `vm`, ...). Tuyệt đối không gắn `guacd` hay tạo interface quản lý phụ nối thẳng vào bridge của sandbox.
2. **Dùng cầu nối TCP-to-exec per-session tại tầng platform (Phương án B1)**:
   - Mỗi phiên kết nối GUI mở một cầu nối điểm-tới-điểm cô lập chỉ tồn tại trong vòng đời phiên WebSocket đó:
     ```text
     Browser (guacamole-common-js)
       ──WS (/ws/sandboxes/{id}/nodes/{node}/desktop?ticket=)──► Nginx (/ws/)
       ──WS──► api (FastAPI)
                 ├── TCP :4822 (Guacamole protocol) ──► guacd
                 └── TCP ephemeral listener (Compose net, chỉ 1 kết nối từ guacd)
                       ◄──TCP── guacd kết nối tới api:<ephemeral_port>
                       ◄──HTTP hijack (docker exec via docker-proxy)──► container cr-<sid6>-<node>
                                                                         └── stdio <-> 127.0.0.1:<port> (socat)
     ```
   - `api` không gọi trực tiếp vào IP lab của sandbox mà định danh đích bằng `container_name` (`cr-<sid6>-<node>`) qua `docker-proxy`, chạy bộ chuyển tiếp stdio ↔ loopback bên trong chính netns container (`127.0.0.1:5900` / `3389` / `22`, hoặc tới địa chỉ nội bộ của guest trong netns `kind: vm`).
3. **Chuẩn hóa tuyến WebSocket, xác thực và bảo mật**:
   - Endpoint: `/ws/sandboxes/{id}/nodes/{node}/desktop?ticket=` (subprotocol `guacamole`).
   - Tái sử dụng trọn vẹn luồng `ws_ticket` (C3), `get_sandbox_for_user` + `student_access` + kiểm tra `status == running` (C6), kiểm tra `console.type` hợp lệ (`vnc`/`rdp`/`ssh`), ghi audit `desktop.open` (không log thông tin xác thực).
   - Toàn bộ credential VNC/RDP/SSH lưu và đọc ở phía server, tuyệt đối không trả xuống browser.
4. **Tách rời tài nguyên bằng Compose profile `gui`**:
   - Giữ `guacd` trong `profiles: ["gui"]`, `mem_limit: 128m` để không làm tăng RAM idle baseline `< 2.5 GB` khi triển khai bài lab chỉ dùng CLI/WebTerminal.

## Phương án đã cân nhắc

### Đường nối `guacd` ↔ sandbox

| Tiêu chí | Phương án A: Gắn `guacd` (hoặc NIC phụ) vào bridge chung với các sandbox | Phương án B1 (Chọn): `api` làm TCP-to-`docker exec` bridge per-session qua `docker-proxy` | Phương án B2: `worker` / sidecar đặc quyền mở tunnel qua `nsenter` netns |
|---|---|---|---|
| Giữ `network_mode="none"` & cô lập T1/T2 | **Phá vỡ**: tạo đường L2/L3 chung giữa các sandbox và tới `guacd` | **Giữ nguyên 100%**: không thêm NIC, không sửa bridge/iptables | Giữ `network_mode="none"`, nhưng tăng bề mặt tấn công ở dịch vụ có `SYS_ADMIN`/`SYS_PTRACE` |
| Xử lý hai sandbox trùng IP | **Thất bại**: xung đột ARP/route, có thể nối nhầm desktop sinh viên khác | **Tự nhiên**: định danh bằng `cr-<sid6>-<node>`, nối tới `127.0.0.1:<port>` trong từng netns riêng | Xử lý được nếu map theo PID netns, nhưng phức tạp hơn |
| Độ trễ khởi tạo & cleanup khi đóng tab | Nhanh nhưng rò rỉ đường mạng suốt vòng đời lab | **Thu hồi tức thì**: đóng listener + đóng hijack socket khi WS đóng; `socat` thoát theo EOF | Phải thêm cơ chế RPC/Celery hoặc daemon riêng để tạo/hủy socket |
| Mức độ phù hợp với platform hiện có | Thấp (vi phạm `docs/08-security.md`) | **Cao**: tái sử dụng `api` (single-process uvicorn), `docker-proxy` ACL (C7), `socat` (đã có trong `images/vm/Dockerfile`) | Trung bình (phải thêm IPC mới giữa `api` và `worker` hoặc sidecar đặc quyền mới) |
| Kết luận | **LOẠI** | **CHỌN** | Dự phòng nếu `api` chuyển sang multi-worker hoặc cần tránh `docker exec` |

### Chi tiết kỹ thuật & điểm cần kiểm soát ở Phương án B1

1. **Cách `guacd` nối về `api` mà không lộ ra host hay sandbox**:
   - `api` (hiện chạy single-process `uvicorn` theo `backend/Dockerfile`, `read_only: true`, `cap_drop: [ALL]`) mở `asyncio.start_server(...)` trên cổng ephemeral (`port=0`) gắn vào interface mạng Compose nội bộ (không publish port ra host).
   - Khi gửi lệnh `connect` tới `guacd:4822`, `api` truyền `hostname` = địa chỉ IP nội bộ của `api` trên mạng Compose (hoặc `api`) và `port` = cổng ephemeral vừa mở.
   - Listener này **chỉ chấp nhận đúng 1 kết nối TCP**, kiểm tra peer IP khớp container `guacd` (phân giải DNS `guacd` trong mạng Compose), có timeout chờ kết nối ngắn (ví dụ 5 giây), rồi đóng listener ngay sau khi đã `accept()` được `guacd`.
   - *Lưu ý mở rộng*: nếu sau này `api` chạy nhiều worker process, listener TCP in-process vẫn hoạt động miễn các worker đều dùng chung IP container `api` và cổng ephemeral do OS cấp phát không trùng; trường hợp dùng Unix domain socket qua volume chia sẻ giữa `api` và `guacd` không bắt buộc vì `guacd` giao tiếp chuẩn bằng TCP host/port (và `api` đang `read_only: true`).

2. **Chuyển tiếp bên trong container sandbox và `kind: vm`**:
   - Với `kind: desktop` (và `server` nếu mở VNC/RDP/SSH): lệnh `exec` trong container chạy một helper tối giản (ví dụ `socat -t 0 STDIO TCP:127.0.0.1:<port>`) không cần mở TTY (`tty=False`, `stdin=True`), bơm raw byte hai chiều giữa socket TCP từ `guacd` và hijack socket của `docker exec`.
   - Với `kind: vm` (`images/vm/entrypoint.sh` trên `main` hiện chạy QEMU với `-display none`, `tapN` ↔ `ethN` bằng `tc mirred`):
     - Nếu dùng VNC từ QEMU: chạy QEMU với `-vnc 127.0.0.1:0` (hoặc Unix socket VNC trong container `vm`), `socat` trong container `vm` nối thẳng `127.0.0.1:5900` — không phụ thuộc cấu hình IP bên trong guest.
     - Nếu kiểm thử RDP (`3389`) hoặc SSH (`22`) chạy **bên trong guest VM**: gói từ `socat` đi qua `tapN` tới IP guest trong netns container `vm`; cần thống nhất với A18 địa chỉ đích ổn định (ví dụ IP interface đầu tiên của guest hoặc port-forward trong `entrypoint.sh` / QEMU `hostfwd` nếu có).
   - **Dọn tiến trình khi ngắt kết nối (bài học từ C5)**: đóng hijack socket từ phía `api` phải kích hoạt EOF phía `stdin` của `socat` để `socat` thoát ngay, tránh tiến trình mồ côi trong sandbox. Nếu `docker exec` không tắt ngay khi một đầu đóng half-close, cần kiểm tra cờ `-t 0` / script wrapper hoặc mở rộng ACL `docker-proxy`.

3. **Ảnh hưởng tới `docker-socket-proxy` ACL (C7)**:
   - Hiện tại `deploy/docker-proxy/haproxy.cfg.template` (trên nhánh C7 `feat/64-docker-proxy-acl`) chỉ cho phép:
     - `GET /_ping`, `/version`
     - `POST /containers/cr-<6 hex>-<node>/exec`
     - `POST /exec/<64 hex>/start`, `POST /exec/<64 hex>/resize`
     - `GET /exec/<64 hex>/json`
   - Luồng B1 dùng đúng `POST /containers/cr-<sid6>-<node>/exec` và `POST /exec/<id>/start` (và có thể `GET /exec/<id>/json` để kiểm tra thoát), nên **tái sử dụng nguyên vẹn bề mặt ACL hiện có của C7** mà không cần mở thêm quyền nguy hiểm (`CONTAINERS` list/inspect toàn cục, `kill`, `create`...).
   - Tuy nhiên, cần lưu ý hai điểm khi C5/C13 dùng chung `docker-proxy`:
     1. Bật `exec` không giới hạn lệnh tạo cơ hội cho lỗi logic ở `api` chạy lệnh tùy ý trong sandbox — vì vậy phía `api` phải build `argv` dạng list cố định (không qua `sh -c`), chỉ nối tới `127.0.0.1` (hoặc IP nội bộ đã validate) và cổng hợp lệ theo `Console` của node.
     2. Timeout `timeout tunnel 1h` trong HAProxy `haproxy.cfg.template` khớp `proxy_read_timeout 1h` của Nginx; cần giữ đồng bộ để phiên desktop idle không bị cắt sớm ở tầng giữa.

## Thiết kế giao thức & bảo mật

### 1. Backend WebSocket tunnel (`/ws/sandboxes/{id}/nodes/{node}/desktop?ticket=`)

- **Xác thực & phân quyền (trước khi mở cầu nối `guacd` / Docker)**:
  1. Tiêu thụ `ticket` một lần qua `ws_ticket.consume(ticket)` (C3 — `GETDEL ws:ticket:<ticket>` trong Redis, TTL 30s) và kiểm tra `user.is_active`; thất bại → `accept()` rồi `close(4401)`.
  2. Kiểm tra quyền sở hữu/staff qua `get_sandbox_for_user(db, sandbox_id, user)`; không tồn tại hoặc không có quyền → `accept()` rồi `close(4403)` (nhất quán với `ws/routes.py` để không lộ ID sandbox).
  3. Kiểm tra trạng thái sandbox: chỉ cho phép khi `sandbox.status == SandboxStatus.RUNNING` (đồng bộ quy tắc C6); nếu không → đóng với mã thống nhất của C6 (chờ chốt B/C6, đề xuất `4409` hoặc `4403` tùy bảng mã).
  4. Tra `SandboxNode(sandbox_id, name=node)`: thiếu node hoặc chưa có `container_name` → `close(4404)`. Nếu `user.role == STUDENT` và `not target.student_access` → `close(4403)`.
  5. Kiểm tra cấu hình `Console` của node (đọc phía server từ scenario YAML / dữ liệu provision của B8): chỉ cho phép các node có `console.type in {"vnc", "rdp", "ssh"}` (không mở desktop tunnel cho node `shell` hoặc `none` → `close(4403)`).
- **Handshake với `guacd` (`guacd:4822`)**:
  - `api` mở kết nối TCP tới `guacd:4822`, gửi chuỗi lệnh Guacamole protocol (`select,<protocol>;` → đọc `args,...` → gửi `size`, `audio`, `video`, `image`, `connect,...` với `hostname=<api_compose_ip>`, `port=<ephemeral_port>`, cùng `username`/`password`/`security` từ server).
  - Sau khi nhận `ready,...` từ `guacd`, `api` chấp nhận WebSocket với subprotocol `"guacamole"` và bơm song song hai chiều:
    - Client WS text frame (lệnh Guacamole như `mouse`, `key`, `size`, `nop`) ↔ TCP socket `guacd:4822`.
    - Nginx (`deploy/nginx/nginx.conf`): đường dẫn `/ws/` đã có `proxy_http_version 1.1`, `Upgrade`, `Connection`, `proxy_buffering off`, `tcp_nodelay on`, `proxy_read_timeout 1h` — đủ cho luồng frame Guacamole mà không cần mở endpoint phụ.
- **Audit & bảo vệ thông tin nhạy cảm**:
  - Ghi `AuditLog` hành động `desktop.open` (`user_id`, `sandbox_id`, `node`, `detail={"sandbox_id": ..., "node": ..., "protocol": ...}`).
  - **Tuyệt đối không log** mật khẩu VNC/RDP/SSH, private key, query `ticket`, hay nội dung lệnh `connect` gửi sang `guacd`.
- **Thư viện client `guacd` ở backend**:
  - Giao thức văn bản của `guacd` (định dạng `<len>.<value>,...;`) đơn giản (~100–150 dòng parser/encoder Python thuần trên `asyncio.StreamReader`/`StreamWriter`) hoặc dùng thư viện Python tương thích giao thức Guacamole 1.5.5 nếu nhẹ và được kiểm duyệt dependency. Khuyến nghị tự viết module `guac_client.py` gọn, kiểm soát chặt timeout, hủy task và không phụ thuộc package ít bảo trì; kiểm thử bằng unit test mock TCP + tích hợp thật với container `guacamole/guacd:1.5.5`.

### 2. Quản lý credential VNC/RDP/SSH phía server

- Trên `main`, `Console` trong `orchestrator/orchestrator/topology/schema.py` mới chỉ có `type`, `shell`, `user`.
- Khi mở rộng cho C13:
  - Phía server cần biết giao thức (`vnc` / `rdp` / `ssh`), `port` (mặc định `5900` / `3389` / `22`), và thông tin xác thực (`password` hoặc `username`/`password` cho RDP/SSH).
  - Mật khẩu VNC/RDP nên được **sinh ngẫu nhiên per-sandbox** lúc provision (hoặc dẫn xuất bằng HMAC tương tự [ADR-0005](0005-hmac-flags.md) từ secret của nền tảng + `sandbox_id` + `node_name`, hoặc lưu trong trường nhạy cảm không serialize ra API REST) và inject vào container lúc khởi tạo (biến môi trường / file trong container).
  - **Ràng buộc cứng**: Mọi API trả về cho browser (`/api/v1/sandboxes/{id}`, `/topology`, WS events) **tuyệt đối không chứa** password/secret VNC/RDP/SSH.

### 3. Frontend (`guacamole-common-js` trong `LabPage`)

- Cài `guacamole-common-js` (và types tương ứng nếu có) vào `frontend/package.json`.
- Tạo component `RemoteDesktop` (`frontend/src/components/desktop/RemoteDesktop.tsx`) dùng `Guacamole.WebSocketTunnel` + `Guacamole.Client`:
  - Lấy URL WS có vé dùng 1 lần qua helper `wsUrl('/ws/sandboxes/${sandboxId}/nodes/${node}/desktop')` đã dùng cho `WebTerminal`.
  - Gắn `client.getDisplay().getElement()` vào container DOM; nối `Guacamole.Mouse` và `Guacamole.Keyboard` (chỉ bắt phím khi tab desktop đang active để không cướp phím của `WebTerminal` hoặc ô nhập liệu khác!).
  - Theo dõi kích thước panel qua `ResizeObserver` và gọi `client.sendSize(width, height)` (có debounce nhẹ) để màn hình desktop tự co giãn.
- Tích hợp trong `LabPage.tsx`:
  - **Giữ mounted theo tab** (cùng pattern với `WebTerminal`: dùng class `hidden` cho tab không active) để đổi qua lại giữa Topology / WebTerminal / RemoteDesktop mà không rớt phiên VNC/RDP.
  - Mở đúng loại console theo thuộc tính node từ topology/node info (`shell` → `WebTerminal`, `vnc`/`rdp` → `RemoteDesktop`; cân nhắc cho phép mở cả terminal hoặc desktop nếu node hỗ trợ cả hai).
  - **Cleanup triệt để**: khi đóng tab, đổi `sandboxId`, hoặc component unmount (kể cả trường hợp unmount lúc `wsUrl()` đang chờ cấp ticket như pattern `disposed` của `WebTerminal.tsx`): gọi `client.disconnect()`, gỡ toàn bộ handler `onkeydown`/`onkeyup`/mouse và xóa phần tử display DOM.

## Ngân sách tài nguyên & phối hợp A/B

### 1. Ngân sách RAM và `--profile gui`
- Kết quả đo thực tế trong `docs/09-testing-benchmarks.md` cho thấy khi **không bật GUI**, 6 service nền tảng + 1 sandbox 5 node idle tiêu thụ ~`491 MB` RAM (dưới xa ngưỡng `< 2.5 GB`).
- Giữ `guacd` trong `profiles: ["gui"]` của `docker-compose.yml` với `mem_limit: 128m` đảm bảo:
  - Chế độ mặc định (`docker compose up -d`) **không tốn thêm 1 byte RAM** cho GUI.
  - Khi bật `--profile gui`, `guacd` chỉ cộng tối đa `128 MB`.
- Image `cyberrange/desktop` (XFCE + VNC nhẹ như TigerVNC/x11vnc + `socat`) cần được thêm vào `images/desktop/` và danh sách `ALL` (hoặc tùy chọn build) trong `images/build-all.sh`, kèm `Resources` phù hợp (dự kiến `256m`–`384m` cho mỗi node `desktop`, vẫn giữ tổng hệ thống với 1 sandbox trong ngưỡng `< 2.5 GB` và kiểm soát đồng thời qua `CR_MAX_ACTIVE_SANDBOXES_TOTAL=4`).

### 2. Phối hợp A18 (`images/vm`) và A13 (isolation)
- **A18 (`kind: vm`)**: hiện tại `images/vm/Dockerfile` (CirrOS 0.6.3, `-display none`, đã cài sẵn `socat`) chỉ phục vụ bài lab VM console text (`vm-console` qua `serial.sock`). Khi thử nghiệm C13 với `kind: vm` (VNC ở tầng QEMU hoặc RDP/SSH trong guest có GUI), cần phối hợp A18 chuẩn bị scenario/image thử nghiệm RDP hoặc QEMU `-vnc` để kiểm chứng đủ 3 giao thức VNC/RDP/SSH theo issue #70.
- **A13 (isolation)**: trước khi đóng C13, chạy kiểm thử hai sandbox cùng topology (trùng IP) có node `desktop`/`vm`, mở đồng thời hai tab desktop của hai sinh viên khác nhau (hoặc staff kiểm tra từng sandbox) để chứng minh không mở nhầm phiên và không có rò rỉ mạng qua bridge/socket.

## Câu hỏi cần A và B chốt trước khi implement

### Cần chốt với Role A (A6, A13, A18)
1. **Lệnh chuyển tiếp trong container (`socat` vs helper chuyên biệt)**: A có đồng ý cài `socat` trong `images/desktop/` (giống `images/vm/Dockerfile` đã có sẵn) để `api` chạy `docker exec` không qua shell, hay muốn đóng gói một binary/script wrapper cố định (chỉ cho phép nối `127.0.0.1:<port>`)?
2. **Dọn tiến trình `exec` khi ngắt đột ngột**: Trong trường hợp trình duyệt đóng tab hoặc mạng rớt, đóng hijack socket có làm `socat` trong container thoát ngay lập tức không, hay cần mở rộng `docker-proxy` ACL / dùng cơ chế wrapper tự thoát theo idle/EOF?
3. **Cấu hình VNC cho `images/desktop` & RDP/VNC cho `kind: vm` (A18)**:
   - `images/desktop`: dùng `tigervnc` hay `x11vnc + xvfb` + XFCE, lắng nghe trên `127.0.0.1:5900` (cấm bind `0.0.0.0` hay không)?
   - `kind: vm` (A18): khi kiểm thử RDP (`3389`) trên VM có GUI, guest nhận kết nối qua `tap0` với IP động theo YAML hay qua forward nội bộ trong netns container `vm` (ví dụ `127.0.0.1:3389` → IP guest)?
4. **Hồ sơ Seccomp / AppArmor (A12)**: Chạy `Xvfb`/XFCE/VNC server trong container `desktop` (`CAPS_BY_KIND[NodeKind.DESKTOP]` hiện có `NET_RAW`, `SETUID`, `SETGID`, `CHOWN`) có bị chặn syscall nào bởi `deploy/security/seccomp/node.json` hoặc AppArmor `cyberrange-node` không?

### Cần chốt với Role B (B2, B7, B8, B12)
1. **Mở rộng Topology DSL `Console` (`schema.py`) và `ConsoleType`**:
   - Bổ sung `ConsoleType.RDP = "rdp"` (và `SSH = "ssh"` nếu dùng Guacamole cho SSH, hoặc giữ `Console` có `port: int | None` và `protocol` rõ ràng). Cách đặt tên field cụ thể để không vỡ validator B2 và các topology YAML cũ là gì?
   - `Console` có cho phép node vừa hỗ trợ `shell` (WebTerminal) vừa mở `vnc`/`rdp` không, hay mỗi node chỉ gắn 1 `console.type`?
2. **Nơi lưu cấu hình console & credential runtime (`SandboxNode` / `runtime_state`)**:
   - Giống câu hỏi của C6: `SandboxNode` hiện chưa lưu `console`. B8 sẽ lưu `console` (type, port) vào `SandboxNode` hay `api` đọc từ `scenario.topology_json` đã lưu lúc tạo sandbox?
   - Credential VNC/RDP per-sandbox do orchestrator/worker sinh lúc provision (lưu vào `Sandbox.runtime_state` hoặc dẫn xuất bằng HMAC từ `sandbox_id` + `node`) hay khai báo trong scenario? Đảm bảo endpoint `/topology` và `/sandboxes/{id}` của B **lọc bỏ hoàn toàn** field credential trước khi trả cho frontend.
3. **Mã đóng WebSocket khi sandbox chưa ở trạng thái `running`**:
   - Thống nhất với B7/C6 mã đóng chuẩn (ví dụ `4409` khi sandbox đang `provisioning`/`stopped`/`destroying`) để UI `RemoteDesktop` và `WebTerminal` xử lý đồng bộ (chờ/thông báo thay vì nhầm là lỗi vé `4401` hoặc thiếu quyền `4403`).
4. **Teardown / Reset lifecycle**:
   - Khi B gọi teardown hoặc reset sandbox (`stopping`/`resetting`/`destroying`), có phát event Redis `sandbox.destroyed` / `node.status` ngay trước khi kill container không để `api` chủ động đóng mọi WS desktop/terminal đang mở thay vì đợi TCP timeout?

## Hệ quả (tốt / xấu)

- **Tốt**:
  - Giữ nguyên mô hình cô lập cốt lõi (`network_mode="none"`, không mở mạng quản lý, không phá T1/T2) ngay cả khi nhiều sandbox dùng trùng IP.
  - Tái sử dụng hoàn toàn hạ tầng xác thực/phân quyền (`ws_ticket`, `get_sandbox_for_user`, `student_access`, `audit_logs`) và `docker-proxy` ACL của C3/C5/C6/C7.
  - Không làm tăng RAM baseline `< 2.5 GB` khi không bật `--profile gui`.
  - Giao diện thống nhất trong `LabPage`: giữ phiên khi chuyển tab, mật khẩu VNC/RDP không bao giờ đi xuống trình duyệt.
- **Xấu**:
  - Tăng tải I/O qua process `api` vì dữ liệu hình ảnh từ `guacd` đi qua `api` tới client WS và stream raw VNC/RDP đi qua cầu nối `api` ↔ `docker-proxy` ↔ `docker exec`; cần đo tài nguyên CPU/RAM khi có nhiều tab GUI mở đồng thời (4 sandbox active).
  - Container mục tiêu (`desktop`, `vm`) cần cài sẵn công cụ chuyển tiếp stdio tối giản (`socat` hoặc wrapper tương đương) và lắng nghe đúng loopback/nội bộ theo hợp đồng với A.
  - Phụ thuộc vào bước chốt schema `Console`/credential với B và image `desktop`/VM RDP với A trước khi viết code tích hợp.
