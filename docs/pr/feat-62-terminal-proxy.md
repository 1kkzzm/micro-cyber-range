# PR: feat/62-terminal-proxy

> **Rà trước PR ngày 28/11/2026.** Đã ghép base C4 tại `937d9f5`. Test hồi quy
> tái hiện handler bị hủy đúng lúc Docker mở TTY. Bản sửa chờ nhận socket từ
> thread, dọn shell/đóng kết nối rồi truyền tiếp trạng thái hủy. Preflight Ubuntu
> đạt 118 backend (89,70% coverage), 71 orchestrator và 7 frontend. Ruff, schema,
> lint và build qua. Trên stack Compose riêng, TTY Docker qua Nginx nhận byte và
> resize đúng 30 × 100. Nghiệm thu browser với node do B8 provision còn mở.

Refs #62 (C5: terminal proxy `docker exec` TTY <-> WebSocket). Refs #63 (C6: làm trước phần tra node và quyền).

**Chồng lên `feat/61-ws-events`** (chuỗi `feat/60` → `feat/59` → `feat/61` → nhánh này). Dùng `pump` của C4 và `audit` của C2. Kết quả spike: `docs/pr/spike-c5.md` (nhánh `spike/c5-exec-proxy`).

## Thay đổi

| File | Nội dung |
|---|---|
| `backend/app/services/terminal_proxy.py` | `bridge_terminal(ws, docker_api=..., container_name, shell, user)`: bọc shell để biết PID, chuyển byte hai chiều bằng `pump`, frame text là resize, đóng thì `SIGHUP` shell; `parse_resize`; đặt `TERM=xterm-256color` |
| `backend/app/api/ws/routes.py` | Route terminal: tra `SandboxNode` theo `(sandbox_id, name)`; không có node hoặc chưa có container thì 4404; node `student_access=false` với student thì 4403; ghi audit `terminal.open`; mỗi phiên một Docker client |
| `frontend/src/components/terminal/WebTerminal.tsx` | Gửi phím bằng frame binary (`TextEncoder`), thêm `onBinary`; resize vẫn là JSON text |
| `docs/07-api.md` | §4.2: giao thức frame, mã đóng 1000/1011/4403/4404, hành vi SIGHUP |
| `backend/tests/test_terminal_proxy.py` (mới) | 20 test, dùng `socketpair` làm Docker giả |
| `backend/tests/test_ws_auth.py` | Owner mở node không tồn tại giờ nhận 4404 (trước đây terminal là stub đóng 1011) |

**Phần C6 còn lại:** đọc `console.shell/user` từ topology YAML của scenario (hiện mặc định `/bin/sh`, user mặc định của image), và kiểm tra trên sandbox do B8 provision thật.

## Kiểm chứng

**Test:** `test_terminal_proxy.py` 20 passed, chạy 5 lần liên tiếp đều pass. CI cục bộ: lint, test (79 backend, coverage 89%; 13 orchestrator; 4 frontend), build (có `tsc`), openapi, gen:api đều PASS.

**Stack thật qua Nginx** (VM Ubuntu 24.04). Container thử `term-test` (alpine 3.20 có vim, đã ngắt mạng). Script `seed_term.py` ghi Scenario/Sandbox/SandboxNode trỏ tới `term-test`, vì tạo sandbox (B7/B8) chưa có. Script `verify_c5.py` (thư viện `websockets`) gửi frame như xterm.js tới `ws://localhost:8080/ws/sandboxes/<id>/nodes/h1/terminal`:

```
tiến trình trước khi mở: 1 S    sleep infinity
output đầu có dòng __CRPID: False | prompt: b'/ # \x1b[6n'
echo + unicode: True | TERM: b'TERM=xterm-256color\r\n/ # \x1b[6n'
resize (frame text) 100x30 -> stty size: True
dán JSON (frame binary) tới shell nguyên vẹn: True | kích thước vẫn 100x30: True
round-trip 1 phím qua Nginx (100 mẫu): p50=1.01ms p95=1.85ms
đang chạy top    : 1 S    sleep infinity | 21 S    /bin/sh | 29 S    sleep 300 | 30 S    top -d 1
sau khi đóng tab : 1 S    sleep infinity | 29 S    sleep 300 | 30 Z    [top]
gõ exit -> close code 1000 shell đã đóng
vim ghi file /tmp/c5.txt: 'xin chao tu vim\n'
```

Bản ghi audit trong Postgres: `terminal.open | {"sandbox_id": "...", "node": "h1"}`.

**Phát hiện trong lúc kiểm chứng thật:**
1. Lúc đầu exec không có `TERM`, nên vim không vẽ được màn hình. Đã thêm `environment={"TERM": "xterm-256color"}` kèm test.
2. `ash` và `vim` gửi câu hỏi vị trí con trỏ (`ESC[6n`). xterm.js tự trả lời; script kiểm chứng phải tự trả lời thay.
3. `top` sau khi bị hangup thành zombie (`Z`), vì PID 1 của container không thu dọn process con. Đã ghi đề xuất `init=True` cho A trong spike.

**Chưa kiểm chứng:**
- Trong browser thật với xterm.js: LabPage cần graph từ `/sandboxes/{id}/topology` (B10), hiện vẫn 501. Script trên gửi đúng các loại frame mà `WebTerminal.tsx` gửi.
- Router FRR (`vtysh`): chưa build image router.
- Đo latency đầy đủ theo C10 (200 mẫu × 3 lượt, capture Wireshark). Con số trên chỉ là phép đo sơ bộ.

## Giải thích

**Vì sao tách phím và resize theo loại frame.** Bản cũ gửi cả hai bằng text và server đoán: chuỗi parse được JSON resize thì coi là resize. Khi đó sinh viên dán `{"type":"resize",...}` (ví dụ trong một bài tập JSON) sẽ không tới được shell mà còn làm terminal đổi kích thước. Giờ frame binary luôn là dữ liệu và đi nguyên vào stdin; frame text luôn là lệnh điều khiển. Test `test_bytes_pass_through_unchanged` gửi chuỗi JSON đó dạng binary và kiểm tra shell nhận đúng từng byte, `exec_resize` không bị gọi.

**Vì sao `onBinary` ở frontend.** `onData` của xterm.js trả chuỗi Unicode, mã hóa UTF-8 là đúng. `onBinary` dùng cho dữ liệu không phải UTF-8 (ví dụ báo cáo chuột kiểu X10), trong đó mỗi ký tự là một byte 0–255, nên phải chuyển từng ký tự thành byte thay vì `TextEncoder`.

**Vì sao giới hạn resize 1–500 và loại `bool`.** Giá trị lạ (0, số âm, số rất lớn) không có nghĩa cho TTY. Trong Python, `True` là `int`, nên phải kiểm tra `type(v) is int`. Frame text không hợp lệ bị bỏ qua chứ không cắt phiên.

**Vì sao phải bọc shell để lấy PID.** Spike cho thấy đóng socket thì shell vẫn chạy mồ côi, vì Docker giữ đầu master của PTY. Docker Exec API không có lệnh kill. `exec_inspect` trả `Pid` phía host, mà container api (không có quyền, không ở PID namespace của host) không gửi tín hiệu tới được. Lệnh `sh -c 'echo "__CRPID=$$"; exec "$0" "$@"' /bin/sh` in PID trong container rồi `exec` thay bằng shell thật, giữ nguyên PID. Proxy đọc dòng đầu tiên và bỏ đi: kiểm chứng cho thấy browser không thấy `__CRPID`.

**Vì sao gửi SIGHUP mà không phải SIGKILL cả nhóm tiến trình.** SIGHUP là điều kernel làm khi một terminal thật bị ngắt (như đóng SSH): shell thoát, chương trình foreground nhận hangup. Job sinh viên cố ý chạy nền (`sleep 300 &`, hay một server trong bài lab) vẫn sống, đúng như SSH. Kill hết sẽ phá lab của sinh viên mỗi khi họ lỡ đóng tab.

**Vì sao kiểm tra `exec_inspect().Running` trước khi kill.** Nếu shell đã tự thoát (gõ `exit`), PID đó có thể đã được tái sử dụng cho tiến trình khác. Chỉ gửi tín hiệu khi exec còn chạy. Test `test_shell_exit_closes_websocket_normally` kiểm tra không có lệnh kill nào.

**Vì sao `asyncio.shield` quanh hangup và `api.close()` không await.** Khi server tắt (hoặc khi TestClient dọn dẹp), handler bị hủy giữa chừng, và mọi `await` trong `finally` cũng bị hủy luôn. `shield` để lệnh hangup chạy xong trong thread dù handler bị hủy; `_hangup` tự bắt lỗi vì lúc đó không còn ai nhận exception. `api.close()` chỉ đóng session HTTP cục bộ, không gọi mạng, nên gọi đồng bộ là đủ. Hai lỗi này được phát hiện nhờ test chạy cả file bị fail ngẫu nhiên.

**Vì sao Docker SDK chạy trong `asyncio.to_thread`.** Docker SDK là thư viện đồng bộ (dùng `requests`). Gọi thẳng trong event loop thì mỗi lần `exec_create` sẽ treo mọi WebSocket khác, kể cả event realtime của các sinh viên khác. Phần truyền dữ liệu dùng `loop.sock_recv`/`sock_sendall` trên socket non-blocking, không tốn thread.

**Vì sao mỗi phiên một Docker client.** `exec_start(socket=True)` chiếm luôn kết nối HTTP (hijack) để làm luồng TTY. Dùng client riêng thì các phiên không dùng chung connection pool qua nhiều thread.

**Vì sao `TERM=xterm-256color`.** `docker exec` không kế thừa `TERM` của ai cả. xterm.js giả lập xterm 256 màu, nên đặt đúng giá trị đó để `vim`, `top`, `htop` dùng đúng chuỗi điều khiển.

**Tra node và quyền.** Kiểm tra quyền sandbox ở `_open()` (C3), rồi mới tra node, rồi mới gọi Docker. Node ẩn với sinh viên (`student_access=false`, ví dụ IDS) thì đóng 4403; staff vẫn mở được. Các ca bị từ chối không gọi Docker (test kiểm tra `fake_docker.calls == []`).

**Mã đóng.** 1000 khi shell thoát bình thường. 1011 khi lỗi phía server (exec không tạo được, shell không in PID trong 5 s, lỗi socket). 4403/4404 theo docs/07.

## Cập nhật sau review

Xử lý các điểm B5 phát hiện khi review:

- **Trì hoãn đóng `docker_api` khi handler bị hủy giữa lúc `_hangup` đang chạy:** `bridge_terminal` nhận thêm `close_api: bool = False` (và `DockerExecAPI` khai báo `close(self) -> None`), bỏ `try ... finally: api.close()` ở `routes.py::node_terminal`. Nếu `_start_exec` lỗi thì đóng `docker_api` ngay; nếu bị `CancelledError` trong lúc chờ `asyncio.shield(hangup)`, gắn `hangup.add_done_callback(lambda _: docker_api.close())` để không đóng `requests.Session` khi thread `_hangup` còn đang gọi `exec_inspect`/`kill -HUP`.
- **Đóng tường minh wrapper `stream`:** `_start_exec` trả về `(exec_id, stream, raw)` và khối `finally` gọi `raw.close()` kèm `stream.close()` (nếu `stream is not raw` và có `close`) thay vì phụ thuộc GC của `SocketIO`.
- **Bảo vệ phân tích PID lúc khởi tạo (`_read_pid`):** thêm giới hạn `MAX_PID_BUF = 16384` để tránh đọc không giới hạn trước khi thấy `__CRPID=`, đồng thời chặn `int(pid) <= 1` để không bao giờ gửi `kill -HUP` tới PID `0` hoặc `1`.
- **Xử lý ngắt kết nối và quyền user khi hangup:** `_docker_to_ws` bắt `WebSocketDisconnect` quanh `ws.send_bytes(data)` và trả về êm; `_hangup` nhận `user: str | None = None` và truyền `user=user or ""` vào `exec_create` cho lệnh `kill -HUP` để tương thích khi phiên C6 chạy bằng user thường.
- **Test bổ sung (`backend/tests/test_terminal_proxy.py`):** thêm `test_rejects_pid_1_and_oversized_boot_output`, `test_hangup_uses_shell_user`, và `test_cancel_during_hangup_defers_api_close`; cập nhật `FakeDocker.exec_start` có `close`.

**Kiểm chứng sau cập nhật:**
- `ruff check` và `ruff format --check` trên `backend/app/services/terminal_proxy.py`, `backend/app/api/ws/routes.py`, `backend/tests/test_terminal_proxy.py`: All checks passed, 3 files already formatted.
- `pytest tests/test_terminal_proxy.py tests/test_ws_auth.py -q --no-cov`: `43 passed` (21.24s).
