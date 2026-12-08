# 07 — REST & WebSocket API

> Spec đầy đủ (sinh từ code, CI đảm bảo luôn đồng bộ): [`docs/api/openapi.yaml`](api/openapi.yaml)
> · Swagger UI khi chạy: `http://localhost:8080/docs` · Quy ước & auth: **C (ACCESS)**; mỗi nhóm endpoint do role của mảng đó làm (cột Trạng thái).

## 1. Quy ước

| Mục | Quy ước |
|---|---|
| Base path | `/api/v1` (REST), `/ws` (WebSocket) |
| Auth | `Authorization: Bearer <access JWT>` (30'); refresh token 7 ngày qua `/auth/refresh` |
| Swagger "Authorize" | dùng `/auth/token` (form) |
| WS auth | `?ticket=` lấy từ `POST /auth/ws-ticket` (dùng 1 lần, sống 30 s) — tránh lộ JWT trong URL/log |
| Định dạng | JSON UTF-8; riêng `/scenarios/validate`, `/scenarios/preview` nhận `text/plain` (YAML) |
| Phân trang | `?limit=&offset=` → `{items, total, limit, offset}` |
| Tác vụ dài | trả **202** + `{job_id}` hoặc resource ở trạng thái trung gian; tiến độ qua WS |
| Lỗi | `{"detail": "..."}` hoặc `{"detail": [...]}`; 401 chưa đăng nhập, 403 sai role, 404, 409 xung đột trạng thái/trùng, 422 validate, 429 quota/rate-limit, **501 = endpoint còn TODO** |
| Phiên bản OpenAPI | FastAPI sinh **3.1.0**. Bản [3.0.3 dùng cho hồ sơ nộp](api/openapi-3.0.yaml) đã qua validator và luôn đồng bộ qua `make openapi`. |

## 2. RBAC

| Role | Quyền |
|---|---|
| `student` | xem scenario được giao; tạo/điều khiển/xem **sandbox của mình**; terminal node `student_access=true`; nộp flag; xem scoreboard |
| `instructor` | + CRUD scenario, giao bài, xem/điều khiển **mọi** sandbox, chạy attack/traffic, xem alert, chấm tay |
| `admin` | + quản lý user, system stats, cleanup, audit log |

## 3. Danh sách endpoint

Trạng thái: ✅ đã hiện thực trong skeleton · 🔧 TODO (trả 501) — owner trong ngoặc.

| Method | Path | Role | Mô tả | Trạng thái |
|---|---|---|---|---|
| GET | `/health`, `/health/ready` | public | liveness / readiness (DB, Redis, Docker; lỗi → 503) | ✅ |
| POST | `/auth/login` | public | JSON login → `AccessToken {access_token, token_type, expires_in}`; refresh token đặt vào cookie `cr_refresh` (HttpOnly, SameSite=Strict, Path=`/api/v1/auth`, Secure khi HTTPS) | ✅ |
| POST | `/auth/token` | public | form login (Swagger) → `AccessToken` + cookie như `/login` | ✅ |
| POST | `/auth/refresh` | cookie | đọc cookie `cr_refresh` (không nhận token trong body) → `AccessToken` mới + cookie mới; mỗi refresh token dùng 1 lần (dùng lại/thiếu cookie → 401, Redis lỗi → 503) | ✅ |
| POST | `/auth/logout` | cookie | thu hồi refresh token trong cookie và xóa cookie; luôn 204 | ✅ |
| GET | `/auth/me` | any | user hiện tại | ✅ |
| POST | `/auth/ws-ticket` | any | vé mở WS (Redis `SET NX EX`, dùng 1 lần bằng `GETDEL`) | ✅ |
| POST | `/auth/change-password` | any | đổi mật khẩu tài khoản hiện tại, tăng `token_version` và xoay phiên mới | ✅ |
| GET/POST | `/users` | admin | list (lọc role, q) / tạo | ✅ |
| GET/PATCH/DELETE | `/users/{id}` | admin (GET: chính mình) | chi tiết / sửa / vô hiệu hóa | ✅ |
| POST | `/scenarios/validate` | staff | validate YAML (tối đa 5 MiB) → lỗi chi tiết | ✅ |
| POST | `/scenarios/preview` | staff | YAML → graph (chưa lưu, tối đa 5 MiB) | ✅ |
| GET/POST | `/scenarios` | any / staff | list theo quyền / tạo từ YAML | ✅ LAB |
| POST | `/scenarios/import` | staff | upload `.yaml`/`.zip` | ✅ LAB |
| GET/PATCH/DELETE | `/scenarios/{id}` | any / staff | Staff dùng ETag khi sửa/xóa | ✅ LAB |
| POST | `/scenarios/{id}/draft-copy` | staff | nhân bản scenario làm bản nháp mới | ✅ LAB |
| GET | `/scenarios/{id}/graph` | any | graph tĩnh | ✅ LAB |
| GET | `/scenarios/{id}/progress` | staff | ma trận tiến độ làm bài và điểm theo sinh viên | ✅ LAB |
| GET | `/learning/progress` | any | thống kê tổng hợp giải bài & streak của user | ✅ LAB |
| GET | `/learning/path` | any | lộ trình bài học gom theo chủ đề và thứ tự | ✅ LAB |
| GET | `/learning/labs/{scenario_id}` | any | điểm vào lab học tập (`start` / `resume` / `cleanup` / `waiting`) | ✅ LAB |
| GET | `/challenges` | any | danh mục challenge có tìm kiếm/lọc/phân trang | ✅ LAB |
| GET/POST | `/assignments` | any / staff | | ✅ LAB |
| GET | `/assignments/students` | staff | Roster sinh viên đang hoạt động (có tìm kiếm, phân trang) | ✅ LAB |
| DELETE | `/assignments/{id}` | staff | | ✅ LAB |
| GET/POST | `/sandboxes` | any | list / tạo (202) | ✅ LAB |
| GET/DELETE | `/sandboxes/{id}` | owner, staff | chi tiết / destroy (202) | ✅ LAB |
| GET | `/sandboxes/{id}/operations/{job_id}` | owner, staff | trạng thái job lifecycle của sandbox | ✅ LAB |
| GET | `/sandboxes/{id}/topology` | owner, staff | graph + trạng thái node + `scenario_title` + `expires_at` | ✅ LAB |
| GET | `/sandboxes/{id}/vpn-config` | owner | file WireGuard `.conf` với `Cache-Control: no-store`, 403 sai quyền hoặc 409 chưa sẵn sàng | ✅ LAB |
| POST | `/sandboxes/{id}/actions/{start\|stop\|reset}` | owner, staff | 202 | ✅ LAB |
| POST | `/sandboxes/{id}/nodes/{node}/actions/{start\|stop\|restart}` | owner, staff | 202 | ✅ LAB |
| GET | `/sandboxes/{id}/attacks` | staff | catalog | ✅ SEC |
| POST | `/sandboxes/{id}/attacks/{key}/run` | staff | 202 AttackRun | ✅ SEC |
| POST | `/sandboxes/{id}/campaign/run` | staff | 202 `job_id`; chạy toàn bộ attack của topology theo thứ tự YAML (D15) | ✅ SEC |
| GET | `/sandboxes/{id}/attack-runs` | staff | lịch sử | ✅ SEC |
| POST | `/sandboxes/{id}/traffic/{profile}/{start\|stop}` | staff | điều khiển luồng traffic nền | ✅ SEC |
| GET | `/sandboxes/{id}/alerts` | owner, staff | alert Suricata | ✅ SEC |
| GET | `/sandboxes/{id}/challenges` | owner, staff | trạng thái challenge | ✅ SEC |
| POST | `/sandboxes/{id}/submissions` | owner | nộp flag | ✅ SEC |
| POST | `/sandboxes/{id}/checks/run` | owner, staff | chạy check ngay | ✅ SEC |
| POST | `/sandboxes/{id}/grade` | staff | chấm tay | ✅ SEC |
| GET | `/scoreboard?scenario_id=` | any | leaderboard | ✅ SEC |
| GET | `/admin/system` | admin | CPU/load của host (`/proc`) + RAM riêng của Cyber Range (`app_mem_platform_mb`/`app_mem_sandboxes_mb`: tổng Docker stats của container compose + node sandbox, không tính process khác trên host) + số sandbox active + container/bridge/veth (snapshot worker mỗi 10 s, Redis `system:snapshot`) | ✅ |
| POST | `/admin/cleanup` | admin | 202 + `job_id`: Celery `cleanup_orphans` (container/veth/bridge/rule); body `{"prune_storage": true}` dọn thêm image `<none>` + build cache | ✅ |
| GET | `/admin/audit?limit=` | admin | audit log, mới nhất trước (`limit` 1–500) | ✅ |
| GET | `/admin/audit/page` | admin | audit log phân trang, lọc theo `action_prefix`, `target_type`, `q` | ✅ |

### 3.1 Điều kiện cập nhật scenario

- `GET /scenarios/{id}` trả strong `ETag` cho DTO của người gọi. Client gửi lại tag đã đọc qua `If-Match` khi PATCH hoặc DELETE.
- Thiếu tag theo phiên bản, kể cả gửi wildcard `*`, trả 428 với `Cache-Control: private, no-store`. Header sai cú pháp trả 400. Tag cũ hoặc tag yếu không khớp trả 412. Xung đột nghiệp vụ như xóa scenario đã dùng vẫn trả 409.
- PATCH trả DTO và tag mới. PUT cũ vẫn nhận trong giai đoạn chuyển đổi nhưng đã đánh dấu deprecated; cũng cần `If-Match`.

### 3.2 Theo dõi tác vụ sandbox

- Provision, start, stop, reset, destroy và thao tác node trả 202, `job_id` và `status_url`. `Location` trỏ tới cùng URL. Tạo sandbox vẫn trả thông tin sandbox trong body.
- Nếu broker không nhận job (`apply_async` lỗi), endpoint trả **503** kèm thông báo kiểm tra worker. Tạo sandbox thất bại không để lại sandbox hay operation `pending` (không chiếm quota); thao tác trên sandbox đang chạy giữ nguyên trạng thái trước yêu cầu và operation ghi `failed`.
- `GET /sandboxes/{id}/operations/{job_id}` trả trạng thái theo job (`queued`, `running`, `succeeded`, `failed`, `cancelled`). Chỉ chủ sandbox và staff được đọc. Kết quả là snapshot từ PostgreSQL, không cần Redis Pub/Sub.
- Danh sách, chi tiết và topology của sandbox trả `lifecycle_revision` và `runtime_generation`. Revision tăng theo thao tác B8 của từng sandbox. Generation đổi sau mỗi lần provision hoặc reset thành công; sandbox cũ có thể trả null. Topology đọc trạng thái node và revision trong cùng một truy vấn.
- `GET /sandboxes?cleanup_blocked=true` liệt kê lab đã hết retry dọn. Admin xem số slot đang giữ và số lab cần dọn trên trang System; dùng Destroy để thử lại. Dọn thất bại không giải phóng quota.

## 4. WebSocket

### 4.1 `/ws/sandboxes/{id}/events?ticket=`
Server → client, mỗi message 1 JSON có `type` và `ts` (ISO-8601):

| `type` | Payload | Phát bởi |
|---|---|---|
| `sandbox.status` | `lifecycle_revision`, `status`, `runtime_generation`, `provision_seconds` | Worker sau commit trạng thái nhận job hoặc kết quả |
| `provision.step` | `lifecycle_revision`, `step_order`, `step`, `count` | Worker trong lúc provision/reset |
| `provision.done` / `provision.failed` | `lifecycle_revision`, `seconds` nếu thành công | Worker sau commit kết quả |
| `node.status` | `lifecycle_revision`, `node`, `status` (`running\|stopped\|error\|…`) | Worker sau commit trạng thái node |
| `attack.output` | `run_id`, `line` | run_attack |
| `attack.finished` | `run_id`, `exit_code` | run_attack |
| `campaign.started` | `attacks` (danh sách key theo thứ tự chạy) | run_campaign |
| `check.result` | `challenge`, `passed` | run_checks |
| `challenge.solved` | `challenge` | Chấm tay hoặc chấm flag thành công |
| `ids.alert` | `signature`, `src_ip`, `dest_ip`, … | ingest_ids_alerts |
| `sandbox.destroyed` | `lifecycle_revision` | Worker sau commit destroy |

Client mở với `stream_ready=true` sẽ nhận frame điều khiển `{"type":"stream.ready"}`
ngay khi Redis xác nhận subscription. Sau đó client lấy snapshot REST để
bù event đã bỏ lỡ. So revision trước khi áp thay đổi. Progress trong
cùng revision dùng `step_order`. `ts` phục vụ hiển thị và đo thời gian.

Client có thể gửi `"ping"` để giữ kết nối. Đóng với code `4401` = ticket sai/hết hạn, `4403` = không đủ quyền. `1011` = server mất kết nối Redis (client nên kết nối lại với vé mới).

### 4.2 `/ws/sandboxes/{id}/nodes/{node}/terminal?ticket=`
- Client → server: frame **binary** = byte phím gõ/dán (UTF-8), đưa nguyên vào stdin; frame **text** = lệnh điều khiển JSON `{"type":"resize","cols":120,"rows":40}` (1 ≤ cols, rows ≤ 500; frame text khác bị bỏ qua). Tách theo loại frame nên dán chuỗi JSON vào terminal không bị hiểu nhầm thành resize.
- Server → client: **binary** = output TTY thô.
- Đóng `1000` khi shell thoát, `1011` khi exec/cấu hình console lỗi. Mã `4404` khi
  thiếu node, console khác shell hoặc node đang chạy nhưng thiếu container. Mã
  `4409` khi sandbox hoặc node chưa ở trạng thái `running`, kể cả node pending
  chưa gán container. Student mở node có `student_access=false` nhận `4403`.
- Khi WebSocket đóng, server gửi `SIGHUP` vào shell của phiên (giống ngắt SSH): shell và chương trình foreground thoát, job chạy nền vẫn sống.

### 4.3 `/ws/scoreboard?ticket=`
`{"type":"score.updated","scenario_id":..., "user_id":..., "score":...}`

## 5. Quy trình thay đổi API

1. Sửa schema (`backend/app/schemas`) + route.
2. `make openapi` → commit các bản OpenAPI 3.1 và 3.0.3 trong `docs/api/`.
3. `cd frontend && npm run gen:api` → commit `src/api/schema.d.ts`.
4. CI fail nếu quên bước 2 hoặc 3.
