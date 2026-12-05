# Jarvis auf dem AMP-Server

Jarvis (OpenJarvis) läuft als Instanz in CubeCoders AMP. Das Gehirn sitzt auf dem Server,
der PC erkennt Sprache lokal und schickt nur Text. Jarvis ist per HTTPS von überall erreichbar,
ohne VPN-App auf Handy oder PC, und mit Passwort geschützt.

| Wo | Was |
| --- | --- |
| Server (AMP-Instanz) | OpenJarvis-Server, Ollama (`qwen3.5:2b`), Gedächtnis, Piper-Stimme, HUD für das Handy |
| PC | HUD mit Spracherkennung (faster-whisper), Piper-Stimme, Mikrofon, Lautsprecher |

Zugang (in AMP unter **Configuration → Jarvis → Zugang** wählbar):

| Zugang | Adresse | Hinweis |
| --- | --- | --- |
| Öffentlich per Tailscale-Adresse (Standard) | `https://jarvis.<tailnet>.ts.net` | Echtes Zertifikat, kein Port nötig. Tailscale nur auf dem Server. |
| Öffentlich über AMP-Port | `https://<Server-IP>:8765` | Eigenes Zertifikat: Browser-Warnung einmal bestätigen. |
| Nur eigene Geräte | `https://jarvis.<tailnet>.ts.net` | Tailscale-App auf jedem Gerät nötig. |

Updates: In der Instanz auf **Update** klicken. Das lädt immer den neuesten Stand von `main`.
Ein erneutes **Fetch** in AMP ist nur nötig, wenn sich die AMP-Einstellungen selbst ändern.

## Inhalt

- `jarvis.kvp`, `jarvisconfig.json`, `jarvisupdates.json`, `jarvisports.json`, `manifest.json`: AMP-Vorlage
- `server/install.sh`: installiert alles im Instanz-Ordner (ohne root)
- `server/start.sh`: startet Tailscale, Ollama, OpenJarvis, Piper und HUD
- `server/hud/`, `server/tts/`: HUD und Piper-Dienst, per Umgebungsvariablen für Server und PC
- `client/start-jarvis-remote.ps1`: Starter für den PC

## Einrichtung

Siehe die Schritt-für-Schritt-Anleitung im Projekt. Kurzform:

1. Tailscale-Konto, Funnel erlauben, Auth-Key erzeugen (nur für Zugang per Tailscale-Adresse).
2. AMP: **Configuration → Instance Deployment → Configuration Repositories** `Kirakodo/Jarvis_AMP:main`, **Fetch**.
3. Instanz **Jarvis (OpenJarvis)** anlegen, HUD-Passwort (mind. 12 Zeichen) und Auth-Key setzen, **Update**, **Start**.
4. Gedächtnis (`*.db`) per AMP-Dateimanager nach `jarvis/data/.openjarvis/` hochladen.
5. PC: `hud_server.py` und `client/start-jarvis-remote.ps1` holen, `remote.json` anlegen.

## Sicherheit

- Nach außen ist nur das HUD erreichbar, immer per HTTPS. Ollama, Piper und OpenJarvis lauschen nur auf `127.0.0.1`.
- HUD-Passwort mit mindestens 12 Zeichen, nach 10 Fehlversuchen wird die Adresse 15 Minuten gesperrt.
- Der OpenJarvis-API-Schlüssel wird beim Installieren erzeugt (`jarvis/data/api.key`) und verlässt den Server nie.
- Das HUD ist zusätzlich mit Passwort geschützt.
- Dieses Repo ist öffentlich: keine Schlüssel, Passwörter oder Datenbanken einchecken.

## Fehlersuche

Logs liegen in der Instanz unter `jarvis/data/logs/`.
