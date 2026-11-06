# 03 — System Architecture Document (SAD)

> Deliverable Step 1. Sơ đồ viết bằng Mermaid (GitHub render trực tiếp). Xuất PNG cho báo cáo:
> `npx -y @mermaid-js/mermaid-cli -i docs/03-architecture.md -o docs/diagrams/arch.png`.

## 1. Bối cảnh (Context)

```mermaid
flowchart LR
  S([Student]) -- HTTPS/WS --> P
  I([Instructor]) -- HTTPS/WS --> P
  A([Sys Admin]) -- HTTPS + SSH host --> P
  subgraph P[Micro Cyber Range — 1 máy Ubuntu]
    direction TB
    W[Web UI] --> API[API]
    API --> ENG[Orchestrator]
    ENG --> K[(Linux kernel:<br/>netns, veth, bridge, tc, iptables, cgroups)]
    ENG --> D[(Docker Engine)]
  end
```

| Actor | Mục tiêu chính |
|---|---|
| Student | Mở lab được giao, xem topology, vào shell node, làm challenge, nộp flag |
| Instructor | Viết topology YAML, giao bài, khởi tạo/reset/chấm sandbox, kích hoạt tấn công, theo dõi tiến độ |
| Sys Admin | Triển khai, quản lý user, giám sát tài nguyên, dọn tài nguyên mồ côi |

## 2. Component view

```mermaid
flowchart TB
  subgraph Browser
    SPA["React SPA<br/>Cytoscape · xterm.js · CodeMirror"]
  end

  subgraph Compose["Docker Compose (bridge network của platform)"]
    NG["web: Nginx<br/>SPA + reverse proxy"]
    API["api: FastAPI<br/>REST + WebSocket"]
    PG[("postgres")]
    RD[("redis<br/>broker · pub/sub · cache")]
    DP["docker-proxy<br/>(chỉ containers + exec)"]
    GD["guacd (tùy chọn)"]
  end

  subgraph HostNS["Host network namespace (đặc quyền)"]
    WK["worker: Celery<br/>provision · attacks · scoring · beat"]
    ORC["orchestrator (library)<br/>Topology parser · Engine<br/>NetworkDriver · DockerRuntime"]
    WK --> ORC
  end

  subgraph Sandboxes["Sandbox (mỗi sinh viên 1 bộ)"]
    direction LR
    BR1{{"bridge cbXXXXXX00"}}
    BR2{{"bridge cbXXXXXX01"}}
    N1[router FRR] --- BR1
    N2[host] --- BR1
    N1 --- BR2
    N3[server] --- BR2
    IDS[Suricata] -. tc mirror .- BR2
  end

  SPA -- "/api, /ws" --> NG --> API
  API --> PG
  API <--> RD
  API -- "exec (terminal)" --> DP --> DE[(Docker Engine)]
  RD <--> WK
  WK --> PG
  ORC -- Docker SDK --> DE
  ORC -- netlink / tc / iptables --> Sandboxes
  DE --> Sandboxes
```

### 2.1 Trách nhiệm từng thành phần

| Thành phần | Mã nguồn | Trách nhiệm | Không được làm |
|---|---|---|---|
| **SPA** | `frontend/` | UI theo role, graph, terminal, editor YAML | gọi gì ngoài `/api`, `/ws` |
| **web (Nginx)** | `deploy/nginx/` | Phục vụ static, proxy, header bảo mật, WS no-buffer | logic |
| **api (FastAPI)** | `backend/app/api`, `services` | Auth/RBAC, CRUD, state machine sandbox, enqueue job, WS events/terminal | đụng kernel, chạy root |
| **worker (Celery)** | `backend/app/workers` | Gọi orchestrator, chạy attack/check, ingest alert, dọn rác định kỳ (beat) | phục vụ HTTP |
| **orchestrator** | `orchestrator/` | Parse/validate DSL, dựng/hủy sandbox, mạng kernel | biết về DB/HTTP |
| **postgres** | — | Nguồn sự thật: user, scenario, sandbox, điểm, audit | — |
| **redis** | — | Celery broker/result, pub/sub event, WS ticket, rate-limit, leaderboard cache | lưu dữ liệu bền |
| **docker-proxy** | image `tecnativa/docker-socket-proxy` | Giới hạn API Docker mà `api` được gọi | — |

### 2.2 Interface quan trọng

| Interface | Định nghĩa ở | Dùng bởi |
|---|---|---|
| Topology DSL v1 | `orchestrator/topology/schema.py`, `docs/05` | Instructor, orchestrator, backend, frontend (qua graph) |
| `Orchestrator.provision/teardown/node_action` | `orchestrator/engine.py` | Celery tasks |
| `NetworkDriver` | `orchestrator/network/base.py` | Engine |
| REST API v1 | `docs/api/openapi.yaml` (sinh từ code) | SPA |
| WS event schema | `docs/07` §4, `frontend/src/api/types.ts` | SPA |
| Celery task names | `backend/app/workers/tasks/*` | API → worker |

## 3. Sequence diagrams

### 3.1 Tạo & provision sandbox

```mermaid
sequenceDiagram
  autonumber
  actor St as Student
  participant UI as SPA
  participant API as FastAPI
  participant DB as PostgreSQL
  participant R as Redis
  participant W as Celery worker
  participant O as Orchestrator
  participant K as Docker + Kernel

  St->>UI: Bấm "Bắt đầu lab"
  UI->>API: POST /sandboxes {scenario_id}
  API->>DB: kiểm tra assignment + quota, INSERT sandbox(PENDING)
  API->>R: enqueue provision_sandbox(id)
  API-->>UI: 202 SandboxOut(PENDING)
  UI->>API: POST /auth/ws-ticket → WS /ws/sandboxes/{id}/events
  W->>R: nhận task
  W->>DB: status=PROVISIONING
  W->>O: provision(id, topo, flags)
  O->>K: tạo bridge + iptables ACCEPT
  par mỗi node song song
    O->>K: docker run --network none (cgroup limits)
  end
  O->>K: veth pair → bridge / netns, IP, route
  O->>K: copy config + flag (HMAC), exec post-start
  O->>K: tc mirred → IDS
  O-->>W: on_event(node.status …) 
  W->>R: PUBLISH sandbox:{id}
  R-->>API: message
  API-->>UI: WS event → graph đổi màu < 1s
  O-->>W: SandboxState (provision_seconds)
  W->>DB: status=RUNNING, runtime_state
```

Lỗi ở bất kỳ bước nào: engine **rollback (teardown)**, worker đặt `ERROR` + `error_message`,
publish `provision.failed`.

### 3.2 Web terminal

```mermaid
sequenceDiagram
  participant X as xterm.js
  participant API as FastAPI WS
  participant DP as docker-proxy
  participant C as Container node
  X->>API: WS /ws/sandboxes/{id}/nodes/r1/terminal?ticket=…
  API->>API: GETDEL ticket (Redis) → user; kiểm tra quyền + student_access
  API->>DP: POST /containers/{c}/exec (tty, stdin, cmd=vtysh)
  API->>DP: POST /exec/{id}/start (Upgrade: tcp → raw socket)
  loop phiên làm việc
    X->>API: phím (text)
    API->>C: ghi socket
    C-->>API: output TTY
    API-->>X: binary frame
  end
  X->>API: {"type":"resize","cols":..,"rows":..}
  API->>DP: POST /exec/{id}/resize
```

### 3.3 Tấn công tự động + IDS

```mermaid
sequenceDiagram
  actor In as Instructor
  participant API
  participant W as Worker (queue attacks)
  participant ATK as node attacker
  participant TGT as node mục tiêu
  participant IDS as node ids (Suricata)
  participant B as Beat (ingest 5s)
  In->>API: POST /sandboxes/{id}/attacks/ssh-bruteforce/run
  API-->>In: 202 AttackRun(QUEUED)
  W->>ATK: docker exec /opt/attacks/hydra_ssh.sh --target … (timeout)
  ATK->>TGT: SSH login attempts (qua bridge ảo)
  Note over TGT,IDS: tc mirred sao chép frame sang IDS
  IDS->>IDS: rule sid 9000002 → eve.json
  W-->>API: attack.output (pub/sub) → UI
  B->>IDS: đọc phần mới eve.json
  B->>API: INSERT ids_alerts, PUBLISH ids.alert → UI
```

### 3.4 Nộp flag & check tự động

```mermaid
sequenceDiagram
  actor St as Student
  participant API
  participant DB
  participant R as Redis
  participant W as Beat/Worker
  St->>API: POST /sandboxes/{id}/submissions {challenge_key, flag}
  API->>R: rate limit (≤10/phút)
  API->>API: verify HMAC(sandbox_id:key) constant-time
  API->>DB: INSERT submission; nếu đúng & chưa có → INSERT award
  API->>R: ZINCRBY lb:{scenario} ; PUBLISH scoreboard
  API-->>St: SubmitResult
  loop mỗi 15s (beat)
    W->>W: plan_check(spec) → docker exec trong node nguồn
    W->>DB: check_results; PASS lần đầu → award(source=check)
    W->>R: PUBLISH check.result / score.updated
  end
```

## 4. Máy trạng thái Sandbox

```mermaid
stateDiagram-v2
  [*] --> pending
  pending --> provisioning: worker nhận job
  provisioning --> running: provision OK
  provisioning --> error: lỗi (đã rollback)
  running --> stopping: stop
  stopping --> stopped
  stopped --> running: start
  running --> resetting: reset
  stopped --> resetting: reset
  error --> resetting: reset
  resetting --> running
  pending --> destroying
  running --> destroying: destroy / hết TTL
  stopped --> destroying
  error --> destroying
  destroying --> destroyed
  destroyed --> [*]
```

Hiện thực: `backend/app/services/sandbox_service.py::ALLOWED` (đã có test).

## 5. Deployment view

| Container | Image | Mạng | Quyền | RAM limit |
|---|---|---|---|---|
| web | `cyberrange/web` (nginx) | platform | user nginx | 32 MB |
| api | `cyberrange/backend` | platform | **uid 10001**, cap_drop ALL, read-only FS | 256 MB |
| worker | `cyberrange/backend` | **host** + pid host | root, NET_ADMIN, SYS_ADMIN, SYS_PTRACE | 384 MB |
| postgres | `postgres:17-alpine` | platform, 127.0.0.1:5432 | | 256 MB |
| redis | `redis:7.4-alpine` | platform, 127.0.0.1:6379 | | 96 MB |
| docker-proxy | `tecnativa/docker-socket-proxy` | platform | socket read-only | 32 MB |
| sandbox node | `cyberrange/*` | **none** + veth do orchestrator gắn | cap_drop ALL + cap tối thiểu theo kind, no-new-privileges, seccomp, (AppArmor) | 48–256 MB |

Ngân sách RAM ước tính (5 node scenario-01, idle): platform ≈ 450 MB + node ≈ 350 MB ≈ **0.8 GB**
(< 2.5 GB). Số đo thật ghi vào `docs/report/data/`.

## 6. Frontend — bản đồ màn hình

| Route | Role | Nội dung | API |
|---|---|---|---|
| `/login` | all | đăng nhập | `POST /auth/login` |
| `/` | all | bài được giao, sandbox của tôi | `/scenarios`, `/sandboxes` |
| `/labs/:id` | owner, staff | graph + node panel + terminal tabs + challenges (+ Red Team panel cho staff) | `/sandboxes/{id}/topology`, WS events/terminal, `/challenges`, `/submissions`, `/attacks` |
| `/scoreboard` | all | leaderboard realtime | `/scoreboard`, WS scoreboard |
| `/instructor/scenarios(/new)` | instructor, admin | danh sách, editor YAML + validate + preview | `/scenarios/*` |
| `/instructor/sandboxes` | instructor, admin | control panel start/stop/reset/destroy | `/sandboxes/*` |
| `/admin/users`, `/admin/system` | admin | user, tài nguyên host | `/users`, `/admin/system` |

## 7. Thuộc tính chất lượng → quyết định thiết kế

| Yêu cầu (spec) | Quyết định |
|---|---|
| Provision 5 node < 15 s | container Alpine, pre-pull, tạo song song, STP off, không pull lúc chạy |
| RAM idle < 2.5 GB | container thay VM; Suricata rule tối giản; beat nhúng trong worker; limit mỗi service |
| 0% packet leak | `network_mode=none`; bridge riêng không IP; chain `CR-FORWARD`; không mạng quản lý vào sandbox |
| Terminal < 100 ms | WS trực tiếp ↔ docker exec, nginx `proxy_buffering off`, `tcp_nodelay` |
| Graph status < 1 s | push qua Redis pub/sub → WS, patch style không re-layout |
| API < 200 ms | thao tác nặng → Celery (202); leaderboard cache Redis; index DB |
| Coverage ≥ 70% | logic tách vào `services/` thuần, test bằng SQLite + fakeredis |
| 1-command deploy | `setup.sh` + Compose; migration tự chạy khi `api` start |
| Bảo vệ host | worker là thành phần đặc quyền duy nhất; API qua socket-proxy; node bị hạn chế cap/seccomp/AppArmor |
