<p align="center"><img src="assets/banner.png" alt="Jarvis, persönlicher KI-Assistent auf dem AMP-Server" width="100%"></p>

# Jarvis auf dem AMP-Server

Jarvis (OpenJarvis) läuft als Instanz in CubeCoders AMP. Das Gehirn sitzt auf dem Server,
der PC erkennt Sprache lokal und schickt nur Text. Jarvis ist per HTTPS von überall erreichbar,
ohne VPN-App auf Handy oder PC, und mit Passwort geschützt.

| Wo | Was |
| --- | --- |
| Server (AMP-Instanz) | OpenJarvis-Server, Ollama (`qwen3.5:2b`), Gedächtnis, Piper-Stimme, HUD für das Handy |
| PC | HUD mit Spracherkennung (faster-whisper), Piper-Stimme, Mikrofon, Lautsprecher |

Zugang per HTTPS über den AMP-Port. Die fertigen Adressen stehen nach dem Start in der AMP-Konsole. Eigenes Zertifikat, der Browser zeigt
beim ersten Besuch einmal eine Warnung. Kein VPN nötig.

Updates: In der Instanz auf **Update** klicken. Das lädt immer den neuesten Stand von `main`.
Ein erneutes **Fetch** in AMP ist nur nötig, wenn sich die AMP-Einstellungen selbst ändern.
Daten in `jarvis/data/` (Gedächtnis, Modelle, Zertifikat, Geräte-Einstellungen) bleiben bei Updates erhalten.

### Was liegt wo

| Was | Wo |
| --- | --- |
| Gehirn (Sprachmodell, OpenJarvis, Gedächtnis) | Server |
| Einstellungen, Layout und Verlauf **je Gerät** | Server, `jarvis/data/devices/<gerät>.json` |
| Spracherkennung, Sprachausgabe, Mikrofon, Lautsprecher | lokal auf dem Gerät (am Handy im Browser) |

Jedes Gerät bekommt beim ersten Öffnen eine eigene ID (`pc-…` oder `handy-…`). Seine Einstellungen werden
bei jeder Änderung auf dem Server gespeichert und beim Öffnen von dort geladen. Am PC leitet das lokale HUD
das an den Server weiter.

## Inhalt

- `jarvis.kvp`, `jarvisconfig.json`, `jarvisupdates.json`, `jarvisports.json`, `manifest.json`: AMP-Vorlage
- `server/install.sh`: installiert alles im Instanz-Ordner (ohne root)
- `server/start.sh`: startet Ollama, OpenJarvis, Piper und HUD (HTTPS auf dem AMP-Port)
- `server/make_cert.py`: erzeugt das eigene HTTPS-Zertifikat
- `server/settings.example.env`: alle erweiterten Einstellungen, wird nach `jarvis/data/settings.env` übernommen
- `server/apply_settings.py`: übernimmt Persönlichkeit, Sprache und Stimme aus den AMP-Einstellungen
- `server/hud/`, `server/tts/`: HUD und Piper-Dienst, per Umgebungsvariablen für Server und PC
- `client/start-jarvis-remote.ps1`: Starter für den PC
- `assets/`: Logo, Banner, App-Icon (`jarvis.ico`) und das Bild für AMP
- `client/jarvis.ico`: Icon für die Desktop-Verknüpfung

## Einrichtung

1. AMP: **Configuration → Instance Deployment → Configuration Repositories** `Kirakodo/Jarvis_AMP:main` eintragen, **Fetch**.
2. Instanz **Jarvis (OpenJarvis)** anlegen, unter **Configuration → Jarvis** ein HUD-Passwort (mind. 12 Zeichen) setzen.
3. **Update**, dann **Start**. Fertig bei `Jarvis ist bereit`.
4. Port 8765 TCP muss von außen erreichbar sein (AMP-Port, ggf. Firewall des Hosters).
5. In der AMP-Konsole stehen danach alle fertigen Adressen, zum Beispiel:
   ```
   Jarvis ist bereit: https://jarvis.example.com:8765
   Erreichbar unter:
     https://jarvis.example.com:8765
     https://203.0.113.10:8765
   Port (AMP): 8765
   Zertifikat-Fingerabdruck SHA-256: AB:12:…
   ```
   Der Port ist immer der in AMP eingestellte. Mehrere Adressen (Domain, IPv4, IPv6, Hostname) werden alle gezeigt.
   Eigene Domains trägst du unter **Configuration → Jarvis → Eigene Adressen** ein (mehrere mit Komma).
6. Handy/Browser: eine Adresse aus der Konsole öffnen, Warnung einmal bestätigen, mit HUD-Passwort anmelden.

### PC (Spracherkennung lokal, nur Text zum Server)

In `%USERPROFILE%\.openjarvis\`:

- `hud\hud_server.py` durch `server/hud/hud_server.py` aus diesem Repo ersetzen.
- Ordner `server/hud/assets/` nach `hud\assets\` kopieren und `server/hud/index.html` nach `hud\` (Logo, Schriften, neuer Look).
- `launcher\start-jarvis-remote.ps1` aus `client/` ablegen.
- Icon für die Verknüpfung: Rechtsklick auf **Jarvis HUD** → **Eigenschaften** → **Anderes Symbol…** → `client/jarvis.ico` wählen.
- `remote.json` mit den Werten aus der AMP-Konsole (Adresse und Fingerabdruck kopieren):
  ```
  { "url": "https://jarvis.example.com:8765", "password": "dein HUD-Passwort", "fingerprint": "AB:12:…" }
  ```
  Beim ersten Start holt der PC das Server-Zertifikat, prüft es gegen den Fingerabdruck und pinnt es
  als `jarvis-server.pem`. Passt es nicht, startet das HUD nicht.

## Design

<img src="assets/logo.svg" alt="Jarvis Logo" width="120" align="right">

Eigener HUD-Look, frei verwendbar, keine fremden Marken.

| Farbe | Wert | Einsatz |
| --- | --- | --- |
| Void | `#050B14` | Hintergrund |
| Deep Panel | `#0B2238` | Flächen |
| Reactor Cyan | `#22D3EE` | Akzent, Linien |
| Glow | `#7DF9FF` | Leuchten |
| Text Light | `#E6FDFF` | Schrift |
| Alert Amber | `#FFB547` | Warnungen |

Schriften (SIL Open Font License, liegen in `server/hud/assets/fonts/`): **Orbitron** für Titel,
**Rajdhani** für Text, **JetBrains Mono** für Daten. AMP zeigt `assets/amp.png` als Bild der Instanz.

## Einstellungen in AMP

In der Instanz unter **Configuration → Jarvis**. Änderungen wirken nach **Restart**.

| Bereich | Einstellung | Standard |
| --- | --- | --- |
| Zugang | HUD-Passwort (mind. 12 Zeichen) | – |
| Zugang | Eigene Adressen (Domains/IPs, mehrere mit Komma, nur für die Anzeige in der Konsole) | leer |
| Zugang | Fehlversuche bis Sperre, Sperrdauer | 10, 15 Minuten |
| Gehirn | Sprachmodell (Ollama, lädt beim Start automatisch) | `qwen3.5:2b` |
| Gehirn | Agent | `orchestrator` |
| Gehirn | Kontextlänge | 4096 |
| Gehirn | Spracherkennung am Handy | `base` |
| Persönlichkeit | Name, Anrede, Sprache, Ton | J.A.R.V.I.S., Sir, Deutsch, britischer Butler |
| Persönlichkeit | Eigener Systemprompt (ersetzt die vier oben) | leer |
| Stimme | Piper-Stimme (lädt beim Start automatisch), Sprechtempo | Thorsten (hoch), 1.0 |
| Leistung | Modell im Speicher halten, gleichzeitige Anfragen | 30 Minuten, 1 |
| System | Verlauf je Gerät speichern, Log-Level, Repo-Zweig | An, Normal, `main` |

Der Port wird in AMP unter **Configuration → Network** eingestellt.

### Erweiterte Einstellungen (ohne Fetch)

Die AMP-Vorlage ist eingefroren (ConfigVersion 4): Neue Optionen kommen **nie mehr** als neues AMP-Feld, sondern in die Datei
`jarvis/data/settings.env`. Bearbeiten über **Instanz → File Manager → jarvis/data/settings.env**, danach **Restart**.

- Eine Einstellung pro Zeile, `NAME=Wert`. `#` am Anfang = aus.
- Was dort aktiv steht, gilt vor den Feldern unter **Configuration → Jarvis**.
- Neue Optionen werden bei jedem Start unten in die Datei ergänzt (auskommentiert). Eigene Werte bleiben unberührt.
- Nur der Port bleibt in AMP (**Configuration → Network**).

Für Entwickler: Neue Optionen nur in `server/settings.example.env` eintragen, nie in `jarvisconfig.json` oder `jarvis.kvp`.

## Konsole und Spielerliste

Die AMP-Konsole zeigt laufend, was passiert:

```
[Jarvis] Gerät verbunden: handy-ab12cd34 (203.0.113.7)
[Jarvis] Anfrage von handy-ab12cd34: Wie wird das Wetter morgen?
[Jarvis] Login fehlgeschlagen von 198.51.100.4 (1/10)
[Jarvis] Adresse gesperrt für 15 Min: 198.51.100.4 (10 Fehlversuche)
[Jarvis] Gerät getrennt: handy-ab12cd34 (203.0.113.7) nach 12 Min, 4 Anfragen
[Jarvis] Status: 1 Gerät(e) online, 23 Anfragen heute, 1 Fehl-Logins heute, CPU 12 %, RAM 41 %
```

- Verbundene Geräte erscheinen in AMP in der Spielerliste (Name = Geräte-ID, mit IP). Anfragen erscheinen als Chat.
- Ein Gerät gilt als getrennt, wenn es 2 Minuten nichts mehr gesendet hat.
- Alle Zeilen stehen auch in `jarvis/data/logs/events.log`.

## Sicherheit

- Nach außen ist nur das HUD erreichbar, immer per HTTPS. Ollama, Piper und OpenJarvis lauschen nur auf `127.0.0.1`.
- HUD-Passwort mit mindestens 12 Zeichen. Nach 10 Fehlversuchen wird die Adresse 15 Minuten gesperrt.
- Der OpenJarvis-API-Schlüssel wird beim Installieren erzeugt (`jarvis/data/api.key`) und verlässt den Server nie.
- Der PC prüft das Server-Zertifikat gegen die gepinnte Datei `jarvis-server.pem`.
- Dieses Repo ist öffentlich: keine Schlüssel, Passwörter oder Datenbanken einchecken.

## Fehlersuche

Logs liegen in der Instanz unter `jarvis/data/logs/`.
