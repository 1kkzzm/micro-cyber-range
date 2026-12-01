# Dàn ý Báo cáo kỹ thuật (Part A — PDF 25–40 trang)

> Biên tập: **D (SEC)**. Mỗi chương ghi người viết chính — mỗi người viết phần mạng/kỹ thuật của mảng mình. Viết bằng Markdown trong thư mục này rồi xuất PDF
> (`pandoc report.md -o report.pdf --pdf-engine=xelatex -V mainfont="Times New Roman"`), hoặc
> Word/LaTeX theo mẫu của khoa. Số trang dự kiến trong ngoặc.

| Chương | Nội dung | Nguồn trong repo | Người viết | Trang |
|---|---|---|---|---|
| Bìa, mục lục, danh mục hình/bảng | | | D | 3 |
| 1. Executive Summary & Bối cảnh tổ chức | vấn đề, mục tiêu, phạm vi, kết quả chính (bảng 10 Step + điểm tự đánh giá) | spec 3.1–3.3 | D | 2 |
| 2. Khảo sát nền tảng Cyber Range | KYPO, OCR, Containerlab, Caldera, CTFd, Cyberbit…; ma trận so sánh; lý do chọn hướng | spec §1–2 | B | 2 |
| 3. Yêu cầu & Đặc tả | persona, use case, yêu cầu chức năng/phi chức năng, tiêu chí đo | `docs/03` §1, `09` | C | 3 |
| 4. Kiến trúc hệ thống | component, deployment, sequence ×4, state machine, ADR tóm tắt | `docs/03`, `adr/` | C + B | 5 |
| 5. Cơ sở dữ liệu & API | ERD, quyết định thiết kế, bảng endpoint, RBAC, WS protocol | `docs/06`, `07` | B (DB) + C (API/WS) | 3 |
| 6. Ảo hóa, IaC & cô lập mạng (**chương trọng tâm**) | DSL, parser/validator, trình tự provision, veth/bridge/netns, naming, `br_netfilter`, cgroups, IDS mirror | `docs/04`, `05` | A (L2/L3, isolation) + B (DSL, routing/OSPF) | 6 |
| 7. Console, tấn công & chấm điểm | terminal WS, attack engine, Suricata rules + bằng chứng alert, checks, HMAC flag, leaderboard | `docs/07`, `12`, `adr/0003-5` | C (console) + D (attack, IDS, scoring) | 4 |
| 8. Bảo mật & hardening | threat model, biện pháp, bằng chứng (`docker inspect`, test isolation) | `docs/08`, [bảng kiểm Docker proxy ACL](#81-kiểm-soát-quyền-docker-proxy-c7) | A | 2 |
| 9. Đánh giá định lượng | môi trường đo; bảng + biểu đồ: provision time, RAM, isolation, latency terminal, API p95, coverage | `docs/09`, `report/data/` | D + A + C | 4 |
| 10. Hướng dẫn sử dụng (User Guide) | student, instructor — có ảnh chụp màn hình | UI | B + D | 3 |
| 11. Hướng dẫn quản trị (Admin Manual) | cài đặt, vận hành, sao lưu, sự cố | `docs/11` | A | 2 |
| 12. Kết luận & hướng phát triển | đạt/chưa đạt, bài học, OVS, VM, BGP scenario… | | cả nhóm | 1 |
| Phụ lục | bảng phân công + thống kê commit (`git shortlog -sn`), ghi nhận phần skeleton khởi tạo & công cụ AI đã dùng, tài liệu tham khảo | | D | 1–2 |

Bản nháp phần của từng role: [Role A — chương 6, 8, 9, 11](role-a.md) · [Role D](role-d.md).

**Biểu đồ cần có**: (1) bar provision time 5 lần; (2) stacked bar RAM theo container; (3) histogram
latency terminal; (4) bảng isolation PASS/FAIL; (5) coverage theo module. Vẽ bằng matplotlib từ CSV
trong `docs/report/data/`.

## 8. Bảo mật & hardening

### 8.1. Kiểm soát quyền Docker proxy (C7)

Backend truy cập Docker qua `docker-proxy` nội bộ. Proxy cho phép kiểm
trạng thái Docker và các thao tác exec cần cho terminal của sandbox.
Backend kiểm quyền người dùng và node trước khi gọi proxy.
[Chính sách Docker proxy](../08-security.md#6-quyền-docker-proxy-của-api-c7)

Ngày 30/11/2026, chạy `scripts/check_docker_proxy_acl.py` từ container
API của Compose thử trên Ubuntu 24.04.5 LTS, với mã nguồn tại commit
`b4caf2a`. Bảng ghi riêng kết quả của từng yêu cầu GET.

| Yêu cầu GET | HTTP kỳ vọng | HTTP thực tế | Kết quả |
| --- | ---: | ---: | --- |
| `/_ping` | 200 | 200 | Đạt |
| `/version` | 200 | 200 | Đạt |
| `/images/json` | 403 | 403 | Đạt |
| `/volumes` | 403 | 403 | Đạt |
| `/networks` | 403 | 403 | Đạt |
| `/containers/json` | 403 | 403 | Đạt |
| `/info` | 403 | 403 | Đạt |

Cả bảy kết quả khớp kỳ vọng. API vẫn kiểm được trạng thái Docker qua
`/_ping` và `/version`. Proxy từ chối năm đường dẫn dùng để liệt kê
tài nguyên hoặc đọc thông tin Docker. API readiness trả 200 và một
lượt nghiệm thu riêng xác nhận terminal của lab B8 vẫn hoạt động qua
proxy.
[Kết quả kiểm tra C7](https://github.com/1kkzzm/micro-cyber-range/issues/64#issuecomment-7270692013) ·
[Script kiểm tra ACL](../../scripts/check_docker_proxy_acl.py)
