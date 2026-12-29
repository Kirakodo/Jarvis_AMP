#!/usr/bin/env bash
# Spiele-Baukasten: three.js, Rapier, three-geospatial, three.quarks, postprocessing, howler.js (MIT/Apache-2.0/Zlib).
# Feste Versionen aus server/spiele/package-lock.json (Pruefsummen von npm), ohne Installations-Skripte.
# Legt nur die noetigen Dateien nach spiele/lib, die der Rahmen assets/spiele/rahmen.js laedt. Aufruf: spiele_install.sh <jarvis-ordner>
# JARVIS_SPIELE_NEU=1: nur die neuesten zueinander passenden Versionen nach spiele/lib.probe legen, das HUD probiert sie aus und tauscht dann.
set -uo pipefail
R="${1:?jarvis-Ordner fehlt}"
Q="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/spiele"
C="$R/spiele"
mkdir -p "$C"
[[ -x "$R/tools/node/bin/node" ]] || { echo "Node fehlt (tools/node)."; exit 1; }
export PATH="$R/tools/node/bin:$PATH" npm_config_cache="$R/tools/npm-cache"
source "$R/app/server/progress.sh" 2>/dev/null || dl() { curl -fsSL --retry 5 --connect-timeout 30 -o "$2" "$1"; }
WANT="$(cat "$Q/package.json" "$Q/package-lock.json" "${BASH_SOURCE[0]}" | sha256sum | cut -c1-16)"

lib_bauen() {  # lib_bauen <node_modules> <ziel>
  local n="$1" z="$2" t
  mkdir -p "$z/three/build" "$z/three/examples" "$z/rapier" "$z/quarks" "$z/postprocessing" "$z/howler" "$z/klein/float16" "$z/wolken" "$z/luft" "$z/lizenzen" || return 1
  cp "$n"/three/build/three.{module,core}.js "$z/three/build/" && cp -r "$n/three/examples/jsm" "$z/three/examples/" || return 1
  cp "$n/@dimforge/rapier3d-compat/dist/rapier.mjs" "$z/rapier/" || return 1
  for t in three-atmosphere three-clouds three-geospatial; do
    mkdir -p "$z/takram/$t" && cp "$n/@takram/$t/build/"*.js "$z/takram/$t/" && rm -f "$z/takram/$t/"{r3f,webgpu}.js || return 1
  done
  mkdir -p "$z/takram/three-atmosphere/shaders" && cp "$n/@takram/three-atmosphere/build/shaders/bruneton.js" "$z/takram/three-atmosphere/shaders/" || return 1
  cp "$n/@takram/three-clouds/assets/"* "$z/wolken/" || return 1
  cp "$n/@takram/three-atmosphere/assets/"{transmittance,scattering,irradiance,higher_order_scattering}.exr "$z/luft/" || return 1
  cp "$n/three.quarks/dist/three.quarks.esm.js" "$n/quarks.core/dist/quarks.core.esm.js" "$z/quarks/" || return 1
  cp "$n/postprocessing/build/index.js" "$z/postprocessing/" && cp "$n/howler/dist/howler.js" "$z/howler/" || return 1
  cp "$n/astronomy-engine/esm/astronomy.js" "$z/klein/" && cp "$n/tiny-invariant/dist/esm/tiny-invariant.js" "$z/klein/" \
    && cp "$n/url-join/lib/url-join.js" "$z/klein/" && cp "$n/@petamoriken/float16/src/"*.mjs "$z/klein/float16/" || return 1
  for t in three @dimforge/rapier3d-compat @takram/three-atmosphere @takram/three-clouds @takram/three-geospatial three.quarks quarks.core postprocessing howler astronomy-engine tiny-invariant url-join @petamoriken/float16; do
    for f in "$n/$t"/LICENSE*; do [[ -f "$f" ]] && cp "$f" "$z/lizenzen/$(echo "$t" | tr '/' '_').txt"; done
  done
  for t in postprocessing three @dimforge/rapier3d-compat @takram/three-atmosphere @takram/three-clouds three.quarks howler; do
    echo "$t $(node -p 'require(process.argv[1]).version' "$n/$t/package.json")"
  done > "$z/versionen"
}

if [[ "${JARVIS_SPIELE_NEU:-}" == 1 ]]; then
  # postprocessing sagt, bis zu welchem three.js es geht
  rm -rf "$C/neu" "$C/lib.probe" && mkdir -p "$C/neu" && cd "$C/neu" && echo '{"private":true}' > package.json || exit 1
  DREI="$(npm view postprocessing@latest peerDependencies.three 2>/dev/null)"
  [[ -n "$DREI" ]] && npm install --ignore-scripts --legacy-peer-deps --no-audit --no-fund --loglevel=error "three@$DREI" postprocessing@latest @dimforge/rapier3d-compat@latest \
    @takram/three-atmosphere@latest @takram/three-clouds@latest @takram/three-geospatial@latest three.quarks@latest quarks.core@latest howler@latest \
    && lib_bauen "$C/neu/node_modules" "$C/lib.probe" || { rm -rf "$C/neu" "$C/lib.probe"; echo "Die neuen Versionen passen nicht zum Baukasten oder waren nicht ladbar."; exit 1; }
  [[ -f "$C/lib/wolken/stbn.bin" ]] && cp "$C/lib/wolken/stbn.bin" "$C/lib.probe/wolken/"
  rm -rf "$C/neu"; echo "Neue Versionen geladen."; exit 0
fi
rm -f "$C/ready"

if [[ "$(cat "$C/stand" 2>/dev/null)" != "$WANT" || ! -f "$C/lib/three/build/three.module.js" ]]; then
  rm -rf "$C/neu" "$C/lib.neu" && cp -r "$Q" "$C/neu"
  if (cd "$C/neu" && npm ci --ignore-scripts --legacy-peer-deps --no-audit --no-fund --loglevel=error) && lib_bauen "$C/neu/node_modules" "$C/lib.neu"; then
    [[ -f "$C/lib/wolken/stbn.bin" ]] && cp "$C/lib/wolken/stbn.bin" "$C/lib.neu/wolken/"
    rm -rf "$C/lib" && mv "$C/lib.neu" "$C/lib" && echo "$WANT" > "$C/stand" && rm -f "$C/eigene"
  else
    [[ -f "$C/lib/three/build/three.module.js" ]] || { rm -rf "$C/neu" "$C/lib.neu"; echo "Die Spiele-Bausteine konnten nicht geladen werden."; exit 1; }
    echo "Hinweis: neue Spiele-Bausteine nicht geladen, die bisherigen bleiben."
  fi
  rm -rf "$C/neu" "$C/lib.neu"
fi
# Rauschen fuer die Wolken (1 MB, gehoert zu three-geospatial, liegt nicht im npm-Paket). Fehlt es, nimmt das Spiel eigenes Rauschen.
SUMME=51f52f21e5578384585050390821a0a486dcb81e11a716fa7b92fbb6515ba852
B="$C/lib/wolken/stbn.bin"
passt() { [[ -f "$1" && "$(sha256sum "$1" | cut -d' ' -f1)" == "$SUMME" ]]; }
if ! passt "$B"; then
  rm -f "$B"
  dl "https://media.githubusercontent.com/media/takram-design-engineering/three-geospatial/9627216cc50057994c98a2118f3c4a23765d43b9/packages/core/assets/stbn.bin" "$B.neu" && passt "$B.neu" && mv "$B.neu" "$B" \
    || { rm -f "$B.neu"; echo "Hinweis: Wolken-Rauschen nicht geladen, die Wolken sind etwas koerniger."; }
fi
awk '$1 == "three" {print $2}' "$C/lib/versionen" > "$C/version"
touch "$C/ready"
echo "Der Spiele-Baukasten ist bereit (three.js $(cat "$C/version"))."
