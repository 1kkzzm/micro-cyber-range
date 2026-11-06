# Attacker: bộ công cụ Red Team gọn (Debian slim thay vì Kali đầy đủ để tiết kiệm RAM/disk).
# Muốn Metasploit: tạo image riêng cyberrange/attacker-msf (nặng ~1.5GB) — không dùng mặc định.
FROM debian:bookworm-slim
RUN apt-get update && apt-get install -y --no-install-recommends \
        bash iproute2 iputils-ping curl ca-certificates dnsutils netcat-openbsd \
        nmap hydra hping3 sqlmap tcpdump openssh-client python3 \
    && rm -rf /var/lib/apt/lists/*
COPY scripts/ /opt/attacks/
RUN chmod +x /opt/attacks/*.sh
LABEL org.opencontainers.image.title="cyberrange/attacker"
CMD ["sleep", "infinity"]
