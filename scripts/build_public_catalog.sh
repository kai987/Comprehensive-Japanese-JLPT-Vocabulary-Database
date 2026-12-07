#!/usr/bin/env bash
set -euo pipefail
work="$1"
output="$2"
producer="$3"
bash scripts/prepare_public_inputs.sh "$work"
python -m scripts.production_build "$work/edrdg-pair" "$work/tomoshi.db" "$work" "$output" "$producer" "${@:4}"
