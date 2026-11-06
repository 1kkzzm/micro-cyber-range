# 02 — Kế hoạch dự án 8 tuần (4 thành viên)

> Lịch giả định **W1 bắt đầu Thứ Hai 09/11/2026** → kết thúc **Chủ nhật 03/01/2027**.
> Nếu ngày bắt đầu khác, chỉ cần dời cột "Ngày"; nội dung giữ nguyên.

## 1. Phân vai

Mỗi người **sở hữu** (owner) một vùng code và chịu trách nhiệm chính cho 2–3 Step chấm điểm,
nhưng **mọi người đều phải commit vào nhiều vùng** (commit log là bằng chứng đóng góp cá nhân,
và mỗi người phải giải thích được toàn bộ codebase khi vấn đáp).

| Mã | Vai trò | Sở hữu thư mục | Step chính | Step phụ |
|---|---|---|---|---|
| **A — INFRA** | Infra & Network Lead (kiêm **Tech Lead / tích hợp**) | `orchestrator/`, `deploy/`, `setup.sh` | **2, 3, 9** | 6 (GUI), 10 (setup) |
| **B — BE** | Backend Lead | `backend/`, `docs/api/` | **1 (API/ERD), 4, 8** | 6 (WS proxy), 7 (alerts API) |
| **C — FE** | Frontend Lead (kiêm **video demo**) | `frontend/` | **5, 6 (UI)** | 1 (wireframe, UML), 8 (UI) |
| **D — SEC** | Security Content & QA Lead (kiêm **biên tập báo cáo**) | `images/`, `topologies/`, `tests/e2e/`, `scripts/bench_*`, `docs/report/` | **7, 9 (test), 10 (report)** | 3 (scenario), 8 (checks) |

Gợi ý chọn người: **A** = người mạnh Linux/mạng nhất; **B** = người viết Python/SQL vững nhất;
**C** = người làm web/UI; **D** = người thích bảo mật, viết lách tốt, cẩn thận (QA).

Điền tên thật + GitHub username vào bảng dưới và vào `.github/CODEOWNERS`:

| Mã | Họ tên | MSSV | GitHub | Liên lạc |
|---|---|---|---|---|
| A | | | | |
| B | | | | |
| C | | | | |
| D | | | | |

**Người dự phòng (backup) cho mỗi vùng**: A↔D (mạng/bảo mật), B↔C (API/UI). Backup review mọi
PR của vùng đó → nếu 1 người ốm, người kia tiếp quản được.

## 2. Mốc chính (theo spec 3.11)

| Mốc | Hạn | Nội dung nộp | Tiêu chí "xong" |
|---|---|---|---|
| **M0 — Kickoff** | T4 11/11 | Repo, môi trường dev mọi người chạy được `make test` | 4/4 người pass |
| **M1 — Thiết kế + PoC ảo hóa** (Step 1–2) | CN 22/11 | SAD, UML, ERD, OpenAPI; script tạo veth/bridge; ping 100% | GV ký duyệt thiết kế |
| **Checkpoint giữa kỳ** (Step 3–4) | CN 06/12 | Draft báo cáo + demo CLI: YAML → 3 node → ping. **Tag `v0.5-alpha`** | `crange up examples/3-node-ping.yaml` OK |
| **M3 — UI + Console + Attack** (Step 5–7) | CN 20/12 | Graph realtime, web terminal, attack → IDS alert | Demo nội bộ đủ 3 tính năng |
| **Final** (Step 8–10) | CN 03/01 | Báo cáo PDF 25–40 tr, source, video 10–15', **tag `v1.0.0`** | Checklist §6 xanh hết |

## 3. Kế hoạch chi tiết theo tuần

Ký hiệu: 🎯 = deliverable chấm điểm, ✅ = tiêu chí nghiệm thu của tuần.

### Tuần 1 (09–15/11) — Step 1: Kiến trúc & đặc tả · bắt đầu Step 2
| Ai | Việc |
|---|---|
| Cả nhóm | Đọc spec + `docs/`; cài Ubuntu VM, Docker, uv, Node; chạy `make install && make test`; điền bảng phân vai, CODEOWNERS; bật branch protection cho `main` |
| A | PoC tay: 2 container `--network none` + `ip link add veth` + bridge → ping được (ghi lại lệnh vào `docs/04`). Tái hiện & xử lý lỗi `FORWARD DROP` của Docker. Hoàn thiện mục mạng của SAD |
| B | Rà soát & chốt **ERD** (`docs/06`), **OpenAPI** (`docs/api/openapi.yaml`), sequence diagram; chốt máy trạng thái sandbox |
| C | Wireframe 6 màn hình (Login, Dashboard, Lab, Editor YAML, Control panel, Scoreboard); vẽ **UML component + sequence** (Mermaid → xuất PNG cho báo cáo); chạy FE với `MOCK_GRAPH` |
| D | `./images/build-all.sh` — sửa cho build được 100% image; đo RAM idle từng image; viết đề bài + lời giải 2 scenario (`docs/12`) |
| ✅ | 🎯 **SAD v1** (`docs/03`–`07`) gửi GV duyệt; mọi người có ≥ 3 commit |

### Tuần 2 (16–22/11) — Step 2: Virtualization & Networking Core
| Ai | Việc |
|---|---|
| A | `LinuxBridgeDriver`: `create_segment`, `attach`, `add_route`, `delete_*` + `firewall.py`. `DockerRuntime.create_and_start/exec`. Engine `_create_nodes` (song song), `_wire_interfaces`, `_apply_routes` |
| B | `scenario_service.create/update`, router `scenarios` (list/get/create/import/delete), `assignments`; thêm 4 rule validator còn TODO + test |
| C | Trang **ScenarioEditor** (validate + preview đã chạy với backend), **Users** (đã có API); legend + lưu vị trí node trong `TopologyGraph` |
| D | Kiểm thử tay từng image: FRR chạy OSPF giữa 2 router; Suricata bắt nmap; webapp dính SQLi; waf chặn khi bật CRS. Ghi lỗi → issue |
| ✅ | 🎯 `make test-privileged` pass: **3-node ping 100%**, không trùng/xung đột subnet host. **Milestone 1** |

### Tuần 3 (23–29/11) — Step 3: IaC Parser & Sandbox Orchestrator
| Ai | Việc |
|---|---|
| A | `teardown` (theo label + prefix, idempotent), `cleanup_orphans`, `_copy_files_and_flags` (chặn path traversal), `_post_exec`; CLI `ls/exec/cleanup`; đo provisioning time |
| B | `sandbox_service` (quota, state machine), Celery `provision_sandbox` / `teardown_sandbox` / `reset_sandbox` nối vào orchestrator; `event_bus` publish tiến độ; router `sandboxes` |
| C | Dashboard (bài được giao, nút "Bắt đầu lab"), **Sandboxes control panel** nối API; hook `useSandboxEvents` |
| D | Chạy cả 2 scenario bằng `crange up`; hoàn thiện `checks.plan_check` cho mọi `CheckKind` (cùng B); `bench_provision.py` |
| ✅ | 🎯 5-node up **< 30 s** (mục tiêu < 15 s); teardown sạch 100% (`ip link` không còn `cb*/cv*`) |

### Tuần 4 (30/11–06/12) — Step 4: Web API & DB · **Checkpoint giữa kỳ**
| Ai | Việc |
|---|---|
| A | `node_action` (restart phải re-attach veth!); xác minh cgroup limit (`docker stats`); `bench_resources.sh`; tag **`v0.5-alpha`** |
| B | Hoàn tất CRUD Users/Scenarios/Sandboxes; RBAC rà soát; đo **p95 latency < 200 ms**; coverage ≥ 60% |
| C | Lab page: node panel (start/stop/restart), tiến độ provision; viết mục UI cho báo cáo nháp |
| D | **Ghép báo cáo nháp** (kiến trúc, DB schema, network bridge spec); quay clip CLI demo 3-node |
| ✅ | 🎯 Nộp **Draft report + tag v0.5-alpha**. Luồng API: tạo sandbox → RUNNING → destroy chạy thật |

### Tuần 5 (07–13/12) — Step 5: Frontend Visualizer · bắt đầu Step 6
| Ai | Việc |
|---|---|
| A | `mirror_to` (tc mirred) cho IDS; hỗ trợ B phần socket `docker exec`; (tùy chọn) node `desktop` + guacd |
| B | `POST /auth/ws-ticket`, xác thực WS, **terminal proxy** (`terminal_proxy.py`), WS events |
| C | `WebTerminal` nhiều tab + resize; đo cập nhật trạng thái node **< 1 s** (log timestamp event vs render) |
| D | Task `start_traffic/stop_traffic`; catalog attack endpoint; xác minh traffic nền hiện trong Suricata (http/flow) |
| ✅ | 🎯 Graph realtime + node control panel hoạt động; mở được shell vào node trong trình duyệt |

### Tuần 6 (14–20/12) — Step 6 hoàn tất · Step 7: Attack & Traffic
| Ai | Việc |
|---|---|
| A | Hoàn thiện IDS mirror cho cả 2 scenario; kiểm tra Suricata không thấy traffic sandbox khác |
| B | `ingest_ids_alerts` (cùng D), `GET /alerts`; bắt đầu `scoring_service` |
| C | AttackPanel: output realtime + bảng IDS alert trong Lab page |
| D | `run_attack` (stream output), tinh chỉnh `local.rules` — **mỗi attack phải sinh ≥ 1 alert**; `test_latency.py` (terminal **< 100 ms**) |
| ✅ | 🎯 Bấm Run trên UI → alert Suricata hiện trên UI. **Milestone 3** demo nội bộ |

### Tuần 7 (21–27/12) — Step 8: Scoring · Step 9: Hardening & Testing
| Ai | Việc |
|---|---|
| A | Seccomp `node.json`, AppArmor profile, `test_isolation.sh` hoàn chỉnh (phân tích pcap); RAM idle **< 2.5 GB** |
| B | `submit_flag`, `award_check`, `leaderboard` (Redis ZSET), `run_checks`, WS scoreboard; **nâng `fail_under = 70`** |
| C | Scoreboard realtime, UX nộp flag, test FE; ảnh chụp màn hình cho báo cáo |
| D | Đầy đủ check cho 2 scenario; phát hiện chia sẻ flag; chạy toàn bộ benchmark → `docs/report/data/` |
| ✅ | 🎯 Isolation **PASS**, coverage **≥ 70%**, flag ngẫu nhiên theo sandbox |

> ⚠️ Tuần 7–8 trùng Giáng sinh & Tết Dương lịch: chốt tính năng (**feature freeze**) cuối W7.
> Tuần 8 chỉ sửa lỗi + tài liệu + video.

### Tuần 8 (28/12–03/01) — Step 10: Đóng gói, tài liệu, demo
| Ai | Việc |
|---|---|
| A | Chạy `./setup.sh` trên **VM Ubuntu 22.04 và 24.04 mới cài** (snapshot sạch) → sửa đến khi 1 lệnh chạy được; hoàn thiện `docs/11` |
| B | `scripts/seed.py`; OpenAPI final; User Guide + Admin Manual (phần API) |
| C | Quay & dựng **video 10–15'** theo `docs/report/demo-script.md` |
| D | Hoàn thiện **báo cáo PDF 25–40 trang** theo `docs/report/report-outline.md`; biểu đồ số liệu |
| Cả nhóm | **Tổng duyệt vấn đáp**: mỗi người giải thích code của mình + 1 vùng của người khác. Tag **`v1.0.0`** |

## 4. Nhịp làm việc

| Hoạt động | Khi nào | Nội dung |
|---|---|---|
| Standup async | Hằng ngày 21:00 (Zalo/Discord) | *Hôm qua làm gì · Hôm nay làm gì · Bị chặn bởi gì* (3 dòng) |
| Integration day | Thứ Năm | Merge các nhánh, chạy `./setup.sh` trên VM chung, sửa lỗi tích hợp |
| Weekly sync | Chủ nhật 20:00, 60' | Demo tuần (mỗi người 5'), cập nhật bảng tiến độ, lên việc tuần sau |
| Code review | Mọi PR | ≥ 1 approve (owner hoặc backup), CI xanh |
| Pair session | 2 buổi/tuần | A+B (worker ↔ orchestrator), C+B (WS/terminal), D+A (IDS mirror) |

Quản lý việc: **GitHub Projects** (board: Backlog → This week → In progress → Review → Done),
mỗi dòng trong bảng tuần ở trên = 1 issue (template `.github/ISSUE_TEMPLATE/task.md`), gắn label
`step-N` và `role-X`.

## 5. Phụ thuộc giữa các việc (đường găng)

```mermaid
flowchart LR
  DSL[Topology DSL<br/>đã có] --> NET[A: Network driver W2]
  NET --> ENG[A: Engine provision/teardown W3]
  ENG --> TASK[B: Celery provision W3]
  TASK --> API[B: Sandbox API W3-4]
  API --> UI[C: Lab page W4-5]
  ENG --> MIRROR[A: IDS mirror W5]
  MIRROR --> ATK[D: Attack + alerts W6]
  API --> TERM[B: Terminal proxy W5]
  TERM --> XTERM[C: WebTerminal W5]
  API --> SCORE[B: Scoring W7]
  ATK --> SCORE
  SCORE --> FINAL[Report + Video W8]
```

**Đường găng**: Network driver → Engine → Celery task → Sandbox API. Nếu A trễ ở W2, B và C
vẫn làm tiếp được nhờ: (1) `DockerNetworkDriver` fallback, (2) `MOCK_GRAPH` ở frontend,
(3) các endpoint đã có schema đầy đủ trong OpenAPI.

## 6. Ánh xạ thang điểm → bằng chứng

| Step | Owner | Bằng chứng nộp | Chỉ số đo | Cách đo |
|---|---|---|---|---|
| 1 | B (+C) | `docs/03`–`07`, `docs/api/openapi.yaml`, UML PNG | GV ký duyệt | — |
| 2 | A | `orchestrator/network/`, test privileged | ping 100%, không trùng subnet host | `make test-privileged` |
| 3 | A (+D) | `engine.py`, `topology/`, CLI | 5 node < 30 s (mục tiêu < 15 s); 0 tài nguyên mồ côi | `make bench`, `ip link \| grep -c '^.*c[bv]'` |
| 4 | B | `backend/`, migration | CRUD đủ; p95 < 200 ms | `tests/e2e/test_api_latency.py` |
| 5 | C | `frontend/` | status < 1 s | log WS timestamp vs render |
| 6 | B + C | `terminal_proxy.py`, `WebTerminal.tsx` | keystroke < 100 ms | `tests/e2e/test_latency.py` |
| 7 | D | `images/attacker`, `tasks/attacks.py`, `local.rules` | mỗi attack → alert | ảnh chụp + bảng alert |
| 8 | B (+D) | `scoring_service.py`, `checks.py` | flag random/sandbox; leaderboard tức thì | test + demo |
| 9 | A + D | `deploy/security/`, `test_isolation.sh`, coverage | 0% leak; ≥ 70%; RAM < 2.5 GB | `make isolation`, `make test`, `make bench` |
| 10 | D + C + A | `setup.sh`, PDF, video, repo | 1 lệnh trên Ubuntu sạch | VM snapshot |

**Mục tiêu nhóm: ≥ 8.5/10 → "Pass with Distinction".**

## 7. Definition of Done (áp dụng mọi issue)

1. Code đã merge vào `main` qua PR có review, CI xanh.
2. Có test (unit, hoặc privileged/e2e nếu cần kernel) — không giảm coverage.
3. Tài liệu liên quan trong `docs/` đã cập nhật (API → `make openapi`; DSL → `docs/05`).
4. Không còn `TODO(<role>)` cho phần việc của issue đó.
5. Người làm **giải thích được từng dòng** (quy định học thuật mục 7 của spec).

## 8. Quản lý rủi ro

| # | Rủi ro | Khả năng | Ảnh hưởng | Phòng ngừa / Ứng phó | Owner |
|---|---|---|---|---|---|
| R1 | WSL2 / Docker Desktop không cho thao tác netlink, thiếu module `act_mirred` | Cao | Cao | Mọi người dùng **Ubuntu VM** (VMware/VirtualBox) hoặc cài thật; giữ `DockerNetworkDriver` cho dev FE/BE | A |
| R2 | Docker `FORWARD DROP` + `br_netfilter` chặn traffic trong bridge | Chắc chắn | Cao | Chain `CR-FORWARD` (đã thiết kế, `docs/04` §5) | A |
| R3 | Restart container → netns mới → mất veth | Chắc chắn | TB | `node_action` re-attach interface; test riêng | A |
| R4 | Vượt RAM 2.5 GB (Suricata, attacker) | TB | TB | Rule tự viết, `memcap` nhỏ, `mem_limit` mỗi node; đo từ W4 | D |
| R5 | Provision > 15 s | TB | TB | Pre-pull image, tạo node song song, tắt STP, image Alpine | A |
| R6 | Process trong node khởi động trước khi có interface | Cao | TB | Entrypoint chờ `eth1` (đã làm cho IDS); FRR restart qua `exec` | D |
| R7 | Tích hợp dồn cuối kỳ | TB | Cao | Hợp đồng (DSL + OpenAPI) chốt W1; integration day thứ Năm | A |
| R8 | Thành viên vắng/ốm | TB | TB | Backup owner, PR nhỏ, tài liệu đầy đủ | Cả nhóm |
| R9 | Không giải thích được code khi vấn đáp | TB | **Rất cao** (0 điểm phần đó) | Review chéo, pair, buổi "giải thích code" W8 | Cả nhóm |
| R10 | Nghỉ lễ cuối năm | Cao | TB | Feature freeze cuối W7 | Cả nhóm |
| R11 | Image bên thứ ba đổi tag/hỏng (FRR, OWASP CRS) | Thấp | TB | Pin version, build sớm từ W1 | D |

## 9. Quy định học thuật (nhắc lại spec mục 7)

- Repo **public**, push **liên tục** suốt 8 tuần (không dồn commit cuối kỳ).
- AI (ChatGPT, Copilot, Claude…) **chỉ dùng tra cú pháp & debug**. Skeleton này là khung kiến
  trúc + hợp đồng; toàn bộ phần `TODO(...)` là việc của nhóm. Mỗi người phải giải thích được
  **100%** code, kể cả phần skeleton. Ghi chú rõ trong báo cáo phần nào là khung khởi tạo.
- Code tham khảo từ nguồn ngoài: ghi credit trong comment + báo cáo.
