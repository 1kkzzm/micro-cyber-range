# ADR-0003: Web terminal = xterm.js ↔ WebSocket ↔ `docker exec`; Guacamole chỉ cho GUI (tùy chọn)

- Trạng thái: Chấp nhận · Ngày: 2026-11-09 · Người quyết định: C (ACCESS)

## Bối cảnh
Cần zero-client console, latency < 100 ms, không phá isolation, tiết kiệm RAM.

## Quyết định
FastAPI mở exec TTY qua Docker API (qua socket-proxy) và chuyển byte 2 chiều với xterm.js.

## Phương án đã cân nhắc
- ttyd trong mỗi node: +RAM mỗi node, cần mạng quản lý vào sandbox (phá isolation).
- Apache Guacamole (guacd + webapp Java): webapp Java ~300–500 MB; SSH cần mạng vào node.
  → chỉ dùng guacd (C, nhẹ) cho node `desktop` VNC nếu làm thêm.
- noVNC: chỉ cho GUI.

## Hệ quả
+ 1 gateway cho mọi node, không mạng quản lý, latency thấp. − API cần quyền exec Docker
(giảm thiểu bằng docker-socket-proxy).
