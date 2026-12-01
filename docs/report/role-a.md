# Báo cáo Role A — Network Core & Isolation (bản nháp cho chương 6, 8, 9, 11)

Cập nhật 02/12/2026, mã nguồn `main` sau PR #153. Mỗi mục ghi nguồn trong repo để biên tập viên
(D) ghép vào `report.md`. Số liệu chỉ lấy từ các lần chạy có ghi ngày; lệnh tái lập ở cuối mỗi mục.

## Chương 6 (phần A) — Ảo hóa mạng & cô lập

### 6.1 Mô hình dữ liệu mạng

Mỗi `network` trong YAML là **1 Linux bridge** riêng của sandbox; mỗi interface của node là **1 veth
pair**: đầu host gắn vào bridge, đầu kia được đẩy vào network namespace của container và đổi tên thành
`ethN`. Container tạo với `network_mode=none` nên chỉ có `lo` — không `eth0`, không NAT, không DNS của
Docker, không đường ra host/Internet. Hình và bảng đặt tên: `docs/04` §1–2.

Tên tài nguyên kernel sinh từ 6 hex đầu UUID sandbox (`sid6`) để vừa giới hạn 15 ký tự của tên
interface, vừa cho `cleanup_orphans` tìm lại mọi thứ chỉ bằng tiền tố: bridge `cb<sid6><net>`, veth
`cv<sid6><node><if>`, container `cr-<sid6>-<node>`.

### 6.2 Trình tự provision và điểm kỹ thuật

10 bước (`docs/04` §3) chạy trong worker Celery ở host netns. Các điểm đáng trình bày:

| Vấn đề | Cách giải | Bằng chứng |
|---|---|---|
| Bridge mặc định bật STP → ping chỉ thông sau ~30 s | tạo bridge với `stp_state=0`, `forward_delay=0` | `docs/04` §9 |
| OSPF hello (224.0.0.5) không qua bridge | `mcast_snooping=0` | `docs/04` §9 |
| Docker bật `br_netfilter` + `FORWARD DROP` → frame trong bridge bị DROP | chain `CR-FORWARD`: chỉ ACCEPT `-i br -o br` cùng bridge, đuôi DROP mọi `cb+` | `docs/04` §5, isolation PASS |
| Host tự có IPv6 link-local trên bridge → có hiện diện L3 trong segment | ghi `disable_ipv6=1` cho bridge và veth host **trước** khi UP | `test_isolation.sh`: bridge không có IP |
| `pyroute2` `IPRoute(netns=…)` gọi `fork()` trong worker đa luồng → có thể deadlock | `setns(CLONE_NEWNET)` theo từng thread, luôn trả về netns gốc | privileged test `provision_never_forks` |
| Restart container mất mọi `ethN` | `node_action` gắn lại veth, giữ MAC cố định để ARP của peer còn đúng | privileged test `restart_preserves_connectivity` |

**Trùng IP giữa các sinh viên là an toàn**: hai sandbox cùng scenario có IP giống hệt nhau nhưng nằm ở
các miền L2 tách biệt, host không có IP trên bridge và không định tuyến giữa chúng (`docs/04` §4).

### 6.3 Các lớp cô lập

| Lớp | Cơ chế | Chặn được |
|---|---|---|
| L2 | bridge riêng mỗi segment mỗi sandbox | ARP/broadcast/MAC giữa sandbox |
| L3 | bridge không IP, container không `eth0`, host không route | định tuyến chéo sandbox, ra host/Internet |
| Netfilter | `CR-FORWARD` | rò rỉ do cấu hình nhầm, tác dụng phụ của `br_netfilter` |
| Quản trị | terminal qua `docker exec`, không có mạng quản lý | pivot từ sandbox vào nền tảng |
| Tài nguyên | cgroup v2: `cpu.max`, `memory.max` + `swap.max=0`, `pids.max` | DoS host |
| Kernel | `cap_drop ALL` + cap tối thiểu theo kind, `no-new-privileges`, seccomp, AppArmor | thoát container |

### 6.4 IDS mirror và hỗ trợ WSL2

IDS nhận bản sao traffic bằng `tc` trên **ingress của mọi veth host-side** thuộc segment được giám sát
(`docs/04` §7); interface của IDS không là port của bridge nên không gửi ngược được. Để chạy được trên
WSL2 (spec 3.8), driver chọn cách mirror theo kernel (`ORCH_IDS_MIRROR`):

| Kernel | Cách IDS nhận traffic |
|---|---|
| có `cls_matchall` (Ubuntu, WSL2 6.6) | `tc … matchall action mirred egress mirror` |
| thiếu `cls_matchall`, có `cls_u32` (WSL2 5.15 chính thức) | `tc … u32 match u32 0 0 action mirred …` — vẫn là tc, không đánh đổi |
| thiếu `sch_ingress`/`act_mirred` (kernel tự build) | **hub**: bridge `ageing_time 0` (không học MAC → flood mọi frame), veth IDS thành port của bridge |

`setup.sh` thử thật các tính năng trong 1 netns tạm thay vì tin `modprobe` (WSL2 5.15 build thẳng tính
năng vào kernel) rồi ghi `.env`. Node VM cũng dùng `tc` trong container để nối `ethN` ↔ `tapN` nên có
cùng fallback `u32`. Chi tiết và đánh đổi của hub: `docs/11` §4.

### 6.5 Node VM nhẹ (QEMU/KVM)

QEMU chạy **bên trong** container `cyberrange/vm` (cách của vrnetlab/containerlab), nên orchestrator
không đổi: container vẫn `network_mode=none`, vẫn được gắn `ethN`. KVM nếu host có `/dev/kvm`, không
thì TCG. Guest CirrOS nhận IP qua seed NoCloud (`docs/04` §11).

## Chương 8 (phần A) — Bảo mật & hardening

- **Trade-off có ý thức**: chỉ worker có đặc quyền (`NET_ADMIN`, `SYS_ADMIN` cho `setns`,
  `SYS_PTRACE` cho `/proc/<pid>/ns/net`), vì tạo veth/bridge/tc trong host netns không làm rootless
  được. Worker không mở cổng mạng, chỉ nhận ID từ hàng đợi; tên tài nguyên kernel không lấy chuỗi tự
  do từ người dùng (`docs/08` §3).
- **Hardening node** (`docs/08` §4): `seccomp node.json` sinh từ profile mặc định của Docker 29.1.3,
  chặn thêm `bpf`, `perf_event_open`, `open_by_handle_at`, module/kexec, keyring, `userfaultfd`,
  `mount`, `pivot_root`, `setns`, `CLONE_NEWUSER` — đóng khe hở khi router cần `CAP_SYS_ADMIN`.
  Cùng image router + `CAP_SYS_ADMIN`: profile mặc định cho `unshare(CLONE_NEWUSER)`, `node.json` chặn.
- **Không bật `userns-remap`**: là cấu hình toàn daemon, xung đột với worker `pid: host` /
  `network_mode: host`; ghi nhận là hướng mở rộng (`docs/08` §4.3).

Checklist nghiệm thu Step 9 (`docs/08` §5) — lần chạy 02/12/2026 trên VPS:

| Kiểm tra | Script | Kết quả |
|---|---|---|
| 2 sandbox trùng IP, ARP/broadcast/nmap/ping từ A, bắt gói mọi port của B | `test_isolation.sh` | **0 frame** từ A (114 frame trên port B đều của B); kiểm soát dương: A phát 3135 frame, 1036 broadcast |
| Ra host / Docker gateway / Internet | `test_isolation.sh` | `172.17–19.0.1`, IP host, `8.8.8.8`, `1.1.1.1`: không tới (ping + TCP/22) |
| `docker inspect`, mount, `unshare -U`, `nsenter`, modprobe, `/proc/kcore`, ghi `/sys` | `test_hardening.sh` | PASS, 33 kiểm tra |
| Fork bomb, ăn RAM, ăn CPU trong 1 node | `test_resource_limits.sh` | chặn ở `pids.max`; OOM-kill trong node (container còn chạy); node khác không ảnh hưởng; CPU đúng `cpu.max` |

## Chương 9 (phần A) — Đánh giá định lượng

Môi trường: (1) VM VMware Ubuntu 24.04.5, kernel 6.8, 4 vCPU / 6 GB, Docker 29.1 (30/11/2026);
(2) VPS Oracle Cloud Ubuntu 24.04.5 ARM64 Neoverse-N1 4 nhân / 24 GB, kernel 7.0.0-1017-oracle,
Docker 29.10.0 (02/12/2026). Bảng đầy đủ: `docs/09` §2.1.

| Chỉ số spec 3.9 | Ngưỡng | VM (30/11) | VPS (02/12) |
|---|---|---|---|
| Provision 5 node (scenario-01, full) | < 15 s | mean 5.83 s ± 0.74, max 6.71 s (5 lần) | 6.83 s (1 lần) |
| Provision 7 node (scenario-02-ospf-ids) | < 15 s | 2.57 s ± 0.14 | — |
| RAM idle 1 sandbox 5 node + nền tảng | < 2.5 GB | 491 MB ± 8 | 619.2 MB ± 0.5 |
| Isolation | 0% leak | PASS | PASS (0 frame) |
| Giới hạn cgroup | = DSL | PASS | PASS |
| Node VM: ping guest | ≤ 512 MB/VM | 4.2 s (KVM) / 18.6 s (TCG); 157 / 194 MiB | PASS (TCG) |

Biểu đồ đề xuất (vẽ từ CSV trong `docs/report/data/`, không commit vì `.gitignore`): bar thời gian
provision 5 lần; stacked bar RAM theo container (`resources_*.csv`).

Tái lập: `make bench` (provision + RAM), `make isolation`, `sudo ./scripts/test_resource_limits.sh`,
`sudo ./scripts/test_hardening.sh`, `sudo ./scripts/test_vm_node.sh`.

Trang Admin › System hiển thị RAM **riêng của Cyber Range** (tổng Docker stats của các service compose và
node sandbox, trừ page cache rảnh), so với ngân sách 2.5 GB — không dùng `/proc/meminfo` vì số đó gồm
mọi phần mềm khác trên máy (PR #149).

## Chương 11 — Hướng dẫn quản trị (tóm tắt, nguồn `docs/11`)

- **Cài đặt 1 lệnh**: `git clone … && ./setup.sh` — tự cài Docker trên Ubuntu sạch, nạp module + chain
  `CR-FORWARD`, cài AppArmor profile, thử kernel cho IDS mirror, sinh `.env` với secret ngẫu nhiên, build
  image từng cái (timeout + thử lại), chờ API healthy, seed. Đã kiểm trên VM Ubuntu 22.04.5 và 24.04.5
  sạch, và trên VPS ARM64.
- **Môi trường**: VMware/VirtualBox (bật VT-x lồng cho node VM); WSL2 (bật systemd, Docker Engine trong
  WSL, không Docker Desktop); Docker Desktop chỉ dùng để dev UI/API với `CR_NETWORK_DRIVER=docker`.
- **Vận hành**: xem log, cập nhật, dọn tài nguyên mồ côi (`make cleanup` hoặc nút Cleanup), sao lưu /
  khôi phục PostgreSQL — bảng lệnh ở `docs/11` §3.
- **Xử lý sự cố**: bảng triệu chứng → nguyên nhân → cách xử lý ở `docs/11` §5 (STP, multicast snooping,
  AppArmor sau reboot, `runc` signal, `/proc/sys` read-only, OOM trong node…).

## Còn mở (ghi vào chương 12)

- **#92 WSL2**: code, `setup.sh` và tài liệu đã xong; chưa chạy demo scenario-01 trên WSL2 thật.
- **#42 OVS** (mở rộng): chưa làm — spec 3.6 cho phép "OVS/bridge-utils", hệ thống dùng Linux bridge.
- `userns-remap` chưa bật (trade-off ở chương 8).
