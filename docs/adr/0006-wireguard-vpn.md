# ADR-0006 · Truy cập WireGuard theo phạm vi sandbox

- Trạng thái · Đề xuất cho A/B review
- Ngày cập nhật · 29/11/2026
- Nguồn bản đầu và spike nội bộ · [`2e771d7`](https://github.com/1kkzzm/micro-cyber-range/commit/2e771d76c495d30ec039a46a908b1b7643506539)

## Bối cảnh

Theo spec 3.6 và issue #93, sinh viên dùng máy của mình để kết nối vào node
trong sandbox được cấp. Mỗi sandbox có một cổng UDP riêng. File cấu hình
chỉ cấp cho owner. NAT và forwarding chỉ chạy trong netns của node VPN.

Container lab dùng `network_mode=none`, sau đó orchestrator gắn veth theo
topology. Hai sandbox có thể trùng subnet. Host giữ chính sách cô lập
`CR-FORWARD` và bridge lab không có IP quản lý. Chính sách đích phải được
kiểm tại server vì client có thể tự sửa `AllowedIPs`.
[Issue #93](https://github.com/1kkzzm/micro-cyber-range/issues/93)

## Phương án đề xuất

### Đường UDP và dữ liệu lab

```mermaid
flowchart LR
    Client["Máy sinh viên"] -->|"UDP mã hóa · port riêng"| UDP["Socket WireGuard trong netns VM"]
    UDP -->|"WireGuard giải mã"| WG["wg0 trong netns node VPN"]
    WG -->|"FORWARD theo subnet · SNAT"| Segment["Segment lab do YAML chọn"]
    Segment --> Node["Node thuộc sandbox"]
```

Worker tạo interface WireGuard trong netns VM rồi chuyển ngay sang netns
của container VPN trước khi đặt IP hoặc bật interface. Kernel giữ socket
UDP mã hóa ở netns nơi tạo interface. Địa chỉ tunnel, route lab và dữ liệu
sau giải mã nằm trong netns node VPN. Socket UDP của mỗi node có port
riêng trong VM. Firewall và đường đi của VM phải cho phép client tới endpoint
đã cấu hình. Cần kiểm điều kiện này tại môi trường triển khai của nhóm.
[WireGuard routing và network namespace](https://www.wireguard.com/netns/)

Đề xuất dùng port do kernel cấp khi đưa interface lên với `listen-port=0`.
Lấy port thực tế từ WireGuard sau khi thiết lập xong. Socket đang mở giữ
phân bổ port cho tới lúc xóa interface. Lab có firewall giới hạn dải port
cần chốt dải tương thích với A trước khi triển khai. Endpoint quảng bá
dùng hostname hoặc IPv4 do người triển khai cấu hình.

Netns VPN bật IPv4 forwarding. Chính sách FORWARD mặc định DROP. Cho qua
lưu lượng từ IP tunnel của peer tới subnet được phép qua interface lab,
và lưu lượng trả về thuộc kết nối đã thiết lập. Giới hạn INPUT từ `wg0`
theo chính sách node. SNAT ở interface lab cho phép node đích trả lời
qua cùng đường mà không cần thêm route tunnel vào từng topology. Giai
đoạn đầu chỉ cấp IPv4 tới các subnet đã qua validator. API phát hành
`AllowedIPs` tương ứng. Firewall server vẫn thực thi phạm vi khi client
sửa lại file.

### Bàn giao giữa A, B và C

| Phạm vi | Hợp đồng đề xuất |
|---|---|
| A6 · DSL và runtime | Tối đa một `kind: vpn` mỗi sandbox. Node dùng image [#122](https://github.com/1kkzzm/micro-cyber-range/pull/122), gắn vào segment do YAML chọn. Console mặc định bị khóa cho sinh viên. Worker quản lý tên link, namespace và việc dọn khi tạo dở. Xác nhận đường linux-bridge trước, rồi kiểm riêng driver dự phòng. |
| B8 · Provision và reset | Tạo key mới theo mỗi lượt provision. Ghi trạng thái đã sẵn sàng cùng metadata endpoint và định danh thế hệ runtime sau khi peer và firewall đã thiết lập. Dữ liệu mật giữ ở server, tách khỏi metadata trả ra graph hoặc log. |
| C14 · API và UI | `GET /api/v1/sandboxes/{id}/vpn-config` kiểm owner rõ ràng. Nếu dùng helper quyền chung thì thêm kiểm owner vì helper hiện có nhánh staff. Chỉ cấp cấu hình của runtime đang chạy. Phản hồi file có `Cache-Control: no-store`, audit metadata của thao tác, và UI cho owner tải từ LabPage. |
| B8/A6 · Thu hồi | Khi reset/destroy, ngừng phát file của thế hệ cũ rồi xóa WireGuard interface để giải phóng socket. Dọn firewall và namespace theo teardown của node. Xử lý lặp an toàn khi lần trước xóa dở. Chỉ phát file mới sau khi thế hệ mới đã sẵn sàng. |
| A13/C14 · Nghiệm thu | Kiểm từ client bên ngoài VM, hai sandbox có cùng IP, ca truy cập ngoài subnet hoặc sai peer bị từ chối, thu hồi sau reset/destroy và dọn provision hỏng. Ghi capture handshake đã bỏ thông tin định danh. |

Mỗi tác vụ dọn cần xác nhận tài nguyên thuộc sandbox và thế hệ đang xử lý.
Nếu worker gặp lỗi giữa lúc tạo link và chuyển namespace, rollback phải
dọn link tạm trên VM. Nếu chuyển xong mới gặp lỗi, xóa interface trong
netns VPN trước khi dọn netns. Không suy ra quyền sở hữu tài nguyên chỉ
từ một PID đã lưu trước đó.

### Phương án từng cân nhắc

Bản đầu dùng transit veth và DNAT trên host. Spike nội bộ đã cho thấy hai
sandbox trùng IP có thể được tách, ping đúng node và firewall bên server
chặn gói tới host hay lab khác. Thử nghiệm đó dùng đường mạng riêng trong
VM. Chuyển tiếp và DNAT trên host của phương án ban đầu lệch điều kiện
NAT/forward chỉ ở node VPN của #93. UDP relay ở userspace có thể giữ đường
mã hóa riêng, nhưng thêm tiến trình theo sandbox cần quản lý cùng vòng đời.

## Kiểm chứng đường từ Windows vào VM · 29/11/2026

Dùng hai node HTTP thử ở cùng địa chỉ IPv4 trong hai netns riêng trên
Ubuntu 24.04.5, kernel `6.8.0-149-generic`. Interface WireGuard khởi tạo
ở netns của VM và chuyển vào từng netns VPN. NAT và forwarding của phép
thử đặt trong các netns VPN. Client thử Windows dùng WireGuard Go và
netstack, gọi dịch vụ HTTP thử qua UDP tới NIC VM.

| Ca kiểm | Kết quả |
|---|---|
| Hai client cùng gọi IP node thử | Mỗi client nhận nội dung riêng của đúng lab. Hai socket dùng port khác nhau. |
| Dùng khóa client A với endpoint và khóa công khai server B | Client hết thời gian chờ, B từ chối peer ngoài danh sách. |
| Xóa interface A | UDP socket A được thu hồi, A mất kết nối, B vẫn truy cập được. |
| Dọn cả hai phiên | Cổng thử, interface, netns, capture tạm và khóa thử được dọn. Host giữ rule, bảng route và giá trị forwarding. So rule bỏ timestamp và bộ đếm gói. |

Wireshark TShark 4.6.7 giải mã capture trên NIC. Bảng giữ số frame theo
cổng của mỗi lab và bỏ IP, port, khóa cũng như payload.

| Lab | Type 1 · Handshake Initiation | Type 2 · Handshake Response | Type 4 · Transport Data |
|---|---:|---:|---:|
| A | 2 | 1 | 9 |
| B | 2 | 1 | 8 |

Bài thử xác nhận socket UDP từ bên ngoài VM và đường đến đúng namespace.
Bài nghiệm thu còn cần `wg-quick` từ máy khách, provision của B8, quyền
tải file, cập nhật peer sau reset và kiểm cleanup cùng A6/A13.
