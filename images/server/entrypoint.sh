#!/bin/bash
# Tạo user yếu từ env (scenario quyết định), sinh host key, chạy sshd foreground.
set -e
if [[ -n "${WEAK_USER:-}" ]]; then
  id "$WEAK_USER" >/dev/null 2>&1 || adduser -D -s /bin/bash "$WEAK_USER"
  echo "${WEAK_USER}:${WEAK_PASS:-password}" | chpasswd
fi
ssh-keygen -A >/dev/null
sed -i 's/^#\?PasswordAuthentication.*/PasswordAuthentication yes/' /etc/ssh/sshd_config
mkdir -p /run/nginx && nginx || true
exec /usr/sbin/sshd -D -e
