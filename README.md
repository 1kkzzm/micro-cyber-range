# Micro Cyber Range

Nền tảng thực hành mạng và an ninh mạng nhiều người dùng vận hành gọn trên **một máy chủ Linux duy nhất** (Ubuntu 22.04 / 24.04). Giảng viên khai báo sơ đồ mạng cô lập bằng tệp YAML/JSON/ZIP, kích hoạt chiến dịch tấn công Red Team có kiểm soát và theo dõi tiến độ cả lớp theo thời gian thực. Sinh viên thao tác trực tiếp trên trình duyệt qua WebTerminal, màn hình đồ họa Guacamole hoặc đường hầm WireGuard để thực hành định tuyến động, phòng thủ tường lửa, giám sát xâm nhập thụ động và giải bài tập cờ động CTF.

> **Đồ án Tổng hợp Mạng Máy tính** — Khoa Khoa học và Kỹ thuật Máy tính, Trường Đại học Bách khoa, ĐHQG-HCM
> *"Research and Build a Software Simulation of a Virtual Training Ground for Learning and Research on Networking and Cybersecurity"*

[![Demo Video](https://img.shields.io/badge/Video_Demo-Google_Drive_(10%3A46)-1E4D79?style=for-the-badge&logo=googledrive&logoColor=white)](https://drive.google.com/file/d/1XqWzz49SCFa1iZBK9g2tjEBxoD_l8OZk/view?usp=sharing)
![Platform](https://img.shields.io/badge/Platform-Ubuntu_22.04_%2F_24.04-0F766E?style=for-the-badge)
![Tests](https://img.shields.io/badge/CI_Tests-541_Passed_(90.90%25_Backend)-2B6CB0?style=for-the-badge)

---

## Video Demo

- **Xem video demo trực tiếp trên Google Drive:** [Micro Cyber Range — Live Demo (10:46)](https://drive.google.com/file/d/1XqWzz49SCFa1iZBK9g2tjEBxoD_l8OZk/view?usp=sharing)

Video quay trực tiếp 100% trên máy chủ Linux thật qua ba vai trò (`admin`, `instructor`, `student`), bao gồm:
1. **Kiểm tra hạ tầng & soạn thảo IaC:** Rà soát tài nguyên sạch về `0`, kiểm định ngữ nghĩa YAML (chặn trùng subnet / lệch CIDR với HTTP `422`), xem trước sơ đồ Cytoscape và giao bài cho sinh viên.
2. **Diễn tập sự cố Red Team & Suricata IDS:** Cấp phát thao trường cô lập 4 nút, kiểm chứng phân quyền RBAC ở mức thiết bị, kích hoạt chiến dịch tấn công 3 chặng chuẩn MITRE ATT&CK (`T1046` → `T1110.001` → `T1498`), nhận cảnh báo Suricata thụ động theo thời gian thực qua WebSocket và cấu hình `iptables` chọn lọc vượt bẫy kiểm tra ẩn Canary (`+250 điểm`).
3. **Định tuyến lõi đa router FRRouting OSPF:** Mở song song đa tab WebTerminal (`west-host` và shell định tuyến `vtysh` trên `r3`) trên mạng tam giác 3 router / 5 phân đoạn, khôi phục OSPF Area 0 hội tụ `Full` và tự động nghiệm thu (`+200 điểm`).
4. **Cờ động HMAC độc bản & chống đạo bài trực tiếp:** `sv01` giải mã Base64 nộp cờ (`+50 điểm`), `sv02` sao chép cờ của `sv01` nộp bị từ chối tức thì và bị truy vết đích danh dưới bộ lọc **Anti-plagiarism** trên nhật ký kiểm toán; xuất bảng điểm CSV và thu hồi sạch tài nguyên về `0`.

---

## Giao diện thực tế

| Diễn tập Red Team, WebTerminal & Suricata IDS (`250 PTS`) | Định tuyến lõi 3 Router FRRouting OSPF (`vtysh` + Đa tab) |
|---|---|
| ![Lab Workspace Adversary](docs/assets/workspace-adversary.png) | ![Lab Workspace OSPF](docs/assets/workspace-ospf.png) |

| Nhật ký kiểm toán bất biến & Phát hiện đạo bài (`Anti-plagiarism`) |
|---|
| ![Audit Anti-plagiarism](docs/assets/audit-anti-plagiarism.png) |

---

## Tính năng chính

| Nhóm chức năng | Mô tả & Công nghệ sử dụng |
|---|---|
| **Soạn thảo & trực quan hóa IaC** | Nhập/sửa kịch bản YAML, JSON, gói nén ZIP; bộ phân tích tuyến tính chống bom bí danh; kiểm định ngữ nghĩa subnet/CIDR và dựng đồ thị mạng tương tác (`React`, `TypeScript`, `Cytoscape.js`, `CodeMirror`). |
| **Cô lập mạng & hạ tầng lõi** | Cầu nối Linux lớp 2 không địa chỉ IP (`pyroute2`, `netns`, `veth`), tường lửa cô lập nội cầu `CR-FORWARD`, gia cố container 5 lớp (`cap_drop=ALL`, `seccomp`, `AppArmor`, `cgroups v2`, user namespace) và nút máy ảo nhẹ `QEMU` (`KVM`/`TCG`). |
| **Truy cập thiết bị đa phương thức** | Đầu cuối web song song đa tab (`xterm.js`, WebSocket nhị phân), màn hình đồ họa trong trình duyệt (`Apache Guacamole` VNC/SSH/RDP qua chuyển tiếp TCP tạm), và đường hầm `WireGuard` cô lập theo môi trường. |
| **Định tuyến & lưu lượng nền** | Bộ định tuyến `FRRouting` hỗ trợ định tuyến tĩnh, OSPF, eBGP với giao diện `vtysh`; bộ sinh lưu lượng nền HTTP, DNS, ICMP qua hàng đợi tác vụ `Celery`. |
| **Red Team & giám sát IDS thụ động** | Động cơ chiến dịch tấn công có kiểm soát theo danh sách trắng 3 tầng (`nmap`, `hydra`, `hping3`, tùy chọn Metasploit); cảm biến `Suricata IDS` nhận lưu lượng nhân bản thụ động ở tầng nhân (`tc mirred`) và đẩy cảnh báo qua WebSocket. |
| **Chấm điểm & chống gian lận** | Hỗ trợ cờ tĩnh, cờ động `HMAC-SHA256` độc bản theo từng môi trường, kiểm tra tự động định kỳ kèm kiểm tra ẩn (Canary), tự động ghi nhận hành vi chia sẻ cờ trái phép, bảng xếp hạng thời gian thực, ma trận tiến độ lớp và xuất CSV chống chèn công thức. |
| **Xác thực, phân quyền & kiểm toán** | Băm mật khẩu `Argon2id`, giới hạn tần suất cửa sổ trượt trên `Redis`, xoay vòng cookie làm mới dùng một lần, thu hồi phiên tức thời đa kênh theo phiên bản token, cổng lọc quyền Docker (`docker-socket-proxy`) và nhật ký kiểm toán bất biến. |

---

## Kiến trúc tổng thể

```text
Browser (React SPA · Cytoscape · xterm.js)
        │ HTTPS / WSS
        ▼
  Nginx Reverse Proxy
        │
        ▼
  FastAPI (REST + WebSocket) ──► PostgreSQL 17 (trạng thái, điểm, kiểm toán)
     │    │    │             ──► Redis 7.4 (hàng đợi, Pub/Sub, vé WS, rate-limit)
     │    │    └─► Apache Guacamole (guacd · mạng nội bộ desktop-control)
     │    └──────► Docker Socket Proxy (chỉ mở exec/inspect cho WebTerminal & TCP relay)
     │
     ▼ Celery Worker (tách đặc quyền qua bộ điều phối hạ tầng)
     ├──► Proxy số liệu nền tảng (Unix socket chỉ đọc CPU/RAM/bộ đếm)
     └──► Orchestrator (Docker SDK + pyroute2/netlink + nftables/iptables + tc mirred)
                └──► Sandbox cô lập: Linux bridge (0 IP) · veth · Container/QEMU · Suricata
                           ▲
                           └──── WireGuard VPN (tùy chọn truy cập trực tiếp mạng lab)
```

Chi tiết kiến trúc: [docs/03-architecture.md](docs/03-architecture.md) · Thiết kế mạng: [docs/04-network-design.md](docs/04-network-design.md) · Bảo mật: [docs/08-security.md](docs/08-security.md).

---

## Cài đặt & chạy nhanh

### 1. Triển khai trọn gói trên Ubuntu 22.04 / 24.04

Chạy trong thư mục mã nguồn của máy chủ Linux:

```bash
CR_SEED_DEMO=1 ./setup.sh --managed --gui
```

- Truy cập ứng dụng tại `http://localhost:8080`.
- Sinh viên chọn **Create account** ở trang đăng nhập hoặc mở [trang đăng ký](http://localhost:8080/register). Sau khi đăng nhập, gửi tên tài khoản cho giảng viên để nhận bài.
- Giảng viên vào **Scenarios**, tìm bài theo tên hoặc slug, chọn **Publish** nếu bài còn ở dạng nháp, rồi chọn **Assign**. Sinh viên có thể bấm **Refresh labs** trong **My labs** để thấy bài ngay. Hạn nộp hiển thị theo múi giờ của trình duyệt.
- Trình cài đặt tự in mật khẩu khởi tạo cho tài khoản `admin`, giảng viên `teacher` và các sinh viên mẫu `sv01`–`sv04`.
- Tùy chọn mở rộng:
  - `CR_VM_ENABLED=1`: kích hoạt thêm các kịch bản máy ảo nhẹ QEMU kèm serial console trên trình duyệt.
  - `CR_MSF_ENABLED=1`: build thêm image `attacker-msf` và nạp kịch bản tấn công Metasploit.
- Hướng dẫn triển khai & xử lý sự cố chi tiết: [docs/11-deployment.md](docs/11-deployment.md).

### 2. Môi trường phát triển cục bộ

Xem chi tiết tại [docs/10-dev-workflow.md](docs/10-dev-workflow.md):

```bash
make install     # Cài đặt thư viện Python (uv sync) và Frontend (npm ci)
make test        # Chạy unit test cho backend, orchestrator và frontend
make dev-up      # Khởi động API (:8000), PostgreSQL, Redis và Celery worker
make fe          # Khởi động giao diện phát triển Vite (:5173)
make help        # Liệt kê đầy đủ các lệnh hỗ trợ
```

---

## Kết quả kiểm thử & đánh giá chính

| Hạng mục kiểm chứng | Kết quả thực đo | Mục tiêu |
|---|---|---|
| Kiểm thử tự động CI | **541 ca đạt** (`313` backend · `90,90%` coverage, `128` orchestrator, `100` frontend) + `33/33` gia cố | Coverage backend ≥ 70% |
| Cô lập mạng L2/L3 trùng IP | **0% rò rỉ** (`0 / 3.135` khung mạng giữa hai sandbox trùng CIDR; `0` rò rỉ trên cặp VM QEMU) | 0% rò rỉ |
| Thời gian cấp phát | **0,66–0,88 s** (5 nút API), **2,57 ± 0,14 s** (7 nút OSPF + IDS), **5,83 ± 0,74 s** (5 nút WAF + IDS) | < 15 s |
| Dấu chân bộ nhớ RAM | **1.145,1 ± 13,8 MiB** (tối đa `1.155,2 MiB`, `0 MiB` swap toàn máy chủ; `595,1 MiB` tổng container VPS) | < 2.560 MiB |
| Độ trễ tương tác (p95) | WebTerminal **1,30 ms**, WebSocket **5 ms**, REST 4-client **6,23–25,72 ms**, Cytoscape **28 ms**, Guacamole **54,9 ms** | Đạt toàn bộ ngưỡng |

Chi tiết phương pháp đo và toàn bộ số liệu gốc: [docs/09-testing-benchmarks.md](docs/09-testing-benchmarks.md).

---

## Cấu trúc kho mã nguồn

```text
├── backend/              FastAPI REST/WebSocket API, mô hình dữ liệu, tác vụ Celery, Alembic, kiểm thử
├── orchestrator/         Bộ phân tích YAML DSL, động cơ cấp phát, điều khiển cầu nối Linux/QEMU, CLI crange
├── frontend/             Giao diện React + TypeScript + Tailwind + Cytoscape.js + xterm.js + Guacamole
├── images/               Dockerfile các nút: host, router (FRR), server, ids (Suricata), waf, webapp,
│                         attacker, attacker-msf, traffic, desktop (VNC/XFCE), vm (QEMU), vpn (WireGuard)
├── topologies/           Kịch bản thực hành mẫu (OSPF, WAF/SQLi, CTF, Web Policy, SOC, Traffic, VM, Adversary, MSF)
├── deploy/               Cấu hình Nginx, tường lửa cô lập, hồ sơ AppArmor, seccomp và dịch vụ triển khai
├── scripts/              Công cụ seed dữ liệu, xuất OpenAPI, kiểm thử cô lập, gia cố và đo hiệu năng
├── tests/                Kiểm thử tích hợp, đầu cuối (E2E) và bộ đo độ trễ
├── docs/                 Tài liệu kiến trúc, mạng, DSL, API OpenAPI, bảo mật, ADR và kết quả benchmark
├── docker-compose.yml    Cấu hình triển khai trọn bộ trên một máy chủ Linux
├── setup.sh              Trình cài đặt tự động một lệnh
└── Makefile              Các lệnh phát triển và kiểm thử nhanh
```

---

## Nhóm thực hiện

- **Giảng viên hướng dẫn:** Nguyễn Lê Duy Lai, PhD

| Vai trò | Thành viên | MSSV | Phạm vi phụ trách chính |
|---|---|---|---|
| **Vai trò A** | Trần Văn Thiên Kim | `2411816` | Lõi ảo hóa mạng Linux (`netns`, `veth`, Linux bridge), tường lửa cô lập, nút máy ảo nhẹ QEMU, gia cố 5 lớp và trình cài đặt một lệnh. |
| **Vai trò B** | Lê Bảo Tấn Phong | `2412635` | Đặc tả hạ tầng YAML/ZIP, kiểm định ngữ nghĩa, vòng đời sandbox bất đồng bộ chịu lỗi, định tuyến FRRouting, nền tảng giảng dạy và giao diện tác chiến. |
| **Vai trò C** | Trần Tấn Phát | `2412610` | Xác thực Argon2id, xoay vòng và thu hồi phiên tức thời đa kênh, truy cập đa phương thức (`xterm.js`, Guacamole, WireGuard), WebSocket và cổng lọc Docker. |
| **Vai trò D** | Lê Hoàng Long | `2411915` | Cảm biến Suricata IDS thụ động, động cơ tấn công Red Team có kiểm soát, chấm điểm tự động kèm kiểm tra ẩn & chống đạo bài, kiểm toán và đánh giá định lượng. |

---

## Tài liệu kỹ thuật

Xem mục lục đầy đủ tài liệu thiết kế, đặc tả API và biên bản kiểm thử tại [docs/README.md](docs/README.md).
