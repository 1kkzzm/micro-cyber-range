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
./setup.sh
```

`setup.sh` thực hiện:
1. Kiểm tra OS, Docker ≥ 24, Compose ≥ 2.20, cgroup v2, KVM, RAM. **Máy Ubuntu sạch chưa có Docker:**
   tự cài `docker.io docker-compose-v2 docker-buildx` từ kho apt của Ubuntu, thêm user vào group
   `docker` rồi tự chạy lại trong group đó bằng `sg docker` (không cần đăng xuất).
2. `sudo deploy/security/host-isolation.sh`: nạp kernel module, tạo chain `CR-FORWARD`; cài AppArmor
   profile vào `/etc/apparmor.d/` và nạp (tự nạp lại sau reboot).
3. Sinh `.env` với secret ngẫu nhiên (`openssl rand -hex 32`) + mật khẩu admin.
4. Build 8 image node, **từng image một** (timeout `CR_BUILD_TIMEOUT`=900 s, thử lại 1 lần). Image
   lỗi chỉ bị cảnh báo (log ở `/tmp/cr-build-<image>.log`), không chặn nền tảng khởi động.
5. Pull/build image service.
6. `docker compose up -d` (container `api` tự chạy `alembic upgrade head`), chờ `/api/v1/health`
   tối đa 180 s (lỗi → in `compose ps` + log api/web rồi dừng), thử đăng nhập admin.
7. Seed dữ liệu mẫu (`scripts/seed.py`).
8. In URL + tài khoản admin.

Tùy chọn: `--no-build` (đã build), `--dev` (kèm `docker-compose.dev.yml`), `--no-install` (không tự
cài Docker). Chạy lại `setup.sh` an toàn: `.env` đã có thì giữ nguyên secret.

Đã kiểm thử `git clone && ./setup.sh` trên VM Ubuntu **22.04.5** (kernel 5.15) và **24.04.5** (kernel
6.8) sạch (6 GB RAM, 4 vCPU): lần đầu mất 27 phút (22.04) và 47 phút (24.04, 1 image phải thử lại),
phần lớn là build image; API healthy + đăng nhập admin OK.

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

## 4. Ghi chú theo môi trường

### VMware Workstation / VirtualBox (khuyến nghị cho máy Windows/macOS)
- Cấp ≥ 4 vCPU, 8 GB RAM. Bật "Virtualize Intel VT-x/EPT" nếu cần KVM lồng.
- Mạng NAT là đủ; truy cập UI từ máy thật qua port-forward 8080 hoặc mạng Host-only.

### WSL2 (hỗ trợ hạn chế)
- Bật systemd: `/etc/wsl.conf` → `[boot] systemd=true`; cài Docker Engine **bên trong** WSL
  (không dùng Docker Desktop integration).
- Kernel WSL2 mặc định có thể **thiếu `act_mirred`/`cls_matchall`** → IDS mirror không chạy.
  Kiểm tra: `sudo modprobe act_mirred`. Nếu thiếu: dùng VM, hoặc biên dịch kernel WSL tùy chỉnh.
- Dev frontend/backend trên WSL vẫn được với `CR_NETWORK_DRIVER=docker`.

### Docker Desktop (Windows/macOS)
- **Không hỗ trợ** driver `linux-bridge` (Docker chạy trong VM ẩn; worker không thấy netns thật).
  Chỉ dùng để dev UI/API với `CR_NETWORK_DRIVER=docker`.

## 5. Xử lý sự cố

| Triệu chứng | Nguyên nhân thường gặp | Cách xử lý |
|---|---|---|
| Ping trong cùng segment không thông | thiếu chain `CR-FORWARD` / rule ACCEPT của bridge | `sudo iptables -S CR-FORWARD`; chạy lại `host-isolation.sh` |
| Ping chỉ thông sau ~30 s | STP bật trên bridge | kiểm tra `ip -d link show cb...` → `stp_state 0` |
| OSPF không lên neighbor | multicast snooping / thiếu `ip ospf network point-to-point` | `mcast_snooping 0`; xem `vtysh -c 'show ip ospf interface'` |
| Sandbox kẹt `provisioning` | worker chết / lỗi quyền | `docker compose logs worker`; `make cleanup`; reset sandbox |
| `permission denied` netlink | worker không chạy root/thiếu cap | kiểm tra `user: root`, `cap_add`, `network_mode: host` trong compose |
| Suricata không có alert | module `act_mirred` thiếu / IDS chưa thấy `eth1` | `lsmod \| grep mirred`; `docker logs cr-...-ids` |
| Terminal không kết nối | WS bị proxy buffer / ticket hết hạn | kiểm tra `deploy/nginx/nginx.conf` mục `/ws/`; lấy ticket mới |
| API 501 | endpoint chưa hiện thực | xem `docs/07` cột Trạng thái |
| `✘ Cần quyền sudo` dù user có `NOPASSWD` | bản cũ dùng `sudo -v` (đòi mật khẩu nếu *bất kỳ* rule sudoers nào cần) | dùng bản `setup.sh` mới (`sudo true`); hoặc chạy trong terminal để nhập mật khẩu |
| `permission denied ... docker.sock` | user chưa vào group `docker` | `setup.sh` tự `usermod -aG docker` + `sg docker`; chạy tay: đăng xuất/đăng nhập lại hoặc `newgrp docker` |
| `cyberrange/waf build lỗi` | tag `owasp/modsecurity-crs:4-nginx-alpine` không còn trên Docker Hub | chỉ scenario có node `waf` bị ảnh hưởng; xem `/tmp/cr-build-waf.log` (image do nhóm SEC phụ trách) |
| Bước build đứng rất lâu không tiến triển | `apk`/`apt` treo khi mirror đứt giữa chừng | `setup.sh` tự hủy sau `CR_BUILD_TIMEOUT` (900 s) và thử lại; mạng chậm thì tăng biến này |
| Sau reboot, mọi sandbox lỗi `unable to apply apparmor profile` | profile chỉ nạp vào kernel, chưa cài vào `/etc/apparmor.d` (bản `setup.sh` cũ) | chạy lại `./setup.sh --no-build`, hoặc `sudo install -m644 deploy/security/apparmor/cyberrange-node /etc/apparmor.d/ && sudo apparmor_parser -r /etc/apparmor.d/cyberrange-node` |
| Xóa sandbox mất ~30 s / `docker stop` timeout | profile AppArmor cũ chặn tín hiệu từ `runc` (Ubuntu 24.04) | nạp lại profile: `sudo apparmor_parser -r -W deploy/security/apparmor/cyberrange-node` |
| `sysctl: ... Read-only file system` trong router | Docker mount `/proc/sys` read-only | sysctl router đặt lúc tạo container (`ip_forward`, `rp_filter=2`); không chạy `sysctl -w` trong node |
| Dòng `oom-kill ... CONSTRAINT_MEMCG` trong `dmesg` | tiến trình trong node vượt `memory.max` của chính node đó | bình thường (giới hạn RAM đang hoạt động); chỉ đáng lo nếu `constraint=CONSTRAINT_NONE` (OOM toàn host) |
