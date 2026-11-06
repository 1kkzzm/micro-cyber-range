# IDS: Suricata thụ động, nhận traffic mirror trên eth1 (tc mirred từ host).
# Chỉ dùng rule tự viết (local.rules) thay vì ET Open đầy đủ -> RAM ~100-150MB thay vì 400MB+.
FROM alpine:3.21
RUN apk add --no-cache suricata iproute2 bash jq
COPY suricata.yaml /etc/suricata/suricata.yaml
COPY rules/ /etc/suricata/rules/
COPY entrypoint.sh /entrypoint.sh
RUN chmod +x /entrypoint.sh && mkdir -p /var/log/suricata
LABEL org.opencontainers.image.title="cyberrange/ids"
ENTRYPOINT ["/entrypoint.sh"]
