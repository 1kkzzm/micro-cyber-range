FROM tecnativa/docker-socket-proxy:0.3
COPY --chmod=0444 platform-metrics.cfg /etc/platform-metrics.cfg
