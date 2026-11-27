#!/bin/bash
# Optional live check. Not for CI. Needs network, Playwright, and a passing Cloudflare check.
set -euo pipefail
cd "$(dirname "$0")/.."
if [ ! -f .venv/bin/activate ]; then
  echo "Missing .venv. See README.md."
  exit 1
fi
# shellcheck disable=SC1091
source .venv/bin/activate
URL="https://reelfren.net/watch/sereal/448123651494248448-contract-husband?ep=1&lang=id"
reelfren discover "$URL" --headful
reelfren episodes "$URL"
reelfren download "$URL" --episodes 1 --output "$HOME/Downloads/ReelFren"
