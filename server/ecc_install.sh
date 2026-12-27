#!/usr/bin/env bash
# AgentShield (npm ecc-agentshield, github.com/affaan-m/agentshield, MIT): prueft KI-Einstellungen von Projekten, ohne Netz.
# Feste Version aus server/ecc/package-lock.json (Pruefsummen von npm), ohne Installations-Skripte. Aufruf: ecc_install.sh <jarvis-ordner>
set -uo pipefail
R="${1:?jarvis-Ordner fehlt}"
Q="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/ecc"
C="$R/ecc"
JS="node_modules/ecc-agentshield/dist/index.js"
mkdir -p "$C"
rm -f "$C/ready"
[[ -x "$R/tools/node/bin/node" ]] || { echo "Node fehlt (tools/node)."; exit 1; }
export PATH="$R/tools/node/bin:$PATH" npm_config_cache="$R/tools/npm-cache"
WANT="$(cat "$Q/package.json" "$Q/package-lock.json" | sha256sum | cut -c1-16)"
if [[ "$(cat "$C/stand" 2>/dev/null)" != "$WANT" || ! -f "$C/pkg/$JS" ]]; then
  rm -rf "$C/pkg.new" && cp -r "$Q" "$C/pkg.new"
  if (cd "$C/pkg.new" && npm ci --ignore-scripts --omit=optional --no-audit --no-fund --loglevel=error) && [[ -f "$C/pkg.new/$JS" ]]; then
    rm -rf "$C/pkg" && mv "$C/pkg.new" "$C/pkg" && echo "$WANT" > "$C/stand"
  else
    rm -rf "$C/pkg.new"
    [[ -f "$C/pkg/$JS" ]] || { echo "AgentShield konnte nicht geladen werden."; exit 1; }
    echo "Hinweis: neue AgentShield-Version nicht geladen, die bisherige bleibt."
  fi
fi
touch "$C/ready"
echo "AgentShield ist bereit."
