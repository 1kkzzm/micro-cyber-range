# Đối chiếu đề và bằng chứng nghiệm thu

Đối chiếu đề *Virtual Cyber Range Software Simulation Platform*, mục 1–2 và 3.1–3.11, với mã nguồn từ `ac261e1` và các sửa lỗi trên nhánh này. “Đã đo” chỉ áp dụng cho môi trường, thiết bị và thao tác ghi trong từng phép thử. Trạng thái issue không thay thế kết quả nghiệm thu.

| Bước (§3.10) | Yêu cầu và bằng chứng | Giới hạn cần ghi khi nộp |
|---|---|---|
| 1. Kiến trúc | [SAD, thành phần, trình tự](../03-architecture.md), [ERD](../06-database.md), [hợp đồng OpenAPI 3.0.3](../api/openapi-3.0.yaml). Swagger và frontend dùng 3.1.0; CI tái sinh và kiểm tra bản 3.0.3 từ cùng mã. | Chưa thấy xác nhận của giảng viên trước khi lập trình trong [B1](https://github.com/1kkzzm/micro-cyber-range/issues/43). |
| 2. Lõi mạng | Linux bridge, veth, network namespace và route. Bộ kiểm thử Ubuntu dựng hai LAN, kiểm ICMP xuyên router và kiểm lại sau restart. [Kiểm thử kernel](../../orchestrator/tests/test_engine_privileged.py) | Kết quả ping áp dụng cho các cặp đã thử. Driver Docker dự phòng có giới hạn khi hai lab dùng cùng subnet. |
| 3. Cấp phát | [DSL](../05-topology-dsl.md), giới hạn CPU/RAM, cấp phát, rollback và thu hồi. Role A ghi nhận bài đủ 5 node với WAF thật trên VMware, 5 lượt, trung bình 5,83 s, tối đa 6,71 s. [Điều kiện đo](../09-testing-benchmarks.md) | Đây là thời gian gọi trực tiếp bộ điều phối. Thời gian chờ cả hàng đợi và UI là chỉ số khác. |
| 4. API và CSDL | REST cho user/scenario/sandbox, PostgreSQL, migration, phân quyền JWT, Celery/Redis. CI kiểm một ca chấm điểm đồng thời trên PostgreSQL, và đo 500 GET, tối đa 4 yêu cầu đang xử lý, qua Nginx trên Ubuntu. | Mẫu LAN trước đó có p95 cao nhất 26,32 ms ở 500 GET tuần tự. Phép đo 4 yêu cầu dùng một phiên, năm chức năng đọc và CSDL mới khởi tạo. [Phương pháp REST](../../tests/e2e/README.md) |
| 5. Sơ đồ | React/Cytoscape hỗ trợ kéo, lưu vị trí, tự bố trí, cập nhật trạng thái và thao tác thiết bị. p95 từ worker đến Cytoscape là 26 ms trên 20 mẫu so với ngưỡng 1 s. [Bằng chứng C9](https://github.com/1kkzzm/micro-cyber-range/issues/66) | Mẫu là các lượt cập nhật trạng thái thiết bị, không đại diện mọi thao tác UI. |
| 6. Truy cập từ xa | Terminal WebSocket, Guacamole, phiên có kiểm quyền. Ba lượt echo trên LAN, 200 mẫu/lượt, p95 cao nhất 7,68 ms, dưới 100 ms. RDP đã thử với XFCE/xrdp; có kiểm WireGuard từ Linux độc lập. [Terminal](https://github.com/1kkzzm/micro-cyber-range/issues/67) · [Desktop](https://github.com/1kkzzm/micro-cyber-range/issues/70) · [VPN](https://github.com/1kkzzm/micro-cyber-range/issues/93) | Chưa có phân vị độ trễ chuột/phím desktop. |
| 7. Mô phỏng và quan sát | Repo có khai báo traffic, tác vụ và API. Hồ sơ đã ghi luồng IDS thụ động qua Suricata, CSDL và trình duyệt trong lab OSPF. [Nghiệm thu D](role-d-acceptance.md) | Cảnh báo ICMP lành tính không chứng minh toàn bộ chữ ký đe dọa của đề. Bài WAF đầy đủ mới có bằng chứng qua bộ điều phối trực tiếp. |
| 8. Đánh giá | Flag riêng theo instance, kiểm dịch vụ/kết nối, chống cộng trùng, bảng điểm WebSocket. Hồ sơ ghi một lần cộng 200 điểm. UI phản hồi riêng từng thử thách và báo khi mất cập nhật trực tiếp. [Số liệu UAT](data/role-d-routing-monitor-uat.json) | 26,46 s là từ cấu hình đến lúc quan sát cả điểm và cảnh báo. Lượt này vượt mục tiêu UAT nội bộ 15 s. Chưa đo riêng từ lúc ghi điểm đến lúc hiển thị. |
| 9. Gia cố và định lượng | Có phân đoạn L2/L3, firewall, hạn chế capability, AppArmor/seccomp và Docker proxy. Role A ghi nhận 0 frame rò giữa hai lab trong phép đo VPS. CI áp ngưỡng bao phủ dòng backend ≥70%, không gồm worker. [Mạng](../09-testing-benchmarks.md) · [ACL](../08-security.md) | API chạy non-root; worker quản trị mạng có đặc quyền. RAM container 491 MiB trên VMware và 619,2 MiB trên VPS không thay thế RAM toàn máy. Mẫu mới tách hai đại lượng trên runner Ubuntu với 4 host và 1 router. |
| 10. Cài đặt và bàn giao | [Cài một lệnh](../11-deployment.md), bằng chứng lịch sử Ubuntu sạch 22.04/24.04, [kịch bản video](demo-script.md) và [nguồn báo cáo chung](https://latism.1kkzzm.com/project/cjt3wbd6kfaw). | Cần xác định bản PDF nộp 25–40 trang và video thật 10–15 phút. Kịch bản quay, bản PDF riêng của từng người và build Docker trên CI là các bằng chứng khác nhau. |

## Nhật ký thay đổi trên nhánh rà soát

- `97c62ab` đối chiếu yêu cầu, xuất thêm OpenAPI 3.0.3, gia cố vòng đời và cô lập sandbox, sửa phân quyền quản trị và phản hồi khi nộp bài hoặc mất kết nối bảng điểm. CI có thêm kiểm thử hồi quy, kiểm tra điểm đồng thời trên PostgreSQL và các phép đo Ubuntu.
- `d8d8f55` sửa bước gắn thông tin sở hữu cho bridge và veth sau khi tạo, bảo toàn bản nháp khi lưu YAML thất bại và kiểm tra đúng các container tham gia phép đo RAM. Editor chỉ hiển thị kết quả kiểm tra và sơ đồ tương ứng với nội dung YAML hiện tại.
- Lượt rà tiếp theo thêm phân trang bằng `limit` và `offset` cho danh sách kịch bản, sandbox và tài khoản. Đổi bộ lọc sandbox quay về trang đầu. Bộ kiểm thử giao diện bao gồm ca chuyển trang và ca phản hồi xem trước đến sau khi YAML đã thay đổi.

## Kết quả CI trên Ubuntu 24.04

Commit `d8d8f55` đạt cả ba job. Frontend đạt 68 test, backend đạt 86,85% bao phủ dòng (2.522/2.904) và job Docker đạt cả 9 test bridge và cảm biến thụ động. [Lượt CI và artifact gốc](https://github.com/1kkzzm/micro-cyber-range/actions/runs/47379468920)

| Phép đo | Kết quả | Điều kiện |
|---|---|---|
| REST qua Nginx | 500/500 yêu cầu thành công. p95 cao nhất theo endpoint là 44,71 ms tại `/health/ready`. | Năm endpoint đọc, 100 mẫu mỗi endpoint, tối đa bốn yêu cầu đồng thời. |
| Cấp phát năm node | Trung bình 0,60 s, tối đa 0,68 s. | Ba lượt gọi trực tiếp bộ điều phối, với bốn host, một router và image đã build. Bài năm node có WAF được đo riêng trên VMware ở bước 3. |
| RAM khi năm node nhàn rỗi | Toàn runner trung bình 1.612,0 MiB, tối đa 1.613,3 MiB. Các container dùng 513,0–514,4 MiB. | Ba mẫu trên cùng runner trong lúc lab hoạt động. |

## Phạm vi chức năng và điều kiện nộp

- **§1–2, §3.1–3.3.** Nền tảng phục vụ giảng viên giao bài, sinh viên làm lab riêng, quản trị viên vận hành máy chủ. Linux bridge cho phép dùng lại subnet giữa các lab. Giới hạn thiết kế là 10 node/lab. Bản báo cáo đang biên dịch trên Latism cần được đối chiếu với yêu cầu khảo sát và ma trận nền tảng khi chốt PDF.
- **§3.4–3.6.** Sáu nhóm chức năng được đối chiếu ở bước 2–8. Công nghệ chính gồm Docker/Compose, Linux networking, FRRouting, FastAPI, PostgreSQL, Celery/Redis, React/Cytoscape và Guacamole. QEMU có KVM hoặc TCG. Có hồ sơ OSPF, bài BGP mở rộng và nghiệm thu trên Windows guest là các phạm vi riêng. [Thiết kế và bài định tuyến](../role-b-lab.md)
- **§3.7–3.9.** Mức 16 GB, 4 nhân/8 luồng là cấu hình đích. Kiểm thử trong VMware, VPS ARM64, Docker Desktop và runner GitHub có điều kiện khác nhau. Artifact `ubuntu-benchmarks` của CI chứa CSV cho độ trễ, cấp phát và RAM; `backend-coverage` chứa báo cáo độ bao phủ. Khi trích dẫn cần ghi SHA, môi trường và mẫu tương ứng.
- **§3.11 và quy định học thuật.** Khi rà soát, repo GitHub là **private**, chưa thấy tag `v0.5-alpha`, video nộp hoặc PDF nộp cuối trong Git. Đề yêu cầu lịch sử repo công khai, tag giữa kỳ và sinh viên giải thích được phần phụ trách. Việc xác nhận mốc lịch sử, lựa chọn bản nộp và quyền công khai thuộc về nhóm. [Checkpoint](https://github.com/1kkzzm/micro-cyber-range/issues/86) · [PDF](https://github.com/1kkzzm/micro-cyber-range/issues/87) · [Video](https://github.com/1kkzzm/micro-cyber-range/issues/88)

## Trải nghiệm CTF và Attack–Defense

Người học cần biết **vừa nộp bài nào**, **có được cộng điểm hay chưa**, và **dữ liệu còn cập nhật trực tiếp hay không**. Giao diện dùng phản hồi tại từng thử thách và giữ bảng điểm gần nhất khi kết nối gián đoạn. CTFd là đối chiếu cho luồng nộp flag; FAUST tách trạng thái dịch vụ theo đội và lượt kiểm tra. Điểm của đồ án hiện dựa trên challenge và kiểm tra lab; chưa có thước đo SLA theo đội/lượt như một giải Attack–Defense. [CTFd](https://github.com/CTFd/CTFd/blob/master/CTFd/themes/core/templates/challenge.html) · [FAUST](https://github.com/fausecteam/ctf-gameserver/blob/master/src/ctf_gameserver/web/scoring/templates/service_status.html)
