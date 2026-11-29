# Image VPN thử nghiệm cho C14

Image `cyberrange/vpn:latest` chứa `wg`, `ip` và `iptables` dựa trên
nf_tables. Lệnh mặc định giữ container chạy để lớp triển khai có thể gắn
interface và cấu hình trong vòng đời riêng. Image chưa có key, peer, rule,
endpoint UDP hoặc dịch vụ đăng nhập. Kernel Linux của Docker host cung cấp
WireGuard. [Gói Alpine](https://pkgs.alpinelinux.org/package/v3.23/main/x86_64/wireguard-tools-wg)

## Build và thử trên Ubuntu

```bash
bash images/build-all.sh vpn
bash scripts/check_vpn_image.sh
```

Smoke test tạo container riêng với `--network none`, rootfs chỉ đọc,
`no-new-privileges`, seccomp node và giới hạn bộ nhớ/PID. Runtime thử thêm
duy nhất `NET_ADMIN` sau khi đã bỏ các capability mặc định. Key thử chỉ
được sinh trong tmpfs và xóa sau khi cấu hình interface. Script kiểm
`wg`, địa chỉ interface và thao tác tạo chain riêng của filter/NAT ngay
trong netns container. IPv4 forwarding tắt. Interface thử chỉ tồn tại
trong container đang chạy, rồi container và namespace được xóa.

Lượt thử trên Ubuntu 24.04.5 LTS, kernel `6.8.0-149-generic` và Docker
29.10.0 build image 18.173.916 byte. Khi bỏ `NET_ADMIN`, tạo interface bị
từ chối. Với `NET_ADMIN`, kernel chấp nhận key thử, cấp cổng UDP nội bộ
và cho tạo hai chain riêng trong netns. Shell đối chiếu cả capability
hiệu lực lẫn giới hạn từ `/proc/self/status` vì Docker có thể hiển thị tên
capability theo cách khác nhau giữa các phiên bản.

## Phần cần ghép với A/B

C14 còn cần chốt đường publish UDP theo #93, cấu hình trong node VPN và
vòng đời provision/reset/destroy, phân quyền tải file cho owner cùng bằng
chứng hai sandbox trùng IP trên lab thật. Bài thử image giữ socket UDP
trong namespace nơi nó được tạo. Một mô hình có namespace UDP riêng sẽ
cần kiểm tra lifecycle interface/socket theo thiết kế được nhóm chốt.
[Issue C14](https://github.com/1kkzzm/micro-cyber-range/issues/93)
· [WireGuard và network namespace](https://www.wireguard.com/netns/)
