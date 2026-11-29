# Image VPN thử nghiệm cho C14

Image `cyberrange/vpn:latest` chứa `wg`, `ip` và `iptables` dựa trên
nf_tables. Lệnh mặc định giữ container chạy để lớp triển khai có thể gắn
interface và cấu hình trong vòng đời riêng. Container mới khởi động
chưa cấu hình key, peer, rule hoặc endpoint UDP. Kernel Linux của Docker
host cung cấp WireGuard. [Gói Alpine](https://pkgs.alpinelinux.org/package/v3.23/main/x86_64/wireguard-tools-wg)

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

Sau khi worker gắn interface lab và đặt IPv4, gọi lệnh bên dưới trong
container VPN khi `wg0` đang down. Lệnh lấy subnet trực tiếp từ route
kết nối của interface lab và nhận địa chỉ IPv4 của một peer. Worker
đặt khóa, địa chỉ tunnel, cổng và `AllowedIPs` của peer, rồi mới bật
`wg0`. Cấu hình IPv4 forwarding thuộc cấu hình lúc tạo container.

```bash
docker exec <vpn-container> configure-vpn-firewall eth1 10.99.0.2
```

Chính sách chặn gói từ tunnel tới dịch vụ của chính node VPN. Gói đi từ
peer qua đúng interface và subnet lab được SNAT tại node VPN. Chiều về
chỉ nhận kết nối đã thiết lập hoặc liên quan. Hai chain dành riêng cho
VPN có thể được cấu hình lại khi tunnel đang down. Worker gọi tuần tự
theo vòng đời node. Smoke test kiểm chạy lại với peer mới, từ chối địa
chỉ sai và bảo toàn các chain khác trong container.

Lượt thử Ubuntu 24.04.5 LTS dùng hai container VPN lấy từ image vừa build,
hai lab có node cùng IPv4 và client WireGuard Go trên Windows. Hai client
nhận đúng nội dung lab của mình. Dịch vụ thử trên chính node VPN bị chặn
và bộ đếm INPUT tăng. Peer A bị B từ chối. Xóa interface A giải phóng
socket A trong khi B còn kết nối. Đã kiểm lại rule, route và forwarding
của VM cùng cleanup của container và namespace thử.

C14 còn cần ghép đường UDP theo #93, provision/reset/destroy và phân quyền
tải file cho owner. Nghiệm thu trên lab thật cần hai sandbox trùng IP và
kiểm thu hồi interface/socket theo phương án đã chốt với A/B.
[Issue C14](https://github.com/1kkzzm/micro-cyber-range/issues/93)
· [WireGuard và network namespace](https://www.wireguard.com/netns/)
