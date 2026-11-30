#!/usr/bin/env bash
set -euo pipefail

case "${CR_DESKTOP_PROTOCOL:-vnc}" in
  ssh) exec cat /run/desktop/ssh_host_ed25519_key.pub ;;
  rdp) openssl x509 -in /run/desktop/rdp.crt -noout -sha256 -fingerprint | cut -d= -f2 ;;
  *) exit 1 ;;
esac
