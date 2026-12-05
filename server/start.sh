#!/usr/bin/env bash
# Jarvis fuer AMP: startet alle Dienste und bleibt im Vordergrund.
# Von aussen erreichbar ist nur das HUD, per HTTPS auf dem AMP-Port (Standard 8765).
# AMP beendet mit SIGTERM; dann werden alle Kinder sauber gestoppt.
set -uo pipefail

R="$(cd "$(dirname "$0")/../.." && pwd)"
cd "$R"

MODEL="${JARVIS_MODEL:-qwen3.5:2b}"
HUD_PORT="${JARVIS_HUD_PORT:-8765}"
case "$HUD_PORT" in ''|*[!0-9]*) HUD_PORT=8765 ;; esac

export HOME="$R/data"                     # ~/.openjarvis liegt damit in data/
export OLLAMA_MODELS="$R/data/ollama"
export OLLAMA_HOST="http://127.0.0.1:11434"
export JARVIS_OLLAMA="$OLLAMA_HOST"
export JARVIS_HUD_HOST=0.0.0.0
export JARVIS_HUD_PORT="$HUD_PORT"
export JARVIS_BACKEND="http://127.0.0.1:8000"
export JARVIS_TTS="http://127.0.0.1:8766"
export JARVIS_VOICE_DIR="$R/tts/voices"
export JARVIS_DATA_DIR="$R/data"        # u. a. Einstellungen je Geraet in data/devices/
export PYTHONIOENCODING=utf-8
mkdir -p data/logs data/tls

if [[ ${#JARVIS_HUD_PASSWORD} -lt 12 ]]; then
  echo "FEHLER: Bitte in AMP unter Configuration > Jarvis ein HUD-Passwort mit mindestens 12 Zeichen setzen."; exit 1
fi
if [[ ! -x openjarvis/.venv/bin/jarvis ]]; then
  echo "FEHLER: Jarvis ist noch nicht installiert. Bitte zuerst 'Update' klicken."; exit 1
fi
export OPENJARVIS_API_KEY="$(cat data/api.key)"

# Eigenes HTTPS-Zertifikat (einmalig erzeugt, bleibt bei Updates erhalten)
if [[ ! -s data/tls/cert.pem ]]; then
  tools/bin/uv run --no-project --python 3.12 --with cryptography python app/server/make_cert.py data/tls \
    || { echo "FEHLER: Zertifikat konnte nicht erzeugt werden."; exit 1; }
fi
export JARVIS_HUD_CERT="$R/data/tls/cert.pem" JARVIS_HUD_KEY="$R/data/tls/key.pem"

PIDS=()
stop_all() {
  echo "Jarvis wird beendet ..."
  for p in "${PIDS[@]}"; do kill -TERM "$p" 2>/dev/null; done
  wait
  exit 0
}
trap stop_all TERM INT

wait_url() { # wait_url <url> <sekunden>
  for _ in $(seq "$2"); do
    if "$R/openjarvis/.venv/bin/python" -c "
import ssl, sys, urllib.request, urllib.error
try: urllib.request.urlopen(sys.argv[1], timeout=2, context=ssl._create_unverified_context())
except urllib.error.HTTPError: pass" "$1" >/dev/null 2>&1; then return 0; fi
    sleep 1
  done
  return 1
}

# 1) Ollama
tools/ollama/bin/ollama serve >> data/logs/ollama.log 2>&1 &
PIDS+=($!)
wait_url "$OLLAMA_HOST/api/tags" 60 || echo "WARNUNG: Ollama antwortet nicht."
if ! tools/ollama/bin/ollama list | awk '{print $1}' | grep -qx "$MODEL"; then
  echo "Lade Modell $MODEL (einmalig, kann dauern) ..."
  tools/ollama/bin/ollama pull "$MODEL"
fi

# 2) OpenJarvis-Server (nur lokal)
(cd openjarvis && exec .venv/bin/jarvis serve --host 127.0.0.1 --port 8000 \
   --engine ollama --model "$MODEL" --agent orchestrator) >> data/logs/openjarvis.log 2>&1 &
PIDS+=($!)

# 3) Piper-Sprachdienst (nur lokal)
tts/.venv/bin/python -I app/server/tts/tts_server.py >> data/logs/tts.log 2>&1 &
PIDS+=($!)

# 4) HUD (von aussen: HTTPS + Passwort)
openjarvis/.venv/bin/python -I app/server/hud/hud_server.py >> data/logs/hud.log 2>&1 &
PIDS+=($!)

wait_url "http://127.0.0.1:8000/health" 180 || echo "WARNUNG: Jarvis-Server antwortet nicht, siehe data/logs/openjarvis.log"
wait_url "https://127.0.0.1:$HUD_PORT/" 30 || true

FP=$(openjarvis/.venv/bin/python -c "import hashlib,ssl; print(hashlib.sha256(ssl.PEM_cert_to_DER_cert(open('data/tls/cert.pem').read())).hexdigest()[:16])" 2>/dev/null)
echo "Zertifikat-Fingerabdruck (SHA-256, Anfang): $FP"
echo "Jarvis ist bereit: https://<Server-Adresse>:$HUD_PORT"

# Laufen, bis AMP stoppt oder ein Dienst abstuerzt
wait -n "${PIDS[@]}"
echo "FEHLER: Ein Dienst wurde beendet, siehe data/logs/. Jarvis stoppt."
stop_all
