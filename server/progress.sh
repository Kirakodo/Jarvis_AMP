# Jarvis fuer AMP: Fortschritt in der AMP-Konsole anzeigen (von install.sh und start.sh eingebunden).
# Die Konsole zeigt nur ganze Zeilen. Lange Schritte melden sich deshalb regelmaessig mit einer neuen Zeile,
# damit man sieht, dass nichts haengt.

# So aktualisiert man von Hand: in AMP per Knopf, auf dem reinen Debian-Server per Befehl
UPDATEN="'Update' klicken"; [[ "${JARVIS_BETRIEB:-}" == debian ]] && UPDATEN="'jarvis update' ausführen"
PROGRESS_EVERY="${JARVIS_PROGRESS_EVERY:-10}"   # Sekunden zwischen zwei Meldungen

_mb() { awk -v b="${1:-0}" 'BEGIN { if (b >= 1073741824) printf "%.1f GB", b/1073741824; else if (b > 0 && b < 1048576) printf "%.0f KB", b/1024; else printf "%.0f MB", b/1048576 }'; }
_dur() { local s=$1; if (( s >= 60 )); then printf '%d:%02d min' $((s / 60)) $((s % 60)); else printf '%d s' "$s"; fi; }
# Darstellung wie beim Discord-Bot-Server: "──── Titel ─────", darunter Name und Wert mit gerader zweiter Spalte.
# Laengen ohne UTF-8-Folgebytes zaehlen, damit die Spalten auch ohne deutsche Locale (AMP) gerade bleiben.
_len() { local LC_ALL=C s=$1; s=${s//[$'\x80'-$'\xbf']/}; echo "${#s}"; }
_strich() { local i s=""; for (( i = 0; i < $1; i++ )); do s+="─"; done; printf '%s' "$s"; }
linie() { # linie <titel>: Trennlinie mit Ueberschrift, 56 Zeichen breit
  local n; n=$(( 50 - $(_len "$1") )); (( n < 4 )) && n=4
  echo "──── $1 $(_strich "$n")"
}
tafel() { # tafel <titel> <name> <wert> [<name> <wert> ...]
  local titel=$1 b=0 n i out; shift
  local a=("$@")
  for (( i = 0; i < ${#a[@]}; i += 2 )); do n=$(_len "${a[i]}"); (( n > b )) && b=$n; done
  out="$(linie "$titel")"
  for (( i = 0; i < ${#a[@]}; i += 2 )); do
    n=$(( b + 2 - $(_len "${a[i]}") ))
    out+=$'\n'"  ${a[i]}$(printf '%*s' "$n" '')${a[i+1]:-}"
  done
  printf '%s\n%s\n' "$out" "$(_strich 56)"
}
# leise <uv-befehl...>: Ausgabe von uv kurz und auf Deutsch. Nur Downloads ab 10 MB, Anzahl und Fehler bleiben stehen,
# die langen Paketlisten (+ name==1.2.3) fallen weg. Der Rueckgabewert bleibt der von uv (pipefail).
leise() (
  set -o pipefail
  "$@" 2>&1 | sed -uE \
    -e '/^ *[-+~] [A-Za-z0-9_.-]+(==| @ |$)/d' \
    -e '/^ *(Resolved|Prepared|Uninstalled|Audited|Checked|Downloaded|Built|Building|Using (CPython|Python)|Creating virtual|Activate with)/d' \
    -e 's/^Installed 1 package in (.*)$/  1 Paket neu installiert (\1)/' \
    -e 's/^Installed ([0-9]+) packages in (.*)$/  \1 Pakete neu installiert (\2)/' \
    -e '/^ *Downloading .*\(([0-9.]+KiB|[0-9](\.[0-9]+)?MiB)\)$/d' \
    -e 's/^ *Downloading (.*)$/  Lade \1/'
)
_size() { # Groesse einer Datei oder eines Ordners in Bytes
  [[ -e "$1" ]] || { echo 0; return; }
  if [[ -d "$1" ]]; then du -sb "$1" 2>/dev/null | cut -f1; else stat -c %s "$1" 2>/dev/null || echo 0; fi
}

# dl <url> <datei>: Download mit Anzeige "45 MB von 170 MB (26 %)"
dl() {
  local url=$1 out=$2 name total pid start rc last=0 now cur pct
  name="${out##*/}"
  start=$SECONDS
  total=0
  if command -v curl >/dev/null 2>&1; then
    total=$(curl -fsSLI --connect-timeout 20 "$url" 2>/dev/null | tr -d '\r' | awk 'tolower($1)=="content-length:" {v=$2} END {print v+0}') || total=0   # nur für die Anzeige, darf die Installation nicht beenden
    curl -fsSL --retry 5 --retry-delay 10 --retry-all-errors --connect-timeout 30 -o "$out" "$url" &
  else
    wget -q --tries=5 --timeout=60 -O "$out" "$url" &
  fi
  pid=$!
  local gezeigt=0   # Startzeile nur, wenn es laenger als einen Moment dauert
  while kill -0 "$pid" 2>/dev/null; do
    sleep 1
    now=$SECONDS
    kill -0 "$pid" 2>/dev/null || break
    if (( ! gezeigt )); then
      gezeigt=1; last=$now
      echo "  Lade $name$( (( total > 0 )) && printf ' (%s)' "$(_mb "$total")") ..."
      continue
    fi
    (( now - last >= PROGRESS_EVERY )) || continue
    last=$now
    cur=$(_size "$out")
    if (( total > 0 )); then
      pct=$(( cur * 100 / total ))
      echo "  ... $name: $(_mb "$cur") von $(_mb "$total") ($pct %), $(_dur $((now - start)))"
    else
      echo "  ... $name: $(_mb "$cur") geladen, $(_dur $((now - start)))"
    fi
  done
  wait "$pid"; rc=$?
  if (( rc == 0 )); then
    echo "  ✓ $name geladen: $(_mb "$(_size "$out")") in $(_dur $((SECONDS - start)))"
  else
    echo "  FEHLER beim Download von $name (Code $rc)."
  fi
  return $rc
}

# busy <text> <befehl...>: fuehrt den Befehl aus und meldet regelmaessig "laeuft noch".
# Mit BUSY_WATCH=<ordner> wird zusaetzlich angezeigt, wie viel dort schon angekommen ist (z. B. Download-Zwischenspeicher).
busy() {
  local text=$1; shift
  local watch="${BUSY_WATCH:-}" start=$SECONDS last=$SECONDS base=0 pid rc cur extra gezeigt=0
  [[ -n $watch ]] && base=$(_size "$watch")
  "$@" &
  pid=$!
  while kill -0 "$pid" 2>/dev/null; do
    sleep 1
    if (( ! gezeigt )) && kill -0 "$pid" 2>/dev/null; then gezeigt=1; echo "  $text ..."; fi
    (( SECONDS - last >= PROGRESS_EVERY * 2 )) || continue
    last=$SECONDS
    kill -0 "$pid" 2>/dev/null || break
    extra=""
    if [[ -n $watch ]]; then
      cur=$(_size "$watch")
      (( cur > base )) && extra=", bisher $(_mb $((cur - base))) geladen"
    fi
    echo "  ... $text läuft noch ($(_dur $((SECONDS - start)))$extra)"
  done
  wait "$pid"; rc=$?
  if (( rc == 0 )); then echo "  ✓ $text ($(_dur $((SECONDS - start))))"; fi
  return $rc
}
