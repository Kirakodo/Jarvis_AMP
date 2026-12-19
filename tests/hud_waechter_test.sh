#!/usr/bin/env bash
# Sven (19.12.): App bekam „Connection refused“ (Port 8765), nachdem das HUD auf dem Server weg war.
# Prüft den HUD-Wächter aus server/start.sh mit einem nachgebauten HUD (kein echtes Jarvis nötig):
#  1. Absturz beim Start -> klare FEHLER-Zeile mit Log-Auszug in der Konsole, data/hud.ausfall für die Push-Meldung
#  2. danach läuft es wieder (HTTPS antwortet)
#  3. Kill -9 von außen (z. B. Speicher voll) -> HUD startet neu, Jarvis beendet sich NICHT
#  4. HUD hängt (antwortet nicht) -> Wächter meldet und startet es neu
#  5. Echter Stopp (data/hud.stop) -> kein Neustart
set -uo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
T="$(mktemp -d)"; trap 'touch "$T/data/hud.stop"; kill $(jobs -p) 2>/dev/null; pkill -f "$T/fakehud" 2>/dev/null; rm -rf "$T"' EXIT
mkdir -p "$T/data/logs" "$T/openjarvis/.venv/bin" "$T/app/server/hud"
PORT=$((20000 + RANDOM % 20000))
FEHL=0
check() { if eval "$1"; then echo "OK   $2"; else echo "FEHL $2"; FEHL=$((FEHL + 1)); fi; }
warte() { local i; for i in $(seq "$1"); do eval "$2" && return 0; sleep 1; done; return 1; }

openssl req -x509 -newkey rsa:2048 -nodes -keyout "$T/key.pem" -out "$T/cert.pem" -days 1 -subj /CN=t >/dev/null 2>&1
# Nachgebautes HUD: Verhalten steht in $T/modus (crash | ok | haengt)
cat > "$T/fakehud.py" <<'EOF'
import http.server, ssl, sys, time
modus = open(sys.argv[1] + "/modus").read().strip()
print("DeprecationWarning: on_event is deprecated", flush=True)
if modus == "crash":
    print("Traceback (most recent call last):\nTestfehler: kaputter Start", flush=True)
    sys.exit(1)
if modus == "haengt":
    time.sleep(3600)
srv = http.server.HTTPServer(("127.0.0.1", int(sys.argv[2])), http.server.SimpleHTTPRequestHandler)
ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER); ctx.load_cert_chain(sys.argv[1] + "/cert.pem", sys.argv[1] + "/key.pem")
srv.socket = ctx.wrap_socket(srv.socket, server_side=True)
srv.serve_forever()
EOF
cat > "$T/openjarvis/.venv/bin/python" <<EOF
#!/usr/bin/env bash
if [[ "\${2:-}" == *hud_server.py ]]; then exec python3 "$T/fakehud.py" "$T" "$PORT"; fi
exec python3 "\$@"
EOF
chmod +x "$T/openjarvis/.venv/bin/python"
echo crash > "$T/modus"

# HUD-Abschnitt aus start.sh ausführen (wie dort im Verzeichnis R)
{
  echo 'set -uo pipefail'
  echo "R='$T'; HUD_PORT=$PORT; cd \"\$R\"; PIDS=(); declare -A SVC_NAME SVC_LOG"
  echo 'svc() { SVC_NAME[$1]=$2; SVC_LOG[$1]=$3; }; _dur() { echo "$1 s"; }'
  sed -n '/^hud_tail() {/,/^hud_watch &/p' "$ROOT/server/start.sh"
  echo 'echo "LOOP_PID=${PIDS[0]}" > "$R/loop.pid"; wait'
} > "$T/run.sh"
HUD_WATCH_DELAY=1 HUD_WATCH_EVERY=1 HUD_WATCH_GRACE=8 bash "$T/run.sh" > "$T/konsole.txt" 2>&1 &
RUN=$!
warte 10 '[[ -f $T/loop.pid ]]'; source "$T/loop.pid"
hud_ok() { curl -sk --noproxy '*' -m 3 -o /dev/null "https://127.0.0.1:$PORT/"; }

# 1) Absturz beim Start
check 'warte 15 "grep -q \"beim Start abgestuerzt\" $T/konsole.txt"' "Absturz beim Start wird in der Konsole gemeldet"
check 'grep -q "Testfehler: kaputter Start" "$T/konsole.txt"' "Meldung zeigt die letzten Zeilen aus hud.log"
check '! grep -q "on_event is deprecated" "$T/konsole.txt"' "FastAPI-Hinweise werden im Auszug ausgeblendet"
check '[[ -f $T/data/hud.ausfall ]]' "Ausfall wird für die Push-Meldung gemerkt (data/hud.ausfall)"

# 2) wieder gesund
echo ok > "$T/modus"
check 'warte 20 hud_ok' "HUD startet nach dem Absturz von selbst wieder und antwortet"

# 3) Kill -9 von außen (Speicher voll)
P1=$(cat "$T/data/hud.pid"); kill -KILL "$P1"
check 'warte 20 "hud_ok && [[ \$(cat $T/data/hud.pid) != $P1 ]]"' "Nach Kill -9 von außen startet das HUD neu"
check 'kill -0 $LOOP_PID 2>/dev/null' "Jarvis beendet sich nach dem Kill nicht (HUD-Dienst läuft weiter)"
check 'grep -q "hart beendet" "$T/konsole.txt"' "Kill -9 wird mit Hinweis auf Arbeitsspeicher gemeldet"

# 4) HUD hängt
echo haengt > "$T/modus"; P2=$(cat "$T/data/hud.pid"); touch "$T/data/hud.neustart"; kill -TERM "$P2"
check 'warte 40 "grep -q \"antwortet seit 3 Minuten nicht\" $T/konsole.txt"' "Hängendes HUD wird vom Wächter gemeldet"
echo ok > "$T/modus"
check 'warte 30 hud_ok' "Wächter startet das hängende HUD neu"
check 'warte 10 "grep -q \"HUD antwortet wieder\" $T/konsole.txt"' "Konsole meldet, dass der App-Zugang wieder da ist"

# 5) Echter Stopp
touch "$T/data/hud.stop"; kill -TERM "$(cat "$T/data/hud.pid")"
check 'warte 10 "! kill -0 $LOOP_PID 2>/dev/null"' "Bei echtem Stopp (hud.stop) kein Neustart"

kill $RUN 2>/dev/null
echo; [[ $FEHL == 0 ]] && echo "ALLES OK" || { echo "$FEHL FEHLER"; echo "----- Konsole -----"; cat "$T/konsole.txt"; }
exit $(( FEHL > 0 ))
