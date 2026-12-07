# Server mục tiêu: OpenSSH với tài khoản yếu (cho bài brute-force) + nginx nhỏ.
FROM alpine:3.21
RUN apk add --no-cache bash iproute2 iputils openssh-server nginx iptables nftables
COPY nginx.conf /etc/nginx/http.d/default.conf
COPY entrypoint.sh /entrypoint.sh
RUN chmod +x /entrypoint.sh
LABEL org.opencontainers.image.title="cyberrange/server"
EXPOSE 22 80
ENTRYPOINT ["/entrypoint.sh"]
