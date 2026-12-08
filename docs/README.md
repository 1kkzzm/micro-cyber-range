# Tài liệu dự án

Mục lục tài liệu kỹ thuật của **Micro Cyber Range** (xem nhanh [Video Demo (10:46)](https://drive.google.com/file/d/1XqWzz49SCFa1iZBK9g2tjEBxoD_l8OZk/view?usp=sharing) hoặc [README chính](../README.md)):

| # | Tài liệu | Dành cho | Nội dung |
|---|---|---|---|
| 01 | [Tech stack](01-tech-stack.md) | Tất cả | Công nghệ đã chọn, lý do và các phương án đối chiếu |
| 02 | [Kế hoạch dự án](02-project-plan.md) | Tất cả | Phân vai 4 thành viên, phạm vi kỹ thuật và quy trình phối hợp |
| 03 | [Kiến trúc hệ thống (SAD)](03-architecture.md) | Tất cả | Sơ đồ thành phần, luồng bất đồng bộ, máy trạng thái và triển khai |
| 04 | [Thiết kế mạng](04-network-design.md) | Tất cả (Vai trò A chính) | Linux bridge, `veth`, `netns`, tường lửa cô lập, QEMU VM và nhân bản IDS |
| 05 | [Topology DSL](05-topology-dsl.md) | Tất cả | Đặc tả cấu trúc YAML/JSON/ZIP cho kịch bản thực hành |
| 06 | [Cơ sở dữ liệu](06-database.md) | Vai trò B, D | Mô hình thực thể quan hệ (ERD) và migration Alembic |
| 07 | [API](07-api.md) · [OpenAPI YAML](api/openapi.yaml) | Tất cả | Đặc tả REST, WebSocket, RBAC và hợp đồng OpenAPI tự động |
| 08 | [Bảo mật](08-security.md) | Vai trò A, C, D | Mô hình mối đe dọa, xác thực, gia cố 5 lớp và kiểm soát Red Team |
| 09 | [Kiểm thử & benchmark](09-testing-benchmarks.md) | Tất cả (Vai trò D chính) | Kịch bản kiểm chứng cô lập, gia cố, độ trễ và biên bản thực nghiệm |
| 10 | [Quy trình phát triển](10-dev-workflow.md) | Tất cả | Cài đặt môi trường dev, quy ước git và kiểm tra chất lượng mã nguồn |
| 11 | [Triển khai](11-deployment.md) | Vai trò A | Cài đặt một lệnh `setup.sh`, vận hành và xử lý sự cố |
| 12 | [Kịch bản mẫu](12-scenarios.md) | Vai trò B, D | Danh mục bài thực hành và hướng dẫn nghiệm thu |
| — | [Thiết kế vòng đời & định tuyến](role-b-lab.md) | Vai trò B | Ghi chú vòng đời môi trường và kiểm thử định tuyến |
| — | [Hướng dẫn kiểm chứng an ninh & chấm điểm](instructions-role-d.md) | Vai trò D | Quy trình nghiệm thu tấn công, cảm biến IDS và hệ thống chấm điểm |
| — | [ADR (Architecture Decision Records)](adr/) | Tất cả | Các quyết định kiến trúc trọng yếu (bao gồm [ADR-0008](adr/0008-durable-refresh-revocation.md)) |
| — | [Hồ sơ thực nghiệm & báo cáo](report/) | Tất cả | Dữ liệu thực nghiệm, [đề cương báo cáo](report/report-outline.md) và [kịch bản demo](report/demo-script.md) |
