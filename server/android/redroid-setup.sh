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
modprobe ashmem_linux 2>/dev/null || true   # nur alte Kernel, neue brauchen es nicht
echo binder_linux > /etc/modules-load.d/jarvis-android.conf
echo 'options binder_linux devices="binder,hwbinder,vndbinder"' > /etc/modprobe.d/jarvis-android.conf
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
  androidboot.redroid_gpu_mode=guest androidboot.redroid_fps=15 >/dev/null

echo "[4/4] Mit dem AMP-Netz verbinden"
# AMP-Instanzen laufen oft selbst in Docker: dann den Container ins selbe Netz haengen (Adresse jarvis-android:5555).
for c in $(docker ps --format '{{.Names}}' | grep -iE '^AMP' || true); do
  for net in $(docker inspect "$c" -f '{{range $k, $v := .NetworkSettings.Networks}}{{$k}} {{end}}'); do
    [[ "$net" == bridge || "$net" == host || "$net" == none ]] && continue
    docker network connect "$net" "$NAME" 2>/dev/null && echo "  verbunden mit Netz $net (von $c)" || true
  done
done

sleep 8
if docker ps --filter "name=^${NAME}$" --format '{{.Status}}' | grep -q Up; then
  echo
  echo "Fertig. Das Android-Handy laeuft (Container $NAME, Daten in $DATA)."
  echo "Android braucht beim ersten Start ca. 1 Minute. Danach im Jarvis-HUD: Funktionen > Android > Verbinden."
else
  echo "FEHLER: Der Container laeuft nicht. Letzte Meldungen:"
  docker logs --tail 30 "$NAME" || true
  exit 1
fi
