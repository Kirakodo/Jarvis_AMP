#!/usr/bin/env bash
# Jarvis-Fernsteuerung auf einem Raspberry Pi (oder anderem Linux mit Bildschirm) einrichten.
# Den fertigen Befehl (mit Server-Adresse) zeigt das Jarvis-HUD: Fernsteuerung -> Gerät hinzufügen -> Raspberry Pi / Linux.
# Aufruf: curl -fsSL https://raw.githubusercontent.com/Kirakodo/Jarvis_AMP/main/server/fern/install-pi.sh | bash -s -- --url <Adresse> [--fp <Fingerabdruck>]
set -euo pipefail

URL="" FP="" NAME=""
while [ $# -gt 0 ]; do
  case "$1" in
    --url) URL="$2"; shift 2 ;;
    --fp) FP="$2"; shift 2 ;;
    --name) NAME="$2"; shift 2 ;;
    *) shift ;;
  esac
done

echo "== Jarvis-Fernsteuerung einrichten =="
if [ -z "$URL" ]; then read -r -p "Jarvis-Adresse (wie im Browser, mit https://): " URL </dev/tty; fi
read -r -s -p "HUD-Passwort von Jarvis: " PW </dev/tty; echo
if [ -z "$NAME" ]; then
  DEF="$(tr -d '\0' </proc/device-tree/model 2>/dev/null || hostname)"
  read -r -p "Name in Jarvis [$DEF]: " NAME </dev/tty || true
  NAME="${NAME:-$DEF}"
fi

echo "== Pakete =="
PKG="python3 python3-pil xdotool x11-xserver-utils"
if [ -n "${WAYLAND_DISPLAY:-}" ]; then PKG="$PKG grim wtype wlr-randr ydotool"; fi
if command -v apt-get >/dev/null; then
  sudo apt-get update -qq || true
  for p in $PKG; do sudo apt-get install -y -qq "$p" >/dev/null 2>&1 || echo "  Hinweis: $p nicht installiert"; done
else
  echo "Kein apt: bitte selbst installieren: $PKG"
fi

DIR="$HOME/.local/share/jarvis"
mkdir -p "$DIR" "$HOME/.config/autostart"
curl -fsSL https://raw.githubusercontent.com/Kirakodo/Jarvis_AMP/main/server/fern/fern_host.py -o "$DIR/fern_host.py"
chmod +x "$DIR/fern_host.py"

CONF="$HOME/.config/jarvis-fern.json"
rm -f "$HOME/.config/jarvis-fern.pem"
OLD_ID=""
if [ -f "$CONF" ]; then OLD_ID="$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1])).get("id",""))' "$CONF" 2>/dev/null || true)"; fi
URL="$URL" PW="$PW" FP="$FP" NAME="$NAME" OLD_ID="$OLD_ID" python3 - "$CONF" <<'EOF'
import json, os, sys
c = {"url": os.environ["URL"].rstrip("/"), "passwort": os.environ["PW"], "fingerprint": os.environ["FP"], "name": os.environ["NAME"]}
if os.environ.get("OLD_ID"):
    c["id"] = os.environ["OLD_ID"]
open(sys.argv[1], "w").write(json.dumps(c, indent=2, ensure_ascii=False))
EOF
chmod 600 "$CONF"

# Start mit der grafischen Sitzung (X11 und Wayland: XDG-Autostart)
cat > "$HOME/.config/autostart/jarvis-fern.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=Jarvis Fernsteuerung
Exec=sh -c 'python3 $DIR/fern_host.py >> $DIR/fern.log 2>&1'
X-GNOME-Autostart-enabled=true
NoDisplay=true
EOF

pkill -f "$DIR/fern_host.py" 2>/dev/null || true
if [ -n "${DISPLAY:-}${WAYLAND_DISPLAY:-}" ]; then
  nohup python3 "$DIR/fern_host.py" >> "$DIR/fern.log" 2>&1 &
  echo "Läuft. In Jarvis erscheint „$NAME“ unter Fernsteuerung (Protokoll: $DIR/fern.log)."
else
  echo "Fertig. Startet automatisch mit dem Desktop (nach dem nächsten Anmelden/Neustart)."
fi
if [ -n "${WAYLAND_DISPLAY:-}" ]; then
  echo "Hinweis Wayland: Für volle Maussteuerung am Raspberry Pi besser X11 nehmen:"
  echo "  sudo raspi-config -> 6 Advanced Options -> A6 Wayland -> W1 X11 -> neu starten"
fi
