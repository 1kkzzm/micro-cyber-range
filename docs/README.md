# Tài liệu dự án

Đọc theo thứ tự này khi bắt đầu dự án (mọi thành viên):

| # | Tài liệu | Dành cho | Nội dung |
|---|---|---|---|
| 01 | [Tech stack](01-tech-stack.md) | tất cả | Framework đã chọn, lý do, phương án loại |
| 02 | [Kế hoạch dự án](02-project-plan.md) | tất cả | **Phân vai 4 người, danh sách issue theo role, nhãn, quy trình** |
| 03 | [Kiến trúc (SAD)](03-architecture.md) | tất cả | Component, sequence, state machine, deployment |
| 04 | [Thiết kế mạng](04-network-design.md) | tất cả (A chính) | veth/bridge/netns, firewall, IDS mirror, bẫy |
| 05 | [Topology DSL](05-topology-dsl.md) | tất cả | Đặc tả YAML |
| 06 | [Cơ sở dữ liệu](06-database.md) | B, D | ERD, migration |
| 07 | [API](07-api.md) · [openapi.yaml](api/openapi.yaml) | tất cả | REST, WS, RBAC, trạng thái từng endpoint |
| 08 | [Bảo mật](08-security.md) | A, D | Threat model, hardening |
| 09 | [Kiểm thử & benchmark](09-testing-benchmarks.md) | D, tất cả | Cách đo từng chỉ số spec |
| 10 | [Quy trình làm việc](10-dev-workflow.md) | tất cả | Setup dev, git, review, how-to, quy định AI |
| 11 | [Triển khai](11-deployment.md) | A | setup.sh, vận hành, sự cố |
| 12 | [Scenarios](12-scenarios.md) | B, D | 2 bài lab + lời giải dàn ý |
| — | [Role B: Routing & Lab Orchestration](role-b-lab.md) | B | Thiết kế, vòng đời và smoke routing |
| — | [Nghiệm thu Role D](report/role-d-acceptance.md) · [Bàn giao Role D](report/role-d-handover.md) | D | Phạm vi kiểm thử và bằng chứng |
| — | [ADR](adr/) | tất cả | Các quyết định kiến trúc |
| — | [C2: Thu hồi refresh token bền vững](adr/0008-durable-refresh-revocation.md) | C, B | Giải thích lỗi Redis restart, DB transaction, migration và kiểm chứng |
| — | [Báo cáo](report/report-outline.md) · [Kịch bản video](report/demo-script.md) | tất cả | Part A & C của bài nộp |
