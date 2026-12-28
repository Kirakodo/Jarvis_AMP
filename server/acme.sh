#!/usr/bin/env bash
# Echtes HTTPS-Zertifikat (Let's Encrypt) per DNS-Pruefung - braucht keinen offenen Port 80/443.
# Wird von start.sh eingebunden. Einstellungen in data/settings.env:
#   JARVIS_DOMAIN        z. B. jarvis.example.com (A-Record auf den Server) oder jarvis-beispiel.duckdns.org
#   Pruefweg automatisch:
#     - AMP-Port 443: TLS-ALPN direkt auf dem Port, nur A-Record noetig (kein DNS-Dienst).
#       Bei einer Erneuerung ist das HUD dafuer ca. 30 Sekunden aus.
#     - sonst DNS-Pruefung ueber JARVIS_DNS_PROVIDER (Standard duckdns; auch cloudflare, ...)
#   JARVIS_DNS_PROVIDER  lego-DNS-Anbieter, Standard duckdns
#   DUCKDNS_TOKEN        Token von duckdns.org (bzw. die Variablen des gewaehlten Anbieters)
#   JARVIS_ACME_EMAIL    optional, fuer Hinweise von Let's Encrypt

acme_dir="$R/data/acme"
LEGO="$R/tools/lego/lego"

duckdns_update() {  # haelt die DuckDNS-Adresse auf der aktuellen IP des Servers
  # nur fuer eine DuckDNS-Adresse; bei eigener Domain zeigt der A-Eintrag fest auf den Server
  [[ "${JARVIS_DNS_PROVIDER:-duckdns}" == "duckdns" && -n "${DUCKDNS_TOKEN:-}" && "$JARVIS_DOMAIN" == *.duckdns.org ]] || return 0
  local sub="${JARVIS_DOMAIN%.duckdns.org}"
  local r
  r=$("$R/openjarvis/.venv/bin/python" -c "import urllib.request,sys; print(urllib.request.urlopen(sys.argv[1], timeout=10).read().decode())" \
      "https://www.duckdns.org/update?domains=${sub}&token=${DUCKDNS_TOKEN}&ip=" 2>/dev/null)
  [[ "$r" == OK* ]] || echo "WARNUNG: DuckDNS-Update fehlgeschlagen (Name oder Token prüfen)."
}

lego_major() { "$1" --version 2>/dev/null | grep -oE '[0-9]+\.[0-9]+\.[0-9]+' | head -n 1 | cut -d. -f1; }

acme_ordner() {  # acme_ordner <hauptversion>: jede Hauptversion hat ihren eigenen Ordner, so geht der Weg zurueck immer
  (( $1 <= 4 )) && echo "$acme_dir" || echo "$acme_dir-v$1"
}

acme_crt() {  # neuestes Zertifikat der Domain, egal welche lego-Version es geholt hat
  local f best=""
  for f in "$acme_dir"/certificates/"$JARVIS_DOMAIN".crt "$acme_dir"-v*/certificates/"$JARVIS_DOMAIN".crt; do
    [[ -s "$f" && -s "${f%.crt}.key" ]] || continue
    [[ -z "$best" || "$f" -nt "$best" ]] && best="$f"
  done
  echo "$best"
}

acme_lego() {  # acme_lego <lego-programm>: Zertifikat holen oder erneuern. lego 5 hat andere Befehle als lego 4
  local lego="$1" v dir alt i crt args=() mail="${JARVIS_ACME_EMAIL:-jarvis@${JARVIS_DOMAIN}}"
  v="$(lego_major "$lego")"; [[ -n "$v" ]] || return 1
  dir="$(acme_ordner "$v")"; crt="$dir/certificates/$JARVIS_DOMAIN.crt"
  if (( v <= 4 )); then
    args=(--accept-tos --path "$dir" --domains "$JARVIS_DOMAIN" --email "$mail" --key-type ec256)
    if acme_tls_mode; then args+=(--tls --tls.port ":$HUD_PORT"); else args+=(--dns "$JARVIS_DNS_PROVIDER"); fi
    if [[ -s "$crt" ]]; then args+=(renew --days 90 --no-random-sleep); else args+=(run); fi
  else
    if [[ ! -d "$dir" ]]; then   # Konto und Zertifikat der vorherigen Version uebernehmen, das Original bleibt unveraendert
      for (( i = v - 1; i >= 4; i-- )); do
        alt="$(acme_ordner "$i")"; [[ -d "$alt/accounts" ]] || continue
        rm -rf "$dir.neu"
        if mkdir -p "$dir.neu" && cp -a "$alt/accounts" "$alt/certificates" "$dir.neu/" && (cd "$dir.neu" && timeout 60 "$lego" migrate --path "$dir.neu" <<< "Y"); then mv "$dir.neu" "$dir"
        else echo "Umzug des Let's-Encrypt-Kontos ging nicht, lege ein neues an"; rm -rf "$dir.neu"; fi
        break
      done
    fi
    args=(run --accept-tos --path "$dir" --domains "$JARVIS_DOMAIN" --email "$mail" --key-type EC256 --no-random-sleep --renew-force)
    if acme_tls_mode; then args+=(--tls --tls.address ":$HUD_PORT"); else args+=(--dns "$JARVIS_DNS_PROVIDER"); fi
  fi
  timeout 600 "$lego" "${args[@]}" < /dev/null && [[ -s "$crt" ]]   # nie auf eine Eingabe warten
}

acme_holen() {  # mit dem installierten lego; klappt das nicht, mit der vorherigen Version (tools/lego.alt)
  acme_lego "$LEGO" >> "$R/data/logs/acme.log" 2>&1 && return 0
  [[ -x "$R/tools/lego.alt/lego" ]] || return 1
  echo "Neues lego hat kein Zertifikat bekommen, versuche es mit der vorherigen Version ..."
  acme_lego "$R/tools/lego.alt/lego" >> "$R/data/logs/acme.log" 2>&1
}

acme_cert() {  # setzt JARVIS_HUD_CERT/KEY auf das echte Zertifikat; Rueckgabe 1 = nicht verfuegbar
  [[ -n "${JARVIS_DOMAIN:-}" ]] || return 1
  [[ -x "$LEGO" ]] || { echo "WARNUNG: lego fehlt, bitte 'Update' klicken."; return 1; }
  local crt; crt="$(acme_crt)"
  if ! acme_tls_mode; then
    export JARVIS_DNS_PROVIDER="${JARVIS_DNS_PROVIDER:-duckdns}"
    duckdns_update
  fi
  if [[ -n "$crt" ]]; then
    acme_due "$crt" || { acme_use "$crt"; return 0; }
    if acme_tls_mode && [[ "${1:-}" == renew ]]; then   # Port fuer die Pruefung kurz freigeben
      touch "$R/data/hud.pause"; kill "$(cat "$R/data/hud.pid" 2>/dev/null)" 2>/dev/null; sleep 3
    fi
    acme_holen || echo "WARNUNG: Zertifikat-Erneuerung fehlgeschlagen, siehe data/logs/acme.log"
  else
    echo "Hole Zertifikat für $JARVIS_DOMAIN bei Let's Encrypt (dauert bis zu 2 Minuten) ..."
    acme_holen || { echo "WARNUNG: Zertifikat nicht erhalten, siehe data/logs/acme.log. Nutze eigenes Zertifikat."; return 1; }
  fi
  rm -f "$R/data/hud.pause"
  crt="$(acme_crt)"
  [[ -n "$crt" ]] || return 1
  acme_use "$crt"
}

acme_use() {  # immer derselbe Pfad: start.sh startet das HUD nach einer Erneuerung mit den alten Umgebungsvariablen neu
  local ziel="$acme_dir/aktiv"
  if ! cmp -s "$1" "$ziel/hud.crt" || ! cmp -s "${1%.crt}.key" "$ziel/hud.key"; then
    mkdir -p "$ziel" && chmod 700 "$ziel"
    cp -p "${1%.crt}.key" "$ziel/hud.key.neu" && cp -p "$1" "$ziel/hud.crt.neu" && chmod 600 "$ziel/hud.key.neu" \
      && mv -f "$ziel/hud.key.neu" "$ziel/hud.key" && mv -f "$ziel/hud.crt.neu" "$ziel/hud.crt"
  fi
  export JARVIS_HUD_CERT="$ziel/hud.crt" JARVIS_HUD_KEY="$ziel/hud.key"
}

acme_tls_mode() {  # TLS-ALPN geht nur auf Port 443 und ohne eingetragenen DNS-Anbieter
  [[ "$HUD_PORT" == 443 && -z "${JARVIS_DNS_PROVIDER:-}" && -z "${DUCKDNS_TOKEN:-}" ]]
}

acme_due() {  # 0 = erneuern: weniger als ein Drittel der Laufzeit uebrig, hoechstens 30 Tage vorher (Laufzeiten werden kuerzer)
  "$R/openjarvis/.venv/bin/python" -I -c "
import ssl, sys, time
c = ssl._ssl._test_decode_cert(sys.argv[1])
von, bis = (ssl.cert_time_to_seconds(c[k]) for k in ('notBefore', 'notAfter'))
sys.exit(0 if bis - time.time() < min(30 * 86400, (bis - von) / 3) else 1)" "$1" 2>/dev/null
}

acme_renew_loop() {  # alle 12 Stunden pruefen; bei neuem Zertifikat HUD neu starten
  while sleep 43200; do
    local before after
    before=$(stat -c %Y "$JARVIS_HUD_CERT" 2>/dev/null)
    acme_cert renew >/dev/null || continue
    after=$(stat -c %Y "$JARVIS_HUD_CERT" 2>/dev/null)
    if [[ "$before" != "$after" ]]; then
      echo "[Jarvis] Zertifikat erneuert, HUD startet neu"
      touch "$R/data/hud.neustart"
      kill "$(cat "$R/data/hud.pid" 2>/dev/null)" 2>/dev/null
    fi
  done
}
