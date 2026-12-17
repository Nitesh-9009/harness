#!/usr/bin/env bash
# Rebuild the offline Hindi demo from the supplied illustrations.
# Needs: Python 3.11+, FFmpeg/FFprobe on PATH, pip install -r requirements.txt
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

python -m kathareel run examples/lion_and_hare.hi.json \
  --out runs/demo \
  --planner local \
  --video local \
  --tts edge \
  --art-dir examples/lion_and_hare/art \
  --max-attempts 2 \
  --force "$@"
