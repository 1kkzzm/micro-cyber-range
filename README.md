# Micro Cyber Range

Nền tảng **Cyber Range** nhẹ, chạy trên **một máy Ubuntu 16 GB RAM**, cho phép giảng viên dựng
các mạng ảo cô lập từ file YAML, sinh viên truy cập node qua trình duyệt, hệ thống tự động sinh
traffic/tấn công, IDS phát hiện và chấm điểm tự động.

> Đồ án môn **Computer Networks & Cybersecurity** — "Research and Build a Software Simulation of a
> Virtual Training Ground for Learning and Research on Networking and Cybersecurity".

## Tính năng

| # | Tính năng (spec 3.4) | Công nghệ |
|---|---|---|
| 1 | Topology visualizer & YAML editor | React, Cytoscape.js, CodeMirror |
| 2 | IaC sandbox orchestrator | Python, Docker SDK, pyroute2 (netns, veth, Linux bridge), cgroups v2 |
| 3 | Browser remote console | xterm.js ↔ WebSocket ↔ `docker exec` (guacd tùy chọn) |
| 4 | Adversary & traffic simulator | Celery, nmap, hydra, hping3, sqlmap, traffic generator |
| 5 | Scoreboard & evaluation engine | flag HMAC per-sandbox, check tự động, Redis leaderboard |
| 6 | Instructor control panel | tạo/start/stop/reset/destroy/chấm sandbox, kích hoạt tấn công |
| + | IDS | Suricata nhận traffic mirror (`tc mirred`), alert realtime |

## Bắt đầu nhanh

```bash
git clone <repo-url> micro-cyber-range && cd micro-cyber-range
./setup.sh                    # Ubuntu 22.04/24.04, Docker ≥ 24, Compose ≥ 2.20
# → http://localhost:8080   (admin / mật khẩu in ra cuối setup)
```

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

## Trạng thái skeleton

Repo này là **khung khởi tạo**: kiến trúc, hợp đồng dữ liệu, cấu hình và phần hạ tầng chung đã
có; logic nghiệp vụ chính được đánh dấu `TODO(<ROLE>) [Step N]` để nhóm hiện thực theo
[kế hoạch](docs/02-project-plan.md).

| Phần | Đã có (chạy được) | Nhóm hiện thực |
|---|---|---|
| Topology DSL | schema, parser, 6 rule validator, CLI `validate`, 3 topology mẫu | 4 rule nữa |
| Orchestrator | naming, hardened container kwargs, interface driver, khung engine | driver Linux bridge, provision/teardown, IDS mirror, firewall |
| Backend | config, JWT/RBAC, **Users CRUD**, validate/preview YAML, models + migration, state machine, flag HMAC, check `ping`, OpenAPI 44 operation | scenario/sandbox/scoring/attack services, Celery tasks, WS ticket, terminal proxy |
| Frontend | routing theo role, login, layout, graph Cytoscape, terminal xterm, editor YAML (validate + preview chạy thật), Users page | nối dữ liệu thật, realtime, attack/alert UI, scoreboard WS |
| Hạ tầng | Compose, Dockerfiles, `setup.sh`, iptables isolation, AppArmor, CI | seccomp profile, `seed.py` |
| Test | 13 test orchestrator, 16 test backend (85% cov), 4 test frontend | lên ≥ 70% coverage khi thêm logic, e2e/benchmark |

Việc của từng người: [issue theo nhãn `role:*`](https://github.com/1K-Keem/micro-cyber-range/issues) · trong code: `grep -rn "TODO(NET)" .` (thay `LAB`, `ACCESS`, `SEC`).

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
