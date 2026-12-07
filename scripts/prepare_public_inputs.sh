#!/usr/bin/env bash
set -euo pipefail
work="$1"
python scripts/public_sources.py check "$work/edrdg-pair"
printf '%s  %s\n' '793d26a8963bff8b4dc39e83190d6f1608449f25aa5a8b5f9163c44e8c39b684' "$work/tomoshi.db.zst" | sha256sum --check --status
zstd -d --force "$work/tomoshi.db.zst" -o "$work/tomoshi.db"
