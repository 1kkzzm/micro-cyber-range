# 05 — Topology DSL (`apiVersion: cyberrange.io/v1`)

> Nguồn sự thật: `orchestrator/orchestrator/topology/schema.py`. Đổi schema → sửa file này + test.
> Validate nhanh: `uv run crange validate <file.yaml>` hoặc nút **Validate** trong editor web.

## 1. Khung tổng quát

```yaml
apiVersion: cyberrange.io/v1     # bắt buộc
kind: Lab                        # bắt buộc
metadata: {...}                  # bắt buộc
defaults: {...}                  # tùy chọn
networks: [...]                  # bắt buộc (≥ 0 phần tử)
nodes: [...]                     # bắt buộc, 1..10 phần tử
monitoring: {...}                # tùy chọn — IDS
traffic: [...]                   # tùy chọn — traffic hợp lệ nền
attacks: [...]                   # tùy chọn — kịch bản Red Team
challenges: [...]                # tùy chọn — chấm điểm
```

Field lạ → **lỗi** (`extra="forbid"`), để bắt lỗi gõ sai tên.

## 2. `metadata`

| Field | Kiểu | Mặc định | Ràng buộc |
|---|---|---|---|
| `name` | string | — | `^[a-z0-9][a-z0-9-]{1,62}$`, duy nhất (= slug scenario) |
| `title` | string | — | |
| `description` | string | `""` | |
| `difficulty` | `easy\|medium\|hard` | `medium` | |
| `estimatedMinutes` | int | 60 | 5–600 |
| `tags` | list[string] | `[]` | |

## 3. `defaults.resources` / `nodes[].resources`

| Field | Kiểu | Mặc định | Ràng buộc |
|---|---|---|---|
| `cpus` | float | 0.25 | (0, 2] |
| `memory` | string | `128m` | `<số><k\|m\|g>` |
| `pids` | int | 256 | 32–4096 |

## 4. `networks[]`

| Field | Kiểu | Ghi chú |
|---|---|---|
| `name` | string | `^[a-z][a-z0-9-]{0,19}$`, duy nhất |
| `subnet` | CIDR | tùy chọn; nếu có, mọi IP trên network phải thuộc subnet |
| `description` | string | |

## 5. `nodes[]`

| Field | Kiểu | Mặc định | Ghi chú |
|---|---|---|---|
| `name` | string | — | như tên network; dùng làm hostname |
| `kind` | `router\|host\|server\|attacker\|ids\|traffic\|desktop\|vm\|vpn` | — | quyết định capabilities (xem `08-security.md`). Node `vm` và `vpn` có quy tắc riêng bên dưới. |
| `image` | string | — | thường là `cyberrange/<kind>:latest` |
| `resources` | object | `defaults.resources` | |
| `interfaces[]` | `{name: ethN, network, ip?}` | `[]` | `eth1`..`eth15` (eth0 không dùng); `ip` dạng CIDR, bỏ trống = không L3 |
| `routes[]` | `{dst: default\|CIDR, via: IP}` | `[]` | |
| `files[]` | `{src, dst, mode="0644"}` | `[]` | `src` tương đối với thư mục chứa YAML |
| `exec[]` | list[string] | `[]` | chạy theo thứ tự SAU khi mạng sẵn sàng |
| `env` | map | `{}` | |
| `console` | `{type: shell\|vnc\|none, shell?, user?}` | shell | Mặc định `/bin/bash` với image host và server tích hợp khi mở console qua web. Các image khác mặc định `/bin/sh`. |
| `student_access` | bool | `true` | `false` = student thấy trên graph nhưng không mở được console |
| `vm` | `{memory="256m", vcpus=1}` | — | chỉ cho `kind: vm`: RAM guest (64m–512m), số vCPU (1–2) |

### 5.1 Node `kind: vm` (VM nhẹ QEMU/KVM)

```yaml
  - name: vm1
    kind: vm
    image: cyberrange/vm:latest          # QEMU + guest CirrOS (kernel Linux riêng)
    resources: { cpus: 1.0, memory: 64m } # container = max(memory, vm.memory + 128m)
    vm: { memory: 128m, vcpus: 1 }
    interfaces:
      - { name: eth1, network: lan2, ip: 10.0.2.20/24 }   # IP gán TRONG guest
    routes:
      - { dst: default, via: 10.0.2.1 }                    # route cũng nằm trong guest
    console: { type: shell, shell: vm-console }            # serial console của guest
```

- Mạng giống mọi node: orchestrator gắn `ethN` vào bridge của segment. Trong container, `ethN` nối
  với NIC của guest (tap + `tc mirred`); `interfaces[].ip` và `routes[]` được cấu hình **bên trong
  guest** (seed NoCloud), netns của container không có IP.
- Có `/dev/kvm` → KVM (guest trả lời ping ~4 s sau `crange up`); không có → TCG (~19 s).
- Không hỗ trợ trên node VM: `files`, `exec`, flag `inject`, `check` chạy trên node VM, `traffic.from`
  là VM — các thao tác này chạy bằng `docker exec`/`put_archive` vào container QEMU, không vào guest.
- Đăng nhập guest CirrOS: `cirros` / `gocubsgo`.

### 5.2 Node `kind: vpn` (WireGuard)

Topology quản lý có thể khai báo một VPN node trên một segment IPv4
với driver `linux-bridge`. Worker dùng subnet của segment để giới hạn
`AllowedIPs` và forwarding. Node dùng `cyberrange/vpn:latest`,
`console: { type: none }` và `student_access: false`. Node VPN không nhận
`exec`, `files`, `env` hoặc `routes`. Xem [thiết kế C14](pr/feat-93-managed-wireguard.md)
và [topology mẫu](../topologies/examples/managed-wireguard.yaml).

## 6. `monitoring.ids`

```yaml
monitoring:
  ids:
    node: ids            # node kind=ids
    networks: [lan-b]    # segment được mirror sang IDS
```

## 7. `traffic[]`

| Field | Ghi chú |
|---|---|
| `name` | duy nhất |
| `from` | node nguồn (thường `kind: traffic` hoặc `host`) |
| `profile` | `http\|dns\|icmp\|ssh\|mixed` |
| `target` | URL (HTTP), IP của interface hoặc tên node có đúng một IP; node nhiều interface cần chỉ định IP |
| `rate` | `N/s` hoặc `N/m` |
| `autostart` | `true` = chạy ngay khi sandbox RUNNING |

Trên runtime managed dùng Linux bridge, mỗi sandbox dùng tối đa một profile cho mỗi giao thức HTTP, DNS và ICMP. `from` trỏ đến node `kind: traffic` với image `cyberrange/traffic:latest`, `console.type: none`, `student_access: false` và một interface IPv4 không có route tĩnh. `target` là tên node host/server có một interface IPv4 trên cùng segment. `rate` dùng số nguyên dương và giới hạn 2 lượt/giây cho mỗi profile. Profile DNS gửi truy vấn tới IP của node đích và cần dịch vụ DNS trên node đó để nhận trả lời.

## 8. `attacks[]`

| Field | Ghi chú |
|---|---|
| `key` | duy nhất, dùng trong URL `/attacks/{key}/run` |
| `title` | |
| `from` | node `kind: attacker` |
| `script` | tên file trong `images/attacker/scripts/` (không chứa `/`) |
| `args` | map → `--key value` |
| `mitre` | ID kỹ thuật ATT&CK (hiển thị UI, báo cáo) |
| `timeout_seconds` | 5–1800, mặc định 120 |

Trên runtime managed, topology có `attacks` được publish và cấp sandbox nếu thoả các điều kiện sau.
Điều kiện do `backend/app/services/routing_policy.py` kiểm tra khi publish và khi tạo sandbox:

- Node nguồn có `kind: attacker`, image `cyberrange/attacker:latest` (hoặc
  `cyberrange/attacker-msf:latest` khi bật `CR_MSF_ENABLED=1`), `student_access: false`, ít nhất một
  interface IPv4, không có `exec`/`env`/`files`. `console.type` là `none`, hoặc `shell` với đúng
  `/bin/sh`/`/bin/bash` và không đặt `user`.
- `script` thuộc allowlist của image: image attacker thường có `hydra_ssh.sh`, `nmap_scan.sh`,
  `sqlmap_sqli.sh`, `sqli_probe.sh`, `syn_flood.sh`; image msf có `msf_ssh_login.sh`. Script không
  chứa `/`.
- `args` tối đa 16 khoá; khoá dạng `^[a-z][a-z0-9-]{0,19}$`; giá trị là một argv nguyên tử, chỉ gồm
  chữ/số và `. _ : / ? = & % + @ ~ , -` (không khoảng trắng, `;`, quote). Khoá `target`, `url`,
  `rhost`, `rhosts`, `host` phải trỏ vào IPv4/CIDR/URL-host nằm trong một subnet đã khai báo của
  topology — attack không thể nhắm ra ngoài sandbox. Giá trị số nằm trong 0–86400.
- `mitre` nếu có phải dạng `T1234` hoặc `T1234.567`.
- `timeout_seconds` <= 1800. Payload Metasploit cần >= 600 vì `msfconsole` khởi động chậm.

Giảng viên chạy từng attack bằng `POST /sandboxes/{id}/attacks/{key}/run` hoặc chạy toàn bộ theo thứ
tự YAML bằng `POST /sandboxes/{id}/campaign/run`. Output và trạng thái được lưu trong `attack_runs`;
sự kiện `attack.started`, `attack.output`, `attack.finished`, `campaign.started` phát qua WebSocket
cho staff. Node attacker không có route ra ngoài sandbox, nên payload chỉ đi qua mạng ảo và Suricata
bắt được chữ ký tương ứng.

Khi bật `CR_MSF_ENABLED=1`, setup build thêm image Metasploit (~3.6 GB). Seed demo thêm scenario 11
chỉ khi bật biến này; nếu tắt, publish topology dùng image msf trả HTTP 422.

### 8.1 `defense` — Blue Team theo lượt

Topology có thể khai báo thêm khối `defense` để worker tự chạy tấn công theo lượt và chấm phòng thủ:

```yaml
defense:
  rounds: 3
  round_seconds: 90
  attack_keys: [recon-nmap, ssh-bruteforce, syn-flood]
  sla: { kind: port_open, from: canary, target: 10.250.30.10, port: 22 }
  defense: { kind: port_closed, from: attacker, target: 10.250.30.10, port: 22 }
  points: { sla: 10, defense: 10 }
```

- `rounds` 1–10, `round_seconds` 30–1800. Mỗi lượt worker chạy tuần tự các `attack_keys` đã khai báo
  trong `attacks`, rồi sau `round_seconds` chấm hai check.
- `sla` là check `ping` hoặc `port_open` từ máy người dùng hợp lệ; `defense` là `ping_blocked`,
  `port_closed` hoặc `attack_blocked` từ máy bị hạn chế. Hai check phải dùng hai node khác nhau.
- Điểm từng lượt lưu ở bảng `defense_rounds` và không bị thu hồi khi sang lượt sau. Học viên xem
  lịch sử qua `GET /sandboxes/{id}/defense`; UI có panel **Blue Team rounds**.
- Managed: policy kiểm cả hai check như check thường (nguồn probe ẩn, TCP 22/80, đích trong segment).
  Scenario 10 là ví dụ; worker và Beat phải chạy để lịch lượt hoạt động.


## 9. `challenges[]`

Mỗi challenge có thể khai báo `category` (tối đa 80 ký tự), `difficulty` (`easy`, `medium`, `hard`) và `rating` (số nguyên 1–5 do giảng viên đặt). Danh mục và lộ trình dùng các trường này. Khi bỏ trống category hoặc difficulty, giao diện lấy chủ đề hoặc độ khó của scenario. Rating độc lập với `points`.

```yaml
- key: sqli-flag            # duy nhất
  title: "..."
  description: "..."
  points: 200               # 0..1000
  type: flag                # flag | check
  flag:
    inject: { node: webapp, path: /app/data/flag.txt }   # flag = HMAC per-sandbox
  hints: ["..."]

- key: block-ssh
  type: check
  points: 200
  check:
    kind: port_closed       # ping | ping_blocked | port_open | port_closed | command | file_contains
    from: attacker          # node chạy lệnh (ping/port)
    node: r3                # node chạy lệnh (command/file_contains)
    target: 10.20.2.10
    port: 22
    protocol: tcp
    command: "..."          # cho kind=command
    path: /etc/...          # cho kind=file_contains
    expect_regex: "^403$"
    expect_exit_code: 0
```

| `check.kind` | Lệnh chạy (trong node) | PASS khi |
|---|---|---|
| `ping` | `ping -c2 -W1 <target>` trên `from` | exit 0 |
| `ping_blocked` | như trên | exit ≠ 0 |
| `port_open` | `nc -z -w2 <target> <port>` trên `from` | exit 0 |
| `port_closed` | như trên | exit ≠ 0 |
| `command` | `command` trên `node` | exit = `expect_exit_code` và khớp `expect_regex` |
| `file_contains` | `cat <path>` trên `node` | khớp `expect_regex` |
| `http_ok` | `curl -fsS http://<target>:<port><path>` trên `from` | HTTP 2xx và body khớp `expect_regex` |
| `http_exploit` | `curl --get --data-urlencode <query> http://<target>:<port><path>` trên `from` | body không khớp `forbidden_regex` (kể cả khi bị chặn) |

`flag.inject.encoding` mặc định là `text`, có thể đặt thành `base64`, `hex`, `rot13` hoặc `gzip`.
`flag.inject.content` có thể chứa mẫu nội dung tối đa 16.384 ký tự, với đúng một `{flag}`.
Worker thay `{flag}` bằng flag của sandbox trước khi mã hóa toàn bộ nội dung.
Với câu đố dùng đáp án cố định, khai báo `flag.sha256` là digest SHA-256 (64 ký tự hex thường)
của flag sau khi bỏ khoảng trắng ở hai đầu. Instructor cung cấp đề hoặc artifact chứa manh mối.
Mỗi challenge dùng đúng một nguồn flag. `sha256` chấm cùng một đáp án ở mọi sandbox và worker
chỉ chèn file flag cho cấu hình `inject`. Phát hiện gửi nhầm flag từ sandbox khác áp dụng cho flag HMAC.

### 9.1 Challenge standalone (file/instance)

Challenge có thể chạy mà không cần sandbox bằng `delivery: file` (tải artifact) hoặc `delivery: tcp`
(mở instance). Với `delivery: file`, artifact được sinh riêng cho từng user, nên flag của người khác
không dùng được:

```yaml
challenges:
  - key: rsa-common-modulus
    delivery: file
    points: 300
    type: flag
    flag:
      file:
        filename: rsa_common_modulus.txt
        generator: rsa-common-modulus   # không dùng content
```

Các generator có sẵn (implementation gốc trong `orchestrator/topology/artifacts.py`):

| Generator | Nội dung artifact | Kỹ thuật |
|---|---|---|
| `rsa-common-modulus` | n, e1, e2, c1, c2 | RSA common modulus, extended GCD |
| `stream-nonce-reuse` | hai ciphertext + known plaintext | XOR keystream reuse |
| `license-vm` | script Python kiểm tra license | reverse XOR/rotate/add |
| `nginx-forensics` | access.log.gz, flag base64 trong cookie | log + gzip + base64 |

Generator không chứa flag dạng plaintext; mỗi lần tải, artifact được tính lại từ flag của user.
Không đặt `content` cùng `generator`; nếu không dùng generator, `content` vẫn phải chứa đúng một
`{flag}`. Artifact tải qua `GET /learning/labs/{scenario_id}/challenges/{key}/file`.


Trong lab quản lý qua web, file flag phải có dạng `/home/student/ctf-<key>.<ext>` hoặc
`/home/student/.ctf-<key>.<ext>` trên node `host` có shell dành cho sinh viên và không có interface mạng.
Managed lab cho phép `port_open` và `port_closed` khi kiểm tra TCP 80 từ một node `host`
khóa console và quyền truy cập sinh viên tới IPv4 của node `server` trên cùng segment.

### 9.2 HTTP checks cho lab Attack/Defense

Lab A/D dùng `http_ok` cho SLA và `http_exploit` cho Defense. Managed policy chỉ cho phép:
- `http_ok` từ node `host` ẩn console, path `/`, `/about`, `/health`, target là `cyberrange/webapp`
  trong cùng segment, port 80/5000.
- `http_exploit` từ node attacker, path `/products`, query tối đa 512 ký tự, `forbidden_regex`
  đúng `CR\{`; checker bỏ qua lỗi kết nối (coi như đã chặn) và chỉ fail khi body còn lộ flag.

```yaml
sla: { kind: http_ok, from: canary, target: 10.250.40.10, port: 5000, path: /about, expect_regex: NetShop }
defense:
  kind: http_exploit
  from: attacker
  target: 10.250.40.10
  port: 5000
  path: /products
  query: "id=1' UNION SELECT name,value,3 FROM secrets--"
  forbidden_regex: "CR\\{"
```

`cyberrange/webapp` được phép cho node `server` khi topology có khối `defense`; flag có thể inject vào
`/app/data/flag.txt` để checker phát hiện rò rỉ. Xem Scenario 12 trong `docs/12-scenarios.md`.


Đã có: trùng tên (node/network/challenge/attack); interface trỏ network không tồn tại; IP ngoài
subnet; IP trùng trong cùng network; tham chiếu node không tồn tại; attack phải từ node
`attacker`; challenge `flag/check` thiếu khối tương ứng; IDS node phải `kind: ids`; khối `vm` chỉ
cho `kind: vm` và node VM không dùng `files`/`exec`/flag/check/traffic (§5.1).

Các lỗi sau chặn validate, preview, lưu và dựng lab:

- Các subnet khai báo trong cùng topology không được chồng lấn. Prefix của interface phải nằm trong subnet của segment nếu segment có khai báo CIDR. Các sandbox khác nhau vẫn có thể dùng cùng CIDR.
- Node `kind: router` phải khai báo ít nhất 2 interface logic. Dùng `kind: host` nếu node chỉ là một đầu cuối.
- Route tĩnh chỉ hỗ trợ IPv4. `route.dst` phải là CIDR hợp lệ hoặc `default`; `route.via` phải cùng subnet với một interface và khác IP của node đó.
- Tổng giới hạn RAM theo Docker, kể cả phần overhead cho VM, không vượt 2560 MiB; mỗi node cần ít nhất 6 MiB.
- Khi lưu hoặc đọc bundle từ đĩa, `files[].src` phải là file có thật, nằm trong thư mục asset của topology. Editor gửi YAML thuần để validate cấu trúc; nếu bài có file phụ, dùng ZIP để nộp kèm asset.

## 11. Ví dụ

- `topologies/examples/3-node-ping.yaml` — tối thiểu (checkpoint giữa kỳ v0.5-alpha)
- `topologies/examples/vm-node.yaml` — 1 VM QEMU/KVM chung sandbox với container (A18)
- `topologies/scenario-01-waf-sqli/topology.yaml` — 5 node, WAF + SQLi + IDS
- `topologies/scenario-02-ospf-ids/topology.yaml` — 7 node, OSPF 3 router + SSH brute force + IDS
- `topologies/scenario-10-adversary-campaign/topology.yaml` — 4 node managed, campaign nmap/hydra/hping3
  trên segment có sensor, challenge chặn có chọn lọc
- `topologies/scenario-11-msf-payload/topology.yaml` — 4 node managed, payload Metasploit (cần
  `CR_MSF_ENABLED=1`)
