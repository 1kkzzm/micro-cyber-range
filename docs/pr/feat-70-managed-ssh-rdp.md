# C13 · SSH và RDP qua Guacamole

Topology mẫu `managed-desktop-protocols.yaml` cho chọn `console.type`
theo node. API kiểm ticket một lần, quyền sandbox, quyền node, TTL và
runtime B8 rồi tự chọn protocol. Browser dùng cùng WebSocket Guacamole
và nút SSH hoặc Desktop trong LabPage.

| Console | Dịch vụ trong sandbox | Nhận diện |
| --- | --- | --- |
| VNC | x11vnc trên loopback | Mật khẩu theo sandbox/node/container |
| SSH | Dropbear trên loopback | Host key Ed25519 từ runtime, tài khoản student |
| RDP | xrdp trên loopback, nối vào màn hình XFCE qua VNC nội bộ | Fingerprint TLS từ runtime, mật khẩu phiên VNC dùng ở đích cố định |

API lấy định danh công khai qua Docker exec, đặt đích loopback theo
protocol được duyệt rồi mở relay một phiên cho guacd. File private key,
mật khẩu và tham số kết nối nằm phía server. Dropbear tắt chuyển tiếp
cổng và login root. RDP chọn sẵn VNC nội bộ, dùng TLS và giới hạn kênh
chuyển dữ liệu.
[Tham số bảo mật Guacamole](https://guacamole.apache.org/doc/gug/configuring-guacamole.html) ·
[Cấu hình xrdp](https://github.com/neutrinolabs/xrdp/blob/devel/docs/man/xrdp.ini.5.in)

Build lại `cyberrange/desktop:latest`, bật profile `gui` và tạo sandbox
từ topology mẫu. Dùng một tài khoản được giao bài. Mở lần lượt node `vnc`,
`ssh` và `rdp` từ LabPage. Rà kiểm quyền, loopback listener, nội dung
hiển thị, input và cleanup bằng sandbox thử.

RDP ở đây phục vụ node XFCE được quản lý. Kịch bản A18 dùng image CirrOS
với serial console. Nghiệm thu RDP vào một guest Windows hoặc Linux của
A18 cần guest có dịch vụ RDP được cấu hình.

## Kiểm thử trên Ubuntu 24.04.5 LTS

- B8 cấp sandbox thử `4740de75-10ec-478f-92d9-dd22db64844d` và dọn
  thành công qua operation destroy `46bd3702-1b92-4db7-b741-454c65b3c2d0`.
- Xác nhận cả ba listener chỉ bind loopback. Chromium từ LabPage kết nối
  VNC, SSH và RDP qua Nginx, nhận dữ liệu ảnh cho cả ba.
- Gõ lệnh trong SSH tạo file kiểm chứng với UID `1000`. Trong phiên RDP,
  trình duyệt gửi phím `q` và `xev` trong phiên X11 của node nhận đúng
  keysym. Ca này xác nhận xrdp đã vào XFCE và truyền input.
- Smoke image kiểm UID mặc định, bắt buộc file mật khẩu VNC, listener
  loopback và dừng sạch qua SIGTERM.

## Vướng mắc khi tích hợp

OpenSSH xác thực được nhưng việc cấp PTY vướng profile container. Dropbear
mở được terminal dưới cùng profile. Ca kiểm input xác nhận shell của sinh
viên thao tác được với PTY đó. Với RDP, FreeRDP 2.11 của guacd 1.6.0 hoàn
tất TLS nhưng ngắt khi xrdp từ chối toàn bộ virtual channel. xrdp giờ cho
thương lượng `cliprdr` để phiên mở được. guacd vẫn tắt copy/paste và
không bật chuyển tiếp ổ đĩa hay âm thanh.
[FreeRDP 2.11](https://github.com/FreeRDP/FreeRDP/tree/2.11.7) ·
[Chính sách kênh của xrdp](https://github.com/neutrinolabs/xrdp/blob/v0.9.21/xrdp/xrdp_wm.c#L546)
