# 09 — Kiểm thử & đo lường định lượng

> Điều phối: **D (SEC)**. Đo isolation/RAM/provision: **A (NET)**; latency terminal/API: **C (ACCESS)**. Mọi người viết unit test cho code của mình.

## 1. Kim tự tháp test

| Tầng | Công cụ | Ở đâu | Chạy khi | Cần root/Docker? |
|---|---|---|---|---|
| Unit — orchestrator | pytest | `orchestrator/tests/` | mọi PR (CI) | không |
| Unit/API — backend | pytest + httpx ASGI + SQLite | `backend/tests/` | mọi PR (CI), **coverage ≥ 70%** | không |
| Unit — frontend | Vitest + Testing Library | `frontend/src/__tests__/` | mọi PR (CI) | không |
| Integration — kernel | pytest `-m privileged` | `orchestrator/tests/test_engine_privileged.py` | máy dev Ubuntu, trước khi merge PR mạng | **có** |
| E2E + benchmark | pytest, bash | `tests/e2e/`, `scripts/` | trước khi nộp | **có** |

Lệnh: `make test` · `make test-privileged` · `make bench` · `make isolation`.

Backend dùng ngưỡng 70% trong `backend/pyproject.toml`. Phép đo tính
line coverage của `app`, trừ `app/workers/*`. Lấy `coverage.xml` từ artifact
`backend-coverage` của CI trên commit nộp.

### Mẫu viết test backend
- Dùng fixture `client`, `admin_headers`, `instructor_headers`, `student_headers` (`conftest.py`).
- Mỗi endpoint: 1 case thành công + 1 case sai quyền (403) + 1 case dữ liệu sai (404/409/422).
- Logic nghiệp vụ đặt trong `services/` → test hàm thuần, không qua HTTP (nhanh, coverage cao).
- Redis: dùng `fakeredis` (đã có trong dev deps). Docker: mock `DockerRuntime`.
- Khi hiện thực xong một endpoint, **xóa** test `test_stub_returns_501` tương ứng.

## 2. Ánh xạ chỉ số spec → phương pháp đo

| # | Chỉ số (spec 3.9) | Ngưỡng 100% | Công cụ | Phương pháp | File kết quả |
|---|---|---|---|---|---|
| 1 | Provisioning 5 node | < 15 s | `scripts/bench_provision.py` | 5 lần, scenario-01 (5 node), image đã có sẵn, lấy mean/max; ghi thời gian từng bước (networks/nodes/interfaces). `--network-only` đo riêng lõi mạng khi phần nội dung chưa xong; `--image N=IMG` thay tạm image (ghi vào CSV); `--keep-last` giữ sandbox cho phép đo RAM | `docs/report/data/provision_times.csv` |
| 2 | RAM idle toàn host với 5 node | < 2.5 GB | `scripts/bench_resources.sh --runs 3 --idle 60 --gap 20` | 1 sandbox RUNNING, lấy `MemTotal − MemAvailable` sau 60 giây idle. Đo 3 lần và đối chiếu với `docker stats` của sandbox và platform | `resources_*.csv` ghi theo container, stdout ghi RAM toàn host |
| 2b | Giới hạn cgroup có hiệu lực | memory/cpu/pids = DSL | `scripts/test_resource_limits.sh` | đối chiếu `memory.max`, `memory.swap.max=0`, `cpu.max`, `pids.max` với DSL; fork bomb, ăn RAM, ăn CPU trong 1 node → chỉ node đó bị giới hạn | `cgroup_limits_*.csv` + log |
| 3 | Isolation | 0% leak | `scripts/test_isolation.sh` (`make isolation`) | 2 sandbox cùng topology (trùng IP); từ A: ARP, broadcast, nmap, ping/TCP tới host/Docker/Internet; tcpdump mọi port của B → đếm frame có MAC nguồn của A (phải 0) + 2 kiểm soát dương (B bắt được traffic của chính B; A thực sự đã phát traffic) | `docs/report/data/isolation/` (log, pcap, txt — không commit) |
| 4a | Terminal latency | < 100 ms | `tests/e2e/test_latency.py` | 200 lần gửi 1 ký tự, đo echo round-trip, báo p50/p95/p99 | `terminal_latency.csv` |
| 4b | Graph status update | < 1 s | log frontend | ghi `performance.now()` khi nhận WS `node.status` và khi Cytoscape render; so `ts` server | ảnh chụp console |
| 5a | Coverage backend | ≥ 70% | pytest-cov | `cd backend && uv run pytest` | `coverage.xml` |
| 5b | OpenAPI | có, sạch | `make openapi` | CI kiểm tra đồng bộ | `docs/api/` |
| — | API latency | < 200 ms | `tests/e2e/test_api_latency.py` | 500 GET qua gateway mỗi lượt, warm-up riêng, p95 theo endpoint | `api_latency*.csv` |
| — | Teardown sạch | 0 mồ côi | `ip -o link \| grep -cE ' c[bv][0-9a-f]{6}'` | sau mỗi lần bench | log |

### 2.1 Kết quả đã đo (chỉ số 1, 2, 2b)

Môi trường: VM VMware, Ubuntu 24.04.5, kernel 6.8, 4 vCPU / 6 GB RAM, Docker 29.1. Image `waf` thay
tạm bằng `cyberrange/server` (`--image waf=cyberrange/server:latest`) vì tag upstream của `waf` đã mất.

| # | Điều kiện | Kết quả | Ngưỡng |
|---|---|---|---|
| 1 | scenario-01 `--network-only`, 5 lần, nền tảng chưa chạy | mean 0.35 s, max 0.37 s | < 15 s ✅ |
| 1 | như trên, chạy trong container worker khi cả nền tảng đang chạy, có hardening node (seccomp + AppArmor) | mean 0.83 s ± 0.13, max 0.95 s | < 15 s ✅ |
| 1 | **full** (copy file/flag, `exec`, IDS mirror), image `waf` thật, 5 lần, 30/11/2026 | scenario-01 (5 node): mean 5.83 s ± 0.74, max 6.71 s · scenario-02-ospf-ids (7 node): 2.57 s ± 0.14, max 2.74 s · scenario-02-routing-monitor (6 node): 0.84 s, max 1.07 s | < 15 s ✅ |
| 2 | 1 sandbox 5 node idle 60 s + 6 service nền tảng, 3 lần cách 20 s | tổng 491 MB ± 8 (sandbox 45.7 MB, nền tảng ≈ 445 MB, riêng worker 324 MB) | < 2560 MB ✅ |
| 2b | `test_resource_limits.sh` | PASS: fork bomb dừng ở `pids.max=128`, OOM-kill đúng 64 MiB (`CONSTRAINT_MEMCG`), CPU ≈ 0.25 | = DSL ✅ |
| VM | `test_vm_node.sh` (`vm-node.yaml`, `vm.memory=128m`) | guest trả lời ping sau 4.2 s (KVM) / 18.6 s (TCG); RAM container 157 / 194 MiB; ping 2 chiều PASS | ≤ 512m/VM ✅ |

**Đo lại trên VPS (02/12/2026)** — Oracle Cloud, Ubuntu 24.04.5 ARM64 (Neoverse-N1, 4 nhân, 24 GB),
kernel 7.0.0-1017-oracle, Docker 29.10.0, nền tảng đang chạy đủ 6 service, worker `mem_limit` 640 MB:

| # | Điều kiện | Kết quả | Ngưỡng |
|---|---|---|---|
| 1 | scenario-01 **full**, 1 lần (`bench_provision.py --keep-last`) | 6.83 s | < 15 s ✅ |
| 2 | 1 sandbox 5 node idle 60 s + 6 service nền tảng, 3 lần cách 20 s | tổng **619.2 MB ± 0.5** (sandbox ≈ 102 MB, nền tảng ≈ 517 MB) | < 2560 MB ✅ |
| 2b | `test_resource_limits.sh` | PASS (pids.max, OOM trong node, cpu.max) | = DSL ✅ |
| 3 | `test_isolation.sh` (2 sandbox trùng IP) | PASS: **0 frame** từ A trên 6 port của B (114 frame của B); A phát 3135 frame (1036 broadcast) | 0% leak ✅ |
| — | `test_hardening.sh` | PASS (33 kiểm tra) | ✅ |
| — | `test_vm_node.sh` (TCG, image `vm` có fallback u32) | PASS, teardown sạch | ✅ |
| — | IDS mirror (privileged `ids_receives`) | `tc` matchall / `tc` u32 / hub: IDS nhận ≥ 40 gói unicast h1↔h2; đối chứng hub với `ageing_time` mặc định: 0 gói | ✅ |

So với lần đo trên VM (491 MB): phần sandbox 45.7 → ≈ 102 MB (lần này dùng image `waf` thật, riêng
`waf` 47.6 MB, thay cho `server`), phần nền tảng ≈ 445 → ≈ 517 MB (khác kiến trúc x86_64 → ARM64 và khác
phiên bản code; chưa tách riêng từng nguyên nhân).

Hai dòng `--network-only` đo lúc phần SEC chưa xong (`waf` thay bằng `server`); dòng **full** đo lại
sau khi có copy file/flag + IDS mirror và image `waf` thật (`bench_provision.py` tự sinh flag giả). Worker dùng 324/384 MB (`mem_limit`) ngay khi idle; trên VPS (02/12/2026) lên ~370 MB và chạm trần 48 lần
(`memory.events` `max`, chưa OOM-kill) -> nâng `mem_limit` worker lên 640 MB. Trần chỉ là giới hạn, không
làm tăng RAM thực dùng: tổng idle vẫn ≈ 0.5 GB, xa ngân sách 2.5 GB.

### 2.2 Nghiệm thu bản demo trên VPS ngày 08/12/2026

Ứng dụng tại `https://cyberrange.1kkzzm.com` chạy bản `62d5d11` với gateway `099969c`.
Kiểm thử trình duyệt đi qua HTTPS và WebSocket thật. Đo API và terminal qua Nginx trên mạng nội bộ VPS.

| Hạng mục | Kết quả |
|---|---|
| Import, phân quyền và giao bài | Import YAML và ZIP, ETag mạnh qua gateway, admin giao bài và Dashboard student tự cập nhật. Tài khoản student khác nhận `403` khi truy cập topology hoặc alert của sandbox. |
| Cấp sandbox từ API | Hai sandbox 5 node lần lượt **0,90 s** và **0,91 s** đến `RUNNING`, mỗi sandbox dùng cùng subnet. Sandbox 10 node với hai AS chạy eBGP trong **2,28 s**, ping liên AS và check đạt. |
| Terminal | Student mở shell trên Edge 1280 × 720 và instructor trên Edge 390 × 680. Trong 50 mẫu echo nội bộ sau warm-up, **p95 0,77 ms**, tối đa 1,37 ms. |
| Graph | Trên Edge, bốn lượt đo từ lúc trình duyệt nhận `node.status` thật đến lúc pixel trên canvas Cytoscape đổi màu mất 6,4–35,0 ms. Hành động stop và start được thực hiện trên node `workstation`. |
| API | 50 GET sau warm-up trên mỗi endpoint. p95 `/auth/me` 3,03 ms, `/scenarios` 5,87 ms, `/health/ready` 11,58 ms, `/admin/system` 7,52 ms và `/admin/audit` 4,72 ms. |
| Web Security | Bài firewall cho TCP 80 giữ client hợp lệ và chặn client bị hạn chế. Sandbox đồng thời trùng subnet không đổi kết quả. Sau khi yêu cầu chạy check, điểm cập nhật trong **2,39 s**. |
| Cô lập và tài nguyên | Bắt ARP/ICMP trên cổng web của sandbox B thấy 13 frame, có lưu lượng đối chứng của B và **0 frame mang MAC nguồn A**. Sau stop/start, shell và ping nội bộ hoạt động lại. Năm node cùng sáu service nền tảng dùng **585,8 MiB** sau 60 giây idle, một mẫu. |
| OSPF và IDS thụ động | Hai láng giềng `Full`, ping liên LAN và IDS ghi nhận ICMP SID 9000010. Từ khi gửi cấu hình, quan sát đủ điểm và cảnh báo sau **17,09 s**, cao hơn mục tiêu nội bộ 15 s. |
| CTF, reset và bảng điểm | 20 flag được đọc từ container thật và chấm đúng trên ba bài. Reset giữ flag trong cùng sandbox. Sandbox mới nhận flag khác. Giải lại challenge trong sandbox mới không cộng thêm vào leaderboard. |
| Phiên và triển khai | Cơ sở dữ liệu được sao lưu trước rollout. DB, Redis, Docker và site lên lại healthy. Cookie refresh qua domain có `Secure`. |
| Lưu lượng nền trên bản `f517c49` | Bắt gói 6 giây tại cổng veth của node đích trong sandbox ghi nhận HTTP có phản hồi, 10 truy vấn DNS và 8 lượt ICMP có echo reply. Sau khi ba job dừng qua REST thành công, không thấy gói phù hợp trong 4 giây. Sau khi chạy lại qua REST, cả ba giao thức xuất hiện. Dữ liệu và tài nguyên của sandbox thử đã được dọn. |

Hai scenario WAF/SQLi và OSPF/IDS đầy đủ vẫn bị chính sách managed runtime từ chối. Kết quả IDS
ở trên dựa trên ICMP thụ động. Đã có [lượt cài trên Ubuntu sạch](11-deployment.md#2-cài-đặt-1-lệnh).
Còn xác nhận giảng viên và cảnh điều phối tấn công trong video theo rubric. Hồ sơ có PDF kỹ thuật 29 trang trong thư mục nộp cục bộ
và [OpenAPI 3.0.3 đã kiểm cấu trúc](api/openapi-3.0.yaml).

### 2.3 Guacamole trên VM Ubuntu 24.04.5 và VPS

Chạy `CR_SEED_DEMO=1 ./setup.sh --managed --gui` và mở lab **Managed Guacamole protocols** từ Edge trên máy Windows. Cả ba phiên VNC, SSH và RDP hiển thị canvas thật. X11 nhận chuột và phím `q` từ VNC/RDP, lệnh `touch` gửi qua SSH chạy với UID `1000`. Ba listener chỉ bind loopback, student ngoài sandbox nhận WebSocket `4403`, và teardown dọn hết container, veth và bridge của bài thử.

Đo terminal TTY qua WebSocket từ Windows 11 đến VM qua mạng NAT VMware. Sau 10 lượt warm-up, cả 200 mẫu echo hợp lệ, p50 **0,63 ms**, p95 **1,30 ms**, tối đa **3,27 ms**.

Kiểm lại qua domain HTTPS trên bản `fc953b9` của VPS ARM64. Edge xác nhận ba canvas và nhận input trên VNC, SSH và RDP. SSH chuyển đúng phím `>` và tạo file xác minh nội dung UID `1000`. Student khác nhận WebSocket `4403`. Guacd healthy trong mạng Compose nội bộ và không publish port trên host. Nginx trả đúng nội dung thư viện Guacamole từ ảnh build bằng checkout có mode `0600`, và log API/Nginx của lượt kiểm không chứa query ticket.

Đo trên bản web `52c45a0`, Edge 1440 × 1080 trên Windows và VM Ubuntu 24.04.5 qua VMware NAT. Khi console nằm trong vùng cuộn, bản cũ gửi click ở điểm hiển thị `(105, 93)` thành `(104, -15)`. Bản sửa lấy tọa độ từ khung hiển thị thực tế. Đo từ sự kiện chuột/phím của trình duyệt đến frame đầu tiên đổi màu trên canvas, do một cửa sổ X11 trong node phản hồi input. Mỗi loại input giữ 30 mẫu sau 5 lượt warm-up, ở độ phân giải guest 1024 × 768.

| Phiên | Input | p50 | p95 | Max | Mẫu ≥ 100 ms |
|---|---|---:|---:|---:|---:|
| VNC | Phím | 62,2 ms | 79,7 ms | 95,5 ms | 0/30 |
| VNC | Chuột | 94,5 ms | 112,7 ms | 113,4 ms | 12/30 |
| RDP | Phím | 62,6 ms | 63,6 ms | 78,8 ms | 0/30 |
| RDP | Chuột | 78,8 ms | 112,9 ms | 113,2 ms | 9/30 |

Cả 120 thao tác đã nhận phản hồi. Độ trễ đến lúc canvas vẽ lại dưới 100 ms ở tất cả mẫu phím. Cả hai giao thức có mẫu chuột vượt 100 ms ở phép đo đến canvas.

Ba lượt bổ sung trên cùng VM ghi thêm mốc guest X11 nhận input. Dùng đồng hồ UTC, lấy mẫu đồng bộ giữa host và VM có RTT SSH nhỏ nhất 0,27–0,36 ms. Cấu hình desktop mặc định và cửa sổ đo nhận cả click ở giữa lẫn sát cạnh.

| Phiên | Input | Số mẫu | Max từ Edge đến X11 | Max từ Edge đến canvas |
|---|---|---:|---:|---:|
| VNC | Phím | 90 | 28,8 ms | 95,6 ms |
| VNC | Chuột | 120 | 55,5 ms | 328,7 ms |
| RDP | Phím | 90 | 29,1 ms | 95,5 ms |
| RDP | Chuột | 120 | 32,0 ms | 328,3 ms |

Toàn bộ 420 mẫu của cấu hình ban đầu đến guest dưới ngưỡng input **100 ms** của bước 6. Các lượt chuột chậm tập trung ở đoạn sau khi X11 nhận input và có lượt vượt ngưỡng phản hồi trình duyệt **150 ms** của mục 3.7. Trong lượt cuối, node VNC bị cgroup giới hạn CPU một lần trong 30,8 ms và node RDP không bị giới hạn, trong khi cả hai đều có mẫu vượt 150 ms.

Đo riêng thời điểm nhận và vẽ frame cho thấy browser xử lý frame trong khoảng **1 ms**. Với các click VNC khoảng 145 ms, gói dữ liệu từ x11vnc trên loopback xuất hiện **110–115 ms** sau khi X11 nhận input. Phiên thử trước bản sửa phản hồi click đầu sau 62 giây không thao tác trong **286,2 ms** với VNC và **299,9 ms** với RDP.

Bản desktop `b3b8ee1` giảm thời gian chờ quét và gửi ảnh của x11vnc, tắt giảm tần suất quét sâu khi để yên và bật `TCP_NODELAY` ở listener xrdp. Trên cùng cấu hình LAN và desktop 1024 × 768, ba lượt đo lấy **540 mẫu** sau warm-up, chia đều cho hai giao thức và ba thao tác. Từ lúc input đến canvas đổi màu, các giá trị lớn nhất như sau.

| Phiên | Phím | Click giữa cửa sổ | Click sát cạnh cửa sổ | Click đầu sau 62 giây để yên |
|---|---:|---:|---:|---:|
| VNC | 126,9 ms | 79,3 ms | 94,4 ms | 88,8 ms |
| RDP | 63,6 ms | 79,4 ms | 80,2 ms | 92,1 ms |

Cả 540 mẫu và hai click sau khi để yên đạt ngưỡng **150 ms** trong môi trường đo. Trong cửa sổ idle 62 giây, node VNC dùng khoảng **1,04%** và node RDP dùng khoảng **1,22%** của một lõi CPU. Kiểm thử image xác nhận UID mặc định 1000, VNC chỉ bind loopback, bắt buộc file mật khẩu và dừng sạch khi nhận SIGTERM.

Trên VPS ARM64, sandbox mới dùng image đã sửa. Qua HTTPS, Edge hiển thị canvas và cả hai phiên VNC/RDP đều chuyển click và phím `q` đến X11. Đã dọn sandbox và tài khoản thử, API báo sẵn sàng.

### 2.4 Đo lại OSPF và chấm tự động trên VPS

Ngày 08/12/2026, bản `21f3510` đặt Hello/Dead 2/8 giây cho link transit của bài **OSPF and passive monitoring** và chu kỳ chấm nền mặc định 10 giây. Mỗi lượt bắt đầu ở sandbox mới, áp cấu hình r3 sau khi worker ghi nhận check đầu tiên chưa đạt. Lấy mốc từ trước lệnh cấu hình và quan sát trạng thái FRR, ping, REST alerts và bảng điểm. Cả ba lượt chạy chỉ dựa vào chấm tự động.

| Lượt | Hai láng giềng Full | Ping liên LAN | Alert ICMP SID 9000010 | Bảng điểm đạt 200 |
|---|---:|---:|---:|---:|
| 1 | 3,71 s | 3,75 s | 3,99 s | 10,09 s |
| 2 | 6,87 s | 6,92 s | 8,89 s | 9,95 s |
| 3 | 6,91 s | 6,96 s | 8,93 s | 9,99 s |

Cả ba lượt đạt mốc nội bộ 15 giây và dọn hết tài nguyên của sandbox thử.

Chạy 27 ca chấm điểm phòng thủ trên PostgreSQL 17 riêng. Ca kiểm đồng thời xác nhận instructor vẫn chấm được khi worker đang probe, worker bỏ qua lượt probe trùng và cơ sở dữ liệu chỉ ghi một award.

### 2.5 QEMU/KVM trên Ubuntu riêng

Ngày 08/12/2026, trên VMware Ubuntu 24.04.5 AMD64 (4 vCPU, 8 GiB RAM), bật ảo hóa lồng và dựng `topologies/examples/vm-node.yaml` bằng CLI `crange` của worker. Cả hai chế độ đều ping qua router theo hai chiều, gồm chiều từ CirrOS qua serial console. Container QEMU chỉ thêm capability `NET_ADMIN` và dùng AppArmor `cyberrange-node`. KVM gắn `/dev/kvm`, TCG chỉ gắn `/dev/net/tun`. Teardown mỗi lượt dọn hết container, bridge và veth.

| Chế độ | Provision sandbox | Guest bắt đầu trả lời ping | RAM container QEMU |
|---|---:|---:|---:|
| KVM | 1,01 s | 4,09 s | 156,7 MiB / 256 MiB |
| TCG | 0,96 s | 9,52 s | 193,7 MiB / 256 MiB |

### 2.6 Tài nguyên và cô lập trên bản demo có Guacamole

Ngày 08/12/2026, đo trên VPS ARM64 với lab thử gồm bốn host, một router và hai subnet. Năm lượt từ lúc gọi REST đến `RUNNING` lần lượt mất **0,878**, **0,656**, **0,871**, **0,662** và **0,659 giây**. Tổng RAM theo `docker stats` cho 5 node và 7 service, gồm guacd, là **595,0**, **595,6** và **594,8 MiB** tại giây 60, 80 và 100 sau khi lab chuyển idle.

Node `h1` có `cpu.max` tương ứng 0,25 CPU, `memory.max` 64 MiB, `memory.swap.max` 0 và `pids.max` 128. Một tiến trình kiểm dưới UID `1000` dùng khoảng 0,625 giây CPU trong cửa sổ 2,5 giây và ghi nhận 25 chu kỳ bị giới hạn. Mẫu cấp thêm 24 MiB nằm trong giới hạn đã cấu hình. Node dùng AppArmor `cyberrange-node`, Seccomp mode 2 và `no-new-privileges`.

Với hai sandbox trùng cả hai subnet, bắt ARP/ICMP đồng thời trên cả sáu veth của B. Số frame có MAC nguồn B là 16, 9, 9, 16, 9, 9. Cả sáu cổng đều ghi nhận **0 frame có MAC nguồn A**. Ping đối chứng của A và B đều chạy được trong sandbox riêng. Sau teardown không còn tài khoản, sandbox, container, bridge hay veth của ca thử.

### 2.7 Phân quyền sandbox và thu hồi phiên đang mở

Trên bản `41590ac` qua HTTPS, UAT-09 với hai student thử trả `403` cho 8 lượt đọc, 11 lượt thao tác REST và đóng `4403` trên 3 route WebSocket khi truy cập sandbox của người khác. Danh sách sandbox chỉ trả dữ liệu của owner. Job của sandbox khác trả `404` khi ghép với ID sandbox hợp lệ của mình. Không phát sinh job hay thay đổi lifecycle ở sandbox đích.

UAT-10 xác nhận owner vẫn bị từ chối mở terminal và điều khiển node có `student_access: false`. Dùng lại vé WebSocket đã tiêu thụ trả `4401`. Sau khi admin khóa tài khoản, bốn phiên đang mở (events, terminal, scoreboard, desktop) đóng `4401` trong lượt đo **3,91–4,96 giây**. Khi admin đổi một instructor xuống student, phiên events đang truy cập sandbox của người khác cũng đóng `4401`. Đã dọn toàn bộ tài khoản, scenario và sandbox thử.

### 2.8 Khôi phục yêu cầu sandbox sau khi Redis gián đoạn

Một lượt kiểm với bản `646b044` trên VM Ubuntu 24.04.5 cô lập. Khi dừng Redis, API vẫn đọc được PostgreSQL và readiness trả `503`.

| Thao tác | Kết quả |
|---|---|
| Tạo sandbox khi Redis dừng | REST trả `202` sau **6,10 s**. PostgreSQL lưu job `queued`, 0 lần chạy và chưa có container. Yêu cầu tạo thứ hai vượt quota trả `429`. |
| Bật Redis, để scheduler tự phục hồi | Chính job đã lưu đưa sandbox lên `RUNNING` sau **9,14 s**. Ba container được tạo và ping qua router thành công. Giao lại cùng job giữ nguyên ba container và bộ đếm 1 lần chạy. |
| Xóa sandbox khi Redis dừng | REST trả `202` sau **6,04 s**. Sau khi Redis trở lại, chính job đã lưu hoàn tất sau **7,27 s**, chạy một lần và dọn tài nguyên sandbox. |
| Hủy tạo sandbox trước khi Redis trở lại | Job tạo chuyển sang `cancelled`, 0 lần chạy. Docker không ghi sự kiện tạo container cho sandbox này sau khi Redis phục hồi. |

Sau lượt kiểm, đã xóa sandbox và tài khoản thử. Readiness trở lại bình thường.

### 2.9 Chấm tay từ giao diện instructor

Trên VM Ubuntu 24.04.5, bản web `5af3f4e` dùng API thật để kiểm luồng instructor import JSON, publish, giao bài và tạo sandbox cho student. Trong Edge, student không thấy nút **Award points** và gọi API chấm tay nhận `403`. Instructor hủy xác nhận thì challenge vẫn chưa được chấm. Khi instructor xác nhận, bảng điểm đang mở ở phiên student hiển thị **30 điểm sau 0,08 giây** trong một lượt đo, không tải lại trang. Gửi lại yêu cầu cộng 0 điểm và audit log chỉ ghi một lần chấm. Đã dọn sandbox, scenario và hai tài khoản thử.

### 2.10 Chấm flag tĩnh và flag HMAC trong cùng scenario

Trên VM Ubuntu 24.04.5, bản backend `1abd8c7` cấp hai sandbox cho hai student thật từ cùng một scenario. Cả hai được 10 điểm với cùng đáp án tĩnh và 30 điểm từ flag HMAC lấy trong container riêng. Hai flag HMAC khác nhau. Khi student thứ hai nộp flag HMAC của student thứ nhất, API từ chối và ghi một audit `integrity.flag_shared`. Nộp lại flag tĩnh cộng 0 điểm. API của student không trả digest hoặc source topology. Schema thiếu nguồn flag, digest sai định dạng hoặc khai báo đồng thời `sha256` và `inject` đều bị từ chối.

Kiểm lại qua HTTPS trên VPS cho cùng kết quả. Đã dọn scenario, tài khoản và container ở cả hai môi trường. Kiểm thử backend trong phạm vi không chạy attack engine đạt **235 pass, 1 skip, 84,87% coverage**. Ba nhóm test topology, VM node và orchestrator đạt **39 pass**.

### 2.11 Đồng bộ kết quả chấm giữa các phiên đang mở

Trên bản cũ của VM Ubuntu, bảng xếp hạng đã hiển thị 30 điểm sau khi instructor chấm, nhưng hai tab lab của student vẫn hiển thị 0/2. Với bản `7823b77`, WebSocket của sandbox phát `challenge.solved` sau khi lưu điểm. Qua Edge, cả hai tab lab và bảng xếp hạng cập nhật sau **0,11 giây** ở một lượt chấm tay. Nộp flag còn lại ở một tab cập nhật cả hai tab, trang instructor và bảng xếp hạng sau **2,09 giây** ở một lượt. Các trang được giữ mở suốt lượt kiểm. Đã dọn dữ liệu và container thử.

Kiểm lại qua HTTPS trên VPS, với hai tab student, một trang instructor và bảng xếp hạng mở song song. Thời gian đến khi tất cả trang liên quan hiển thị kết quả là **0,34 giây** khi chấm tay và **2,45 giây** khi nộp flag. Mỗi trang lab nhận đúng hai sự kiện cho hai challenge. Đã dọn dữ liệu và container thử, API báo sẵn sàng.

### 2.12 Cô lập và khôi phục luồng cảnh báo IDS

Hai student mở cùng bài OSPF trong hai sandbox trùng subnet. Sau khi khôi phục định tuyến ở sandbox A, ICMP hợp lệ sinh alert Suricata SID `9000010`. Alert xuất hiện trong EVE, danh sách API và Edge qua WebSocket sau **10,67 giây** trên VM và **9,39 giây** trên VPS, tính từ khi áp cấu hình router. Sandbox B không nhận alert và đọc chéo API trả `403`.

Trên VM, xóa riêng cursor của cảm biến thử để worker đọc lại EVE. Cursor được tạo lại và hai ID alert trong PostgreSQL giữ nguyên. Bản `a49eac3` đặt TTL 24 giờ cho cursor khi ghi. Trên VPS ghi nhận TTL dương và dọn sáu cursor cũ thuộc container đã xóa. Đã dọn sandbox và tài khoản thử ở cả hai môi trường.

### 2.13 RAM toàn host với sandbox 5 node

Đo lại trên VM Ubuntu 24.04.5, kernel 6.8.0-147-generic, 4 vCPU và 7.940,7 MiB RAM khả dụng cho kernel. Stack demo chạy bảy service, gồm guacd. Trước khi cấp lab, host dùng 1.059,7 MiB theo `MemTotal − MemAvailable`. Sandbox bốn host và một router chuyển sang `RUNNING` trong **0,55 giây**. Hai host thuộc hai subnet ping được qua router.

| Lượt đo sau khi chờ idle 60 giây | Docker sandbox + platform | RAM toàn host |
|---|---:|---:|
| 1 | 633,2 MiB | 1.129,3 MiB |
| 2 | 669,5 MiB | 1.150,8 MiB |
| 3 | 657,9 MiB | 1.155,2 MiB |

Lấy ba mẫu cách nhau khoảng 20 giây. RAM toàn host trung bình **1.145,1 ± 13,8 MiB**, tối đa **1.155,2 MiB**, dưới ngưỡng 2,5 GB. Swap dùng 0 MiB trước và sau lượt đo. Đã dọn container, bridge, veth, scenario và tài khoản thử.

### 2.14 Độ trễ API với bốn client đồng thời

Đo qua Nginx nội bộ VPS bản `4c81a68` khi một sandbox ba node đang chạy. Bốn client dùng phiên xác thực và thực hiện tối đa 10 yêu cầu đọc mỗi giây trên mỗi client. Sau warm-up, cả **540 yêu cầu GET** trên chín endpoint trả HTTP 200. P95 theo endpoint nằm trong **6,23–25,72 ms**, chậm nhất là `/health/ready`. Mẫu cao nhất **29,08 ms**. Các endpoint đo gồm hồ sơ, bài đã giao, danh sách lab, topology, challenge, bảng điểm, readiness và số liệu hệ thống. Đã dọn lab và tài khoản thử.

## 3. Môi trường đo (ghi vào báo cáo)

Ghi rõ: CPU (model, số nhân/luồng), RAM, ổ đĩa (SSD/HDD), OS + kernel (`uname -r`), Docker
version, chạy native hay VM (VM thì ghi RAM/vCPU cấp cho VM). Đo **3 lần** ở 3 thời điểm khác
nhau, báo cáo trung bình ± độ lệch chuẩn.

## 4. Kịch bản kiểm thử chức năng (UAT) cho demo

| ID | Kịch bản | Kết quả mong đợi |
|---|---|---|
| UAT-01 | `./setup.sh` trên Ubuntu 24.04 sạch | UI mở được ở :8080, login admin OK |
| UAT-02 | Instructor import scenario-02 | Validate OK, preview 7 node |
| UAT-03 | Giao bài cho sv01; sv01 bấm Bắt đầu | Sandbox RUNNING < 30 s, graph xanh |
| UAT-04 | sv01 mở shell r3, cấu hình OSPF | Check `ospf-converged` PASS trong ≤ 15 s, điểm tăng |
| UAT-05 | Instructor chạy `ssh-bruteforce` | Output hiện realtime; alert SID 9000002 hiện trên UI |
| UAT-06 | sv01 thêm rule chặn trên r3 | Check `block-attacker-ssh` PASS |
| UAT-07 | sv01 nộp flag của sv02 | SAI; audit log `integrity.flag_shared` |
| UAT-08 | Destroy sandbox | Không còn container/veth/bridge |
| UAT-09 | sv01 truy cập sandbox sv02 qua API | 403 |
| UAT-10 | Student mở terminal node `srv1` (student_access=false) | WS đóng 4403 |
| UAT-11 | Instructor bấm **Run campaign** trên bài Adversary Campaign | Ba payload chạy lần lượt; alert SID 9000001/9000002/9000003 trong lab; challenge `block-red-team` chỉ đạt khi chặn đúng nguồn |

## 5. Đối chiếu 10 bước của spec

Đối chiếu mục 3.10 và 3.11 của `Comprehensive-Project-Specification-Virtual-Cyber-Range-Platform.docx` ngày 08/12/2026 với các lượt đo theo phiên bản bên dưới. Kết quả định lượng áp dụng cho từng môi trường và kịch bản đã ghi.

| Bước | Bằng chứng hiện có | Điều kiện còn mở |
|---|---|---|
| 1. Kiến trúc và yêu cầu | SAD, sơ đồ component và trình tự, ERD, OpenAPI 3.0.3 có 41 đường dẫn và 51 thao tác. [SAD](03-architecture.md) · [ERD](06-database.md) · [OpenAPI](api/openapi-3.0.yaml) | Chưa thấy xác nhận thiết kế của giảng viên trước khi triển khai. [Issue 43](https://github.com/1kkzzm/micro-cyber-range/issues/43) |
| 2. Lõi ảo hóa và mạng | Kiểm tra kết nối qua router, RIP/OSPF/BGP, QEMU với KVM và TCG qua CLI. Lab managed trên VPS ARM64 mở được serial console của guest x86_64 bằng TCG. Hai sandbox riêng dùng cùng subnet vẫn ping nội bộ và không trao đổi frame trong mẫu đo. | |
| 3. IaC và vòng đời sandbox | Import YAML, JSON và ZIP. Năm lượt VPS cấp 5 node trong 0,66–0,88 giây. Đã kiểm cgroup, dọn container/bridge/veth và phục hồi job sau khi Redis gián đoạn. | |
| 4. API và cơ sở dữ liệu | API REST, RBAC/JWT, PostgreSQL, Celery/Redis. Đã kiểm quản lý tài khoản qua Edge, giao bài, phân quyền và thu hồi phiên đang mở. Với bốn client tại gateway nội bộ VPS, p95 của 9 endpoint GET đều dưới 26 ms trong lượt đo đọc dữ liệu. Bản `08a2b40` có p95 đăng nhập Argon2id **148,7 ms** trong lượt thử bốn student đăng nhập đồng thời. Request đầu vào trang System mất **64,6 ms** sau khi API lên lại ở bản `813bdd9`. | Mẫu đăng nhập chuyển đổi lần đầu từ bcrypt sang Argon2id mất 334,1 ms. VPS còn 7 tài khoản bcrypt đang hoạt động trong lượt đối chiếu khi triển khai `2b66d83`. |
| 5. Topology tương tác | Cytoscape có auto-layout và điều khiển Start/Stop/Restart/Shell. Node đổi màu sau 6,4–35,0 ms từ lúc nhận WebSocket trong bốn lượt. Trên VPS bản `74803ca`, chín thao tác Start/Stop/Restart qua Edge có xác nhận trên giao diện trong tối đa 562,8 ms. | |
| 6. Console HTML5 | Đã mở Shell, VNC, SSH, RDP và serial QEMU qua trình duyệt. Shell echo p95 1,30 ms qua LAN. Image TigerVNC `dade020` đo 301 mẫu Edge desktop, input đến X11 tối đa 69,5 ms và canvas p95 54,9 ms. VPS ARM64 kiểm đủ VNC, RDP và SSH qua HTTPS. | 1/301 mẫu có canvas 178,2 ms, là phím VNC. Tiêu chí canvas dưới 150 ms còn mở. Xem mục 5.27. |
| 7. Traffic và IDS | Đã kiểm Start/Stop qua REST, giao diện instructor và bắt gói lưu lượng nền trên VPS. Suricata phát hiện ICMP hợp lệ và gửi alert vào đúng sandbox qua API và WebSocket. Bài `traffic-monitoring` có bài thực hành firewall chấm tự động. Từ 08/12/2026, policy managed nhận node `attacker` và khai báo `attacks`; scenario 10 chạy campaign nmap/hydra/hping3 qua API managed, scenario 11 gắn payload Metasploit sau `CR_MSF_ENABLED`. Panel Red Team có nút **Run campaign** và route ghi audit. Có biên bản thử WAF qua Orchestrator trực tiếp ngày 30/11. [Biên bản WAF](report/data/role-d-waf-uat.json) | Chưa có lượt đo runtime sau thay đổi: cần chạy `scripts/e2e_managed_adversary.py` trên host linux-bridge để ghi thời gian campaign và SID 9000001/9000002/9000003 vào `report/data/managed-adversary-uat.json`. Biên bản WAF sử dụng working tree thử riêng và bỏ phần IDS. |
| 8. Chấm điểm | Có flag tĩnh, flag HMAC theo sandbox và check dịch vụ/mạng. Đã thử nộp lại, nộp flag từ sandbox khác, chấm tay và cập nhật nhiều tab qua WebSocket. Bài VM phục hồi route chấm tự động 0, 100 và 200 điểm theo trạng thái kết nối. | |
| 9. Hardening và định lượng | Đã kiểm AppArmor, Seccomp, cgroup, cô lập ARP/ICMP, phân quyền và WireGuard. Docker lab trên VPS ánh xạ UID 0 trong node sang UID 165536 trên host. Ba workstation CTF offline chạy UID 1000 trong node và `CapBnd=0`. Worker đọc RAM daemon chính qua proxy Unix giới hạn endpoint từ bản `c09d055`. Bản `08a2b40` đạt 88,36% coverage và RAM toàn VM tối đa 1.393,9 MiB trong lượt đo idle với năm node. | Hai daemon và worker vẫn dùng UID 0 ở lớp quản trị host. [Phạm vi non-root](08-security.md) |
| 10. Đóng gói và bàn giao | Bản `009564a` cài trong **379 giây** trên Ubuntu sạch, gồm cài Docker và dựng PostgreSQL mới. Bản demo có mười bài khi bật GUI và VM. Installer chuyển image managed sang daemon lab khi cấu hình socket riêng. Thư mục nộp cục bộ có PDF và video desktop **10 phút 32 giây** quay lượt cài Ubuntu mới cùng các luồng managed đã nghiệm thu. Nhánh `deploy/vps` đã có trên GitHub. [Triển khai](11-deployment.md) | Repo vẫn private và tag giữa kỳ chưa phát hành trên GitHub. Video còn thiếu cảnh điều phối tấn công managed và cảnh báo tương ứng; scenario 10 và nút Run campaign đã sẵn sàng để quay bổ sung. [Repo](https://github.com/1kkzzm/micro-cyber-range) · [Kịch bản](report/demo-script.md) |

Mốc giữa kỳ mục 3.11 có bằng chứng CLI dựng lab ba node và ping qua router. Tag `v0.5-alpha` được tạo cục bộ ở `c1fd933`, bản đã kiểm qua CLI và clone từ Git bundle. Release GitHub vẫn chưa có. [Issue 86](https://github.com/1kkzzm/micro-cyber-range/issues/86)

Kiểm lại mã của bản `4c81a68` trên Windows. Backend có **236 pass, 1 skip, 86,68% coverage** khi loại suite attack engine. Frontend có **66 pass** khi loại test AttackPanel, lint và build production đều đạt. Orchestrator có **120 pass, 1 skip, 7 deselected** với nhóm test không yêu cầu quyền đặc biệt.

### 5.1 Kiểm tra sau triển khai `500a41d`

- Edge qua HTTPS trên VPS: admin giao bài bằng giao diện, student bấm Refresh labs và start được bài.
  Terminal qua WebSocket trả UID 1000 ở cả ba workstation. API chấm đạt **20/20 flag** với tổng điểm
  từng bài lần lượt là 650, 450 và 525.
- Instructor start bài ba node từ dashboard. Ping qua router thành công, panel terminal nằm dưới tiêu đề
  và vừa khung hiển thị ở kích thước **1440 × 900** và **390 × 844**. VNC và RDP nhận được click và phím
  từ Edge qua HTTPS.
- Cảnh báo Suricata từ ping hợp lệ xuất hiện trong Edge sau 9,68 giây tính từ lúc cấu hình lại OSPF.
  Sandbox đối chứng không nhận cảnh báo. API từ chối đọc chéo với HTTP 403.
- Bài firewall: sau khi áp dụng rule, client được phép vẫn nhận HTTP 404 từ đường dẫn `/` của nginx,
  client bị cấm không kết nối được cổng 80, bộ chấm tự động cộng 100 điểm.
- Backend **245 pass, 1 skip**, coverage **87,77%**. Frontend **69 pass**. Orchestrator **121 pass,
  1 skip** trên Windows và **7 pass** trong nhóm cần quyền đặc biệt trên VM Ubuntu.

### 5.2 Hồi quy sau triển khai `e95e357`

- Edge chạy đúng lệnh đầu tiên `id -u` qua WebSocket khi bắt đầu gõ sau `Connected` trong cả ba bài
  CTF offline. API chấm được **20/20 flag**, instructor vẫn mở được terminal trong cả hai kích thước
  viewport đã thử. Các bài khai báo shell tường minh tiếp tục dùng giá trị trong topology.
- Bài firewall trả **HTTP 200** ở `/` cho cả hai client trước khi cấu hình. Sau khi áp dụng rule, nginx
  trả HTTP 200 cho client được phép, client bị cấm không kết nối được và bộ chấm cộng 100 điểm.
- Docker `userns-remap` trên daemon riêng của VM ánh xạ UID 0 sang UID 100000. **7/7 test** mạng cần
  quyền đặc biệt đạt, gồm routing, restart, teardown và mirror traffic sang IDS. [Phạm vi kiểm thử](08-security.md#43-non-root-và-userns-remap)
- Backend bản `e95e357` đạt **246 pass, 1 skip**, coverage **87,78%**.

### 5.3 Hồi quy WireGuard ở bản `558c2e4`

- Trên VM, worker và Docker proxy đi qua daemon có `userns-remap`. CTF và chấm 20 flag, routing,
  firewall, IDS và VNC/RDP hoạt động. Hai tunnel WireGuard vào đúng hai lab trùng subnet, khóa của
  lab A bị từ chối ở lab B và lưu lượng tunnel không đến được dịch vụ quản trị trên VM.
- Lượt thử đầu phát hiện `iproute2` có thể trả bản ghi link không có `ifname`. Bản `558c2e4` xử lý
  bản ghi này, đạt **4/4 test VPN** và đã được triển khai lên VPS. Phép đo tunnel trên VM áp dụng cho
  cấu hình VM. API trên VPS báo WireGuard đang tắt.

### 5.4 Kiểm thử daemon lab có ánh xạ UID

- VPS dùng `/run/cyberrange-labs.sock` cho worker và Docker proxy. UID 0 của node ánh xạ sang
  UID 165536 trên VPS. Qua HTTPS, đã kiểm lại **20/20 flag**, terminal, routing, firewall, VNC/RDP
  và IDS. Cảnh báo ICMP xuất hiện trong đúng sandbox. Client từ sandbox khác nhận HTTP 403.
- VM chạy `crange validate`, dựng lab ba node trong **0,29 giây**, ping **3/3** gói qua router rồi dọn lab.
  Sau khi khởi động lại VM, API tự trở về `ready` và test `docker run --init` giữ ánh xạ UID 100000.
  Thử restart riêng daemon lab giữ nguyên socket, image đã nạp và bridge `docker0`.
- Với lab năm node trên VM dùng hai daemon, sau 60 giây idle, ba mẫu RAM toàn host đạt tối đa
  **1.332,6 MiB** và sử dụng **0 MiB swap**. Hai subnet ping được qua router.

### 5.5 Cài lại từ mã nguồn và đo độ trễ đăng nhập

- Bản `96d46d3` cài từ checkout có `umask 077`, PostgreSQL trống và cache image trên VM. Lệnh
  `CR_SEED_DEMO=1 ./setup.sh --managed --gui` hoàn thành trong **43 giây** với socket lab riêng.
  Trước lượt cài, đã gỡ tag server trên daemon lab. Sau lượt cài, config image và thứ tự layer khớp
  với image vừa build trên daemon chính. Ba vai trò đăng nhập được, student thấy bảy bài và truy cập
  được nginx trong sandbox sử dụng image vừa nạp.
- Trên VPS, mỗi lượt đo có một client đăng nhập ba lần và một client gửi tổng cộng 12 lượt đọc
  danh sách scenario qua gateway nội bộ. Bản `6de17a3` giảm max độ trễ đọc từ **216,1** xuống
  **7,4 ms**. Median đăng nhập là **239,6 ms** với bcrypt cost 12. Test xác nhận admin vẫn có thể khóa
  tài khoản khi bcrypt đang chạy và lượt đăng nhập đang xử lý trả HTTP 401.
- Kiểm thử bản `6de17a3` đạt **248 backend pass, 1 skip**, coverage **87,83%**. Frontend đạt **69 pass**
  và build production thành công. Orchestrator đạt **121 pass, 1 skip**, kiểm 13 topology mẫu.
  OpenAPI và kiểu dữ liệu frontend sinh lại trùng với mã đã commit.

### 5.6 Đăng nhập sau khi chuyển sang Argon2id

- Bản `3a42a4c` dùng Argon2id với 32 MiB, 3 vòng và một luồng. Qua gateway nội bộ VPS, năm
  lượt tạo tài khoản với mật khẩu 128 ký tự Unicode mất tối đa **110,0 ms**. Năm lượt đăng nhập
  tài khoản mới mất tối đa **102,6 ms**. Tài khoản bcrypt thử được nâng cấp sau khi nhập đúng mật khẩu
  trong **334,1 ms** và năm lượt đăng nhập sau đó mất tối đa **103,7 ms**.
- Bản `d6c0afb` trả **HTTP 200** cho cả hai yêu cầu đăng nhập đầu tiên của cùng một tài khoản bcrypt
  khi gửi đồng thời. PostgreSQL lưu hash Argon2id. Kiểm tra lại tải danh nghĩa với tài khoản mới
  ghi nhận tạo tài khoản **100,5 ms**, ba lần đăng nhập tối đa **105,3 ms** và 12 lượt đọc scenario
  đi kèm tối đa **27,2 ms**.
- Backend đạt **250 pass, 1 skip, 87,95% coverage**. Container API ghi đỉnh RAM **137,7 MiB**
  trên giới hạn **256 MiB** trong lượt hồi quy trên VPS.

### 5.7 Điều khiển node và SSH qua trình duyệt

Trên Edge qua HTTPS, bấm Stop/Start ở node h1 và đo tới khi nhãn trạng thái đổi. Với Restart, đo
tới khi hiện `Done.`. Mỗi thao tác có ba mẫu, đối chiếu PID container và ping qua router sau Start/Restart.

| Thao tác | Max bản `8c01d64` | Max bản `74803ca` |
|---|---:|---:|
| Stop | 304,6 ms | 415,2 ms |
| Start | 341,9 ms | 270,7 ms |
| Restart | 1.759,3 ms | 562,8 ms |

Revision từ WebSocket kích hoạt lấy kết quả khi thao tác đang chạy. Polling 1.500 ms còn dùng khi
event chưa tới. SSH trong Guacamole nhận lệnh từ Edge và chạy dưới UID guest 1000. Frontend đạt
**70 pass**, lint và build production thành công.

### 5.8 Lưu lượng nền HTTP, DNS và ICMP

Instructor dùng REST khởi chạy, dừng rồi chạy lại ba profile ở 1 lượt/giây trong một sandbox VPS
có ánh xạ UID. Bắt gói trong ba cửa sổ **5 giây** trên interface riêng của node phát. Máy chủ DNS thử
chỉ phục vụ truy vấn tên miền nội bộ của lab.

| Trạng thái | Lượt mở TCP tới HTTP | DNS query / reply | ICMP echo request / reply |
|---|---:|---:|---:|
| Chạy | 5 | 6 / 6 | 5 / 5 |
| Dừng | 0 | 0 / 0 | 0 / 0 |
| Chạy lại | 5 | 5 / 5 | 6 / 6 |

### 5.9 Lab Traffic Monitoring and Service Availability

- Bản `e7d65f0` có bảng **Background traffic** cho instructor và admin. Instructor mở sandbox
  của student qua Edge, bật hai profile, quan sát TCP handshake tới web và alert SID `9000011`
  trên trang student. API danh mục và Start/Stop trả HTTP 403 khi gọi với quyền student.
- Student áp dụng firewall từ shell trên trình duyệt. Checker không ping được web, vẫn đọc được
  trang HTTP 200 và challenge được tự chấm **100 điểm**. Instructor dừng hai profile. Cửa sổ 4 giây
  sau khi dừng có 0 gói phù hợp trên interface kiểm thử.
- VPS xuất bản và giao bài cho bốn sinh viên demo. Backend **251 pass, 1 skip, 88,09% coverage**.
  Frontend **71 pass**, lint và build đạt. Suricata nạp đủ tám rule, không có rule lỗi.
- Chạy lại bài OSPF với image IDS mới. Alert SID `9000010` vào DB, WebSocket và Edge sau
  **11,39 giây** tính từ lúc áp cấu hình OSPF. Sandbox đối chứng không nhận alert và đọc chéo trả 403.

### 5.10 Trang System và Cleanup với hai Docker daemon

- Trước bản `d170ec7`, System báo nền tảng dùng 0 MiB dù có bảy service Compose. Sau khi triển khai,
  mẫu idle qua HTTPS báo **542 MiB** so với **541 MiB** từ `docker stats`. Khi lab có bốn node, một
  bridge và bốn veth, System báo **560 MiB** cho nền tảng và **28 MiB** cho sandbox. API hoạt động
  qua Docker proxy. Socket daemon chính chỉ được gắn thêm vào worker.
- Trên VM và VPS, bấm Cleanup trên Edge với tùy chọn dọn Docker storage tắt. Worker xóa một
  container mồ côi trên daemon lab. Container đối chứng có cùng nhãn trên daemon chính vẫn còn,
  lab đang chạy vẫn phục vụ HTTP 200. Student gọi System và Cleanup đều nhận HTTP 403.
- Trong lượt VPS đầu, yêu cầu HTTP gửi ngay sau trạng thái `running` bị từ chối kết nối. Lượt sau
  quan sát được HTTP 200 sau **3,72 giây**, tính cả thời gian thăm dò qua SSH.
- Trên VM, chạy thu thập mẫu với đường dẫn socket daemon chính không tồn tại. RAM nền tảng trả
  `null`, số đo sandbox và mạng vẫn có. Backend đạt **252 pass, 1 skip, 88,11% coverage**. Frontend
  đạt **71 pass**, lint và build production thành công.
- Hồi quy qua Edge trên VPS: admin giao bài cho student mới, instructor bật HTTP/ICMP, cảnh báo
  SID `9000011` xuất hiện trong phiên student. Student dùng shell cấu hình firewall, vẫn truy cập được
  HTTP và được chấm **100 điểm**. Sau khi instructor bấm Stop, cửa sổ bắt gói 4 giây không có lưu lượng thử.

### 5.11 Phục hồi yêu cầu lưu lượng nền khi Redis gián đoạn

- VM chạy bản `6fd4860`. Trong lúc Redis dừng, API nhận yêu cầu Start với HTTP 202 và giữ trạng thái
  `queued` trong PostgreSQL. Stop cho cùng profile đang chờ trả HTTP 409. Start chuyển `succeeded`
  sau **18,5 giây** tính từ lúc bắt đầu khôi phục Redis. Bắt gói xác nhận node phát ICMP.
- Khi worker dừng, API gửi một Stop vào Redis. Restart Redis đưa độ dài queue về 0. Sau khi khởi động
  lại worker, chính yêu cầu Stop đó chuyển `succeeded` trong **21,1 giây**. Cửa sổ bắt gói 4 giây
  ghi nhận 0 gói ICMP giữa hai node thử.
- Bài hồi quy xác nhận gửi trùng job đã hoàn tất chỉ gọi generator một lần, job mang mã phiên sandbox
  cũ bị hủy sau Reset và lượt phục hồi chỉ chọn yêu cầu có `kind=traffic`. Backend đạt **252 pass,
  1 skip, 88,32% coverage**.
- Trên VPS bản `6fd4860`, instructor bật HTTP/ICMP qua Edge, student nhận cảnh báo SID `9000011`
  và dùng shell hoàn thành bài firewall **100 điểm**. Cửa sổ 4 giây sau khi bấm Stop ghi nhận 0 gói
  thử. Kiểm thử gián đoạn Redis thực hiện trên VM.

### 5.12 Cài bản managed từ ZIP với PostgreSQL mới

- Giải nén phần mã nguồn dùng cho cấu hình managed vào thư mục riêng trên VM Ubuntu 24.04. VM đã có
  Docker và cache image. Lệnh `CR_SEED_DEMO=1 ./setup.sh --managed --gui` tạo `.env` mode `0600` và
  cài stack với PostgreSQL trống trong **44 giây** ở bản `53e5066`.
- Admin, instructor và student đăng nhập được. Student thấy **8 bài đã giao**, dựng lab ba node trong
  **0,22 giây**, ping **3/3** gói qua router. Teardown xóa hết container của lab thử.
- Khi dùng tên project Compose riêng, bản trước báo RAM nền tảng 0 MiB. Bản `53e5066` truyền tên project
  thực tế cho worker. System báo **519 MiB** nền tảng, so với **522 MiB** qua `docker stats` cho bảy service.
- Đã áp dụng cấu hình trên VPS. Worker lấy mẫu mới **522 MiB** với project `cyberrange` và endpoint
  readiness trả `ready`. API giữ nguyên container trong lượt cập nhật worker.

### 5.13 Quản lý tài khoản qua giao diện

- Bản `71111b3` cho phép tìm theo username hoặc email, phân trang và sửa thông tin, mật khẩu, vai trò,
  trạng thái tài khoản. Edge trên VM kiểm tạo tài khoản ở viewport 1440 px, sửa ở 390 px và chuyển trang
  với **51 tài khoản** khớp bộ lọc.
- Hai yêu cầu tạo trùng gửi đồng thời trả **201 và 409**, chỉ lưu một tài khoản. Sửa email trùng trả
  **409** và giữ email cũ. Vô hiệu hóa chặn token đã cấp. Kích hoạt lại cho phép đăng nhập bằng mật khẩu
  mới. Đổi về vai trò student làm tài khoản xuất hiện lại trong danh sách giao bài.
- Qua HTTPS trên VPS, admin giao bài **Traffic Monitoring** từ trang Scenarios và student thấy bài
  trên Dashboard. Đã dọn tài khoản và bản ghi giao bài thử. Backend **252 pass, 1 skip, 88,36% coverage**.
  Frontend **71 pass**, lint và build production đạt. OpenAPI giữ **41 đường dẫn và 51 thao tác**.
- Hồi quy cùng bản qua Edge trên VPS. Student mở shell, nhận cảnh báo IDS `9000011`, đặt rule firewall
  và được chấm **100 điểm**. HTTP tiếp tục hoạt động. Bắt gói 4 giây sau Stop ghi nhận 0 gói thử.

### 5.14 Đăng nhập đồng thời và RAM với giới hạn API 320 MiB

Đo từ client tới gateway HTTP nội bộ VPS. Mỗi phiên bản có tám nhóm, mỗi nhóm gửi đồng thời bốn
yêu cầu đăng nhập student và một GET danh sách scenario. Bốn tài khoản thử dùng Argon2id và đã
qua một lượt đăng nhập trước khi đo. RAM là đỉnh quan sát trong cửa sổ 32 lượt đăng nhập.

| Phiên bản | Xác thực song song tối đa | Đăng nhập p95 | Đăng nhập max | GET max | RAM API |
|---|---:|---:|---:|---:|---:|
| `71111b3` | 1 | 374,4 ms | 378,1 ms | 16,2 ms | 133,2 MiB |
| `6a5f7b3` | 2 | 215,2 ms | 224,2 ms | 20,5 ms | 157,5 MiB |
| `08a2b40`, lượt 1 | 4 | 148,7 ms | 151,8 ms | 45,8 ms | 221,8 MiB |
| `08a2b40`, lượt 2 | 4 | 132,6 ms | 134,2 ms | 18,1 ms | 221,7 MiB |

Giữ cấu hình Argon2id 32 MiB, ba vòng, một luồng cho mỗi lần xác thực. Giới hạn cgroup API của
`08a2b40` là 320 MiB. Không tăng `memory.events max` và `oom_kill` trong bốn lượt trên.

Trên VM Ubuntu, bản `08a2b40` dựng lab năm node gồm ba host và hai router trong **0,35 giây**.
Ping qua hai router nhận **3/3** gói. Sau 60, 80 và 100 giây idle, RAM toàn VM lần lượt là
**1.381,8 MiB**, **1.393,9 MiB** và **1.386,4 MiB**. Swap dùng 0 MiB ở cả ba mẫu. Job destroy
thành công và kiểm tra độc lập xác nhận không còn container, bridge hay veth mang ID của lab thử.
Backend đạt **252 pass, 1 skip, 88,36% coverage**.

### 5.15 QEMU trong lab managed qua serial console trên web

- Bật `CR_VM_ENABLED=1` trên VM Ubuntu x86_64 và chạy `setup.sh --managed --gui` với seed demo.
  Installer hoàn tất trong **79 giây** với cache image, nạp image QEMU vào daemon lab và xuất bản bài.
- Qua Edge, student mở Shell ở `vm1` và chạy lệnh trong guest CirrOS x86_64 với UID **1000**. API dựng
  lab trong **0,54 giây**, đăng nhập serial quan sát được sau **21,5 giây** với TCG. Ping qua router đạt
  **2/2 gói mỗi chiều**. File trong guest vẫn còn khi mở console sau Restart.
- API chỉ cho xuất bản VM khi bật tính năng, dùng Linux bridge, image quy định và shell `vm-console`.
  Kiểm thử từ chối shell của container bọc VM. Backend đạt **253 pass, 1 skip, 88,37% coverage**.
- Trên VPS ARM64 bản `2b66d83`, API dựng lab trong **0,40 giây**. Edge mở serial console của guest
  x86_64 sau **35,9 giây** với TCG, ping **2/2** gói mỗi chiều và đọc lại file đã ghi trước Restart.
  Teardown dọn container, bridge và veth. Đã bật VM trên cấu hình VPS và giao bài cho bốn student demo.

### 5.16 Cô lập hai sandbox QEMU trùng subnet trên VPS

Hai tài khoản student chạy cùng bài `example-vm-node`, cùng địa chỉ `10.0.1.10` và `10.0.2.20`.
Mỗi host gửi năm ICMP echo đến guest của mình qua router, dùng ID ICMP khác nhau để phân biệt.
Đã bắt gói trên cả bốn cổng veth của mỗi sandbox trong cửa sổ 7 giây.

| Sandbox | Cổng veth | Khung ICMP nội bộ | Lượt quan sát ARP broadcast nội bộ | ICMP từ lab khác | ARP từ lab khác |
|---|---:|---:|---:|---:|---:|
| A | 4 | 40 | 2 | 0 | 0 |
| B | 4 | 40 | 2 | 0 | 0 |

Mỗi cổng đều bắt đủ năm echo request và năm echo reply của lab mình. Cả hai student truy cập
chéo qua REST nhận **403** và mở serial WebSocket chéo nhận **4403**. Sau khi hủy A, B vẫn ping được
guest. Đã kiểm các container, bridge và veth của cả hai lab được dọn và xóa hai tài khoản thử.

### 5.17 Chấm tự động bài Recover VM Management Access

Student sửa bảng định tuyến của CirrOS qua serial console. Hai node kiểm thử nằm ở subnet quản trị
và subnet tenant. Worker chỉ ghi điểm phân vùng khi đường quản trị hoạt động trong cùng lượt check.

| Bảng định tuyến của guest | Ping từ quản trị | Ping từ tenant | Tổng điểm |
|---|---|---|---:|
| Thiếu route trả về | Thất bại | Thất bại | 0 |
| Có default route qua gateway | Thành công | Thành công | 100 |
| Chỉ có route về subnet quản trị qua gateway | Thành công | Thất bại | 200 |

Qua Edge trên VM, trang lab và tab Scoreboard cập nhật tự động ở cả hai mốc điểm. Backend đạt
**254 pass, 1 skip, 88,37% coverage**. Nhóm kiểm fixture và parser topology đạt **16 pass**.
Trên VPS bản `99d8341`, Edge cho cùng kết quả ở cả ba trạng thái và Scoreboard cập nhật trong tab
riêng. Seed giao bài cho `sv01`–`sv04`. Đã dọn sandbox và tài khoản thử.

### 5.18 Hồi quy giao bài và Shell trên VPS ở bản `99d8341`

- Edge xác nhận VPS có **10 bài đã xuất bản**. Dashboard của student mới hiển thị trạng thái chưa có bài.
  Admin giao bài từ Scenarios. Student đang đăng nhập bấm **Refresh labs**, thấy bài được giao và khởi động được sandbox.
- Instructor mới khởi động bài từ Dashboard rồi mở Shell ở h1. Panel nằm dưới tiêu đề lab, kích thước
  **752 × 432 px** ở viewport **1440 × 900** và **358 × 405 px** ở **390 × 844**. Trên viewport 390 px,
  Shell chạy lệnh thử và nút đóng ẩn panel.
- Sau khi hủy hai sandbox thử, không còn container, bridge hay veth của chúng. Hai tài khoản thử đã được
  xóa và readiness qua HTTPS trả `ready`.
- Kiểm thử cục bộ ngoài suite attack engine và AttackPanel: backend **245 pass, 1 skip, 87,30% coverage**,
  frontend **68 pass**, lint và build production đạt. Orchestrator chạy nhóm không cần quyền đặc biệt
  với **122 pass, 1 skip, 7 deselected**.

### 5.19 Mở Shell trước khi QEMU tạo socket serial

Trên VPS bản `99d8341`, Edge mở Shell sau **1,08 giây** kể từ lúc bấm Start lab. Lab đã ở trạng thái
`running` nhưng socket serial chưa có. Terminal báo lỗi và WebSocket đóng với mã **1000**.

Image VM ở bản `ace4283` chờ socket tối đa **10 giây** khi socket còn vắng. Kiểm thử
`sh images/vm/test-console.sh` đạt trên x86_64 và ARM64, gồm nhận dữ liệu khi socket xuất hiện muộn
và báo hết thời gian nếu socket luôn vắng.

| Môi trường | Mở Shell từ lúc bấm Start lab | Prompt đăng nhập CirrOS | Kết quả |
|---|---:|---:|---|
| Ubuntu x86_64, TCG | 0,49 giây | 13,05 giây | Cùng phiên WebSocket chạy lệnh với UID 1000. Ping 2/2 gói mỗi chiều. Sau Restart, mở Shell trong lúc guest boot rồi đọc lại file đã ghi. |
| VPS ARM64, TCG | 1,17 giây | 35,52 giây | Cùng phiên WebSocket chạy lệnh với UID 1000. Ping 2/2 gói mỗi chiều. Container bài thử dùng đúng image mang revision `ace4283`. |

Cả hai lượt Edge đều thấy thông báo chờ socket. Đã dọn lab, container, bridge, veth và tài khoản thử.
Readiness qua HTTPS trên VPS trả `ready`.

### 5.20 Độ trễ trang System khi chưa có mẫu CPU gần đây

Đo `GET /api/v1/admin/system` qua gateway nội bộ VPS, dùng tài khoản admin đã xác thực và bỏ thời gian
đăng nhập. Bản trước sửa chờ 250 ms khi chưa có mẫu CPU gần đây, làm request đầu mất **260,4 ms**.
Bản API `813bdd9` lấy mẫu trong 50 ms ở nhánh này. Web UI vẫn thăm dò mỗi 5 giây.

| Lượt đo | Request đầu | Năm request kế tiếp | Ngưỡng bước 4 |
|---|---:|---:|---:|
| Ngay sau khi API lên lại | 64,6 ms | 7,8–11,2 ms | < 200 ms |
| Sau 61 giây không gọi endpoint | 61,2 ms | 6,4–9,4 ms | < 200 ms |

Cả 12 response trả HTTP 200, CPU trong khoảng 0–100% và có số RAM nền tảng từ worker.
Readiness qua HTTPS trả `ready`. OpenAPI công khai khớp JSON trong repo với **41 đường dẫn và 51 thao tác**.
Backend ngoài suite attack engine đạt **246 pass, 1 skip, 87,56% coverage**.

### 5.21 Điều khiển console trên Edge desktop

Trên VPS bản web `6c90cec`, Edge ở **1440 × 900** mở hai tab Shell. **Hide consoles** thu panel cao 432 px
về thanh tab và giữ cả hai WebSocket. **Show consoles** hoặc chọn một tab mở lại panel. Lệnh chạy sau khi
mở lại đọc được biến môi trường đã đặt trong phiên Shell trước khi thu gọn.

- Nút × đóng đúng WebSocket của tab đang chọn và chuyển sang tab kế cận. Sau khi gõ `exit`,
  **Reconnect** mở phiên mới và chạy được lệnh. Đóng tab cuối ẩn panel.
- Phiên VNC giữ một WebSocket qua thao tác thu gọn và mở lại. Nút × đóng phiên.
- Cả năm phần tử của topology nằm trong canvas khi panel chuyển giữa chiều cao **280 px và 400 px**.
- Frontend ngoài suite AttackPanel đạt **68 pass**. Lint và build production đạt. Đã dọn hai sandbox,
  container, bridge, veth và tài khoản thử. Readiness qua HTTPS trả `ready`.

### 5.22 Quyền đọc RAM daemon chính của worker

Đã kiểm bản worker `c09d055` trên Ubuntu riêng và VPS. Trong cấu hình tách daemon, worker mount trực
tiếp socket daemon lab và mount thư mục chứa socket `platform-metrics` ở chế độ chỉ đọc. Proxy nghe
qua Unix socket, chạy với `network_mode: none` và `CapDrop=ALL`. Trên VPS, proxy dùng **1,8 MiB**
theo `docker stats` trong một mẫu.

- Bài thử đọc thống kê RAM của **8 service**. Docker inspect, liệt kê image, thông tin daemon
  và yêu cầu tạo container đều nhận **403** qua socket metrics.
- Qua Edge desktop, hai môi trường đều dựng lab ba node. Shell ping qua router nhận **2/2** gói.
  Snapshot trên Ubuntu ghi **539 MiB** nền tảng và **27 MiB** cho lab. Snapshot trên VPS ghi
  **515 MiB** nền tảng và **28 MiB** cho lab. Đã dọn container, bridge, veth và tài khoản thử.
- Backend ngoài suite attack engine đạt **246 pass, 1 skip, 87,56% coverage**. Readiness VPS trả `ready`.

### 5.23 Đối chứng Docker rootless và AppArmor

Thử Docker **29.1.3** trên Ubuntu 24.04, cgroup v2 với systemd và giới hạn tạo user namespace
không đặc quyền của Ubuntu vẫn bật. Dockerd rootless chạy dưới UID **1000**. Cả ba lượt dùng
`cyberrange/host:latest`, chạy tiến trình dưới UID 1000, bỏ mọi capability, bật
`no-new-privileges` và truyền profile Seccomp của dự án.

| Daemon | Tham số AppArmor | `/proc/self/attr/current` |
|---|---|---|
| Docker rootless | Mặc định | `runc (unconfined)` |
| Docker rootless | `apparmor=cyberrange-node` | `runc (unconfined)` |
| Daemon lab với `userns-remap` | `apparmor=cyberrange-node` | `cyberrange-node (enforce)` |

Cả ba lượt báo `Seccomp: 2`, `NoNewPrivs: 1` và `CapBnd: 0`. Lượt rootless với profile tường minh
chạy thành công nhưng kernel không gắn profile đó. Kết quả khớp với
[giới hạn của Docker rootless](https://docs.docker.com/engine/security/rootless/troubleshoot/#known-limitations).

`setup.sh --no-build --dev` với socket rootless dừng ở kiểm tra AppArmor. Với hai socket có hỗ trợ
AppArmor, installer đi qua điểm kiểm tra tới bước `docker compose up`. Lượt đối chứng chặn lệnh
`up` để giữ stack thử đang chạy. Đã dừng daemon rootless thử và dọn thư mục tạm.

### 5.24 Cài một lệnh từ Ubuntu sạch với GUI và VM

Lượt đầu với `86af737` giải nén archive bằng `umask 077`. File ACL trên host có quyền `0600`.
`platform-metrics` báo `Permission denied` khi HAProxy đọc file bind mount và installer dừng
ở bước khởi động Compose. Bản `009564a` đưa ACL quyền `0444` vào image. Quyền file trên host
vẫn là `0600` trong phép kiểm.

Trên đĩa Ubuntu 24.04.5 khác chưa có Docker hay thư mục dữ liệu Docker, kernel 6.8.0-147,
4 vCPU và 6 GiB RAM, lệnh dưới đây hoàn tất trong **379 giây**.

```bash
CR_VM_ENABLED=1 CR_SEED_DEMO=1 ./setup.sh --managed --gui
```

- Installer tự cài Docker 29.1.3 và Compose 2.40.3, nạp AppArmor, chạy migration và seed
  **6 tài khoản, 10 bài và 40 lượt giao bài**. Cả ba vai trò đăng nhập được. OpenAPI trên
  gateway khớp bản JSON trong repo. File `.env` có quyền `0600` và hai bài thử ACL đều đạt.
- Qua Edge desktop, lab ba node dựng trong **0,48 giây**, Shell ping **3/3** gói qua router
  và check chấm tự động đạt. Worker ghi 535 MiB RAM nền tảng và 41 MiB cho ba node ở lượt này.
- Edge mở được desktop VNC và đăng nhập guest QEMU qua serial console sau **21,7 giây** kể từ
  lúc bấm Start lab. Đã hủy ba sandbox, dọn container, bridge và veth của chúng.
- Chạy lại installer với `--no-build` giữ SHA-256 của `.env` và số tài khoản, bài, lượt giao bài.
  Readiness trả `ready`. VPS đã dùng image metrics của `009564a` và worker nhận mẫu mới sau cập nhật.

### 5.25 Kiểm AppArmor ở đường tạo lab của worker và CLI

Bản `95bcac9` kiểm khả năng AppArmor của daemon trước khi dựng lab hoặc khởi động node nếu đã
cấu hình profile. Trên Ubuntu, orchestrator từ chối daemon rootless trước khi tạo bridge hoặc
container. Với daemon lab dùng `userns-remap`, lab ba node dựng trong **0,51 giây**, ping
**3/3** và node dùng `cyberrange-node (enforce)`.

Trên VPS, Edge tạo lab ba node trong **0,44 giây** và ping **3/3** qua router. **Node Restart** giữ
container và file đánh dấu. **Sandbox Reset** thay container rồi phục hồi định tuyến. Node ở cả
hai lượt đều báo `cyberrange-node (enforce)`. Đã dọn container, bridge, veth và tài khoản thử.

Kiểm thử backend mô phỏng daemon không hỗ trợ AppArmor khi có yêu cầu Reset và xác nhận worker
giữ dữ liệu runtime để có thể dọn lab. Backend ngoài suite attack engine đạt **246 pass, 1 skip**,
coverage **87,56%**. Orchestrator đạt **123 pass, 1 skip**, với 7 bài cần đặc quyền để kiểm riêng.

### 5.26 Đo lại độ trễ VNC/RDP trên Edge desktop

Edge trên Windows dùng viewport 1440 × 1080, kết nối qua VMware NAT đến guest Ubuntu với desktop
1024 × 768. Chương trình X11 ghi thời điểm nhận input và đổi màu một pixel. Trình duyệt ghi thời điểm
gửi input và nhận màu mới trên canvas. RTT hiệu chỉnh đồng hồ nằm trong khoảng 0,30–0,59 ms.

| Cấu hình image desktop | Mẫu | Canvas tối đa | Mẫu canvas ≥ 150 ms |
|---|---:|---:|---:|
| Image đang phát hành, lượt VNC/RDP | 180 | 187,4 ms | 2 |
| Image đang phát hành, lượt phím VNC bổ sung 1 | 90 | 260,8 ms | 2 |
| Image đang phát hành, lượt phím VNC bổ sung 2 | 90 | 75,3 ms | 0 |
| Image thử `-nonap`, phím VNC | 90 | 78,1 ms | 0 |
| Image thử `-nonap`, phím VNC lặp lại | 180 | 287,8 ms | 1 |

Với image đang phát hành, input đến X11 tối đa **71,2 ms** trên 360 mẫu. Ở lượt VNC/RDP, click VNC
tối đa **78,3 ms** và RDP tối đa **88,7 ms** trên canvas. Các mẫu vượt ngưỡng console trình duyệt
đều là phím VNC. Ước lượng các chặng từ bản ghi loopback dựa trên payload VNC gửi ra đầu tiên sau
sự kiện, cho thấy có độ trễ cả ở chặng X11 → VNC và ở các chặng sau đó.

Biến thể `-nonap` dùng trung bình 1,64% một lõi lúc idle và phím đầu tiên sau 30 giây idle có phản hồi
55,6 ms. Mẫu 287,8 ms trong lượt lặp lại gồm khoảng 57,0 ms đến X11, 202,0 ms từ X11 đến VNC,
26,2 ms từ VNC đến đồng bộ phía trình duyệt và 2,7 ms đến canvas. Giữ image gốc trên VM thử.

### 5.27 Đối chứng TigerVNC trên Edge desktop

Bản `dade020` chạy XFCE trên X server tích hợp RFB của TigerVNC. Kích thước guest giữ ở
1024 × 768. Đo từ Edge viewport 1440 × 1080 qua VMware NAT như mục 5.26. Mỗi lượt chuẩn gồm
90 phím, 30 click giữa và 30 click ở rìa cửa sổ thử cho mỗi giao thức VNC và RDP, sau các
mẫu làm nóng. Lượt image phát hành có thêm một phím sau 30 giây idle.

| Image | Mẫu | Input tối đa tại X11 | Canvas p95 | Canvas tối đa | Canvas ≥ 150 ms |
|---|---:|---:|---:|---:|---:|
| Xvfb và x11vnc | 300 | 59,5 ms | 78,1 ms | 186,0 ms | 2 |
| TigerVNC thử, hai lượt | 600 | 67,9 ms | 54,6 ms | 121,0 ms | 0 |
| TigerVNC build từ `dade020` | 301 | 69,5 ms | 54,9 ms | 178,2 ms | 1 |

Phím đầu tiên sau idle hiện trên canvas sau **28,0 ms**. Ở lượt riêng dùng build chính
thức và bắt gói loopback, 180 phím VNC có canvas tối đa 104,6 ms. Ước lượng chặng của
mẫu 104,6 ms gồm 31,0 ms đến X11, 49,5 ms đến payload VNC đầu tiên, 17,1 ms đến đồng
bộ của trình duyệt và 7,0 ms đến canvas. Cgroup ghi tám lần throttle, tổng 914.460 µs
trong cửa sổ đo.

Thử riêng trên VM với cùng tỷ lệ 0,5 lõi, rút chu kỳ cgroup từ 100 ms xuống 20 ms.
Trong 180 phím VNC, X11 tối đa 22,0 ms và canvas tối đa 103,2 ms. Chặng VNC đến
đồng bộ trình duyệt của mẫu đó khoảng 82,2 ms. Cgroup ghi 11 lần throttle, tổng
92.462 µs trong cửa sổ đo. Bản triển khai giữ chu kỳ hiện tại.

Image build trực tiếp trên AMD64 và ARM64 qua smoke test kiểm thiếu mật khẩu, UID
mặc định 1000, mạng `none`, listener vòng lặp yêu cầu VNC Auth và dừng bằng
SIGTERM. Trên VPS, lab mới dùng image ARM64 của `dade020` và AppArmor enforce.
Edge nhận hình, phím và chuột ở VNC/RDP qua HTTPS. SSH chạy lệnh với UID 1000.
UID 1000 trong node không đọc được tệp VNC Auth của listener UID 1001.
Đã hủy lab, dọn tài khoản thử và kiểm readiness công khai.

### 5.28 Lượt quay trên Ubuntu sạch

VM Ubuntu 24.04.5 mới chưa có Docker. Bản `dade020` chạy lệnh cài có GUI
và VM trong **460,4 giây**. Edge desktop trên cùng stack ghi các cảnh import YAML,
preview, publish, giao bài và cập nhật Dashboard. Video cũng ghi ping ba node,
thu và đóng phiên Shell/VNC, cấu hình OSPF với cảnh báo thụ động SID 9000010,
nộp flag tăng 25 điểm và hủy bốn sandbox. Đối chiếu từng ID sau hủy ghi nhận
0 container, bridge hoặc veth còn lại.

Bản MP4/H.264 1920 × 1080 dài **632,5 giây**, đã giải mã toàn bộ để kiểm lỗi
và kiểm hình các cảnh chính. Video có phụ đề tiếng Việt. Phần mô phỏng điều phối
tấn công tự động của spec vẫn là mục mở.

### 5.29 Adversary campaign trên luồng managed (triển khai 08/12/2026)

Lượt này ghi phần **triển khai** cho mục 7 của bảng đối chiếu: policy managed trước đây từ chối mọi
topology khai báo `attacks` tại `backend/app/services/routing_policy.py`, nên panel Red Team chỉ dùng
được khi gọi Orchestrator trực tiếp. Thay đổi gồm:

- `routing_policy.py` nhận node `kind: attacker` với image allowlist (`cyberrange/attacker`,
  `cyberrange/attacker-msf` khi bật `CR_MSF_ENABLED=1`), `student_access: false`, console `none` hoặc
  `sh`/`bash`; kiểm `script` theo image, giá trị `args`, `mitre` và buộc `target`/`url` nằm trong
  subnet của topology. Check `port_open`/`port_closed` nhận thêm nguồn attacker cho TCP 22 và 80.
- `topologies/scenario-10-adversary-campaign`: 4 node managed, ba attack nmap/hydra/hping3 trên
  segment có sensor; challenge `block-red-team` chặn có chọn lọc với check ẩn từ `canary`.
- `topologies/scenario-11-msf-payload`: gắn payload Metasploit thật (`msf_ssh_login.sh`,
  `timeout_seconds: 900`) vào scenario, chỉ publish/seed khi `CR_MSF_ENABLED=1`.
- Panel Red Team có nút **Run campaign** gọi `POST /sandboxes/{id}/campaign/run`; route ghi audit
  `attack.run` và `campaign.run`. Worker vẫn dựng `chain` theo thứ tự YAML và phát `campaign.started`.
- `setup.sh` build image `attacker` trong chế độ managed và thêm `attacker-msf` khi bật biến msf.
- `scripts/e2e_managed_adversary.py` là UAT qua API: import/publish, giao bài, tạo sandbox, chạy
  campaign, đọc SID 9000001/9000002/9000003 rồi teardown và ghi JSON.

Kiểm thử tự động trên Windows (Python 3.12, không có Docker/linux-bridge): backend **292 pass,
1 skip, 78% coverage**; `routing_policy.py` đạt **87%** và 27 ca mới trong
`backend/tests/test_managed_adversary.py`. Sáu lỗi còn lại đều thuộc fixture `tmp_path` vì sandbox của
máy kiểm chặn thư mục tạm, không liên quan mã. Frontend **91 pass/14 file**, `tsc`, ESLint và build
production đạt. Nhóm test topology của orchestrator **17 pass**, gồm 9 topology mẫu (hai mẫu mới được
thêm vào danh sách).

**Còn mở.** Chưa có lượt đo runtime sau thay đổi vì máy soạn thay đổi không chạy được Docker và
linux-bridge. Trên host Ubuntu có IDS mirror, chạy:

```bash
uv run python scripts/e2e_managed_adversary.py \
    --instructor teacher --instructor-password '...' \
    --student sv01 --student-password '...'
```

Kết quả cần ghi vào `docs/report/data/managed-adversary-uat.json` gồm thời gian provision, tổng thời
gian campaign, ba chữ ký IDS và teardown. Khi có file này, cập nhật lại cột 7 của bảng đối chiếu.

### 5.30 Defense theo lượt tự động (training academy, 08/12/2026)

Phần defense của nhánh `feat/training-academy` chạy theo lượt thay vì chỉ campaign thủ công:

- Topology có khối `defense` (`rounds`, `round_seconds`, `attack_keys`, `sla`, `defense`,
  `points`); scenario 10 khai báo ba lượt × 90 giây, 10 điểm SLA + 10 điểm Defense.
- `backend/app/workers/tasks/defense.py`: Beat `schedule_defense_rounds` (10 giây) mở lượt kế tiếp;
  `start_defense_round` ghi lượt và chạy lại các attack tự động qua chain hiện có;
  `evaluate_defense_round` chấm SLA (máy hợp lệ vẫn vào được) và Defense (máy bị hạn chế bị chặn),
  lưu điểm từng lượt vào bảng `defense_rounds` để không mất điểm các lượt trước.
- `GET /sandboxes/{id}/defense` trả cấu hình và lịch sử; panel **Blue Team rounds** trong LabPage
  hiển thị trạng thái, điểm SLA/Defense và tổng điểm. WebSocket phát `defense.round_started` và
  `defense.round_finished`.
- Policy managed kiểm cả hai check của khối `defense`, nên không thể lách bằng check ẩn trong cấu
  hình lượt.

Kiểm thử: backend **301 pass, 1 skip** trên Windows; 7 ca mới trong
`backend/tests/test_defense_rounds.py` (schema/policy, start/evaluate với runtime giả, lịch lượt kế
tiếp và API). Sáu lỗi còn lại vẫn chỉ do fixture `tmp_path` bị sandbox chặn. **Chưa có lượt đo
runtime**: cần stack có Celery worker + Beat và image attacker/target để xác nhận thời gian ba lượt,
điểm SLA/Defense và panel trên trình duyệt.

### 5.31 Challenge nâng cao và A/D web service (09/12/2026)

- Bộ CTF nâng cao được tách thành ba scenario standalone: `modern-ctf-crypto` (RSA common modulus
  + nonce reuse), `modern-ctf-reverse` (license checker), `modern-ctf-forensics` (nginx log). Mỗi
  user nhận artifact sinh từ flag HMAC; generator nằm trong `orchestrator/topology/artifacts.py`.
- A/D mới `ad-web-service`: target `cyberrange/webapp` có SQLi, attacker chạy `sqli_probe.sh`,
  checker `http_ok` (canary) + `http_exploit` (attacker, fail nếu còn `CR{...}`). Ba lượt × 120
  giây, 15 + 15 điểm/lượt; flag inject vào `/app/data/flag.txt`.
- Lượt thử trên Docker Desktop (linux-bridge): sandbox A/D provision sang `RUNNING`; SQLi trả flag
  `CR{...}`; sau khi chặn IP attacker bằng `iptables` trên target, canary vẫn nhận HTTP 200 và
  check `protect-shop` chuyển `solved=true` (300 điểm). Lượt defense 1 ghi **SLA PASS + Defense
  PASS = 30 điểm**; lượt 2 tự mở tiếp.
- Kiểm thử: backend **315 pass, 1 skip, coverage 78%**. Bộ mới gồm `orchestrator/tests/test_artifacts.py`
  (5 ca), `backend/tests/test_http_defense.py` (4 ca) và `backend/tests/test_advanced_ctf.py` (3
  scenario). Chưa đo lại trên VPS Ubuntu; các số provision/latency của 5.29 vẫn giữ nguyên.



