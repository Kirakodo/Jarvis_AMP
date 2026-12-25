#!/usr/bin/env bash
# Jarvis am Linux-PC starten (Gegenstueck zu start-jarvis-remote.ps1 unter Windows).
# Startet HUD-Dienst (Spracherkennung, Port 8765) und Stimme (Piper, Port 8766), falls sie nicht laufen,
# und oeffnet das HUD als eigenes App-Fenster (Chromium/Chrome/Edge/Brave, sonst Standardbrowser).
# Zweiter Aufruf: holt nur das vorhandene Fenster nach vorne bzw. oeffnet es neu.
# JARVIS_HEADLESS=1 (Jarvis-Knoten ohne Bildschirm, z. B. Raspberry Pi): nur den HUD-Dienst starten, keine Stimme, kein Fenster.
# Startet das HUD nicht (z. B. kaputtes Update), wird die letzte Sicherung aus hud/.backup zurueckgespielt.
CFG="$HOME/.openjarvis"
HUD="$CFG/hud"; TTS="$CFG/tts"; LOG="$CFG/launcher/launcher.log"
PY="$CFG/venv/bin/python"
HUDURL="http://127.0.0.1:${JARVIS_HUD_PORT:-8765}/"
PROFILE="$HUD/browser-profile"
mkdir -p "$(dirname "$LOG")"
log() { echo "$(date +%Y-%m-%dT%H:%M:%S)  [remote] $*" >> "$LOG"; }
up() { curl -fs -o /dev/null --max-time 2 --noproxy '*' "${HUDURL}stats"; }

[ -f "$CFG/remote.json" ] || { log 'remote.json fehlt'; exit 1; }
cfg() { python3 -c 'import json,sys; print(json.load(open(sys.argv[1])).get(sys.argv[2], ""))' "$CFG/remote.json" "$1"; }

# Nur ein Starter gleichzeitig
exec 9>"$CFG/launcher/.start.lock"
flock -n 9 || { log 'Starter laeuft schon'; exit 0; }

start_hud() {
  local url; url="$(cfg url)"
  export JARVIS_BACKEND="${url%/}/api" JARVIS_BACKEND_PASSWORD="$(cfg password)" PYTHONIOENCODING=utf-8
  local fp; fp="$(cfg fingerprint)"
  if [ -n "$fp" ]; then export JARVIS_BACKEND_CERT="$CFG/jarvis-server.pem" JARVIS_BACKEND_FINGERPRINT="$fp"
  else unset JARVIS_BACKEND_CERT JARVIS_BACKEND_FINGERPRINT; fi
  ( cd "$HUD" && setsid "$PY" -I "$HUD/hud_server.py" >"$HUD/hud-out.log" 2>"$HUD/hud-err.log" < /dev/null 9>&- & )
  unset JARVIS_BACKEND_PASSWORD
  log "HUD gestartet, Server $url"
}
# Ein kleiner Pi übersetzt den HUD-Dienst nach einem Update erst: dort länger warten
WARTEN=45; [ "${JARVIS_HEADLESS:-}" = 1 ] && WARTEN=200
wait_hud() { for _ in $(seq 1 $WARTEN); do up && return 0; sleep 1; done; return 1; }
restore_backup() {
  local name dir
  name="$(cat "$HUD/.backup/latest.txt" 2>/dev/null)"; [ -n "$name" ] || return 1
  dir="$HUD/.backup/$name"; [ -f "$dir/manifest.json" ] || return 1
  python3 - "$dir" "$HUD" <<'EOF' >> "$LOG" 2>&1
import json, shutil, sys
from pathlib import Path
d, hud = Path(sys.argv[1]), Path(sys.argv[2])
m = json.loads((d / "manifest.json").read_text(encoding="utf-8"))
cur = (hud / "VERSION").read_text().strip() if (hud / "VERSION").exists() else ""
if m.get("sha") and m["sha"] == cur:
    sys.exit(1)
for it in m.get("files", []):
    src = d / it["src"]
    if src.is_file():
        Path(it["dest"]).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, it["dest"])
if cur:
    bad = hud / "update-bad.txt"
    if cur not in (bad.read_text().split() if bad.exists() else []):
        with open(bad, "a") as f:
            f.write(cur + "\n")
print("Sicherung zurueckgespielt")
EOF
}

if ! up; then
  # Ein Update-Waechter arbeitet gerade: ihm Zeit lassen
  for _ in $(seq 1 90); do [ -f "$HUD/update.running" ] && ! up || break; sleep 1; done
fi
if ! up; then
  start_hud
  if ! wait_hud; then
    pkill -f "$HUD/hud_server.py"
    if grep -qE 'Traceback|startup failed' "$HUD/hud-err.log" 2>/dev/null && restore_backup; then
      log 'HUD-Startfehler - Sicherung zurueck, zweiter Versuch'
      start_hud; wait_hud || log 'HUD startet nicht'
    else
      log 'HUD startet nicht'
    fi
  fi
fi

# Knoten ohne Bildschirm: fertig, sobald der HUD-Dienst laeuft
if [ "${JARVIS_HEADLESS:-}" = 1 ]; then up; exit $?; fi

# Stimme
if [ -x "$TTS/.venv/bin/python" ] && ! curl -fs -o /dev/null --max-time 2 --noproxy '*' http://127.0.0.1:8766/health; then
  ( cd "$TTS" && setsid "$TTS/.venv/bin/python" -I "$TTS/tts_server.py" >"$TTS/tts-out.log" 2>"$TTS/tts-err.log" < /dev/null 9>&- & )
  log 'Sprachdienst gestartet'
fi

# Fenster
if ! up; then
  page="$HUD/fehler.html"
  { echo '<!DOCTYPE html><meta charset="utf-8"><title>Jarvis startet nicht</title><body style="background:#0b1220;color:#d8e6f5;font-family:sans-serif;margin:40px">'
    echo "<h1 style=\"color:#ff8a65\">Jarvis konnte nicht starten</h1><p>Protokoll: $LOG</p><pre>"
    tail -n 40 "$HUD/hud-err.log" 2>/dev/null | sed 's/&/\&amp;/g; s/</\&lt;/g'
    echo '</pre>'; } > "$page"
  TARGET="file://$page"
else
  TARGET="$HUDURL"
fi
exec 9>&-  # Sperre frei, solange das Fenster offen ist
pgrep -f "$PROFILE" >/dev/null && command -v wmctrl >/dev/null && wmctrl -x -a jarvis-hud && exit 0
for b in chromium chromium-browser google-chrome google-chrome-stable microsoft-edge microsoft-edge-stable brave-browser; do
  if command -v "$b" >/dev/null; then
    exec "$b" --app="$TARGET" --class=jarvis-hud --user-data-dir="$PROFILE" --no-first-run --no-default-browser-check \
      --start-maximized --autoplay-policy=no-user-gesture-required --disable-background-timer-throttling \
      --disable-renderer-backgrounding --disable-backgrounding-occluded-windows >/dev/null 2>&1
  fi
done
log 'Kein Chromium-Browser gefunden - Standardbrowser'
exec xdg-open "$TARGET"
