#!/usr/bin/env bash
# Ruflo (github.com/ruvnet/ruflo, frueher claude-flow, MIT): Verwaltung fuer das KI-Team der Programmier-KI.
# Feste Version aus server/ruflo/package-lock.json (Pruefsummen von npm), ohne Installations-Skripte der Pakete,
# ohne die grossen Teile, die Jarvis nicht braucht. Aufruf: ruflo_install.sh <jarvis-ordner>. Rueckgabe 0 = bereit.
set -uo pipefail
R="${1:?jarvis-Ordner fehlt}"
Q="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/ruflo"
C="$R/ruflo"
NODE="$R/tools/node/bin/node"
JS="node_modules/@claude-flow/cli/bin/mcp-server.js"
mkdir -p "$C"
rm -f "$C/ready"
[[ -x "$NODE" ]] || { echo "Node fehlt (tools/node)."; exit 1; }
export PATH="$R/tools/node/bin:$PATH" npm_config_cache="$R/tools/npm-cache"
WANT="$(cat "$Q/package.json" "$Q/package-lock.json" | sha256sum | cut -c1-16)"
if [[ "$(cat "$C/stand" 2>/dev/null)" == "$WANT" && -f "$C/pkg/$JS" ]]; then
  echo "Ruflo ist aktuell ($(cat "$C/version" 2>/dev/null))."
else
  echo "Lade Ruflo (ca. 350 MB auf der Platte) ..."
  rm -rf "$C/pkg.new" && cp -r "$Q" "$C/pkg.new"
  if (cd "$C/pkg.new" && npm ci --ignore-scripts --omit=optional --no-audit --no-fund --loglevel=error) && [[ -f "$C/pkg.new/$JS" ]]; then
    rm -rf "$C/pkg" && mv "$C/pkg.new" "$C/pkg"
    "$NODE" -p "require('$C/pkg/node_modules/@claude-flow/cli/package.json').version" > "$C/version"
    echo "$WANT" > "$C/stand"
  else
    rm -rf "$C/pkg.new"
    [[ -f "$C/pkg/$JS" ]] || { echo "Ruflo konnte nicht geladen werden."; exit 1; }
    echo "Hinweis: neue Ruflo-Version nicht geladen, die bisherige bleibt."
  fi
fi
touch "$C/ready"
echo "Ruflo $(cat "$C/version" 2>/dev/null) ist bereit."
