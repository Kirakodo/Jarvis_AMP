#!/usr/bin/env bash
# Jarvis Windows-PCs: richtet bis zu 5 simulierte Windows-PCs (dockur/windows, QEMU mit KVM) auf dem Server ein.
# Einmalig als root ausfuehren (SSH oder Konsole des Hosters):
#   curl -fsSL https://raw.githubusercontent.com/Kirakodo/Jarvis_AMP/main/server/windows/windows-setup.sh | bash
# Nochmal ausfuehren ist harmlos (aktualisiert nur den Umschalter, PCs und Daten bleiben).
# Danach legt Jarvis die PCs selbst an, startet/stoppt sie und stellt Version und Groesse um (HUD: Windows > Geraete),
# ueber den hier installierten Umschalter /usr/local/sbin/jarvis-windows-ctl (systemd, wartet auf Auftraege in
# <Jarvis-Daten>/ctl/windows/req-*). Windows selbst laedt der Container beim ersten Start direkt von Microsoft.
# Jarvis muss dabei laufen (AMP-Instanz gestartet): Das Skript sucht den Jarvis-Prozess und findet so den Auftragsordner,
# auch wenn AMP Jarvis in einem Container laufen laesst.
set -euo pipefail
LEGACY=/var/lib/jarvis-windows-ctl
DATA=/var/lib/jarvis-windows
RAW="${JARVIS_RAW:-https://raw.githubusercontent.com/Kirakodo/Jarvis_AMP/main/server/windows}"

[[ $EUID -eq 0 ]] || { echo "Bitte als root ausfuehren (z. B. mit sudo)."; exit 1; }
command -v docker >/dev/null || { echo "Docker fehlt. Bitte zuerst Docker installieren."; exit 1; }

# Auftragsordner in den Jarvis-Daten (data/ctl/windows). Laeuft Jarvis in einem Container (AMP "Container verwenden"),
# sieht es /var/lib des Servers nicht: Dann wird der Pfad im Container ueber docker inspect auf den Server-Pfad umgerechnet.
hud_pid() { pgrep -f 'python[0-9.]* .*hud_server\.py' | head -1 || true; }
hud_ctl() {  # $1 = windows|android, gibt den Server-Pfad aus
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

echo "[1/4] KVM pruefen"
if [[ ! -e /dev/kvm ]]; then
  modprobe kvm_intel 2>/dev/null || modprobe kvm_amd 2>/dev/null || true
fi
if [[ ! -e /dev/kvm ]]; then
  echo "FEHLER: /dev/kvm fehlt. Windows braucht Hardware-Virtualisierung (KVM)."
  echo "  CPU-Merkmale vmx/svm: $(grep -cE 'vmx|svm' /proc/cpuinfo || true) (0 = beim Hoster nicht freigegeben)"
  exit 1
fi
echo "  KVM ist da: $(ls -l /dev/kvm)"
echo "  CPU-Kerne: $(nproc), RAM: $(awk '/MemTotal/{printf "%d GB", $2/1048576}' /proc/meminfo), frei auf $(dirname "$DATA"): $(df -BG --output=avail "$(dirname "$DATA")" | tail -1 | tr -d ' ')"

echo "[2/4] Jarvis finden, Ordner und Rechte"
PID="$(hud_pid)"
if [[ -z $PID ]]; then
  echo "FEHLER: Jarvis laeuft gerade nicht. Bitte in AMP die Jarvis-Instanz starten, 1 Minute warten und das Skript erneut ausfuehren."
  exit 1
fi
CTL="$(hud_ctl windows)" || { echo "FEHLER: Den Datenordner von Jarvis im Container nicht gefunden (docker inspect)."; exit 1; }
# Jarvis darf nur Auftraege in $CTL ablegen; geprueft und ausgefuehrt wird als root. Rechte ueber die Zahl (UID/GID),
# denn im Container hat der Jarvis-Benutzer auf dem Server oft keinen Namen.
JU="$(awk '/^Uid:/{print $2}' "/proc/$PID/status")"; JG="$(awk '/^Gid:/{print $2}' "/proc/$PID/status")"
mkdir -p "$CTL" "$DATA" /usr/local/share/jarvis-windows
chmod 755 "$(dirname "$CTL")"
if [[ -L $CTL || "$(realpath "$CTL")" != "$CTL" ]]; then echo "FEHLER: $CTL ist ein Verweis. Bitte pruefen und loeschen."; exit 1; fi
if [[ -d $LEGACY && $LEGACY != "$CTL" ]]; then   # aeltere Einrichtung: Status und Schluessel mitnehmen
  cp -a "$LEGACY"/. "$CTL"/ 2>/dev/null || true; rm -f "$CTL"/req-*; rm -rf "$LEGACY"
fi
chown root:"$JG" "$CTL"; chmod 2770 "$CTL"; chmod 700 "$DATA"
find "$CTL" -maxdepth 1 -type f -exec chgrp "$JG" {} +   # Schluessel muss Jarvis lesen koennen
printf 'CTL=%q\n' "$CTL" > /etc/jarvis-windows.conf; chmod 644 /etc/jarvis-windows.conf
echo "  Jarvis: Prozess $PID, Benutzer $JU, Gruppe $JG$(grep -qE '[0-9a-f]{64}' "/proc/$PID/cgroup" && echo ', laeuft im Container')"
echo "  Auftragsordner: $CTL"

echo "[3/4] Jarvis-Agent fuer Windows laden"
for f in agent.ps1 install.bat; do
  if curl -fsSL "$RAW/$f" -o "/usr/local/share/jarvis-windows/$f.tmp"; then
    mv -f "/usr/local/share/jarvis-windows/$f.tmp" "/usr/local/share/jarvis-windows/$f"
  else
    rm -f "/usr/local/share/jarvis-windows/$f.tmp"
    [[ -s /usr/local/share/jarvis-windows/$f ]] || { echo "FEHLER: $f konnte nicht geladen werden ($RAW/$f)."; exit 1; }
  fi
done
echo "  ok"

echo "[4/4] Umschalter einrichten"
cat > /usr/local/sbin/jarvis-windows-ctl <<'JARVIS_CTL_SCRIPT'
#!/usr/bin/env bash
# Jarvis Windows-Umschalter (installiert von windows-setup.sh).
#   jarvis-windows-ctl            Host-Daten und Status aller PCs neu schreiben
#   jarvis-windows-ctl request    Auftraege von Jarvis aus /var/lib/jarvis-windows-ctl/req-* pruefen und ausfuehren
# Auftrag (key=value): action=create|start|stop|restart|reset|delete|host, pc=1..5, version, ram (GB), cpus, disk (GB),
# width, height, lang (German|English). create = anlegen oder Einstellungen uebernehmen (Daten bleiben).
#   jarvis-windows-ctl follow     (Timer, alle 30 s) PCs folgen der AMP-Instanz: Jarvis schreibt alle 20 s $CTL/alive (Inhalt = Version).
#                                 Herzschlag frisch = AMP laeuft: gewuenschte PCs starten, bei neuer Version aktualisieren.
#                                 Aelter als 90 s (Stopp, Kill, Update) = alle PCs herunterfahren. Von Hand Ausgeschaltetes bleibt aus.
set -uo pipefail
CTL=/var/lib/jarvis-windows-ctl; DATA=/var/lib/jarvis-windows; SHARE=/usr/local/share/jarvis-windows
[[ -r /etc/jarvis-windows.conf ]] && . /etc/jarvis-windows.conf   # Auftragsordner in den Jarvis-Daten (vom Einrichtungs-Skript)
# Der Ordner gehoert root (Jarvis darf nur hineinschreiben). Ist er ein Verweis oder gehoert jemand anderem: nichts tun.
if [[ ! -d $CTL || -L $CTL || "$(stat -c %u "$CTL")" != 0 || "$(realpath "$CTL")" != "$CTL" ]]; then
  echo "Auftragsordner $CTL fehlt oder ist nicht sicher. Bitte windows-setup.sh erneut ausfuehren." >&2; exit 1
fi
RAW="${JARVIS_RAW:-https://raw.githubusercontent.com/Kirakodo/Jarvis_AMP/main/server/windows}"
IMG="${JARVIS_WINDOWS_IMAGE:-dockurr/windows}"
VERSIONS=" 11e 11l 10e 10l 8e 2025 2022 2019 2016 2012 reactos 11p 10p tiny11 tiny10 7u vu xp 2k 2008 2003 "

# Schreiben in den Auftragsordner (Jarvis darf dort Dateien anlegen): immer neue Datei (mktemp) und umbenennen,
# so folgt root nie einem Verweis, den jemand dort abgelegt hat.
put() {  # put NAME MODUS [GRUPPE] < Inhalt
  local t; t="$(mktemp "$CTL/.w.XXXXXX")" || return 1
  cat > "$t"; chmod "$2" "$t"; [[ -n ${3:-} ]] && chgrp "$3" "$t"
  mv -f "$t" "$CTL/$1"
}
host_info() {
  local kvm=nein; [[ -c /dev/kvm ]] && kvm=ja
  printf 'kvm=%s\nvirt=%s\ncpus=%s\nram_gb=%s\nram_frei_gb=%s\ndisk_frei_gb=%s\nt=%s\n' "$kvm" \
    "$(grep -cE 'vmx|svm' /proc/cpuinfo || true)" "$(nproc)" \
    "$(awk '/MemTotal/{printf "%d", $2/1048576}' /proc/meminfo)" "$(awk '/MemAvailable/{printf "%d", $2/1048576}' /proc/meminfo)" \
    "$(df -BG --output=avail "$DATA" | tail -1 | tr -dc 0-9)" "$(date +%s)" | put host 644
}
load() {  # Einstellungen von PC $1 laden (Standard: Windows 11 Enterprise, 2 Kerne, 4 GB, 64 GB, 1280x720)
  VERSION=11e; RAM=4; CPUS=2; DISK=64; WIDTH=1280; HEIGHT=720; LANG_W=German
  [[ -f $DATA/pc$1/settings.env ]] && source "$DATA/pc$1/settings.env"
}
save() {
  mkdir -p "$DATA/pc$1"
  printf 'VERSION=%s\nRAM=%s\nCPUS=%s\nDISK=%s\nWIDTH=%s\nHEIGHT=%s\nLANG_W=%s\n' "$VERSION" "$RAM" "$CPUS" "$DISK" "$WIDTH" "$HEIGHT" "$LANG_W" > "$DATA/pc$1/settings.env"
}
status() {  # status <pc> <state> <meldung>
  local n=$1 run=nein
  [[ "$(docker inspect -f '{{.State.Running}}' "jarvis-win$n" 2>/dev/null)" == true ]] && run=ja
  if [[ ! -d $DATA/pc$n ]]; then rm -f "$CTL/pc$n.status" "$CTL/pc$n.token" "$CTL/pc$n.pass"; echo "  PC $n: $3"; return; fi
  load "$n"
  printf 'state=%s\nmsg=%s\nlaeuft=%s\nversion=%s\nram=%s\ncpus=%s\ndisk=%s\nwidth=%s\nheight=%s\nlang=%s\nt=%s\n' "$2" "$3" "$run" \
    "$VERSION" "$RAM" "$CPUS" "$DISK" "$WIDTH" "$HEIGHT" "$LANG_W" "$(date +%s)" | put "pc$n.status" 644
  echo "  PC $n: $3"
}
ok_num() { [[ "$1" =~ ^[0-9]+$ ]] && (( $1 >= $2 && $1 <= $3 )); }
want() { [[ -d $DATA/pc$1 ]] && echo "$2" > "$DATA/pc$1/wanted"; }   # Wunschzustand: 1 = soll mit AMP laufen
running() { [[ "$(docker inspect -f '{{.State.Running}}' "jarvis-win$1" 2>/dev/null)" == true ]]; }
secret() {  # Schluessel fuer den Agenten und Windows-Passwort (fuer Remote Desktop), Gruppe darf lesen
  local n=$1 g; g="$(stat -c %g "$CTL")"
  [[ -s $DATA/pc$n/token ]] || head -c 24 /dev/urandom | od -An -tx1 | tr -d ' \n' > "$DATA/pc$n/token"
  [[ -s $DATA/pc$n/password ]] || head -c 9 /dev/urandom | base64 | tr -dc 'A-Za-z0-9' | head -c 12 > "$DATA/pc$n/password"
  put "pc$n.token" 640 "$g" < "$DATA/pc$n/token"
  put "pc$n.pass" 640 "$g" < "$DATA/pc$n/password"
  mkdir -p "$DATA/pc$n/oem" "$DATA/pc$n/shared"
  cp -f "$SHARE/agent.ps1" "$SHARE/install.bat" "$DATA/pc$n/oem/"
  cp -f "$DATA/pc$n/token" "$DATA/pc$n/oem/token.txt"
}
run_pc() {
  local n=$1 gw data
  gw="$(docker network inspect bridge -f '{{range .IPAM.Config}}{{.Gateway}}{{end}}' 2>/dev/null)"; gw="${gw:-172.17.0.1}"
  data="$DATA/pc$n/$VERSION"   # jede Version hat eigene Festplatte; beim Zurueckwechseln ist alles wieder da
  mkdir -p "$data"
  secret "$n"
  status "$n" working "Lade das Windows-Programm (Container) ..."
  docker pull -q "$IMG" >/dev/null || { status "$n" error "Container-Abbild $IMG konnte nicht geladen werden"; return 1; }
  docker rm -f "jarvis-win$n" >/dev/null 2>&1 || true
  # Bildschirm (VNC), Web-Ansicht und Agent nur intern erreichbar (localhost + Docker-Netz), NICHT aus dem Internet.
  local ports=() p
  for p in "$((45800 + n)):8006" "$((45900 + n)):5900" "$((45870 + n)):8770" "$((45930 + n)):3389"; do
    ports+=(-p "127.0.0.1:$p" -p "$gw:$p")
  done
  local DV=$VERSION; case $VERSION in 11p|10p) DV=${VERSION%p} ;; esac   # Pro-Ausgaben heissen bei dockur "11"/"10"
  docker run -d --name "jarvis-win$n" --restart no --stop-timeout 120 \
    --device /dev/kvm --device /dev/net/tun --cap-add NET_ADMIN "${ports[@]}" \
    -e VERSION="$DV" -e RAM_SIZE="${RAM}G" -e CPU_CORES="$CPUS" -e DISK_SIZE="${DISK}G" \
    -e WIDTH="$WIDTH" -e HEIGHT="$HEIGHT" -e LANGUAGE="$LANG_W" -e REGION=de-DE -e KEYBOARD=de-DE \
    -e USERNAME=Jarvis -e PASSWORD="$(cat "$DATA/pc$n/password")" -e HOST="JARVIS-PC$n" -e USER_PORTS=8770 \
    -v "$data:/storage" -v "$DATA/pc$n/oem:/oem" -v "$DATA/pc$n/shared:/shared" \
    "$IMG" >/dev/null || { status "$n" error "Container startet nicht (docker logs jarvis-win$n)"; return 1; }
  # AMP-Instanzen in eigenen Docker-Netzen: Container dazuhaengen (Adresse jarvis-winN)
  local c net
  for c in $(docker ps --format '{{.Names}}' | grep -iE '^AMP' || true); do
    for net in $(docker inspect "$c" -f '{{range $k, $v := .NetworkSettings.Networks}}{{$k}} {{end}}'); do
      [[ "$net" == bridge || "$net" == host || "$net" == none ]] && continue
      docker network connect "$net" "jarvis-win$n" 2>/dev/null || true
    done
  done
  if [[ -f $data/windows.boot || -f $data/data.img || -n "$(ls "$data"/*.img 2>/dev/null)" ]]; then
    status "$n" running "Windows startet ($VERSION)"
  else
    status "$n" installing "Windows wird geladen und installiert ($VERSION, beim ersten Mal 20 bis 40 Minuten)"
  fi
}
ram_ok() {  # passt PC $1 mit $RAM GB noch in den Speicher? (2 GB bleiben fuer Jarvis und AMP)
  local n=$1 want=$RAM used=0 i total
  total="$(awk '/MemTotal/{printf "%d", $2/1048576}' /proc/meminfo)"
  for i in 1 2 3 4 5; do
    [[ $i == "$n" ]] && continue
    [[ "$(docker inspect -f '{{.State.Running}}' "jarvis-win$i" 2>/dev/null)" == true ]] || continue
    ( load "$i"; echo "$RAM" ) > /tmp/.jw.$$ ; used=$(( used + $(cat /tmp/.jw.$$) )); rm -f /tmp/.jw.$$
  done
  (( used + want + 2 <= total )) || { echo "Zu wenig RAM: andere PCs nutzen $used GB, dieser braucht $want GB, Server hat $total GB"; return 1; }
}
do_request() {
  local f=$1 REQ A N
  [[ -f $f && ! -L $f ]] || { rm -f "$f"; return 1; }
  REQ="$(head -c 2000 "$f")"; rm -f "$f"
  get() { grep -E "^$1=" <<<"$REQ" | tail -1 | cut -d= -f2- | tr -cd 'A-Za-z0-9.'; }
  A="$(get action)"; N="$(get pc)"
  [[ "$A" == host ]] && { host_info; return 0; }
  ok_num "$N" 1 5 || { echo "  ungueltiger PC: $N"; return 1; }
  case "$A" in
    create)
      load "$N"; local OLD_DISK=$DISK v
      v="$(get version)"; [[ -n $v ]] && VERSION=$v
      v="$(get ram)"; [[ -n $v ]] && RAM=$v
      v="$(get cpus)"; [[ -n $v ]] && CPUS=$v
      v="$(get disk)"; [[ -n $v ]] && DISK=$v
      v="$(get width)"; [[ -n $v ]] && WIDTH=$v
      v="$(get height)"; [[ -n $v ]] && HEIGHT=$v
      v="$(get lang)"; [[ -n $v ]] && LANG_W=$v
      [[ "$VERSIONS" == *" $VERSION "* ]] || { status "$N" error "Ungueltige Windows-Version: $VERSION"; return 1; }
      if ! ok_num "$RAM" 1 256 || ! ok_num "$CPUS" 1 "$(nproc)" || ! ok_num "$DISK" 16 4096 || ! ok_num "$WIDTH" 640 3840 || ! ok_num "$HEIGHT" 480 2160; then
        status "$N" error "Ungueltige Groesse (RAM 1-256 GB, Kerne 1-$(nproc), Platte 16-4096 GB, Bild 640x480-3840x2160)"; return 1; fi
      [[ "$LANG_W" == German || "$LANG_W" == English ]] || LANG_W=German
      # Kleinere Platte geht nur mit neuer Installation (Windows-Platten lassen sich nicht verkleinern): Daten dieser Version weg
      if [[ -d $DATA/pc$N/$VERSION ]] && (( DISK < OLD_DISK )); then
        if [[ "$(get neu)" == 1 ]]; then docker rm -f "jarvis-win$N" >/dev/null 2>&1; rm -rf "${DATA:?}/pc$N/$VERSION"
        else status "$N" error "Kleinere Platte ($DISK statt $OLD_DISK GB) geht nur mit Neuinstallation"; return 1; fi
      fi
      local msg; if ! msg="$(ram_ok "$N")"; then status "$N" error "$msg"; return 1; fi
      save "$N"; want "$N" 1; run_pc "$N" ;;
    start)   [[ -d $DATA/pc$N ]] || return 1; want "$N" 1; load "$N"; local msg; if ! msg="$(ram_ok "$N")"; then status "$N" error "$msg"; return 1; fi
             if docker start "jarvis-win$N" >/dev/null 2>&1; then status "$N" running "Windows startet"; else run_pc "$N"; fi ;;
    stop)    want "$N" 0; status "$N" working "Windows faehrt herunter ..."; docker stop -t 120 "jarvis-win$N" >/dev/null 2>&1; status "$N" stopped "Ausgeschaltet" ;;
    restart) want "$N" 1; status "$N" working "Windows startet neu ..."; docker restart -t 120 "jarvis-win$N" >/dev/null 2>&1 || { load "$N"; run_pc "$N"; return; }; status "$N" running "Windows startet" ;;
    reset)   # Zuruecksetzen = ALLES dieses PCs loeschen (alle Windows-Versionen, geteilter Ordner), Einstellungen bleiben
             load "$N"; status "$N" working "Loesche alle Daten und setze Windows neu auf ..."; docker rm -f "jarvis-win$N" >/dev/null 2>&1
             find "${DATA:?}/pc$N" -mindepth 1 -maxdepth 1 ! -name settings.env -exec rm -rf {} +; want "$N" 1; run_pc "$N" ;;
    delete)  docker rm -f "jarvis-win$N" >/dev/null 2>&1; rm -rf "${DATA:?}/pc$N"; status "$N" deleted "Geloescht" ;;
    *) echo "  unbekannte Aktion: $A"; return 1 ;;
  esac
}
follow() {
  [[ -f $CTL/alive && ! -L $CTL/alive ]] || return 0          # Jarvis hat noch nie einen Herzschlag geschrieben (altes HUD): nichts tun
  local age ver i
  age=$(( $(date +%s) - $(stat -c %Y "$CTL/alive") ))
  if (( age > 90 )); then                  # AMP gestoppt, gekillt oder im Update: alle PCs herunterfahren (parallel)
    for i in 1 2 3 4 5; do
      running "$i" || continue
      ( status "$i" working "AMP ist aus: Windows faehrt herunter ..." >/dev/null; docker stop -t 120 "jarvis-win$i" >/dev/null 2>&1
        status "$i" stopped "Aus (AMP-Instanz gestoppt)" ) &
    done
    wait; return 0
  fi
  ver="$(head -c 100 "$CTL/alive" | tr -cd 'A-Za-z0-9._ -')"
  if [[ -n $ver && "$ver" != "$(cat "$DATA/.version" 2>/dev/null)" ]]; then   # AMP-Update: Programm und Agent erneuern
    echo "  Update auf $ver"
    local old_img new_img
    old_img="$(docker image inspect -f '{{.Id}}' "$IMG" 2>/dev/null)"
    docker pull -q "$IMG" >/dev/null 2>&1 || true
    new_img="$(docker image inspect -f '{{.Id}}' "$IMG" 2>/dev/null)"
    curl -fsSL "$RAW/agent.ps1" -o "$SHARE/agent.ps1.tmp" 2>/dev/null && mv -f "$SHARE/agent.ps1.tmp" "$SHARE/agent.ps1" || rm -f "$SHARE/agent.ps1.tmp"
    curl -fsSL "$RAW/install.bat" -o "$SHARE/install.bat.tmp" 2>/dev/null && mv -f "$SHARE/install.bat.tmp" "$SHARE/install.bat" || rm -f "$SHARE/install.bat.tmp"
    for i in 1 2 3 4 5; do
      [[ -d $DATA/pc$i/oem ]] && cp -f "$SHARE/agent.ps1" "$SHARE/install.bat" "$DATA/pc$i/oem/"
      # Neues Container-Abbild: Container neu anlegen (Windows und Daten bleiben auf der Platte)
      if [[ -n $new_img && "$old_img" != "$new_img" ]] && docker inspect "jarvis-win$i" >/dev/null 2>&1; then
        docker stop -t 120 "jarvis-win$i" >/dev/null 2>&1; docker rm -f "jarvis-win$i" >/dev/null 2>&1
        [[ "$(cat "$DATA/pc$i/wanted" 2>/dev/null)" == 1 ]] && { load "$i"; run_pc "$i"; }
      fi
    done
    echo "$ver" > "$DATA/.version"
  fi
  for i in 1 2 3 4 5; do                   # AMP laeuft: gewuenschte PCs starten
    [[ -d $DATA/pc$i && "$(cat "$DATA/pc$i/wanted" 2>/dev/null || echo 1)" == 1 ]] || continue
    running "$i" && continue
    load "$i"
    if docker start "jarvis-win$i" >/dev/null 2>&1; then status "$i" running "Windows startet (mit AMP)"; else run_pc "$i"; fi
  done
}
exec 9>/run/jarvis-windows-ctl.lock
host_info
if [[ "${1:-}" == follow ]]; then
  flock -n 9 || exit 0                     # gerade laeuft ein Auftrag: beim naechsten Mal
  follow; host_info; exit 0
fi
flock 9
if [[ "${1:-}" == request ]]; then
  for i in 1 2 3; do  # Auftraege, die waehrend der Arbeit dazukommen, auch noch erledigen
    shopt -s nullglob; reqs=("$CTL"/req-*); shopt -u nullglob
    (( ${#reqs[@]} )) || break
    for f in "${reqs[@]}"; do do_request "$f" || true; done
  done
  host_info
  exit 0
fi
for i in 1 2 3 4 5; do
  [[ -d $DATA/pc$i ]] || continue
  if [[ "$(docker inspect -f '{{.State.Running}}' "jarvis-win$i" 2>/dev/null)" == true ]]; then status "$i" running "Laeuft"; else status "$i" stopped "Aus"; fi
done
JARVIS_CTL_SCRIPT
chmod 755 /usr/local/sbin/jarvis-windows-ctl
cat > /etc/systemd/system/jarvis-windows-ctl.path <<JARVIS_UNIT
[Unit]
Description=Jarvis Windows-Umschalter (wartet auf Auftraege)
[Path]
PathExistsGlob=$CTL/req-*
Unit=jarvis-windows-ctl.service
[Install]
WantedBy=multi-user.target
JARVIS_UNIT
cat > /etc/systemd/system/jarvis-windows-ctl.service <<'JARVIS_UNIT'
[Unit]
Description=Jarvis Windows-Umschalter
After=docker.service
[Service]
Type=oneshot
ExecStart=/usr/local/sbin/jarvis-windows-ctl request
TimeoutStartSec=1800
JARVIS_UNIT
cat > /etc/systemd/system/jarvis-windows-follow.service <<'JARVIS_UNIT'
[Unit]
Description=Jarvis Windows-PCs folgen der AMP-Instanz (starten, stoppen, aktualisieren)
After=docker.service
[Service]
Type=oneshot
ExecStart=/usr/local/sbin/jarvis-windows-ctl follow
TimeoutStartSec=1800
JARVIS_UNIT
cat > /etc/systemd/system/jarvis-windows-follow.timer <<'JARVIS_UNIT'
[Unit]
Description=Jarvis Windows-PCs folgen der AMP-Instanz (alle 30 s)
[Timer]
OnBootSec=30
OnUnitActiveSec=30
AccuracySec=5
[Install]
WantedBy=timers.target
JARVIS_UNIT
# Schon angelegte Container auf "--restart no" umstellen: Nur der Timer entscheidet, wann Windows laeuft
for i in 1 2 3 4 5; do docker update --restart no "jarvis-win$i" >/dev/null 2>&1 || true; done
systemctl daemon-reload
systemctl enable --now jarvis-windows-follow.timer >/dev/null 2>&1 || echo "  Hinweis: Timer nicht aktiv (PCs starten/stoppen dann nicht mit AMP)"
systemctl enable --now jarvis-windows-ctl.path >/dev/null 2>&1 || echo "  Hinweis: systemd-Umschalter nicht aktiv (Anlegen im HUD geht dann nicht)"
/usr/local/sbin/jarvis-windows-ctl >/dev/null || true
# Neue Agent-Version auch an schon angelegte PCs geben (wirkt bei der naechsten Installation; laufende PCs aktualisiert Jarvis selbst)
for d in "$DATA"/pc*/oem; do [[ -d $d ]] && cp -f /usr/local/share/jarvis-windows/agent.ps1 /usr/local/share/jarvis-windows/install.bat "$d/"; done
echo "  Umschalter ist eingerichtet."
echo
echo "Fertig. Im HUD: Windows > \"Ersten PC anlegen\" (oder sag: \"Lege einen Windows-PC an\")."
echo "Beim ersten Start laedt jeder PC Windows von Microsoft (5-8 GB) und installiert es (20-40 Minuten)."
