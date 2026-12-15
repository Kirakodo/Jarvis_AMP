#!/usr/bin/env bash
# Umschalter jarvis-android-ctl (aus redroid-setup.sh) mit Google Play: Docker, Download und Android werden nachgebaut.
# Prüft: Abbild mit Google Play wird gebaut (einmal), Container startet damit, Daten getrennt (-gp), Android-ID wird
# ausgelesen, Ausschalten nimmt das normale Abbild, Android 16 wird abgelehnt, Zurücksetzen löscht auch die -gp-Daten.
# Aufruf: bash tests/android_gplay_ctl_test.sh
set -uo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
T="$(mktemp -d)"; trap 'rm -rf "$T"' EXIT
mkdir -p "$T/bin" "$T/ctl" "$T/etc" "$T/zip/system/product/app/Phonesky"
echo apk > "$T/zip/system/product/app/Phonesky/Phonesky.apk"
(cd "$T/zip" && python3 -m zipfile -c "$T/gapps.zip" system)
MD5="$(md5sum "$T/gapps.zip" | cut -d' ' -f1)"
cat > "$T/bin/docker" <<EOF
#!/bin/bash
echo "docker \$*" >> "$T/docker.log"
case "\$1" in
  image) [[ "\$*" == *jarvis.base* ]] && { cat "$T/label" 2>/dev/null; exit 0; }; echo sha256:base1 ;;
  exec) [[ "\$*" == *boot_completed* ]] && echo 1 ;;
  build) echo -n sha256:base1 > "$T/label"; ls -R "\${@: -1}/system" >> "$T/docker.log" ;;
  network) echo 172.17.0.1 ;;
esac
exit 0
EOF
cat > "$T/bin/curl" <<EOF
#!/bin/bash
while [[ \$# -gt 0 ]]; do [[ \$1 == -o ]] && cp "$T/gapps.zip" "\$2"; shift; done
EOF
printf '#!/bin/bash\n' > "$T/bin/sleep"
chmod +x "$T"/bin/*
awk '/^cat > \/usr\/local\/sbin\/jarvis-android-ctl/{f=1;next}/^JARVIS_CTL_SCRIPT/{f=0}f' "$ROOT/server/android/redroid-setup.sh" \
  | sed -e "s#^CTL=/var/lib/jarvis-android-ctl#CTL=$T/ctl#" -e '/etc\/jarvis-android.conf ]]/d' \
        -e "s#/etc/jarvis-android#$T/etc/jarvis-android#g" -e "s#/var/lib/jarvis-android#$T/var/jarvis-android#g" \
        -e 's#"$(stat -c %u "$CTL")" != 0 ||##' -e "s#[0-9a-f]\{32\}\" ;;#$MD5\" ;;#" > "$T/ctl.sh"
fail=0
check() { if eval "$1"; then echo "OK   $2"; else echo "FEHL $2"; fail=1; fi; }
run() { printf "$1" > "$T/ctl/request"; PATH="$T/bin:$PATH" bash "$T/ctl.sh" request >/dev/null 2>&1; }
st() { grep -E "^$1=" "$T/ctl/status" | cut -d= -f2-; }

run 'action=start\nversion=13.0.0\n'
check '[[ $(st state) == running && $(st gplay) == 0 && $(st gp_ok) == 1 ]]' "Standard ohne Google Play, Status meldet gp_ok"
check '! grep -q "docker build" "$T/docker.log"' "ohne Google Play wird nichts gebaut"
run 'action=start\ngplay=1\n'
check '[[ $(st gplay) == 1 && $(st msg) == *"mit Google Play"* ]]' "Google Play an"
check 'grep -q "docker build -q -t jarvis-redroid:13.0.0-gplay" "$T/docker.log" && grep -q Phonesky.apk "$T/docker.log"' "Abbild mit Play Store gebaut"
check 'grep "run -d" "$T/docker.log" | tail -1 | grep -q "jarvis-android-gp:/data .*jarvis-redroid:13.0.0-gplay .*ro.setupwizard.mode=DISABLED"' "Container mit eigenem Abbild und getrennten Daten"
check 'grep -q "^GP=1" "$T/etc/jarvis-android.env"' "Einstellung gespeichert"
run 'action=start\n'
check '[[ $(grep -c "docker build" "$T/docker.log") == 1 ]]' "zweiter Start baut nicht neu"
mkdir -p "$T/var/jarvis-android-gp/data/com.google.android.gsf/databases"
python3 -c "import sqlite3,sys; c=sqlite3.connect(sys.argv[1]); c.execute('create table main(name,value)'); c.execute(\"insert into main values('android_id','3912345678901234567')\"); c.commit()" \
  "$T/var/jarvis-android-gp/data/com.google.android.gsf/databases/gservices.db"
run 'action=gsf\n'
check '[[ $(st gsf) == 3912345678901234567 && $(st state) == running ]]' "Android-ID ausgelesen"
run 'action=start\ngplay=0\n'
check '[[ $(st gplay) == 0 ]] && grep "run -d" "$T/docker.log" | tail -1 | grep -q "jarvis-android:/data .*redroid/redroid:13.0.0-latest"' "aus: normales Abbild, alte Daten"
run 'action=start\nversion=16.0.0\ngplay=1\n'
check '[[ $(st msg) == *"nicht"* ]] && ! grep -q "^VER=16" "$T/etc/jarvis-android.env"' "Android 16 + Google Play abgelehnt"
run 'action=reset\n'
check '[[ ! -d $T/var/jarvis-android-gp ]]' "Zurücksetzen löscht auch die Google-Play-Daten"
exit $fail
