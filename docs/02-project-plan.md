# 02 — Phân vai & Backlog

> Không chia lịch theo tuần: toàn bộ việc được chia thành **issue trên GitHub**, mỗi issue gắn nhãn
> role, step, area. Hai mốc nộp bài của spec giữ nguyên: **checkpoint giữa kỳ** (tag `v0.5-alpha`,
> nhãn `checkpoint:v0.5-alpha`) và **bài nộp cuối** (tag `v1.0.0`).
>
> Board: https://github.com/1K-Keem/micro-cyber-range/issues — lọc theo nhãn `role:*`.

## 0. Đề tài là gì?

Đề tài là **xây dựng một nền tảng Cyber Range** — "bãi tập ảo" cho **cả mạng máy tính lẫn an ninh
mạng** — chứ không chỉ là một bài mô phỏng tấn công/phòng thủ. Nền tảng phải: dựng mạng ảo từ YAML,
cô lập từng sinh viên, cho truy cập node qua trình duyệt, **mô phỏng traffic + tấn công**, và **chấm
điểm tự động**. Mô phỏng attack–defense là *trường hợp sử dụng chính* của nền tảng (Step 7–8 và các
scenario), còn phần lớn điểm nằm ở phần nền tảng:

| Nhóm | Step | Trọng số | Nội dung |
|---|---|---|---|
| Thiết kế | 1 | 10% | SAD, UML, ERD, OpenAPI |
| **Nền tảng mạng ảo** | 2, 3, 9 | 30% | netns/veth/bridge, IaC, cgroups, cô lập, hardening |
| Ứng dụng web | 4, 5, 6 | 30% | API/DB, graph, console HTML5 |
| **Attack – Defense** | 7, 8 | 20% | traffic nền, tấn công tự động, IDS, flag, kiểm tra phòng thủ, leaderboard |
| Đóng gói | 10 | 10% | setup.sh, báo cáo, video |

Mô hình attack–defense trong hệ thống: **Red** = attack engine tự động (instructor kích hoạt hoặc
chạy theo lịch — D5, D15, D16) + sinh viên tự khai thác (SQLi, brute-force); **Blue** = sinh viên cấu
hình phòng thủ (OSPF đúng, firewall, WAF) và đọc alert IDS; **chấm điểm** = flag + check tự động, trong
đó `attack_blocked` chạy lại đòn tấn công để xác minh phòng thủ có hiệu quả (D15).

## 1. Nguyên tắc phân vai

Đây là đồ án **Mạng máy tính & An ninh mạng**, nên **không ai làm thuần web**. Mỗi người sở hữu
**một mảng dọc (vertical slice)** — từ phần mạng/kernel/giao thức, qua backend, tới giao diện của
chính mảng đó. Ai cũng có phần mạng thực chất để trình bày khi vấn đáp.

| Role | Mảng | Nội dung mạng cốt lõi | Backend | Giao diện | Step chính |
|---|---|---|---|---|---|
| **A — Network Core & Isolation** `role:A-network` | Data-plane, ảo hóa & cô lập | netns, veth, Linux bridge (netlink), iptables/`br_netfilter`, cgroups, QEMU/KVM, hardening, đo isolation, WSL2 | cleanup, admin system | trang System | 2, 3, 9 |
| **B — Routing & Lab Orchestration** `role:B-routing-lab` | Định tuyến & vòng đời lab | Topology DSL + validate subnet/route, FRRouting (OSPF/BGP/RIP), scenario OSPF | scenario, assignment, sandbox, Celery provision, node control | editor YAML, graph, dashboard, control panel, tiến độ lớp | 1, 3, 4, 5 |
| **C — Remote Access & Realtime** `role:C-access-realtime` | Truy cập từ xa & thời gian thực | Nginx reverse proxy, HTTP Upgrade/WebSocket, TCP hijack của `docker exec`, **WireGuard VPN**, **Guacamole (SSH/RDP/VNC)**, đo latency + Wireshark | auth/JWT/RBAC, WS ticket, event bus, terminal proxy | web terminal, remote desktop, realtime status | 4, 5, 6 |
| **D — Security, Attack & Scoring** `role:D-security-scoring` | Tấn công, phát hiện, chấm điểm | IDS Suricata + `tc mirred`, rule, nmap/hydra/DoS/SQLi/exploit, WAF, chiến dịch tấn công, check phòng thủ | attack engine, traffic, alert ingest, scoring, flag HMAC | Red Team panel, alerts, challenges, scoreboard | 7, 8, 9 |

Việc chung (`shared`): môi trường dev, coverage ≥ 70%, checkpoint, báo cáo, video, vấn đáp.

| Role | Họ tên | MSSV | GitHub |
|---|---|---|---|
| A | | | |
| B | | | |
| C | | | [@tranphat246](https://github.com/tranphat246) |
| D | | | |

**Backup** (review mọi PR của nhau, tiếp quản khi vắng): A ↔ D (mạng/bảo mật), B ↔ C (backend/realtime).

## 2. Nhãn

| Nhãn | Ý nghĩa |
|---|---|
| `role:A-network`, `role:B-routing-lab`, `role:C-access-realtime`, `role:D-security-scoring`, `shared` | người phụ trách |
| `step-1` … `step-10` | Step chấm điểm của spec (mục 3.10) |
| `area:orchestrator`, `area:backend`, `area:frontend`, `area:images`, `area:topologies`, `area:deploy`, `area:tests`, `area:docs` | vùng code |
| `checkpoint:v0.5-alpha` | cần xong cho checkpoint giữa kỳ (YAML → 3 node ping) |
| `enhancement` | mở rộng/điểm cộng, làm khi phần bắt buộc đã xong |
| `task` | đầu việc trong backlog |

Trong code, việc còn lại đánh dấu `TODO(NET|LAB|ACCESS|SEC) [Step N]` tương ứng A/B/C/D.

## 3. Backlog


### Việc chung (làm đầu tiên)

| Issue | Mã | Việc | Step | Phụ thuộc |
|---|---|---|---|---|
| [#26](https://github.com/1K-Keem/micro-cyber-range/issues/26) | S1 | Dựng môi trường dev Ubuntu cho cả nhóm | 1 | — |

### A — Network Core & Isolation

| Issue | Mã | Việc | Step | Phụ thuộc |
|---|---|---|---|---|
| [#27](https://github.com/1K-Keem/micro-cyber-range/issues/27) | A1 | PoC: nối 2 container `--network none` bằng veth + Linux bridge bằng lệnh `ip` 🏁 | 2 | — |
| [#28](https://github.com/1K-Keem/micro-cyber-range/issues/28) | A2 | Firewall host: chain `CR-FORWARD` (host-isolation.sh + firewall.py) 🏁 | 2, 9 | A1 ([#27](https://github.com/1K-Keem/micro-cyber-range/issues/27)) |
| [#29](https://github.com/1K-Keem/micro-cyber-range/issues/29) | A3 | LinuxBridgeDriver: `create_segment` / `delete_segment` / `list_managed` 🏁 | 2 | A1 ([#27](https://github.com/1K-Keem/micro-cyber-range/issues/27)) |
| [#30](https://github.com/1K-Keem/micro-cyber-range/issues/30) | A4 | LinuxBridgeDriver: `attach` (veth → netns, rename, IP) / `delete_link` / `add_route` 🏁 | 2 | A3 ([#29](https://github.com/1K-Keem/micro-cyber-range/issues/29)) |
| [#31](https://github.com/1K-Keem/micro-cyber-range/issues/31) | A5 | DockerRuntime: `create_and_start` + `exec` (có timeout) 🏁 | 3 | — |
| [#32](https://github.com/1K-Keem/micro-cyber-range/issues/32) | A6 | Engine: provision networks → nodes (song song) → interfaces → routes; test 3-node ping 🏁 | 2, 3 | A2 ([#28](https://github.com/1K-Keem/micro-cyber-range/issues/28)), A4 ([#30](https://github.com/1K-Keem/micro-cyber-range/issues/30)), A5 ([#31](https://github.com/1K-Keem/micro-cyber-range/issues/31)) |
| [#33](https://github.com/1K-Keem/micro-cyber-range/issues/33) | A7 | Engine: `_post_exec` + rollback khi provision lỗi | 3 | A6 ([#32](https://github.com/1K-Keem/micro-cyber-range/issues/32)) |
| [#34](https://github.com/1K-Keem/micro-cyber-range/issues/34) | A8 | Teardown idempotent + task `cleanup_orphans` + `crange cleanup` 🏁 | 3 | A6 ([#32](https://github.com/1K-Keem/micro-cyber-range/issues/32)) |
| [#35](https://github.com/1K-Keem/micro-cyber-range/issues/35) | A9 | CLI `crange ls` / `crange exec` + demo checkpoint v0.5-alpha 🏁 | 3 | A6 ([#32](https://github.com/1K-Keem/micro-cyber-range/issues/32)), A8 ([#34](https://github.com/1K-Keem/micro-cyber-range/issues/34)) |
| [#36](https://github.com/1K-Keem/micro-cyber-range/issues/36) | A10 | Giới hạn cgroup v2 + đo RAM idle < 2.5 GB | 3, 9 | A6 ([#32](https://github.com/1K-Keem/micro-cyber-range/issues/32)) |
| [#37](https://github.com/1K-Keem/micro-cyber-range/issues/37) | A11 | Tối ưu & đo provisioning 5 node < 15 s | 3 | A6 ([#32](https://github.com/1K-Keem/micro-cyber-range/issues/32)) |
| [#38](https://github.com/1K-Keem/micro-cyber-range/issues/38) | A12 | Hardening node: seccomp `node.json`, AppArmor `cyberrange-node` | 9 | A6 ([#32](https://github.com/1K-Keem/micro-cyber-range/issues/32)) |
| [#39](https://github.com/1K-Keem/micro-cyber-range/issues/39) | A13 | Kiểm thử isolation 2 sandbox trùng IP (`test_isolation.sh` + pcap) | 9 | A8 ([#34](https://github.com/1K-Keem/micro-cyber-range/issues/34)) |
| [#40](https://github.com/1K-Keem/micro-cyber-range/issues/40) | A14 | Admin: `GET /admin/system`, `POST /admin/cleanup` + trang System | 9 | A8 ([#34](https://github.com/1K-Keem/micro-cyber-range/issues/34)) |
| [#41](https://github.com/1K-Keem/micro-cyber-range/issues/41) | A15 | `setup.sh` 1 lệnh trên Ubuntu 22.04 & 24.04 sạch | 10 | A6 ([#32](https://github.com/1K-Keem/micro-cyber-range/issues/32)) |
| [#42](https://github.com/1K-Keem/micro-cyber-range/issues/42) | A16 | (Mở rộng) OvsDriver: Open vSwitch + VLAN per sandbox ⭐ | 2 | A6 ([#32](https://github.com/1K-Keem/micro-cyber-range/issues/32)) |
| [#90](https://github.com/1K-Keem/micro-cyber-range/issues/90) | A17 | DockerNetworkDriver fallback (dev trên máy không có netlink) | 2 | A6 ([#32](https://github.com/1K-Keem/micro-cyber-range/issues/32)) |
| [#91](https://github.com/1K-Keem/micro-cyber-range/issues/91) | A18 | Node VM nhẹ bằng QEMU/KVM (`kind: vm`) gắn vào cùng bridge sandbox | 2, 3 | A6 ([#32](https://github.com/1K-Keem/micro-cyber-range/issues/32)) |
| [#92](https://github.com/1K-Keem/micro-cyber-range/issues/92) | A19 | Hỗ trợ WSL2 (spec 3.8): kiểm tra kernel module & chế độ dự phòng | 10 | A15 ([#41](https://github.com/1K-Keem/micro-cyber-range/issues/41)), D3 ([#73](https://github.com/1K-Keem/micro-cyber-range/issues/73)) |

### B — Routing & Lab Orchestration

| Issue | Mã | Việc | Step | Phụ thuộc |
|---|---|---|---|---|
| [#43](https://github.com/1K-Keem/micro-cyber-range/issues/43) | B1 | Chốt thiết kế Step 1: ERD, OpenAPI, sequence diagram, UML để GV duyệt | 1 | — |
| [#44](https://github.com/1K-Keem/micro-cyber-range/issues/44) | B2 | Validator DSL: route via ∈ subnet, router ≥ 2 iface, tổng RAM, file src tồn tại | 3 | — |
| [#45](https://github.com/1K-Keem/micro-cyber-range/issues/45) | B3 | Router image FRR: xác minh OSPF/BGP/RIP, ip_forward, rp_filter | 2 | — |
| [#46](https://github.com/1K-Keem/micro-cyber-range/issues/46) | B4 | Scenario 2 (OSPF & IDS): hoàn thiện config FRR, lời giải r3, kiểm tra hội tụ | 3, 7 | B3 ([#45](https://github.com/1K-Keem/micro-cyber-range/issues/45)), A6 ([#32](https://github.com/1K-Keem/micro-cyber-range/issues/32)) |
| [#47](https://github.com/1K-Keem/micro-cyber-range/issues/47) | B5 | API Scenarios: create / list / get / update / delete / import YAML+ZIP / graph | 4 | — |
| [#48](https://github.com/1K-Keem/micro-cyber-range/issues/48) | B6 | API Assignments: giao bài / danh sách / hủy | 4 | B5 ([#47](https://github.com/1K-Keem/micro-cyber-range/issues/47)) |
| [#49](https://github.com/1K-Keem/micro-cyber-range/issues/49) | B7 | Sandbox service: quota, state machine, create / list / get / destroy / actions | 4 | B5 ([#47](https://github.com/1K-Keem/micro-cyber-range/issues/47)) |
| [#50](https://github.com/1K-Keem/micro-cyber-range/issues/50) | B8 | Celery provision / teardown / reset nối Orchestrator + đồng bộ SandboxNode 🏁 | 3, 4 | B7 ([#49](https://github.com/1K-Keem/micro-cyber-range/issues/49)), A6 ([#32](https://github.com/1K-Keem/micro-cyber-range/issues/32)) |
| [#51](https://github.com/1K-Keem/micro-cyber-range/issues/51) | B9 | Node control: start / stop / restart (re-attach veth sau restart) + API | 5 | B8 ([#50](https://github.com/1K-Keem/micro-cyber-range/issues/50)) |
| [#52](https://github.com/1K-Keem/micro-cyber-range/issues/52) | B10 | API topology graph của sandbox + hết hạn sandbox (TTL) | 5 | B8 ([#50](https://github.com/1K-Keem/micro-cyber-range/issues/50)) |
| [#53](https://github.com/1K-Keem/micro-cyber-range/issues/53) | B11 | UI: Scenarios list + editor (lưu, publish, giao bài) | 5 | B5 ([#47](https://github.com/1K-Keem/micro-cyber-range/issues/47)), B6 ([#48](https://github.com/1K-Keem/micro-cyber-range/issues/48)) |
| [#54](https://github.com/1K-Keem/micro-cyber-range/issues/54) | B12 | UI: Lab page — graph thật, node panel, legend, lưu layout | 5 | B10 ([#52](https://github.com/1K-Keem/micro-cyber-range/issues/52)) |
| [#55](https://github.com/1K-Keem/micro-cyber-range/issues/55) | B13 | UI: Dashboard sinh viên + Control panel instructor | 5 | B7 ([#49](https://github.com/1K-Keem/micro-cyber-range/issues/49)) |
| [#56](https://github.com/1K-Keem/micro-cyber-range/issues/56) | B14 | `scripts/seed.py`: user demo + import 2 scenario + giao bài | 10 | B5 ([#47](https://github.com/1K-Keem/micro-cyber-range/issues/47)), B6 ([#48](https://github.com/1K-Keem/micro-cyber-range/issues/48)) |
| [#57](https://github.com/1K-Keem/micro-cyber-range/issues/57) | B15 | (Mở rộng) Scenario 3: BGP giữa 2 AS & prefix hijack ⭐ | 3, 7 | B3 ([#45](https://github.com/1K-Keem/micro-cyber-range/issues/45)) |

### C — Remote Access & Realtime

| Issue | Mã | Việc | Step | Phụ thuộc |
|---|---|---|---|---|
| [#58](https://github.com/1K-Keem/micro-cyber-range/issues/58) | C1 | Nginx gateway: reverse proxy, WebSocket upgrade, header bảo mật, TLS tự ký (tùy chọn) | 6 | — |
| [#59](https://github.com/1K-Keem/micro-cyber-range/issues/59) | C2 | Auth: rotate refresh token + blacklist jti, `/health/ready`, audit log API | 4 | — |
| [#60](https://github.com/1K-Keem/micro-cyber-range/issues/60) | C3 | WS ticket: `POST /auth/ws-ticket` + xác thực ticket ở mọi WebSocket | 6 | — |
| [#61](https://github.com/1K-Keem/micro-cyber-range/issues/61) | C4 | WS events sandbox: Redis pub/sub → WebSocket | 5 | C3 ([#60](https://github.com/1K-Keem/micro-cyber-range/issues/60)) |
| [#62](https://github.com/1K-Keem/micro-cyber-range/issues/62) | C5 | Terminal proxy: `docker exec` TTY ↔ WebSocket (resize, đóng phiên, audit) | 6 | C3 ([#60](https://github.com/1K-Keem/micro-cyber-range/issues/60)) |
| [#63](https://github.com/1K-Keem/micro-cyber-range/issues/63) | C6 | WS terminal route: tra node, kiểm tra `student_access`, chọn shell theo console | 6 | C5 ([#62](https://github.com/1K-Keem/micro-cyber-range/issues/62)), B8 ([#50](https://github.com/1K-Keem/micro-cyber-range/issues/50)) |
| [#64](https://github.com/1K-Keem/micro-cyber-range/issues/64) | C7 | docker-socket-proxy: kiểm chứng quyền tối thiểu của API | 9 | — |
| [#65](https://github.com/1K-Keem/micro-cyber-range/issues/65) | C8 | UI: WebTerminal nhiều tab, reconnect, resize | 6 | C6 ([#63](https://github.com/1K-Keem/micro-cyber-range/issues/63)) |
| [#66](https://github.com/1K-Keem/micro-cyber-range/issues/66) | C9 | UI: trạng thái node realtime trên graph (< 1 s) + tiến độ provision | 5 | C4 ([#61](https://github.com/1K-Keem/micro-cyber-range/issues/61)), B12 ([#54](https://github.com/1K-Keem/micro-cyber-range/issues/54)) |
| [#67](https://github.com/1K-Keem/micro-cyber-range/issues/67) | C10 | Đo latency terminal < 100 ms + phân tích WS frame bằng Wireshark | 6 | C8 ([#65](https://github.com/1K-Keem/micro-cyber-range/issues/65)) |
| [#68](https://github.com/1K-Keem/micro-cyber-range/issues/68) | C11 | Đo API p95 < 200 ms (`test_api_latency.py`) | 4 | B7 ([#49](https://github.com/1K-Keem/micro-cyber-range/issues/49)) |
| [#69](https://github.com/1K-Keem/micro-cyber-range/issues/69) | C12 | Bảo mật phía client: lưu token, route guard theo role, test frontend | 4 | — |
| [#70](https://github.com/1K-Keem/micro-cyber-range/issues/70) | C13 | Remote desktop HTML5 qua Apache Guacamole (guacd): VNC/RDP/SSH | 6 | C5 ([#62](https://github.com/1K-Keem/micro-cyber-range/issues/62)) |
| [#93](https://github.com/1K-Keem/micro-cyber-range/issues/93) | C14 | Truy cập VPN WireGuard vào đúng sandbox của mình (spec 3.6) | 6, 9 | A6 ([#32](https://github.com/1K-Keem/micro-cyber-range/issues/32)), B8 ([#50](https://github.com/1K-Keem/micro-cyber-range/issues/50)) |

### D — Security, Attack & Scoring

| Issue | Mã | Việc | Step | Phụ thuộc |
|---|---|---|---|---|
| [#71](https://github.com/1K-Keem/micro-cyber-range/issues/71) | D1 | Build & kiểm thử image: host, server, attacker, traffic, webapp | 7 | — |
| [#72](https://github.com/1K-Keem/micro-cyber-range/issues/72) | D2 | WAF image + Scenario 1 đầu-cuối (ModSecurity/CRS chặn SQLi) | 7 | D1 ([#71](https://github.com/1K-Keem/micro-cyber-range/issues/71)), A6 ([#32](https://github.com/1K-Keem/micro-cyber-range/issues/32)) |
| [#73](https://github.com/1K-Keem/micro-cyber-range/issues/73) | D3 | IDS: Suricata image + mirror traffic bằng `tc mirred` | 7 | A6 ([#32](https://github.com/1K-Keem/micro-cyber-range/issues/32)) |
| [#74](https://github.com/1K-Keem/micro-cyber-range/issues/74) | D4 | Suricata rules: mỗi attack sinh ≥ 1 alert (kèm bằng chứng) | 7 | D3 ([#73](https://github.com/1K-Keem/micro-cyber-range/issues/73)) |
| [#75](https://github.com/1K-Keem/micro-cyber-range/issues/75) | D5 | Attack engine: `run_attack` (stream output) + API catalog / run / runs | 7 | B8 ([#50](https://github.com/1K-Keem/micro-cyber-range/issues/50)) |
| [#76](https://github.com/1K-Keem/micro-cyber-range/issues/76) | D6 | Traffic generator: start / stop / autostart + profile DNS | 7 | B8 ([#50](https://github.com/1K-Keem/micro-cyber-range/issues/50)) |
| [#77](https://github.com/1K-Keem/micro-cyber-range/issues/77) | D7 | Thu thập alert: `ingest_ids_alerts` + `GET /alerts` + event `ids.alert` | 7 | D3 ([#73](https://github.com/1K-Keem/micro-cyber-range/issues/73)), B8 ([#50](https://github.com/1K-Keem/micro-cyber-range/issues/50)) |
| [#78](https://github.com/1K-Keem/micro-cyber-range/issues/78) | D8 | Checks: `plan_check` cho mọi CheckKind + test | 8 | — |
| [#79](https://github.com/1K-Keem/micro-cyber-range/issues/79) | D9 | Inject flag + copy file an toàn (`_copy_files_and_flags`, chặn path traversal) | 8, 9 | A6 ([#32](https://github.com/1K-Keem/micro-cyber-range/issues/32)) |
| [#80](https://github.com/1K-Keem/micro-cyber-range/issues/80) | D10 | Scoring: `submit_flag` (rate limit), `award_check`, `run_checks`, leaderboard | 8 | D8 ([#78](https://github.com/1K-Keem/micro-cyber-range/issues/78)), B8 ([#50](https://github.com/1K-Keem/micro-cyber-range/issues/50)) |
| [#81](https://github.com/1K-Keem/micro-cyber-range/issues/81) | D11 | UI: Challenges + nộp flag + Scoreboard realtime | 8 | D10 ([#80](https://github.com/1K-Keem/micro-cyber-range/issues/80)), C4 ([#61](https://github.com/1K-Keem/micro-cyber-range/issues/61)) |
| [#82](https://github.com/1K-Keem/micro-cyber-range/issues/82) | D12 | UI: Red Team panel (output realtime) + bảng IDS alert | 7 | D5 ([#75](https://github.com/1K-Keem/micro-cyber-range/issues/75)), D7 ([#77](https://github.com/1K-Keem/micro-cyber-range/issues/77)) |
| [#83](https://github.com/1K-Keem/micro-cyber-range/issues/83) | D13 | Phát hiện chia sẻ flag + check ẩn 'chặn có chọn lọc' cho scenario 2 | 8 | D10 ([#80](https://github.com/1K-Keem/micro-cyber-range/issues/80)) |
| [#84](https://github.com/1K-Keem/micro-cyber-range/issues/84) | D14 | Tổng hợp benchmark & UAT → `docs/report/data` + biểu đồ | 9, 10 | A10 ([#36](https://github.com/1K-Keem/micro-cyber-range/issues/36)), A11 ([#37](https://github.com/1K-Keem/micro-cyber-range/issues/37)), A13 ([#39](https://github.com/1K-Keem/micro-cyber-range/issues/39)), C10 ([#67](https://github.com/1K-Keem/micro-cyber-range/issues/67)) |
| [#94](https://github.com/1K-Keem/micro-cyber-range/issues/94) | D15 | Chiến dịch tấn công tự động theo lịch + check `attack_blocked` xác minh phòng thủ | 7, 8 | D5 ([#75](https://github.com/1K-Keem/micro-cyber-range/issues/75)), D10 ([#80](https://github.com/1K-Keem/micro-cyber-range/issues/80)) |
| [#95](https://github.com/1K-Keem/micro-cyber-range/issues/95) | D16 | Exploit payload thật: module Metasploit hoặc Atomic Red Team (spec 3.2 #4, 3.4 #4) | 7 | D5 ([#75](https://github.com/1K-Keem/micro-cyber-range/issues/75)), D4 ([#74](https://github.com/1K-Keem/micro-cyber-range/issues/74)) |

### Việc chung (nộp bài)

| Issue | Mã | Việc | Step | Phụ thuộc |
|---|---|---|---|---|
| [#85](https://github.com/1K-Keem/micro-cyber-range/issues/85) | S2 | Coverage backend ≥ 70% (nâng `fail_under`) | 9 | — |
| [#86](https://github.com/1K-Keem/micro-cyber-range/issues/86) | S3 | Tag `v0.5-alpha`: checkpoint giữa kỳ 🏁 | 3, 4 | A9 ([#35](https://github.com/1K-Keem/micro-cyber-range/issues/35)), B1 ([#43](https://github.com/1K-Keem/micro-cyber-range/issues/43)) |
| [#87](https://github.com/1K-Keem/micro-cyber-range/issues/87) | S4 | Báo cáo kỹ thuật PDF 25–40 trang | 10 | D14 ([#84](https://github.com/1K-Keem/micro-cyber-range/issues/84)) |
| [#88](https://github.com/1K-Keem/micro-cyber-range/issues/88) | S5 | Video demo 10–15 phút | 10 | A15 ([#41](https://github.com/1K-Keem/micro-cyber-range/issues/41)) |
| [#89](https://github.com/1K-Keem/micro-cyber-range/issues/89) | S6 | Tổng duyệt vấn đáp + tag `v1.0.0` | 10 | S4 ([#87](https://github.com/1K-Keem/micro-cyber-range/issues/87)), S5 ([#88](https://github.com/1K-Keem/micro-cyber-range/issues/88)), S2 ([#85](https://github.com/1K-Keem/micro-cyber-range/issues/85)) |

🏁 = cần cho checkpoint `v0.5-alpha` · ⭐ = mở rộng (`enhancement`)

## 4. Đối chiếu spec → issue (audit)

Mọi yêu cầu trong spec đều có ít nhất một issue phụ trách. Cập nhật bảng này khi thêm/bớt issue.

| Mục spec | Yêu cầu | Issue |
|---|---|---|
| 3.2 #1 | Provision tự động từ YAML/JSON (IaC) | A6 [#32](https://github.com/1K-Keem/micro-cyber-range/issues/32), B2 [#44](https://github.com/1K-Keem/micro-cyber-range/issues/44), B8 [#50](https://github.com/1K-Keem/micro-cyber-range/issues/50) |
| 3.2 #2 | Cô lập L2/L3 đa người dùng, không xung đột IP | A2 [#28](https://github.com/1K-Keem/micro-cyber-range/issues/28), A13 [#39](https://github.com/1K-Keem/micro-cyber-range/issues/39), C14 [#93](https://github.com/1K-Keem/micro-cyber-range/issues/93) |
| 3.2 #3 | Truy cập zero-client qua trình duyệt | C5 [#62](https://github.com/1K-Keem/micro-cyber-range/issues/62), C8 [#65](https://github.com/1K-Keem/micro-cyber-range/issues/65), C13 [#70](https://github.com/1K-Keem/micro-cyber-range/issues/70) |
| 3.2 #4 | Traffic nền HTTP/DNS/Ping | D6 [#76](https://github.com/1K-Keem/micro-cyber-range/issues/76) |
| 3.2 #4 | Traffic độc hại: port scan, DoS, brute-force, **exploit payload** | D1 [#71](https://github.com/1K-Keem/micro-cyber-range/issues/71), D5 [#75](https://github.com/1K-Keem/micro-cyber-range/issues/75), D16 [#95](https://github.com/1K-Keem/micro-cyber-range/issues/95) |
| 3.2 #4 | Tự động hóa để giống môi trường thật | D15 [#94](https://github.com/1K-Keem/micro-cyber-range/issues/94) |
| 3.2 #5 | Chấm flag, **firewall rule**, **khôi phục dịch vụ** | D8 [#78](https://github.com/1K-Keem/micro-cyber-range/issues/78), D10 [#80](https://github.com/1K-Keem/micro-cyber-range/issues/80), D15 [#94](https://github.com/1K-Keem/micro-cyber-range/issues/94) |
| 3.3 | Node: router, server mục tiêu, attacker | B3 [#45](https://github.com/1K-Keem/micro-cyber-range/issues/45), D1 [#71](https://github.com/1K-Keem/micro-cyber-range/issues/71), D2 [#72](https://github.com/1K-Keem/micro-cyber-range/issues/72) |
| 3.3 | Container **hoặc VM nhẹ (KVM/QEMU)** | A5 [#31](https://github.com/1K-Keem/micro-cyber-range/issues/31), A18 [#91](https://github.com/1K-Keem/micro-cyber-range/issues/91) |
| 3.3 | ≤ 10 node / sandbox | B2 [#44](https://github.com/1K-Keem/micro-cyber-range/issues/44) |
| 3.3 | Định tuyến tĩnh/động OSPF/BGP trên FRR | B3 [#45](https://github.com/1K-Keem/micro-cyber-range/issues/45), B4 [#46](https://github.com/1K-Keem/micro-cyber-range/issues/46), B15 [#57](https://github.com/1K-Keem/micro-cyber-range/issues/57) |
| 3.3 | HTML5 remote **desktop**/terminal | C8 [#65](https://github.com/1K-Keem/micro-cyber-range/issues/65), C13 [#70](https://github.com/1K-Keem/micro-cyber-range/issues/70) |
| 3.4 #1 | Topology visualizer & editor | B11 [#53](https://github.com/1K-Keem/micro-cyber-range/issues/53), B12 [#54](https://github.com/1K-Keem/micro-cyber-range/issues/54), C9 [#66](https://github.com/1K-Keem/micro-cyber-range/issues/66) |
| 3.4 #2 | Orchestrator: bridge/veth/Docker network, IP, container | A3 [#29](https://github.com/1K-Keem/micro-cyber-range/issues/29), A4 [#30](https://github.com/1K-Keem/micro-cyber-range/issues/30), A6 [#32](https://github.com/1K-Keem/micro-cyber-range/issues/32), A17 [#90](https://github.com/1K-Keem/micro-cyber-range/issues/90) |
| 3.4 #3 | Guacamole hoặc noVNC/ttyd: SSH/RDP/web-shell | C5 [#62](https://github.com/1K-Keem/micro-cyber-range/issues/62), C13 [#70](https://github.com/1K-Keem/micro-cyber-range/issues/70) |
| 3.4 #4 | Worker Celery chạy kịch bản tấn công (Nmap, Hydra, Metasploit/Atomic) | D5 [#75](https://github.com/1K-Keem/micro-cyber-range/issues/75), D16 [#95](https://github.com/1K-Keem/micro-cyber-range/issues/95) |
| 3.4 #5 | Kiểm tra flag file, ping, cổng dịch vụ; leaderboard live | D8 [#78](https://github.com/1K-Keem/micro-cyber-range/issues/78), D10 [#80](https://github.com/1K-Keem/micro-cyber-range/issues/80), D11 [#81](https://github.com/1K-Keem/micro-cyber-range/issues/81) |
| 3.4 #6 | Control panel: create/start/stop/reset/grade | B7 [#49](https://github.com/1K-Keem/micro-cyber-range/issues/49), B13 [#55](https://github.com/1K-Keem/micro-cyber-range/issues/55), D10 [#80](https://github.com/1K-Keem/micro-cyber-range/issues/80) |
| 3.5 | Instructor theo dõi tiến độ sinh viên realtime | B13 [#55](https://github.com/1K-Keem/micro-cyber-range/issues/55), C4 [#61](https://github.com/1K-Keem/micro-cyber-range/issues/61) |
| 3.5 | Admin: tài nguyên host, phân quyền, dọn storage container/VM | A14 [#40](https://github.com/1K-Keem/micro-cyber-range/issues/40), C2 [#59](https://github.com/1K-Keem/micro-cyber-range/issues/59) |
| 3.6 | Docker, Compose, namespaces, veth, OVS/bridge-utils | A3 [#29](https://github.com/1K-Keem/micro-cyber-range/issues/29), A4 [#30](https://github.com/1K-Keem/micro-cyber-range/issues/30), A16 [#42](https://github.com/1K-Keem/micro-cyber-range/issues/42) |
| 3.6 | **QEMU/KVM** | A18 [#91](https://github.com/1K-Keem/micro-cyber-range/issues/91) |
| 3.6 | FRR RIP/OSPF/BGP, iptables/nftables | B3 [#45](https://github.com/1K-Keem/micro-cyber-range/issues/45), A2 [#28](https://github.com/1K-Keem/micro-cyber-range/issues/28) |
| 3.6 | **WireGuard/OpenVPN** | C14 [#93](https://github.com/1K-Keem/micro-cyber-range/issues/93) |
| 3.6 | FastAPI, Celery + Redis, Docker SDK | B5 [#47](https://github.com/1K-Keem/micro-cyber-range/issues/47), B8 [#50](https://github.com/1K-Keem/micro-cyber-range/issues/50), A5 [#31](https://github.com/1K-Keem/micro-cyber-range/issues/31) |
| 3.6 | React + Tailwind + Cytoscape | B12 [#54](https://github.com/1K-Keem/micro-cyber-range/issues/54), C9 [#66](https://github.com/1K-Keem/micro-cyber-range/issues/66) |
| 3.6 | Gateway: Guacamole/noVNC/ttyd | C13 [#70](https://github.com/1K-Keem/micro-cyber-range/issues/70), C5 [#62](https://github.com/1K-Keem/micro-cyber-range/issues/62) |
| 3.6 | PostgreSQL + Redis | B5 [#47](https://github.com/1K-Keem/micro-cyber-range/issues/47), C4 [#61](https://github.com/1K-Keem/micro-cyber-range/issues/61), D10 [#80](https://github.com/1K-Keem/micro-cyber-range/issues/80) |
| 3.7 | Kiến trúc module, ghép lỏng | B1 [#43](https://github.com/1K-Keem/micro-cyber-range/issues/43) |
| 3.7 | 16 GB RAM / 4 nhân | A10 [#36](https://github.com/1K-Keem/micro-cyber-range/issues/36) |
| 3.7 | Non-root, AppArmor/Seccomp, iptables hạn chế | A12 [#38](https://github.com/1K-Keem/micro-cyber-range/issues/38), A2 [#28](https://github.com/1K-Keem/micro-cyber-range/issues/28), C7 [#64](https://github.com/1K-Keem/micro-cyber-range/issues/64) |
| 3.7 | Console < 150 ms, 5 node < 30 s | C10 [#67](https://github.com/1K-Keem/micro-cyber-range/issues/67), A11 [#37](https://github.com/1K-Keem/micro-cyber-range/issues/37) |
| 3.8 | Ubuntu native / dual-boot / **WSL2** / VMware | A15 [#41](https://github.com/1K-Keem/micro-cyber-range/issues/41), A19 [#92](https://github.com/1K-Keem/micro-cyber-range/issues/92) |
| 3.8 | setup.sh: pull image, build, migrate, khởi tạo mạng | A15 [#41](https://github.com/1K-Keem/micro-cyber-range/issues/41), B14 [#56](https://github.com/1K-Keem/micro-cyber-range/issues/56) |
| 3.9 | Provision, RAM, isolation, latency, coverage + OpenAPI | A11 [#37](https://github.com/1K-Keem/micro-cyber-range/issues/37), A10 [#36](https://github.com/1K-Keem/micro-cyber-range/issues/36), A13 [#39](https://github.com/1K-Keem/micro-cyber-range/issues/39), C10 [#67](https://github.com/1K-Keem/micro-cyber-range/issues/67), C11 [#68](https://github.com/1K-Keem/micro-cyber-range/issues/68), S2 [#85](https://github.com/1K-Keem/micro-cyber-range/issues/85), B1 [#43](https://github.com/1K-Keem/micro-cyber-range/issues/43), D14 [#84](https://github.com/1K-Keem/micro-cyber-range/issues/84) |
| 3.10 Step 2 | Script tương tác kernel: netns, veth, bridge (PoC → driver) | A1 [#27](https://github.com/1K-Keem/micro-cyber-range/issues/27), A3 [#29](https://github.com/1K-Keem/micro-cyber-range/issues/29), A4 [#30](https://github.com/1K-Keem/micro-cyber-range/issues/30) |
| 3.10 Step 3 | 100% dọn tài nguyên khi teardown, rollback khi lỗi | A7 [#33](https://github.com/1K-Keem/micro-cyber-range/issues/33), A8 [#34](https://github.com/1K-Keem/micro-cyber-range/issues/34) |
| 3.10 Step 4 | RBAC & JWT, state tracking theo phiên lab | C2 [#59](https://github.com/1K-Keem/micro-cyber-range/issues/59), C3 [#60](https://github.com/1K-Keem/micro-cyber-range/issues/60), C12 [#69](https://github.com/1K-Keem/micro-cyber-range/issues/69), B6 [#48](https://github.com/1K-Keem/micro-cyber-range/issues/48), B7 [#49](https://github.com/1K-Keem/micro-cyber-range/issues/49) |
| 3.10 Step 5 | Node Control Panel: Start / Stop / Restart / Shell | B9 [#51](https://github.com/1K-Keem/micro-cyber-range/issues/51), B10 [#52](https://github.com/1K-Keem/micro-cyber-range/issues/52), B12 [#54](https://github.com/1K-Keem/micro-cyber-range/issues/54) |
| 3.10 Step 6 | WebSocket proxy bridge tới shell/GUI container | C1 [#58](https://github.com/1K-Keem/micro-cyber-range/issues/58), C6 [#63](https://github.com/1K-Keem/micro-cyber-range/issues/63) |
| 3.10 Step 7 | Tấn công được IDS (Snort/Suricata) ghi nhận | D3 [#73](https://github.com/1K-Keem/micro-cyber-range/issues/73), D4 [#74](https://github.com/1K-Keem/micro-cyber-range/issues/74), D7 [#77](https://github.com/1K-Keem/micro-cyber-range/issues/77), D12 [#82](https://github.com/1K-Keem/micro-cyber-range/issues/82) |
| 3.10 Step 8 | Flag ngẫu nhiên mã hóa theo từng instance, chống chép | D9 [#79](https://github.com/1K-Keem/micro-cyber-range/issues/79), D13 [#83](https://github.com/1K-Keem/micro-cyber-range/issues/83) |
| 3.11 | Checkpoint: draft report + CLI 3 node ping, tag v0.5-alpha | S3 [#86](https://github.com/1K-Keem/micro-cyber-range/issues/86), A9 [#35](https://github.com/1K-Keem/micro-cyber-range/issues/35) |
| 3.11 | Final: báo cáo 25–40 tr, source có cấu trúc, test, ≥ 2 scenario, video | S4 [#87](https://github.com/1K-Keem/micro-cyber-range/issues/87), S5 [#88](https://github.com/1K-Keem/micro-cyber-range/issues/88), D2 [#72](https://github.com/1K-Keem/micro-cyber-range/issues/72), B4 [#46](https://github.com/1K-Keem/micro-cyber-range/issues/46), S2 [#85](https://github.com/1K-Keem/micro-cyber-range/issues/85) |
| 7 | Môi trường làm việc chung, commit liên tục, giải thích 100% code | S1 [#26](https://github.com/1K-Keem/micro-cyber-range/issues/26), S6 [#89](https://github.com/1K-Keem/micro-cyber-range/issues/89) |

Lưu ý khi chấm:
- **"microservices-driven"** (3.3): ta dùng *clean modular monolith + worker*, được 3.7 cho phép — lý do ở `docs/adr/0001`.
- **"non-root Docker execution"** (3.7): API và node chạy giảm quyền; riêng worker cần quyền mạng trên host — trình bày trade-off (`docs/08` §3, A12).
- **Python 3.10+/Node 18+** (3.8): backend chạy trong container Python 3.12, frontend build trong `node:22` — máy host không phụ thuộc phiên bản.

## 5. Đường găng

```mermaid
flowchart LR
  A1 --> A3 --> A4 --> A6
  A1 --> A2 --> A6
  A5 --> A6
  A6 --> B8
  B5 --> B7 --> B8
  B8 --> C6
  C3 --> C5 --> C6 --> C8
  C5 --> C13
  A6 --> A18
  A6 --> D3 --> D4
  B8 --> D5 --> D15
  D8 --> D10 --> D15
  B8 --> D10 --> D11
  B8 --> C14
  A6 --> A15 --> A19
```

**A6** (engine 3-node ping) và **B8** (Celery provision) là hai nút thắt. Trong lúc chờ, B/C/D vẫn
làm được: API + test với SQLite, UI với `MOCK_GRAPH`, image và rule Suricata kiểm thử tay,
`checks.py` thuần Python.

Checkpoint `v0.5-alpha` cần: A1, A2, A3, A4, A5, A6, A8, A9, B8, S3.

## 6. Ánh xạ Step → issue → bằng chứng

| Step | Issue | Chỉ số spec | Bằng chứng |
|---|---|---|---|
| 1 | [#26](https://github.com/1K-Keem/micro-cyber-range/issues/26), [#43](https://github.com/1K-Keem/micro-cyber-range/issues/43) | GV duyệt thiết kế | `docs/03`–`07`, `openapi.yaml` |
| 2 | [#27](https://github.com/1K-Keem/micro-cyber-range/issues/27), [#28](https://github.com/1K-Keem/micro-cyber-range/issues/28), [#29](https://github.com/1K-Keem/micro-cyber-range/issues/29), [#30](https://github.com/1K-Keem/micro-cyber-range/issues/30), [#32](https://github.com/1K-Keem/micro-cyber-range/issues/32), [#90](https://github.com/1K-Keem/micro-cyber-range/issues/90), [#91](https://github.com/1K-Keem/micro-cyber-range/issues/91), [#45](https://github.com/1K-Keem/micro-cyber-range/issues/45) | ping 100%, không trùng subnet host | `make test-privileged` |
| 3 | [#31](https://github.com/1K-Keem/micro-cyber-range/issues/31), [#32](https://github.com/1K-Keem/micro-cyber-range/issues/32), [#33](https://github.com/1K-Keem/micro-cyber-range/issues/33), [#34](https://github.com/1K-Keem/micro-cyber-range/issues/34), [#35](https://github.com/1K-Keem/micro-cyber-range/issues/35), [#36](https://github.com/1K-Keem/micro-cyber-range/issues/36), [#37](https://github.com/1K-Keem/micro-cyber-range/issues/37), [#91](https://github.com/1K-Keem/micro-cyber-range/issues/91), [#44](https://github.com/1K-Keem/micro-cyber-range/issues/44), [#46](https://github.com/1K-Keem/micro-cyber-range/issues/46), [#50](https://github.com/1K-Keem/micro-cyber-range/issues/50), [#86](https://github.com/1K-Keem/micro-cyber-range/issues/86) | 5 node < 15 s (≤ 30 s), 0 tài nguyên mồ côi | `make bench`, `crange cleanup` |
| 4 | [#47](https://github.com/1K-Keem/micro-cyber-range/issues/47), [#48](https://github.com/1K-Keem/micro-cyber-range/issues/48), [#49](https://github.com/1K-Keem/micro-cyber-range/issues/49), [#50](https://github.com/1K-Keem/micro-cyber-range/issues/50), [#59](https://github.com/1K-Keem/micro-cyber-range/issues/59), [#68](https://github.com/1K-Keem/micro-cyber-range/issues/68), [#69](https://github.com/1K-Keem/micro-cyber-range/issues/69), [#86](https://github.com/1K-Keem/micro-cyber-range/issues/86) | CRUD đủ, API p95 < 200 ms | pytest, `test_api_latency` |
| 5 | [#51](https://github.com/1K-Keem/micro-cyber-range/issues/51), [#52](https://github.com/1K-Keem/micro-cyber-range/issues/52), [#53](https://github.com/1K-Keem/micro-cyber-range/issues/53), [#54](https://github.com/1K-Keem/micro-cyber-range/issues/54), [#55](https://github.com/1K-Keem/micro-cyber-range/issues/55), [#61](https://github.com/1K-Keem/micro-cyber-range/issues/61), [#66](https://github.com/1K-Keem/micro-cyber-range/issues/66) | status trên graph < 1 s | log thời gian WS → render |
| 6 | [#58](https://github.com/1K-Keem/micro-cyber-range/issues/58), [#60](https://github.com/1K-Keem/micro-cyber-range/issues/60), [#62](https://github.com/1K-Keem/micro-cyber-range/issues/62), [#63](https://github.com/1K-Keem/micro-cyber-range/issues/63), [#65](https://github.com/1K-Keem/micro-cyber-range/issues/65), [#67](https://github.com/1K-Keem/micro-cyber-range/issues/67), [#93](https://github.com/1K-Keem/micro-cyber-range/issues/93), [#70](https://github.com/1K-Keem/micro-cyber-range/issues/70) | phím terminal < 100 ms | `test_latency.py`, Wireshark |
| 7 | [#46](https://github.com/1K-Keem/micro-cyber-range/issues/46), [#71](https://github.com/1K-Keem/micro-cyber-range/issues/71), [#72](https://github.com/1K-Keem/micro-cyber-range/issues/72), [#73](https://github.com/1K-Keem/micro-cyber-range/issues/73), [#74](https://github.com/1K-Keem/micro-cyber-range/issues/74), [#75](https://github.com/1K-Keem/micro-cyber-range/issues/75), [#76](https://github.com/1K-Keem/micro-cyber-range/issues/76), [#77](https://github.com/1K-Keem/micro-cyber-range/issues/77), [#82](https://github.com/1K-Keem/micro-cyber-range/issues/82), [#94](https://github.com/1K-Keem/micro-cyber-range/issues/94), [#95](https://github.com/1K-Keem/micro-cyber-range/issues/95) | attack → alert IDS | bảng attack/MITRE/SID + ảnh |
| 8 | [#78](https://github.com/1K-Keem/micro-cyber-range/issues/78), [#79](https://github.com/1K-Keem/micro-cyber-range/issues/79), [#80](https://github.com/1K-Keem/micro-cyber-range/issues/80), [#81](https://github.com/1K-Keem/micro-cyber-range/issues/81), [#83](https://github.com/1K-Keem/micro-cyber-range/issues/83), [#94](https://github.com/1K-Keem/micro-cyber-range/issues/94) | flag random/sandbox, leaderboard tức thì | test + demo |
| 9 | [#28](https://github.com/1K-Keem/micro-cyber-range/issues/28), [#36](https://github.com/1K-Keem/micro-cyber-range/issues/36), [#38](https://github.com/1K-Keem/micro-cyber-range/issues/38), [#39](https://github.com/1K-Keem/micro-cyber-range/issues/39), [#40](https://github.com/1K-Keem/micro-cyber-range/issues/40), [#64](https://github.com/1K-Keem/micro-cyber-range/issues/64), [#93](https://github.com/1K-Keem/micro-cyber-range/issues/93), [#79](https://github.com/1K-Keem/micro-cyber-range/issues/79), [#84](https://github.com/1K-Keem/micro-cyber-range/issues/84), [#85](https://github.com/1K-Keem/micro-cyber-range/issues/85) | 0% leak, coverage ≥ 70%, RAM < 2.5 GB | `make isolation`, coverage, `bench_resources` |
| 10 | [#41](https://github.com/1K-Keem/micro-cyber-range/issues/41), [#92](https://github.com/1K-Keem/micro-cyber-range/issues/92), [#56](https://github.com/1K-Keem/micro-cyber-range/issues/56), [#84](https://github.com/1K-Keem/micro-cyber-range/issues/84), [#87](https://github.com/1K-Keem/micro-cyber-range/issues/87), [#88](https://github.com/1K-Keem/micro-cyber-range/issues/88), [#89](https://github.com/1K-Keem/micro-cyber-range/issues/89) | 1 lệnh trên Ubuntu sạch, PDF, video | VM sạch, PDF, video |

## 7. Quy trình với issue

1. Tự **assign** issue mình nhận; chuyển cột trên GitHub Projects (Todo → In progress → Review → Done).
2. Nhánh: `feat/<số-issue>-<mô-tả>` (ví dụ `feat/32-engine-provision`).
3. PR ghi `Closes #<số>`; owner hoặc backup review; CI xanh mới merge (**Rebase and merge** để giữ commit từng người).
4. Tick checklist trong issue khi làm xong từng mục; nghiệm thu = mọi ô "Tiêu chí nghiệm thu" đã tick.
5. Bị chặn bởi issue khác → comment vào issue đó, báo người phụ trách.

**Definition of Done**: merge qua PR, CI xanh, có test/bằng chứng, doc cập nhật, người làm giải thích
được từng dòng (spec mục 7).

## 8. Rủi ro chính

| Rủi ro | Phòng ngừa | Issue |
|---|---|---|
| Docker `FORWARD DROP` + `br_netfilter` chặn traffic trong bridge | chain `CR-FORWARD` | A1, A2 |
| WSL2/Docker Desktop thiếu netlink, `act_mirred` | Ubuntu VM cho dev; chế độ dự phòng IDS; fallback driver | S1, A17, A19 |
| VM QEMU làm vượt RAM | VM chỉ dùng khi scenario khai báo, ≤ 512 MB | A18, A10 |
| VPN mở đường vào host | WireGuard chỉ trong netns node vpn, AllowedIPs = subnet sandbox, test isolation | C14, A13 |
| Restart container mất veth | re-attach khi restart | B9 |
| Vượt RAM 2.5 GB | rule Suricata tối giản, limit mỗi node, image msf chỉ khi cần | A10, D3, D16 |
| Provision > 15 s | song song, image Alpine, STP off | A11 |
| Process bind trước khi có interface | entrypoint chờ `eth1`, restart FRR qua `exec` | D3, B3 |
| Không giải thích được code khi vấn đáp | review chéo, tổng duyệt | S6 |
