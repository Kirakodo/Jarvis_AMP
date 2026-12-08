#!/usr/bin/env bash
# Jarvis fuer AMP: installiert bzw. aktualisiert alles im Instanz-Ordner.
# Wird von AMP beim "Update" aufgerufen. Braucht kein root.
#
# Ordner (relativ zu jarvis/):
#   app/         dieses Repo (wird bei jedem Update ersetzt)
#   tools/       uv, Python, Ollama
#   openjarvis/  OpenJarvis-Quellcode und seine .venv
#   tts/         Piper-Umgebung und Stimme
#   data/        Gedaechtnis, Modelle, Zertifikat (bleibt bei Updates erhalten)
set -euo pipefail

R="$(cd "$(dirname "$0")/../.." && pwd)"
cd "$R"
mkdir -p tools/bin data tts/voices

case "$(uname -m)" in
  x86_64|amd64) ARCH=amd64; UVARCH=x86_64 ;;
  aarch64|arm64) ARCH=arm64; UVARCH=aarch64 ;;
  *) echo "Nicht unterstuetzte CPU: $(uname -m)"; exit 1 ;;
esac

dl() { # dl <url> <datei>
  if command -v curl >/dev/null 2>&1; then curl -fsSL --retry 5 --retry-delay 10 --retry-all-errors --connect-timeout 30 -o "$2" "$1"; else wget -q --tries=5 --timeout=60 -O "$2" "$1"; fi
}

export UV_PYTHON_INSTALL_DIR="$R/tools/python"
export UV_CACHE_DIR="$R/tools/uv-cache"
# Langsame oder wackelige Verbindung zu PyPI: laengere Wartezeit, mehr Versuche, weniger gleichzeitige Downloads.
# Fertige Downloads bleiben im Cache, ein erneuter Versuch macht dort weiter.
export UV_HTTP_TIMEOUT=300 UV_HTTP_RETRIES=8 UV_CONCURRENT_DOWNLOADS=4
UV="$R/tools/bin/uv"
retry() {  # retry <befehl...>: bis zu 4 Versuche mit Pause
  local n
  for n in 1 2 3 4; do
    "$@" && return 0
    [[ $n == 4 ]] && break
    echo "Download fehlgeschlagen, neuer Versuch $((n + 1))/4 in $((n * 15)) s ..."
    sleep $((n * 15))
  done
  echo "FEHLER: Download nach 4 Versuchen fehlgeschlagen. Bitte spaeter erneut 'Update' klicken."
  return 1
}

echo "[1/7] uv"
if [[ ! -x "$UV" ]]; then
  dl "https://github.com/astral-sh/uv/releases/latest/download/uv-${UVARCH}-unknown-linux-gnu.tar.gz" uv.tgz
  tar -xzf uv.tgz -C tools/bin --strip-components=1
  rm -f uv.tgz
fi
"$UV" --version

PY() { "$UV" run --no-project --python 3.12 python "$@"; }

echo "[2/7] OpenJarvis"
dl "https://codeload.github.com/open-jarvis/OpenJarvis/tar.gz/refs/heads/main" oj.tgz
rm -rf openjarvis.new && mkdir openjarvis.new
tar -xzf oj.tgz -C openjarvis.new --strip-components=1 && rm -f oj.tgz
if [[ -d openjarvis/.venv ]]; then mv openjarvis/.venv openjarvis.new/.venv; fi
rm -rf openjarvis && mv openjarvis.new openjarvis
(cd openjarvis && retry "$UV" sync --frozen --no-dev --python 3.12 --extra server --extra speech)
retry "$UV" pip install --python openjarvis/.venv/bin/python --upgrade pypdf   # PDF-Text fuer das Gedaechtnis (HUD)
# Optional fuer das Dokument-Fenster: Bilder wie HEIC/TIFF/BMP umwandeln, Outlook-Mails (.msg) lesen. Fehler hier stoeren nicht.
"$UV" pip install --python openjarvis/.venv/bin/python --upgrade pillow pillow-heif extract-msg || echo "Hinweis: Bild-/Outlook-Zusatz nicht installiert"
# Optional fuer externe Kameras (RTSP): ffmpeg als Python-Paket, falls das System keins hat
"$UV" pip install --python openjarvis/.venv/bin/python --upgrade imageio-ffmpeg || echo "Hinweis: ffmpeg fuer RTSP-Kameras nicht installiert"

echo "[3/7] Piper-Sprachdienst"
[[ -d tts/.venv ]] || "$UV" venv --python 3.12 tts/.venv
retry "$UV" pip install --python tts/.venv/bin/python --upgrade piper-tts
V=de_DE-thorsten-high
if [[ ! -s "tts/voices/$V.onnx" ]]; then
  base="https://huggingface.co/rhasspy/piper-voices/resolve/main/de/de_DE/thorsten/high"
  dl "$base/$V.onnx" "tts/voices/$V.onnx"
  dl "$base/$V.onnx.json" "tts/voices/$V.onnx.json"
fi

echo "[4/7] Ollama"
mkdir -p tools/ollama
dl "https://github.com/ollama/ollama/releases/latest/download/ollama-linux-${ARCH}.tar.zst" ollama.tar.zst
rm -rf tools/ollama/*
"$UV" run --no-project --python 3.12 --with zstandard python - <<'PYEOF'
import tarfile, zstandard
with open("ollama.tar.zst", "rb") as f, zstandard.ZstdDecompressor().stream_reader(f) as r:
    tarfile.open(fileobj=r, mode="r|").extractall("tools/ollama", filter="tar")
PYEOF
rm -f ollama.tar.zst
echo "Ollama $(tools/ollama/bin/ollama --version 2>&1 | grep -oE "[0-9]+\.[0-9]+\.[0-9]+" | tail -n 1) installiert."

echo "[5/7] lego (echte Zertifikate von Let's Encrypt)"
# Fest auf lego v4: v5 hat eine neue Befehlszeile (Fehler "flag provided but not defined: -accept-tos")
LEGO_TAG="${JARVIS_LEGO_VERSION:-v4.35.2}"
if [[ ! -x tools/lego/lego ]] || [[ "$(cat tools/lego/version 2>/dev/null)" != "$LEGO_TAG" ]]; then
  dl "https://github.com/go-acme/lego/releases/download/${LEGO_TAG}/lego_${LEGO_TAG}_linux_${ARCH}.tar.gz" lego.tgz
  rm -rf tools/lego && mkdir -p tools/lego && tar -xzf lego.tgz -C tools/lego && rm -f lego.tgz
  echo "$LEGO_TAG" > tools/lego/version
fi
tools/lego/lego --version | head -1

echo "[6/7] Grundeinstellungen"
mkdir -p data/.openjarvis
[[ -f data/.openjarvis/config.toml ]] || cp app/server/config.toml data/.openjarvis/config.toml
if [[ ! -s data/api.key ]]; then
  PY -c "import secrets; print(secrets.token_hex(32))" > data/api.key
  chmod 600 data/api.key
fi
chmod +x app/server/*.sh
# Stand merken, damit das HUD neue Versionen erkennt (Zweig: JARVIS_REPO_BRANCH in settings.env, sonst main)
BR=$(grep -E '^JARVIS_REPO_BRANCH=' data/settings.env 2>/dev/null | tail -1 | cut -d= -f2- || true)   # kein Treffer ist ok (pipefail)
PY -c "import urllib.request,sys; r=urllib.request.Request(sys.argv[1], headers={'Accept':'application/vnd.github.sha','User-Agent':'jarvis'}); print(urllib.request.urlopen(r, timeout=15).read().decode().strip())" \
  "https://api.github.com/repos/Kirakodo/Jarvis_AMP/commits/${BR:-main}" > app/VERSION 2>/dev/null || rm -f app/VERSION

echo "[7/7] Weltblick (God's Eye View, Open Source)"
# Globus mit Live-Daten als Seite im HUD. Aus mit JARVIS_WELTBLICK=0 in data/settings.env.
# Quellcode: github.com/bilawalsidhu/gods-eye-view (MIT). Stand fest (JARVIS_WELTBLICK_REF), damit ein Update nichts kaputt macht.
setting() { grep -E "^$1=" data/settings.env 2>/dev/null | tail -1 | cut -d= -f2- | tr -d '\r' || true; }
WB_ON="$(setting JARVIS_WELTBLICK)"
WB_REF="$(setting JARVIS_WELTBLICK_REF)"; WB_REF="${WB_REF:-8363bdbc68e56af8ea4197e8f1ba6c631b95dab5}"
NODE_VER="v24.22.2"
wb_install() {
  local narch=x64; [[ $ARCH == arm64 ]] && narch=arm64
  if [[ "$(cat tools/node/version 2>/dev/null)" != "$NODE_VER" ]]; then
    echo "Lade Node ${NODE_VER} (ca. 30 MB) ..."
    dl "https://nodejs.org/dist/${NODE_VER}/node-${NODE_VER}-linux-${narch}.tar.xz" node.tar.xz || return 1
    rm -rf tools/node && mkdir -p tools/node
    PY - <<'PYEOF' || return 1
import lzma, tarfile
with lzma.open("node.tar.xz") as f:
    tarfile.open(fileobj=f, mode="r|").extractall("tools/node.tmp", filter="tar")
PYEOF
    mv tools/node.tmp/node-*/* tools/node/ && rm -rf tools/node.tmp node.tar.xz
    echo "$NODE_VER" > tools/node/version
  fi
  export PATH="$R/tools/node/bin:$PATH"
  echo "Node $(node --version)"
  if [[ "$(cat weltblick/ref 2>/dev/null)" == "$WB_REF" && -d weltblick/app/node_modules/vite ]]; then
    echo "Weltblick ist aktuell (${WB_REF:0:7})."; return 0
  fi
  mkdir -p weltblick
  echo "Lade Weltblick-Quellcode (${WB_REF:0:7}, ca. 150 MB) ..."
  dl "https://codeload.github.com/bilawalsidhu/gods-eye-view/tar.gz/${WB_REF}" gev.tgz || return 1
  rm -rf weltblick/app.new && mkdir weltblick/app.new
  tar -xzf gev.tgz -C weltblick/app.new --strip-components=1 && rm -f gev.tgz
  # Eigene Schluessel (POWER UP) und Zwischenspeicher bleiben erhalten
  for k in .env .gev-cache .gev-logs; do [[ -e weltblick/app/$k ]] && mv "weltblick/app/$k" weltblick/app.new/; done
  echo "Installiere Weltblick-Pakete (ca. 500 MB, dauert einige Minuten, die Konsole bleibt dabei ruhig) ..."
  (cd weltblick/app.new && PUPPETEER_SKIP_DOWNLOAD=1 npm_config_cache="$R/tools/npm-cache" retry npm ci --no-audit --no-fund --loglevel=error) || return 1
  rm -rf weltblick/app && mv weltblick/app.new weltblick/app
  echo "$WB_REF" > weltblick/ref
  echo "Weltblick installiert (${WB_REF:0:7})."
}
if [[ "$WB_ON" == "0" ]]; then
  echo "Weltblick ist aus (JARVIS_WELTBLICK=0)."
elif ! wb_install; then
  echo "WARNUNG: Weltblick konnte nicht installiert werden. Jarvis laeuft trotzdem. Spaeter erneut 'Update' klicken."
fi

rm -rf tools/tailscale  # frueher genutzt, nicht mehr noetig
echo "Installation fertig."
