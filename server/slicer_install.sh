#!/usr/bin/env bash
# PrusaSlicer (AGPL) fuer den 3D-Designer: macht aus einem Modell fertigen G-Code fuer den Drucker.
# Ohne root: holt das Debian-/Ubuntu-Paket "prusa-slicer" und alle fehlenden Bibliotheken mit apt in einen
# eigenen Ordner (jarvis/slicer/root) und legt jarvis/slicer/prusa-slicer als Startskript an.
# Nur die Kommandozeile wird benutzt (--export-gcode), ein Bildschirm ist nicht noetig.
# Aufruf: slicer_install.sh <jarvis-ordner>. Rueckgabe 0 = bereit (Marker slicer/ready).
set -uo pipefail
R="${1:?jarvis-Ordner fehlt}"
S="$R/slicer"
mkdir -p "$S"
rm -f "$S/ready"

ok() {  # Startskript pruefen
  local out
  out="$("$S/prusa-slicer" --help 2>&1 | head -n 3)"
  grep -qi "prusaslicer" <<<"$out" && return 0
  echo "PrusaSlicer startet nicht:"; echo "$out" | tail -n 3
  return 1
}

if command -v prusa-slicer >/dev/null 2>&1; then   # schon im System (z. B. von Hand installiert)
  printf '#!/bin/sh\nexec prusa-slicer "$@"\n' > "$S/prusa-slicer"
  chmod +x "$S/prusa-slicer"
  ok && touch "$S/ready" && echo "PrusaSlicer aus dem System ist bereit." && exit 0
fi

if [[ -x "$S/root/usr/bin/prusa-slicer" ]] && ok; then
  touch "$S/ready"; echo "PrusaSlicer ist bereit."; exit 0
fi

command -v apt-get >/dev/null 2>&1 || { echo "Kein apt auf diesem Server: PrusaSlicer kann nicht geladen werden."; exit 1; }
A="$S/apt"
mkdir -p "$A/state/lists/partial" "$A/cache/archives/partial" "$S/debs"
O=(-o "Dir::State=$A/state" -o "Dir::State::status=/var/lib/dpkg/status" -o "Dir::Cache=$A/cache"
   -o "Debug::NoLocking=1" -o "APT::Sandbox::User=$(id -un)" -o "Acquire::Retries=3")
echo "Lade Paketliste ..."
apt-get "${O[@]}" -qq update || { echo "Paketliste nicht ladbar"; exit 1; }
# Alle Abhaengigkeiten, die auf dem Server noch fehlen
mapfile -t ALL < <(apt-cache "${O[@]}" depends --recurse --no-recommends --no-suggests --no-conflicts --no-breaks \
  --no-replaces --no-enhances --no-pre-depends prusa-slicer 2>/dev/null | grep -E '^[a-z0-9]' | sort -u)
[[ ${#ALL[@]} -gt 0 ]] || { echo "Paket prusa-slicer gibt es in den Paketquellen dieses Servers nicht."; exit 1; }
NEED=()
for p in "${ALL[@]}"; do
  dpkg-query -W -f='${Status}' "$p" 2>/dev/null | grep -q "ok installed" || NEED+=("$p")
done
echo "Lade PrusaSlicer und ${#NEED[@]} Bibliotheken (beim ersten Mal ca. 100-200 MB) ..."
cd "$S/debs" || exit 1
for p in "${NEED[@]}"; do
  ls "${p}"_*.deb >/dev/null 2>&1 && continue
  apt-get "${O[@]}" -qq download "$p" >/dev/null 2>&1 || echo "  (uebersprungen: $p)"
done
ls ./*.deb >/dev/null 2>&1 || { echo "Nichts geladen"; exit 1; }
rm -rf "$S/root.new" && mkdir -p "$S/root.new"
for f in ./*.deb; do dpkg-deb -x "$f" "$S/root.new" || echo "  (nicht entpackt: $f)"; done
rm -rf "$S/root" && mv "$S/root.new" "$S/root"
TRIP="$(gcc -dumpmachine 2>/dev/null || dpkg-architecture -qDEB_HOST_MULTIARCH 2>/dev/null || echo "$(uname -m)-linux-gnu")"
cat > "$S/prusa-slicer" <<EOF
#!/bin/sh
# Startet das mitgebrachte PrusaSlicer mit seinen eigenen Bibliotheken
L="$S/root/usr/lib/$TRIP:$S/root/lib/$TRIP:$S/root/usr/lib"
for d in "$S"/root/usr/lib/$TRIP/*/; do L="\$L:\$d"; done
LD_LIBRARY_PATH="\$L\${LD_LIBRARY_PATH:+:\$LD_LIBRARY_PATH}" exec "$S/root/usr/bin/prusa-slicer" "\$@"
EOF
chmod +x "$S/prusa-slicer"
ok || exit 1
rm -rf "$S/debs" "$A"   # spart Platz
touch "$S/ready"
echo "PrusaSlicer ist bereit."
