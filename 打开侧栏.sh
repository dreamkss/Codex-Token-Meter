#!/usr/bin/env sh
set -eu
umask 077
base=$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd)
exec python3 -B "$base/plugins/codex-token-meter/skills/codex-usage/scripts/panel.py" --dir "$base/本机报告" "$@"
