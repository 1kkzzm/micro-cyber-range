# ADR-0006: Truy cập WireGuard VPN theo phạm vi sandbox (`kind: vpn`)

- Trạng thái: Đề xuất
- Ngày: 2026-11-25 · Người quyết định: C (ACCESS) · Phối hợp: A (NET), B (LAB)

## Bối cảnh

Theo spec 3.6 và issue C14 (#93), sinh viên cần truy cập trực tiếp vào các node bên trong sandbox của mình qua VPN (WireGuard) để dùng công cụ trên máy cá nhân (browser, `curl`, `nmap`, Wireshark).

Thiết kế data-plane hiện tại (ADR-0002, `docs/04-network-design.md`, `docs/08-security.md`) đặt ra 4 ràng buộc cứng:
1. Mọi container sandbox chạy với `network_mode="none"` (không có `eth0`, không NAT Docker, không đường ra host/platform).
2. Host dùng `br_netfilter` + chain `CR-FORWARD` trong `DOCKER-USER`: chỉ cho phép L2 trong cùng một bridge (`-i cbXXXXXXNN -o cbXXXXXXNN -j ACCEPT`) và `DROP` mọi traffic khác đi qua `cb+`.
3. Hai sandbox chạy cùng một scenario dùng **cùng dải IP** (ví dụ `10.0.1.0/24`).
4. Sinh viên có quyền root trong node sandbox và toàn quyền sửa file cấu hình WireGuard phía client (có thể tự đổi `AllowedIPs = 0.0.0.0/0`).

Vì container `network_mode="none"` không thể dùng `docker run -p 51820:51820/udp` thông thường và WireGuard đặt trực tiếp trên host netns sẽ xung đột bảng định tuyến khi hai sandbox trùng subnet, cần một kiến trúc đưa UDP vào đúng netns của sandbox mà vẫn giữ 0% rò rỉ giữa các sandbox và tới host/platform.

## Quyết định

### 1. Node VPN chạy trong netns riêng của từng sandbox (`kind: vpn`)

- Mỗi sandbox cần VPN chạy một container `kind: vpn` với `network_mode="none"`, được `LinuxBridgeDriver` gắn vào các segment nội bộ của sandbox (`eth1`, `eth2`, ...) qua `cb<sid6>NN` như mọi node khác.
- Interface `wg0` (`10.99.0.1/24`, lắng nghe UDP `51820`) nằm **bên trong netns của container VPN**. Mỗi sandbox có cặp khóa WireGuard, peer và bảng định tuyến hoàn toàn độc lập → hai sandbox trùng `10.0.1.0/24` không bao giờ xung đột và không thể nhìn thấy nhau.
- Trong netns VPN bật `net.ipv4.ip_forward=1` (qua `sysctls` lúc tạo container) và áp đặt firewall cục bộ (`FORWARD` policy `DROP`):
  - Chỉ `ACCEPT` gói đi từ `wg0` (nguồn đúng IP tunnel cấp cho client, ví dụ `10.99.0.2/32`) sang interface sandbox `eth1+` với đích thuộc danh sách subnet hợp lệ của sandbox đó (và chiều `ESTABLISHED,RELATED` ngược lại).
  - `DROP` toàn bộ traffic khác từ `wg0` (kể cả khi client sửa `AllowedIPs = 0.0.0.0/0` để nhắm tới IP host hoặc sandbox khác).
  - Áp dụng `POSTROUTING -s <client_tunnel_ip>/32 -o eth1+ -j MASQUERADE` (SNAT): các node đích và router FRR trong sandbox thấy nguồn là IP `10.0.1.x` của node VPN nên luôn định tuyến hồi đáp đúng về node VPN mà không cần thêm static route cho `10.99.0.0/24` trên từng topology (đánh đổi: bên trong sandbox không phân biệt nhiều client VPN khác nhau — chấp nhận được vì mỗi sandbox gắn một chủ sở hữu).

### 2. Đường đưa UDP từ host vào netns VPN (chọn veth transit `/30` + host DNAT)

```
Client (WireGuard)
   │  UDP <host_ip>:<allocated_port>
   ▼
Host netns (iptables PREROUTING DNAT -> <transit_vpn_ip>:51820; CR-VPN: UDP-only)
   │  veth point-to-point cw<sid6> (<transit_host_ip>/30 <-> eth0 <transit_vpn_ip>/30)
   ▼
Container cr-<sid6>-vpn (network_mode=none, netns cô lập)
   ├─ eth0 (<transit_vpn_ip>/30)  ◄── chỉ nhận UDP 51820; netns FORWARD cấm mọi đường tới eth0
   ├─ wg0  (10.99.0.1/24)         ──► FORWARD DROP mặc định; chỉ ACCEPT -> subnet sandbox + MASQUERADE
   └─ eth1 (10.0.1.x/24)          ──► veth cv<sid6>... ──► bridge cb<sid6>00 ──► các node sandbox
```

Cơ chế chặn rò rỉ hai lớp cho veth transit `cw<sid6>`:
- **Phía host (`CR-VPN` trong `DOCKER-USER` / `FORWARD` + `INPUT`)**: chỉ cho phép gói UDP đích `<transit_vpn_ip>:51820` đi vào `cw<sid6>` và gói UDP `ESTABLISHED,RELATED` nguồn `<transit_vpn_ip>:51820` đi ra; `DROP` mọi traffic `NEW` xuất phát từ `cw+` nhắm tới host, `docker0`, Internet hay `cw+` khác. Vì `cw<sid6>` là point-to-point (không gắn vào `cb*`), `CR-FORWARD` vẫn giữ nguyên bất biến cho toàn bộ bridge sandbox.
- **Phía netns VPN**: chain `FORWARD` trong container VPN **không** có rule nào cho phép đi qua `eth0` (cả từ `wg0 -> eth0` lẫn `eth1+ -> eth0`). Do đó, dù sinh viên có root trên một node khác trong sandbox gửi gói tới `<transit_vpn_ip>` hoặc spoof qua tunnel, gói đều bị `DROP` tại netns VPN và tiếp tục bị chặn ở lớp host.

### 3. Hợp đồng đề xuất cho Role A và Role B

#### Role A (`orchestrator`)
- `orchestrator/topology/schema.py`: thêm `NodeKind.VPN = "vpn"` (cho phép tối đa 1 node `vpn` mỗi sandbox; `student_access = False` mặc định hoặc chỉ hiện endpoint tải config).
- `orchestrator/runtime/docker_runtime.py`:
  - `CAPS_BY_KIND[NodeKind.VPN] = ["NET_ADMIN"]` (đủ để tạo `wg0` và nạp `iptables` trong netns; không cần `NET_RAW`, không cần `SYS_MODULE` vì kernel module `wireguard` được nạp sẵn trên host).
  - Bật `sysctls` lúc tạo container tương tự `ROUTER_SYSCTLS`: `net.ipv4.ip_forward="1"`, `net.ipv4.conf.all.rp_filter="2"`, `net.ipv4.conf.default.rp_filter="2"`.
- `orchestrator/naming.py`, `network/`, `engine.py`:
  - Bổ sung prefix transit veth `cw<sid6>` (8 ký tự, `<= 15` ký tự theo `IFNAMSIZ`), gắn label/prefix để `teardown()` và `cleanup_orphans()` tự thu hồi link và rule `CR-VPN`/NAT khi worker sập.
  - Cấp phát/thu hồi UDP port duy nhất theo vòng đời sandbox (ví dụ dải `51820–52999`) và lưu thông tin endpoint vào `SandboxState`.
- `images/vpn/` + `images/build-all.sh`: image Alpine tối giản cài `wireguard-tools` và `iptables` (không chạy SSH/dịch vụ thừa).

#### Role B (`backend`)
- Endpoint `GET /api/v1/sandboxes/{id}/vpn-config` (bảo vệ bởi `get_sandbox_for_user()`, chỉ owner/staff hợp lệ):
  - Trả về file `.conf` mẫu cho client (`AllowedIPs` giới hạn đúng các subnet của sandbox) kèm header bắt buộc **`Cache-Control: no-store, no-cache, must-revalidate`** và `Pragma: no-cache` để tránh proxy/trình duyệt lưu private key.
  - Không ghi private key vào log ứng dụng hoặc access log; ghi `audit_logs` sự kiện cấp/thu hồi cấu hình VPN.
- Vòng đời `reset` / `teardown` / `delete`:
  - Thu hồi peer (`wg set wg0 peer <client_pubkey> remove`) hoặc xoay cặp khóa mới, gỡ rule DNAT + `cw<sid6>` và trả UDP port về pool.
- Đồng bộ `SandboxNode` / API `topology`: trả metadata nhận diện node `vpn` để frontend hiển thị nút tải `.conf` trên giao diện lab.

## Phương án đã cân nhắc

1. **Veth transit `/30` (`cw<sid6>`) + DNAT UDP-only trên host (ĐÃ CHỌN)**
   - *Ưu điểm*: Giữ nguyên WireGuard chạy hoàn toàn trong kernel (`wireguard.ko`), độ trễ thấp (~0,5 ms ở spike nội bộ), hỗ trợ client roaming tự nhiên theo cơ chế UDP của WireGuard, không cần daemon user-space chạy nền cho từng sandbox.
   - *Nhược điểm*: Thêm một veth point-to-point và 2 rule iptables (`PREROUTING` DNAT + `CR-VPN`) mỗi sandbox có VPN; cần `teardown`/`cleanup_orphans` dọn sạch.
2. **User-space UDP relay (`socat` / daemon `setns` qua Unix socket)**
   - *Ưu điểm*: Container VPN giữ `network_mode="none"` thuần túy không có bất kỳ veth nào nối tới host netns, không cần DNAT trên host.
   - *Nhược điểm*: Mỗi gói VPN phải copy qua user-space (tốn CPU khi truyền dữ liệu hoặc quét cổng), phải quản lý vòng đời tiến trình relay theo từng sandbox và xử lý phức tạp khi IP/port nguồn của client thay đổi (roaming). Giữ làm phương án dự phòng nếu môi trường triển khai cấm sửa NAT/iptables trên host.
3. **Chạy WireGuard trực tiếp trong host netns**
   - *Loại bỏ*: Host phải gắn IP/route vào các bridge `cb*`, phá vỡ nguyên tắc bridge không IP của ADR-0002 và không thể định tuyến hai sandbox trùng subnet `10.0.1.0/24` đồng thời mà không cấu hình VRF phức tạp dễ rò rỉ.

## Kết quả kiểm chứng Spike UDP trên VM (C14 #93)

Đã thực thi spike bằng `ip netns` cô lập trên `cyberrange-vm` (kernel `6.8.0-149-generic`, module `wireguard` đã nạp), log đầy đủ đã lọc khóa lưu tại `/home/dev/c-tools/data/spike_c14_wireguard.txt`:

- **Mô hình kiểm thử**:
  - Bridge tạm `wgt-br` (`172.30.99.1/24`) nối 3 namespace chính: `wg-sba` (`172.30.99.10/24`, đại diện VPN sandbox A), `wg-sbb` (`172.30.99.20/24`, đại diện VPN sandbox B), `wg-cli` (`172.30.99.30/24`, đại diện máy khách sinh viên).
  - Hai namespace node đích `wg-node-a` và `wg-node-b` nối vào `sb-eth1` của `wg-sba` và `wg-sbb` đều mang **IP trùng nhau `10.0.1.10/24`** (MAC khác nhau: `a6:fe:da:67:27:82` vs `ba:81:06:79:ed:dc`).
- **Kết quả quan sát thực tế**:
  1. **Handshake & kết nối hợp lệ**: `wg show` trên cả `wg-sba` và `wg-cli` ghi nhận `latest handshake: 3 seconds ago`, `transfer: 692 B received, 604 B sent` (server). `wg-cli` ping `10.0.1.10` qua `wg0` (`10.99.0.2/24` → `172.30.99.10:51820`) đạt **4/4 gói (0% packet loss, rtt min/avg/max = 0.382/0.477/0.609 ms)**. `ip neigh show dev sb-eth1` trên `wg-sba` xác nhận `10.0.1.10 lladdr a6:fe:da:67:27:82 REACHABLE` (đúng `wg-node-a`), bộ đếm `iptables -L FORWARD -v -n` trên `wg-sba` tăng đúng `4 pkts / 336 bytes` chiều đi và chiều về.
  2. **Kiểm chứng chống leo thang từ client (`AllowedIPs = 0.0.0.0/0`)**: Đổi cấu hình peer trên `wg-cli` thành `allowed-ips 0.0.0.0/0` và ép route `172.30.99.20/32` (sandbox B) cùng `172.30.99.1/32` (host) đi qua `wg0` (giữ endpoint `172.30.99.10/32` qua `eth0`). Kết quả `ping -c 3 -W 1 172.30.99.20` và `ping -c 3 -W 1 172.30.99.1` đều **100% packet loss (`exit_code=1`)**; bộ đếm rule `-A FORWARD -i wg0 -j DROP` trong `wg-sba` tăng từ `0` lên **`6 pkts / 504 bytes`**, chứng minh giới hạn truy cập được thực thi ở phía server netns bất kể client tự mở rộng `AllowedIPs`.
  3. **Dọn dẹp sau spike**: Xóa toàn bộ `ip netns`, veth/bridge tạm và rule `DOCKER-USER` cho `wgt-br`; kiểm tra `ip netns list`, `ip -o link | grep -E 'wgt|wg-'` và `iptables -S DOCKER-USER | grep wgt-br` đều trống (0 tài nguyên mồ côi).

## Hệ quả (tốt / xấu)

- `+` Cô lập hoàn toàn các sandbox trùng subnet (`10.0.1.0/24`), không gắn IP lên bridge `cb*` và không làm thay đổi mô hình `CR-FORWARD` hiện tại của Role A.
- `+` Giới hạn đích truy cập thực thi ở firewall trong netns server (`wg-sba`), vô hiệu hóa việc client tự sửa `AllowedIPs = 0.0.0.0/0`.
- `+` Tách biệt vòng đời port/key/veth theo từng sandbox, dễ thu hồi khi reset hoặc teardown.
- `−` Orchestrator cần quản lý thêm pool UDP port, veth transit `cw<sid6>` và chain `CR-VPN`/NAT trong `teardown()` và `cleanup_orphans()`.
- `−` Một máy sinh viên không thể bật đồng thời hai file `.conf` của hai sandbox có cùng `AllowedIPs` (`10.0.1.0/24`) nếu không tách routing/netns ở phía client.
