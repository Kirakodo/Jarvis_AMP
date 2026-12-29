#!/usr/bin/env bash
# Blender ohne Bildschirm (Python-Paket bpy von blender.org, GPL) mit "MCP for Blender" (github.com/ahujasid/mcp-for-blender, GPL-3.0).
# Laeuft nur nach Svens Ja (Werkzeug blender_einrichten oder Knopf im Fenster "Spiele"), install.sh erneuert nur ein vorhandenes Blender.
# Feste Versionen mit Pruefsummen aus server/blender/requirements.txt. Eigene Umgebung, kein root. Aufruf: blender_install.sh <jarvis-ordner>
# JARVIS_BLENDER_NEU=1: neueste Version statt der geprueften (Knopf im Fenster Updates, das HUD probiert sie danach aus).
set -uo pipefail
R="${1:?jarvis-Ordner fehlt}"
Q="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/blender/requirements.txt"
C="$R/blender"
UV="$R/tools/bin/uv"; [[ -x "$UV" ]] || UV="$(command -v uv || true)"
[[ -n "$UV" ]] || { echo "uv fehlt (tools/bin/uv)."; exit 1; }
[[ "$(uname -m)" == x86_64 ]] || { echo "Blender gibt es als Paket nur für Server mit x86_64-Prozessor."; exit 1; }
mkdir -p "$C" && rm -f "$C/ready"
export UV_PYTHON_INSTALL_DIR="${UV_PYTHON_INSTALL_DIR:-$R/tools/python}" UV_CACHE_DIR="${UV_CACHE_DIR:-$R/tools/uv-cache}"
WANT="$(sha256sum "$Q" | cut -c1-16)"
PY="$C/venv/bin/python"
libpfad() { local d p=""; for d in "$C/libs/root/usr/lib/x86_64-linux-gnu" "$C/libs/root/lib/x86_64-linux-gnu"; do [[ -d "$d" ]] && p="$p:$d"; done; echo "${p#:}"; }
startet() { LD_LIBRARY_PATH="$(libpfad)" "$1" -c "import bpy, blender_mcp; print(bpy.app.version_string)" 2>&1; }

WAS=(--require-hashes --only-binary :all: -r "$Q")
[[ "${JARVIS_BLENDER_NEU:-}" == 1 ]] && WAS=(--only-binary :all: bpy mcp-for-blender)
if [[ "$(cat "$C/stand" 2>/dev/null)" != "$WANT" || ! -x "$PY" || "${JARVIS_BLENDER_NEU:-}" == 1 ]]; then
  FREI="$(df -Pk "$C" | awk 'NR==2 {print int($4/1024)}')"
  [[ "${FREI:-9999}" -ge 2500 ]] || { echo "Zu wenig Platz: frei sind ${FREI} MB, Blender braucht beim Laden etwa 2500 MB."; exit 1; }
  echo "Lade Blender (ca. 450 MB, danach 1,1 GB auf der Platte) ..."
  # venv am endgueltigen Ort bauen (Pfade stehen fest darin), das alte so lange daneben behalten
  rm -rf "$C/venv.alt"; [[ -d "$C/venv" ]] && mv "$C/venv" "$C/venv.alt"
  if "$UV" venv -q --python 3.13 "$C/venv" && "$UV" pip install -q --python "$PY" "${WAS[@]}"; then
    echo "$WANT" > "$C/stand"; rm -rf "$C/venv.alt" "$C/eigene"
    [[ "${JARVIS_BLENDER_NEU:-}" == 1 ]] && touch "$C/eigene"
  else
    rm -rf "$C/venv"
    [[ -d "$C/venv.alt" ]] || { echo "Blender konnte nicht geladen werden."; exit 1; }
    mv "$C/venv.alt" "$C/venv"; echo "Hinweis: neue Blender-Version nicht geladen, die bisherige bleibt."
  fi
fi

AUS="$(startet "$PY")" || {
  # Server ohne Desktop: fehlende System-Bibliotheken ohne root in den eigenen Ordner legen
  command -v apt-get >/dev/null 2>&1 || { echo "Blender startet nicht: $(echo "$AUS" | tail -n 1)"; exit 1; }
  echo "Lade fehlende Bibliotheken für Blender ..."
  A="$C/libs/apt"; mkdir -p "$A/state/lists/partial" "$A/cache/archives/partial" "$C/libs/debs"
  O=(-o "Dir::State=$A/state" -o "Dir::State::status=/var/lib/dpkg/status" -o "Dir::Cache=$A/cache" -o "Debug::NoLocking=1"
     -o "APT::Sandbox::User=$(id -un)" -o "Acquire::Retries=3")
  apt-get "${O[@]}" -qq update || { echo "Paketliste nicht ladbar."; exit 1; }
  mapfile -t ALLE < <(apt-cache "${O[@]}" depends --recurse --no-recommends --no-suggests --no-conflicts --no-breaks --no-replaces --no-enhances \
    libgl1 libegl1 libice6 libsm6 libx11-6 libxext6 libxfixes3 libxi6 libxrender1 libxkbcommon0 libvulkan1 libgomp1 2>/dev/null | grep -E '^[a-z0-9]' | sort -u)
  (cd "$C/libs/debs" && for p in "${ALLE[@]}"; do
     dpkg-query -W -f='${Status}' "$p" 2>/dev/null | grep -q "ok installed" && continue
     [[ "$p" =~ ^(libc6|libgcc|libstdc) ]] && continue
     ls "${p}"_*.deb >/dev/null 2>&1 || apt-get "${O[@]}" -qq download "$p" >/dev/null 2>&1 || echo "  (übersprungen: $p)"
   done)
  rm -rf "$C/libs/root.neu" && mkdir -p "$C/libs/root.neu"
  for f in "$C/libs/debs"/*.deb; do [[ -f "$f" ]] && dpkg-deb -x "$f" "$C/libs/root.neu"; done
  rm -rf "$C/libs/root" && mv "$C/libs/root.neu" "$C/libs/root"
  AUS="$(startet "$PY")" || { echo "Blender startet nicht: $(echo "$AUS" | tail -n 1)"; exit 1; }
}
libpfad > "$C/libpfad"
echo "$AUS" | tail -n 1 > "$C/version"
touch "$C/ready"
echo "Blender $(cat "$C/version") ist bereit."
