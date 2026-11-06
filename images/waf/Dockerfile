# WAF: nginx + ModSecurity v3 + OWASP CRS (image chính thức của OWASP CRS project).
# TODO(SEC) tuần 5: build thử & xác nhận đường dẫn CRS (/etc/modsecurity.d/setup.conf) và
#   việc entrypoint của image không ghi đè default.conf sau khi orchestrator copy vào.
FROM owasp/modsecurity-crs:4-nginx-alpine
USER root
RUN apk add --no-cache iproute2 iputils
# Image gốc chạy non-root trên :8080; lab dùng :80 nên chạy root trong container
# (vẫn bị cap_drop ALL + NET_BIND_SERVICE bởi orchestrator).
ENV PORT=80
LABEL org.opencontainers.image.title="cyberrange/waf"
