#!/usr/bin/env bash
# Jarvis auf einem Linux-PC installieren (Ubuntu, Debian, Mint, Raspberry Pi OS, Fedora, Arch ...).
# PC-Client wie unter Windows: HUD mit Spracherkennung + Stimme laufen hier, das Gehirn bleibt auf dem Server.
#
# Aufruf (als normaler Benutzer, sudo wird nur fuer fehlende Systempakete gefragt):
#   curl -fsSL https://raw.githubusercontent.com/Kirakodo/Jarvis_AMP/main/client/install-jarvis.sh | bash
# Entfernen:
#   ~/.openjarvis/launcher/install-jarvis.sh --uninstall
#
# Optionen: --url <Adresse> --password <Passwort> --fingerprint <AB:12:...> --autostart --no-voice --no-start
#           --unattended (keine Rueckfragen)   --source <Repo-Ordner> --skip-server-check (nur Tests)
# Nochmal ausfuehren = reparieren/aktualisieren (vorhandene remote.json wird weiter benutzt).
set -uo pipefail

REPO="Kirakodo/Jarvis_AMP"
BRANCH="main"
CFG="$HOME/.openjarvis"
HUD="$CFG/hud"; TTS="$CFG/tts"; LAUNCH="$CFG/launcher"; VENV="$CFG/venv"
REMOTE="$CFG/remote.json"
LOG="$LAUNCH/install.log"
URL="" PW="" FP="" AUTOSTART=0 NOVOICE=0 NOSTART=0 UNATT=0 SOURCE="" SKIPCHECK=0 UNINSTALL=0

while [ $# -gt 0 ]; do
  case "$1" in
    --url) URL="$2"; shift 2 ;;
    --password) PW="$2"; shift 2 ;;
    --fingerprint) FP="$2"; shift 2 ;;
    --autostart) AUTOSTART=1; shift ;;
    --no-voice) NOVOICE=1; shift ;;
    --no-start) NOSTART=1; shift ;;
    --unattended) UNATT=1; shift ;;
    --source) SOURCE="$2"; shift 2 ;;
    --branch) BRANCH="$2"; shift 2 ;;
    --skip-server-check) SKIPCHECK=1; shift ;;
    --uninstall) UNINSTALL=1; shift ;;
    *) shift ;;
  esac
done

C='\033[36m'; R='\033[31m'; G='\033[32m'; Y='\033[33m'; N='\033[0m'
STEP=0; TOTAL=7
mkdir -p "$LAUNCH"
log()  { echo "$(date +%Y-%m-%dT%H:%M:%S)  [install] $*" >> "$LOG"; }
step() { STEP=$((STEP + 1)); echo; echo -e "${C}[$STEP/$TOTAL] $*${N}"; log "$*"; }
info() { echo "      $*"; }
fail() { echo; echo -e "${R}FEHLER: $*${N}"; echo "Protokoll: $LOG"; log "FEHLER: $*"; exit 1; }
# Fragen immer vom Terminal lesen (auch bei "curl ... | bash")
ask() {  # ask <Frage> <Vorgabe>
  local a=""
  if [ "$UNATT" = 1 ]; then echo "$2"; return; fi
  if [ -n "$2" ]; then read -r -p "      $1 [$2]: " a </dev/tty; else read -r -p "      $1: " a </dev/tty; fi
  echo "${a:-$2}"
}
run() { "$@" >> "$LOG" 2>&1; }

# ------------------------------------------------------------------ Entfernen
if [ "$UNINSTALL" = 1 ]; then
  if [ "$UNATT" != 1 ]; then
    a="$(ask 'Jarvis von diesem PC entfernen? (j/n)' n)"; case "$a" in j*|J*|y*|Y*) ;; *) exit 0 ;; esac
  fi
  pkill -f "$HUD/hud_server.py" 2>/dev/null; pkill -f "$TTS/tts_server.py" 2>/dev/null; pkill -f "$HUD/browser-profile" 2>/dev/null
  rm -f "$HOME/.local/share/applications/jarvis.desktop" "$HOME/.config/autostart/jarvis.desktop" \
        "$(xdg-user-dir DESKTOP 2>/dev/null || echo "$HOME/Desktop")/jarvis.desktop" "$HOME/.local/share/icons/jarvis.png"
  rm -rf "$HUD" "$TTS" "$VENV" "$CFG/jarvis-server.pem" "$CFG/fern-id" "$CFG/fern.off" "$REMOTE"
  rm -rf "$LAUNCH"
  rmdir "$CFG" 2>/dev/null
  echo "Jarvis ist entfernt. Das Gehirn auf dem Server bleibt."
  exit 0
fi

echo -e "${C}=============================================${N}"
echo -e "${C}   J.A.R.V.I.S.  -  Installation (Linux)${N}"
echo -e "${C}=============================================${N}"
log "Start (Branch $BRANCH, Quelle ${SOURCE:-GitHub})"

# ------------------------------------------------------------------ 1) Systempakete
step 'Systempakete (Python, Audio)'
need=""
command -v python3 >/dev/null || need="$need python3"
python3 -c 'import venv, ensurepip' 2>/dev/null || need="$need venv"
command -v curl >/dev/null || need="$need curl"
command -v tar >/dev/null || need="$need tar"
if [ -n "$need" ]; then
  info "Fehlt:$need - installiere (sudo-Passwort noetig) ..."
  if command -v apt-get >/dev/null; then
    PYV="$(python3 -c 'import sys; print("%d.%d" % sys.version_info[:2])' 2>/dev/null)"
    sudo apt-get update -qq >> "$LOG" 2>&1
    sudo apt-get install -y -qq python3 python3-venv python3-pip curl tar ${PYV:+python$PYV-venv} >> "$LOG" 2>&1 \
      || sudo apt-get install -y -qq python3 python3-venv python3-pip curl tar >> "$LOG" 2>&1
  elif command -v dnf >/dev/null; then sudo dnf install -y python3 python3-pip curl tar >> "$LOG" 2>&1
  elif command -v pacman >/dev/null; then sudo pacman -S --noconfirm --needed python python-pip curl tar >> "$LOG" 2>&1
  elif command -v zypper >/dev/null; then sudo zypper -n install python3 python3-pip curl tar >> "$LOG" 2>&1
  fi
  python3 -c 'import venv, ensurepip' 2>/dev/null || fail "Python 3 mit venv fehlt. Bitte installieren (z. B. sudo apt install python3-venv) und nochmal starten."
fi
PYOK="$(python3 -c 'import sys; print(int((3,10) <= sys.version_info[:2] <= (3,14)))')"
[ "$PYOK" = 1 ] || fail "Python $(python3 -V 2>&1) wird nicht unterstuetzt (3.10 bis 3.14 noetig)."
info "$(python3 -V 2>&1), $(uname -m)"

# ------------------------------------------------------------------ 2) Server
step 'Verbindung zum Jarvis-Server'
OLDURL="" OLDFP=""
if [ -f "$REMOTE" ]; then
  OLDURL="$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1])).get("url",""))' "$REMOTE" 2>/dev/null)"
  OLDFP="$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1])).get("fingerprint",""))' "$REMOTE" 2>/dev/null)"
fi
if [ -z "$URL" ] && [ -n "$OLDURL" ]; then
  info "Vorhandene Verbindung: $OLDURL"
  k="$(ask 'Diese Verbindung behalten? (j/n)' j)"
  case "$k" in j*|J*|y*|Y*)
    URL="$OLDURL"; [ -n "$FP" ] || FP="$OLDFP"
    [ -n "$PW" ] || PW="$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1])).get("password",""))' "$REMOTE" 2>/dev/null)" ;;
  esac
fi
if [ -z "$URL" ]; then
  info 'Die Adresse steht in der AMP-Konsole in der Zeile "Jarvis ist bereit: https://..."'
  URL="$(ask 'Jarvis-Adresse' '')"
fi
[ -n "$URL" ] || fail 'Keine Server-Adresse angegeben.'
case "$URL" in http://*|https://*) ;; *) URL="https://$URL" ;; esac
URL="${URL%/}"

# Pruefen mit Python (Standardbibliothek): Fingerabdruck, ob das Zertifikat oeffentlich gueltig ist, Passwort
srvcheck() {  # srvcheck fp|auth  (Werte ueber Umgebung)
  J_URL="$URL" J_PW="$PW" J_FP="$FP" python3 - "$1" <<'EOF'
import base64, hashlib, os, ssl, sys, urllib.request, urllib.error
from urllib.parse import urlsplit
u = urlsplit(os.environ["J_URL"]); host, port = u.hostname, u.port or 443
if sys.argv[1] == "fp":
    pem = ssl.get_server_certificate((host, port), timeout=10)
    fp = hashlib.sha256(ssl.PEM_cert_to_DER_cert(pem)).hexdigest().upper()
    try:
        import socket
        with socket.create_connection((host, port), timeout=10) as s:
            ssl.create_default_context().wrap_socket(s, server_hostname=host).close()
        trusted = 1
    except Exception:
        trusted = 0
    print(":".join(fp[i:i + 2] for i in range(0, 64, 2)), trusted)
else:
    want = os.environ["J_FP"].replace(":", "").lower()
    ctx = ssl.create_default_context()
    if want:  # eigenes Zertifikat: nur genau dieses (Fingerabdruck) gilt, wie spaeter im HUD
        pem = ssl.get_server_certificate((host, port), timeout=10)
        if hashlib.sha256(ssl.PEM_cert_to_DER_cert(pem)).hexdigest() != want:
            print("fp"); sys.exit()
        ctx = ssl.create_default_context(cadata=pem); ctx.check_hostname = False
    req = urllib.request.Request(os.environ["J_URL"] + "/update/status", headers={
        "Authorization": "Basic " + base64.b64encode(("jarvis:" + os.environ["J_PW"]).encode()).decode()})
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), urllib.request.HTTPSHandler(context=ctx))
    try:
        print(opener.open(req, timeout=15).status)
    except urllib.error.HTTPError as e:
        print(e.code)
EOF
}

if [ "$SKIPCHECK" = 1 ]; then
  info 'Server-Pruefung uebersprungen (Test).'
else
  out="$(srvcheck fp 2>>"$LOG")" || fail "Server nicht erreichbar ($URL). Laeuft die Instanz in AMP?"
  SEEN="${out% *}"; TRUSTED="${out##* }"
  if [ "$TRUSTED" = 1 ] && [ -z "$FP" ]; then
    info 'Echtes Zertifikat (Domain) - kein Fingerabdruck noetig.'
  elif [ -n "$FP" ]; then
    [ "$(echo "$FP" | tr -d ':' | tr a-f A-F)" = "$(echo "$SEEN" | tr -d ':')" ] \
      || fail "Fingerabdruck passt nicht.
  erwartet: $FP
  Server:   $SEEN"
    info 'Fingerabdruck passt.'
  else
    info 'Der Server hat ein eigenes Zertifikat. Fingerabdruck:'
    echo -e "      ${Y}$SEEN${N}"
    info 'Vergleiche ihn mit der Zeile "Zertifikat-Fingerabdruck SHA-256" in der AMP-Konsole.'
    [ "$UNATT" = 1 ] && fail 'Fingerabdruck nicht bestaetigt (--fingerprint angeben).'
    ok="$(ask 'Stimmt er ueberein? (j/n)' n)"
    case "$ok" in j*|J*|y*|Y*) FP="$SEEN" ;; *) fail 'Abgebrochen: Fingerabdruck nicht bestaetigt.' ;; esac
  fi
  for try in 1 2 3; do
    if [ -z "$PW" ]; then
      [ "$UNATT" = 1 ] && fail 'Kein HUD-Passwort angegeben (--password).'
      read -r -s -p "      HUD-Passwort von Jarvis: " PW </dev/tty; echo
    fi
    code="$(srvcheck auth 2>>"$LOG")"
    case "$code" in
      200) info 'Passwort stimmt.'; break ;;
      401|403) echo -e "      ${Y}Passwort falsch.${N}"; log 'Passwort falsch'; PW=""
               { [ "$UNATT" = 1 ] || [ "$try" = 3 ]; } && fail 'Passwort falsch (nach 10 Fehlversuchen sperrt Jarvis kurz).' ;;
      429) fail 'Zu viele Fehlversuche - Jarvis sperrt diesen PC kurz. In ein paar Minuten nochmal starten.' ;;
      fp) fail 'Zertifikat hat sich unterwegs geaendert - abgebrochen.' ;;
      "") fail "Server antwortet nicht ($URL)." ;;
      *) info "Server meldet $code - weiter."; break ;;
    esac
  done
fi

# ------------------------------------------------------------------ 3) Pakete
step 'Pakete fuer das HUD (Spracherkennung, Webserver) - dauert ein paar Minuten'
if ! "$VENV/bin/python" -c 'import sys' 2>/dev/null; then
  rm -rf "$VENV"; run python3 -m venv "$VENV" || fail 'venv konnte nicht angelegt werden.'
fi
PIP=("$VENV/bin/python" -m pip install --disable-pip-version-check -q --upgrade)
run "${PIP[@]}" pip
run "${PIP[@]}" fastapi uvicorn httpx psutil numpy faster-whisper python-multipart || fail 'Pakete liessen sich nicht installieren (Internet?).'
run "$VENV/bin/python" -c 'import fastapi, uvicorn, httpx, psutil, numpy, faster_whisper, multipart' || fail 'Pakete unvollstaendig (siehe Protokoll).'
info 'Pakete ok.'

# ------------------------------------------------------------------ 4) Dateien
step 'Jarvis-Dateien (HUD, Starter)'
TMP="$(mktemp -d)"; trap 'rm -rf "$TMP"' EXIT
SHA=""
if [ -n "$SOURCE" ]; then
  ROOT="$(cd "$SOURCE" && pwd)"
  SHA="$(git -C "$ROOT" rev-parse HEAD 2>/dev/null || true)"
else
  SHA="$(curl -fsSL -H 'Accept: application/vnd.github.sha' -A jarvis-setup "https://api.github.com/repos/$REPO/commits/$BRANCH")" \
    || fail 'GitHub nicht erreichbar.'
  echo "$SHA" | grep -Eq '^[0-9a-f]{40}$' || fail 'Aktueller Stand auf GitHub nicht lesbar.'
  curl -fsSL "https://codeload.github.com/$REPO/tar.gz/$SHA" -o "$TMP/j.tgz" || fail 'Download fehlgeschlagen.'
  tar -xzf "$TMP/j.tgz" -C "$TMP" || fail 'Archiv liess sich nicht entpacken.'
  ROOT="$(find "$TMP" -mindepth 1 -maxdepth 1 -type d | head -1)"
fi
pkill -f "$HUD/hud_server.py" 2>/dev/null; sleep 1
mkdir -p "$HUD/assets"
cp "$ROOT/server/hud/hud_server.py" "$ROOT/server/hud/index.html" "$HUD/" || fail 'HUD-Dateien fehlen im Stand.'
cp -r "$ROOT/server/hud/assets/." "$HUD/assets/"
for f in install-jarvis.sh start-jarvis.sh jarvis.ico knoten.py knoten_setup.py knoten_leicht.py; do [ -f "$ROOT/client/$f" ] && cp "$ROOT/client/$f" "$LAUNCH/"; done
chmod +x "$LAUNCH"/*.sh
[ -n "$SHA" ] && printf '%s' "$SHA" > "$HUD/VERSION"
info "Stand ${SHA:0:7}"

# ------------------------------------------------------------------ 5) Stimme
step 'Stimme (Piper, offline)'
if [ "$NOVOICE" = 1 ]; then info 'uebersprungen (Jarvis spricht dann mit der Browser-Stimme).'
else
  mkdir -p "$TTS/voices"
  cp "$ROOT/server/tts/tts_server.py" "$TTS/"
  "$TTS/.venv/bin/python" -c 'import sys' 2>/dev/null || { rm -rf "$TTS/.venv"; run python3 -m venv "$TTS/.venv"; }
  VOK=1
  run "$TTS/.venv/bin/python" -m pip install --disable-pip-version-check -q --upgrade pip
  run "$TTS/.venv/bin/python" -m pip install --disable-pip-version-check -q --upgrade piper-tts || VOK=0
  V=de_DE-thorsten-high
  BASE="https://huggingface.co/rhasspy/piper-voices/resolve/main/de/de_DE/thorsten/high/$V"
  for ext in .onnx.json .onnx; do
    d="$TTS/voices/$V$ext"
    if [ ! -s "$d" ] || [ "$(stat -c %s "$d")" -lt 1000 ]; then
      [ "$ext" = .onnx ] && info 'Lade Stimme Thorsten (ca. 110 MB) ...'
      curl -fsSL "$BASE$ext?download=true" -o "$d.part" && mv "$d.part" "$d" || VOK=0
    fi
  done
  if [ "$VOK" = 1 ]; then info 'Stimme ok.'; else echo -e "      ${Y}Stimme nicht vollstaendig - spaeter nochmal installieren.${N}"; fi
fi

# ------------------------------------------------------------------ 6) Verbindung + Verknuepfungen
step 'Verbindung speichern und Verknuepfungen anlegen'
if [ -n "$URL" ]; then
  if [ "$URL" != "$OLDURL" ] || [ "$FP" != "$OLDFP" ]; then rm -f "$CFG/jarvis-server.pem"; fi
  ( umask 077; J_URL="$URL" J_PW="$PW" J_FP="$FP" python3 -c '
import json, os, sys
c = {"url": os.environ["J_URL"], "password": os.environ["J_PW"]}
if os.environ["J_FP"]: c["fingerprint"] = os.environ["J_FP"]
open(sys.argv[1], "w").write(json.dumps(c, indent=2))' "$REMOTE" )
  chmod 600 "$REMOTE"
fi
mkdir -p "$HOME/.local/share/applications" "$HOME/.local/share/icons"
cp "$HUD/assets/icon-512.png" "$HOME/.local/share/icons/jarvis.png" 2>/dev/null
desktop() {
  cat > "$1" <<EOF
[Desktop Entry]
Type=Application
Name=Jarvis HUD
Comment=Jarvis - dein zweites Gehirn
Exec=$LAUNCH/start-jarvis.sh
Icon=$HOME/.local/share/icons/jarvis.png
Terminal=false
Categories=Utility;
StartupWMClass=jarvis-hud
EOF
  chmod +x "$1"
}
desktop "$HOME/.local/share/applications/jarvis.desktop"; info 'Angelegt: Anwendungsmenue "Jarvis HUD"'
DESK="$(xdg-user-dir DESKTOP 2>/dev/null || echo "$HOME/Desktop")"
if [ -d "$DESK" ]; then
  desktop "$DESK/jarvis.desktop"
  command -v gio >/dev/null && gio set "$DESK/jarvis.desktop" metadata::trusted true 2>/dev/null
  info 'Angelegt: Desktop "Jarvis HUD"'
fi
if [ "$AUTOSTART" = 1 ]; then
  mkdir -p "$HOME/.config/autostart"; desktop "$HOME/.config/autostart/jarvis.desktop"; info 'Angelegt: Autostart'
fi
command -v update-desktop-database >/dev/null && update-desktop-database "$HOME/.local/share/applications" 2>/dev/null

# ------------------------------------------------------------------ 7) Start
step 'Fertig'
log "Installiert (Stand $SHA)"
echo
echo -e "   ${G}Jarvis ist installiert.${N}"
info 'Starten: "Jarvis HUD" im Anwendungsmenue oder auf dem Desktop.'
info 'Beim ersten Start fragt der Browser nach dem Mikrofon - erlauben.'
info 'Updates kommen danach automatisch.'
info "Entfernen: $LAUNCH/install-jarvis.sh --uninstall"
if [ "$NOSTART" != 1 ] && [ -n "${DISPLAY:-}${WAYLAND_DISPLAY:-}" ]; then
  setsid "$LAUNCH/start-jarvis.sh" >/dev/null 2>&1 < /dev/null &
  info 'Jarvis startet ...'
fi
exit 0
