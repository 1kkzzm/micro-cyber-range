# Role B: Routing & Lab Orchestration

## Hợp đồng và quyết định

| Phần | Thiết kế | Lý do |
|---|---|---|
| Topology | Dùng chung schema; lỗi route và RAM chặn lưu; router ít interface chỉ cảnh báo; kiểm asset khi có đường dẫn bundle. | Preview hoạt động khi chưa upload file. Provision dùng cùng cách tính RAM với Docker, bao gồm phần VM. |
| Scenario | Lưu YAML và danh sách challenge trong một transaction. Editor gửi strong ETag qua `If-Match`; student nhận metadata và graph sau khi được giao. | Tránh hai tab đè nội dung và lộ YAML. Scenario đã có sandbox thì giữ nội dung nguồn để reset và đọc lịch sử. |
| Giao bài | Batch theo student đang hoạt động, giao lại không tạo trùng. Qua hạn vẫn được bắt đầu, dashboard hiện “Quá hạn”. | Deadline hoạt động như thông tin học vụ; TTL quản lý tài nguyên có vòng đời riêng. |
| Bundle | Hạn 5 MiB nén, 10 MiB giải nén và 128 mục. API ghi vào volume riêng; worker mount volume đó chỉ đọc. | Không cấp quyền ghi vào các fixture git. Worker đọc bundle đã kiểm, không đọc thư mục staging. |
| Job | PostgreSQL lưu thao tác cùng transaction với sandbox, Celery chở ID. Worker đối soát job bị mất, khóa từng sandbox; khóa dọn orphan riêng. | Chống vượt quota, ghi đồng thời hoặc phát event trước commit. Redis có thể mất message mà DB vẫn biết ý định thao tác. |
| Node | Giữ container để giữ file, dựng lại veth/IP/static route. Veth Linux dùng MAC cục bộ ổn định theo interface. | Router restart đổi PID/netns; MAC giữ ổn định để láng giềng dùng tiếp ARP cache. |
| Graph | Graph REST là snapshot; WS cập nhật trạng thái. Layout lưu theo user, scenario và revision. | Refetch không đổi vị trí kéo thả, reconnect lấy được trạng thái đã commit. |

```mermaid
sequenceDiagram
    participant U as Sinh viên
    participant A as API
    participant D as PostgreSQL
    participant W as Celery
    participant R as Orchestrator
    U->>A: POST /sandboxes
    A->>D: Lock quota; lưu sandbox + nodes + operation
    A-->>U: 202 Pending
    W->>D: Nhận operation, lock sandbox
    W->>R: Dựng routing lab
    R-->>W: Snapshot runtime
    W->>D: Commit RUNNING và thông tin node
    W-->>U: provision.done qua WebSocket
```

Managed sandbox hỗ trợ topology định tuyến IPv4 với image host/router/server đã cho phép và kiểm tra connectivity. Lab có script tự chạy, traffic tự động hoặc catalog tấn công không được cấp runtime qua đường này; vẫn có thể đọc và preview topology trong editor. Docker fallback phục vụ dev, không hỗ trợ nhiều sandbox cùng subnet.

Stop giữ slot và TTL, reset dựng lại config ban đầu mà không kéo dài TTL. TTL bắt đầu khi lab chạy lần đầu. Destroy chỉ nhả slot sau khi dọn sạch. Bộ quét lấy cả sandbox `ERROR` còn tài nguyên khi đã hết hạn hoặc chưa bắt đầu được TTL; dọn tối đa ba lần mỗi job. Nếu vẫn lỗi, trang System ghi số sandbox cần admin xử lý và dẫn tới danh sách đã lọc. Client theo dõi kết quả từng thao tác qua URL trạng thái trả trong `Location`. File người dùng thay đổi trong container sống qua stop/start và restart, nhưng state chỉ nằm trong netns phải cấu hình lại nếu không có trong DSL.

## Chạy thử

- Seed demo là tùy chọn: `CR_SEED_DEMO=1 ./setup.sh`. Trong hệ thống đã chạy, dùng `docker compose exec -T api python /srv/scripts/seed.py`. Seed tạo hai bài routing mẫu (static và OSPF); mật khẩu ngẫu nhiên chỉ in khi tạo tài khoản lần đầu.
- Bắt đầu với `topologies/examples/3-node-ping.yaml`. Công bố và giao bài, đăng nhập student, mở lab, thử ping xuyên router, rồi đóng lab.
- Với OSPF, nén **nội dung bên trong** `topologies/examples/ospf-routing` thành ZIP để file `topology.yaml` nằm ở gốc và các config ở `configs/`. Mở lab, kiểm cả hai router qua `show ip ospf neighbor`, route đã vào kernel, rồi ping hai chiều. Xác minh lại sau restart; hội tụ lại có thể mất vài chu kỳ hello.
- Test netns/ARP trên Linux: `make test-privileged` có ca restart router với ARP cache đã được làm nóng.
- Giữ volume `scenario-bundles` cùng bản backup PostgreSQL để các scenario import vẫn đọc được config. Bundle chưa còn tham chiếu được giữ lại để dọn thủ công sau thời gian lưu trữ.

Smoke FRR chạy BGP và RIP giữa hai router lab: cả hai route vào kernel và ping hai chiều. Bài BGP mở rộng không nằm trong mốc này.
