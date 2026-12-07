#!/usr/bin/env bash
set -euo pipefail
work="$1"
output="$2"
producer="$3"
python scripts/public_sources.py check "$work/edrdg-pair"
printf '%s  %s\n' '793d26a8963bff8b4dc39e83190d6f1608449f25aa5a8b5f9163c44e8c39b684' "$work/tomoshi.db.zst" | sha256sum --check --status
zstd -d --force "$work/tomoshi.db.zst" -o "$work/tomoshi.db"
python scripts/vocab.py build "$work/edrdg-pair/JMdict_NG.gz" "$work/master.sqlite" --replace
python scripts/examples.py build "$work/master.sqlite" "$work/edrdg-pair/JMdict_e_NG_examp.gz" "$work/examples.sqlite" --replace
python scripts/catalog.py export "$work/master.sqlite" "$output" --examples "$work/examples.sqlite" --tomoshi "$work/tomoshi.db"
python scripts/public_catalog.py seal "$output" "$producer"
