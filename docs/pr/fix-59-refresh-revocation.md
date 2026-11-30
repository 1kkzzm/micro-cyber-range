# Bản sửa C2 (#59): Giữ dấu vết thu hồi sau Redis restart

Nhánh `fix/59-refresh-revocation` tiếp nối `feat/69-client-session` để dùng chung
cơ chế thu hồi cho refresh và logout qua cookie. Redis mất dữ liệu không còn làm
mất trạng thái thu hồi. PostgreSQL ghi hash của `jti` trước khi API cấp token mới.
Migration thêm bảng riêng và token refresh mới mang marker `refresh_version=1`.
Người dùng có phiên cũ cần đăng nhập lại một lần sau nâng cấp.

Tài liệu cho phần báo cáo gồm nguyên nhân, lựa chọn thiết kế, sơ đồ tuần tự, xử lý
request đồng thời, lỗi commit và quy trình migration. [ADR-0008](../adr/0008-durable-refresh-revocation.md)

| Kiểm tra hồi quy | Kết quả cần giữ |
|---|---|
| Refresh R1 lấy R2, xóa Redis giả và mở lại kết nối DB | R1 trả 401, R2 trả 200 |
| Logout rồi xóa Redis giả | Token đã thu hồi trả 401 |
| Ba request refresh dùng cùng token | Một 200, hai 401 |
| DB lỗi khi đọc user hoặc commit | 503, không cấp access token hoặc refresh cookie mới |
| Refresh token thiếu marker hoặc marker sai | 401, access token hiện tại vẫn dùng được |
| Alembic trên SQLite file tạm | Upgrade tạo PK và index, downgrade giữ các bảng cũ, upgrade lại và `alembic check` qua |

Test mất Redis được đối chứng với service Redis của commit nền `058ff81`. Sau khi
xóa Redis giả, service cũ cho R1 trả 200 và test fail tại chỗ mong đợi 401.

Toàn bộ backend trên nhánh sửa đạt **94 test pass, coverage 90,15%** với Windows,
SQLite và Redis giả. Ruff check và format pass. Sinh lại OpenAPI cho kết quả khớp
schema đã commit. Lượt chuẩn bị chạy lại 47 test phần auth, cookie, thu hồi và
Alembic, tất cả pass với SQLite/Redis giả.

### Nghiệm thu PostgreSQL và Redis thật trên Ubuntu (28/11/2026)

VM VMware `cyberrange-dev` được resume và truy cập qua SSH alias
`cyberrange-vm`. Xác nhận từ guest: Ubuntu 24.04.5 LTS, kernel
`6.8.0-149-generic`, 4 vCPU theo cấu hình VM, RAM thấy được 7941 MiB.
Docker Engine 29.10.0, Compose v5.8.0, PostgreSQL 17.12, Redis 7.4.12.

Ứng dụng lấy từ archive của `f67f106`, bao gồm bản sửa `61bc0a2`. Lượt
cuối dùng script trong commit ghi nhật ký này và chạy trong Compose project
`mcr-c2-42d6148008`. Script kết thúc với exit code 0.

| Ca kiểm chứng | Kết quả quan sát được |
|---|---|
| Dựng schema cũ, tạo user thử, rồi chạy Alembic upgrade | PASS. Từ revision `88abdcbb04ca` lên `c2d4e6f80123`. ID user cũ giữ nguyên, bảng thu hồi có hai index. |
| Refresh R1 thành R2 và logout một phiên khác | PASS. HTTP 200 và 204. PostgreSQL có hai dấu vết thu hồi trước restart. |
| `docker compose restart redis` | PASS. `run_id` thay đổi, sentinel không còn trong Redis và PostgreSQL vẫn có hai dấu vết thu hồi. |
| Gọi lại bằng R1 và token của phiên logout | PASS. Cả hai trả HTTP 401 sau Redis restart. |
| Ba request đồng thời gửi R2 | PASS. Một HTTP 200, hai HTTP 401. |
| Dừng Redis rồi khởi động lại | PASS. Readiness 503 với Redis lỗi và DB ổn. Refresh vẫn 200. Readiness về 200 sau khi Redis chạy lại. |
| Restart PostgreSQL giữ volume, sau đó restart API | PASS. Readiness về 200 sau mỗi lần restart, R1 vẫn trả 401. |
| Audit đăng nhập | PASS. Login sai trả 401. Admin đọc được cả `auth.login` và `auth.login_failed`; không có giá trị mật khẩu hoặc token thử. |
| Dọn môi trường thử | PASS. Còn 0 container, 0 volume và 0 network của project thử. Stack nhóm vẫn chạy 5 service. |

Lượt đầu đã qua ca Redis restart và tính đồng thời, rồi dừng tại readiness sau
khi restart PostgreSQL/API. Đổi script sang restart từng service, đợi readiness và
đọc lại cổng API. Lượt cuối quan sát cổng loopback đổi từ 32770 sang 32771 sau
restart API. Điều này giải thích vì sao việc giữ cổng cũ có thể làm probe fail dù
container API đã healthy. Chạy lại đầy đủ trên project mới sau khi chỉnh script.

Tái lập từ thư mục gốc trên VM bằng `python3 scripts/verify_c2_redis_restart.py`.
Kết quả xác nhận nhánh sửa C2 chạy cùng backend C12. Review migration, PR/CI và
kiểm browser C12 là các bước tích hợp tiếp theo.
[Thiết kế và quy trình ở mục 7 của ADR](../adr/0008-durable-refresh-revocation.md)

### Kiểm lại hợp đồng JSON của C2 với C3 hiện tại (29/11/2026)

Ghép head C2 `0ad9114` với C3 `5b6b925` trên Ubuntu 24.04.5 LTS. C3 bổ sung
mã đóng WS 1011 khi DB lỗi. Chuỗi Alembic của C2 vẫn từ `88abdcbb04ca`
lên `c2d4e6f80123`. Mã được kiểm từ tree `9a830c5` trước khi ghi nhật ký này.

`python3 scripts/verify_c2_redis_restart.py --contract json` kết thúc với exit
code 0 trong project thử `mcr-c2-44f46a3e6d` trên PostgreSQL 17.12 và Redis 7.4.12.

| Ca kiểm | Kết quả |
|---|---|
| Upgrade, downgrade rồi upgrade trên PostgreSQL thử | Giữ ID user, kiểm PK/index và `alembic check` qua. Downgrade bỏ bảng thu hồi. |
| Redis restart và ba lượt refresh đồng thời | Sentinel mất, PostgreSQL giữ dấu vết. R1 trả 401, ba lượt R2 trả 200/401/401. |
| Readiness và audit khi dependency thay đổi | Redis dừng thì readiness 503, refresh hợp lệ vẫn 200. Sau restart Redis/PostgreSQL/API, readiness 200 và R1 vẫn 401. Audit có hai loại login và đã lọc credential. |
| Dọn project | 0 container, 0 volume, 0 network. Stack nhóm vẫn chạy 5 service. |

Preflight Ubuntu đạt 85 backend (90,15% coverage), 71 orchestrator, 7 frontend.
Ruff, ESLint, typecheck, frontend build và validate topology mẫu đều qua.
OpenAPI và types sinh lại khớp từng byte với artifact trên tree thử. Khi #106
đổi nền sang main sau C3, kiểm lại migration và CI trên bản ghép sẽ merge.

### Migration trên nền B8 (30/11/2026)

Trên `main` tại `44decac`, hai migration vòng đời lab nằm sau revision C2.
Bài kiểm nâng riêng tới `c2d4e6f80123` để kiểm PK, index và downgrade của C2
trong cơ sở dữ liệu mới. Sau khi nâng lại tới C2, bài kiểm thêm một bản ghi
thu hồi thử, đọc head duy nhất từ Alembic, rồi nâng tới head. Cả user lẫn
bản ghi thu hồi phải còn ở head. `alembic check` kiểm lược đồ PG với metadata
hiện hành. Downgrade C2 xóa bảng thu hồi và chỉ chạy trong DB thử. Trình tự
này giới hạn downgrade ở cặp revision C2 và revision ngay trước nó.

API hiện dùng cả volume `scenario-bundles` để lưu bundle của B. Script giữ
khai báo volume của Compose và đặt tên theo project tạm cùng với mạng. Nhờ
vậy, bài kiểm chạy được với cấu hình hiện hành và có thể dọn cả hai volume.

Lệnh `python3 scripts/verify_c2_redis_restart.py --contract cookie` qua trên
Ubuntu 24.04.5 LTS, PostgreSQL 17.12 và Redis 7.4.12:

| Ca kiểm | Kết quả |
|---|---|
| Nâng từ schema gốc đến C2, hạ rồi nâng lại | Đúng revision, giữ ID user và kiểm đúng PK/index. |
| Nâng C2 đến head `b4c6e8a01234` | Giữ user và bản ghi thu hồi, `alembic check` qua. |
| Restart Redis | Redis đổi run ID và mất sentinel. PostgreSQL giữ số bản ghi. Refresh cookie đã xoay và cookie đã logout đều trả 401. |
| Refresh đồng thời, Redis dừng | Cùng một cookie có kết quả 200/401/401. Khi Redis dừng, readiness trả 503 nhưng cookie hợp lệ vẫn refresh được. |
| Restart PostgreSQL và API, kiểm audit | Readiness trở về 200, cookie cũ vẫn trả 401. Audit ghi hai loại login và không chứa credential thử. |
