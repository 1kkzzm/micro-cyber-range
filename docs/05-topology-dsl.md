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
| `kind` | `router\|host\|server\|attacker\|ids\|traffic\|desktop` | — | quyết định capabilities (xem `08-security.md`) |
| `image` | string | — | thường là `cyberrange/<kind>:latest` |
| `resources` | object | `defaults.resources` | |
| `interfaces[]` | `{name: ethN, network, ip?}` | `[]` | `eth1`..`eth15` (eth0 không dùng); `ip` dạng CIDR, bỏ trống = không L3 |
| `routes[]` | `{dst: default\|CIDR, via: IP}` | `[]` | |
| `files[]` | `{src, dst, mode="0644"}` | `[]` | `src` tương đối với thư mục chứa YAML |
| `exec[]` | list[string] | `[]` | chạy theo thứ tự SAU khi mạng sẵn sàng |
| `env` | map | `{}` | |
| `console` | `{type: shell\|vnc\|none, shell="/bin/sh", user?}` | shell | |
| `student_access` | bool | `true` | `false` = student thấy trên graph nhưng không mở được console |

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
| `target` | URL (http) hoặc IP |
| `rate` | `N/s` hoặc `N/m` |
| `autostart` | `true` = chạy ngay khi sandbox RUNNING |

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

## 9. `challenges[]`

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

## 10. Rule ngữ nghĩa (validator)

Đã có: trùng tên (node/network/challenge/attack); interface trỏ network không tồn tại; IP ngoài
subnet; IP trùng trong cùng network; tham chiếu node không tồn tại; attack phải từ node
`attacker`; challenge `flag/check` thiếu khối tương ứng; IDS node phải `kind: ids`.

TODO(LAB) — xem `validator.py`: router nên có ≥ 2 interface; `route.via` phải nằm trong subnet
của một interface; tổng memory ≤ 2.5g; `files[].src` tồn tại.

## 11. Ví dụ

- `topologies/examples/3-node-ping.yaml` — tối thiểu (checkpoint giữa kỳ v0.5-alpha)
- `topologies/scenario-01-waf-sqli/topology.yaml` — 5 node, WAF + SQLi + IDS
- `topologies/scenario-02-ospf-ids/topology.yaml` — 7 node, OSPF 3 router + SSH brute force + IDS
