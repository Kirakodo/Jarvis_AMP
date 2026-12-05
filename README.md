# Jarvis auf dem AMP-Server

Jarvis (OpenJarvis) läuft als Instanz in CubeCoders AMP. Das Gehirn sitzt auf dem Server,
der PC erkennt Sprache lokal und schickt nur Text. Erreichbar ist alles nur über
[Tailscale](https://tailscale.com), also nicht offen im Internet.

| Wo | Was |
| --- | --- |
| Server (AMP-Instanz) | OpenJarvis-Server, Ollama (`qwen3.5:2b`), Gedächtnis, Piper-Stimme, HUD für das Handy |
| PC | HUD mit Spracherkennung (faster-whisper), Piper-Stimme, Mikrofon, Lautsprecher |

## Inhalt

- `jarvis.kvp`, `jarvisconfig.json`, `jarvisupdates.json`, `jarvisports.json`, `manifest.json`: AMP-Vorlage
- `server/install.sh`: installiert alles im Instanz-Ordner (ohne root)
- `server/start.sh`: startet Tailscale, Ollama, OpenJarvis, Piper und HUD
- `server/hud/`, `server/tts/`: HUD und Piper-Dienst, per Umgebungsvariablen für Server und PC
- `client/start-jarvis-remote.ps1`: Starter für den PC

## Einrichtung

### 1. Tailscale vorbereiten

1. Auf [login.tailscale.com](https://login.tailscale.com) ein Konto anlegen.
2. Unter **DNS** die Punkte **MagicDNS** und **HTTPS Certificates** einschalten.
3. Unter **Settings → Keys** auf **Generate auth key** klicken. Den Schlüssel kopieren.
4. Tailscale auf PC und Handy installieren und mit demselben Konto anmelden.

### 2. Vorlage in AMP einbinden

1. In AMP: **Configuration → Instance Deployment**.
2. Bei **Configuration Repositories** eintragen: `Kirakodo/Jarvis_AMP:main`
3. **Fetch** klicken, dann die Seite neu laden.

### 3. Instanz anlegen

1. **Create Instance**, als Anwendung **Jarvis (OpenJarvis)** wählen.
2. Instanz öffnen, **Configuration → Jarvis**:
   - **HUD-Passwort** setzen.
   - **Tailscale Auth-Key** einfügen.
3. **Update** klicken. Das dauert beim ersten Mal einige Minuten.
4. **Start** klicken. Beim ersten Start wird das Sprachmodell geladen.
5. Fertig, wenn in der Konsole steht: `Jarvis ist bereit: https://jarvis.<tailnet>.ts.net`

### 4. Gedächtnis vom PC übernehmen (einmalig)

1. Jarvis am PC beenden.
2. In AMP die Instanz stoppen.
3. Im AMP-Dateimanager nach `jarvis/data/.openjarvis/` gehen.
4. Vom PC aus `C:\Users\<du>\.openjarvis\` diese Dateien hochladen:
   `memory.db`, `knowledge.db`, `agents.db`, `digest.db`, `approvals.db`
5. Instanz wieder starten.

### 5. Handy

Im Handy-Browser `https://jarvis.<tailnet>.ts.net` öffnen und mit dem HUD-Passwort anmelden.

### 6. PC

1. `server/hud/hud_server.py` aus diesem Repo nach `C:\Users\<du>\.openjarvis\hud\` kopieren.
2. Datei `C:\Users\<du>\.openjarvis\remote.json` anlegen:
   ```json
   { "url": "https://jarvis.DEIN-TAILNET.ts.net", "password": "DEIN-HUD-PASSWORT" }
   ```
3. `client/start-jarvis-remote.ps1` nach `C:\Users\<du>\.openjarvis\launcher\` kopieren und starten.

## Sicherheit

- Kein Port ist öffentlich. Alle Dienste lauschen nur auf `127.0.0.1`, Zugriff nur per Tailscale.
- Der OpenJarvis-API-Schlüssel wird beim Installieren erzeugt (`jarvis/data/api.key`) und verlässt den Server nie.
- Das HUD ist zusätzlich mit Passwort geschützt.
- Dieses Repo ist öffentlich: keine Schlüssel, Passwörter oder Datenbanken einchecken.

## Fehlersuche

Logs liegen in der Instanz unter `jarvis/data/logs/`.
