# ADR-0005: Flag ngẫu nhiên per-sandbox bằng HMAC, không lưu DB

- Trạng thái: Chấp nhận · Ngày: 2026-11-09 · Người quyết định: D (SEC)

## Quyết định
`flag = CR{ HMAC_SHA256(FLAG_SECRET, "<sandbox_id>:<challenge_key>")[:32] }`; inject vào node lúc
provision; verify bằng `hmac.compare_digest`; lưu `sha256(bài nộp)` để audit.

## Hệ quả
+ Không lưu bí mật trong DB; reset sandbox vẫn giữ flag; phát hiện chia sẻ flag giữa sinh viên
(flag sai = flag đúng của sandbox khác). − Lộ `FLAG_SECRET` = lộ mọi flag → secret sinh ngẫu
nhiên trong `.env`, không commit.
