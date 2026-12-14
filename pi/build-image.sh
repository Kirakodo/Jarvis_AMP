#!/usr/bin/env bash
# SD-Karten-Image "Jarvis-Knoten" für Raspberry Pi (64 Bit: Pi 3, 4, 5, Zero 2 W) bauen.
# Grundlage: Raspberry Pi OS Lite 64 Bit (neueste Version). Läuft auf einem ARM64-Linux (GitHub: ubuntu-24.04-arm), als root.
# Aufruf: sudo pi/build-image.sh [Ausgabeordner]   -> <Ausgabe>/jarvis-knoten-pi.img.xz (+ .sha256)
set -euo pipefail

SRC="$(cd "$(dirname "$0")/.." && pwd)"
OUT="$(mkdir -p "${1:-dist}" && cd "${1:-dist}" && pwd)"
BASE_URL="${PI_OS_URL:-https://downloads.raspberrypi.com/raspios_lite_arm64_latest}"
SHA="${GITHUB_SHA:-$(git -C "$SRC" rev-parse HEAD 2>/dev/null || true)}"
WORK="$(mktemp -d)"
R="$WORK/root"
IMG="$WORK/jarvis-knoten-pi.img"
LOOP=""
[ "$(id -u)" = 0 ] || { echo "Bitte als root starten."; exit 1; }
[ "$(uname -m)" = aarch64 ] || { echo "Bitte auf ARM64 bauen (z. B. GitHub-Runner ubuntu-24.04-arm)."; exit 1; }

cleanup() {
  set +e
  for m in "$R/tmp/src" "$R/boot/firmware" "$R/dev/pts" "$R/dev" "$R/proc" "$R/sys" "$R/run" "$R"; do
    mountpoint -q "$m" && umount -l "$m"
  done
  [ -n "$LOOP" ] && losetup -d "$LOOP"
  rm -rf "$WORK"
}
trap cleanup EXIT

echo "== Raspberry Pi OS Lite laden: $BASE_URL"
curl -fL --retry 4 -o "$WORK/base.img.xz" "$BASE_URL"
xz -d -T0 "$WORK/base.img.xz"
mv "$WORK/base.img" "$IMG"

echo "== Platz für Jarvis schaffen (+3 GB)"
truncate -s +3G "$IMG"
parted -s "$IMG" resizepart 2 100%
LOOP="$(losetup -fP --show "$IMG")"
e2fsck -fy "${LOOP}p2" || true
resize2fs "${LOOP}p2"

echo "== Einhängen"
mkdir -p "$R"
mount "${LOOP}p2" "$R"
mkdir -p "$R/boot/firmware"
mount "${LOOP}p1" "$R/boot/firmware"
mount --bind /dev "$R/dev"; mount --bind /dev/pts "$R/dev/pts"
mount -t proc proc "$R/proc"; mount -t sysfs sys "$R/sys"; mount -t tmpfs tmpfs "$R/run"
mkdir -p "$R/tmp/src"; mount --bind "$SRC" "$R/tmp/src"
cp -a "$R/etc/resolv.conf" "$WORK/resolv.conf.orig" 2>/dev/null || true
rm -f "$R/etc/resolv.conf"; cp /etc/resolv.conf "$R/etc/resolv.conf"
printf '#!/bin/sh\nexit 101\n' > "$R/usr/sbin/policy-rc.d"; chmod +x "$R/usr/sbin/policy-rc.d"  # im Bau nichts starten

echo "== Jarvis-Knoten einrichten (im Image)"
chroot "$R" /bin/bash /tmp/src/pi/install-knoten.sh --image --source /tmp/src ${SHA:+--sha "$SHA"}

echo "== Prüfen"
chroot "$R" /bin/bash -c '
  set -e
  H=/home/jarvis/.openjarvis
  for f in hud/hud_server.py hud/index.html launcher/knoten.py launcher/knoten_setup.py launcher/start-jarvis.sh venv/bin/python; do
    [ -e "$H/$f" ] || { echo "fehlt: $f"; exit 1; }
  done
  [ ! -e "$H/remote.json" ] || { echo "remote.json darf im Image nicht sein"; exit 1; }
  [ -f /boot/firmware/jarvis.txt ] || { echo "jarvis.txt fehlt"; exit 1; }
  [ -f /etc/udev/rules.d/51-jarvis-knoten.rules ] || { echo "udev-Regel fehlt"; exit 1; }
  systemctl is-enabled jarvis-knoten.service jarvis-knoten-setup.service
  id jarvis
  $H/venv/bin/python -c "import fastapi, uvicorn, httpx, psutil, serial"
  python3 -I -m py_compile $H/launcher/knoten.py $H/launcher/knoten_setup.py
'
chroot "$R" runuser -u jarvis -- env HOME=/home/jarvis /home/jarvis/.openjarvis/venv/bin/python \
  /tmp/src/tests/hud_start_test.py pc /home/jarvis/.openjarvis/hud/hud_server.py

echo "== Aufräumen"
chroot "$R" apt-get clean
rm -rf "$R/var/lib/apt/lists/"* "$R/home/jarvis/.cache/pip" "$R/root/.cache" "$R/usr/sbin/policy-rc.d"
rm -f "$R/etc/resolv.conf"
if [ -e "$WORK/resolv.conf.orig" ] || [ -L "$WORK/resolv.conf.orig" ]; then cp -a "$WORK/resolv.conf.orig" "$R/etc/resolv.conf"; fi
fstrim -v "$R" || true
for m in "$R/tmp/src" "$R/boot/firmware" "$R/dev/pts" "$R/dev" "$R/proc" "$R/sys" "$R/run" "$R"; do umount "$m"; done
e2fsck -fy "${LOOP}p2" || true
losetup -d "$LOOP"; LOOP=""

echo "== Packen"
xz -T0 -6 -c "$IMG" > "$OUT/jarvis-knoten-pi.img.xz"
(cd "$OUT" && sha256sum jarvis-knoten-pi.img.xz > jarvis-knoten-pi.img.xz.sha256)
ls -lh "$OUT"
