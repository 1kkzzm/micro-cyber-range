# Hướng dẫn cho D — Security, Attack & Scoring

## Kiểm chứng tích hợp trên Docker Desktop ngày 30/11

Trên mã nguồn `44decac` cùng các sửa check local, bài `topologies/scenario-02-routing-monitor` đã chạy qua API giảng viên/sinh viên và Chromium ngay bằng Docker Desktop. Giảng viên import ZIP, công bố và giao bài. Sinh viên tạo sandbox sáu node; trạng thái RUNNING xuất hiện sau 6,34 giây. Sinh viên cấu hình r3 qua terminal WebSocket. Beat gọi worker chấm 200 điểm, Suricata ghi hai alert ICMP SID 9000010 trên eth1 và trình duyệt hiển thị cảnh báo cùng bảng điểm.

Bài WAF/SQLi scenario 1 cũng đã PASS trên Docker Desktop qua Orchestrator trực tiếp: provision bốn node mất 14,07 giây; baseline cho SQLi đi qua và synthetic flag trả về; sau khi bật `SecRuleEngine On` và reload, SQLi trả 403 còn request hợp lệ trả 200. Script bỏ IDS/monitoring khỏi topology tạm, nên phép thử này không thay cho kiểm thử mirror IDS. Đây chưa phải luồng API managed-runtime của B; policy managed hiện tại vẫn không nhận topology WAF/flag này. [Bằng chứng D2](report/role-d-acceptance.md#d2--waf-scenario-1-trên-docker-desktop) và [dữ liệu máy đọc được](report/data/role-d-waf-uat.json).

Để kiểm tra theo cùng luồng, dùng bài OSPF/IDS thụ động, đợi r3 có hai neighbor Full và quan sát challenge `ospf-converged`. Người dùng khác phải nhận 403 khi đọc alerts, challenges hoặc topology của sandbox; sinh viên mở terminal sensor nhận 4403. Lệnh Destroy qua API đã hoàn tất sau 2,09 giây, với 0 container và 0 link của sandbox còn lại.

Stack thử dùng worker có `pid: host`, các capability NET_ADMIN/SYS_ADMIN/SYS_PTRACE và chia sẻ network namespace với API của project thử. Linux bridge và tc được tạo trong namespace đó. Docker Desktop đã chạy được cấu hình này trong lượt thử. [Bằng chứng và điều kiện đo](report/role-d.md#tích-hợp-lab-thụ-động-trên-docker-desktop).

Luồng runtime managed của B hiện nhận topology theo `backend/app/services/routing_policy.py`, gồm bài định tuyến và IDS thụ động với check ping. WAF/flag đã chạy được độc lập qua Orchestrator Docker; để chạy chúng qua API managed của B còn cần mở rộng policy/runtime. Các bài nghiệm thu chỉ cần host Linux native có thể để sau theo yêu cầu của bạn.

Nhóm 4, Role D. Tài liệu này là bản hợp nhất duy nhất về D1–D16: mỗi ticket ghi
thiết kế, cách kiểm thử, còn thiếu gì và trạng thái. Bằng chứng chi tiết ở
[report/role-d.md](report/role-d.md) và
[report/role-d-handover.md](report/role-d-handover.md). Yêu cầu gốc ở
[02-project-plan.md](02-project-plan.md) (issue #71–#84, #94, #95).

## Tổng trạng thái (30/11/2026)

**Role D chưa hoàn thành toàn bộ.** Logic của D đã có code và test; phần còn mở
chủ yếu là nghiệm thu trên topology thật đã provision và tích hợp với B (vòng
đời sandbox) và C (gateway/WS).
`origin/main` và `origin/feat/role-d-security-scoring` cùng ở commit
`44decac`; nhánh Role D đã đồng bộ với main mới nhất. Local `main` vẫn ở
`023ef52`, chậm 11 commit. Working tree có các sửa code, test và tài liệu
chưa commit; chúng chưa được đẩy lên remote.

| Ticket | Trạng thái | Tóm tắt |
|---|---|---|
| D1 | Xong | 10/10 probe image PASS |
| D2 | Xong | UAT đầu-cuối PASS trên scenario 1 đã provision (driver docker): baseline SQLi qua được + lấy flag, sau phòng thủ chặn 403, legit vẫn 200 |
| D3 | Một phần | Mirror tc → Suricata EVE chạy trên topology sáu node được provision; bằng chứng giới hạn ở ICMP SID 9000010 trên Docker Desktop |
| D4 | Một phần | 1 chữ ký (SID 9000006) kiểm được theo ngưỡng; chưa đủ bằng chứng từng chữ ký trên traffic thật |
| D5 | Xong | Engine + API + test xong; stream thật trên container Docker 8/8 PASS |
| D6 | Xong (mức D) | CLI, REST, worker, autostart đều kiểm được, kể cả trên node thật; traffic qua OSPF thật còn chờ B provision |
| D7 | Một phần | Beat đọc EVE từ sensor live, lưu DB và browser hiển thị alert trên topology đã provision; stress/rotation và nhiều chữ ký còn mở |
| D8 | Xong | Đủ 6 kind check + `attack_blocked` + `plan_challenge_checks`, test defensive 25/25, test config 18/18 |
| D9 | Xong | Copy file + flag kiểm được trên container thật, mode đã sửa |
| D10 | Một phần | Race worker/chấm tay đã kiểm bằng PostgreSQL thật; sandbox live mất 28,32 giây, rồi 26,46 giây với lịch check 5 giây; mốc 15 giây chưa đạt |
| D11 | Một phần | UI + WS + khôi phục sau mất kết nối kiểm được bằng Chromium; scoreboard live qua gateway C chưa kiểm được |
| D12 | Một phần | Panel instructor có nút **Run campaign** (08/12); output attack/campaign realtime trên managed lab chờ nghiệm thu browser |
| D13 | Một phần | Firewall có chọn lọc PASS trên r3 thật (driver docker); phần mirror IDS + mở terminal qua C chưa xong |
| D14 | Một phần | Có benchmark và UAT mới; UAT-01/05 còn mở, UAT-04 vẫn mất 26,46 giây với lịch check 5 giây; UAT-08 đạt trong phạm vi sandbox thử |
| D15 | Một phần | Policy managed đã nhận attack + campaign và có scenario 10; chain/Beat thật trên phần cứng lab chưa đo sau thay đổi |
| D16 | Một phần | msf đã gắn vào scenario 11 (gate `CR_MSF_ENABLED`); nghiệm thu module trong lab cô lập còn mở |

Kết quả kiểm thử mới nhất trên máy lab (30/11): backend **205 passed**,
coverage **85.30%** (ngưỡng repo 70%); orchestrator **74 passed, 3 privileged
deselected**; ruff check + format sạch. Sau khi áp dụng `plan_challenge_checks`
(ZIP review 2): test defensive **25/25**, test config check **18/18**; full
backend **213 passed** (205 cũ + 5 test mã thoát mới + 3 test mới của ZIP 2),
coverage **85.26%** — không regression. Frontend: Node v22 tải được
(mạng OK), `npm ci` exit 0; build ban đầu lỗi thiếu native binding
`@rolldown/binding-linux-x64-gnu` (lockfile sinh trên Windows), đã cài bổ sung
không sửa lockfile → **build PASS**. Vitest lỗi `ERR_REQUIRE_ESM` vì Node
v22.0.0 quá cũ cho jsdom — chạy lại với Node v22.21.0 → **52/52 passed**
(9 file, 47,87 giây).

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
`run_checks_all` mỗi 10 giây theo cấu hình mặc định; mọi spec trong `[check, *hidden_checks]` phải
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
  **UAT đầu-cuối `scripts/e2e_d2.py` (30/11, lần 4): PASS.** Provision
  scenario 1 thật bằng `Orchestrator` (driver docker, bản sao topology ở
  `/tmp/scenario-01-noids`, bỏ ids + monitoring): baseline `waf-blocks-sqli`
  FAIL đúng kỳ vọng (SQLi qua được, UNION lấy được flag), `legit-traffic-ok`
  200; chạy `sqli_probe.sh` thật; học viên bật `SecRuleEngine On` + reload;
  sau đó `waf-blocks-sqli` **403**, legit vẫn **200**, UNION **403, không
  lấy được flag**. Audit log chứng minh rule CRS nhận diện đúng: 942100
  (libinjection SQLi), 942190, 942270, anomaly score 18–23 vượt ngưỡng 5 —
  chỉ chế độ DetectionOnly cho qua.
  Ba lỗi nền tảng phát hiện trong lúc UAT (đã sửa): (a) `CAPS_BY_KIND[SERVER]`
  thiếu DAC_OVERRIDE/FOWNER nên entrypoint WAF lỗi EACCES khi touch file,
  container exit 1; (b) image `cyberrange/traffic:latest` cũ hơn
  `traffic_gen.py` mới nên autostart lỗi argparse exit 2 — đã rebuild;
  (c) TODO trong `waf-default.conf` sai: CRS đã được entrypoint nạp sẵn
  (xem bẫy 9), include thêm làm trùng rule 901001. (d) WAF OOM ở 128 MB
  (xem bẫy 10) — đã tăng node waf lên 256 MB trong `topology.yaml`.
- **Còn thiếu.** Không còn ở mức ticket. Lưu ý thiết kế: `legit-traffic-ok`
  vẫn đạt ngay ở baseline nên sinh viên không làm gì cũng có 100/600 điểm
  (free-points, cần cả nhóm quyết có sửa scenario không).
- **Trạng thái: Xong.**

### Tự chạy lại D2 trên Docker Desktop

Yêu cầu Docker Desktop đang chạy. Từ thư mục gốc repo, build image thử từ source hiện tại rồi chạy script:

```bash
docker build -f backend/Dockerfile -t cyberrange/d-uat-api:local .

docker run --rm --network none --user root \
  -v /var/run/docker.sock:/var/run/docker.sock \
  -v "$PWD/topologies:/srv/topologies:ro" \
  -v "$PWD/scripts/e2e_d2.py:/srv/scripts/e2e_d2.py:ro" \
  -e CR_NETWORK_DRIVER=docker \
  -e CR_DOCKER_NET_DRIVER=bridge \
  -e ORCH_APPARMOR_PROFILE=none \
  cyberrange/d-uat-api:local \
  python /srv/scripts/e2e_d2.py --driver docker
```

Script tạo flag tổng hợp riêng cho sandbox thử và tự teardown. Không thêm `--keep` nếu không cần giữ lab để debug. Nó bỏ IDS/monitoring khỏi topology tạm, dùng Orchestrator Docker trực tiếp; kết quả không xác nhận managed-runtime policy của B hoặc IDS mirror. Ghi lại output để so sánh với [artifact D2](report/data/role-d-waf-uat.json).

## D3 — IDS: Suricata image + mirror traffic bằng `tc mirred` (issue #73)

- **Thiết kế.** Suricata 7.0.8 (`images/ids`), 6 rule trong repo. Driver
  linux-bridge tạo bridge, gắn filter ingress `tc mirred` từ veth host của
  segment được monitor sang eth1 của node IDS. Interface của IDS không gắn
  vào bridge nào (chỉ nhận bản sao, không gửi ngược vào segment).
  `engine.py` chọn host veth của các segment được monitor.
- **Kiểm thử trước đây.** Trong network namespace riêng: tạo 2 cặp veth, gắn filter
  ingress matchall với `tc mirred`, chạy entrypoint thật của image IDS trên
  eth1, gửi 1 Ethernet frame chứa ICMP echo request; Suricata chạy AF_PACKET
  và ghi alert vào `/var/log/suricata/eve.json` với `in_iface=eth1`,
  đúng src/dst IP. `suricata -T` đạt, nạp đủ 6 rule. Một echo request qua
  mirror cũng đã tạo EVE trên eth1 trong phép thử D7.
- **Kiểm thử tích hợp mới (30/11).** Bài OSPF/IDS sáu node qua API managed
  của B chạy trên Docker Desktop. Worker của project UAT dùng PID host,
  capability mạng và network namespace riêng chia sẻ với API UAT. Linux
  bridge, veth và `tc mirred` được tạo trong namespace này. Hai filter có
  packet counter; Suricata ghi hai SID 9000010 trên eth1, Beat ingest ghi DB,
  Chromium hiển thị alert. [Artifact runtime](report/data/role-d-routing-monitor-uat.json).
- **Giới hạn còn lại.** Gọi trực tiếp driver `linux-bridge` từ WSL vẫn lỗi:
  PID container Docker Desktop không có trong `/proc` WSL. Cách UAT ở trên
  chạy worker trong namespace có PID mapping phù hợp; không cần Ubuntu native
  riêng cho bài passive-routing đã thử. Driver `docker` thuần vẫn không tạo
  mirror và bỏ node IDS. Chữ ký khác, stress và topology D13 còn nghiệm thu.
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
  Kiểm thử stream thật trên container `cyberrange/host:latest` (30/11,
  script ngoài repo): **8/8 PASS** — dòng đầu tới sau 0,08 s trong khi exec
  xong sau 3,11 s (stream thật, không đợi hết lệnh), exit code đúng,
  transcript cắt đúng 64 KB, byte UTF-8 hỏng không làm vỡ stream.
- **Còn thiếu.** Không còn ở mức ticket (tích hợp Redis/Celery vẫn dùng
  runtime mock trong test, chưa chạy Celery thật). Hệ thống không ép thứ tự
  attack-trước-defense: sinh viên làm cả hai trong sandbox của mình.
- **Trạng thái: Xong.**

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
- **Kiểm thử tích hợp mới (30/11).** Trên topology passive-routing sáu node,
  tc mirror đưa ICMP tới Suricata thật; Beat đọc EVE và ghi PostgreSQL,
  Chromium đang mở nhận alert có SID và địa chỉ nguồn/đích. Sinh viên khác
  nhận 403 khi đọc alerts. [Artifact runtime](report/data/role-d-routing-monitor-uat.json).
- **Còn thiếu.** Stress rotation/concurrency của file EVE, nhiều chữ ký và
  các workflow attack khác vẫn chưa được nghiệm thu.
- **Trạng thái: Một phần.**

## D8 — Checks: `plan_check` cho mọi CheckKind + test (issue #78)

- **Thiết kế.** `backend/app/services/checks.py`: `plan_check` lập kế hoạch
  cho các kind ping, ping_blocked, port_open, port_closed, command,
  file_contains và `attack_blocked`. `evaluate()` chấm theo exit code +
  regex. Kind `attack_blocked`
  (`orchestrator/orchestrator/topology/schema.py`, `CheckSpec.forbidden_regex`):
  probe tấn công chạy trên node attacker; chỉ đạt khi bị chặn VÀ output
  không chứa `forbidden_regex` (vd: `CR\{`); `forbidden_regex` áp dụng cho
  mọi kind nếu khai báo. Exit code `< 0`, `>= 128` hoặc trong {124, 125, 126,
  127} (lỗi/timeout/bị kill) không được tính là đạt — lệnh lỗi không thể cộng
  điểm phòng thủ. Lưu ý: BusyBox `timeout` (image host/router) trả **143**
  khi hết giờ, khác GNU `timeout` (image attacker) trả 124 — guard cũ thiếu
  143 nên probe timeout trên host/router có thể đạt oan trên output dở.
  `plan_challenge_checks(spec)` (thêm từ ZIP review 2, 30/11): kiểm tra TOÀN
  BỘ cấu hình check đã lưu (check chính + hidden_checks) trước khi chạy probe
  — spec phải là dict có check là dict, hidden_checks phải là list, mọi
  plan phải hợp lệ, regex biên dịch trước (regex sai → fail), mỗi plan cần
  ít nhất 1 điều kiện đạt (`expect_exit` hoặc `expect_regex`). Cấu hình hỏng
  fail kín từng challenge (không làm hỏng chấm challenge khác).
  Worker `run_checks`: check lỗi cấu hình fail riêng từng cái, không làm hỏng
  cả lượt chấm.
- **Kiểm thử.** Unit test mã thoát, regex, nội dung file; test
  `attack_blocked` + `forbidden_regex`; test tham số hóa 13 exit code lỗi
  không được cộng điểm (gồm -15, -9, 143). Test `test_defensive_checks.py`
  **25/25** (30/11, chạy lại đúng addopts của repo — lần chạy với
  `-o addopts=""` báo 25 errors giả do fixture async không được nạp);
  `tests/unit/test_role_d_check_config.py` **18/18** (9 spec sai fail kín,
  thứ tự plan, 8 mã lỗi không qua được check chỉ-regex).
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
- **Còn thiếu.** Phép thử copy/flag dùng Orchestrator trực tiếp. Managed
  policy hiện chưa nhận topology WAF/flag để tích hợp bước này qua B.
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
- **Kiểm chứng mới.** PostgreSQL test xác nhận worker thứ hai bỏ qua sandbox
  đang bận, chấm tay hoàn tất trong lúc worker đầu chờ, và DB chỉ có một
  award. Trong lab passive-routing thật, điểm 200 xuất hiện cùng alert sau
  28,32 giây lần đầu; 26,46 giây khi lần chạy lại đặt lịch check 5 giây.
  Vẫn chưa đạt mốc UAT-04 là 15 giây. Chi tiết ở
  [bằng chứng PostgreSQL](report/role-d.md#d10--chấm-tay-đồng-thời-với-worker-trên-postgresql)
  và [bằng chứng routing](report/data/role-d-routing-monitor-uat.json).
- **Còn thiếu.** Giảm và đo lại thời gian live để đạt UAT-04. Phép thử đua
  dùng PostgreSQL thật, còn Redis notification được giả lập.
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
- **Bằng chứng mới (30/11).** UAT passive-routing qua Beat và Chromium xác
  nhận alert IDS thật cùng kết quả check trong cùng sandbox; xem
  [artifact runtime](report/data/role-d-routing-monitor-uat.json).
- **Còn thiếu.** Lượt nghiệm thu output attack/campaign realtime trên panel giảng viên của một
  sandbox managed (cần host linux-bridge + image attacker). Nút **Run campaign** và nhãn "Campaign
  queued" đã có từ 08/12/2026.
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
  `Orchestrator` trực tiếp để cô lập firewall check khỏi policy managed của
  B; policy hiện cho phép passive-routing nhưng chưa nhận challenge/firewall
  và flag của scenario D này. Cấu hình OSPF trên r3, chờ neighbor Full, ping
  h1→srv1, chạy check `block-attacker-ssh` trước/sau firewall, áp nftables
  trên r3, chạy lại check + check ẩn, rồi teardown. Mặc định dùng driver
  docker vì máy lab không có sudo cho linux-bridge; bản sao topology ở
  `/tmp/scenario-02-noids` (bỏ node ids + monitoring, chỉ phục vụ kiểm thử,
  không commit). Kết quả 30/11: **PASS** — OSPF 2 neighbor Full, ping
  h1→srv1 OK, trước firewall check FAIL đúng kỳ vọng, sau firewall attacker
  bị chặn, h1 vẫn vào được srv1:22, ping vẫn OK.
- **Còn thiếu.** UAT firewall D13 chạy trực tiếp qua Orchestrator và chưa
  ghi award qua managed worker của B, vì policy hiện nhận passive ping check
  chứ chưa nhận firewall/hidden-check của scenario này. Mirror IDS và terminal
  WebSocket đã chạy riêng trên passive-routing lab, không thay cho nghiệm thu
  ghép các phần đó với firewall D13.
- **Trạng thái: Một phần.**

## D14 — Tổng hợp benchmark & UAT → `docs/report/data` + biểu đồ (issue #84)

- **Thiết kế.** Dữ liệu ở `docs/report/data/` (CSV + PNG), bảng UAT-01..10
  theo [09-testing-benchmarks.md](09-testing-benchmarks.md). Tài liệu này +
  `report/role-d.md` là nơi ghi kết quả; `report/role-d-handover.md` ghi các
  sửa đổi từ nhận xét ngoài.
- **Kiểm thử / số liệu đã có.** Scoreboard qua nginx (500 GET, 1 client):
  p50 9,20 ms, p95 12,94 ms, p99 17,01 ms, tối đa 30,14 ms
  (`data/scoreboard_latency.csv`, `.png`). CSV đã tính lại độc lập 30/11:
  500 dòng, toàn HTTP 200, p50 9,198 / p95 12,938 / p99 17,005 / max 30,136 ms
  — khớp số trong tài liệu; SHA-256 PNG khớp `role-d-acceptance.md`.
  (CSV đã có sẵn trong repo, giống hệt byte với bản "khôi phục" trong ZIP
  review 2.) Số liệu A/C bàn giao: dựng mạng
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
- **Bảng UAT cập nhật 30/11.** UAT-01 chưa nghiệm thu (cài mới trên Ubuntu
  sạch). UAT-02/03 đạt qua instructor API: import/publish/assign và sandbox
  RUNNING sau 6,34 giây. UAT-04 đạt chức năng nhưng chưa đạt 15 giây (26,46
  giây ở lần chạy lại với Beat interval 5 giây). UAT-05 chưa nghiệm thu SID 9000002 và
  output instructor. UAT-06 và 07 đã đạt theo các ca ghi ở trên. UAT-08 đạt
  với 0 container/bridge/veth của sandbox sau Destroy. UAT-09 đạt cho
  alerts/challenges/topology nhưng chưa phủ mọi endpoint. UAT-10 đã đạt cho
  `srv1` trên nhánh C; lượt mới cũng từ chối terminal sensor với 4403.
- **Còn thiếu.** Hoàn tất UAT-01 và UAT-05; trace và giảm thời gian UAT-04
  xuống dưới 15 giây; mở rộng kiểm quyền UAT-09 và thu benchmark mới.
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
  sandbox (202, `JobAccepted`). Panel Red Team có nút **Run campaign** gọi
  endpoint này; route ghi audit `campaign.run`.
  Từ 08/12/2026, luồng managed chấp nhận topology khai báo `attacks`:
  `backend/app/services/routing_policy.py` kiểm node attacker (image allowlist,
  `student_access: false`, console `none`/`sh`), script theo image, giá trị arg
  an toàn và đích nằm trong subnet của topology (xem
  [05-topology-dsl](05-topology-dsl.md#8-attacks)). Nhờ vậy scenario 10
  (`topologies/scenario-10-adversary-campaign`) publish, cấp sandbox và chạy
  campaign qua API managed; `scripts/e2e_managed_adversary.py` ghi bằng chứng
  campaign + SID 9000001/9000002/9000003 ra JSON.
- **Kiểm thử.** Test campaign tạo đủ 3 run scenario 2 theo thứ tự YAML,
  gọi chain 1 lần, gọi lại trả rỗng (đã có run đang chờ). Test
  `test_managed_adversary.py` bổ sung 27 ca: policy nhận/từ chối attack sai
  (script, đích ngoài sandbox, arg injection, MITRE sai, attacker mở cho
  student, console/interface sai), publish + tạo sandbox + audit
  `attack.run`/`campaign.run`, thứ tự 3 run của scenario 10, lệnh msf và gate
  `CR_MSF_ENABLED`. Chưa chạy chain/Beat thật trên Celery.
- **Còn thiếu.** Chạy thử chain Celery + Beat thật; nghiệm thu defensive
  check sau campaign trên lab thật; ghi thời gian và chữ ký IDS vào
  `docs/report/data/managed-adversary-uat.json` bằng script UAT.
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
- **Còn thiếu.** Scenario 02 giữ 7 node nên không thêm node msf vào (tránh phá
  `node_count == 7` của UAT-02). Thay vào đó image msf được gắn vào scenario 11
  (`topologies/scenario-11-msf-payload`) với node `attacker-msf`, attack
  `msf-ssh-login` (T1110.001, timeout 900) và sensor IDS. Policy managed chỉ nhận
  image msf khi bật `CR_MSF_ENABLED=1`; setup build và nạp image, seed thêm bài.
  Chưa nghiệm thu module msf trong lab cô lập trên phần cứng thật.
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
3. **Driver linux-bridge gọi trực tiếp từ WSL không truy cập được PID của
   Docker Desktop** (xem D3): PID container không có trong `/proc` WSL.
   `attach()` kiểm tra `/proc/<pid>` trước và báo lỗi rõ ràng. Bài passive
   routing vẫn chạy trong Docker Desktop khi worker chia sẻ network namespace
   với API và dùng PID host/capability phù hợp; không cần Ubuntu native riêng.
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
8. **Container SERVER thiếu DAC_OVERRIDE/FOWNER thì entrypoint chết.**
   `90-copy-modsecurity-config.sh` của image WAF `touch` file trong
   `/etc/modsecurity.d/` (nginx:nginx, 755); entrypoint chạy root nhưng thiếu
   2 cap này → EACCES → entrypoint exit 1, container tắt ngay sau khi tạo.
   Đã thêm cả hai vào `CAPS_BY_KIND[SERVER]` trong
   `orchestrator/orchestrator/runtime/docker_runtime.py` (ROUTER đã có sẵn
   cả hai vì FRR cần).
9. **CRS của WAF đã được nạp sẵn, đừng include thêm.** Entrypoint của image
   `owasp/modsecurity-crs` sinh `/etc/nginx/conf.d/modsecurity.conf`
   (`modsecurity_rules_file /etc/modsecurity.d/setup.conf`, 864 rule) —
   file `/etc/modsecurity.d/setup.conf` KHÔNG có sẵn trong image ở trạng thái
   nghỉ nhưng entrypoint tự tạo ra lúc khởi động. Include CRS thêm lần nữa
   trong `default.conf` → `Rule id: 901001 is duplicated`, `nginx -t` lỗi.
   Bước phòng thủ đúng của học viên chỉ là `SecRuleEngine On` + reload.
   TODO cũ trong `waf-default.conf` đã sửa theo hướng này.
10. **WAF OOM khi reload ở 128 MB.** `nginx -s reload` nạp 864 rule ở worker
    mới trong lúc worker cũ vẫn chạy → vượt 128 MB → OOM killer giết worker
    mới, reload không bao giờ xong, WAF mãi ở DetectionOnly (sau reload vẫn
    trả 200; container sau đó chết exit 137, `OOMKilled=true`). Đã tăng node
    waf lên 256 MB trong `topologies/scenario-01-waf-sqli/topology.yaml`.
11. **Image traffic cũ hơn code generator.** `cyberrange/traffic:latest`
    build trước bản `traffic_gen.py` mới (hỗ trợ `--action start/stop`)
    → autostart lỗi argparse exit 2, provision fail ở bước traffic.
    Rebuild image sau khi sửa generator (`./images/build-all.sh traffic`).
    Script D1 chỉ probe tool nên không bắt được lỗi này.
12. **BusyBox `timeout` trả 143, không phải 124.** Xem D8: guard exit code
    phải chặn mọi `>= 128` và `< 0`, không liệt kê từng mã.
13. **Frontend trên Linux thiếu native binding rolldown.** `npm ci` exit 0
    nhưng build lỗi `Cannot find native binding` vì lockfile sinh trên
    Windows thiếu `@rolldown/binding-linux-x64-gnu`. Cài bổ sung
    `npm install @rolldown/binding-linux-x64-gnu --no-save --no-package-lock`
    (chỉ sửa node_modules, không sửa lockfile) rồi build lại.

## Phụ thuộc chéo (ai chặn D)

| Việc D cần | Thuộc về | Trạng thái |
|---|---|---|
| Managed sandbox lifecycle và import scenario | B | Đã chạy qua API trong UAT Docker Desktop, scenario passive-routing sáu node |
| WS ticket + nginx gateway để xem điểm trên browser | C | Alert hiện trên browser qua stack UAT; WS scoreboard với vé thật cần kiểm riêng |
| Mirror IDS trên Docker Desktop | Môi trường lab | Đạt trong passive-routing UAT bằng worker ở network namespace của API; direct linux-bridge từ WSL vẫn không chạy |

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
- 30/11/2026 (02:00–02:20): đối chiếu ZIP review 2 (áp dụng
  `plan_challenge_checks`, `scoring.py` fail kín, test defensive 25/25,
  test config 18/18, `role-d-acceptance.md`; CSV benchmark tính lại độc lập
  khớp số; KHÔNG copy `docker_runtime.py` của ZIP vì thiếu fix SERVER caps);
  D5 stream thật 8/8 PASS; D2 UAT đầu-cuối PASS sau khi sửa caps SERVER,
  rebuild image traffic, sửa TODO CRS sai, tăng RAM WAF lên 256 MB (OOM);
  frontend: Node v22 tải được, `npm ci` đạt, build PASS sau khi cài binding
  rolldown bổ sung; Vitest **52/52 passed** với Node v22.21.0 (lỗi
  ERR_REQUIRE_ESM do Node v22.0.0 quá cũ cho jsdom).
- 08/12/2026: mở policy managed cho Adversary Simulator (node attacker + attack
  + `port_closed`/`port_open` từ attacker), thêm scenario 10 (campaign
  nmap/hydra/hping3 + sensor) và scenario 11 (msf, gate `CR_MSF_ENABLED`), nút
  **Run campaign** trên panel Red Team, audit `attack.run`/`campaign.run`,
  setup build image attacker/msf, script UAT
  `scripts/e2e_managed_adversary.py`. Lượt đo runtime trên lab thật còn mở.

### D10 — kiểm tra chấm đồng thời

Worker chấm tự động đã dùng khóa PostgreSQL FOR NO KEY UPDATE để giảng viên chấm tay cùng sandbox trong lúc một probe đang chạy. Test cũng kiểm tra worker khác bỏ qua sandbox đang bận và DB chỉ ghi một award cho challenge.

Ca `backend/tests/test_scoring_concurrency.py` chạy với PostgreSQL container trên Docker Desktop. Nó dùng probe giả để giữ worker tại một thời điểm xác định. Fixture tạo lại bảng trong database thử riêng. Từ gốc repo, có thể tái lập bằng các lệnh sau khi PostgreSQL báo sẵn sàng.

```bash
docker run -d --rm --name role-d-grade-test   -p 127.0.0.1:18543:5432 --tmpfs /var/lib/postgresql/data   -e POSTGRES_USER=scoring -e POSTGRES_PASSWORD=test-scoring-only postgres:17-alpine
docker exec role-d-grade-test pg_isready -U scoring
cd backend
CR_DATABASE_URL=postgresql+psycopg://scoring:test-scoring-only@127.0.0.1:18543/scoring   uv run --frozen pytest tests/test_scoring_concurrency.py -q -o addopts=''
docker stop role-d-grade-test
```

Khi dùng SQLite, ca này hiển thị skipped vì cần kiểm tra khóa hàng và foreign key của PostgreSQL. [Bằng chứng lỗi trước sửa và kết quả sau sửa](report/role-d.md#d10--chấm-tay-đồng-thời-với-worker-trên-postgresql).
