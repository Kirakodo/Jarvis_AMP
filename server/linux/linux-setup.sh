#!/usr/bin/env bash
# Jarvis Linux-PCs: richtet bis zu 5 simulierte Linux-PCs (qemux/qemu, QEMU mit KVM) auf dem Server ein.
# Einmalig als root ausfuehren (SSH oder Konsole des Hosters):
#   curl -fsSL https://raw.githubusercontent.com/Kirakodo/Jarvis_AMP/main/server/linux/linux-setup.sh | bash
# Nochmal ausfuehren ist harmlos (aktualisiert nur den Umschalter, PCs und Daten bleiben).
# Danach legt Jarvis die PCs selbst an, startet/stoppt sie und stellt Version und Groesse um (HUD: Linux > Geraete),
# ueber den hier installierten Umschalter /usr/local/sbin/jarvis-linux-ctl (systemd, wartet auf Auftraege in
# <Jarvis-Daten>/ctl/linux/req-*). Linux kommt als offizielles Cloud-Abbild (Ubuntu/Debian) und richtet sich selbst ein (cloud-init).
# Jarvis muss dabei laufen (AMP-Instanz gestartet): Das Skript sucht den Jarvis-Prozess und findet so den Auftragsordner,
# auch wenn AMP Jarvis in einem Container laufen laesst.
set -euo pipefail
LEGACY=/var/lib/jarvis-linux-ctl
DATA=/var/lib/jarvis-linux
RAW="${JARVIS_RAW:-https://raw.githubusercontent.com/Kirakodo/Jarvis_AMP/main/server/linux}"

[[ $EUID -eq 0 ]] || { echo "Bitte als root ausfuehren (z. B. mit sudo)."; exit 1; }
command -v docker >/dev/null || { echo "Docker fehlt. Bitte zuerst Docker installieren."; exit 1; }

# Auftragsordner in den Jarvis-Daten (data/ctl/linux). Laeuft Jarvis in einem Container (AMP "Container verwenden"),
# sieht es /var/lib des Servers nicht: Dann wird der Pfad im Container ueber docker inspect auf den Server-Pfad umgerechnet.
hud_pid() { pgrep -f 'python[0-9.]* .*hud_server\.py' | head -1 || true; }
hud_ctl() {  # $1 = windows|android|linux, gibt den Server-Pfad aus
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
  echo "FEHLER: /dev/kvm fehlt. Die Linux-PCs brauchen Hardware-Virtualisierung (KVM)."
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
CTL="$(hud_ctl linux)" || { echo "FEHLER: Den Datenordner von Jarvis im Container nicht gefunden (docker inspect)."; exit 1; }
# Jarvis darf nur Auftraege in $CTL ablegen; geprueft und ausgefuehrt wird als root. Rechte ueber die Zahl (UID/GID),
# denn im Container hat der Jarvis-Benutzer auf dem Server oft keinen Namen.
JU="$(awk '/^Uid:/{print $2}' "/proc/$PID/status")"; JG="$(awk '/^Gid:/{print $2}' "/proc/$PID/status")"
mkdir -p "$CTL" "$DATA" /usr/local/share/jarvis-linux
chmod 755 "$(dirname "$CTL")"
if [[ -L $CTL || "$(realpath "$CTL")" != "$CTL" ]]; then echo "FEHLER: $CTL ist ein Verweis. Bitte pruefen und loeschen."; exit 1; fi
if [[ -d $LEGACY && $LEGACY != "$CTL" ]]; then   # aeltere Einrichtung: Status und Schluessel mitnehmen
  cp -a "$LEGACY"/. "$CTL"/ 2>/dev/null || true; rm -f "$CTL"/req-*; rm -rf "$LEGACY"
fi
chown root:"$JG" "$CTL"; chmod 2770 "$CTL"; chmod 700 "$DATA"
find "$CTL" -maxdepth 1 -type f -exec chgrp "$JG" {} +   # Schluessel muss Jarvis lesen koennen
printf 'CTL=%q\n' "$CTL" > /etc/jarvis-linux.conf; chmod 644 /etc/jarvis-linux.conf
echo "  Jarvis: Prozess $PID, Benutzer $JU, Gruppe $JG$(grep -qE '[0-9a-f]{64}' "/proc/$PID/cgroup" && echo ', laeuft im Container')"
echo "  Auftragsordner: $CTL"

echo "[3/4] Jarvis-Agent fuer Linux laden"
for f in agent.py desktop-setup.sh; do
  if curl -fsSL "$RAW/$f" -o "/usr/local/share/jarvis-linux/$f.tmp"; then
    mv -f "/usr/local/share/jarvis-linux/$f.tmp" "/usr/local/share/jarvis-linux/$f"
  else
    rm -f "/usr/local/share/jarvis-linux/$f.tmp"
    [[ -s /usr/local/share/jarvis-linux/$f ]] || { echo "FEHLER: $f konnte nicht geladen werden ($RAW/$f)."; exit 1; }
  fi
done
echo "  ok"

echo "[4/4] Umschalter einrichten"
cat > /usr/local/sbin/jarvis-linux-ctl <<'JARVIS_CTL_SCRIPT'
#!/usr/bin/env bash
# Jarvis Linux-Umschalter (installiert von linux-setup.sh).
#   jarvis-linux-ctl            Host-Daten und Status aller PCs neu schreiben
#   jarvis-linux-ctl request    Auftraege von Jarvis aus /var/lib/jarvis-linux-ctl/req-* pruefen und ausfuehren
# Auftrag (key=value): action=create|start|stop|restart|reset|delete|host, pc=1..5, version, ram (GB), cpus, disk (GB),
# width, height, lang (German|English). create = anlegen oder Einstellungen uebernehmen (Daten bleiben).
#   jarvis-linux-ctl follow     (Timer, alle 30 s) PCs folgen der AMP-Instanz: Jarvis schreibt alle 20 s $CTL/alive (Inhalt = Version).
#                                 Herzschlag frisch = AMP laeuft: gewuenschte PCs starten, bei neuer Version aktualisieren.
#                                 Aelter als 90 s (Stopp, Kill, Update) = alle PCs herunterfahren. Von Hand Ausgeschaltetes bleibt aus.
set -uo pipefail
CTL=/var/lib/jarvis-linux-ctl; DATA=/var/lib/jarvis-linux; SHARE=/usr/local/share/jarvis-linux
[[ -r /etc/jarvis-linux.conf ]] && . /etc/jarvis-linux.conf   # Auftragsordner in den Jarvis-Daten (vom Einrichtungs-Skript)
# Der Ordner gehoert root (Jarvis darf nur hineinschreiben). Ist er ein Verweis oder gehoert jemand anderem: nichts tun.
if [[ ! -d $CTL || -L $CTL || "$(stat -c %u "$CTL")" != 0 || "$(realpath "$CTL")" != "$CTL" ]]; then
  echo "Auftragsordner $CTL fehlt oder ist nicht sicher. Bitte linux-setup.sh erneut ausfuehren." >&2; exit 1
fi
RAW="${JARVIS_RAW:-https://raw.githubusercontent.com/Kirakodo/Jarvis_AMP/main/server/linux}"
IMG="${JARVIS_LINUX_IMAGE:-qemux/qemu}"
VERSIONS=" u26 u24 u22 d13 d12 fed r10 r9 a10 a9 c10 tw arch "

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
load() {  # Einstellungen von PC $1 laden (Standard: Ubuntu 24.04, 2 Kerne, 4 GB, 32 GB, 1280x800)
  VERSION=u24; RAM=4; CPUS=2; DISK=32; WIDTH=1280; HEIGHT=800; LANG_W=German
  [[ -f $DATA/pc$1/settings.env ]] && source "$DATA/pc$1/settings.env"
}
save() {
  mkdir -p "$DATA/pc$1"
  printf 'VERSION=%s\nRAM=%s\nCPUS=%s\nDISK=%s\nWIDTH=%s\nHEIGHT=%s\nLANG_W=%s\n' "$VERSION" "$RAM" "$CPUS" "$DISK" "$WIDTH" "$HEIGHT" "$LANG_W" > "$DATA/pc$1/settings.env"
}
status() {  # status <pc> <state> <meldung>
  local n=$1 run=nein
  [[ "$(docker inspect -f '{{.State.Running}}' "jarvis-lx$n" 2>/dev/null)" == true ]] && run=ja
  if [[ ! -d $DATA/pc$n ]]; then rm -f "$CTL/pc$n.status" "$CTL/pc$n.token" "$CTL/pc$n.pass"; echo "  PC $n: $3"; return; fi
  load "$n"
  printf 'state=%s\nmsg=%s\nlaeuft=%s\nversion=%s\nram=%s\ncpus=%s\ndisk=%s\nwidth=%s\nheight=%s\nlang=%s\nt=%s\n' "$2" "$3" "$run" \
    "$VERSION" "$RAM" "$CPUS" "$DISK" "$WIDTH" "$HEIGHT" "$LANG_W" "$(date +%s)" | put "pc$n.status" 644
  echo "  PC $n: $3"
}
ok_num() { [[ "$1" =~ ^[0-9]+$ ]] && (( $1 >= $2 && $1 <= $3 )); }
want() { [[ -d $DATA/pc$1 ]] && echo "$2" > "$DATA/pc$1/wanted"; }   # Wunschzustand: 1 = soll mit AMP laufen
running() { [[ "$(docker inspect -f '{{.State.Running}}' "jarvis-lx$1" 2>/dev/null)" == true ]]; }
secret() {  # Schluessel fuer den Agenten und Passwort des Benutzers jarvis, Gruppe darf lesen
  local n=$1 g; g="$(stat -c %g "$CTL")"
  [[ -s $DATA/pc$n/token ]] || head -c 24 /dev/urandom | od -An -tx1 | tr -d ' \n' > "$DATA/pc$n/token"
  [[ -s $DATA/pc$n/password ]] || head -c 9 /dev/urandom | base64 | tr -dc 'A-Za-z0-9' | head -c 12 > "$DATA/pc$n/password"
  put "pc$n.token" 640 "$g" < "$DATA/pc$n/token"
  put "pc$n.pass" 640 "$g" < "$DATA/pc$n/password"
  mkdir -p "$DATA/pc$n/shared"
  printf '%sx%s\n' "$WIDTH" "$HEIGHT" > "$DATA/pc$n/shared/.jarvis-res"   # Bildschirmgroesse: liest der PC bei jeder Anmeldung
}
qtool() {  # Werkzeug aus dem Container-Abbild (qemu-img, xorriso), Ordner $1 ist dort /w
  local dir=$1; shift
  docker run --rm --network none --entrypoint "$1" -v "$dir:/w" "$IMG" "${@:2}"
}
pick() {  # pick <Ordner-URL> <Muster>: neueste passende Datei aus der Ordnerliste des Servers
  curl -fsSL "$1/" 2>/dev/null | grep -oE "$2" | sort -uV | tail -1
}
image_url() {  # offizielle Cloud-Abbilder: "Ordner|Datei|Pruefsummen-Datei"
  local b d f
  case "$1" in
    u26|u24|u22) d="${1#u}.04"; echo "https://cloud-images.ubuntu.com/releases/$d/release|ubuntu-$d-server-cloudimg-amd64.img|SHA256SUMS" ;;
    d13) echo "https://cloud.debian.org/images/cloud/trixie/latest|debian-13-generic-amd64.qcow2|SHA512SUMS" ;;
    d12) echo "https://cloud.debian.org/images/cloud/bookworm/latest|debian-12-generic-amd64.qcow2|SHA512SUMS" ;;
    fed)  # Fedora: neueste Version mit Cloud-Abbild (Dateiname enthaelt die Ausgabe)
      b=https://download.fedoraproject.org/pub/fedora/linux/releases
      for d in $(curl -fsSL "$b/" 2>/dev/null | grep -oE 'href="[0-9]{2}/' | grep -oE '[0-9]{2}' | sort -rn | head -3); do
        f="$(pick "$b/$d/Cloud/x86_64/images" "Fedora-Cloud-Base-Generic[-.0-9a-zA-Z_]*x86_64\.qcow2")"
        [[ -n $f ]] && { echo "$b/$d/Cloud/x86_64/images|$f|$(pick "$b/$d/Cloud/x86_64/images" "Fedora-Cloud-[-.0-9a-zA-Z_]*x86_64-CHECKSUM")"; return; }
      done ;;
    r10|r9) d="${1#r}"; f="Rocky-$d-GenericCloud-Base.latest.x86_64.qcow2"; echo "https://dl.rockylinux.org/pub/rocky/$d/images/x86_64|$f|$f.CHECKSUM" ;;
    a10|a9) d="${1#a}"; b="https://repo.almalinux.org/almalinux/$d/cloud/x86_64/images"
      f="$(pick "$b" "AlmaLinux-$d-GenericCloud-$d\.[0-9]+-[0-9]+(\.[0-9]+)?\.x86_64\.qcow2")"; echo "$b|${f:-AlmaLinux-$d-GenericCloud-latest.x86_64.qcow2}|CHECKSUM" ;;
    c10) f="CentOS-Stream-GenericCloud-10-latest.x86_64.qcow2"; echo "https://cloud.centos.org/centos/10-stream/x86_64/images|$f|$f.SHA256SUM" ;;
    tw) f="openSUSE-Tumbleweed-Minimal-VM.x86_64-Cloud.qcow2"; echo "https://download.opensuse.org/tumbleweed/appliances|$f|$f.sha256" ;;
    arch) f="Arch-Linux-x86_64-cloudimg.qcow2"; echo "https://geo.mirror.pkgbuild.com/images/latest|$f|$f.SHA256" ;;
  esac
}
base_image() {  # Abbild von Version $1 laden (einmal fuer alle PCs, nach 30 Tagen neu) und Pruefsumme pruefen
  local v=$1 url file sums dir="$DATA/images" f tmp want got
  IFS='|' read -r url file sums <<<"$(image_url "$v")"
  f="$dir/$v.qcow2"; tmp="$dir/$v.download"; mkdir -p "$dir"
  [[ -s $f && -z "$(find "$f" -mtime +30 2>/dev/null)" ]] && return 0
  [[ -n $url && -n $file && -n $sums ]] || { [[ -s $f ]]; return; }
  curl -fsSL "$url/$sums" -o "$dir/$v.sums" || { [[ -s $f ]]; return; }
  if ! curl -fSL --retry 3 -o "$tmp" "$url/$file" 2>/dev/null; then rm -f -- "${tmp:?}"; [[ -s $f ]]; return; fi
  # Pruefsummen-Dateien gibt es in mehreren Formen ("hash  datei", "SHA256 (datei) = hash"): Zeile mit dem Dateinamen, darin der Hash
  want="$(grep -F "$file" "$dir/$v.sums" | grep -oE '\b([0-9a-f]{128}|[0-9a-f]{64})\b' | head -1)"
  if (( ${#want} == 128 )); then got="$(sha512sum "$tmp" | cut -d' ' -f1)"; else got="$(sha256sum "$tmp" | cut -d' ' -f1)"; fi
  if [[ -z $want || "$want" != "$got" ]]; then rm -f -- "${tmp:?}"; echo "Pruefsumme falsch: $file" >&2; [[ -s $f ]]; return; fi
  mv -f "$tmp" "$f"
}
seed() {  # cloud-init (NoCloud): Benutzer, Desktop, Sprache, Agent. Liegt als CD "cidata" im PC.
  local n=$1 dir=$2 loc=de_DE.UTF-8 pw agent desk
  [[ $LANG_W == English ]] && loc=en_US.UTF-8
  pw="$(cat "$DATA/pc$n/password")"; agent="$(base64 -w0 "$SHARE/agent.py")"; desk="$(base64 -w0 "$SHARE/desktop-setup.sh")"
  mkdir -p "$dir/seed"
  printf 'instance-id: jarvis-lx%s-%s-%s\nlocal-hostname: jarvis-lx%s\n' "$n" "$VERSION" "$(date +%s)" "$n" > "$dir/seed/meta-data"
  cat > "$dir/seed/user-data" <<USERDATA
#cloud-config
hostname: jarvis-lx$n
locale: $loc
timezone: Europe/Berlin
keyboard:
  layout: de
users:
  - name: jarvis
    gecos: Jarvis
    shell: /bin/bash
    sudo: "ALL=(ALL) NOPASSWD:ALL"
    lock_passwd: false
chpasswd:
  expire: false
  users:
    - {name: jarvis, password: "$pw", type: text}
ssh_pwauth: true
package_update: false
write_files:
  - path: /opt/jarvis/agent.py
    permissions: "0755"
    encoding: b64
    content: $agent
  - path: /opt/jarvis/desktop-setup.sh
    permissions: "0755"
    encoding: b64
    content: $desk
  - path: /opt/jarvis/token
    permissions: "0600"
    content: "$(cat "$DATA/pc$n/token")"
  - path: /etc/lightdm/lightdm.conf.d/50-jarvis.conf
    content: |
      [Seat:*]
      autologin-user=jarvis
      autologin-session=xfce
      user-session=xfce
  - path: /etc/systemd/system/jarvis-agent.service
    content: |
      [Unit]
      Description=Jarvis-Agent
      After=network-online.target display-manager.service
      [Service]
      User=jarvis
      Environment=DISPLAY=:0 XAUTHORITY=/home/jarvis/.Xauthority
      ExecStart=/usr/bin/python3 /opt/jarvis/agent.py
      Restart=always
      RestartSec=3
      [Install]
      WantedBy=graphical.target
  - path: /usr/local/bin/jarvis-res
    permissions: "0755"
    content: |
      #!/bin/sh
      # Bildschirmgroesse setzen: Argument, sonst Vorgabe von Jarvis (/mnt/shared/.jarvis-res)
      export DISPLAY=\${DISPLAY:-:0}
      r="\${1:-\$(cat /mnt/shared/.jarvis-res 2>/dev/null)}"; [ -n "\$r" ] || exit 0
      w=\${r%x*}; h=\${r#*x}
      o=\$(xrandr | awk '/ connected/{print \$1; exit}')
      if ! xrandr | grep -q "^ *\${w}x\${h} "; then
        m=\$(cvt "\$w" "\$h" 60 | sed -n 's/^Modeline "[^"]*" *//p')
        xrandr --newmode "\${w}x\${h}" \$m 2>/dev/null; xrandr --addmode "\$o" "\${w}x\${h}"
      fi
      xrandr --output "\$o" --mode "\${w}x\${h}"
  - path: /etc/xdg/autostart/jarvis-session.desktop
    content: |
      [Desktop Entry]
      Type=Application
      Name=Jarvis
      Exec=sh -c 'setxkbmap de; xset s off -dpms; gsettings set org.gnome.desktop.interface toolkit-accessibility true; xfconf-query -c xfce4-session -p /general/StartAssistiveTechnologies -n -t bool -s true; /usr/local/bin/jarvis-res'
      NoDisplay=true
runcmd:
  - [sh, /opt/jarvis/desktop-setup.sh, "$loc"]
power_state:
  mode: reboot
  condition: true
USERDATA
  rm -f -- "${dir:?}/seed.iso"
  qtool "$dir" xorriso -as mkisofs -quiet -output /w/seed.iso -volid cidata -joliet -rock /w/seed >/dev/null 2>&1
}
run_pc() {
  local n=$1 gw data
  gw="$(docker network inspect bridge -f '{{range .IPAM.Config}}{{.Gateway}}{{end}}' 2>/dev/null)"; gw="${gw:-172.17.0.1}"
  data="$DATA/pc$n/$VERSION"   # jede Version hat eigene Platte; beim Zurueckwechseln ist alles wieder da
  mkdir -p "$data/storage"
  secret "$n"
  status "$n" working "Lade das Linux-Programm (Container) ..."
  docker pull -q "$IMG" >/dev/null || { status "$n" error "Container-Abbild $IMG konnte nicht geladen werden"; return 1; }
  if [[ ! -s $data/disk1.qcow2 ]]; then   # neue Platte: Cloud-Abbild kopieren, Linux richtet sich beim ersten Start selbst ein
    status "$n" working "Lade Linux ($VERSION, unter 1 GB) ..."
    base_image "$VERSION" || { status "$n" error "Linux-Abbild ($VERSION) konnte nicht geladen werden"; return 1; }
    cp --sparse=always "$DATA/images/$VERSION.qcow2" "$data/disk1.tmp" && mv -f "$data/disk1.tmp" "$data/disk1.qcow2"
    echo 0 > "$data/.size"
    seed "$n" "$data"
    [[ -s $data/seed.iso ]] || { status "$n" error "Einrichtungs-CD (cloud-init) konnte nicht gebaut werden"; return 1; }
  fi
  if [[ "$(cat "$data/.size" 2>/dev/null || echo 0)" -lt "$DISK" ]]; then   # Platte nur vergroessern (Linux waechst beim Start mit)
    qtool "$data" qemu-img resize -q /w/disk1.qcow2 "${DISK}G" >/dev/null 2>&1 && echo "$DISK" > "$data/.size"
  fi
  docker rm -f "jarvis-lx$n" >/dev/null 2>&1 || true
  # Bildschirm (VNC), Web-Ansicht, Agent und SSH nur intern erreichbar (localhost + Docker-Netz), NICHT aus dem Internet.
  local ports=() p
  for p in "$((46100 + n)):8006" "$((46200 + n)):5900" "$((46170 + n)):8770" "$((46230 + n)):22"; do
    ports+=(-p "127.0.0.1:$p" -p "$gw:$p")
  done
  docker run -d --name "jarvis-lx$n" --restart no --stop-timeout 60 \
    --device /dev/kvm --device /dev/net/tun --cap-add NET_ADMIN "${ports[@]}" \
    -e BOOT_MODE=uefi -e RAM_SIZE="${RAM}G" -e CPU_CORES="$CPUS" -e USER_PORTS=8770,22 \
    -v "$data/disk1.qcow2:/disk1.qcow2" -v "$data/seed.iso:/boot.iso:ro" -v "$data/storage:/storage" -v "$DATA/pc$n/shared:/shared" \
    "$IMG" >/dev/null || { status "$n" error "Container startet nicht (docker logs jarvis-lx$n)"; return 1; }
  # AMP-Instanzen in eigenen Docker-Netzen: Container dazuhaengen (Adresse jarvis-lxN)
  local c net
  for c in $(docker ps --format '{{.Names}}' | grep -iE '^AMP' || true); do
    for net in $(docker inspect "$c" -f '{{range $k, $v := .NetworkSettings.Networks}}{{$k}} {{end}}'); do
      [[ "$net" == bridge || "$net" == host || "$net" == none ]] && continue
      docker network connect "$net" "jarvis-lx$n" 2>/dev/null || true
    done
  done
  if [[ -f $data/.bereit ]]; then status "$n" running "Linux startet ($VERSION)"
  else status "$n" installing "Linux richtet sich ein ($VERSION, beim ersten Mal 10 bis 20 Minuten)"; fi
}
ready_check() {  # PCs in Einrichtung: antwortet der Agent, ist Linux fertig
  local i tok
  for i in 1 2 3 4 5; do
    [[ -f $CTL/pc$i.status ]] && grep -q '^state=installing' "$CTL/pc$i.status" && running "$i" || continue
    load "$i"; tok="$(cat "$DATA/pc$i/token" 2>/dev/null)"
    if curl -fs -m 4 -H "X-Jarvis-Token: $tok" "http://127.0.0.1:$((46170 + i))/ping" >/dev/null 2>&1; then
      touch "$DATA/pc$i/$VERSION/.bereit"; status "$i" running "Linux laeuft ($VERSION)"
    fi
  done
}
ram_ok() {  # passt PC $1 mit $RAM GB noch in den Speicher? (2 GB bleiben fuer Jarvis und AMP)
  local n=$1 want=$RAM used=0 i total
  total="$(awk '/MemTotal/{printf "%d", $2/1048576}' /proc/meminfo)"
  for i in 1 2 3 4 5; do
    [[ $i == "$n" ]] && continue
    [[ "$(docker inspect -f '{{.State.Running}}' "jarvis-lx$i" 2>/dev/null)" == true ]] || continue
    ( load "$i"; echo "$RAM" ) > /tmp/.jl.$$ ; used=$(( used + $(cat /tmp/.jl.$$) )); rm -f /tmp/.jl.$$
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
      [[ "$VERSIONS" == *" $VERSION "* ]] || { status "$N" error "Ungueltige Linux-Version: $VERSION"; return 1; }
      if ! ok_num "$RAM" 1 256 || ! ok_num "$CPUS" 1 "$(nproc)" || ! ok_num "$DISK" 8 4096 || ! ok_num "$WIDTH" 640 3840 || ! ok_num "$HEIGHT" 480 2160; then
        status "$N" error "Ungueltige Groesse (RAM 1-256 GB, Kerne 1-$(nproc), Platte 8-4096 GB, Bild 640x480-3840x2160)"; return 1; fi
      [[ "$LANG_W" == German || "$LANG_W" == English ]] || LANG_W=German
      # Kleinere Platte geht nur mit neuer Installation (Platten lassen sich nicht verkleinern): Daten dieser Version weg
      if [[ -d $DATA/pc$N/$VERSION ]] && (( DISK < OLD_DISK )); then
        if [[ "$(get neu)" == 1 ]]; then docker rm -f "jarvis-lx$N" >/dev/null 2>&1; rm -rf "${DATA:?}/pc$N/$VERSION"
        else status "$N" error "Kleinere Platte ($DISK statt $OLD_DISK GB) geht nur mit Neuinstallation"; return 1; fi
      fi
      local msg; if ! msg="$(ram_ok "$N")"; then status "$N" error "$msg"; return 1; fi
      save "$N"; want "$N" 1; run_pc "$N" ;;
    start)   [[ -d $DATA/pc$N ]] || return 1; want "$N" 1; load "$N"; local msg; if ! msg="$(ram_ok "$N")"; then status "$N" error "$msg"; return 1; fi
             if docker start "jarvis-lx$N" >/dev/null 2>&1; then status "$N" running "Linux startet"; else run_pc "$N"; fi ;;
    stop)    want "$N" 0; status "$N" working "Linux faehrt herunter ..."; docker stop -t 60 "jarvis-lx$N" >/dev/null 2>&1; status "$N" stopped "Ausgeschaltet" ;;
    restart) want "$N" 1; status "$N" working "Linux startet neu ..."; docker restart -t 60 "jarvis-lx$N" >/dev/null 2>&1 || { load "$N"; run_pc "$N"; return; }; status "$N" running "Linux startet" ;;
    reset)   # Zuruecksetzen = ALLES dieses PCs loeschen (alle Linux-Versionen, geteilter Ordner), Einstellungen bleiben
             load "$N"; status "$N" working "Loesche alle Daten und setze Linux neu auf ..."; docker rm -f "jarvis-lx$N" >/dev/null 2>&1
             find "${DATA:?}/pc$N" -mindepth 1 -maxdepth 1 ! -name settings.env -exec rm -rf {} +; want "$N" 1; run_pc "$N" ;;
    delete)  docker rm -f "jarvis-lx$N" >/dev/null 2>&1; rm -rf "${DATA:?}/pc$N"; status "$N" deleted "Geloescht" ;;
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
      ( status "$i" working "AMP ist aus: Linux faehrt herunter ..." >/dev/null; docker stop -t 60 "jarvis-lx$i" >/dev/null 2>&1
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
    for f in agent.py desktop-setup.sh; do
      curl -fsSL "$RAW/$f" -o "$SHARE/$f.tmp" 2>/dev/null && mv -f "$SHARE/$f.tmp" "$SHARE/$f" || rm -f "$SHARE/$f.tmp"
    done
    for i in 1 2 3 4 5; do
      # Neues Container-Abbild: Container neu anlegen (Linux und Daten bleiben auf der Platte). Den Agenten erneuert Jarvis selbst.
      if [[ -n $new_img && "$old_img" != "$new_img" ]] && docker inspect "jarvis-lx$i" >/dev/null 2>&1; then
        docker stop -t 60 "jarvis-lx$i" >/dev/null 2>&1; docker rm -f "jarvis-lx$i" >/dev/null 2>&1
        [[ "$(cat "$DATA/pc$i/wanted" 2>/dev/null)" == 1 ]] && { load "$i"; run_pc "$i"; }
      fi
    done
    echo "$ver" > "$DATA/.version"
  fi
  for i in 1 2 3 4 5; do                   # AMP laeuft: gewuenschte PCs starten
    [[ -d $DATA/pc$i && "$(cat "$DATA/pc$i/wanted" 2>/dev/null || echo 1)" == 1 ]] || continue
    running "$i" && continue
    load "$i"
    if docker start "jarvis-lx$i" >/dev/null 2>&1; then status "$i" running "Linux startet (mit AMP)"; else run_pc "$i"; fi
  done
}
exec 9>/run/jarvis-linux-ctl.lock
host_info
if [[ "${1:-}" == follow ]]; then
  flock -n 9 || exit 0                     # gerade laeuft ein Auftrag: beim naechsten Mal
  follow; ready_check; host_info; exit 0
fi
flock 9
if [[ "${1:-}" == request ]]; then
  for i in 1 2 3; do  # Auftraege, die waehrend der Arbeit dazukommen, auch noch erledigen
    shopt -s nullglob; reqs=("$CTL"/req-*); shopt -u nullglob
    (( ${#reqs[@]} )) || break
    for f in "${reqs[@]}"; do do_request "$f" || true; done
  done
  ready_check; host_info
  exit 0
fi
for i in 1 2 3 4 5; do
  [[ -d $DATA/pc$i ]] || continue
  if [[ "$(docker inspect -f '{{.State.Running}}' "jarvis-lx$i" 2>/dev/null)" == true ]]; then status "$i" running "Laeuft"; else status "$i" stopped "Aus"; fi
done
JARVIS_CTL_SCRIPT
chmod 755 /usr/local/sbin/jarvis-linux-ctl
cat > /etc/systemd/system/jarvis-linux-ctl.path <<JARVIS_UNIT
[Unit]
Description=Jarvis Linux-Umschalter (wartet auf Auftraege)
[Path]
PathExistsGlob=$CTL/req-*
Unit=jarvis-linux-ctl.service
[Install]
WantedBy=multi-user.target
JARVIS_UNIT
cat > /etc/systemd/system/jarvis-linux-ctl.service <<'JARVIS_UNIT'
[Unit]
Description=Jarvis Linux-Umschalter
After=docker.service
[Service]
Type=oneshot
ExecStart=/usr/local/sbin/jarvis-linux-ctl request
TimeoutStartSec=1800
JARVIS_UNIT
cat > /etc/systemd/system/jarvis-linux-follow.service <<'JARVIS_UNIT'
[Unit]
Description=Jarvis Linux-PCs folgen der AMP-Instanz (starten, stoppen, aktualisieren)
After=docker.service
[Service]
Type=oneshot
ExecStart=/usr/local/sbin/jarvis-linux-ctl follow
TimeoutStartSec=1800
JARVIS_UNIT
cat > /etc/systemd/system/jarvis-linux-follow.timer <<'JARVIS_UNIT'
[Unit]
Description=Jarvis Linux-PCs folgen der AMP-Instanz (alle 30 s)
[Timer]
OnBootSec=30
OnUnitActiveSec=30
AccuracySec=5
[Install]
WantedBy=timers.target
JARVIS_UNIT
# Schon angelegte Container auf "--restart no" umstellen: Nur der Timer entscheidet, wann Linux laeuft
for i in 1 2 3 4 5; do docker update --restart no "jarvis-lx$i" >/dev/null 2>&1 || true; done
systemctl daemon-reload
systemctl enable --now jarvis-linux-follow.timer >/dev/null 2>&1 || echo "  Hinweis: Timer nicht aktiv (PCs starten/stoppen dann nicht mit AMP)"
systemctl enable --now jarvis-linux-ctl.path >/dev/null 2>&1 || echo "  Hinweis: systemd-Umschalter nicht aktiv (Anlegen im HUD geht dann nicht)"
/usr/local/sbin/jarvis-linux-ctl >/dev/null || true
echo "  Umschalter ist eingerichtet."
echo
echo "Fertig. Im HUD: Linux > \"Ersten PC anlegen\" (oder sag: \"Lege einen Linux-PC an\")."
echo "Beim ersten Start laedt jeder PC Linux (unter 1 GB) und richtet den Desktop ein (10-20 Minuten)."
