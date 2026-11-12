# Kế hoạch chi tiết — Role A: Network Core & Isolation

> Phạm vi: 19 issue `role:A-network` (A1–A19) · Step chấm: **2, 3, 9** (~30% điểm) + một phần **Step 10**.
> Nguồn: `docs/02-project-plan.md` (trích spec 3.2–3.11), `docs/04`, `docs/08`, `docs/09`, `docs/11`,
> nội dung issue trên GitHub và code hiện tại. File đề bài gốc không có trong repo.

## Hiện trạng code

Khung đã có, gần như mọi hàm của A vẫn `raise NotImplementedError`:

| File | Đã có | Chưa làm |
|---|---|---|
| `orchestrator/network/linux_bridge.py` | `list_managed` | `create_segment`, `attach`, `add_route`, `delete_segment`, `delete_link` |
| `orchestrator/network/firewall.py` | `_ipt` | `ensure_base_chain`, `allow_bridge`, `revoke_bridge` |
| `orchestrator/runtime/docker_runtime.py` | `build_create_kwargs`, `put_file`, `remove_sandbox_containers` | `create_and_start`, `exec` |
| `orchestrator/engine.py` | `provision` (khung), `_create_networks` | `teardown`, `_create_nodes`, `_wire_interfaces`, `_apply_routes`, `_post_exec` |
| `orchestrator/cli.py` | `validate`, `up`, `down` | `ls`, `exec`, `cleanup` |
| `orchestrator/network/docker_net.py` | — | toàn bộ |
| `backend/app/api/routes/admin.py` | — | `/admin/system`, `/admin/cleanup` |
| `backend/app/workers/tasks/maintenance.py` | — | `cleanup_orphans` |
| `frontend/src/pages/admin/SystemPage.tsx` | thẻ số liệu | nút Cleanup, biểu đồ |
| `scripts/test_isolation.sh` | khung | phân tích pcap, sửa lỗi (xem A13) |

Phiên bản thư viện: pyroute2 0.9.7, docker SDK 7.2.0.

## Thứ tự tổng quát

```mermaid
flowchart LR
  A1 --> A2 --> A6
  A1 --> A3 --> A4 --> A6
  A5 --> A6 --> A7
  A6 --> A8 --> A9 --> S3[S3 tag v0.5-alpha]
  A6 --> A11
  A6 --> A10
  A6 --> A12
  A8 --> A13
  A8 --> A14
  A6 --> A15 --> A19
  A6 --> A18
  A6 --> A17
  A6 --> A16
```

| Đợt | Issue | Mục tiêu |
|---|---|---|
| 0 | — | Môi trường dev |
| 1 | A1, A2, A3, A4, A5, A6, A7, A8, A9 | Checkpoint `v0.5-alpha` (chặn B8, D3, C14) |
| 2 | A10, A11, A12, A13, A14 | Chỉ số Step 3/9 + hardening |
| 3 | A15, A19 | Đóng gói Step 10 |
| 4 | A18, A17, A16 | Yêu cầu spec còn lại + mở rộng |

---

## Đợt 0 — Chuẩn bị

- [ ] Dùng **VM Ubuntu 24.04** (hoặc native) làm máy dev. Driver `linux-bridge` cần netlink thật; không dev phần A trên WSL2 hay Docker Desktop.
- [ ] Cài Docker ≥ 24 và uv; chạy `make install` và `./images/build-all.sh host router` (3-node ping cần 2 image này).
- [ ] Kiểm tra máy: cgroup v2 (`/sys/fs/cgroup/cgroup.controllers`), `lsmod | grep br_netfilter`, `iptables -V` là backend `nf_tables` khớp với Docker. Giữ firewall backend mặc định của Docker (iptables); backend nftables thử nghiệm sẽ không có chain `DOCKER-USER`.
- [ ] Chụp snapshot VM sạch ngay từ giờ để dùng cho A15.
- Quy trình: mỗi issue một nhánh `feat/<số>-<mô-tả>`, PR ghi `Closes #N`, reviewer là D (backup của A), commit theo Conventional Commits, push hằng ngày. Theo `docs/10`, phải giải thích được từng dòng mình commit khi vấn đáp.

---

## Đợt 1 — Checkpoint `v0.5-alpha`

Thứ tự: **A1 → (A2 ∥ A3) → A4, song song với A5 → A6 + A7 → A8 → A9**.

### A1 [#27](https://github.com/1K-Keem/micro-cyber-range/issues/27) — PoC bằng lệnh `ip`

- [ ] Viết `scripts/poc_veth_bridge.sh`: 2 container `alpine --network none`, lấy PID bằng `docker inspect`.
- [ ] Tạo bridge với `stp_state 0`, 2 veth pair, gắn đầu host vào bridge.
- [ ] `ip link set ... netns <PID>`, rồi `nsenter -t <PID> -n` để rename `eth1`, gán IP, bật up.
- [ ] Cố ý tái hiện lỗi: Docker để `net.bridge.bridge-nf-call-iptables=1` và `FORWARD DROP` → ping fail. Dùng `iptables -L FORWARD -v` chỉ ra counter DROP tăng. Thêm `CR-FORWARD` → ping thông.
- [ ] Ghi lệnh và giải thích vào `docs/04` §3. Đây là nội dung vấn đáp quan trọng nhất.

**Nghiệm thu:** script tái lập được trên máy khác; giải thích được vì sao ping fail khi chưa có `CR-FORWARD`.

### A2 [#28](https://github.com/1K-Keem/micro-cyber-range/issues/28) — `firewall.py`

- [ ] `ensure_base_chain()`: làm lại logic `host-isolation.sh` — kiểm tra bằng `-C`, chưa có thì `-N` / `-I DOCKER-USER 1 -j CR-FORWARD` / `-A` 3 rule đuôi (`-i cb+ DROP`, `-o cb+ DROP`, `RETURN`).
- [ ] `allow_bridge(br)`: `-C`, chưa có thì `-I CR-FORWARD 1 -i br -o br -j ACCEPT`.
- [ ] `revoke_bridge(br)`: gọi `-D` lặp đến khi `-C` báo không còn.
- [ ] Unit test mock `subprocess.run`: thứ tự lệnh đúng; chạy 2 lần không nhân đôi rule.
- [ ] Kiểm tra `host-isolation.sh` chạy 2 lần không nhân đôi rule.
- [ ] **Phát hiện thêm:** sau reboot, iptables mất hết. Gọi `ensure_base_chain()` khi worker khởi động (signal `worker_ready` của Celery) và thêm `/etc/modules-load.d/cyberrange.conf`.

**Nghiệm thu:** `iptables -S CR-FORWARD` có ACCEPT per-bridge ở trên, DROP `cb+` ở dưới; sau teardown không còn ACCEPT của sandbox đó.

### A3 [#29](https://github.com/1K-Keem/micro-cyber-range/issues/29) — `create_segment` / `delete_segment`

- [ ] `ipr.link("add", ifname=br, kind="bridge", br_stp_state=0, br_forward_delay=0, br_mcast_snooping=0)`.
- [ ] Idempotent: `NetlinkError` errno 17 (EEXIST) → coi là đã có. Khi xóa, bỏ qua errno 19 (ENODEV).
- [ ] **Lỗ hổng cần chặn (doc chưa ghi):** bridge và veth phía host khi UP sẽ **tự nhận IPv6 link-local `fe80::`** → host vẫn tham gia L3 qua IPv6, trái với lớp phòng thủ "không IP trên bridge", và `CR-FORWARD` (chỉ IPv4) không chặn được.
  - Cách sửa: ghi `1` vào `/proc/sys/net/ipv6/conf/<if>/disable_ipv6` **trước khi** bật up, cho cả bridge lẫn veth phía host.
  - Ghi vào `docs/04` §9 (bẫy) và `docs/08`.
- [ ] Test privileged: tạo bridge → đọc `IFLA_LINKINFO` thấy STP và snooping = 0, `get_addr` (IPv4 + IPv6) rỗng → xóa 2 lần không lỗi.

**Nghiệm thu:** `ip -d link show cb…` thấy `stp_state 0`, `mcast_snooping 0`; `ip addr show dev cb…` không có IP nào (kể cả `fe80::`).

### A4 [#30](https://github.com/1K-Keem/micro-cyber-range/issues/30) — `attach` / `delete_link` / `add_route`

- [ ] Tạo veth với peer tên tạm `"t" + host_ifname[1:]`.
- [ ] Gắn đầu host: `master=bridge`, tắt IPv6, bật up.
- [ ] Chuyển peer sang netns: `net_ns_pid=container_pid`.
- [ ] Trong netns `/proc/<pid>/ns/net`: rename → `ethN`, `addr add`, set up. Với pyroute2 0.9.x, thử nhanh xem `NetNS(path)` hay `IPRoute(netns=path)` chạy đúng trước khi viết code chính.
- [ ] Bọc toàn bộ trong try: lỗi → xóa veth phía host rồi raise lại.
- [ ] Mỗi thread mở **socket IPRoute riêng**, không dùng chung (để A6 chạy song song an toàn).
- [ ] `add_route`: `"default"` → `0.0.0.0/0`.
- [ ] `delete_link` idempotent (xóa 1 đầu, kernel tự xóa đầu kia).
- [ ] Cho phép `bridge=None` → tạo veth không gắn bridge (node IDS của D3 cần). **Chốt interface với D ngay.**
- [ ] Test privileged: 2 container cùng bridge ping được; attach lỗi giữa chừng không để lại veth.

**Nghiệm thu:** ping 100% giữa 2 node cùng segment; không có veth rác khi attach lỗi.

### A5 [#31](https://github.com/1K-Keem/micro-cyber-range/issues/31) — `DockerRuntime`

- [ ] `create_and_start`:
  - `client.images.get(image)` trước; bắt `ImageNotFound` → raise `ProvisionError("thiếu image ... — chạy make images")`. Không pull lúc provision.
  - `containers.run(**build_create_kwargs(...))` → `reload()` → `State.Pid`. PID = 0 → lỗi.
  - Trả `(container, pid)`.
- [ ] `exec`: bọc lệnh thành `["timeout", str(n), "sh", "-c", cmd]` → `exec_run(..., user=user or "", demux=False)` → `ExecResult(exit_code, output.decode(errors="replace"))`.
- [ ] Unit test với `MagicMock` client: kwargs có `network_mode=none`, `cap_drop=["ALL"]`, `mem_limit == memswap_limit`, `nano_cpus`, `pids_limit` đúng DSL.

**Nghiệm thu:** `docker inspect` thấy `NetworkMode=none`, `CapDrop=[ALL]`, limit đúng DSL.

### A6 [#32](https://github.com/1K-Keem/micro-cyber-range/issues/32) + A7 [#33](https://github.com/1K-Keem/micro-cyber-range/issues/33) — Engine

- [ ] `_create_networks`: gọi `firewall.allow_bridge` ngay sau mỗi `create_segment`.
- [ ] `_create_nodes`: `ThreadPoolExecutor(self.max_workers)`, điền `NodeState(pid=..., status="running")`, phát event `node.status` mỗi node.
- [ ] `_wire_interfaces`: song song theo node, tên theo `naming.veth_host_name(sid, i, j)`; cập nhật `NodeState.interfaces` và `NetworkState.members`; interface của IDS gọi `attach(bridge=None)`.
- [ ] `_apply_routes`: duyệt `node.routes` → `net.add_route`.
- [ ] `_post_exec` (A7): chạy `node.exec` lần lượt, log output; exit code ≠ 0 → raise `ProvisionError` có thông điệp rõ.
- [ ] Rollback (A7): lỗi ở bất kỳ bước nào → `teardown` → raise `ProvisionError`.
- [ ] **Chỗ bị chặn:** `provision()` gọi `_copy_files_and_flags` (phần D9) đang raise. Làm no-op khi không có file và flag để 3-node ping chạy được, rồi báo D.
- [ ] Tách helper `_wire_node(sid, node_index, node, state)` — B9 cần để gắn lại interface khi restart container.
- [ ] Unit test bằng **FakeRuntime + FakeDriver ghi lại lời gọi**: chạy trong CI không cần root; kiểm tra thứ tự bước, event, rollback khi post-exec lỗi.
- [ ] `make test-privileged` pass `test_three_node_ping_end_to_end`.
- [ ] **Chốt sớm với B:** cấu trúc `SandboxState.to_dict()` (B8 lưu vào DB).

**Nghiệm thu:** h1 ping h2 qua r1 100%; `SandboxState` đủ container/bridge/veth; provision lỗi không để lại container/veth/bridge.

### A8 [#34](https://github.com/1K-Keem/micro-cyber-range/issues/34) — Teardown & cleanup

- [ ] `teardown` dựa vào label + prefix tên (không dựa vào `state`), theo thứ tự:
  1. Xóa container theo label `cyberrange.sandbox=<id>`.
  2. Xóa veth `cv{sid6}*` còn sót.
  3. `revoke_bridge` cho từng bridge `cb{sid6}*` — lấy rule bằng cách parse `iptables -S CR-FORWARD` để vẫn dọn được khi `state` đã mất.
  4. Xóa bridge `cb{sid6}*`.
  - Mỗi bước try riêng; gom lỗi → raise `TeardownError` ở cuối.
- [ ] Celery `cleanup_orphans`: lấy tập `sid6` của sandbox active trong DB, xóa mọi tài nguyên không thuộc tập đó; trả `{"containers": n, "bridges": m, "veths": k, "rules": r}`. Hỏi B danh sách status được tính là active.
- [ ] `crange cleanup`: dọn tất cả, in bảng những gì đã xóa.
- [ ] Unit test với fake driver/runtime; test privileged: teardown 2 lần không lỗi.

**Nghiệm thu:** sau teardown, `ip -o link | grep -E ' c[bv][0-9a-f]{6}'` rỗng và `docker ps -a --filter label=cyberrange.managed` rỗng.

### A9 [#35](https://github.com/1K-Keem/micro-cyber-range/issues/35) — CLI & demo checkpoint

- [ ] `crange ls`: nhóm container theo label `cyberrange.sandbox` (sandbox, node, kind, status).
- [ ] `crange exec <id> <node> -- <cmd>`: thoát với đúng exit code của lệnh.
- [ ] Quay demo đúng chuỗi lệnh trong docstring `cli.py` (validate → up → exec ping → down).
- [ ] Cùng nhóm làm S3 [#86](https://github.com/1K-Keem/micro-cyber-range/issues/86) (tag `v0.5-alpha`).

---

## Đợt 2 — Chỉ số Step 3/9 & hardening

### A11 [#37](https://github.com/1K-Keem/micro-cyber-range/issues/37) — Provision 5 node < 15 s

- [ ] Đo thời gian từng bước, ghi vào `state` và event.
- [ ] `scripts/bench_provision.py` 5 lần × 3 thời điểm với scenario-01.
- [ ] Tối ưu: song song tạo container và gắn interface, không pull image, STP off, không `sleep`.
- [ ] CSV vào `docs/report/data/provision_times.csv` + bảng trong báo cáo.

**Nghiệm thu:** max < 15 s.

### A10 [#36](https://github.com/1K-Keem/micro-cyber-range/issues/36) — cgroup & RAM < 2.5 GB

- [ ] Script đối chiếu `memory.max`, `cpu.max`, `pids.max` với DSL. Đường dẫn khác nhau theo cgroup driver: `system.slice/docker-<id>.scope` hoặc `docker/<id>`.
- [ ] Fork bomb trong 1 node → chỉ node đó bị ảnh hưởng (sandbox khác vẫn ping được).
- [ ] `scripts/bench_resources.sh` với scenario 5 node, idle 60 s, đo 3 lần.
- Ghi chú: tổng `mem_limit` của platform ≈ 1056 MB (postgres 256, redis 96, proxy 32, api 256, worker 384, web 32), nên phần dư cho 5 node khá rộng.

**Nghiệm thu:** tổng sandbox + platform < 2560 MB; CSV trong `docs/report/data/`.

### A12 [#38](https://github.com/1K-Keem/micro-cyber-range/issues/38) — Hardening

- [ ] `scripts/gen_seccomp.py` sinh `deploy/security/seccomp/node.json` từ profile mặc định của moby, bỏ các syscall trong `seccomp/README.md` (tái lập được, không sửa tay).
- [ ] Truyền profile vào `DockerRuntime` (qua biến môi trường, worker đã mount `/srv/seccomp`). Seccomp được truyền dưới dạng nội dung JSON (code hiện tại đã làm vậy).
- [ ] Thêm `apparmor=cyberrange-node` khi profile đã nạp (kiểm tra `/sys/kernel/security/apparmor/profiles`); kiểm thử với router (FRR) và ids (Suricata).
- [ ] Thử `read_only=True` + tmpfs cho ids/traffic; USER non-root cho host/traffic.
- [ ] **Điểm cần lưu ý:** router đang có **`SYS_ADMIN`**. Với cap này, profile mặc định của Docker cho phép `bpf`, `perf_event_open`, `unshare` → **profile tùy biến là bắt buộc**. Thử bỏ `SYS_ADMIN` khỏi FRR; bỏ được là điểm cộng lớn.
- [ ] Cân nhắc `userns-remap` cho Docker daemon, ghi trade-off.

**Nghiệm thu:** `docker inspect` thấy đủ `SecurityOpt`; 2 scenario vẫn chạy đúng; checklist `docs/08` §5 tick đủ.

### A13 [#39](https://github.com/1K-Keem/micro-cyber-range/issues/39) — Kiểm thử isolation

Lỗi trong `scripts/test_isolation.sh` hiện tại cần sửa:

1. `tcpdump -i any` bắt cả bridge của A → phải bắt **riêng từng bridge/veth của B**.
2. Hai sandbox trùng IP → phải so theo **MAC**, không theo IP.
3. Image `host` có thể thiếu `nmap`/`arping` → bổ sung image hoặc dùng node attacker.
4. Chỉ đọc MAC `eth1`, bỏ sót `eth2` của r1.

Bổ sung:

- [ ] Phân tích pcap: `tcpdump -r … -e -nn` đếm frame có MAC nguồn thuộc A trên interface của B → phải = 0.
- [ ] Thử ping tới IP LAN thật của host, `172.17.0.1`, `8.8.8.8`.
- [ ] Thử IPv6: `ping6 ff02::1%eth1` chỉ thấy node trong sandbox, không chạm được `fe80::` của host.
- [ ] Biến thể bỏ `CR-FORWARD` mà vẫn 0 leak → chứng minh phòng thủ nhiều lớp.
- [ ] Lưu log + pcap vào `docs/report/data/`.

**Nghiệm thu:** `make isolation` → `ISOLATION: PASS`.

### A14 [#40](https://github.com/1K-Keem/micro-cyber-range/issues/40) — Admin System

- [ ] Container `api` **không ở host netns** nên không đếm được bridge. Đề xuất: worker có task beat `collect_host_stats` (5–10 s) đọc `/proc/meminfo`, `/proc/stat`, đếm container/bridge → ghi Redis; API chỉ đọc Redis.
- [ ] `POST /admin/cleanup` → `cleanup_orphans.delay()` trả `JobAccepted`; dọn storage bằng prune có chọn lọc trong worker (`docker system df`).
- [ ] `SystemPage`: số liệu + nút Cleanup (+ biểu đồ RAM/CPU nếu kịp).
- [ ] Test API (fakeredis, mock `.delay`); test frontend.
- [ ] Đổi schema → `make openapi` và `npm run gen:api` (CI kiểm tra đồng bộ).

**Nghiệm thu:** số liệu khớp `free -m` / `docker ps`.

---

## Đợt 3 — Đóng gói Step 10

### A15 [#41](https://github.com/1K-Keem/micro-cyber-range/issues/41) — `setup.sh` 1 lệnh

- [ ] Chạy `git clone && ./setup.sh` trên 2 VM sạch (Ubuntu 22.04 và 24.04), sửa đến khi đăng nhập được UI.
- [ ] Nên kiểm tra: `xxd` có thể thiếu trên bản minimal, user chưa thuộc group `docker`, module và iptables không tự nạp lại sau reboot.
- [ ] Quay lại quá trình làm bằng chứng; cập nhật mục sự cố trong `docs/11`.

### A19 [#92](https://github.com/1K-Keem/micro-cyber-range/issues/92) — WSL2

- [ ] `setup.sh` phát hiện WSL2 và kiểm tra module `bridge veth br_netfilter act_mirred cls_matchall`.
- [ ] Thiếu `act_mirred` → IDS chạy chế độ dự phòng (làm chung với D3) và ghi cảnh báo.
- [ ] Hướng dẫn trong `docs/11` §4.

**Nghiệm thu:** demo được scenario-01 trên WSL2 (ghi rõ chế độ IDS).

---

## Đợt 4 — Yêu cầu spec còn lại & mở rộng

### A18 [#91](https://github.com/1K-Keem/micro-cyber-range/issues/91) — VM QEMU/KVM (làm trước A16)

Spec 3.3/3.6 có nêu QEMU/KVM.

- [ ] Image `cyberrange/vm`: qemu + Alpine cloud, truyền `/dev/kvm` vào container.
- [ ] Nối `eth1` ↔ `tap0` bằng `tc mirred redirect` (cách của containerlab); entrypoint chờ `eth1` xuất hiện.
- [ ] Thêm `NodeKind.VM`, cap/thiết bị cần thiết, RAM ≤ 512 MB.
- [ ] Console qua serial bằng `socat`; VNC qua guacd (C13).
- [ ] Topology ví dụ có 1 VM; đo thời gian boot và RAM cho báo cáo; cập nhật `docs/04`, `docs/05`.

**Nghiệm thu:** VM ping được container khác cùng sandbox; scenario mặc định không dùng VM thì RAM không đổi.

### A17 [#90](https://github.com/1K-Keem/micro-cyber-range/issues/90) — DockerNetworkDriver

Ba bẫy cần thiết kế trước:

1. Container `network_mode=none` **không thể** `connect` vào network khác → runtime phải tạo container theo cách khác khi dùng driver docker.
2. Docker tự lấy địa chỉ gateway (thường `.1`), trùng IP router trong YAML → đặt `gateway` trong IPAM sang địa chỉ không dùng.
3. Tên bridge `cb*` sẽ bị đuôi `DROP cb+` chặn; Docker tự đặt tên `eth0..N` không khớp DSL.

Interface `attach` có thể cần thêm tham số `container_name`. `mirror_to` báo lỗi rõ ràng. Ghi hạn chế vào `docs/11`.

**Nghiệm thu:** 3-node ping pass với `CR_NETWORK_DRIVER=docker`.

### A16 [#42](https://github.com/1K-Keem/micro-cyber-range/issues/42) — OvsDriver ⭐

Làm cuối cùng nếu còn thời gian: `ovs-vsctl`, VLAN per sandbox, so sánh hiệu năng với Linux bridge.

---

## Phối hợp

| Với | Nội dung cần chốt sớm |
|---|---|
| B (B8, B9) | Signature `provision/teardown`, cấu trúc `SandboxState.to_dict()`, helper `_wire_node` cho restart, danh sách status "active" cho `cleanup_orphans` |
| D (D3, D9) | `attach(bridge=None)` cho IDS; `_copy_files_and_flags` tạm là no-op; D review PR của A |
| C (C14) | VPN WireGuard nằm trong netns sandbox; A13 test luôn đường VPN |
| Cả nhóm | Gửi doc A1 cho mọi người đọc; B/C/D dev trên WSL thì cần A17 |

## Bằng chứng cho báo cáo & vấn đáp

- Chương **Step 2/3/9**: sơ đồ netns/veth/bridge, vấn đề `br_netfilter`, bảng các lớp cô lập, lỗ hổng IPv6 link-local và cách sửa, lý do worker cần đặc quyền (trade-off).
- CSV trong `docs/report/data/`: provision, RAM, isolation (log + pcap).
- Cập nhật `docs/04` §9 (bẫy) mỗi khi gặp lỗi thật.
- Chuẩn bị giải thích được: từng netlink call, vì sao tắt STP và multicast snooping, vì sao xóa một đầu veth là đủ, thứ tự rule trong `CR-FORWARD`.
