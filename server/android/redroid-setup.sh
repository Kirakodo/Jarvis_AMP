#!/usr/bin/env bash
# Jarvis Android-Handy: richtet Redroid (Android im Docker-Container) auf dem Server ein.
# Einmalig als root ausfuehren (SSH oder Konsole des Hosters):
#   curl -fsSL https://raw.githubusercontent.com/Kirakodo/Jarvis_AMP/main/server/android/redroid-setup.sh | bash
# Nochmal ausfuehren ist harmlos (aktualisiert nur, Apps und Daten bleiben).
# Danach stellt Jarvis Android-Version und Bildschirmgroesse selbst um (HUD: Android > Geraete), ueber den hier
# installierten Umschalter /usr/local/sbin/jarvis-android-ctl (systemd, wartet auf <Jarvis-Daten>/ctl/android/request).
# Jarvis muss dabei laufen (AMP-Instanz gestartet): Das Skript sucht den Jarvis-Prozess und findet so den Auftragsordner,
# auch wenn AMP Jarvis in einem Container laufen laesst.
# Standard: kein Handy. Handys (bis 5) legt Jarvis an (HUD: Android > Geraete); jedes laesst sich ganz loeschen.
# Google Play je Handy als Option (Standard aus): der Umschalter baut dafuer ein Abbild mit MindTheGapps (Android 12-15).
set -euo pipefail
NAME=jarvis-android
LEGACY=/var/lib/jarvis-android-ctl

[[ $EUID -eq 0 ]] || { echo "Bitte als root ausfuehren (z. B. mit sudo)."; exit 1; }
command -v docker >/dev/null || { echo "Docker fehlt. Bitte zuerst Docker installieren."; exit 1; }

# Auftragsordner in den Jarvis-Daten (data/ctl/android). Laeuft Jarvis in einem Container (AMP "Container verwenden"),
# sieht es /var/lib des Servers nicht: Dann wird der Pfad im Container ueber docker inspect auf den Server-Pfad umgerechnet.
hud_pid() { pgrep -f 'python[0-9.]* .*hud_server\.py' | head -1 || true; }
hud_ctl() {  # $1 = windows|android, gibt den Server-Pfad aus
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
PID="$(hud_pid)"
if [[ -z $PID ]]; then
  echo "FEHLER: Jarvis laeuft gerade nicht. Bitte in AMP die Jarvis-Instanz starten, 1 Minute warten und das Skript erneut ausfuehren."
  exit 1
fi
CTL="$(hud_ctl android)" || { echo "FEHLER: Den Datenordner von Jarvis im Container nicht gefunden (docker inspect)."; exit 1; }

echo "[1/3] Android-Kernel-Modul (binder)"
# Je Handy drei Geraete: Handy 1 binder/hwbinder/vndbinder, Handy N binderN/hwbinderN/vndbinderN (N = 2 bis 5).
DEVS="binder,hwbinder,vndbinder"; for i in 2 3 4 5; do DEVS="$DEVS,binder$i,hwbinder$i,vndbinder$i"; done
if ! grep -qw binder /proc/filesystems && [[ ! -e /dev/binder ]]; then
  modprobe binder_linux devices="$DEVS" 2>/dev/null || {
    echo "  binder fehlt im Kernel. Versuche das Kernel-Zusatzpaket ..."
    apt-get update -qq && apt-get install -y -qq "linux-modules-extra-$(uname -r)" 2>/dev/null || true
    modprobe binder_linux devices="$DEVS" || {
      echo "FEHLER: Der Kernel dieses Servers hat kein binder-Modul ($(uname -r))."
      echo "Bei vielen Hostern hilft ein Standard-Debian-Kernel (apt install linux-image-amd64, neu starten)."
      exit 1; }
  }
fi
# Fehlen Geraete (aelteres Skript oder Modul ohne Angabe geladen): alle Android-Handys kurz stoppen, Modul neu laden.
if ! grep -qw binder /proc/filesystems && [[ ! -e /dev/hwbinder || ! -e /dev/vndbinder || ! -e /dev/vndbinder5 ]]; then
  echo "  binder neu laden (Geraete fuer weitere Handys fehlen, Android startet danach neu) ..."
  for c in $(docker ps -a --format '{{.Names}}' | grep -E '^jarvis-android(-[2-5])?$' || true); do docker rm -f "$c" >/dev/null 2>&1 || true; done
  rmmod binder_linux 2>/dev/null || true
  modprobe binder_linux devices="$DEVS" || { echo "FEHLER: binder laesst sich nicht neu laden. Bitte Server neu starten und das Skript nochmal ausfuehren."; exit 1; }
fi
modprobe ashmem_linux 2>/dev/null || true   # nur alte Kernel, neue brauchen es nicht
echo binder_linux > /etc/modules-load.d/jarvis-android.conf
echo "options binder_linux devices=\"$DEVS\"" > /etc/modprobe.d/jarvis-android.conf
# Android-Dienste laufen im Container nicht als root: Die Geraete muessen fuer alle les-/schreibbar sein
# (sonst "Opening /dev/binder failed: Permission denied"). Die udev-Regel haelt das nach einem Neustart.
echo 'KERNEL=="binder*", MODE="0666"
KERNEL=="hwbinder*", MODE="0666"
KERNEL=="vndbinder*", MODE="0666"' > /etc/udev/rules.d/99-jarvis-android.rules
chmod 666 /dev/binder* /dev/hwbinder* /dev/vndbinder* 2>/dev/null || true
ls -l /dev/binder /dev/hwbinder /dev/vndbinder 2>/dev/null | sed 's/^/  /' || true
echo "  binder ist da (bleibt nach Neustart)."


echo "[2/3] Umschalter fuer Version, Bildschirm und weitere Handys einrichten"
# Jarvis darf nur Auftraege in $CTL ablegen; geprueft und ausgefuehrt wird als root. Rechte ueber die Zahl (UID/GID),
# denn im Container hat der Jarvis-Benutzer auf dem Server oft keinen Namen.
JU="$(awk '/^Uid:/{print $2}' "/proc/$PID/status")"; JG="$(awk '/^Gid:/{print $2}' "/proc/$PID/status")"
mkdir -p "$CTL"; chmod 755 "$(dirname "$CTL")"
if [[ -L $CTL || "$(realpath "$CTL")" != "$CTL" ]]; then echo "FEHLER: $CTL ist ein Verweis. Bitte pruefen und loeschen."; exit 1; fi
if [[ -d $LEGACY && $LEGACY != "$CTL" ]]; then   # aeltere Einrichtung: Status mitnehmen
  cp -a "$LEGACY"/. "$CTL"/ 2>/dev/null || true; rm -f "$CTL"/request* "$CTL"/lock; rm -rf "$LEGACY"
fi
chown root:"$JG" "$CTL"; chmod 2770 "$CTL"
find "$CTL" -maxdepth 1 -type f -exec chgrp "$JG" {} +   # Schluessel muss Jarvis lesen koennen
printf 'CTL=%q\n' "$CTL" > /etc/jarvis-android.conf; chmod 644 /etc/jarvis-android.conf
echo "  Jarvis: Prozess $PID, Benutzer $JU, Gruppe $JG$(grep -qE '[0-9a-f]{64}' "/proc/$PID/cgroup" && echo ', laeuft im Container')"
echo "  Auftragsordner: $CTL"
cat > /usr/local/sbin/jarvis-android-ctl <<'JARVIS_CTL_SCRIPT'
#!/usr/bin/env bash
# Jarvis Android-Umschalter (installiert von redroid-setup.sh). Bis zu 5 Handys (1 bis 5).
#   jarvis-android-ctl [N]      Handy N (Standard 1) mit der gespeicherten Einstellung (neu) starten
#   jarvis-android-ctl request  Auftraege von Jarvis aus $CTL/request[-N] pruefen und ausfuehren
# Handy 1: Container jarvis-android, Port 5555, Daten /var/lib/jarvis-android[-VERSION]
# Handy N: Container jarvis-android-N, Port 5554+N, Daten /var/lib/jarvis-android-hN[-VERSION]
set -uo pipefail
CTL=/var/lib/jarvis-android-ctl
[[ -r /etc/jarvis-android.conf ]] && . /etc/jarvis-android.conf   # Auftragsordner in den Jarvis-Daten (vom Einrichtungs-Skript)
# Der Ordner gehoert root (Jarvis darf nur hineinschreiben). Ist er ein Verweis oder gehoert jemand anderem: nichts tun.
if [[ ! -d $CTL || -L $CTL || "$(stat -c %u "$CTL")" != 0 || "$(realpath "$CTL")" != "$CTL" ]]; then
  echo "Auftragsordner $CTL fehlt oder ist nicht sicher. Bitte redroid-setup.sh erneut ausfuehren." >&2; exit 1
fi
put() {  # put NAME < Inhalt: neue Datei (mktemp) und umbenennen, so folgt root nie einem Verweis im Auftragsordner
  local t; t="$(mktemp "$CTL/.w.XXXXXX")" || return 1
  cat > "$t"; chmod 644 "$t"; mv -f "$t" "$CTL/$1"
}
inst() {  # inst <N>: Name, Dateien und gespeicherte Einstellung von Handy N
  N="$1"
  if (( N == 1 )); then NAME=jarvis-android; ENVF=/etc/jarvis-android.env; STF="$CTL/status"; BASE=/var/lib/jarvis-android
  else NAME="jarvis-android-$N"; ENVF="/etc/jarvis-android-$N.env"; STF="$CTL/status-$N"; BASE="/var/lib/jarvis-android-h$N"; fi
  PORT=$((5554 + N)); VER=13.0.0; W=720; H=1280; DPI=320; GP=0
  [[ -f $ENVF ]] && source "$ENVF"
  [[ "$GP" == 1 ]] || GP=0
  return 0
}
# ---- Google Play (Option je Handy, Standard aus) ----
# Redroid hat keine Google-Dienste. Mit GP=1 baut der Umschalter einmal je Version ein eigenes Abbild
# jarvis-redroid:<VERSION>-gplay = Redroid + MindTheGapps (Play Store, Play-Dienste), wie ayasa520/redroid-script.
# Das Handy ist danach nicht "Play Protect zertifiziert": Die Android-ID (GSF-ID) muss einmal bei Google
# registriert werden (https://www.google.com/android/uncertified/). Der Umschalter liest sie aus und legt sie in den Status.
GP_DIR=/var/lib/jarvis-android-gplay
gp_arch() { case "$(uname -m)" in x86_64|amd64) echo x86_64 ;; aarch64|arm64) echo arm64 ;; *) echo "" ;; esac; }
gp_zip() {  # gp_zip <VERSION> -> "URL MD5" (leer = diese Version hat kein Google Play)
  local a; a="$(gp_arch)"; local R=https://github.com/s1204IT/MindTheGappsBuilder/releases/download
  case "${1%_64only}-$a" in
    12.0.0-x86_64) echo "$R/20240619/MindTheGapps-12.1.0-x86_64-20240619.zip 05d6e99b6e6567e66d43774559b15fbd" ;;
    12.0.0-arm64)  echo "$R/20240619/MindTheGapps-12.1.0-arm64-20240619.zip 94dd174ff16c2f0006b66b25025efd04" ;;
    13.0.0-x86_64) echo "$R/20240226/MindTheGapps-13.0.0-x86_64-20240226.zip eee87a540b6e778f3a114fff29e133aa" ;;
    13.0.0-arm64)  echo "$R/20240226/MindTheGapps-13.0.0-arm64-20240226.zip ebdf35e17bc1c22337762fcf15cd6e97" ;;
    14.0.0-x86_64) echo "$R/20240226/MindTheGapps-14.0.0-x86_64-20240226.zip a827a84ccb0cf5914756e8561257ed13" ;;
    14.0.0-arm64)  echo "$R/20240226/MindTheGapps-14.0.0-arm64-20240226.zip a0905cc7bf3f4f4f2e3f59a4e1fc789b" ;;
    15.0.0-x86_64) echo "$R/20250330/MindTheGapps-15.0.0-x86_64-20250330.zip e54694828bd74e9066b2534a9675c31e" ;;
    15.0.0-arm64)  echo "$R/20250330/MindTheGapps-15.0.0-arm64-20250330.zip 79acb62f0f7c66b0f0bcadae5624f3d1" ;;
    *) echo "" ;;
  esac
}
img_of() { if (( GP )); then echo "jarvis-redroid:${VER}-gplay"; else echo "redroid/redroid:${VER}-latest"; fi; }
gp_unzip() {  # gp_unzip <zip> <ziel>
  if command -v python3 >/dev/null; then python3 -m zipfile -e "$1" "$2"
  elif command -v unzip >/dev/null; then unzip -q -o "$1" -d "$2"
  else apt-get install -y -qq unzip >/dev/null 2>&1 && unzip -q -o "$1" -d "$2"; fi
}
gp_build() {  # Abbild mit Google Play bauen (nur wenn es fehlt oder das Redroid-Abbild neuer ist). Vorher: docker pull der Basis.
  local base="redroid/redroid:${VER}-latest" img; img="$(img_of)"
  local bid; bid="$(docker image inspect -f '{{.Id}}' "$base" 2>/dev/null)" || return 1
  [[ "$(docker image inspect -f '{{index .Config.Labels "jarvis.base"}}' "$img" 2>/dev/null)" == "$bid" ]] && return 0
  local z url md5; z="$(gp_zip "$VER")"; [[ -n $z ]] || { status error "Google Play gibt es fuer Android $VER nicht (moeglich: 12 bis 15)"; return 1; }
  read -r url md5 <<<"$z"
  mkdir -p "$GP_DIR"; chmod 700 "$GP_DIR"
  local f="$GP_DIR/${url##*/}"
  if [[ ! -f $f || "$(md5sum "$f" | cut -d' ' -f1)" != "$md5" ]]; then
    status working "Lade Google Play fuer Android $VER (ca. 200 MB) ..."
    curl -fsSL --retry 3 -o "$f.part" "$url" || { rm -f "$f.part"; status error "Google Play konnte nicht geladen werden"; return 1; }
    [[ "$(md5sum "$f.part" | cut -d' ' -f1)" == "$md5" ]] || { rm -f "$f.part"; status error "Google-Play-Download ist beschaedigt (Pruefsumme)"; return 1; }
    mv -f "$f.part" "$f"
  fi
  status working "Baue Android $VER mit Google Play ..."
  local b="$GP_DIR/build-$VER"; rm -rf "$b"; mkdir -p "$b/x"
  gp_unzip "$f" "$b/x" >/dev/null || { status error "Google Play laesst sich nicht entpacken"; return 1; }
  [[ -d $b/x/system ]] || { status error "Google-Play-Paket ohne system-Ordner"; return 1; }
  mv "$b/x/system" "$b/system"; rm -rf "$b/x"
  chmod -R u=rwX,go=rX "$b/system"
  printf 'FROM %s\nCOPY system /system\nLABEL jarvis.base="%s"\n' "$base" "$bid" > "$b/Dockerfile"
  docker build -q -t "$img" "$b" >/dev/null || { status error "Abbild mit Google Play laesst sich nicht bauen"; return 1; }
  rm -rf "$b"
  return 0
}
gp_id() {  # Android-ID (GSF-ID) zum Registrieren bei Google, leer wenn (noch) keine. $1 = Datenordner
  local db="$1/data/com.google.android.gsf/databases/gservices.db" id=""
  if [[ -f $db ]] && command -v python3 >/dev/null; then
    id="$(python3 - "$db" <<'PYGSF' 2>/dev/null
import sqlite3, sys
c = sqlite3.connect("file:" + sys.argv[1] + "?mode=ro", uri=True)
r = c.execute("select value from main where name='android_id'").fetchone()
print(r[0] if r else "")
PYGSF
)"
  fi
  [[ -z $id ]] && id="$(docker exec "$NAME" sh -c "sqlite3 /data/data/com.google.android.gsf/databases/gservices.db \"select value from main where name='android_id';\"" 2>/dev/null)"
  tr -cd '0-9' <<<"$id"
}
datadir() { local d="$BASE"; [[ "$VER" != 13.0.0 ]] && d="$BASE-$VER"; (( GP )) && d="$d-gp"; echo "$d"; }
MANUAL=0   # 1 = im HUD von Hand ausgeschaltet (bleibt aus, auch wenn AMP startet)
status() {  # status <state> <meldung>
  printf 'state=%s\nmsg=%s\nhandy=%s\nmulti=1\nfollow=1\nmanual=%s\nversion=%s\nwidth=%s\nheight=%s\ndpi=%s\ngp_ok=1\ngplay=%s\ngsf=%s\nt=%s\n' "$1" "$2" "$N" "$MANUAL" "$VER" "$W" "$H" "$DPI" "$GP" "${GSF:-}" "$(date +%s)" | put "${STF##*/}"; echo "  Handy $N: $2"
}
ok_num() { [[ "$1" =~ ^[0-9]+$ ]] && (( $1 >= $2 && $1 <= $3 )); }
start() {
  local data; data="$(datadir)"   # jede Version hat eigene Apps und Daten, mit Google Play ebenfalls getrennt
  GSF=""
  status working "Lade Android $VER (beim ersten Mal ca. 1 GB) ..."
  docker pull -q "redroid/redroid:${VER}-latest" >/dev/null || { status error "Android $VER konnte nicht geladen werden"; return 1; }
  if (( GP )); then gp_build || return 1; fi
  local gpargs=(); (( GP )) && gpargs=(ro.setupwizard.mode=DISABLED)
  chmod 666 /dev/binder* /dev/hwbinder* /dev/vndbinder* 2>/dev/null || true
  # Jedes Handy braucht eigene binder-Geraete (zwei Androids auf einem Geraet stoeren sich). Handy N bekommt binderN usw.
  local devs=()
  if (( N > 1 )) && ! grep -qw binder /proc/filesystems; then
    local d
    for d in binder hwbinder vndbinder; do
      [[ -e /dev/$d$N ]] || { status error "Geraet /dev/$d$N fehlt: Einrichtungs-Skript bitte noch einmal als root ausfuehren"; return 1; }
      devs+=(-v "/dev/$d$N:/dev/$d")
    done
  fi
  status working "Starte Android $VER$( (( GP )) && echo ' mit Google Play') (${W}x${H}, ${DPI} dpi) ..."
  docker rm -f "$NAME" >/dev/null 2>&1 || true
  mkdir -p "$data"
  # ADB nur intern erreichbar (localhost + Docker-Netz), NICHT aus dem Internet.
  local gw; gw="$(docker network inspect bridge -f '{{range .IPAM.Config}}{{.Gateway}}{{end}}' 2>/dev/null)"
  # use_memfd: neue Kernel (ab 5.18, z. B. Debian 12 mit 6.1) haben kein ashmem mehr. Ohne diese Angabe bootet Android nicht.
  docker run -d --name "$NAME" --restart no --privileged \
    -v "$data:/data" ${devs[@]+"${devs[@]}"} -p "127.0.0.1:$PORT:5555" -p "${gw:-172.17.0.1}:$PORT:5555" \
    "$(img_of)" \
    androidboot.redroid_width="$W" androidboot.redroid_height="$H" androidboot.redroid_dpi="$DPI" \
    androidboot.redroid_gpu_mode=guest androidboot.redroid_fps=30 androidboot.use_memfd=true ${gpargs[@]+"${gpargs[@]}"} >/dev/null \
    || { status error "Container startet nicht"; return 1; }
  # AMP-Instanzen in eigenen Docker-Netzen: Container dazuhaengen (Adresse jarvis-android[-N]:5555)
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
  printf 'VER=%s\nW=%s\nH=%s\nDPI=%s\nGP=%s\n' "$VER" "$W" "$H" "$DPI" "$GP" > "$ENVF"
  (( GP )) && GSF="$(gp_id "$data")"
  status running "Android $VER laeuft$( (( GP )) && echo ' mit Google Play') (${W}x${H}, ${DPI} dpi)"
}
start_or_back() {  # start_or_back <alte Einstellung>
  local old="$1"
  start && return 0
  if [[ -n "$old" && "$old" != "$VER $W $H $DPI $GP" ]]; then
    read -r VER W H DPI GP <<<"$old"
    echo "  Zurueck auf die vorherige Einstellung ..."
    start && status error "Umstellen ging nicht, Android $VER laeuft wieder"
  fi
  return 1
}
handle() {  # handle <auftragsdatei> <N>
  local f="$1" REQ act NV NW NH ND NG old
  REQ="$(head -c 2000 "$f")"; rm -f "$f"
  inst "$2"
  get() { grep -E "^$1=" <<<"$REQ" | tail -1 | cut -d= -f2- | tr -cd "$2"; }
  act="$(get action 'a-z')"; act="${act:-start}"
  case "$act" in
    stop)
      docker rm -f "$NAME" >/dev/null 2>&1 || true
      MANUAL=1; status stopped "Handy $N ist ausgeschaltet (Apps und Daten bleiben)"; return 0 ;;
    delete)
      docker rm -f "$NAME" >/dev/null 2>&1 || true
      rm -rf "$BASE" "$BASE"-gp "$BASE"-[0-9]*
      rm -f "$ENVF" "$STF"; echo "  Handy $N geloescht"; return 0 ;;
    reset)   # Zuruecksetzen: alle Apps, Daten und Einstellungen DIESES Handys (alle Versionen) loeschen, frisch starten
      docker rm -f "$NAME" >/dev/null 2>&1 || true
      rm -rf "$BASE" "$BASE"-gp "$BASE"-[0-9]*
      echo "  Handy $N: alle Daten geloescht"
      start; return $? ;;
    gsf)     # Android-ID fuer die Google-Registrierung jetzt auslesen
      [[ -f "$STF" ]] || return 0
      MANUAL="$(grep -E '^manual=' "$STF" | cut -d= -f2)"; MANUAL="${MANUAL:-0}"
      local st0 msg0; st0="$(grep -E '^state=' "$STF" | cut -d= -f2)"; msg0="$(grep -E '^msg=' "$STF" | cut -d= -f2-)"
      GSF=""; (( GP )) && GSF="$(gp_id "$(datadir)")"
      status "${st0:-running}" "${msg0:-Android $VER}"; return 0 ;;
    start) ;;
    *) status error "Unbekannter Auftrag: $act"; return 1 ;;
  esac
  NV="$(get version '0-9._a-z')"; NW="$(get width '0-9')"; NH="$(get height '0-9')"; ND="$(get dpi '0-9')"
  NG="$(get gplay '01')"
  NV="${NV:-$VER}"; NW="${NW:-$W}"; NH="${NH:-$H}"; ND="${ND:-$DPI}"; NG="${NG:0:1}"; NG="${NG:-$GP}"
  case "$NV" in 8.1.0|9.0.0|10.0.0|11.0.0|1[2-6].0.0|1[2-6].0.0_64only) ;; *) status error "Ungueltige Android-Version: $NV"; return 1 ;; esac
  if ! ok_num "$NW" 320 2560 || ! ok_num "$NH" 320 2560 || ! ok_num "$ND" 120 640; then status error "Ungueltige Bildschirmgroesse"; return 1; fi
  if [[ "$NG" == 1 && -z "$(gp_zip "$NV")" ]]; then status error "Google Play gibt es fuer Android $NV nicht (moeglich: 12 bis 15, x86_64/arm64)"; return 1; fi
  old=""; [[ -f $ENVF ]] && old="$VER $W $H $DPI $GP"
  VER="$NV"; W="$NW"; H="$NH"; DPI="$ND"; GP="$NG"
  start_or_back "$old"
}
if [[ "${1:-}" == follow ]]; then
  # Mit AMP mitlaufen (Timer alle 30 s): Jarvis (HUD) schreibt alle 20 s einen Herzschlag nach $CTL/alive (Inhalt = App-Version).
  #  - Herzschlag juenger als 90 s: AMP laeuft -> alle Handys starten (ausser von Hand ausgeschaltete).
  #    Neue App-Version (AMP-Update): Android-Images neu laden, Container mit neuem Image neu anlegen (Daten bleiben).
  #  - Aelter oder fehlt: AMP ist gestoppt oder abgestuerzt/gekillt -> alle Handys beenden (Apps und Daten bleiben).
  exec 9>/run/jarvis-android-ctl.lock; flock -n 9 || exit 0
  age=99999; ver=""
  if [[ -f "$CTL/alive" && ! -L "$CTL/alive" ]]; then
    age=$(( $(date +%s) - $(stat -c %Y "$CTL/alive") ))
    ver="$(head -c 100 "$CTL/alive" | tr -cd 'A-Za-z0-9._-')"
  fi
  for n in 1 2 3 4 5; do
    inst "$n"
    [[ -f "$ENVF" ]] || continue
    st="$(grep -E '^state=' "$STF" 2>/dev/null | cut -d= -f2)"; man="$(grep -E '^manual=' "$STF" 2>/dev/null | cut -d= -f2)"
    running="$(docker inspect -f '{{.State.Running}}' "$NAME" 2>/dev/null || echo false)"
    if (( age > 90 )); then
      if [[ "$running" == true ]]; then
        docker rm -f "$NAME" >/dev/null 2>&1 || true
        MANUAL=0; status stopped "Aus, weil AMP gestoppt ist (startet mit AMP wieder)"
      fi
      continue
    fi
    [[ "$st" == stopped && "$man" == 1 ]] && continue   # von Hand ausgeschaltet
    stt="$(grep -E '^t=' "$STF" 2>/dev/null | cut -d= -f2)"; since=$(( $(date +%s) - ${stt:-0} ))
    [[ "$st" == working ]] && (( since < 900 )) && continue
    [[ "$st" == error && "$running" != true ]] && (( since < 600 )) && continue   # nach Fehler nicht alle 30 s neu versuchen
    renew=0
    if [[ -n "$ver" && "$ver" != "$(cat "$CTL/.amp-version" 2>/dev/null)" ]]; then
      echo "  Handy $N: AMP-Update ($ver), lade Android $VER neu ..."
      docker pull -q "redroid/redroid:${VER}-latest" >/dev/null 2>&1 || true
      (( GP )) && { gp_build || true; }
      img="$(docker image inspect -f '{{.Id}}' "$(img_of)" 2>/dev/null)"
      [[ -n "$img" && "$img" != "$(docker inspect -f '{{.Image}}' "$NAME" 2>/dev/null)" ]] && renew=1
    fi
    [[ "$(docker inspect -f '{{.HostConfig.RestartPolicy.Name}}' "$NAME" 2>/dev/null)" == unless-stopped ]] && renew=1   # alte Einrichtung
    if [[ "$running" != true || $renew == 1 ]]; then
      MANUAL=0; start || true
    elif (( GP )) && [[ "$st" == running ]] && ! grep -qE '^gsf=[0-9]+' "$STF" 2>/dev/null; then
      # Google Play: Android-ID entsteht erst nach der ersten Anmeldung der Play-Dienste -> nachtragen, sobald da
      GSF="$(gp_id "$(datadir)")"
      if [[ -n $GSF ]]; then MANUAL="${man:-0}"; status running "$(grep -E '^msg=' "$STF" | cut -d= -f2-)"; fi
    fi
  done
  (( age <= 90 )) && [[ -n "$ver" ]] && echo "$ver" | put .amp-version
  exit 0
fi
if [[ "${1:-}" == request ]]; then
  exec 9>/run/jarvis-android-ctl.lock; flock 9   # nicht gleichzeitig mit "follow"
  # Alle Auftraege abarbeiten, auch die, die waehrend der Arbeit dazukommen
  while :; do
    found=0
    for f in "$CTL/request" "$CTL"/request-[1-5]; do
      [[ -L "$f" ]] && { rm -f "$f"; continue; }
      [[ -f "$f" ]] || continue
      found=1
      n=1; [[ "$f" == "$CTL"/request-* ]] && n="${f##*-}"
      handle "$f" "$n" || true
    done
    (( found )) || break
  done
  exit 0
fi
n="${1:-1}"; ok_num "$n" 1 5 || { echo "Handy-Nummer 1 bis 5"; exit 1; }
inst "$n"
start
JARVIS_CTL_SCRIPT
chmod 755 /usr/local/sbin/jarvis-android-ctl
cat > /etc/systemd/system/jarvis-android-ctl.path <<JARVIS_UNIT
[Unit]
Description=Jarvis Android-Umschalter (wartet auf Auftraege)
[Path]
PathExistsGlob=$CTL/request*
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
# Mit AMP mitlaufen: alle 30 s pruefen, ob Jarvis (AMP) laeuft, und die Handys danach starten, beenden oder aktualisieren
cat > /etc/systemd/system/jarvis-android-follow.service <<'JARVIS_UNIT'
[Unit]
Description=Jarvis Android-Handys laufen mit AMP mit
After=docker.service
[Service]
Type=oneshot
ExecStart=/usr/local/sbin/jarvis-android-ctl follow
TimeoutStartSec=1800
JARVIS_UNIT
cat > /etc/systemd/system/jarvis-android-follow.timer <<'JARVIS_UNIT'
[Unit]
Description=Jarvis Android-Handys laufen mit AMP mit (alle 30 s)
[Timer]
OnBootSec=60
OnUnitInactiveSec=30
AccuracySec=5
[Install]
WantedBy=timers.target
JARVIS_UNIT
systemctl daemon-reload
systemctl enable --now jarvis-android-follow.timer >/dev/null 2>&1 || echo "  Hinweis: Timer nicht aktiv (Handys laufen dann nicht mit AMP mit)"
systemctl enable --now jarvis-android-ctl.path >/dev/null 2>&1 || echo "  Hinweis: systemd-Umschalter nicht aktiv (Umstellen im HUD geht dann nicht)"
echo "  Umschalter ist eingerichtet."

echo "[3/3] Vorhandene Handys"
# Standard: kein Handy. Angelegt werden Handys im HUD (Android > Geraete). Schon angelegte laufen weiter (Daten bleiben).
[[ ! -f /etc/jarvis-android.env && -d /var/lib/jarvis-android ]] && printf 'VER=13.0.0\nW=720\nH=1280\nDPI=320\n' > /etc/jarvis-android.env   # sehr alte Einrichtung ohne Einstellungsdatei
had=0; fail=0
for i in 1 2 3 4 5; do
  f=/etc/jarvis-android.env; (( i > 1 )) && f="/etc/jarvis-android-$i.env"
  [[ -f $f ]] || continue
  had=1
  s="$CTL/status"; (( i > 1 )) && s="$CTL/status-$i"
  if grep -q '^manual=1' "$s" 2>/dev/null; then echo "  Handy $i: von Hand ausgeschaltet, bleibt aus"; continue; fi
  /usr/local/sbin/jarvis-android-ctl "$i" || fail=1
done
echo
if (( fail )); then
  echo "FEHLER: Ein Handy startet nicht. Bitte Screenshot dieser Ausgabe an Jarvis/Claude schicken."
  dmesg 2>/dev/null | grep -iE "binder|denied" | tail -10 || true
  exit 1
fi
if (( had )); then echo "Fertig. Deine Handys laufen wieder. Im Jarvis-HUD: Funktionen > Android."
else echo "Fertig. Noch kein Handy angelegt. Im Jarvis-HUD: Funktionen > Android > Geraete > \"Anlegen\" (oder sag: \"Lege ein Android-Handy an\")."; fi
