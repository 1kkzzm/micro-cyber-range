# PR: feat/65-terminal-reconnect

Closes #65 (C8: Terminal nhiều tab, reconnect có backoff & cleanup)

**Tách từ `feat/62-terminal-proxy` (Phương án A):** nhánh này không dùng hay phụ thuộc code của `feat/69-client-session` (`refreshSession`); phân loại lỗi `wsUrl()` chỉ dựa vào `ApiError(status, detail)` hiện có trên `feat/62`. Tuy nhiên PR này **phụ thuộc `feat/62`** và **phải merge sau cả `feat/62` lẫn `feat/69`** (vì cùng chạm luồng auth/API client ở frontend).

## Thay đổi

| File | Nội dung |
|---|---|
| `frontend/src/lib/ws.ts` | Xuất `WS_CLOSE` (`1000`, `4401`, `4403`, `4404`, `4409`), `MAX_AUTH_RETRIES = 3`, `STABLE_CONNECTION_MS = 2000`, `createReconnectingWs(...)` dùng chung cho cả `WebTerminal` và `useSandboxEvents`; cập nhật `useSandboxEvents(sandboxId, onEvent, options?)` hỗ trợ `onAuthExpired`, `onStateChange`, `onOpen`, bỏ qua khi `!sandboxId` và chặn race lúc unmount / đổi `sandboxId` |
| `frontend/src/components/terminal/WebTerminal.tsx` | Dùng `createReconnectingWs` với `stopOnNormal: true`, truyền props `{ sandboxId, node, active, nodeStatus, onAuthExpired }`; bỏ qua `fit.fit()`/`sendResize()` khi tab `hidden`, tự `fit` + `resize` + `focus()` khi `active` chuyển `false -> true`; nối lại ngay khi `nodeStatus` chuyển sang `"running"` từ trạng thái `4409`; hiển thị trạng thái tiếng Việt + nút `"Kết nối lại"` khi dừng (`closed` / `node_stopped` / `unauthorized`); cleanup đầy đủ |
| `frontend/src/pages/LabPage.tsx` | Bọc `LabWorkspace` theo `key={sandboxId}` để tự reset `selected` và danh sách tab khi đổi sandbox; khi đóng tab đang mở chuyển sang tab kế cận hợp lệ (cùng index hoặc cuối danh sách, hoặc `null`); truyền `active`, `nodeStatus={statuses[t]}`, `onAuthExpired={() => navigate("/login")}` cho `<WebTerminal />` và `onAuthExpired` cho `useSandboxEvents` |
| `frontend/src/__tests__/terminalReconnect.test.tsx` (mới) | 9 test Vitest (`vi.useFakeTimers()`, mock `@xterm/xterm`, `@xterm/addon-fit`, `ResizeObserver`, `WebSocket`) phủ `4401`, `4403`, `4404`, `4409` + `nodeStatus`, `ApiError(401/503)` + lỗi mạng, `1011`/`1006`, tab `hidden` -> `active`, unmount khi `wsUrl` pending, `useSandboxEvents`, và vòng đời nhiều tab trên `LabPage` |

## Kiểm chứng

Chạy toàn bộ CI chuẩn repo bằng `bash ~/c-tools/ci.sh` (`make lint`, `make test`, `cd frontend && npm run build`, `make openapi`, `npm run gen:api`):

- `make lint` (ruff + eslint): **PASS** (0 lỗi, 0 cảnh báo).
- `make test`:
  - Backend pytest: **98 passed** (89% coverage).
  - Orchestrator pytest: **71 passed**.
  - Frontend Vitest: **3 files passed, 16 tests passed** (`components.test.tsx`: 4, `systemPage.test.tsx`: 3, `terminalReconnect.test.tsx`: 9).
- `cd frontend && npm run build` (`tsc --noEmit && vite build`): **PASS**.
- `make openapi` & `npm run gen:api`: **PASS** (schema sạch, không diff).
- *Lưu ý:* Phase 2 sẽ chạy lại toàn bộ CI để xác minh sau chỉnh sửa doc này.

## Giải thích

**Vì sao không reset `attempt`/`authRetries` trong `onopen` (`STABLE_CONNECTION_MS = 2000`).** Backend WebSocket luôn gọi `accept()` rồi mới kiểm tra vé/quyền/container và `close(4401|4403|4404|4409)`, nên `ws.onopen` luôn chạy ngay trước `onclose`. Nếu reset bộ đếm ngay trong `onopen`, trình duyệt sẽ retry `4401` vô hạn lần. Chỉ reset khi kết nối giữ mở qua 2 giây hoặc nhận được frame dữ liệu thật từ server (`onmessage`), đồng thời hủy `stabilityTimer` ngay trong `onclose` và `dispose()`.

**Vì sao tách `ApiError(401)` ở `wsUrl()` với `CloseEvent.code === 4401`.** `wsUrl()` gọi `POST /auth/ws-ticket` qua `api()`, vốn đã tự thử refresh JWT một lần; nếu vẫn nhận `401` nghĩa là phiên đăng nhập đã hết hẳn → dừng ngay (`unauthenticated`) và gọi `onAuthExpired` để chuyển về `/login`. Ngược lại, `4401` khi bắt tay WebSocket thường do vé dùng một lần hết hạn (TTL 30s) hoặc trễ Redis; lúc này cho phép lấy vé mới tối đa `MAX_AUTH_RETRIES = 3` lần theo backoff thường rồi mới dừng (`unauthorized`) kèm nút `"Kết nối lại"`.

**Vì sao `4409` dùng backoff dài và nghe `nodeStatus` chuyển `"running"`.** Khi container chưa chạy (`4409`), thử lại mỗi 500ms chỉ làm ngập log; backoff dài `min(30_000, 5_000 * 2 ** attempt)` giữ tải thấp, nhưng ngay khi nhận event `node.status = "running"` qua `useSandboxEvents`, `WebTerminal` hủy timer backoff dài hiện tại và mở shell mới ngay lập tức (chỉ kích hoạt khi `nodeStatus` chuyển vào `"running"` để tránh vòng lặp nếu `nodeStatus` đã là `"running"` từ trước).

**Vì sao dùng biến `disposed` + bộ đếm `gen` trong `createReconnectingWs`.** `wsUrl()` là bất đồng bộ: component có thể unmount hoặc đổi `sandboxId` trước khi promise lấy vé trả về. Tăng `gen` mỗi lượt kết nối/hủy và kiểm tra `disposed || myGen !== gen` trước khi tạo `WebSocket` (cũng như trong mọi callback) bảo đảm promise resolve muộn không tạo socket mồ côi hay lên lịch timer mới.

**Vì sao không gọi `fit.fit()` khi tab `hidden` và dùng `key={sandboxId}` ở `LabPage`.** Tab không active được ẩn bằng `display: none` (`className="hidden"`), khiến `ResizeObserver` đo kích thước `0x0`; nếu gọi `fit.fit()` và gửi `resize` sẽ ép PTY trên container co về kích thước tối thiểu. Bỏ qua khi `active === false` và chỉ `fit` + `resize` + `focus()` khi tab chuyển sang `active === true` giữ nguyên khung hình phiên shell. Ở `LabPage`, tách `LabWorkspace` với `key={sandboxId}` reset sạch toàn bộ tab/node đang chọn/trạng thái khi đổi sandbox mà không cần `setState` trong `useEffect`.
