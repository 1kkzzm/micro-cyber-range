# C14 · Kiểm cô lập và phục hồi WireGuard

## Kiểm cô lập A13

Trong Compose project thử, tạo hai sandbox bằng
`topologies/examples/managed-wireguard.yaml`. Hai node `lab-host`
đều dùng `10.23.93.10`. Trong từng `lab-host` thử, dựng HTTP trên
port 8089 trả đúng `lab-a` hoặc `lab-b`. Owner tải file `.conf`
của từng lab. Chạy trên Ubuntu host của stack thử.

```bash
sudo bash scripts/test_isolation.sh --managed-vpn /path/lab-a.conf /path/lab-b.conf
```

Chế độ này kiểm profile đúng định dạng đã phát hành cho topology mẫu,
endpoint IPv4 của máy thử và phạm vi `AllowedIPs`. Hai client `wg-quick`
chạy trong namespace riêng để kiểm hai lab trùng IP. Client thử thứ
ba dùng khóa A ở endpoint B để xác nhận B từ chối khóa ngoài lab.
Một HTTP listener thử trên host kiểm phạm vi quản lý. Host đọc được
sentinel trực tiếp, còn yêu cầu từ phía tunnel bị chặn. Script xóa
namespace và file cấu hình tạm khi kết thúc.

## Phục hồi lifecycle B8

Trên worker của Compose project thử, dùng
`tests/e2e/fixtures/vpn_worker_interruption.py` làm entry point cho Celery.
Hook gọi hàm activate thật rồi ngắt đúng worker child lần đầu, trước
khi cập nhật operation thành công. Mount một thư mục tạm cho hook tại
`/tmp/mcr-vpn-probe` để ghi marker qua các lần worker child khởi động lại.
Giữ tham số Celery của fixture, ví dụ `worker -Q provision --concurrency 1`.

1. Tạo sandbox WireGuard qua API của project thử. Kiểm marker có port
   và container đã cấp. API trả 409 khi job còn `running`.
2. Đặt `updated_at` của chính job thử lùi 160 giây trong PostgreSQL thử
   để qua ngưỡng recovery 150 giây. Gọi `recover_lab_jobs.run()` và
   đợi Celery xử lý lại cùng ID. Tuổi job được mô phỏng, worker child
   ngắt thật.
3. Kiểm operation thành công, container cũ biến mất, port cũ đóng và
   owner nhận cấu hình của runtime mới. Dùng cấu hình mới trong bài
   kiểm cô lập, rồi destroy hai lab.

## Kết quả

Ubuntu 24.04.5, Alembic `d6f8a1023456` trên bản ghép local `a588c7d`
với `main=e17ee73`. Job bị ngắt `1ef41dfd-deda-48d8-b88b-2457571a1269`
đã chạy lại thành công. `test_isolation.sh --managed-vpn` qua ca hai
lab, peer khác lab và host probe. Hai operation destroy hoàn tất,
Compose project dọn xong.

## Máy khách Linux riêng

Ngày 08/12/2026, kiểm bản `e7c579a` trên hai VM Ubuntu 24.04.5 LTS dùng chung mạng NAT VMware. Một VM chạy server, VM kia chạy WireGuard kernel bằng `wg-quick`. Hai sandbox cùng có node `10.23.93.10`. Lần lượt dùng hai profile, máy khách bắt tay thành công và đọc đúng nội dung `lab-a` hoặc `lab-b` từ cùng IP. Route mặc định của máy khách giữ nguyên. Khóa A dùng ở endpoint B không bắt tay được và HTTP hết thời gian chờ.

API trả `no-store` cho profile của owner và HTTP `403` cho student khác hoặc instructor. Student không điều khiển được node VPN bị khóa. Instructor dừng node làm tải profile trả `409`. Sau khi bật lại, khóa cũ bị từ chối ở endpoint mới, profile mới hoạt động và lab B vẫn trả đúng nội dung. Đã xóa hai sandbox và scenario thử. Máy khách không còn interface WireGuard của phép thử.
