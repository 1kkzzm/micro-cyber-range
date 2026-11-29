# C13 · Cầu nối từ guacd tới desktop VNC

Refs #70. Base C8 `67862d3` có Docker proxy C7. Cầu nối dùng image desktop
đã kiểm ở #115 (`c3d662f`). Lượt này bổ sung transport backend và test.

## Luồng truyền

Sau khi xác thực người dùng và chọn node, caller của tầng ứng dụng sẽ truyền
`container_name` và hai địa chỉ lấy từ socket đã kết nối guacd. Cầu nối bind
địa chỉ IPv4 nội bộ cụ thể, chỉ nhận một kết nối từ IP của guacd và đóng
listener ngay sau khi nhận. Lệnh Docker exec cố định chuyển byte tới cổng
VNC loopback trong container desktop. Lệnh chạy trực tiếp, dùng container do
caller kiểm quyền và đi qua allowlist Docker proxy hiện có.

Docker exec chạy với TTY tắt để tránh sửa byte nhị phân. Code đọc header
8 byte, tách stdout và stderr, gửi mỗi phần stdout tới guacd với backpressure.
Dữ liệu stderr không đi vào giao thức VNC hoặc log ứng dụng.
[Tham chiếu Docker Engine API](https://docs.docker.com/reference/api/engine/version/v1.57/operations/ContainerAttach/)

Caller sở hữu Docker API client. Cầu nối sở hữu listener và socket của phiên.
Khi context kết thúc, cầu nối đóng listener, hủy và đợi task chuyển tiếp,
đóng socket của exec. Nếu Docker SDK đang mở socket ở thread, task đợi SDK
trả socket trước khi dọn. Route WebSocket cần dùng context theo đúng vòng đời
phiên. Trong một lần thử, chỉ ngắt socket guacd và chờ guacd tự đóng kết nối
VNC vẫn thấy exec hoạt động sau 5 giây. Bài kiểm sau đó kết thúc context khi
phiên ngắt, rồi xác nhận đúng exec đã dừng.

## Lượt kiểm

- `cd backend && uv run pytest tests/test_desktop_relay.py` kiểm peer sai,
  listener một kết nối, nhị phân/stdout/stderr, hủy lúc Docker khởi tạo và
  từ chối bind wildcard.
- Ubuntu 24.04.5 LTS, tree `7cc8a00`. 162 backend (90,36% coverage), 71
  orchestrator, 30 frontend. Ruff, ESLint, typecheck/build và OpenAPI/types qua.
- Chạy module từ image backend mới trên mạng Docker nội bộ riêng với guacd
  1.5.5 và C7 proxy. Hai desktop mạng `none`, mỗi desktop một mật khẩu thử,
  đều nhận phiên VNC đúng đích và trả ảnh 1024×768. Ngắt đột ngột rồi đóng
  context A dừng exec A trong khi B còn hoạt động. Đóng bình thường và kết
  thúc context B dừng exec B. Đã dọn container và mạng thử.

## Phần nối tiếp

Route WS cần kiểm ticket, quyền node và trạng thái với B7/B8, nhận credential
từ provision, giám sát reset/teardown và đóng context ở mọi nhánh kết thúc.
Sau đó mới kết nối LabPage và nghiệm thu VNC qua browser. RDP/SSH vẫn thuộc
phạm vi issue và cần đích thử được nhóm chốt với A18.
