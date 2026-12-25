#!/usr/bin/env bash
# Jarvis Sicherheitstests: Strix (github.com/usestrix/strix, Apache-2.0) auf dem Server mit Docker verbinden.
# Einmalig als root ausfuehren (macht Jarvis selbst: Sicherheitstests > Docker > "Beheben"), oder von Hand:
#   curl -fsSL https://raw.githubusercontent.com/Kirakodo/Jarvis_AMP/main/server/strix/strix-setup.sh | bash
# Nochmal ausfuehren ist harmlos (holt die neueste Strix-Version). Wieder entfernen: ... | bash -s -- entfernen
#
# Warum kein freigegebener Docker-Socket: Wer an den Socket darf, ist auf dem Server root. Jarvis bekommt ihn deshalb NICHT.
# Jarvis legt nur Auftraege in <Jarvis-Daten>/ctl/strix/req-*. Der Umschalter /usr/local/sbin/jarvis-strix-ctl (root, systemd)
# prueft sie und startet Strix im eigenen Container. Erlaubt sind nur: Status, Test eines Ziels, Stopp, Strix aktualisieren.
set -euo pipefail
umask 022
DATA=/var/lib/jarvis-strix

[[ $EUID -eq 0 ]] || { echo "Bitte als root ausfuehren (z. B. mit sudo)."; exit 1; }

if [[ "${1:-}" == entfernen ]]; then
  systemctl disable --now jarvis-strix-ctl.path >/dev/null 2>&1 || true
  if command -v docker >/dev/null; then
    ids="$(docker ps -aq --filter label=jarvis-strix)"; [[ -z $ids ]] || docker rm -f $ids >/dev/null 2>&1 || true
    docker image rm jarvis-strix:latest >/dev/null 2>&1 || true
  fi
  if [[ -r /etc/jarvis-strix.conf ]]; then . /etc/jarvis-strix.conf; rm -f "$CTL/status"; fi
  rm -f /etc/jarvis-strix.conf /usr/local/sbin/jarvis-strix-ctl /etc/systemd/system/jarvis-strix-ctl.path /etc/systemd/system/jarvis-strix-ctl.service
  rm -rf "$DATA"/*
  systemctl daemon-reload >/dev/null 2>&1 || true
  echo "Fertig. Der Umschalter ist entfernt."
  exit 0
fi

hud_pid() { pgrep -f 'python[0-9.]* .*hud_server\.py' | head -1 || true; }
hud_ctl() {  # $1 = Name des Auftragsordners, gibt den Server-Pfad aus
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

echo "[1/4] Docker pruefen"
if ! command -v docker >/dev/null; then
  command -v apt-get >/dev/null || { echo "FEHLER: Docker fehlt und kann hier nicht automatisch installiert werden."; exit 1; }
  echo "  Docker fehlt, ich installiere es ..."
  export DEBIAN_FRONTEND=noninteractive
  apt-get update -qq && apt-get install -y -qq docker.io >/dev/null
fi
docker info >/dev/null 2>&1 || systemctl enable --now docker >/dev/null 2>&1 || service docker start >/dev/null 2>&1 || true
for _ in $(seq 20); do docker info >/dev/null 2>&1 && break; sleep 1; done
docker info >/dev/null 2>&1 || { echo "FEHLER: Docker ist installiert, startet aber nicht (journalctl -u docker)."; exit 1; }
echo "  ok ($(docker version -f '{{.Server.Version}}'))"

echo "[2/4] Jarvis finden, Ordner und Rechte"
PID="$(hud_pid)"
if [[ -z $PID ]]; then
  echo "FEHLER: Jarvis laeuft gerade nicht. Bitte in AMP die Jarvis-Instanz starten, 1 Minute warten und das Skript erneut ausfuehren."
  exit 1
fi
CTL="$(hud_ctl strix)" || { echo "FEHLER: Den Datenordner von Jarvis im Container nicht gefunden (docker inspect)."; exit 1; }
JU="$(awk '/^Uid:/{print $2}' "/proc/$PID/status")"; JG="$(awk '/^Gid:/{print $2}' "/proc/$PID/status")"
mkdir -p "$CTL" "$DATA/runs"
chmod 755 "$(dirname "$CTL")"
if [[ -L $CTL || "$(realpath "$CTL")" != "$CTL" ]]; then echo "FEHLER: $CTL ist ein Verweis. Bitte pruefen und loeschen."; exit 1; fi
chown root:"$JG" "$CTL"; chmod 2770 "$CTL"; chmod 700 "$DATA" "$DATA/runs"
printf 'CTL=%q\nJU=%q\nJG=%q\n' "$CTL" "$JU" "$JG" > /etc/jarvis-strix.conf; chmod 644 /etc/jarvis-strix.conf
echo "  Auftragsordner: $CTL"

echo "[3/4] Umschalter einrichten"
cat > /usr/local/sbin/jarvis-strix-ctl <<'JARVIS_CTL_SCRIPT'
#!/usr/bin/env bash
# Jarvis Strix-Umschalter (installiert von strix-setup.sh).
#   jarvis-strix-ctl            Status neu schreiben
#   jarvis-strix-ctl bauen      Strix-Abbild bauen/aktualisieren
#   jarvis-strix-ctl request    Auftraege aus $CTL/req-* ausfuehren
#   jarvis-strix-ctl lauf ID    einen Test ausfuehren (startet der Umschalter selbst)
# Auftrag (eine Zeile je Feld, name=<base64>): action=status|start|stop|update, id, ziel, modus, instruktion,
#   llm, key, base, github. ziel ist eine Adresse oder "upload" (dann liegt der Code als in-<id>.tar daneben).
# Antworten: status, log-<id>, out-<id>.tgz und zuletzt ende-<id> (Rueckgabewert).
set -uo pipefail
umask 077
DATA=/var/lib/jarvis-strix
. /etc/jarvis-strix.conf || exit 1
IMG="${JARVIS_STRIX_IMAGE:-jarvis-strix:latest}"

# Alles im Auftragsordner passiert mit den Rechten von Jarvis: ein untergeschobener Verweis bringt so nie mehr, als Jarvis eh darf.
als_jarvis() { setpriv --reuid "$JU" --regid "$JG" --clear-groups "$@"; }
put() { als_jarvis bash -c 'umask 077; t="$(mktemp "$1/.w.XXXXXX")" && cat > "$t" && mv -f "$t" "$1/$2"' _ "$CTL" "$1"; }

status() {
  local d s
  d="$(docker version -f '{{.Server.Version}}' 2>/dev/null)" || d=""
  s="$(docker image inspect -f '{{index .Config.Labels "strix.version"}}' "$IMG" 2>/dev/null)" || s=""
  printf 'docker=%s\nstrix=%s\nbau=%s\nt=%s\n' "$d" "$s" "${1:-}" "$(date +%s)" | put status
}

bauen() {
  local ver
  status laeuft
  ver="$(docker run --rm python:3.13-slim python -c 'import json,urllib.request as u; print(json.load(u.urlopen("https://pypi.org/pypi/strix-agent/json",timeout=20))["info"]["version"])' 2>/dev/null | tr -cd '0-9a-z.')"
  if docker build -t "$IMG" --label "strix.version=${ver:-ja}" --build-arg "STRIX=strix-agent${ver:+==$ver}" - <<'DOCKERFILE'
FROM docker:cli AS cli
FROM python:3.13-slim
ARG STRIX
RUN apt-get update -qq && apt-get install -y -qq --no-install-recommends git ca-certificates >/dev/null && rm -rf /var/lib/apt/lists/*
COPY --from=cli /usr/local/bin/docker /usr/local/bin/docker
RUN pip install --no-cache-dir -q "$STRIX"
DOCKERFILE
  then status; else status fehler; return 1; fi
}

aufraeumen() {  # Strix-Container und seine Sandbox eines Laufs weg
  local ids
  ids="$(docker ps -aq --filter "label=jarvis-strix=$1"; docker ps -aq --filter "label=strix-run-id=$1")"
  [[ -z $ids ]] || docker rm -f $ids >/dev/null 2>&1
}

lauf() {
  local id=$1 D rc=1 pid alt="" neu puls t0 args=()
  [[ $id =~ ^[0-9a-f]{10}$ ]] || return 1
  D="$DATA/runs/$id"; [[ -d $D ]] || return 1
  mkdir -p "$D/arbeit/tmp"
  mapfile -d '' -t args < "$D/args"
  # Der Ordner liegt aussen und innen unter demselben Pfad, weil Strix ihn an seine Sandbox weiterreicht.
  docker run --rm --name "jarvis-strix-$id" --label "jarvis-strix=$id" --network host --env-file "$D/env" \
    -e STRIX_RUN_ID="$id" -e TMPDIR="$D/arbeit/tmp" -v /var/run/docker.sock:/var/run/docker.sock \
    -v "$D/arbeit:$D/arbeit" -w "$D/arbeit" "$IMG" strix "${args[@]}" > "$D/log" 2>&1 < /dev/null &
  pid=$!; t0=$(date +%s)
  while kill -0 "$pid" 2>/dev/null; do
    sleep 3
    neu="$(stat -c %s "$D/log")"
    [[ $neu == "$alt" ]] || { alt=$neu; tail -c 200000 "$D/log" | put "log-$id"; }
    # Meldet sich Jarvis 10 Minuten nicht mehr (Instanz aus), den Test beenden: er kostet sonst weiter KI-Guthaben.
    puls="$(stat -c %Y "$CTL/puls-$id" 2>/dev/null || echo "$t0")"
    if [[ -e $D/stopp ]] || (( $(date +%s) - (puls > t0 ? puls : t0) > 600 )); then
      echo "Test beendet." >> "$D/log"; aufraeumen "$id"
    fi
  done
  wait "$pid"; rc=$?
  aufraeumen "$id"
  tail -c 200000 "$D/log" | put "log-$id"
  if [[ -d $D/arbeit/strix_runs ]]; then tar -C "$D/arbeit" -czf - strix_runs 2>/dev/null | head -c 52428800 | put "out-$id.tgz"; fi
  echo "$rc" | put "ende-$id"
  rm -rf "$D"
}

auftrag() {
  local f=$1 REQ A id ziel modus inst llm key base gh D
  REQ="$(als_jarvis head -c 60000 "$f" 2>/dev/null)"; rm -f "$f"
  feld() { grep -m1 "^$1=" <<<"$REQ" | cut -d= -f2- | base64 -d 2>/dev/null | tr -d '\000\r'; }
  zeile() { feld "$1" | tr -d '\n'; }
  A="$(zeile action)"; id="$(zeile id)"
  case "$A" in
    status) status ;;
    update) bauen >/dev/null 2>&1 ;;
    stop) [[ $id =~ ^[0-9a-f]{10}$ && -d $DATA/runs/$id ]] && { touch "$DATA/runs/$id/stopp"; aufraeumen "$id"; } ;;
    start)
      [[ $id =~ ^[0-9a-f]{10}$ && ! -e $DATA/runs/$id ]] || return 1
      D="$DATA/runs/$id"; mkdir -p "$D/arbeit"
      ziel="$(zeile ziel)"; modus="$(zeile modus)"; inst="$(feld instruktion)"
      llm="$(zeile llm)"; key="$(zeile key)"; base="$(zeile base)"; gh="$(zeile github)"
      if [[ $ziel == upload ]]; then
        mkdir -m 755 "$D/arbeit/projekt"
        # Nur Dateien und Ordner, keine Verweise: sonst koennte der Code auf Dateien des Servers zeigen.
        if ! als_jarvis cat "$CTL/in-$id.tar" | docker run -i --rm --network none -v "$D/arbeit/projekt:/p" "$IMG" \
             sh -c 'tar -xf - -C /p --no-same-owner --no-same-permissions && find /p ! -type f ! -type d -delete'; then
          echo "Der Code-Ordner konnte nicht uebertragen werden." | put "log-$id"; echo 1 | put "ende-$id"; rm -rf "$D"; return 1
        fi
        rm -f "$CTL/in-$id.tar"
        ziel="$D/arbeit/projekt"
      elif [[ ! $ziel =~ ^https?://[^[:space:]]+$ ]]; then   # nie ein Pfad: der waere einer auf dem Server
        echo "Dieses Ziel ist nicht erlaubt." | put "log-$id"; echo 1 | put "ende-$id"; rm -rf "$D"; return 1
      fi
      printf '%s\0' -n "--target=$ziel" "--scan-mode=$([[ $modus == voll ]] && echo deep || echo quick)" > "$D/args"
      [[ -z $inst ]] || printf '%s\0' "--instruction=$inst" >> "$D/args"
      {
        printf 'STRIX_LLM=%s\nLLM_API_KEY=%s\nSTRIX_TELEMETRY=false\nNO_COLOR=1\nPYTHONUNBUFFERED=1\nGIT_TERMINAL_PROMPT=0\n' "$llm" "$key"
        [[ -z $base ]] || printf 'LLM_API_BASE=%s\n' "$base"
        # GitHub-Zugang nur fuer das Klonen: steht nicht im Projektordner, die Sandbox sieht ihn nicht.
        [[ -z $gh ]] || printf 'GIT_CONFIG_COUNT=1\nGIT_CONFIG_KEY_0=http.https://github.com/.extraheader\nGIT_CONFIG_VALUE_0=Authorization: Basic %s\n' \
          "$(printf 'x-access-token:%s' "$gh" | base64 -w0)"
      } > "$D/env"
      if [[ -d /run/systemd/system ]]; then systemd-run --quiet --collect --unit="jarvis-strix-$id" /usr/local/sbin/jarvis-strix-ctl lauf "$id"
      else setsid /usr/local/sbin/jarvis-strix-ctl lauf "$id" >/dev/null 2>&1 < /dev/null & fi ;;
    *) return 1 ;;
  esac
}

case "${1:-}" in
  lauf) lauf "${2:-}" ;;
  bauen) bauen ;;
  request)
    exec 9>/run/jarvis-strix-ctl.lock; flock 9
    # Reste von Laeufen, die ein Server-Neustart abgebrochen hat
    for d in "$DATA"/runs/*/; do
      [[ -d $d ]] || continue; i="$(basename "$d")"
      [[ -n "$(find "$d" -maxdepth 0 -mmin +5)" ]] && ! pgrep -f "jarvis-strix-ctl lauf $i" >/dev/null && { aufraeumen "$i"; echo 1 | put "ende-$i"; rm -rf "$d"; }
    done
    for _ in 1 2 3 4 5; do
      shopt -s nullglob; reqs=("$CTL"/req-*); shopt -u nullglob
      (( ${#reqs[@]} )) || break
      for f in "${reqs[@]}"; do auftrag "$f" 9>&-; done
    done ;;
  *) status ;;
esac
JARVIS_CTL_SCRIPT
chmod 755 /usr/local/sbin/jarvis-strix-ctl
cat > /etc/systemd/system/jarvis-strix-ctl.path <<JARVIS_UNIT
[Unit]
Description=Jarvis Strix-Umschalter (wartet auf Auftraege)
[Path]
PathExistsGlob=$CTL/req-*
Unit=jarvis-strix-ctl.service
[Install]
WantedBy=multi-user.target
JARVIS_UNIT
cat > /etc/systemd/system/jarvis-strix-ctl.service <<'JARVIS_UNIT'
[Unit]
Description=Jarvis Strix-Umschalter
After=docker.service
StartLimitIntervalSec=0
[Service]
Type=oneshot
ExecStart=/usr/local/sbin/jarvis-strix-ctl request
TimeoutStartSec=1800
JARVIS_UNIT
if [[ -d /run/systemd/system ]]; then
  systemctl daemon-reload
  systemctl enable jarvis-strix-ctl.path >/dev/null 2>&1
  systemctl restart jarvis-strix-ctl.path
else
  echo "  Hinweis: systemd nicht erreichbar, der Umschalter laeuft nur von Hand (jarvis-strix-ctl request)."
fi
echo "  ok"

echo "[4/4] Strix laden (eigenes Docker-Abbild, 1 bis 3 Minuten)"
if [[ -n ${JARVIS_STRIX_IMAGE:-} ]]; then /usr/local/sbin/jarvis-strix-ctl
else /usr/local/sbin/jarvis-strix-ctl bauen || { echo "FEHLER: Strix konnte nicht geladen werden."; exit 1; }; fi
echo "Fertig. Docker ist fuer die Sicherheitstests bereit."
