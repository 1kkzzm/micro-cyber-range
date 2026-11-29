# C13 · Profile GUI và mạng của guacd

Refs #70. Base là LabPage #124 tại `0fca22f`.

## Cấu hình Compose

- API nối mạng `default` để giữ đường tới web, PostgreSQL, Redis và Docker
  proxy. API và guacd dùng thêm `desktop-control`, một mạng Compose nội bộ.
  Guacd chỉ thuộc mạng này. Compose không publish cổng 4822 ra host.
- Guacd dùng image Apache 1.6.0, chạy UID của user `guacd`, bỏ toàn bộ Linux
  capability và đặt `no-new-privileges`. Image giữ giới hạn RAM 128 MiB.
  Mạng nội bộ kiểm soát các service Compose có thể tới guacd. Máy quản trị
  Docker vẫn quản lý container và mạng.
- API có thể sẵn sàng khi profile GUI tắt. Khi bật profile, healthcheck guacd
  xác nhận TCP 4822 sẵn sàng mỗi 5 giây. Khoảng mặc định của image là 5 phút,
  dài hơn thời gian chờ Compose trong lượt kiểm thử trước.
- Cầu nối lấy địa chỉ nội bộ của API và địa chỉ peer từ socket đã kết nối
  guacd. Hai địa chỉ đó thuộc mạng `desktop-control`. Docker exec chuyển
  tiếp tới VNC loopback trong node đang dùng mạng `none`.

[Docker Compose networking](https://docs.docker.com/compose/how-tos/networking/)
· [Apache Guacamole 1.6.0](https://guacamole.apache.org/releases/1.6.0/)

## Kiểm tra Ubuntu trước commit

- Ubuntu 24.04.5 LTS, Docker 29.10 và Compose 5.8. Tree code
  `c771dbaf723fa10e5589461c979475013ca7b3d4`. 170 backend với coverage
  89,50%, 71 orchestrator và 34 frontend. Build app và so lại OpenAPI/types
  qua. Kiểm Compose mặc định, profile GUI và cấu hình dev với GUI.
- Build API và web rồi thử trên Compose project riêng. API/web sẵn sàng
  trước khi bật guacd. Khi bật, mạng `desktop-control` có đúng API và guacd.
  Kiểm actual container thấy healthcheck pass, user `guacd`, cap drop và
  không có port binding. Image thử có digest
  `sha256:8974eaa9ba32f713daf311e7cc8cd7e4cdfba1edea39eed75524e78ef4b08f4f`.
- Chromium qua Nginx/C1 kiểm hai desktop VNC cùng shell Alpine. Chuột, phím,
  resize, đóng riêng, mở lại bằng vé mới và cleanup khi dừng node, đổi lab,
  nhận event kết thúc hoặc logout đều qua. Kiểm tab shell sau prompt và
  frame resize đầu tiên để đồng bộ với TTY. Vé và mật khẩu thử không xuất
  hiện trong log gateway, API hoặc guacd. Đã dọn stack thử.

Bài thử dùng auth và Redis thật cùng adapter desktop cấp đích và credential
thử. Cần dùng B8/B10 để tạo node, tra quyền và thu hồi phiên trong lab thật.
RDP/SSH cần nghiệm thu cùng A18.
