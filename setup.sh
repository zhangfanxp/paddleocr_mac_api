#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
umask 077
if [ "$(uname -s)" != Darwin ] || [ "$(uname -m)" != arm64 ]; then
  echo "需要 Apple Silicon Mac，终端应使用原生 arm64，不能通过 Rosetta 运行。" >&2
  exit 1
fi
export PATH="$HOME/.local/bin:/opt/homebrew/bin:$PATH"
if ! command -v uv >/dev/null; then
  echo '未找到 uv。先运行 curl -LsSf https://astral.sh/uv/install.sh | sh ，再重新执行本脚本。' >&2
  exit 1
fi
case "${1:-auto}" in auto|ms|hf) ;; *) echo '用法：bash setup.sh [auto|ms|hf]' >&2; exit 2 ;; esac
if [ ! -x .venv/bin/python ]; then
  uv venv --python 3.12 .venv
fi
.venv/bin/python -c 'import platform,sys; assert sys.version_info[:2]==(3,12) and platform.machine()=="arm64", "请使用原生 arm64 的 Python 3.12 虚拟环境"'
uv pip install --python .venv/bin/python -r requirements.txt -c requirements-macos-arm64.lock
uv pip check --python .venv/bin/python
.venv/bin/python -u prepare.py "${1:-auto}"
