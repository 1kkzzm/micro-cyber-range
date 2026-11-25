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
  API -->|chỉ containers+exec| DE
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
| T5 | Lạm dụng API Docker qua `api` | `api` không có socket; `docker-socket-proxy` với ACL riêng chỉ cho `_ping`, `version` và exec vào container sandbox `cr-*` (§6) | `deploy/docker-proxy/`, compose |
| T6 | Leo thang quyền trong web (student → instructor) | RBAC bằng dependency `require_roles`; kiểm tra owner sandbox ở service; test RBAC | `api/deps.py`, tests |
| T7 | Đánh cắp/chia sẻ flag | Flag HMAC theo sandbox; so sánh constant-time; rate-limit 10/phút; phát hiện flag của sandbox khác | `flag_service.py`, `scoring_service.py` |
| T8 | Lộ JWT qua URL WebSocket | WS ticket dùng 1 lần, 30 s | `/auth/ws-ticket` |
| T8b | Refresh token bị đánh cắp và dùng lại | Rotation: mỗi refresh token đổi được đúng 1 lần (`SET NX auth:refresh:used:<jti>`, TTL = thời gian sống còn lại). **Giới hạn:** Redis tắt persistence nên sau khi Redis restart, token cũ chưa hết hạn dùng lại được thêm 1 lần; muốn bền hơn cần cột `token_version` trong `users` | `services/refresh_tokens.py` |
| T9 | Path traversal khi copy file scenario / zip-slip khi import | `resolve()` phải nằm trong `base_dir`; giới hạn 5 MB | engine, import |
| T10 | Injection lệnh qua attack/check | Script name không chứa `/`; args truyền dạng list (`--k v`), không qua shell; check dùng `shlex.quote` | `attacks.py`, `checks.py` |
| T11 | Lộ secret | `.env` sinh ngẫu nhiên bởi `setup.sh`, không commit; `detect-private-key` pre-commit | setup.sh |
| T12 | Thiếu truy vết | `audit_logs` cho: login (`auth.login`, `auth.login_failed` kèm username + IP), sandbox.*, attack.run, terminal.open, integrity.flag_shared; xem qua `GET /admin/audit` | services |

## 3. Vì sao worker phải có đặc quyền — và cách khoanh vùng

Tạo veth/bridge/tc/iptables trong **host netns** và đẩy interface vào netns container **bắt buộc**
`CAP_NET_ADMIN` (+ `CAP_SYS_ADMIN` để `setns`, `CAP_SYS_PTRACE` để mở `/proc/<pid>/ns/net`).
Không có cách làm rootless tương đương. Vì vậy:

- **Chỉ duy nhất** worker có đặc quyền; nó **không mở cổng mạng nào** (chỉ kéo job từ Redis).
- Input của worker là ID (sandbox, attack run) — dữ liệu thật đọc từ DB đã được API validate.
- Mọi tên tài nguyên kernel sinh từ `naming.py` (regex-safe), không lấy chuỗi tự do từ người dùng.
- Ghi trong báo cáo như một **trade-off có ý thức** (đúng tinh thần "non-root Docker execution":
  API + mọi node sandbox đều non-root/giảm quyền).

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

### 4.3 Non-root & `userns-remap` — trade-off
- **Bên trong node vẫn là root** cho router/host/attacker/ids: entrypoint FRR cần root rồi tự hạ quyền
  xuống `frr`; Suricata cần raw socket; sinh viên cần cấu hình `ip`/`iptables` trong node. Giảm rủi ro bằng
  `cap_drop=ALL` + cap tối thiểu, `no-new-privileges`, seccomp, AppArmor, rootfs chỉ đọc cho ids/traffic.
  Node không cần root chạy user thường (webapp: `USER web`); shell của sinh viên có thể dùng
  `console.user` trong DSL.
- **`userns-remap` (chưa bật):** root trong container sẽ ánh xạ sang UID không đặc quyền trên host — lớp
  phòng thủ mạnh nếu thoát được container. Nhưng là cấu hình **toàn daemon**: worker (privileged,
  `pid: host`, `network_mode: host`) phải chạy `--userns=host`; image phải tải lại vào storage riêng; file
  bind-mount đổi owner. Với lab đơn máy, các lớp seccomp/AppArmor/cap đã chặn các primitive thoát phổ biến
  nên nhóm chọn **không bật mặc định**, ghi nhận đây là hướng mở rộng.

## 5. Checklist nghiệm thu Step 9

- [ ] `make isolation` → **PASS** (0 gói rò rỉ, có pcap làm bằng chứng)
- [ ] Từ node attacker: không ping được `172.17.0.1`, IP LAN host, 8.8.8.8
- [x] Từ node bất kỳ: `cat /proc/1/cgroup`, `mount`, `insmod` bị chặn / vô hại (`scripts/test_hardening.sh`)
- [ ] Fork bomb trong node → node chết, host & sandbox khác không ảnh hưởng
- [x] `docker inspect` mọi node: `CapDrop=[ALL]`, `NetworkMode=none`, `SecurityOpt` đủ (`scripts/test_hardening.sh`)
- [ ] Coverage backend ≥ 70% (`fail_under = 70` trong `backend/pyproject.toml`)
- [ ] RAM idle 1 sandbox 5 node + platform < 2.5 GB (`make bench`)
- [ ] `scripts/probe_docker_proxy.py` → `SỐ DÒNG SAI: 0` (§6)

## 6. Quyền Docker của API qua docker-socket-proxy (C7)

API (non-root, read-only) gọi Docker qua `DOCKER_HOST=tcp://docker-proxy:2375`. Proxy dùng ACL riêng `deploy/docker-proxy/haproxy.cfg.template` thay cho biến môi trường của image. Lý do: biến `CONTAINERS=1` cùng `POST=1` của image mở **mọi** thao tác ghi dưới `/containers`, kể cả `POST /containers/create`. Khi đó API bị chiếm có thể tạo container `--privileged` mount `/` của host (tức chiếm host), hoặc exec vào `worker` (đang giữ `docker.sock`).

API chỉ cần đúng những thao tác sau:

| Thao tác | Dùng cho |
|---|---|
| `GET /_ping`, `GET /version` | `/health/ready`; docker-py tự dò version khi tạo client |
| `POST /containers/cr-<sid6>-<node>/exec` | tạo exec TTY cho terminal và lệnh `kill -HUP` khi đóng phiên, chỉ với container sandbox |
| `POST /exec/<id>/start`, `POST /exec/<id>/resize` | chạy TTY, đổi kích thước |
| `GET /exec/<id>/json` | kiểm tra exec còn chạy trước khi gửi SIGHUP |

Kiểm thử bằng `scripts/probe_docker_proxy.py`, chạy trong container `api` (`docker compose exec -T -e PROBE_TARGET=cr-abc123-h1 api python - < scripts/probe_docker_proxy.py`). Ngày 22/11/2026, VM Ubuntu 24.04, `tecnativa/docker-socket-proxy:0.3` (HAProxy 2.2.33):

| Method path | Mong đợi | Cấu hình cũ (`CONTAINERS EXEC POST INFO=1`) | ACL mới |
|---|---|---|---|
| `GET /_ping` | cho phép | cho phép (200) | cho phép (200) |
| `GET /version` | cho phép | cho phép (200) | cho phép (200) |
| `POST /containers/<sandbox>/exec` | cho phép | cho phép (201) | cho phép (201) |
| `POST /exec/<id>/start` | cho phép | cho phép (200) | cho phép (200) |
| `GET /exec/<id>/json` | cho phép | cho phép (200) | cho phép (200) |
| `POST /exec/<id>/resize` | cho phép | cho phép (404) | cho phép (404) |
| `GET /info` | chặn | cho phép (200) | chặn (403) |
| `GET /containers/json` | chặn | cho phép (200) | chặn (403) |
| `GET /containers/<sandbox>/json` | chặn | cho phép (200) | chặn (403) |
| `GET /images/json` | chặn | chặn (403) | chặn (403) |
| `GET /networks` | chặn | chặn (403) | chặn (403) |
| `GET /volumes` | chặn | chặn (403) | chặn (403) |
| `GET /events` | chặn | cho phép (200) | chặn (403) |
| `POST /containers/<platform>/exec` | chặn | cho phép (201) | chặn (403) |
| `POST /containers/create (privileged, mount /)` | chặn | cho phép (201) | chặn (403) |
| `POST /containers/<sandbox>/kill` | chặn | cho phép (204) | chặn (403) |
| `POST /containers/<sandbox>/start` | chặn | cho phép (304) | chặn (403) |
| `DELETE /containers/<không tồn tại>` | chặn | cho phép (404) | chặn (403) |
| `POST /containers/<sandbox>/exec qua %2F` | chặn | cho phép (404) | chặn (403) |

Ghi chú:
- Ở cấu hình cũ, container privileged tạo ra trong lúc thử đã được xóa ngay từ host.
- `404` nghĩa là proxy đã cho request đi qua và Docker trả "không tìm thấy". Với `resize`, exec `true` đã kết thúc trước đó nên Docker trả 404.
- Sau khi áp ACL mới, terminal (echo, resize, SIGHUP, `exit`, vim) và `/health/ready` vẫn chạy (xem `docs/pr/feat-64-docker-proxy-acl.md`).
- Giới hạn phạm vi sandbox: ACL chỉ kiểm tra tên container dạng `cr-<sid6>-<node>`, chưa phân biệt sandbox của sinh viên nào; kiểm tra quyền sở hữu/ẩn node do tầng ứng dụng (C3/C6) thực hiện.
- Giới hạn cấp HTTP path của HAProxy: HAProxy lọc theo method + URL path, không parse JSON body của `POST /containers/cr-*/exec` (ví dụ tham số `"Privileged": true` nếu container `api` bị chiếm). Để kiểm soát ở mức body cần Docker API proxy có khả năng phân tích JSON. Ngoài ra, `GET /exec/<id>/json` yêu cầu biết trước exec ID 64-hex do API tạo (vì `GET /containers/*/json` đã bị chặn) nên không cho phép liệt kê thông tin exec ngoài phiên mình tạo.
