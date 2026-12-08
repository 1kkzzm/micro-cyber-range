# 13 — Advanced challenge roadmap (CTF & Attack/Defense)

Tài liệu này ghi lại cách các bộ challenge công khai được dùng làm **tham chiếu ý tưởng** và
những gì còn phải làm để đưa challenge Attack/Defense (A/D) thực thụ vào nền tảng.

## 1. Đã bổ sung: bộ CTF nâng cao

`topologies/ctf-modern-crypto/topology.yaml` có bốn challenge standalone, mỗi user nhận artifact
riêng (flag HMAC), không cần sandbox:

| Challenge | Generator | Điểm | Kỹ thuật |
|---|---|---:|---|
| RSA Common Modulus | `rsa-common-modulus` | 300 | extended GCD, modular inverse |
| Nonce Reuse | `stream-nonce-reuse` | 250 | XOR hai ciphertext + known plaintext |
| License Checker | `license-vm` | 200 | reverse XOR, rotate, position-dependent add |
| Suspicious Session | `nginx-forensics` | 150 | gzip + lọc cookie + base64 |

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

## 3. Vì sao A/D chưa thể “chỉ copy YAML”

Defense hiện tại (`defense` trong topology, `backend/app/workers/tasks/defense.py`) đã có:
- vòng đấu theo lượt, attack tự động, chấm SLA + Defense, lưu điểm từng lượt;
- attacker image với các script nmap/hydra/hping3/sqlmap;
- check `ping`, `port_open`, `port_closed`, `command`, `file_contains`.

Một challenge A/D thật cần thêm:
1. **Service image** có lỗ hổng và có thể vá (web/PHP/Flask, pwn binary + socat).
2. **Checker** kiểm tra dịch vụ hợp lệ (SLA) và kiểm tra exploit bị chặn (Defense), không chỉ
   port mở/đóng.
3. **Exploit script** chạy từ attacker node (hoặc sidecar) và được policy allowlist.
4. **Build + compose** cho image mới (managed setup hiện chỉ build các image lõi).
5. **Chấm điểm**: mỗi lượt giữ điểm cũ, nhưng cần cờ/trạng thái service để phân biệt “vá đúng”
   với “tắt dịch vụ”.

## 4. Đề xuất phase 2 (một lab A/D mẫu)

Chọn một service nhỏ, tự viết (không copy code):

- **NoteVault** — Flask + SQLite, có SQLi ở `/search` và IDOR ở `/note/<id>`; source cho sinh viên
  tải/patch trong container.
- Image `cyberrange/chal-notevault` (non-root, read-only rootfs, tmpfs cho DB).
- Node: `target` (service), `canary` (client hợp lệ), `attacker`, `ids`.
- Checker:
  - SLA: `GET /health` từ canary trả 200 và `GET /note/1` đúng nội dung.
  - Defense: payload SQLi/IDOR từ attacker bị 403/không trả dữ liệu.
- Attack scripts: `http_sqli.sh`, `http_idor.sh` trong attacker image, policy allowlist.
- `defense` block: 3 lượt × 120 giây, 15 điểm SLA + 15 điểm Defense.
- Test: unit cho checker; live test trên linux-bridge; lưu JSON nghiệm thu.

Sau lab mẫu này mới mở rộng sang pwn (binary + socat, checker TCP) và các challenge A/D khác.

## 5. Tiêu chí không copy

- Không đưa code/binary không rõ license vào repo.
- Nếu dùng ý tưởng từ repo, ghi nguồn trong docstring/README của challenge.
- Không tái sử dụng flag, tên challenge hoặc lời giải y nguyên; artifact phải sinh theo user.
