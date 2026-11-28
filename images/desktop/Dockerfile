# XFCE desktop for the optional Guacamole console.
FROM debian:bookworm-slim
RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        dbus-x11 fonts-dejavu-core iproute2 socat x11-utils x11vnc xfce4-panel \
        xfce4-session xfce4-settings xfce4-terminal xfdesktop4 xfwm4 xvfb \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --create-home --uid 1000 --shell /bin/bash student
COPY --chmod=0755 entrypoint.sh /usr/local/bin/desktop-entrypoint
ENV HOME=/home/student DISPLAY=:0
USER student
WORKDIR /home/student
LABEL org.opencontainers.image.title="cyberrange/desktop"
ENTRYPOINT ["/usr/local/bin/desktop-entrypoint"]
