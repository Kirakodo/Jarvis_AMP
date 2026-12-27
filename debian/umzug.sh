#!/usr/bin/env bash
# Umzug von Jarvis auf diesen Server. Aufgerufen von install-server.sh (--umzug) und "jarvis umzug".
#   umzug.sh starten   startet den Umzug als eigenen Dienst (jarvis-umzug) und zeigt zu
#   umzug.sh ansehen   zeigt den laufenden Umzug
#   umzug.sh lauf      der Umzug selbst (läuft im Dienst)
# Der alte Jarvis läuft bis zum Schluss weiter. Klappt etwas nicht, startet er wieder normal. Dort wird nie etwas gelöscht.
set -uo pipefail
. /usr/local/lib/jarvis/gemeinsam.sh
[[ $EUID == 0 ]] || ende "Bitte als root ausführen."

holer() { als_jarvis env JARVIS_UMZUG_CODE="$JARVIS_UMZUG_CODE" JARVIS_NEU_PORT="${NEU_PORT:-}" JARVIS_NEU_HOST="${NEU_HOST:-}" python3 -I "$LIB/umzug_holen.py" "$1" "$ORDNER"; }
puls() { holer puls >/dev/null 2>&1; }
merk() { python3 -I -c 'import json,sys; print(json.load(open(sys.argv[1], encoding="utf-8")).get(sys.argv[2]) or "")' "$ORDNER/data/umzug_neu.json" "$1" 2>/dev/null; }

ansehen() {
  local id pid
  id="$(systemctl show -p InvocationID --value jarvis-umzug.service)"   # genau dieser Lauf
  if [[ -z $id ]]; then
    case "$(cat $ETC/umzug.stand 2>/dev/null)" in
      ok) echo "Der Umzug ist fertig, es läuft keiner mehr."; return 0 ;;
      fehler) echo "Der letzte Umzug hat nicht geklappt. Weitermachen: jarvis umzug nochmal" ;;
      laeuft) echo "Der letzte Umzug wurde unterbrochen. Weitermachen: jarvis umzug nochmal" ;;
      *) echo "Hier läuft kein Umzug." ;;
    esac
    return 1
  fi
  echo "(Strg+C schließt nur die Anzeige, der Umzug läuft weiter. Wieder ansehen: jarvis umzug)"
  journalctl _SYSTEMD_INVOCATION_ID="$id" _TRANSPORT=stdout -o cat -n all -f & pid=$!
  trap 'kill $pid 2>/dev/null; exit 0' INT TERM
  while [[ "$(systemctl is-active jarvis-umzug.service)" =~ ^(active|activating)$ ]]; do sleep 2; done
  sleep 2; kill $pid 2>/dev/null
  [[ "$(cat $ETC/umzug.stand 2>/dev/null)" == ok ]]
}

starten() {
  [[ -s $ETC/umzug.env ]] || ende "Kein Umzugscode da."
  echo laeuft > $ETC/umzug.stand
  systemctl reset-failed jarvis-umzug.service 2>/dev/null
  systemd-run -q --unit=jarvis-umzug --description="Jarvis-Umzug" --property=EnvironmentFile=$ETC/umzug.env "$LIB/umzug.sh" lauf || ende "Umzug startet nicht."
  ansehen
}

ANGEHALTEN=0
schief() {
  rot "FEHLER: $*"
  if (( ANGEHALTEN )); then
    echo "Der neue Jarvis wird angehalten, der alte startet wieder normal ..."
    systemctl disable -q --now $DIENST 2>/dev/null
    holer abbruch
  fi
  echo fehler > $ETC/umzug.stand
  echo "Der alte Server läuft normal weiter. Noch einmal versuchen: jarvis umzug nochmal (macht dort weiter, wo es aufgehört hat)"
  exit 1
}

lauf() {
  : "${JARVIS_UMZUG_CODE:?}"
  schritt "1/7 Alten Server prüfen"
  holer pruefen || schief "Der alte Server ist nicht bereit, Grund steht oben."

  local neu="$ETC/jarvis.env.umzug"
  ( umask 077; holer env > "$neu" ) || schief "Einstellungen nicht bekommen."
  grep -q '^JARVIS_HUD_PASSWORD=' "$neu" || schief "Das HUD-Passwort fehlt in den Einstellungen des alten Servers."
  mv "$neu" $ENVF; chown root:root $ENVF; chmod 600 $ENVF
  [[ -z "${UMZUG_PORT:-}" ]] || env_setzen JARVIS_HUD_PORT "$UMZUG_PORT"
  NEU_PORT="$(hud_port)"
  if ss -Hltn "sport = :$NEU_PORT" 2>/dev/null | grep -q .; then schief "Port $NEU_PORT ist hier schon belegt."; fi
  local tz; tz="$(merk zeitzone)"
  timedatectl set-timezone "${tz:-Europe/Berlin}" 2>/dev/null
  if command -v ufw >/dev/null && ufw status 2>/dev/null | grep -q '^Status: active'; then ufw allow "$NEU_PORT/tcp" >/dev/null; fi

  schritt "2/7 Daten holen (Jarvis läuft auf dem alten Server weiter)"
  holer holen || schief "Daten nicht vollständig bekommen."

  schritt "3/7 Programme installieren (15 bis 60 Minuten)"
  programme || schief "Installation der Programme fehlgeschlagen."

  schritt "4/7 Holen, was sich inzwischen geändert hat"
  holer holen || schief "Daten nicht vollständig bekommen."
  # Alte Pfade (in Datenbanken, Einstellungen, Python-Umgebungen) zeigen weiter auf die richtigen Dateien
  local alt; alt="$(merk alt_ordner)"
  if [[ $alt =~ ^/[A-Za-z0-9._/@\ -]+$ && $alt != *..* && ! $alt =~ ^/(etc|usr|bin|sbin|lib|lib64|boot|dev|proc|sys|run|root)(/|$) && ! -e $alt && ! -L $alt ]]; then
    mkdir -p "$(dirname "$alt")" && ln -s "$ORDNER" "$alt" && echo "  Alter Pfad $alt zeigt jetzt auf $ORDNER"
  fi

  schritt "5/7 Alten Jarvis anhalten, Datenbanken und Rest holen"
  ANGEHALTEN=1
  holer schluss || schief "Letzter Durchgang fehlgeschlagen."

  schritt "6/7 Jarvis hier starten"
  rm -rf "$ORDNER/app.alt"
  unit_schreiben
  systemctl restart $DIENST
  warte_auf_hud 1200 puls || { journalctl -u $DIENST -o cat -n 25 | sed 's/^/  | /'; schief "Der neue Jarvis antwortet nicht."; }

  schritt "7/7 Alter Server leitet weiter und rechnet ab jetzt mit"
  NEU_HOST="$(curl -4 -fsS --max-time 8 https://api.ipify.org 2>/dev/null)"
  holer fertig || schief "Der alte Server erreicht den neuen nicht."
  systemctl enable -q $DIENST
  ANGEHALTEN=0
  rm -f $ETC/umzug.env
  echo ok > $ETC/umzug.stand
  printf '\n✓ Jarvis ist umgezogen. Passwort, App und PC bleiben, wie sie sind.\n  Die alte Adresse geht weiter. Neue Adresse:\n'
  adressen
}

case "${1:-}" in
  starten) starten ;;
  ansehen) ansehen ;;
  lauf) lauf ;;
  *) ende "Unbekannter Aufruf" ;;
esac
