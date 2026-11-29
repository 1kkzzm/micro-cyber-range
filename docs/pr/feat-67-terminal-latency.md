# PR: feat/67-terminal-latency

Refs #67 (C10 — đo latency terminal & capture WebSocket Upgrade)

Base review là C8 `67862d3`, gồm gateway, C6 và hợp đồng C12. Diff giữ riêng
benchmark C10. Kế thừa script `16df458` và nhật ký thử `7f15d52`.

## Thay đổi

| File | Nội dung |
|---|---|
| `tests/e2e/test_latency.py` | Login và lấy WS ticket, mở một TTY thử, chờ chương trình echo sẵn sàng. Bỏ 10 lượt warm-up mặc định, đo 200 byte theo cấu hình và ghi CSV. Gate yêu cầu đủ mẫu đúng và p95 dưới 100 ms. |

Chạy trên node shell thử có `stty` và `cat`. Đặt `CR_BASE`, `CR_USER`,
`CR_PASS`, `CR_SANDBOX`, `CR_NODE` và `CR_CSV_OUT` trong môi trường thử,
sau đó chạy `uv run pytest -q -s tests/e2e/test_latency.py`. Đặt đường dẫn CSV
khác nhau cho từng lượt. Mặc định `CR_SAMPLES=200` và `CR_WARMUP=10`.

## Kiểm chứng trên bản ghép C8 (29/11/2026)

Ubuntu 24.04.5 LTS, kernel 6.8.0-149-generic, 4 vCPU. Benchmark blob `78113ed`
dùng Nginx, PostgreSQL, Redis và C7 Docker proxy thật. Một node Alpine mạng
`none` được gắn vào `SandboxNode` fixture. Client đo từ loopback cùng VM.

| Lượt | Mẫu đúng | Timeout | p50 (ms) | p95 (ms) | p99 (ms) |
|---|---:|---:|---:|---:|---:|
| 1 | 200 | 0 | 0,89 | 2,78 | 4,65 |
| 2 | 200 | 0 | 0,89 | 2,25 | 8,11 |
| 3 | 200 | 0 | 0,87 | 2,91 | 6,18 |

Mỗi lượt bỏ 10 warm-up trước khi ghi 200 mẫu. `cat` trả lại chính xác byte
trong TTY raw sau marker báo sẵn sàng. Timeout, mất kết nối và echo sai đánh
dấu lần lỗi rồi dừng, để echo đến muộn không bị tính cho mẫu sau. Các mẫu còn
lại ghi `not_run`. Percentile dùng nội suy inclusive. Điều kiện nghiệm thu
#67 còn cần đo từ LAN tới sandbox do B8 provision và capture trên bản đó.

Fixture socket kiểm echo sai, timeout và lỗi warm-up. Layout CSV vẫn giữ 200
dòng mẫu và phần sau lượt lỗi mang trạng thái `not_run`. Preflight Ubuntu
đạt 159 backend (90,41%), 71 orchestrator và 30 frontend. Lint, typecheck,
build, OpenAPI và types đều qua.

## Phép đo cũ với shell tương tác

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

Kết quả prototype với echo của shell cũ. Mẫu này dùng loopback và chưa phải
lượt nghiệm thu LAN cho #67.

### 3. Bổ sung đo 3 lượt WS event latency (C4 — `tests/e2e/test_ws_event_latency.py`, `n=200`/lượt)

| Lượt | n | p50 (ms) | p95 (ms) | p99 (ms) | max (ms) |
|---|---|---|---|---|---|
| Lượt 1 | 200 | 2.78 | 4.70 | 5.62 | 7.01 |
| Lượt 2 | 200 | 1.73 | 3.34 | 5.87 | 14.18 |
| Lượt 3 | 200 | 1.80 | 5.24 | 6.83 | 8.43 |
| **TB ± ĐLC** | — | **2.10 ± 0.59** | **4.43 ± 0.98** | **6.11 ± 0.64** | — |

Kết quả prototype với publisher thử của C4.

### 4. Capture `tcpdump` HTTP Upgrade `101`, cờ `MASK` và kích thước frame (đã lọc vé/token)

Bắt trên `lo` cổng `8080` (`~/c-tools/data/ws_upgrade_capture.txt`):
- Request: `GET /ws/sandboxes/<id>/nodes/h1/terminal?ticket=[REDACTED] HTTP/1.1` (`Upgrade: websocket`, `Connection: Upgrade`, `Sec-WebSocket-Version: 13`)
- Response: `HTTP/1.1 101 Switching Protocols` (`Server: nginx/1.27.5`, giữ đủ header bảo mật `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: same-origin`)
- Client → Nginx: frame text resize (`opcode=1`, `MASK=1`, `payload_len=39`, `wire_len=45`), frame binary input (`opcode=2`, `MASK=1`, `payload_len=14`/`7`, `wire_len=20`/`13`), frame close (`opcode=8`, `MASK=1`).
- Nginx → Client: các frame binary output TTY (`opcode=2`, `MASK=0`, `payload_len=3..14`, `wire_len=5..16`), frame close (`opcode=8`, `MASK=0`).

## Giải thích

C5 chở input và output TTY qua frame binary, còn resize dùng frame text.
Benchmark mới đo từ lúc gửi một byte đến lúc nhận đúng byte đó qua Nginx,
FastAPI, Docker proxy và TTY. Chuẩn hóa echo bằng `cat` để chỉ một mẫu đang
chờ và tách phần khởi tạo shell khỏi cửa sổ đo. Lần đo này mô tả độ trễ
console trên tải echo byte, còn tương tác với ứng dụng như vtysh cần ca riêng.
