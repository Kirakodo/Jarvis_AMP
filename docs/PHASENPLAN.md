# Jarvis HUD – Phasenplan

Stand: 06.12.2026. Status: **Phase 1, 2 und 3 umgesetzt** (auf echtem Server noch zu testen).

## Grundsätze

- Das lokale Modell auf dem Server bleibt der Kern. **Externe KI-Modelle ergänzen es** für Aufgaben, bei denen ein
  kleines CPU-Modell zu schwach oder zu langsam ist (Formulieren, Zusammenfassen, Bilder, Websuche).
- Mails, Kalender und Websuche dürfen dafür ins Internet.
- Alles, was Jarvis von außen lernt, landet im eigenen Gedächtnis (Wissens-Netz). So braucht er externe Modelle
  mit der Zeit seltener.
- Alles, was etwas verändert (Mail senden oder verschieben, Termin eintragen, PR mergen, Automation anlegen),
  passiert **nur nach OK**.
- Einstellungen je Gerät (wie bisher in `jarvis/data/devices/`). Neue Optionen über `settings.env` oder die
  HUD-Einstellungen, **die AMP-Vorlage bleibt unverändert** (kein Fetch).
- Film-Stil, aber eigene Sounds, eigene Texte, keine Film-Zitate oder -Audio.

## Die 21 Punkte und die gewählte Umsetzung

| Nr | Feature | Gewählte Umsetzung | Phase |
|----|---------|--------------------|-------|
| 1 | Begrüßung | Jarvis spricht beim Öffnen eine Begrüßung mit Tageszeit, Datum und Wetter. Jeder Satz neu vom Modell formuliert (bevorzugt extern), höflicher, trockener Butler-Ton. | 1 |
| 2 | Uhr + Kalender | Uhr existiert. Privater iCal-Link (nur lesen) zuerst, später Google Kalender direkt (lesen + Termine per Sprache). | iCal 1, Google 2 |
| 3 | Server-Monitor | Ringe für CPU, RAM, Disk, getrennt für Server und PC, „Geräte online“. Später Verlauf 24 h und Warnung bei Grenzwerten (→ 20). | Ringe 1, Verlauf 3 |
| 4 | Animierter Kern | Existiert (pulsiert). Aufwertung: Wellenform-Ring, Zustandsfarben, Partikel; danach 3D-Kern (WebGL), auf schwachen Geräten automatisch die einfache Version. | Aufwertung 1, 3D 3 |
| 5 | Wetter | Vorhersage 12 h / 7 Tage, Regen-Radar, amtliche Unwetterwarnungen (DWD) mit Ansage und Alarm-Modus. Je Gerät einstellbar, welche Teile sichtbar sind. | 1 |
| 6 | Nachrichten-Ticker | RSS-Laufband (Quellen wählbar), KI-Kurzfassung (vorlesbar), Themenfilter, speist das Briefing (13). | 2 |
| 7 | Home Assistant | Status-Panel, Schalten per Sprache und Klick (Rückfrage bei Kritischem). Später: Jarvis schlägt Automationen vor und legt sie nach OK an. | Steuerung 2, Automationen 3 |
| 8 | Timer, Wecker, Erinnerungen | Auf dem Server gespeichert, klingeln auf allen offenen Geräten. Push aufs Handy über die Home-Assistant-App oder WhatsApp (an die eigene Nummer), wählbar. | 1 (Push über HA-App ab 2) |
| 9 | Notizen und Aufgaben | Notizen, Aufgaben mit Fälligkeit (verknüpft mit 8), Notizen im Wissens-Netz, Abgleich mit der Home-Assistant-To-do-Liste. | Notizen + Aufgaben 2, Gedächtnis + Abgleich 3 |
| 10 | Gmail | Mails lesen und zusammenfassen, Antworten per Sprache (Entwurf, Senden nur nach OK). Wächter: wichtige Mails melden, Termine aus Mails nach OK eintragen, Mails aus dem Posteingang verschieben nur nach OK, bei Häufung Vorschlag für eine Gmail-Regel. | Lesen + Antworten 2, Wächter 3 |
| 11 | Eigene Websites | Check alle 5 min (grün/rot, Antwortzeit), Push bei Ausfall, Warnung 14 Tage vor SSL-Ablauf, Verlauf, Alarm-Modus. | 2 |
| 12 | GitHub | Panel (PRs, Commits, Prüfungen), Ansagen und Push bei neuem PR, Review, roter Prüfung. Später Aktionen per Sprache (Merge, Update) nur nach OK. | Panel + Push 2, Aktionen 3 |
| 13 | Morgen-Briefing | Externes Modell, Butler-Ton: Wetter, Termine, Aufgaben, wichtige Mails, Nachrichten nach Themen, Website- und GitHub-Status. Start beim ersten Öffnen am Morgen oder mit dem Wecker. | 2 (Ende) |
| 14 | Wissens-Netz | Existiert (Suche, Typ-Filter). Suche nach Bedeutung, Zeitfilter, Einträge bearbeiten, zusammenführen, löschen. Netz wächst selbst aus Gesprächen, Notizen, Mails; „Was weißt du über X?“ mit Quellen; neue Einträge prüfbar und ablehnbar. | 3 |
| 15 | Gesprächsverlauf | Ein Verlauf für alle Geräte auf dem Server mit Textsuche. Später Fragen per Sprache (Bedeutung, Zeitraum) und Tagebuch (Tageszusammenfassung im Wissens-Netz), Löschen und Export. | Verlauf + Suche 1, Rest 3 |
| 16 | Dateien und Fotos | Dokumente ins Gedächtnis, Fotos über externes Bild-Modell (auch Handy-Kamera), Ordner-Abgleich (OneDrive / Google Drive). Ziel: Jarvis lernt, möglichst viel lokal zu machen (siehe unten). | 3 |
| 17 | Websuche | Externes Modell mit eingebauter Suche (Antwort mit Quellen). Jarvis erkennt selbst, wann gesucht werden muss, legt Wichtiges im Wissens-Netz ab. | 2 |
| 18 | Start-Sequenz | Echter System-Check im Filmstil (Server, Modell, Stimme, HA, Mails, Websites), Ansage „alle Systeme online“ oder was fehlt. Je Gerät lang / kurz / aus, Antippen überspringt. | 1 (Prüfungen kommen mit den Funktionen dazu) |
| 19 | Soundeffekte | Eigenes Sound-Paket, Ton je Aktion, Lautstärke und An/Aus je Gerät. | 1 |
| 20 | Alarm-Modus | Stufen Gelb / Orange / Rot, Ansage mit Grund, bei Rot Push. Licht blinkt über Home Assistant, Ruhezeiten (nachts nur Push), Liste vergangener Alarme. | Stufen + Ansage 1, HA + Ruhezeiten 2 |
| 21 | Aktivierungswort | Standard „Jarvis“, Wort je Gerät wählbar, Empfindlichkeit, Bestätigungston. Nach einer Antwort hört Jarvis kurz weiter (Nachfragen ohne Wachwort), Zeitplan. Mehrere Geräte hören mit: Es antwortet **nur das Gerät, das am besten versteht und wo die Stimme am lautesten ist**. Die Erkennung ist trainierbar (siehe unten). | Wort + Nachfragen + Geräte-Wahl 1, Training 3 |

## Phasen

### Phase 1 – Fundament und Show
Ziel: Jarvis wirkt wie im Film und hat die Grundlagen, auf denen alles Weitere aufbaut.

- **Fundament:** Anbindung externer KI-Modelle (Gemini, OpenRouter, Anthropic, OpenAI, eigene Adresse; Schlüssel im HUD
  unter Verbindungen, gespeichert nur auf dem Server; Reihenfolge einstellbar, lokales Modell als letzter Ersatz);
  gemeinsamer Speicher auf dem Server für Verlauf, Timer und Erinnerungen; Push-Kanal WhatsApp.
- Punkte: 1, 2 (iCal), 3 (Ringe), 4 (Aufwertung), 5, 8, 15 (Verlauf + Suche), 18, 19, 20 (Stufen + Ansage),
  21 (Wort, Nachfragen, Geräte-Wahl).

### Phase 2 – Verbindungen
Ziel: Jarvis kennt deinen Alltag und kann ihn steuern.

- **Zugänge:** Gmail über App-Passwort (IMAP/SMTP), Google Kalender über einen eigenen Google-Zugang (Desktop-App),
  Home Assistant über Adresse von außen und Token, GitHub über ein Token mit Leserechten. Alles im HUD unter Verbindungen.
- **Rückfragen:** Was etwas verändert, fragt Jarvis vorher (Sprache „Ja/Nein“ oder Knöpfe).

- Punkte: 2 (Google Kalender), 6, 7 (Status + Schalten), 8 (Push über HA-App), 9 (Notizen + Aufgaben),
  10 (Lesen + Antworten), 11, 12 (Panel + Push), 17, 20 (HA + Ruhezeiten), zum Schluss 13 (Briefing, braucht die
  anderen Quellen).

### Phase 3 – Zweites Gehirn
Ziel: Jarvis lernt selbst und handelt vorausschauend.

- Punkte: 14, 15 (Fragen + Tagebuch), 16, 9 (Gedächtnis + Abgleich), 10 (Wächter + Regeln),
  7 (Automationen), 12 (Aktionen), 3 (Verlauf), 4 (3D-Kern), 21 (Training).

Umsetzung (Notizen):
- Gedächtnis: eigene Tabelle `facts` in `data/jarvis.db` mit Status neu / ok / abgelehnt. Suche nach Bedeutung über
  Einbettungen (Gemini, OpenAI oder lokal `nomic-embed-text`, lädt der Server beim Start), sonst Stichworte.
- Lernen alle 5 Minuten aus ruhenden Gesprächen, dazu Notizen, Websuchen, wichtige Mails, Dateien. Abgelehnte Einträge
  werden nicht neu gelernt.
- Mail-Regeln laufen in Jarvis (Mail-Wächter), nicht als Gmail-Filter. Ein echter Gmail-Filter bräuchte einen
  zusätzlichen Google-Zugang (Gmail-API).
- Wachwort-Training kalibriert die Erkennung je Gerät (Varianten, gesperrte Wörter, Mindest-Sicherheit). Ein ganz
  eigenes Wachwort-Modell wird nicht trainiert (auf CPU zu aufwendig).
- Texterkennung mit Tesseract nur, wenn es auf dem Server installiert ist. PDF-Text lokal (pypdf), sonst über Gemini.

## Was auf einem Server nur mit CPU realistisch ist

- **Modelle nachtrainieren** (echtes Fine-Tuning) ist auf CPU praktisch nicht machbar.
- **„Selbst lernen“ heißt hier:** Jarvis versucht es zuerst lokal und fragt das externe Modell nur, wenn er unsicher
  ist. Jedes externe Ergebnis wird im Gedächtnis abgelegt und beim nächsten Mal genutzt.
- **Fotos lokal (16):** Texterkennung (z. B. Tesseract) ist schnell. Ein kleines lokales Bild-Modell geht, braucht auf
  CPU grob 10 bis 60 Sekunden pro Bild bei mäßiger Qualität (Schätzung, auf dem Server zu messen).
- **Aktivierungswort trainieren (21):** Machbar über eigene Sprachproben je Gerät („Jarvis“ ein paar Mal sagen),
  mit denen die Erkennung kalibriert wird, und über Rückmeldungen („Das war kein Jarvis“), die Fehlauslösungen
  senken. Ein ganz neues Wachwort-Modell zu trainieren dauert auf CPU lange und läuft dann einmalig nachts.
- Mit einer Grafikkarte wäre später deutlich mehr lokal möglich.
