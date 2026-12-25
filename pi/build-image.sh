#!/usr/bin/env bash
# SD-Karten-Image "Jarvis-Knoten" für Raspberry Pi bauen. Grundlage: Raspberry Pi OS Lite (neueste Version), als root.
#   64 Bit (Standard): Pi 3, 4, 400, 5, 500, Zero 2 W, CM3/4/5. Auf einem ARM64-Linux (GitHub: ubuntu-24.04-arm).
#   32 Bit (leichte Version): Pi 1, 2, Zero, Zero W, CM1; läuft auf jedem Pi bis zum 4er. Auf jedem Linux mit qemu-user-static.
# Aufruf: sudo pi/build-image.sh [Ausgabeordner] [64|32]
#   -> <Ausgabe>/jarvis-knoten-pi.img.xz bzw. jarvis-knoten-pi-32bit.img.xz (+ .sha256)
set -euo pipefail

SRC="$(cd "$(dirname "$0")/.." && pwd)"
OUT="$(mkdir -p "${1:-dist}" && cd "${1:-dist}" && pwd)"
BIT="${2:-64}"
if [ "$BIT" = 32 ]; then NAME=jarvis-knoten-pi-32bit; OS=raspios_lite_armhf_latest; MEHR=1G; LEICHT=--leicht
else NAME=jarvis-knoten-pi; OS=raspios_lite_arm64_latest; MEHR=3G; LEICHT=""; fi
BASE_URL="${PI_OS_URL:-https://downloads.raspberrypi.com/$OS}"
SHA="${GITHUB_SHA:-$(git -C "$SRC" rev-parse HEAD 2>/dev/null || true)}"
WORK="$(mktemp -d)"
R="$WORK/root"
IMG="$WORK/$NAME.img"
LOOP=""
[ "$(id -u)" = 0 ] || { echo "Bitte als root starten."; exit 1; }
if [ "$BIT" = 32 ]; then
  grep -qs enabled /proc/sys/fs/binfmt_misc/qemu-arm || { echo "Bitte qemu-user-static und binfmt-support installieren."; exit 1; }
  export QEMU_CPU=arm1176  # wie Pi 1/Zero (ARMv6): läuft es hier, läuft es auch dort
else
  [ "$(uname -m)" = aarch64 ] || { echo "Bitte auf ARM64 bauen (z. B. GitHub-Runner ubuntu-24.04-arm)."; exit 1; }
fi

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

echo "== Platz für Jarvis schaffen (+$MEHR)"
truncate -s "+$MEHR" "$IMG"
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
chroot "$R" /bin/bash /tmp/src/pi/install-knoten.sh --image $LEICHT --source /tmp/src ${SHA:+--sha "$SHA"}

echo "== Prüfen"
chroot "$R" /bin/bash -c '
  set -e
  H=/home/jarvis/.openjarvis
  F="launcher/knoten.py launcher/knoten_setup.py launcher/knoten_leicht.py"
  [ "$1" = 32 ] && F="$F launcher/knoten_aktionen.py launcher/knoten-stand" \
    || F="$F hud/hud_server.py hud/index.html hud/assets/jarvis_sd.py launcher/start-jarvis.sh venv/bin/python"
  for f in $F; do
    [ -e "$H/$f" ] || { echo "fehlt: $f"; exit 1; }
  done
  [ ! -e "$H/remote.json" ] || { echo "remote.json darf im Image nicht sein"; exit 1; }
  [ -f /boot/firmware/jarvis.txt ] || { echo "jarvis.txt fehlt"; exit 1; }
  [ -f /etc/udev/rules.d/51-jarvis-knoten.rules ] || { echo "udev-Regel fehlt"; exit 1; }
  grep -qE "^[^#]+ / +ext4 .*noatime.*commit=300" /etc/fstab && grep -q "^tmpfs /var/log " /etc/fstab || { echo "Karte schonen fehlt"; cat /etc/fstab; exit 1; }
  systemctl is-enabled jarvis-knoten.service jarvis-knoten-setup.service
  ! systemctl is-enabled -q apt-daily.timer || { echo "apt-daily noch an"; exit 1; }
  id jarvis
  [ "$1" = 32 ] || $H/venv/bin/python -c "import fastapi, uvicorn, httpx, psutil, serial, lzma"
  for f in knoten.py knoten_setup.py knoten_leicht.py; do python3 -I -c "import sys; compile(open(sys.argv[1]).read(), sys.argv[1], \"exec\")" $H/launcher/$f; done
  # leichte Version (alte und kleine Pis) wirklich ausführen
  runuser -u jarvis -- env HOME=/home/jarvis JARVIS_KNOTEN_LEICHT=1 python3 -I $H/launcher/knoten.py --pruefen
  echo "leichte Version läuft ($(uname -m))"
' _ "$BIT"
if [ "$BIT" = 64 ]; then
  chroot "$R" runuser -u jarvis -- env HOME=/home/jarvis /home/jarvis/.openjarvis/venv/bin/python \
    /tmp/src/tests/hud_start_test.py pc /home/jarvis/.openjarvis/hud/hud_server.py
fi

echo "== Aufräumen"
chroot "$R" apt-get clean
rm -rf "$R/var/lib/apt/lists/"* "$R/home/jarvis/.cache/pip" "$R/root/.cache" "$R/usr/sbin/policy-rc.d"
rm -f "$R/etc/resolv.conf"
if [ -e "$WORK/resolv.conf.orig" ] || [ -L "$WORK/resolv.conf.orig" ]; then cp -a "$WORK/resolv.conf.orig" "$R/etc/resolv.conf"; fi
fstrim -v "$R" || true
fstrim -v "$R/boot/firmware" || true
for m in "$R/tmp/src" "$R/boot/firmware" "$R/dev/pts" "$R/dev" "$R/proc" "$R/sys" "$R/run" "$R"; do umount "$m"; done
e2fsck -fy "${LOOP}p2" || true

echo "== Auf das Nötige verkleinern (weniger schreiben, passt auf kleine Karten; der Pi nimmt beim ersten Start die ganze Karte)"
resize2fs -M "${LOOP}p2"
feld() { dumpe2fs -h "${LOOP}p2" 2>/dev/null | awk -F: -v k="$1" '$1==k{gsub(/ /,"",$2);print $2}'; }
BG="$(feld 'Block size')"
SOLL=$(( $(feld 'Block count') + 400*1024*1024/BG ))   # etwas Luft für den ersten Start
resize2fs "${LOOP}p2" "$SOLL"
e2fsck -fy "${LOOP}p2" || true
losetup -d "$LOOP"; LOOP=""
SEK=$(( SOLL * BG / 512 ))
START="$(sfdisk -J "$IMG" | python3 -c 'import json,sys; print(json.load(sys.stdin)["partitiontable"]["partitions"][1]["start"])')"
echo "$START,$SEK" | sfdisk -q -N 2 "$IMG"
truncate -s $(( (START + SEK) * 512 )) "$IMG"
LOOP="$(losetup -rfP --show "$IMG")"; e2fsck -fn "${LOOP}p2"; losetup -d "$LOOP"; LOOP=""
ls -lh "$IMG"

echo "== Packen"
xz -T0 -6 -c "$IMG" > "$OUT/$NAME.img.xz"
(cd "$OUT" && sha256sum "$NAME.img.xz" > "$NAME.img.xz.sha256")
echo "== Zugang wie von Jarvis eintragen und wieder lesen (Probe)"
python3 -I "$SRC/tests/pi_image_probe.py" "$OUT/$NAME.img.xz" "$WORK/probe.img"
ls -lh "$OUT"
