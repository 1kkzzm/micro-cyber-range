# XFCE desktop for the optional Guacamole console.
FROM debian:bookworm-slim
RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        dbus-x11 dropbear-bin fonts-dejavu-core iproute2 openssl socat tigervnc-standalone-server \
        tigervnc-tools x11-utils xrdp xfce4-panel xfce4-session xfce4-settings xfce4-terminal \
        xfdesktop4 xfwm4 util-linux \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --user-group --create-home --uid 1000 --shell /bin/bash student \
    && useradd --user-group --create-home --uid 1001 --shell /usr/sbin/nologin desktop-vnc \
    && install -d -m 0755 /run/secrets \
    && install -d -m 1777 /tmp/.X11-unix
COPY --chmod=0755 entrypoint.sh /usr/local/bin/desktop-entrypoint
COPY --chmod=0755 identity.sh /usr/local/bin/desktop-identity
COPY --chmod=0644 xrdp.ini /etc/xrdp/cyberrange.ini
ENV HOME=/home/student DISPLAY=:0
USER student
WORKDIR /home/student
LABEL org.opencontainers.image.title="cyberrange/desktop"
ENTRYPOINT ["/usr/local/bin/desktop-entrypoint"]
