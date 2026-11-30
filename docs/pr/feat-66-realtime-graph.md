# C9 · Graph realtime và tiến độ provision trong LabPage

Refs #66. Nền PR C8 #117 tại `67862d3`. Phần này làm trên giao diện LabPage
và hợp đồng REST/WS đã có. Endpoint topology phía backend vẫn là stub
501 ở nền hiện tại.

## Luồng xử lý

1. Khi vào lab, React Query gọi API topology, dùng khóa cache theo sandbox.
   LabPage dùng cùng trạng thái node cho graph, badge NodePanel và terminal.
2. `node.status` cập nhật màn hình ngay khi callback nhận event. Trong lúc
   lấy snapshot, state giữ giá trị cuối nhận được cho từng node. Khi REST
   trả về, lấy cấu trúc và trạng thái từ snapshot rồi phủ trạng thái đã đệm
   của các node có mặt. Lượt này có tối đa 500 node được đệm. Nhiều event
   lặp của cùng một node chỉ chiếm một mục.
3. Khi WebSocket mở lần đầu hoặc kết nối lại, LabPage đánh dấu lượt lấy
   snapshot và gọi `refetchSnapshot`. Hook hủy query đang treo cho đúng
   khóa trước khi gọi lại. React Query có thể dùng chung request đang chạy
   nếu cache chưa có data. Hủy lượt cũ giúp kết quả trả muộn không đi vào
   cache của lượt mới.
4. Snapshot có `sandbox_id` khác bị bỏ qua cả khi đối chiếu trạng thái lẫn
   khi dựng graph. Khi đổi sandbox, LabWorkspace được mount lại với key
   mới và socket của workspace cũ được dọn theo luồng C8.
5. Các event `provision.step`, `provision.done`, `provision.failed` và
   `sandbox.destroyed` cập nhật banner. Các event khác vẫn nằm trong log,
   giới hạn 100 dòng.

## Phụ thuộc trước nghiệm thu

| Phần | Cần thống nhất và kiểm trên bản ghép |
|---|---|
| C4 và B8/B9 [#50](https://github.com/1kkzzm/micro-cyber-range/issues/50), [#51](https://github.com/1kkzzm/micro-cyber-range/issues/51) | Transport `open` xảy ra trước khi server vào subscribe Redis. Cần tín hiệu subscribe sẵn sàng hoặc cơ chế lấy bù tương đương để xử lý khoảng trống này. Worker phải phát sự kiện trạng thái đã lưu với quy tắc thứ tự rõ ràng. |
| B7/B10 [#49](https://github.com/1kkzzm/micro-cyber-range/issues/49), [#52](https://github.com/1kkzzm/micro-cyber-range/issues/52) | Topology của lab thật và state khi reset/destroy. Chốt revision chung cho snapshot và event hoặc cơ chế nhất quán cùng mục tiêu. Hiện fixture áp event theo thứ tự nhận và không suy thứ tự từ `ts` trên các đồng hồ khác nhau. |
| B12/B13 [#54](https://github.com/1kkzzm/micro-cyber-range/issues/54), [#55](https://github.com/1kkzzm/micro-cyber-range/issues/55) | Ghép graph vào LabPage của B12 và tiến độ vào Dashboard của B13. Chạy trên sandbox worker cấp phát. |

Đo p95 cần cùng mốc thời gian đáng tin cậy từ lúc phát đến lần graph render
có đổi màu. Bản này bỏ số ms cũ vì phép trừ `Date.now() - ts` ở callback
nhận WS chưa đo render và có thể lệch giữa đồng hồ browser/server. Kết quả
fixture chỉ kiểm logic UI và vòng đời query.

## Kiểm thử

`realtimeGraph.test.tsx` dùng WebSocket, snapshot và graph giả để kiểm REST
trả muộn, reconnect, đổi sandbox, hiển thị tiến độ, badge và đệm trạng thái.
Ca ghép React Query thật với REST giả xác nhận request cũ trả muộn không
ghi đè cache sau khi mở lại WS. Không cần backend B7/B10 để chạy các test này.

Preflight Ubuntu 24.04.5 đạt 159 backend (90,41% coverage), 71 orchestrator
và 40 frontend (10 test C9 fixture). Ruff, ESLint, typecheck và frontend
build qua. OpenAPI và types sinh lại khớp từng byte với archive.

## Khôi phục khi kết nối lại trên B8

Client LabPage và scoreboard yêu cầu `stream_ready=true` khi lấy vé kết
nối. Backend #137 gửi `stream.ready` sau Redis subscribe ACK. Client dùng
frame này để refetch REST và giữ riêng nó khỏi log sự kiện. Nhờ vậy mỗi
lần refetch bù diễn ra khi broker đã có subscriber.

Topology của sandbox trả thêm `sandbox_status`. Trạng thái `destroyed`
từ REST hoặc WebSocket đóng hẳn khu vực console và vô hiệu hóa Shell/Desktop
cho đến khi chuyển sang sandbox khác. Với status node, snapshot destroyed
được ưu tiên hơn event đang đệm. Một snapshot hoặc frame trễ với trạng thái
cũ không mở lại console.

Trên Ubuntu, Chromium mở hai terminal từ lab thật, ngắt event socket và
đặt browser offline. Worker B8 xóa lab. Khi browser online, snapshot mới
hiển thị banner xóa, node stopped và dọn cả hai terminal dù browser đã bỏ
lỡ `sandbox.destroyed`. Ca kiểm cũng xác nhận graph giữ vị trí đã kéo,
chọn đúng node và stack thử được dọn. Regression test giữ ca snapshot
trả muộn sai sandbox, node event đến trong lúc fetch và không retry khi tab
đã unmount. So sánh thứ tự event của các đợt reset cùng sandbox và số đo
C4/C9 được kiểm ở bước tiếp theo.
## Kiểm định dạng event đầu vào

`useEventStream` dùng chung cho LabPage và Scoreboard. Hook chỉ chuyển frame
text nếu nội dung phân tích được thành JSON object có `type` là chuỗi không
rỗng. Frame sai bị bỏ qua. Kết nối tiếp tục nhận event kế tiếp, tránh phải
lấy vé mới hoặc đợi reconnect khi một message bị lỗi định dạng.

Kiểm tra này áp dụng cho định dạng chung của event. Trường riêng của từng
`type` vẫn theo hợp đồng publisher, gồm thứ tự và revision cần chốt với B8.

Ubuntu 24.04.5 LTS qua 50 test frontend và 11 test backend nhóm WebSocket
events/scoreboard, cùng lint, TypeScript và frontend build. Vitest kiểm
LabPage vẫn đổi trạng thái node và Scoreboard vẫn nạp lại điểm khi nhận
event hợp lệ sau các frame sai. Trong Chromium qua Nginx/FastAPI, Redis
fixture phát lần lượt event sai định dạng rồi event provision hợp lệ.
LabPage vẫn render tiến độ và trạng thái node qua cùng kết nối. Lượt
browser tổng hợp ban đầu dừng ở phép thử nhập lệnh TTY. Lượt kiểm riêng
cho realtime dùng lại cùng bản build và xác nhận chỉ có một socket event.

Bản ghép thử với các draft #129, #130 và #131 qua 54 test frontend và 94
test orchestrator trên cùng VM Ubuntu.
