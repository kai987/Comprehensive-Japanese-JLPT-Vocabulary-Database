#!/usr/bin/env bash
set -euo pipefail
tomoshi_only=false
if [[ "${1:-}" == '--tomoshi-only' ]]; then
  tomoshi_only=true
  shift
fi
work="${1:?public source directory required}"
pair="$work/edrdg-pair"
mkdir -p "$work"
download() {
  local label="$1" url="$2" target="$3"
  echo "Downloading $label from $url"
  if ! curl --fail --silent --show-error --location \
    --proto '=https' --proto-redir '=https' \
    --connect-timeout 10 --max-time 75 \
    --retry 1 --retry-delay 3 --retry-max-time 90 \
    --output "$target.part" "$url"; then
    rm -f "$target.part"
    return 1
  fi
  mv "$target.part" "$target"
  echo "$label: $(wc -c < "$target") bytes"
}
tomoshi_sha='793d26a8963bff8b4dc39e83190d6f1608449f25aa5a8b5f9163c44e8c39b684'
verify_tomoshi() {
  printf '%s  %s\n' "$tomoshi_sha" "$work/tomoshi.db.zst" | sha256sum --check --status
}
get_tomoshi() {
  if verify_tomoshi 2>/dev/null; then
    echo "Tomoshi archive cache verified"
  else
    rm -f "$work/tomoshi.db.zst"
    download 'Tomoshi v2026-11-16' \
      'https://github.com/tomoshi-app/tomoshi-dict-data/releases/download/v2026-11-16/tomoshi-dict-open.db.zst' \
      "$work/tomoshi.db.zst" || return 1
    verify_tomoshi
  fi
}
get_pair() {
  if python scripts/public_sources.py check "$pair"; then
    echo "EDRDG raw pair cache HIT"
    return 0
  fi
  rm -rf "$pair";mkdir -p "$pair"
  local p1 p2 failed=0
  download 'JMdict NG' 'https://www.edrdg.org/pub/Nihongo/JMdict_NG.gz' "$pair/JMdict_NG.gz" & p1=$!
  download 'JMdict examples' 'https://www.edrdg.org/pub/Nihongo/JMdict_e_NG_examp.gz' "$pair/JMdict_e_NG_examp.gz" & p2=$!
  wait "$p1" || failed=1
  wait "$p2" || failed=1
  if (( failed )); then
    rm -rf "$pair"
    echo 'EDRDG official source unavailable' >&2
    return 28
  fi
  python scripts/public_sources.py seal "$pair"
}
# Frozen regressions obtain their exact JMdict pair from ci/frozen_artifacts.py.
# They may still reuse the same pinned Tomoshi acquisition without a live refresh.
if "$tomoshi_only"; then
  get_tomoshi
  exit 0
fi
# Both sources run concurrently. Only EDRDG network acquisition errors permit the recovery path.
get_pair & p1=$!
get_tomoshi & p2=$!
a=0;b=0
wait "$p1" || a=$?
wait "$p2" || b=$?
if (( a==28 )); then exit 28; fi
if (( a!=0 || b!=0 )); then exit 1; fi
