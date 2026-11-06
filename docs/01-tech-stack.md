# 01 — Lựa chọn công nghệ (Tech Stack)

> Mục tiêu: chọn stack **đáp ứng đúng danh sách bắt buộc của spec (mục 3.6)**, chạy được trên
> **laptop 16 GB RAM / 4 nhân**, và **4 sinh viên làm xong trong 8 tuần**. Mỗi lựa chọn có
> lý do + phương án đã cân nhắc. Quyết định quan trọng được ghi thành ADR trong `docs/adr/`.

## 1. Tóm tắt

| Tầng | Chọn | Phiên bản (11/2026) | Spec yêu cầu |
|---|---|---|---|
| Ngôn ngữ backend | **Python** | 3.12 (tối thiểu 3.11) | Python / Go / Node.js |
| REST API | **FastAPI** + Uvicorn | 0.16x | FastAPI / Flask / Express |
| Validate dữ liệu | **Pydantic v2** | 2.x | — |
| ORM + migration | **SQLAlchemy 2.0** (async) + **Alembic** | 2.x / 1.x | — |
| CSDL | **PostgreSQL 17** (prod), SQLite (test) | | PostgreSQL / SQLite |
| Hàng đợi tác vụ | **Celery 5** + **Redis 7** | | Celery + Redis |
| Realtime | Redis Pub/Sub → **WebSocket** (FastAPI) | | WebSocket |
| Auth | **JWT** (PyJWT) + **bcrypt**, RBAC 3 role | | RBAC & JWT |
| Điều khiển container | **Docker SDK for Python** (`docker`) | 7.x | Docker SDK |
| Mạng kernel | **pyroute2** (netlink): Linux bridge, veth, tc | 0.9 | netns, veth, bridge/OVS |
| Firewall host | **iptables** (backend nft) — chain `CR-FORWARD` | | iptables/nftables |
| Router ảo | **FRRouting 10** (OSPF/BGP/RIP) | 10.x | FRR |
| IDS | **Suricata 7** (alpine) + rule tự viết | | Snort / Suricata |
| Công cụ tấn công | nmap, hydra, hping3, sqlmap, curl | | Nmap, Hydra, DoS… |
| Frontend | **React 19 + TypeScript + Vite** | 19 / 5.9 / 8 | React / Vue / Svelte |
| CSS | **TailwindCSS v4** | 4.x | TailwindCSS |
| Graph topology | **Cytoscape.js** | 3.3x | Cytoscape.js / Vis.js |
| Web terminal | **xterm.js** (`@xterm/xterm`) | 6.x | noVNC / ttyd / Guacamole |
| GUI từ xa (tùy chọn) | **guacd** (Apache Guacamole) | 1.5 | Guacamole |
| Data fetching / state | TanStack Query + Zustand | 5 / 5 | — |
| YAML editor | CodeMirror 6 | | — |
| Reverse proxy | **Nginx** | 1.27 | — |
| Triển khai | **Docker Compose** + `setup.sh` | Docker ≥ 24, Compose ≥ 2.20 | Compose / K3s |
| Test | **pytest** + pytest-cov, **Vitest** + Testing Library | | PyTest / Jest |
| Lint/format | Ruff, ESLint, Prettier, ShellCheck, pre-commit | | — |
| Quản lý gói | **uv** (Python workspace), npm | | — |
| CI | GitHub Actions | | GitHub repo |

## 2. Lý do chọn & phương án đã loại

### 2.1 Backend: Python + FastAPI (thay vì Go, Flask, Express)
- **Spec Step 1 & 3.9 đòi OpenAPI spec "clean, documented"** → FastAPI sinh OpenAPI tự động từ
  type hint; Swagger UI có sẵn ở `/docs`. Repo đã có `scripts/export_openapi.py` và CI kiểm tra
  spec luôn khớp code.
- **Cùng ngôn ngữ với orchestrator** (Docker SDK + pyroute2 đều là Python) → Celery worker gọi
  thẳng thư viện, không cần RPC.
- **pytest + coverage** dễ đạt ≥ 70% (đã có sẵn fixture SQLite, 85% ở skeleton).
- Async native → WebSocket terminal & event stream chạy trong cùng process.
- *Loại Go*: nhanh hơn nhưng team phải viết lại client Docker/netlink và OpenAPI thủ công;
  rủi ro với 8 tuần. *Loại Flask*: không có async/WebSocket/OpenAPI built-in.

### 2.2 Kiến trúc: **modular monolith + worker** (thay vì microservices đầy đủ)
Spec cho phép *"Microservices or clean monolithic architecture with loose coupling"*. Ta chọn
**4 khối tách bạch** nhưng chỉ 2 process Python: `api` và `worker`.

| Khối (spec) | Hiện thực | Ranh giới |
|---|---|---|
| Web UI | `frontend/` (SPA) | chỉ nói chuyện qua REST/WS |
| API Orchestrator | `backend/app/api` + `services` | không đụng kernel |
| Virtualization Engine | `orchestrator/` (package riêng, không phụ thuộc backend) | interface `Orchestrator`, `NetworkDriver` |
| Scoring Module | `backend/app/services/scoring_service.py`, `checks.py`, `workers/tasks/scoring.py` | gọi qua Celery |

Lý do: microservices thật (mỗi khối 1 service + message contract) tốn RAM và công tích hợp,
trong khi ngân sách **RAM idle < 2.5 GB** tính cả platform. Xem `adr/0001`.

### 2.3 Mạng: Linux bridge + veth qua pyroute2 (thay vì Docker network / OVS / Containerlab)
- Spec Step 2 chấm điểm việc **"programmatic scripts interfacing with Linux kernel (ip netns,
  veth pairs, Linux Bridge/OVS, Docker SDK)"** → phải tự làm, không giao hết cho Docker.
- Container chạy `network_mode=none` → không có `eth0`, không NAT ra ngoài, không đường tới host.
- Mỗi segment = 1 bridge riêng **không có IP trên host** → cô lập L2/L3 tuyệt đối; 2 sinh viên
  dùng **trùng dải IP** vẫn không xung đột (đúng yêu cầu "prevent IP conflicts").
- **tc mirred** nhân bản traffic sang IDS (Docker network không làm được).
- *Loại OVS*: mạnh (VLAN, mirror native) nhưng thêm daemon + RAM, học thêm `ovs-vsctl`. Interface
  `NetworkDriver` cho phép thêm `OvsDriver` sau nếu muốn điểm cộng.
- *Docker network* được giữ làm **fallback driver** cho thành viên dev trên máy không có netlink.
  Xem `adr/0002`.

### 2.4 Node: container (Docker) thay vì VM (QEMU/KVM)
- Router FRR ~40 MB, host Alpine ~3 MB, Suricata ~120 MB → 5 node << 2.5 GB. Một VM Ubuntu tối
  thiểu đã ~512 MB.
- Khởi động container < 1 s → đạt **< 15 s cho 5 node**.
- QEMU/KVM vẫn nằm trong scope (spec cho phép "light VMs") nhưng để **mở rộng tùy chọn**
  (`kind: desktop` / node VM) nếu còn thời gian.

### 2.5 Remote console: xterm.js + WebSocket ↔ `docker exec` (Guacamole là tùy chọn)
- Không cần mạng quản lý vào sandbox (exec đi qua Docker API) → **không phá isolation**.
- Đường đi ngắn (browser → nginx → FastAPI → Docker socket) → **< 100 ms** dễ đạt.
- Đây chính là mô hình "WebSocket-to-TTY" spec liệt kê (tương đương ttyd, nhưng 1 gateway cho
  mọi node thay vì 1 ttyd/node → tiết kiệm RAM).
- GUI (VNC/RDP) qua **guacd** để ở profile `gui`, chỉ bật khi có node `desktop`. Xem `adr/0003`.

### 2.6 Frontend: React + Vite + Tailwind + Cytoscape.js + xterm.js
- Hệ sinh thái lớn nhất cho đúng 2 thư viện khó: Cytoscape (graph) & xterm (terminal).
- TypeScript **types sinh tự động từ OpenAPI** (`npm run gen:api`) → frontend và backend không lệch hợp đồng.
- Vite dev server proxy `/api`, `/ws` → phần giao diện dev được độc lập.
- *Loại Vis.js*: ít được bảo trì hơn, API kém linh hoạt khi cập nhật style theo trạng thái.

### 2.7 IDS: Suricata thay vì Snort
- Có package Alpine, output **eve.json** (JSON) → parse trực tiếp vào DB; đa luồng; rule
  tương thích Snort. Chỉ nạp `local.rules` tự viết → RAM ~100–150 MB thay vì 400 MB+ với ET Open.

### 2.8 Triển khai: Docker Compose (thay vì K3s)
- Spec chấp nhận cả hai. K3s tốn thêm ~500 MB RAM và phức tạp hóa việc worker cần quyền host
  netns. Compose + `setup.sh` = **1 lệnh** trên Ubuntu sạch (Step 10).

## 3. Phiên bản & yêu cầu môi trường dev

| Công cụ | Phiên bản | Ghi chú |
|---|---|---|
| Ubuntu | 22.04 / 24.04 LTS | **Khuyến nghị VM (VMware/VirtualBox) hoặc cài thật**; WSL2 xem `11-deployment.md` |
| Docker Engine | ≥ 24 (đã test 29) | user thuộc group `docker` |
| Docker Compose | ≥ 2.20 | plugin `docker compose` |
| Python | 3.12 (≥ 3.11) | qua `uv` |
| uv | ≥ 0.5 | `curl -LsSf https://astral.sh/uv/install.sh \| sh` |
| Node.js | 22 LTS (≥ 20.19 do Vite 8) | spec ghi ≥18; Vite 8 cần ≥ 20.19 |
| Git | ≥ 2.40 | |

> Lưu ý Node: spec ghi "Node.js 18+", nhưng Vite 8 yêu cầu Node ≥ 20.19. Image build frontend
> dùng `node:22-alpine`, nên **máy chạy `setup.sh` không cần cài Node**. Máy dev cần Node 22 để chạy frontend.
