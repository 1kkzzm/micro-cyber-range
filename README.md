# Micro Cyber Range

Nền tảng **Cyber Range** chạy trên một máy Ubuntu. Giảng viên dựng mạng ảo cô lập từ YAML hoặc JSON,
giao bài cho sinh viên và theo dõi điểm. Sinh viên dùng terminal hoặc desktop trong trình duyệt
để thực hành định tuyến, kiểm soát truy cập và làm bài CTF.

> Đồ án môn **Computer Networks & Cybersecurity** — "Research and Build a Software Simulation of a
> Virtual Training Ground for Learning and Research on Networking and Cybersecurity".

## Tính năng

| # | Tính năng (spec 3.4) | Công nghệ |
|---|---|---|
| 1 | Topology visualizer, YAML editor và import YAML/JSON/ZIP | React, Cytoscape.js, CodeMirror |
| 2 | IaC sandbox orchestrator | Python, Docker SDK, pyroute2 (netns, veth, Linux bridge), cgroups v2 |
| 3 | Terminal và desktop qua trình duyệt | xterm.js, WebSocket, Guacamole cho VNC/SSH/RDP |
| 4 | Lưu lượng nền trong sandbox | HTTP, DNS và ICMP qua Celery |
| 5 | Chấm điểm và bảng xếp hạng | flag tĩnh, flag HMAC theo sandbox, check tự động, cập nhật qua WebSocket |
| 6 | Quản lý lớp và sandbox | giao bài, tạo/start/stop/reset/destroy sandbox, chấm tay |
| + | Giám sát mạng thụ động | Suricata nhận traffic mirror và gửi alert qua WebSocket |

## Cài bản demo trên Ubuntu 22.04 hoặc 24.04

Chạy trong thư mục mã nguồn trên máy dùng để demo.

```bash
CR_SEED_DEMO=1 ./setup.sh --managed --gui
```

Mở `http://localhost:8080`. Setup in mật khẩu admin ở cuối và in mật khẩu instructor `teacher`
cùng các student `sv01`–`sv04` khi tạo mới. Trên Linux bridge, mỗi student demo thấy chín bài đã giao,
gồm định tuyến, kiểm soát truy cập web, phân tích bằng chứng, CTF, giám sát lưu lượng, Guacamole và
chiến dịch Adversary trên segment có cảm biến.
Bật `CR_VM_ENABLED=1` khi cài để giao thêm hai bài QEMU với serial console trong trình duyệt.
Bật `CR_MSF_ENABLED=1` để build image Metasploit (~3.6 GB) và giao thêm bài payload msf.
[Hướng dẫn triển khai](docs/11-deployment.md)

Phát triển: xem [docs/10-dev-workflow.md](docs/10-dev-workflow.md). Tóm tắt:

```bash
make install     # uv sync + npm ci
make test        # unit test backend + orchestrator + frontend
make dev-up      # API :8000 (hot reload) + Postgres + Redis + worker
make fe          # Vite :5173
make help        # mọi lệnh
```

## Kiến trúc

```
Browser (React SPA) ──► Nginx ──► FastAPI (REST + WS) ──► PostgreSQL / Redis
                                     │  └─► docker-socket-proxy (exec cho terminal)
                                     ▼ Celery (Redis)
                     Worker (host netns) ──► Orchestrator ──► Docker + netlink
                                                               └─► sandbox: bridge/veth/containers
```

Chi tiết: [docs/03-architecture.md](docs/03-architecture.md).

## Cấu trúc repo

```
├── backend/              FastAPI app, models, Celery tasks, Alembic, tests
├── orchestrator/         Topology DSL parser, engine, network drivers, CLI
├── frontend/             React + Vite + Tailwind + Cytoscape + xterm
├── images/               Docker image cho node: router, host, server,
│                         attacker, traffic, ids, webapp, waf
├── topologies/           YAML mẫu: examples/, scenario-01-waf-sqli/,
│                         scenario-02-ospf-ids/
├── deploy/               nginx, iptables isolation, AppArmor, seccomp
├── scripts/              export_openapi, benchmark, test_isolation, cleanup, seed
├── tests/e2e/            E2E + đo latency
├── docs/                 Tài liệu (SAD, plan, API, DSL, network, security…)
├── docker-compose.yml    Triển khai single-node
├── setup.sh              Cài đặt 1 lệnh
└── Makefile
```

## Sử dụng bản demo

Trong **Training studio**, instructor/admin tạo bản nháp, chọn các scenario đã publish và
xếp thứ tự lab, chọn layout CTF, Network hoặc Defense, rồi thêm danh sách sinh viên một lần.
Sau khi publish, sinh viên trong roster xem bài và tiến độ ở **My training**. Sandbox được
tạo khi sinh viên chọn Start lab. Training đã publish giữ nguyên thứ tự và roster.

Có thể thử một Training gồm **CTF Fundamentals → OSPF and passive monitoring →
SOC Incident Triage**. Nếu chưa có các scenario này, import từ `topologies/` rồi publish qua
**Scenarios**. Bài OSPF cần ZIP với `topology.yaml` và thư mục `configs/` cùng ở gốc bundle.
Hạn nộp được hiển thị trên trang Training.

1. Với vai trò instructor, vào **Scenarios** để import, publish và giao bài.
2. Với vai trò student, mở bài được giao ở Dashboard, chọn node rồi mở **Shell** hoặc **Desktop**.
3. Xem kết quả trong **Challenges** và **Scoreboard**. Instructor quản lý vòng đời bài thực hành từ **Sandboxes**.

Xem thông số và phạm vi đã nghiệm thu. [Biên bản kiểm thử](docs/09-testing-benchmarks.md)

## Nhóm

| Vai trò | Thành viên |
|---|---|
| A — Network Core & Isolation (netns, veth, bridge, firewall, hardening) | _điền tên_ |
| B — Routing & Lab Orchestration (DSL, FRR/OSPF, vòng đời sandbox) | _điền tên_ |
| C — Remote Access & Realtime (gateway, WebSocket, terminal, auth) | _điền tên_ |
| D — Security, Attack & Scoring (IDS, tấn công, chấm điểm) | _điền tên_ |

Mỗi người làm trọn mảng của mình từ tầng mạng tới backend và giao diện — xem [docs/02](docs/02-project-plan.md).

## Tài liệu

Mục lục đầy đủ: [docs/README.md](docs/README.md).
