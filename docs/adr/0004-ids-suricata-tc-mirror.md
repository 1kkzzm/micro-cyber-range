# ADR-0004: IDS = Suricata thụ động nhận bản sao qua `tc mirred`

- Trạng thái: Chấp nhận · Ngày: 2026-11-09 · Người quyết định: D (SEC) + A (NET)

## Quyết định
Node `kind: ids` có interface KHÔNG gắn bridge; orchestrator mirror ingress của mọi veth thuộc
segment giám sát sang interface đó. Suricata chỉ nạp `local.rules` tự viết (SID 9000000+).

## Phương án đã cân nhắc
- IDS inline (router/bridge qua IDS): ảnh hưởng latency, IDS chết = mạng chết.
- Suricata trên host sniff `cb*`: thấy mọi sandbox (vi phạm isolation dữ liệu), chạy với quyền host.
- Snort 3: tương đương nhưng eve.json của Suricata tiện parse hơn.

## Hệ quả
+ Không ảnh hưởng traffic, mỗi sandbox IDS riêng, alert JSON dễ ingest. − Cần module `act_mirred`
(WSL2 có thể thiếu).
