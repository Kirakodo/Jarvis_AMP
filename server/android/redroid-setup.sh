#!/usr/bin/env bash
# Jarvis Android-Handy: richtet Redroid (Android im Docker-Container) auf dem Server ein.
# Einmalig als root ausfuehren (SSH oder Konsole des Hosters):
#   curl -fsSL https://raw.githubusercontent.com/Kirakodo/Jarvis_AMP/main/server/android/redroid-setup.sh | bash
# Nochmal ausfuehren ist harmlos (aktualisiert nur, Apps und Daten bleiben).
# Einstellungen per Umgebung: ANDROID_VERSION (Standard 13.0.0), ANDROID_W/H/DPI (720/1280/320), ANDROID_NAME (jarvis-android).
set -euo pipefail
VER="${ANDROID_VERSION:-13.0.0}"
NAME="${ANDROID_NAME:-jarvis-android}"
W="${ANDROID_W:-720}"; H="${ANDROID_H:-1280}"; DPI="${ANDROID_DPI:-320}"
DATA="/var/lib/$NAME"

[[ $EUID -eq 0 ]] || { echo "Bitte als root ausfuehren (z. B. mit sudo)."; exit 1; }
command -v docker >/dev/null || { echo "Docker fehlt. Bitte zuerst Docker installieren."; exit 1; }

echo "[1/4] Android-Kernel-Modul (binder)"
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

echo "[2/4] Android-Abbild laden (redroid/redroid:${VER}-latest, ca. 1 GB)"
docker pull "redroid/redroid:${VER}-latest"

echo "[3/4] Container $NAME starten"
docker rm -f "$NAME" >/dev/null 2>&1 || true
mkdir -p "$DATA"
# ADB nur intern erreichbar (localhost + Docker-Netz), NICHT aus dem Internet.
GW="$(docker network inspect bridge -f '{{range .IPAM.Config}}{{.Gateway}}{{end}}' 2>/dev/null || echo 172.17.0.1)"
docker run -d --name "$NAME" --restart unless-stopped --privileged \
  -v "$DATA:/data" -p "127.0.0.1:5555:5555" -p "${GW:-172.17.0.1}:5555:5555" \
  "redroid/redroid:${VER}-latest" \
  androidboot.redroid_width="$W" androidboot.redroid_height="$H" androidboot.redroid_dpi="$DPI" \
  androidboot.redroid_gpu_mode=guest androidboot.redroid_fps=15 androidboot.use_memfd=true >/dev/null
# use_memfd: neue Kernel (ab 5.18, z. B. Debian 12 mit 6.1) haben kein ashmem mehr. Ohne diese Angabe bootet Android nicht.

echo "[4/4] Mit AMP verbinden"
# AMP-Instanzen laufen oft selbst in Docker: dann den Container ins selbe Netz haengen (Adresse jarvis-android:5555).
for c in $(docker ps --format '{{.Names}}' | grep -iE '^AMP' || true); do
  for net in $(docker inspect "$c" -f '{{range $k, $v := .NetworkSettings.Networks}}{{$k}} {{end}}'); do
    [[ "$net" == bridge || "$net" == host || "$net" == none ]] && continue
    docker network connect "$net" "$NAME" 2>/dev/null && echo "  verbunden mit Netz $net (von $c)" || true
  done
done
echo "  AMP im Host-Netz oder direkt installiert: Jarvis erreicht das Handy unter 127.0.0.1:5555."

echo "Warte, bis Android gestartet ist (bis zu 3 Minuten) ..."
BOOT=""
for i in $(seq 1 36); do
  sleep 5
  BOOT="$(docker exec "$NAME" getprop sys.boot_completed 2>/dev/null | tr -d '\r' || true)"
  [[ "$BOOT" == 1 ]] && break
  (( i % 6 == 0 )) && echo "  laeuft noch ($((i * 5)) s) ..."
done
if [[ "$BOOT" == 1 ]]; then
  echo
  echo "Fertig. Android ist gestartet (Container $NAME, Daten in $DATA)."
  echo "Jetzt im Jarvis-HUD: Funktionen > Android > Einrichten > Neu verbinden."
elif docker ps --filter "name=^${NAME}$" --format '{{.Status}}' | grep -q Up; then
  echo "FEHLER: Der Container laeuft, aber Android startet nicht. Letzte Meldungen:"
  docker exec "$NAME" logcat -d -b all 2>/dev/null | grep -iE " (E|F) " | tail -25 || true
  dmesg 2>/dev/null | grep -iE "binder|redroid|denied" | tail -10 || true
  exit 1
else
  echo "FEHLER: Der Container laeuft nicht. Letzte Meldungen:"
  docker logs --tail 30 "$NAME" || true
  exit 1
fi
