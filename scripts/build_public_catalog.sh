#!/usr/bin/env bash
set -euo pipefail
work="$1"
output="$2"
producer="$3"
mkdir -p "$work"
download() {
  local label="$1" url="$2" target="$3"
  local started=$SECONDS
  echo "Downloading $label"
  if ! curl --fail --silent --show-error --location \
    --proto '=https' --proto-redir '=https' \
    --connect-timeout 10 --max-time 75 \
    --retry 1 --retry-delay 3 --retry-max-time 90 \
    --output "$target.part" "$url"; then
    rm -f "$target.part"
    return 1
  fi
  mv "$target.part" "$target"
  echo "$label: $(wc -c < "$target") bytes in $((SECONDS-started)) seconds"
}
tomoshi_sha='793d26a8963bff8b4dc39e83190d6f1608449f25aa5a8b5f9163c44e8c39b684'
verify_tomoshi() {
  printf '%s  %s\n' "$tomoshi_sha" "$work/tomoshi.db.zst" | sha256sum --check --status
}
get_tomoshi() {
  if verify_tomoshi 2>/dev/null; then
    echo "Tomoshi archive cache verified (pinned SHA-256)"
  else
    rm -f "$work/tomoshi.db.zst"
    download 'Tomoshi v2026-11-16' \
      'https://github.com/tomoshi-app/tomoshi-dict-data/releases/download/v2026-11-16/tomoshi-dict-open.db.zst' \
      "$work/tomoshi.db.zst" || return 1
    verify_tomoshi
  fi
}
# Run independent acquisitions in parallel and check every exit status.
download 'JMdict NG' 'https://www.edrdg.org/pub/Nihongo/JMdict_NG.gz' "$work/JMdict_NG.gz" &
p1=$!
download 'JMdict examples' 'https://www.edrdg.org/pub/Nihongo/JMdict_e_NG_examp.gz' "$work/JMdict_e_NG_examp.gz" &
p2=$!
get_tomoshi &
p3=$!
failed=0
for pid in "$p1" "$p2" "$p3"; do
  wait "$pid" || failed=1
done
if (( failed )); then
  echo 'One or more source downloads failed; no partial catalog will be published.' >&2
  exit 1
fi
gzip -t "$work/JMdict_NG.gz" "$work/JMdict_e_NG_examp.gz"
zstd -d --force "$work/tomoshi.db.zst" -o "$work/tomoshi.db"
python scripts/vocab.py build "$work/JMdict_NG.gz" "$work/master.sqlite" --replace
python scripts/examples.py build "$work/master.sqlite" "$work/JMdict_e_NG_examp.gz" "$work/examples.sqlite" --replace
python scripts/catalog.py export "$work/master.sqlite" "$output" --examples "$work/examples.sqlite" --tomoshi "$work/tomoshi.db"
python scripts/public_catalog.py seal "$output" "$producer"
