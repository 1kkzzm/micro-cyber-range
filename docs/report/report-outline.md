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
| 8. Bảo mật & hardening | threat model, biện pháp, bằng chứng (`docker inspect`, test isolation) | `docs/08` | A | 2 |
| 9. Đánh giá định lượng | môi trường đo; bảng + biểu đồ: provision time, RAM, isolation, latency terminal, API p95, coverage | `docs/09`, `report/data/` | D + A + C | 4 |
| 10. Hướng dẫn sử dụng (User Guide) | student, instructor — có ảnh chụp màn hình | UI | B + D | 3 |
| 11. Hướng dẫn quản trị (Admin Manual) | cài đặt, vận hành, sao lưu, sự cố | `docs/11` | A | 2 |
| 12. Kết luận & hướng phát triển | đạt/chưa đạt, bài học, OVS, VM, BGP scenario… | | cả nhóm | 1 |
| Phụ lục | bảng phân công + thống kê commit (`git shortlog -sn`), ghi nhận phần skeleton khởi tạo & công cụ AI đã dùng, tài liệu tham khảo | | D | 1–2 |

**Biểu đồ cần có**: (1) bar provision time 5 lần; (2) stacked bar RAM theo container; (3) histogram
latency terminal; (4) bảng isolation PASS/FAIL; (5) coverage theo module. Vẽ bằng matplotlib từ CSV
trong `docs/report/data/`.
