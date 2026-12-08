# Báo cáo Role D — cập nhật 30/11/2026

Mã nguồn hiện ở `44decac620a1737e7fc9aa196db2aca70aa7f0a8` cộng với các thay đổi chưa commit trong working tree. Các mục tiêu trong bảng dưới là mốc triển khai ban đầu; kết quả tích hợp Docker Desktop mới được ghi ở các mục sau và trong [bản acceptance](role-d-acceptance.md).

**Tích hợp mới nhất.** Passive-routing scenario sáu node đã chạy qua API instructor/student, Docker Desktop, Celery/Beat, terminal WebSocket và Chromium: sandbox RUNNING sau 6,34 giây, hai alert SID 9000010 vào DB/UI, challenge được chấm 200 điểm, quyền truy cập chéo bị từ chối và Destroy hoàn tất. D2 WAF scenario 1 cũng PASS riêng qua Orchestrator Docker. UAT-04 vẫn chậm hơn 15 giây; managed policy của B chưa nhận scenario WAF/flag/port-check. [Bằng chứng routing](data/role-d-routing-monitor-uat.json), [bằng chứng D2](data/role-d-waf-uat.json).

| Hạng mục | Thay đổi trong lần này | Bằng chứng và giới hạn |
|---|---|---|
| D2 — WAF | ModSecurity/CRS và cấu hình scenario 1. | Docker Desktop: 4-node Orchestrator UAT PASS; baseline SQLi 200/flag present, bật block thì SQLi 403/flag absent, legit 200. Managed policy integration remains open. |
| D3–D4 — IDS | tc mirred → Suricata, local signatures. | Passive-routing topology thật ghi SID 9000010 qua eth1/EVE/DB/browser. Các signature/case D4 khác chưa đủ bằng chứng. |
| D7 — tiếp nhận alert | Beat đọc EVE theo inode/offset, PostgreSQL chống ghi trùng, API/WS/browser hiển thị alert. | Pipeline live sensor → EVE → Beat → DB → Chromium đạt trên passive-routing lab; rotation/concurrency stress còn mở. |
| D8–D9 — check và flag | Lập kế hoạch check, bảo vệ dữ liệu flag và copy asset. | Defensive suites, config validation, user/mode checks đạt; managed policy hiện không nhận scenario WAF/flag. |
| D10, một phần D13 — điểm | Nộp flag, hidden checks, one-time Award, leaderboard, manual grade. | PostgreSQL race worker/manual-grade regression pass. Live routing ghi 200 điểm; latency 26,46 giây với lịch Beat 5 giây, vượt mốc UAT-04 15 giây. |
| D11–D12 — giao diện | Challenges/scoreboard, alert UI và panel instructor. | Chromium hiển thị alert live, challenge solved và score 200; attack/campaign output qua panel chưa nghiệm thu live. |
| D14 — dữ liệu kiểm thử | Benchmark, acceptance matrix và hướng dẫn tái lập. | Historical CSV được kiểm lại; live UAT evidence có ở `data/`. UAT-01/05 và ngưỡng latency UAT-04 còn mở. |

**Phần còn mở.** UAT-01 cần host Linux sạch; UAT-04 cần trace và rút ngắn latency; UAT-05 cần SID 9000002 cùng output instructor; UAT-09 cần bao phủ thêm endpoint. Managed runtime chưa nhận WAF/flag/port-check; traffic và attack/campaign đã có policy managed từ 08/12/2026 nhưng D15/D16 chưa có lượt nghiệm thu runtime. Hướng dẫn chạy và từng giới hạn ở [hướng dẫn Role D](../instructions-role-d.md), kết quả kiểm mới ở [09 §5.29](../09-testing-benchmarks.md#529-adversary-campaign-trên-luồng-managed-triển-khai-08122026).

**Fixture bàn giao đang chạy.** Sinh viên `d-af2e02b5b32a-0`, sandbox `b2ce954c-a52c-4384-83a3-c2ccbad6b1e7`, scenario `e96482c3-7391-41cf-87a1-cf49d3662231`. Trên DB local, tài khoản này có 50 điểm và một alert fixture. Mật khẩu demo được cung cấp trong tin nhắn bàn giao. Có thể tạo fixture mới với mật khẩu tự chọn theo hướng dẫn.

## Độ trễ scoreboard

Qua nginx tại 127.0.0.1:18082, một client HTTP giữ kết nối gửi tuần tự 500 GET /api/v1/scoreboard có JWT. Cả 500 trả 200 và có dòng sinh viên demo đạt 50 điểm. P50 9.20 ms, p95 12.94 ms, p99 17.01 ms, tối đa 30.14 ms. Phân vị p95/p99 lấy theo nearest rank. Đây là phép đo trên DB fixture, một client, một endpoint. [500 mẫu gốc](data/scoreboard_latency.csv)

![Phân phối tích lũy độ trễ của 500 yêu cầu scoreboard; 95% hoàn thành trong 12,94 ms.](data/scoreboard_latency.png)

### D7 — kiểm thử với Suricata thật

Đã bắt một ICMP echo request/reply trên loopback trong network namespace riêng và cho Suricata 7.0.8 đọc lại PCAP với rule thử SID 9901051. Phát hiện EVE bị ghi vào /eve.json trong khi worker đọc /var/log/suricata/eve.json. Đã sửa filename thành đường dẫn tuyệt đối trong images/ids/suricata.yaml và build lại image kiểm thử. Với cấu hình đã sửa, bộ đọc ingest_node dùng Docker SDK đọc trực tiếp từ sensor, ghi 1 alert trong lần đầu và 0 trong lần đọc lại. API qua nginx trả HTTP 200 cho sinh viên demo và hiển thị đúng 1 bản ghi SID 9901051 cùng alert fixture có trước. Bài thử gọi trực tiếp bộ đọc, chưa bao phủ lịch Celery Beat và capture live qua interface mirror.

### Chấm tay

Endpoint POST /sandboxes/{id}/grade nhận challenge_key, dùng quyền staff và ghi điểm của challenge cho chủ sandbox. Bản ghi audit lưu người chấm, sandbox, challenge và điểm trong cùng giao dịch với award. Test qua FastAPI + SQLite xác nhận student nhận 403, challenge thiếu nhận 404, giảng viên cộng 30 điểm và gửi lại cộng 0; đúng một sự kiện được yêu cầu phát. Tám test trong test_defensive_checks.py đạt. Đã cập nhật OpenAPI và kiểu TypeScript.

### D13 — chấm firewall có chọn lọc

Scenario 2 giữ nguyên challenge block-attacker-ssh trị giá 200 điểm. Khi import topology mới, service lưu thêm điều kiện ẩn cho phép h1 kết nối TCP/22 đến srv1. Worker yêu cầu cả hai điều kiện đạt trong cùng lượt chấm; API challenge chỉ hiển thị kết quả chung. Test dùng YAML thực tế, runtime giả và DB SQLite. Khi cả hai nguồn đều bị chặn, điểm là 0; khi chỉ nguồn bị cấm không kết nối được, điểm là 200. Cả 10 test trong test_defensive_checks.py đạt. Scenario đã import theo phiên bản cũ vẫn dùng spec đã lưu; cần cập nhật scenario để áp dụng tiêu chí mới. Chưa chạy UAT trên firewall của topology OSPF thật.

### D6 — traffic DNS

Generator chọn một trong ba tên nội bộ dưới miền lab, gửi truy vấn A tới IP server cấu hình và ghi cả mã trạng thái DNS lẫn câu trả lời. Mỗi truy vấn có một lần thử, timeout 2 giây. CLI kiểm tra định dạng rate và IP của profile DNS trước khi chạy. Đã build image cyberrange/traffic:role-d-verify và chạy trong container không nối mạng ngoài. DNS server thử trên loopback nhận truy vấn www.lab., phản hồi NOERROR với A 192.0.2.5. Sau SIGTERM, số truy vấn giữ nguyên trong 2 giây. Bài thử xác nhận vòng đời tiến trình CLI; API start/stop và autostart khi provision vẫn còn mở.

### D11 — truyền sự kiện qua WebSocket scoreboard

Test test_scoreboard_ws.py mở route ASGI /ws/scoreboard, chờ subscription sẵn sàng, phát score.updated qua event_bus và kiểm tra frame ứng dụng gửi về có đúng loại sự kiện, user_id và 200 điểm. Test đạt với Redis giả lập và vé xác thực fixture chỉ trong tiến trình pytest. Kết quả xác nhận phần chuyển tiếp; cấp vé thật, kết nối qua nginx và cập nhật trên trình duyệt vẫn cần kiểm thử tích hợp với C.

### D14 — số liệu do A và C bàn giao

| Chỉ số | Điều kiện | Kết quả nguồn | Bằng chứng |
|---|---|---|---|
| Thời gian dựng mạng | Scenario 1, chỉ dựng mạng, image server thay WAF; VM Ubuntu 4 vCPU, 6 GB | Trung bình 0,35 s khi nền tảng tắt; 0,83 s khi chạy trong worker có hardening | [Báo cáo A · 24615a2](https://github.com/1kkzzm/micro-cyber-range/blob/24615a24c96f325fee622be8d53f1f4833533b0a/docs/09-testing-benchmarks.md) |
| RAM | 5 node idle và 6 service; ba mẫu | 491 ± 8 MB tổng, riêng sandbox 45,7 MB | [Báo cáo A · 24615a2](https://github.com/1kkzzm/micro-cyber-range/blob/24615a24c96f325fee622be8d53f1f4833533b0a/docs/09-testing-benchmarks.md) |
| Terminal | 200 phím/lượt, ba lượt | p95 lần lượt 5,26 / 6,68 / 5,85 ms; 0 timeout | [Báo cáo C10 và C4 · 7f15d52](https://github.com/1kkzzm/micro-cyber-range/blob/7f15d521a0e83a08a86ef05ed2021d9b4dd1a9fb/docs/pr/feat-67-terminal-latency.md) |
| Event WebSocket | 200 mẫu/lượt, ba lượt | p95 lần lượt 4,70 / 3,34 / 5,24 ms | [Báo cáo C10 và C4 · 7f15d52](https://github.com/1kkzzm/micro-cyber-range/blob/7f15d521a0e83a08a86ef05ed2021d9b4dd1a9fb/docs/pr/feat-67-terminal-latency.md) |
| REST | 100 GET/endpoint/lượt, ba lượt | Trung bình p95 thấp nhất /auth/me 13,23 ms, cao nhất /health/ready 34,46 ms; cả năm endpoint có 0 lỗi | [Báo cáo C11 · 6d87a46](https://github.com/1kkzzm/micro-cyber-range/blob/6d87a46bb31bbf321ff919b396dbb519938ceee1/docs/pr/feat-68-api-latency.md) |

Bảng dùng số tổng hợp từ đúng commit đã dẫn. Phép đo scoreboard của D có CSV từng request ở trên. Số liệu của A chưa bao gồm provision đầy đủ với WAF thật, copy flag và IDS mirror. Số liệu WS của C phản ánh bản tích hợp trên nhánh C; UAT phối hợp trên bản bàn giao cuối vẫn còn mở.

**Kiểm chứng lưu trữ D13.** Sau khi build lại stack scoring, đã parse YAML scenario 2, gọi challenges_from_topology, flush vào PostgreSQL, xóa identity map và đọc lại bằng SELECT. DB trả đủ 4 challenge; block-attacker-ssh trị giá 200 điểm, có check port_closed và hidden check port_open từ h1 tới 10.20.2.10:22. Đã rollback và kiểm tra bản ghi scenario thử không còn. Luồng API import và scripts/seed.py của B hiện vẫn là stub.

### D11/D12 — chuyển sandbox trong giao diện

LabPage dùng sandbox ID làm React key để mỗi sandbox có form flag, log sự kiện và tab terminal riêng trong phiên điều hướng. Panel giảng viên chỉ mount khi vai trò đã xác định là instructor hoặc admin. Test điều hướng dùng hai sandbox có cùng challenge key, nhập flag nháp trong A rồi mở B và xác nhận ô nhập trống. Build TypeScript/Vite thành công, 8 test frontend đạt.

### D1 — kiểm tra host và server

Đã build images/host và images/server từ working tree, chạy server bằng entrypoint mặc định và host bằng user student trên một Docker network internal. Từ host, DNS phân giải được lab-server, ping nhận 1/1 phản hồi, kết nối TCP/22 thành công và GET / trả HTTP 404. Cả sshd -t và nginx -t đạt. HTTP 404 xác nhận nginx đang trả lời nhưng đường dẫn gốc chưa phục vụ nội dung; phép đo TCP/22 chỉ xác nhận cổng lắng nghe. Container và mạng thử đã được dọn sau phép đo.

### D6 — profile mixed

Đã sửa generator để HTTP giữ URL và cổng, DNS và ICMP dùng hostname tách từ URL. Đã build image rồi chạy CLI mixed ở 2 lượt/s với URL http://127.0.0.1:8085 trong container cô lập. HTTP trả 200, DNS trả NOERROR và ping nhận phản hồi. Kiểm thử dùng dịch vụ HTTP và DNS thật trên loopback; API điều khiển và autostart vẫn còn mở.

### D12 — cập nhật bảng alert khi nhận sự kiện

LabPage yêu cầu tải lại danh sách alert của sandbox đang mở ngay khi nhận ids.alert. Polling 5 giây vẫn giúp đồng bộ sau khi mất kết nối. Test component phát một event fixture vào callback đang đăng ký và xác nhận bảng yêu cầu refetch một lần. Build thành công, 9 test frontend đạt. Vé WS của C vẫn cần kiểm chứng trong luồng trình duyệt đầu cuối.

### D7 — lỗi dữ liệu ở giữa batch EVE

Mỗi INSERT alert dùng savepoint. Khi PostgreSQL trả DataError, worker bỏ qua bản ghi lỗi và tiếp tục xử lý batch; lỗi kết nối vẫn truyền ra ngoài. Smoke test trên stack vừa build đặt một dòng có severity vượt giới hạn INTEGER trước một alert hợp lệ. API trả đúng một alert hợp lệ; đọc lại và xóa cursor rồi đọc lại đều không tạo thêm bản ghi. Smoke scoring và Ruff cũng đạt.

### D2 — proxy với cấu hình thật của scenario 1

Đã copy nguyên waf-default.conf của scenario 1 vào image WAF, chạy nginx -t và reload. Trong network namespace riêng, một listener fixture trên 10.10.2.10:5000 trả marker role-d-healthy. GET /health qua WAF cổng 80 trả đúng marker. Lần thử với một upstream riêng chưa lắng nghe trả 502; phép thử thành công dùng listener thứ hai trong cùng Nginx. Kết quả xác nhận cấu hình proxy và đường HTTP bình thường, chưa nghiệm thu topology nhiều node do orchestrator dựng.

### D3 — bắt trực tiếp frame qua mirror

Trong network namespace Docker riêng, tạo hai cặp veth, gắn filter ingress matchall với tc mirred từ đầu nhận của cặp nguồn sang đầu gửi của cặp sensor. Chạy entrypoint thật của image IDS trên eth1, dùng một rule kiểm thử ICMP echo (SID 9901052), gửi một Ethernet frame chứa echo request từ cặp nguồn. Suricata chạy AF_PACKET và ghi alert vào /var/log/suricata/eve.json với in_iface=eth1, src_ip=192.0.2.1, dest_ip=192.0.2.2. Đã kiểm tra file sau khi dừng sensor để flush log và dọn container. Xác nhận đoạn mirror → sensor → EVE; chưa đo thời gian flush khi đang chạy và chưa nối Celery Beat trong phép thử này.

### D11 — đồng bộ sau khi mất WebSocket

Khi WebSocket scoreboard mở hoặc kết nối lại, trang yêu cầu lấy snapshot điểm mới từ REST. Test React dùng socket và timer giả để đóng kết nối rồi mở socket thứ hai, xác nhận có refetch sau mỗi lần mở mà không cần thêm award. Build thành công và cả 10 test frontend đạt. Luồng xác thực ticket thật qua nginx vẫn phụ thuộc C.

### D11 — vé thật từ nhánh C

Đã chạy một API tạm trên loopback với backend origin/feat/61-ws-events (1a88a24) và các module scoring của D. Dùng token của sinh viên demo do stack D cấp, gọi endpoint cấp vé của C và mở WebSocket /ws/scoreboard. Service D đọc tổng điểm thật từ PostgreSQL, phát score.updated qua Redis, client nhận 50 điểm. Mở kết nối thứ hai bằng cùng vé nhận close code 4401. Phép thử dùng client WebSocket Python kết nối thẳng API; chưa thử trình duyệt qua nginx trong cấu hình ghép. Readiness tổng hợp của C trả 503 do container thử không có Docker socket. Container tạm đã dọn, các nhánh không được merge.

### D10 — lịch sử check trên trang Lab

Endpoint danh sách challenge lọc kết quả gần nhất của từng challenge tại DB trước khi trả về backend, với thứ tự checked_at và id để xử lý cả timestamp trùng nhau. Test HTTP dùng hai sandbox cùng scenario, một sandbox có nhiều lần chấm và sandbox còn lại có bản ghi mới hơn; API lấy đúng kết quả mới nhất của sandbox được yêu cầu. Cả 11 test trong test_defensive_checks.py đạt trên SQLite. Chưa đo thời gian truy vấn với lịch sử lớn.

### D7 — thu alert theo lịch Celery Beat

Trong stack scoring, tạo tạm một sandbox RUNNING, một SandboxNode kind=ids và file EVE có một alert fixture SID 9901060 bên trong container sensor. Khởi động worker thật với Beat, chỉ bật lịch ingest-ids-alerts của repo, dùng Redis DB 13 riêng. Beat gửi task, worker tìm sensor từ PostgreSQL, đọc file qua Docker SDK và báo đã ghi 1 alert trong 0,44 giây. Sau thêm 6 giây, PostgreSQL vẫn chỉ có một alert cho sandbox đó. Đã dọn worker, sensor và sandbox thử. Phép thử bao phủ lịch và worker; EVE đầu vào được tạo sẵn.

### D14 — đối chiếu 10 ca UAT của nhóm

Tiêu chí lấy từ [kế hoạch UAT](../09-testing-benchmarks.md). Lần chạy lại smoke trên stack scoring tạo sandbox ba60b7dc-8923-4258-ac01-d1e6d0695b28 cho sinh viên thử. Trạng thái dưới đây áp dụng cho bằng chứng đã thu trên nhánh D.

| Ca | Trạng thái | Bằng chứng hoặc điều kiện còn thiếu |
|---|---|---|
| UAT-01 | Chưa nghiệm thu | Stack scoring dùng cổng riêng. Cần chạy setup trên Ubuntu sạch và đăng nhập admin ở 8080. |
| UAT-02 | Đạt qua luồng instructor API trên scenario 2 | Import ZIP, publish bằng If-Match và giao bài thành công; xem [bằng chứng tích hợp](data/role-d-routing-monitor-uat.json). Lượt cũ chỉ validate/preview, multipart trả 501 trước khi merge B. |
| UAT-03 | Đạt trên Docker Desktop | Sinh viên tạo sandbox qua API; RUNNING sau 6,34 giây và graph hiện sensor inaccessible. |
| UAT-04 | Chức năng đạt, giới hạn thời gian chưa đạt | Lượt đầu mất 28,32 giây. Đặt `CR_CHECK_INTERVAL_SECONDS=5` trong lần chạy lại và xác nhận Beat load lịch 5 giây; kết quả vẫn mất 26,46 giây, vượt ngưỡng 15 giây. Cấu hình r3 qua terminal WebSocket, check đạt, scoreboard 200 và alert SID 9000010 xuất hiện. |
| UAT-05 | Chưa nghiệm thu | Các thử nghiệm sensor dùng marker riêng; chưa có bằng chứng cho SID 9000002 cùng output trên UI ở ca này. |
| UAT-06 | Đạt qua worker với rule trên r3 | Dùng ba router FRRouting và năm segment của scenario 2. Chặn SSH của cả hai client trên r3 cho 0 điểm firewall. Cho h1 qua và giữ chặn client còn lại cho đúng một award 200 điểm. [Điều kiện thử](#d13--firewall-trên-r3-của-scenario-2). |
| UAT-07 | Đạt qua API | Hai sinh viên có sandbox riêng cùng scenario. Nộp flag từ sandbox thứ hai cho sandbox thứ nhất trả correct=false và DB có audit integrity.flag_shared. |
| UAT-08 | Đạt trong phạm vi sandbox | Destroy qua API hoàn tất; kiểm tra scope sandbox thấy 0 container và 0 bridge/veth. |
| UAT-09 | Một phần | Alerts, challenges và topology của sandbox khác trả 403; chưa bao phủ mọi endpoint sandbox. |
| UAT-10 | Đạt qua WebSocket trên nhánh C | API tạm dùng backend C6 (a895b10), PostgreSQL và Redis thật. Sinh viên sở hữu sandbox dùng vé hợp lệ mở terminal srv1, socket đóng 4403. Cờ student_access lấy từ YAML scenario 2. Node là bản ghi fixture; kết nối đi thẳng API, không mở shell. |

### D6 — điều khiển từng profile trong node traffic

Generator hỗ trợ start/stop theo tên qua Unix socket trong namespace của node. Start cùng tên giữ một tiến trình, stop profile đã dừng vẫn thành công. Kiểm thử bằng image build từ source, network none, root filesystem chỉ đọc: start one hai lần và two một lần tạo đúng hai tiến trình; stop one hai lần còn đúng một; stop two còn 0. Mặc định run foreground vẫn dùng được. Đây là phần điều khiển trong node, chưa nối endpoint REST hoặc provisioning.

### D6 — worker điều khiển profile khai báo trong YAML

Hai task start_traffic và stop_traffic dùng scenario của sandbox RUNNING để tìm profile, suy ra container nguồn theo sandbox ID và gọi generator với argv cố định. Khi start, worker chấp nhận IP của interface khai báo và giới hạn 2 lượt/giây cho traffic nền; HTTP generator bỏ qua proxy môi trường và không theo redirect. Đã kiểm tra tạo lệnh start/stop từ cả hai topology và từ chối IP ngoài topology, Ruff đạt. Chưa chạy task end-to-end trên node đã provision. Image host của h1 trong scenario 2 hiện chưa chứa generator. REST và autostart còn mở.

### D6 — generator trên h1

Image host hiện có python3 và dùng chung file traffic_gen.py với image traffic. Lệnh build host dùng context images, các image khác giữ context riêng. Đã build tag host:d6-verify và chạy bằng user student với root filesystem chỉ đọc, network none. Start profile h1-ping-srv trên loopback tạo tiến trình ICMP; stop theo tên kết thúc tiến trình. Đây là phép thử vòng đời trên image h1; đường mạng OSPF tới srv1 chưa được thử trong lượt này.

### D6 — REST start/stop

Endpoint dành cho staff kiểm tra sandbox RUNNING và profile của scenario, lưu yêu cầu rồi gửi ID vào Celery. Worker chỉ xử lý bản ghi kind=traffic, ghi kết quả để giảng viên xem lịch sử. Test FastAPI + SQLite xác nhận 403 với student, 404 với profile thiếu, 202 với profile hợp lệ và trạng thái succeeded sau worker. Giao lại cùng ID không gọi generator lần hai. Broker và thao tác Docker được mock trong ca này. Autostart vẫn chờ tích hợp provisioning.

### D6 — REST tới tiến trình trong node thật

Đã build lại stack và chạy hai request với JWT giảng viên thử, API FastAPI, PostgreSQL, Redis broker, worker Celery và Docker node h1. Worker đọc profile h1-ping-srv từ nguyên YAML scenario 2. POST start trả 202, lịch sử chuyển sang succeeded và trong node có đúng 1 generator ICMP. POST stop trả 202, lịch sử succeeded và còn 0 generator. Dùng network none với IP đích gắn loopback để thử vòng đời; chưa kiểm tra lưu lượng đi qua OSPF. Đã dọn node, worker, scenario, sandbox và user tạm. Stack mặc định không chạy worker này.

### D6 — autostart trong orchestrator

Engine khởi động các profile autostart sau khi đã nối mạng, áp dụng route và thiết lập mirror. REST/worker và engine dùng cùng hàm dựng lệnh. Exit code lỗi làm provision chuyển sang luồng rollback hiện có. Test qua entry point provision với YAML scenario 2 và runtime giả xác nhận h1 nhận đúng một lệnh khi bật và không nhận lệnh nào khi tắt. 11 test engine và test REST traffic đều đạt. Chưa nghiệm thu toàn bộ provisioning của B trên node OSPF thật.

### D6 — tên node và kiểm tra SSH

Bộ dựng lệnh dùng IP khai báo trong topology khi target là tên node có đúng một IP. Test với srv1 của scenario 2 xác nhận URL giữ cổng 8080 và đường dẫn /health, còn profile SSH nhận 10.20.2.10. Profile SSH mở kết nối tới cổng 22, đọc identification string rồi đóng trước bước xác thực. Trong Docker network internal, CLI nhận kết quả SSH srv1: ready từ image server thật.

### D4 — kiểm chứng rule ICMP 9000006

Suricata đọc hai PCAP tổng hợp ngoại tuyến, cùng một nguồn 192.0.2.1 và một đích 10.0.0.1. Hai file có cùng 19 echo request đầu tiên, cách nhau 100 ms; file thứ hai có thêm request thứ 20. Dùng local.rules nguyên bản của image và khởi chạy sensor mới cho mỗi file. EVE có 0 alert SID 9000006 ở 19 gói và đúng 1 ở 20 gói. Điều này xác nhận ngưỡng đếm theo nguồn; riêng chữ ký này có thể kích hoạt dù chỉ ping một đích. [PCAP dưới ngưỡng](../../tests/fixtures/ids/icmp-below-threshold.pcap) · [PCAP tại ngưỡng](../../tests/fixtures/ids/icmp-at-threshold.pcap).

SID 9000006 revision 2 mang tên “CR - Elevated ICMP echo request rate”. Đã build lại image từ local.rules và chạy lại hai PCAP: dưới ngưỡng trả danh sách rỗng, tại ngưỡng trả đúng một bản ghi với tên mới và rev=2. Tên alert mô tả tần suất echo request mà sensor quan sát được.

### D9 — cấp file và flag trên hai container thật

Đã gọi bước copy của engine với DockerRuntime, hai container host network none và hai sandbox ID riêng. File asset đọc lại đúng nội dung và mode 0600; flag có mode 0640, verifier chấp nhận flag của chính sandbox và từ chối cùng giá trị khi dùng ID sandbox còn lại. Phép thử chỉ in kết quả, không in giá trị flag. Đã dọn hai container. Bước này kiểm chứng Docker put_archive; worker provisioning của B chưa tham gia.

### D13 — chấm firewall thật

Trong Docker network internal riêng, hai client đều kết nối được cổng SSH của server trước khi áp dụng chính sách. Dùng challenge block-attacker-ssh từ YAML scenario 2 và gọi run_checks với DockerRuntime và PostgreSQL thật. Khi INPUT trên server chặn cả hai client, worker trả passed=false và DB có 0 điểm. Khi cho phép h1 nhưng tiếp tục chặn client còn lại, worker trả passed=true và DB có 200 điểm. Đã dọn container, network và fixture DB. Firewall thử đặt trên server; UAT-06 yêu cầu đặt rule trên r3 của topology OSPF nên vẫn còn mở.

### D11 — form challenge

Trang Lab hiển thị mô tả, gợi ý do scenario cung cấp và thông báo riêng khi API báo challenge đã được cộng điểm. Nút nộp khóa trong khi gửi hoặc khi flag chỉ chứa khoảng trắng. Test component xác nhận flag rỗng bị chặn, flag hợp lệ được trim và gắn đúng challenge_key, gợi ý mở được. Cả 11 test frontend đạt.

### D11 và D12 — chấm điểm và xem alert trên Chromium

Trước lần sửa này, trang Lab giữ kết quả challenge cũ khi worker chấm xong. Trang hiện gọi lại API challenges của sandbox đang mở khi nhận `check.result` và khi WebSocket mở hoặc kết nối lại. Test component kích hoạt hai callback và kiểm tra số lần tải lại. Đã build TypeScript/Vite và chạy toàn bộ 12 test frontend thành công.

Đã chạy Chromium headless 158 qua nginx của stack scoring, đăng nhập bằng form với một sinh viên mới và mở trang Lab. Sandbox có một challenge flag trị giá 35 điểm cùng một alert mẫu đã ghi sẵn trong PostgreSQL. Trình duyệt hiển thị đúng chữ ký và hai địa chỉ IP. Nộp giá trị sai hiển thị “Sai flag”. Nộp flag HMAC đúng hiển thị “Chính xác! +35” và đóng ô nộp của challenge đã giải. Mở Scoreboard thấy đúng dòng sinh viên với 1 challenge và 35 điểm. Đã dọn tài khoản, scenario và sandbox của phép thử này. Stack vẫn chạy cho người dùng.

Phép thử trình duyệt dùng REST thật cho đăng nhập, nộp bài, đọc alert và bảng điểm.

### D7, D11 và D12 — từ worker và sensor đến trình duyệt

Ghép tạm các module backend thay đổi ở C4 (`origin/feat/61-ws-events`, `1a88a24`) với mã D, dùng nginx riêng và Chromium đăng nhập bằng form. Giữ nguyên nhánh Git. PostgreSQL và Redis chạy trong stack scoring. Worker Celery chỉ nghe hàng đợi thử, Beat chỉ lên lịch thu alert mỗi 5 giây. API ghép trả 503 ở readiness tổng hợp vì container API thiếu Docker socket. Worker có quyền đọc node Docker.

| Luồng | Thao tác và kết quả quan sát |
|---|---|
| Worker → Lab và Scoreboard | Mở đồng thời Lab và Scoreboard cho một sinh viên mới. Sau khi Redis có subscriber ở cả hai kênh, gửi task `run_checks` vào hàng đợi thử. Worker đọc `/etc/os-release` trên node host cô lập. PostgreSQL có một check đạt và một award 40 điểm. Scoreboard đang mở xuất hiện dòng sinh viên với 1 challenge và 40 điểm. Lab nhận `check.result` và hiển thị challenge đã giải. |
| Mirror → IDS → Beat → Lab | Khi trang Lab đang mở, gửi một ICMP echo request trong network namespace riêng. `tc mirred` chuyển bản sao đến eth1 của Suricata. EVE ghi SID thử 9901171, nguồn 192.0.2.1, đích 192.0.2.2. Beat gọi worker thu EVE. PostgreSQL có đúng một alert khớp. Chromium hiển thị sự kiện `ids.alert` và đúng một dòng “Role D mirror echo” với hai IP trên. |

Phép thử bắt đầu từ sandbox và node fixture. Provisioning của B, mạng OSPF và chữ ký SID 9000002 trong UAT-05 vẫn cần nghiệm thu riêng.

### D13 — firewall trên r3 của scenario 2

Lần đầu dựng qua engine, lệnh khởi động lại FRR làm container r1 thoát với mã 137. Đã chuyển cả ba router sang nạp cấu hình bằng `vtysh -f /etc/frr/frr.conf` và đặt LF cho file `images/router/daemons` mà shell đọc. Đã build lại image router và host. Engine dựng bảy node trên năm Linux bridge trong namespace riêng và hoàn thành sau 8,12 giây. Cấu hình thử giữ địa chỉ và vai trò định tuyến của YAML, dùng image host cho client kiểm tra bị chặn, bỏ thông tin đăng nhập yếu trên srv1 và chỉ nạp các challenge kiểm tra phòng thủ.

| Trạng thái trong lab | Kết quả của worker và PostgreSQL |
|---|---|
| r3 chưa chạy OSPF | Cả ba check đều trượt. Sandbox có 0 award. |
| r3 có đủ hai neighbor Full, hai client tới được TCP/22 của srv1 | Check kết nối được 200 điểm và check neighbor được 100. Check firewall vẫn trượt. Từ lúc gửi cấu hình đến khi đọc lại điểm mất 10,35 giây trong một lần đo. Profile ICMP của h1 cũng được engine tự khởi động. |
| r3 chặn chuyển tiếp TCP/22 từ cả hai client tới srv1 | Điều kiện ẩn cho h1 trượt. Điểm firewall là 0. |
| r3 cho h1 qua, tiếp tục chặn client còn lại | Firewall đạt 200 điểm. Chấm lại không thêm award. Tổng cuối là 500 điểm từ ba challenge. |

Phép thử dùng `Orchestrator.provision`, hàm worker `run_checks` và PostgreSQL của stack D. Engine đã dọn container sau lượt chạy và fixture DB đã được xóa. Thời gian trên chưa bao gồm việc sinh viên mở terminal qua C hoặc chờ lịch Beat.

### CI Backend + Orchestrator trên f954db6

Đã chạy lại các bước của job trong worktree Linux tách biệt tạo từ commit push, áp dụng các thay đổi lint và fixture đang có ở nhánh D. GitHub API trả 404 khi đọc danh sách Actions của origin bằng quyền hiện có. Các số dưới đây là kết quả local.

| Bước của CI | Kết quả |
|---|---|
| Đồng bộ môi trường | `uv sync --all-packages --frozen` thành công. |
| Ruff 0.17.4 | Ban đầu có lỗi thứ tự import I001 và ba file cần kiểm tra định dạng. Sau khi sắp import và format, lint đạt, 99 file đúng định dạng. |
| Orchestrator | 73 test đạt. Theo cấu hình mặc định, 3 test privileged nằm ngoài lượt chạy CI. |
| Backend | Lượt đầu có 5 test lỗi và 41 đạt. Đã sửa kiểu UUID của dữ liệu thử và tách slug cho từng scenario mẫu. Bản chạy cuối bao gồm thay đổi đồng thời trong working tree về việc tạo user fixture và catalog. Cả 46 test đạt, coverage 81%. |
| OpenAPI | Tại commit gốc, kết quả export chênh 51 dòng JSON và 37 dòng YAML. Bước so sánh hợp đồng API vẫn phát hiện khác biệt. |
| Validate topology | Cả hai scenario và hai topology ví dụ đều đạt. |

Job Docker khai báo phụ thuộc cả backend và frontend. Khi backend lỗi, GitHub bỏ qua job Docker. Trạng thái chạy trên GitHub cần được xác nhận bằng một lượt CI mới sau khi thay đổi được đưa lên nhánh.

### Merge main vào Role D ngày 30/11/2026

Đã fetch origin và fast-forward nhánh local `feat/role-d-security-scoring` từ `f954db6` tới `a943189` của `origin/main`. PR #128 đưa phiên đăng nhập, WebSocket, terminal và desktop của C vào main. Đã kiểm tra SHA-256 của sáu file có thay đổi nội dung local trước và ngay sau merge. Cả sáu trùng khớp. Sau đó đã bổ sung mốc bàn giao vào hướng dẫn và báo cáo. Nhánh D trên origin vẫn ở `f954db6`.

Kiểm thử trong thư mục tạm từ cây Git sau merge, có áp dụng sáu file local. Backend đạt 194 test, coverage 85,55%. Orchestrator đạt 73 test, 3 test privileged nằm ngoài lượt chạy. Frontend build thành công, 49 test đạt. Ruff, ESLint, đối chiếu kiểu TypeScript với OpenAPI đã lưu và kiểm tra cấu hình Compose mặc định, GUI và scoring đều đạt. Kết quả OpenAPI JSON và YAML sinh từ backend vẫn khác hai file đã lưu. Đây là kết quả local.

### Kiểm tra stack scoring độc lập sau merge

Stack D chỉ dùng PostgreSQL và Redis để chạy các luồng scoring. Sau khi ghép C, healthcheck của API mặc định yêu cầu cả Docker, trong khi Compose scoring không cấp Docker socket. Đã cấu hình readiness theo dependency của stack. Probe mặc định của bản đầy đủ vẫn trả 503 khi Docker lỗi. Trong stack D, Redis lỗi vẫn làm readiness trả 503. Toàn bộ 19 test trong `test_auth_session.py` đạt, gồm ca hồi quy mới.

Chạy lại lệnh `up -d --build --wait` trên stack D thành công. Qua nginx, readiness trả HTTP 200 với `db=ok`, `redis=ok` và `docker=not_required`. Smoke test đạt cả hai nhóm chấm điểm và tiếp nhận alert. Chromium 158 đăng nhập, đọc alert mẫu trong Lab, nộp sai rồi nộp đúng flag và xác nhận 1 challenge, 35 điểm trên Scoreboard. Đã xóa fixture riêng của bài Chromium. Bài smoke tạo và giữ fixture trong DB scoring theo hành vi của script.

### D11 — khôi phục điểm sau khi mất kết nối trên bản đã merge

Trên stack scoring của nhánh D tại `a943189` với bản sửa readiness local, Chromium mở Scoreboard qua nginx. Một proxy TCP chỉ phục vụ trình duyệt thử cho phép ngắt và khôi phục đường truyền trong khi PostgreSQL, Redis, API và nginx vẫn chạy. Ban đầu chưa có dòng điểm của sinh viên fixture.

1. Trình duyệt ghi nhận handshake HTTP 101 cho WebSocket scoreboard. Ngắt proxy và xác nhận sự kiện đóng chính socket đó.
2. Khi trình duyệt vẫn mất kết nối, một client khác nộp flag hợp lệ qua API cho sinh viên fixture. API trả 35 điểm. Kiểm tra DOM lúc này vẫn chưa có dòng điểm của sinh viên.
3. Khôi phục đường truyền. Chromium ghi nhận handshake 101 trên kết nối mới. Cùng trang đang mở tự hiển thị đúng 1 challenge và 35 điểm. Giá trị `performance.timeOrigin` giữ nguyên suốt phép thử, xác nhận trang không reload.

Đã dọn tài khoản, sandbox và scenario thử. Kết quả xác nhận khả năng lấy lại điểm bị bỏ lỡ khi mất kết nối trên bản đã merge.

### CI — đồng bộ OpenAPI và kiểu TypeScript

Đã sinh lại JSON/YAML bằng `scripts/export_openapi.py` và kiểu frontend bằng `npm run gen:api`. Hợp đồng hiện có 37 đường dẫn và 46 operation. Các khác biệt với bản đã lưu gồm một endpoint có sẵn trong backend và mô tả của hai endpoint. Các file được cập nhật bằng trình sinh của repo.

| Bước kiểm tra trên cây mã sau merge và thay đổi local | Kết quả |
|---|---|
| `uv sync --all-packages --frozen` | Đạt. |
| Ruff lint và format | Đạt, 118 file đúng định dạng. |
| Backend | 195 test đạt, coverage 85,59%, vượt ngưỡng 70% của repo. |
| Orchestrator | 73 test đạt, 3 test privileged được loại theo cấu hình CI. Đã chạy lại bộ này sau sửa mode flag. |
| OpenAPI | Sinh lại JSON/YAML và đối chiếu SHA-256 trước/sau, hai file trùng khớp. |
| Frontend | Sinh lại kiểu API cho kết quả trùng khớp với file đã cập nhật. ESLint, TypeScript/Vite build và 49 test đều đạt. |
| Cấu hình | Bốn topology mẫu và ba cấu hình Compose mặc định, GUI, scoring hợp lệ. |

Các kết quả trên được thu ở local. Các file sinh ra và bản sửa vẫn cần nằm trong commit được đưa lên GitHub để job đối chiếu của Actions dùng chúng.

### D9 — quyền đọc flag của user trong node

Phép thử qua `Orchestrator._copy_files_and_flags` và DockerRuntime cho thấy flag cũ có chủ sở hữu root và mode 0640. User web trong image webapp và user ops trong image server đều bị từ chối khi đọc file của scenario tương ứng. Bằng chứng D9 trước đó chỉ kiểm nội dung bằng user mặc định của bài thử nên chưa phát hiện lỗi này.

Đã sửa mode của flag được cấp mới thành 0644 và cập nhật kỳ vọng hồi quy trong test engine. Chạy lại trên hai container `network none` với cùng đường dẫn trong YAML, cả web và ops đọc lại đúng nội dung fixture. Webapp xử lý thành công request sản phẩm hợp lệ với HTTP 200 sau khi nhận file. Các container được dọn sau phép thử. Engine trong image API của stack scoring đã được build lại từ source. Sandbox cũ cần cấp lại file hoặc tạo lại để nhận mode mới.

### Tích hợp lab thụ động trên Docker Desktop

Mốc mã nguồn 44decac cùng các thay đổi check local. Sau khi khởi động Docker Desktop 29.9.3, tạo project UAT riêng với PostgreSQL, Redis, Docker proxy, API, web, Celery và Beat. Worker dùng pid host, NET_ADMIN/SYS_ADMIN/SYS_PTRACE, chia sẻ network namespace với API của project. Engine LinuxBridgeDriver tạo bridge/veth và filter tc trong namespace đó. Image IDS được build lại từ source có SID 9000010. [Dữ liệu runtime và phản hồi API](data/role-d-routing-monitor-uat.json).

| Bước thực hiện | Kết quả |
|---|---|
| Instructor validate, preview, import ZIP chứa config FRR, publish bằng If-Match, giao bài | Các request thành công. Source là scenario-02-routing-monitor với sáu thiết bị. |
| Student tạo sandbox qua API | RUNNING sau 6,34 giây, đo từ request tạo đến lúc quan sát API. Sensor hiện trên graph với accessible=false. |
| Student cấu hình r3 qua terminal WebSocket | Cấu hình OSPF được áp dụng. Đọc lại r3 có hai neighbor Full. |
| Chấm và ingest theo Beat | Trước cấu hình, challenge chưa giải. Sau khi tuyến thông, DB có đúng một award 200 điểm. EVE có hai echo-request alert SID 9000010, in_iface=eth1, từ 10.250.11.10 tới 10.250.13.10. Hai filter tc mirred có counter nhận gói. |
| Chromium 158 qua nginx | Trang Lab đang mở nhận cảnh báo, hiển thị SID và challenge đã giải. Scoreboard trả đúng một challenge, 200 điểm cho sinh viên. |
| Phân quyền | Sinh viên khác đọc alerts, challenges và topology nhận 403. Owner mở terminal sensor nhận close code 4403. |
| Destroy qua API | Request nhận 202, job succeeded, sandbox destroyed sau 2,09 giây. Kiểm tra riêng scope sandbox cho 0 container và 0 bridge/veth còn lại. Project thử và volume riêng đã được dọn. |

Lượt đầu mất 28,32 giây từ gửi cấu hình tới lúc REST quan sát được cả điểm và alert. Lần chạy lại với Beat 5 giây — schedule được xác nhận là 5.0 giây — mất 26,46 giây. Cả hai đều vượt ngưỡng 15 giây; giảm chu kỳ Beat không giải thích hết độ trễ và cần trace thêm các bước OSPF/check/ingest. Lần chạy lại không lặp bước Chromium. Kết quả áp dụng cho bài ICMP thụ động nêu trên. Các chữ ký và workflow khác của các scenario D gốc cần bằng chứng riêng. [Kết quả lần chạy 5 giây](data/role-d-routing-monitor-uat.json).

Mã B mới đã triển khai provisioning cho managed routing lab. Chính sách runtime hiện giới hạn loại image, file cấu hình, challenge ping và loại node. Scenario WAF/flag gốc và check port của D nằm ngoài tập topology được policy chấp nhận. Những mô tả B còn stub trong các mốc báo cáo cũ ghi lại trạng thái trước lần merge này.

### D10 — chấm tay đồng thời với worker trên PostgreSQL

Ca hồi quy mới giữ worker ở giữa một check và gửi chấm tay cho cùng challenge từ thread thứ hai. Trên mã trước sửa, chấm tay vượt thời hạn chờ 5 giây của test. Sau khi thả worker, PostgreSQL ghi nhận deadlock giữa hai transaction đang chờ nhau. Bộ test SQLite trước đó không có khóa hàng để phát hiện tình huống này.

Đã đổi khóa sandbox của worker sang FOR NO KEY UPDATE SKIP LOCKED. Khóa này vẫn tuần tự hóa hai worker chấm cùng sandbox và cho phép khóa foreign key khi chấm tay tạo award. Ràng buộc duy nhất trên (sandbox_id, challenge_id) tiếp tục quyết định quyền cộng điểm.

Ca test PostgreSQL sau sửa xác nhận ba điều cùng lúc. Worker thứ hai bỏ qua sandbox, chấm tay cộng 10 điểm trong khi worker đầu còn chờ, và khi worker đầu kết thúc, DB có đúng một award với tổng 10 điểm. Ca cuối đạt trên PostgreSQL 17 chạy bằng Docker Desktop. Probe Docker được giả lập để điều khiển thứ tự hai transaction. Ca này xác minh cạnh tranh DB; phép thử lab ICMP đầu-cuối ở mục trước cung cấp bằng chứng cho đường runtime thật.

Ruff lint/format của hai file thay đổi đạt. Bộ phòng thủ có 25 test đạt trên SQLite và một ca PostgreSQL được skip theo điều kiện môi trường. Bộ test cấu hình thuần có 18 ca đạt. Container PostgreSQL dành riêng cho phép thử đã được dọn. Bản sửa và ca hồi quy nằm trong working tree.

### D2 — WAF Scenario 1 đầu-cuối trên Docker Desktop

Ngày 30/11/2026, `scripts/e2e_d2.py` provision topology scenario 1 bằng Docker bridge qua Orchestrator trực tiếp. Script bỏ IDS và cấu hình monitoring khỏi bản topology tạm, giữ bốn node attacker/client/WAF/webapp. Provision mất 14,07 giây; webapp sẵn sàng qua WAF. Baseline SQLi trả 200 và UNION request lấy được flag tổng hợp của sandbox; request hợp lệ trả 200. Sau khi học viên bật `SecRuleEngine On`, `nginx -t` và reload thành công, SQLi trả 403 và không trả flag, request hợp lệ vẫn trả 200. Đây là kết quả PASS cho WAF scenario 1. Script hoàn tất teardown; truy vấn Docker sau đó không thấy container hoặc network mang label sandbox thử. [Artifact, image ID và SHA-256 đầu vào](data/role-d-waf-uat.json).

Phép thử dùng Docker Desktop 29.9.3 và không cần một host Linux native riêng. Nó chạy qua Docker Orchestrator trực tiếp, không qua policy API managed của B; do đó không thay đổi giới hạn policy đã ghi ở phần routing. IDS/mirror đã bị loại khỏi topology tạm và không được nghiệm thu bởi lượt D2 này.
