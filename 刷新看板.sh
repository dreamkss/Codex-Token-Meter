#!/usr/bin/env sh
set -eu
umask 077
base=$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd)
exec python3 -B "$base/plugins/codex-token-meter/skills/codex-usage/scripts/usage.py" --tz "${TZ:-America/New_York}" --cache "$base/本机报告/usage.cache" --html "$base/本机报告/用量看板.html" --sidebar "$base/本机报告/用量侧栏.html" "$@"
