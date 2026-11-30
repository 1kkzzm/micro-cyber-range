# D16 — Metasploit riêng cho Cyber Range (không dùng làm image attacker mặc định).
# Image gốc metasploitframework/metasploit-framework:latest nặng ~3.6GB
# (đo ngày 29/11/2026, lớn hơn ước tính 1.5GB trong Dockerfile attacker),
# nên chỉ build khi cần payload Metasploit thật; image attacker mặc định
# (cyberrange/attacker, 579MB) vẫn dùng nmap/hydra/sqlmap/hping3.
# Build:  ./images/build-all.sh attacker-msf   (hoặc docker build -t cyberrange/attacker-msf:latest images/attacker-msf)
FROM metasploitframework/metasploit-framework:latest
COPY scripts/ /opt/attacks/
RUN chmod +x /opt/attacks/*.sh
LABEL org.opencontainers.image.title="cyberrange/attacker-msf"
CMD ["sleep", "infinity"]
