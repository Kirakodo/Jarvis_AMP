# Jarvis auf Debian: gemeinsame Teile von install-server.sh, umzug.sh und dem Befehl "jarvis". Liegt auf dem Server in /usr/local/lib/jarvis
# und gehört root: Was als root läuft, kann der Benutzer jarvis nicht ändern.
LIB=/usr/local/lib/jarvis
ETC=/etc/jarvis
ENVF=$ETC/jarvis.env
NUTZER=jarvis
DIENST=jarvis.service
ORDNER=/opt/jarvis
[[ -r $ETC/ordner ]] && ORDNER="$(<"$ETC/ordner")"

rot() { printf '\033[31m%s\033[0m\n' "$*" >&2; }
ende() { rot "FEHLER: $*"; exit 1; }
schritt() { printf '\n\033[36m▶ %s\033[0m\n' "$*"; }
als_jarvis() { ( cd "$ORDNER" && exec runuser -u "$NUTZER" -- env -i HOME="$ORDNER/data" USER="$NUTZER" LOGNAME="$NUTZER" LANG=C.UTF-8 PATH=/usr/local/bin:/usr/bin:/bin "$@" ); }

env_lesen() { # env_lesen <NAME>: Wert aus jarvis.env, ohne die Datei auszuführen
  python3 -I - "$ENVF" "$1" <<'PY'
import re, sys
try: t = open(sys.argv[1], encoding="utf-8").read()
except OSError: sys.exit(0)
m = re.search(r'^' + sys.argv[2] + r'="((?:[^"\\]|\\.)*)"', t, re.M | re.S)
print(re.sub(r'\\(.)', r'\1', m[1], flags=re.S) if m else "")
PY
}
env_setzen() { # env_setzen <NAME> <WERT>
  WERT="$2" python3 -I - "$ENVF" "$1" <<'PY'
import os, re, sys
p, k, v = sys.argv[1], sys.argv[2], os.environ["WERT"]
try: t = open(p, encoding="utf-8").read()
except OSError: t = ""
t = re.sub(r'^' + k + r'="(?:[^"\\]|\\.)*"\n?', '', t, flags=re.M | re.S)
if t and not t.endswith("\n"): t += "\n"
t += k + '="' + re.sub(r'([\\"$`])', r'\\\1', v) + '"\n'
fd = os.open(p + ".neu", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
with os.fdopen(fd, "w", encoding="utf-8") as f: f.write(t)
os.replace(p + ".neu", p)
PY
}
hud_port() { local p; p="$(env_lesen JARVIS_HUD_PORT)"; echo "${p:-8765}"; }

programme() { # Programme holen/aktualisieren (install.sh), als Benutzer jarvis mit den Einstellungen aus jarvis.env
  als_jarvis bash -c 'set -a; . /dev/stdin; JARVIS_BETRIEB=debian; set +a; exec bash app/server/install.sh </dev/null' < "$ENVF"
}

unit_schreiben() {
  cat > /etc/systemd/system/$DIENST <<UNIT
[Unit]
Description=Jarvis
Wants=network-online.target
After=network-online.target

[Service]
User=$NUTZER
WorkingDirectory=$ORDNER
EnvironmentFile=$ENVF
Environment=JARVIS_BETRIEB=debian LANG=C.UTF-8
ExecStart=/bin/bash $ORDNER/app/server/start.sh
Restart=always
RestartSec=5
KillMode=mixed
TimeoutStopSec=45
LimitNOFILE=65536
OOMPolicy=continue
AmbientCapabilities=CAP_NET_BIND_SERVICE

[Install]
WantedBy=multi-user.target
UNIT
  systemctl daemon-reload
}

hud_antwortet() { # 0 = das HUD antwortet richtig (nicht nur die Wartungsseite)
  [[ "$(curl -sk -o /dev/null --max-time 10 --noproxy '*' -w '%{http_code}' "https://127.0.0.1:$(hud_port)/login")" =~ ^(200|303)$ ]]
}
warte_auf_hud() { # warte_auf_hud <sekunden> [<befehl jede Minute>]
  local t0=$SECONDS n=0
  until hud_antwortet; do
    (( SECONDS - t0 > $1 )) && return 1
    n=$((n + 1)); (( n % 12 == 0 )) && { echo "  ... Jarvis startet noch ($(( (SECONDS - t0) / 60 )) Min)"; [[ -n "${2:-}" ]] && "$2"; }
    sleep 5
  done
}
adressen() {
  local p ip h; p="$(hud_port)"
  for h in $(env_lesen JARVIS_PUBLIC_HOST | tr ',' ' ') $(curl -4 -fsS --max-time 5 https://api.ipify.org 2>/dev/null || hostname -I | awk '{print $1}'); do echo "  https://$h:$p"; done
}
