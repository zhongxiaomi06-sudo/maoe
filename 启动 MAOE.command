#!/bin/zsh -f
cd -- "$0:A:h" || exit 1
umask 077
export PATH="$PWD/native/runtime/node_modules/node-bin-darwin-arm64/bin:/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/Applications/Ollama.app/Contents/Resources"
if [[ ! -x "$PWD/native/runtime/node_modules/node-bin-darwin-arm64/bin/node" || ! -f "$PWD/native/runtime/node_modules/@deepseek-ai/dsh/lib/bin.js" ]]; then
  print -u2 '请按 docs/native.md 安装本机运行依赖。'
  exit 1
fi
if [[ "$PWD" == "$HOME"/.maoe-labs/*/tool || -f ../binding.json ]]; then
  exec ../启动.command "$@"
fi
if [[ "$1" == --check ]]; then
  exec /usr/bin/env -i PATH="$PATH" HOME="$HOME" TMPDIR="${TMPDIR:-/tmp}" node native/launch.mjs "$@"
fi
exec /usr/bin/env -i PATH="$PATH" HOME="$HOME" TMPDIR="${TMPDIR:-/tmp}" /usr/bin/python3 -IB native/desktop.py "$@"
