# PR: feat/63-terminal-console

Closes #63 (C6: route terminal đọc `console` từ topology YAML và kiểm tra trạng thái node).

**Chồng lên `feat/64-docker-proxy-acl`** (chuỗi `feat/60` → `feat/59` → `feat/61` → `feat/62` → `feat/64` → nhánh này). Hoàn thiện phần còn lại sau `feat/62-terminal-proxy`.

## Thay đổi

| File | Nội dung |
|---|---|
| `backend/app/services/terminal_proxy.py` | Thêm `resolve_console(topology_yaml, node_name)` với `POSIX_USER_RE`, `MAX_SHELL_LEN = 256`, `MAX_USER_LEN = 64`: đọc `console.shell` / `console.user` từ topology YAML, từ chối node không có terminal (`console.type != shell`), kiểm tra hợp lệ `shell` và `user` |
| `backend/app/api/ws/routes.py` | Thêm mã đóng `WS_NOT_RUNNING = 4409`; join `SandboxNode` → `Sandbox` → `Scenario.topology_yaml` trong 1 short DB session; kiểm tra chặt theo thứ tự (tồn tại target → `student_access` → `resolve_console` → `status == "running"` → `container_name`) trước khi ghi audit `terminal.open` và gọi `docker_api()` / `bridge_terminal()`; xóa `# TODO(ACCESS) [Step 6]` |
| `docs/07-api.md` | §4.2: cập nhật mã đóng `1011` (exec/cấu hình console lỗi), `4404` (bổ sung `console.type` khác `shell`: `none`/`vnc` hoặc node đang `running` nhưng thiếu `container_name`), `4409` (node chưa chạy, `status != running`, kể cả `pending` chưa gán `container_name`) |
| `backend/tests/test_terminal_proxy.py` | Đặt `status="running"` cho `h1`/`ids` trong fixture `lab`; thêm unit test `resolve_console` và test route C6 (shell/user từ YAML gồm `/usr/bin/vtysh`, `/bin/bash`, `vm-console`, `student`, `1000:1000` truyền tới cả `exec_create` lẫn `_hangup`; `none`/`vnc` → `4404`; `stopped`/`pending`/`error` kể cả node `pending` chưa có `container_name` → `4409`; node `running` thiếu `container_name` → `4404`; `console.user`/`shell`/YAML lỗi → `1011`; ma trận quyền UAT-10; mọi ca từ chối đều `fake_docker.calls == []` và không ghi audit `terminal.open`) |

## Kiểm chứng

- **Lint & format:** `ruff check` và `ruff format --check` trên `backend/app/services/terminal_proxy.py`, `backend/app/api/ws/routes.py`, `backend/tests/test_terminal_proxy.py` đều PASS (`All checks passed!`, `3 files already formatted`).
- **Test:** `pytest tests/test_terminal_proxy.py tests/test_ws_auth.py tests/test_ws_events.py -q --no-cov` → **81 passed** (dùng `FakeDocker` qua `socketpair` và SQLite in-memory; chưa test end-to-end với sandbox thật do orchestrator B8 provision).

## Giải thích

**Thứ tự kiểm tra và nguyên tắc fail-closed.**
Route `node_terminal` thực hiện toàn bộ kiểm tra trong một short DB session (join `SandboxNode` với `Sandbox` và `Scenario.topology_yaml`) trước khi mở kết nối tới `docker-socket-proxy`:
1. `target is None` (node không tồn tại) → đóng `4404`.
2. Sinh viên mở node có `student_access=false` → đóng `4403`.
3. `resolve_console(topology_yaml, node)`:
   - Nếu `topology_yaml` rỗng (ví dụ scenario tối giản trong test fixture) → mặc định `("/bin/sh", None)`.
   - Nếu YAML lỗi hoặc `console.shell` / `console.user` không hợp lệ → log warning và đóng `1011` (lỗi cấu hình phía server).
   - Nếu node thiếu trong YAML hoặc `console.type != shell` (`none` hoặc `vnc`) → đóng `4404` (node không có terminal, phân biệt với thiếu quyền `4403`).
4. `target.status != "running"` (`pending` kể cả khi `container_name=None`, `stopped`, `error`) → đóng `4409` để C8 tiếp tục chờ tới khi `node.status="running"`.
5. `not target.container_name` (node đã `running` nhưng thiếu `container_name`) → đóng `4404`.
6. Chỉ sau khi qua cả 5 bước mới ghi bản ghi `AuditLog` (`terminal.open`), commit, rồi mới gọi `docker_api()` và `bridge_terminal(shell=shell, user=console_user)`.

Mọi ca bị từ chối đều không ghi `terminal.open` giả và không chạm tới Docker.

**Validate `console.shell` và `console.user`.**
- `console.shell`: cho phép cả đường dẫn tuyệt đối (`/bin/sh`, `/usr/bin/vtysh`) lẫn tên lệnh trong `PATH` (như `vm-console` ở `topologies/examples/vm-node.yaml`), nhưng chặn chuỗi rỗng/toàn khoảng trắng, vượt quá 256 ký tự, chứa `\x00`/`\n`/`\r`, hoặc `shlex.split` lỗi quote.
- `console.user`: nếu khác `None`, giới hạn 64 ký tự và phải khớp `^[a-zA-Z0-9_.-]+(:[a-zA-Z0-9_.-]+)?$` (hỗ trợ `student` lẫn `1000:1000`), chặn các giá trị có dấu `;`, khoảng trắng hoặc ký tự điều khiển. Cả `exec_create` của shell và `_hangup` (`kill -HUP`) đều dùng cùng `console_user`.

**Hạn chế hiện tại & đề xuất cho B.**
- Route hiện đọc trực tiếp `Scenario.topology_yaml` tại thời điểm mở terminal. Nếu instructor sửa `Scenario.topology_yaml` (thay đổi hoặc xóa node, đổi `console.shell`/`console.user`) trong lúc sandbox đang chạy, phiên terminal mở sau đó sẽ thấy bản YAML mới chứ không phải cấu hình lúc provision.
- **Đề xuất cho B (B7/B8):** lưu snapshot `topology_yaml` (hoặc cấu hình `console` đã phân giải của từng node) vào `Sandbox` / `SandboxNode` tại thời điểm provision để sandbox chạy độc lập với các chỉnh sửa sau đó trên `Scenario`.

## Kiểm chứng stack thật (VM Ubuntu 24.04, sau rebase lên `main` `fe551e6`)

Build và chạy stack Docker Compose (`docker compose build api web && docker compose up -d api web docker-proxy redis postgres`), `/api/v1/health/ready` trả `200`: `{"status":"ready","db":"ok","redis":"ok","docker":"ok"}`.

- **ACL `docker-proxy` (`scripts/probe_docker_proxy.py` với `cr-abc123-h1` `--init`)**: 22/22 dòng **OK**, `SỐ DÒNG SAI: 0`, `CREATED_ID: -` (cả `HEAD /containers/json`, `POST /v1.45/containers/.../../../containers/json`, `POST /v../containers/.../exec` đều bị chặn 403).
- **Terminal thật qua Nginx (`~/c-tools/verify_c5.py`)**: echo/unicode, `TERM=xterm-256color`, resize `100x30`, dán JSON dạng binary, `exit` đóng `1000`, `vim` ghi file đều pass; `round-trip 1 phím (100 mẫu): p50=1.88ms p95=4.05ms`; sau khi đóng tab `top` được thu dọn sạch không còn zombie (`0` process `Z`) nhờ `--init` (tini).
- **Kiểm tra live các ca C6 qua Nginx (`ws://localhost:8080`)**:
  - Node `status="stopped"` → server đóng với mã `4409`.
  - Node có `console: { type: none }` → server đóng với mã `4404`.
  - Node không tồn tại → server đóng với mã `4404`.
