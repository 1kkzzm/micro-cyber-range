# Hướng dẫn cho D — Security, Attack & Scoring

Nhóm 4, Role D. Tài liệu này là bản hợp nhất duy nhất về D1–D16: mỗi ticket ghi
thiết kế, cách kiểm thử, còn thiếu gì và trạng thái. Bằng chứng chi tiết ở
[report/role-d.md](report/role-d.md) và
[report/role-d-handover.md](report/role-d-handover.md). Yêu cầu gốc ở
[02-project-plan.md](02-project-plan.md) (issue #71–#84, #94, #95).

## Tổng trạng thái (30/11/2026)

**Role D chưa hoàn thành toàn bộ.** Logic của D đã có code và test; phần còn mở
chủ yếu là nghiệm thu trên topology thật đã provision và tích hợp với B (vòng
đời sandbox) và C (gateway/WS). Nhánh `feat/role-d-security-scoring`, đã push;
PR draft [#133](https://github.com/1kkzzm/micro-cyber-range/pull/133).
Working tree hiện còn thay đổi chưa commit (bản sửa từ nhận xét ngoài + tài
liệu này), chưa push.

| Ticket | Trạng thái | Tóm tắt |
|---|---|---|
| D1 | Xong | 10/10 probe image PASS |
| D2 | Một phần | Proxy WAF kiểm được trên listener thử; chưa nghiệm thu đầu-cuối trên scenario 1 đã provision |
| D3 | Một phần | Mirror → EVE kiểm được trong netns riêng; mirror thật trên topology đã provision chưa kiểm được |
| D4 | Một phần | 1 chữ ký (SID 9000006) kiểm được theo ngưỡng; chưa đủ bằng chứng từng chữ ký trên traffic thật |
| D5 | Một phần | Engine + API + test xong; stream thật trên Docker chưa chạy |
| D6 | Xong (mức D) | CLI, REST, worker, autostart đều kiểm được, kể cả trên node thật; traffic qua OSPF thật còn chờ B provision |
| D7 | Một phần | Ingest + Beat + API + UI kiểm được bằng fixture/sensor thật trong netns; luồng live trên topology đã provision chưa kiểm được |
| D8 | Xong | Đủ 6 kind check + `attack_blocked`, test đạt |
| D9 | Xong | Copy file + flag kiểm được trên container thật, mode đã sửa |
| D10 | Một phần | Logic chấm/rate limit/leaderboard kiểm được; đo thời gian tới Award trên sandbox thật chưa có |
| D11 | Một phần | UI + WS + khôi phục sau mất kết nối kiểm được bằng Chromium; scoreboard live qua gateway C chưa kiểm được |
| D12 | Một phần | Panel + bảng alert + lọc WS theo role kiểm được; UAT Chromium với sensor/worker live chưa có |
| D13 | Một phần | Firewall có chọn lọc PASS trên r3 thật (driver docker); phần mirror IDS + mở terminal qua C chưa xong |
| D14 | Một phần | Có dữ liệu benchmark, biểu đồ, bảng UAT; UAT-01/03/05/08 chưa nghiệm thu |
| D15 | Một phần | Campaign + chain + Beat config xong; chạy chain/Beat thật chưa kiểm được |
| D16 | Một phần | sqlmap đã gắn; image Metasploit đã build nhưng chưa gắn vào scenario, cần cả nhóm đồng ý |

Kết quả kiểm thử mới nhất trên máy lab (30/11): backend **205 passed**,
coverage **85.30%** (ngưỡng repo 70%); orchestrator **74 passed, 3 privileged
deselected**; ruff check + format sạch. Frontend build/Vitest chưa chạy lại
sau các sửa frontend gần nhất (không có node_modules, npm offline).

## Hệ thống và đường đi của dữ liệu

Giảng viên khai báo bài thực hành bằng YAML, mỗi sinh viên có một sandbox.
Flag, điểm và alert đều gắn theo sandbox vì một scenario sinh nhiều instance.

| Tầng | Vị trí | Luồng liên quan đến D |
|---|---|---|
| Trình duyệt/gateway | `frontend/src/pages/`, `deploy/nginx/` | React gọi REST lấy challenge, alert, bảng điểm; realtime qua WebSocket |
| API/lưu trữ | `backend/app/api/routes/`, `models/`, `services/` | FastAPI kiểm quyền, service xử lý nghiệp vụ, PostgreSQL lưu scenario, sandbox, kết quả |
| Tác vụ nền | `backend/app/workers/tasks/`, `services/event_bus.py` | Celery + Redis. Worker đọc trạng thái node/log IDS, ghi kết quả, phát sự kiện |
| Mạng bài thực hành | `orchestrator/orchestrator/`, `images/`, `topologies/` | Engine đọc topology, tạo node, nối interface. WAF trên đường HTTP, IDS nhận bản sao traffic, alert Suricata ra `eve.json` |

Scoring: flag = `CR{hex(HMAC_SHA256(FLAG_SECRET, "<sandbox_id>:<challenge_key>"))[:32]}`,
xác định theo sandbox, không lưu trong DB. Bảng `Award` là nguồn điểm chính
thức, unique `(sandbox_id, challenge_id)`, chỉ cộng lần đầu. Không có điểm âm.
Nộp sai giới hạn 10 lượt/phút/sandbox (lượt 11 trả 429) và ghi audit; nộp flag
của sandbox khác ghi audit `integrity.flag_shared`. Check chạy theo Beat
`run_checks_all` mỗi 15 giây; mọi spec trong `[check, *hidden_checks]` phải
đạt trong cùng một lượt; đã cộng điểm thì không chấm lại, không thu hồi.

Scenario 01 (WAF & SQLi, 600 điểm): `sqli-flag` 200, `waf-blocks-sqli` 300,
`legit-traffic-ok` 100. Lưu ý: `legit-traffic-ok` đạt ngay ở baseline nên sinh
viên không làm gì cũng có 300/600. Scenario 02 (OSPF & IDS, 650 điểm, 7 node):
`ospf-converged` 200, `ospf-r3-neighbors` 100, `block-attacker-ssh` 200 (có
hidden check `port_open` h1→srv1:22), `srv1-flag` 150. r3 ban đầu không có cấu
hình OSPF (sinh viên tự làm trong `configs/r3/frr.conf`).

## Chạy bản đã triển khai

Tại thư mục gốc, cần Docker Compose và `CR_FLAG_SECRET`, `CR_JWT_SECRET`
trong `.env`. Build lại sau khi sửa backend hoặc frontend:

```bash
docker compose -f docker-compose.scoring.yml up -d --build --wait
curl -fsS http://localhost:18081/api/v1/health/ready
docker compose -f docker-compose.scoring.yml exec -T api python - < scripts/smoke_scoring.py
```

Hai dòng PASS xác nhận luồng chấm điểm và đọc alert. Smoke test tạo scenario,
hai sinh viên, hai sandbox trong DB riêng; in username và sandbox ID ở dòng
cuối để đăng nhập ở http://localhost:18082 (`/labs/<sandbox-id>` xem challenge
và alert, `/scoreboard` xem điểm). Swagger ở http://localhost:18081/docs.
Log: `docker compose -f docker-compose.scoring.yml logs --tail 80 api`.
Dừng: `docker compose -f docker-compose.scoring.yml down` (volume PostgreSQL
giữ dữ liệu). Readiness của stack scoring trả `db=ok`, `redis=ok`,
`docker=not_required`.

Lệnh kiểm thử chính:

```bash
cd backend && uv run pytest -q                    # toàn bộ backend
cd orchestrator && uv run pytest -q -m "not privileged"
uv run ruff check backend orchestrator scripts && uv run ruff format --check backend orchestrator scripts
```

---

## D1 — Build & kiểm thử image (issue #71)

- **Thiết kế.** 8 image: host, server, attacker, traffic, webapp, waf, ids,
  router (`images/`). Script kiểm tra `scripts/verify_images_d1.sh`: chạy mỗi
  image bằng `docker run --rm --network none --entrypoint "" <image> <probe>`
  (bắt buộc `--entrypoint ""` vì entrypoint của ids/server sẽ nuốt lệnh probe
  hoặc chạy service nền rồi treo).
- **Kiểm thử.** 10 probe / 8 image, kết quả 29/11: **10/10 PASS, exit 0**.
  Ba bẫy đã xử lý trong script: host chỉ có openssh-client nên probe `ssh -V`
  (không có `sshd`); `vtysh` không có `--version`, probe bằng `vtysh --help`;
  `hydra -h` thoát khác 0 nên probe bằng `hydra -h | grep -q "Hydra v"`.
  Image `cyberrange/waf:latest` (162 MB) đã build bằng
  `./images/build-all.sh waf`.
- **Còn thiếu.** Không có gì ở mức ticket. Khi đổi image, chạy lại script.
- **Trạng thái: Xong.**

## D2 — WAF image + Scenario 1 đầu-cuối (issue #72)

- **Thiết kế.** WAF ModSecurity/CRS (`images/waf`), cấu hình
  `waf-default.conf` của scenario 1. Challenge `waf-blocks-sqli` (300 điểm):
  attacker curl payload UNION, kỳ vọng HTTP `^403$`. WAF khởi động ở chế độ
  DetectionOnly.
- **Kiểm thử.** Đã sửa base image CRS (tag cũ không tồn tại), ghim digest,
  entrypoint chạy cổng 8080. `nginx -t` nạp 864 rule local. Trên listener thử
  độc lập: HTTP bình thường trả 200, marker vô hại khớp rule riêng trả 403.
  Copy nguyên `waf-default.conf` của scenario 1 vào image, `nginx -t` và
  reload đạt; GET /health qua WAF trả đúng marker upstream.
  Lưu ý: `nginx -t` chỉ kiểm tra cấu hình, phải kiểm nội dung marker từ
  upstream qua WAF.
- **Còn thiếu.** Chưa nghiệm thu đường proxy của scenario 1 trên topology đã
  provision (cần B). Config scenario vẫn khai báo listener 80 trong khi
  entrypoint chạy 8080 — đối chiếu lại trước khi nghiệm thu.
- **Trạng thái: Một phần.**

## D3 — IDS: Suricata image + mirror traffic bằng `tc mirred` (issue #73)

- **Thiết kế.** Suricata 7.0.8 (`images/ids`), 6 rule trong repo. Driver
  linux-bridge tạo bridge, gắn filter ingress `tc mirred` từ veth host của
  segment được monitor sang eth1 của node IDS. Interface của IDS không gắn
  vào bridge nào (chỉ nhận bản sao, không gửi ngược vào segment).
  `engine.py` chọn host veth của các segment được monitor.
- **Kiểm thử.** Trong network namespace riêng: tạo 2 cặp veth, gắn filter
  ingress matchall với `tc mirred`, chạy entrypoint thật của image IDS trên
  eth1, gửi 1 Ethernet frame chứa ICMP echo request; Suricata chạy AF_PACKET
  và ghi alert vào `/var/log/suricata/eve.json` với `in_iface=eth1`,
  đúng src/dst IP. `suricata -T` đạt, nạp đủ 6 rule. Một echo request qua
  mirror cũng đã tạo EVE trên eth1 trong phép thử D7.
- **Còn thiếu.** Chưa kiểm mirror thật trên topology đã provision (cần
  linux-bridge + quyền root). **Giới hạn đã chứng minh 30/11: driver
  linux-bridge không chạy được trên WSL + Docker Desktop.** Container chạy
  trong VM riêng của Docker Desktop nên `State.Pid` mà Docker báo không tồn
  tại trong `/proc` của WSL (đã kiểm: container `sleep infinity` đang chạy
  nhưng `/proc/<pid>` không có) — `pyroute2` báo `NetlinkError (3, 'No such
  process')` dù container không hề thoát. Muốn nghiệm thu mirror thật phải
  chạy trên máy Ubuntu có Docker daemon native, hoặc trong worker container
  có host netns. Lệnh trên máy native:
  `cd backend && CR_NETWORK_DRIVER=linux-bridge uv run python ../scripts/e2e_d13.py`.
  Driver docker không có mirror và từ chối node IDS.
- **Trạng thái: Một phần.**

## D4 — Suricata rules: mỗi attack sinh ≥ 1 alert, kèm bằng chứng (issue #74)

- **Thiết kế.** Rule local trong image IDS (`local.rules`), gồm SID 9000006
  "CR - Elevated ICMP echo request rate" (rev 2): đếm echo request theo nguồn.
- **Kiểm thử.** Suricata đọc 2 PCAP tổng hợp ngoại tuyến, cùng nguồn
  192.0.2.1, 19 echo request đầu cách nhau 100 ms; file thứ hai thêm request
  thứ 20. Kết quả: 19 gói → 0 alert, 20 gói → đúng 1 alert SID 9000006.
  Chạy lại sau khi build lại image từ `local.rules`: dưới ngưỡng trả rỗng,
  tại ngưỡng trả đúng 1 bản ghi với tên mới và rev 2. PCAP mẫu:
  `tests/fixtures/ids/icmp-{below,at}-threshold.pcap`.
- **Còn thiếu.** Chưa có bằng chứng từng chữ ký yêu cầu khớp traffic thật
  (UAT-05 còn mở, gồm SID 9000002 + output trên UI).
- **Trạng thái: Một phần.**

## D5 — Attack engine: `run_attack` + API catalog/run/runs (issue #75)

- **Thiết kế.** `backend/app/workers/tasks/attacks.py::run_attack`: load
  AttackRun QUEUED (khóa hàng), sandbox phải RUNNING, attack phải có trong
  `topo.attacks`; gộp args YAML với `args_override` của giảng viên qua
  `resolve_attack_args` — chặn key lạ và chặn đổi `target`/`url`.
  `DockerRuntime.exec_stream`
  (`orchestrator/orchestrator/runtime/docker_runtime.py`) stream output thật
  qua Docker API: `exec_create` bọc lệnh bằng `timeout`, `exec_start`
  (stream), decode UTF-8 từng phần, giữ transcript tối đa 64 KB, lấy exit
  code bằng `exec_inspect` (không suy từ output). Worker kiểm tra label
  container thuộc đúng sandbox (`LABEL_SANDBOX`/`LABEL_MANAGED`); lỗi khởi
  tạo Docker/exec đều ghi FAILED (không kẹt RUNNING); publish
  `attack.started` / `attack.output` (từng dòng, tối đa 200 dòng) /
  `attack.finished` qua Redis. Lỗi Redis không làm hỏng lần chạy.
  API `backend/app/api/routes/attacks.py`: `GET /attacks` (catalog, chỉ
  staff), `POST /attacks/{key}/run` (202; sandbox chưa chạy 409, attack
  không có 404, override sai 422, đã có attack chờ/chạy 409, lỗi queue 503
  và ghi FAILED).
- **Kiểm thử.** `backend/tests/test_attack_engine.py`: run thành công/thất
  bại, args_override, chặn đổi đích, lỗi khởi tạo runtime ghi FAILED, output
  publish trước khi exec trả về (dùng fake stream cắt khúc), campaign tạo đủ
  run, API 403/404/409/202. Thuộc bộ 205 test backend đã pass.
  Chưa chạy stream thật trên Docker (test dùng runtime mock).
- **Còn thiếu.** Chạy thử `exec_stream` thật trên container (timeout, output
  lớn, Redis/Celery tích hợp). Hệ thống không ép thứ tự attack-trước-defense:
  sinh viên làm cả hai trong sandbox của mình.
- **Trạng thái: Một phần.**

## D6 — Traffic generator: start/stop/autostart + profile DNS (issue #76)

- **Thiết kế.** Generator `images/traffic/traffic_gen.py` (dùng chung cho
  image traffic và image host): profile HTTP, DNS, ICMP, mixed, SSH.
  Profile DNS chọn 1 trong 3 tên nội bộ dưới miền lab, gửi truy vấn A, ghi
  mã trạng thái và câu trả lời. Profile mixed chấp nhận IP/hostname/URL gốc
  HTTP(S). Điều khiển theo tên qua Unix socket trong namespace của node:
  start cùng tên giữ 1 tiến trình, stop profile đã dừng vẫn thành công.
  Worker `start_traffic`/`stop_traffic` đọc profile từ scenario của sandbox
  RUNNING, gọi generator với argv cố định, giới hạn 2 lượt/giây cho traffic
  nền. Autostart nằm trong `Orchestrator.provision`: profile nào có
  `autostart: true` được khởi động sau khi nối mạng, áp route và dựng mirror.
  API: `POST /sandboxes/{id}/traffic/{profile}/start|stop` (202, chỉ staff),
  trạng thái xem ở `GET /sandboxes/{id}/attack-runs`.
- **Kiểm thử.** CLI: DNS trên loopback trả NOERROR với A 192.0.2.5; sau
  SIGTERM số truy vấn giữ nguyên trong 2 giây; mixed 2 lượt/s: HTTP 200, DNS
  NOERROR, ping có phản hồi; SSH đọc banner, trả `ready`. Điều khiển trong
  node (image build từ source, network none, rootfs chỉ đọc): start trùng tên
  và stop lặp đều đúng số tiến trình. REST: 403 với student, 404 với profile
  thiếu, 202 với profile hợp lệ, trạng thái succeeded sau worker; gửi lại
  cùng ID không gọi generator lần hai. Trên node h1 thật (stack đầy đủ, worker
  Celery thật): start → đúng 1 generator ICMP, stop → 0. Autostart: test qua
  `provision` với runtime giả xác nhận h1 nhận đúng 1 lệnh khi bật, 0 lệnh
  khi tắt; profile ICMP của h1 cũng tự khởi động trong UAT r3.
- **Còn thiếu.** Traffic qua OSPF thật (h1→srv1) chưa thử; nghiệm thu đầy đủ
  trên provisioning của B còn mở.
- **Trạng thái: Xong (mức D).**

## D7 — Thu thập alert: `ingest_ids_alerts` + `GET /alerts` + event `ids.alert` (issue #77)

- **Thiết kế.** Worker `ingest_ids_alerts` (Beat, mỗi 5 giây trong phép thử
  ghép): tìm node IDS trong sandbox RUNNING, đọc `/var/log/suricata/eve.json`
  qua Docker exec theo inode/offset; mỗi INSERT dùng savepoint nên dòng lỗi
  (vd: severity vượt INTEGER) bị bỏ qua mà batch vẫn chạy tiếp; ghi
  PostgreSQL trước, lưu offset sau khi commit, rồi mới phát thông báo (lỗi
  Redis chỉ log, không rollback alert đã ghi); ID ổn định chống ghi trùng.
  API `GET /alerts` phân trang theo sandbox, kiểm quyền (sinh viên sandbox
  khác nhận 403). Event `ids.alert` phát qua Redis cho LabPage.
  LabPage refetch alerts khi WS reconnect và khi nhận `ids.alert`; bảng alert
  hiển thị signature, SID, severity, src/dst IP, proto, thời gian.
- **Kiểm thử.** Fixture EVE có dòng hỏng, flow và alert: đọc lại kể cả sau
  khi bỏ cursor vẫn chỉ có 1 alert. Smoke test: dòng lỗi trước alert hợp lệ
  → API trả đúng 1 alert hợp lệ. Suricata thật trong netns: 1 ICMP
  echo request/reply → EVE SID 9901051, worker đọc qua Docker SDK ghi 1
  alert, đọc lại ghi 0; API qua nginx trả 200, hiển thị đúng SID. Beat thật
  với EVE fixture SID 9901060: worker ghi 1 alert trong 0,44 giây, sau 6
  giây vẫn chỉ 1 alert. Ghép C4: mirror → EVE SID 9901171 → Beat → PostgreSQL
  → Chromium hiển thị đúng 1 dòng alert với 2 IP.
- **Còn thiếu.** Luồng live EVE → DB → browser trên topology đã provision
  (cần mirror thật, xem D3); stress rotation/concurrency của file EVE.
- **Trạng thái: Một phần.**

## D8 — Checks: `plan_check` cho mọi CheckKind + test (issue #78)

- **Thiết kế.** `backend/app/services/checks.py`: `plan_check` lập kế hoạch
  cho các kind ping, ping_blocked, port_open, port_closed, command,
  file_contains và `attack_blocked`. `evaluate()` chấm theo exit code +
  regex. Kind `attack_blocked`
  (`orchestrator/orchestrator/topology/schema.py`, `CheckSpec.forbidden_regex`):
  probe tấn công chạy trên node attacker; chỉ đạt khi bị chặn VÀ output
  không chứa `forbidden_regex` (vd: `CR\{`); `forbidden_regex` áp dụng cho
  mọi kind nếu khai báo. Exit code -1/124/125/126/127/137 (lỗi/timeout/bị
  kill) không được tính là đạt — lệnh lỗi không thể cộng điểm phòng thủ.
  Worker `run_checks`: check lỗi cấu hình fail riêng từng cái, không làm hỏng
  cả lượt chấm.
- **Kiểm thử.** Unit test mã thoát, regex, nội dung file; test
  `attack_blocked` + `forbidden_regex`; test tham số hóa 6 exit code lỗi
  không được cộng điểm. Test `test_defensive_checks.py` đạt trong bộ 205.
  Chấm firewall có chọn lọc kiểm bằng test với YAML thật: chặn cả 2 nguồn →
  0 điểm; chỉ chặn nguồn cần chặn → 200 điểm.
- **Còn thiếu.** Chạy mọi probe trên lab thật (một phần đã có qua UAT r3,
  xem D13).
- **Trạng thái: Xong.**

## D9 — Inject flag + copy file an toàn (issue #79)

- **Thiết kế.** `Orchestrator._copy_files_and_flags` (engine) + Docker
  `put_archive`: copy asset theo thư mục scenario, resolve đường dẫn rồi
  kiểm tra (từ chối đường dẫn tuyệt đối, thoát thư mục, symlink ra ngoài),
  kiểm mode, inject flag theo mapping được truyền vào. Flag theo sandbox
  (HMAC, xem mục Hệ thống). Flag mới cấp có mode **0644** — bản cũ 0640 làm
  user `web` (webapp) và `ops` (server) không đọc được, đã sửa và cập nhật
  kỳ vọng hồi quy. Sandbox tạo bằng bản cũ cần cấp lại file hoặc tạo lại.
- **Kiểm thử.** Trên 2 container host thật (network none), 2 sandbox ID
  riêng: asset đọc lại đúng nội dung, mode 0600; flag mode 0640 (bản thử
  cũ) / 0644 (bản mới, web và ops đọc đúng nội dung fixture); verifier chấp
  nhận flag của chính sandbox, từ chối cùng giá trị với ID sandbox khác.
  Kiểm tra bằng `stat -c '%a' /app/data/flag.txt` (webapp) hoặc
  `/home/ops/flag.txt` (server).
- **Còn thiếu.** Worker provisioning của B chưa tham gia bước copy (engine
  gọi trực tiếp trong phép thử).
- **Trạng thái: Xong.**

## D10 — Scoring: `submit_flag`, `award_check`, `run_checks`, leaderboard (issue #80)

- **Thiết kế.** Nộp flag: kiểm HMAC theo sandbox, rate limit 10 lượt/phút
  (lượt 11 trả 429), lưu digest, audit flag chéo. `award_check`: cộng điểm
  một lần theo `Award` unique `(sandbox_id, challenge_id)`. `run_checks`
  (Beat 15 giây): chạy mọi spec trong `[check, *hidden_checks]`, phải đạt
  hết trong cùng một lượt; đã cộng thì không chấm lại. Chấm tay:
  `POST /sandboxes/{id}/grade` (staff, body `{"challenge_key": "<key>"}`),
  chấm lại trả `already_solved=true`, `points_awarded=0`; audit ghi người
  chấm, sandbox, challenge, điểm trong cùng giao dịch với award.
  Leaderboard: điểm DESC, `last_award_at` ASC, user_id. API danh sách
  challenge trả kết quả gần nhất của từng challenge (xếp theo `checked_at`,
  `id`). Thông báo lỗi không rollback điểm đã commit (xem D7/D8).
- **Kiểm thử.** 2 request đúng đồng thời cộng tổng 50 điểm, DB ghi 1 award,
  10 submission được tiếp nhận, lần 11 trả 429; leaderboard và audit đã
  kiểm. Chấm tay: student 403, challenge thiếu 404, giảng viên cộng 30 điểm,
  gửi lại cộng 0, đúng 1 sự kiện. Test dùng runtime giả + SQLite; chấm lại
  không cộng điểm lần hai.
- **Còn thiếu.** Đo thời gian từ lúc worker chạy tới lúc Award ghi trên
  sandbox thật đã provision; test đồng thời trên PostgreSQL/Redis thật.
- **Trạng thái: Một phần.**

## D11 — UI: Challenges + nộp flag + Scoreboard realtime (issue #81)

- **Thiết kế.** Trang Lab: mô tả + gợi ý theo scenario, form nộp flag (khóa
  khi đang gửi hoặc flag chỉ có khoảng trắng, trim trước khi gửi), hiển thị
  "đã cộng điểm" khi API báo `already_solved`. Scoreboard đăng ký
  `score.updated` qua WS; khi WS mở/kết nối lại, trang tự lấy snapshot điểm
  mới từ REST (không cần award mới). LabPage dùng sandbox ID làm React key
  nên mỗi sandbox có form, log sự kiện và tab terminal riêng. Khi nhận
  `check.result` hoặc WS mở lại, Lab gọi lại API challenges của sandbox đang
  mở.
- **Kiểm thử.** Chromium headless qua nginx (stack scoring): đăng nhập bằng
  form, mở Lab có 1 challenge flag 35 điểm + 1 alert mẫu; nộp sai hiện "Sai
  flag"; nộp đúng hiện "Chính xác! +35", ô nộp đóng; Scoreboard hiện đúng 1
  challenge, 35 điểm. Test component: flag rỗng bị chặn, gợi ý mở được (11
  test). Test WS scoreboard (`test_scoreboard_ws.py`): phát `score.updated`
  qua event_bus, frame về đúng loại sự kiện, user_id, 200 điểm (Redis giả,
  vé fixture). Test khôi phục sau mất kết nối trên bản đã merge: ngắt proxy
  giữa chừng, nộp flag qua API (35 điểm), khôi phục đường truyền — trang tự
  hiện 1 challenge, 35 điểm, không reload trang. Vé dùng lại bị đóng 4401.
- **Còn thiếu.** Scoreboard live qua gateway/nginx của C với vé thật trên
  trình duyệt (test WS hiện dùng client Python thẳng API).
- **Trạng thái: Một phần.**

## D12 — UI: Red Team panel (output realtime) + bảng IDS alert (issue #82)

- **Thiết kế.** Panel giảng viên (`frontend/src/pages/instructor/AttackPanel.tsx`):
  lịch sử lượt chạy, output nhận qua event `attack.output`, run đang
  queued/running tự mở. Bảng alert trên trang Lab (xem D7). WebSocket:
  `backend/app/api/ws/routes.py` — kết nối của student (role STUDENT) không
  nhận event `attack.*`/`campaign.*`, vẫn nhận `ids.alert` và `check.result`;
  staff nhận đủ.
- **Kiểm thử.** Test `test_attack_output_is_staff_only`: student nhận đúng
  2/4 event (`ids.alert`, `check.result`), staff nhận đủ 4. Test component:
  LabPage yêu cầu refetch alerts khi nhận `ids.alert` (polling 5 giây vẫn
  đồng bộ sau khi mất kết nối); refetch alerts khi WS reconnect (test
  `labNavigation.test.tsx`). Ghép C4: Chromium nhận alert từ sensor thật qua
  mirror và điểm do worker chấm trong cùng lượt thử.
- **Còn thiếu.** UAT Chromium đầy đủ với sensor live + worker live; bảng
  alert và output từng kịch bản chưa nghiệm thu hết trên bản tích hợp cuối.
- **Trạng thái: Một phần.**

## D13 — Phát hiện chia sẻ flag + check ẩn 'chặn có chọn lọc' cho scenario 2 (issue #83)

- **Thiết kế.** Nộp flag của sandbox khác: `correct=false`, ghi audit
  `integrity.flag_shared`. Challenge `block-attacker-ssh` (200 điểm) có
  hidden check `port_open` h1→srv1:22: worker yêu cầu cả check hiện và check
  ẩn đạt trong cùng lượt chấm; API challenge chỉ hiển thị kết quả chung.
  Scenario import theo bản cũ vẫn dùng spec đã lưu — cần cập nhật scenario
  để áp dụng tiêu chí mới.
- **Kiểm thử.** Test với YAML thật + runtime giả + SQLite: chặn cả 2 nguồn
  → 0 điểm; chỉ chặn nguồn cần chặn → 200 điểm. Trên server thật (Docker
  network internal): chặn cả 2 client → passed=false, 0 điểm; cho h1 qua →
  passed=true, 200 điểm. Trên 3 router FRR thật của scenario 2 (lab D13):
  r3 chưa chạy OSPF → cả 3 check trượt, 0 award; r3 đủ 2 neighbor Full, 2
  client tới được TCP/22 → check kết nối 200 + neighbor 100, firewall vẫn
  trượt; chặn cả 2 → 0; cho h1 qua → firewall 200, chấm lại không thêm
  award, tổng 500 điểm. Thời gian từ lúc gửi cấu hình tới lúc đọc lại điểm:
  10,35 giây (1 lần đo).
- **UAT bằng script `scripts/e2e_d13.py`** (chạy từ `backend`,
  `uv run python ../scripts/e2e_d13.py`): provision scenario 02 thật bằng
  `Orchestrator` (không qua Celery của B — `provision_sandbox` vẫn
  `NotImplementedError`), cấu hình OSPF trên r3, chờ neighbor Full, ping
  h1→srv1, chạy check `block-attacker-ssh` trước/sau firewall, áp nftables
  trên r3, chạy lại check + check ẩn, rồi teardown. Mặc định dùng driver
  docker vì máy lab không có sudo cho linux-bridge; bản sao topology ở
  `/tmp/scenario-02-noids` (bỏ node ids + monitoring, chỉ phục vụ kiểm thử,
  không commit). Kết quả 30/11: **PASS** — OSPF 2 neighbor Full, ping
  h1→srv1 OK, trước firewall check FAIL đúng kỳ vọng, sau firewall attacker
  bị chặn, h1 vẫn vào được srv1:22, ping vẫn OK.
- **Còn thiếu.** Phần mirror IDS của UAT (xem D3); mở terminal từ giao diện
  của bản ghép (cần C); `provision_sandbox` của B để có Sandbox RUNNING
  trong DB và ghi Award thật.
- **Trạng thái: Một phần.**

## D14 — Tổng hợp benchmark & UAT → `docs/report/data` + biểu đồ (issue #84)

- **Thiết kế.** Dữ liệu ở `docs/report/data/` (CSV + PNG), bảng UAT-01..10
  theo [09-testing-benchmarks.md](09-testing-benchmarks.md). Tài liệu này +
  `report/role-d.md` là nơi ghi kết quả; `report/role-d-handover.md` ghi các
  sửa đổi từ nhận xét ngoài.
- **Kiểm thử / số liệu đã có.** Scoreboard qua nginx (500 GET, 1 client):
  p50 9,20 ms, p95 12,94 ms, p99 17,01 ms, tối đa 30,14 ms
  (`data/scoreboard_latency.csv`, `.png`). Số liệu A/C bàn giao: dựng mạng
  0,35 s (nền tảng tắt) / 0,83 s (trong worker có hardening); RAM 491 ± 8 MB
  (5 node idle + 6 service); terminal p95 ~5–7 ms; event WS p95 ~3–5 ms;
  REST p95 thấp nhất 13,23 ms (`/auth/me`), cao nhất 34,46 ms
  (`/health/ready`), 0 lỗi. CI local trên f954db6: `uv sync` đạt, ruff đạt,
  orchestrator 73 test, backend 46 test (coverage 81%), OpenAPI export chênh
  51 dòng JSON / 37 dòng YAML so với file đã lưu (đã đồng bộ lại sau đó:
  sinh lại JSON/YAML + kiểu TypeScript, 37 đường dẫn, 46 operation, SHA
  trùng khớp). Sau merge a943189 + sửa local: backend 194–195 test,
  coverage ~85,5%; frontend build + 49 test đạt; ESLint, TypeScript, kiểm tra
  Compose đạt.
- **Bảng UAT.** UAT-01 chưa nghiệm thu (cần Ubuntu sạch, đăng nhập admin ở
  8080). UAT-02: validate + preview đạt qua API (7 thiết bị, 5 mạng, 12
  cạnh), import trả 501. UAT-03 chưa nghiệm thu. UAT-04 đạt qua engine +
  chấm trực tiếp (10,35 giây), còn luồng sinh viên. UAT-05 chưa nghiệm thu
  (thiếu SID 9000002 + output trên UI). UAT-06 đạt qua worker với rule trên
  r3. UAT-07 đạt qua API (flag chéo bị audit). UAT-08 chưa nghiệm thu (chưa
  đo tài nguyên sau Destroy). UAT-09 một phần (API alerts/challenges của
  sandbox khác trả 403; endpoint chi tiết sandbox còn stub). UAT-10 đạt qua
  WS trên nhánh C (vé hợp lệ, `student_access=false` trên srv1, close 4403).
- **Còn thiếu.** Hoàn tất UAT-01/03/05/08 trên bản tích hợp cuối; import
  scenario (trả 501, thuộc B).
- **Trạng thái: Một phần.**

## D15 — Chiến dịch tấn công tự động theo lịch + check `attack_blocked` xác minh phòng thủ (issue #94)

- **Thiết kế.** `run_campaign(sandbox_id, attack_keys=None)`:
  tạo 1 AttackRun QUEUED cho mỗi attack trong topology (đúng thứ tự YAML),
  rồi enqueue tuần tự bằng Celery `chain` với immutable signature
  (`.si()` — kết quả task trước không thành đối số task sau); chỉ 1
  attack/campaign đang chạy trên 1 sandbox (kiểm tra có hàng chờ/đang chạy
  thì từ chối, API và worker đều chặn); enqueue lỗi thì tất cả run QUEUED
  ghi FAILED; publish `campaign.started` chỉ khi enqueue thành công.
  `run_campaign_all` (Beat) quét sandbox RUNNING. Beat đã đăng ký
  `run-campaigns` trong `backend/app/workers/celery_app.py`, **mặc định TẮT**:
  `campaign_enabled: bool = False` trong `backend/app/core/config.py`
  (`CR_CAMPAIGN_ENABLED=1` để bật, `CR_CAMPAIGN_INTERVAL_SECONDS` mặc định
  3600). Campaign không tự cộng/trừ điểm — điểm phòng thủ do `run_checks`
  chấm sau đó, dùng check kind `attack_blocked` (xem D8).
  `POST /sandboxes/{id}/campaign/run`: giảng viên kích hoạt thủ công cho 1
  sandbox (202, `JobAccepted`).
- **Kiểm thử.** Test campaign tạo đủ 3 run scenario 2 theo thứ tự YAML,
  gọi chain 1 lần, gọi lại trả rỗng (đã có run đang chờ). Thuộc bộ 205 test
  backend. Chưa chạy chain/Beat thật trên Celery.
- **Còn thiếu.** Chạy thử chain Celery + Beat thật; nghiệm thu defensive
  check sau campaign trên lab thật.
- **Trạng thái: Một phần.**

## D16 — Exploit payload thật: module Metasploit hoặc Atomic Red Team (issue #95)

- **Thiết kế.** Payload thật hiện có: nmap, hydra, hping3, sqli_probe,
  sqlmap. `images/attacker/scripts/sqlmap_sqli.sh`: quét SQLi thật bằng
  sqlmap (có sẵn trong image attacker), `--batch`, `--level`/`--risk` mặc
  định 1, log kết luận vulnerable / not vulnerable; exit 0 khi quét xong
  (dù có hay không có lỗ hổng) để phân biệt "chạy xong" với "lỗi thực thi".
  Attack `sqli-sqlmap` (timeout 300s, MITRE T1190) đã gắn vào
  `topologies/scenario-01-waf-sqli/topology.yaml`
  (url `http://10.10.1.10/products?id=2`).
  Image Metasploit riêng `images/attacker-msf/`: Dockerfile
  `FROM metasploitframework/metasploit-framework:latest` + script
  `msf_ssh_login.sh` (`auxiliary/scanner/ssh/ssh_login`, wordlist của lab,
  cần `timeout_seconds >= 600`) + `scripts/_lib.sh`, `scripts/wordlist.txt`,
  `README.md`. Đã thêm `attacker-msf` vào `images/build-all.sh`.
- **Kiểm thử.** Image gốc nặng **3.61 GB** (đo 29/11 — lớn hơn ước tính
  1.5 GB cũ). Đã build xong `cyberrange/attacker-msf:latest`; kiểm chứng:
  `/opt/attacks/` có đủ 3 file, `msfconsole --version` ra **Framework
  Version: 6.5.13-dev**. Lưu ý: `msfconsole` KHÔNG có trong PATH của image
  gốc (nằm ở `/usr/src/metasploit-framework/msfconsole`) — script dùng
  đường dẫn đầy đủ, có fallback `command -v msfconsole`.
- **Còn thiếu.** Chưa gắn attack msf vào scenario 02: node attacker mặc
  định không có msfconsole; thêm node thứ 8 sẽ phá test `node_count == 7`
  trong `backend/tests/test_scenarios.py` (và UAT-02). README ghi 2 cách gắn
  (thêm node `attacker-msf`, hoặc biến thể topology đổi image node attacker)
  — cần cả nhóm đồng ý trước khi đổi. Chưa nghiệm thu module msf trong lab
  cô lập.
- **Trạng thái: Một phần.**

---

## Bẫy kỹ thuật đã gặp (ghi để lần sau khỏi mất giờ)

1. **r3 OSPF point-to-point.** r1/r2 dùng `ip ospf network point-to-point`
   trên các link /30; r3 để broadcast mặc định thì neighbor vẫn Full nhưng
   SPF không cài route 10.20.2.0/24 (LSDB đủ LSA, stub link của r3 cũng có,
   nhưng backlink p2p↔transit không khớp nên r3 không vào cây SPF). Học viên
   làm đúng TODO cũ (chỉ router-id + network + passive eth3) sẽ bị kẹt,
   challenge `ospf-converged` FAIL. Đã bổ sung vào
   `topologies/scenario-02-ospf-ids/configs/r3/frr.conf`: eth1/eth2 phải
   `ip ospf network point-to-point`. Sau khi sửa, r1 học được
   `10.20.2.0/24 via 10.0.13.2 proto ospf`, ping h1→srv1 0% loss.
2. **`vtysh -c` chạy từng lệnh trong session riêng.** Lệnh config-mode
   (`router ospf`, `network ...`) phải gom vào MỘT lần gọi vtysh với nhiều
   `-c`, không gọi lẻ từng lệnh. Cảnh báo deprecation `passive-interface`
   trong FRR 10.2 vô hại.
3. **Driver linux-bridge không chạy được trên WSL + Docker Desktop** (xem
   D3): PID container không tồn tại trong `/proc` của WSL. Thông báo lỗi đã
   sửa 30/11: `attach()` kiểm tra `/proc/<pid>` trước và báo rõ cả hai khả
   năng (container đã thoát, hoặc Docker chạy trong VM khác) thay vì khẳng
   định container đã thoát. Chỉ dùng linux-bridge trên máy có Docker daemon
   native.
4. **Driver docker từ chối node IDS** (interface thụ động không gắn segment)
   và không cho 2 sandbox cùng topology chạy song song (subnet trùng nhau).
   UAT dùng bản sao topology ở `/tmp/scenario-02-noids`, không commit.
5. **Teardown có thể race.** Sau teardown lỗi, dọn tay container/network
   còn sót tên `cb<sid>*`.
6. **Hydra sau firewall bị `exec` cắt ở 30 s (exit 137)** vì mỗi lần thử SSH
   chờ connect timeout — đúng hành vi khi cổng 22 đã bị chặn, không phải lỗi.
7. **Khi thay đổi route hoặc schema**, chạy
   `uv run python scripts/export_openapi.py` từ gốc repo rồi
   `npm run gen:api` trong frontend; commit cả `docs/api/openapi.json`,
   `docs/api/openapi.yaml` và `frontend/src/api/schema.d.ts` cùng mã nguồn.

## Phụ thuộc chéo (ai chặn D)

| Việc D cần | Thuộc về | Trạng thái |
|---|---|---|
| `provision_sandbox` (Celery) để có Sandbox RUNNING trong DB | B | `NotImplementedError` lúc kiểm tra 30/11 |
| Import scenario (`POST /scenarios/import`) | B | Trả 501 |
| WS ticket + nginx gateway để xem điểm trên browser | C | Đã có trong main sau PR #128; nghiệm thu live còn mở |
| Docker daemon native cho mirror IDS thật | Môi trường lab | WSL + Docker Desktop không làm được (xem D3) |

## Lịch sử thay đổi của tài liệu này

- 29/11/2026: D5/D15/D16/D1 làm lần đầu (attack engine, campaign, sqlmap,
  kiểm image 10/10); D6 autostart đã có sẵn, không cần sửa code.
- 30/11/2026 (00:00–02:00): D13 UAT trên r3 thật PASS (driver docker);
  image Metasploit riêng đã build; phát hiện lỗi OSPF p2p trên r3.
- 30/11/2026 (01:00): đối chiếu bản sửa từ AI khác, áp dụng 14 file code/test
  + `.dockerignore` + `report/role-d-handover.md` (stream output thật, chặn
  đổi đích, campaign chain, WS lọc theo role, exit code lỗi không cộng điểm);
  chạy lại: backend 205 passed / 85.30%, orchestrator 74 passed.
- 30/11/2026 (01:24): chứng minh driver linux-bridge không chạy được trên
  WSL + Docker Desktop (PID container không có trong `/proc` của WSL).
- 30/11/2026: viết lại toàn bộ tài liệu này theo từng ticket D1–D16, bỏ các
  mục "Bổ sung" rời rạc trước đó.
