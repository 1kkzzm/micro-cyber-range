# Kịch bản video demo

Thời lượng dự kiến **13 phút 30 giây** cho bản managed. Quay Edge trên desktop ở 1080p và dùng
tài khoản demo riêng cho từng vai trò. A chuẩn bị VM Ubuntu sạch, C quay và dựng, các thành viên
dẫn phần mình phụ trách.

Bản quay nghiệm thu đã xuất thành `Micro-Cyber-Range-Demo-Desktop.mp4` dài
**10 phút 32 giây** trong thư mục nộp cục bộ. Lượt quay dùng cùng một stack Ubuntu
mới, gồm cài đặt thật và video thao tác Edge desktop có phụ đề tiếng Việt.
[Kết quả kiểm video](../09-testing-benchmarks.md#528-lượt-quay-trên-ubuntu-sạch)

| # | Thời lượng | Cảnh (theo spec 3.11 Part C) | Hành động | Người dẫn |
|---|---|---|---|---|
| 0 | 0:00–0:45 | Giới thiệu | Tên đề tài, thành viên và sơ đồ thành phần | D |
| 1 | 0:45–2:30 | Cài trên Ubuntu sạch | Chạy `CR_VM_ENABLED=1 CR_SEED_DEMO=1 ./setup.sh --managed --gui`. Tua nhanh phần build, giữ lệnh cài và kết quả readiness. Cắt đoạn installer in mật khẩu. | A |
| 2 | 2:30–4:00 | Instructor import YAML | Dùng `topologies/examples/3-node-ping.yaml`, đặt `metadata.name` mới để tránh trùng bài seed. Validate, Preview, Publish và giao cho student. | B |
| 3 | 4:00–5:00 | Cấp lab | Student bấm **Refresh labs**, mở bài vừa giao, Start lab và theo dõi graph đổi trạng thái. | A |
| 4 | 5:00–7:15 | Topology và console | Mở Shell của h1 và h2. Từ h1 chạy `ping -c 3 10.0.2.10`. Thu và mở lại panel, đóng một tab rồi kiểm graph vẫn đọc được. | C + B |
| 5 | 7:15–9:15 | Giám sát IDS thụ động | Mở bài **OSPF and passive monitoring** đã seed. Sau khi khôi phục định tuyến, kiểm ping west-host → east-host, check 200 điểm và alert Suricata SID 9000010. | D |
| 6 | 9:15–10:45 | Flag và scoreboard | Dùng bài **CTF Fundamentals**, mở workstation và làm **Hidden in Plain Sight**. Nộp flag của sandbox đang chạy rồi mở Scoreboard. | D |
| 7 | 10:45–11:45 | Hủy lab | Dùng Destroy và kiểm trạng thái. Trên host, kiểm container theo label `cyberrange.sandbox=<sandbox-id>` tại daemon cấp lab và đối chiếu bridge/veth của từng sandbox demo. | A |
| 8 | 11:45–13:30 | Kết quả định lượng | Chiếu biểu đồ cấp lab, RAM, số liệu cô lập và bảng đối chiếu. Nêu mẫu VNC vượt ngưỡng 150 ms và phạm vi IDS đã kiểm. | A + C + D |

Phần quan sát IDS chứng minh luồng cảnh báo thụ động. Từ 08/12/2026, luồng managed đã nhận bài
**Adversary Campaign & Sensor Triage**: giảng viên bấm **Run campaign** trên panel Red Team, ba payload
nmap → hydra → hping3 chạy trong node attacker và Suricata sinh SID 9000001/9000002/9000003. Bản quay
nghiệm thu hiện tại chưa có cảnh này; cần quay bổ sung và ghi lại thời điểm alert.
[Biên bản nghiệm thu](../09-testing-benchmarks.md#5-đối-chiếu-10-bước-của-spec)
