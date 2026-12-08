# 08 — Bảo mật, cô lập & hardening (Step 9)

> Owner: **A (NET)** (isolation, hardening) + **D (SEC)** (flag, injection) + **C (ACCESS)** (auth, WS). Nền tảng này **cố ý chạy mã tấn công** — nên mô hình
> mối đe dọa phải coi **mọi thứ bên trong sandbox là thù địch**, kể cả sinh viên có root trong node.

## 1. Ranh giới tin cậy

```mermaid
flowchart LR
  subgraph U[Không tin cậy]
    B[Trình duyệt sinh viên]
    SB[Mọi container sandbox<br/>sinh viên có root bên trong]
  end
  subgraph T[Tin cậy một phần]
    W[web/nginx] --> API[api — non-root, read-only, qua socket-proxy]
  end
  subgraph P[Đặc quyền]
    WK[worker — root, host netns]
    DE[Docker Engine]
  end
  B -->|JWT, RBAC| W
  API -->|proxy: ping, version, exec vào sandbox| DE
  WK --> DE
  WK -->|netlink| SB
  SB -.->|KHÔNG có đường mạng| T
  SB -.->|KHÔNG có đường mạng| P
```

## 2. Mối đe dọa (STRIDE rút gọn) → biện pháp

| # | Mối đe dọa | Biện pháp | Ở đâu |
|---|---|---|---|
| T1 | Sinh viên A tấn công sandbox sinh viên B | Bridge riêng, không IP host, `CR-FORWARD` | `docs/04` §5–6 |
| T2 | Từ sandbox tấn công platform (API, DB, Redis) | Container `network_mode=none`; terminal qua `docker exec` (không có mạng quản lý); DB/Redis chỉ bind 127.0.0.1 | compose, runtime |
| T3 | Container breakout ra host | `cap_drop: ALL` + cap tối thiểu theo kind; `no-new-privileges`; seccomp tùy biến; AppArmor `cyberrange-node`; không `--privileged`; không mount socket/host path | `docker_runtime.py`, `deploy/security/` |
| T4 | DoS host (fork bomb, RAM, CPU, flood) | `pids_limit`, `mem_limit`=`memswap_limit`, `nano_cpus`; `syn_flood.sh` giới hạn 60 s + `--faster`; quota sandbox/người & toàn hệ thống | runtime, settings |
| T5 | Lạm dụng API Docker qua `api` | `api` không có socket — dùng `docker-socket-proxy` (CONTAINERS, EXEC, INFO) | compose |
| T6 | Leo thang quyền trong web (student → instructor) | RBAC bằng dependency `require_roles`, kiểm tra owner sandbox ở service. WebSocket kiểm trạng thái tài khoản và vai trò mỗi 5 giây để thu hồi cả phiên đang mở. | `api/deps.py`, `api/ws/routes.py`, [UAT-09/10](09-testing-benchmarks.md#27-phân-quyền-sandbox-và-thu-hồi-phiên-đang-mở) |
| T7 | Đánh cắp/chia sẻ flag | Flag HMAC theo sandbox; so sánh constant-time; rate-limit 10/phút; phát hiện flag của sandbox khác | `flag_service.py`, `scoring_service.py` |
| T8 | Lộ JWT qua URL WebSocket | WS ticket dùng 1 lần, 30 s | `/auth/ws-ticket` |
| T8b | Refresh token bị đánh cắp và dùng lại | Rotation: commit hash `jti` vào PostgreSQL trước khi cấp token mới; khóa chính chặn dùng lại và refresh đồng thời. Redis restart không xóa dấu vết thu hồi. Token refresh cũ thiếu `refresh_version=1` phải đăng nhập lại. Logout lỗi DB vẫn chỉ xóa cookie theo hợp đồng C12; xem [ADR-0008](adr/0008-durable-refresh-revocation.md) | `services/refresh_tokens.py`, `core/security.py` |
| T13 | XSS đánh cắp token | Access token chỉ trong memory (không localStorage); refresh token trong cookie **HttpOnly** nên JS không đọc được; cookie `SameSite=Strict` + `Path=/api/v1/auth` nên site khác không kích hoạt được refresh (CSRF) và cookie không đi kèm request API khác; `Secure` khi HTTPS. XSS vẫn gọi được API trong lúc trang mở, nhưng không mang token đi dùng lâu dài được | `api/routes/auth.py`, `frontend/src/api/client.ts` |
| T9 | Path traversal khi copy file scenario / zip-slip khi import | `resolve()` phải nằm trong `base_dir`; giới hạn 5 MB | engine, import |
| T10 | Injection lệnh qua attack/check | Script name không chứa `/`; args truyền dạng list (`--k v`), không qua shell; check dùng `shlex.quote`. Trên luồng managed, policy còn giới hạn script theo allowlist của image, giá trị arg theo charset an toàn (msfconsole cũng nhận các giá trị này) và buộc `target`/`url` nằm trong subnet của topology | `routing_policy.py`, `attacks.py`, `checks.py` |
| T11 | Lộ secret | `.env` sinh ngẫu nhiên bởi `setup.sh`, không commit; `detect-private-key` pre-commit | setup.sh |
| T12 | Thiếu truy vết | `audit_logs` cho: login (`auth.login`, `auth.login_failed` kèm username + IP), sandbox.*, attack.run, terminal.open, integrity.flag_shared; xem qua `GET /admin/audit` | services |

## 3. Vì sao worker phải có đặc quyền — và cách khoanh vùng

Tạo veth/bridge/tc/iptables trong **host netns** và đẩy interface vào netns container **bắt buộc**
`CAP_NET_ADMIN` (+ `CAP_SYS_ADMIN` để `setns`, `CAP_SYS_PTRACE` để mở `/proc/<pid>/ns/net`).
Driver Linux bridge hiện tại thực hiện các thao tác này qua worker có đặc quyền:

- **Chỉ duy nhất** worker có đặc quyền; nó **không mở cổng mạng nào** (chỉ kéo job từ Redis).
- Input của worker là ID (sandbox, attack run) — dữ liệu thật đọc từ DB đã được API validate.
- Mọi tên tài nguyên kernel sinh từ `naming.py` (regex-safe), không lấy chuỗi tự do từ người dùng.

## 4. Hardening container node (mặc định trong `DockerRuntime.build_create_kwargs`)

| Thiết lập | Giá trị |
|---|---|
| `network_mode` | `none` |
| `cap_drop` | `ALL` |
| `cap_add` | theo kind — router: NET_ADMIN, NET_RAW, NET_BIND_SERVICE, SYS_ADMIN + CHOWN, DAC_OVERRIDE, FOWNER, SETUID, SETGID (entrypoint FRR ghi `/etc/frr` rồi hạ quyền xuống user `frr`) · host: NET_ADMIN, NET_RAW · server: + CHOWN, SETUID, SETGID, NET_BIND_SERVICE · attacker: NET_RAW, NET_ADMIN · ids: NET_RAW, NET_ADMIN, SYS_NICE · vm: NET_ADMIN (tạo tap + `tc` trong netns của chính nó) |
| `security_opt` | `no-new-privileges:true`, `seccomp=<node.json>` (tự tìm `/srv/seccomp/node.json` hoặc `deploy/security/seccomp/node.json`; `ORCH_SECCOMP_PROFILE`), `apparmor=cyberrange-node` (tự bật khi profile đã nạp; `ORCH_APPARMOR_PROFILE`) |
| `mem_limit` = `memswap_limit` | theo DSL (không swap) |
| `pids_limit` | theo DSL (mặc định 256) |
| `read_only` + `tmpfs` | ids, traffic: rootfs chỉ đọc, ghi vào tmpfs có giới hạn (`/var/log/suricata` 32m, `/tmp` 16m…) |
| `sysctls` (router) | `ip_forward=1`, `rp_filter=2` (loose) — Docker luôn mount `/proc/sys` chỉ đọc nên phải đặt lúc tạo |
| `init` | `true` (tini) |
| Mount | không mount host path, không docker.sock |
| Device (chỉ `kind: vm`) | `/dev/net/tun` + `/dev/kvm` (khi `ORCH_VM_KVM=1`). Guest chạy trong QEMU; thoát được QEMU thì vẫn chỉ ở trong container với các lớp trên (cap NET_ADMIN, seccomp, AppArmor, cgroup), sysctl tắt IPv6 trong netns container |

### 4.1 seccomp `node.json` — chặn gì thêm so với profile mặc định
Profile mặc định của Docker chỉ chặn `bpf`, `mount`, `setns`, `unshare`, `clone` (namespace) với container
**không có** `CAP_SYS_ADMIN`. Router có cap này (FRR zebra) nên được mở cả nhóm đó. `node.json` (sinh bởi
`deploy/security/seccomp/gen_node_profile.py` từ profile của Docker 29.1.3) đóng lại cho mọi node:
`bpf, perf_event_open, open_by_handle_at, *_module, kexec_*, keyctl, add_key, request_key, userfaultfd,
mount, umount2, pivot_root, setns`; `unshare`/`clone` được phép nhưng cấm `CLONE_NEWUSER`; `clone3` trả
`ENOSYS` (seccomp không lọc được flag của clone3, glibc tự quay về `clone`). Kiểm chứng: cùng image router +
`CAP_SYS_ADMIN`, profile mặc định cho `unshare(CLONE_NEWUSER)` thành công, `node.json` chặn.

### 4.2 Kiểm chứng
`sudo ./scripts/test_hardening.sh` dựng 6 kind (router, host, server, attacker, ids, traffic), kiểm tra
`docker inspect` (CapDrop, NetworkMode, SecurityOpt, AppArmorProfile, ReadonlyRootfs), FRR/Suricata vẫn chạy,
rồi thử mount, `unshare -U`, `unshare(CLONE_NEWUSER)`, `nsenter`, modprobe/insmod, `/proc/kcore`,
`/proc/sysrq-trigger`, `sysctl kernel.*`, ghi `/sys` → tất cả bị chặn; teardown < 10 s.
Bẫy đã gặp: Ubuntu 24.04 chạy `runc` dưới profile AppArmor `runc` → profile node phải có
`signal (receive) peer=runc` (thiếu thì `docker rm -f` chờ timeout, teardown 30 s).

### 4.3 Non-root và `userns-remap`
- API chạy UID 10001. Từ bản `500a41d`, workstation offline dùng image host có sẵn và shell `student`,
  không có interface, route, file mount, lệnh khởi tạo hay biến môi trường riêng, chạy cả PID 1 lẫn shell
  với UID 1000 và `CapBnd=0`. Đã xác nhận trên VM và VPS ở cả ba bài CTF offline.
- Worker chạy UID 0 để cấu hình mạng. Host trong bài routing/firewall giữ quyền cấu hình `ip` và
  `iptables`. FRR bootstrap với UID 0 rồi hạ quyền xuống `frr`. Suricata cần raw socket. Launcher desktop
  dùng UID 0 để tách X11 (UID 1000) và VNC (UID 1001) và quản lý quyền đọc secret.
- **`userns-remap`:** daemon riêng ánh xạ UID 0 của node sandbox sang UID 165536 trên VPS. Worker
  và Docker proxy dùng socket `/run/cyberrange-labs.sock` để quản lý node. API, PostgreSQL, Redis và
  gateway chạy trên daemon chính. Ở cấu hình tách daemon, worker đọc RAM của các service Compose
  qua socket Unix của `platform-metrics`. Hai daemon và worker vẫn dùng UID 0 ở lớp quản trị host.
- Trên VM Ubuntu, UID 0 trong node ánh xạ thành UID 100000, bảy test mạng cần quyền đặc biệt chạy đạt.
  Đã kiểm routing, firewall, IDS, VNC/RDP, CTF và hai tunnel WireGuard. Daemon lab gắn bridge riêng
  `cr-lab0`. Phép thử khởi động và restart daemon giữ nguyên `docker0` trên cả VM lẫn VPS.
  [Cách triển khai](11-deployment.md#daemon-riêng-có-ánh-xạ-uid-cho-lab)
- Docker 29.1.3 chạy rootless dưới UID 1000 trên Ubuntu thử. Khi truyền
  `apparmor=cyberrange-node`, tiến trình node báo `runc (unconfined)`. Daemon lab dùng
  `userns-remap` cho `cyberrange-node (enforce)` trong lượt đối chứng. `setup.sh` kiểm
  khả năng AppArmor của daemon lab trước khi build hoặc khởi động Compose nếu profile đã được nạp.
  Worker và CLI cũng kiểm daemon trước khi tạo lab hoặc khởi động node nếu đã cấu hình profile.
  Khi kiểm tra thất bại, worker để lại runtime của lab cũ để operator có thể dọn tài nguyên.
  [Giới hạn của Docker rootless](https://docs.docker.com/engine/security/rootless/troubleshoot/#known-limitations)

## 5. Checklist nghiệm thu Step 9

- [x] `make isolation` → **PASS** (0 gói rò rỉ, có pcap làm bằng chứng): 114 frame trên mọi port của
  sandbox B đều của B, **0 frame từ A**; 2 kiểm soát dương đạt (B bắt được traffic của mình; A đã phát
  3135 frame, 1036 broadcast)
- [x] Từ node của sandbox: không ping/TCP được `172.17.0.1`, `172.18.0.1`, `172.19.0.1`, IP LAN host,
  `8.8.8.8`, `1.1.1.1`; router không ra Internet; bridge `cb*` không có IP (kể cả IPv6 link-local)
  (`scripts/test_isolation.sh`)
- [x] Từ node bất kỳ: `cat /proc/1/cgroup`, `mount`, `insmod` bị chặn / vô hại (`scripts/test_hardening.sh`)
- [x] Fork bomb trong node → bị chặn ở `pids.max`; tiến trình ăn RAM bị OOM-kill **bên trong** node (container
  vẫn chạy); node khác của sandbox không bị ảnh hưởng; CPU đúng `cpu.max` (`scripts/test_resource_limits.sh`)
- [x] `docker inspect` mọi node: `CapDrop=[ALL]`, `NetworkMode=none`, `SecurityOpt` đủ (`scripts/test_hardening.sh`)
- [x] Coverage backend ≥ 70% (`fail_under = 70` trong `backend/pyproject.toml`, CI chặn nếu thấp hơn):
  84.8% (233 test, 01/12/2026)
- [x] RAM toàn host với một sandbox 5 node đang idle dưới 2,5 GB, tối đa 1.155,2 MiB trên VM. [Biên bản đo](09-testing-benchmarks.md)

Lần chạy gần nhất (02/12/2026, VPS Ubuntu 24.04.5 ARM64 Neoverse-N1 4 nhân, 24 GB, kernel
7.0.0-1017-oracle, Docker 29.10.0): `test_isolation.sh`, `test_resource_limits.sh`, `test_hardening.sh`
(33 kiểm tra) đều **PASS**. Số đo ở `docs/09` §2.1.

## 6. Quyền Docker proxy của API (C7)

API qua `docker-proxy` nội bộ. Proxy cho phép ping/version, tạo exec cho tên
container sandbox đúng quy ước, rồi chạy, resize hoặc kiểm trạng thái exec.
Mọi route khác bị từ chối. API vẫn chịu trách nhiệm kiểm quyền người dùng và
node trước khi gọi Docker. ACL path không thay thế kiểm quyền ở cấp sandbox.
Worker giữ đường truy cập riêng cho provision và teardown.

| Kiểm trên project thử Ubuntu 24.04.5 | Kết quả 29/11/2026 |
|---|---|
| GET `/_ping` và `/version` | 200 cho cả hai |
| GET `/images/json`, `/volumes`, `/networks` | 403 cả ba |
| GET `/containers/json`, `/info` | 403 cả hai |
| API readiness khi bật ACL mới | 200, Docker ready |
| WebSocket terminal qua Nginx và ACL | TTY nhận byte và resize 30 × 100 |

Tái lập phần ACL bằng lệnh dưới đây trong checkout đang trỏ tới **Compose
project thử**, với API và Docker proxy đang chạy:

```bash
docker compose exec -T api python - < scripts/check_docker_proxy_acl.py
```

Lệnh chỉ đọc mã HTTP. Bài thử terminal riêng dùng một container Alpine và DB
tạm, qua đường API bình thường. Xác nhận lại trên lab do B8 provision trước khi
nghiệm thu bản tích hợp.

### 6.1 Quyền đọc số liệu daemon chính

`platform-metrics` chạy với `network_mode: none`, bỏ toàn bộ Linux capability và nghe trên socket
Unix quyền `0600`. ACL chỉ cho phép GET phiên bản Docker, danh sách container và thống kê tài nguyên
theo ID. Worker lọc container theo nhãn Compose và lấy thống kê RAM cho trang System.

```bash
docker compose exec -T worker python - < scripts/check_platform_metrics.py
```
