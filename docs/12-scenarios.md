# 12 — Kịch bản đào tạo (Training Scenarios)

> Spec yêu cầu ≥ 2 scenario khác nhau. Scenario 1 (web/WAF/IDS): **D (SEC)**. Scenario 2 (OSPF/routing): **B (LAB)**, phần IDS/attack: **D**. Phần "Lời giải" chỉ dành cho instructor —
> khi publish cho sinh viên, KHÔNG để lời giải trong repo public (chuyển sang file riêng không commit
> hoặc repo private của GV). Ở đây để dàn ý cho nhóm.

## Scenario 1 — WAF & SQL Injection Defense
File: `topologies/scenario-01-waf-sqli/topology.yaml` · 5 node (đúng cấu hình benchmark)

```
attacker 10.10.1.66 ─┐                                 ┌─ webapp 10.10.2.10:5000 (Flask + SQLite, có SQLi)
client   10.10.1.20 ─┼── dmz 10.10.1.0/24 ── waf ──────┤
ids (mirror dmz) ────┘          10.10.1.10 / 10.10.2.1 └─ app-net 10.10.2.0/24
```

**Mục tiêu học tập**: hiểu SQLi (UNION-based); vận hành reverse proxy + ModSecurity/OWASP CRS;
cân bằng giữa chặn tấn công và false positive; đọc alert IDS cho tấn công web.

| Challenge | Loại | Điểm | Điều kiện |
|---|---|---|---|
| `sqli-flag` | flag | 200 | Lấy flag trong bảng `secrets` qua `/products?id=` |
| `waf-blocks-sqli` | check | 300 | Payload `UNION SELECT` từ attacker nhận **HTTP 403** |
| `legit-traffic-ok` | check | 100 | Client vẫn nhận **HTTP 200** với `/products?id=2` |

**Attack có sẵn**: `recon-nmap` (T1046), `sqli-union` (T1190) → alert SID 9000004/9000005.

**Lời giải (dàn ý)**: `1' UNION SELECT name,value,3 FROM secrets--` → flag. Trên `waf`: sửa
`/etc/nginx/conf.d/default.conf`: `SecRuleEngine On` + include CRS setup → `nginx -s reload`.

## Scenario 2 — OSPF Routing & Network Intrusion Detection
File: `topologies/scenario-02-ospf-ids/topology.yaml` · 7 node

```
             10.0.12.0/30            10.0.23.0/30
 lan-a ── r1 ─────────────── r2 ─────────────── r3 ── lan-b 10.20.2.0/24
 h1 .10    \______________ 10.0.13.0/30 _______/       srv1 .10 (sshd, user yếu)
 attacker .66                                           ids (mirror lan-b)
```

**Mục tiêu học tập**: cấu hình OSPF trên FRRouting (router-id, network, passive-interface,
p2p); kiểm tra hội tụ; đọc alert Suricata để nhận diện brute-force; viết firewall có chọn lọc
(chặn attacker, không chặn h1).

| Challenge | Loại | Điểm | Điều kiện |
|---|---|---|---|
| `ospf-converged` | check | 200 | h1 ping được srv1 |
| `ospf-r3-neighbors` | check | 100 | `show ip ospf neighbor` trên r3 có 2 dòng `Full` |
| `block-attacker-ssh` | check | 200 | attacker → srv1:22 **đóng** |
| `srv1-flag` | flag | 150 | đọc `/home/ops/flag.txt` qua SSH |

**Attack có sẵn**: `ssh-bruteforce` (T1110.001, SID 9000002), `syn-flood` (T1498, SID 9000003),
`recon-nmap` (T1046, SID 9000001).

**Lời giải (dàn ý)**: trên r3 `vtysh` → `router ospf` / `ospf router-id 3.3.3.3` /
`network 10.0.23.0/30 area 0` / `network 10.0.13.0/30 area 0` / `network 10.20.2.0/24 area 0` /
`passive-interface eth3`; `interface eth1|eth2` → `ip ospf network point-to-point`.
Firewall trên r3: `iptables -A FORWARD -s 10.20.1.66 -d 10.20.2.10 -p tcp --dport 22 -j DROP`.
Credential `ops / summer2024` có trong wordlist → hydra tìm ra → ssh lấy flag.

> Lưu ý thiết kế: check `block-attacker-ssh` sẽ PASS cả khi srv1 tắt sshd. Cải tiến (TODO SEC):
> thêm check ẩn "h1 → srv1:22 vẫn mở" để buộc chặn có chọn lọc.

**Bằng chứng phần định tuyến B4:** xem [Role B — kết quả nghiệm thu](role-b-lab.md#bằng-chứng-nghiệm-thu) để biết điều kiện trước/sau khi sửa r3 và thời gian hội tụ đo được. Bản kiểm định tuyến tách riêng không nghiệm thu chức năng IDS của bài này.

Bản chạy trong managed lab: [OSPF và IDS thụ động](../topologies/scenario-02-routing-monitor/topology.yaml). Bản này dùng cấu trúc ba router, bài tập sửa r3 và một ping ICMP thường để kiểm đường từ sensor đến cảnh báo trên giao diện.

## Scenario 3 — CTF Fundamentals

[Topology](../topologies/scenario-03-ctf-fundamentals/topology.yaml) có chín bài với tổng 775 điểm.
Sinh viên mở shell của `workstation`, tìm flag trong file ẩn, chuỗi mã hóa, bản sao lưu nén,
nhật ký JSONL, bảng CSV và nhật ký theo thời gian, đảo ngược một token bị xoay/viết ngược, rồi nộp
flag trong mục Challenges. Mỗi sandbox nhận một bộ flag riêng (trừ bài reverse dùng đáp án tĩnh).
Các bài được gắn category `Crypto`, `Forensics` và `Reverse` để lọc trong danh mục challenge.

### Scenario 3b — Modern CTF (Crypto, Reversing, Forensics)

Ba scenario standalone nâng cao, không cần sandbox. Mỗi user tải artifact sinh riêng từ flag HMAC
tại tab **Files** rồi nộp flag:

| Scenario | Bài | Điểm | Kỹ thuật |
|---|---|---:|---|
| [Modern CTF: Crypto](../topologies/ctf-modern-crypto/topology.yaml) | RSA Common Modulus | 300 | hai exponent, extended GCD, modular inverse |
| | Nonce Reuse | 250 | XOR hai ciphertext, khôi phục known plaintext |
| [Modern CTF: Reversing](../topologies/ctf-modern-reverse/topology.yaml) | License Checker | 200 | reverse XOR + rotate + position-dependent add |
| [Modern CTF: Forensics](../topologies/ctf-modern-forensics/topology.yaml) | Suspicious Session | 150 | giải nén access.log.gz, lọc cookie base64 |

Các generator nằm trong `orchestrator/topology/artifacts.py`; không có binary hay service code lấy từ
repo ngoài. Ý tưởng bài tham khảo các bộ sưu tập CTF công khai (SniperOJ/Attack-Defense-Challenges và
sajjadium/ctf-archives), nhưng nội dung được viết lại cho định dạng và flag của nền tảng này. Seed tự
tạo cả ba scenario và giao cho sinh viên demo khi chạy `CR_SEED_REFRESH=1` hoặc `CR_SEED_DEMO=1`.

## Scenario 12 — Attack/Defense: NetShop Web Service

[Topology](../topologies/ad-web-service/topology.yaml) là lab A/D hoàn chỉnh thay cho bài chỉ chặn
SSH của Scenario 10:

- `target` chạy `cyberrange/webapp` với SQL injection ở `/products?id=`; flag được inject vào
  `/app/data/flag.txt`.
- `attacker` tự chạy `sqli_probe.sh` ở đầu mỗi lượt; `canary` đại diện client hợp lệ.
- Checker chấm hai phần độc lập: **SLA** `http_ok` trên `/about` từ canary, **Defense**
  `http_exploit` từ attacker (đạt khi payload không trả về `CR{...}`).
- Ba lượt × 120 giây, 15 điểm SLA + 15 điểm Defense mỗi lượt; điểm các lượt trước được giữ.
- Sinh viên mở shell root của `target`, chặn riêng IP attacker bằng `nft`/`iptables` (hoặc vá query);
  canary vẫn phải nhận HTTP 200. Challenge `protect-shop` (300 điểm) chạy cùng hai check này.
- Image `webapp` được build trong chế độ managed và có sẵn `iptables`/`nftables`.

Để cài cùng dữ liệu demo, chạy `CR_SEED_DEMO=1 ./setup.sh`. Với stack đã cập nhật, chạy
`docker compose exec -T api python /srv/scripts/seed.py` (thêm `-e CR_SEED_REFRESH=1` để cập nhật
scenario đã có). Giảng viên cũng có thể import YAML, công bố bài và giao cho sinh viên từ web.


## Scenario 4 — Bảo vệ dịch vụ web nội bộ

[Topology](../topologies/scenario-04-web-access-policy/topology.yaml) dùng image `host` và `server`
đã có. Sau khi cấp lab, sinh viên mở shell của `web` và cấu hình firewall để giữ TCP 80 cho
client được phép. Hai client kiểm thử do hệ thống quản lý. Bài chỉ đạt khi client bị hạn chế
không kết nối được và client được phép vẫn kết nối được. Kiểm tra nginx đang lắng nghe TCP 80
trước khi quay demo. Đây là bài kiểm soát truy cập TCP vào dịch vụ web. Phần WAF/SQLi tầng HTTP
thuộc Scenario 1 và có trạng thái nghiệm thu riêng.

## Scenario 5 — Web Security Evidence Review

[Topology](../topologies/scenario-05-web-security-evidence/topology.yaml) có sáu thử thách flag
với tổng 450 điểm. Sinh viên mở `workstation` để phân tích HTTP access log, thuộc tính cookie,
response header, quyền đã giao, manifest phát hành và bằng chứng khôi phục. Có thể demo ngay
bằng tài khoản student sau khi bài được công bố và giao hoặc seed demo chạy xong.

## Scenario 6 — SOC Incident Triage

[Topology](../topologies/scenario-06-soc-incident-triage/topology.yaml) có sáu thử thách, tổng 525 điểm.
Sinh viên mở `analyst` để đối chiếu log giả lập về lạm dụng tài khoản, cảnh báo WAF, lưu lượng
ra ngoài, thay đổi file, cấp quyền và khôi phục dịch vụ. Để demo ngắn, chọn **Confirm a WAF Verdict**
hoặc **Account Abuse Triage**, trình bày bằng chứng rồi nộp flag để xem điểm cập nhật.

## Scenario 8 — Khôi phục truy cập quản trị VM

[Topology](../topologies/scenario-08-vm-route-recovery/topology.yaml) có hai bài chấm tự động, tổng
200 điểm. Guest CirrOS thiếu đường về subnet quản trị. Student mở serial console của `vm1` để thêm
route cho riêng `10.250.21.0/24` qua gateway `10.250.23.1`. Điểm phân vùng chỉ được ghi khi `ops`
ping được guest và guest vẫn không trả lời ping của `tenant-client`. Bài demo được giao khi bật
`CR_VM_ENABLED=1` trên Linux bridge và chạy seed.

## Scenario 10 — Adversary Campaign & Sensor Triage

[Topology](../topologies/scenario-10-adversary-campaign/topology.yaml) là bài managed đầu tiên dùng
được panel Red Team: bốn node trên một segment được mirror sang sensor, gồm `attacker` (image
`cyberrange/attacker`), `target` (server), `canary` và `ids`. Giảng viên bấm **Run campaign** để worker
chạy lần lượt `recon-nmap` (T1046), `ssh-bruteforce` (T1110.001) và `syn-flood` (T1498) trong node
attacker; output phát realtime và Suricata sinh SID 9000001/9000002/9000003.

Sinh viên mở alert trên trang Lab, xác định nguồn tấn công rồi chặn riêng địa chỉ đó trên `target`
(`nftables`/`iptables`). Challenge `block-red-team` (250 điểm) cần attacker không kết nối được TCP/22
trong khi check ẩn từ `canary` vẫn mở — chứng minh chặn có chọn lọc. Bài được seed tự động trên
linux-bridge; không có flag tĩnh vì địa chỉ nguồn đã hiện trên graph.

Ngoài campaign thủ công, scenario khai báo khối `defense`: ba lượt, mỗi lượt 90 giây. Worker tự chạy
lại ba attack ở đầu mỗi lượt, sau 90 giây chấm `sla` (canary vẫn vào được SSH: 10 điểm) và `defense`
(attacker bị chặn: 10 điểm). Panel **Blue Team rounds** hiển thị từng lượt; điểm các lượt trước được
giữ nguyên, nên tắt dịch vụ để chặn tấn công sẽ mất điểm SLA của lượt đó. Nếu muốn chỉ demo campaign,
giảng viên vẫn có thể bấm **Run campaign** như trước.

## Scenario 11 — Metasploit SSH Login Scanner (D16)

[Topology](../topologies/scenario-11-msf-payload/topology.yaml) dùng image `cyberrange/attacker-msf`
(~3.6 GB) chạy `auxiliary/scanner/ssh/ssh_login` thật từ node `attacker-msf`. Cấu trúc segment,
sensor và challenge `block-red-team` giống Scenario 10. Attack khai báo `timeout_seconds: 900` vì
`msfconsole` khởi động chậm; đây là payload msf đầu tiên được gắn vào một scenario trong repo.

Chỉ publish, seed và cấp sandbox được khi bật `CR_MSF_ENABLED=1` và đã build image
(`./images/build-all.sh attacker-msf`). Chính sách managed vẫn giới hạn node attacker ở image
allowlist, nên bật/tắt biến này là cách duy nhất thêm payload msf vào luồng managed.

## Ý tưởng scenario bổ sung (điểm cộng)
- **BGP hijack** giữa 2 AS (FRR bgpd) — phát hiện & lọc prefix.
- **DNS tunneling** — traffic generator + rule Suricata DNS.
- **Lateral movement** — nhiều subnet, chia VLAN/ACL.
