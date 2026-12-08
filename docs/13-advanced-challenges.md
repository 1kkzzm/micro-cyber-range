# 13 — Advanced challenge roadmap (CTF & Attack/Defense)

Tài liệu này ghi lại cách các bộ challenge công khai được dùng làm **tham chiếu ý tưởng** và
những gì còn phải làm để đưa challenge Attack/Defense (A/D) thực thụ vào nền tảng.

## 1. Đã bổ sung: bộ CTF nâng cao (3 scenario)

Mỗi scenario standalone, mỗi user nhận artifact riêng (flag HMAC), không cần sandbox:

| Scenario | Challenge | Generator | Điểm | Kỹ thuật |
|---|---|---|---:|---|
| `ctf-modern-crypto` | RSA Common Modulus | `rsa-common-modulus` | 300 | extended GCD, modular inverse |
| | Nonce Reuse | `stream-nonce-reuse` | 250 | XOR hai ciphertext + known plaintext |
| `ctf-modern-reverse` | License Checker | `license-vm` | 200 | reverse XOR, rotate, add |
| `ctf-modern-forensics` | Suspicious Session | `nginx-forensics` | 150 | gzip + cookie + base64 |

Generator nằm trong `orchestrator/orchestrator/topology/artifacts.py`; artifact được sinh tại
`GET /learning/labs/{scenario}/challenges/{key}/file`. Đây là implementation gốc, không chứa
binary/service code của repo ngoài.

## 2. Nguồn tham khảo và giấy phép

- **SniperOJ/Attack-Defense-Challenges**: bộ sưu tập challenge A/D của các giải CTF Trung Quốc
  (web/pwn/reverse/stego, kèm service PHP/MySQL và exploit). Repo **không thấy LICENSE rõ ràng**,
  nên không được copy nguyên service/exploit vào repo này. Chỉ dùng để tham khảo mô hình:
  mỗi đội có service giống nhau, checker chấm SLA, sinh viên vừa tấn công vừa vá.
- **sajjadium/ctf-archives**: repo tổng hợp challenge CTF, có **MIT License** ở cấp repo. Tuy
  nhiên từng challenge có thể do ban tổ chức giữ quyền; nếu dùng file/binary phải ghi nguồn và
  kiểm tra điều kiện của challenge gốc. Cách an toàn là lấy **kỹ thuật** (RSA common modulus,
  nonce reuse, VM reversing, log forensics) rồi viết lại artifact.

## 3. Đã bổ sung: checker HTTP và service A/D

Defense (`defense` trong topology, `backend/app/workers/tasks/defense.py`) đã có vòng đấu, attack
tự động, chấm SLA + Defense và lưu điểm từng lượt. Để làm A/D thật, repo bổ sung:

1. **Service image** `cyberrange/webapp` (Flask + SQLite, SQLi ở `/products`), được build trong
   chế độ managed và có `iptables`/`nftables` để sinh viên chặn attacker.
2. **Checker HTTP**: `http_ok` (SLA từ canary) và `http_exploit` (bắn payload SQLi từ attacker,
   fail nếu body còn `CR{...}`; kết nối bị chặn được coi là pass).
3. **Exploit script** `sqli_probe.sh` có sẵn trong attacker image và được policy allowlist.
4. **Build + compose**: `setup.sh --managed` build thêm `webapp`.
5. **Chấm điểm**: mỗi lượt giữ điểm cũ; tắt dịch vụ sẽ fail SLA, nên không thể “chặn bằng cách tắt”.

Lab mẫu: `topologies/ad-web-service/topology.yaml` — 3 lượt × 120 giây, 15 điểm SLA + 15 điểm
Defense, challenge `protect-shop` 300 điểm. Flag được inject vào `/app/data/flag.txt` để checker
phát hiện rò rỉ.

## 4. Hướng mở rộng tiếp

- Thêm service pwn (binary + socat, checker TCP) và IDOR/file-upload để đa dạng A/D.
- Có thể thêm checker `http_blocked` cho WAF/403 và checker nội dung response.
- Khi có nhiều service, mỗi service nên có image riêng và test live trên linux-bridge trước khi
  đưa vào seed.

## 5. Tiêu chí không copy

- Không đưa code/binary không rõ license vào repo.
- Nếu dùng ý tưởng từ repo, ghi nguồn trong docstring/README của challenge.
- Không tái sử dụng flag, tên challenge hoặc lời giải y nguyên; artifact phải sinh theo user.
