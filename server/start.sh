#!/usr/bin/env bash
# Jarvis fuer AMP: startet alle Dienste und bleibt im Vordergrund.
# Von aussen erreichbar ist nur das HUD, per HTTPS auf dem AMP-Port (Standard 8765).
# AMP beendet mit SIGTERM; dann werden alle Kinder sauber gestoppt.
set -uo pipefail

R="$(cd "$(dirname "$0")/../.." && pwd)"
cd "$R"

# Erweiterte Einstellungen: jarvis/data/settings.env (File Manager), gilt vor den AMP-Feldern.
# Neue Optionen werden bei jedem Start unten auskommentiert ergaenzt, eigene Werte bleiben unberuehrt.
mkdir -p data
SETTINGS=data/settings.env
[[ -f "$SETTINGS" ]] || cp app/server/settings.example.env "$SETTINGS"
while IFS= read -r line; do
  key="${line#\#}"; key="${key%%=*}"
  [[ "$key" =~ ^[A-Z][A-Z0-9_]*$ ]] || continue
  grep -qE "^#?$key=" "$SETTINGS" || { [[ -n "${added:-}" ]] || { printf '\n# Neu seit %s\n' "$(date +%F)" >> "$SETTINGS"; added=1; }; echo "$line" >> "$SETTINGS"; }
done < app/server/settings.example.env
while IFS= read -r line || [[ -n "$line" ]]; do
  line="${line%$'\r'}"
  [[ "$line" =~ ^([A-Z][A-Z0-9_]*)=(.*)$ ]] || continue
  [[ "${BASH_REMATCH[1]}" == "JARVIS_HUD_PORT" ]] && continue   # Port nur in AMP
  export "${BASH_REMATCH[1]}=${BASH_REMATCH[2]}"
done < "$SETTINGS"

# AMP-Einstellungen (leer oder nicht ersetzt -> Standardwert)
opt() { local v="${!1:-}"; [[ -z "$v" || "$v" == "{{"* ]] && v="$2"; printf '%s' "$v"; }
MODEL="$(opt JARVIS_MODEL qwen3.5:4b)"
# Alter Standard (qwen3.5:2b, steht als Vorgabe im AMP-Feld) -> neuer Standard. Wer bewusst beim alten bleiben
# will, setzt JARVIS_MODEL_KEEP=1 in jarvis/data/settings.env.
if [[ "$MODEL" == "qwen3.5:2b" && "$(opt JARVIS_MODEL_KEEP 0)" != "1" ]]; then
  echo "Sprachmodell: alter Standard qwen3.5:2b -> neuer Standard qwen3.5:4b (behalten: JARVIS_MODEL_KEEP=1)."
  MODEL="qwen3.5:4b"
fi
AGENT="$(opt JARVIS_AGENT orchestrator)"
HUD_PORT="$(opt JARVIS_HUD_PORT 8765)"
export OLLAMA_CONTEXT_LENGTH="$(opt OLLAMA_CONTEXT_LENGTH 8192)"
# Alter Standard 4096 (AMP-Feld) reicht dem 4B-Modell mit Werkzeugen nicht: 8192. Behalten: JARVIS_CTX_KEEP=1 in settings.env.
[[ "$OLLAMA_CONTEXT_LENGTH" == "4096" && "$(opt JARVIS_CTX_KEEP 0)" != "1" ]] && export OLLAMA_CONTEXT_LENGTH=8192
export OLLAMA_KEEP_ALIVE="$(opt OLLAMA_KEEP_ALIVE 30m)"
# Viel RAM: das Modell bleibt geladen, sonst dauert die erste Frage nach einer Pause so lange, dass eine Internet-KI einspringt.
# Nur der alte Standard 30m wird ersetzt. Behalten: JARVIS_KEEPALIVE_KEEP=1 in settings.env.
if [[ "$OLLAMA_KEEP_ALIVE" == "30m" && "$(opt JARVIS_KEEPALIVE_KEEP 0)" != "1" ]] && \
   (( $(awk '/MemTotal/ {printf "%d", $2/1048576}' /proc/meminfo 2>/dev/null || echo 0) >= 48 )); then export OLLAMA_KEEP_ALIVE=24h; fi
export OLLAMA_NUM_PARALLEL="$(opt OLLAMA_NUM_PARALLEL 1)"
# Tempo auf der CPU: Flash-Attention und kleinerer Zwischenspeicher (KV-Cache) sparen Rechenzeit und RAM
export OLLAMA_FLASH_ATTENTION="$(opt OLLAMA_FLASH_ATTENTION 1)"
export OLLAMA_KV_CACHE_TYPE="$(opt OLLAMA_KV_CACHE_TYPE q8_0)"
export JARVIS_THINK="$(opt JARVIS_THINK 0)"
export JARVIS_MODEL="$MODEL"                 # lokales Modell, auch fuer Begruessung/Ersatz im HUD
export JARVIS_USER_TITLE="$(opt JARVIS_USER_TITLE Sir)"
export JARVIS_TIMEZONE="$(opt JARVIS_TIMEZONE Europe/Berlin)"
export JARVIS_VOICE="$(opt JARVIS_VOICE de_DE-thorsten-high)"
export JARVIS_SPEECH_SPEED="$(opt JARVIS_SPEECH_SPEED 1.0)"
export JARVIS_STT_MODEL="$(opt JARVIS_STT_MODEL base)"
export JARVIS_MAX_FAILS="$(opt JARVIS_MAX_FAILS 10)"
export JARVIS_LOCK_MINUTES="$(opt JARVIS_LOCK_MINUTES 15)"
export JARVIS_SYNC_HISTORY="$(opt JARVIS_SYNC_HISTORY 1)"
export JARVIS_LOG_LEVEL="$(opt JARVIS_LOG_LEVEL warning)"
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
export JARVIS_EVENT_LOG="$R/data/logs/events.log"
export JARVIS_VERSION_FILE="$R/app/VERSION"   # fuer die Update-Anzeige im HUD
export JARVIS_DATA_DIR="$R/data"        # u. a. Einstellungen je Geraet in data/devices/
export PYTHONIOENCODING=utf-8
mkdir -p data/logs data/tls

# Reiner Debian-Server (debian/install-server.sh) statt AMP: nur andere Hinweise, sonst laeuft alles gleich
DEBIAN=0; [[ "${JARVIS_BETRIEB:-}" == debian ]] && DEBIAN=1
JARVIS_HUD_PASSWORD="${JARVIS_HUD_PASSWORD:-}"
if [[ ${#JARVIS_HUD_PASSWORD} -lt 12 ]]; then
  if (( DEBIAN )); then echo "FEHLER: Das Passwort für App und PC fehlt oder ist zu kurz. Bitte ausführen: jarvis passwort"; exit 1; fi
  echo "FEHLER: Bitte in AMP unter Configuration > Jarvis ein HUD-Passwort mit mindestens 12 Zeichen setzen."; exit 1
fi
if [[ ! -x openjarvis/.venv/bin/jarvis ]]; then
  echo "FEHLER: Jarvis ist noch nicht installiert. Bitte zuerst $( (( DEBIAN )) && echo "ausführen: jarvis update" || echo "'Update' klicken")."; exit 1
fi
export OPENJARVIS_API_KEY="$(cat data/api.key)"
# Jarvis ist auf einen anderen Server umgezogen: Hier laufen nur noch Weiterleitung und Mitrechnen (helfer.py)
HELFER=0; [[ -s data/helfer.json ]] && HELFER=1

# Persoenlichkeit, Sprache und Stimme aus den AMP-Einstellungen uebernehmen
(( HELFER )) || openjarvis/.venv/bin/python -I app/server/apply_settings.py "$R" || echo "WARNUNG: Einstellungen nicht vollständig übernommen."
[[ -s "tts/voices/$JARVIS_VOICE.onnx" ]] || export JARVIS_VOICE=de_DE-thorsten-high

# HTTPS-Zertifikat: echtes von Let's Encrypt, wenn JARVIS_DOMAIN gesetzt ist (siehe acme.sh),
# sonst eigenes (einmalig erzeugt, bleibt bei Updates erhalten)
source app/server/acme.sh
REAL_CERT=0
OWN_UNTIL=""
if (( HELFER )); then
  :   # das echte Zertifikat (und ein DuckDNS-Name) gehoert jetzt dem neuen Server
elif [[ -n "${JARVIS_CERT_DOMAIN:-}" ]]; then
  # Eigenes Zertifikat vom Domain-Anbieter (z. B. STRATO SSL): CSR erzeugen bzw. Zertifikat pruefen (own_cert.py)
  OWN_OUT=$(tools/bin/uv run --no-project --python 3.12 --with cryptography python app/server/own_cert.py data/tls/eigenes "$JARVIS_CERT_DOMAIN" 2>&1)
  OWN_RC=$?
  grep -v '^OK ' <<<"$OWN_OUT"
  if [[ $OWN_RC == 0 ]]; then
    read -r _ OWN_UNTIL OWN_DAYS < <(grep '^OK ' <<<"$OWN_OUT")
    export JARVIS_HUD_CERT="$R/data/tls/eigenes/fullchain.pem" JARVIS_HUD_KEY="$R/data/tls/eigenes/key.pem" JARVIS_OWN_UNTIL="$OWN_UNTIL"
    REAL_CERT=2
    (( OWN_DAYS < 30 )) && echo "WARNUNG: Eigenes Zertifikat läuft in $OWN_DAYS Tagen ab ($OWN_UNTIL). Beim Anbieter erneuern, siehe docs/ANLEITUNG.md."
  fi
fi
if [[ $REAL_CERT == 2 ]] || (( HELFER )); then
  :
elif acme_cert; then
  REAL_CERT=1
elif [[ ! -s data/tls/cert.pem ]]; then
  tools/bin/uv run --no-project --python 3.12 --with cryptography python app/server/make_cert.py data/tls \
    || { echo "FEHLER: Zertifikat konnte nicht erzeugt werden."; exit 1; }
fi
[[ $REAL_CERT != 0 ]] || export JARVIS_HUD_CERT="$R/data/tls/cert.pem" JARVIS_HUD_KEY="$R/data/tls/key.pem"
if [[ $REAL_CERT != 0 ]]; then
  # Eigenes Zertifikat bleibt fuer alte Verbindungen (IP-Adresse + Fingerabdruck in remote.json) aktiv
  [[ -s data/tls/cert.pem ]] || tools/bin/uv run --no-project --python 3.12 --with cryptography python app/server/make_cert.py data/tls >/dev/null
  CERT_NAMES="${JARVIS_DOMAIN:-}"; [[ $REAL_CERT == 2 ]] && CERT_NAMES="$JARVIS_CERT_DOMAIN"
  export JARVIS_HUD_FALLBACK_CERT="$R/data/tls/cert.pem" JARVIS_HUD_FALLBACK_KEY="$R/data/tls/key.pem" JARVIS_HUD_CERT_NAMES="$CERT_NAMES"
fi

PIDS=()
declare -A SVC_NAME SVC_LOG
svc() { SVC_NAME[$1]=$2; SVC_LOG[$1]=$3; }   # svc <pid> <name> <log>
running() { [[ -r /proc/$1/status ]] && ! grep -qs '^State:[[:space:]]*Z' "/proc/$1/status"; }   # laeuft und ist kein Zombie
kids() { local f pp; for f in /proc/[0-9]*/status; do pp=$(awk '$1=="PPid:"{print $2}' "$f" 2>/dev/null); [[ $pp == "$1" ]] && { f=${f#/proc/}; echo "${f%/status}"; }; done; }
stop_services() {
  touch data/hud.stop
  trap '' TERM INT
  local hud; hud="$(cat data/hud.pid 2>/dev/null)"
  for p in "${PIDS[@]}"; do kill -TERM "$p" 2>/dev/null; done
  [[ -n $hud ]] && kill -TERM "$hud" 2>/dev/null
  kill "${TAIL_PID:-0}" "${CMD_PID:-0}" 2>/dev/null
  # Hoechstens 8 Sekunden auf sauberes Ende warten (offene Handy-Verbindungen halten Dienste sonst ewig fest)
  for _ in $(seq 16); do
    local alive=0
    for p in "${PIDS[@]}" $hud; do running "$p" && alive=1; done
    (( alive )) || break
    sleep 0.5
  done
  # Was dann noch laeuft (auch Kind-Prozesse wie Modell-Downloads), wird hart beendet
  kill_tree() { local c; for c in $(kids "$1"); do kill_tree "$c"; done; kill -KILL "$1" 2>/dev/null; }
  for c in $(kids $$); do kill_tree "$c"; done
  pkill -KILL -f "main.ts --port 4416" 2>/dev/null   # YouTube-Token-Helfer der Musik-Bots (Deno), auch wenn er verwaist ist
  [[ -n $hud ]] && kill -KILL "$hud" 2>/dev/null
  kill_console_holders
  trap stop_all TERM INT
}
# AMP zeigt "Stopping", bis KEIN Prozess mehr die Konsole (Ausgabe dieses Skripts) offen haelt.
# Reste, die nicht mehr unter diesem Skript haengen (verwaiste Kinder), werden hier gefunden und beendet.
console_holders() {
  local me f p o e anc=" $$ ${BASHPID:-$$} " q=$$
  me=$(readlink /proc/$$/fd/1 2>/dev/null); [[ $me == pipe:* || $me == socket:* ]] || return 0
  while [[ -n $q && $q != 0 && $q != 1 ]]; do   # eigene Vorfahren (AMP selbst) nie anfassen
    q=$(awk '$1=="PPid:"{print $2}' /proc/$q/status 2>/dev/null); anc+="$q "
  done
  for f in /proc/[0-9]*; do
    p=${f#/proc/}; [[ $anc == *" $p "* ]] && continue
    o=$(readlink "$f/fd/1" 2>/dev/null); e=$(readlink "$f/fd/2" 2>/dev/null)
    [[ $o == "$me" || $e == "$me" ]] && echo "$p"
  done
}
kill_console_holders() {
  local p n i
  for i in 1 2 3; do
    n=0
    for p in $(console_holders); do
      [[ $i == 1 ]] && echo "  Rest beendet: $(tr '\0' ' ' < /proc/$p/cmdline 2>/dev/null | cut -c1-80) (PID $p)"
      kill -KILL "$p" 2>/dev/null && n=$((n+1))
    done
    (( n )) || break
    sleep 0.3
  done
}
stop_all() {
  echo "Jarvis wird beendet ..."
  stop_services
  echo "Jarvis ist beendet."
  exit 0
}
trap stop_all TERM INT

# Selbst-Update im Hintergrund: Das HUD legt data/selfupdate.req an (Zeile 1: Commit, Zeile 2: Grund),
# wenn ein neuer Stand da ist und gerade niemand Jarvis benutzt. Dann: Dienste stoppen, neuen Stand laden,
# install.sh (nur Geaendertes), Jarvis neu starten. Klappt etwas nicht, bleibt der alte Stand.
# Schalter: HUD > Einstellungen > Updates (Standard: an).
export JARVIS_SELFUPDATE=1
rm -f data/selfupdate.req data/umzug.req data/neustart.req
# install.sh ausfuehren, Ausgabe in die Konsole, Schritte "[n/12] ..." fuer den Wartungs-Ersatz merken.
# Ergebnis ist NUR der Code von install.sh (21.12.: vorher zaehlte der Code der Lese-Schleife, die letzte Zeile
# "Update fertig ..." passte nicht zum Muster -> Code 1 -> jedes Auto-Update galt als fehlgeschlagen).
install_mit_schritten() {
  bash app/server/install.sh | while IFS= read -r l; do
    printf '%s\n' "$l"
    if [[ $l =~ ^\[([0-9]+/[0-9]+)\]\ (.*)$ ]]; then printf 'Installieren %s: %s\n' "${BASH_REMATCH[1]}" "${BASH_REMATCH[2]}" > data/wartung.txt; fi
  done
  return "${PIPESTATUS[0]}"
}
self_update() {
  local sha why teile="" ok=0 t0=$SECONDS
  { read -r sha; read -r why; read -r teile; } < data/selfupdate.req 2>/dev/null   # Zeile 3: einzelne Bausteine (Fenster „Bausteine“)
  rm -f data/selfupdate.req
  if [[ ! "$sha" =~ ^[0-9a-f]{40}$ ]]; then echo "[Auto-Update] Ungültige Anfrage, ignoriert."; return 1; fi
  [[ "$teile" =~ ^[a-z0-9\ ]*$ ]] || teile=""
  local nur=0; [[ -n "$teile" && "$sha" == "$(cat app/VERSION 2>/dev/null)" ]] && nur=1
  if [[ $nur == 1 ]]; then echo "[Auto-Update] Bausteine: $teile. Jarvis stoppt kurz, aktualisiert sie und startet neu."
  else echo "[Auto-Update] Neuer Stand ${sha:0:7} (${why:-automatisch}). Jarvis stoppt kurz, aktualisiert sich und startet neu."; fi
  trap '' TERM INT
  stop_services
  # Waehrend des Updates antwortet ein kleiner Ersatz auf dem Port: App/PC zeigen "Jarvis aktualisiert sich" statt "Keine Verbindung"
  if [[ $nur == 1 ]]; then echo "Bausteine aktualisieren"; else echo "Jarvis-Dateien laden"; fi > data/wartung.txt
  "$R/openjarvis/.venv/bin/python" -I "$R/app/server/wartung.py" "$HUD_PORT" "$R/data" >> data/logs/wartung.log 2>&1 &
  local wpid=$!
  trap 'kill "$wpid" 2>/dev/null; echo "[Auto-Update] Abgebrochen."; exit 0' TERM INT
  rm -rf app.new app.tgz
  [[ $nur == 1 ]] || echo "[Auto-Update 1/3] Jarvis-Dateien laden"
  if [[ $nur == 1 ]]; then
    if JARVIS_NUR="$teile" install_mit_schritten; then ok=1
    else echo "[Auto-Update] FEHLER: Nicht alle Bausteine konnten aktualisiert werden (Grund steht in den Zeilen davor)."; fi
  elif dl "https://codeload.github.com/${JARVIS_REPO:-Kirakodo/Jarvis_AMP}/tar.gz/$sha" app.tgz \
     && mkdir app.new && tar -xzf app.tgz -C app.new --strip-components=1 && [[ -f app.new/server/start.sh ]]; then
    rm -rf app.alt && mv app app.alt && mv app.new app
    echo "[Auto-Update 2/3] Installieren (lädt nur Geändertes)"
    echo "Installieren" > data/wartung.txt
    JARVIS_ERNEUERN="$teile" install_mit_schritten; local irc=$?
    if [[ $irc == 0 ]]; then
      ok=1
      echo "$sha" > app/VERSION
      rm -rf app.alt
    else
      echo "[Auto-Update] FEHLER bei der Installation (install.sh endete mit Code $irc, Grund steht in den Zeilen davor). Der alte Stand wird wiederhergestellt."
      rm -rf app && mv app.alt app
    fi
  else
    echo "[Auto-Update] FEHLER: Neuer Stand konnte nicht geladen werden. Der alte Stand bleibt."
  fi
  rm -rf app.new app.tgz
  echo "Jarvis startet neu" > data/wartung.txt
  kill "$wpid" 2>/dev/null; wait "$wpid" 2>/dev/null   # Port fuer das HUD freigeben
  rm -f data/wartung.txt
  echo "$([[ $ok == 1 ]] && echo ok || echo fehler) $sha $(date +%s)" > data/selfupdate.done
  echo "[Auto-Update 3/3] $([[ $ok == 1 ]] && echo "Fertig in $(_dur $((SECONDS - t0)))." || echo "Nicht installiert.") Jarvis startet neu ..."
  exec bash "$R/app/server/start.sh"
}

# Letzter Teil des Umzugs auf einen anderen Server (HUD > Umzug): Dienste anhalten, Rest uebergeben. Danach startet dieses Skript neu,
# als Weiterleitung + Rechenhelfer (umgezogen) oder ganz normal (abgebrochen).
umzug_schluss() {
  echo "[Umzug] Der neue Server übernimmt. Jarvis hält hier an, die letzten Daten werden übertragen."
  trap '' TERM INT
  stop_services
  rm -f data/umzug.req
  "$R/openjarvis/.venv/bin/python" -I "$R/app/server/hud/assets/jarvis_umzug.py" schluss "$HUD_PORT" "$R" >> data/logs/umzug.log 2>&1 &
  local upid=$! urc
  trap 'kill "$upid" 2>/dev/null; echo "[Umzug] Abgebrochen."; exit 0' TERM INT
  wait "$upid"; urc=$?
  if [[ $urc == 0 ]]; then echo "[Umzug] Fertig. Jarvis läuft auf dem neuen Server, dieser hier leitet weiter und rechnet mit."
  else echo "[Umzug] Nicht abgeschlossen (siehe data/logs/umzug.log). Jarvis startet hier wieder normal."; fi
  exec bash "$R/app/server/start.sh"
}
neu_starten() { trap '' TERM INT; stop_services; rm -f data/neustart.req; exec bash "$R/app/server/start.sh"; }

SCRIPT_PID=$$
source app/server/progress.sh   # busy/dl: "läuft noch"-Meldungen in der Konsole
START_T=$SECONDS
step() { echo "[Start $1] $2$( (( SECONDS - START_T > 2 )) && echo " (nach $(_dur $((SECONDS - START_T))))")"; }
# Versionsnummer X.Y.N aus dem Zwischenspeicher des HUD (data/version_tags.json), sonst das Commit-Kuerzel
VERSION="$(openjarvis/.venv/bin/python -I -c "
import json
try: sha = open('app/VERSION').read().strip()
except OSError: sha = ''
try: m = json.load(open('data/version_tags.json', encoding='utf-8'))['map']
except Exception: m = {}
print(m.get(sha) or sha[:7])" 2>/dev/null)"
linie "Jarvis${VERSION:+ $VERSION} startet"

# Dienst am Laufen halten: Stuerzt Ollama, OpenJarvis oder Piper ab (z. B. Speicher voll), startet nur dieser
# Dienst neu. Frueher hat ein einziger abgestuerzter Dienst ganz Jarvis beendet, App und PC sahen dann
# "Keine Verbindung" (Sven 21.12.). Jeder Ausfall steht in der Konsole und in data/dienst.ausfall (HUD meldet ihn per Push).
dienst_mark() { printf '%s\t%s\t%s\n' "$(date +%s)" "$1" "$2" >> data/dienst.ausfall; }
dienst() { # dienst <name> <log> <befehl...>
  local name=$1 log=$2; shift 2
  ( n=0; cp=0
    trap '[[ $cp != 0 ]] && kill -TERM "$cp" 2>/dev/null; exit 0' TERM INT
    while :; do
      t0=$SECONDS
      "$@" >> "$log" 2>&1 &
      cp=$!
      wait "$cp" 2>/dev/null; rc=$?   # ohne "Killed ..." von bash, die Meldung unten sagt es besser
      [[ -f data/hud.stop ]] && exit 0
      kill -0 "$SCRIPT_PID" 2>/dev/null || exit 0
      sleep 3; [[ -f data/hud.stop ]] && exit 0   # AMP-Stopp trifft oft zuerst die Dienste
      up=$((SECONDS - t0))
      if (( up < 60 )); then n=$((n + 1)); else n=1; fi
      why="Code $rc"; [[ $rc == 137 ]] && why="Code 137, hart beendet - oft Arbeitsspeicher voll"
      if (( n <= 3 || n % 10 == 0 )); then
        echo "FEHLER: Dienst \"$name\" wurde beendet"
        echo "  Grund  $why"
        echo "  Lief   $(_dur "$up")"
        echo "  Folge  Jarvis startet ihn neu, alles andere läuft weiter"
        echo "  Log    $log, letzte Zeilen:"
        grep -av '^[[:space:]]*$' "$log" 2>/dev/null | tail -n 15 | cut -c1-220 | sed 's/^/  | /'
      fi
      dienst_mark "$name" "$why"
      w=$(( n < 2 ? 3 : (n * 5 > 60 ? 60 : n * 5) )); sleep "$w"
    done ) &
  PIDS+=($!); svc $! "$name" "$log"
}

wait_url() { # wait_url <url> <sekunden> [<name>]: meldet sich alle 15 s, solange gewartet wird
  local i
  for i in $(seq "$2"); do
    if [[ -n "${3:-}" ]] && (( i > 1 && i % 15 == 1 )); then echo "  ... warte auf $3 ($(_dur $((i - 1))) von max. $(_dur "$2"))"; fi
    if "$R/openjarvis/.venv/bin/python" -c "
import ssl, sys, urllib.request, urllib.error
try: urllib.request.urlopen(sys.argv[1], timeout=2, context=ssl._create_unverified_context())
except urllib.error.HTTPError: pass" "$1" >/dev/null 2>&1; then return 0; fi
    sleep 1
  done
  return 1
}

# 0) Ereignisse (Verbindungen, Logins, Anfragen) live in der AMP-Konsole zeigen
tail -n 0 -F "$JARVIS_EVENT_LOG" 2>/dev/null &
TAIL_PID=$!

# 0b) Befehle aus der AMP-Konsole (kick, ban, unban, geraete, hilfe) an das HUD weitergeben.
# Hintergrund-Jobs bekommen sonst /dev/null als Eingabe, deshalb die Konsole ueber Kanal 3 durchreichen.
export JARVIS_CONSOLE_CMDS="$R/data/console.cmds"
exec 3<&0
( while IFS= read -r line <&3; do
    line="${line//$'\r'/}"; [[ -z "${line// /}" ]] && continue
    printf '%s\n' "${line:0:200}" >> "$JARVIS_CONSOLE_CMDS"
  done ) &
CMD_PID=$!

# Waechter fuer Selbst-Update, Umzug und Neustart (endet, sobald eines davon angefordert ist)
upd_watch() {
  local p keep=()
  for p in "${PIDS[@]}"; do [[ "$p" == "${UPD_PID:-}" ]] || keep+=("$p"); done
  ( trap 'exit 0' TERM; while [[ ! -f data/selfupdate.req && ! -f data/umzug.req && ! -f data/neustart.req ]]; do sleep 5; done ) &
  UPD_PID=$!; PIDS=("${keep[@]}" "$UPD_PID"); svc "$UPD_PID" "Auto-Update" ""
}
angefordert() {   # 0 = war eine (ungueltige) Update-Anfrage, weiterlaufen. Umzug und Neustart kehren nicht zurueck.
  if [[ -f data/umzug.req ]]; then umzug_schluss; fi
  if [[ -f data/neustart.req ]]; then neu_starten; fi
  if [[ -f data/selfupdate.req ]]; then self_update; upd_watch; return 0; fi
  return 1
}

if (( HELFER )); then
  rm -f data/hud.stop data/wartung.txt
  export JARVIS_HUD_CERT="$R/data/tls/cert.pem" JARVIS_HUD_KEY="$R/data/tls/key.pem"   # fuer den Wartungs-Ersatz beim Update
  dienst "Ollama (Sprachmodell)" data/logs/ollama.log tools/ollama/bin/ollama serve
  dienst "Weiterleitung und Mitrechnen" "$JARVIS_EVENT_LOG" openjarvis/.venv/bin/python -I -u app/server/helfer.py "$HUD_PORT" "$R"
  upd_watch
  ZIEL="$(openjarvis/.venv/bin/python -I -c "import json; d = json.load(open('data/helfer.json')); print(f\"https://{d['host']}:{d['port']}\")" 2>/dev/null)"
  echo "Jarvis ist bereit: $ZIEL"
  tafel "Alter Server${VERSION:+ $VERSION}" "Jarvis läuft auf" "$ZIEL" "Port (AMP)" "$HUD_PORT" "Dieser Server" "leitet weiter und rechnet im Cluster mit" \
    "Zurück" "\"jarvis normal\" in die Konsole schreiben (vorher den neuen Jarvis anhalten)"
  while :; do
    wait -n "${PIDS[@]}"
    sleep 3 & wait $!
    angefordert || stop_all
  done
fi

# Modell ueber die Ollama-API laden und den Fortschritt zeilenweise zeigen (ollama pull zeigt ihn nur im Terminal)
pull_model() { # pull_model <modell> [<sekunden zwischen meldungen>]
  openjarvis/.venv/bin/python -I -u -c "
import json, sys, time, urllib.request
host, name, every = sys.argv[1], sys.argv[2], float(sys.argv[3])
gb = lambda b: f'{b/1073741824:.2f} GB' if b >= 1073741824 else f'{b/1048576:.0f} MB'
req = urllib.request.Request(host + '/api/pull', json.dumps({'model': name}).encode(), {'Content-Type': 'application/json'})
last, status, t0 = 0.0, '', time.time()
for raw in urllib.request.urlopen(req, timeout=600):
    d = json.loads(raw or b'{}')
    err = d.get('error')
    if err: print('  FEHLER', name + ':', err); sys.exit(1)
    st, tot, done = d.get('status', ''), d.get('total') or 0, d.get('completed') or 0
    now = time.time()
    if tot and done < tot and now - last >= every:
        last = now
        print(f'  ... {name}: {gb(done)} von {gb(tot)} ({done*100//tot} %), {int(now-t0)} s')
    elif not tot and st != status and not st.startswith('pulling'):
        print(f'  {name}: {st}')
    status = st
print(f'  ✓ {name} geladen in {int(time.time()-t0)} s')
" "$OLLAMA_HOST" "$1" "${2:-$PROGRESS_EVERY}"
}

rm -f data/hud.stop data/wartung.txt   # vom letzten Stopp/Update (sonst starten abgestuerzte Dienste nicht neu)
# 1) Ollama
step 1/5 "Ollama (Sprachmodell) starten"
dienst "Ollama (Sprachmodell)" data/logs/ollama.log tools/ollama/bin/ollama serve
wait_url "$OLLAMA_HOST/api/tags" 60 Ollama || echo "WARNUNG: Ollama antwortet nicht."
CORES=$(nproc 2>/dev/null || echo ?)
PHYS=$(lscpu -p=Core,Socket 2>/dev/null | grep -v '^#' | sort -u | wc -l)
RAM_GB=$(awk '/MemTotal/ {printf "%.0f", $2/1048576}' /proc/meminfo 2>/dev/null)
GPU=$(grep -qs . /proc/driver/nvidia/version && echo NVIDIA || echo keine)
if ! tools/ollama/bin/ollama list | awk '{print $1}' | grep -qx "$MODEL"; then
  echo "  Lade Modell $MODEL (einmalig, kann dauern) ..."
  pull_model "$MODEL" || tools/ollama/bin/ollama pull "$MODEL"
fi
# Zusaetzliche lokale Modelle (Suche nach Bedeutung, Fotos) im Hintergrund laden
EXTRA="$(opt JARVIS_EXTRA_MODELS nomic-embed-text)"
# Lokales Bild-Modell (Fotos, KI-Blick der Kamera), 0 = keins. Standard: das Sprachmodell selbst, wenn es
# Bilder versteht (qwen3.5/3.6, gemma3/4) - spart ein zweites Modell. Sonst qwen2.5vl:3b.
case "$MODEL" in qwen3.5*|qwen3.6*|gemma3:*|gemma4*) VDEF="$MODEL" ;; *) VDEF="qwen2.5vl:3b" ;; esac
export JARVIS_VISION_MODEL="$(opt JARVIS_VISION_MODEL "$VDEF")"
case "$JARVIS_VISION_MODEL" in ""|0|aus) export JARVIS_VISION_MODEL="" ;; *) case ",$EXTRA," in *",$JARVIS_VISION_MODEL,"*) ;; *) EXTRA="$EXTRA,$JARVIS_VISION_MODEL" ;; esac ;; esac
for m in ${EXTRA//,/ }; do
  if ! tools/ollama/bin/ollama list | awk '{print $1}' | grep -q "^${m}\(:latest\)\?$"; then
    echo "  Lade Zusatzmodell $m im Hintergrund ..."
    (pull_model "$m" 30 && echo "  ✓ Zusatzmodell $m geladen" || echo "WARNUNG: Zusatzmodell $m nicht geladen.") &
  fi
done
# 1b) Weltblick (God's Eye View): nur lokal, das HUD leitet /weltblick/ dorthin weiter.
# Faellt er aus, startet er neu; Jarvis selbst laeuft auch ohne ihn weiter.
WB_PORT="$(opt JARVIS_WELTBLICK_PORT 4173)"
case "$WB_PORT" in ''|*[!0-9]*) WB_PORT=4173 ;; esac
export JARVIS_WELTBLICK_URL=""
if [[ "${JARVIS_WELTBLICK:-1}" != "0" && -x tools/node/bin/node && -f weltblick/app/node_modules/vite/bin/vite.js ]]; then
  export JARVIS_WELTBLICK_URL="http://127.0.0.1:$WB_PORT"
  ( cd weltblick/app || exit 0
    while :; do
      PATH="$R/tools/node/bin:$PATH" HOST=127.0.0.1 PORT="$WB_PORT" GEV_DIR="$R/weltblick/app" \
        "$R/tools/node/bin/node" node_modules/vite/bin/vite.js --config "$R/app/server/weltblick/vite.config.mjs" \
        >> "$R/data/logs/weltblick.log" 2>&1
      [[ -f "$R/data/hud.stop" ]] && break
      echo "WARNUNG: Weltblick wurde beendet, Neustart in 10 s (siehe data/logs/weltblick.log)."
      sleep 10
    done ) &
  echo "  Weltblick startet (im HUD unter /weltblick/)"
elif [[ "${JARVIS_WELTBLICK:-1}" != "0" ]]; then
  echo "Hinweis: Weltblick ist noch nicht installiert: $UPDATEN (dauert beim ersten Mal einige Minuten)."
fi

# 2) HUD (von aussen: HTTPS + Passwort) gleich nach Ollama, damit App und PC sofort verbinden koennen
# (Antworten kommen, sobald das Modell geladen ist). Startet bei Absturz, Kill (z. B. Speicher voll) oder
# neuem Zertifikat neu und meldet jeden Ausfall mit den letzten Log-Zeilen in der AMP-Konsole.
step 2/5 "HUD starten (App-Zugang, Port $HUD_PORT)"
rm -f data/hud.stop
rm -f data/hud.pause data/hud.neustart
hud_tail() { # letzte aussagekraeftige Zeilen aus data/logs/hud.log (ohne FastAPI-Hinweise)
  grep -avE 'DeprecationWarning|on_event is deprecated|Read more about it|FastAPI docs for Lifespan|register = _orig|^[[:space:]]*$' \
    data/logs/hud.log 2>/dev/null | tail -n "${1:-15}" | cut -c1-220 | sed 's/^/  | /'
}
hud_mark() { # Ausfall fuer die Push-Meldung nach dem Wiederanlauf merken (HUD liest data/hud.ausfall beim Start)
  [[ -f data/hud.ausfall ]] || printf '%s\n%s\n' "$(date +%s)" "$1" > data/hud.ausfall
}
SCRIPT_PID=$$
( n=0
  while :; do
    while [[ -f data/hud.pause ]]; do sleep 1; done   # Zertifikat-Erneuerung braucht kurz den Port
    t0=$SECONDS
    openjarvis/.venv/bin/python -I app/server/hud/hud_server.py >> data/logs/hud.log 2>&1 &
    echo $! > data/hud.pid
    wait $! 2>/dev/null; rc=$?
    [[ -f data/hud.stop ]] && break
    if [[ $rc == 137 || $rc == 143 ]]; then
      # Kill von aussen: Bei einem AMP-Stopp legt stop_services sofort data/hud.stop an. Kommt das nicht,
      # war es kein Stopp (z. B. Speicher voll / Zertifikat neu) -> HUD wieder starten statt Jarvis zu beenden.
      for _ in 1 2 3 4 5; do sleep 1; [[ -f data/hud.stop ]] && break 2; kill -0 "$SCRIPT_PID" 2>/dev/null || break 2; done
      [[ -f data/hud.pause ]] && continue
    fi
    (( rc == 0 )) && { sleep 2; continue; }   # gewollter Neustart (Update der Oberflaeche)
    up=$((SECONDS - t0))
    if (( up < 60 )); then n=$((n + 1)); else n=1; fi
    why="Code $rc"; [[ $rc == 137 ]] && why="Code 137, hart beendet - oft Arbeitsspeicher voll"
    if [[ -f data/hud.neustart ]]; then rm -f data/hud.neustart; sleep 2; continue; fi   # gewollt (Waechter hat schon gemeldet / neues Zertifikat)
    if (( n <= 3 || n % 10 == 0 )); then
      if (( up < 60 )); then echo "FEHLER: HUD (App-Zugang) ist beim Start abgestürzt (${n}. Mal)"
      else echo "FEHLER: HUD (App-Zugang) wurde nach $(_dur "$up") beendet"; fi
      echo "  Grund  $why"
      echo "  Folge  Jarvis startet es neu"
      echo "  Log    data/logs/hud.log, letzte Zeilen:"
      hud_tail 15
    fi
    hud_mark "$why"
    w=$(( n < 2 ? 2 : (n * 3 > 30 ? 30 : n * 3) )); sleep "$w"
  done ) &
PIDS+=($!); svc $! "HUD" data/logs/hud.log

# Waechter: antwortet das HUD 3 Minuten lang nicht (haengt), klar melden und neu starten.
hud_ok() { "$R/openjarvis/.venv/bin/python" -c "
import ssl, sys, urllib.request, urllib.error
try: urllib.request.urlopen(sys.argv[1], timeout=10, context=ssl._create_unverified_context())
except urllib.error.HTTPError: pass" "https://127.0.0.1:$HUD_PORT/" >/dev/null 2>&1; }
hud_watch() {
  local bad=0 kills=0 pid cur="" since=0 seen=0
  sleep "${HUD_WATCH_DELAY:-90}"
  while :; do
    sleep "${HUD_WATCH_EVERY:-30}"
    [[ -f data/hud.stop ]] && return 0
    [[ -f data/hud.pause ]] && { bad=0; continue; }
    pid=$(cat data/hud.pid 2>/dev/null)
    [[ -n $pid ]] && kill -0 "$pid" 2>/dev/null || { bad=0; continue; }   # laeuft gerade nicht: meldet die Neustart-Schleife
    [[ $pid != "$cur" ]] && { cur=$pid; since=$SECONDS; seen=0; bad=0; }
    if hud_ok; then
      (( kills )) && echo "[Jarvis] HUD antwortet wieder, App-Zugang ist da."
      bad=0; kills=0; seen=1; continue
    fi
    # Frisch gestartet und noch nie geantwortet: bis zu 5 Minuten Zeit lassen (grosse Datenmengen beim Start)
    (( ! seen && SECONDS - since < ${HUD_WATCH_GRACE:-300} )) && continue
    bad=$((bad + 1))
    (( bad < 6 )) && continue
    bad=0; kills=$((kills + 1))
    if (( kills <= 3 || kills % 10 == 0 )); then
      echo "FEHLER: Das HUD (App-Zugang, Port $HUD_PORT) antwortet seit 3 Minuten nicht (${kills}. Mal)"
      echo "  Folge  Jarvis startet es neu"
      echo "  Log    data/logs/hud.log, letzte Zeilen:"
      hud_tail 15
    fi
    hud_mark "HUD antwortete nicht mehr (haengt)"
    touch data/hud.neustart
    kill -KILL "$pid" 2>/dev/null
  done
}
hud_watch &
disown   # sonst schreibt bash beim Stoppen "Killed hud_watch" in die Konsole
if [[ $REAL_CERT == 1 ]]; then acme_renew_loop & PIDS+=($!); svc $! "Zertifikat-Erneuerung" ""; fi

# 3) OpenJarvis-Server und Piper (nur lokal). Vor dem Modell: beide starten, während das Modell lädt, statt erst danach.
step 3/5 "OpenJarvis (Kern) und Piper (Stimme) starten"
oj_serve() { cd openjarvis && exec .venv/bin/jarvis serve --host 127.0.0.1 --port 8000 --engine ollama --model "$MODEL" --agent "$AGENT"; }
dienst "OpenJarvis (Kern)" data/logs/openjarvis.log oj_serve

dienst "Piper (Stimme)" data/logs/tts.log tts/.venv/bin/python -I app/server/tts/tts_server.py

# 4) Modell schon beim Start in den Speicher laden, damit die erste Antwort nicht warten muss
step 4/5 "Modell $MODEL in den Arbeitsspeicher laden"
preload() { openjarvis/.venv/bin/python -I -c "
import json, sys, urllib.request
d = json.dumps({'model': sys.argv[2], 'prompt': '', 'keep_alive': sys.argv[3]}).encode()
urllib.request.urlopen(urllib.request.Request(sys.argv[1] + '/api/generate', d, {'Content-Type': 'application/json'}), timeout=300).read()
" "$OLLAMA_HOST" "$MODEL" "$OLLAMA_KEEP_ALIVE" >/dev/null 2>&1; }
busy "Modell $MODEL vorladen" preload || echo "WARNUNG: Modell konnte nicht vorgeladen werden."

upd_watch

step 5/5 "Warten, bis alles antwortet"
wait_url "http://127.0.0.1:8000/health" 180 "Jarvis-Server (OpenJarvis)" || echo "WARNUNG: Jarvis-Server antwortet nicht, siehe data/logs/openjarvis.log"
if ! wait_url "https://127.0.0.1:$HUD_PORT/" 60 HUD; then
  echo "FEHLER: Das HUD (App-Zugang, Port $HUD_PORT) antwortet nicht. App und PC können sich nicht verbinden."
  echo "  Jarvis versucht es weiter und meldet sich hier. Letzte Zeilen aus data/logs/hud.log:"
  hud_tail 20
fi
# Weitere Zeilen für die Tafel "Jarvis ..." (Name=Wert je Zeile), Ausgabe in show_addresses.py
export JARVIS_TAFEL_TITEL="Jarvis${VERSION:+ $VERSION}"
export JARVIS_TAFEL="Sprachmodell=$MODEL (Kontext $OLLAMA_CONTEXT_LENGTH)
Agent=$AGENT
Stimme=$JARVIS_VOICE
Rechner=${CORES} CPU-Threads (${PHYS:-?} Kerne), ${RAM_GB:-?} GB RAM, GPU: $GPU
Start=dauerte $(_dur $((SECONDS - START_T)))"
SHOW_DOMAIN="${JARVIS_DOMAIN:-}"; [[ $REAL_CERT == 2 ]] && SHOW_DOMAIN="$JARVIS_CERT_DOMAIN"
openjarvis/.venv/bin/python -I app/server/show_addresses.py "$HUD_PORT" "$JARVIS_HUD_CERT" "$SHOW_DOMAIN" "$REAL_CERT" \
  || echo "Jarvis ist bereit: Port $HUD_PORT (Adressen nicht ermittelbar)"

# Laufen, bis AMP stoppt oder ein Dienst abstuerzt
while :; do
  wait -n "${PIDS[@]}"; RC=$?
  # AMP-Stopp: Das Signal trifft oft zuerst die Dienste und erst danach dieses Skript.
  # Kurz warten, damit der Stopp (trap stop_all) noch greift, bevor ein Fehler gemeldet wird.
  sleep 3 & wait $!
  # Selbst-Update angefordert (startet Jarvis danach neu; nur bei ungueltiger Anfrage geht es hier weiter)
  angefordert && continue
  break
done
DEAD=0; for p in "${PIDS[@]}"; do kill -0 "$p" 2>/dev/null || DEAD=$((DEAD+1)); done
if (( RC == 130 || RC == 143 || DEAD > 1 )); then
  echo "Jarvis wurde von außen gestoppt."
  stop_all
fi
for p in "${PIDS[@]}"; do
  if ! kill -0 "$p" 2>/dev/null; then
    echo "FEHLER: Dienst \"${SVC_NAME[$p]:-?}\" wurde beendet.${SVC_LOG[$p]:+ Letzte Zeilen aus ${SVC_LOG[$p]}:}"
    [[ -n "${SVC_LOG[$p]}" && -f "${SVC_LOG[$p]}" ]] && tail -n 25 "${SVC_LOG[$p]}" | sed 's/^/  | /'
  fi
done
hud_mark "Jarvis wurde nach einem Dienst-Absturz beendet"
echo "FEHLER: Ein Dienst wurde beendet, siehe data/logs/. $( (( DEBIAN )) && echo "Jarvis startet neu." || echo "Jarvis stoppt. In AMP auf \"Start\" klicken.")"
stop_all
