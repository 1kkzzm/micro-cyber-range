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
| 2 | RAM idle 5 node | < 2.5 GB | `scripts/bench_resources.sh --runs 3 --idle 60 --gap 20` | 1 sandbox RUNNING, idle 60 s, `docker stats` tổng sandbox + platform, 3 lần → mean ± sd | `resources_*.csv` |
| 2b | Giới hạn cgroup có hiệu lực | memory/cpu/pids = DSL | `scripts/test_resource_limits.sh` | đối chiếu `memory.max`, `memory.swap.max=0`, `cpu.max`, `pids.max` với DSL; fork bomb, ăn RAM, ăn CPU trong 1 node → chỉ node đó bị giới hạn | `cgroup_limits_*.csv` + log |
| 3 | Isolation | 0% leak | `scripts/test_isolation.sh` | 2 sandbox cùng topology (trùng IP), ping/nmap/ARP chéo + pcap | log + `isolation_B.pcap` |
| 4a | Terminal latency | < 100 ms | `tests/e2e/test_latency.py` | 200 lần gửi 1 ký tự, đo echo round-trip, báo p50/p95/p99 | `terminal_latency.csv` |
| 4b | Graph status update | < 1 s | log frontend | ghi `performance.now()` khi nhận WS `node.status` và khi Cytoscape render; so `ts` server | ảnh chụp console |
| 5a | Coverage backend | ≥ 70% | pytest-cov | `cd backend && uv run pytest` | `coverage.xml` |
| 5b | OpenAPI | có, sạch | `make openapi` | CI kiểm tra đồng bộ | `docs/api/` |
| — | API latency | < 200 ms | `tests/e2e/test_api_latency.py` (TODO) | 500 request GET phổ biến, p95 | `api_latency.csv` |
| — | Teardown sạch | 0 mồ côi | `ip -o link \| grep -cE ' c[bv][0-9a-f]{6}'` | sau mỗi lần bench | log |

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
