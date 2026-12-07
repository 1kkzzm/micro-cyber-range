# Role B: Routing & Lab Orchestration

## Hợp đồng và quyết định

Bản thiết kế để giảng viên duyệt (B1): [ERD](06-database.md), [OpenAPI JSON](api/openapi.json), [OpenAPI YAML](api/openapi.yaml), sơ đồ lớp và trình tự bên dưới.

| Phần | Thiết kế | Lý do |
|---|---|---|
| Topology | Dùng chung schema; lỗi route, RAM và router dưới hai interface chặn lưu; kiểm asset khi có đường dẫn bundle. | B2 yêu cầu router có ít nhất hai interface logic, phù hợp mô hình router trong RFC 1812 §2.2. Preview vẫn hoạt động khi chưa upload file. Provision dùng cùng cách tính RAM với Docker, bao gồm phần VM. |
| Scenario | Lưu YAML và danh sách challenge trong một transaction. Editor gửi strong ETag qua `If-Match`; student nhận metadata và graph sau khi được giao. | Tránh hai tab đè nội dung và lộ YAML. Scenario đã có sandbox thì giữ nội dung nguồn để reset và đọc lịch sử. |
| Giao bài | Batch theo student đang hoạt động, giao lại không tạo trùng. Qua hạn vẫn được bắt đầu, dashboard hiện “Quá hạn”. | Backlog B6 không quy định khóa truy cập quá hạn. Deadline là thông tin học vụ; quyền mở lab dựa vào bài được giao, trạng thái công bố và quota. TTL quản lý tài nguyên có vòng đời riêng. |
| Bundle | Hạn 5 MiB nén, 10 MiB giải nén và 128 mục. API ghi vào volume riêng; worker mount volume đó chỉ đọc. | Không cấp quyền ghi vào các fixture git. Worker đọc bundle đã kiểm, không đọc thư mục staging. |
| Job | PostgreSQL lưu thao tác cùng transaction với sandbox, Celery chở ID. Worker đối soát job bị mất, khóa từng sandbox; khóa dọn orphan riêng. | Chống vượt quota, ghi đồng thời hoặc phát event trước commit. Redis có thể mất message mà DB vẫn biết ý định thao tác. |
| Node | Giữ container để giữ file, dựng lại veth/IP/static route. Veth Linux dùng MAC cục bộ ổn định theo interface. | Router restart đổi PID/netns; MAC giữ ổn định để láng giềng dùng tiếp ARP cache. |
| Graph | Graph REST là snapshot; WS cập nhật trạng thái. Layout lưu theo user, scenario và revision. Gọi `cy.resize()` khi banner đổi pha. | Refetch giữ layout kéo thả; resize cập nhật tọa độ chuột khi canvas dịch chuyển mà không chạy lại auto layout. |

```mermaid
classDiagram
    class Scenario {
        topology_yaml
        assets_dir
        version
        is_published
    }
    class Assignment {
        student_id
        due_at
    }
    class Sandbox {
        status
        scenario_version
        runtime_state
        expires_at
        needs_cleanup
        cleanup_blocked
    }
    class SandboxNode {
        name
        status
        student_access
    }
    class LabOperation {
        action
        node
        status
        retry_at
    }
    class Orchestrator {
        provision()
        node_action()
        teardown()
    }
    Scenario "1" -- "0..*" Assignment
    Scenario "1" -- "0..*" Sandbox
    Sandbox "1" *-- "1..*" SandboxNode
    Sandbox "1" *-- "0..*" LabOperation
    LabOperation ..> Orchestrator : executed by worker
```

```mermaid
sequenceDiagram
    participant U as Sinh viên
    participant A as API
    participant D as PostgreSQL
    participant Q as Redis broker
    participant W as Celery
    participant R as Orchestrator
    U->>A: POST /sandboxes
    A->>D: Lock quota; lưu sandbox + nodes + operation
    A->>Q: Sau commit, gửi ID của operation
    A-->>U: 202 Accepted, Location của operation
    Q->>W: ID của operation
    W->>D: Nhận operation, lock sandbox
    W->>R: Dựng routing lab
    R-->>W: Snapshot runtime
    W->>D: Commit RUNNING, thông tin node và kết quả operation
    W-->>U: provision.done qua WebSocket
```

Managed sandbox hỗ trợ topology định tuyến IPv4 và kiểm tra connectivity. Linux bridge cho phép thêm một sensor Suricata từ image đã duyệt. Sensor không có IP, route hay console, không gắn vào bridge và chỉ nhận bản sao gói tin qua `tc`. Runtime cài lại mirror khi restart sensor hoặc node nguồn. Lab có script tự chạy, profile traffic hoặc catalog tấn công không được cấp runtime qua đường này. Docker fallback dành cho dev, không hỗ trợ IDS mirror.

Stop giữ slot và TTL, reset dựng lại config ban đầu mà không kéo dài TTL. TTL bắt đầu khi lab chạy lần đầu. Destroy chỉ nhả slot sau khi dọn sạch. Bộ quét lấy cả sandbox `ERROR` còn tài nguyên khi đã hết hạn hoặc chưa bắt đầu được TTL; dọn tối đa ba lần mỗi job. Nếu vẫn lỗi, trang System ghi số sandbox cần admin xử lý và dẫn tới danh sách đã lọc. Client theo dõi kết quả từng thao tác qua URL trạng thái trả trong `Location`. File người dùng thay đổi trong container sống qua stop/start và restart, nhưng state chỉ nằm trong netns phải cấu hình lại nếu không có trong DSL.

## Chạy thử

- Seed demo bằng `CR_SEED_DEMO=1 ./setup.sh` hoặc `docker compose exec -T api python /srv/scripts/seed.py` trên stack đã chạy. Cả hai driver nhận bài static, CTF Fundamentals, Bảo vệ dịch vụ web nội bộ, Web Security Evidence Review và SOC Incident Triage. Linux bridge nhận OSPF với IDS thụ động, còn driver Docker nhận OSPF không IDS. Seed giữ các bài đã giao trước đó và chỉ in mật khẩu khi tạo tài khoản lần đầu.
- Bắt đầu với `topologies/examples/3-node-ping.yaml`. Công bố và giao bài, đăng nhập student, mở lab, thử ping xuyên router, rồi đóng lab.
- Với OSPF, nén **nội dung bên trong** `topologies/examples/ospf-routing` thành ZIP để file `topology.yaml` nằm ở gốc và các config ở `configs/`. Mở lab, kiểm cả hai router qua `show ip ospf neighbor`, route đã vào kernel, rồi ping hai chiều. Xác minh lại sau restart; hội tụ lại có thể mất vài chu kỳ hello.
- Chạy `make test-privileged` trên Linux với image host/router đã build. Ca static làm nóng ARP cache trước khi restart. Để kiểm FRR: dùng lab hai router, mỗi router có một LAN riêng và chung một mạng transit. Lần lượt chạy OSPF, eBGP với chính sách nhập/xuất chỉ cho phép LAN của hai peer, và RIPv2 với interface LAN ở chế độ passive. Với mỗi lần, kiểm `net.ipv4.ip_forward=1`, `net.ipv4.conf.eth2.rp_filter=2`, route đúng giao thức và next hop trong kernel, và ping hai chiều giữa hai host. OSPF kiểm thêm `Full` trước và sau restart.
- Giữ volume `scenario-bundles` cùng bản backup PostgreSQL để các scenario import vẫn đọc được config. Bundle chưa còn tham chiếu được giữ lại để dọn thủ công sau thời gian lưu trữ.

Bài [Scenario 2: OSPF và IDS thụ động](../topologies/scenario-02-routing-monitor/topology.yaml) giữ bài tập cấu hình `r3` giữa hai LAN và bổ sung bước quan sát cảnh báo. Host Linux đang chạy bản cũ cần build lại image sensor bằng `./images/build-all.sh ids` trước khi seed. Khi OSPF có hai láng giềng `Full` trên `r3`, ping `10.250.13.10` từ west-host. Cảnh báo `Routing lab ICMP echo observed` (SID 9000010) hiện trong mục Cảnh báo IDS của lab. Bản này dùng lưu lượng ICMP lành tính; kết quả không áp dụng cho hai fixture tấn công gốc của B4/B14. Bài BGP mở rộng (B15) là tùy chọn.

Tham chiếu thiết kế: [RFC 1812 §2.2: mô hình router](https://www.rfc-editor.org/rfc/rfc1812.html#section-2.2), [RFC 9110: If-Match và 202](https://www.rfc-editor.org/rfc/rfc9110.html), [RFC 6585: 428](https://www.rfc-editor.org/rfc/rfc6585.html), [PostgreSQL 17: locks theo hàng](https://www.postgresql.org/docs/17/explicit-locking.html), [Linux: IP sysctls](https://docs.kernel.org/networking/ip-sysctl.html), [Cytoscape.js: resize](https://js.cytoscape.org/#cy.resize) và tài liệu FRR 10.2 về [OSPF](https://docs.frrouting.org/en/stable-10.2/ospfd.html), [BGP](https://docs.frrouting.org/en/stable-10.2/bgp.html) và [RIP](https://docs.frrouting.org/en/stable-10.2/ripd.html).

## Bằng chứng nghiệm thu

- B4 — Bản IDS thụ động: đăng nhập student trên Chrome, mở bài đã seed, xác nhận ban đầu mất kết nối và sensor bị khóa console. Khôi phục OSPF, kiểm hai adjacency `Full`, kernel routes và ping hai chiều. Suricata sinh EVE alert từ ICMP echo, worker ghi một lần vào PostgreSQL, WebSocket và giao diện nhận cảnh báo. Sau restart riêng `r3` rồi restart sensor, cả hai lần đều nhận được cảnh báo mới. Student khác đọc alert nhận 403.
- B2: API validate trả `valid: false` và nêu tên router nếu chỉ có một interface; API lưu trả 422 với cùng topology. Topology có hai interface qua cả hai bước.
- B4: QA tách riêng hai đầu cuối và ba router theo sơ đồ Scenario 2. Ban đầu r1/r2 đã có adjacency `Full` nhưng r3 chưa có adjacency, chưa học được LAN đích và ping thất bại. Sau khi cấu hình lại r3 và restart, r3 có hai adjacency `Full`, r1 học LAN đích và hai đầu cuối ping được cả hai chiều. Thời gian từ lúc thao tác restart trả về đến khi quan sát đủ adjacency và route là 14,65 giây trong một lần đo trên Linux VM. Kết quả này chỉ áp dụng cho phần định tuyến; bài kết hợp với IDS chưa được nghiệm thu.
- B14: Chạy seed hai lần trên database đã migrate cho đúng 5 tài khoản demo, 2 bài đã công bố và 8 assignment duy nhất.
- Linux VM: 80 test orchestrator của repo và 3 ca kiểm FRR tạm thời pass. Chrome với PostgreSQL, Redis, Celery và Docker thật: instructor validate, preview, lưu, công bố và giao bài; student dựng lab, kéo và khôi phục layout sau reload, restart node; instructor stop, start, reset và destroy.
- Frontend: 51 test, lint và production build pass. OpenAPI 3.1 xuất lại khớp hai file đã lưu (39 paths, 49 operations).
- Backend: 196 pass; 7 ca fail cũng tái hiện trên `main` tại `a943189` (fixture/catalog Role D và desktop/terminal trên macOS). Ruff pass toàn bộ file Python của Role B; lint/format toàn repo vẫn có lỗi sẵn ở ba file Role D.
- Compose config hợp lệ. Chưa nghiệm thu cả stack bằng Compose trên Ubuntu; smoke Chrome dùng các thành phần thật chạy riêng trên macOS và Docker Linux VM.
