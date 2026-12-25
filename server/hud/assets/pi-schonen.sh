#!/usr/bin/env bash
# SD-Karte eines Jarvis-Knotens schonen: so wenig wie möglich darauf schreiben (als root).
# Protokolle, /tmp und Auslagerung kommen in den Arbeitsspeicher, geschrieben wird gesammelt statt ständig.
# Läuft beim Bau des Images, bei install-knoten.sh und über Jarvis (Knopf „Karte schonen“). Mehrfach aufrufen ist erlaubt.
# Zurück: sudo bash pi-schonen.sh --zurueck
set -u
[ "$(id -u)" = 0 ] || { echo "Bitte als root starten (sudo)."; exit 1; }
LIVE=0; [ -d /run/systemd/system ] && LIVE=1
FSTAB=/etc/fstab
JD=/etc/systemd/journald.conf.d/50-jarvis-schonen.conf
SC=/etc/sysctl.d/50-jarvis-schonen.conf
TF=/etc/tmpfiles.d/jarvis-schonen.conf
SW=/etc/rpi/swap.conf.d/50-jarvis-schonen.conf
TIMER="apt-daily.timer apt-daily-upgrade.timer man-db.timer e2scrub_all.timer dpkg-db-backup.timer"

if [ "${1:-}" = --zurueck ]; then
  [ -f "$FSTAB.vor-jarvis" ] && cp "$FSTAB.vor-jarvis" "$FSTAB"
  rm -f "$JD" "$SC" "$TF" "$SW"
  for t in $TIMER; do systemctl enable "$t" 2>/dev/null; done
  echo "Zurückgestellt, wirksam nach dem Neustart."
  exit 0
fi

# 1. Systemprotokoll nur im Arbeitsspeicher
mkdir -p "$(dirname "$JD")"
printf '[Journal]\nStorage=volatile\nRuntimeMaxUse=16M\n' > "$JD"

# 2. Änderungen gesammelt schreiben (alle 5 Minuten; Jarvis schreibt Wichtiges wie die Einrichtung sofort)
printf 'vm.dirty_writeback_centisecs = 6000\nvm.dirty_expire_centisecs = 30000\nvm.swappiness = 60\n' > "$SC"
[ -f "$FSTAB.vor-jarvis" ] || cp "$FSTAB" "$FSTAB.vor-jarvis"
NEU="$(mktemp)"
awk '
  $1 !~ /^#/ && $2 == "/" && $3 == "ext4" {
    o = $4
    if (o !~ /(^|,)noatime(,|$)/) o = o ",noatime"
    if (o !~ /(^|,)commit=/) o = o ",commit=300"
    print $1, $2, $3, o, $5, $6; next
  }
  $1 !~ /^#/ && $2 == "/tmp" { tmp = 1 }
  $1 !~ /^#/ && $2 == "/var/log" { vlog = 1 }
  { print }
  END {
    if (!tmp)  print "tmpfs /tmp tmpfs defaults,noatime,nosuid,nodev 0 0"
    if (!vlog) print "tmpfs /var/log tmpfs defaults,noatime,nosuid,nodev,size=32m,mode=0755 0 0"
  }' "$FSTAB" > "$NEU"
if grep -qE '^[^#].*[[:space:]]/[[:space:]]' "$NEU" && ! cmp -s "$NEU" "$FSTAB"; then cat "$NEU" > "$FSTAB"; fi
rm -f "$NEU"
printf 'd /var/log/apt 0755 root root -\nd /var/log/private 0700 root root -\n' > "$TF"

# 3. Auslagerung nur gepackt im Arbeitsspeicher (zram), nie auf der Karte
if [ -d /etc/rpi ] || [ -e /usr/lib/systemd/system-generators/rpi-swap-generator ]; then
  mkdir -p "$(dirname "$SW")"
  printf '[Main]\nMechanism=zram\n' > "$SW"
elif [ -e /etc/dphys-swapfile ] && [ "$(awk '/MemTotal/{print int($2/1024)}' /proc/meminfo)" -ge 1800 ]; then
  systemctl disable dphys-swapfile.service 2>/dev/null
  [ "$LIVE" = 1 ] && { dphys-swapfile swapoff; dphys-swapfile uninstall; } >/dev/null 2>&1
fi

# 4. Tägliche Aufräum- und Suchläufe aus (fstrim bleibt an, das hilft der Karte)
for t in $TIMER; do systemctl disable "$t" 2>/dev/null; done
systemctl enable fstrim.timer 2>/dev/null

if [ "$LIVE" = 1 ]; then
  for t in $TIMER; do systemctl stop "$t" 2>/dev/null; done
  systemctl daemon-reload
  systemctl restart systemd-journald 2>/dev/null
  sysctl -q -p "$SC" 2>/dev/null
  mount -o remount,noatime,commit=300 / 2>/dev/null
fi
sync
echo "Karte wird geschont."
exit 0
