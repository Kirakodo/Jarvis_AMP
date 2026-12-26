#!/bin/bash
# Handy-App im Android-Emulator: bleibt sie offen, und installiert sie ein Update nicht, während sie benutzt wird? (Sven 26.12.)
# Aufruf: tests/app_emulator.sh <jarvis.apk mit kleiner Nummer>   Braucht: laufenden Emulator mit Internet, python-Pakete aus ci-requirements.
# Das Update kommt echt aus dem Release android-app, die APK muss deshalb mit demselben Schlüssel gebaut sein.
set -u
APK="$1"; P=de.devsven.jarvis; W=$(mktemp -d); ROOT=$(cd "$(dirname "$0")/.." && pwd); F=0
soll() { if [ "$1" = 1 ]; then echo "OK   $2"; else echo "FEHL $2"; F=1; fi; }
ver() { adb shell dumpsys package $P | grep -m1 versionName | tr -d '\r' | cut -d= -f2; }
pid() { adb shell pidof $P | tr -d '\r'; }
offen() { adb shell dumpsys activity activities | grep -E "ResumedActivity" | grep -q "$P/.MainActivity" && echo 1 || echo 0; }
# Was die App gerade an Last macht: CPU, Kamera, Mikrofon, Wachhalten (nur Anzeige)
last() {
  echo "--- Last: $1"
  adb shell top -b -n 2 -d 10 -o PID,%CPU,RES,NAME -m 12 | tail -12
  adb shell dumpsys media.camera | grep -iE "Active Camera Clients|Client Package" | head -5
  adb shell dumpsys audio | grep -iE "rec start|rec stop|rec update" | grep "$P" | tail -5
  adb shell dumpsys power | grep -E "WAKE_LOCK|WakeLock" | grep -iE "jarvis" | head -5
  adb shell dumpsys activity processes | grep -c "$P" | sed 's/^/Zeilen im Prozess-Verzeichnis: /'
}
job() { adb shell cmd jobscheduler run -f $P 4711; }

openssl req -x509 -newkey rsa:2048 -nodes -days 2 -subj /CN=jarvis-test -keyout "$W/k.pem" -out "$W/c.pem" 2>/dev/null
FP=$(openssl x509 -in "$W/c.pem" -noout -fingerprint -sha256 | cut -d= -f2 | tr -d :)
cp -r "$ROOT/server/hud" "$W/hud"; echo 0 > "$W/hud/autoupdate.flag"
(cd "$W/hud" && JARVIS_HUD_PORT=8765 JARVIS_HUD_CERT="$W/c.pem" JARVIS_HUD_KEY="$W/k.pem" HF_HUB_OFFLINE=1 exec python3 hud_server.py > "$W/hud.log" 2>&1) &
SRV=$!
trap 'kill $SRV 2>/dev/null' EXIT
for _ in $(seq 60); do curl -skf -o /dev/null https://127.0.0.1:8765/stats && break; sleep 1; done

adb install -r -g -i $P "$APK"
adb shell appops set $P REQUEST_INSTALL_PACKAGES allow
adb logcat -c
ALT=$(ver)
adb shell am start -W -n $P/.MainActivity --es einrichten_url https://10.0.2.2:8765 --es einrichten_fp "$FP"
last "direkt nach dem Start"
sleep 30
last "offen, eingeschwungen"
P1=$(pid); echo "Version $ALT, Prozess $P1"
soll "$(offen)" "App ist nach 45 s noch offen"
job; sleep 40
soll "$([ "$(ver)" = "$ALT" ] && [ "$(pid)" = "$P1" ] && offen || echo 0)" "Update kommt, während Jarvis offen ist: App bleibt offen (Version $(ver), Prozess $(pid))"
adb exec-out screencap -p > "${BILD:-$W/bild.png}"
adb shell input keyevent KEYCODE_HOME; sleep 70
last "im Hintergrund"
job; sleep 40
soll "$([ "$(ver)" != "$ALT" ] && echo 1 || echo 0)" "Jarvis zu: Update wird nachgeholt (Version $(ver))"
adb shell am start -W -n $P/.MainActivity; sleep 30
P2=$(pid); last "neue Version"; sleep 5
soll "$([ -n "$P2" ] && [ "$(pid)" = "$P2" ] && offen || echo 0)" "Neue Version $(ver) startet und bleibt offen"
adb logcat -d -b crash,main | grep -E "JarvisAbsturz|FATAL EXCEPTION|$P.*(died|crash)" | tail -40
soll "$(adb logcat -d -b crash | grep -q "$P" && echo 0 || echo 1)" "kein Absturz im Android-Protokoll"
exit $F
