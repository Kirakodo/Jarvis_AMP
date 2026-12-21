#!/usr/bin/env bash
# Crucible (github.com/codepawl/crucible, MIT): offene 3D-Engine mit MCP-Server fuer KI-Agenten.
# Jarvis baut damit 3D-Szenen aus einem Satz, schaut sie an, rendert Bilder/Videos und exportiert GLB.
# Ohne root: npm-Paket @codepawlhq/crucible nach jarvis/crucible/pkg, dazu ein Chrome ohne Bildschirm
# (System-Chrome/Chromium, sonst "Chrome for Testing headless shell"; fehlende Bibliotheken per apt-get download).
# Aufruf: crucible_install.sh <jarvis-ordner>. Rueckgabe 0 = bereit (Marker crucible/ready).
# Einstellungen (data/settings.env): JARVIS_CRUCIBLE_VERSION (fest, z. B. 0.31.0; leer = neueste),
# JARVIS_CRUCIBLE_BROWSER (eigener Chrome-Pfad).
set -uo pipefail
R="${1:?jarvis-Ordner fehlt}"
C="$R/crucible"
mkdir -p "$C"
rm -f "$C/ready"
source "$R/app/server/progress.sh" 2>/dev/null || dl() { curl -fsSL --retry 5 --connect-timeout 30 -o "$2" "$1"; }
unz() {  # unz <zip> <ziel>: unzip, sonst Python von uv
  if command -v unzip >/dev/null 2>&1; then unzip -q -o "$1" -d "$2" && return 0; fi
  "$R/tools/bin/uv" run --no-project --python 3.12 python -c "import zipfile,sys; zipfile.ZipFile(sys.argv[1]).extractall(sys.argv[2])" "$1" "$2"
}
setting() { grep -E "^$1=" "$R/data/settings.env" 2>/dev/null | tail -1 | cut -d= -f2- | tr -d '\r' || true; }
NODE="$R/tools/node/bin/node"
NPM="$R/tools/node/bin/npm"
[[ -x "$NODE" ]] || { echo "Node fehlt (tools/node). Crucible braucht Node 20.19 oder neuer."; exit 1; }
export PATH="$R/tools/node/bin:$PATH" npm_config_cache="$R/tools/npm-cache"

# ---- 1. Crucible-Paket (nur neu laden, wenn sich die Version geaendert hat) ----
WANT="$(setting JARVIS_CRUCIBLE_VERSION)"
if [[ -z "$WANT" ]]; then
  WANT="$("$NPM" view @codepawlhq/crucible version 2>/dev/null | tail -1 | tr -d '[:space:]' || true)"
fi
HAVE="$(cat "$C/version" 2>/dev/null)"
PKG="$C/pkg/node_modules/@codepawlhq/crucible"
if [[ -n "$WANT" && "$WANT" == "$HAVE" && -f "$PKG/bin/crucible-mcp.mjs" ]]; then
  echo "Crucible ist aktuell ($HAVE)."
else
  [[ -n "$WANT" ]] || { [[ -f "$PKG/bin/crucible-mcp.mjs" ]] && WANT="$HAVE"; }
  [[ -n "$WANT" ]] || { echo "npm-Verzeichnis nicht erreichbar, Crucible nicht geladen."; exit 1; }
  echo "Lade Crucible $WANT (ca. 60 MB) ..."
  rm -rf "$C/pkg.new" && mkdir -p "$C/pkg.new"
  printf '{"name":"jarvis-crucible","private":true}\n' > "$C/pkg.new/package.json"
  if ! (cd "$C/pkg.new" && "$NPM" install --no-audit --no-fund --loglevel=error "@codepawlhq/crucible@$WANT"); then
    rm -rf "$C/pkg.new"
    [[ -f "$PKG/bin/crucible-mcp.mjs" ]] && echo "Hinweis: Crucible $WANT nicht geladen, die bisherige Version bleibt." || exit 1
  else
    rm -rf "$C/pkg" && mv "$C/pkg.new" "$C/pkg"
    echo "$WANT" > "$C/version"
  fi
fi
"$NODE" "$PKG/bin/crucible-mcp.mjs" --version >/dev/null 2>&1 || { echo "crucible-mcp startet nicht."; exit 1; }

# ---- 2. Chrome ohne Bildschirm ----
runs() { "$1" --headless --no-sandbox --disable-gpu --version >/dev/null 2>&1; }
B=""
CB="$(setting JARVIS_CRUCIBLE_BROWSER)"
if [[ -n "$CB" && -x "$CB" ]] && runs "$CB"; then B="$CB"; fi
if [[ -z "$B" ]]; then
  for n in google-chrome-stable google-chrome chromium chromium-browser chrome-headless-shell; do
    p="$(command -v "$n" 2>/dev/null || true)"
    [[ -n "$p" ]] || continue
    if runs "$p"; then B="$p"; break; fi
  done
fi
if [[ -z "$B" ]]; then
  case "$(uname -m)" in x86_64|amd64) PLAT=linux64 ;; *) PLAT="" ;; esac
  [[ -n "$PLAT" ]] || { echo "Fuer diese CPU gibt es keinen fertigen Chrome. Bitte Chromium installieren oder JARVIS_CRUCIBLE_BROWSER setzen."; exit 1; }
  CV="$("$NODE" -e "fetch('https://googlechromelabs.github.io/chrome-for-testing/last-known-good-versions.json').then(r=>r.json()).then(d=>console.log(d.channels.Stable.version)).catch(()=>{})" 2>/dev/null || true)"
  CV="${CV:-$(cat "$C/chrome/version" 2>/dev/null)}"
  [[ -n "$CV" ]] || CV="131.0.6778.204"
  SH="$C/chrome/chrome-headless-shell-$PLAT/chrome-headless-shell"
  if [[ "$(cat "$C/chrome/version" 2>/dev/null)" != "$CV" || ! -x "$SH" ]]; then
    echo "Lade Chrome ohne Bildschirm $CV (ca. 110 MB) ..."
    rm -rf "$C/chrome.new" && mkdir -p "$C/chrome.new"
    if (cd "$C/chrome.new" && dl "https://storage.googleapis.com/chrome-for-testing-public/$CV/$PLAT/chrome-headless-shell-$PLAT.zip" chs.zip) \
       && unz "$C/chrome.new/chs.zip" "$C/chrome.new"; then
      rm -f "$C/chrome.new/chs.zip"
      chmod +x "$C/chrome.new/chrome-headless-shell-$PLAT/chrome-headless-shell" "$C/chrome.new/chrome-headless-shell-$PLAT/"*.so* 2>/dev/null || true
      echo "$CV" > "$C/chrome.new/version"
      rm -rf "$C/chrome" && mv "$C/chrome.new" "$C/chrome"
    else
      rm -rf "$C/chrome.new"
      echo "Chrome-Download fehlgeschlagen."
    fi
  fi
  [[ -x "$SH" ]] || { echo "Kein Chrome vorhanden."; exit 1; }
  # Fehlende System-Bibliotheken (Server ohne Desktop) ohne root nachladen
  L="$C/libs/root"
  LIBP=""
  for d in "$L/usr/lib/x86_64-linux-gnu" "$L/lib/x86_64-linux-gnu" "$L/usr/lib"; do [[ -d "$d" ]] && LIBP="$LIBP:$d"; done
  MISS="$(LD_LIBRARY_PATH="${LIBP#:}" ldd "$SH" 2>/dev/null | grep "not found" || true)"
  if [[ -n "$MISS" ]]; then
    echo "Chrome braucht noch Bibliotheken:"; echo "$MISS" | head -n 8
    command -v apt-get >/dev/null 2>&1 || { echo "Kein apt auf diesem Server: bitte die Chrome-Bibliotheken installieren lassen."; exit 1; }
    A="$C/libs/apt"
    mkdir -p "$A/state/lists/partial" "$A/cache/archives/partial" "$C/libs/debs"
    O=(-o "Dir::State=$A/state" -o "Dir::State::status=/var/lib/dpkg/status" -o "Dir::Cache=$A/cache"
       -o "Debug::NoLocking=1" -o "APT::Sandbox::User=$(id -un)" -o "Acquire::Retries=3")
    apt-get "${O[@]}" -qq update || { echo "Paketliste nicht ladbar"; exit 1; }
    WANTED=()
    for p in libnss3 libnspr4 libatk1.0-0 libatk1.0-0t64 libatk-bridge2.0-0 libatk-bridge2.0-0t64 libcups2 libcups2t64 libdrm2 \
             libxkbcommon0 libxcomposite1 libxdamage1 libxfixes3 libxrandr2 libgbm1 libpango-1.0-0 libcairo2 libasound2 \
             libasound2t64 libdbus-1-3 libxshmfence1 libx11-6 libxcb1 libxext6 libexpat1 libglib2.0-0 libglib2.0-0t64 libudev1 \
             libatspi2.0-0 libatspi2.0-0t64 libxi6 libxtst6 fonts-liberation; do
      apt-cache "${O[@]}" show "$p" >/dev/null 2>&1 && WANTED+=("$p")
    done
    mapfile -t ALL < <(apt-cache "${O[@]}" depends --recurse --no-recommends --no-suggests --no-conflicts --no-breaks \
      --no-replaces --no-enhances --no-pre-depends "${WANTED[@]}" 2>/dev/null | grep -E '^[a-z0-9]' | sort -u)
    NEED=()
    for p in "${ALL[@]}"; do
      dpkg-query -W -f='${Status}' "$p" 2>/dev/null | grep -q "ok installed" || NEED+=("$p")
    done
    echo "Lade ${#NEED[@]} Bibliotheken fuer Chrome ..."
    (cd "$C/libs/debs" && for p in "${NEED[@]}"; do
       ls "${p}"_*.deb >/dev/null 2>&1 && continue
       apt-get "${O[@]}" -qq download "$p" >/dev/null 2>&1 || echo "  (uebersprungen: $p)"
     done)
    rm -rf "$L.new" && mkdir -p "$L.new"
    for f in "$C/libs/debs"/*.deb; do [[ -f "$f" ]] && { dpkg-deb -x "$f" "$L.new" || echo "  (nicht entpackt: $f)"; }; done
    rm -rf "$L" && mv "$L.new" "$L"
    LIBP=""
    for d in "$L/usr/lib/x86_64-linux-gnu" "$L/lib/x86_64-linux-gnu" "$L/usr/lib"; do [[ -d "$d" ]] && LIBP="$LIBP:$d"; done
  fi
  cat > "$C/chrome-start" <<EOF
#!/bin/sh
# Startet den mitgebrachten Chrome ohne Bildschirm mit seinen eigenen Bibliotheken (von Jarvis angelegt)
$( [[ -n "$LIBP" ]] && echo "export LD_LIBRARY_PATH=\"${LIBP#:}\${LD_LIBRARY_PATH:+:\$LD_LIBRARY_PATH}\"" )
export FONTCONFIG_PATH="\${FONTCONFIG_PATH:-/etc/fonts}"
exec "$SH" "\$@"
EOF
  chmod +x "$C/chrome-start"
  runs "$C/chrome-start" || { echo "Chrome startet nicht:"; "$C/chrome-start" --headless --no-sandbox --version 2>&1 | tail -n 3; exit 1; }
  B="$C/chrome-start"
fi
echo "$B" > "$C/browser"
echo "Chrome fuer Crucible: $B"
touch "$C/ready"
echo "Crucible $(cat "$C/version" 2>/dev/null) ist bereit."
exit 0
