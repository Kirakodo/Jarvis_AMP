#!/usr/bin/env bash
# Jarvis fuer AMP: installiert bzw. aktualisiert alles im Instanz-Ordner.
# Wird von AMP beim "Update" aufgerufen. Braucht kein root.
#
# Ordner (relativ zu jarvis/):
#   app/         dieses Repo (wird bei jedem Update ersetzt)
#   tools/       uv, Python, Ollama
#   openjarvis/  OpenJarvis-Quellcode und seine .venv
#   tts/         Piper-Umgebung und Stimme
#   data/        Gedaechtnis, Modelle, Zertifikat (bleibt bei Updates erhalten)
set -euo pipefail

R="$(cd "$(dirname "$0")/../.." && pwd)"
cd "$R"
mkdir -p tools/bin data tts/voices

case "$(uname -m)" in
  x86_64|amd64) ARCH=amd64; UVARCH=x86_64 ;;
  aarch64|arm64) ARCH=arm64; UVARCH=aarch64 ;;
  *) echo "Nicht unterstützte CPU: $(uname -m)"; exit 1 ;;
esac

# dl (Download mit Fortschritt) und busy (meldet "laeuft noch") zeigen in der AMP-Konsole, dass nichts haengt
source "$R/app/server/progress.sh"
INSTALL_START=$SECONDS
# Nur einzelne Bausteine (Fenster „Bausteine“ im HUD): JARVIS_NUR="ollama adb" fasst alles andere nicht an.
# JARVIS_ERNEUERN="adb" ist ein normales Update, das diese einmalig geladenen Bausteine zusaetzlich neu holt.
# Kennungen: server/hud/assets/jarvis_bausteine.py. Was nicht klappt, steht danach in data/bausteine.fehler.
NUR=" ${JARVIS_NUR:-} "
will() { [[ -z "${NUR// /}" || "$NUR" == *" $1 "* ]]; }                     # gehoert der Baustein zu diesem Lauf?
erneuern() { [[ " ${JARVIS_NUR:-} ${JARVIS_ERNEUERN:-} " == *" $1 "* ]]; }   # ausdruecklich gewuenscht: neu holen, auch wenn schon da
kaputt() { printf '%s\t%s\t%s\n' "$1" "$2" "${3:-}" >> data/bausteine.fehler; echo "  WARNUNG: $2"; }   # kaputt <id> <text> [<version, die nicht zu Jarvis passt>]
mindestens() { [[ -n "$1" && "$(printf '%s\n%s\n' "${1#v}" "${2#v}" | sort -V | head -n 1)" == "${2#v}" ]]; }   # mindestens <version> <verglichen mit>
summe_ok() {  # summe_ok <datei> <name in der liste> <adresse der pruefsummen>
  local soll; soll="$(PY -c "import sys,urllib.request; t=urllib.request.urlopen(urllib.request.Request(sys.argv[1], headers={'User-Agent':'jarvis'}), timeout=30).read().decode(); print(next(z.split()[0] for z in t.splitlines() if z.split()[-1:]==[sys.argv[2]]))" "$3" "$2" 2>/dev/null || true)"
  [[ -n "$soll" && "$(sha256sum "$1" | cut -d' ' -f1)" == "$soll" ]]
}
rm -f data/bausteine.fehler
if [[ -n "${NUR// /}" ]]; then linie "Bausteine aktualisieren"; else linie "Jarvis-Update"; fi

export UV_PYTHON_INSTALL_DIR="$R/tools/python"
export UV_CACHE_DIR="$R/tools/uv-cache"
# Langsame oder wackelige Verbindung zu PyPI: laengere Wartezeit, mehr Versuche, weniger gleichzeitige Downloads.
# Fertige Downloads bleiben im Cache, ein erneuter Versuch macht dort weiter.
export UV_HTTP_TIMEOUT=300 UV_HTTP_RETRIES=8 UV_CONCURRENT_DOWNLOADS=4
UV="$R/tools/bin/uv"
retry() {  # retry <befehl...>: bis zu 4 Versuche mit Pause
  local n
  for n in 1 2 3 4; do
    "$@" && return 0
    [[ $n == 4 ]] && break
    echo "Download fehlgeschlagen, neuer Versuch $((n + 1))/4 in $((n * 15)) s ..."
    sleep $((n * 15))
  done
  echo "FEHLER: Download nach 4 Versuchen fehlgeschlagen. Bitte später erneut $UPDATEN."
  return 1
}

echo "[1/12] uv"
if [[ ! -x "$UV" ]]; then
  dl "https://github.com/astral-sh/uv/releases/latest/download/uv-${UVARCH}-unknown-linux-gnu.tar.gz" uv.tgz
  tar -xzf uv.tgz -C tools/bin --strip-components=1
  rm -f uv.tgz
fi
echo "  Version $("$UV" --version | awk '{print $2}')"

PY() { "$UV" run --no-project --python 3.12 python "$@"; }
setting() { grep -E "^$1=" data/settings.env 2>/dev/null | tail -1 | cut -d= -f2- | tr -d '\r' || true; }

# Nur laden, was sich geaendert hat: vorher den neuesten Stand nachsehen und mit dem gemerkten vergleichen.
# JARVIS_ALLES_NEU=1 in data/settings.env laedt einmal alles neu (danach wieder auf 0 setzen).
ALLES_NEU="$(setting JARVIS_ALLES_NEU)"
GELADEN=()   # was bei diesem Update wirklich neu kam (Zusammenfassung am Ende)
gh_sha() {  # gh_sha <besitzer/repo> <zweig>: neuester Commit, leer wenn GitHub nicht antwortet
  PY -c "import urllib.request,sys; r=urllib.request.Request('https://api.github.com/repos/%s/commits/%s' % (sys.argv[1], sys.argv[2]), headers={'Accept':'application/vnd.github.sha','User-Agent':'jarvis'}); print(urllib.request.urlopen(r, timeout=20).read().decode().strip())" "$1" "$2" 2>/dev/null || true
}
gh_latest() {  # gh_latest <besitzer/repo>: Name der neuesten Version (z. B. v0.13.5), leer wenn unbekannt
  PY -c "import urllib.request,sys; r=urllib.request.Request('https://github.com/%s/releases/latest' % sys.argv[1], headers={'User-Agent':'jarvis'}, method='HEAD'); print(urllib.request.urlopen(r, timeout=20).geturl().rstrip('/').rsplit('/', 1)[-1])" "$1" 2>/dev/null || true
}
aktuell() {  # aktuell <merk-datei> <neuer-stand>: 0 wenn schon installiert (und nicht JARVIS_ALLES_NEU=1)
  [[ "$ALLES_NEU" != "1" && -n "$2" && "$(cat "$1" 2>/dev/null)" == "$2" ]]
}

# uv selbst aktuell halten (bisher nur beim ersten Mal geladen). Neue uv-Versionen kennen neuere Python-Pakete
# und Python-Versionen. Klappt der Download nicht, bleibt die alte Version.
UV_TAG=""; if will uv; then UV_TAG="$(gh_latest astral-sh/uv)"; UV_TAG="${UV_TAG#v}"; fi
UV_HAVE="$("$UV" --version 2>/dev/null | awk '{print $2}')"
if [[ -n "$UV_TAG" && "$UV_TAG" != "$UV_HAVE" ]]; then
  echo "  Neue uv-Version: $UV_TAG (bisher: ${UV_HAVE:-keine})"
  rm -rf tools/uv.new && mkdir -p tools/uv.new
  if dl "https://github.com/astral-sh/uv/releases/download/${UV_TAG}/uv-${UVARCH}-unknown-linux-gnu.tar.gz" uv.tgz \
     && tar -xzf uv.tgz -C tools/uv.new --strip-components=1 && tools/uv.new/uv --version >/dev/null 2>&1; then
    mv -f tools/uv.new/uv tools/uv.new/uvx tools/bin/ 2>/dev/null || mv -f tools/uv.new/uv tools/bin/
    GELADEN+=("uv $UV_TAG")
  else
    kaputt uv "uv $UV_TAG nicht geladen, die bisherige Version bleibt."
  fi
  rm -rf tools/uv.new uv.tgz
fi

OJ_NEU=0
if will openjarvis; then
echo "[2/12] OpenJarvis"
OJ_SHA="$(gh_sha open-jarvis/OpenJarvis main)"
if [[ -x openjarvis/.venv/bin/python ]] && aktuell openjarvis/.jarvis-ref "$OJ_SHA"; then
  echo "  OpenJarvis ist aktuell (${OJ_SHA:0:7}), nichts zu laden."
else
  [[ -n "$OJ_SHA" ]] && echo "  Neuer Stand von OpenJarvis: ${OJ_SHA:0:7} (bisher: $(cut -c1-7 openjarvis/.jarvis-ref 2>/dev/null || echo keiner))"
  dl "https://codeload.github.com/open-jarvis/OpenJarvis/tar.gz/${OJ_SHA:-refs/heads/main}" oj.tgz
  rm -rf openjarvis.new && mkdir openjarvis.new
  tar -xzf oj.tgz -C openjarvis.new --strip-components=1 && rm -f oj.tgz
  if [[ -d openjarvis/.venv ]]; then mv openjarvis/.venv openjarvis.new/.venv; fi
  rm -rf openjarvis && mv openjarvis.new openjarvis
  (cd openjarvis && BUSY_WATCH="$UV_CACHE_DIR" retry busy "Python-Pakete für OpenJarvis installieren (beim ersten Mal einige 100 MB)" leise "$UV" sync --frozen --no-dev --python 3.12 --extra server --extra speech)
  [[ -n "$OJ_SHA" ]] && echo "$OJ_SHA" > openjarvis/.jarvis-ref
  GELADEN+=("OpenJarvis ${OJ_SHA:0:7}")
  OJ_NEU=1
fi
fi
# Bausteine mit Weg zurueck (Knopf im Fenster Updates legt data/<id>.zurueck an): Rueckgabe zurueck | neu | <3. Angabe>
weg() { if [[ -f "data/$1.zurueck" ]]; then rm -f "data/$1.zurueck"; echo zurueck; elif erneuern "$1"; then echo neu; else echo "$2"; fi; }
passt_nicht() {  # passt_nicht <id> <datei "version<Tab>grund">: neue Version ist in der Probe durchgefallen, die bisherige laeuft weiter
  local v t; IFS=$'\t' read -r v t < "$2" && kaputt "$1" "$t" "$v"
}
# Spracherkennung: kommt mit OpenJarvis, laesst sich aber einzeln erneuern (whisper_update.sh, mit Probe)
if will whisper; then
  RC=0; busy "Spracherkennung prüfen" bash "$R/app/server/whisper_update.sh" "$R" "$(weg whisper halten)" || RC=$?
  if [[ $RC == 3 ]]; then passt_nicht whisper tools/whisper.passt_nicht
  elif [[ $RC != 0 ]]; then kaputt whisper "faster-whisper ließ sich nicht erneuern, die bisherige Version bleibt."; fi
fi
# "uv sync" entfernt die Zusatzpakete: nach einem neuen OpenJarvis immer wieder dazu
if will pakete || [[ $OJ_NEU == 1 ]]; then
# Zusatzpakete: uv prueft nur, ob es neuere Versionen gibt. Geladen wird nur, was neu ist, der Rest kommt aus dem Zwischenspeicher.
BUSY_WATCH="$UV_CACHE_DIR" retry busy "Zusatzpakete auf neue Versionen prüfen" leise "$UV" pip install --python openjarvis/.venv/bin/python --upgrade pypdf   # PDF-Text für das Gedaechtnis (HUD)
# Optional fuer das Dokument-Fenster: Bilder wie HEIC/TIFF/BMP umwandeln, Outlook-Mails (.msg) lesen. Fehler hier stoeren nicht.
busy "Bilder und Outlook-Mails" leise "$UV" pip install --python openjarvis/.venv/bin/python --upgrade pillow pillow-heif extract-msg || echo "  Hinweis: Bild-/Outlook-Zusatz nicht installiert"
# Optional fuer externe Kameras (RTSP): ffmpeg als Python-Paket, falls das System keins hat
busy "ffmpeg für Kameras" leise "$UV" pip install --python openjarvis/.venv/bin/python --upgrade imageio-ffmpeg || echo "  Hinweis: ffmpeg für RTSP-Kameras nicht installiert"
# Stimme „Irisch, warm“ ohne ElevenLabs-Schlüssel: Microsoft-Neural-Stimmen (edge-tts, klein, reines Python)
busy "Stimme Irisch, warm" leise "$UV" pip install --python openjarvis/.venv/bin/python --upgrade edge-tts || echo "  Hinweis: edge-tts für die Stimme Irisch, warm nicht installiert"
# Avatar-Modus: QR-Code für Einladungs-Links (klein, reines Python)
busy "QR-Codes" leise "$UV" pip install --python openjarvis/.venv/bin/python --upgrade segno || echo "  Hinweis: QR-Code für Avatar-Einladungen nicht installiert"
# ESP-Geräte/ThinkKira: Meshtastic-Protokoll (Status, Einstellungen, Update übers Handy) und mDNS-Suche
busy "ESP-Geräte und ThinkKira" leise "$UV" pip install --python openjarvis/.venv/bin/python --upgrade meshtastic zeroconf || echo "  Hinweis: Meshtastic/ThinkKira-Zusatz nicht installiert (wird bei Bedarf nachgeladen)"
# Root-Server per SSH (Fenster Server, server_* Werkzeuge, AMP hart beenden per SSH)
busy "SSH für Root-Server" leise "$UV" pip install --python openjarvis/.venv/bin/python --upgrade asyncssh || echo "  Hinweis: SSH für Root-Server nicht installiert"
busy "Datenbank-Zugänge" leise "$UV" pip install --python openjarvis/.venv/bin/python --upgrade pymysql || echo "  Hinweis: Datenbank-Zugänge (MySQL) nicht installiert"
busy "Discord-Bots" leise "$UV" pip install --python openjarvis/.venv/bin/python --upgrade "discord.py[voice]>=2.7" davey PyNaCl || echo "  Hinweis: Discord-Bots nicht installiert (Jarvis holt es beim ersten Start nach)"
# 3D-Scan: Modelle druckfertig machen (STL/3MF). trimesh braucht scipy (Glaetten) und networkx (Teile trennen).
# Fehler hier stoeren nur den 3D-Scan.
BUSY_WATCH="$UV_CACHE_DIR" retry busy "3D-Scan-Zusatz installieren" leise "$UV" pip install --python openjarvis/.venv/bin/python --upgrade trimesh scipy networkx \
  || echo "  Hinweis: 3D-Scan-Zusatz (trimesh, scipy, networkx) nicht installiert"
# 3D-Designer: Schneiden mit Deckel, Formen anfuegen/abziehen (manifold3d), Vereinfachen (fast-simplification),
# Flaechen schliessen (mapbox_earcut), 3MF oeffnen (lxml). Fehler hier stoeren nur einzelne Designer-Funktionen.
BUSY_WATCH="$UV_CACHE_DIR" retry busy "3D-Designer-Zusatz installieren" leise "$UV" pip install --python openjarvis/.venv/bin/python --upgrade manifold3d fast-simplification mapbox_earcut shapely lxml svg.path \
  || echo "  Hinweis: 3D-Designer-Zusatz (manifold3d, fast-simplification) nicht installiert"

# Daten-Labor (PyData-Stack): Pandas, Excel, Parquet. Tableau (.hyper) nur, wo es das Paket gibt (x86). Fehler stoeren nur das Daten-Labor.
BUSY_WATCH="$UV_CACHE_DIR" retry busy "Daten-Labor (Pandas) installieren" leise "$UV" pip install --python openjarvis/.venv/bin/python --upgrade pandas numpy openpyxl pyarrow networkx scipy \
  || echo "  Hinweis: Daten-Labor-Zusatz (pandas, openpyxl, pyarrow) nicht installiert"
"$UV" pip install --python openjarvis/.venv/bin/python --upgrade tableauhyperapi >/dev/null 2>&1 || echo "  Hinweis: Tableau-Export (.hyper) auf diesem Server nicht möglich, Excel/CSV gehen"

# RE-Labor (Reverse Engineering): Disassembler Capstone 6 (kann Xtensa = ESP32/S2/S3, RISC-V, ARM, x86).
# Capstone 6 ist noch als Vorabversion markiert; klappt das nicht, Capstone 5 (ohne Xtensa). Fehler stoeren nur das RE-Labor.
busy "RE-Labor (Disassembler)" leise "$UV" pip install --python openjarvis/.venv/bin/python --upgrade --prerelease=allow "capstone>=6.0.0a5" \
  || leise "$UV" pip install --python openjarvis/.venv/bin/python --upgrade capstone \
  || echo "  Hinweis: Disassembler (capstone) für das RE-Labor nicht installiert"
fi

if will piper || will pocket; then
echo "[3/12] Piper-Sprachdienst"
[[ -d tts/.venv ]] || leise "$UV" venv --python 3.12 tts/.venv
if will piper; then BUSY_WATCH="$UV_CACHE_DIR" retry busy "Piper installieren" leise "$UV" pip install --python tts/.venv/bin/python --upgrade piper-tts; fi
V=de_DE-thorsten-high
for f in "$V.onnx" "$V.onnx.json"; do   # einzeln prüfen: Brach es dazwischen ab, fehlte die zweite Datei sonst für immer
  [[ -s "tts/voices/$f" ]] || { dl "https://huggingface.co/rhasspy/piper-voices/resolve/main/de/de_DE/thorsten/high/$f" "tts/voices/$f.teil"; mv "tts/voices/$f.teil" "tts/voices/$f"; }
done
# Natuerlichere lokale Stimmen: Kyutai Pocket TTS (Deutsch, CPU, fertige Sprecher, kein Stimmklonen). Torch nur als CPU-Version.
# Fehler stoeren nicht: dann spricht weiter Piper. Modell (~0,5 GB) einmal vorab laden, damit die erste Antwort nicht wartet.
if [[ "${JARVIS_POCKET:-1}" == "1" ]] && will pocket; then
  if "$UV" pip install --python tts/.venv/bin/python --index-url https://download.pytorch.org/whl/cpu torch >/dev/null 2>&1 \
     && "$UV" pip install --python tts/.venv/bin/python --upgrade pocket-tts "tokenizers<1" >/dev/null 2>&1; then
    timeout 900 tts/.venv/bin/python -c "from pocket_tts import TTSModel; TTSModel.load_model(language='german')" >/dev/null 2>&1 \
      || echo "  Hinweis: Pocket-TTS-Modell wird beim ersten Sprechen geladen"
  else
    kaputt pocket "Pocket TTS (natürliche Stimme) nicht installiert, Piper spricht weiter"
  fi
fi
fi

if will ollama; then
echo "[4/12] Ollama"
OL_TAG="$(gh_latest ollama/ollama)"
if [[ -x tools/ollama/bin/ollama ]] && aktuell tools/ollama/.jarvis-version "$OL_TAG"; then
  echo "  Ollama ist aktuell ($OL_TAG), nichts zu laden."
else
  [[ -n "$OL_TAG" ]] && echo "  Neue Ollama-Version: $OL_TAG (bisher: $(cat tools/ollama/.jarvis-version 2>/dev/null || echo keine))"
  if [[ -n "$OL_TAG" ]]; then OL_URL="https://github.com/ollama/ollama/releases/download/${OL_TAG}/ollama-linux-${ARCH}.tar.zst"
  else OL_URL="https://github.com/ollama/ollama/releases/latest/download/ollama-linux-${ARCH}.tar.zst"; fi
  dl "$OL_URL" ollama.tar.zst
  rm -rf tools/ollama.neu && mkdir -p tools/ollama.neu   # erst daneben auspacken: klappt es nicht, bleibt die alte Version
  echo "  Ollama entpacken ..."
  "$UV" run --no-project --python 3.12 --with zstandard python - <<'PYEOF'
import tarfile, zstandard
with open("ollama.tar.zst", "rb") as f, zstandard.ZstdDecompressor().stream_reader(f) as r:
    tarfile.open(fileobj=r, mode="r|").extractall("tools/ollama.neu", filter="tar")
PYEOF
  rm -f ollama.tar.zst
  if tools/ollama.neu/bin/ollama --version 2>&1 | grep -qE "[0-9]+\.[0-9]+\.[0-9]+"; then
    rm -rf tools/ollama && mv tools/ollama.neu tools/ollama
    [[ -n "$OL_TAG" ]] && echo "$OL_TAG" > tools/ollama/.jarvis-version
    GELADEN+=("Ollama $OL_TAG")
  else
    rm -rf tools/ollama.neu
    [[ -x tools/ollama/bin/ollama ]] || { echo "FEHLER: Ollama startet nicht."; exit 1; }
    kaputt ollama "Ollama $OL_TAG startet nicht, die bisherige Version bleibt."
  fi
fi
echo "  Ollama $(tools/ollama/bin/ollama --version 2>&1 | grep -oE "[0-9]+\.[0-9]+\.[0-9]+" | tail -n 1) installiert."
fi

if will lego; then
echo "[5/12] lego (echte Zertifikate von Let's Encrypt)"
# Mit jeder Jarvis-Version kommt mindestens der hier getestete Stand. „Aktualisieren“ im Fenster Updates holt den neuesten: Er wird
# erst ausprobiert, die bisherige Version bleibt in tools/lego.alt und springt ein, wenn die neue kein Zertifikat holt (acme.sh).
LEGO_TAG=v5.10.3
LEGO_WUNSCH="$(setting JARVIS_LEGO_VERSION)"; LEGO_WUNSCH="${JARVIS_LEGO_VERSION:-$LEGO_WUNSCH}"
LEGO_HAT="$( [[ -x tools/lego/lego ]] && cat tools/lego/version 2>/dev/null || true)"
if [[ -n "$LEGO_WUNSCH" ]]; then LEGO_TAG="v${LEGO_WUNSCH#v}"
elif erneuern lego; then
  LEGO_NEU="$(gh_latest go-acme/lego)"
  if [[ "$LEGO_NEU" =~ ^v[0-9]+(\.[0-9]+)+$ ]]; then LEGO_TAG="$LEGO_NEU"; else kaputt lego "Die neueste lego-Version ist gerade nicht abrufbar."; LEGO_TAG="${LEGO_HAT:-$LEGO_TAG}"; fi
elif mindestens "$LEGO_HAT" "$LEGO_TAG"; then LEGO_TAG="$LEGO_HAT"; fi
lego_probe() {  # kennt das neue Programm alle Befehle, die acme.sh benutzt?
  local v h w; v="$("$1" --version 2>/dev/null | grep -oE '[0-9]+\.[0-9]+\.[0-9]+' | head -n 1)"
  [[ -n "$v" ]] || return 1
  if (( ${v%%.*} <= 4 )); then h="$("$1" --help 2>&1; "$1" renew --help 2>&1)"; set -- accept-tos path domains email key-type dns tls.port no-random-sleep
  else h="$("$1" run --help 2>&1; "$1" migrate --help 2>&1)"; set -- accept-tos path domains email key-type dns tls.address no-random-sleep renew-force; fi
  for w in "$@"; do grep -q -- "--${w//./\\.}\b" <<< "$h" || { echo "  lego $v kennt --$w nicht mehr."; return 1; }; done
}
lego_install() {
  local datei="lego_${LEGO_TAG}_linux_${ARCH}.tar.gz" url="https://github.com/go-acme/lego/releases/download/${LEGO_TAG}"
  rm -rf tools/lego.neu
  if ! { dl "$url/$datei" lego.tgz && summe_ok lego.tgz "$datei" "$url/lego_${LEGO_TAG#v}_checksums.txt" && mkdir -p tools/lego.neu && tar -xzf lego.tgz -C tools/lego.neu; }; then
    kaputt lego "lego $LEGO_TAG nicht geladen${LEGO_HAT:+, $LEGO_HAT bleibt}."
  elif ! lego_probe tools/lego.neu/lego; then
    kaputt lego "lego $LEGO_TAG hat andere Befehle und passt noch nicht zu Jarvis${LEGO_HAT:+, $LEGO_HAT bleibt}." "$LEGO_TAG"
  else
    echo "$LEGO_TAG" > tools/lego.neu/version
    if [[ -n "$LEGO_HAT" ]]; then rm -rf tools/lego.alt && mv tools/lego tools/lego.alt; else rm -rf tools/lego; fi
    mv tools/lego.neu tools/lego
    GELADEN+=("lego $LEGO_TAG")
  fi
  rm -rf lego.tgz tools/lego.neu
}
[[ "$LEGO_HAT" == "$LEGO_TAG" ]] || lego_install
[[ -x tools/lego/lego ]] && echo "  $(tools/lego/lego --version | head -1)"
fi
# ADB fuer das Android-Handy (Redroid, siehe server/android/redroid-setup.sh). Google liefert ADB nur fuer x86_64;
# auf ARM-Servern wird ein vorhandenes "adb" (Paket adb) benutzt. Fehler hier stoeren nur das Android-Handy.
# Live-Bildschirm des Android-Handys: scrcpy-Server (Open Source, laeuft auf dem Handy). Mindestens der getestete Stand, im Fenster Updates
# der neueste. Die vorherige Version bleibt liegen: Startet die neue auf dem Handy nicht, nimmt das HUD von selbst wieder die alte.
SCRCPY_VER=5.2
SCRCPY_HAT="$(ls tools 2>/dev/null | sed -nE 's/^scrcpy-server-v([0-9.]+)$/\1/p' | sort -V | tail -n 1)"
if will scrcpy; then
  if erneuern scrcpy; then
    SCRCPY_NEU="$(gh_latest Genymobile/scrcpy)"
    if [[ "$SCRCPY_NEU" =~ ^v[0-9]+(\.[0-9]+)+$ ]]; then SCRCPY_VER="${SCRCPY_NEU#v}"; else kaputt scrcpy "Die neueste scrcpy-Version ist gerade nicht abrufbar."; SCRCPY_VER="${SCRCPY_HAT:-$SCRCPY_VER}"; fi
  elif mindestens "$SCRCPY_HAT" "$SCRCPY_VER"; then SCRCPY_VER="$SCRCPY_HAT"; fi
  if [[ ! -s "tools/scrcpy-server-v$SCRCPY_VER" ]]; then
    SC_URL="https://github.com/Genymobile/scrcpy/releases/download/v$SCRCPY_VER"
    if dl "$SC_URL/scrcpy-server-v$SCRCPY_VER" "tools/scrcpy.part" && summe_ok tools/scrcpy.part "scrcpy-server-v$SCRCPY_VER" "$SC_URL/SHA256SUMS.txt" \
       && PY -c "import zipfile; zipfile.ZipFile('tools/scrcpy.part').getinfo('classes.dex')" 2>/dev/null; then
      mv tools/scrcpy.part "tools/scrcpy-server-v$SCRCPY_VER"; GELADEN+=("scrcpy $SCRCPY_VER")
      ls tools | grep -E '^scrcpy-server-v[0-9.]+$' | sort -V | head -n -2 | while read -r f; do rm -f "tools/$f"; done   # neue und vorherige behalten
    else
      rm -f tools/scrcpy.part
      kaputt scrcpy "scrcpy $SCRCPY_VER nicht geladen${SCRCPY_HAT:+, $SCRCPY_HAT bleibt}."
    fi
  fi
fi
SCRCPY_VER="$(ls tools 2>/dev/null | sed -nE 's/^scrcpy-server-v([0-9.]+)$/\1/p' | sort -V | tail -n 1)"
if ! will adb; then :
elif [[ $ARCH == amd64 ]]; then
  if [[ ! -x tools/platform-tools/adb || "$ALLES_NEU" == "1" ]] || erneuern adb; then
    echo "  Lade Android-Werkzeuge (ADB, ca. 7 MB) ..."
    if dl "https://dl.google.com/android/repository/platform-tools-latest-linux.zip" pt.zip; then
      rm -rf tools/pt.neu
      if PY -c "import zipfile; zipfile.ZipFile('pt.zip').extractall('tools/pt.neu')" && chmod +x tools/pt.neu/platform-tools/adb \
         && tools/pt.neu/platform-tools/adb version >/dev/null 2>&1; then
        rm -rf tools/platform-tools && mv tools/pt.neu/platform-tools tools/platform-tools
        GELADEN+=("ADB")
      else
        kaputt adb "ADB nicht entpackt, eine vorhandene Version bleibt."
      fi
      rm -rf pt.zip tools/pt.neu
    else
      kaputt adb "ADB nicht geladen, eine vorhandene Version bleibt."
    fi
  fi
  [[ -x tools/platform-tools/adb ]] && echo "  ADB: $(tools/platform-tools/adb version | head -1)"
elif command -v adb >/dev/null; then
  echo "  ADB: $(adb version | head -1)"
else
  echo "  Hinweis: Kein ADB für ARM gefunden. Für das Android-Handy einmal als root: apt install adb"
fi

will grund && echo "[6/12] Grundeinstellungen"
mkdir -p data/.openjarvis
[[ -f data/.openjarvis/config.toml ]] || cp app/server/config.toml data/.openjarvis/config.toml
if [[ ! -s data/api.key ]]; then
  PY -c "import secrets; print(secrets.token_hex(32))" > data/api.key
  chmod 600 data/api.key
fi
chmod +x app/server/*.sh
# Stand merken, damit das HUD neue Versionen erkennt (Zweig: JARVIS_REPO_BRANCH in settings.env, sonst main)
BR=$(grep -E '^JARVIS_REPO_BRANCH=' data/settings.env 2>/dev/null | tail -1 | cut -d= -f2- || true)   # kein Treffer ist ok (pipefail)
if [[ -z "${NUR// /}" ]]; then   # einzelne Bausteine aendern den Jarvis-Stand nicht
  APP_SHA="$(gh_sha Kirakodo/Jarvis_AMP "${BR:-main}")"
  if [[ -n "$APP_SHA" ]]; then echo "$APP_SHA" > app/VERSION; else rm -f app/VERSION; fi
fi

if will weltblick || will node; then echo "[7/12] $(will weltblick && echo "Weltblick (God's Eye View, Open Source)" || echo Node)"; fi
# Globus mit Live-Daten als Seite im HUD. Aus mit JARVIS_WELTBLICK=0 in data/settings.env.
# Quellcode: github.com/bilawalsidhu/gods-eye-view (MIT). Mindestens der getestete Stand (WB_GEPRUEFT), im Fenster Updates der neueste. Vor dem
# Austausch startet jeder neue Stand zur Probe (weltblick/probelauf.mjs). Ganz fest: JARVIS_WELTBLICK_REF in data/settings.env.
WB_GEPRUEFT=38365345a25111538690df01151ba5e3ca233501 WB_TAG=2026-12-28
WB_ON="$(setting JARVIS_WELTBLICK)"
WB_REF="$(setting JARVIS_WELTBLICK_REF)"
WB_HAT="$(cat weltblick/ref 2>/dev/null || true)"
WB_HEUTE=""   # Datum, an dem der neueste Stand von Hand geholt wurde: so lange bleibt er, bis Jarvis einen spaeter getesteten mitbringt
if [[ -z "$WB_REF" ]] && [[ "$WB_ON" != "0" ]] && erneuern weltblick; then
  WB_REF="$(gh_sha bilawalsidhu/gods-eye-view main)"; WB_HEUTE="$(date +%F)"
  [[ "$WB_REF" =~ ^[0-9a-f]{40}$ ]] || { kaputt weltblick "Der neueste Weltblick ist gerade nicht abrufbar."; WB_REF="${WB_HAT:-$WB_GEPRUEFT}"; WB_HEUTE=""; }
elif [[ -z "$WB_REF" ]]; then
  WB_REF="$WB_GEPRUEFT"
  WB_VON="$(cat weltblick/ref.datum 2>/dev/null || true)"
  if [[ -n "$WB_HAT" && -n "$WB_VON" && ! "$WB_VON" < "$WB_TAG" ]]; then WB_REF="$WB_HAT"; fi
fi
# Node: immer die neueste Version der Reihe 24 (Langzeit-Version, passt zum Weltblick). Fest: JARVIS_NODE_VERSION.
NODE_VER="$(setting JARVIS_NODE_VERSION)"
if [[ -z "$NODE_VER" ]] && will node; then
  NODE_VER="$(PY -c "import json,urllib.request; d=json.load(urllib.request.urlopen('https://nodejs.org/dist/index.json', timeout=20)); print(next(x['version'] for x in d if x['version'].startswith('v24.')))" 2>/dev/null || true)"
fi
NODE_VER="${NODE_VER:-v24.24.0}"
node_install() {  # Node fuer Weltblick, Crucible und Ruflo
  local narch=x64; [[ $ARCH == arm64 ]] && narch=arm64
  if [[ "$(cat tools/node/version 2>/dev/null)" != "$NODE_VER" ]] && { will node || [[ ! -x tools/node/bin/node ]]; }; then
    echo "  Lade Node ${NODE_VER} (ca. 30 MB) ..."
    dl "https://nodejs.org/dist/${NODE_VER}/node-${NODE_VER}-linux-${narch}.tar.xz" node.tar.xz || return 1
    rm -rf tools/node.tmp
    PY - <<'PYEOF' || return 1
import lzma, tarfile
with lzma.open("node.tar.xz") as f:
    tarfile.open(fileobj=f, mode="r|").extractall("tools/node.tmp", filter="tar")
PYEOF
    tools/node.tmp/node-*/bin/node --version >/dev/null || return 1
    rm -rf tools/node && mv tools/node.tmp/node-* tools/node && rm -rf tools/node.tmp node.tar.xz
    echo "$NODE_VER" > tools/node/version
    GELADEN+=("Node $NODE_VER")
  fi
  export PATH="$R/tools/node/bin:$PATH"
  echo "  Node $(node --version)"
}
wb_install() {
  node_install || return 1
  if [[ ! -d weltblick/app && -d weltblick/app.alt ]]; then mv weltblick/app.alt weltblick/app; fi   # beim letzten Mal mitten im Tausch beendet
  if aktuell weltblick/ref "$WB_REF" && [[ -d weltblick/app/node_modules/vite ]]; then
    echo "  Weltblick ist aktuell (${WB_REF:0:7})."
    if [[ -n "$WB_HEUTE" ]]; then echo "$WB_HEUTE" > weltblick/ref.datum; fi
    return 0
  fi
  mkdir -p weltblick
  local bleibt="" k d grund; [[ -d weltblick/app/node_modules/vite ]] && bleibt=" Der bisherige Stand bleibt."
  echo "  Lade Weltblick-Quellcode (${WB_REF:0:7}, ca. 150 MB) ..."
  rm -rf weltblick/app.new && mkdir weltblick/app.new
  if ! { dl "https://codeload.github.com/bilawalsidhu/gods-eye-view/tar.gz/${WB_REF}" gev.tgz && tar -xzf gev.tgz -C weltblick/app.new --strip-components=1; }; then
    rm -rf gev.tgz weltblick/app.new; kaputt weltblick "Weltblick ${WB_REF:0:7} nicht geladen.$bleibt"; return 1
  fi
  rm -f gev.tgz
  if ! (cd weltblick/app.new && PUPPETEER_SKIP_DOWNLOAD=1 npm_config_cache="$R/tools/npm-cache" BUSY_WATCH="$R/weltblick/app.new/node_modules" \
    retry busy "Weltblick-Pakete installieren (ca. 500 MB, dauert einige Minuten)" npm ci --no-audit --no-fund --loglevel=error); then
    rm -rf weltblick/app.new; kaputt weltblick "Die Pakete von Weltblick ${WB_REF:0:7} ließen sich nicht installieren.$bleibt"; return 1
  fi
  echo "  Probelauf mit dem neuen Stand ..."
  if ! grund="$(timeout 240 node app/server/weltblick/probelauf.mjs "$R/weltblick/app.new" 2>&1 | tail -n 1)" || [[ "$grund" != ok ]]; then
    rm -rf weltblick/app.new; kaputt weltblick "Weltblick ${WB_REF:0:7} passt noch nicht zu Jarvis: ${grund:-keine Antwort}$bleibt" "$WB_REF"; return 1
  fi
  rm -rf weltblick/app.alt
  if [[ -d weltblick/app ]]; then mv weltblick/app weltblick/app.alt; fi
  mv weltblick/app.new weltblick/app
  # Eigene Schluessel (POWER UP) und Zwischenspeicher bleiben erhalten
  for k in .env .gev-cache .gev-logs; do if [[ -e weltblick/app.alt/$k ]]; then rm -rf "weltblick/app/$k"; mv "weltblick/app.alt/$k" weltblick/app/; fi; done
  echo "$WB_REF" > weltblick/ref
  if [[ -n "$WB_HEUTE" ]]; then echo "$WB_HEUTE" > weltblick/ref.datum; else rm -f weltblick/ref.datum; fi
  for d in /proc/[0-9]*; do   # laeuft Jarvis gerade, startet start.sh den Weltblick nach ein paar Sekunden mit dem neuen Stand
    if [[ "$(tr '\0' ' ' < "$d/cmdline" 2>/dev/null || true)" == *"node_modules/vite/bin/vite.js --config $R/app/server/weltblick/vite.config.mjs"* ]]; then kill "${d#/proc/}" 2>/dev/null || true; fi
  done
  rm -rf weltblick/app.alt
  echo "  Weltblick installiert (${WB_REF:0:7})."
  GELADEN+=("Weltblick ${WB_REF:0:7}")
}
if ! will weltblick; then
  if will node && ! node_install; then kaputt node "Node $NODE_VER nicht geladen, die bisherige Version bleibt."; fi
elif [[ "$WB_ON" == "0" ]]; then
  echo "  Weltblick ist aus (JARVIS_WELTBLICK=0)."
elif ! wb_install; then
  echo "  WARNUNG: Weltblick konnte nicht installiert werden. Jarvis läuft trotzdem. Später erneut $UPDATEN."
fi

rm -rf tools/tailscale  # frueher genutzt, nicht mehr noetig

will scan3d && echo "[8/12] 3D-Scan lokal (TripoSR, beim ersten Mal ca. 3 GB)"
# Macht aus einem Foto ein 3D-Modell, ohne Cloud. Aus mit JARVIS_SCAN3D_LOCAL=0 in data/settings.env.
# Code: app/server/scan3d (TripoSR, MIT). Pakete in scan3d/.venv (PyTorch nur CPU), Modelle in scan3d/models.
S3_ON="$(setting JARVIS_SCAN3D_LOCAL)"
s3_install() {
  local py=scan3d/.venv/bin/python up=()
  if erneuern scan3d && [[ -x $py ]]; then up=(--upgrade); "$UV" pip freeze --python $py > scan3d/vorher.txt 2>/dev/null || rm -f scan3d/vorher.txt; fi
  [[ -x $py ]] || leise "$UV" venv --python 3.12 scan3d/.venv || return 1
  BUSY_WATCH="$UV_CACHE_DIR" retry busy "PyTorch für die CPU installieren (ca. 200 MB)" leise "$UV" pip install --python $py --index-url https://download.pytorch.org/whl/cpu ${up[@]+"${up[@]}"} torch || return 1
  BUSY_WATCH="$UV_CACHE_DIR" retry busy "3D-Scan-Pakete installieren" leise "$UV" pip install --python $py ${up[@]+"${up[@]}"} "transformers>=4.35,<4.50" omegaconf einops huggingface-hub \
    rembg onnxruntime pymcubes trimesh pillow pillow-heif imageio || return 1
  if (( ${#up[@]} == 0 )); then :
  elif $py -I -c 'import torch, transformers, rembg, onnxruntime, mcubes, trimesh; torch.ones(2) @ torch.ones(2)' >/dev/null 2>&1; then GELADEN+=("3D-Scan-Pakete")
  else
    [[ -s scan3d/vorher.txt ]] || { echo "  3D-Scan-Pakete starten nicht."; return 1; }
    echo "  Die neuen Pakete starten nicht, die vorherigen kommen zurück ..."
    leise "$UV" pip install --python $py --extra-index-url https://download.pytorch.org/whl/cpu --index-strategy unsafe-best-match -r scan3d/vorher.txt || return 1
    kaputt scan3d "Die neuen 3D-Scan-Pakete starten nicht, die bisherigen Versionen bleiben."
  fi
  rm -f scan3d/vorher.txt
  mkdir -p scan3d/models/u2net scan3d/models/hf
  if [[ ! -s scan3d/models/u2net/u2net.onnx ]]; then
    echo "  Lade Freistell-Modell (ca. 170 MB) ..."
    dl "https://github.com/danielgatis/rembg/releases/download/v0.0.0/u2net.onnx" scan3d/models/u2net/u2net.onnx.part || return 1
    mv scan3d/models/u2net/u2net.onnx.part scan3d/models/u2net/u2net.onnx
  fi
  echo "  Lade 3D-Modell TripoSR (ca. 1,7 GB, nur beim ersten Mal) ..."
  HF_HOME="$R/scan3d/models/hf" HF_HUB_DISABLE_PROGRESS_BARS=1 BUSY_WATCH="$R/scan3d/models/hf" retry busy "TripoSR laden" $py -I -c '
from huggingface_hub import hf_hub_download as d
for r, f in (("stabilityai/TripoSR", "config.yaml"), ("stabilityai/TripoSR", "model.ckpt"), ("facebook/dino-vitb16", "config.json")):
    d(r, f)
' || return 1
  touch scan3d/ready
  echo "  3D-Scan lokal ist bereit."
}
if ! will scan3d; then :
elif [[ "$S3_ON" == "0" ]]; then
  echo "  3D-Scan lokal ist aus (JARVIS_SCAN3D_LOCAL=0)."
  rm -f scan3d/ready
elif ! s3_install; then
  rm -f scan3d/ready
  kaputt scan3d "3D-Scan lokal konnte nicht installiert werden. Jarvis läuft trotzdem. Später erneut $UPDATEN."
fi

will colmap && echo "[9/12] 3D-Scan Photogrammetrie (COLMAP + OpenMVS, beim ersten Mal ca. 1-2 GB)"
# Baut aus vielen Fotos rundum (12-60) ein genaues 3D-Modell, nur mit der CPU. Aus mit JARVIS_SCAN3D_PHOTO=0.
# Programme aus conda-forge (COLMAP: BSD, OpenMVS: AGPL) ueber micromamba, ohne root, in scan3d/pgm.
PG_ON="$(setting JARVIS_SCAN3D_PHOTO)"
pg_install() {
  local mm=scan3d/micromamba mmarch=linux-64
  [[ $ARCH == arm64 ]] && mmarch=linux-aarch64
  mkdir -p scan3d
  if [[ ! -x $mm ]] || erneuern colmap; then
    echo "  Lade micromamba ..."
    dl "https://github.com/mamba-org/micromamba-releases/releases/latest/download/micromamba-$mmarch" $mm.part || return 1
    chmod +x $mm.part && mv $mm.part $mm
  fi
  if [[ ! -x scan3d/pgm/bin/colmap || ! -x scan3d/pgm/bin/DensifyPointCloud ]]; then
    # Ohne Vorgabe nimmt micromamba neben OpenMVS das alte COLMAP 3.8. Reihe 4 ist mit run_photo.py geprueft; passt sie hier nicht, nimmt er irgendeine.
    local spec da=""
    for spec in "colmap>=4.2,<5" colmap; do
      rm -rf scan3d/pgm
      MAMBA_ROOT_PREFIX="$R/scan3d/mamba" BUSY_WATCH="$R/scan3d/mamba" retry busy "COLMAP und OpenMVS installieren (dauert einige Minuten)" "$mm" create -y -q -p "$R/scan3d/pgm" \
        --override-channels -c conda-forge "$spec" openmvs && { da=1; break; }
    done
    [[ -n "$da" ]] || return 1
    rm -rf scan3d/mamba/pkgs   # Download-Zwischenspeicher, spart Platz
  fi
  # Startet COLMAP? (Ausgabe pruefen, der Rueckgabewert von "help" ist nicht bei jeder Version 0)
  local out
  out="$(QT_QPA_PLATFORM=offscreen scan3d/pgm/bin/colmap help 2>&1 || true)"
  if ! grep -qi "colmap" <<<"$out"; then echo "COLMAP startet nicht:"; echo "$out" | tail -n 5; return 1; fi
  touch scan3d/pgm/ready
  echo "  Photogrammetrie ist bereit."
}
# Erneuern: die alte Umgebung bleibt daneben liegen, bis die neue laeuft (auch nach einem Abbruch mittendrin)
if [[ -d scan3d/pgm.alt && ! -f scan3d/pgm/ready ]]; then rm -rf scan3d/pgm && mv scan3d/pgm.alt scan3d/pgm; fi
if [[ "$PG_ON" != "0" ]] && erneuern colmap && [[ -f scan3d/pgm/ready ]]; then rm -rf scan3d/pgm.alt && mv scan3d/pgm scan3d/pgm.alt; fi
if ! will colmap; then :
elif [[ "$PG_ON" == "0" ]]; then
  echo "  Photogrammetrie ist aus (JARVIS_SCAN3D_PHOTO=0)."
  rm -f scan3d/pgm/ready
elif mkdir -p scan3d && ! pg_install 2>&1 | tee scan3d/pgm-install.log; then
  rm -f scan3d/pgm/ready
  { date "+%d.%m. %H:%M"; grep -v "^\s*$" scan3d/pgm-install.log | tail -n 6; } > scan3d/pgm-error.txt   # zeigt die 3D-Scan-Seite an
  echo "  WARNUNG: Photogrammetrie konnte nicht installiert werden. Jarvis läuft trotzdem. Später erneut $UPDATEN."
else
  rm -f scan3d/pgm-error.txt
fi
if [[ -d scan3d/pgm.alt ]]; then
  if [[ -f scan3d/pgm/ready ]]; then rm -rf scan3d/pgm.alt; GELADEN+=("COLMAP und OpenMVS")
  else rm -rf scan3d/pgm; mv scan3d/pgm.alt scan3d/pgm; kaputt colmap "COLMAP und OpenMVS nicht erneuert, die bisherige Version bleibt."; fi
fi

will slicer && echo "[10/12] Slicer für den 3D-Drucker (PrusaSlicer, beim ersten Mal ca. 150-250 MB)"
# Der 3D-Designer macht damit G-Code fuer den Drucker (Creality Ender 3: Datei auf die SD-Karte). Aus mit JARVIS_SLICER=0.
SL_ON="$(setting JARVIS_SLICER)"
if [[ -d slicer/root.alt && ! -f slicer/ready ]]; then rm -rf slicer/root && mv slicer/root.alt slicer/root; fi
if [[ "$SL_ON" != "0" ]] && erneuern slicer && [[ -f slicer/ready && -d slicer/root ]]; then rm -rf slicer/root.alt slicer/debs && mv slicer/root slicer/root.alt; fi
if ! will slicer; then :
elif [[ "$SL_ON" == "0" ]]; then
  echo "  Slicer ist aus (JARVIS_SLICER=0)."
  rm -f slicer/ready
elif ! BUSY_WATCH="$R/slicer" busy "PrusaSlicer laden" bash "$R/app/server/slicer_install.sh" "$R"; then
  rm -f slicer/ready
  echo "  WARNUNG: Der Slicer konnte nicht installiert werden. Jarvis läuft trotzdem, im 3D-Designer gehen dann STL/3MF für den eigenen Slicer. Später erneut $UPDATEN."
fi
if [[ -d slicer/root.alt ]]; then
  if [[ -f slicer/ready ]]; then rm -rf slicer/root.alt; GELADEN+=("PrusaSlicer")
  else rm -rf slicer/root; mv slicer/root.alt slicer/root; touch slicer/ready; kaputt slicer "PrusaSlicer nicht erneuert, die bisherige Version bleibt."; fi
fi

will crucible && echo "[11/12] Crucible (3D-Szenen für Jarvis, beim ersten Mal ca. 60-200 MB)"
# Offene 3D-Engine mit MCP-Server (github.com/codepawl/crucible, MIT): "Bau mir eine 3D-Szene von ...", Bilder, Videos, GLB.
# Braucht Node und einen Chrome ohne Bildschirm (wird ohne root mitgebracht). Aus mit JARVIS_CRUCIBLE=0.
CR_ON="$(setting JARVIS_CRUCIBLE)"
if ! will crucible; then :
elif [[ "$CR_ON" == "0" ]]; then
  echo "  Crucible ist aus (JARVIS_CRUCIBLE=0)."
  rm -f crucible/ready
elif ! node_install || ! BUSY_WATCH="$R/crucible" busy "Crucible laden" bash "$R/app/server/crucible_install.sh" "$R"; then
  rm -f crucible/ready
  kaputt crucible "Crucible konnte nicht installiert werden. Jarvis läuft trotzdem. Später erneut $UPDATEN."
fi

will ruflo && echo "[12/12] Ruflo (KI-Team der Programmier-KI, ca. 350 MB)"
# Verwaltet Architekt, Entwickler, Tester, Pruefer (github.com/ruvnet/ruflo, MIT). Laeuft nur intern, kein offener Port. Aus mit JARVIS_RUFLO=0.
if ! will ruflo; then :
elif [[ "$(setting JARVIS_RUFLO)" == "0" ]]; then
  echo "  Ruflo ist aus (JARVIS_RUFLO=0)."
  rm -f ruflo/ready
elif ! node_install; then
  rm -f ruflo/ready
  kaputt ruflo "Node fehlt, deshalb läuft Ruflo nicht. Später erneut $UPDATEN."
else
  RC=0; BUSY_WATCH="$R/ruflo" busy "Ruflo laden" bash "$R/app/server/ruflo_install.sh" "$R" "$(weg ruflo "")" || RC=$?
  if [[ $RC == 3 ]]; then passt_nicht ruflo ruflo/passt_nicht
  elif [[ $RC != 0 ]]; then kaputt ruflo "Ruflo konnte nicht erneuert werden. Jarvis läuft trotzdem, Programmier-Aufträge auch. Später erneut $UPDATEN."; fi
fi

will ecc && echo "  ECC (Fachwissen der Programmier-KI, ca. 40 MB)"
# Nur Texte von github.com/affaan-m/ECC (MIT) mit Pruefsumme, dazu AgentShield. Hooks und Installer von ECC laufen nie. Aus mit JARVIS_ECC=0.
if ! will ecc; then :
elif [[ "$(setting JARVIS_ECC)" == "0" ]]; then
  echo "  ECC ist aus (JARVIS_ECC=0)."
elif ! PY "$R/app/server/hud/assets/jarvis_ecc.py" installieren "$R/ecc"; then
  echo "  WARNUNG: ECC konnte nicht geladen werden. Jarvis läuft trotzdem. Später erneut $UPDATEN."
elif ! node_install || ! BUSY_WATCH="$R/ecc" busy "AgentShield laden" bash "$R/app/server/ecc_install.sh" "$R"; then
  echo "  WARNUNG: AgentShield konnte nicht installiert werden. ECC geht trotzdem."
fi

will spiele && echo "  Spiele-Baukasten (three.js, Rapier, Wolken, Effekte, Ton, ca. 25 MB)"
# "Bau mir ein Spiel, in dem ...": feste Versionen mit Pruefsummen, keine Installations-Skripte. Aus mit JARVIS_SPIELE=0.
if ! will spiele; then :
elif [[ "$(setting JARVIS_SPIELE)" == "0" ]]; then
  echo "  Spiele sind aus (JARVIS_SPIELE=0)."
  rm -f spiele/ready
elif ! node_install || ! BUSY_WATCH="$R/spiele" busy "Spiele-Baukasten laden" bash "$R/app/server/spiele_install.sh" "$R"; then
  kaputt spiele "Der Spiele-Baukasten konnte nicht geladen werden. Jarvis läuft trotzdem. Später erneut $UPDATEN."
fi
# Blender (1,1 GB) kommt nur nach Svens Ja in Jarvis. Ist es da, zieht das Update es mit.
if will blender && [[ -d blender/venv || " ${JARVIS_NUR:-} " == *" blender "* ]]; then
  echo "  Blender (3D-Modelle)"
  BUSY_WATCH="$R/blender" busy "Blender laden" bash "$R/app/server/blender_install.sh" "$R" || kaputt blender "Blender konnte nicht erneuert werden. Jarvis läuft trotzdem."
fi

# Uebersicht der Bausteine fuer das HUD (Einstellungen > Updates, Werkzeug server_update)
bv() { "$UV" pip show --python "$1" "$2" 2>/dev/null | awk '/^Version:/ {print $2}'; }
B_UV="$("$UV" --version 2>/dev/null | awk '{print $2}')" \
B_OJ="$(cut -c1-7 openjarvis/.jarvis-ref 2>/dev/null)" \
B_OL="$(tools/ollama/bin/ollama --version 2>&1 | grep -oE "[0-9]+\.[0-9]+\.[0-9]+" | tail -n 1)" \
B_PIPER="$(bv tts/.venv/bin/python piper-tts)" \
B_POCKET="$(bv tts/.venv/bin/python pocket-tts)" \
B_FW="$(bv openjarvis/.venv/bin/python faster-whisper)" \
B_TRIMESH="$(bv openjarvis/.venv/bin/python trimesh)" \
B_MANIFOLD="$(bv openjarvis/.venv/bin/python manifold3d)" \
B_TORCH="$( [[ -x scan3d/.venv/bin/python ]] && bv scan3d/.venv/bin/python torch)" \
B_NODE="$(cat tools/node/version 2>/dev/null)" \
B_LEGO="$(cat tools/lego/version 2>/dev/null)" \
B_SCRCPY="$SCRCPY_VER" \
B_COLMAP="$( [[ -f scan3d/pgm/ready ]] && ls scan3d/pgm/conda-meta 2>/dev/null | grep -oE '^colmap-[0-9.]+' | head -1 | cut -d- -f2)" \
B_CRUCIBLE="$( [[ -f crucible/ready ]] && cat crucible/version 2>/dev/null)" \
B_SPIELE="$( [[ -f spiele/ready ]] && cat spiele/version 2>/dev/null)" \
B_BLENDER="$( [[ -f blender/ready ]] && cat blender/version 2>/dev/null)" \
B_RUFLO="$( [[ -f ruflo/ready ]] && cat ruflo/version 2>/dev/null)" \
B_ECC="$(grep -oE '"version": "[0-9.]+"' ecc/texte/stand.json 2>/dev/null | cut -d'"' -f4)" \
B_SLICER="$( [[ -f slicer/ready ]] && slicer/prusa-slicer --help 2>/dev/null | head -1 | grep -oE '[0-9]+\.[0-9]+\.[0-9]+' | head -1)" \
B_NEU="$(IFS=,; echo "${GELADEN[*]:-}")" \
PY - <<'PYEOF' || true
import json, os, time
names = [("UV", "uv (Python-Werkzeug)"), ("OJ", "OpenJarvis"), ("OL", "Ollama"), ("PIPER", "Piper (Stimme)"), ("POCKET", "Pocket TTS (natürliche Stimme)"),
         ("FW", "faster-whisper (Spracherkennung)"), ("NODE", "Node (Weltblick, Crucible, Ruflo)"), ("TORCH", "PyTorch (3D-Scan)"),
         ("TRIMESH", "trimesh (3D)"), ("MANIFOLD", "manifold3d (3D-Designer)"), ("COLMAP", "COLMAP (Photogrammetrie)"),
         ("SLICER", "PrusaSlicer"), ("CRUCIBLE", "Crucible (3D-Szenen)"), ("SPIELE", "three.js (Spiele)"), ("BLENDER", "Blender (3D-Modelle)"), ("RUFLO", "Ruflo (KI-Team)"), ("ECC", "ECC (Fachwissen fürs Programmieren)"), ("LEGO", "lego (Zertifikate)"), ("SCRCPY", "scrcpy (Android-Bildschirm)")]
rows = [{"name": n, "version": os.environ.get("B_" + k, "").strip()} for k, n in names if os.environ.get("B_" + k, "").strip()]
neu = [x.strip() for x in os.environ.get("B_NEU", "").split(",") if x.strip()]
os.makedirs("data", exist_ok=True)
with open("data/bausteine.json.neu", "w", encoding="utf-8") as f:
    json.dump({"t": int(time.time()), "bausteine": rows, "neu": neu}, f, ensure_ascii=False)
os.replace("data/bausteine.json.neu", "data/bausteine.json")
PYEOF

NEU_TXT="nichts, alles war schon aktuell"
(( ${#GELADEN[@]} )) && NEU_TXT="$(IFS=,; echo "${GELADEN[*]}" | sed 's/,/, /g')"
ENDE=("Neu geladen" "$NEU_TXT" "Dauer" "$(_dur $((SECONDS - INSTALL_START)))")
if [[ "$ALLES_NEU" == "1" ]]; then ENDE+=("Hinweis" "JARVIS_ALLES_NEU=1 steht noch in data/settings.env. Auf 0 setzen, sonst lädt jedes Update wieder alles."); fi
tafel "$([[ -n "${NUR// /}" ]] && echo "Bausteine fertig" || echo "Update fertig")" "${ENDE[@]}"
