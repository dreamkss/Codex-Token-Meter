#!/usr/bin/env sh
set -eu
base=$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd)
if [ -x /usr/lib/chatgpt/resources/codex ]; then
  cli=/usr/lib/chatgpt/resources/codex
else
  cli=codex
fi
"$cli" plugin marketplace add "$base"
"$cli" plugin add codex-token-meter@meter-local
"$cli" plugin list --marketplace meter-local
