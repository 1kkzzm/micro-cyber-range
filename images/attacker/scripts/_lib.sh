#!/bin/bash
# Parse "--key value" thành biến ARG_key. Dùng: source _lib.sh; parse_args "$@"
parse_args() {
  while [[ $# -gt 0 ]]; do
    case "$1" in
      --*) local k="${1#--}"; k="${k//-/_}"; printf -v "ARG_${k}" '%s' "${2:-}"; shift 2 ;;
      *) shift ;;
    esac
  done
}
log() { echo "[$(date +%H:%M:%S)] $*"; }
require() { [[ -n "${!1:-}" ]] || { echo "Thiếu tham số --${1#ARG_}" >&2; exit 2; }; }
