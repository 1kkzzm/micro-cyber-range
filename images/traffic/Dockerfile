# Benign traffic generator (HTTP/DNS/ICMP/SSH) — mô phỏng người dùng hợp lệ
FROM python:3.12-alpine
RUN apk add --no-cache iproute2 iputils curl bind-tools openssh-client
COPY traffic_gen.py /opt/traffic/traffic_gen.py
LABEL org.opencontainers.image.title="cyberrange/traffic"
CMD ["sleep", "infinity"]
