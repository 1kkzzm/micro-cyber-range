# C4/C9 · Đồng bộ vòng đời sandbox

LabPage cũ đệm trạng thái node trong lúc lấy topology, nhưng REST và
WebSocket thiếu mốc chung giữa hai lần reset cùng sandbox. Dashboard chỉ
poll khi trạng thái đã là trung gian. Vì vậy nếu một nơi khác reset lab
đang chạy, Dashboard có thể giữ trạng thái cũ và LabPage khó phân biệt
tiến độ của hai lần dựng.

## Hợp đồng dữ liệu

| Mốc B8 | Nơi ghi | Dữ liệu gửi |
| --- | --- | --- |
| Enqueue | API và tác vụ TTL giữ khóa hàng sandbox | Tăng `lifecycle_revision`, lưu job và trạng thái chờ cùng transaction |
| Claim hoặc retry | Worker giữ khóa hàng sandbox | Tăng revision, commit xong phát `sandbox.status` |
| Provision/reset đang chạy | Worker | `provision.step` mang revision lúc claim và `step_order` tăng trong lượt đó |
| Kết thúc | Worker giữ khóa hàng sandbox | Tăng revision, lưu node và kết quả cùng transaction, rồi phát `node.status`, event kết quả và `sandbox.status` |
| Reconnect | Redis báo ACK qua `stream.ready` | LabPage lấy topology, Dashboard lấy lại danh sách. Topology đọc revision và trạng thái node cùng một snapshot PostgreSQL |

Browser bỏ qua snapshot hoặc event có revision thấp hơn. Trong cùng một
revision, `step_order` giữ tiến độ mới nhất. Snapshot đã commit đủ dữ liệu
node nên có thể bỏ qua frame trạng thái node của cùng revision. Dashboard
cập nhật từng hàng từ stream của lab đã được cấp quyền.

`runtime_generation` là ID của lần provision/reset thành công gần nhất,
lưu chung trong runtime snapshot. Các tab console của LabPage gắn với
generation này. Một lab cũ có thể trả null, và các thao tác riêng trên node
giữ generation của lab. Dữ liệu ngày giờ `ts` dùng để hiển thị và đo.

## Kiểm thử Ubuntu

Base là `a581bbd` của #138. Tree code dùng để build và test là
`6af17c12449dbfb23569883cf9a55c3e2c565b94`. PostgreSQL chạy migration
từ `b4c6e8a01234` lên `d6f8a1023456` và giữ bản ghi sandbox fixture cũ
với revision 0. `alembic check` qua. Ubuntu chạy 220 backend test với
85,95% coverage, 78 orchestrator test và 58 frontend test. Ruff, ESLint,
TypeScript và production build qua.

- Lab B8 `67bc24e5-2487-4757-93e7-c52674b97fcc` chạy trên stack Nginx,
  PostgreSQL, Redis và Celery riêng. Owner và staff đọc được topology,
  student ngoài lab nhận 403. Provision và destroy dọn container đúng lab.
- Chromium mở LabPage và Dashboard ở hai context. Reset lần đầu phát
  tiến độ thật và Dashboard hiển thị banner, còn terminal cũ bị tháo.
  Reset lần hai diễn ra khi cả hai trang offline. Khi kết nối lại, REST
  trả generation mới và terminal của lần dựng trước biến mất.
- Dùng Playwright trả lại snapshot thật của lần reset đầu sau lần thứ
  hai, rồi phát lặp các frame thật đã ghi ở lần đầu. Cả hai trang giữ
  revision mới, terminal mới vẫn mở. Stop lab phát trạng thái `stopped`
  lên Dashboard và tắt terminal ở LabPage.

Sau 4 thao tác làm nóng, chạy 20 lượt stop/start xen kẽ cho node h2.
Mốc đầu là `ts` khi worker publish. Mốc cuối là khi browser xử lý frame
và khi Cytoscape phát render có status mới. Worker và Chromium cùng VM,
đồng hồ có độ phân giải 1 ms. Cả 24 thao tác hoàn tất.

| Đường đo | p50 | p95 | p99 | Tối đa |
| --- | ---: | ---: | ---: | ---: |
| Worker tới browser | 2 ms | 5 ms | 5 ms | 5 ms |
| Worker tới render | 17 ms | 28 ms | 30 ms | 30 ms |

[CSV trên lab thật](../report/data/role-c/managed-lab/m2-lifecycle-revision.csv)

Đo lại trên commit nghiệm thu cuối sau khi ghép các PR runtime/auth khác.
