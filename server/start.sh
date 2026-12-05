#!/usr/bin/env bash
# Jarvis fuer AMP: startet alle Dienste und bleibt im Vordergrund.
# AMP beendet mit SIGTERM; dann werden alle Kinder sauber gestoppt.
set -uo pipefail

R="$(cd "$(dirname "$0")/../.." && pwd)"
cd "$R"

MODEL="${JARVIS_MODEL:-qwen3.5:2b}"
TS_HOSTNAME="${TS_HOSTNAME:-jarvis}"
HUD_PORT="${JARVIS_HUD_PORT:-8765}"

export HOME="$R/data"                     # ~/.openjarvis liegt damit in data/
export OLLAMA_MODELS="$R/data/ollama"
export OLLAMA_HOST="http://127.0.0.1:11434"
export JARVIS_OLLAMA="$OLLAMA_HOST"
export OPENJARVIS_API_KEY="$(cat data/api.key)"
export JARVIS_HUD_HOST="${JARVIS_HUD_HOST:-127.0.0.1}"
export JARVIS_HUD_PORT="$HUD_PORT"
export JARVIS_BACKEND="http://127.0.0.1:8000"
export JARVIS_TTS="http://127.0.0.1:8766"
export JARVIS_VOICE_DIR="$R/tts/voices"
export PYTHONIOENCODING=utf-8
mkdir -p data/logs data/tailscale

ACCESS="${JARVIS_ACCESS:-public}"   # public = Tailscale Funnel, direct = AMP-Port, tailnet = nur eigene Geraete
if [[ ${#JARVIS_HUD_PASSWORD} -lt 12 ]]; then
  echo "FEHLER: Bitte in AMP unter Konfiguration ein HUD-Passwort mit mindestens 12 Zeichen setzen."; exit 1
fi
if [[ "$ACCESS" != "direct" && -z "${TS_AUTHKEY:-}" && ! -s data/tailscale/tailscaled.state ]]; then
  echo "FEHLER: Bitte in AMP unter Konfiguration den Tailscale-Auth-Key eintragen."; exit 1
fi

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
    if "$R/openjarvis/.venv/bin/python" -c "import urllib.request,sys; urllib.request.urlopen(sys.argv[1], timeout=2)" "$1" 2>/dev/null; then return 0; fi
    sleep 1
  done
  return 1
}

# 1) Tailscale (ohne root, im Userspace-Modus) - nicht noetig im Modus "direct"
TS="tools/tailscale"
SOCK="$R/data/tailscale/tailscaled.sock"
if [[ "$ACCESS" != "direct" ]]; then
  "$TS/tailscaled" --tun=userspace-networking --statedir="$R/data/tailscale" --socket="$SOCK" \
    >> data/logs/tailscaled.log 2>&1 &
  PIDS+=($!)
  sleep 3
  "$TS/tailscale" --socket="$SOCK" up --hostname="$TS_HOSTNAME" ${TS_AUTHKEY:+--authkey="$TS_AUTHKEY"} \
    || { echo "FEHLER: Tailscale-Anmeldung fehlgeschlagen (Auth-Key pruefen)."; stop_all; }
else
  # Direkt ueber den AMP-Port: HTTPS mit eigenem Zertifikat
  export JARVIS_HUD_HOST=0.0.0.0
  mkdir -p data/tls
  if [[ ! -s data/tls/cert.pem ]]; then
    tools/bin/uv run --no-project --python 3.12 --with cryptography python app/server/make_cert.py data/tls \
      || { echo "FEHLER: Zertifikat konnte nicht erzeugt werden."; exit 1; }
  fi
  export JARVIS_HUD_CERT="$R/data/tls/cert.pem" JARVIS_HUD_KEY="$R/data/tls/key.pem"
fi

# 2) Ollama
tools/ollama/bin/ollama serve >> data/logs/ollama.log 2>&1 &
PIDS+=($!)
wait_url "$OLLAMA_HOST/api/tags" 60 || echo "WARNUNG: Ollama antwortet nicht."
if ! tools/ollama/bin/ollama list | awk '{print $1}' | grep -qx "$MODEL"; then
  echo "Lade Modell $MODEL (einmalig, kann dauern) ..."
  tools/ollama/bin/ollama pull "$MODEL"
fi

# 3) OpenJarvis-Server
(cd openjarvis && exec .venv/bin/jarvis serve --host 127.0.0.1 --port 8000 \
   --engine ollama --model "$MODEL" --agent orchestrator) >> data/logs/openjarvis.log 2>&1 &
PIDS+=($!)

# 4) Piper-Sprachdienst
tts/.venv/bin/python -I app/server/tts/tts_server.py >> data/logs/tts.log 2>&1 &
PIDS+=($!)

# 5) HUD
openjarvis/.venv/bin/python -I app/server/hud/hud_server.py >> data/logs/hud.log 2>&1 &
PIDS+=($!)

wait_url "http://127.0.0.1:8000/health" 180 || echo "WARNUNG: Jarvis-Server antwortet nicht, siehe data/logs/openjarvis.log"
wait_url "http://127.0.0.1:$HUD_PORT/" 30 >/dev/null 2>&1 || true

# 6) Von aussen erreichbar machen
if [[ "$ACCESS" == "direct" ]]; then
  echo "Jarvis ist bereit: https://<Server-IP-oder-Domain>:$HUD_PORT (eigenes Zertifikat, Browser-Warnung einmal bestaetigen)"
else
  "$TS/tailscale" --socket="$SOCK" serve reset >/dev/null 2>&1 || true
  if [[ "$ACCESS" == "public" ]]; then
    # Ist Funnel im Tailnet noch nicht erlaubt, gibt Tailscale hier einen Freischalt-Link aus.
    timeout 120 "$TS/tailscale" --socket="$SOCK" funnel --bg "http://127.0.0.1:$HUD_PORT" 2>&1 \
      || echo "WARNUNG: Funnel nicht aktiv. Link oben oeffnen und Funnel erlauben, dann Jarvis neu starten."
  else
    "$TS/tailscale" --socket="$SOCK" serve --bg "http://127.0.0.1:$HUD_PORT" >/dev/null \
      || echo "WARNUNG: 'tailscale serve' fehlgeschlagen. In Tailscale unter DNS 'MagicDNS' und 'HTTPS' einschalten."
  fi
  URL=$("$TS/tailscale" --socket="$SOCK" status --json 2>/dev/null \
    | openjarvis/.venv/bin/python -c "import json,sys; print(json.load(sys.stdin)['Self']['DNSName'].rstrip('.'))" 2>/dev/null)
  echo "Jarvis ist bereit: https://${URL:-$TS_HOSTNAME}"
fi

# Laufen, bis AMP stoppt oder ein Dienst abstuerzt
wait -n "${PIDS[@]}"
echo "FEHLER: Ein Dienst wurde beendet, siehe data/logs/. Jarvis stoppt."
stop_all
