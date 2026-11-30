# C13 · Desktop XFCE trong lab quản lý

Refs #70. Linux bridge, image `cyberrange/desktop:latest` và profile
`gui` dùng mẫu `topologies/examples/managed-desktop.yaml`.

## Luồng mở phiên

1. API và worker chỉ cho phép image desktop đã duyệt với console VNC.
   Khi triển khai, đặt cùng secret ngẫu nhiên `CR_DESKTOP_VNC_SECRET`
   cho API và worker. Nếu secret trống, lab định tuyến và shell vẫn hoạt
   động, còn nút desktop bị khóa.
2. Worker tạo container rồi ghi credential vào file trước khi start.
   Khóa HMAC riêng tạo mật khẩu VNC theo sandbox, node và container ID.
   File có mode 0400 và thuộc UID 1001. XFCE chạy bằng UID 1000 nên tài
   khoản desktop không đọc được file. VNC chỉ mở 127.0.0.1:5900.
   VNC dùng bản sao pixel thay cho bộ nhớ chia sẻ X11 vì hai UID khác nhau.
3. Gateway kiểm vé một lần, quyền sandbox, quyền node, TTL, trạng thái và
   operation đang chạy. Đích lấy từ `SandboxNode` và runtime đã commit.
   WebSocket dùng subprotocol `guacamole`. Guacd kết nối relay trên mạng
   riêng. Relay chạy Docker exec với UID 1000 và địa chỉ đích loopback cố
   định. Mật khẩu chỉ đi từ backend tới guacd trên mạng điều khiển.
4. Stop và restart đóng exec của runtime cũ. Start giữ container và file
   của lần provision đó. Reset tạo container và credential mới. Route từ
   chối mở phiên khi operation liên quan đang xử lý. Audit ghi người dùng,
   sandbox và node.

## Nghiệm thu

Trên Ubuntu 24.04.5 và guacd 1.6.0, hai tài khoản có hai lab B8 với địa chỉ
IP trùng nhau. Chromium mở đồng thời hai desktop trong lab đầu và một
desktop trong lab thứ hai. Student ngoài lab hoặc gặp node bị khóa nhận
4403. Node dừng trả 4409. Stop một node giữ các phiên còn lại. Start và
reset mở lại được qua vé mới. Reset đóng phiên cũ, thay container ID và
credential. File không đọc được từ UID 1000. Destroy dọn container và
Compose project thử.

VNC đã chạy qua route production. Guest A18 của nhóm gồm image VM nhẹ
và serial console. Cần guest triển khai có dịch vụ RDP/SSH và cấu hình
đích được duyệt trước khi nghiệm thu hai giao thức đó.
[A18](https://github.com/1kkzzm/micro-cyber-range/issues/91)
