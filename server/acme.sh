#!/usr/bin/env bash
# Echtes HTTPS-Zertifikat (Let's Encrypt) per DNS-Pruefung - braucht keinen offenen Port 80/443.
# Wird von start.sh eingebunden. Einstellungen in data/settings.env:
#   JARVIS_DOMAIN        z. B. jarvis-beispiel.duckdns.org oder eigene Domain wie jarvis.example.com
#                        (eigene Domain: CNAME _acme-challenge.<domain> -> <name>.duckdns.org, lego folgt dem CNAME)
#   JARVIS_DNS_PROVIDER  lego-DNS-Anbieter, Standard duckdns (auch: cloudflare, acme-dns, ...)
#   DUCKDNS_TOKEN        Token von duckdns.org (bzw. die Variablen des gewaehlten Anbieters)
#   JARVIS_ACME_EMAIL    optional, fuer Hinweise von Let's Encrypt

acme_dir="$R/data/acme"
LEGO="$R/tools/lego/lego"

duckdns_update() {  # haelt die DuckDNS-Adresse auf der aktuellen IP des Servers
  # nur fuer eine DuckDNS-Adresse; bei eigener Domain (z. B. Domain-Anbieter) zeigt der A-Eintrag fest auf den Server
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
  export JARVIS_DNS_PROVIDER="${JARVIS_DNS_PROVIDER:-duckdns}"
  duckdns_update
  local crt="$acme_dir/certificates/$JARVIS_DOMAIN.crt"
  local args=(--accept-tos --path "$acme_dir" --dns "$JARVIS_DNS_PROVIDER" --domains "$JARVIS_DOMAIN"
              --email "${JARVIS_ACME_EMAIL:-jarvis@${JARVIS_DOMAIN}}")
  if [[ -s "$crt" ]]; then
    "$LEGO" "${args[@]}" renew --days 30 >> "$R/data/logs/acme.log" 2>&1 || echo "WARNUNG: Zertifikat-Erneuerung fehlgeschlagen, siehe data/logs/acme.log"
  else
    echo "Hole Zertifikat fuer $JARVIS_DOMAIN bei Let's Encrypt (dauert bis zu 2 Minuten) ..."
    "$LEGO" "${args[@]}" run >> "$R/data/logs/acme.log" 2>&1 \
      || { echo "WARNUNG: Zertifikat nicht erhalten, siehe data/logs/acme.log. Nutze eigenes Zertifikat."; return 1; }
  fi
  [[ -s "$crt" ]] || return 1
  export JARVIS_HUD_CERT="$crt" JARVIS_HUD_KEY="$acme_dir/certificates/$JARVIS_DOMAIN.key"
  return 0
}

acme_renew_loop() {  # alle 12 Stunden pruefen; bei neuem Zertifikat HUD neu starten
  while sleep 43200; do
    local before after
    before=$(stat -c %Y "$JARVIS_HUD_CERT" 2>/dev/null)
    acme_cert >/dev/null || continue
    after=$(stat -c %Y "$JARVIS_HUD_CERT" 2>/dev/null)
    if [[ "$before" != "$after" ]]; then
      echo "[Jarvis] Zertifikat erneuert, HUD startet neu"
      kill "$(cat "$R/data/hud.pid" 2>/dev/null)" 2>/dev/null
    fi
  done
}
