#!/bin/bash
cd "$(dirname "$0")"
if [ ! -f .venv/bin/activate ]; then
  echo "Missing .venv. From this folder run:"
  echo "  python3 -m venv .venv && source .venv/bin/activate && pip install -e . && python -m playwright install chromium"
  exit 1
fi
# shellcheck disable=SC1091
source .venv/bin/activate
exec python -m reelfren_tool.gui
