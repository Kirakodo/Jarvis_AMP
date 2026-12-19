#!/usr/bin/env bash
# Baut server/hud/assets/visi/visi.js aus github.com/joshkim456/visi (MIT) – fester Stand, kein React.
# Neu bauen: Stand unten ändern, dann `bash extras/visi/bauen.sh` und die Datei committen.
set -euo pipefail
STAND=a33c73865b6911dc2fb98b63017af10dca7442cb
HIER="$(cd "$(dirname "$0")" && pwd)"; REPO="$(cd "$HIER/../.." && pwd)"
TMP="$(mktemp -d)"; trap 'rm -rf "$TMP"' EXIT
git -C "$TMP" init -q visi && git -C "$TMP/visi" fetch -q --depth 1 https://github.com/joshkim456/visi.git "$STAND" && git -C "$TMP/visi" checkout -q FETCH_HEAD
cp "$HIER/eintrag.ts" "$TMP/eintrag.ts"
ZIEL="$REPO/server/hud/assets/visi"; mkdir -p "$ZIEL"
npx --yes esbuild@0.24.2 "$TMP/eintrag.ts" --bundle --minify --format=iife --target=es2017 --legal-comments=none \
  --banner:js="/* visi $STAND (github.com/joshkim456/visi) – MIT License, Copyright (c) 2026 joshkim456. Gebaut mit extras/visi/bauen.sh */" \
  --outfile="$ZIEL/visi.js"
cp "$TMP/visi/LICENSE" "$ZIEL/LICENSE.txt"
echo "fertig: $(wc -c < "$ZIEL/visi.js") Bytes"
