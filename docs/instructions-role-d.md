# Hướng dẫn cho D — Security & Scoring

**Có thể chạy riêng phần scoring và đọc alert ngay.** Stack hiện tại có web ở cổng 18082 và API ở cổng 18081. Xem [lệnh chạy và tạo tài khoản demo](#chạy-bản-đã-triển-khai) và [báo cáo thực hiện, bằng chứng, phần còn mở](report/role-d.md).

## Mốc Git ngày 29/11/2026

Đã đối chiếu tên và SHA các nhánh trực tiếp trên origin với remote-tracking refs trong checkout. Nhánh local `feat/role-d-security-scoring`, `main` và `origin/main` cùng ở `fe551e6` (PR #105 về network namespace). D chưa có commit riêng hay nhánh cùng tên trên origin. Các file role_d_lab.py và docker-compose.role-d.yml từng thấy trong lần rà soát đầu hiện không còn trong checkout. Stack kiểm chứng hiện tại dùng docker-compose.scoring.yml. Có nhiều file tracked báo modified. Trước khi commit, dùng `git diff --ignore-space-at-eol` và stage từng đường dẫn để giữ riêng thay đổi của mình.

| Người | Trạng thái thấy được trong Git | Ý nghĩa với D |
|---|---|---|
| A — mạng và cô lập | Tip các nhánh #27, #36–41, #90, #91 và bản sửa netns đã nằm trong main. Có bridge/veth, Docker driver dự phòng, VM, script kiểm tra cô lập và benchmark. | D3/D9 có thể tích hợp với orchestrator hiện có. Ghi rõ driver khi đo IDS vì Docker network trong fixture khác Linux bridge của bài thật. |
| B — routing và vòng đời lab | Main có parser/validator topology, cấu hình FRR, model sandbox, API và worker provisioning. Không thấy nhánh riêng cho B8 (#50) trên origin. Worker maintenance vẫn còn TODO của BE. | Seed trực tiếp hai sandbox để test service D. Xác nhận riêng với B thời điểm node sẵn sàng và ai gọi bước inject flag. |
| C — truy cập từ xa và realtime | Tip #58–69 (gateway, auth, ticket, event, terminal, UI và benchmark), nhóm #70 (desktop/VNC), #93 (VPN/ADR) cùng các nhánh integration/test liên quan đều nằm ngoài lịch sử main. | D11/D12 có thể viết UI bằng dữ liệu mẫu. Khi ghép C4, đối chiếu payload với `origin/feat/61-ws-events`. |
| Chung | Tip `test/85-backend-coverage-gate` còn ngoài main. Các nhánh tài liệu kế hoạch A/C cũng có commit riêng. | D14 có thể lập bảng kết quả ngay, ghi nguồn SHA trước khi dùng số đo. |

“Tip nằm trong main” chỉ mô tả quan hệ commit. Git không xác nhận ai đang làm việc offline, ticket đã nghiệm thu hay môi trường hiện tại đã chạy thành công.

## Hệ thống và đường đi của dữ liệu

Micro Cyber Range cho giảng viên khai báo bài thực hành bằng YAML và cấp cho mỗi sinh viên một sandbox. Hai topology trong repo mô tả bài web có WAF và bài định tuyến OSPF có IDS. Một scenario có thể sinh nhiều instance, nên flag, điểm và alert đều cần gắn đúng sandbox.

| Tầng | Vị trí | Luồng liên quan đến D |
|---|---|---|
| Trình duyệt và gateway | `frontend/src/pages/`, `deploy/nginx/` | React gọi REST để tải challenge, alert, bảng điểm. Thiết kế realtime dùng WebSocket để cập nhật sau khi dữ liệu thay đổi. |
| API và lưu trữ | `backend/app/api/routes/`, `models/`, `services/` trong backend/app | FastAPI kiểm tra quyền, service xử lý nghiệp vụ, PostgreSQL lưu scenario, sandbox và kết quả. Xem schema và ràng buộc trước khi thêm model. |
| Tác vụ nền | `backend/app/workers/tasks/`, `services/event_bus.py` | Celery dùng Redis cho hàng đợi. Worker đọc trạng thái node hoặc log IDS, ghi kết quả rồi phát sự kiện cho client. Worker chấm và ingest đã được bổ sung; thử tích hợp worker cần sandbox thật. |
| Mạng bài thực hành | `orchestrator/orchestrator/`, `images/`, `topologies/` | Engine đọc topology, tạo node và nối interface. WAF nằm trên đường HTTP, IDS cần nhận bản sao traffic; alert Suricata được xuất thành dòng JSON trong eve.json. |

Đọc [kiến trúc](03-architecture.md), [thiết kế mạng](04-network-design.md), [mô hình dữ liệu](06-database.md) và [phân công D1–D16](02-project-plan.md) khi cần kiểm tra hợp đồng giữa các tầng.

## Phần đã chạy được và việc còn mở

| Ticket | D tự kiểm tra được | Điều kiện để nghiệm thu phần còn lại |
|---|---|---|
| D1–D2 | Host liên lạc được với server. WAF chuyển HTTP qua cấu hình scenario 1 và chặn marker theo rule thử. | Chạy topology nhiều node qua provisioning của B và đối chiếu toàn bộ tiêu chí image/scenario. |
| D3–D4 | Suricata nạp sáu rule; tc mirred đưa frame đến eth1 và sinh EVE với rule kiểm thử. | Thu bằng chứng phát hiện riêng cho từng chữ ký yêu cầu. |
| D6 | Generator CLI chạy HTTP, DNS, ICMP và mixed. | Đã kiểm tra API start/stop qua Redis và Celery tới node Docker thật. Engine tự start sau khi thiết lập mirror. Cần nghiệm thu provision qua worker B với các node OSPF thật. |
| D7 | Một echo request qua mirror tạo EVE trên eth1. Beat gọi worker và trang Lab đang mở nhận alert qua WebSocket trong cùng một lượt thử. | Lặp lại trên mạng do provisioning tạo với rule của kịch bản nghiệm thu. |
| D8–D10 | Sáu loại check, flag HMAC, copy asset, nộp đồng thời, chấm tay và bảng điểm có test. | Xác minh file/flag do provisioning tạo trên node thật và thời gian tới lúc worker ghi điểm. |
| D11–D12 | Chromium qua nginx trên bản ghép C4 đã hiển thị điểm worker vừa chấm, trạng thái challenge và alert từ sensor thật. Nộp flag và đọc bảng điểm qua REST chạy được trên stack D riêng. | Kiểm tra mất kết nối và kết nối lại trên bản tích hợp cuối. |
| D13 | Nộp flag chéo bị audit; check chọn lọc dùng hai nguồn và lưu điều kiện ẩn vào PostgreSQL. | Kiểm tra worker chấm đúng sau khi thay đổi firewall thật trên r3. |
| D14 | Có CSV, biểu đồ scoreboard, số liệu nguồn A/C và bảng 10 ca UAT. | Hoàn tất các ca còn thiếu trên bản tích hợp cuối. |
| D5, D15, D16 | Panel có thể hiển thị lịch sử và sự kiện mẫu. | Các ticket thực thi tấn công, chiến dịch và payload vẫn mở. |

Các bước ghép cần phối hợp là provisioning và import với B, đường veth của sandbox thật với A, xác thực và truyền sự kiện tới trình duyệt với C. [Bằng chứng theo ticket](report/role-d.md) · [Trạng thái UAT](report/role-d.md#d14--đối-chiếu-10-ca-uat-của-nhóm).

## Chạy bản đã triển khai

Tại thư mục gốc, cần Docker Compose và hai biến CR_FLAG_SECRET, CR_JWT_SECRET trong .env. Checkout đã có .env. Build lại sau khi sửa backend hoặc frontend:

```bash
docker compose -f docker-compose.scoring.yml up -d --build --wait
curl -fsS http://localhost:18081/api/v1/health/ready
docker compose -f docker-compose.scoring.yml exec -T api python - < scripts/smoke_scoring.py
```

Hai dòng PASS xác nhận luồng chấm điểm và đọc alert. Mỗi lần chạy tạo một scenario mới, hai sinh viên và hai sandbox trong DB riêng. Để đăng nhập giao diện bằng fixture mình vừa tạo, chọn mật khẩu qua Bash:

```bash
read -rsp "Mật khẩu demo: " SCORING_DEMO_PASSWORD && echo
export SCORING_DEMO_PASSWORD
docker compose -f docker-compose.scoring.yml exec -T -e SCORING_DEMO_PASSWORD api python - < scripts/smoke_scoring.py
unset SCORING_DEMO_PASSWORD
```

Dùng username và sandbox ID ở dòng cuối. Mở http://localhost:18082/login, đăng nhập rồi truy cập /labs/<sandbox-id> để xem challenge đã giải và alert fixture; /scoreboard hiển thị điểm. Swagger ở http://localhost:18081/docs. Dashboard hoặc topology có thể hiện 501 vì các endpoint của B còn stub. Fixture đã dùng hết hạn mức nộp của phút đầu trong bài test 429.

Xem log qua `docker compose -f docker-compose.scoring.yml logs --tail 80 api`. Dừng bằng `docker compose -f docker-compose.scoring.yml down`; volume PostgreSQL giữ dữ liệu cho lần chạy sau.

## Báo cáo thực hiện

Lượt hồi quy trên cùng working tree đạt 123 test (40 backend, 73 orchestrator, 10 frontend). Ba test orchestrator có marker privileged nằm ngoài lượt chạy này.

[Xem bảng chi tiết theo ticket và kết quả kiểm thử](report/role-d.md). Đã chạy HTTP thật để kiểm nộp đúng/sai, yêu cầu đồng thời, giới hạn tần suất, kiểm tra audit, leaderboard và phân quyền đọc alert. Đã build frontend, WAF và IDS, thử WAF với marker vô hại, kiểm mirror bằng frame Ethernet, chạy suite backend, orchestrator và frontend. Phần bàn giao A/B là provisioning thật và vòng đời node; phần bàn giao C là WS ticket và luồng realtime đầu cuối.

Đã đo 500 lượt đọc scoreboard qua nginx. Xem [kết quả và điều kiện đo](report/role-d.md#độ-trễ-scoreboard) và [dữ liệu từng request](report/data/scoreboard_latency.csv).

Trong lab demo, cảnh báo SID 9901051 đến từ Suricata đọc PCAP của một lượt ping thật. Khi thay image IDS, kiểm tra file /var/log/suricata/eve.json trong node vì đây là đường dẫn worker đọc. [Kết quả tích hợp D7](report/role-d.md#d7--kiểm-thử-với-suricata-thật).

Giảng viên có thể mở Swagger, đăng nhập bằng tài khoản staff và gọi POST /api/v1/sandboxes/{id}/grade với body `{"challenge_key":"<key>"}`. Điểm lấy từ challenge trong scenario của sandbox. Lần chấm lại trả already_solved=true và points_awarded=0. [Kết quả kiểm thử](report/role-d.md#chấm-tay).

Với scenario 2, dùng YAML mới khi tạo fixture qua challenges_from_topology để chấm firewall có chọn lọc. Endpoint import trên nhánh hiện tại còn trả 501. Đã kiểm tra spec được lưu và đọc lại đúng trên PostgreSQL của stack scoring. Chạy riêng hai ca bằng `cd backend && uv run pytest tests/test_defensive_checks.py -k selective_firewall`. [Tiêu chí cộng điểm và phạm vi kiểm thử](report/role-d.md#d13--chấm-firewall-có-chọn-lọc).

Để thử D6 trên node traffic có DNS server nội bộ, chạy `python /opt/traffic/traffic_gen.py --profile dns --target <IP-DNS-trong-lab> --rate 1/s`, xem status và bản ghi A, rồi nhấn Ctrl+C. [Kết quả thử độc lập](report/role-d.md#d6--traffic-dns).

Để kiểm tra luồng sự kiện scoreboard độc lập với C, chạy `cd backend && uv run pytest tests/test_scoreboard_ws.py`. Test sử dụng vé fixture và Redis giả lập; không cần khởi động Compose. [Phạm vi kiểm chứng D11](report/role-d.md#d11--truyền-sự-kiện-qua-websocket-scoreboard).

D14 có [biểu đồ độ trễ scoreboard](report/data/scoreboard_latency.png) để đưa vào báo cáo. Trục tung là tỷ lệ yêu cầu hoàn thành trong thời gian trên trục hoành; phân vị p95 tương ứng mẫu thứ 475 sau khi sắp xếp 500 giá trị.

Khi viết D14, dùng [bảng tổng hợp từ A/C](report/role-d.md#d14--số-liệu-do-a-và-c-bàn-giao) để lấy số liệu và commit nguồn. Giữ điều kiện chỉ dựng mạng khi trích thời gian provision.

Để kiểm tra chuyển sandbox ở frontend, chạy `cd frontend && npm test -- --run src/__tests__/labNavigation.test.tsx`. Test xác nhận flag đang nhập ở lab A được xóa khi chuyển tới lab B có cùng challenge key.

Khi kiểm tra image server của D1, ghi riêng kết quả TCP/22 và mã HTTP của GET /. Image mặc định đã trả 404 ở đường dẫn gốc. [Bằng chứng D1](report/role-d.md#d1--kiểm-tra-host-và-server).

Profile mixed chấp nhận IP, hostname hoặc URL gốc HTTP(S). Ví dụ `--profile mixed --target http://127.0.0.1:8085 --rate 2/s` dùng cổng 8085 cho HTTP và gửi DNS, ICMP đến cùng host. Để tái lập đủ ba phản hồi, host phải có dịch vụ HTTP và DNS đang chạy. [Kết quả D6](report/role-d.md#d6--profile-mixed).

Test labNavigation.test.tsx cũng kiểm tra bảng alert yêu cầu tải lại khi nhận ids.alert. [Bằng chứng D12](report/role-d.md#d12--cập-nhật-bảng-alert-khi-nhận-sự-kiện).

Smoke test trong vòng lặp thử độc lập hiện bao phủ cả lỗi kiểu dữ liệu PostgreSQL trong EVE. [Kết quả kiểm thử batch D7](report/role-d.md#d7--lỗi-dữ-liệu-ở-giữa-batch-eve).

Khi thử D2, hãy kiểm tra nội dung marker từ upstream qua WAF; nginx -t chỉ kiểm tra cấu hình. [Bằng chứng proxy scenario 1](report/role-d.md#d2--proxy-với-cấu-hình-thật-của-scenario-1).

Khi nghiệm thu mirror của D3, đối chiếu cả SID, in_iface và hai địa chỉ trong EVE với frame nguồn. [Bằng chứng bắt trực tiếp trên eth1](report/role-d.md#d3--bắt-trực-tiếp-frame-qua-mirror).

Chạy `cd frontend && npm test -- --run src/__tests__/scoreboardReconnect.test.tsx` để kiểm tra scoreboard tự lấy lại điểm sau khi kết nối lại. [Bằng chứng D11](report/role-d.md#d11--đồng-bộ-sau-khi-mất-websocket).

Khi ghép C4, dùng JWT để xin vé mới cho từng kết nối /ws/scoreboard, rồi đối chiếu điểm trong event với DB/REST. Vé dùng lại phải bị đóng với mã 4401. [Kết quả thử với nhánh C thật](report/role-d.md#d11--vé-thật-từ-nhánh-c).

Để kiểm tra trang Lab hiển thị đúng lần chấm mới nhất trong từng sandbox, chạy `cd backend && uv run pytest tests/test_defensive_checks.py -k latest_result`. [Kết quả D10](report/role-d.md#d10--lịch-sử-check-trên-trang-lab).

Để chẩn đoán D7 theo lịch, đối chiếu ba dấu hiệu: Beat gửi ingest-ids-alerts, worker hoàn thành task với số alert đã ghi, và PostgreSQL có đúng SID của sandbox. [Kết quả kiểm thử Beat thật](report/role-d.md#d7--thu-alert-theo-lịch-celery-beat).

Dùng [bảng UAT-01 đến UAT-10](report/role-d.md#d14--đối-chiếu-10-ca-uat-của-nhóm) khi bàn giao. Có thể tự tái lập UAT-07 và phần alerts/challenges của UAT-09 bằng smoke_scoring.py trên stack D.

Để thử phần preview của UAT-02, mở Swagger ở cổng 18081, đăng nhập bằng tài khoản instructor, rồi gửi nguyên nội dung `topologies/scenario-02-ospf-ids/topology.yaml` dạng `text/plain` đến `POST /api/v1/scenarios/validate` và `POST /api/v1/scenarios/preview`. Validate trả 7 thiết bị và 5 mạng. Khi đếm thiết bị trong preview, lọc `kind != "network"` vì danh sách còn chứa 5 đỉnh mạng. Endpoint import hiện trả 501. Dùng fixture của stack D để chạy tiếp các bài thử scoring.

Trong node traffic, dùng `python /opt/traffic/traffic_gen.py --action start --name baseline --profile icmp --target 127.0.0.1 --rate 1/m` và `python /opt/traffic/traffic_gen.py --action stop --name baseline` để bắt đầu/dừng đúng một profile. [Kết quả kiểm thử D6](report/role-d.md#d6--điều-khiển-từng-profile-trong-node-traffic).

D6 đã có task worker đọc profile từ scenario và điều khiển đúng node nguồn. Để thử tích hợp, node nguồn cần có python3 và /opt/traffic/traffic_gen.py; cả image traffic và image host hiện đều có generator. Build lại host bằng `./images/build-all.sh host` trước khi tạo h1. [Trạng thái D6 worker](report/role-d.md#d6--worker-điều-khiển-profile-khai-báo-trong-yaml).

D6: giảng viên gọi POST /api/v1/sandboxes/{id}/traffic/{profile}/start hoặc /stop. HTTP 202 trả ID yêu cầu; xem trạng thái ở GET /api/v1/sandboxes/{id}/attack-runs. [Kiểm thử REST](report/role-d.md#d6--rest-startstop).

D6 cần worker nghe queue attacks để xử lý các task traffic hiện tại. HTTP 202 chỉ xác nhận tiếp nhận; đối chiếu lịch sử succeeded và số tiến trình trong node. [Kết quả tích hợp](report/role-d.md#d6--rest-tới-tiến-trình-trong-node-thật).

D6 autostart được xử lý ngay trong Orchestrator.provision; worker B gọi engine một lần và không cần enqueue thêm start_traffic. [Kết quả autostart](report/role-d.md#d6--autostart-trong-orchestrator).

Profile ssh trong D6 kiểm tra banner dịch vụ. Có thể dùng tên srv1 cho node một IP; với router nhiều interface, chọn IP cần thử. [Kiểm thử trên server thật](report/role-d.md#d6--tên-node-và-kiểm-tra-ssh).

Để tái lập D4 từ thư mục gốc, build image bằng `docker build -t role-d-ids-test images/ids`, rồi chạy lệnh dưới. Mỗi PCAP chạy với một sensor mới và không cần quyền quản trị mạng. Kết quả lần lượt là 0 và 1.

```bash
for sample in tests/fixtures/ids/icmp-{below,at}-threshold.pcap; do
  docker run --rm --network none -i --entrypoint sh role-d-ids-test -ec '
    cat >/tmp/sample.pcap
    suricata --runmode=single -c /etc/suricata/suricata.yaml -r /tmp/sample.pcap >/dev/null
    jq -sc "[.[]|select(.alert.signature_id==9000006)]|length" /var/log/suricata/eve.json
  ' < "$sample"
done
```

Với SID 9000006, image cập nhật hiển thị “CR - Elevated ICMP echo request rate” (rev=2). Khi đối chiếu dữ liệu giữa các phiên bản, dùng signature_id và revision; giữ tên lịch sử của alert cũ.

Khi đối chiếu D9, kiểm tra cả mode file và kết quả verify với hai sandbox ID. Không cần in nội dung flag để làm bằng chứng. [Kết quả trên hai container thật](report/role-d.md#d9--cấp-file-và-flag-trên-hai-container-thật).

Khi thử D13 độc lập, xác nhận cả hai client kết nối được SSH trước khi thêm firewall. Sau đó so sánh 0 điểm khi chặn cả hai và 200 điểm khi chỉ chặn nguồn cần chặn. [Kết quả worker và PostgreSQL thật](report/role-d.md#d13--chấm-firewall-thật).

UAT-10 đã kiểm chứng qua WebSocket trên bản ghép thử C6: sinh viên sở hữu sandbox, vé hợp lệ, node srv1 của scenario 2 có student_access=false, close code 4403. [Bảng UAT và phạm vi thử](report/role-d.md#d14--đối-chiếu-10-ca-uat-của-nhóm).

Trên trang Lab, mở “Gợi ý” ngay trong challenge đang làm. Nếu API báo already_solved, giao diện xác nhận điểm đã được ghi ở lần trước. [Kiểm thử form challenge](report/role-d.md#d11--form-challenge).

Để tự kiểm giao diện D11/D12 trên stack riêng, chạy smoke với mật khẩu tự chọn theo mục **Chạy bản đã triển khai**, đăng nhập bằng sinh viên script in ra rồi mở `/labs/<sandbox-id>`. Trang Lab hiển thị alert “Fixture HTTP” và challenge Demo đã giải. Mở **Scoreboard**, tìm username vừa tạo và đối chiếu 1 challenge, 50 điểm. Trong phép thử trình duyệt riêng với challenge mới, đã kiểm tra cả thao tác nộp sai và nộp đúng. Khi ghép C, để Lab mở trong lúc worker chấm và kiểm tra kết quả cập nhật ngay sau `check.result` hoặc sau khi socket kết nối lại. [Kết quả Chromium và test frontend](report/role-d.md#d11-và-d12--chấm-điểm-và-xem-alert-trên-chromium).

Khi bàn giao D7/D11/D12, mở Lab và Scoreboard trước lúc worker chạy. Đối chiếu số điểm trên hai trang với award trong DB. Với IDS, so khớp SID và hai IP trong EVE, bản ghi PostgreSQL và chữ ký trên trang Lab. [Kết quả kiểm tra xuyên suốt qua nginx và WebSocket C4](report/role-d.md#d7-d11-và-d12--từ-worker-và-sensor-đến-trình-duyệt).
