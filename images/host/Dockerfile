# Host/workstation tối giản (~3MB RAM idle)
FROM alpine:3.21
RUN apk add --no-cache bash iproute2 iputils curl bind-tools tcpdump nftables iptables \
        netcat-openbsd openssh-client traceroute mtr nmap python3
COPY traffic/traffic_gen.py /opt/traffic/traffic_gen.py
RUN adduser -D -s /bin/bash student
LABEL org.opencontainers.image.title="cyberrange/host"
CMD ["sleep", "infinity"]
