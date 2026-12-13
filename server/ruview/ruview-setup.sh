#!/usr/bin/env bash
# Jarvis WLAN-Sensor: richtet RuView (github.com/ruvnet/RuView, MIT) als Docker-Container auf dem Server ein.
# RuView macht aus WLAN-Funkwellen (CSI von ESP32-S3-Knoten) Anwesenheit, Personenzahl, Bewegung, Atmung/Puls und Stuerze.
# Einmalig als root ausfuehren (SSH oder Konsole des Hosters):
#   curl -fsSL https://raw.githubusercontent.com/Kirakodo/Jarvis_AMP/main/server/ruview/ruview-setup.sh | bash
# Nochmal ausfuehren ist harmlos (aktualisiert nur den Umschalter, Token und Aufnahmen bleiben).
# Danach startet/stoppt Jarvis RuView selbst (HUD: WLAN-Sensor > Einrichten, oder per Sprache "Starte den WLAN-Sensor"),
# ueber den hier installierten Umschalter /usr/local/sbin/jarvis-ruview-ctl (systemd, wartet auf Auftraege in
# <Jarvis-Daten>/ctl/ruview/req-*). Ohne ESP32-Knoten laeuft RuView im Demo-Modus (simulierte Daten).
# Die Weboberflaeche/API von RuView ist NUR intern erreichbar (localhost + Docker-Netz). Nur im Modus esp32 wird
# UDP 5005 nach aussen geoeffnet, und RuView nimmt dort nur Pakete von den erlaubten Adressen (Heimnetz-IP) an.
set -euo pipefail
DATA=/var/lib/jarvis-ruview
PORT=47300

[[ $EUID -eq 0 ]] || { echo "Bitte als root ausfuehren (z. B. mit sudo)."; exit 1; }
command -v docker >/dev/null || { echo "Docker fehlt. Bitte zuerst Docker installieren."; exit 1; }

# Auftragsordner in den Jarvis-Daten (data/ctl/ruview). Laeuft Jarvis in einem Container (AMP "Container verwenden"),
# wird der Pfad im Container ueber docker inspect auf den Server-Pfad umgerechnet (wie bei den Windows-PCs).
hud_pid() { pgrep -f 'python[0-9.]* .*hud_server\.py' | head -1 || true; }
hud_ctl() {  # $1 = Name des Auftragsordners, gibt den Server-Pfad aus
  local pid cwd hud data inner cid d s dst="" src=""
  pid="$(hud_pid)"; [[ -n $pid ]] || return 1
  cwd="$(readlink "/proc/$pid/cwd")"
  data="$(tr '\0' '\n' < "/proc/$pid/environ" | sed -n 's/^JARVIS_DATA_DIR=//p' | head -1)"
  if [[ -z $data ]]; then
    hud="$(tr '\0' '\n' < "/proc/$pid/cmdline" | grep -m1 'hud_server\.py$' || true)"
    [[ $hud == /* ]] || hud="$cwd/$hud"
    data="$(dirname "$hud")/data"
  fi
  [[ $data == /* ]] || data="$cwd/$data"
  inner="$(realpath -m "$data/ctl/$1")"
  cid="$(grep -oE '[0-9a-f]{64}' "/proc/$pid/cgroup" | head -1 || true)"
  if [[ -n $cid ]] && docker inspect "$cid" >/dev/null 2>&1; then
    while IFS='|' read -r d s; do
      [[ -n $d && ( $inner == "$d" || $inner == "$d"/* ) && ${#d} -gt ${#dst} ]] && { dst=$d; src=$s; }
    done < <(docker inspect -f '{{range .Mounts}}{{.Destination}}|{{.Source}}{{"\n"}}{{end}}' "$cid")
    [[ -n $dst ]] || return 2
    realpath -m "$src/${inner#"$dst"}"
  else
    echo "$inner"
  fi
}

echo "[1/4] Jarvis finden, Ordner und Rechte"
PID="$(hud_pid)"
if [[ -z $PID ]]; then
  echo "FEHLER: Jarvis laeuft gerade nicht. Bitte in AMP die Jarvis-Instanz starten, 1 Minute warten und das Skript erneut ausfuehren."
  exit 1
fi
CTL="$(hud_ctl ruview)" || { echo "FEHLER: Den Datenordner von Jarvis im Container nicht gefunden (docker inspect)."; exit 1; }
JG="$(awk '/^Gid:/{print $2}' "/proc/$PID/status")"
mkdir -p "$CTL" "$DATA/data"
chmod 755 "$(dirname "$CTL")"
if [[ -L $CTL || "$(realpath "$CTL")" != "$CTL" ]]; then echo "FEHLER: $CTL ist ein Verweis. Bitte pruefen und loeschen."; exit 1; fi
chown root:"$JG" "$CTL"; chmod 2770 "$CTL"; chmod 700 "$DATA"
printf 'CTL=%q\n' "$CTL" > /etc/jarvis-ruview.conf; chmod 644 /etc/jarvis-ruview.conf
echo "  Auftragsordner: $CTL"

echo "[2/4] Zugangs-Token"
[[ -s $DATA/token ]] || head -c 32 /dev/urandom | od -An -tx1 | tr -d ' \n' > "$DATA/token"
chmod 600 "$DATA/token"
echo "  ok (nur Jarvis kann es lesen)"

echo "[3/4] Umschalter einrichten"
cat > /usr/local/sbin/jarvis-ruview-ctl <<'JARVIS_CTL_SCRIPT'
#!/usr/bin/env bash
# Jarvis RuView-Umschalter (installiert von ruview-setup.sh).
#   jarvis-ruview-ctl            Status neu schreiben
#   jarvis-ruview-ctl request    Auftraege von Jarvis aus $CTL/req-* pruefen und ausfuehren
# Auftrag (key=value): action=start|stop|update|host, modus=demo|esp32, erlaubt=<IP oder Netz, Komma-getrennt>
#   jarvis-ruview-ctl follow     (Timer, alle 30 s) RuView folgt der AMP-Instanz: Jarvis schreibt alle 20 s $CTL/alive.
#                                Herzschlag frisch = AMP laeuft: RuView starten (wenn gewuenscht). Aelter als 90 s = stoppen.
set -uo pipefail
CTL=/var/lib/jarvis-ruview-ctl; DATA=/var/lib/jarvis-ruview; PORT=47300
[[ -r /etc/jarvis-ruview.conf ]] && . /etc/jarvis-ruview.conf
if [[ ! -d $CTL || -L $CTL || "$(stat -c %u "$CTL")" != 0 || "$(realpath "$CTL")" != "$CTL" ]]; then
  echo "Auftragsordner $CTL fehlt oder ist nicht sicher. Bitte ruview-setup.sh erneut ausfuehren." >&2; exit 1
fi
IMG="${JARVIS_RUVIEW_IMAGE:-ruvnet/wifi-densepose:latest}"
NAME=jarvis-ruview

put() {  # put NAME MODUS [GRUPPE] < Inhalt  (immer neue Datei und umbenennen: root folgt nie einem Verweis)
  local t; t="$(mktemp "$CTL/.w.XXXXXX")" || return 1
  cat > "$t"; chmod "$2" "$t"; [[ -n ${3:-} ]] && chgrp "$3" "$t"
  mv -f "$t" "$CTL/$1"
}
load() { MODUS=demo; ERLAUBT=""; WANTED=1; [[ -f $DATA/settings.env ]] && source "$DATA/settings.env"; }
save() { printf 'MODUS=%q\nERLAUBT=%q\nWANTED=%q\n' "$MODUS" "$ERLAUBT" "$WANTED" > "$DATA/settings.env"; }
running() { [[ "$(docker inspect -f '{{.State.Running}}' "$NAME" 2>/dev/null)" == true ]]; }
gateway() { local gw; gw="$(docker network inspect bridge -f '{{range .IPAM.Config}}{{.Gateway}}{{end}}' 2>/dev/null)"; echo "${gw:-172.17.0.1}"; }
status() {  # status <state> <meldung>
  local run=nein ver udp=zu
  running && run=ja
  load
  [[ $MODUS == esp32 && $run == ja ]] && udp="5005/udp offen fuer ${ERLAUBT:-niemand}"
  ver="$(docker image inspect -f '{{index .Config.Labels "org.opencontainers.image.version"}}' "$IMG" 2>/dev/null || true)"
  printf 'state=%s\nmsg=%s\nlaeuft=%s\nmodus=%s\nerlaubt=%s\nudp=%s\ngw=%s\nversion=%s\nt=%s\n' "$1" "$2" "$run" "$MODUS" "$ERLAUBT" \
    "$udp" "$(gateway)" "${ver:-}" "$(date +%s)" | put status 644
  echo "  RuView: $2"
}
host_info() {
  printf 'cpus=%s\nram_gb=%s\nt=%s\n' "$(nproc)" "$(awk '/MemTotal/{printf "%d", $2/1048576}' /proc/meminfo)" "$(date +%s)" | put host 644
  put token 640 "$(stat -c %g "$CTL")" < "$DATA/token"
}
# Firewall auf dem Server fuer UDP 5005 oeffnen (nur fuer die erlaubten Adressen), falls ufw oder firewalld aktiv ist.
# Docker-Ports gehen meist schon an der Firewall vorbei; eine Firewall beim Hoster (Web-Oberflaeche) kann das Skript nicht aendern.
open_fw() {
  local ip
  if command -v ufw >/dev/null 2>&1 && ufw status 2>/dev/null | grep -q "Status: active"; then
    for ip in ${ERLAUBT//,/ }; do ufw allow proto udp from "$ip" to any port 5005 comment jarvis-ruview >/dev/null 2>&1 || true; done
  fi
  if command -v firewall-cmd >/dev/null 2>&1 && firewall-cmd --state >/dev/null 2>&1; then
    firewall-cmd --add-port=5005/udp >/dev/null 2>&1 || true
    firewall-cmd --permanent --add-port=5005/udp >/dev/null 2>&1 || true
  fi
}
run_rv() {
  local gw src args=()
  load; gw="$(gateway)"
  status working "Lade RuView (Container, etwa 170 MB) ..."
  # Neues Abbild holen; geht das nicht (Docker Hub voll, offline), das vorhandene nehmen
  docker pull -q "$IMG" >/dev/null 2>&1 || docker image inspect "$IMG" >/dev/null 2>&1 \
    || { status error "Container-Abbild $IMG konnte nicht geladen werden"; return 1; }
  docker rm -f "$NAME" >/dev/null 2>&1 || true
  # Weboberflaeche/API nur intern (localhost + Docker-Netz), NICHT aus dem Internet.
  args+=(-p "127.0.0.1:$PORT:3000" -p "$gw:$PORT:3000")
  if [[ $MODUS == esp32 ]]; then
    [[ -n $ERLAUBT ]] || { status error "Modus esp32 braucht erlaubte Adressen (oeffentliche IP des Heimnetzes)"; return 1; }
    src=esp32; args+=(-p "5005:5005/udp" -e "RUVIEW_UDP_ALLOW=$ERLAUBT")
  else
    src=simulated
  fi
  docker run -d --name "$NAME" --restart no --memory 1g \
    -e RUVIEW_API_TOKEN="$(cat "$DATA/token")" -e CSI_SOURCE="$src" -e SENSING_ALLOWED_HOSTS="$NAME,$NAME:3000" \
    -v "$DATA/data:/app/data" "${args[@]}" "$IMG" >/dev/null || { status error "RuView startet nicht (docker logs $NAME)"; return 1; }
  # AMP-Instanzen in eigenen Docker-Netzen: Container dazuhaengen (Adresse jarvis-ruview)
  local c net
  for c in $(docker ps --format '{{.Names}}' | grep -iE '^AMP' || true); do
    for net in $(docker inspect "$c" -f '{{range $k, $v := .NetworkSettings.Networks}}{{$k}} {{end}}'); do
      [[ "$net" == bridge || "$net" == host || "$net" == none ]] && continue
      docker network connect --alias "$NAME" "$net" "$NAME" 2>/dev/null || true
    done
  done
  [[ $MODUS == esp32 ]] && open_fw
  sleep 3
  if running; then status running "Laeuft ($([[ $MODUS == esp32 ]] && echo "echte ESP32-Knoten" || echo "Demo-Modus, simulierte Daten"))"
  else status error "RuView ist gleich wieder ausgegangen (docker logs $NAME)"; return 1; fi
}
do_request() {
  local f=$1 REQ A v
  [[ -f $f && ! -L $f ]] || { rm -f "$f"; return 1; }
  REQ="$(head -c 2000 "$f")"; rm -f "$f"
  get() { grep -E "^$1=" <<<"$REQ" | tail -1 | cut -d= -f2- | tr -cd "$2"; }
  A="$(get action 'a-z')"
  load
  case "$A" in
    host) return 0 ;;
    start)
      v="$(get modus 'a-z0-9')"; [[ $v == demo || $v == esp32 ]] && MODUS=$v
      v="$(get erlaubt '0-9a-fA-F:.,/')"; [[ -n $v ]] && ERLAUBT=$v
      WANTED=1; save; run_rv ;;
    stop) WANTED=0; save; docker stop -t 20 "$NAME" >/dev/null 2>&1; status stopped "Aus" ;;
    update) WANTED=1; save; run_rv ;;
    *) echo "  unbekannte Aktion: $A"; return 1 ;;
  esac
}
follow() {
  [[ -f $CTL/alive && ! -L $CTL/alive ]] || return 0
  local age; age=$(( $(date +%s) - $(stat -c %Y "$CTL/alive") ))
  load
  if (( age > 90 )); then
    running && { docker stop -t 20 "$NAME" >/dev/null 2>&1; status stopped "Aus (AMP-Instanz gestoppt)"; }
    return 0
  fi
  local ver; ver="$(head -c 100 "$CTL/alive" | tr -cd 'A-Za-z0-9._ -')"
  if [[ -n $ver && "$ver" != "$(cat "$DATA/.version" 2>/dev/null)" ]]; then   # AMP-Update: neues RuView-Abbild holen
    echo "$ver" > "$DATA/.version"
    [[ $WANTED == 1 ]] && { run_rv; return 0; }
  fi
  if [[ $WANTED == 1 ]] && ! running; then
    if docker start "$NAME" >/dev/null 2>&1; then status running "Laeuft (mit AMP gestartet)"; else run_rv; fi
  fi
}
exec 9>/run/jarvis-ruview-ctl.lock
host_info
if [[ "${1:-}" == follow ]]; then flock -n 9 || exit 0; follow; exit 0; fi
flock 9
if [[ "${1:-}" == request ]]; then
  for i in 1 2 3; do
    shopt -s nullglob; reqs=("$CTL"/req-*); shopt -u nullglob
    (( ${#reqs[@]} )) || break
    for f in "${reqs[@]}"; do do_request "$f" || true; done
  done
  exit 0
fi
if running; then status running "Laeuft"; else status stopped "Aus"; fi
JARVIS_CTL_SCRIPT
chmod 755 /usr/local/sbin/jarvis-ruview-ctl
cat > /etc/systemd/system/jarvis-ruview-ctl.path <<JARVIS_UNIT
[Unit]
Description=Jarvis RuView-Umschalter (wartet auf Auftraege)
[Path]
PathExistsGlob=$CTL/req-*
Unit=jarvis-ruview-ctl.service
[Install]
WantedBy=multi-user.target
JARVIS_UNIT
cat > /etc/systemd/system/jarvis-ruview-ctl.service <<'JARVIS_UNIT'
[Unit]
Description=Jarvis RuView-Umschalter
After=docker.service
[Service]
Type=oneshot
ExecStart=/usr/local/sbin/jarvis-ruview-ctl request
TimeoutStartSec=900
JARVIS_UNIT
cat > /etc/systemd/system/jarvis-ruview-follow.service <<'JARVIS_UNIT'
[Unit]
Description=Jarvis RuView folgt der AMP-Instanz
After=docker.service
[Service]
Type=oneshot
ExecStart=/usr/local/sbin/jarvis-ruview-ctl follow
TimeoutStartSec=900
JARVIS_UNIT
cat > /etc/systemd/system/jarvis-ruview-follow.timer <<'JARVIS_UNIT'
[Unit]
Description=Jarvis RuView folgt der AMP-Instanz (alle 30 s)
[Timer]
OnBootSec=30
OnUnitActiveSec=30
AccuracySec=5
[Install]
WantedBy=timers.target
JARVIS_UNIT
systemctl daemon-reload >/dev/null 2>&1 || echo "  Hinweis: systemd nicht erreichbar (Umschalter laeuft dann nur, wenn dieses Skript laeuft)"
systemctl enable --now jarvis-ruview-ctl.path >/dev/null 2>&1 || echo "  Hinweis: systemd-Umschalter nicht aktiv (Starten im HUD geht dann nicht)"
systemctl enable --now jarvis-ruview-follow.timer >/dev/null 2>&1 || echo "  Hinweis: Timer nicht aktiv (RuView startet/stoppt dann nicht mit AMP)"
echo "  ok"

echo "[4/4] RuView starten (Demo-Modus, bis echte ESP32-Knoten da sind)"
if [[ ! -f $DATA/settings.env ]]; then
  printf 'MODUS=demo\nERLAUBT=\nWANTED=1\n' > "$DATA/settings.env"
fi
req="$(mktemp "$CTL/.r.XXXXXX")"; echo "action=update" > "$req"; mv -f "$req" "$CTL/req-setup-$(date +%s)"
/usr/local/sbin/jarvis-ruview-ctl request || true
echo
echo "Fertig. Im HUD: WLAN-Sensor (oder sag: \"Ist jemand im Raum?\")."
echo "Echte Werte brauchen ESP32-S3-Knoten mit RuView-Firmware (siehe Fenster WLAN-Sensor > Hilfe)."
