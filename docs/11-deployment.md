# 11 — Triển khai & vận hành (Admin Manual)

## 1. Yêu cầu

| Hạng mục | Tối thiểu | Khuyến nghị |
|---|---|---|
| OS | Ubuntu 22.04 LTS 64-bit | Ubuntu 24.04 LTS (native hoặc VM) |
| CPU | 4 nhân | 4 nhân / 8 luồng, bật VT-x/AMD-V |
| RAM | 8 GB | 16 GB |
| Disk | 20 GB trống | 40 GB SSD |
| Docker | 24.0 | mới nhất |
| Compose | 2.20 | mới nhất |
| Kernel | cgroup v2, module `bridge veth br_netfilter sch_ingress cls_matchall act_mirred` | |

## 2. Cài đặt 1 lệnh

```bash
git clone <repo> micro-cyber-range && cd micro-cyber-range
./setup.sh --managed
```

`setup.sh` thực hiện:
1. Kiểm tra OS, Docker ≥ 24, Compose ≥ 2.20, cgroup v2, KVM, RAM. **Máy Ubuntu sạch chưa có Docker:**
   tự cài `docker.io docker-compose-v2 docker-buildx` từ kho apt của Ubuntu, thêm user vào group
   `docker` rồi tự chạy lại trong group đó bằng `sg docker` (không cần đăng xuất).
2. `sudo deploy/security/host-isolation.sh`: nạp kernel module, tạo chain `CR-FORWARD`; cài AppArmor
   profile vào `/etc/apparmor.d/` và nạp (tự nạp lại sau reboot).
3. Sinh `.env` với secret ngẫu nhiên (`openssl rand -hex 32`) + mật khẩu admin.
4. Build các image node của cấu hình đã chọn, từng image một (timeout `CR_BUILD_TIMEOUT`=900 s, thử lại 1 lần).
   Nếu build image bắt buộc thất bại khi dùng `--managed`, setup dừng và dẫn đến log `/tmp/cr-build-<image>.log`.
5. Pull/build image service.
6. `docker compose up -d` (container `api` tự chạy `alembic upgrade head`), chờ `/api/v1/health`
   tối đa 180 s (lỗi → in `compose ps` + log api/web rồi dừng), thử đăng nhập admin.
7. Seed tài khoản và bài mẫu khi `CR_SEED_DEMO=1`.
8. In URL + tài khoản admin.

`./setup.sh --managed` cài cấu hình web mặc định với 6 image node `router`, `host`, `server`, `traffic`, `ids` và `attacker`. Lệnh dừng nếu một trong các image chưa build được. Tùy chọn khác gồm `--no-build` khi đã build, `--dev` để dùng `docker-compose.dev.yml`, và `--no-install` khi Docker đã sẵn sàng. Chạy lại `setup.sh` giữ nguyên secret trong `.env`.

Các bài mẫu đi cùng image backend. Khi sửa file mẫu cho bản triển khai, build lại image backend.
Chế độ `--dev` đọc topology trực tiếp từ checkout để thử thay đổi trong lúc phát triển.

Trên Linux bridge, `CR_SEED_DEMO=1 ./setup.sh --managed --gui` build thêm image desktop, sinh secret riêng cho Guacamole nếu chưa có và đợi guacd healthy. Seed giao bài **Managed Guacamole protocols** cho các tài khoản student demo. Mở lab và chọn node `vnc`, `ssh` hoặc `rdp` để kiểm từng giao thức. Dùng `docker compose --profile gui` khi vận hành cả stack GUI.

Thêm [bài VM nhẹ](../topologies/examples/vm-node.yaml) với `CR_VM_ENABLED=1 CR_SEED_DEMO=1 ./setup.sh --managed --gui`.
Installer build và nạp image `cyberrange/vm` vào daemon lab. Trong bài VM, chọn `vm1` rồi bấm **Shell**
để mở serial console của CirrOS. Chờ dấu nhắc đăng nhập của guest. **Restart** giữ đĩa guest trong
cùng node. **Reset** cấp lại sandbox từ image. Guest x86_64 dùng TCG trên ARM hoặc khi KVM không dùng được.

Payload Metasploit (D16) là image tùy chọn nặng ~3.6 GB. Build và nạp cùng lúc khi cài:

```bash
CR_MSF_ENABLED=1 CR_SEED_DEMO=1 ./setup.sh --managed
# hoặc trên stack đã cài:
./images/build-all.sh attacker-msf
# nếu dùng daemon lab riêng (thay đường dẫn bằng CR_LAB_DOCKER_SOCKET trong .env):
docker save cyberrange/attacker-msf:latest | sudo docker -H unix:///run/cyberrange-labs.sock load
```

`setup.sh` ghi `CR_MSF_ENABLED=1` vào `.env`, build `cyberrange/attacker-msf`, nạp sang daemon lab và
seed thêm bài **Metasploit SSH Login Scanner**. Khi biến này tắt, publish topology dùng image msf trả
HTTP 422 và bài không được seed; các bài khác không đổi. Lượt build đầu phải kéo base image ~3.6 GB;
nếu mạng chậm, tăng `CR_BUILD_TIMEOUT` (mặc định 900 giây). UAT managed cho campaign nằm ở
`scripts/e2e_managed_adversary.py` (xem [09-testing-benchmarks](09-testing-benchmarks.md)).

Đã kiểm thử `git clone && ./setup.sh` trên VM Ubuntu **22.04.5** (kernel 5.15) và **24.04.5** (kernel
6.8) sạch (6 GB RAM, 4 vCPU): lần đầu mất 27 phút (22.04) và 47 phút (24.04, 1 image phải thử lại),
phần lớn là build image; API healthy + đăng nhập admin OK.

Ngày 08/12/2026, `CR_SEED_DEMO=1 ./setup.sh --managed` chạy trong 231 giây trên VMware với ảnh Ubuntu 24.04.5 LTS mới, 4 vCPU, 8 GB RAM và ổ 32 GB. Script tự cài Docker Engine 29.1.3 và Compose 2.40.3, nạp AppArmor và chạy migration PostgreSQL. Admin và student đăng nhập được, student thấy 6 bài mẫu. Lab 3 node provision trong 0,60 giây, ping qua router không mất gói và teardown dọn container, bridge, veth. Máy ảo thử nghiệm dùng Docker và không có `/dev/kvm`.

Trên cùng máy ảo, lab 4 node import từ ZIP xác nhận FRR học subnet ở đầu bên kia bằng RIPv2 và hai host ping được qua lại. Chạy lại `setup.sh --managed --no-build` với seed bật giữ nguyên `.env` và mật khẩu demo.

Kiểm lại bản `db802f6` với checkout tạo bằng `umask 077` và PostgreSQL trống trên VM Ubuntu 24.04.5 đã có Docker. Lệnh `CR_SEED_DEMO=1 ./setup.sh --managed --gui` hoàn tất trong **38 giây** với cache image. Admin, instructor và student đăng nhập được. Student thấy bảy bài đã giao, cấp lab ba node trong **0,59 giây**, ping qua router và dọn hết container khi kết thúc. File topology trên host vẫn có quyền `0600`, và user mặc định của image backend kiểm được topology OSPF cùng các file cấu hình đi kèm.

Trên VPS, cấp lab OSPF qua HTTPS trong **3,28 giây**. File FRR cài vào cả ba router có SHA-256 trùng với file nguồn trong image worker. Đã dọn sandbox và tài khoản thử, API báo sẵn sàng.

Bản `009564a` cài lạnh trong **6 phút 19 giây** với GUI và VM trên Ubuntu 24.04.5 chưa có Docker.
Đã kiểm ba vai trò, mười bài được giao, Shell, VNC, serial QEMU và chạy lại bằng `--no-build`.
[Biên bản cài đặt](09-testing-benchmarks.md#524-cài-một-lệnh-từ-ubuntu-sạch-với-gui-và-vm)

### Preview giao diện khi review PR

Tạo nhánh `ui/<tên-thay-đổi>` từ `deploy/vps` và mở PR về `deploy/vps`.
Job **Test and package UI** kiểm kiểu API, lint, Vitest và chạy bản build qua Vite
trước khi tải gói **ui-preview** lên Actions. Push lên nhánh `ui/**` cũng chạy
workflow khi frontend hoặc hợp đồng API thay đổi.

Để chỉnh và xem ngay, chạy trong thư mục `frontend` trên máy có Node 22.
Đặt `VITE_API_TARGET` thành URL của stack managed thử nghiệm. Ví dụ với stack
chạy cục bộ cổng 8080:

```bash
npm ci
VITE_API_TARGET=http://127.0.0.1:8080 npm run dev
```

Để thử đúng build trên Actions, tải artifact `ui-preview-<lượt-chạy>` và
giải nén nội dung vào `frontend/dist`. Chạy
`VITE_API_TARGET=http://127.0.0.1:8080 npm run preview` rồi mở
`http://localhost:4173`. Trong PowerShell, dùng
`$env:VITE_API_TARGET = 'http://127.0.0.1:8080'` trước lệnh npm tương ứng.

Sau khi đã review, quản trị viên VPS cập nhật checkout đến commit đã chọn, chạy
`docker compose build web` rồi `docker compose up -d --no-deps web`.
Kiểm tra `/api/v1/health/ready` và mở lại trang đăng nhập qua HTTPS.

## 3. Vận hành thường ngày

| Việc | Lệnh |
|---|---|
| Xem log | `docker compose logs -f api worker` |
| Dừng / chạy lại | `docker compose down` / `docker compose up -d` |
| Cập nhật code | `git pull && ./setup.sh --no-build && docker compose up -d --build` |
| Dọn tài nguyên sandbox mồ côi | `make cleanup` (hoặc nút Cleanup ở `/admin/system`) |
| Sao lưu DB | `docker compose exec postgres pg_dump -U cyberrange cyberrange > backup.sql` |
| Khôi phục DB | `cat backup.sql \| docker compose exec -T postgres psql -U cyberrange cyberrange` |
| Reset toàn bộ | `docker compose down -v && make cleanup && ./setup.sh` |
| Đổi cổng web | `CR_HTTP_PORT=9000` trong `.env` |
| Giới hạn số sandbox | `CR_MAX_ACTIVE_SANDBOXES_TOTAL` trong `.env` (16 GB RAM → 4) |

Sau khi nâng cấp mật khẩu lên Argon2id, khi quay lui giữ bản backend có thể đọc cả bcrypt lẫn
Argon2id. Trên VPS, image `cyberrange/backend:mcr-argon2-rollback` được build từ commit tương thích
`b85068b` và đã kiểm tra với cả hai định dạng.

### Daemon riêng có ánh xạ UID cho lab

Trên Ubuntu dùng `CR_NETWORK_DRIVER=linux-bridge`, có thể đặt các node lab vào daemon riêng với
`userns-remap`. Worker và Docker proxy dùng cùng socket, còn Compose tiếp tục triển khai API,
PostgreSQL, Redis và gateway trên daemon chính. Daemon lab dùng bridge `cr-lab0`, không bật NAT
hay rule iptables của Docker. Kiểm tra `198.19.255.0/29` và tên `cr-lab0` chưa được dùng trước khi cài.
Nếu subnet trùng mạng hiện hữu, đặt `CR_LAB_BRIDGE_ADDRESS` qua `systemctl edit cyberrange-labs`.

Kết thúc các sandbox đang chạy trước khi chuyển socket. Cài hai unit systemd và nạp các image của
chế độ managed từ daemon chính sau khi build.

```bash
sudo install -m 0644 deploy/security/cyberrange-labs.{service,socket} /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now cyberrange-labs.socket cyberrange-labs.service
docker save cyberrange/{host,router,server,traffic,ids}:latest \
  | sudo docker -H unix:///run/cyberrange-labs.sock load
```

Nạp thêm `cyberrange/desktop:latest` hoặc `cyberrange/vpn:latest` khi dùng các tính năng tương ứng.
Đặt `CR_LAB_DOCKER_SOCKET=/run/cyberrange-labs.sock` trong `.env`, chạy
`docker compose build platform-metrics`, rồi chạy
`docker compose up -d --no-deps platform-metrics docker-proxy worker`. Kiểm tra `/api/v1/health/ready`
rồi tạo lab mới. Trang System nhận số RAM của nền tảng qua proxy socket Unix `platform-metrics`.
`setup.sh` kiểm tra daemon được chọn qua `CR_LAB_DOCKER_SOCKET` trước khi build hoặc khởi động
dịch vụ. Nếu đã nạp profile `cyberrange-node`, daemon phải báo hỗ trợ AppArmor.
`./setup.sh --managed --gui` tự chuyển các image managed vừa build lên daemon lab. Với image
WireGuard build riêng, chạy `docker save` và `load` như khi cài đặt lần đầu.

Với CLI bảo trì cần `sudo`, truyền socket bằng `sudo env DOCKER_HOST=unix:///run/cyberrange-labs.sock`
khi chạy `crange` hoặc script gọi Docker trực tiếp. Để quay về daemon chính, kết thúc sandbox, bỏ biến
`CR_LAB_DOCKER_SOCKET` và tạo lại worker cùng Docker proxy trước khi chạy
`sudo systemctl disable --now cyberrange-labs.service cyberrange-labs.socket`.

## 4. Ghi chú theo môi trường

### VMware Workstation / VirtualBox (khuyến nghị cho máy Windows/macOS)
- Cấp ≥ 4 vCPU, 8 GB RAM. Bật "Virtualize Intel VT-x/EPT" nếu cần KVM lồng cho node `kind: vm`
  (tương đương dòng `vhv.enable = "TRUE"` trong file `.vmx`, phải tắt VM trước khi sửa). Chỉ được khi
  VMware chạy monitor riêng (`vmware.log` có `Monitor Mode: CPL0`); nếu Windows bật Hyper-V/VBS thì
  VMware chạy trên Hyper-V và không có VT-x lồng → node VM tự chạy TCG (chậm hơn ~4–5 lần).
  `setup.sh` ghi `ORCH_VM_KVM=1|0` vào `.env` theo `/dev/kvm` của host.
- Mạng NAT là đủ; truy cập UI từ máy thật qua port-forward 8080 hoặc mạng Host-only.

### WSL2
- Bật systemd: `/etc/wsl.conf` → `[boot] systemd=true`, rồi `wsl --shutdown` trên Windows. Cài Docker
  Engine **bên trong** Ubuntu WSL (để `setup.sh` tự cài), **không** dùng Docker Desktop integration:
  Docker Desktop chạy daemon trong VM riêng nên worker không thấy PID/netns của container.
  `setup.sh` dừng với thông báo rõ nếu thiếu systemd hoặc gặp Docker Desktop.
- Kernel WSL2 chính thức (`config-wsl` của `microsoft/WSL2-Linux-Kernel`, đối chiếu 02/12/2026):

  | Kernel WSL2 | bridge / veth | `sch_ingress` | `act_mirred` | `cls_matchall` | `cls_u32` | Kết quả |
  |---|---|---|---|---|---|---|
  | 5.15.y | `=y` / `=y` | `=y` | `=y` | **không có** | `=y` | `tc` bằng **u32** |
  | 6.6.y | `=m` / `=y` | `=m` | `=m` | `=m` | `=m` | `tc` bằng matchall |

  Bản 5.15 build thẳng tính năng vào kernel (`=y`) nên `modprobe` có thể báo lỗi dù tính năng có sẵn.
  `setup.sh` vì vậy **thử thật** trong 1 netns tạm: tạo bridge, veth, `tc qdisc ingress` + filter
  `matchall` (không có thì `u32 match u32 0 0` — khớp mọi frame) + `mirred`, rồi ghi `.env`:

  | Kết quả thử | `ORCH_IDS_MIRROR` | IDS nhận traffic bằng |
  |---|---|---|
  | có `sch_ingress`, `act_mirred` và `cls_matchall` hoặc `cls_u32` | `tc` | `tc mirred` từ veth của từng node (như Ubuntu native); driver tự chọn matchall, thiếu thì u32 |
  | thiếu `sch_ingress`/`act_mirred`, hoặc thiếu cả 2 classifier | `hub` | **chế độ dự phòng hub** (dưới đây) — `setup.sh` in cảnh báo |
  | thiếu `bridge`/`veth` | — | `setup.sh` dừng: driver `linux-bridge` không chạy được |

  Như vậy với kernel WSL2 chính thức, IDS dùng `tc` (không phải hub); hub dành cho kernel tự build
  thiếu module.

- **Chế độ hub** (`orchestrator/network/linux_bridge.py`, `_hub_mirror`): đặt bridge của segment được
  giám sát thành hub (`ip link set <br> type bridge ageing_time 0` → bridge không học MAC, flood mọi
  frame ra mọi port) và gắn veth của IDS vào bridge đó. Chỉ cần module `bridge`. Hạn chế so với `tc`:
  - mỗi IDS chỉ theo dõi được **1 segment** (segment đầu tiên trong `monitoring.ids.networks`; cả 3
    scenario hiện có đều chỉ giám sát 1 segment);
  - IDS là 1 port của bridge nên về kỹ thuật gửi được frame vào segment đó (`tc` thì không). Chỉ ảnh
    hưởng segment trong **chính sandbox** đó, không phá cô lập giữa các sandbox hay với host; IDS đặt
    `student_access: false`, interface không có IP;
  - segment bị flood unicast (mọi node nhận rồi bỏ frame không phải của mình) — không đáng kể với ≤ 10 node.
- `ORCH_IDS_MIRROR=auto` (mặc định khi không chạy `setup.sh`): thử `tc`, kernel báo không hỗ trợ thì
  chuyển sang hub và ghi `WARNING IDS: kernel không hỗ trợ tc mirred ... -> dùng chế độ hub` vào log worker
  (`docker compose logs worker`). Xem chế độ đang dùng: `grep ORCH_IDS_MIRROR .env`.
- Không có `br_netfilter`: `setup.sh` chỉ cảnh báo. Cô lập giữa các sandbox vẫn giữ vì mỗi segment là
  1 bridge riêng không có IP trên host; chỉ là iptables không thấy traffic bên trong bridge.
- Kiểm chứng: `pytest orchestrator/tests -m privileged -k ids_receives` chạy 3 cách (`tc` matchall,
  `tc` u32 như kernel WSL2 5.15, `hub`) và kiểm IDS nhận được traffic unicast giữa 2 node khác. Đối chứng âm: cùng topology, trả
  `ageing_time` về mặc định thì IDS nhận 0 gói (đo trên VPS Ubuntu 24.04.5 ARM64, kernel 7.0.0-1017-oracle, 02/12/2026).
- Dev frontend/backend trên WSL vẫn được với `CR_NETWORK_DRIVER=docker` (xem mục driver `docker` bên dưới).

### Docker Desktop (Windows/macOS)
- **Không hỗ trợ** driver `linux-bridge` (Docker chạy trong VM ẩn; worker không thấy netns thật).
  Chỉ dùng để dev UI/API với `CR_NETWORK_DRIVER=docker`.

### Driver mạng `docker` (`CR_NETWORK_DRIVER=docker`) — chỉ để dev
Fallback cho máy không có quyền netlink/netns (Docker Desktop, WSL2 dùng Docker Desktop): mỗi
network trong YAML thành **1 Docker network `internal: true`**, interface gắn bằng
`docker network connect --ip`. Code: `orchestrator/network/docker_net.py`.

Bật:

```bash
# trong .env (compose truyền vào api/worker)
CR_NETWORK_DRIVER=docker
CR_DOCKER_NET_DRIVER=macvlan        # mặc định; hoặc bridge (xem hạn chế)
# hoặc chạy CLI trực tiếp
CR_NETWORK_DRIVER=docker crange up topologies/examples/3-node-ping.yaml --id demo0001
crange exec demo0001 h1 -- ping -c3 10.0.2.10
CR_NETWORK_DRIVER=docker crange down demo0001
docker network ls --filter label=cyberrange.managed=true    # phải rỗng sau khi down
```

(`ORCH_NETWORK_DRIVER` — tên biến cũ — vẫn được đọc nếu không đặt `CR_NETWORK_DRIVER`.)
Driver này không cần root/netlink, chỉ cần quyền gọi Docker API.

Cách hoạt động (đã kiểm chứng trên Docker 29.1, Ubuntu 24.04):

| Bước | Lệnh Docker tương đương |
|---|---|
| Tạo segment | `docker network create -d macvlan --internal --subnet <subnet YAML> --label cyberrange.managed=true --label cyberrange.sandbox=<uuid> cb<sid6><idx>` (không chỉ định gateway) |
| Gắn interface | `docker network disconnect none <ctr>` (lần đầu) → `docker network connect --ip <ip> --driver-opt com.docker.network.endpoint.ifname=ethN <net> <ctr>` |
| Route tĩnh | `docker exec --privileged -u 0 <ctr> ip route replace <dst> via <gw>` |
| Teardown | xóa container → `docker network rm` (Docker tự dọn endpoint và dummy interface `dm-*`) |

Vì sao mặc định là **macvlan** chứ không phải bridge: với Docker network `bridge` + `internal`,
Docker thêm chain `DOCKER-INTERNAL` (`-i <br> ! -d <subnet> -j DROP`). Host lại bật `br_netfilter`
(xem `04-network-design.md` §5) nên gói **định tuyến** h1 → r1 (đích 10.0.2.10, khác subnet
10.0.1.0/24) khi đi qua bridge bị DROP → 3-node-ping **không** ping xuyên router được (đã thử:
`h1 → r1` thông, `h1 → h2` mất 100%, bộ đếm DROP của `DOCKER-INTERNAL` tăng). macvlan (`--internal`
→ parent là dummy interface `dm-*` do Docker tạo) chuyển frame giữa các endpoint ngay trong
driver, không qua bridge/netfilter; host cũng không nói chuyện được với endpoint macvlan.

Hạn chế (vì vậy **không dùng cho demo chấm điểm**):

| Hạn chế | Chi tiết |
|---|---|
| Không có IDS mirror | `mirror_to` báo `NetworkError`; interface IDS (`bridge=None`) cũng báo lỗi → topology có `monitoring.ids` phải dùng `linux-bridge` |
| 2 sandbox cùng topology không chạy song song | Docker không cho 2 network có subnet chồng lấn → sandbox thứ 2 lỗi `NetworkError` nêu rõ network/sandbox đang chiếm subnet, rollback sạch phần của nó. `linux-bridge` không có hạn chế này |
| Cần Docker ≥ 28 | Tên `ethN` theo YAML nhờ `com.docker.network.endpoint.ifname` (Docker 28+); Docker cũ tự đặt `eth0, eth1…` theo thứ tự connect. Network `internal` trên Docker cũ có thể giữ `.1` làm gateway → router dùng `.1` bị lỗi "đã bị chiếm" |
| Route qua `docker exec --privileged` | Chỉ process `ip` ngắn hạn đó có full capability (container vẫn `cap_drop ALL` + `no-new-privileges`); image phải có lệnh `ip` (busybox/iproute2) |
| Docker luôn cấp IP | Interface không có `ip` trong YAML: driver xóa IP Docker cấp bằng `ip addr flush`. Network không khai báo `subnet`: tạo ở lần gắn đầu tiên, subnet suy ra từ IP/prefix của interface đó |
| Không có firewall `CR-FORWARD` | Cô lập dựa vào `internal: true` + macvlan (không NAT, không default route, host không chạm được endpoint); không có lớp `CR-FORWARD` thứ 2 như `linux-bridge` |
| `CR_DOCKER_NET_DRIVER=bridge` | Chỉ để thử khi môi trường không có macvlan: topology **1 subnet** chạy được; định tuyến giữa subnet bị `DOCKER-INTERNAL` chặn nếu `br_netfilter` bật. Bridge do Docker đặt tên `br-*` (không đặt `cb*` để tránh rule `CR-FORWARD -i cb+ -j DROP`), `inhibit_ipv4` để host không có IPv4 trên bridge |
| Bảng `crange up` | Cột interface vẫn in tên veth `cv…` theo quy ước, nhưng với driver này không có veth host-side tương ứng |
| Docker Desktop | Mới kiểm chứng trên Docker Engine 29 (Linux). Tài liệu Docker ghi macvlan "không hỗ trợ" trên Docker Desktop (ý là không ra được LAN thật); network `--internal` chỉ cần nói chuyện giữa các container nên nhiều khả năng chạy, nhưng **chưa thử** — nếu lỗi, đặt `CR_DOCKER_NET_DRIVER=bridge` và dùng topology 1 subnet |

## 5. Xử lý sự cố

| Triệu chứng | Nguyên nhân thường gặp | Cách xử lý |
|---|---|---|
| Ping trong cùng segment không thông | thiếu chain `CR-FORWARD` / rule ACCEPT của bridge | `sudo iptables -S CR-FORWARD`; chạy lại `host-isolation.sh` |
| Ping chỉ thông sau ~30 s | STP bật trên bridge | kiểm tra `ip -d link show cb...` → `stp_state 0` |
| OSPF không lên neighbor | multicast snooping / thiếu `ip ospf network point-to-point` | `mcast_snooping 0`; xem `vtysh -c 'show ip ospf interface'` |
| Sandbox kẹt `provisioning` | container `worker` đã chết nên không có Celery/Beat nhận job (UI hiện `Provisioning …`, `/admin/system` không có snapshot) | `docker compose ps -a`; `docker compose logs --tail 100 worker`; tạo lại worker: `docker compose up -d --no-deps --force-recreate worker`. `setup.sh` đã kiểm tra worker ở trạng thái `running` sau khi cài |
| `permission denied` netlink | worker không chạy root/thiếu cap | kiểm tra `user: root`, `cap_add`, `network_mode: host` trong compose |
| Suricata không có alert | module `act_mirred` thiếu / IDS chưa thấy `eth1` | `lsmod \| grep mirred`; `docker logs cr-...-ids` |
| Terminal không kết nối | WS bị proxy buffer / ticket hết hạn | kiểm tra `deploy/nginx/nginx.conf` mục `/ws/`; lấy ticket mới |
| API 501 | endpoint chưa hiện thực | xem `docs/07` cột Trạng thái |
| `✘ Cần quyền sudo` dù user có `NOPASSWD` | bản cũ dùng `sudo -v` (đòi mật khẩu nếu *bất kỳ* rule sudoers nào cần) | dùng bản `setup.sh` mới (`sudo true`); hoặc chạy trong terminal để nhập mật khẩu |
| `permission denied ... docker.sock` | user chưa vào group `docker` | `setup.sh` tự `usermod -aG docker` + `sg docker`; chạy tay: đăng xuất/đăng nhập lại hoặc `newgrp docker` |
| Node `kind: vm` boot chậm / `docker logs` báo `Guest chạy bằng TCG` | Host ARM, KVM đang tắt hoặc daemon lab không dùng được `/dev/kvm` | Trên host x86_64, kiểm VT-x lồng (§4 VMware) và cấu hình KVM của daemon lab |
| `cyberrange/waf build lỗi` | tag `owasp/modsecurity-crs:4-nginx-alpine` không còn trên Docker Hub | chỉ scenario có node `waf` bị ảnh hưởng; xem `/tmp/cr-build-waf.log` (image do nhóm SEC phụ trách) |
| Bước build đứng rất lâu không tiến triển | `apk`/`apt` treo khi mirror đứt giữa chừng | `setup.sh` tự hủy sau `CR_BUILD_TIMEOUT` (900 s) và thử lại; mạng chậm thì tăng biến này |
| Sau reboot, mọi sandbox lỗi `unable to apply apparmor profile` | profile chỉ nạp vào kernel, chưa cài vào `/etc/apparmor.d` (bản `setup.sh` cũ) | chạy lại `./setup.sh --no-build`, hoặc `sudo install -m644 deploy/security/apparmor/cyberrange-node /etc/apparmor.d/ && sudo apparmor_parser -r /etc/apparmor.d/cyberrange-node` |
| Xóa sandbox mất ~30 s / `docker stop` timeout | profile AppArmor cũ chặn tín hiệu từ `runc` (Ubuntu 24.04) | nạp lại profile: `sudo apparmor_parser -r -W deploy/security/apparmor/cyberrange-node` |
| `sysctl: ... Read-only file system` trong router | Docker mount `/proc/sys` read-only | sysctl router đặt lúc tạo container (`ip_forward`, `rp_filter=2`); không chạy `sysctl -w` trong node |
| Dòng `oom-kill ... CONSTRAINT_MEMCG` trong `dmesg` | tiến trình trong node vượt `memory.max` của chính node đó | bình thường (giới hạn RAM đang hoạt động); chỉ đáng lo nếu `constraint=CONSTRAINT_NONE` (OOM toàn host) |
