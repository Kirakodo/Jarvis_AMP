#!/usr/bin/env bash
# Simulierte Windows- und Linux-PCs, Android-Handys und den WLAN-Sensor vom alten Server holen (nach dem Umzug von Jarvis).
#   jarvis umzug-pcs <benutzer>@<alter-server> [ssh-port]
# Fragt nach dem SSH-Passwort des alten Servers (nichts davon wird gespeichert). Auf dem alten Server bleibt alles liegen, nur ausgeschaltet.
# Nochmal ausführen macht nach einem Abbruch dort weiter, wo es war.
set -uo pipefail
. /usr/local/lib/jarvis/gemeinsam.sh
[[ $EUID == 0 ]] || ende "Bitte als root ausführen."
ZIEL="${1:-}"; PORT="${2:-22}"
[[ $ZIEL =~ ^[A-Za-z0-9._-]+@[A-Za-z0-9.:-]+$ && $PORT =~ ^[0-9]+$ ]] || ende "So geht es: jarvis umzug-pcs <benutzer>@<alter-server>"
hud_antwortet || ende "Jarvis läuft hier noch nicht. Erst Jarvis umziehen, dann die PCs."

W="$(mktemp -d)"; chmod 700 "$W"
SSH=(ssh -p "$PORT" -o ControlMaster=auto -o "ControlPath=$W/ssh" -o ControlPersist=yes -o ServerAliveInterval=30)
R_SUDO=""; ASK=""
aufraeumen() {
  [[ -n $ASK ]] && "${SSH[@]}" "$ZIEL" "rm -f '$ASK'" 2>/dev/null
  "${SSH[@]}" -O exit "$ZIEL" 2>/dev/null; rm -rf "$W"
}
trap aufraeumen EXIT
fern() { "${SSH[@]}" "$ZIEL" "$R_SUDO bash -s" ; }   # Befehle über die Eingabe

schritt "1/5 Mit dem alten Server verbinden"
UIDALT="$("${SSH[@]}" "$ZIEL" id -u)" || ende "Anmeldung am alten Server klappt nicht."
if [[ $UIDALT != 0 ]]; then
  if "${SSH[@]}" "$ZIEL" sudo -n true 2>/dev/null; then R_SUDO="sudo -n"
  else
    read -rsp "  sudo-Passwort von $ZIEL: " PW </dev/tty; echo
    # sudo braucht das Passwort auch für rsync: kleine Datei nur für diesen Benutzer, wird am Ende gelöscht
    ASK="$(printf '%s' "$PW" | "${SSH[@]}" "$ZIEL" 'umask 077; f=$(mktemp); p=$(cat; echo x); p=${p%x}; printf "#!/bin/bash\nprintf %%s %q\n" "$p" > "$f"; chmod 700 "$f"; echo "$f"')"; unset PW
    [[ $ASK =~ ^/[A-Za-z0-9/._-]+$ ]] || ende "Vorbereitung auf dem alten Server fehlgeschlagen."
    R_SUDO="env SUDO_ASKPASS=$ASK sudo -A"
    "${SSH[@]}" "$ZIEL" "$R_SUDO true" || ende "Das sudo-Passwort stimmt nicht."
  fi
fi
echo "command -v rsync >/dev/null || { apt-get update -qq && apt-get install -y -qq rsync; } >/dev/null 2>&1; command -v rsync >/dev/null" | fern || ende "Auf dem alten Server fehlt rsync."

schritt "2/5 Was gibt es dort?"
# Zeilen: d <ordner> <bytes> | c <art> <auftragsordner> | e <datei>
echo '
for d in /var/lib/jarvis-windows /var/lib/jarvis-linux /var/lib/jarvis-ruview /var/lib/jarvis-android*; do
  case "$d" in *-ctl) continue ;; esac
  [ -d "$d" ] && [ ! -L "$d" ] && [ -n "$(ls -A "$d")" ] && echo "d $d $(du -sB1 "$d" | cut -f1)"
done
for a in windows linux android; do CTL=; [ -r /etc/jarvis-$a.conf ] && . /etc/jarvis-$a.conf; [ -n "$CTL" ] && [ -d "$CTL" ] && echo "c $a $CTL"; done
for f in /etc/jarvis-android.env /etc/jarvis-android-[2-5].env; do [ -f "$f" ] && echo "e $f"; done; true' | fern > "$W/liste" || ende "Liste nicht bekommen."
ORD=() ; CTLS=(); ENVS=(); BYTES=0
while read -r a b c; do
  case "$a" in
    d) [[ $b =~ ^/var/lib/jarvis-(windows|linux|ruview|android[A-Za-z0-9._-]*)$ ]] || continue
       ORD+=("$b"); BYTES=$((BYTES + c)); printf '  %8s  %s\n' "$(numfmt --to=si "$c")" "$b" ;;
    c) [[ $b =~ ^(windows|linux|android)$ && $c == /* ]] && CTLS+=("$b $c") ;;
    e) [[ $b =~ ^/etc/jarvis-android(-[2-5])?\.env$ ]] && ENVS+=("$b") ;;
  esac
done < "$W/liste"
(( ${#ORD[@]} )) || { echo "  Dort gibt es keine simulierten PCs oder Handys. Nichts zu tun."; exit 0; }
HIER="$(du -scB1 "${ORD[@]}" 2>/dev/null | tail -1 | cut -f1)"
FREI="$(df -B1 --output=avail /var/lib | tail -1)"
(( FREI > BYTES - ${HIER:-0} + 20000000000 )) || ende "Zu wenig Platz: frei $(numfmt --to=si "$FREI"), gebraucht $(numfmt --to=si $((BYTES + 20000000000)))."

schritt "3/5 Docker"
command -v docker >/dev/null || { apt-get update -qq; DEBIAN_FRONTEND=noninteractive apt-get install -y -qq docker.io </dev/null >/dev/null || ende "Docker ließ sich nicht installieren."; }
systemctl enable -q --now docker || ende "Docker startet nicht."
for a in windows linux android ruview; do systemctl stop "jarvis-$a-follow.timer" "jarvis-$a-ctl.path" 2>/dev/null; done

schritt "4/5 PCs auf dem alten Server ausschalten und holen ($(numfmt --to=si "$BYTES"))"
echo '
for a in windows linux android ruview; do systemctl disable --now jarvis-$a-follow.timer jarvis-$a-ctl.path >/dev/null 2>&1; done
for c in $(docker ps --format "{{.Names}}" | grep -E "^jarvis-(win|lx)[1-5]$|^jarvis-android(-[2-5])?$|^jarvis-ruview$"); do echo "  $c fährt herunter"; docker stop -t 120 "$c" >/dev/null; done; true' | fern || ende "Ausschalten hat nicht geklappt."
holen() { # holen <von> <nach> [optionen]
  local von=$1 nach=$2; shift 2
  rsync -saHAXS --numeric-ids --partial --info=progress2 --rsync-path="$R_SUDO rsync" -e "${SSH[*]}" "$@" "$ZIEL:$von" "$nach" </dev/null
}
for o in "${ORD[@]}"; do echo "  $o"; mkdir -p "$o"; holen "$o/" "$o/" --delete || ende "Übertragung abgebrochen. Denselben Befehl noch einmal ausführen macht weiter."; done
for f in "${ENVS[@]}"; do holen "$f" "$f" -q || ende "$f nicht bekommen."; done
# Schlüssel und Zustand: Die Einrichtungs-Skripte übernehmen sie aus diesem Ordner in die neuen Jarvis-Daten
for x in "${CTLS[@]}"; do
  a="${x%% *}"; mkdir -p "/var/lib/jarvis-$a-ctl"; chmod 700 "/var/lib/jarvis-$a-ctl"
  holen "${x#* }/" "/var/lib/jarvis-$a-ctl/" -q --exclude='req*' --exclude=alive --exclude=lock --exclude='.*' || ende "Schlüssel der $a-Geräte nicht bekommen."
  chmod 700 "/var/lib/jarvis-$a-ctl"   # rsync hat die Rechte des alten Ordners übernommen
done

schritt "5/5 Hier einrichten und starten"
SCHIEF=0
for a in windows linux android ruview; do
  printf '%s\n' "${ORD[@]}" | grep -q "^/var/lib/jarvis-$a" || continue
  echo "--- $a"
  bash "$LIB/sim/$a.sh" </dev/null || { SCHIEF=1; rot "  $a ließ sich hier nicht einrichten, Grund steht oben. Die Daten sind da."; }
done
if (( SCHIEF )); then
  echo "Nicht alles läuft. Auf dem alten Server liegt alles noch unverändert, dort ist es nur ausgeschaltet."; exit 1
fi
printf '\n✓ Die simulierten Geräte sind umgezogen und starten mit Jarvis. Auf dem alten Server liegen sie noch, ausgeschaltet.\n'
