#!/usr/bin/env bash
# Jarvis Android-Handy: richtet Redroid (Android im Docker-Container) auf dem Server ein.
# Einmalig als root ausfuehren (SSH oder Konsole des Hosters):
#   curl -fsSL https://raw.githubusercontent.com/Kirakodo/Jarvis_AMP/main/server/android/redroid-setup.sh | bash
# Nochmal ausfuehren ist harmlos (aktualisiert nur, Apps und Daten bleiben).
# Danach stellt Jarvis Android-Version und Bildschirmgroesse selbst um (HUD: Android > Einrichten), ueber den hier
# installierten Umschalter /usr/local/sbin/jarvis-android-ctl (systemd, wartet auf /var/lib/jarvis-android-ctl/request).
# Einstellungen per Umgebung: ANDROID_VERSION (13.0.0), ANDROID_W/H/DPI (720/1280/320). Sonst gilt die letzte Wahl.
set -euo pipefail
NAME=jarvis-android
CTL=/var/lib/jarvis-android-ctl

[[ $EUID -eq 0 ]] || { echo "Bitte als root ausfuehren (z. B. mit sudo)."; exit 1; }
command -v docker >/dev/null || { echo "Docker fehlt. Bitte zuerst Docker installieren."; exit 1; }

echo "[1/3] Android-Kernel-Modul (binder)"
if ! grep -qw binder /proc/filesystems && [[ ! -e /dev/binder ]]; then
  modprobe binder_linux devices="binder,hwbinder,vndbinder" 2>/dev/null || {
    echo "  binder fehlt im Kernel. Versuche das Kernel-Zusatzpaket ..."
    apt-get update -qq && apt-get install -y -qq "linux-modules-extra-$(uname -r)" 2>/dev/null || true
    modprobe binder_linux devices="binder,hwbinder,vndbinder" || {
      echo "FEHLER: Der Kernel dieses Servers hat kein binder-Modul ($(uname -r))."
      echo "Bei vielen Hostern hilft ein Standard-Debian-Kernel (apt install linux-image-amd64, neu starten)."
      exit 1; }
  }
fi
# Android braucht alle drei Geraete. Fehlen hwbinder/vndbinder (Modul ohne Angabe geladen), Modul neu laden.
if ! grep -qw binder /proc/filesystems && [[ ! -e /dev/hwbinder || ! -e /dev/vndbinder ]]; then
  echo "  binder neu laden (hwbinder/vndbinder fehlen) ..."
  docker rm -f "$NAME" >/dev/null 2>&1 || true
  rmmod binder_linux 2>/dev/null || true
  modprobe binder_linux devices="binder,hwbinder,vndbinder" || { echo "FEHLER: binder laesst sich nicht neu laden. Bitte Server neu starten und das Skript nochmal ausfuehren."; exit 1; }
fi
modprobe ashmem_linux 2>/dev/null || true   # nur alte Kernel, neue brauchen es nicht
echo binder_linux > /etc/modules-load.d/jarvis-android.conf
echo 'options binder_linux devices="binder,hwbinder,vndbinder"' > /etc/modprobe.d/jarvis-android.conf
# Android-Dienste laufen im Container nicht als root: Die Geraete muessen fuer alle les-/schreibbar sein
# (sonst "Opening /dev/binder failed: Permission denied"). Die udev-Regel haelt das nach einem Neustart.
echo 'KERNEL=="binder", MODE="0666"
KERNEL=="hwbinder", MODE="0666"
KERNEL=="vndbinder", MODE="0666"' > /etc/udev/rules.d/99-jarvis-android.rules
chmod 666 /dev/binder /dev/hwbinder /dev/vndbinder 2>/dev/null || true
ls -l /dev/binder /dev/hwbinder /dev/vndbinder 2>/dev/null | sed 's/^/  /' || true
echo "  binder ist da (bleibt nach Neustart)."


echo "[2/3] Umschalter fuer Version und Bildschirm einrichten"
mkdir -p "$CTL"
# Jarvis (AMP-Benutzer) darf nur Auftraege in $CTL ablegen; geprueft und ausgefuehrt wird als root.
U="$(ps -eo user:32,cmd | awk '/hud_server\.py/ && !/awk/ {print $1; exit}')"; U="${U:-amp}"
G="$(id -gn "$U" 2>/dev/null || echo root)"
chown root:"$G" "$CTL"; chmod 2770 "$CTL"
echo "  Jarvis-Benutzer: $U (Gruppe $G)"
cat > /usr/local/sbin/jarvis-android-ctl <<'JARVIS_CTL_SCRIPT'
#!/usr/bin/env bash
# Jarvis Android-Umschalter (installiert von redroid-setup.sh).
#   jarvis-android-ctl          Android mit der gespeicherten Einstellung (neu) starten
#   jarvis-android-ctl request  Auftrag von Jarvis aus /var/lib/jarvis-android-ctl/request pruefen und ausfuehren
set -uo pipefail
NAME=jarvis-android; CTL=/var/lib/jarvis-android-ctl; ENVF=/etc/jarvis-android.env
VER=13.0.0; W=720; H=1280; DPI=320
[[ -f $ENVF ]] && source "$ENVF"
VER="${ANDROID_VERSION:-$VER}"; W="${ANDROID_W:-$W}"; H="${ANDROID_H:-$H}"; DPI="${ANDROID_DPI:-$DPI}"
status() {  # status <state> <meldung>
  printf 'state=%s\nmsg=%s\nversion=%s\nwidth=%s\nheight=%s\ndpi=%s\nt=%s\n' "$1" "$2" "$VER" "$W" "$H" "$DPI" "$(date +%s)" > "$CTL/status.tmp"
  chmod 644 "$CTL/status.tmp"; mv -f "$CTL/status.tmp" "$CTL/status"; echo "  $2"
}
ok_num() { [[ "$1" =~ ^[0-9]+$ ]] && (( $1 >= $2 && $1 <= $3 )); }
OLD=""
if [[ "${1:-}" == request ]]; then
  [[ -f $CTL/request ]] || exit 0
  REQ="$(head -c 2000 "$CTL/request")"; rm -f "$CTL/request"
  get() { grep -E "^$1=" <<<"$REQ" | tail -1 | cut -d= -f2- | tr -cd '0-9.'; }
  NV="$(get version)"; NW="$(get width)"; NH="$(get height)"; ND="$(get dpi)"
  case "$NV" in 11.0.0|12.0.0|13.0.0|14.0.0|15.0.0) ;; *) status error "Ungueltige Android-Version: $NV"; exit 1 ;; esac
  if ! ok_num "$NW" 320 2560 || ! ok_num "$NH" 320 2560 || ! ok_num "$ND" 120 640; then status error "Ungueltige Bildschirmgroesse"; exit 1; fi
  OLD="$VER $W $H $DPI"
  VER="$NV"; W="$NW"; H="$NH"; DPI="$ND"
fi
start() {
  local data=/var/lib/jarvis-android
  [[ "$VER" != 13.0.0 ]] && data="/var/lib/jarvis-android-$VER"   # jede Version hat eigene Apps und Daten
  status working "Lade Android $VER (beim ersten Mal ca. 1 GB) ..."
  docker pull -q "redroid/redroid:${VER}-latest" >/dev/null || { status error "Android $VER konnte nicht geladen werden"; return 1; }
  chmod 666 /dev/binder /dev/hwbinder /dev/vndbinder 2>/dev/null || true
  status working "Starte Android $VER (${W}x${H}, ${DPI} dpi) ..."
  docker rm -f "$NAME" >/dev/null 2>&1 || true
  mkdir -p "$data"
  # ADB nur intern erreichbar (localhost + Docker-Netz), NICHT aus dem Internet.
  local gw; gw="$(docker network inspect bridge -f '{{range .IPAM.Config}}{{.Gateway}}{{end}}' 2>/dev/null)"
  # use_memfd: neue Kernel (ab 5.18, z. B. Debian 12 mit 6.1) haben kein ashmem mehr. Ohne diese Angabe bootet Android nicht.
  docker run -d --name "$NAME" --restart unless-stopped --privileged \
    -v "$data:/data" -p "127.0.0.1:5555:5555" -p "${gw:-172.17.0.1}:5555:5555" \
    "redroid/redroid:${VER}-latest" \
    androidboot.redroid_width="$W" androidboot.redroid_height="$H" androidboot.redroid_dpi="$DPI" \
    androidboot.redroid_gpu_mode=guest androidboot.redroid_fps=30 androidboot.use_memfd=true >/dev/null \
    || { status error "Container startet nicht"; return 1; }
  # AMP-Instanzen in eigenen Docker-Netzen: Container dazuhaengen (Adresse jarvis-android:5555)
  for c in $(docker ps --format '{{.Names}}' | grep -iE '^AMP' || true); do
    for net in $(docker inspect "$c" -f '{{range $k, $v := .NetworkSettings.Networks}}{{$k}} {{end}}'); do
      [[ "$net" == bridge || "$net" == host || "$net" == none ]] && continue
      docker network connect "$net" "$NAME" 2>/dev/null || true
    done
  done
  local i boot=""
  for i in $(seq 1 48); do
    sleep 5
    boot="$(docker exec "$NAME" getprop sys.boot_completed 2>/dev/null | tr -d '\r')"
    [[ "$boot" == 1 ]] && break
    (( i % 6 == 0 )) && echo "  laeuft noch ($((i * 5)) s) ..."
  done
  if [[ "$boot" != 1 ]]; then
    status error "Android $VER startet nicht"
    docker exec "$NAME" logcat -d -b all 2>/dev/null | grep -iE " (E|F) " | tail -20 || true
    return 1
  fi
  printf 'VER=%s\nW=%s\nH=%s\nDPI=%s\n' "$VER" "$W" "$H" "$DPI" > "$ENVF"
  status running "Android $VER laeuft (${W}x${H}, ${DPI} dpi)"
}
if ! start; then
  if [[ -n "$OLD" && "$OLD" != "$VER $W $H $DPI" ]]; then
    read -r VER W H DPI <<<"$OLD"
    echo "  Zurueck auf die vorherige Einstellung ..."
    start && status error "Umstellen ging nicht, Android $VER laeuft wieder"
  fi
  exit 1
fi
JARVIS_CTL_SCRIPT
chmod 755 /usr/local/sbin/jarvis-android-ctl
cat > /etc/systemd/system/jarvis-android-ctl.path <<JARVIS_UNIT
[Unit]
Description=Jarvis Android-Umschalter (wartet auf Auftraege)
[Path]
PathExists=$CTL/request
Unit=jarvis-android-ctl.service
[Install]
WantedBy=multi-user.target
JARVIS_UNIT
cat > /etc/systemd/system/jarvis-android-ctl.service <<'JARVIS_UNIT'
[Unit]
Description=Jarvis Android-Umschalter
After=docker.service
[Service]
Type=oneshot
ExecStart=/usr/local/sbin/jarvis-android-ctl request
TimeoutStartSec=900
JARVIS_UNIT
systemctl daemon-reload
systemctl enable --now jarvis-android-ctl.path >/dev/null 2>&1 || echo "  Hinweis: systemd-Umschalter nicht aktiv (Umstellen im HUD geht dann nicht)"
echo "  Umschalter ist eingerichtet."

echo "[3/3] Android starten"
if /usr/local/sbin/jarvis-android-ctl; then
  echo
  echo "Fertig. Android ist gestartet. Jetzt im Jarvis-HUD: Funktionen > Android > Einrichten > Neu verbinden."
  echo "Version und Bildschirmgroesse stellst du ab jetzt im HUD um (Android > Einrichten)."
else
  echo "FEHLER: Android startet nicht. Bitte Screenshot dieser Ausgabe an Jarvis/Claude schicken."
  dmesg 2>/dev/null | grep -iE "binder|denied" | tail -10 || true
  exit 1
fi
