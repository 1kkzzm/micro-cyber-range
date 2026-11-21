# PR: docs/role-c-plan

Kế hoạch role C (`PLAN_C.md`). Chỉ có tài liệu, không có issue riêng. Nhánh tách từ `main`.

## Thay đổi

- `PLAN_C.md`: kế hoạch 14 issue C1–C14 (3 commit cũ từ nhánh `role-3`), cộng thêm mục "Bắt đầu làm — thứ tự PR". Mục mới gồm các điểm vướng phát hiện khi đọc code, bảng thứ tự PR và những việc cần chốt với A/B/D.

## Kiểm chứng

Chỉ đổi Markdown. Hook pre-commit (`trailing-whitespace`, `end-of-file-fixer`) đã pass khi commit.

## Giải thích

- Lý do tách thành PR riêng: theo `docs/10`, mỗi PR chỉ chứa đúng phạm vi của một việc. Để kế hoạch trong PR C1 thì PR đó sẽ vượt ra ngoài issue #58.
- Thứ tự PR trong plan: làm trước những PR không phụ thuộc A6/B8 (C1, C3, C2, C4, C5, C7, C12); những PR cần sandbox thật (C6, C8–C11, C13, C14) để sau.
