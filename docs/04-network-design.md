# 04 — Thiết kế mạng ảo & cô lập (Network Bridge Spec)

> Owner: **A (NET)**; IDS mirror: **D (SEC)**; routing/FRR: **B (LAB)**. Đây là phần Step 2, 3, 9 chấm kỹ nhất — đọc kỹ trước khi code.

## 1. Mô hình

```
                Host network namespace (không có IP trên các bridge cb*)
  ┌───────────────────────────────────────────────────────────────────────────┐
  │   cb1a2b3c00 (lan1)                    cb1a2b3c01 (lan2)                  │
  │   ├── cv1a2b3c001 ──┐                  ├── cv1a2b3c012 ──┐                │
  │   └── cv1a2b3c011 ─┐│                  └── cv1a2b3c021 ─┐│                │
  └────────────────────┼┼──────────────────────────────────┼┼────────────────┘
          veth pair    ││                                   ││
  ┌────────────────────┼▼───┐   ┌────────────────────────┐ ┌▼┼───────────────┐
  │ cr-1a2b3c-h1 (netns)    │   │ cr-1a2b3c-r1 (netns)   │ │ cr-1a2b3c-h2    │
  │  eth1 10.0.1.10/24      │   │  eth1 10.0.1.1/24      │ │  eth1 10.0.2.10 │
  │  default via 10.0.1.1   │   │  eth2 10.0.2.1/24      │ │                 │
  │  (KHÔNG có eth0)        │   │  ip_forward=1, FRR     │ │                 │
  └─────────────────────────┘   └────────────────────────┘ └─────────────────┘
```

- Mỗi **network** trong YAML = **1 Linux bridge** riêng của sandbox.
- Mỗi **interface** của node = **1 veth pair**: đầu host gắn vào bridge, đầu kia đẩy vào netns
  của container và đổi tên thành `ethN`.
- Container tạo với `network_mode=none` → chỉ có `lo`; **không** `eth0`, không NAT, không DNS
  Docker, không đường ra Internet/host.
- Link p2p giữa 2 router cũng là 1 bridge 2 thành viên (thống nhất code; overhead không đáng kể).

## 2. Quy ước đặt tên (`orchestrator/naming.py`)

Giới hạn tên interface Linux: **15 ký tự**.

| Tài nguyên | Mẫu | Ví dụ | Độ dài |
|---|---|---|---|
| Container | `cr-<sid6>-<node>` | `cr-1a2b3c-r1` | ≤ 30 |
| Bridge | `cb<sid6><net:02x>` | `cb1a2b3c00` | 10 |
| veth (host side) | `cv<sid6><node:02x><if:x>` | `cv1a2b3c011` | 11 |
| veth peer tạm | `t` + tên host bỏ ký tự đầu | `tv1a2b3c011` | 11 |
| Label Docker | `cyberrange.managed=true`, `cyberrange.sandbox=<uuid>`, `cyberrange.node`, `cyberrange.kind` | | |

`sid6` = 6 hex đầu UUID sandbox. Xác suất trùng 2 sandbox active ≈ 0 (16⁶ ≈ 16,7 triệu); backend
nên kiểm tra trùng `sid6` khi tạo sandbox để chắc chắn.

## 3. Trình tự provision (engine)

| # | Bước | API kernel/Docker | Ghi chú hiệu năng |
|---|---|---|---|
| 1 | Tạo bridge | `RTM_NEWLINK kind=bridge`, `stp_state=0`, `forward_delay=0`, `mcast_snooping=0`, up | STP bật sẽ chờ 30 s! |
| 2 | Cho phép bridge trong firewall | `iptables -I CR-FORWARD 1 -i br -o br -j ACCEPT` | |
| 3 | Tạo container (song song) | `containers.run(network_mode="none", ...)` → lấy `State.Pid` | image phải có sẵn |
| 4 | Mỗi interface: veth | `RTM_NEWLINK kind=veth peer=tmp`; master=bridge; up | |
| 5 | Đẩy peer vào netns | `IFLA_NET_NS_PID=<pid>` | |
| 6 | Trong netns: rename, IP, up | `NetNS('/proc/<pid>/ns/net')` | |
| 7 | Route tĩnh | `RTM_NEWROUTE` trong netns | |
| 8 | Copy file + flag | `put_archive` | chặn path traversal |
| 9 | Exec post-start | `exec_run` (vd `frrinit.sh restart`) | |
| 10 | IDS mirror | `tc qdisc ingress` + `matchall` + `mirred mirror` | |

Lệnh `ip` tương đương để debug tay: xem docstring `network/linux_bridge.py` và §3.1 bên dưới.

### 3.1 PoC bằng lệnh `ip` (issue #27)

Trước khi đọc code netlink, nên tự tay nối 2 container bằng lệnh `ip` một lần. Script
[`scripts/poc_veth_bridge.sh`](../scripts/poc_veth_bridge.sh) làm toàn bộ các bước dưới đây, in
từng lệnh trước khi chạy, tái hiện lỗi `FORWARD DROP` rồi sửa, và **tự dọn sạch khi thoát**
(`trap`, kể cả khi Ctrl-C). Chạy lại bao nhiêu lần cũng được (idempotent).

```bash
sudo scripts/poc_veth_bridge.sh            # IMAGE=alpine:3.21 mặc định
sudo POC_KEEP=1 scripts/poc_veth_bridge.sh # giữ lại tài nguyên để soi tay; chạy lại để dọn
```

Tên tài nguyên cố ý **nằm ngoài** namespace của orchestrator (`pocbr0`, `pocv0a/b`, `poc-a/b`
thay vì `cb*`/`cv*`/`cr-*`) để không đụng sandbox thật và không bị `crange cleanup` xóa nhầm.

```
  poc-a (eth1 10.99.0.1/24) ── pocv0a ─┐
                                       ├── pocbr0 (bridge, KHÔNG IP, STP tắt)
  poc-b (eth1 10.99.0.2/24) ── pocv0b ─┘
```

**Bước 1 — container không có mạng, lấy PID.** `--network none` → netns của container chỉ có
`lo`. PID trên host là "chìa khóa" vào netns: `/proc/<PID>/ns/net`.

```bash
docker run -d --rm --name poc-a --network none alpine:3.21 sleep infinity
docker run -d --rm --name poc-b --network none alpine:3.21 sleep infinity
PID_A=$(docker inspect -f '{{.State.Pid}}' poc-a)
PID_B=$(docker inspect -f '{{.State.Pid}}' poc-b)
nsenter -t $PID_A -n ip -br link          # chỉ có lo
```

**Bước 2 — bridge thuần L2.** `stp_state 0` + `forward_delay 0`: port chuyển sang `forwarding` ngay
(STP bật thì phải chờ ~30 s). `mcast_snooping 0`: flood multicast để OSPF hello tới được neighbor.
Tắt IPv6 **trước** khi `up` để kernel không kịp gán `fe80::` (xem §9 "IPv6 link-local"); không
gán IPv4 → host không có hiện diện L3 trong segment.

```bash
ip link add pocbr0 type bridge stp_state 0 forward_delay 0 mcast_snooping 0
echo 1 > /proc/sys/net/ipv6/conf/pocbr0/disable_ipv6
ip link set pocbr0 up
```

**Bước 3 — veth pair, đầu host gắn vào bridge.** Đầu peer đặt tên tạm (`poct0a`), không đặt thẳng
`eth1` vì host có thể đã có `eth1` → trùng tên trong host netns.

```bash
ip link add pocv0a type veth peer name poct0a
echo 1 > /proc/sys/net/ipv6/conf/pocv0a/disable_ipv6
ip link set pocv0a master pocbr0 up
# lặp lại cho pocv0b / poct0b
```

**Bước 4 — đẩy peer vào netns container, rename, gán IP, up.** `ip link set ... netns <PID>` chuyển
interface sang netns của process đó; `nsenter -t <PID> -n` chạy lệnh `ip` của host bên trong netns
ấy (container không cần có `iproute2` hay `CAP_NET_ADMIN`). Đổi tên chỉ làm được khi link DOWN —
peer vừa chuyển netns luôn DOWN.

```bash
ip link set poct0a netns $PID_A
nsenter -t $PID_A -n ip link set poct0a name eth1
nsenter -t $PID_A -n ip addr add 10.99.0.1/24 dev eth1
nsenter -t $PID_A -n ip link set eth1 up
# lặp lại cho poct0b -> $PID_B, 10.99.0.2/24
bridge link show master pocbr0          # 2 port, state forwarding
```

**Bước 5 — ping thất bại dù cấu hình đúng.**

```bash
docker exec poc-a ping -c2 -W1 10.99.0.2      # 100% packet loss
```

Nguyên nhân là `br_netfilter` (chi tiết §5): Docker nạp module này và
`net.bridge.bridge-nf-call-iptables = 1`, nên **gói IPv4 đi giữa 2 port của cùng một bridge cũng bị
đưa qua chain `FORWARD`** của iptables (với `-i pocbr0 -o pocbr0`). Docker đặt `-P FORWARD DROP`
và không có rule nào ACCEPT bridge của ta → gói rơi xuống policy DROP. ARP không phải IPv4 nên vẫn
qua (`ip neigh` của `poc-a` có MAC của `poc-b`), chỉ ICMP bị chặn. Bridge không có IP nên đây
**không phải routing** — chỉ là hook netfilter trên đường forward L2. Kiểm chứng:

```bash
lsmod | grep br_netfilter
sysctl net.bridge.bridge-nf-call-iptables     # = 1
iptables -S FORWARD | head -1                 # -P FORWARD DROP
iptables -L FORWARD -n -v | head -1           # bộ đếm "policy DROP N packets" tăng sau khi ping
```

**Bước 6 — sửa.** Cho phép traffic **vào và ra cùng một bridge** trong `DOCKER-USER` (chain Docker
dành cho người dùng, được gọi đầu tiên trong `FORWARD` và Docker không ghi đè):

```bash
iptables -I DOCKER-USER 1 -i pocbr0 -o pocbr0 -j ACCEPT
docker exec poc-a ping -c2 -W1 10.99.0.2      # 0% packet loss
```

Orchestrator làm đúng việc này nhưng gom vào chain riêng `CR-FORWARD` (một rule ACCEPT cho mỗi
bridge `cb*` + đuôi DROP cho mọi traffic khác từ/đến `cb*`) — xem §5 và `network/firewall.py`.
Vì vậy **sandbox thật không có rule `CR-FORWARD` thì ping trong cùng segment cũng fail y như bước 5**.

**Bước 7 — dọn.** Xóa đầu host của veth là đủ (kernel xóa luôn đầu peer); container bị xóa thì
netns mất, peer cũng mất theo.

```bash
iptables -D DOCKER-USER -i pocbr0 -o pocbr0 -j ACCEPT
ip link del pocv0a; ip link del pocv0b; ip link del pocbr0
docker rm -f poc-a poc-b
```

Bảng ánh xạ PoC → code: bước 2 = `LinuxBridgeDriver.create_segment`, bước 3–4 = `attach`
(`IFLA_NET_NS_PID` + `IPRoute(netns=/proc/<pid>/ns/net)` thay cho `nsenter`), bước 6 =
`firewall.allow_bridge`, bước 7 = `delete_link`/`delete_segment` + `firewall.revoke_bridge`.

## 4. IP addressing

- IP do **instructor quyết định trong YAML** (bài học về subnetting); validator kiểm tra IP thuộc
  `subnet` và không trùng trong cùng network.
- **Hai sandbox dùng chung một scenario sẽ có IP giống hệt nhau** — điều này **an toàn** vì mỗi
  sandbox là các miền L2 tách biệt và host không định tuyến giữa chúng (không có IP trên bridge).
  Đây là cách đáp ứng "no IP conflicts" mà không cần cấp phát dải riêng cho từng sinh viên.
- Không dùng DHCP; không có DNS mặc định (scenario muốn DNS thì thêm node dnsmasq).

## 5. Firewall host — vấn đề `br_netfilter` (BẮT BUỘC đọc)

Docker load module `br_netfilter` (sysctl `net.bridge.bridge-nf-call-iptables=1`) và đặt policy
`FORWARD DROP`. Hệ quả: **frame đi qua bất kỳ Linux bridge nào cũng bị đưa qua chain FORWARD của
iptables → bị DROP** → ping giữa 2 container cùng bridge thất bại dù cấu hình đúng.
Thuộc tính per-bridge `nf_call_iptables=0` không tắt được vì sysctl global đang bật (OR).

Giải pháp (`deploy/security/host-isolation.sh` + `orchestrator/network/firewall.py`):

```
iptables -N CR-FORWARD
iptables -I DOCKER-USER 1 -j CR-FORWARD
# mỗi bridge khi tạo (chèn lên đầu):
iptables -I CR-FORWARD 1 -i cb1a2b3c00 -o cb1a2b3c00 -j ACCEPT
# đuôi cố định:
iptables -A CR-FORWARD -i cb+ -j DROP
iptables -A CR-FORWARD -o cb+ -j DROP
iptables -A CR-FORWARD -j RETURN
```

→ Chỉ cho phép traffic **vào và ra cùng một bridge**. Mọi đường khác từ/đến `cb*` bị DROP.
Đây là lớp phòng thủ thứ 2 (lớp 1: không có IP/route trên host).

## 6. Cô lập — các lớp bảo vệ

| Lớp | Cơ chế | Chặn được |
|---|---|---|
| L2 | Bridge riêng mỗi segment mỗi sandbox | ARP/broadcast/MAC giữa sandbox |
| L3 | Bridge không IP, container không eth0, host không route | định tuyến chéo sandbox, ra host, ra Internet |
| Netfilter | `CR-FORWARD` | rò rỉ do cấu hình nhầm, `br_netfilter` |
| Quản trị | Terminal qua `docker exec`, không có mạng quản lý | pivot từ sandbox vào platform |
| Tài nguyên | cgroup: CPU, RAM (no swap), PIDs | DoS host (fork bomb, SYN flood ăn CPU) |
| Kernel | cap_drop ALL + tối thiểu, no-new-privileges, seccomp, AppArmor | container breakout |

Kiểm chứng: `scripts/test_isolation.sh` dựng 2 sandbox **cùng topology (trùng IP)** rồi
ping/nmap/ARP từ A, bắt gói trên bridge của B → phải **0 gói**.

## 7. IDS mirror

```
              ┌──────────── cbXXXXXX01 (lan-b) ────────────┐
   cv..021 ◄──┤ ingress qdisc + matchall + mirred(mirror) ─┼──► cv..061 ──► ids:eth1 (promisc)
   cv..051 ◄──┤ ingress qdisc + matchall + mirred(mirror) ─┘    (KHÔNG gắn vào bridge)
```

- Interface của node IDS **không** gắn vào bridge (chỉ nhận bản sao, không gửi ngược được).
- Mirror ở **ingress của mọi veth host-side** thuộc segment được giám sát → bắt mọi frame đi vào
  bridge (cả 2 chiều hội thoại vì mỗi chiều đi vào bridge qua 1 port).
- Cần module `sch_ingress`, `act_mirred` và `cls_matchall` (setup.sh nạp sẵn); kernel không có
  `cls_matchall` (WSL2 5.15) thì driver dùng `cls_u32` `match u32 0 0` (cũng khớp mọi frame).
- Suricata đọc `af-packet` trên `eth1`; entrypoint chờ `eth1` xuất hiện.

**Chế độ dự phòng hub** (`ORCH_IDS_MIRROR=hub`, cho kernel thiếu `sch_ingress`/`act_mirred` hoặc cả
2 classifier — kernel tự build; `auto` tự chuyển khi `tc` báo không hỗ trợ):

```
              ┌──────── cbXXXXXX01 (lan-b), ageing_time 0 = hub ────────┐
   cv..021 ───┤ port                                                     │
   cv..051 ───┤ port      frame unicast không được học MAC -> flood ──►  ├── cv..061 ──► ids:eth1
              └─────────────────────────────────────────────────────────┘   (port của bridge)
```

- Chỉ cần module `bridge`; mỗi IDS theo dõi 1 segment; IDS là port nên gửi được vào segment của
  chính sandbox đó (đánh đổi — xem `11-deployment.md` §4).

## 8. Giới hạn tài nguyên (cgroup v2 qua Docker)

| DSL | Docker | cgroup v2 |
|---|---|---|
| `resources.cpus: 0.25` | `nano_cpus=250000000` | `cpu.max = 25000 100000` |
| `resources.memory: 128m` | `mem_limit`, `memswap_limit` bằng nhau | `memory.max`, `memory.swap.max=0` |
| `resources.pids: 256` | `pids_limit` | `pids.max` |

Kiểm chứng: `cat /sys/fs/cgroup/system.slice/docker-<id>.scope/memory.max`.

## 9. Các bẫy đã biết

| Bẫy | Triệu chứng | Cách xử lý |
|---|---|---|
| STP bật mặc định | ping chỉ thông sau ~30 s | `stp_state=0`, `forward_delay=0` |
| Multicast snooping | OSPF neighbor không lên (224.0.0.5) | `mcast_snooping=0` |
| Restart container | mất hết `ethN` | `node_action` re-attach |
| Process bind trước khi có interface | Suricata lỗi "no such device" | entrypoint chờ interface |
| `rp_filter` trên router | gói bất đối xứng bị drop | sysctl trong netns router `rp_filter=0` nếu cần |
| MTU | không lỗi (veth mặc định 1500) | giữ nguyên |
| IPv6 link-local trên bridge | host tự có `fe80::` trên `cb*` → có hiện diện L3 trong segment | driver ghi `disable_ipv6=1` cho bridge + veth host trước khi UP |
| WSL2 kernel 5.15 | không có `cls_matchall` | driver tự dùng `cls_u32` (`match u32 0 0`); kernel thiếu cả `act_mirred`/`sch_ingress` thì chế độ hub (`ORCH_IDS_MIRROR=hub`, bridge `ageing_time 0`) — xem `11-deployment.md` §4 |
| Worker chết giữa chừng | veth/bridge mồ côi | `cleanup_orphans` (beat 10 phút) + `make cleanup` |

## 10. Mở rộng (điểm cộng nếu còn thời gian)

- `OvsDriver`: Open vSwitch, VLAN tag per sandbox, port mirror native.
- Node VM (QEMU/KVM): **đã có** cho guest Linux nhỏ — xem §11. Còn mở rộng: guest Windows/desktop + VNC qua guacd.
- Link impairment: `tc netem` (delay/loss) khai báo trong YAML để dạy QoS.

## 11. Node VM nhẹ (QEMU/KVM, `kind: vm`)

Spec 3.3/3.6 cho phép sandbox chứa "lightweight VMs (KVM/QEMU)" bên cạnh container. Cách làm giống
vrnetlab/containerlab: **QEMU chạy bên trong một container** `cyberrange/vm`, nên orchestrator không
cần biết gì mới — container vẫn `network_mode=none`, vẫn được gắn `ethN` vào bridge như mọi node.

```
 bridge cb..01 ── cv..020 ══ veth ══ eth1 ─┐  (netns container vm1: KHÔNG có IP)
                                           │ tc ingress + mirred redirect (2 chiều)
                                      tap1 ─┘
                                        │ virtio-net (MAC 52:54:00:xx:yy:00)
                                  ┌─────┴──────────── QEMU (KVM | TCG) ──┐
                                  │ guest CirrOS: eth0 10.0.2.20/24     │
                                  │ default via 10.0.2.1 (seed NoCloud) │
                                  └─────────────────────────────────────┘
```

| Bước | Ai làm | Chi tiết |
|---|---|---|
| Tạo container | `DockerRuntime` | cap `NET_ADMIN`; device `/dev/net/tun` (+ `/dev/kvm` nếu `ORCH_VM_KVM=1`); RAM = max(`resources.memory`, `vm.memory` + 128m); sysctl tắt IPv6; env `CR_VM_NET` (JSON interface + route), `CR_VM_MEMORY`, `CR_VM_VCPUS`, `CR_VM_ACCEL` |
| Gắn `ethN` | engine/driver | như node thường nhưng `ip_cidr=None` (L2) và **bỏ qua** `add_route` cho node VM |
| Nối `ethN` ↔ `tapN` | `images/vm/entrypoint.sh` | chờ `ethN` xuất hiện, tạo `tapN`, `tc qdisc ingress` + `matchall action mirred egress redirect` hai chiều (không bridge, không promisc; stack của container không thấy gói nào) |
| Cấu hình guest | entrypoint | seed NoCloud (ổ nhãn `cidata`): `meta-data` **JSON** (CirrOS ≥ 0.6 không đọc YAML) + `user-data` là script sh gán IP/route theo MAC tất định |
| Boot | QEMU | boot thẳng kernel/initrd lấy từ đĩa CirrOS lúc build (`patch-guest.sh`), thêm `cr.nodhcp` vào cmdline vì init gốc chạy `dhcpcd -w -t 180` (chờ 3 phút khi không có DHCP server) |
| Console | `vm-console` | `socat` tới `/run/vm/serial.sock`; log boot ở `/run/vm/console.log` và `docker logs` |

Đo trên VM Ubuntu 24.04 (VMware, VT-x lồng), `scripts/test_vm_node.sh`, `vm.memory=128m`:

| Chế độ | `crange up` | Guest trả lời ping | RAM container | Teardown |
|---|---|---|---|---|
| KVM | 1.0 s | 4.2 s | 157 MiB / 256 MiB | 0.9 s |
| TCG (không có `/dev/kvm`) | 0.9 s | 18.6 s | 194 MiB / 256 MiB | 0.9 s |

Bẫy đã gặp: TCG mặc định cấp bộ đệm dịch mã tới 1 GiB → QEMU bị OOM-kill trong cgroup 256 MiB
(exit 137); entrypoint đặt `-accel tcg,tb-size=32`. Ngân sách RAM: VM chỉ tồn tại khi scenario khai
báo `kind: vm`, guest tối đa 512m (validator chặn).
