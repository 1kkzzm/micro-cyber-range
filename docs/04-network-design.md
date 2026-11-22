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

Lệnh `ip` tương đương để debug tay: xem docstring `network/linux_bridge.py`.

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
- Cần module `sch_ingress`, `cls_matchall`, `act_mirred` (setup.sh nạp sẵn).
- Suricata đọc `af-packet` trên `eth1`; entrypoint chờ `eth1` xuất hiện.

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
| WSL2 kernel | thiếu `act_mirred`/`cls_matchall` | dùng VM Ubuntu (xem `11-deployment.md`) |
| Worker chết giữa chừng | veth/bridge mồ côi | `cleanup_orphans` (beat 10 phút) + `make cleanup` |

## 10. Mở rộng (điểm cộng nếu còn thời gian)

- `OvsDriver`: Open vSwitch, VLAN tag per sandbox, port mirror native.
- Node VM (QEMU/KVM) cho Windows/desktop: tap interface gắn vào cùng bridge.
- Link impairment: `tc netem` (delay/loss) khai báo trong YAML để dạy QoS.
