#!/usr/bin/env bash
# Jarvis auf einem reinen Debian-Server (12 oder neuer), ohne AMP. Als root:
#   curl -fsSL https://raw.githubusercontent.com/Kirakodo/Jarvis_AMP/main/debian/install-server.sh | bash
# Optionen (dahinter: | bash -s -- <optionen>):
#   --umzug <code>    Jarvis von einem anderen Server übernehmen. Den fertigen Befehl zeigt dort das Fenster "Umzug".
#   --port <nr>       Port für App und PC (Standard 8765, beim Umzug der alte)
#   --ordner <pfad>   Standard /opt/jarvis
#   --zweig <name>    nur zum Testen: anderer Stand als main
# Nochmal ausführen repariert und aktualisiert. Daten und Passwort bleiben dabei immer erhalten.
set -euo pipefail

main() {
  local code="" port="" ordner="" zweig="main"
  while (( $# )); do
    case "$1" in
      --umzug) code="${2:?Umzugscode fehlt}"; shift 2 ;;
      --port) port="${2:?}"; shift 2 ;;
      --ordner) ordner="${2:?}"; shift 2 ;;
      --zweig) zweig="${2:?}"; shift 2 ;;
      *) echo "Unbekannte Option: $1" >&2; exit 2 ;;
    esac
  done
  [[ $EUID == 0 ]] || { echo "FEHLER: Bitte als root ausführen (vorher: sudo -i)." >&2; exit 1; }
  [[ -z $port || ( $port =~ ^[0-9]{1,5}$ && $port -ge 1 && $port -le 65535 ) ]] || { echo "FEHLER: Port ungültig." >&2; exit 2; }
  [[ -z $ordner || $ordner =~ ^/[A-Za-z0-9._/-]+$ ]] || { echo "FEHLER: Ordner ungültig (keine Leerzeichen oder Umlaute)." >&2; exit 2; }
  [[ $zweig =~ ^[A-Za-z0-9._/-]+$ ]] || { echo "FEHLER: Zweig ungültig." >&2; exit 2; }
  local id="" ver=""
  id="$(. /etc/os-release; echo "${ID:-}")"; ver="$(. /etc/os-release; echo "${VERSION_ID:-0}")"
  [[ $id == debian && ${ver%%.*} -ge 12 ]] || { echo "FEHLER: Gebraucht wird Debian 12 oder neuer. Hier läuft: $id $ver" >&2; exit 1; }
  [[ -d /run/systemd/system ]] || { echo "FEHLER: systemd läuft hier nicht (Container?)." >&2; exit 1; }
  case "$(uname -m)" in x86_64|aarch64) ;; *) echo "FEHLER: CPU $(uname -m) wird nicht unterstützt." >&2; exit 1 ;; esac

  printf '\n▶ Debian-Pakete\n'
  export DEBIAN_FRONTEND=noninteractive
  apt-get update -qq </dev/null
  apt-get install -y -qq --no-install-recommends ca-certificates curl tar xz-utils zstd unzip python3 procps iproute2 util-linux git openssh-client rsync \
    ffmpeg tesseract-ocr tesseract-ocr-deu poppler-utils libgomp1 libopus0 fonts-dejavu-core unattended-upgrades tzdata </dev/null >/dev/null
  apt-get install -y -qq --no-install-recommends chromium </dev/null >/dev/null 2>&1 || echo "  Hinweis: Chromium nicht installiert, Browser-Funktionen holen sich bei Bedarf ein eigenes."

  printf '\n▶ Jarvis herunterladen (%s)\n' "$zweig"
  local tmp; tmp="$(mktemp -d)"
  # shellcheck disable=SC2064
  trap "rm -rf '$tmp'" EXIT
  curl -fsSL --retry 5 --retry-all-errors "https://codeload.github.com/Kirakodo/Jarvis_AMP/tar.gz/refs/heads/$zweig" -o "$tmp/app.tgz"
  mkdir "$tmp/app"
  tar -xzf "$tmp/app.tgz" -C "$tmp/app" --strip-components=1 --no-same-owner
  [[ -f "$tmp/app/server/start.sh" && -f "$tmp/app/debian/gemeinsam.sh" ]] || { echo "FEHLER: Download unvollständig." >&2; exit 1; }

  install -d -m 755 /usr/local/lib/jarvis
  install -d -m 700 /etc/jarvis
  [[ -n $ordner && ! -e /etc/jarvis/ordner ]] && echo "$ordner" > /etc/jarvis/ordner
  install -m 644 "$tmp"/app/debian/{gemeinsam.sh,umzug_holen.py} /usr/local/lib/jarvis/
  install -m 755 "$tmp"/app/debian/{umzug.sh,umzug-pcs.sh} /usr/local/lib/jarvis/
  install -m 755 "$tmp/app/debian/jarvis" /usr/local/bin/jarvis
  install -d -m 755 /usr/local/lib/jarvis/sim
  local s; for s in windows linux android:redroid ruview; do install -m 755 "$tmp/app/server/${s%%:*}/${s##*:}-setup.sh" "/usr/local/lib/jarvis/sim/${s%%:*}.sh"; done
  # shellcheck source=gemeinsam.sh
  . /usr/local/lib/jarvis/gemeinsam.sh
  [[ -z $ordner || $ordner == "$ORDNER" ]] || ende "Jarvis ist hier schon in $ORDNER installiert."
  systemctl is-active -q jarvis-umzug.service && ende "Hier läuft schon ein Umzug. Zusehen: jarvis umzug"

  schritt "Benutzer und Ordner ($ORDNER)"
  mkdir -p "$ORDNER"
  id "$NUTZER" >/dev/null 2>&1 || useradd --system --user-group --home-dir "$ORDNER/data" --no-create-home --shell /bin/bash "$NUTZER"
  # Grafikkarte (falls eingebaut)
  local g; for g in video render; do getent group "$g" >/dev/null && usermod -aG "$g" "$NUTZER"; done
  chown "$NUTZER:$NUTZER" "$ORDNER"; chmod 750 "$ORDNER"
  als_jarvis mkdir -p data
  if [[ -n $code && -s "$ORDNER/data/hud.pid" && "$(cat $ETC/umzug.stand 2>/dev/null)" != fehler ]]; then
    ende "Hier läuft schon ein eigenes Jarvis mit Daten. Ein Umzug würde sie überschreiben. Erst sichern und wegräumen: jarvis entfernen, dann $ORDNER umbenennen."
  fi
  systemctl stop $DIENST 2>/dev/null || true
  chown -R "$NUTZER:$NUTZER" "$tmp/app"
  rm -rf "$ORDNER/app.alt"
  [[ -d "$ORDNER/app" ]] && mv "$ORDNER/app" "$ORDNER/app.alt"
  mv "$tmp/app" "$ORDNER/app"
  if [[ $zweig != main ]]; then
    ZWEIG="$zweig" als_jarvis bash -c 'touch data/settings.env; sed -i "/^JARVIS_REPO_BRANCH=/d" data/settings.env; echo "JARVIS_REPO_BRANCH=$1" >> data/settings.env' _ "$zweig"
  fi
  unit_schreiben

  if [[ -n $code ]]; then
    # Der Umzug läuft als eigener Dienst: Bricht die SSH-Verbindung ab, geht er trotzdem weiter.
    ( umask 077; printf 'JARVIS_UMZUG_CODE=%s\nUMZUG_PORT=%s\n' "$(tr -dc 'A-Za-z0-9_=-' <<<"$code")" "$port" > $ETC/umzug.env )
    exec "$LIB/umzug.sh" starten
  fi

  if [[ ! -s $ENVF ]] || [[ -z "$(env_lesen JARVIS_HUD_PASSWORD)" ]]; then
    touch $ETC/passwort.neu   # erst nach dem ersten erfolgreichen Start weg, auch wenn die Installation mehrere Anläufe braucht
    env_setzen JARVIS_HUD_PASSWORD "$(python3 -I -c 'import secrets; print("-".join("".join(secrets.choice("abcdefghjkmnpqrstuvwxyz23456789") for _ in range(5)) for _ in range(4)))')"
  fi
  [[ -z $port ]] || env_setzen JARVIS_HUD_PORT "$port"
  case "$(readlink -f /etc/localtime)" in */UTC|*/Etc/*) timedatectl set-timezone Europe/Berlin 2>/dev/null || true ;; esac

  schritt "Programme installieren (beim ersten Mal 15 bis 60 Minuten)"
  if ! programme; then
    if [[ -d "$ORDNER/app.alt" ]]; then
      rm -rf "$ORDNER/app"; mv "$ORDNER/app.alt" "$ORDNER/app"; systemctl start $DIENST || true
      ende "Installation fehlgeschlagen, der alte Stand läuft wieder. Grund steht oben."
    fi
    ende "Installation fehlgeschlagen, Grund steht oben. Denselben Befehl noch einmal ausführen macht weiter."
  fi
  rm -rf "$ORDNER/app.alt"
  port="$(hud_port)"
  if command -v ufw >/dev/null && ufw status 2>/dev/null | grep -q '^Status: active'; then ufw allow "$port/tcp" >/dev/null; fi

  schritt "Jarvis starten (lädt beim ersten Mal das Sprachmodell)"
  systemctl enable -q $DIENST
  systemctl restart $DIENST
  warte_auf_hud 1800 || ende "Jarvis antwortet nicht. Protokoll ansehen: jarvis log"
  printf '\n\033[32m✓ Jarvis läuft.\033[0m Adresse für App und PC:\n'
  adressen
  [[ -e $ETC/passwort.neu ]] && printf '\n  Passwort: %s\n  (später wieder anzeigen: jarvis passwort zeigen)\n' "$(env_lesen JARVIS_HUD_PASSWORD)"
  rm -f $ETC/passwort.neu
  printf '\nBefehle: jarvis hilfe\n'
}
main "$@"
