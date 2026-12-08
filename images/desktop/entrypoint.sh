#!/usr/bin/env bash
set -euo pipefail
umask 077

protocol=${CR_DESKTOP_PROTOCOL:-vnc}
case "$protocol" in
  ssh)
    install -d -m 0755 /run/desktop
    mapfile -t credential </run/secrets/desktop_ssh_password
    if (( ${#credential[@]} != 1 )) || [[ ! ${credential[0]} =~ ^[A-Z2-7]{32}$ ]]; then
      printf '%s\n' 'desktop: invalid SSH credential' >&2
      exit 1
    fi
    printf 'student:%s\n' "${credential[0]}" | chpasswd
    unset credential
    if [[ ! -s /run/desktop/ssh_host_ed25519_key ]]; then
      dropbearkey -t ed25519 -f /run/desktop/ssh_host_ed25519_key >/dev/null
    fi
    if [[ ! -s /run/desktop/ssh_host_ed25519_key.pub ]]; then
      dropbearkey -y -f /run/desktop/ssh_host_ed25519_key | \
        grep '^ssh-ed25519 ' >/run/desktop/ssh_host_ed25519_key.pub
      chmod 0644 /run/desktop/ssh_host_ed25519_key.pub
    fi
    exec /usr/sbin/dropbear -F -E -w -j -k -T 3 \
      -p 127.0.0.1:2222 -r /run/desktop/ssh_host_ed25519_key
    ;;
  vnc|rdp) ;;
  *) exit 1 ;;
esac

as_student=()
as_vnc=()
if [[ $(id -u) == 0 ]]; then
  as_student=(setpriv --reuid=1000 --regid=1000 --clear-groups)
  as_vnc=(setpriv --reuid=1001 --regid=1001 --clear-groups env HOME=/home/desktop-vnc)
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
pids=()
vnc_dir=
stop_children() {
  if (( ${#pids[@]} )); then
    kill -- "${pids[@]}" 2>/dev/null || true
    wait || true
  fi
  if [[ -n $vnc_dir ]]; then
    "${as_vnc[@]}" rm -f -- "$vnc_dir/passwd"
    "${as_vnc[@]}" rmdir -- "$vnc_dir"
  fi
}
trap stop_children EXIT
trap 'exit 0' TERM INT

vnc_dir=$("${as_vnc[@]}" mktemp -d /tmp/desktop-vnc.XXXXXX)
"${as_vnc[@]}" sh -c 'umask 077; exec tigervncpasswd -f >"$1"' vnc "$vnc_dir/passwd" <<<"${credential[0]}"
unset credential

# ponytail: keep the lab at 1024x768 until desktop sizing is supported by the console UI.
"${as_vnc[@]}" Xtigervnc "$DISPLAY" -geometry 1024x768 -depth 24 -nolisten tcp \
  -rfbport 5900 -localhost -interface 127.0.0.1 -SecurityTypes VncAuth \
  -AcceptSetDesktopSize=0 -PasswordFile "$vnc_dir/passwd" -AlwaysShared \
  -AcceptCutText=0 -SendCutText=0 &
pids+=("$!")
for (( attempt=0; attempt<50; attempt++ )); do
  if xdpyinfo -display "$DISPLAY" >/dev/null 2>&1; then
    break
  fi
  sleep 0.1
done
if ! xdpyinfo -display "$DISPLAY" >/dev/null 2>&1; then
  printf '%s\n' 'desktop: Xtigervnc did not become ready' >&2
  exit 1
fi

"${as_student[@]}" dbus-run-session -- xfce4-session &
pids+=("$!")
if [[ $protocol == rdp ]]; then
  install -d -m 0755 /run/desktop /run/xrdp
  if [[ ! -s /run/desktop/rdp.key ]]; then
    openssl req -x509 -newkey rsa:2048 -nodes -days 30 -subj '/CN=cyberrange-desktop' \
      -keyout /run/desktop/rdp.key -out /run/desktop/rdp.crt >/dev/null 2>&1
    chmod 0644 /run/desktop/rdp.crt
  fi
  /usr/sbin/xrdp --nodaemon --config /etc/xrdp/cyberrange.ini &
  pids+=("$!")
fi

# Retire the session when one of its services stops.
wait -n "${pids[@]}"
