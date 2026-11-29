#!/usr/bin/env bash
set -euo pipefail
umask 077

auth_file=${CR_VNC_PASSWORD_FILE:-/run/secrets/desktop_vnc_password}
if [[ ! -r "$auth_file" ]]; then
  printf '%s\n' 'desktop: missing readable VNC password file' >&2
  exit 1
fi
mapfile -t credential < "$auth_file"
if (( ${#credential[@]} != 1 )) || [[ ! ${credential[0]} =~ ^[a-zA-Z0-9]{8}$ ]]; then
  printf '%s\n' 'desktop: expected one line with an eight-character VNC password' >&2
  exit 1
fi
unset credential

pids=()
stop_children() {
  if (( ${#pids[@]} )); then
    kill -- "${pids[@]}" 2>/dev/null || true
    wait || true
  fi
}
trap stop_children EXIT
trap 'exit 0' TERM INT

Xvfb "$DISPLAY" -screen 0 1024x768x24 -nolisten tcp &
pids+=("$!")
for (( attempt=0; attempt<50; attempt++ )); do
  if xdpyinfo -display "$DISPLAY" >/dev/null 2>&1; then
    break
  fi
  sleep 0.1
done
if ! xdpyinfo -display "$DISPLAY" >/dev/null 2>&1; then
  printf '%s\n' 'desktop: Xvfb did not become ready' >&2
  exit 1
fi

dbus-run-session -- xfce4-session &
pids+=("$!")
x11vnc -norc -display "$DISPLAY" -rfbport 5900 -localhost -listen 127.0.0.1 \
  -passwdfile "$auth_file" -forever -shared -quiet &
pids+=("$!")

# If one of the three services stops, shut down the other two.
wait -n "${pids[@]}"
