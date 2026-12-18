#!/usr/bin/env sh
set -eu
umask 077
base=$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd)
exec /usr/bin/python3 -B "$base/plugins/codex-token-meter/skills/codex-usage/scripts/settings.py" --dir "$base/本机报告" --tz "${TZ:-America/New_York}" "$@"
