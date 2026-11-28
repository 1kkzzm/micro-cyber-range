# C6 · Console terminal theo node và trạng thái lab

Refs #63. Base C7. Port phần console của Antigravity từ `cc21a32` và `3ed8121`.
Giữ hồi quy dọn TTY lúc hủy của C5 trên base mới.

- Tìm node trong sandbox đã qua xác thực WS. Kiểm `student_access` trước
  bất kỳ thao tác Docker nào. Student mở node bị hạn chế nhận 4403.
- Dùng shell/user khai báo trong DSL cho console shell. Trả 4404 nếu thiếu node,
  console không hỗ trợ hoặc node running thiếu container.
- Trả 4409 khi sandbox hoặc node chưa running, gồm node chưa gắn container.
  Sandbox đang reset hoặc teardown từ chối mở một phiên mới dù node chưa dừng.
- Chỉ audit `terminal.open` sau khi qua các kiểm tra ở tầng API.

## Kiểm trước PR, 29/11/2026

Ubuntu 24.04.5, base C7 `e210844`: 148 backend pass (90,02% coverage),
71 orchestrator pass, 7 frontend pass. Ruff, regen OpenAPI/types, lint và build qua.
Fixture test cho phép theo đúng shell/user và kiểm từ chối trước Docker/audit.

Compose project riêng qua Nginx và Docker proxy C7: UAT-10 với dữ liệu thử trả
4403, node cho phép truyền byte và resize TTY 30 × 100, sandbox đã ghi trạng thái
resetting trả 4409 với yêu cầu kết nối mới. Project thử được dọn sau khi kiểm.

Hiện đọc topology từ scenario. Snapshot console khi provision cần chốt với B8.
Kết quả trên node do worker provision, đóng phiên cũ khi reset/teardown thật và
E2E browser vẫn chờ B8. Issue #63 giữ mở.
