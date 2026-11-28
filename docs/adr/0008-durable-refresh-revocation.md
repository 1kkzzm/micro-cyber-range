# ADR-0008: Thu hồi refresh token bền vững khi Redis restart

- Trạng thái: Đã triển khai và qua nghiệm thu trên stack thử Ubuntu.
- Ngày: 2026-11-28. Phạm vi: C2 (#59), tương thích cookie của C12 (#69).
- Nhánh tích hợp: `feat/59-auth-refresh` (rotation qua JSON), `feat/69-client-session`
  (refresh/logout qua cookie). Bản sửa đầu tiên được thử trên `fix/59-refresh-revocation`.

## 1. Lỗi và yêu cầu cần giữ

Thiết kế cũ ghi `auth:refresh:used:<jti>` vào Redis bằng `SET NX`. Tuy nhiên, Compose
chạy Redis với `--save "" --appendonly no` và không có volume dữ liệu cho Redis. Khi
Redis restart, dấu vết mất, nhưng chữ ký và thời hạn JWT vẫn hợp lệ. Vì vậy refresh
token đã dùng có thể đổi token thêm lần nữa. Nhật ký C2 đã tái hiện lỗi trên VM.

Yêu cầu của bản sửa:

1. Token đã dùng để refresh hoặc đã thu hồi khi logout phải tiếp tục bị từ chối sau
   khi Redis mất dữ liệu, miễn là lần ghi thu hồi vào database đã thành công.
2. Nhiều request đồng thời dùng cùng token: chỉ một request được cấp token mới.
3. Khi không ghi được trạng thái thu hồi, refresh trả 503 và không cấp token mới.
4. Giữ hợp đồng theo giai đoạn. C2 refresh qua JSON. C12 chuyển sang cookie HttpOnly,
   trả access token trong body và dùng cùng dấu vết thu hồi khi logout.
5. Có migration và cách chuyển đổi các token từng phát hành bằng thiết kế cũ.

## 2. Các khái niệm để giải thích khi báo cáo

| Khái niệm | Ý nghĩa trong hệ thống |
|---|---|
| JWT | Chuỗi có chữ ký. Server kiểm tra chữ ký và `exp`, nhưng JWT tự nó không biết token đã bị dùng hay thu hồi chưa. |
| Access token | Dùng gọi API, mặc định 30 phút. C12 giữ trong memory của tab. Bản sửa không bổ sung cơ chế thu hồi access token. |
| Refresh token | Dùng lấy access token và refresh token mới, mặc định 7 ngày. Nằm trong cookie `cr_refresh`. |
| `jti` | Mã ngẫu nhiên riêng của mỗi JWT, sinh bằng UUID. Dùng nhận diện từng token, khác với ID người dùng `sub`. |
| Rotation | Mỗi refresh token chỉ được đổi một lần; lần đổi cấp một refresh token có `jti` mới. |
| Blacklist / denylist | Tập dấu vết token không được dùng nữa. Ở đây gồm token đã dùng để refresh và token bị thu hồi khi logout. |
| Persistence | Dữ liệu còn sau restart. PostgreSQL của repo có volume `pgdata`; Redis hiện tại không có persistence. |
| Transaction và commit | Nhóm thao tác DB được xác nhận cùng nhau. Chỉ sau commit thu hồi thành công mới cấp token mới. |
| Khóa chính / unique | DB không cho hai dòng cùng khóa; đây là cơ chế phân xử request đồng thời, kể cả giữa nhiều API process. |
| Fail closed | Khi không xác nhận được điều kiện bảo mật thì không cấp quyền mới. Refresh lỗi DB trả 503. |

Cookie HttpOnly hạn chế JavaScript đọc token; nó không thay thế rotation. Chữ ký JWT
ngăn tự sửa `jti`, `exp` hoặc phiên bản token mà không có secret ký.

## 3. So sánh phương án và quyết định

| Phương án | Nhận xét |
|---|---|
| Bật Redis AOF và thêm volume | Ít thay đổi Python nhưng thay đổi vận hành Redis dùng chung cho Celery/WS. Còn phải chọn chính sách fsync, xử lý lỗi ghi và mất volume. Redis hiện tại được cấu hình là dữ liệu tạm. |
| Chỉ thêm `users.token_version` | Thuận tiện cho đăng xuất tất cả phiên, nhưng một số phiên bản cố định trên user chưa đảm bảo từng refresh token chỉ dùng một lần. Tăng mỗi lần refresh sẽ ảnh hưởng các phiên đăng nhập khác của cùng user. |
| Lưu dấu vết từng token vào PostgreSQL | Tận dụng DB, transaction, migration và volume đã có. Khóa chính giữ rotation nguyên tử. Thêm một transaction ngắn mỗi refresh/logout. **Chọn phương án này.** |

Không giữ thêm bản sao blacklist trong Redis: hai nơi cùng quyết định sẽ tạo bài toán
đồng bộ và cache miss. Redis tiếp tục phục vụ vé WS, pub/sub và hàng đợi như trước.

## 4. Thiết kế dữ liệu và luồng thực thi

Bảng `used_refresh_tokens`:

| Cột | Kiểu | Mục đích |
|---|---|---|
| `jti_hash` | `varchar(64)`, PRIMARY KEY | SHA-256 của `jti`, nhận diện token đã dùng. Không lưu JWT hoặc refresh cookie. |
| `expires_at` | `timestamptz`, NOT NULL, có index | Lưu mốc `exp` UTC để dọn dấu vết hết hạn. SQLite dùng kiểu datetime tương ứng khi test. |

Không cần foreign key tới user: bảng phục vụ kiểm tra từng token, không dùng để liệt
kê phiên theo người dùng. Token ngẫu nhiên đã có `jti`; SHA-256 giữ khóa cố định 64 ký
tự, không phải cơ chế mã hóa JWT hay hash mật khẩu.

```mermaid
sequenceDiagram
    participant B as Browser
    participant A as FastAPI
    participant P as PostgreSQL
    B->>A: POST /auth/refresh + cookie R1
    A->>A: Kiểm tra JWT, phiên bản, user và hạn dùng
    A->>P: Transaction: xóa dòng hết hạn, INSERT hash(jti R1)
    alt Khóa chính chưa tồn tại, COMMIT thành công
        P-->>A: Đã lưu bền vững
        A-->>B: 200 + access mới + cookie R2
    else Trùng khóa chính
        P-->>A: Unique violation, ROLLBACK
        A-->>B: 401: token đã dùng
    else Lỗi ghi hoặc commit DB
        P-->>A: Lỗi, không xác nhận thành công
        A-->>B: 503, không cấp token mới
    end
```

`mark_used(db, payload)` dùng session DB của request. Refresh đọc user và ghi dấu
vết trên cùng một kết nối. Nếu mỗi request vừa giữ kết nối đọc user vừa đợi thêm
kết nối để ghi, nhiều request đồng thời có thể chiếm hết pool. Hàm kiểm tra `jti` khác rỗng và
`exp` là số hữu hạn, biểu diễn được và còn hạn; không nhận `bool`, NaN hay infinity.
Sau đó xóa dòng hết hạn, thêm dấu vết mới và commit. Với cấu trúc bảng hiện tại,
`IntegrityError` khi thêm dữ liệu hợp lệ là trùng khóa chính: rollback và trả False.
Lỗi SQLAlchemy khi đọc user hoặc ghi thu hồi refresh trả 503. API cũng kiểm tra hạn dùng
sau commit vì thao tác ghi có thể phải chờ khóa đến lúc token hết hạn.

Không làm `SELECT` để hỏi token đã tồn tại rồi mới `INSERT`: hai request có thể cùng
đọc thấy chưa có. Hai INSERT cạnh tranh sẽ được chính database phân xử; request thua
không nhận được token mới. Không cần khóa trong memory hoặc khóa Redis.

Dọn dấu vết chỉ xóa `expires_at <= now` trong cùng transaction. Dấu vết còn hạn luôn
giữ lại. Khi không có refresh/logout, dòng hết hạn có thể còn nằm trong DB đến lần
ghi kế tiếp; điều này không làm token sống lại. Index giúp tìm dòng hết hạn; tải lớn
hơn cần đo chi phí DELETE trước khi cân nhắc job dọn riêng.

## 5. Khó khăn và các đánh đổi đã xử lý

**Dữ liệu thu hồi cũ không tự xuất hiện trong DB.** Chỉ đổi nơi lưu sẽ khiến token cũ
đã dùng trong Redis có thể được chấp nhận ở DB trống. Vì vậy token refresh mới có
claim được ký `refresh_version=1`; bộ giải mã refresh từ chối token thiếu marker hoặc
sai kiểu/giá trị. Các phiên trước nâng cấp phải đăng nhập lại một lần. Access token
cũ vẫn chạy đến hết hạn; không đổi JWT secret vì việc đó ảnh hưởng cả access token.

**Không chạy lẫn API cũ và mới.** API cũ không kiểm tra marker và còn dùng Redis, nên
có thể phá điều kiện thu hồi bền vững. Triển khai đồng bộ tất cả API instance. Không
cần migrate các key Redis cũ, vì tất cả refresh token thuộc định dạng cũ đã bị từ chối.

**C2 và C12 nằm trên các nhánh khác nhau.** C2 mang model, migration và rotation
bền vững với hợp đồng JSON. C12 kế thừa migration và dùng cùng service cho refresh
qua cookie và logout. Hai PR theo thứ tự C3 → C2 → C12.

**Commit thành công nhưng response bị mất.** R1 đã bị thu hồi, browser chưa nhận R2;
gửi lại R1 nhận 401 và cần đăng nhập lại. Tương tự, lỗi kết nối đúng lúc COMMIT có thể
khiến client nhận 503 dù DB đã commit; lần thử lại có thể là 401. Bản sửa ưu tiên
không chấp nhận lại token; không thêm khoảng thời gian cho phép replay.

**Logout khi DB không ghi được.** Giữ hợp đồng C12 hiện có: luôn 204 và xóa cookie.
Trong tình huống này không bảo đảm thu hồi bản sao token đã bị đánh cắp. Đây là giới
hạn còn lại, cần quyết định riêng nếu muốn logout chỉ báo thành công sau khi ghi DB.
Ngay cả khi logout thành công, access token đã cấp vẫn sống tới hết hạn tối đa 30 phút.

**Giới hạn bền vững.** Restart Redis, restart API hay mở lại kết nối DB không xóa bảng.
Xóa volume PostgreSQL hoặc restore backup cũ vẫn có thể mất dấu vết thu hồi. Khi phục
hồi DB từ backup cũ cần vô hiệu hóa refresh token đang lưu hành bằng tăng marker
phiên bản trên toàn bộ API hoặc chính sách phục hồi tương đương. Không dùng
`docker compose down -v` như một cách restart khi nghiệm thu.

## 6. File triển khai và cách nâng cấp

| File | Vai trò |
|---|---|
| `backend/app/models/refresh_token.py`, `models/__init__.py` | Khai báo bảng, đăng ký metadata cho Alembic/test. |
| `backend/alembic/versions/0002_used_refresh_tokens.py` | Revision `c2d4e6f80123`, nối `88abdcbb04ca`; upgrade tạo bảng/index, downgrade chỉ xóa bảng/index này. |
| `backend/app/services/refresh_tokens.py` | Validation, cleanup, INSERT, commit, phân xử trùng token. |
| `backend/app/core/security.py` | Phát hành và kiểm tra marker refresh; giữ access token như cũ. |
| `backend/app/api/routes/auth.py` | Đổi xử lý lỗi ghi refresh từ Redis sang SQLAlchemy; logout dùng cùng service. |

Trên Ubuntu của nhóm, sau khi tích hợp nhánh và chuẩn bị `.env` theo hướng dẫn repo:

```bash
# Dừng tất cả API cũ trước khi đưa code mới vào phục vụ.
docker compose stop api
docker compose build api
docker compose run --rm api alembic upgrade head
docker compose up -d api
docker compose exec api alembic current
```

Container API đã có `alembic upgrade head` trong lệnh khởi động; bước chạy migration
riêng ở trên giúp phát hiện lỗi trước khi mở API. Dev override chỉ mount `backend/app`,
không mount thư mục migration: phải build image mới, không chỉ restart hot reload.
Sau nâng cấp, kiểm tra revision là `c2d4e6f80123`, thông báo người dùng đăng nhập lại.

Downgrade về `88abdcbb04ca` xóa dấu vết thu hồi; chỉ dùng khi đã dừng API mới. Quay về
code cũ đồng nghĩa quay lại lỗi Redis restart. Không coi downgrade là rollback an toàn
cho phiên đang tồn tại; cần vô hiệu hóa các phiên nếu bắt buộc quay về thiết kế cũ.

## 7. Kiểm chứng và phần cần nghiệm thu trên VM

Các test ở `test_refresh_revocation.py` dùng SQLite file và Redis giả: xoay R1 thành
R2, xóa sạch Redis, dispose pool DB để mở kết nối mới, R1 vẫn 401 và R2 vẫn 200.
Logout rồi xóa Redis vẫn từ chối token cũ. Test commit lỗi xác nhận 503, không có
access token/cookie mới và token vẫn dùng được khi transaction chắc chắn rollback.
Test còn kiểm tra token cũ/sai phiên bản, payload sai, hash và cleanup giữ dòng còn hạn.
`test_auth_session.py` kiểm tra ba refresh đồng thời chỉ có một 200; Redis không kết
nối vẫn refresh được nhưng readiness vẫn 503. Các test cookie C12 phải tiếp tục qua.

`test_refresh_migration.py` thực sự chạy Alembic trên DB SQLite tạm: upgrade, kiểm tra
PK/index, `alembic check` so sánh schema với model, downgrade rồi upgrade lại.

```bash
cd backend
uv run pytest tests/test_auth_session.py tests/test_refresh_revocation.py tests/test_refresh_migration.py
```

Khi VM Ubuntu hoạt động, chạy lệnh này từ thư mục gốc của checkout bản sửa:

```bash
python3 scripts/verify_c2_redis_restart.py --contract json    # C2
python3 scripts/verify_c2_redis_restart.py --contract cookie  # C12
```

Script dựng một [Compose project có tên riêng](https://docs.docker.com/compose/how-tos/project-name/),
có database/volume riêng và chỉ mở cổng API trên loopback. Trên PostgreSQL, script
đưa schema lên revision ban đầu, tạo user thử rồi nâng lên revision bản sửa. Script
kiểm user vẫn giữ nguyên và bảng mới có hai index. Sau khi tạo phiên thử, script
restart Redis, xác minh `run_id` đổi và marker trong RAM mất. PostgreSQL phải còn
hai dấu thu hồi. R1 cũ và token logout phải trả 401. Trong ba request R2 đồng thời
phải có đúng một 200. Script kiểm thêm readiness lúc Redis dừng, refresh lúc Redis
dừng, audit đăng nhập và trạng thái thu hồi sau restart PostgreSQL/API. Token và bí
mật thử chỉ dùng trong phép đo. Script tự dọn project cùng volume tạm.

Ngày 28/11/2026, đã resume VMware `cyberrange-dev` và xác minh Ubuntu 24.04.5 LTS
qua SSH. Bài nghiệm thu chạy với PostgreSQL 17.12, Redis 7.4.12 và Docker Compose
5.8.0. Migration `88abdcbb04ca → c2d4e6f80123` giữ nguyên user thử. Redis đổi
`run_id` và mất marker, còn PostgreSQL giữ hai dấu vết thu hồi. R1 và token
đã logout trả 401. Ba request R2 đồng thời cho `[200, 401, 401]`. Readiness trả
503 khi Redis dừng trong khi refresh vẫn trả 200. Sau khi Redis, PostgreSQL và API
hồi phục, readiness trở lại 200 và R1 vẫn bị từ chối. Audit login đúng/sai qua.

Lượt đầu dừng ở probe sau khi restart PostgreSQL/API. Lượt sau restart tuần tự và
đọc lại cổng loopback do Docker cấp cho API. Docker đổi cổng từ 32770 sang 32771,
nên phép thử phải lấy lại địa chỉ đích trước khi gọi readiness. Đây là thay đổi ở
script nghiệm thu. Bản ứng dụng chạy trong cả hai lượt giống nhau.
[Môi trường, bảng kết quả và ghi chú tái lập](../pr/fix-59-refresh-revocation.md)

## 8. Tài liệu tham khảo

- [SQLAlchemy: transaction commit/rollback](https://docs.sqlalchemy.org/en/20/orm/session_basics.html#framing-out-a-begin-commit-rollback-block).
- [PostgreSQL: primary key và unique constraints](https://www.postgresql.org/docs/current/ddl-constraints.html#DDL-CONSTRAINTS-UNIQUE-CONSTRAINTS).
- [Alembic: chạy migration](https://alembic.sqlalchemy.org/en/latest/tutorial.html#running-our-first-migration).
- Nhật ký C2/C12 giữ các số đo lịch sử của Antigravity; bản sửa được chuẩn bị với Codex
  để debug lỗi C2, cần người phụ trách đọc và tự giải thích thiết kế trước khi báo cáo.
