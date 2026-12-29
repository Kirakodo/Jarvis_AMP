#!/usr/bin/env bash
# faster-whisper (Spracherkennung) unabhaengig von OpenJarvis erneuern. Aufruf: whisper_update.sh <jarvis-ordner> neu|zurueck|halten
#   neu      neueste Version von PyPI, danach Probe (whisper_probe.py). Rueckgabe 3 = passt nicht, die bisherige ist wieder da und
#            tools/whisper.passt_nicht nennt Version und Grund (mit Tab getrennt)
#   zurueck  die Version vor dem letzten "neu"
#   halten   nach einem OpenJarvis-Update: die selbst geholte Version wieder einsetzen, wenn OpenJarvis eine aeltere mitbringt
# Dienste muessen aus sein (laufende Python-Umgebung).
set -uo pipefail
R="${1:?jarvis-Ordner fehlt}"
HIER="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
UV="$R/tools/bin/uv"
PY="$R/openjarvis/.venv/bin/python"
M="$R/tools/whisper"
rm -f "$M.passt_nicht"
[[ -x "$PY" ]] || exit 0
liste() { "$UV" pip freeze --python "$PY" 2>/dev/null | grep -E '^[A-Za-z0-9._-]+==' | sort; }
version() { "$UV" pip show --python "$PY" faster-whisper 2>/dev/null | awk '/^Version:/ {print $2}'; }
hoeher() { [[ "$1" != "$2" && "$(printf '%s\n%s\n' "$1" "$2" | sort -V | tail -n 1)" == "$1" ]]; }
setze() { [[ ! -s "$1" ]] || "$UV" pip install --quiet --python "$PY" -r "$1"; }   # genau diese Versionen einsetzen
HAT="$(version)"
[[ -n "$HAT" ]] || exit 0
case "${2:-halten}" in
  halten)
    SOLL="$(sed -n 's/^faster-whisper==//p' "$M.eigene" 2>/dev/null)"
    [[ -n "$SOLL" ]] || exit 0
    if hoeher "$SOLL" "$HAT"; then setze "$M.eigene" && echo "faster-whisper bleibt bei $(version)."
    elif hoeher "$HAT" "$SOLL"; then rm -f "$M.eigene" "$M.alt"; fi ;;
  zurueck)
    [[ -s "$M.alt" ]] || { echo "Es gibt keine fruehere Version."; exit 1; }
    setze "$M.alt" || exit 1
    rm -f "$M.eigene" "$M.alt"
    echo "faster-whisper ist wieder $(version)." ;;
  neu)
    T="$(mktemp -d)"
    trap 'rm -rf "$T"' EXIT
    liste > "$T/vor"
    "$UV" pip install --quiet --python "$PY" faster-whisper --upgrade-package faster-whisper --upgrade-package ctranslate2; OK=$?
    liste > "$T/nach"
    comm -23 "$T/vor" "$T/nach" > "$T/alt"     # was sich geaendert hat: vorher und nachher
    comm -13 "$T/vor" "$T/nach" > "$T/neu"
    NEU="$(version)"
    GRUND=""
    [[ $OK == 0 && -s "$T/neu" ]] && GRUND="$("$PY" -I "$HIER/whisper_probe.py" "$R/data/.cache/huggingface/hub" 2>/dev/null | tail -n 1)"
    if [[ $OK != 0 || -n "$GRUND" ]]; then
      setze "$T/alt" || { echo "Die alte Version liess sich nicht wieder einsetzen."; exit 1; }
      [[ -n "$GRUND" ]] || { echo "faster-whisper liess sich nicht laden, $HAT bleibt."; exit 1; }
      printf '%s\tfaster-whisper %s %s.\n' "$NEU" "$NEU" "$GRUND" > "$M.passt_nicht"
      echo "faster-whisper $NEU $GRUND. Es bleibt bei $(version)."
      exit 3
    fi
    [[ -s "$T/neu" ]] || { echo "faster-whisper ist aktuell ($HAT)."; exit 0; }
    if [[ "$NEU" != "$HAT" ]]; then cp "$T/alt" "$M.alt"; cp "$T/neu" "$M.eigene"; fi
    echo "faster-whisper $NEU ist bereit." ;;
esac
