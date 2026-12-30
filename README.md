<p align="center"><img src="assets/banner.png" alt="Jarvis, persönlicher KI-Assistent auf dem AMP-Server" width="100%"></p>

# Jarvis auf dem AMP-Server

Jarvis ist ein persönlicher KI-Assistent, ein zweites Gehirn. Er läuft als Instanz in CubeCoders AMP,
ist per HTTPS von überall erreichbar (ohne VPN, mit Passwort) und lernt mit der Zeit dazu.
PC, Handy, Uhr und Home Assistant greifen alle auf denselben Jarvis zu.

<p align="center"><img src="docs/bilder/hud-pc.jpg" alt="Jarvis-HUD am PC" width="100%"></p>

| Wo | Was läuft dort |
| --- | --- |
| Server (AMP-Instanz) | Gehirn: OpenJarvis, lokales Sprachmodell (Ollama `qwen3.5:4b`), Gedächtnis, Stimme, HUD |
| PC (Windows/Linux) | HUD mit Spracherkennung, Mikrofon, Lautsprecher, PC-Steuerung |
| Handy / Uhr | Android-App mit Widgets und schwebendem Kreis, Wear-OS-App |
| Raspberry Pi (Knoten) | ohne Bildschirm, immer an: Brücke für USB, WLAN, Bluetooth, GPIO und Heimnetz. Ein ThinkKiraGAT am USB erscheint auch im [ThinkKira-Programm und in der App](docs/ANLEITUNG.md#jarvis-knoten-raspberry-pi-ohne-bildschirm), ebenso an einem [Pi mit Home Assistant](docs/ANLEITUNG.md#jarvis-in-home-assistant) |
| Rabbit R1 | wird per USB vollautomatisch zum Jarvis-Gerät umgeflasht ([Anleitung](docs/ANLEITUNG.md#rabbit-r1-als-jarvis-gerät)) |
| Rundes Display | kleines rundes ESP32-Display, per USB vom PC aus geflasht, 27 Seiten (Timer, Musik, Licht, Kameras …), Aussehen, Gesten und Tasten frei einstellbar ([Anleitung](docs/ANLEITUNG.md#rundes-display-als-jarvis-gerät)) |
| Echo Spot (2017) | statt Alexa: per USB vollautomatisch LineageOS + Jarvis, runde Ansicht ([Anleitung](docs/ANLEITUNG.md#echo-spot-als-jarvis-gerät)) |

## Was Jarvis kann

- **Reden:** per Stimme oder Text, mit Wachwort, Unterbrechen, Zuhör-Modus und Meeting-Modus (zeigt Infos zu den Themen, über die gerade geredet wird). Live-Übersetzer für alle Sprachen: jede Quelle rein (Mikro, PC-Ton, Link, Kamera), jede raus (Gerät, Untertitel, HA-Lautsprecher). Fast alles geht per Sprache, ohne ein Fenster zu öffnen.
- **Gedächtnis:** lernt aus Gesprächen, Mails, Kalendern, OneDrive und Home Assistant. Alles landet im Gehirn (Wissens-Netz).
- **Alltag:** Termine, Timer, Wecker, Aufgaben, Notizen, mehrere Mail-Konten, Versand über STRATO mit Mail-Designs, Wetter (WeatherNow), Nachrichten, Morgen-Briefing, „Wo gibt es …?“ und Einkaufsliste (Regalblick).
- **Zuhause:** Home Assistant schalten, durchsuchen und ändern, Jarvis als Sprachassistent in HA, ESP-Geräte und ThinkKira (mit dem ganzen ThinkKira-Programm direkt in Jarvis), WLAN-Sensor (RuView: Anwesenheit und Sturz ohne Kamera).
- **Cyber-Protokoll:** Lockdown, stiller Alarm, Tür-/Fenster-Wache, Ghost-Modus, Stimm-Schlüssel, Dead-Man-Switch, Hacker-Terminal, Netz-Radar, Decoy-Netz, Signal-Scanner, Bedrohungs-Feed, Datenleck-Check, Einsatz-Briefing, Krypto-Wächter, Biosignal, Acumen-Modus, Digitaler Zwilling, Tresor.
- **Daten:** Daten sammeln (Datei, Link, Home Assistant, Sammler im Hintergrund), mit Pandas analysieren, Diagramme wie in Tableau, Netze wie in Gephi, Export für Tableau, Gephi, Excel und Jupyter.
- **Simulationen:** Lernexperiment mit eingeschlossenen KIs: Sie finden geheime Regeln ihrer Welt selbst heraus, du siehst Versuch, Notizbuch und Lernkurve, wählst das Gehirn (von null oder ein lokales Modell) und greifst heimlich ein. Dazu klassisch bis zu 32 kleine, abgeschlossene KIs in eigenen Welten, jede mit eigenem Modell und eigenen Einstellungen beobachten (2D von oben/von der Seite oder 3D, Text, live oder im Zeitraffer in der Monitorwand), auf Wunsch mit Spielwerten (Hunger, Leben, Verteidigung) und gemeinsamer Welt, als **Puppenhaus**, in dem du der große Pfleger bist (Zeichen deuten, Wünsche aus Pappe erfüllen), eigene Welten im Welt-Designer (selbst bauen oder von Jarvis bauen lassen), Befehle geben und messen, wann einer KI ohne Aufgabe langweilig wird.
- **Reverse Engineering:** Programme und Apps (EXE, ELF, APK), ESP32-Firmware (Partitionen, NVS), Netzwerk-Mitschnitte (Feldkarte unbekannter Protokolle) und 3D-Modelle (Maße, Löcher, OpenSCAD-Nachbau) zerlegen, Disassembler und Verweise, Untersuchung nach fester Methode mit Belegen.
- **Server:** das ganze AMP-Panel per Sprache, Instanzen ausbalancieren, Root-Server per SSH, Apps und Websites überwachen.
- **Geräte:** PC-Steuerung, Fernsteuerung (wie TeamViewer), Gerätediagnose bis ins BIOS, simulierte Android-, Windows- und Linux-PCs, [Jarvis-Knoten](docs/ANLEITUNG.md#jarvis-knoten-raspberry-pi-ohne-bildschirm) (Raspberry Pi ohne Bildschirm als Brücke für USB, WLAN, Bluetooth, GPIO; SD-Karte direkt in Jarvis beschreiben, alle Pi-Modelle).
- **Kamera:** Objekte und Tätigkeiten erkennen, Handgesten, 3D-Scan und 3D-Designer mit vollem Slicer (Vorlagen, KI-Entwurf, Schichtvorschau, Farbwechsel, Druckfehler-Hilfe).
- **Selbst bauen:** Jarvis baut sich neue Funktionen in der Werkstatt, teilt große Aufgaben in parallele Gedanken auf.
- **Aussehen:** HUD-Designer mit eigenen Kacheln, Vorlagen und Farbthemen, auf allen Geräten gleich.

Alle Funktionen im Detail: [Funktionen im HUD](docs/ANLEITUNG.md#funktionen-im-hud).

## Bilder

| Gehirn (Wissens-Netz) | HUD-Designer und Farbthemen |
| --- | --- |
| <img src="docs/bilder/gehirn.jpg" alt="Gehirn" width="100%"> | <img src="docs/bilder/designer.jpg" alt="HUD-Designer" width="100%"> |
| **AMP per Jarvis steuern** | **Gerätediagnose** |
| <img src="docs/bilder/amp.jpg" alt="AMP-Steuerung" width="100%"> | <img src="docs/bilder/diagnose.jpg" alt="Gerätediagnose" width="100%"> |
| **3D-Designer** | **ESP-Geräte und ThinkKira** |
| <img src="docs/bilder/3d-designer.jpg" alt="3D-Designer" width="100%"> | <img src="docs/bilder/esp-geraete.jpg" alt="ESP-Geräte" width="100%"> |

**Am Handy**

<p>
<img src="docs/bilder/handy-chat.jpg" alt="Handy: Chat" width="24%">
<img src="docs/bilder/handy-widget.jpg" alt="Handy: Chat-Widget" width="24%">
<img src="docs/bilder/handy-gehirn.jpg" alt="Handy: Gehirn" width="24%">
<img src="docs/bilder/handy-kamera.jpg" alt="Handy: Kamera-Erkennung" width="24%">
</p>

## Einrichtung in 5 Schritten

1. AMP: **Configuration → Instance Deployment → Configuration Repositories** `Kirakodo/Jarvis_AMP:main` eintragen, **Fetch**.
2. Instanz **Jarvis (OpenJarvis)** anlegen, unter **Configuration → Jarvis** ein HUD-Passwort (mind. 12 Zeichen) setzen.
3. **Update**, dann **Start**. Fertig, wenn in der Konsole `Jarvis ist bereit: https://…` steht.
4. Den AMP-Port (Standard 8765, TCP) von außen erreichbar machen. Alle fertigen Adressen stehen in der Konsole.
5. Geräte verbinden:
   - **Handy:** [jarvis.apk herunterladen](https://github.com/Kirakodo/Jarvis_AMP/releases/download/android-app/jarvis.apk) und installieren.
   - **Windows-PC:** [jarvis-setup.exe herunterladen](https://github.com/Kirakodo/Jarvis_AMP/releases/download/pc-client/jarvis-setup.exe) und starten.
   - **Linux-PC:** `curl -fsSL https://raw.githubusercontent.com/Kirakodo/Jarvis_AMP/main/client/install-jarvis.sh | bash`
   - **Raspberry Pi (Knoten):** [jarvis-knoten-pi.img.xz herunterladen](https://github.com/Kirakodo/Jarvis_AMP/releases/download/raspberry-pi/jarvis-knoten-pi.img.xz), mit dem Raspberry Pi Imager auf die SD-Karte, `jarvis.txt` ausfüllen ([Anleitung](docs/ANLEITUNG.md#jarvis-knoten-raspberry-pi-ohne-bildschirm)).
   - **Browser:** eine Adresse aus der Konsole öffnen, Zertifikat-Warnung einmal bestätigen, mit dem HUD-Passwort anmelden.

**Ohne AMP, auf einem reinen Debian-Server** (12 oder neuer), als root:
`curl -fsSL https://raw.githubusercontent.com/Kirakodo/Jarvis_AMP/main/debian/install-server.sh | bash`
([Anleitung](docs/ANLEITUNG.md#jarvis-auf-einem-reinen-debian-server-ohne-amp), [Umzug von AMP dorthin](docs/ANLEITUNG.md#umzug-auf-einen-anderen-server)).

Details: [Einrichtung](docs/ANLEITUNG.md#einrichtung), [echtes Zertifikat (optional)](docs/ANLEITUNG.md#optional-echtes-zertifikat),
[Verbindungen und Zugangsdaten](docs/ANLEITUNG.md#verbindungen-und-zugangsdaten).

## Updates

Im HUD oben auf **Update** tippen oder sagen: „Aktualisiere alles“. Jarvis aktualisiert zuerst den Server, danach alle verbundenen Geräte
und Home Assistant. Das geht auch per Alexa. Server, PC-Programm und Handy-App aktualisieren sich außerdem von selbst, wenn Jarvis gerade nicht benutzt wird.
Von Hand in AMP: **Update**, dann **Restart**. Gedächtnis und Einstellungen in `jarvis/data/` bleiben dabei erhalten.

Mehr dazu: [Updates](docs/ANLEITUNG.md#updates).

## Weiterlesen

- [Ausführliche Anleitung](docs/ANLEITUNG.md): alle Funktionen, Einstellungen und Befehle
- [Fehlersuche](docs/ANLEITUNG.md#fehlersuche) und [PC-Client: Fehlerbehebung](docs/ANLEITUNG.md#pc-client-fehlerbehebung)
- [Sicherheit](docs/ANLEITUNG.md#sicherheit)
- [Phasenplan](docs/PHASENPLAN.md)
