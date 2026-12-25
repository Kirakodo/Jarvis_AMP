#!/usr/bin/env bash
# Jarvis-Knoten einrichten: macht einen Raspberry Pi (oder ein anderes Debian/Ubuntu/Armbian-Gerät) ohne Bildschirm
# zur festen Brücke des Jarvis-Servers (USB, WLAN, Bluetooth, GPIO, Heimnetz). Startet von selbst mit dem Gerät.
#
# Am Gerät (als root):
#   curl -fsSL https://raw.githubusercontent.com/Kirakodo/Jarvis_AMP/main/pi/install-knoten.sh | sudo bash
# Danach einrichten: Einrichtungsseite http://<Gerät>/ im Heimnetz, oder sudo jarvis-knoten-setup im Terminal.
#
# Optionen: --source <Repo-Ordner> (statt GitHub)   --image (Bau des SD-Karten-Images: nichts starten)
#           --leicht (kleine/alte Pis: ohne HUD-Dienst, client/knoten_leicht.py; bei unter 800 MB Speicher oder 32 Bit von selbst)
#           --user <Name> (Standard jarvis)   --sha <Commit> (Stand der Quelle, für die Update-Prüfung)
set -euo pipefail

REPO="Kirakodo/Jarvis_AMP" BRANCH="main"
SOURCE="" IMAGE=0 U="jarvis" SHA="" LEICHT=0
while [ $# -gt 0 ]; do
  case "$1" in
    --source) SOURCE="$2"; shift 2 ;;
    --image) IMAGE=1; shift ;;
    --leicht) LEICHT=1; shift ;;
    --user) U="$2"; shift 2 ;;
    --branch) BRANCH="$2"; shift 2 ;;
    --sha) SHA="$2"; shift 2 ;;
    *) shift ;;
  esac
done
[ "$(id -u)" = 0 ] || { echo "Bitte als root starten (sudo)."; exit 1; }
say() { echo; echo "== $* =="; }
if [ "$IMAGE" = 0 ]; then
  [ "$(awk '/MemTotal/{print int($2/1024)}' /proc/meminfo)" -ge 800 ] || LEICHT=1
  [ "$(getconf LONG_BIT)" = 64 ] || LEICHT=1
  [ "$LEICHT" = 0 ] || echo "Kleiner Raspberry Pi: leichte Version (Zustand, USB, WLAN, Bluetooth, GPIO, Befehle)."
fi
export DEBIAN_FRONTEND=noninteractive

say "Systempakete"
apt-get update -qq
PKGS="python3 python3-venv python3-pip curl ca-certificates tar sudo network-manager bluez rfkill iw avahi-daemon usbutils
      openssh-server util-linux python3-psutil python3-serial"
apt-get install -y -qq --no-install-recommends $PKGS
# Raspberry Pi: pinctrl (GPIO) und vcgencmd (Strom/Temperatur)
apt-cache show raspi-utils >/dev/null 2>&1 && apt-get install -y -qq --no-install-recommends raspi-utils || true
if [ "$LEICHT" = 0 ]; then
# Cluster: Texterkennung, damit der Pi beim Lesen gescannter Seiten mithilft
apt-get install -y -qq --no-install-recommends tesseract-ocr tesseract-ocr-deu || echo "Hinweis: tesseract nicht installiert"
# USB-Geräte flashen (Android/MediaTek z. B. Rabbit R1, ESP): adb, fastboot, libusb, pyserial
for p in adb fastboot python3-serial libusb-1.0-0; do apt-get install -y -qq --no-install-recommends "$p" || echo "Hinweis: $p nicht installiert"; done
fi
cat > /etc/udev/rules.d/51-jarvis-knoten.rules <<'EOF'
# Jarvis-Knoten: USB-Geräte ohne root ansprechen (MediaTek-Bootrom/Preloader, Google/Fastboot/ADB)
SUBSYSTEM=="usb", ATTR{idVendor}=="0e8d", MODE="0666"
SUBSYSTEM=="usb", ATTR{idVendor}=="18d1", MODE="0666"
# Amazon Echo (z. B. Echo Spot: Fire OS, Fastboot, TWRP) und MediaTek-Seriell für firebreak
SUBSYSTEM=="usb", ATTR{idVendor}=="1949", MODE="0666"
SUBSYSTEM=="usb", ATTR{idVendor}=="0bb4", ATTR{idProduct}=="0c01", MODE="0666"
SUBSYSTEM=="tty", ATTRS{idVendor}=="0e8d", MODE="0666"
SUBSYSTEM=="tty", ATTRS{idVendor}=="1949", MODE="0666"
EOF

say "Benutzer $U"
if ! id "$U" >/dev/null 2>&1; then
  OLD="$(getent passwd 1000 | cut -d: -f1 || true)"
  if [ "$IMAGE" = 1 ] && [ -n "$OLD" ]; then
    # Raspberry Pi OS bringt einen vorbereiteten Benutzer (UID 1000) mit, der beim ersten Start umbenannt wird: das machen wir jetzt
    usermod -l "$U" -d "/home/$U" -m "$OLD"
    groupmod -n "$U" "$OLD" 2>/dev/null || true
  else
    useradd -m -s /bin/bash "$U"
  fi
  passwd -l "$U" >/dev/null  # ohne Passwort keine Anmeldung; SSH-Passwort setzt die Einrichtung (PI_PASSWORT)
fi
for g in sudo dialout plugdev gpio i2c spi bluetooth netdev video audio input render; do
  getent group "$g" >/dev/null && usermod -aG "$g" "$U"
done
echo "$U ALL=(ALL) NOPASSWD: ALL" > /etc/sudoers.d/010-jarvis-knoten
chmod 440 /etc/sudoers.d/010-jarvis-knoten
H="$(getent passwd "$U" | cut -d: -f6)"

say "Jarvis"
TMP="$(mktemp -d)"; trap 'rm -rf "$TMP"' EXIT
if [ -z "$SOURCE" ]; then
  curl -fsSL "https://codeload.github.com/$REPO/tar.gz/$BRANCH" -o "$TMP/j.tgz"
  tar -xzf "$TMP/j.tgz" -C "$TMP"
  SOURCE="$(find "$TMP" -mindepth 1 -maxdepth 1 -type d | head -1)"
  chmod -R a+rX "$TMP"
fi
SOURCE="$(cd "$SOURCE" && pwd)"
L="$H/.openjarvis/launcher"
if [ "$LEICHT" = 1 ]; then
  runuser -u "$U" -- mkdir -p "$L"
  for f in knoten.py knoten_setup.py knoten_leicht.py; do install -o "$U" -g "$(id -gn "$U")" -m 644 "$SOURCE/client/$f" "$L/$f"; done
  python3 -I "$L/knoten_leicht.py" --aktionen "$SOURCE/server/hud/hud_server.py" "$L/knoten_aktionen.py"
  printf '%s' "$SHA" > "$L/knoten-stand"
  chown "$U:" "$L/knoten_aktionen.py" "$L/knoten-stand"
else
HAD_REMOTE=0; [ -f "$H/.openjarvis/remote.json" ] && HAD_REMOTE=1
ARGS=(--unattended --no-start --no-voice --source "$SOURCE" --branch "$BRANCH")
[ "$HAD_REMOTE" = 1 ] || ARGS+=(--skip-server-check --url https://127.0.0.1:9 --password noch-nicht-eingerichtet)
runuser -u "$U" -- env HOME="$H" bash "$SOURCE/client/install-jarvis.sh" "${ARGS[@]}" \
  || { tail -40 "$H/.openjarvis/launcher/install.log" 2>/dev/null; exit 1; }
[ "$HAD_REMOTE" = 1 ] || rm -f "$H/.openjarvis/remote.json"
if [ -n "$SHA" ]; then printf '%s' "$SHA" > "$H/.openjarvis/hud/VERSION"; chown "$U:" "$H/.openjarvis/hud/VERSION"; fi
# Für ESP/ThinkKira per USB gleich mitbringen (sonst holt Jarvis sie beim ersten Gebrauch)
runuser -u "$U" -- "$H/.openjarvis/venv/bin/python" -m pip install --disable-pip-version-check -q pyserial "esptool>=4.7,<5" || true
# Am Knoten nicht gebraucht: Desktop-Verknüpfungen
rm -f "$H/.local/share/applications/jarvis.desktop" "$H/Desktop/jarvis.desktop"
fi

say "Dienste"
cat > /usr/local/sbin/jarvis-knoten-setup <<EOF
#!/bin/sh
exec /usr/bin/python3 -I $H/.openjarvis/launcher/knoten_setup.py "\$@"
EOF
chmod 755 /usr/local/sbin/jarvis-knoten-setup

cat > /etc/systemd/system/jarvis-knoten.service <<EOF
[Unit]
Description=Jarvis-Knoten (Brücke zum Jarvis-Server)
After=network-online.target
Wants=network-online.target

[Service]
User=$U
Environment=HOME=$H
ExecStart=/usr/bin/python3 -I $H/.openjarvis/launcher/knoten.py
Restart=always
RestartSec=10
# Der HUD-Dienst läuft als eigener Prozess weiter (Updates mit Rollback startet er selbst neu)
KillMode=process

[Install]
WantedBy=multi-user.target
EOF

cat > /etc/systemd/system/jarvis-knoten-setup.service <<EOF
[Unit]
Description=Jarvis-Knoten einrichten (jarvis.txt, Einrichtungsseite, Hotspot)
After=NetworkManager.service
Wants=NetworkManager.service

[Service]
Type=simple
Environment=JARVIS_KNOTEN_USER=$U
ExecStart=/usr/bin/python3 -I $H/.openjarvis/launcher/knoten_setup.py --dienst

[Install]
WantedBy=multi-user.target
EOF

# Vorlage auf der Boot-Partition (am PC lesbar)
for b in /boot/firmware /boot; do
  if [ -f "$b/config.txt" ] || [ -f "$b/cmdline.txt" ]; then
    [ -f "$b/jarvis.txt" ] || cp "$SOURCE/pi/jarvis.txt" "$b/jarvis.txt"
    break
  fi
done

say "SD-Karte schonen"
bash "$SOURCE/server/hud/assets/pi-schonen.sh" || echo "Hinweis: Karte schonen nicht ganz eingestellt"

if [ "$IMAGE" = 1 ]; then
  systemctl enable jarvis-knoten.service jarvis-knoten-setup.service NetworkManager.service avahi-daemon.service
  # Raspberry Pi OS: Benutzer-Abfrage beim ersten Start aus (Benutzer jarvis ist schon da)
  systemctl disable userconfig.service 2>/dev/null || true
  rm -f /etc/systemd/system/multi-user.target.wants/userconfig.service
  echo jarvis-knoten > /etc/hostname
  sed -i 's/^127\.0\.1\.1.*/127.0.1.1\tjarvis-knoten/' /etc/hosts
  grep -q '^127\.0\.1\.1' /etc/hosts || echo -e '127.0.1.1\tjarvis-knoten' >> /etc/hosts
else
  systemctl daemon-reload
  systemctl enable --now jarvis-knoten.service jarvis-knoten-setup.service
fi

say "Fertig"
if [ "$IMAGE" = 1 ]; then
  echo "Image vorbereitet."
elif [ -f "$H/.openjarvis/remote.json" ]; then
  echo "Jarvis-Knoten läuft und ist verbunden. Frag Jarvis: „Welche Knoten gibt es?“"
else
  echo "Jetzt einrichten: sudo jarvis-knoten-setup   (oder im Browser http://$(hostname).local/)"
fi
