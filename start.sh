#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
umask 077
[ -x .venv/bin/python ] && [ -f models/active.json ] || { echo '请先运行 bash setup.sh'; exit 1; }
exec .venv/bin/python -u server.py
