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
1. Kiểm tra OS, Docker ≥ 24, Compose ≥ 2.20, cgroup v2, KVM, RAM.
2. `sudo deploy/security/host-isolation.sh`: nạp kernel module, tạo chain `CR-FORWARD`; nạp AppArmor profile.
3. Sinh `.env` với secret ngẫu nhiên (`openssl rand -hex 32`) + mật khẩu admin.
4. Build 8 image node (`images/build-all.sh`).
5. Pull/build image service.
6. `docker compose up -d` (container `api` tự chạy `alembic upgrade head`), chờ `/api/v1/health`.
7. Seed dữ liệu mẫu (`scripts/seed.py`).
8. In URL + tài khoản admin.

Tùy chọn: `--no-build` (đã build), `--dev` (kèm `docker-compose.dev.yml`).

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
