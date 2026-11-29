# C13 · Desktop VNC trong LabPage

Refs #70. Pha giao diện trên service phiên WS của #123.

## Hành vi

- Node có `console=vnc`, quyền truy cập và trạng thái `running` có thể mở
  Desktop. Tab dùng chung thanh điều hướng với terminal và giữ phiên khi
  người dùng chuyển tab. LabPage đóng phiên khi đóng tab, sang sandbox khác
  hoặc nhận trạng thái node dừng. Khi lab đã kết thúc, nút Desktop bị vô hiệu.
- Tab tải guacamole-common-js từ cùng origin rồi xin vé mới qua
  `POST /api/v1/auth/ws-ticket`. Library gắn vé vào kết nối
  `/ws/sandboxes/{id}/nodes/{node}/desktop` với subprotocol `guacamole`.
  ID được encode theo từng segment. Hàm xin vé cũng dùng cho terminal và
  kênh event. Trình duyệt giữ vé tạm thời trong lượt mở và không nhận mật
  khẩu VNC.
- Canvas hiển thị ảnh VNC. Chuột và bàn phím gửi vào desktop đang tương tác.
  Shift+Esc đưa focus về nút điều khiển của lab. ResizeObserver điều chỉnh
  tỉ lệ hiển thị theo vùng còn trống và báo kích thước mới cho server. Node
  Xvfb có thể giữ độ phân giải cố định.
- Khi phiên ngắt, frontend tháo input/canvas, ngắt ResizeObserver và đóng
  client. Kết quả cấp vé đến sau khi tab đã đóng bị bỏ đi. Người dùng có thể
  thử lại bằng vé mới. HTTP 401 khi xin vé dùng luồng đăng nhập lại của trang.

## Thư viện Guacamole

`frontend/public/vendor/guacamole-1.6.0/all.min.js` lấy từ ZIP Maven Central
do Apache phát hành. Đã kiểm chữ ký của ZIP bằng khóa trong Apache Guacamole
KEYS, fingerprint `F467E54ACC52F1D2778826865B2977AEE5E4518F` và SHA-256 ZIP
`718cde229cfa601c52ddc201afe3f3ed951b8b756957387776d0c460786f0448`.
File JS gốc có SHA-256
`cc89f710ecc544477dbe6bfea453fab752dafa1b1ab9770f523676e7b744b44a`.
Repo thêm newline ở cuối để khớp hook. LICENSE và NOTICE ở cùng thư mục.
Browser tải thư viện khi mở desktop đầu tiên.
[Bản phát hành Apache](https://guacamole.apache.org/releases/1.6.0/)

## Kiểm tra trên Ubuntu

- Ubuntu 24.04.5 LTS. Tree code `6e782e009b6ad217fb56925f9b8e613dd27d609b`.
  Bộ kiểm gồm Ruff, 170 pytest backend với coverage 89,50%, 71 pytest
  orchestrator và 34 Vitest. ESLint, TypeScript, build Vite, Compose config
  và OpenAPI/types khớp bản Git.
- Dùng LabPage đã build qua Nginx/C1, đăng nhập qua API thật, tạo vé ở Redis
  và mở hai XFCE mạng `none` qua service #123. Chromium xác nhận thư viện
  tải khi mở desktop đầu, chuột và bàn phím đi đúng phiên, Shift+Esc trả
  focus, resize báo kích thước mới và đóng một tab giữ tab kia. Tab shell
  Alpine mở TTY, nhận kết quả dự kiến và đóng độc lập khi cả hai desktop
  đang kết nối.
- Nút bị vô hiệu với node giới hạn quyền hoặc đang dừng. Sau đóng tab và
  mở lại, vé mới khác vé trước. Đóng đúng phiên khi nhận event dừng node,
  đổi lab, event kết thúc lab hoặc đăng xuất. Log gateway, API và guacd
  của lượt thử không chứa vé hoặc mật khẩu VNC.

Lượt thử đầu chờ healthcheck mặc định của image guacd. Interval mặc định là
5 phút nên vượt timeout Compose 90 giây. Stack thử dùng cùng phép kiểm cổng
với interval 1 giây. Lượt Chromium kế tiếp phát hiện cột graph có chiều rộng
tối thiểu theo canvas, nên ResizeObserver không thấy cửa sổ hẹp lại. Chuyển
cột trái sang `minmax(0, 1fr)` cho phép canvas co lại và gửi kích thước mới.

## Phần cần ghép trên lab thật

Route VNC còn cần dữ liệu provision B8, kiểm quyền C3/C6, ngắt phía server
khi reset/teardown và cách cấp mật khẩu cho node. B8/B10 cần trả đúng
`console`, `accessible` và `status` cho LabPage. Dùng Nginx và bộ lọc log C1
để che vé ở cả gateway và Uvicorn. Lượt kiểm loopback dùng
guacamole-common-js 1.6.0, guacd 1.5.5, dữ liệu topology thử và route desktop
thử. Route dùng auth thật của repo và adapter cấp đích/mật khẩu thử. Phạm vi
RDP/SSH và upgrade guacd cần kiểm trước khi bật.
