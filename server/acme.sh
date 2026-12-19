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
  [[ "$r" == OK* ]] || echo "WARNUNG: DuckDNS-Update fehlgeschlagen (Name oder Token pruefen)."
}

acme_cert() {  # setzt JARVIS_HUD_CERT/KEY auf das echte Zertifikat; Rueckgabe 1 = nicht verfuegbar
  [[ -n "${JARVIS_DOMAIN:-}" ]] || return 1
  [[ -x "$LEGO" ]] || { echo "WARNUNG: lego fehlt, bitte 'Update' klicken."; return 1; }
  local crt="$acme_dir/certificates/$JARVIS_DOMAIN.crt"
  local args=(--accept-tos --path "$acme_dir" --domains "$JARVIS_DOMAIN"
              --email "${JARVIS_ACME_EMAIL:-jarvis@${JARVIS_DOMAIN}}")
  if acme_tls_mode; then
    args+=(--tls --tls.port ":$HUD_PORT")
  else
    export JARVIS_DNS_PROVIDER="${JARVIS_DNS_PROVIDER:-duckdns}"
    duckdns_update
    args+=(--dns "$JARVIS_DNS_PROVIDER")
  fi
  if [[ -s "$crt" ]]; then
    acme_due "$crt" || { acme_use "$crt"; return 0; }
    if acme_tls_mode && [[ "${1:-}" == renew ]]; then   # Port fuer die Pruefung kurz freigeben
      touch "$R/data/hud.pause"; kill "$(cat "$R/data/hud.pid" 2>/dev/null)" 2>/dev/null; sleep 3
    fi
    "$LEGO" "${args[@]}" renew --days 30 >> "$R/data/logs/acme.log" 2>&1 || echo "WARNUNG: Zertifikat-Erneuerung fehlgeschlagen, siehe data/logs/acme.log"
  else
    echo "Hole Zertifikat fuer $JARVIS_DOMAIN bei Let's Encrypt (dauert bis zu 2 Minuten) ..."
    "$LEGO" "${args[@]}" run >> "$R/data/logs/acme.log" 2>&1 \
      || { echo "WARNUNG: Zertifikat nicht erhalten, siehe data/logs/acme.log. Nutze eigenes Zertifikat."; return 1; }
  fi
  rm -f "$R/data/hud.pause"
  [[ -s "$crt" ]] || return 1
  acme_use "$crt"
}

acme_use() { export JARVIS_HUD_CERT="$1" JARVIS_HUD_KEY="${1%.crt}.key"; }

acme_tls_mode() {  # TLS-ALPN geht nur auf Port 443 und ohne eingetragenen DNS-Anbieter
  [[ "$HUD_PORT" == 443 && -z "${JARVIS_DNS_PROVIDER:-}" && -z "${DUCKDNS_TOKEN:-}" ]]
}

acme_due() {  # 0 = laeuft in weniger als 30 Tagen ab
  "$R/openjarvis/.venv/bin/python" -I -c "
import ssl, sys, time
na = ssl._ssl._test_decode_cert(sys.argv[1])['notAfter']
sys.exit(0 if ssl.cert_time_to_seconds(na) - time.time() < 30 * 86400 else 1)" "$1" 2>/dev/null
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
