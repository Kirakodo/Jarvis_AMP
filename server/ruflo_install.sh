#!/usr/bin/env bash
# Ruflo (github.com/ruvnet/ruflo, frueher claude-flow, MIT): Verwaltung fuer das KI-Team der Programmier-KI.
# Getestete Version aus server/ruflo/package-lock.json (Pruefsummen von npm), ohne Installations-Skripte der Pakete,
# ohne die grossen Teile, die Jarvis nicht braucht. Aufruf: ruflo_install.sh <jarvis-ordner> [neu|zurueck]. Rueckgabe 0 = bereit.
#   neu      neueste Version von npm holen, ausprobieren (ruflo_probe.mjs) und nur dann benutzen. Rueckgabe 3 = passt nicht zu Jarvis,
#            Version und Grund stehen in ruflo/passt_nicht (mit Tab getrennt), die bisherige laeuft weiter.
#   zurueck  selbst geholte Version verwerfen
# Eine selbst geholte Version bleibt bei Jarvis-Updates, bis Jarvis dieselbe oder eine neuere mitbringt (ruflo/eigene).
set -uo pipefail
R="${1:?jarvis-Ordner fehlt}"
WAS="${2:-}"
HIER="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
Q="$HIER/ruflo"
C="$R/ruflo"
NODE="$R/tools/node/bin/node"
JS="node_modules/@claude-flow/cli/bin/mcp-server.js"
mkdir -p "$C"
rm -f "$C/ready" "$C/passt_nicht"
[[ -x "$NODE" ]] || { echo "Node fehlt (tools/node)."; exit 1; }
export PATH="$R/tools/node/bin:$PATH" npm_config_cache="$R/tools/npm-cache"
hoeher() { [[ "$1" != "$2" && "$(printf '%s\n%s\n' "$1" "$2" | sort -V | tail -n 1)" == "$1" ]]; }   # hoeher <a> <b>: a neuer als b
NPM=(npm --ignore-scripts --no-audit --no-fund --loglevel=error)
MIT="$("$NODE" -p "require('$Q/package.json').dependencies['@claude-flow/cli']")"
[[ "$WAS" == zurueck ]] && rm -f "$C/eigene"
ZIEL="$MIT"
EIGENE="$(cat "$C/eigene" 2>/dev/null)"
[[ -n "$EIGENE" ]] && hoeher "$EIGENE" "$MIT" && ZIEL="$EIGENE"
if [[ "$WAS" == neu ]]; then
  NEU="$("${NPM[@]}" view @claude-flow/cli@latest version 2>/dev/null)"
  [[ "$NEU" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]] || { echo "Die neueste Ruflo-Version ist gerade nicht zu erfahren."; [[ -f "$C/pkg/$JS" ]] && touch "$C/ready"; exit 1; }
  hoeher "$NEU" "$ZIEL" && ZIEL="$NEU"
fi
if [[ "$ZIEL" == "$MIT" ]]; then WANT="$(cat "$Q/package.json" "$Q/package-lock.json" | sha256sum | cut -c1-16)"; else WANT="npm-$ZIEL"; fi

holen() {   # legt $ZIEL in pkg.new an
  rm -rf "$C/pkg.new" && cp -r "$Q" "$C/pkg.new" && cd "$C/pkg.new" || return 1
  # Neuere Version: Pruefsummen-Liste dafuer aus der npm-Registry erneuern, danach wie immer streng nach Liste laden
  if [[ "$ZIEL" != "$MIT" ]]; then "${NPM[@]}" install --package-lock-only --omit=optional --save-exact "@claude-flow/cli@$ZIEL" || return 1; fi
  "${NPM[@]}" ci --omit=optional && [[ -f "$C/pkg.new/$JS" ]]
}

if [[ "$(cat "$C/stand" 2>/dev/null)" == "$WANT" && -f "$C/pkg/$JS" ]]; then
  echo "Ruflo ist aktuell ($(cat "$C/version" 2>/dev/null))."
else
  echo "Lade Ruflo $ZIEL (ca. 350 MB auf der Platte) ..."
  GRUND=""
  if (holen); then
    [[ "$ZIEL" == "$MIT" ]] || GRUND="$("$NODE" "$HIER/ruflo_probe.mjs" "$C/pkg.new/$JS")"
    if [[ -n "$GRUND" ]]; then
      rm -rf "$C/pkg.new"
      printf '%s\tRuflo %s %s.\n' "$ZIEL" "$ZIEL" "$GRUND" > "$C/passt_nicht"
      echo "Ruflo $ZIEL $GRUND. Die bisherige Version bleibt."
      [[ -f "$C/pkg/$JS" ]] && touch "$C/ready"
      exit 3
    fi
    rm -rf "$C/pkg" && mv "$C/pkg.new" "$C/pkg"
    "$NODE" -p "require('$C/pkg/node_modules/@claude-flow/cli/package.json').version" > "$C/version"
    echo "$WANT" > "$C/stand"
    if [[ "$ZIEL" == "$MIT" ]]; then rm -f "$C/eigene"; else echo "$ZIEL" > "$C/eigene"; fi
  else
    rm -rf "$C/pkg.new"
    [[ -f "$C/pkg/$JS" ]] || { echo "Ruflo konnte nicht geladen werden."; exit 1; }
    touch "$C/ready"
    echo "Hinweis: neue Ruflo-Version nicht geladen, die bisherige bleibt."
    [[ -n "$WAS" ]] && exit 1
  fi
fi
touch "$C/ready"
echo "Ruflo $(cat "$C/version" 2>/dev/null) ist bereit."
