FROM alpine:3.23

RUN apk add --no-cache iproute2-minimal wireguard-tools-wg iptables
COPY --chmod=755 configure-firewall.sh /usr/local/bin/configure-vpn-firewall

LABEL org.opencontainers.image.title="cyberrange/vpn"
CMD ["sleep", "infinity"]
