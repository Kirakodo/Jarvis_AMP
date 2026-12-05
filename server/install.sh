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
  if command -v curl >/dev/null 2>&1; then curl -fsSL -o "$2" "$1"; else wget -qO "$2" "$1"; fi
}

export UV_PYTHON_INSTALL_DIR="$R/tools/python"
export UV_CACHE_DIR="$R/tools/uv-cache"
UV="$R/tools/bin/uv"

echo "[1/6] uv"
if [[ ! -x "$UV" ]]; then
  dl "https://github.com/astral-sh/uv/releases/latest/download/uv-${UVARCH}-unknown-linux-gnu.tar.gz" uv.tgz
  tar -xzf uv.tgz -C tools/bin --strip-components=1
  rm -f uv.tgz
fi
"$UV" --version

PY() { "$UV" run --no-project --python 3.12 python "$@"; }

echo "[2/6] OpenJarvis"
dl "https://codeload.github.com/open-jarvis/OpenJarvis/tar.gz/refs/heads/main" oj.tgz
rm -rf openjarvis.new && mkdir openjarvis.new
tar -xzf oj.tgz -C openjarvis.new --strip-components=1 && rm -f oj.tgz
if [[ -d openjarvis/.venv ]]; then mv openjarvis/.venv openjarvis.new/.venv; fi
rm -rf openjarvis && mv openjarvis.new openjarvis
(cd openjarvis && "$UV" sync --frozen --no-dev --python 3.12 --extra server --extra speech)

echo "[3/6] Piper-Sprachdienst"
[[ -d tts/.venv ]] || "$UV" venv --python 3.12 tts/.venv
"$UV" pip install --python tts/.venv/bin/python --upgrade piper-tts
V=de_DE-thorsten-high
if [[ ! -s "tts/voices/$V.onnx" ]]; then
  base="https://huggingface.co/rhasspy/piper-voices/resolve/main/de/de_DE/thorsten/high"
  dl "$base/$V.onnx" "tts/voices/$V.onnx"
  dl "$base/$V.onnx.json" "tts/voices/$V.onnx.json"
fi

echo "[4/6] Ollama"
mkdir -p tools/ollama
dl "https://github.com/ollama/ollama/releases/latest/download/ollama-linux-${ARCH}.tar.zst" ollama.tar.zst
rm -rf tools/ollama/*
"$UV" run --no-project --python 3.12 --with zstandard python - <<'PYEOF'
import tarfile, zstandard
with open("ollama.tar.zst", "rb") as f, zstandard.ZstdDecompressor().stream_reader(f) as r:
    tarfile.open(fileobj=r, mode="r|").extractall("tools/ollama", filter="tar")
PYEOF
rm -f ollama.tar.zst
tools/ollama/bin/ollama --version || true

echo "[5/6] lego (echte Zertifikate von Let's Encrypt)"
LEGO_TAG=$(PY -c "import urllib.request; print(urllib.request.urlopen('https://github.com/go-acme/lego/releases/latest').geturl().rsplit('/', 1)[-1])")
if [[ ! -x tools/lego/lego ]] || [[ "$(cat tools/lego/version 2>/dev/null)" != "$LEGO_TAG" ]]; then
  dl "https://github.com/go-acme/lego/releases/download/${LEGO_TAG}/lego_${LEGO_TAG}_linux_${ARCH}.tar.gz" lego.tgz
  rm -rf tools/lego && mkdir -p tools/lego && tar -xzf lego.tgz -C tools/lego && rm -f lego.tgz
  echo "$LEGO_TAG" > tools/lego/version
fi
tools/lego/lego --version | head -1

echo "[6/6] Grundeinstellungen"
mkdir -p data/.openjarvis
[[ -f data/.openjarvis/config.toml ]] || cp app/server/config.toml data/.openjarvis/config.toml
if [[ ! -s data/api.key ]]; then
  PY -c "import secrets; print(secrets.token_hex(32))" > data/api.key
  chmod 600 data/api.key
fi
chmod +x app/server/*.sh

rm -rf tools/tailscale  # frueher genutzt, nicht mehr noetig
echo "Installation fertig."
