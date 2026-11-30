# PR: feat/61-ws-events

> **Rà trước PR ngày 28/11/2026.** Bản ghép C4 với bản sửa C2 tại `0ad9114`
> chạy trên Ubuntu 24.04.5 trong Compose project riêng. Script đo giới hạn 10 giây
> khi chờ subscribe và 5 giây mỗi mẫu, chỉ đếm event có run ID/seq đúng. Redis thật
> → API → Nginx → WS client trên cùng VM đạt 200 mẫu, p95 2,02 ms, p99 4,34 ms.
> Ubuntu preflight đạt 94 test backend (89,83% coverage), 71 test orchestrator
> và 7 test frontend. Ruff, sinh schema, lint và build frontend qua.
> Đây là phép đo với event thử. Issue #61 còn số đo từ worker/publisher thật của
> B/D và kết quả trên lab tích hợp.

Refs #61 (C4: Redis pub/sub -> WebSocket)

**Chồng lên `feat/59-auth-refresh`** (chuỗi `feat/60` → `feat/59` → nhánh này). Bản thân C4 chỉ cần `_open()` và fixture `fake_redis` của `feat/60`; xếp sau `feat/59` để PR C5 (`feat/62`) dùng được cả `pump` lẫn `audit` trên một chuỗi thẳng.

## Thay đổi

| File | Nội dung |
|---|---|
| `backend/app/services/ws_pump.py` (mới) | `pump(*coros)`: chạy song song, khi một coroutine kết thúc thì hủy **và chờ** các coroutine còn lại, trả về exception của coroutine kết thúc trước. C5 dùng lại cho terminal |
| `backend/app/api/ws/routes.py` | `_stream()` dùng chung cho `/events` và `/scoreboard`: `pump(_forward, _drain)`; Redis lỗi thì đóng 1011 và ghi log `ws_stream_failed` |
| `backend/tests/test_ws_events.py` (mới) | 8 test: `pump`, cách ly sandbox, dọn subscription, Redis lỗi |
| `tests/e2e/test_ws_event_latency.py` (mới) | Đo publish Redis -> client WS qua Nginx, ghi `docs/report/data/ws_event_latency.csv` |
| `docs/07-api.md` | §4.1 thêm mã đóng 1011 khi Redis lỗi |

Payload event không đổi: API chuyển nguyên chuỗi JSON từ Redis như `docs/07` §4.1/§4.3. Người publish (B, D) tự quyết nội dung.

## Kiểm chứng

**Test:** `test_ws_events.py` + `test_ws_auth.py`: 28 passed. Kết quả CI cục bộ ở cuối file.

**Stack thật** (VM Ubuntu 24.04, qua Nginx `localhost:8080`, script `verify_c4.py` dùng `redis-cli PUBSUB NUMSUB`):

```
trước khi kết nối, NUMSUB scoreboard = 0
đang kết nối,       NUMSUB scoreboard = 1
sau khi client đóng, NUMSUB scoreboard = 0
tắt redis khi đang kết nối -> client nhận close code 1011
api log: {"channel": "scoreboard", "error": "...ConnectionError", "event": "ws_stream_failed", ...}
```

**Độ trễ publish -> nhận** (`CR_BASE=http://localhost:8080 CR_USER=admin CR_PASS=... uv run pytest tests/e2e/test_ws_event_latency.py -s`):

```
n=200 p50=2.46ms p95=3.34ms p99=3.84ms max=4.01ms
1 passed in 3.57s
```

Ngưỡng của C4 là 200 ms. Mới đo **một lượt**: `docs/09` §3 yêu cầu 3 lượt ở 3 thời điểm, việc đó để lúc gom số liệu cho báo cáo (D14). File CSV không commit, vì `docs/report/` thuộc D; lệnh trên sinh lại được.

## Giải thích

**Lỗi của bản cũ.** Route cũ chạy `_forward` trong task nền, còn vòng `receive_text()` chạy ở handler.
1. Khi Redis lỗi, task `_forward` chết lặng lẽ nhưng vòng `receive_text()` vẫn chạy. Client giữ một socket không bao giờ nhận event nữa mà không biết để kết nối lại.
2. Khi client ngắt, handler gọi `task.cancel()` nhưng không chờ. Phần `finally` của `event_bus.subscribe` (unsubscribe, đóng pubsub) chạy vào lúc nào đó sau khi handler trả về, và nếu nó lỗi thì không ai thấy.

**`pump` giải quyết thế nào.**
- `asyncio.wait(..., FIRST_COMPLETED)` trả về ngay khi một chiều kết thúc.
- Sau đó `cancel()` các task còn lại và `await asyncio.gather(..., return_exceptions=True)`. Bước này đợi `finally` của chúng chạy xong rồi mới trả về.
- `return_exceptions=True` để `CancelledError` của task bị hủy không lan ra ngoài.
- `pump` trả về exception của coroutine kết thúc trước, để route chọn close code: Redis lỗi thì 1011, client tự ngắt thì không cần đóng.
- Nếu chính handler bị hủy (server tắt), khối `finally` trong `pump` cũng hủy và chờ các task con. Test `test_pump_cancelled_from_outside_cancels_children`.

**Vì sao `_drain` bắt `WebSocketDisconnect` và trả về bình thường.** Client ngắt là tình huống bình thường, không phải lỗi, nên `pump` trả `None` và route không cố gửi close frame lên một socket đã đóng.

**Vì sao đóng 1011 khi Redis lỗi.** 1011 nghĩa là "server gặp lỗi". `useSandboxEvents` ở frontend sẽ kết nối lại với vé mới theo backoff, đến lúc Redis sống lại thì nhận event tiếp. Còn tiếp tục giữ socket thì client không bao giờ biết phải làm vậy.

**Cách ly sandbox.** Mỗi sandbox một kênh `sandbox:<id>`. Route chỉ subscribe kênh của sandbox trong URL, và chỉ sau khi `_open()` đã kiểm tra quyền (C3). Test `test_events_are_isolated_per_sandbox` publish xen kẽ vào kênh của mình và kênh của sandbox khác, 3 message nhận được đều thuộc sandbox của mình. Test `test_unknown_sandbox_never_subscribes`: bị từ chối thì không có subscription nào được tạo.

**Vì sao đo trên kênh `scoreboard`.** Đường đi giống hệt kênh sandbox (Redis -> `event_bus.subscribe` -> `_stream` -> Nginx -> client), nhưng không cần tạo sandbox, vì chức năng tạo sandbox (B7) chưa có. Publisher và client chạy trên cùng máy nên `perf_counter` chung một đồng hồ, không lệch giờ. Script chờ nhận được message khởi động rồi mới bắt đầu đo, để loại bỏ khoảng thời gian server đang subscribe.

## Kết quả CI cục bộ

```
PASS lint · PASS test · PASS build · PASS openapi · PASS genapi
backend 59 passed sau khi rebase lên feat/59 (coverage 89%) · orchestrator 13 passed, 1 deselected · frontend 4 passed
```

## Cập nhật: ổn định test

`_collect_alternating` và `_connect_then_disconnect` dùng cùng cách với `_receive` của C3: publish trong loop của app, client chủ động `ws.close()` rồi chờ server unsubscribe xong mới rời context. Xem mục "Ổn định test" trong `docs/pr/feat-60-ws-ticket.md` để biết vì sao. Test `test_disconnect_releases_subscription` vẫn kiểm tra đúng điều cần kiểm tra: client đóng thì server phải dọn subscription (`NUMSUB` về 0).

## Cập nhật sau review

- **B3 (`backend/app/services/event_bus.py`)**: đưa `await pubsub.subscribe(channel)` vào trong khối `try:` và bọc `await pubsub.unsubscribe(channel)` trong `finally:` bằng `with suppress(Exception):` để `await pubsub.aclose()` luôn chạy kể cả khi Redis mất kết nối giữa chừng.
- **B4 (`backend/app/api/ws/routes.py`, `tests/e2e/test_ws_event_latency.py`)**:
  - `_drain()` dùng `await ws.receive()` và kiểm `msg.get("type") == "websocket.disconnect"` thay vì `receive_text()`, giúp bỏ qua frame binary từ client mà không văng `KeyError('text')` hay đóng `1011`.
  - `_forward()` dùng `aclosing(event_bus.subscribe(channel))` và bắt `WebSocketDisconnect` để trả về êm nếu client ngắt đúng lúc đang gửi frame (tránh log `ws_stream_failed` giả và vẫn đóng pubsub ngay).
  - `_measure()` trong `tests/e2e/test_ws_event_latency.py` bọc phần đo sau khi tạo client Redis trong `try: ... finally: await redis.aclose()` và đặt `asyncio.wait_for(ws.recv(), 5.0)` trong vòng lặp đo.

## Tín hiệu sẵn sàng cho snapshot sau reconnect

HTTP Upgrade xác nhận socket đã mở và quyền đã được kiểm. Redis vẫn có
thể chưa nhận lệnh subscribe ở thời điểm đó. Nếu client đọc snapshot rồi
worker commit và publish trước khi Redis thêm subscriber, browser giữ
snapshot cũ tới lần refetch tiếp theo.

Client của sandbox events và scoreboard có thể thêm `stream_ready=true`
vào URL kết nối. API gửi frame text `{"type":"stream.ready"}` sau khi đọc
ACK subscribe của Redis. Frame do API tạo riêng cho kết nối. Payload event
từ publisher vẫn qua đường cũ. Client cũ tiếp tục nhận domain event với
URL hiện tại. Tín hiệu cũng có thể lặp khi Redis client subscribe lại.

Trình tự phục hồi là mở stream, nhận `stream.ready`, rồi lấy lại snapshot
REST với các event đến trong thời gian đọc được áp dụng theo hợp đồng
reconciliation của C9. Subscription vẫn bị dọn khi socket ngắt. Ca kiểm
đăng ký mới publish ngay sau khi client nhận ready và yêu cầu event đến
đúng cùng kết nối.
- **Test bổ sung (`backend/tests/test_ws_events.py`)**: thêm `test_subscribe_closes_pubsub_when_redis_fails_mid_stream` và `test_events_ignores_binary_frames_from_client`.
- **Kiểm chứng sau sửa**: `ruff check` và `ruff format --check` pass trên cả 4 file; `pytest tests/test_ws_events.py tests/test_ws_auth.py -q --no-cov` đạt **30 passed** (15.97s).
