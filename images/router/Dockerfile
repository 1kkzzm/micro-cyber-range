# Router node: FRRouting (OSPF/BGP/RIP/static) + công cụ firewall
# Image gốc FRR dựa trên Alpine, ~40MB RAM khi chạy ospfd+zebra.
ARG FRR_VERSION=10.2.1
FROM quay.io/frrouting/frr:${FRR_VERSION}

RUN apk add --no-cache iproute2 iptables nftables tcpdump iputils bash curl
COPY daemons /etc/frr/daemons
COPY vtysh.conf /etc/frr/vtysh.conf
RUN chown -R frr:frr /etc/frr

LABEL org.opencontainers.image.title="cyberrange/router"
# Entrypoint gốc của FRR (docker-start) khởi động watchfrr + daemons theo /etc/frr/daemons.
# Interface được orchestrator thêm SAU khi container start; zebra nhận qua netlink.
