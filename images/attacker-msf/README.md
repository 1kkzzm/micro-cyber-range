# Attacker-MSF — image Metasploit riêng (D16)

Image `cyberrange/attacker-msf:latest` = `metasploitframework/metasploit-framework:latest`
(~3.6GB, đo ngày 29/11/2026) + script trong `scripts/` copy vào `/opt/attacks/`.
Không dùng làm image attacker mặc định vì quá nặng cho máy lab 16GB.

## Build

```bash
./images/build-all.sh attacker-msf
# hoặc: docker build -t cyberrange/attacker-msf:latest images/attacker-msf
```

## Payload có sẵn

- `msf_ssh_login.sh --target 10.20.2.10 --user ops` — Metasploit thật
  (`auxiliary/scanner/ssh/ssh_login`, wordlist của lab). Cần
  `timeout_seconds >= 600` vì msfconsole khởi động chậm (~30-60s).
  Dòng `[+] ... Login Successful` trong output là bằng chứng tìm được credential.

## Cách gắn vào scenario

Image attacker mặc định (`cyberrange/attacker`) không có msfconsole, nên attack
msf phải chạy từ một node dùng image này. Hai cách:

1. Thêm node mới vào topology (vd: `attacker-msf`, kind `attacker`,
   image `cyberrange/attacker-msf:latest`, lan-a, IP riêng), rồi khai báo attack
   với `from: attacker-msf`. **Lưu ý:** scenario 02 hiện có đúng 7 node và
   `backend/tests/test_scenarios.py` assert `node_count == 7` (cùng với UAT-02),
   nên thêm node cần cập nhật test + tài liệu và cả nhóm đồng ý.
2. Tạo biến thể topology (copy scenario 02, đổi image của node `attacker`
   sang `cyberrange/attacker-msf:latest`) để dùng trong buổi demo D16.
