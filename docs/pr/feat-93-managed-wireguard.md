# C14 · WireGuard cho sandbox quản lý

PR này nối vòng đời B8 với image VPN và bộ sinh cấu hình C14. Owner tải
file `.conf` từ LabPage để kết nối vào một subnet IPv4 được chọn trong
topology. Hai lab có thể dùng cùng subnet vì mỗi lab có bridge, VPN node
và khóa riêng. [Issue C14](https://github.com/1kkzzm/micro-cyber-range/issues/93)

## Cách dựng và dùng

1. Trên host Linux dùng driver `linux-bridge` và kernel có WireGuard,
   build image bằng `bash images/build-all.sh vpn`.
2. Đặt `CR_VPN_PUBLIC_HOST` thành hostname hoặc IPv4 máy khách liên lạc
   được. Cấp bí mật ngẫu nhiên ít nhất 32 ký tự ở `CR_VPN_PEER_SECRET`,
   giống nhau giữa API và worker. Đường tới endpoint phải cho phép UDP
   theo chính sách mạng của môi trường triển khai.
3. Dùng [topology mẫu](../../topologies/examples/managed-wireguard.yaml)
   để publish scenario và cấp quyền. Student tạo lab qua API/UI và đợi
   B8 hoàn tất. Nút tải hiện trong LabPage của owner.
4. Giữ file tải xuống trong thư mục riêng. Máy khách Linux dùng
   `sudo wg-quick up ./lab-example.conf`, kiểm HTTP hoặc ICMP đến node
   được cấp trong subnet và dọn bằng `sudo wg-quick down ./lab-example.conf`.
   Tải lại file sau khi lab hoặc VPN node được dựng lại.

## Vòng đời và giới hạn quyền

- DSL cho phép một `kind: vpn` dùng `cyberrange/vpn:latest` và một
  interface IPv4 có subnet khớp segment. Node khóa console và không
  nhận lệnh, file, biến môi trường hoặc route tùy ý từ topology. Bước
  lên lịch và worker dùng cùng policy.
- Worker kiểm nhãn Docker của sandbox/node và giữ file descriptor
  tham chiếu đúng namespace mạng của container. Worker mở socket
  rtnetlink trong namespace host để yêu cầu kernel tạo `wg0` ngay trong
  namespace node. WireGuard giữ socket UDP trong namespace gọi tạo,
  còn địa chỉ và route tunnel nằm ở node. Kernel cấp cổng UDP riêng
  cho từng link đang hoạt động. Node chỉ có `NET_ADMIN`, rootfs chỉ đọc
  và tmpfs dành cho trạng thái firewall.
- Worker cấu hình địa chỉ và peer, áp filter/SNAT ở namespace VPN khi
  link đang down, bật link rồi thêm route /32 chiều về peer. Lần thử
  đầu kernel từ chối thêm route qua link đang down. Thứ tự hiện tại
  giữ firewall trước lúc nhận traffic và cài route sau khi link up.
  Worker không thêm route hoặc NAT WireGuard hay đổi forwarding trên host.
- Mỗi lượt activate có định danh ngẫu nhiên. API và worker suy ra hai
  khóa qua HMAC-SHA256 với miền server/client riêng và chuẩn hóa theo
  X25519. Khóa chuyển vào công cụ qua stdin. PostgreSQL giữ metadata
  runtime, khóa công khai và hash để phát hiện thay secret. Sau khi đổi
  secret, dựng lại VPN để cấp peer từ secret mới.
- B8 commit trạng thái sau khi kiểm đúng PID và endpoint sẵn sàng.
  Lỗi cấu hình xóa link. Stop/restart/reset/destroy thu hồi link trước
  khi dừng/xóa node. TTL dùng luồng destroy. B8 lưu thao tác và khóa
  sandbox khi đổi lifecycle. Nếu worker dừng trước khi lưu metadata,
  sandbox container vẫn là chủ namespace và được dọn qua B8.
- API khóa hàng sandbox khi kiểm trạng thái, TTL, operation và runtime.
  Owner nhận file với `Cache-Control: no-store`. Audit ghi sandbox/node.
  Graph chỉ trả trạng thái cho owner. Frontend giữ response trong bộ
  nhớ, hủy request khi rời trang và thu hồi URL blob sau khi dùng.

## Kết quả trên Ubuntu

Ubuntu 24.04.5 LTS, kernel 6.8.0-149-generic, Alembic head
`b4c6e8a01234`, PostgreSQL, Redis, Celery và Nginx thật trong project riêng.
Code runtime, UI, DSL và OpenAPI/types trong PR khớp nội dung của bản
smoke. Backend 222 test đạt với 85,98% coverage, orchestrator 99 test đạt
và frontend 54 test đạt. Ruff, ESLint, TypeScript, production build,
validate DSL, OpenAPI/types và image VPN smoke đều qua. Ca hồi quy backend xác nhận
link được dọn và chưa publish cấu hình khi bước firewall thất bại.

| Ca | Kết quả |
|---|---|
| Provision qua B8 | Hai operation `b780abde-373f-416b-85e3-e83f25bfdc16` và `04b9cc35-4f0f-4ddc-aa96-602635d2d7a8` thành công trên cùng topology và subnet. Mỗi lab nhận cổng UDP riêng. |
| Quyền và Chromium | Hai owner nhận file đúng, thuần văn bản và no-store. Outsider/staff bị từ chối. UI tải file đúng từng byte, từ chối lab ngoài quyền và không giữ khóa trong browser storage. |
| Linux `wg-quick` | Hai client kernel trong namespace riêng trên VM chỉ có route subnet lab qua tunnel, đọc đúng HTTP sentinel ở cùng địa chỉ và ping thành công. Sau reset, client Linux dùng được file mới. |
| Client ngoài VM | WireGuard Go từ Windows đọc đúng hai sentinel, khóa A bị từ chối ở endpoint B. Thử ép traffic tới mạng quản lý, ngoài subnet và chính VPN node đều không tới dịch vụ. Dịch vụ quản lý thử có đối chứng truy cập trực tiếp. |
| Stop/start và reset | Stop dọn socket, API trả 409. Start đổi khóa. Reset `09a15f16-1404-41f1-9366-39f8d5c0eb89` cấp file mới. File cũ thất bại và lab bên kia vẫn kết nối được. |
| TTL/destroy và cleanup | Đặt thời hạn hết trên DB riêng, chạy tác vụ hết hạn và đợi worker destroy. Lab còn lại xóa qua API. Không còn socket/namespace/container thử. Route IPv4, rule iptables và forwarding của host khớp trước test. |

TShark phân tích gói UDP trên interface vật lý của VM theo hai port fixture
trong giai đoạn bắt tay ban đầu. CSV chỉ lưu số đếm initiation, response
và encrypted transport. [Kết quả Wireshark](../report/data/role-c/managed-lab/m4-wireguard-handshakes.csv)

Nghiệm thu #93 còn máy khách Linux ngoài VM chạy `wg-quick` và ca mở rộng
script cô lập A13. Bài kiểm rollback trên mô phỏng cần bổ sung lượt
B8 tự phục hồi sau khi worker bị ngắt giữa chừng.
