#!/usr/bin/env bash
# Giữ lệnh benchmark quen thuộc cho quản trị viên.
set -euo pipefail
exec python3 "$(dirname "$0")/bench_resources.py" "$@"
