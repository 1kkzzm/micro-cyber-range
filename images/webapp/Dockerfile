# Ứng dụng web CỐ Ý có lỗ hổng SQLi (CHỈ dùng trong sandbox cô lập).
FROM python:3.12-alpine
RUN apk add --no-cache iproute2 iputils iptables nftables && pip install --no-cache-dir flask==3.1.*
WORKDIR /app
COPY app.py /app/app.py
RUN mkdir -p /app/data && adduser -D web && chown -R web /app
USER web
EXPOSE 5000
CMD ["python", "/app/app.py"]
