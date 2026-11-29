# C13 · Phiên Guacamole VNC qua WebSocket

Refs #70. Pha này nối trình duyệt với cầu VNC của #121. Hàm
`serve_vnc_desktop()` nhận WebSocket đã được caller accept và cấp quyền,
tên container đã kiểm tra và mật khẩu VNC phía server.

## Luồng và quyền sở hữu

1. **Trình duyệt → Nginx → backend.** Thư viện Guacamole gửi instruction, mỗi
   instruction là một danh sách trường có tiền tố độ dài tính theo codepoint.
   WebSocket chuyển những instruction đó theo hai chiều trên cùng một kết nối.
2. **Backend → guacd.** Backend thương lượng giao thức VNC, kích thước màn hình
   và định dạng ảnh. Tên đích, cổng relay và mật khẩu đến từ backend. Trình duyệt
   nhận UUID của tunnel và các instruction hiển thị. Cầu nối chặn instruction
   đổi đích, gửi clipboard và thông báo lỗi chi tiết của guacd.
3. **guacd → relay → Docker exec → VNC.** guacd chuyển giữa giao thức Guacamole
   và VNC. Relay từ #121 chuyển byte qua Docker exec non-TTY tới VNC loopback
   của container desktop. Desktop có thể giữ mạng `none`.
4. **Kết thúc phiên.** Hai task chuyển tiếp đi cùng một context. Khi một chiều
   kết thúc, `pump()` hủy và đợi chiều còn lại. Context dọn relay/exec, rồi
   backend đóng socket guacd. Ping kiểm tra kết nối của browser chỉ đi tới
   backend. Một send lock giữ từng instruction nguyên vẹn khi ping xen vào ảnh.

[Giao thức Guacamole 1.5.5](https://guacamole.apache.org/doc/1.5.5/gug/guacamole-protocol.html)

## Vướng mắc và cách xử lý

- Nginx phục vụ HTML sớm hơn lúc Uvicorn lắng nghe, nên lượt thử đầu trả HTTP
  502 khi mở WebSocket. Fixture đợi một lần HTTP 200 từ API qua chính gateway
  trước khi mở Chromium.
- Khi kết nối đã trả 101, thư viện Guacamole gửi `ack` sau dữ liệu ảnh đầu.
  Backend ban đầu từ chối do thiếu instruction này trong allowlist, làm phiên
  ngắt trước khi desktop hiển thị. Bản sửa chấp nhận `ack` với ba trường và
  kiểm thứ tự chuyển tiếp `ack` và lệnh bàn phím bằng unit test.
- Uvicorn có thể ghi URL WebSocket bằng logger `uvicorn.error` dù đã tắt
  access log. Fixture dùng cả cấu hình Nginx và bộ lọc Uvicorn từ C1
  `581edef`, sau đó dò lại log với các vé và mật khẩu sinh riêng cho lượt chạy.

## Lượt kiểm Ubuntu

- Ubuntu 24.04.5 LTS. Tree code `248d6d353bb444daa93d27b76fa78b4ebc533896`.
  Có 170 test backend, 71 orchestrator và 30 frontend pass. Build image
  backend, Ruff, ESLint, TypeScript, Vite và so sánh OpenAPI/types sinh lại
  đều qua.
- Chromium dùng thư viện chính thức guacamole-common-js 1.5.5. Backend gọi
  guacd 1.5.5 và C7 Docker proxy trên mạng Docker riêng. Hai desktop có mạng
  `none` và mật khẩu thử riêng. Cả hai WebSocket trả 101 và vẽ desktop
  1024×768. Đóng A, gửi resize tới B và thấy B còn kết nối, rồi đóng B.
- Không thấy mật khẩu trong các frame phía browser hoặc mật khẩu và vé trong
  log gateway, backend và guacd. Cả hai context kết thúc và dọn stack thử.

## Phần tích hợp B8

Fixture cấp ticket ngẫu nhiên dùng một lần cho từng desktop thử. Route thật
cần dùng auth và quyền node của C3/C6, credential do provision quản lý, giới
hạn session và thu hồi khi logout, reset hoặc teardown. LabPage và các ca
nghiệm thu trên sandbox B8 thuộc pha kế tiếp, cùng phạm vi RDP/SSH với A18.
