# PR: feat/66-realtime-graph

Refs #66 (C9: Graph realtime & tiến độ provision — phần frontend không chờ B12)

**Chồng lên `feat/65-terminal-reconnect`** (chuỗi `feat/62` → `feat/65` → nhánh này). Nhánh này hiện thực phần đồng bộ snapshot REST + luồng event WebSocket ở frontend và thanh tiến độ provision; **chưa sửa `docs/07-api.md`**, phần kiểm chứng E2E trên sandbox thật và quyết định có bổ sung `revision` đơn điệu hay không đang chờ B12 hoàn thiện và chốt hợp đồng với Role B.

## Thay đổi

| File | Nội dung |
|---|---|
| `frontend/src/lib/sandboxSync.ts` (mới) | Module trạng thái thuần (`resetForSandbox`, `markSnapshotRequested`, `reconcileSnapshot`, `applySandboxEvent`) và hook `useSandboxSync(sandboxId)` (dùng `prevSandboxIdRef` bỏ qua dispatch reset dư ở lần mount đầu): quản lý `statuses`, `provision`, `log` (tối đa 100 event), `destroyed`, `lastEventLatencyMs`, và hàng đợi `pendingNodeEvents` (giới hạn `MAX_PENDING_NODE_EVENTS = 500`) gắn `snapshotSeq` để chống ghi đè khi snapshot REST trả chậm |
| `frontend/src/pages/LabPage.tsx` | Dùng `useSandboxSync(sandboxId)` trong `LabWorkspace`: tách `const { refetch: refetchTopo } = topo` để ổn định dependency của `onWsOpen`, kích hoạt `markRequested()` + `refetchTopo?.()` trong `useSandboxEvents(..., { onOpen })` (cả lần mở đầu và sau reconnect), hợp nhất `topo.data` qua `reconcile`, hiển thị `ProvisionBanner` (`running`/`done`/`failed`/`destroyed`), truyền live status `sync.statuses[selectedNode.id] ?? selectedNode.status` vào `<NodePanel />` và `<WebTerminal />`, hiển thị độ trễ event ở thẻ Sự kiện |
| `frontend/src/__tests__/realtimeGraph.test.tsx` (mới) | 8 test Vitest (3 unit cho `sandboxSync` gồm test cap `MAX_PENDING_NODE_EVENTS = 500`, 5 tích hợp `LabPage`): snapshot chậm không ghi đè event `node.status` mới hơn, reconnect WS gọi lại `refetch`, đổi `sandboxId` xóa state cũ và bỏ qua snapshot muộn mang `sandbox_id` cũ, tiến độ `provision.step` → `done`/`failed`, và `NodePanel` cập nhật badge tức thời |

## Phạm vi đã làm vs phần chờ B12

**Đã làm trên nhánh này:**
- Thứ tự subscribe WS → lấy snapshot REST (`onOpen` đánh dấu `markRequested()` rồi `topo.refetch?.()`) và hợp nhất bất đồng bộ không làm rơi/ghi đè event `node.status`.
- Thanh/thẻ tiến độ provision (`provision.step`, `provision.done`, `provision.failed`) và trạng thái `sandbox.destroyed`.
- Đồng bộ badge trạng thái live lên `TopologyGraph` và `NodePanel`, đo `lastEventLatencyMs` để kiểm chứng ngưỡng `< 1s` của Step 5.

**Chờ B12 & chốt với Role B (nên dùng `Refs #66` thay vì `Closes #66`):**
- Kiểm chứng tích hợp thật khi `GET /api/v1/sandboxes/{id}/topology` và worker provision của B12 xuất event `node.status` / `provision.*` trên stack thật.
- Chốt cơ chế `revision` (số phiên bản đơn điệu từ Redis/DB trên cả REST snapshot lẫn WS event) với Role B trước khi cập nhật `docs/07-api.md` và `docs/api/openapi.*`.

## Kiểm chứng

Chạy kiểm chứng frontend sau chỉnh sửa và đối chiếu với CI chuẩn repo (`bash ~/c-tools/ci.sh`):

- `npm run lint` (`eslint .`): **PASS** (0 lỗi, 0 cảnh báo).
- `npm test -- --run` (`vitest --run`): **4 files passed, 24 tests passed** (`systemPage.test.tsx`: 3, `realtimeGraph.test.tsx`: 8, `terminalReconnect.test.tsx`: 9, `components.test.tsx`: 4) trong 2.60s.
- `npm run build` (`tsc --noEmit && vite build`): **PASS** (built in 790ms).
- Backend pytest (`98 passed`, 89% coverage), Orchestrator pytest (`71 passed`), `make openapi` & `npm run gen:api` sẽ được chạy lại xác minh trong full CI (`bash ~/c-tools/ci.sh`).

## Giải thích

**Vì sao cần `markSnapshotRequested()` + hàng đợi `pendingNodeEvents` thay vì chỉ nạp `topo.data` vào state.** Khi trình duyệt mở màn hình lab (hoặc vừa reconnect sau khi rớt mạng), event `node.status` mới qua WS có thể tới trong lúc request `GET /sandboxes/{id}/topology` vẫn đang bay trên mạng. Nếu áp snapshot REST thẳng lên `statuses`, trạng thái cũ trong snapshot (ví dụ `pending`) sẽ ghi đè trạng thái mới nhất (`running`) vừa nhận từ WS. Với `pendingNodeEvents`, mọi `node.status` nhận trong lúc `awaitingSnapshot === true` được giữ lại và áp đè lên kết quả snapshot khi REST trả về, bất kể lệch đồng hồ giữa server và trình duyệt.

**Vì sao gọi `topo.refetch?.()` trong `onOpen` của `useSandboxEvents`.** Khi kết nối WS bị đứt tạm thời (`1011`/`1006`) rồi tự reconnect thành công, các event phát trong khoảng thời gian mất kết nối có thể đã trôi qua trước khi client kịp subscribe lại kênh Redis. Gọi `markRequested()` rồi `topo.refetch?.()` mỗi lần `onOpen` chạy đảm bảo client luôn lấy lại trạng thái đầy đủ của mọi node sau khi mất mạng, đồng thời dùng optional chaining để tương thích các test mock `useTopology` tối giản không có `refetch`.

**Vì sao kiểm tra `graph.sandbox_id` trong `reconcileSnapshot`.** Khi người dùng chuyển nhanh từ sandbox A sang sandbox B, cache hoặc response trả muộn của query cũ vẫn có thể chứa `TopologyGraph` với `sandbox_id` của A. Kiểm tra `graph.sandbox_id === undefined || graph.sandbox_id === null || graph.sandbox_id === state.sandboxId` giúp loại bỏ sạch snapshot lạc sang sandbox mới.

**Vì sao truyền `sync.statuses[found.id] ?? found.status` vào `NodePanel` thay vì sửa `NodePanel.tsx`.** `NodePanel` đã đọc trực tiếp `node.status ?? "unknown"` để hiển thị badge. Hợp nhất live status ngay tại `LabPage` giúp cả `TopologyGraph`, `NodePanel` và `WebTerminal` dùng chung một nguồn trạng thái thống nhất mà không phải thêm prop hay duplicate state trong `NodePanel`.
