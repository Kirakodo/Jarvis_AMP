#!/usr/bin/env bash
# Sven (21.12.): Nach dem Update war der Jarvis-Server weg, das HUD zeigte nur „Keine Verbindung zum Jarvis-Server“.
# Prüft (ohne echtes Jarvis):
#  1. Ein abgestürzter Dienst (z. B. Stimme, Kill -9 wegen Speicher) wird neu gestartet, Jarvis läuft weiter,
#     FEHLER-Zeile mit Log-Auszug in der Konsole, Eintrag in data/dienst.ausfall (HUD schickt Push)
#  2. Echter Stopp (data/hud.stop) -> kein Neustart
#  3. Wartungs-Ersatz (server/wartung.py) während des Selbst-Updates: 503 + jarvis_wartung + aktueller Schritt, Seite auf /
#  4. PC-Weiterleitung nennt die Ursache (Port zu -> "aus"), HUD hat Hilfe beim Antippen
set -uo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
T="$(mktemp -d)"; trap 'touch "$T/data/hud.stop"; kill $(jobs -p) 2>/dev/null; pkill -f "$T/" 2>/dev/null; rm -rf "$T"' EXIT
mkdir -p "$T/data/logs"
FEHL=0
check() { if eval "$1"; then echo "OK   $2"; else echo "FEHL $2"; FEHL=$((FEHL + 1)); fi; }
warte() { local i; for i in $(seq "$1"); do eval "$2" && return 0; sleep 1; done; return 1; }

# Nachgebauter Dienst: schreibt seine PID, stürzt beim 1. Start nach 1 s mit Fehlertext ab, läuft danach
cat > "$T/fakedienst.sh" <<'EOF'
#!/usr/bin/env bash
n=$(( $(cat "$1/starts" 2>/dev/null || echo 0) + 1 )); echo $n > "$1/starts"; echo $$ > "$1/dienst.pid"
echo "Dienst Start $n"
if [[ $n == 1 ]]; then sleep 1; echo "Traceback: Testfehler im Dienst"; exit 1; fi
exec sleep 3600
EOF
chmod +x "$T/fakedienst.sh"

{
  echo 'set -uo pipefail'
  echo "R='$T'; cd \"\$R\"; PIDS=(); declare -A SVC_NAME SVC_LOG; SCRIPT_PID=\$\$"
  echo 'svc() { SVC_NAME[$1]=$2; SVC_LOG[$1]=$3; }; _dur() { echo "$1 s"; }'
  sed -n '/^dienst_mark() {/,/^}/p' "$ROOT/server/start.sh"
  sed -n '/^dienst() {/,/^}/p' "$ROOT/server/start.sh"
  echo "dienst 'Piper (Stimme)' data/logs/tts.log '$T/fakedienst.sh' '$T'"
  echo 'echo "${PIDS[0]}" > "$R/loop.pid"; wait'
} > "$T/run.sh"
bash "$T/run.sh" > "$T/konsole.txt" 2>&1 &

check 'warte 20 "grep -q \"wurde beendet\" $T/konsole.txt"' "Absturz eines Dienstes wird in der Konsole gemeldet"
check 'warte 10 "grep -q \"Testfehler im Dienst\" $T/konsole.txt"' "Meldung zeigt die letzten Zeilen aus dem Dienst-Log"
check 'grep -q "alles andere läuft weiter" "$T/konsole.txt"' "Meldung sagt, dass Jarvis weiterläuft"
check 'warte 15 "[[ \$(cat $T/starts 2>/dev/null) == 2 ]]"' "Dienst wird von selbst neu gestartet"
check 'grep -qP "^\d+\tPiper \(Stimme\)\tCode 1$" "$T/data/dienst.ausfall"' "Ausfall steht in data/dienst.ausfall (für den Push)"
P1=$(cat "$T/dienst.pid"); kill -9 "$P1"
check 'warte 20 "[[ \$(cat $T/starts) == 3 ]]"' "Nach Kill -9 (Speicher voll) startet der Dienst neu"
check 'grep -q "Code 137" "$T/data/dienst.ausfall"' "Kill -9 wird mit Code 137 gemerkt"
check 'kill -0 $(cat "$T/loop.pid") 2>/dev/null' "Dienst-Wächter läuft weiter (Jarvis stoppt nicht)"
touch "$T/data/hud.stop"; kill -9 "$(cat "$T/dienst.pid")"; sleep 6
check '[[ $(cat $T/starts) == 3 ]]' "Bei echtem Stopp (hud.stop) kein Neustart"

# 3) Wartungs-Ersatz
PORT=$((20000 + RANDOM % 20000))
echo "Installieren 2/11: OpenJarvis" > "$T/data/wartung.txt"
env -u JARVIS_HUD_CERT python3 -I "$ROOT/server/wartung.py" "$PORT" "$T/data" > "$T/wartung.log" 2>&1 &
check 'warte 10 "curl -s --noproxy \"*\" -m 2 -o /dev/null http://127.0.0.1:$PORT/j/poll"' "Wartungs-Ersatz antwortet auf dem HUD-Port"
J=$(curl -s --noproxy '*' -m 3 -w '\n%{http_code}' "http://127.0.0.1:$PORT/j/poll?since=0")
check '[[ "$(tail -1 <<<"$J")" == 503 ]]' "Antwort ist 503 (Server kommt gleich wieder)"
check 'grep -q "\"jarvis_wartung\": true" <<<"$J"' "JSON sagt jarvis_wartung"
check 'grep -q "Installieren 2/11: OpenJarvis" <<<"$J"' "JSON nennt den aktuellen Update-Schritt"
check 'curl -s --noproxy "*" -m 3 "http://127.0.0.1:$PORT/" | grep -q "Jarvis aktualisiert sich"' "Seite / zeigt „Jarvis aktualisiert sich“"
check 'grep -q "wartung.py" "$ROOT/server/start.sh" && grep -q "data/wartung.txt" "$ROOT/server/start.sh"' "Selbst-Update startet den Ersatz und meldet Schritte"

# 3b) Auto-Update: Ergebnis ist der Code von install.sh, nicht der der Lese-Schleife (21.12.: jedes Update galt als Fehler)
mkdir -p "$T/u/app/server" "$T/u/data"
{ echo 'set -uo pipefail'; sed -n '/^install_mit_schritten() {/,/^}/p' "$ROOT/server/start.sh"; echo 'cd "$1"; install_mit_schritten; echo "RC=$?"'; } > "$T/inst.sh"
printf 'echo "[2/11] OpenJarvis"\necho "Update fertig nach 19 s."\nexit 0\n' > "$T/u/app/server/install.sh"
OUT=$(bash "$T/inst.sh" "$T/u")
check 'grep -q "^RC=0$" <<<"$OUT"' "Auto-Update: install.sh ok -> gilt als ok (letzte Zeile ohne Schritt)"
check 'grep -q "Update fertig" <<<"$OUT"' "Auto-Update: Ausgabe von install.sh steht in der Konsole"
check 'grep -q "Installieren 2/11: OpenJarvis" "$T/u/data/wartung.txt"' "Auto-Update: Schritt für die Anzeige gemerkt"
printf 'echo "[3/11] Piper"\necho "FEHLER: kaputt"\nexit 3\n' > "$T/u/app/server/install.sh"
check 'grep -q "^RC=3$" <<<"$(bash "$T/inst.sh" "$T/u")"' "Auto-Update: Fehler von install.sh wird erkannt (Code 3)"
check 'grep -q "install.sh endete mit Code" "$ROOT/server/start.sh"' "Fehlermeldung nennt den Code von install.sh"

# 4) Ursache im HUD
check 'grep -q "def _upstream_ursache" "$ROOT/server/hud/hud_server.py"' "PC-Weiterleitung ermittelt die Ursache"
check 'grep -q "async function connHelp" "$ROOT/server/hud/index.html" && grep -q "update: \[\"Server aktualisiert sich\"" "$ROOT/server/hud/index.html"' "HUD: Hilfe beim Antippen + eigene Farbe für Update"
check 'grep -q "_dienst_ausfall_loop" "$ROOT/server/hud/hud_server.py"' "HUD meldet Dienst-Abstürze per Push"

echo
if (( FEHL )); then echo "$FEHL FEHLER"; cat "$T/konsole.txt"; exit 1; fi
echo "ALLES OK"
