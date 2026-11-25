# PR: feat/67-terminal-latency

Refs #67 (C10 — đo latency terminal & capture WebSocket Upgrade)

**Chồng lên `feat/63-terminal-console`** (dùng giao thức frame binary/text của C5 và route C6).

## Thay đổi

| File | Nội dung |
|---|---|
| `tests/e2e/test_latency.py` | Hoàn thiện benchmark latency terminal qua Nginx: login, lấy WS ticket, dọn prompt (tự đáp CPR `\x1b[6n` / DA), gửi tuần tự 200 ký tự bằng frame binary, ghép từng echo, tách đếm timeout (2 s/phím), tính p50/p95/p99/mean/max, xuất CSV (`CR_CSV_OUT`), assert `timeouts == 0` và `p95 < 100 ms` |

> Lưu ý: file CSV kết quả thô thuộc thư mục `docs/report/data/` của Role D nên không commit vào nhánh này; toàn bộ 3 lượt CSV (C10 & C4) và tóm tắt capture được lưu ngoài repo tại `~/c-tools/data/`.

## Kiểm chứng

### 1. Môi trường đo (`docs/09` §3)
- CPU: `12th Gen Intel(R) Core(TM) i5-12450H` (4 vCPU trong VM)
- RAM VM: `7941 MiB`
- OS & kernel: Ubuntu 24.04 (`Linux 6.8.0-149-generic x86_64`)
- Docker: `29.10.0`
- Đối tượng đo: container `cr-abc123-h1` (`alpine:3.20`, `--init`, ngắt mạng `bridge`), đi qua Nginx (`http://localhost:8080`) -> FastAPI -> `docker-socket-proxy` -> `docker exec` TTY. (Chờ sandbox do orchestrator A6/B8 tạo thật để bổ sung lượt đo trên lab đầy đủ.)

### 2. Terminal keystroke latency (`tests/e2e/test_latency.py`, `n=200`/lượt, 3 lượt)

| Lượt | n_ok | Timeouts | p50 (ms) | p95 (ms) | p99 (ms) | max (ms) |
|---|---|---|---|---|---|---|
| Lượt 1 | 200 | 0 | 3.34 | 5.26 | 6.12 | 6.53 |
| Lượt 2 | 200 | 0 | 3.20 | 6.68 | 11.74 | 20.09 |
| Lượt 3 | 200 | 0 | 3.40 | 5.85 | 7.80 | 8.59 |
| **TB ± ĐLC** | — | **0** | **3.31 ± 0.10** | **5.93 ± 0.71** | **8.55 ± 2.88** | — |

Ngưỡng spec: `p95 < 100 ms` → **ĐẠT** (~5.93 ms).

### 3. Bổ sung đo 3 lượt WS event latency (C4 — `tests/e2e/test_ws_event_latency.py`, `n=200`/lượt)

| Lượt | n | p50 (ms) | p95 (ms) | p99 (ms) | max (ms) |
|---|---|---|---|---|---|
| Lượt 1 | 200 | 2.78 | 4.70 | 5.62 | 7.01 |
| Lượt 2 | 200 | 1.73 | 3.34 | 5.87 | 14.18 |
| Lượt 3 | 200 | 1.80 | 5.24 | 6.83 | 8.43 |
| **TB ± ĐLC** | — | **2.10 ± 0.59** | **4.43 ± 0.98** | **6.11 ± 0.64** | — |

Ngưỡng C4: `p95 < 200 ms` → **ĐẠT** (~4.43 ms).

### 4. Capture `tcpdump` HTTP Upgrade `101`, cờ `MASK` và kích thước frame (đã lọc vé/token)

Bắt trên `lo` cổng `8080` (`~/c-tools/data/ws_upgrade_capture.txt`):
- Request: `GET /ws/sandboxes/<id>/nodes/h1/terminal?ticket=[REDACTED] HTTP/1.1` (`Upgrade: websocket`, `Connection: Upgrade`, `Sec-WebSocket-Version: 13`)
- Response: `HTTP/1.1 101 Switching Protocols` (`Server: nginx/1.27.5`, giữ đủ header bảo mật `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: same-origin`)
- Client → Nginx: frame text resize (`opcode=1`, `MASK=1`, `payload_len=39`, `wire_len=45`), frame binary input (`opcode=2`, `MASK=1`, `payload_len=14`/`7`, `wire_len=20`/`13`), frame close (`opcode=8`, `MASK=1`).
- Nginx → Client: các frame binary output TTY (`opcode=2`, `MASK=0`, `payload_len=3..14`, `wire_len=5..16`), frame close (`opcode=8`, `MASK=0`).

## Giải thích

- **Vì sao gửi bằng frame binary và ghép đúng từng echo:** giao thức C5 tách input bằng frame binary và resize bằng frame text; gửi từng ký tự rồi chờ đúng byte echo kèm tự trả lời CPR `\x1b[6n` giúp đo đúng RTT đầu-cuối (browser/client → Nginx → FastAPI → Docker PTY → ngược lại) mà không dính ký tự khởi tạo shell hay nhiễu từ prompt.
- **Vì sao tách riêng `timeouts`:** nếu bỏ qua các mẫu timeout khỏi thống kê thì kết quả p95 sẽ lạc quan giả tạo khi có gián đoạn kết nối.
