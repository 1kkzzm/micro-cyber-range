# Kịch bản video demo (Part C — 10–15 phút)

> Quay & dựng: **C** · Chuẩn bị môi trường: **A** · Thoại: mỗi thành viên dẫn phần mình làm
> (chứng minh đóng góp). Quay màn hình 1080p (OBS), có chú thích chữ; trước khi quay chụp snapshot VM sạch.

| # | Thời lượng | Cảnh (theo spec 3.11 Part C) | Hành động | Người dẫn |
|---|---|---|---|---|
| 0 | 0:00–0:45 | Giới thiệu | Tên đề tài, thành viên, sơ đồ kiến trúc 1 slide | D |
| 1 | 0:45–2:30 | **Chạy `setup.sh` trên Ubuntu sạch** | VM snapshot mới → `git clone` → `./setup.sh` (tua nhanh phần build, giữ phần kiểm tra & kết quả) | A |
| 2 | 2:30–4:00 | **Instructor import YAML** | Login instructor → Scenarios → New → dán scenario-02 → Validate (cố ý gõ sai 1 IP để thấy lỗi) → Preview graph → Lưu → Giao cho sv01 | B |
| 3 | 4:00–5:00 | **Spawn môi trường** | sv01 → Bắt đầu lab → graph chuyển vàng→xanh realtime; hiện thời gian provision | A |
| 4 | 5:00–7:30 | **Student mở terminal & xem topology** | Mở shell h1: `ping 10.20.2.10` (fail) → shell r3 `vtysh` cấu hình OSPF → ping OK → check `ospf-converged` tự PASS, điểm tăng | C + B |
| 5 | 7:30–9:30 | **Kích hoạt tấn công & IDS** | Instructor → Red Team → `ssh-bruteforce` → output realtime → alert Suricata hiện trên UI; sv01 thêm iptables trên r3 → check `block-attacker-ssh` PASS | D |
| 6 | 9:30–11:00 | **Nộp flag & scoreboard** | sv01 nộp flag đúng → Scoreboard cập nhật tức thì; thử nộp flag của sv02 → sai | D |
| 7 | 11:00–12:00 | **Destroy sạch** | Destroy sandbox → terminal host: `docker ps`, `ip link \| grep cb` trống | A |
| 8 | 12:00–13:30 | Số liệu định lượng | Bảng/biểu đồ: provision, RAM, isolation, latency, coverage | A + C + D |
| 9 | 13:30–14:00 | Kết | Hướng phát triển, cảm ơn | cả nhóm |

Checklist trước khi quay: tắt thông báo hệ điều hành; font terminal ≥ 16; xóa lịch sử trình duyệt;
tài khoản demo `teacher`, `sv01`, `sv02` đã seed; build sẵn image (quay phần build tua nhanh).
