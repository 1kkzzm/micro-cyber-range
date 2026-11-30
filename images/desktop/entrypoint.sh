#!/usr/bin/env bash
set -euo pipefail
umask 077

as_student=()
as_vnc=()
if [[ $(id -u) == 0 ]]; then
  as_student=(setpriv --reuid=1000 --regid=1000 --clear-groups)
  # The separate VNC UID cannot attach to the X server's shared memory.
  as_vnc=(setpriv --reuid=1001 --regid=1001 --clear-groups env HOME=/home/desktop-vnc)
  vnc_options=(-noshm)
else
  vnc_options=()
fi

auth_file=${CR_VNC_PASSWORD_FILE:-/run/secrets/desktop_vnc_password}
if ! "${as_vnc[@]}" test -r "$auth_file"; then
  printf '%s\n' 'desktop: missing readable VNC password file' >&2
  exit 1
fi
mapfile -t credential < <("${as_vnc[@]}" cat -- "$auth_file")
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

"${as_student[@]}" Xvfb "$DISPLAY" -screen 0 1024x768x24 -nolisten tcp &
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

"${as_student[@]}" dbus-run-session -- xfce4-session &
pids+=("$!")
"${as_vnc[@]}" x11vnc "${vnc_options[@]}" -norc -display "$DISPLAY" -rfbport 5900 -localhost -listen 127.0.0.1 \
  -passwdfile "$auth_file" -forever -shared -quiet &
pids+=("$!")

# If one of the three services stops, shut down the other two.
wait -n "${pids[@]}"
