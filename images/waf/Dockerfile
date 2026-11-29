# WAF: nginx + ModSecurity v3 + OWASP CRS (image chính thức của OWASP CRS project).
FROM owasp/modsecurity-crs:nginx-alpine@sha256:0ae0452d13554fa5f6e2b3701a0270a49c90e3d85d5af6950ea4ab4927fdefd1
USER root
RUN apk add --no-cache iproute2 iputils
# Entrypoint khởi tạo trên 8080. Config của scenario chuyển sang cổng 80 khi reload.
ENV PORT=8080
LABEL org.opencontainers.image.title="cyberrange/waf"
