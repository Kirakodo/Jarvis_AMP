<p align="center"><img src="../assets/banner.png" alt="Jarvis, persönlicher KI-Assistent auf dem AMP-Server" width="100%"></p>

# Jarvis: ausführliche Anleitung

Die Kurzfassung steht im [README](../README.md). Hier ist alles im Detail.

Jarvis (OpenJarvis) läuft als Instanz in CubeCoders AMP. Das Gehirn sitzt auf dem Server,
der PC erkennt Sprache lokal und schickt nur Text. Jarvis ist per HTTPS von überall erreichbar,
ohne VPN-App auf Handy oder PC, und mit Passwort geschützt.

**Was Jarvis kann (kurz):** Gespräche per Stimme oder Text (externe KI zuerst, lokales Modell als Ersatz),
dauerhaftes Gedächtnis, das mit der Zeit dazulernt, Dokumente per Drag & Drop zusammenfassen und dazu Fragen beantworten,
Mails, Kalender, Home Assistant, GitHub, Überwachung von Websites und eigenen Apps, Morgen-Briefing, Gehirn,
Werkzeuge mit Freigaben und Protokoll, PC-Steuerung, Routinen, Stimmerkennung, HUD für PC (mit Mini-Modus) und Handy. Alles im Detail unter [Funktionen im HUD](#funktionen-im-hud).

| Wo | Was |
| --- | --- |
| Server (AMP-Instanz) | OpenJarvis-Server, Ollama (`qwen3.5:4b`), Gedächtnis, Piper-Stimme, HUD für das Handy |
| PC | HUD mit Spracherkennung (faster-whisper), Piper-Stimme, Mikrofon, Lautsprecher |

Zugang per HTTPS über den AMP-Port. Die fertigen Adressen stehen nach dem Start in der AMP-Konsole. Kein VPN nötig.
Jarvis nutzt ein eigenes Zertifikat. Der Browser warnt beim ersten Besuch einmal, der PC prüft per Fingerabdruck.
Der Fingerabdruck bleibt gleich, solange `jarvis/data/tls/` nicht gelöscht wird.
Ein echtes Zertifikat ist optional und nur aktiv, wenn du es einträgst, siehe [Optional: echtes Zertifikat](#optional-echtes-zertifikat).

Updates: In der Instanz auf **Update** klicken. Das lädt immer den neuesten Stand von `main`.

**Alles mit einem Klick:** Im HUD oben auf den Chip **Update** tippen, sagen „Aktualisiere alles“, im Fenster **Updates** auf
**Wirklich alles aktualisieren** oder per [Alexa](#jarvis-in-home-assistant) (Punkt 7). Überall passiert dasselbe, egal von welchem Gerät:
Den Ablauf führt der Server und macht nach seinem Neustart von selbst weiter. Reihenfolge: Server mit Bausteinen und KI-Modellen, runde Displays,
ESP-/ThinkKira-Geräte im WLAN, alle verbundenen PCs, Knoten und Apps (Handy, Echo Spot, R1), Helfer-Handys im Cluster, zuletzt Home Assistant.
Der Fortschritt steht oben in einer Leiste (auf jedem offenen Gerät), am Ende kommt ein Push. Aktualisiert wird nur, was alt ist.
Geräte, die gerade aus sind, holen es nach, sobald sie wieder an sind. Unter „Was gehört dazu?“ im Fenster Updates lassen sich Teile abwählen.
Über ein USB-Kabel beschreibt Jarvis dabei nichts von selbst. Nicht dabei: die Uhr-App (von Hand installieren), Minecraft, andere AMP-Instanzen und Root-Server.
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

## Weltblick (Globus mit Live-Daten)

Knopf **Weltblick** oben im HUD bzw. am Handy unter **Mehr**. Ein 3D-Globus mit öffentlichen Live-Daten: Flüge, Satelliten,
Schiffe, Erdbeben, Brände, Wetter (Wolken, Regenradar, Blitze, Wind, Wirbelstürme), öffentliche Kameras, Straßenansicht,
Radio, Nachrichten, Verkehr, Infrastruktur und mehr. Grundlage ist das Open-Source-Projekt
[God's Eye View](https://github.com/bilawalsidhu/gods-eye-view) von Bilawal Sidhu (MIT-Lizenz, © 2026 Bilawal Sidhu).
Der Name „God's Eye View“ ist eine Marke seiner Inhaber; Jarvis nennt die Seite deshalb „Weltblick“.
Der Globus ist komplett auf Deutsch und im Jarvis-Look (Farben, Schriften, Logo); Begrüßungs- und Hinweisfenster sind aus.
Die Anpassungen liegen in `server/weltblick/` (`jarvis.css`, `jarvis.js`, `de-extra.json` für fehlende deutsche Texte).

**Fragen:** Einfach Jarvis fragen, z. B. „Was fliegt gerade über mir?“, „Gab es heute Erdbeben?“, „Wo ist die ISS?“,
„Welche Schiffe sind vor Hamburg?“. Jarvis holt die Daten über die Werkzeuge des Weltblicks (`/mcp`), antwortet kurz und
öffnet den Globus an der passenden Stelle mit den passenden Ebenen. Im Weltblick-Fenster gibt es oben ein eigenes Fragefeld
und den Reiter **Übersicht** mit allem, was abrufbar ist (ein Tipp auf eine Beispielfrage fragt Jarvis).
Am besten klappt das mit einer externen KI (Einstellungen > Alle Geräte); das lokale Modell öffnet den Globus nur mit den passenden Ebenen.
„Über mir“ nutzt den Standort, den das HUD für das Wetter kennt.

**Einrichten (einmalig):**
1. In AMP die Jarvis-Instanz **stoppen**.
2. **Update** klicken. Jarvis lädt dabei Node.js 24 und den Weltblick (ca. 600 MB, beim ersten Mal 5–15 Minuten).
   Die Konsole zeigt dabei alle paar Sekunden, wie weit es ist. Einfach warten, nichts abbrechen.
3. **Start** klicken. In der Konsole steht „Weltblick startet“. Nach ein, zwei Minuten ist der Globus im HUD da.

**Schlüssel (optional, alle kostenlos):** Im Globus unten rechts **Startklar · … Schlüssel offen**. Wichtig sind:
Cesium ion (fotorealistisches 3D), AISStream (Schiffe), NASA FIRMS (aktive Brände). Die Schlüssel liegen in
`jarvis/weltblick/app/.env` und bleiben bei Updates erhalten. Die eigene Sprachsteuerung des Globus braucht einen
OpenAI- oder Gemini-Schlüssel; Jarvis selbst braucht das nicht.

**Technik:** Der Weltblick läuft nur lokal auf dem Server (`127.0.0.1:4173`) und ist von außen nur über das HUD
erreichbar (`/weltblick/`, mit HUD-Passwort). Seine Daten-Schnittstellen (`/api/…` außer `/api/v1` und `/api/health`)
leitet das HUD ebenfalls weiter. Am PC geht alles an den Server. Log: `jarvis/data/logs/weltblick.log`.
Einstellungen in `jarvis/data/settings.env`: `JARVIS_WELTBLICK=0` schaltet ihn aus, `JARVIS_WELTBLICK_REF` legt den Stand
des Quellcodes fest (Standard: ein geprüfter Commit; für neuere Versionen ändern und **Update** klicken),
`JARVIS_WELTBLICK_PORT` den internen Port. Nur öffentliche Daten, keine Ortung von Personen. Einige mitgelieferte Datensätze
(z. B. Unterseekabel) sind nur für nicht-kommerzielle Nutzung freigegeben, siehe `DATA_SOURCES.md` im Weltblick.

## Anzeige-Fenster („Zeig mir …“)

Alles, was Jarvis zeigen soll, erscheint in einem eigenen Fenster im HUD (PC und Handy). Beispiele:

- „Zeig mir einen Hundewelpen“: Bilder aus freien Quellen (Openverse, Wikimedia Commons), Klick = groß, ‹ › blättern.
- „Zeig mir die Datei Steuer 2025.pdf“ oder „Zeig mir den Ordner Downloads“: erst in den Jarvis-Dokumenten, dann am PC
  (Desktop, Dokumente, Downloads, Bilder, Musik, Videos, OneDrive; höchstens 8 MB). Bilder, PDF, Text, Video, Audio,
  Office-Dateien als Text.
- „Zeig mir eine Liste erreichbarer Kameras im Bereich Potsdam“: Liste mit Vorschaubild (Weltblick-Daten, sonst Websuche),
  Kamerabilder laden jede Minute neu.
- Alles andere („Zeig mir ein Rezept für …“): Text oder Liste mit Quellen.

Fenster bedienen:

- Mehrfach öffnen: jede Anfrage bekommt ein neues Fenster. Neues leeres Fenster: Funktionen → **Anzeige**.
- Verschieben an der Kopfzeile, Größe an Rändern und Ecken. Doppelklick auf die Kopfzeile = maximieren.
- Andocken: an den Bildschirmrand ziehen (Hälfte, Ecke = Viertel, oben = maximiert) oder Knopf „Andocken“.
  Fenster richten sich beim Ziehen an anderen Fenstern aus.
- Knöpfe: durchsichtig (nur der Inhalt, z. B. ein PNG über ein anderes Fenster legen, Regler = Sichtbarkeit),
  andocken, eigenes Fenster (PC), verkleinern (Leiste unten links), maximieren, schließen.
- Per Sprache: „Schließe alle Fenster“, „Fenster durchsichtig“, „Fenster links andocken“, „Fenster verkleinern“.
- Offene Fenster bleiben nach dem Neuladen erhalten.

Hinweis: „Durchsichtig“ wirkt innerhalb des Jarvis-HUDs (über Kacheln, Weltblick und andere Anzeige-Fenster).
Ein herausgelöstes eigenes Fenster liegt frei auf dem Bildschirm, kann aber vom Browser aus nicht durchsichtig sein.

### Kachel groß (Klick auf den Kachel-Namen)

Ein Klick (Handy: Tippen) auf den Namen einer Kachel, z. B. „Systeme“, öffnet sie als großes Fenster. Das gilt für alle
Kacheln, auch selbst gebaute, am PC, im Handy-Browser und in der Android-App.

- Die Kachel bleibt lebendig (Werte laufen weiter) und hat mehr Platz. Daneben stehen mehr Details und Knöpfe zu den
  passenden Einstellungen, z. B. bei „Systeme“: Server-Verlauf über 6 h, 24 h, 3 oder 7 Tage mit Mittel- und Spitzenwerten,
  Server-Grenzwerte und Geräte verwalten.
- Das Fenster lässt sich wie jedes Anzeige-Fenster andocken, maximieren und verkleinern.
- In der Spalte steht solange „Groß geöffnet · zurückholen“. Schließen oder „Zurück in die Spalte“ holt die Kachel zurück.
- Per Sprache: „Jarvis, zeig Systeme groß“, „Kachel Wetter vergrößern“, „Termine groß“, „Systeme wieder klein“,
  „Kacheln schließen“.

### Jede Kachel einzeln einstellen

Jede Kachel (auch Jarvis-Kern und eigene Kacheln) hat ein Zahnrad in der Kopfzeile (PC: beim Drüberfahren, Handy: immer).
Es öffnet „Kachel einstellen“. Dasselbe gibt es im Designer (Zahnrad je Kachel) und in der Großansicht.

- Name, eigene Farbe, Deckkraft, Schriftgröße, Höhe begrenzen, Größe in der Spalte, Leuchten, ohne Rahmen, schlichte Kopfzeile.
- „Was die Kachel zeigt“: Teile einzeln aus- und einblenden, z. B. beim Wetter Radar, Stunden, Warnungen, bei Systeme den Verlauf.
- Eigene Optionen: Uhr mit oder ohne Sekunden, Termine für heute bis 30 Tage und wie viele.
- Gilt für dieses Gerät (wie Platz und Größe der Kacheln). „Diese Kachel zurücksetzen“ nimmt alles zurück.
- Per Sprache ohne Fenster: „Mach die Wetter-Kachel rot“, „Blende in der Wetter-Kachel das Radar aus“,
  „Benenne die Kachel Termine in Agenda um“, „Systeme-Kachel durchsichtiger“, „Schrift der Chat-Kachel größer“,
  „Uhr-Kachel ohne Sekunden“, „Zeig in der Termine-Kachel 14 Tage“, „Setz die Wetter-Kachel zurück“, „Kachel Uhr einstellen“.

## Kamera: Objekte erkennen und anlernen

Kachel **Kamera & Bildschirm** (am Handy unter Kacheln einblenden):

1. **Erkennen** drücken. Die Kamera geht an, Jarvis zieht einen Rahmen um alles, was er erkennt, und schreibt den Namen dran
   (blau = bekannte Alltagsdinge wie Person, Tasse, Handy, Auto; grün = von dir angelernt). Unten steht „Erkannt: …“.
2. **Neues Objekt anlernen:** **Lernen** drücken. Das Bild bleibt stehen. Auf einen Rahmen tippen oder mit dem Finger/der Maus
   einen Rahmen um das Objekt ziehen, Namen eingeben, **Merken**.
3. Am besten 2–3× aus verschiedenen Winkeln anlernen (gleicher Name). Danach erkennt Jarvis es live.
4. **Gelernt** zeigt alle angelernten Objekte: umbenennen oder löschen.
5. Sprache, wenn die Erkennung läuft: „Was siehst du?“ oder „Das ist meine Tasse“ (lernt das Objekt in der Bildmitte).

Weitere Knöpfe: Pfeil = Vorder-/Rückkamera wechseln, Ecke oben rechts = Vollbild. Es geht auch mit **Bildschirm**.

### Externe Kameras

Erkennen und Lernen gehen auch mit Überwachungskameras:

1. In der Kachel **+ Kamera** drücken.
2. Namen eingeben und die Art wählen:
   - **RTSP:** `rtsp://benutzer:passwort@IP:554/pfad`. Ohne Pfad probiert **Testen** die üblichen Pfade durch.
   - **Bild-/MJPEG-Adresse:** `http://IP/snapshot.jpg` oder ein MJPEG-Stream.
   - **Home Assistant:** Kamera aus der Liste wählen (alle `camera.*` aus deinem Home Assistant).
3. **Netz durchsuchen** (nur am PC im Heimnetz) findet Geräte mit Kamera-Ports und ONVIF. Antippen übernimmt die Adresse.
4. **Testen**, dann **Speichern**. Oben in der Auswahl die Kamera wählen, dann **Erkennen**.

Wichtig: RTSP- und HTTP-Kameras im Heimnetz erreicht nur das HUD am PC (der Server steht woanders). Home-Assistant-Kameras
gehen überall, auch am Handy. RTSP braucht ffmpeg: Auf dem Server installiert **Update** es mit, am PC `winget install ffmpeg`.
Akku-Kameras mit Hersteller-Cloud (z. B. CZEview) haben meist kein RTSP. Dann bleibt **Bildschirm**: Kamera-App am PC zeigen
(z. B. Handy-Spiegelung mit scrcpy) und den Bildschirm freigeben.

**Technik:** Die Erkennung läuft im Browser (TensorFlow.js, COCO-SSD für 80 Alltagsdinge, MobileNet für angelernte Objekte).
Das Kamerabild verlässt das Gerät nicht. Beim ersten Einschalten lädt das HUD Bibliothek und Modelle einmal aus dem Netz
(npm und Google, ca. 10 MB) und legt sie unter `data/vision/` ab. Angelernte Objekte liegen auf dem Server
(PC und Handy kennen dieselben).

### Tätigkeiten erkennen (was tun die Personen?)

Bei laufender Erkennung bekommt jede Person einen farbigen Rahmen mit ihrer Tätigkeit, z. B. **Spielt** (rot) oder
**Am Arbeitsplatz** (grün). Die Gegenstände, die dazu gehören (z. B. der Controller), bekommen dieselbe Farbe.

1. Gegenstände, die die Erkennung nicht kennt (z. B. **Controller**), einmal anlernen: **Lernen**, Rahmen um den Gegenstand
   ziehen, Namen eingeben. 2–3× aus anderen Winkeln macht es sicherer.
2. Für Orte einen **Bereich** einzeichnen: Knopf **Bereich**, Rahmen ziehen, Namen eingeben (z. B. „Arbeitsplatz“).
   Bereiche gelten je Kamera.
3. Knopf **Tätigkeiten** öffnet die Regeln. Jede Regel: Name, Farbe, Bedingungen (Gegenstand **in der Hand**, **am Gesicht**,
   **in der Nähe**, **im Bild** oder **ohne**), Bereich, Haltung (sitzt, steht, liegt, Arme hoch), Mindestdauer, Kameras und
   **Melden** (nicht, im HUD mit Ton, aufs Handy per Push; höchstens alle … Minuten). Oben in der Liste = Vorrang.
   Fertige Vorgaben: Spielt, Telefoniert, Am Handy, Trinkt, Isst, Liest, Arbeitet am Computer, Am Arbeitsplatz, Schaut fern, Liegt.
4. Reiter **Protokoll**: jede gemeldete Tätigkeit mit Uhrzeit, Kamera und Bild.

**KI prüfen** schickt das aktuelle Bild an das Bild-Modell (lokal oder extern, wie bei Fotos) und zeigt genau, was jede
Person tut, auch was auf Bildschirmen läuft. Per Sprache: „Was macht die Person?“, „Was macht die Person genau?“.

Wie es geht: PoseNet findet Hände, Kopf, Hüfte und Knie jeder Person. „In der Hand“ heißt: ein Handgelenk liegt am Gegenstand.
Angelernte kleine Gegenstände sucht Jarvis gezielt an den Händen und am Kopf. Eine Tätigkeit gilt erst, wenn sie in mindestens
zwei Bildern hintereinander zutrifft (kein Flackern).

### Beliebige Videostreams als Kamera

Als Kamera geht jeder Link: YouTube (auch Livestreams), Twitch, Webcam-Seiten, `.m3u8`, `.mp4`, MJPEG, RTSP, RTMP, SRT.
Jarvis holt aus dem Link selbst nur den Videostream heraus (yt-dlp, sonst sucht er die Seite nach dem Video ab).

- In der Kachel **+**, Art **Link / Videostream**, Link einfügen, **Testen**, **Speichern**.
- Oder einfach sagen/schreiben: „Nimm diesen Stream als Kamera: https://…“.

Streams aus dem Internet holt der Server, Streams im Heimnetz das HUD am PC. Videos (nicht live) laufen in Schleife.

### Kamera-Analyse

Gruppe **Analyse** in der Kamera-Kachel, Fenster **Analyse** mit den Reitern Ereignisse, Zählen, Aufnahmen, Kennzeichen,
Gesichter, Einstellungen.

- **Ereignisse:** Objekt erscheint (Paket, Tier, Fahrzeug), Linie überquert, Bereich betreten/verlassen, Herumlungern,
  Bewegungsrichtung, Gegenstand zurückgelassen/entfernt, Anzahl (Warteschlange, Menge), Sturz, möglicher Unfall,
  Helm/Warnweste fehlt, Kennzeichen (Weiß-/Schwarzliste), Gesicht, plötzlich laut. Je Ereignis: Zeitfenster und Wochentage,
  Melden (HUD/Handy), Warnung sprechen, in Home Assistant schalten (z. B. `light.turn_on` + `light.garten` als Spotlight,
  `siren.turn_on` als Sirene).
- **Linie** und **Maske** im Bild einzeichnen (Maske = dort nichts erkennen, gegen Fehlalarme).
- **Zählen:** je Klasse heute und 7 Tage, rein/raus an Linien, **Heatmap**.
- **Aufnahmen:** jedes Ereignis speichert ein Bild mit Merkmalen (Farben, Kennzeichen, Person). Suche z. B. „rotes Auto gestern“.
- **Folgen:** zoomt auf die Person; schwenkbare Kameras (ONVIF oder Home Assistant, in der Kamera einstellen) schwenken mit.
- **Text lesen** (OCR), Kennzeichen und Merkmale liest das Bild-Modell.
- **Datenschutz:** Gesichter oder Personen verpixeln (Anzeige und gespeicherte Bilder), „nur lokal auswerten“.
  Gesichter nur von Personen anlernen, die einverstanden sind.

Sprache: „Wie viele Personen siehst du?“, „Lies das vor“, „Welches Kennzeichen?“, „Was trägt die Person?“, „Folge der Person“,
„Heatmap an“, „Gesichter verpixeln“, „Merk dir mein Gesicht, ich bin …“, „Wer ist das?“. Ohne Fenster (Werkzeuge):
„Wie viele Autos kamen heute vorbei?“, „Such in den Aufnahmen nach einem Paket“, „Sperr das Kennzeichen …“,
„Schwenk die Garagenkamera nach links“, „Melde mir Personen an der Einfahrt nachts aufs Handy“.

### Monitorwand

Knopf **Monitorwand** (oder „Monitorwand“, „Zeig mir alle Kameras“) öffnet jede Kamera in einem eigenen Anzeige-Fenster:
**Fokus** = eine Kamera groß in der Mitte, die anderen drumherum; **Raster** = alle gleich groß
(„Monitorwand als Raster“, „… Fokus“, „Monitorwand schließen“). Die Fenster lassen sich wie alle Anzeige-Fenster verschieben,
andocken und maximieren. Oben im Fenster (Maus drüber):

- Auswahl: welche Kamera in diesem Fenster läuft
- **Erkennen**: Rahmen und Tätigkeiten an/aus
- **Stream**: Bildrate (1–15 Bilder/Sek.), Auflösung (320, 640, 1280 px, Original), wie oft erkannt wird; „Für alle Fenster“
- **Bereich**, **KI** wie oben, **Groß** holt das Fenster in die Mitte

Einzelne Kamera im Fenster: **+ Fenster** in der Kachel oder „Zeig mir die Kamera Garten“. Alle Fenster teilen sich die
Erkennung (immer eine Auswertung zur Zeit), bei vielen Kameras also „Sparsam“ wählen.

**Alles an die Wand:** Jedes Anzeige-Fenster hat oben den Knopf **An die Monitorwand** (vier Kästchen). Über die Leiste der Wand
(oben in der Mitte) → **Hinzufügen** kommen dazu: Kameras, Simulationen live, Zeitraffer einzelner Simulationen oder ganzer
Versuche, Auswertung der Simulationen, Zusammenfassung von Zuhören/Meeting, Meeting-Karten, Gesprächsverlauf, jede Funktion
(AMP, Gedanken, Gehirn, Daten-Labor …), jede Kachel und „Zeig mir …“. **Fokus / Raster / Frei** ordnen die Fenster
(Frei = sie bleiben, wo du sie hinziehst). Menü: **Monitorwand** unter Werkzeuge.

**Wand-Ansichten speichern:** **Speichern** in der Wand-Leiste, Name eingeben. Gespeichert werden alle Fenster, ihre Plätze
(passen sich der Bildschirmgröße an) und Einstellungen (Kamera, Stream, 2D/3D, Tempo, Zeitraffer, Reiter der Funktionen).
Gilt auf allen Geräten. **Ansichten** → **Aufbauen**. Beim Überschreiben bleibt die alte Fassung im Verlauf, Löschen legt sie ins Archiv.

Per Sprache: „Speichere die Wand als Überwachung“, „Baue die Wand Überwachung wieder auf“, „Welche Wand-Ansichten gibt es?“,
„Lösche die Wand-Ansicht Test“, „Leg AMP an die Wand“, „Leg den Zeitraffer von Langeweile 1 an die Wand“,
„Leg die letzte Zusammenfassung an die Wand“, „Leg die Kamera Garten an die Wand“, „Nimm AMP von der Wand“, „Monitorwand frei“.

### Funktionen als Fenster und Ansichten am Handy

- **PC:** Jede große Funktion (AMP, Simulationen, Gedanken, Gehirn, Einstellungen …) hat oben den Knopf **Als Fenster**.
  Dann ist sie ein freies Fenster: verschieben, andocken, mehrere gleichzeitig offen, an die Monitorwand legen.
  Per Sprache: „Öffne AMP als Fenster“.
- **Handy:** Große Funktionen öffnen als eigene Ansicht wie der Chat. Die untere Leiste bleibt, oben führt der Pfeil zurück,
  die Zurück-Taste geht eine Ansicht zurück. Tippen auf **Jarvis** oder **Kacheln** legt die Ansicht ab: **Mehr** →
  **Zuletzt offen** holt sie mit ihrem Stand zurück (auch die Monitorwand).
- Jede Funktion merkt sich auf jedem Gerät ihren letzten Stand (Reiter, Bildlauf) und öffnet beim nächsten Mal so wieder.

### Funktionen in Gruppen

Das Menü (PC: **Funktionen**, Handy: **Mehr**) fasst ähnliche Funktionen zusammen. Ein Gruppen-Eintrag öffnet die zuletzt
benutzte Funktion der Gruppe, oben im Fenster wechselst du mit Reitern. Jede Gruppe öffnet am PC über den ganzen
Bildschirm (wie 3D-Scan). Jedes Gruppen-Fenster hat oben dieselbe große Überschrift mit **Neu laden**; Fenster vom
Server (Programmieren, Claude-Aufträge …) erscheinen im eigenen Farbthema ohne Adressleiste.
Gruppen ohne eigene Fenster (Mitschreiben, Anzeige) zeigen eine ganze Seite mit großen Karten:

| Gruppe | Reiter |
| --- | --- |
| Gedächtnis | Gedächtnis · Verlauf · Gehirn · Regeln · Gedanken |
| Mitschreiben & Übersetzen | Zuhören · Meeting · Live-Übersetzer (Karten-Seite) |
| Server | AMP · Root-Server · Hacker-Terminal · Updates |
| Geräte | Geräte (ESP) · Cluster · Alte Handys · Knoten · Geräte flashen · Rabbit R1 · Echo Spot · Rundes Display · WLAN-Sensor · Netz-Radar · Signale |
| Fernwartung | Fernsteuerung · Diagnose |
| Sicherheit | Sicherheit · Deepfake-Prüfer |
| Simulieren | Android · Windows · Linux · Standort simulieren · Simulationen |
| Kamera | Kamera-Fenster · Gesicht & Mimik · Tätigkeiten · Kamera-Analyse |
| Kommunikation | Postfach · Mail-Designer |
| **Develop** | Programmieren · Claude-Aufträge · Sicherheitstests · RE-Labor |
| Labore | Verbund-Geist · Daten-Labor · Acumen · Digitaler Zwilling |
| Kreativ | 3D-Scan · Spiele (mit Blender) · Avatar-Modus · Crucible (3D-Szenen) · Minecraft-Netzwerk · Discord-Bots |
| Anzeige | Anzeige · Monitorwand · Bildschirm · Weltblick (Karten-Seite) |
| KI & Stimme | KI-Werkzeuge · Programm-Steuerung · Programme lernen · Stimme |

Alles Bisherige geht weiter: „Öffne AMP“, Widgets, Favoriten/Leiste, Kacheln „Schnellstart“, Wand-Ansichten, „Zuletzt offen“.
Neu per Sprache: „Öffne Develop“, „Öffne Labore“, „Öffne Server“, „Öffne virtuelle Geräte“ … Einzelne Funktionen lassen sich im Designer
(Reiter **Leiste**) weiter anheften.

#### Gruppen selbst einstellen

**Designer → Gruppen** (oder PC: **Funktionen → Gruppen anpassen…**). Die Einteilung gilt für alle Geräte, egal an welchem du sie änderst:

- Gruppe antippen: Name, Symbol, Bereich im Menü und Reihenfolge der Funktionen ändern, Funktionen hinzufügen oder in eine andere Gruppe legen.
- **+ Neue Gruppe** legt eine an, ▲▼ sortiert. **Gruppe löschen** lässt ihre Funktionen einzeln im Menü stehen.
- **Rückgängig** nimmt die letzten Änderungen zurück, **Standard** stellt die Tabelle oben wieder her.
- Neue Funktionen aus Updates kommen in ihre Standard-Gruppe, sonst einzeln ins Menü. Es verschwindet nie etwas.
- Per Sprache: „Verschiebe Crucible in die Gruppe Labore“, „Nimm AMP aus der Gruppe Server“, „Erstelle eine Gruppe Werkbank mit AMP und Knoten“,
  „Benenne die Gruppe Labore in Forschung um“, „Lösche die Gruppe Kreativ“, „Gruppen rückgängig“, „Gruppen einstellen“ (öffnet den Designer).

## Handgesten vor der Kamera

Jarvis erkennt Handgesten, wenn die Kamera des Geräts läuft (Google MediaPipe, Apache 2.0, läuft nur im Browser, es
geht kein Bild raus). Anschalten: **Einstellungen → Dieses Gerät → Kamera → Handgesten erkennen**, oder per Sprache
„Schalte Handgesten an“. Geste etwa eine knappe Sekunde halten.

| Geste | Standard |
|---|---|
| ✋ Offene Hand | Stopp (Jarvis hört auf zu sprechen) |
| 👍 / 👎 Daumen hoch/runter | offene Rückfrage mit Ja/Nein beantworten |
| ☝️ Zeigefinger hoch | Zuhören (wie Mikrofon-Knopf) |
| ✊ Faust, ✌️ Victory, 🤟 Rock-Hand | frei belegbar |

Eigene Befehle: **Einstellungen → Alle Geräte → Handgesten** (Text, den Jarvis dann ausführt) oder per Sprache:
„Wenn ich Victory zeige, mach das Licht im Wohnzimmer an“. Bibliothek und Modell (ca. 23 MB) lädt das HUD beim
ersten Mal und behält sie.

## Spracherkennung genauer machen

**Einstellungen → Stimme und Mikrofon → Spracherkennung: Genauigkeit**: base (schnell, Standard), small, medium oder
large-v3-turbo (am genauesten, braucht einen kräftigen Rechner). Das neue Modell lädt im Hintergrund, bis es fertig
ist, erkennt das alte weiter. Gilt für das HUD, an das das Gerät spricht (am PC der PC, am Handy der Server).
Per Sprache: „Stell die Spracherkennung auf genauer“.

## 3D-Scan (Objekt fotografieren, 3D-Modell für den Drucker)

Knopf **3D-Scan** oben im HUD bzw. am Handy unter **Mehr**, oder sag „Scanne dieses Objekt“ (startet gleich die Kamera).

**Alles automatisch (Standard):** **Objekt scannen** tippen und das Objekt zeigen: am Handy einmal langsam herumgehen und
noch eine Runde von oben, am PC das Objekt vor die Webcam halten und drehen. Jarvis sagt, was noch fehlt, macht die
Fotos selbst, beendet den Scan, wenn alles drin ist, und baut das Modell von allein. Er wählt den Weg selbst:
herumgegangen mit genug Fotos → **Viele Fotos**; in der Hand gedreht → aus dem besten Foto (**Lokal**). Passen die
Fotos nicht zusammen, nimmt er automatisch das beste Einzelfoto. Name und Größe setzt er selbst (Größe = zuletzt
benutzte, ändern mit **Größe** am fertigen Modell). Unter „Selbst einstellen“ kann man den Weg auch fest wählen:

- **Lokal** (Standard): läuft auf deinem Server, kostenlos, ohne Cloud. Ein Foto, die KI rät die Rückseite.
  Dauert auf der CPU einige Minuten. Grundlage: TripoSR (Tripo AI und Stability AI, MIT-Lizenz).
- **Viele Fotos** (Photogrammetrie): läuft auf deinem Server, kostenlos. Nutzt **alle** Fotos (12 bis 60, am besten
  25 bis 40 rundum) und baut daraus die echte Form, auch Rückseite und Beine. Dauert auf der CPU 10 bis 30 Minuten.
  Gut für Möbel wie einen Stuhl, matte Oberflächen mit Struktur. Schwierig: glänzend, durchsichtig, einfarbig glatt,
  sehr dünne Teile. Das Objekt steht still und du gehst herum (nicht in der Hand drehen). Jarvis schneidet Boden und
  Umgebung selbst weg. Grundlage: COLMAP (BSD) und OpenMVS (AGPL), als eigene Programme aus conda-forge.
- **Meshy**: Cloud-KI, bis 4 Fotos rundum, schneller und genauer, kostet Guthaben. Braucht einen API-Schlüssel
  (Einstellungen → Zugangsdaten → 3D-Scan).

So geht's:
1. Einmalig: in AMP **Stop**, **Update**, **Start**. Das erste Update lädt den lokalen 3D-Scan (ca. 3 GB) und die
   Photogrammetrie (ca. 1 bis 2 GB), dauert länger.
2. Objekt allein auf einen ruhigen, einfarbigen Untergrund stellen, gutes Licht.
3. **Objekt scannen** (geführt): Live-Kamera mit Ziel-Rahmen und Hinweisen wie „Langsamer bewegen“, „Zu dunkel“ oder
   „Jetzt weiter von oben scannen“. Oben umschalten zwischen **Herumgehen** (Handy: einmal rundum, dann von oben; der Ring
   zeigt, was schon erfasst ist) und **In der Hand drehen** (Objekt vor die Webcam halten, langsam drehen, dann Ober- und
   Unterseite zeigen). Die Fotos macht Jarvis selbst, sobald eine neue Ansicht ruhig im Bild ist; der runde Knopf löst
   selbst aus. **Übernehmen** nimmt die besten. Jarvis lernt aus jedem Scan: Wer oft selbst auslöst, bekommt einen
   lockereren Auto-Auslöser, und der zuletzt genutzte Modus ist beim nächsten Mal voreingestellt (`data/scans/profile.json`).
   Oder klassisch: **Kamera starten** und selbst fotografieren, bzw. **Fotos wählen**.
4. Name und **größte Seite in mm** eintragen (am echten Objekt messen), **3D-Modell erstellen**.
5. Jarvis meldet „Dein 3D-Modell ist fertig“. Unter „Meine Modelle“ **STL** oder **3MF** laden und im Slicer öffnen
   (PrusaSlicer, OrcaSlicer, Bambu Studio, Cura). **Größe** ändert die mm nachträglich.

**Modell ansehen und nachbessern:** Bei jedem fertigen Modell **Ansehen** (oder aufs Vorschaubild tippen) öffnet eine
3D-Ansicht: mit Maus oder Finger drehen, Mausrad oder zwei Finger zoomen, rechte Maustaste/Shift verschieben. Unten:
**Ränder** Original / Glatt / Glatter / Sehr glatt, **Krümel weg + Löcher zu** (kleine lose Teile entfernen, Löcher
schließen), **Neu bauen** nochmal, aus allen Fotos oder aus dem besten Foto, dazu STL/3MF laden. **Höhere Qualität** baut
mit dem besten Weg für diese Fotos neu und rechnet feiner (Photogrammetrie `high`, Einzelfoto 320³), dauert länger.
Wurde nur aus einem Foto gebaut, steht der Grund in der Ansicht und unter dem Modell. Klappt die Installation der
Photogrammetrie beim Update nicht, schreibt `install.sh` den Fehler nach `jarvis/scan3d/pgm-error.txt`, und die
3D-Scan-Seite zeigt ihn an. Für druckfertige Modelle installiert das Update `trimesh` mit `scipy` (Glätten) und
`networkx` (lose Teile trennen). Meldet ein Modell „Auf dem Server fehlt das Paket …“, einmal **Stop**, **Update**,
**Start** und dann **Nochmal**.

**3D-Designer (bearbeiten, optimieren, drucken):** Bei jedem fertigen Modell **Bearbeiten** (oder in der 3D-Ansicht oben
**Bearbeiten**). Eigene Dateien (STL, OBJ, 3MF, PLY, GLB) öffnet **Eigenes Modell öffnen** unter „Meine Modelle“.
Rechts (am Handy unten) gibt es sieben Reiter (die ersten fünf):

- **Form:** drehen (±90°, 45°, freier Winkel), **Flach hinlegen** (größte Fläche nach unten) oder **Fläche wählen**
  und aufs Modell tippen, Größe in mm je Achse (gleichmäßig oder frei), Prozent, Zoll → mm, **Aufs Druckbett einpassen**,
  spiegeln.
- **Schneiden:** waagerecht oder senkrecht, Position mit Schieber (türkise Fläche zeigt den Schnitt), oben/unten/beide
  Teile behalten (Schnittfläche wird geschlossen, oberes Teil liegt danach flach). **Boden gerade machen** für Scans.
- **Optimieren:** Prüfung (geschlossen, offene Kanten, Teile, Volumen, Gewicht, Überhänge, passt aufs Bett),
  **Automatisch reparieren**, nur größtes Teil, Teile nebeneinander, **Vereinfachen** (weniger Dreiecke), Glätten,
  feiner unterteilen, **Überhänge rot zeigen**.
- **Hinzufügen:** Sockel (rund/eckig), Würfel/Zylinder/Kugel/Kegel anfügen oder als **Loch abziehen** (Rahmen zeigt
  den Ort), Aushöhlen mit Wandstärke.
- **Drucken:** Drucker (Creality Ender-3, Pro, V2/Neo, S1, V3 SE, V3 KE, V3, Max), Material (PLA, PETG, ABS, TPU),
  Qualität, Füllung, Stützen, Haftrand, Kopien. **G-Code erstellen** slict auf dem Server (PrusaSlicer) und zeigt
  Druckzeit, Filament, Gewicht und Kosten. **Auf SD-Karte speichern** (Chrome/Edge fragen nach dem Ort, dort die
  SD-Karte wählen) oder **Herunterladen**. Karte in den Drucker, am Drucker **Print** → Datei wählen.

Jeder Schritt lässt sich mit **Zurück** / **Vor** rückgängig machen (30 Schritte), **Original** holt den Anfang zurück.

**Ausbau zum vollen Slicer (Reiter Bauen, Hilfe und mehr):**

- **Bauen:** neue Teile aus Vorlagen mit Maßen: **Zahnrad** (Zähne, Modul, Bohrung), **Elektronik-Gehäuse** mit Deckel,
  Abstandshaltern und USB-Öffnung (Raspberry Pi, Pi Zero, Arduino Uno/Nano, ESP32, Wemos D1 mini, eigene Größe),
  **Scharnier** (druckt fertig beweglich), **Toleranztest**, **Wandhaken**, **Kabelclip**. Bei Vorlagen-Modellen lassen
  sich die Maße später ändern (**Neu bauen**, parametrisch). **Aus Bild:** Logo/Umriss (PNG, JPG, SVG) hochziehen oder
  **Lithophane** aus einem Foto. **KI-Entwurf:** Beschreibung eingeben, Jarvis schreibt einen **Bauplan (Code)** in einer
  einfachen Sprache (wuerfel, zylinder, kugel, kegel, rohr, sechseck, ring, text, polygon, zahnrad, minus, schnitt, at,
  dreh, kopie), den du ändern kannst. **Druckplatte:** mehrere Modelle anhaken und zusammen auf eine Platte legen.
- **Optimieren** zusätzlich: **Wände prüfen** (zu dünne Stellen), **Fase unten** (gegen Elefantenfuß), **Lage für
  Festigkeit**, **Schrumpfung ausgleichen** (je Material), **Verdrehen** und **Verjüngen**.
- **Hinzufügen** zusätzlich: **Schraubloch mit Senkung**, **Mutterfalle**, **Einpressmutter** (M2 bis M8, mit Spiel,
  Stelle antippen), **Reihe** (mehrere Kopien), **Ablauflöcher**.
- **Drucken → Alle Einstellungen:** Schichthöhe, Düse (0,2 bis 1,0 mm), Füllmuster, Wände, Düsen- und Betttemperatur,
  Tempo, Lüfter, Stützen-Art (Gitter, **Baum**, eng), **Bügeln**, Naht, Elefantenfuß-Ausgleich und **Farbwechsel** bei
  Höhen (M600 oder Pause). Mehr Materialien (PLA+, Silk-PLA, Holz-PLA, PETG-CF, ASA, Nylon). Nach dem Slicen zeigt die
  **Schichtvorschau** jede Schicht farbig (Wände, Füllung, Stützen). Dateien zusätzlich: **Projekt-3MF** (mit allen
  Einstellungen für PrusaSlicer, OrcaSlicer, Bambu Studio) und **Paket (ZIP)** mit Druckanleitung für Printables & Co.
- **Hilfe:** **Druckproblem** wählen (löst sich, Fäden, Elefantenfuß, Lücken, Schichten verschoben, Überhänge …), Tipps
  lesen oder **Einstellungen anpassen** lassen. **Material-Berater** („für draußen“, „hitzefest“, „biegsam“).
  **Druckanleitung und Nachbearbeitung** (Schleifen, Spachteln, Lackieren, Glätten je Material).

Alles geht auch per Sprache ohne Fenster, z. B. „Mach mir ein Zahnrad mit 30 Zähnen“, „Mach 24 Zähne“, „Neues Gehäuse
für einen Raspberry Pi“, „Entwirf mir eine Halterung für ein 20-mm-Rohr“, „Schraubloch M3 von vorne“, „Fase unten 0,5 mm“,
„Schichthöhe 0,16“, „Baumstützen“, „Farbwechsel bei 5 mm“, „Der Druck löst sich vom Bett“, „Welches Filament für
draußen?“, „Sind die Wände dick genug?“, „Mach ein Paket für Printables“. Erstellte Modelle und gelöste Druckprobleme
landen im Gedächtnis.
Der Slicer kommt mit dem Update (Schritt 10/12, ca. 150 bis 250 MB, ohne root: das Paket `prusa-slicer` samt fehlender
Bibliotheken wird mit apt in `jarvis/slicer` geladen). Aus mit `JARVIS_SLICER=0` in `data/settings.env`. Ohne Slicer
gehen STL/3MF für den eigenen Slicer weiter. Booleans und Schnitte nutzen `manifold3d`, Vereinfachen `fast-simplification`.

**Mehr im Designer (seit Dezember):**

- **Neues Modell aus Vorlage** (Liste „Meine Modelle“): Würfel, Kiste mit Wand, Schlüsselanhänger, Schild, Haken,
  Zylinder, Ring, Rohr. Neue Formen auch beim Hinzufügen: Pyramide, Sechseck, Prisma, Ring, Rohr.
- **Text** erhaben oder eingraviert, Höhe, Tiefe, Seite (oben, vorne, hinten, links, rechts) und Position.
- **Loch bohren** mit Durchmesser und Tiefe, mittig oder an einer angetippten Stelle.
- **Dicker/dünner** (Wand um x mm), **Beste Lage** (wenig Überhang), **Gespiegelte Kopie**, **Anderes Modell dazu**,
  **Abstand messen** (zwei Punkte antippen).
- **Schneiden mit Zapfen** (Teile stecken wieder zusammen) und **In druckbare Teile zerlegen**, wenn es nicht aufs Bett passt.

**Alles per Sprache:** Mikro-Knopf oben im Designer oder normal mit Jarvis sprechen. Beispiele: „Mach das Modell 5 cm
hoch“, „Dreh es um 90 Grad“, „Stell es auf den Kopf“, „Schneide es in der Mitte durch mit Zapfen“, „Schreib Sven oben
drauf“, „Graviere 2026 vorne ein“, „Bohr ein 5 mm Loch“, „Höhle es aus mit 2 mm Wand“, „Mach mir einen
Schlüsselanhänger mit Text Max“, „Neue Kiste 60 mal 40 mal 30“, „Ist das druckbar?“, „Zeig die Überhänge“,
„Mach G-Code mit PETG und Stützen“, „Druck es zweimal“, „Mein Drucker ist ein Ender 3 V2“, „Rückgängig“.
Mehr Beispiele stehen im Designer unter **Alles geht auch per Sprache**.

**Ohne den Designer zu öffnen:** Alles klappt auch einfach im Gespräch, am PC, Handy oder über Home Assistant. Jarvis nimmt
das zuletzt benutzte Modell, oder du nennst es beim Namen („Bohr ein Loch in den Anhänger“, „Nimm die Kiste“). Nach
einem 3D-Befehl reichen 20 Minuten lang kurze Sätze wie „Dreh es um 90 Grad“ oder „Rückgängig“. Dazu: „Welche Modelle
habe ich?“, „Welches Modell ist ausgewählt?“, „Nenn es Halter“, „Füg den Haken zum Schild hinzu“, „Nimm ab jetzt PETG“,
„Füllung auf 20 Prozent“, „Mach den G-Code“ und „Lade den G-Code herunter“ (die Datei kommt aufs Gerät, dann auf die
SD-Karte). Der Designer öffnet sich nur, wenn du „Zeig mir das Modell“ oder „Zeig die Überhänge“ sagst.

**Als Gedanke:** Jeder Modell-Bau erscheint unter **Gedanken** mit seinen Schritten (z. B. Kamera-Positionen finden,
Punktwolke rechnen, Netz bauen, druckfertig machen). Dort sieht man, was gerade läuft, und kann ihn **stoppen**.

**Runde Objekte (Mülleimer, Vase, Becher, Dose):** Jarvis prüft bei jedem Scan automatisch, ob das Objekt rundherum
gleich ist. Dann baut er es als perfekt runden Körper neu, die nicht gezeigten Seiten ergänzt er selbst. Du musst also
nicht alle Seiten zeigen. Der Live-Scan merkt es schon beim Filmen (Ansichten sehen gleich aus) und sagt „Sieht rundum
gleich aus“. In der Liste steht dann „rundum gleich erkannt“; **Original-Form** schaltet das ab, **Rund ergänzen** wieder an.

Einstellungen in `data/settings.env`: `JARVIS_SCAN3D_LOCAL=0` schaltet den lokalen Scan ab (spart 3 GB),
`JARVIS_SCAN3D_RES` = 128 (schnell, grob), 256 (Standard) oder 320 (fein, mehr RAM), `JARVIS_SCAN3D_THREADS` = CPU-Kerne.
`JARVIS_SCAN3D_PHOTO=0` schaltet die Photogrammetrie ab, `JARVIS_SCAN3D_PHOTO_QUALITY` = low, medium (Standard) oder high.

**Technik:** Lokal: `server/scan3d/run_local.py` in `jarvis/scan3d/.venv` (PyTorch für CPU), Modelle in
`jarvis/scan3d/models`, immer nur ein Scan gleichzeitig. Beide Wege liefern ein GLB. Der Server dreht es mit Z nach
oben, stellt es mittig auf die Druckplatte, skaliert es auf die angegebene Größe und schreibt STL und 3MF.
Viele Fotos: `server/scan3d/run_photo.py` ruft COLMAP (Kamera-Positionen) und OpenMVS (dichte Punktwolke, Netz) aus
`jarvis/scan3d/pgm` auf; der Server sucht dann den Boden, stellt das Modell gerade und schneidet das Objekt in der Mitte
der Kamera-Runde aus. Alles liegt in `jarvis/data/scans/`. Die KI rät verdeckte Seiten, für Passteile lieber nachmessen.

## Crucible (3D-Szenen aus einem Satz)

[Crucible](https://github.com/codepawl/crucible) (MIT) ist eine 3D-Engine (WebGL2/WebGPU) mit 26 Werkzeugen für KIs.
Jarvis nutzt sie für ganze Szenen: Landschaften, Räume, Produkte, Stimmungsbilder, Kamerafahrten. Fenster
**Crucible** in der Gruppe **Kreativ**, aber alles geht auch per Sprache ohne Fenster.

- **Bauen (läuft als Gedanke):** „Bau mir eine 3D-Szene von einem Leuchtturm bei Sonnenuntergang“, „… mit Video“.
  Jarvis schreibt das Rezept, Crucible baut es, Jarvis schaut sich das Bild an und bessert nach (Bild-Prüfungen
  einstellbar). Danach gibt es Vorschau-Bild, GLB, Live-3D zum Drehen im Fenster und auf Wunsch ein Video. Push bei fertig.
- **Ändern:** „Ändere die Szene: Himmel abends, Laterne an“. Jede Änderung ist eine neue Version, alte bleiben
  (Fenster: Versionen, oder „zurück auf Version 2“ über das Werkzeug).
- **Video und Bild:** „Mach daraus ein Video“ (Kamerafahrt rundum, Länge in den Einstellungen), großes Bild im Fenster.
- **Drucken:** „Schick die Szene an den 3D-Designer“. Boden und Hintergrund bleiben weg, dann G-Code wie gewohnt.
- **Stand:** „Wie weit ist die 3D-Szene?“, „Öffne Crucible“. Archivieren löscht nichts, „zurückholen“ geht immer.
- **Eigenes GLB:** im Fenster unter **Neu** hochladen, dann liegt es als Szene in Crucible.
- **Alles direkt:** Reiter **Werkzeuge** zeigt alle 26 Crucible-Werkzeuge mit Beispiel. Jarvis selbst nutzt sie über
  das Werkzeug `crucible`. Andere KI-Programme können Crucible über Jarvis nutzen: MCP-Adresse `/j/crucible/mcp`.
- **Einstellungen:** KI (auto/lokal), Bild-Prüfungen, Backend (auto/gpu/cpu), Speicher, Bildgröße, Video-Länge, Licht,
  Leerlauf (danach schläft Crucible und gibt RAM frei), An/Aus.

**Installation:** kommt mit dem Update (Schritt 11/12): Node, `@codepawlhq/crucible` in `jarvis/crucible/pkg` und ein
Browser ohne Fenster (vorhandenes Chrome/Chromium, sonst Chrome Headless Shell, fehlende Bibliotheken ohne root).
Aus mit `JARVIS_CRUCIBLE=0` in `data/settings.env`, feste Version mit `JARVIS_CRUCIBLE_VERSION`. Szenen liegen in
`jarvis/data/crucible/szenen/`. Ohne Grafikkarte rendert Crucible auf der CPU (langsamer, geht aber).

## Spiele und Blender (aus einem Satz)

„Bau mir ein Spiel, in dem ein Fuchs auf einer Insel Kristalle sammelt“: Jarvis schreibt das Spiel, spielt es im Browser auf
dem Server selbst zur Probe, bessert Fehler nach, schaut sich das Bild an und schickt eine Push, wenn es fertig ist. Es läuft
im Browser am PC (Tastatur, Maus, Gamepad) und am Handy (Knöpfe auf dem Bildschirm). Fenster **Spiele** in der Gruppe **Kreativ**.

Jarvis wählt die Technik selbst und lädt je Spiel nur, was es braucht:

| Baustein | Wofür |
| --- | --- |
| [three.js](https://github.com/mrdoob/three.js) | 3D-Bild |
| [Rapier](https://github.com/dimforge/rapier) | Physik: Autos, Kisten, Springen, Stoßen |
| [three-geospatial](https://github.com/takram-design-engineering/three-geospatial) | echter Himmel und Wolken je Uhrzeit |
| [three.quarks](https://github.com/Alchemist0823/three.quarks) | Feuer, Rauch, Explosionen |
| [postprocessing](https://github.com/pmndrs/postprocessing) | Kino-Look |
| [howler.js](https://github.com/goldfire/howler.js) | Ton |
| [MCP for Blender](https://github.com/ahujasid/mcp-for-blender) | 3D-Modelle aus einem Satz |

- **Spielen, ändern:** „Starte das Spiel“, „Zeig mir meine Spiele“, „Ändere das Spiel: mehr Gegner und Nacht“. Jede Änderung
  ist eine neue Version, zurück geht immer. Misslingt eine Änderung, bleibt das Spiel, wie es war.
- **Einfach darüber reden:** „Wie weit ist das Spiel?“, „Der Held soll schneller laufen“, „Es ruckelt“, „Mach das rückgängig“,
  „Stopp das Spiel“. Wünsche während des Baus kommen direkt danach dran. Nach einem Neustart baut Jarvis von selbst weiter.
- **Klassiker** wie Snake, Tetris, Memory, Quiz oder Schach werden eine eigene Seite im Browser (Fenster Programmieren).
- **Klappt ein neues Spiel gar nicht,** liegt dort die passende von sechs Vorlagen und Jarvis sagt das auch so.
- **Fehler beim Spielen:** Im Fenster erscheint „Reparieren lassen“.
- **Grafik:** automatisch, hoch, mittel oder niedrig. Jarvis senkt sie selbst, wenn das Gerät zu langsam ist.
- **Sicher:** Spiele laufen abgeschottet, ohne Zugriff auf Jarvis, Anmeldung oder Internet.
- **Programmieren:** Bei 3D, Browser-Spielen, Effekten oder Ton kennt die Programmier-KI dieselben, zueinander passenden Pakete.

**Blender** ist groß (450 MB laden, 1,1 GB auf der Platte) und kommt deshalb nur auf deinen Wunsch: „Installiere Blender“ oder
der Knopf im Fenster **Spiele → Blender-Modelle**. Danach: „Modelliere mir einen sitzenden Fuchs“, „… zum Drucken“ (landet im
3D-Designer). Braucht ein Spiel ein echtes Modell, baut Jarvis es von selbst mit. Blender läuft ohne Schlüssel und ohne Netz,
nach 10 Minuten ohne Arbeit beendet es sich. Geht nur auf Servern mit x86_64-Prozessor.

**Installation:** Der Baukasten (25 MB) kommt mit dem Update nach `jarvis/spiele/`, aus mit `JARVIS_SPIELE=0` in
`data/settings.env`. Spiele liegen in `jarvis/data/spiele/`, Modelle in `jarvis/data/blender/`. Neue Versionen holt der Knopf unter
**Updates**: Jarvis probiert sie vorher aus, „Zurück“ holt die geprüften wieder.

## Programm-Steuerung (CLI-Anything)

[CLI-Anything](https://github.com/HKUDS/CLI-Anything) (Apache 2.0) macht richtige Programme per Befehl steuerbar: LibreOffice, GIMP,
Blender, Inkscape, Audacity, Kdenlive, Calibre, FreeCAD, OBS und rund 100 weitere. Jarvis nutzt das von selbst, auf dem Server und am PC.
Fenster **Programm-Steuerung** in der Gruppe **KI & Stimme**, alles geht auch per Sprache ohne Fenster.

- **Aufgabe geben:** „Mach aus der letzten Datei ein PDF“, „Nutze Inkscape, um aus dem Logo ein PNG zu machen“. Jarvis wählt das Programm,
  liest dessen Anleitung, arbeitet Schritt für Schritt (als Gedanke), prüft das Ergebnis und meldet sich. Was geklappt hat, merkt er sich.
- **Dateien:** Namen aus Jarvis' Dokumenten oder vom PC. Jarvis arbeitet an einer Kopie. Ergebnisse stehen im Fenster zum Herunterladen, vom PC
  zusätzlich unter `Downloads/Jarvis`.
- **Rückfragen:** Jede neue Steuerung und jedes fehlende Programm installiert Jarvis erst nach deinem Ja, danach läuft es von selbst. Skripte
  ausführen sowie Löschen oder Versenden in Diensten fragt jedes Mal.
- **Katalog:** „offiziell“ kommt aus dem CLI-Anything-Projekt, „Community“ ist fremder Code. Einträge, die ein Skript aus dem Netz starten
  würden, installiert Jarvis nicht.
- **Per Sprache:** „Installiere die Steuerung für GIMP“, „Entferne die Steuerung für GIMP“, „Welche Programme kannst du steuern?“,
  „Bau eine Steuerung für <Programm> aus https://github.com/…“ (macht die Programmier-KI nach der CLI-Anything-Methode).
- **Schlüssel:** Braucht eine Steuerung einen Zugang, trägst du ihn unter **Installiert** ein. Er bleibt auf dem Server, die KI sieht ihn nicht.
  Am PC gelten die Umgebungsvariablen von Windows.

Programme auf dem Server installiert Jarvis über den Root-Server-Zugang; läuft Jarvis in einem AMP-Container, geht das nur am PC (winget).
Alles liegt in `jarvis/data/clianything/`, jede Steuerung in einer eigenen Umgebung ohne Jarvis' Zugangsdaten.

## Programme lernen (am Windows-PC)

Jarvis bedient auch Programme, für die es keine Anbindung gibt: Er liest Knöpfe, Menüs und Felder über die Windows-Bedienungshilfen und klickt
und tippt wie du. Fenster **Programme lernen** in der Gruppe **KI & Stimme**.

- **Machen lassen:** „Trag in <Programm> den Kunden Müller ein“. Jarvis arbeitet im Hintergrund: Deine Maus bewegt sich nicht, dein Fenster bleibt vorn.
  Nur was ein Programm so nicht zulässt (z. B. Kürzel wie Strg+S), macht er kurz vorn, sobald du gerade nichts tippst. Was geklappt hat, merkt er sich.
  Er nimmt diesen Weg von selbst, wenn es für eine Aufgabe kein eigenes Werkzeug gibt.
- **Stoppen:** zweimal kurz hintereinander **Esc**.
- **Sprechen per Taste:** **Strg+Leertaste**, egal welches Programm vorn ist (Jarvis muss offen sein). Ändern oder ausschalten: Fenster **Programme lernen**
  → **Einstellungen am PC** oder „Stell das Tastenkürzel auf Strg+Alt+J“. In Vollbild-Spielen ist das Kürzel frei.
- **Sofort-Befehle (ohne KI):** „Scroll runter“, „Nächster Tab“, „Schließ den Tab“, „Drück Strg+S“, „Klick auf Speichern“, „Schreib hier rein: …“. Vom Handy mit
  „am PC“ dazu.
- **Zeig mir, wo:** „Zeig mir, wie ich in Excel ein Diagramm einfüge“ oder „Zeig mir hier, wo ich die Schrift ändere“. Ein Zeiger führt dich Schritt für
  Schritt, klicken tust du selbst.
- **Vormachen:** „Ich zeige dir, wie ich eine Rechnung ablege“, am PC vormachen, dann „Fertig gezeigt“. Danach genügt die Aufgabe in deinen Worten.
- **Im Hintergrund lernen (erst ausgeschaltet):** Schalter **Lernen aus / Lernt mit** oben in der Kopfzeile am PC, oder „Schalte das Hintergrund-Lernen
  an“. Was sich mindestens dreimal wiederholt, wird ein Ablauf. Jedes Programm wird für sich betrachtet, dazu Programme, zwischen denen du
  kopierst und einfügst, und die ganze Reihenfolge. Wechselst du zwischendurch woanders hin, stört das nicht.
- **Rückfragen:** Löschen, Senden, Kaufen, Installieren, Drucken und Ähnliches macht Jarvis nur nach deinem Ja, im Chat oder mit dem Ja/Nein, das am PC
  auf dem Bildschirm erscheint. In der Kasse eines Ladens darf er ausfüllen, der Kaufknopf fragt jedes Mal, Kartendaten gibst du selbst ein.
- **Nie gelernt, nie bedient:** Passwortfelder, Bank, Passwort-Manager, privates Surfen und deine eigene Sperrliste („Lerne nichts in
  Outlook“). Kassen- und Bezahlseiten werden nie mitgelernt. Beim Zuschauen nie gemerkt: was du tippst, Fenstertitel, Inhalte von Listen und Links. Nur beim Vormachen merkt er sich auch Feldinhalte.
- **Wo es liegt:** Die Aufzeichnung bleibt 14 Tage auf dem PC (`programme/ereignisse.jsonl` im Datenordner), fertige Abläufe liegen auf deinem Jarvis-Server.
  „Alles Beobachtete löschen“ löscht wirklich. Beim Bedienen bekommt die KI, die du eingestellt hast, den Text des Fensters zu sehen. Malt ein
  Programm seine Knöpfe selbst, bekommt sie ein Bild von genau diesem Fenster, nie vom ganzen Bildschirm.

**Geht nicht:** Spiele und andere Vollbild-Programme, Fenster mit Admin-Rechten, Mac und Linux.

Vorbild für Hintergrund-Bedienung, Zeiger, Tastenkürzel und Zeigen ist [Freefall](https://github.com/walidboulanouar/freefall) (MIT). Freefall selbst wird
nicht installiert: Es ist für den Mac gemacht, die Windows-Fassung ist nur eine Vorschau für die Eingabeaufforderung. Der Code in Jarvis ist eigener.

## Android-Handy (Simulation auf dem Server)

Ein eigenes Android-Handy, das als Docker-Container ([Redroid](https://github.com/remote-android/redroid-doc)) auf dem Server läuft.
Du installierst dort Apps, und Jarvis liest Infos aus den Apps (Paketstatus, Warnungen, Kontostände …) und ihre Benachrichtigungen.
Läuft rund um die Uhr, braucht kein KVM und keinen PC.

**Einrichten (einmalig, braucht root):**
1. In AMP einmal **Update** klicken (lädt ADB, das Steuer-Werkzeug für Android). Die Jarvis-Instanz muss danach **laufen**.
2. Am Server als root anmelden (SSH oder Konsole des Hosters) und diesen Befehl ausführen:
   ```
   curl -fsSL https://raw.githubusercontent.com/Kirakodo/Jarvis_AMP/main/server/android/redroid-setup.sh | bash
   ```
   Das Skript lädt das Kernel-Modul *binder* (bleibt nach Neustart) und richtet den Umschalter ein. **Standard ist kein Handy:**
   Du legst im HUD unter *Geräte* bis zu 5 an (oder „Lege ein Android-Handy an“), jedes lässt sich ganz löschen, auch das erste.
   ADB ist nur intern erreichbar, nicht aus dem Internet. Apps und Daten liegen in `/var/lib/jarvis-android*` und bleiben bei AMP-Neustarts und Updates erhalten.
3. Eine Minute warten. Im HUD: **Funktionen → Android**. Der Reiter **Server** zeigt Schritt für Schritt, was fertig ist, und prüft selbst nach.

Das Skript richtet auch den **Umschalter** ein (kleiner Systemdienst `jarvis-android-ctl`). Damit kann das HUD später die
Android-Version und die Bildschirmgröße umstellen, ohne dass du wieder root brauchst. Wer das Skript vor dieser Version
ausgeführt hat: einmal **Update** in AMP klicken und den Befehl aus Schritt 2 noch einmal ausführen (Apps und Daten bleiben).

**Mehrere Handys (bis 5):** Oben im Fenster wählst du das Handy, unter *Geräte* legst du neue an (eigene Android-Version,
eigener Name), schaltest sie aus und ein, setzt sie zurück oder löschst sie. Jedes Handy hat eigene Apps, Daten, Bildschirm und Tests.
**Zurücksetzen** löscht alle Apps, Daten, Einstellungen und Testberichte genau dieses Handys (alle Versionen) und startet es frisch, die anderen
bleiben unverändert. Jedes Handy braucht etwa 1,5–2 GB Arbeitsspeicher. Für weitere Handys das Einrichtungs-Skript einmal neu ausführen
(es legt je Handy eigene binder-Geräte an; laufende Handys starten dabei einmal neu).

**Läuft mit AMP mit:** Die Handys starten, wenn die AMP-Instanz startet, und werden beendet, wenn sie stoppt oder abstürzt bzw. gekillt wird
(Jarvis meldet sich alle 20 s beim Server; fehlt die Meldung 90 s, gehen die Handys aus). Nach einem AMP-Update lädt der Server neue
Android-Images und legt die Handys damit neu an (Apps und Daten bleiben). Ein Handy, das du im HUD von Hand ausschaltest, bleibt aus,
bis du es wieder einschaltest. Eingerichtet vom Einrichtungs-Skript (systemd-Timer `jarvis-android-follow`, alle 30 s).

**Fenster „Android“** (Funktionen → Android, oder „Zeig mir das Android-Handy“):
- *Bildschirm*: wie ein echter Bildschirm. Live-Video (bis 30 Bilder/s, über scrcpy), Finger = Maus: klicken, halten, ziehen und wischen
  gehen direkt. Mausrad = scrollen, Rechtsklick = zurück. Ins Bild klicken und mit der PC-Tastatur schreiben (auch Strg+V).
  Knöpfe für Vollbild, Mitteilungen, Schnelleinstellungen und Drehen. Ist die Leitung langsam: „Fotos statt Video“.
  **Großer Bildschirm** (ab scrcpy 4): Android öffnet daneben einen eigenen Bildschirm im Querformat wie bei einem Tablet, Apps aus dem Fenster
  starten dann dort. „Handy-Bild“ schaltet zurück.
- *Tests*: **Langzeittests**. Ein Test ist eine Liste von Schritten, eine Zeile je Schritt:
  `öffne Einstellungen`, `warte 3`, `tippe WLAN`, `tippe 360 640`, `lang 360 640`, `wische hoch`, `schreibe Hallo`, `taste zurück`,
  `prüfe Netzwerk`, `prüfe nicht Fehler`, `foto`, `schließe Einstellungen`, `schließe alle`, `zufall Einstellungen 50`.
  Dazu Runden oder Minuten (z. B. 8 Stunden), Pause und was bei Fehlern passiert. Jarvis zählt Runden, Fehler und App-Abstürze
  (aus dem Android-Absturzprotokoll) und legt einen Bericht mit Fotos an. Bei jeder App gibt es unter *Apps* einen Knopf „Test“.
- *Geräte*: bis zu 5 Handys anlegen, ein-/ausschalten, umbenennen, zurücksetzen. **Android-Version** (8.1, 9, 10 bis 16; ab 12 auch „nur 64-Bit“, schlanker) und **Bildschirm** (Handy, Handy HD, Handy lang, Tablet, Tablet quer oder eigene Größe)
  umstellen. Jede Version hat eigene Apps und Daten, beim Zurückwechseln ist alles wieder da. Umstellen dauert 1 bis 5 Minuten.
  **Google Play Store** je Handy als Option (Standard aus, Android 12 bis 15): Haken „Google Play Store“ und *Umstellen*, oder beim Anlegen „mit Google Play“.
  Jarvis baut dafür einmal je Version ein Abbild mit [MindTheGapps](https://github.com/s1204IT/MindTheGappsBuilder) (ca. 200 MB, erster Start 3 bis 8 Minuten).
  Daten mit und ohne Google Play sind getrennt. Danach einmal einrichten:
  1. Android-ID kopieren (steht im Fenster unter *Geräte*, oder „Welche Android-ID hat das Android-Handy?“).
  2. [google.com/android/uncertified](https://www.google.com/android/uncertified/) öffnen, mit dem Google-Konto anmelden, ID einfügen, *Registrieren*.
  3. 5 bis 10 Minuten warten, dann im Handy den Play Store öffnen und anmelden.
  Das Handy ist nicht von Google zertifiziert: Manche Apps (Banking, Netflix, Spiele mit Schutz) starten trotzdem nicht.
  Braucht das Einrichtungs-Skript ab dieser Version (Reiter *Server*, einmal neu als root ausführen).
- *Apps*: aus F-Droid installieren (Name oder Paket), **Aurora Store** (Play-Store-Apps ohne Google-Konto), eigene APK hochladen. Öffnen, fragen, umbenennen, entfernen.
- *Mitteilungen*: Benachrichtigungen aller Apps.
- *Server*: Einrichtungs-Assistent mit Schritten (prüft selbst nach), Verbindung, ADB-Adressen (Standard `jarvis-android:5555, 127.0.0.1:5555, 172.17.0.1:5555`).

**Per Sprache, ohne Fenster:**
- „Frag die App DHL, wann mein Paket kommt“, „Was zeigt NINA?“
- „Öffne Paket auf dem Android-Handy“
- „Welche Apps sind auf dem Android-Handy?“
- „Gibt es Benachrichtigungen auf dem Android-Handy?“
- „Installiere NINA auf dem Android-Handy“
- „Starte einen Zufallstest mit Einstellungen für 2 Stunden“, „Starte den Android-Test Beispiel“
- „Wie läuft der Android-Test?“, „Stopp den Android-Test“
- „Stell das Android-Handy auf Android 14“, „Stell das Android-Handy auf Android 15 64 Bit um“
- „Erstelle ein neues Android-Handy mit Android 14“, „Welche Android-Handys gibt es?“, „Wechsle zu Handy 2“
- „Öffne DHL auf Handy 2“, „Starte einen Zufallstest mit DHL auf Handy 3“, „Schalte Handy 3 aus“
- „Setze Handy 2 endgültig zurück“, „Lösche Android-Handy 3 endgültig“
- „Schalte Google Play auf Handy 2 ein“, „Mach den Play Store auf dem Android-Handy aus“, „Welche Android-ID hat Handy 2?“,
  „Erstelle ein neues Android-Handy mit Google Play“

Jarvis öffnet die App, liest den Text der Oberfläche und macht ein Bildschirmfoto, die KI (Bild-Modell oder externe KI) beantwortet die Frage.
Im Gespräch kann Jarvis das Handy auch selbst bedienen (Werkzeuge „android_…“, Gruppe Android-Handy unter Werkzeuge → Freigaben).

**Grenzen:** Google Play nur als Option ab Android 12 und nur mit Registrierung (sonst Aurora Store). Auf einem x86-Server laufen Apps nicht, die nur für ARM-Handys gebaut sind.
Apps mit strenger Sicherheitsprüfung (manche Banking-Apps) verweigern evtl. den Start in einer Simulation. Text-Eingabe kennt keine Umlaute (ä → ae).

## Windows-PCs (Simulation auf dem Server)

Bis zu **5 Windows-PCs** als Docker-Container ([dockur/windows](https://github.com/dockur/windows), QEMU mit KVM) auf dem Server.
Lizenz: offizielle **Microsoft-Testversionen** (Windows 11/10 Enterprise und LTSC, 8.1 Enterprise 90 Tage, Server 2025/2022/2019/2016/2012 R2
180 Tage), danach den PC zurücksetzen. Frei: **ReactOS** (Windows-Nachbau, nur Bildschirm).
Mit **eigenem Lizenzschlüssel** (in Windows unter Aktivierung eingeben): Windows 11/10 Pro, Tiny11, Tiny10 sowie die alten Windows 7, Vista,
XP, 2000, Server 2008 R2 und 2003 (alte Versionen nur Bildschirm, ohne Jarvis-Agent). Per Sprache: „Stell den Windows-PC auf Windows 7 um“. Windows lädt jeder PC beim ersten Start selbst von Microsoft (5 bis 8 GB) und installiert sich (20 bis 40 Minuten).

**Voraussetzung:** Der Server braucht KVM (`/dev/kvm`). Pro PC grob 4 GB RAM, 2 Kerne, 64 GB Platte (frei einstellbar, ab 1 GB RAM / 16 GB Platte).
Im HUD unter **Windows → Server** steht, ob es passt und wie viele PCs noch Platz haben.

**Einrichten (einmalig, als root per SSH):**

1. In AMP einmal **Update** klicken (bringt das Fenster „Windows“). Die Jarvis-Instanz muss danach **laufen**.
2. Als root ausführen:
   ```
   curl -fsSL https://raw.githubusercontent.com/Kirakodo/Jarvis_AMP/main/server/windows/windows-setup.sh | bash
   ```
   Das Skript prüft KVM, installiert den **Umschalter** `jarvis-windows-ctl` (Jarvis legt nur Aufträge ab, root prüft und führt aus)
   und lädt den Jarvis-Agenten für Windows. Bildschirm (VNC) und Agent sind nur intern erreichbar, nicht aus dem Internet.
   Daten liegen in `/var/lib/jarvis-windows/pc1` … `pc5`.
3. Im HUD: **Funktionen → Windows → Ersten PC anlegen** (oder „Lege einen neuen Windows-PC mit Windows 11 an“).

**Läuft Jarvis in AMP im Container?** (AMP-Einstellung „Container verwenden“.) Dann sieht Jarvis die Ordner des Servers nicht.
Beide Skripte finden darum den laufenden Jarvis-Prozess und legen den Auftragsordner in die Jarvis-Daten (`data/ctl/windows`
bzw. `data/ctl/android`), auf dem Server über `docker inspect` umgerechnet. Deshalb muss Jarvis beim Ausführen laufen.
Ältere Einrichtungen (`/var/lib/jarvis-*-ctl`) übernimmt das Skript beim erneuten Ausführen.

**Mit AMP starten und stoppen:** Jarvis schreibt alle 20 s einen Herzschlag. Ein Timer (root, alle 30 s) startet die PCs, solange
die AMP-Instanz läuft, und fährt sie herunter, wenn sie gestoppt oder gekillt wurde (nach höchstens 2 Minuten).
Nach einem AMP-**Update** holt er das neue Container-Abbild und den neuen Agenten. Von Hand ausgeschaltete PCs bleiben aus.

**Fenster „Windows“** (Funktionen → Windows, oder „Zeig mir den Windows-PC 2“):
- *Bildschirm*: Live-Bild, Maus (links/rechts), Mausrad, Tastatur direkt (echte Tastencodes, deutsche Tastatur passt),
  Strg+V fügt die Zwischenablage ein, Knöpfe für Strg+Alt+Entf, Start, Alt+Tab, Alt+F4, Vollbild. Offene Fenster, Jarvis fragen.
- *Apps*: Suchen und installieren (winget, bei LTSC/Server Chocolatey), eigene .msi/.exe hochladen, Startmenü, installierte Programme entfernen.
- *Tests*: Langzeittests je PC mit Schritten wie `öffne Editor`, `klicke Speichern`, `schreibe Hallo`, `taste alt+f4`, `prüfe Gespeichert`,
  `befehl Get-Date`, `foto`. Jarvis zählt Runden, Fehler und Abstürze (Windows-Ereignisprotokoll) und hebt Fotos auf.
- *Geräte*: Liste aller PCs (anzeigen, ein/aus, zurücksetzen, löschen), Status, Testzeit übrig, Ein/Aus/Neustart, Name, Windows-Version (jede Version hat eigene Platte), RAM, Kerne, Platte, Auflösung, Sprache.
  **Zurücksetzen löscht alles von diesem PC** (alle Versionen, geteilter Ordner) und installiert neu.

**Per Sprache (ohne Fenster):**
- „Welche Programme sind auf dem Windows-PC 2?“, „Öffne Firefox auf dem Windows-PC“, „Schließe Editor auf dem Windows-PC“
- „Installiere VLC auf dem Windows-PC 1“, „Was zeigt der Windows-PC?“
- „Lege einen neuen Windows-PC mit Windows 10 und 8 GB RAM an“, „Wie viele Windows-PCs gibt es?“
- „Starte/Stoppe Windows-PC 2“, „Stell Windows-PC 1 auf Windows 10 LTSC um“, „Gib Windows-PC 1 12 GB RAM“
- „Starte den Test Beispiel: Editor auf dem Windows-PC 1“, „Wie läuft der Windows-Test?“, „Stoppe den Windows-Test“

Im Gespräch kann Jarvis die PCs auch selbst bedienen (Werkzeuge „windows_…“, Gruppe Windows-PCs unter Werkzeuge → Freigaben).

## Linux-PCs (Simulation auf dem Server)

Bis zu **5 Linux-PCs** als Docker-Container ([qemux/qemu](https://github.com/qemus/qemu), QEMU mit KVM), genau wie die Windows-PCs.
Versionen (offizielle Cloud-Abbilder, unter 1 GB, Prüfsumme wird geprüft): **Ubuntu 26.04 / 24.04 / 22.04**, **Debian 13 / 12**,
**Fedora** (neueste), **Rocky Linux 10 / 9**, **AlmaLinux 10 / 9**, **CentOS Stream 10**, **openSUSE Tumbleweed**, **Arch Linux**.
Den Desktop richtet `server/linux/desktop-setup.sh` passend zur Familie ein (apt, dnf, zypper, pacman).
Freie Software, keine Lizenzgrenzen. Beim ersten Start richtet sich jeder PC selbst ein (cloud-init, 10 bis 20 Minuten):
Xfce-Desktop mit automatischer Anmeldung (Benutzer `jarvis`, sudo ohne Passwort), deutsche Sprache und Tastatur, Jarvis-Agent.
macOS und iOS gibt es nicht: macOS darf laut Apple-Lizenz nur auf Apple-Hardware laufen, iOS lässt sich auf Linux-Servern nicht simulieren.

**Voraussetzung:** KVM wie bei Windows. Pro PC grob 2 bis 4 GB RAM, 1 bis 2 Kerne, 16 bis 32 GB Platte (frei einstellbar).

**Einrichten (einmalig, als root per SSH):** In AMP **Update** klicken, Jarvis muss **laufen**, dann:
```
curl -fsSL https://raw.githubusercontent.com/Kirakodo/Jarvis_AMP/main/server/linux/linux-setup.sh | bash
```
Das Skript installiert den Umschalter `jarvis-linux-ctl` (Auftragsordner `data/ctl/linux`) und den Timer `jarvis-linux-follow`.
Daten liegen in `/var/lib/jarvis-linux/pc1` … `pc5`, die Abbilder in `/var/lib/jarvis-linux/images`. Standardmäßig gibt es **keinen** PC.
Angelegte PCs bleiben über AMP-Neustarts erhalten, starten/stoppen mit AMP und werden beim AMP-Update aktualisiert (wie Windows).
Bildschirm (VNC), Agent und SSH sind nur intern erreichbar. Geteilter Ordner: im PC unter `/mnt/shared`.

**Fenster „Linux“** (Funktionen → Linux, oder „Zeig mir den Linux-PC 2“), gleiche Reiter wie Windows:
- *Bildschirm*: Live-Bild, Maus, Tastatur, Knöpfe für Menü, Alt+Tab, Alt+F4, Desktop, Terminal, Vollbild. Offene Fenster, Jarvis fragen.
- *Apps*: Suchen und installieren über die Paketquellen (apt, dnf, zypper, pacman), eigene .deb/.rpm/AppImage hochladen, Anwendungsmenü, installierte Pakete entfernen.
- *Tests*: Langzeittests wie bei Windows (`befehl` = Bash). Abstürze aus dem Systemprotokoll (segfault, core dumped).
- *Geräte*: alle PCs, Version (eigene Platte je Version), RAM, Kerne, Platte, Auflösung, Sprache. **Zurücksetzen löscht alles von diesem PC.**
- *Server*: Einrichtungs-Assistent und Machbarkeit.

**Per Sprache (ohne Fenster):** „Lege einen neuen Linux-PC mit Debian an“, „Lege einen neuen Fedora-PC an“, „Stelle den Linux-PC auf Rocky Linux 9 um“, „Welche Linux-PCs gibt es?“, „Installiere VLC auf dem Linux-PC“,
„Öffne Terminal auf dem Linux-PC 2“, „Was zeigt der Linux-PC?“, „Stelle den Linux-PC 1 auf Ubuntu 22 um“, „Stoppe Linux-PC 2“,
„Wie läuft der Linux-Test?“. Werkzeuge „linux_…“ (Gruppe Linux-PCs).

## Werkzeuge, Routinen und PC-Steuerung

Jarvis erkennt im Gespräch, was du willst (Frage, Befehl, Recherche, Planung, Gerät), und benutzt dafür selbst seine
**Werkzeuge**: Kalender, Gedächtnis, Websuche, Home Assistant, Timer, Notizen, Routinen, PC und eigene MCP-Server.
Auch mehrere nacheinander, er prüft jedes Ergebnis und merkt sich Wichtiges. Einstellungen: **Funktionen → KI & Stimme → KI-Werkzeuge**
(am Handy unter **Mehr → Anpassen**).

- **Werkzeuge in Bereichen:** Die KI bekommt bei jeder Frage die Kern-Werkzeuge ganz und die großen Familien (AMP, Mail,
  Android, Kameras, Sims …) nur als eine Zeile. Passt die Frage zu einem Bereich, kommt er ganz mit, sonst lädt die KI ihn
  bei Bedarf nach (`werkzeuge_bereich`). Spart rund zwei Drittel des Prompts: schneller und günstiger. Abschalten:
  Einstellungen → KI → Für Fortgeschrittene → **Nur passende Werkzeuge mitschicken**.

- **Antwort kommt sofort:** Die externe KI wird gestreamt. Der Text erscheint Wort für Wort, und Jarvis spricht schon ab dem ersten Satz.
- **Tonfall:** passt sich an (Technik sachlich, Smalltalk locker, Sorgen ruhig, spät abends leise). Fest einstellbar unter Werkzeuge → Allgemein.
- **Lange Gespräche:** Ältere Nachrichten fasst Jarvis im Hintergrund zusammen und behält so den Faden. „Fasse unser Gespräch zusammen“ geht jederzeit.

**Sicherheit (Ausführungsdienst):** Jeder Werkzeugaufruf, egal ob aus dem Gespräch, einer Routine, einem Sprachbefehl oder von
einem MCP-Server, geht durch eine Prüfstelle. Sie prüft Werkzeug und Angaben, die Freigabe und ein Tempolimit und schreibt alles
ins **Protokoll** (Werkzeuge → Protokoll, 30 Tage). Freigabe je Werkzeug unter **Werkzeuge → Freigaben**: Standard = Lesen und
Unkritisches sofort, Kritisches (Programm schließen, Skript, Dienst neu starten, löschende MCP-Werkzeuge) erst nach „Ja“.
Jedes Werkzeug kann auf Sofort, Nachfragen oder Gesperrt gestellt werden.

**PC steuern** (das HUD muss am PC offen sein, geht auch vom Handy aus):

| Sag | Was passiert |
| --- | --- |
| „Starte Spotify“, „Öffne Word“ | Programm aus dem Startmenü starten |
| „Schließ Spotify“ | Programm schließen (mit Rückfrage) |
| „Öffne den Ordner Downloads“, „Öffne Steuer 2025.pdf“ | Datei oder Ordner suchen (Desktop, Dokumente, Downloads, Bilder, Musik, Videos, OneDrive) und öffnen |
| „Spiel Queen“, „Spiel Jazz auf YouTube“, „Pause“, „Nächstes Lied“, „Lauter“, „Lautstärke 30 Prozent“ | Musik und Medien |
| „Spiel Thunderstruck im FXChainPlayer“ | Lied von YouTube im FXChainPlayer (mit deinem EQ/Effekten) |
| „Was ist auf meinem Bildschirm?“, „Fasse meinen Bildschirm zusammen“ | Bildschirmfoto, die Bild-KI beschreibt und fasst zusammen |
| „Führe das Skript Backup aus“ | eigenes Skript (mit Rückfrage) |
| „Starte den Weltblick neu“, „Starte Jarvis neu“ | Dienst neu starten (mit Rückfrage) |
| „Sperr den PC“, „Wie geht es dem PC?“ | PC sperren, CPU/RAM/Akku |

Eigene Skripte (.ps1, .bat, .cmd, .py) kommen am PC in den Ordner `.openjarvis\skripte` im Benutzerordner. Programme, die Jarvis
nicht findet, trägst du in `.openjarvis\pc-apps.json` ein, z. B. `{"Mein Spiel": "D:\\Spiele\\spiel.exe"}`.
Spotify öffnet die Suche (ein Tipp spielt ab), YouTube spielt den ersten Treffer direkt.

**Spotify verbinden:** Unter **Einstellungen → Zugangsdaten → Spotify** trägst du die Client-ID deiner eigenen Spotify-App ein
(Anleitung steht dort, Redirect-URI `http://127.0.0.1:53682/callback`) und klickst „Mit Spotify verbinden…“. Danach spielt Jarvis
direkt ab: „Spiel Thunderstruck auf Spotify“, „Spiel die Playlist Chill“, „Spiel meine Lieblingssongs“, „Spiel Musik von Queen auf
dem Handy“, „Was läuft gerade?“, „Pause“, „Nächstes Lied“. Das geht auch ohne PC (auf jedem Spotify-Gerät). Ist keins an, öffnet Jarvis
Spotify am PC. Spotify verlangt dafür ein **Premium-Konto**.

**Filme & Serien (Netflix, Disney+, Prime Video, Crunchyroll):** Unter **Einstellungen → Zugangsdaten → Filme & Serien**
trägst du einen kostenlosen TMDB-Schlüssel ein (sagt Jarvis, wo ein Titel in Deutschland im Abo oder gratis läuft) und deine Abos.
Optional verbindest du Trakt (Geräte-Code wie bei OneDrive) für Verlauf, Merkliste, Bewertungen und Empfehlungen, oder liest den
Netflix-Verlauf als CSV ein. Sagen: „Was soll ich heute schauen?“, „Starte den Film Dune“, „Starte One Piece auf Crunchyroll“,
„Wo läuft Arcane?“, „Merk dir die Serie Shogun“, „Ich habe den Film Oppenheimer gesehen, war super“. Die Dienste erlauben keinen
Start von außen: Jarvis öffnet den Titel in der Suche des Dienstes (am PC im Browser, sonst als Link, am Handy öffnet er die App).
Alles Gesehene, Gemerkte und die Lieblingsgenres kommen ins Gehirn.

**FXChainPlayer:** Ist [FXChainPlayer](https://github.com/akustikrausch/FXChainPlayer-Releases) am PC installiert, stellst du
im HUD unter **Werkzeuge → Einstellungen → Musik am PC über** „YouTube im FXChainPlayer“ ein. Dann holt Jarvis bei „Spiel …“
(und bei „… auf YouTube“) nur den Ton des ersten YouTube-Treffers (yt-dlp, wird beim ersten Mal selbst installiert, Zwischenspeicher
`.openjarvis\musik-cache`, höchstens 40 Lieder/800 MB) und öffnet ihn im FXChainPlayer. Klang, EQ, Effekte und Lautheit stellst du
im Player ein, die Download-Qualität unter **Qualität im FXChainPlayer** (Beste, Gut, Sparsam). „… auf Spotify“ bleibt in Spotify:
Spotify kann nicht durch den Player laufen (Kopierschutz). Findet Jarvis den Player nicht, trag ihn in `.openjarvis\pc-apps.json`
ein (`{"FXChainPlayer": "C:\\Pfad\\FXChainPlayer.exe"}`); bis dahin läuft das Lied im Browser.

**Routinen:** Ein Satz löst mehrere Aktionen aus. Vorhanden: „Guten Morgen“ (Briefing) und „Gute Nacht“ (Termine morgen).
„Erstelle eine Routine Feierabend: Licht im Wohnzimmer aus, Spiele Jazz, Wetter“, „Füge zur Routine Guten Morgen hinzu:
Kaffeemaschine an“, „Welche Routinen habe ich?“, „Lösche die Routine Feierabend“. Bearbeiten unter Werkzeuge → Routinen.

**Wer spricht:** „Ich bin Anna“ oder „Hier spricht Sven“. Mit „Lerne meine Stimme, ich bin Anna“ sprichst du 5 kurze Sätze,
danach erkennt Jarvis dich an der Stimme (einfache Erkennung für den Haushalt, kein Schutz: Kritisches fragt er trotzdem nach).
Vorlieben je Person: „Merk dir, ich trinke am liebsten Tee“, „Was mag ich?“. Bearbeiten unter Werkzeuge → Personen.

**MCP-Server:** Unter Werkzeuge → MCP Adresse (Streamable HTTP) und optional Token eintragen. Ihre Werkzeuge stehen Jarvis
danach im Gespräch zur Verfügung und erscheinen unter Freigaben.

## Jarvis als Agent (planen, selbst prüfen, aus Fehlern lernen, Ziele)

Jarvis arbeitet wie ein Agent: Er zerlegt Aufträge, nutzt Werkzeuge, prüft sein Ergebnis und lernt dazu. Alles per Sprache.

- **Planen:** Bei mehrteiligen Aufträgen („Wie wird das Wetter morgen und dann trag mir einen Termin um 9 ein“) macht er erst
  einen kurzen Plan und arbeitet ihn Schritt für Schritt ab.
- **Selbstprüfung:** Vor der Antwort prüft er, ob wirklich alles erledigt ist. Fehlt etwas, macht er gezielt weiter
  (höchstens zwei Extra-Runden). Bei einfachen Aufträgen ohne Fehler entfällt die Prüfung (schneller, günstiger).
- **Erfahrungen:** Ging ein Werkzeug schief oder korrigierst du ihn („Nein, ich meinte …“), zieht er eine kurze Lehre daraus.
  Die steht danach in jedem Gespräch im Prompt, kommt bei Fehlern als Tipp und steht im Gehirn (Art „Erfahrung“).
  „Was hast du gelernt?“, „Merk dir als Lehre: …“, „Schalte Erfahrung 2 ab“ (wird nie gelöscht, nur abgeschaltet).
- **Dazulernen:** Sagt Jarvis bei einem Auftrag, dass etwas nicht geht, sieht er einmal selbst in seinen Werkzeugen und im Internet nach
  und macht es dann. Klappt es, merkt er sich den Weg. Geht es wirklich nicht, wird daraus ein Verbesserungsvorschlag
  („Zeig deine Verbesserungen“, gebaut wird erst nach „Vorschlag 1 annehmen“). Sagst du „das hat nicht geklappt“ oder „die Liste ist leer“,
  liest er zuerst selbst nach und zieht eine Lehre daraus.
- **Abläufe:** Werkzeug-Folgen, die geklappt haben, merkt er sich und schlägt sie bei ähnlichen Aufträgen wieder vor.
- **Ziele:** „Behalte im Auge, ob die RTX 5090 unter 1500 € fällt“ oder „Sag mir Bescheid, sobald die neue Version raus ist“.
  Er prüft selbst regelmäßig (Standard stündlich, mindestens alle 10 Minuten, als Gedanke) und meldet sich per Push
  (Push-Art „Ziele“). „Welche Ziele verfolgst du?“, „Ziel 1 aus“, „Prüf Ziel 2 jetzt“. Erreichte Ziele bleiben als Verlauf.
- **Ehrlich und Rückfragen:** Er sagt, wenn er etwas nur vermutet, und fragt nur, wenn eine Angabe fehlt, die kein Werkzeug
  herausfinden kann, dann mit Antwortvorschlägen.
- **Schalter:** „Was kannst du als Agent?“ zeigt alles samt Schaltern. „Selbstprüfung aus“, „Planen an“, „Lernen aus Fehlern aus“,
  „Abläufe aus“, „Ziele aus“. Übersicht für Programme: `GET /j/agent/kern`.

## Programmieren (Jarvis als Programmier-KI)

Jarvis schreibt, erklärt, prüft und repariert Code in deinen Projekten. Die Projekte liegen auf dem Server (`data/code/<name>`).
Alles geht per Sprache; das Fenster **Programmieren** (Gruppe Develop) zeigt Projekte, Aufträge, Änderungen und Einstellungen.

- **Projekt holen:** „Hol das Repo WeatherNow zum Programmieren“ (nur deine eigenen Repos; fremde erst in den Einstellungen erlauben).
  Jarvis erkennt Sprachen, Frameworks, Stil, Tests und liest Projekt-Regeln (CLAUDE.md, AGENTS.md). Das landet auch im Gehirn.
- **Fragen und kleine Änderungen:** „Wo wird die Wetter-API aufgerufen?“, „Erklär mir die Datei app.js“, „Ändere den Timeout auf 30 Sekunden und lass die Tests laufen“.
- **Großer Auftrag (läuft als Gedanke):** „Programmier mir im Projekt Regalblick eine Export-Funktion als CSV mit Test“.
  Jarvis plant die Schritte, sucht, liest und ändert Dateien, testet, macht einen Sicherheits-Blick und meldet sich per Push.
  „Wie weit ist der Programmier-Auftrag?“, „Stopp den Programmier-Auftrag“.
- **Prüfen:** „Mach ein Review meiner Änderungen“, „Prüf die Datei login.php auf Sicherheitslücken“, „Schlag ein Refactoring vor“,
  „Warum kommt dieser Fehler: …“.
- **Nachvollziehen:** „Zeig mir die Änderungen“ (Diff). „Mach die Änderungen rückgängig“ (nichts geht verloren, „hol die Änderungen zurück“).
- **Hochladen:** „Öffne einen Pull Request“ (fragt vorher). Immer eigener Branch `jarvis/…`, nur ins eigene Repo, nie direkt main. Du prüfst und mergst.

**Sicherheit:** Jarvis arbeitet nur im Projektordner, liest keine Geheimnis-Dateien (`.env`, `config.php`, `token.php`, Schlüssel),
`git push` und `git remote` per Befehl sind gesperrt. Tests/Prüfen/Bauen laufen ohne Rückfrage, andere Befehle fragen vorher
(in Aufträgen sind nur Test-, Prüf-, Bau- und Lese-Befehle erlaubt).

**Datenschutz und Kosten:** Einstellung *KI*: „sparsam“ (Standard) programmiert mit dem kostenlosen lokalen Modell und fragt, bevor eine
Bezahl-KI Geld kostet. „nur lokal“ schickt nie Code an externe KIs („Programmieren nur mit lokaler KI“). „automatisch“ richtet sich nach
Einstellungen → KI und kann Geld kosten. *Schritte je Auftrag* begrenzt, wie lange ein Auftrag höchstens arbeitet.

### KI-Team mit Ruflo (möglichst ohne Bezahl-KI)

[Ruflo](https://github.com/ruvnet/ruflo) (MIT, früher claude-flow) verwaltet Teams von KI-Agenten. Es hat keine eigene KI, das Denken macht
das lokale Modell auf dem Server. Große Aufgaben werden dafür klein gemacht:

1. **Architekt** zerlegt den Auftrag in höchstens fünf kleine Pakete.
2. **Entwickler** erledigt sie nacheinander, jedes mit frischem Kopf (lokale Modelle verlieren sonst den Faden).
3. **Tester** lässt die echten Tests des Projekts laufen.
4. **Prüfer** liest alle Änderungen und schickt echte Mängel einmal zurück.

Ruflo führt Team und Aufgaben, schätzt Schwierigkeit und Risiko und macht einfache Umformungen in JavaScript/TypeScript ganz ohne KI.
Das Team arbeitet nacheinander, nicht gleichzeitig: der Server rechnet immer nur eine KI-Antwort auf einmal. Fällt Ruflo aus, laufen Aufträge weiter.

- **Starten:** jeder Programmier-Auftrag nutzt das Team von selbst (Aufwand mittel oder hoch), oder „Starte das KI-Team für …“.
- **Zusehen:** Fenster **Programmieren** → Aufträge: wer arbeitet gerade, welche Pakete sind fertig, wie viele Antworten waren kostenlos. Mit Stopp.
- **Wenn es lokal nicht reicht:** Jarvis fragt. „Ja, nimm die Bezahl-KI“ gilt nur für diesen Auftrag, „nein, lokal weiter“ macht kostenlos weiter.
  In den Einstellungen auch „nie“ oder „erlaubt“. „Programmier nur noch kostenlos“ stellt auf „nie“.
- **Was kann mein Modell?** „Teste das Programmier-Modell“ gibt jedem geladenen Modell vier kleine echte Aufgaben, rechnet das Ergebnis nach und
  misst das Tempo. Das beste programmiert danach. „Womit programmierst du?“ sagt den Stand.
- **Einmal von selbst:** Rund 25 Minuten nach dem Update testet Jarvis die vorhandenen Modelle. Reicht keines, lädt es ein passendes Programmier-Modell,
  wenn Arbeitsspeicher und Platte reichen (aus mit `JARVIS_CODEMODELL_AUTO=0`). Das Ergebnis kommt als Push.
- **Gratis-Internet-KI** (OpenRouter, Standard aus): springt nur ein, wenn das lokale Modell gar nicht antwortet. Der Code verlässt dabei den Server.

**Grenzen:** Lokale Modelle schaffen kleine, klar beschriebene Änderungen gut. Bei großen Umbauten, sehr großen Dateien und kniffligen Fehlern ist eine
Bezahl-KI deutlich besser und schneller. Ohne Grafikkarte dauert ein Auftrag eher Minuten bis Stunden als Sekunden.

**Installation und Sicherheit:** kommt mit dem Update (Schritt 12/12, ca. 350 MB, `jarvis/ruflo`), geprüfte Version mit Prüfsummen (neuere im Fenster **Updates**), ohne Installations-Skripte.
Ruflo öffnet keinen Port, bekommt keine Schlüssel und kann nur die Werkzeuge nutzen, die Jarvis freigibt (keine Befehle, kein Netz, kein GitHub).
Dateien ändert allein Jarvis. Aus mit `JARVIS_RUFLO=0`.

### Fachwissen beim Programmieren (ECC)

[ECC](https://github.com/affaan-m/ECC) (MIT) ist eine große Sammlung von Anleitungen für Programmier-KIs: Skills, Fachprüfer und Regeln je Sprache.
Jarvis nutzt sie von selbst, ohne zusätzliche KI-Anfrage:

- **Entwickler** bekommt zu jedem Auftrag nur das, was zu Sprache, Bibliotheken und Aufgabe passt, stark gekürzt (je nach Modell etwa 1400 bis 4000 Zeichen).
  Mehr kann er sich bei Bedarf selbst holen.
- **Prüfer** arbeitet mit der Prüfliste der passenden Sprache, bei heiklen Änderungen zusätzlich mit der für Sicherheit.
- **Rote Tests oder Bau-Fehler:** einmal je Auftrag kommt die passende Anleitung zur Fehlersuche dazu.
- **Lernen:** Was bei erfolgreichen Aufträgen dabei war, kommt eher wieder. Behobene Mängel aus der Prüfung werden zu Erfahrungen.
- **Normale Gespräche:** nur bei einem klaren Treffer (z. B. VLAN oder Pi-hole einrichten), nie bei Licht, Musik oder Wetter.
- **AgentShield** (vom selben Entwickler) prüft vor und nach jedem Auftrag die KI-Einstellungen im Projekt (z. B. `.claude`, `CLAUDE.md`, `.mcp.json`).
  Kommt dabei etwas Gefährliches neu hinzu, warnt Jarvis und merged nicht von allein.

**Bedienen:** „ECC Status“, „Aktualisiere ECC“, „Schalte ECC aus/ein“, „Prüfe die KI-Einstellungen von …“, oder Fenster **Programmieren** →
Einstellungen → **Fachwissen (ECC)**. Dort geht auch zurück zur vorigen Fassung.

**Sicherheit:** Jarvis übernimmt nur die Texte, keine Skripte, Hooks oder Installer. Die erste Fassung ist fest mit Prüfsumme hinterlegt. Vor einem Update
prüft Jarvis, ob das Paket laut npm aus dem offiziellen Repo stammt und die Prüfsumme stimmt. Dateien mit versteckten Zeichen und Zeilen mit
gefährlichen Befehlen fallen weg. Aus mit `JARVIS_ECC=0` (nicht installieren) oder dem Schalter (nicht benutzen).

**VS Code / JetBrains / Claude Code (MCP):** Server-Adresse `https://<dein-jarvis>/j/code/mcp` (HTTP), Anmeldung wie das HUD
(Basic, Benutzer `jarvis`, dein HUD-Passwort). Beispiel VS Code `.vscode/mcp.json`:

```json
{ "servers": { "jarvis": { "type": "http", "url": "https://<dein-jarvis>/j/code/mcp",
  "headers": { "Authorization": "Basic <base64 von jarvis:PASSWORT>" } } } }
```

Über MCP gibt es Lesen, Suchen, Ändern, Tests, Prüfen und Aufträge. Befehle und Pull Requests bleiben bei Jarvis (mit Rückfrage).

### Mehr für Aufträge (wie Claude Code)

- **Erst planen:** „Plane erst: …“ oder Knopf **Erst planen**. Jarvis liest nur und legt einen Plan vor. „Gib den Plan frei“ setzt ihn um.
  Dauerhaft: Einstellung *Immer erst Plan zeigen*.
- **Zurückspulen:** Jede Änderung im Auftrag ist ein Checkpoint. „Geh zurück zu Schritt 4“ (oder *zurück* neben dem Schritt im Fenster).
  Auch das lässt sich wieder zurückdrehen.
- **Weitermachen, verzweigen, exportieren:** „Mach am Programmier-Auftrag weiter“ (auch nach Rückfrage, Schrittgrenze oder Neustart),
  **Verzweigen** probiert einen anderen Weg in eigenem Ordner (Git-Worktree), **Export** gibt den Verlauf als Markdown.
- **Lokal bis zum Ende:** Die Schrittgrenze gilt nur für Bezahl-KIs. Das lokale Modell baut kostenlos weiter, solange sich am Code etwas
  Neues tut, auch über Neustarts hinweg. Ist die Grenze mit einer Bezahl-KI erreicht, übernimmt das lokale Modell von selbst.
  „Dann soll sie auf lokale KIs ausweichen“ oder „Bau das RPG weiter“ setzt einen liegengebliebenen Auftrag fort, am Ende kommt der
  Pull Request. „Wie ist der Stand zum RPG-Spiel?“ nennt den echten Stand des Auftrags.
- **Stand:** „Status“, „Was machst du gerade?“ oder „Wie weit bist du?“ antwortet sofort aus den gespeicherten Aufträgen und Gedanken, mit Prozent
  und Restzeit, wo es dafür eine Grundlage gibt. Danach meinen „Wie lange noch?“ und „Ist das fertig?“ denselben Auftrag.
- **Liefertermin:** „Bau lokal weiter und liefer mir in 2 Stunden einen Test“ baut weiter und merkt sich die Zeit. Dann kommt der echte Stand
  in den Chat und aufs Handy, auch wenn es noch nicht fertig ist. Ändern: „Nein, morgen um 13 Uhr“. Löschen: „Lösch den Liefertermin“ oder im Fenster.
- **Von selbst weiter:** Antwortet das lokale Modell nicht, versucht Jarvis es mehrmals mit weniger Text. Hilft das nicht, macht er nach 5 Minuten
  bis 8 Stunden von selbst weiter und sagt, wann. Bleibt die Frage nach der Bezahl-KI 2 Stunden offen, geht es kostenlos lokal weiter.
- **Ansehen:** „Zeig mir das Ergebnis“ oder der Knopf **Ansehen** öffnet, was der Auftrag als Webseite oder Spiel gebaut hat, in einem
  abgeschotteten Fenster (auch am Handy). PHP läuft dort nicht, davon ist nur der sichtbare Teil zu sehen.
- **Parallel:** Knopf **Parallel** oder ein zweiter Auftrag im selben Projekt läuft in eigenem Worktree, ohne den ersten zu stören.
- **Projekt-Wissen:** `.claude/rules/*.md` (mit `paths:` nur für passende Dateien), `.claude/skills/<name>/SKILL.md`,
  `.claude/commands/<name>.md` als Slash-Befehl („/fix datei.py“, `$ARGUMENTS`), `@datei` im Auftrag gibt die Datei gleich mit.
  „Merk dir für das Projekt: …“ bleibt für spätere Aufträge. Eigene Regeln für alle Projekte unter Einstellungen.
- **Hooks:** „Setz einen Programmier-Hook nach jeder Änderung: ruff check {datei}“ (fragt vorher). Auch „nach jedem Auftrag“.
- **Aufwand:** schnell, niedrig, mittel, hoch (mehr Schritte und längere Antworten, Sicherheits-Blick ab mittel).
- **Recherche-Helfer:** Bei großen Projekten schickt Jarvis Helfer los, die parallel nur lesen und zusammenfassen. Lange Aufträge
  werden zwischendurch zusammengefasst statt abgeschnitten.
- **Notebooks:** `.ipynb` werden als Zellen gelesen und zellweise geändert.
- **Zeitpläne:** „Prüf jeden Morgen um 7 die Abhängigkeiten von WeatherNow auf Sicherheitslücken“ (Fenster: *Zeitpläne*).
- **Per API (wie `claude -p`):** `POST /j/code/ausfuehren` mit `{"ziel": "…", "projekt": "…", "warten": true}` wartet auf das Ergebnis
  und gibt Text + Markdown-Bericht zurück.
- **PR-Review:** „Mach ein Review vom PR 12 in WeatherNow“ mit Schweregraden 🔴 🟡 🔵. Liegt im Repo eine `REVIEW.md`, gelten ihre Regeln.
  „… und schreib es als Kommentar in den PR“ fragt vorher.
- **PR-Wächter:** Jarvis schaut alle 10 Minuten nach seinen PRs und meldet rote Checks per Push. „Repariere den PR 12“ behebt es
  auf dem PR-Branch. Selbst reparieren ohne Nachfrage: Einstellung *Rote Checks selbst reparieren* (Standard aus).
- **Berechtigungen:** *Erlaubte* und *verbotene* Befehle (Anfänge, `*` am Ende), *Befehle ohne Netz (Sandbox)*.
  Rechte erweitern oder Hooks setzen fragt immer nach und geht nicht über MCP.

### Projekt verstehen, ehrlich arbeiten, Wissen und Repos (Teil 3)

- **Systemkarte:** „Zeig mir die Systemkarte von WeatherNow“: Bereiche, zentrale Module, Einstiegspunkte, Abhängigkeiten und Kreise.
  Grundlage ist ein Code-Index (Python, JS/TS, PHP, Java/Kotlin, Go, Rust, C/C++), der nur Geändertes neu liest – auch für große Monorepos.
- **Fragen ans Repo:** „Wo wird der Wetter-Cache geleert?“ Antwort mit Quellen *Datei:Zeile*. „Wo ist `ladeWetter` definiert?“,
  „Wer benutzt api/client.py?“. Gibt es etwas nicht, sagt Jarvis das statt es zu erfinden.
- **Aufträge finden selbst die passenden Dateien,** kennen die Bibliotheks-Versionen des Projekts und halten Entscheidungen fest.
  Notizen merken sich die Dateien: ändern die sich, gilt die Notiz als „vielleicht veraltet“.
- **Ehrlichkeits-Prüfungen:** Tests laufen vor und nach dem Auftrag. Jarvis darf nicht „fertig“ melden, solange Tests rot sind,
  Tests abgeschwächt wurden (gelöschte Prüfungen, `skip`, `__eq__`-Tricks, Test-Hooks, CI-Änderungen) oder ein Geheimnis im Diff steht.
  Nach jeder Änderung prüft er die Syntax und ob importierte Namen wirklich existieren. Im Ergebnis stehen *Offen*, *Unsicher* (je Stelle),
  *Absicht*, Warnungen und ein Beleg-Block, der auch in den PR kommt.
- **Riskante Befehle:** Jeder Befehl bekommt ein Risiko (hoch/mittel/niedrig). Im Auftrag sind hohe Risiken gesperrt, sonst fragt Jarvis mit Begründung.
- **Pakete:** Vor `pip/npm install` prüft Jarvis, ob es das Paket gibt, wie alt es ist, wie viele Versionen und ob der Name einem
  bekannten Paket ähnelt (Tippfehler-Falle). „Welche Abhängigkeiten sind veraltet?“ zeigt große Sprünge extra.
- **Prüfen & Erzeugen:** Fehler, Sicherheit, Tests schreiben, Doku, Übersetzen in andere Sprache, Migrationshinweise,
  Zusammenfassung für MR/PR, Architektur, Performance, Nebenläufigkeit.
- **App beobachten:** URL und Log-Datei im Projekt eintragen, dann „Beobachte die App von WeatherNow“: Antwortzeiten, Fehler im Log, Einschätzung.
- **Wissens-Datenbank:** Alles, was Jarvis beim Programmieren lernt (Schnipsel, Notizen, Entscheidungen, Erfahrungen, Aufträge mit Diff,
  Reviews, Systemkarten) steht im Reiter **Wissen** – mit Suche, Filtern, Kopieren, Bearbeiten (alte Fassung bleibt) und Archiv statt Löschen.
  Per Sprache: „Speicher den Schnipsel …“, „Such im Code-Wissen nach Retry“.
- **Repos:** Reiter **Repos** zeigt deine GitHub-Repos. *Verbinden* holt ein Repo als Projekt, *Aktualisieren* holt den neuesten Stand.
  Im Projekt unter *Git & GitHub*: Branches, Commits, Issues, PRs, Checks, Releases. „Bearbeite Issue 5 in WeatherNow“ startet einen Auftrag.
  Archivieren blendet ein Projekt aus, der Ordner bleibt.
- **Oberfläche:** Reiter *Projekt* (Übersicht, Dateien, Aufträge, Änderungen, Git & GitHub, Einstellungen), *Repos*, *Wissen*, *Einstellungen*.
- **Vervollständigen im Editor:** `POST /j/code/vervollstaendigen` mit `{"vor": "…", "nach": "…", "pfad": "x.py", "projekt": "…"}`.
  Über MCP gibt es dazu `code_verstehen` und `code_wissen`.

## Challenges (Liegestütze, Wasser, Lesen, was du willst)

Menü → **Challenges**. Der Vorsatz „jeden Tag ein Liegestütz mehr“ ist schon angelegt (1. Januar bis 31. Dezember 2027, Start mit 1).

- **Eintragen:** +1, +5, +10 oder **Geschafft**. Vergessene Tage: im Kalender antippen und nachtragen.
- **Neue Challenge:** in einem Satz beschreiben („jeden Tag 2 Liter Wasser trinken“), eine Vorlage nehmen oder alles selbst einstellen.
  Arten: wird mehr (oder weniger), immer gleich viel, gemacht oder nicht, ein großes Ziel bis zu einem Datum. Pro Tag, Woche oder Monat, mindestens oder höchstens.
- **Einstellen:** Start, Ende, Grenze, Wochentage, Erinnerungen, Sätze, Joker (retten die Serie), was nach einem verpassten Tag passiert, Schnell-Knöpfe, Symbol, Farbe.
- **Sprache:** „Ich habe 12 Liegestütze gemacht“, „Liegestütze geschafft“, „Wie viele Liegestütze muss ich heute noch machen?“, „Neue Challenge: 30 Tage ohne Zucker“, „Lösche den letzten Eintrag bei Liegestütze“, „Öffne die Challenges“.
- **Kachel:** Designer → Kachel **Challenges** einschalten. Zahnrad: welche Challenge, wie viele, welche Knöpfe.
- **Handy-Widget „Challenge“:** Startbildschirm lange drücken → Widgets → Jarvis. Wählbar: Challenge, Knöpfe, Mengen, weitere Challenges darunter. Eintragen geht direkt im Widget.

## Zuhör-Modus (nur mitschreiben, danach Notizen oder Aufgaben)

Knopf **Zuhören** oben im HUD, unter dem Jarvis-Kreis oder am Handy unter **Mehr**. Oder sag/tippe „Jarvis, hör nur zu“ bzw. „Schreib mit“.

1. Oben erscheint die Leiste **Zuhör-Modus** mit Zeit und Wörtern. Jarvis antwortet jetzt nicht.
2. Alles, was du sagst (ohne „Jarvis“ davor) oder tippst, wird mitgeschrieben. Das Mikrofon geht dafür an, auch wenn das Wachwort aus ist.
3. Zum Beenden: Knopf **Beenden** oder sag/tippe „Jarvis, Zuhören beenden“.
4. Jarvis wertet das Gespräch aus und legt je nach Inhalt **Notizen** und/oder **Aufgaben** (mit Fälligkeit, falls genannt) an. Du siehst sie im Chat und in der Kachel Notizen/Aufgaben.

**Verwerfen** (oder „Zuhören verwerfen“) beendet ohne zu speichern. Ohne erreichbare KI wird die ganze Mitschrift als eine Notiz gespeichert.

## Meeting-Modus (mitschreiben + Infos zu den Themen)

Wie der Zuhör-Modus, aber Jarvis zeigt nebenbei Infos zu dem, worüber gerade geredet wird.
Wird z. B. über den Ersten Weltkrieg gesprochen, erscheint eine Karte mit dem Wichtigsten dazu. Geht es um
Fußball-Weltmeister, erscheint eine Liste aller Weltmeister.

1. Sag/tippe „Jarvis, Meeting-Modus“ oder „Starte ein Meeting“. Oder **Mehr → Meeting** (Handy) bzw. **Funktionen → Meeting** (PC).
2. Das Fenster **Meeting** geht auf. Jarvis schreibt mit und prüft alle paar Sätze, ob ein neues Sachthema dran ist
   (Geschichte, Personen, Orte, Sport, Technik …). Smalltalk und Organisatorisches ignoriert er.
3. Neue Infos erscheinen oben im Fenster: kurz zusammengefasst, Fakten, bei Listen eine Tabelle, Bild und Link zu Wikipedia.
   Bei aktuellen Themen (Ergebnisse, Preise, Neuigkeiten) nutzt Jarvis die Websuche.
4. Selbst nachschlagen: unten im Fenster ein Thema eintippen, oder sag „Jarvis, wer war Bismarck?“. Die Mitschrift läuft weiter.
5. Beenden: „Jarvis, Meeting beenden“ oder Knopf **Meeting beenden**. Wie beim Zuhören gibt es Notizen und Aufgaben,
   dazu die Liste der besprochenen Themen. Die Karten bleiben im Fenster stehen.

„Meeting verwerfen“ beendet ohne zu speichern. Die Infos brauchen eine erreichbare KI (Einstellungen → KI).

## Live-Übersetzer (jede Quelle rein, jede raus, alle Sprachen)

Öffnen: **Mehr → Mitschreiben & Übersetzen → Live-Übersetzer** (Handy) bzw. **Funktionen → Mitschreiben & Übersetzen** (PC), oder „Öffne den Übersetzer“.

1. Wähle **Übersetzen** (eine Richtung, z. B. Automatisch → Deutsch) oder **Dolmetscher** (zwei Sprachen, Jarvis erkennt, wer welche spricht, und übersetzt jeweils in die andere).
2. **Eingänge:** Mikrofon eines beliebigen Jarvis-Geräts, PC-/Tab-Ton (was am Gerät läuft, z. B. Video oder Anruf; beim Teilen „Ton teilen“ anhaken),
   Link/Stream (YouTube, Twitch, Radio, m3u8, rtsp …, der Server holt den Ton), Kamera mit Ton. Tippen und Dateien (Ton, Video, Bild mit Text, Text) gehen immer.
3. **Ausgänge:** jedes Jarvis-Gerät (sprechen und/oder Untertitel-Fenster), Home-Assistant-Lautsprecher (über den HA-Sprachdienst `tts.…`), Push an App + Uhr.
   Jeder Ausgang kann eine eigene Sprache haben.
4. **Übersetzung starten.** Das Fenster zeigt Original und Übersetzung live, die Mitschrift gibt es als Text oder SRT.

Per Sprache, ohne Fenster: „Übersetze live aus dem Englischen“, „Dolmetsche zwischen Deutsch und Türkisch“,
„Übersetze das Video <Link> auf Deutsch über den Lautsprecher im Wohnzimmer“, „Übersetze den Ton vom PC als Untertitel“,
„Übersetze Guten Morgen ins Spanische“ (einmalig, Jarvis spricht es in der Zielsprache), „Übersetzung beenden“.

- Spracherkennung: alle Whisper-Sprachen (~100), Sprache wird automatisch erkannt. Übersetzen: wie unter Einstellungen → KI, wahlweise **nur lokale KI**.
- Stimmen: Piper-Stimme je Sprache (37 Sprachen, wird beim ersten Mal geladen), sonst die Stimme des Geräts.
- Spricht ein Gerät die Übersetzung und hört gleichzeitig zu, ignoriert es den eigenen Ton (kein Echo).
- Link- und Kamera-Übersetzungen laufen am Server weiter, auch nach einem Neustart.

## Jarvis unterbrechen (dazwischenreden)

Jarvis hört weiter zu, während er spricht oder noch nachdenkt. Du kannst ihn also einfach unterbrechen:

- **Einwand oder Zwischenfrage:** z. B. „Nein, das stimmt nicht, es ist Paris“ oder „Was heißt das genau?“.
  Jarvis wird sofort leiser, hört auf und geht direkt darauf ein. Er weiß dabei, bis wohin du zugehört hast.
- **Nur aufhören:** „Stopp“, „Halt“, „Sei still“, „Das reicht“, „Moment“.
- Seine eigene Stimme aus dem Lautsprecher erkennt er und ignoriert sie.
- Hast du per Sprache gefragt, reicht es, einfach loszureden. Bei Ansagen, Begrüßung oder getippten Fragen
  braucht es „Jarvis, …“ oder „Stopp“ (damit Gespräche im Raum ihn nicht abwürgen).
- Ist das Wachwort aus, geht das Mikrofon nach einer Spracheingabe nur für diese Antwort an.

Einstellungen → **Wachwort**: „Unterbrechen, während Jarvis spricht“ (an/aus) und „Unterbrechen nur mit Wachwort oder
„Stopp““. Beides geht auch per Sprache, z. B. „Jarvis, schalte Unterbrechen nur mit Wachwort ein“.
Tipp: Mit Kopfhörer oder einem Mikrofon mit Echo-Unterdrückung klappt es am besten.

Husten, Niesen, Lachen oder Klopfen wecken Jarvis nicht und unterbrechen ihn nicht: Er prüft bei jedem Geräusch, ob wirklich gesprochen wurde.

## Jarvis bleibt dran

- Antwortet gerade keine KI (Neustart, Update, überlastet), wartet Jarvis und versucht es von selbst weiter. Im Chat steht der Grund.
- „Versuche neu“, „nochmal“, „mach weiter“ oder „und jetzt?“ meinen deine letzte Bitte, auch per Home Assistant, SMS, Telefon und Discord.
- Nach einem Neustart gehen offene Aufgaben und Antworten weiter. Hatte Jarvis schon etwas geschaltet oder verschickt, fragt er erst.
- Ist der Server weg, merkt sich das Gerät deine Bitte und schickt sie später selbst.
- „Gib mir die Listen“ meint das Ergebnis deiner letzten Bitte. War es noch nicht fertig, macht Jarvis es jetzt.
- Fertiges zum Weiterbenutzen (Listen, Skripte, Tabellen, Vorlagen) kommt von selbst als Datei: auf 📄 tippen, die App speichert in Download/Jarvis. Unter jeder Antwort gibt es außerdem „Datei“.
- Bittest du um etwas Fertiges, prüft Jarvis seine Antwort: Kam nur „Soll ich …?“ oder ein toter Link, bessert er einmal nach. Tote Links gibt er nicht weiter.
- Filterlisten (AdGuard, Pi-hole) nennt er als direkten Link aus dem öffentlichen AdGuard-Verzeichnis. Eine selbst geschriebene Liste bekommt einen eigenen festen Link, wenn Jarvis unter einer Adresse mit gültigem Zertifikat erreichbar ist, sonst kommt sie als Datei.

## Nachrichten mit Jarvis schreiben

„Schreib eine Antwort an …“, „Formuliere einen Text für …“, gern mit Screenshots vom Chat. Geht im Chat, per Sprache, Home Assistant, SMS und Telefon.

- Der fertige Text steht zwischen zwei Linien. „Kopieren“ und „Datei“ nehmen nur diesen Text.
- Was du sagst, gilt über alle Fassungen. Vorwürfe in Screenshots sind für Jarvis nur Behauptungen, er gibt nichts für dich zu.
- Ist etwas Wichtiges unklar, stehen darunter bis zu drei nummerierte Fragen. Antworte einfach „1. Ja 2. Nein“.
- „Nimm … raus“ gilt dauerhaft, „der 2. Absatz passt nicht“ ändert nur diese Stelle, „komplett neu“ schreibt wirklich neu.
- Bei mehreren Bildern liest Jarvis alle, sortiert sie und antwortet auf das neueste.
- Vor dem Zeigen liest er den Text gegen und bessert höchstens zweimal nach. Bleibt ein Zweifel, sagt er es dazu.

**Kein Englisch mittendrin:** Rutscht der KI in einer deutschen Antwort ein fremdes Wort in den Satz, schreibt Jarvis nur diesen Satz neu. Namen, Titel, Zitate, Code, Übersetzungen und übliche Fremdwörter bleiben.

**Unterhaltung exportieren:** Mit Bildern im Chat entsteht ein PDF, in dem sie enthalten sind, sonst eine Textdatei. Geteilt wird nur die Datei (in der Handy-App ab api 28).

## Jarvis baut sich selbst neue Funktionen

Einfach im Gespräch sagen, was er bauen soll, z. B. „Jarvis, bau dir etwas, das mir sagt, wann die ISS vorbeifliegt“
oder „Baue mir eine Übersicht meiner Pflanzen“. Es gibt dafür keinen eigenen Knopf.

1. Jarvis startet dafür einen **Gedanken** (Menü **Gedanken**) mit 4 Schritten: Code schreiben, Code prüfen,
   Funktion einschalten, auf GitHub speichern und mergen. Pausieren und Beenden geht wie bei jedem Gedanken.
2. Die externe KI (z. B. Claude) schreibt eine **Erweiterung** (kleines Python-Modul). Jarvis prüft sie: Syntax,
   verbotene Aufrufe (Programme starten, Dateien löschen, eigene Zugangsdaten lesen) und einen Probe-Start. Bei
   Fehlern bessert die KI bis zu 3-mal nach.
3. Die Funktion ist **sofort aktiv**, ohne Neustart. Klappt das Einschalten nicht, bleibt der alte Stand.
4. Jarvis legt auf GitHub einen Branch und Pull Request an und **merged ihn direkt**. Er schreibt dabei **nur in sein
   eigenes Repo** (dieses), nie in andere, auch wenn der Token mehr darf.
5. Jarvis sagt Bescheid und nennt die Befehle der neuen Funktion.

Weitere Sätze: „Welche Funktionen hast du dir gebaut?“, „Öffne die Funktion Würfel“ (wenn sie ein eigenes Fenster hat),
„Schalte die Funktion Würfel aus/an“, „Lösche die Funktion Würfel“ (auch auf GitHub), „Verbessere deine Funktion
Würfel, so dass …“. Jarvis' eigenen Kern-Code ändert er nicht, nur seine Erweiterungen.

**Für das Mergen auf GitHub** braucht Jarvis einen Token mit Schreibrechten:

1. GitHub → Settings → Developer settings → **Fine-grained tokens** → Generate new token.
2. Repository access: **Only select repositories** → dieses Repo.
3. Permissions: **Contents** = Read and write, **Pull requests** = Read and write.
4. Im HUD: Einstellungen → Zugangsdaten → **GitHub** → Token eintragen → Speichern.

Ohne Token läuft die Funktion trotzdem, sie liegt dann nur auf dem Server (`data/plugins`, bleibt bei Updates).
Im Repo liegen Erweiterungen unter `server/hud/plugins/`.

## Regeln

Alle Regeln, die Jarvis befolgt, an einer Stelle: Gruppe **Gedächtnis** → Reiter **Regeln**, oder im Gehirn oben auf das Schild tippen.

- **Gruppen:** Deine Anweisungen · Aus Fehlern gelernt · Gelernte Abläufe · Selbst angepasst · Erst fragen (Freigaben) · Licht · Ruhezeit und Anrufe ·
  E-Mails · Kameras · Routinen · Discord-Bots · Programmieren · Home Assistant · Fest eingebaut. Leere Gruppen fehlen.
- **Schalter** rechts schaltet eine Regel aus und wieder ein. Es wird nie etwas gelöscht, Ausgeschaltetes bleibt durchgestrichen stehen.
- **Deine Anweisungen** lassen sich hier auch ändern und neu anlegen. Darunter steht, ob eine Regel fest erzwungen oder nur nachgeprüft wird.
- Regeln ohne Schalter stellst du dort ein, wo es in der Gruppe steht. **Fest eingebaut** lässt sich nur im Code ändern.
- **Per Sprache:** „Welche Regeln befolgst du?“ (ohne Fenster), „Zeig mir alle Regeln“ (mit Fenster), „Antworte ab jetzt immer kurz“ (neue Regel).
- **Im Gehirn** hängen alle geltenden Regeln grün am Knoten **Regeln**. Eine Kugel antippen → **Alle Regeln**.
- **Endpunkte:** `GET /j/regeln`, `POST /j/regeln` (`aktion` = an|aus|neu|aendern, `id`, `text`), Fenster `/j/regeln/fenster`, Werkzeug `regeln_zeigen`.

## Gehirn

(früher „Wissens-Netz“, Knopf **Gehirn** oben bzw. am Handy unter Mehr.) Laufende [Gedanken](#gedanken-aufgaben-aufteilen) erscheinen hier live als leuchtende Rauten: Spalten von links (lesen) nach rechts (zusammenführen), Linien zeigen, wer auf wen wartet, und Signale laufen zum gerade denkenden Gedanken. Oben links steht die Liste der Gedanken; ein Tipp zeigt das Ergebnis. Fertige Aufgaben bleiben 2 Minuten sichtbar.

Oben im HUD auf **Gehirn** tippen. Jarvis zeigt sein Gedächtnis als Netz:

- **Knoten** sind Personen, Themen, Dinge, Quellen und Erinnerungen (jede Art eine Farbe, oben ein- und ausschaltbar).
- **Linien** zeigen, was zusammenhängt. **Größe** zeigt die Wichtigkeit (wie viele Verbindungen ein Knoten hat).
- Ziehen verschiebt, Mausrad oder zwei Finger zoomen, Klick zeigt Details und Nachbarn, Doppelklick zoomt hin, Suche springt zum Treffer.
- **Kugeln verschieben**: eine Kugel ziehen setzt sie fest, sie bleibt dort (auch nach Neustart, je Gerät). Kugel anklicken → **Lösen** oder **Ausblenden**.
- Knopf **Ansicht** (oben): Gehirn-Form mit Signalen, Leuchten, Größe nach Wichtigkeit, Namen (automatisch/alle/nur wichtige/aus),
  Verbindungen, Pfeilspitzen, Kugeln ohne Verbindung, Arten einzeln, ausgeblendete Kugeln wieder einblenden, alle Kugeln lösen, Standard.
- Oben steht, wie viele Einträge insgesamt im Gedächtnis sind. Ein Dokument ist **ein** Knoten (nicht jeder Abschnitt einzeln),
  die daraus gelernten Fakten hängen daran. Alles Gelernte kommt ins Gehirn (bis 8000 Fakten, `JARVIS_GRAPH_FACTS`),
  auch gelernte Dateien ohne eigene Fakten. OneDrive-Dateien hängen an der Quelle **OneDrive**.
- **Hirnbereiche wie beim echten Gehirn** (Seitenansicht, Stirn links): Präfrontaler Cortex = Themen, Projekte, Pläne ·
  Orbitofrontal = Personen · Scheitellappen = Dinge und Dateien · Hinterhauptlappen = Bilder und Fotos ·
  Hippocampus = Kurzzeitgedächtnis (Neues der letzten 2 Tage) · Schläfenlappen = Langzeitgedächtnis ·
  Kleinhirn = Vorlieben und Gewohnheiten · Hirnstamm = Quellen · Thalamus = Du (Mitte).
  Das Gehirn wächst mit dem Wissen, die Kugeln verteilen sich über ihren Bereich, Verbindungen laufen als gebogene Synapsen
  zwischen den Bereichen. Bereichsnamen lassen sich unter **Ansicht** ausblenden.
- **Bilder** sind nicht jedes ein eigener Knoten: Jarvis bündelt sie nach Inhalt (z. B. „Schaltschrank (5 Bilder)“), nach Ort
  („Fotos in Köln“), bei Screenshots nach App, sonst nach Monat. Gleichnamige Themen werden verbunden.
  Was Jarvis aus einem Bild gelernt hat, steht in den Details der Bildgruppe (kein eigener Knoten je Bild).
- **Dateien ohne Gelerntes** werden nach Art gebündelt (z. B. „Arztbrief (20 Dateien)“, „PDF-Dokumente (12 Dateien)“).
  Dateinamen (`IMG_1234.jpg`, `Scan_2025.pdf`) tauchen nicht mehr als Namen im Gehirn auf, nur das Gelernte.
- **Zoomen**: Mausrad bzw. zwei Finger; man kann weit herauszoomen, um das ganze Gehirn zu sehen.
- **Bild-Metadaten**: Beim Lernen liest Jarvis Aufnahmezeit, GPS-Ort (über OpenStreetMap, abschaltbar mit `geo_lookup=0`) und Gerät
  aus und gibt sie der Bild-KI mit (wann, wo, womit, vermuteter Anlass). Schon gelernte Bilder werden im Hintergrund nachgetragen.
- **Lernen**: Zu jedem Eintrag merkt sich Jarvis **wer, wo, wann, warum**. Personen und Orte (Entorhinaler Cortex) werden eigene
  Knoten, alles dazu hängt daran. Jarvis lernt außerdem stündlich aus allem, was er selbst tut und sieht: oft genutzte Werkzeuge und
  Routinen (Gewohnheiten), erledigte Aufgaben/Gedanken mit Ergebnis, Erinnerungen und Wecker, Kamera-Erkennungen, Zuhör-Sitzungen,
  selbst gebaute Funktionen, überwachte Websites, Spotify (Lieblingskünstler, Playlists) und seine eigenen Werkzeuge.
- **Schlafphase** (nachts 2–5 Uhr, sofort: `POST /j/mem/sleep`): Neues der letzten 2 Tage wird je Thema zu einem Satz fürs
  Langzeitgedächtnis verfestigt. Jarvis vergisst nichts: widerlegte alte Angaben (alte Dosis, alte Adresse) bleiben als „Früher: …“ erhalten, die neue gilt.
- Im Gehirn leuchtet gerade Gelerntes (15 Minuten) mit einer Welle, unter jedem Bereich steht „zuletzt gelernt vor …“.

Die Daten kommen nur lesend vom Server (`/graph`) aus `jarvis/data/.openjarvis/`:
`knowledge_graph.db` (Personen, Themen, Beziehungen), `knowledge.db` (importierte Dokumente mit Quelle und Beteiligten)
und `memory.db` (Erinnerungen; häufige Begriffe darin werden zu Themen). Gleiche Namen aus mehreren Quellen werden zu
einem Knoten. Gezeigt werden höchstens die 350 wichtigsten Knoten (änderbar mit `JARVIS_GRAPH_MAX` in `jarvis/data/settings.env`). Am PC holt das lokale HUD das Netz vom Server.
Ist das Gedächtnis noch leer, sagt die Ansicht das. Das Netz wächst, je mehr Jarvis sich merkt.

### Wie Jarvis sein Gedächtnis im Gespräch nutzt

- Was Jarvis dauerhaft über Sie weiß (Vorlieben, Personen, Projekte, Pläne, bis zu 30 Einträge), ist in jedem Gespräch dabei.
- Dazu kommen bis zu 6 Einträge, die zur Frage passen (mit Datum, der neuere gilt). Die Schwelle steht in `JARVIS_MEM_CTX_MIN` (Standard 0.3).
- Fällt Gemini für die Suche nach Bedeutung aus (z. B. Kontingent), sucht Jarvis trotzdem in allen Einträgen, auch in denen, die mit einem anderen Modell gespeichert sind.
- Passt bei „Was weißt du über …“ nichts aus dem Gedächtnis, antwortet Jarvis normal statt „nichts gespeichert“.
- Fragen ans Gedächtnis beantwortet das Modell auf deinem Server, die Einträge gehen dafür nicht an eine Internet-KI. Das kann ein paar Minuten dauern. Hast du im Chat fest ein Modell gewählt, antwortet dieses.

### Früher geschickte Bilder wiederfinden

„Ich hatte dir mal ein Bild von … geschickt, zeig es mir" oder „… was war das genau?": Jarvis sucht im Bild, im Text darauf, im Dateinamen und in dem Gespräch, in dem du es geschickt hast. Er zeigt das Bild wieder an und sagt, was er damals dazu gesagt hat. Passt ein Bild nur zeitlich zur alten Antwort, sagt er „vermutlich".

### Gedächtnis ordnen und zurücksetzen

Jarvis ordnet jeden Eintrag einem **Thema** zu (z. B. ein Medikament, eine Person, die Wohnung) und speichert dazu ein kurzes **Detail**.
Gleiche Angaben zum selben Thema werden zusammengelegt. Im Gehirn entsteht ein Pfad:
**Du → Dokument (Art + Datum, z. B. „Medikamentenplan 01.03.2025“) → Thema → Details**. Hängen Themen zusammen
(Medikament wegen Krankheit), sind sie verlinkt, und Einträge, die ein anderes Thema nennen, hängen auch dort.
Im Gespräch bekommt Jarvis zu jedem Treffer alles zum selben Thema mit.
Wiederkehrende und ähnliche Angaben fasst Jarvis automatisch zusammen, z. B. 40 Einnahme-Termine zu „Einnahme täglich 08:00 + 20:00 Uhr (11.12.–31.12.2026)“ oder „Einnahme 18 Uhr“ + „Einnahme 22 Uhr“ zu einer Zeile. Die einzelnen Tage stehen in den Details, nach Monat sortiert.

Einstellungen → Gedächtnis und Lernen:
- **Dein Name**: steht in der Mitte des Netzes.
- **Jetzt ordnen**: ältere Einträge sofort ordnen (läuft sonst bei jedem Lernlauf im Hintergrund weiter).
- **Neu ordnen** (zweimal tippen): alle Themen neu bilden, Dokumente neu lesen. Nichts geht verloren.
- **Alles vergessen** (zweimal tippen): alle Einträge löschen. Dateien, Notizen und Verlauf bleiben, alte Gespräche werden nicht neu gelernt.

### Home Assistant im Gespräch

Wünsche zu Licht, Heizung, Rollläden, Sensoren, Szenen oder Automationen gehen direkt an den Home-Assistant-Helfer.
Er kennt alle Geräte mit Raum und Zustand, wählt nach Name **und** Raum, fragt bei mehreren gleich passenden Geräten nach
und sagt nur „erledigt“, wenn er wirklich geschaltet hat. Feste Befehle schalten nur noch sofort, wenn das Gerät eindeutig ist.

**Svens HA-Wissen** (fest eingebaut, auch im Gehirn unter Quelle „HA-Wissen“): Grundregeln, Räume, Lichter, Rollläden, Modi,
Dashboards, Labels/Kategorien, Theme Neon und wie man Dashboards baut. Dazu seit 26.12.2026: Fehler suchen, Integrationen
aufräumen, aktualisieren und veröffentlichen, KiraPortal und Lichtvorhang. Der Helfer liest die Details selbst nach.
- Vor jeder Änderung an Automationen, Skripten, Szenen, Dashboards, Labels oder Helfern sichert Jarvis den alten Stand
  (Ordner `ha_backup`, Datum im Namen). Ohne Sicherung löscht er nichts. „Zeig mir die HA-Sicherungen“ listet sie.
- Neue Automationen nur mit Entitäten, nicht mit Geräte-IDs (Ausnahme: bthome-Knöpfe).
- Nachricht ans Handy nimmt die gerade vorhandene Verbindung (Fernzugriff oder Heimnetz).
- Rückfrage bei: Notfall einschalten, Automation wieder einschalten, HA neu starten, Löschen.
- Zwischen 19:50 und 20:10 Uhr startet Jarvis Home Assistant nicht neu (Erinnerungen um 20 Uhr).

## Jarvis in Home Assistant

Jarvis kann in Home Assistant der Sprachassistent sein (Assist), auf Wunsch auch mit seiner Spracherkennung und Stimme: im Assist-Fenster, in der Companion-App und auf
Sprach-Satelliten. Jeder Satz geht an Jarvis auf dem Server. Jarvis antwortet wie im HUD, mit Gedächtnis, Werkzeugen,
Timern und seiner eigenen Home-Assistant-Verbindung. Fragt Jarvis „Soll ich …?“, bleibt das Mikrofon offen für „Ja“ oder „Nein“.

**1. Integration installieren (HACS)**
1. Home Assistant → **HACS** → oben rechts **⋮** → **Benutzerdefinierte Repositories**.
2. Repository `https://github.com/Kirakodo/Jarvis_AMP`, Typ **Integration** → **Hinzufügen**.
3. In HACS nach **Jarvis** suchen → **Herunterladen**.
4. Home Assistant neu starten (Einstellungen → System → oben rechts **⏻** → **Home Assistant neu starten**).

Ohne HACS: den Ordner `custom_components/jarvis` aus diesem Repository nach `/config/custom_components/jarvis`
kopieren (z. B. mit dem Add-on „File editor“ oder „Samba“) und Home Assistant neu starten.

**2. Jarvis verbinden**
1. Einstellungen → **Geräte & Dienste** → **Integration hinzufügen** → **Jarvis**.
2. **Adresse von Jarvis**: genau wie in der AMP-Konsole hinter „Jarvis ist bereit:“ (mit `https://` und Port).
3. **HUD-Passwort**: das Passwort aus den AMP-Einstellungen (vergessen? siehe „HUD-Passwort anzeigen“).
4. **Fingerabdruck**: die SHA-256-Zeile aus der AMP-Konsole (bei eigenem Zertifikat, Standard). Bei echtem
   Zertifikat (Let's Encrypt) leer lassen.
5. **Absenden**. Falsche Angaben meldet das Fenster sofort (Adresse, Passwort oder Fingerabdruck).

**3. Als Assistent einstellen**
1. Einstellungen → **Sprachassistenten** → Assistent öffnen (oder **Assistent hinzufügen**).
2. **Gesprächsagent**: **Jarvis** wählen.
   Für alles mit Jarvis: **Sprache-zu-Text** = **Jarvis Spracherkennung** (Whisper auf dem Server) und
   **Text-zu-Sprache** = **Jarvis Stimme** (Piper), dazu die **Stimme** wählen (alle im HUD geladenen Stimmen,
   „Thorsten mit Gefühl“ auch mit Stimmung).
3. Optional **Befehle bevorzugt lokal verarbeiten** einschalten: einfache Befehle („Licht an“) erledigt dann
   Home Assistant selbst (schneller), alles andere geht an Jarvis.
4. **Aktualisieren**. Zum Testen oben rechts im Dashboard auf das Assist-Symbol tippen.

**4. ESP- und ThinkKira-Geräte über Home Assistant (ab Integration 1.2.0)**

Home Assistant ist zu Hause immer an und wird zur Brücke von Jarvis zu den Geräten: Heimnetz (WLAN), Bluetooth
(auch über ESPHome-Bluetooth-Proxys) und USB am Home-Assistant-Rechner. Wichtig z. B. für das **ThinkKira GAT**
(kein WLAN): Jarvis konfiguriert es per Bluetooth über Home Assistant, ohne PC.
- **Automatisch:** Home Assistant meldet gefundene Meshtastic-/ThinkKira-Geräte (Bluetooth, WLAN) unter
  Einstellungen → Geräte & Dienste → **Entdeckt**. **Hinzufügen** → Name → fertig.
  ThinkKira M5 und SX stehen dort mit vollem Gerätenamen und Adresse, auch wenn nur Jarvis sie schon kennt (dann dauert es bis zu
  10 Minuten). Ein GAT am USB-Kabel taucht dort nicht auf, darum kümmert sich die Brücke (Punkt 5).
- **Von Hand:** Einstellungen → Geräte & Dienste → Integration hinzufügen → **Jarvis** → **ESP-/ThinkKira-Gerät
  anschließen** → Gerät aus der Liste (Bluetooth, USB) oder WLAN-Adresse eintragen.
- Das Gerät steht danach in Jarvis im Fenster **Geräte** (mit „(HA)“), in Home Assistant gibt es den Sensor
  **Status** (online/offline, Firmware). Befehle, Einstellungen, Konfigurator und Suche laufen über Home Assistant.
- Die Brücke ist Standard an (Jarvis-Eintrag → **Konfigurieren** → „Home Assistant als Brücke zu ESP-Geräten“).
  Sensor **Geräte-Brücke** zeigt, ob sie mit Jarvis verbunden ist.
- Bluetooth mit PIN: Home Assistant kann keine PIN eingeben. Am Gerät einmal Bluetooth auf „ohne PIN“ stellen
  (Fenster Geräte → Einstellungen → `bluetooth.mode` = `NO_PIN`, einmal per USB am PC).
- Firmware per USB: beim ThinkKira GAT geht das normale Update auch über Home Assistant (ab Integration 1.5.0), sonst nur am PC
  oder Jarvis-Knoten. WLAN-Updates gehen auch über Home Assistant.
- **Namen:** Einträge, die nur eine Adresse als Namen haben, fragt Jarvis beim Öffnen des Fensters selbst nach ihrem Namen. Antworten sie
  nicht, gilt der Name aus Home Assistant (Router-Anbindung, z. B. FRITZ!Box). Ein selbst vergebener Name bleibt immer. „Doppelt“ heißt:
  gleiches Gerät wie ein anderer Eintrag, der überzählige lässt sich entfernen.
- **ThinkKira-Programm schließen:** Knopf „✕ Programm schließen“ oben links, der Zurück-Pfeil oder am Handy die Zurück-Taste. Alle führen zu „Alle Geräte“.
- **ThinkKira-App und Jarvis gleichzeitig:** Den Zustand von M5 und SX fragt Jarvis im WLAN so ab, dass App und Jarvis sich nicht stören.
  Befehle und Einstellungen können sich noch in die Quere kommen: Jarvis versucht es dann mehrmals und schreibt nie halb gelesene Einstellungen.
- **Suchen trägt nichts mehr von selbst ein.** Neues steht unter Alle Geräte → „Neu gefunden“, eingetragen wird nur, was du ankreuzt. Ausnahmen:
  ThinkKira-Geräte bei der Suche im ThinkKira-Programm und das GAT am USB der Brücke. Dasselbe Gerät über USB, Bluetooth und WLAN bleibt ein Eintrag.
- **Entferntes bleibt weg**, bis du es selbst wieder einträgst.
- **Aufräumen:** Doppelte und fremde Einträge (Shelly, Drucker, Fernseher, Smart-Home-Zentralen) entfernst du dort alle auf einmal.
- **Punkt vor dem Namen:** grün = erreichbar, orange = gerade nicht erreichbar (aus, schläft oder startet nach einem Update neu).
- Gerät in Home Assistant entfernen: Es bleibt in Jarvis, nur die Brücke über Home Assistant fällt weg.

**5. GAT am Home-Assistant-Rechner in ThinkKira-App und -Programm (ab Integration 1.5.0)**

Steckt ein ThinkKira GAT per USB am Rechner mit Home Assistant (z. B. Raspberry Pi), erkennt die Integration es von selbst. Nichts
einrichten. App und PC-Programm im selben WLAN finden es über die Pi-Brücke. Je Programm einmal koppeln:
1. Home Assistant → Einstellungen → Geräte & Dienste → **Jarvis** → Zahnrad (**Konfigurieren**) → **ThinkKira-Programm oder App koppeln**.
   Dort steht der Code (oder zu Jarvis sagen: „Zeig mir den ThinkKira-Code“).
2. ThinkKira-App oder -Programm → **Start** → **Nochmal suchen** → **Home Assistant** antippen → Code eintippen → **Koppeln**.

- **Mit der Integration [ThinkKira](https://github.com/Kirakodo/ThinkKiraHA) (ab 0.3.0, dazu Jarvis-Integration ab 1.6.0):** Sie ist dann für M5, SX und
  GAT zuständig (USB, Koppeln, Updates) und gibt die Geräte an Jarvis weiter. Umstellen musst du nichts, schon gekoppelte Programme bleiben gekoppelt.
  Alle anderen Geräte laufen weiter direkt über Jarvis. Ohne ThinkKira-Integration macht Jarvis alles selbst wie bisher.
- App, PC-Programm und Jarvis können gleichzeitig mit dem GAT arbeiten, sie teilen sich den Anschluss.
- **Firmware-Update** aus App, Programm oder Jarvis: läuft über das USB-Kabel, ohne Update-Laufwerk. Bricht es ab, bleibt das Gerät in der
  Liste, einfach nochmal starten.
- „Belegt“: Eine andere Integration oder ein Add-on (z. B. Meshtastic) benutzt den Anschluss. Dort das Gerät entfernen.
- Findet die Suche nichts: Adresse von Home Assistant im Heimnetz von Hand eintragen. Home Assistant in Docker braucht `network_mode: host`.
- Programme entfernen: am selben Ort wie der Code.

**6. Filterlisten für AdGuard Home (ab Integration 1.7.0)**

Läuft AdGuard Home als Add-on auf demselben Home Assistant, kann Jarvis drei Listen beisteuern: Werbung bei Streaming-Diensten, Werbung
auf Erwachsenen-Seiten und Paywalls. Einschalten: Einstellungen → Geräte & Dienste → **Jarvis** → Zahnrad (**Konfigurieren**) →
**Filterlisten für AdGuard Home** → Haken setzen → **OK**.
- Jarvis trägt die Listen selbst in AdGuard Home ein (dafür muss die Integration **AdGuard Home** eingerichtet sein). Klappt das nicht,
  zeigt Home Assistant unter Benachrichtigungen die Links zum Eintragen von Hand.
- Sie werden jede Woche neu gebaut. Ist eine Quelle nicht erreichbar, bleibt der letzte Stand.
- Die Adressen gelten nur auf diesem Gerät (`127.0.0.1`) und enthalten einen geheimen Schlüssel.
- Haken entfernen nimmt die Listen wieder aus AdGuard Home heraus.
- Per DNS nicht möglich: Werbung vom selben Server wie das Video (z. B. YouTube) und Paywalls, die der Server prüft.

**7. Alles aktualisieren per Alexa (ab Integration 1.8.0)**

Die Integration bringt die Szene **Jarvis Update** mit. Sie startet das Komplett-Update. Alexa muss schon mit Home Assistant verbunden sein.
1. HACS → **Jarvis** → aktualisieren, dann Home Assistant neu starten.
2. Einstellungen → **Sprachassistenten** → **Verfügbar machen**: Fehlt „Jarvis Update“ bei Alexa, dort hinzufügen. Ohne Home Assistant Cloud
   gelten stattdessen die Alexa-Filter in der YAML-Konfiguration (Bereich `scene` erlauben).
3. Sagen: „Alexa, suche neue Geräte“.
4. Alexa-App → **Mehr** → **Routinen** → **+**. Als Auslöser den eigenen Satz eintragen, z. B. „aktualisiere Jarvis“.
5. Als Aktion **Smart Home** → **Szenen** → **Jarvis Update** wählen und speichern.

Alexa bestätigt nur den Start. Das Ergebnis oder einen Grund, warum es nicht losging, schickt Jarvis als Push.

**8. Eigene Alexa-Befehle (ab Integration 1.9.0)**

Im HUD unter **KI & Stimme** → **Alexa-Befehle** stehen Lockdown, Silvester und Abriegelung schon bereit. Weitere Vorlagen (Ablieferung, Filmabend, Urlaub …)
und ganz eigene Befehle kommen mit einem Klick dazu. Jeder Schritt ist einstellbar: Geräte schalten, Ansage auf Jarvis-Geräten und Echos, Nachricht,
Lichtshow, Türen und Fenster prüfen, PCs sperren, Kamerafotos, Lockdown, warten oder ein beliebiger Satz an Jarvis.
1. HACS → **Jarvis** → auf 1.9.0 aktualisieren, dann Home Assistant neu starten. Jeder Befehl wird dort zu einer Szene und für Alexa freigegeben.
2. Sagen: „Alexa, suche neue Geräte“.
3. Sagen: „Alexa, aktiviere Lockdown“. Beenden: „Alexa, aktiviere Silvester beenden“.
4. Nur „Alexa, Lockdown“ sagen: Alexa-App → **Mehr** → **Routinen** → **+**, Satz eintragen, Aktion **Smart Home** → **Szenen** → Befehl wählen.

- **Trockenlauf** im Editor zeigt, was passieren würde, ohne etwas zu schalten.
- Beim Beenden stellt Jarvis die Geräte wieder wie vorher. Schlösser und Tore öffnet er dabei nie.
- Was ein Schloss oder Tor öffnet, fragt bei Alexa erst am Handy nach. Ein Lockdown mit Stimm-Schlüssel lässt sich über Alexa nicht aufheben.
- Per Sprache anlegen: „Erstelle einen Alexa-Befehl Leseabend: Rollläden zu, alle Lichter aus, sag: Viel Spaß“.
- Ansagen auf Echos brauchen in Home Assistant die Integration **Alexa Devices** (oder Alexa Media Player).

Hinweise:
- Damit Jarvis Geräte schalten kann, braucht er seine eigene Home-Assistant-Verbindung im HUD
  (Einstellungen → Zugangsdaten → Home Assistant).
- Im HUD erscheint Home Assistant als Gerät `homeassistant` (Geräteliste, Konsole).
- Geräte, die es nicht mehr gibt (neu aufgespielt oder neu angemeldet), zeigt Jarvis nirgends mehr. Von Hand: Gerät offline → **Entfernen**, oder „Nimm den alten Echo aus der Liste“. Meldet es sich wieder, ist es zurück.
- HACS meldet nur ein Update, wenn sich die Integration selbst ändert: Jede neue Version
  (`custom_components/jarvis/manifest.json`) bekommt automatisch ein eigenes Release `ha-v…`.
  Änderungen an HUD, Server oder App lösen in Home Assistant kein Update aus.
- Das Jarvis-Symbol in Home Assistant kommt aus `custom_components/jarvis/brand/` (ab Home Assistant 2026.3).
  In der HACS-Suche selbst bleibt es vor der Installation leer.
- Ein Gespräch merkt sich die letzten Sätze 15 Minuten lang.
- Schnittstelle für eigene Zwecke: `POST /j/ha/assist` mit `{"text": "...", "conversation_id": "..."}`
  (Basic-Login wie das HUD), Antwort `{"speech", "text", "conversation_id", "continue"}`.

## Inhalt

- `jarvis.kvp`, `jarvisconfig.json`, `jarvisupdates.json`, `jarvisports.json`, `manifest.json`: AMP-Vorlage
- `server/install.sh`: installiert alles im Instanz-Ordner (ohne root)
- `server/start.sh`: startet Ollama, OpenJarvis, Piper und HUD (HTTPS auf dem AMP-Port)
- `server/make_cert.py`: erzeugt das eigene HTTPS-Zertifikat (Standard)
- `server/acme.sh`: holt und erneuert das echte Zertifikat von Let's Encrypt (nur wenn `JARVIS_DOMAIN` gesetzt ist)
- `server/own_cert.py`: eigenes Zertifikat vom Domain-Anbieter (CSR erzeugen, Zertifikat prüfen, nur wenn `JARVIS_CERT_DOMAIN` gesetzt ist)
- `server/settings.example.env`: alle erweiterten Einstellungen, wird nach `jarvis/data/settings.env` übernommen
- `server/apply_settings.py`: übernimmt Persönlichkeit, Sprache und Stimme aus den AMP-Einstellungen
- `debian/`: Installer für einen reinen Debian-Server ohne AMP, Umzug dorthin und der Befehl `jarvis`
- `server/helfer.py`: läuft nach einem Umzug auf dem alten Server (Weiterleitung, Tunnel, Rechenhelfer)
- `server/hud/`, `server/tts/`: HUD und Piper-Dienst, per Umgebungsvariablen für Server und PC
- `server/weltblick/vite.config.mjs`: startet den Weltblick (God's Eye View) unter `/weltblick/` hinter dem HUD
- `client/start-jarvis-remote.ps1`: Starter für den PC
- `custom_components/jarvis/`, `hacs.json`: Home-Assistant-Integration (Jarvis als Assist-Gesprächsagent)
- `android/`: eigene Android-App (WebView mit Zertifikat-Fingerabdruck), gebaut von `.github/workflows/android-app.yml`
- `assets/`: Logo, Banner, App-Icon (`jarvis.ico`) und das Bild für AMP
- `client/jarvis.ico`: Icon für die Desktop-Verknüpfung
- `pi/`: Jarvis-Knoten (Raspberry Pi ohne Bildschirm): Image-Bau, Installation, `jarvis.txt`; `client/knoten.py`, `client/knoten_setup.py`, `client/knoten_leicht.py` (alte Pis) laufen am Knoten; `server/hud/assets/jarvis_sd.py` beschreibt SD-Karten
- `extras/jarvis-status.php`: Prüfseite für eine eigene PHP-App (Datenbank, HiDrive, AMP, Speicher), siehe „Apps und Systeme überwachen“
- `docs/PHASENPLAN.md`: HUD-Funktionen in drei Phasen (Phase 1 umgesetzt)

## Einrichtung

1. AMP: **Configuration → Instance Deployment → Configuration Repositories** `Kirakodo/Jarvis_AMP:main` eintragen, **Fetch**.
2. Instanz **Jarvis (OpenJarvis)** anlegen, unter **Configuration → Jarvis** ein HUD-Passwort (mind. 12 Zeichen) setzen.
3. **Update**, dann **Start**. Fertig bei `Jarvis ist bereit`.
4. Port 8765 TCP muss von außen erreichbar sein (AMP-Port, ggf. Firewall des Hosters).
5. In der AMP-Konsole stehen danach alle fertigen Adressen, zum Beispiel:
   ```
   Jarvis ist bereit: https://jarvis.example.com:8765
   ──── Jarvis 2.0.181 ────────────────────────────────────
     Erreichbar unter  https://jarvis.example.com:8765
                       https://203.0.113.10:8765
     Port (AMP)        8765
     Zertifikat        selbst erstellt, Fingerabdruck siehe unten
     Sprachmodell      qwen3.5:4b (Kontext 8192)
     …
     Zertifikat-Fingerabdruck SHA-256:
       AB:12:…
   ────────────────────────────────────────────────────────
   ```
   Der Port ist immer der in AMP eingestellte. Mehrere Adressen (Domain, IPv4, IPv6, Hostname) werden alle gezeigt.
   Eigene Domains trägst du unter **Configuration → Jarvis → Eigene Adressen** ein (mehrere mit Komma).
6. Handy/Browser: eine Adresse aus der Konsole öffnen, Warnung einmal bestätigen, mit HUD-Passwort anmelden.
   Als App aufs Handy: siehe [Android-App](#android-app-ohne-duckdns-ohne-fremde-dienste) oder [Handy-App im Browser](#handy-app-im-browser-pwa).

### Optional: echtes Zertifikat

Standardmäßig aus. Jarvis versucht nichts davon von selbst, nur wenn `JARVIS_DOMAIN` in `settings.env` aktiv ist.
Kostenlos über Let's Encrypt, erneuert sich alle 60 Tage selbst. Zwei Wege: DuckDNS (jeder Port) oder eigene Domain auf Port 443.

1. [duckdns.org](https://www.duckdns.org) öffnen, oben mit Google oder GitHub anmelden.
2. Bei **sub domain** einen Namen eintragen, zum Beispiel `jarvis-beispiel`, und **add domain** klicken.
3. Oben den **token** kopieren.
4. AMP → Instanz → **File Manager** → `jarvis/data/settings.env` öffnen und unten eintragen (ohne `#`):
   ```
   JARVIS_DOMAIN=jarvis-beispiel.duckdns.org
   DUCKDNS_TOKEN=der-kopierte-token
   ```
5. **Update**, dann **Restart**. In der Konsole steht danach:
   ```
   Jarvis ist bereit: https://jarvis-beispiel.duckdns.org:8765
   ──── Jarvis 2.0.181 ────────────────────────────────────
     …
     Zertifikat        Let's Encrypt für jarvis-beispiel.duckdns.org, gültig bis …
                       Erneuert sich automatisch. Kein Fingerabdruck nötig.
   ```
6. PC: nichts zu tun. Wer die alte Adresse (IP + Fingerabdruck) nutzt, bekommt weiter das eigene Zertifikat.
   Nur die neue Adresse liefert das echte Zertifikat. Optional kann der PC auf die neue Adresse wechseln
   (`remote.json`: neue `url`, `fingerprint` löschen, `jarvis-server.pem` löschen).

Die DuckDNS-Adresse wird bei jedem Start auf die aktuelle Server-IP gesetzt. Klappt das Zertifikat nicht,
startet Jarvis mit dem eigenen Zertifikat weiter, Details in `jarvis/data/logs/acme.log`.
#### Eigene Domain, ohne DuckDNS

Geht nur über Port **443**. Let's Encrypt prüft dann direkt auf diesem Port, beim Domain-Anbieter reicht ein A-Record.
Die Adresse wird damit `https://jarvis.example.com`, ohne Port dahinter.

1. Beim Domain-Anbieter für `example.com` die Subdomain `jarvis` anlegen.
2. Bei `jarvis` → **DNS** → **A-Record** → IPv4-Adresse des Servers (steht in der AMP-Konsole unter `Erreichbar unter`).
3. AMP → Instanz → **Configuration → Network** → Port von `8765` auf `443` ändern.
   Port 443 darf auf dem Server nicht belegt sein (z. B. vom AMP-Panel) und muss in der Firewall des Hosters offen sein.
4. In `jarvis/data/settings.env` eintragen (ohne `#`): `JARVIS_DOMAIN=jarvis.example.com`
5. **Update**, dann **Restart**. Die Konsole zeigt `Jarvis ist bereit: https://jarvis.example.com`.

Das Zertifikat erneuert sich alle 60 Tage selbst. Dabei ist Jarvis für etwa 30 Sekunden nicht erreichbar.
Bleibt Jarvis auf einem anderen Port als 443, geht ein echtes Zertifikat nur mit einem DNS-Dienst
(DuckDNS wie oben, dazu beim Domain-Anbieter ein CNAME `_acme-challenge.jarvis` → `jarvis-beispiel.duckdns.org`).

Andere DNS-Anbieter (z. B. Cloudflare) gehen über `JARVIS_DNS_PROVIDER` und deren Variablen in `settings.env`.

#### Eigenes Zertifikat vom Domain-Anbieter (z. B. STRATO SSL)

Für ein Zertifikat, das du beim Domain-Anbieter schon hast. Geht auf jedem Port (z. B. 8765), ohne DuckDNS.
Nachteil: Erneuern geht von Hand (Jarvis warnt 30 Tage vorher in der Konsole).

1. Beim Domain-Anbieter für die Subdomain (z. B. `jarvis.example.com`) einen **A-Record** auf die IPv4-Adresse des Servers setzen
   (steht in der AMP-Konsole unter `Erreichbar unter`).
2. AMP → Instanz → **File Manager** → `jarvis/data/settings.env`, unten eintragen (ohne `#`):
   `JARVIS_CERT_DOMAIN=jarvis.example.com`
3. **Update**, dann **Restart**. Die Konsole zeigt eine Zertifikatsanforderung (CSR) von
   `-----BEGIN CERTIFICATE REQUEST-----` bis `-----END CERTIFICATE REQUEST-----`.
   Sie liegt auch in `jarvis/data/tls/eigenes/jarvis.csr`. Der Schlüssel (`key.pem`) bleibt auf dem Server.
4. Beim Anbieter das SSL-Zertifikat der Subdomain zuweisen und die CSR komplett ins CSR-Feld kopieren
   (STRATO: Kunden-Login → **Domains** → **SSL-Verwaltung**, Schlüssellänge 2048 Bit ist schon richtig).
5. Wenn das Zertifikat fertig ist (STRATO: Details des Zertifikats), im File Manager in `jarvis/data/tls/eigenes/` anlegen:
   - `zertifikat.crt`: das Zertifikat
   - `zwischen.crt`: das Intermediate-Zertifikat (das Root-CA-Zertifikat darf mit hinein, muss aber nicht)
   Jeweils den ganzen Block mit `-----BEGIN CERTIFICATE-----` und `-----END CERTIFICATE-----` einfügen.
6. **Restart**. Die Konsole zeigt `Jarvis ist bereit: https://jarvis.example.com:8765` und
   in der Tafel darunter `Zertifikat  eigenes für jarvis.example.com, gültig bis …`. Passt etwas nicht, steht dort der Grund,
   und Jarvis läuft mit dem selbst erstellten Zertifikat weiter.
7. PC: in `remote.json` die neue Adresse eintragen, `fingerprint` löschen und `jarvis-server.pem` löschen.

Erneuern: beim Anbieter mit derselben CSR (`jarvis.csr`) neu ausstellen lassen, neue `zertifikat.crt` ablegen, **Restart**.
Ein neuer Schlüssel entsteht nur, wenn du den Ordner `jarvis/data/tls/eigenes/` löschst.
Solange das eigene Zertifikat fehlt, nutzt Jarvis Let's Encrypt (nur wenn `JARVIS_DOMAIN` gesetzt ist) oder das selbst erstellte.

### Jarvis auf einem weiteren PC installieren (Installationsdatei)

**Windows-PC:** Für jeden weiteren Windows-PC (Windows 10/11, auch ARM). Keine Administratorrechte nötig, alles landet in `%USERPROFILE%\.openjarvis`.

1. Am neuen PC herunterladen: [jarvis-setup.exe](https://github.com/Kirakodo/Jarvis_AMP/releases/download/pc-client/jarvis-setup.exe)
2. Doppelklick. Zeigt Windows „Der Computer wurde durch Windows geschützt“: **Weitere Informationen → Trotzdem ausführen**
   (die Datei ist nicht kostenpflichtig signiert).
3. Haken setzen: **Stimme „Thorsten“** (empfohlen) und optional **Mit Windows starten**.
4. Werte aus der AMP-Konsole eintragen: **Adresse** (Zeile `Jarvis ist bereit: https://…`) und **HUD-Passwort**.
   Fingerabdruck leer lassen: Das Setup zeigt ihn dir gleich an, du vergleichst ihn mit der Zeile
   `Zertifikat-Fingerabdruck SHA-256` in der AMP-Konsole und tippst `j`.
5. Ein Fenster zeigt den Fortschritt (7 Schritte, 5 bis 15 Minuten): Python, Spracherkennung, HUD, Stimme, Verknüpfungen.
   Am Ende startet Jarvis. Edge fragt nach dem Mikrofon: **Zulassen**.

Danach: Verknüpfung **Jarvis HUD** auf dem Desktop und im Startmenü. Updates kommen von selbst (wie am Haupt-PC).
Nochmal starten = reparieren (die Verbindung bleibt). Entfernen: **Einstellungen → Apps → Jarvis → Deinstallieren**
(das Gehirn auf dem Server bleibt).

Ohne .exe, in PowerShell: `& ([scriptblock]::Create((irm https://raw.githubusercontent.com/Kirakodo/Jarvis_AMP/main/client/install-jarvis.ps1)))`
(fragt alles im Fenster ab). Protokoll: `%USERPROFILE%\.openjarvis\launcher\install.log`.

Technik: `client/install-jarvis.ps1` (Python 3.12 aus dem offiziellen NuGet-Paket nach `.openjarvis\python312`,
Pakete in `.openjarvis\venv` bzw. `tts\.venv`, Stand von GitHub mit `VERSION`), `client/uninstall-jarvis.ps1`,
`client/installer/jarvis-setup.iss` (Inno Setup). Gebaut und auf echtem Windows getestet von
`.github/workflows/pc-installer.yml`, bei jeder Änderung in `client/`. Handy: [jarvis.apk](https://github.com/Kirakodo/Jarvis_AMP/releases/download/android-app/jarvis.apk).

**Linux-PC** (Ubuntu, Debian, Mint, Raspberry Pi OS 64 Bit, Fedora, Arch; x64 und ARM):

1. Terminal öffnen (Strg+Alt+T) und einfügen:
   `curl -fsSL https://raw.githubusercontent.com/Kirakodo/Jarvis_AMP/main/client/install-jarvis.sh | bash`
2. Fehlen Python-Pakete, fragt es einmal nach deinem Linux-Passwort (sudo).
3. Adresse und HUD-Passwort aus der AMP-Konsole eingeben, Fingerabdruck vergleichen, `j`.
4. 7 Schritte wie unter Windows. Danach **Jarvis HUD** im Anwendungsmenü und auf dem Desktop.
   Mit `… | bash -s -- --autostart` startet Jarvis zusätzlich mit dem Desktop.

Das HUD öffnet sich als eigenes Fenster in Chromium, Chrome, Edge oder Brave (sonst im Standardbrowser).
Entfernen: `~/.openjarvis/launcher/install-jarvis.sh --uninstall`. Technik: `client/install-jarvis.sh`, Starter `client/start-jarvis.sh`
(startet HUD + Stimme, spielt bei kaputtem Update die Sicherung zurück). Nur Fernsteuerung eines Raspberry Pi: siehe [Fernsteuerung](#fernsteuerung-wie-teamviewer).

### PC (Spracherkennung lokal, nur Text zum Server)

In `%USERPROFILE%\.openjarvis\`:

- `hud\hud_server.py` durch `server/hud/hud_server.py` aus diesem Repo ersetzen.
- Ordner `server/hud/assets/` nach `hud\assets\` kopieren und `server/hud/index.html` nach `hud\` (Logo, Schriften, neuer Look, Gehirn).
- `launcher\start-jarvis-remote.ps1`, `launcher\install-shortcuts.ps1` und `launcher\jarvis.ico` aus `client/` ablegen.
- Verknüpfung anlegen (ohne sichtbares Fenster, mit Icon): in PowerShell
  `powershell -NoProfile -ExecutionPolicy Bypass -File "$env:USERPROFILE\.openjarvis\launcher\install-shortcuts.ps1"`
  (mit `-Autostart` zusätzlich im Autostart). Die Verknüpfung startet den Starter so:
  Ziel `%SystemRoot%\System32\conhost.exe`, Argumente
  `--headless "%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe" -NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File "%USERPROFILE%\.openjarvis\launcher\start-jarvis-remote.ps1"`.
  Alte Verknüpfungen (direkt `powershell.exe`) stellt der Starter beim nächsten Start selbst um.
- Python (die `.venv` in `%USERPROFILE%\OpenJarvis`) gehört nach `%USERPROFILE%\…`, **nicht** nach AppData,
  siehe [PC-Client: Fehlerbehebung](#pc-client-fehlerbehebung).
- `remote.json` mit den Werten aus der AMP-Konsole (Adresse und Fingerabdruck kopieren):
  ```
  { "url": "https://jarvis.example.com:8765", "password": "dein HUD-Passwort", "fingerprint": "AB:12:…" }
  ```
  Beim ersten Start holt der PC das Server-Zertifikat, prüft es gegen den Fingerabdruck und pinnt es
  als `jarvis-server.pem`. Passt es nicht, startet das HUD nicht.
  Der Fingerabdruck bleibt gleich, solange `jarvis/data/tls/` nicht gelöscht wird.
- Nur mit optionalem echtem Zertifikat: `fingerprint` weglassen und `jarvis-server.pem` löschen.

### Vollbild

- Oben rechts im HUD schaltet der Knopf neben dem Zahnrad Vollbild an und aus.
- **Einstellungen → Anzeige → Immer im Vollbild starten**: gilt je Gerät. Am PC öffnet die Verknüpfung das HUD dann
  im Kiosk-Modus von Edge, ohne Taskleiste und Fensterknöpfe. Der Mauszeiger verschwindet nach 3 Sekunden ohne Bewegung.
  Schließen mit **Alt+F4**. Wirkt ab dem nächsten Start über die Verknüpfung.
- Am Handy startet das Vollbild beim ersten Tippen (Browser erlauben es erst dann). iPhone-Safari kann kein Vollbild für Webseiten.

### HUD-Fenster am PC

- Das HUD öffnet sich **wie zuletzt**: gleicher Bildschirm, gleicher Platz, gleiche Größe, maximiert oder Vollbild (F11).
  Auch die zuletzt offene Funktion mit ihrem Reiter und alle Anzeige-Fenster sind wieder da. Beim allerersten Start
  öffnet es sich maximiert auf dem Hauptbildschirm.
- Jarvis merkt sich den Platz je Bildschirm-Anordnung. Ist ein Bildschirm abgesteckt, kommt das HUD auf einen vorhandenen.
- Es gibt nur **ein** HUD-Fenster. Ein zweiter Klick auf die Verknüpfung (oder Autostart plus Klick) holt das offene HUD
  nach vorne, statt ein neues zu öffnen.
- Wird das HUD im selben Browser ein zweites Mal geöffnet, zeigt das neue Fenster nur „Jarvis ist schon offen"
  (damit nicht zwei Fenster aufs Wachwort hören). **Hier weitermachen** dort holt Jarvis in dieses Fenster.

### Mini-Modus (nur am PC)

- Oben rechts im HUD, links neben dem Vollbild-Knopf: **Mini-Modus**. Das HUD-Fenster verschwindet, Jarvis bleibt als
  kleiner Kreis unten rechts über der Taskleiste. Wachwort, Stimme und Erinnerungen laufen weiter.
- Der Kreis leuchtet je nach Zustand: Cyan = bereit, Grün = hört zu, Violett = denkt nach, hell pulsierend = spricht,
  Orange = HUD-Dienst nicht erreichbar. Antworten erscheinen kurz als Sprechblase daneben (Klick schließt sie).
- **Ziehen** verschiebt den Kreis (die Stelle wird gemerkt), **Klick** holt das HUD zurück.
  **Rechtsklick**: Jarvis öffnen, Dokument einlesen…, Letztes Dokument öffnen, Zurück in die Ecke, Jarvis beenden.
- **Dokumente auf den Kreis ziehen** (z. B. aus dem Explorer oder vom Desktop): Der Kreis leuchtet hell, Jarvis liest die
  Datei ein und fragt per Sprechblase, ob er sie zusammenfassen soll. **Klick auf die Sprechblase** öffnet das
  [Dokument-Fenster](#dokument-fenster) als eigenes Fenster. Der Mini-Modus bleibt dabei an.
- Die Verknüpfung „Jarvis HUD" holt ein laufendes HUD ebenfalls zurück (auch aus dem Mini-Modus).
- Technik: `hud/assets/jarvis-mini.ps1` (Windows Forms, keine Installation nötig), Position in `hud/mini.json`.

### Stream Deck (nur am PC)

- Tasten können Jarvis bedienen: Aktion **Webseite**, Adresse eintragen, Haken bei „Im Hintergrund aufrufen“ (kein Browser).
- `http://127.0.0.1:8765/local/taste?ask=Wie wird das Wetter` stellt eine Frage, `?run=mem` öffnet ein Fenster (Name der Funktion),
  `?act=` kann `mic` (Sprechen), `still`, `stumm`, `zuhoeren`, `neu` (neuer Chat) und `zu` (alle Fenster schließen).
- Mit dem Plugin **DevSven Status** (`python extras/streamdeck/bauen.py`, Datei doppelklicken) zeigen Tasten den echten Stand: PC-Ton, Mikrofon,
  einzelne Programme, Musik und Video, Jarvis und Geräte aus Home Assistant. PC-Ton und Medien gehen auch ohne Jarvis.
- Dasselbe Plugin hält das automatische Umschalten am Leben: Zieht ein Store-Programm (z. B. Claude) beim Update in einen neuen Ordner um,
  verknüpft es das Profil meist nach 5, spätestens nach 30 Minuten neu. Dafür muss im Stream-Deck-Programm unter Einstellungen → KI die Schnittstelle an sein.
  Umgeschaltet wird nur, wenn das Fenster des Stream-Deck-Programms geschlossen ist.
- Das Jarvis-Fenster muss offen sein (auch im Mini-Modus oder verdeckt), sonst zeigt die Taste ein Warndreieck.
- Es gilt dasselbe wie beim Tippen im HUD, auch die Rückfragen. Webseiten und andere Geräte können die Tasten nicht auslösen.

### Dokument-Fenster

Fast jede Datei bis 25 MB einfach auf Jarvis ziehen (nur Programme wie `.exe` lehnt er ab):

| Art | Formate |
| --- | --- |
| Dokumente | PDF, Word (`.docx`, alt `.doc`), OpenDocument (`.odt`), RTF, Text, Markdown, E-Books (`.epub`) |
| Tabellen | Excel (`.xlsx`, alt `.xls`), `.ods`, CSV/TSV |
| Präsentationen | PowerPoint (`.pptx`, alt `.ppt`) mit Sprechernotizen, `.odp` |
| Mails | `.eml`, Outlook `.msg` |
| Bilder | JPG, PNG, WEBP, GIF, BMP, TIFF, HEIC (iPhone), AVIF: Beschreibung durch die KI plus Texterkennung |
| Audio und Video | MP3, WAV, M4A, OGG, MP4, MOV, WEBM: Beschreibung und Abschrift (braucht Gemini-Schlüssel, höchstens 18 MB) |
| Sonstiges | Code- und Konfig-Dateien, jede andere Textdatei. Unbekannte Formate: Jarvis liest, was an Text drin ist |

**Gescannte PDFs** (nur Bilder, kein Text drin, z. B. ein eingescannter Aushang): Jarvis schickt jede Seite als Bild an
die externe KI (Claude, ChatGPT … oder Gemini direkt als PDF) bzw. an das lokale Bild-Modell und lässt den Text wörtlich
abschreiben. Ohne KI nimmt er die Texterkennung (Tesseract), falls installiert. Höchstens 30 Seiten (`JARVIS_SCAN_PAGES`).
Fotos von Briefen oder Rechnungen werden genauso vollständig abgeschrieben.

Alte Office-Formate (`.doc`, `.xls`, `.ppt`) liest Jarvis am besten, wenn auf dem Server LibreOffice oder antiword installiert ist, sonst nimmt er die lesbaren Textstücke.

So geht's:

- **Am PC im Mini-Modus** auf den Kreis unten rechts (siehe oben).
- **Im normalen HUD** irgendwohin ins Fenster. Unten rechts fragt Jarvis „Soll ich es dir zusammenfassen?“, **Öffnen** zeigt das Fenster.
- Später wieder öffnen: **Gedächtnis → Dateien und Fotos → Öffnen**.

**Links:** Einen Link in die Unterhaltung schreiben, egal mit welchen Worten (auch ganz ohne Text oder nur `www.…`), aufs HUD oder den Mini-Kreis
ziehen, im Dokument-Fenster **+ Link** oder am Handy aus dem Browser an Jarvis teilen. Jarvis liest die Seite (nur den
Hauptinhalt, ohne Menüs), beantwortet die Frage bzw. fasst sie zusammen und bietet **Öffnen** und **Ins Gedächtnis** an.
Rückfragen („Und was kostet das Parken?“) kennen die Seite noch, Links und angehängte Dateien gehen auch zusammen.
Seiten, deren Text erst im Browser entsteht (viele Shops und Ticket-Seiten), öffnet der Server unsichtbar in einem eigenen
Browser (kommt mit Crucible mit, sonst Chrome/Chromium oder `JARVIS_BROWSER`). Klappt auch das nicht, sucht Jarvis im Internet
nach dem Inhalt und sagt dazu, warum die Seite selbst nicht ging. Roboter-Prüfungen umgeht er nicht.
Datei-Links (PDF, Word, Bilder …) werden wie hochgeladene Dateien gelesen, YouTube-Videos mit Gemini-Schlüssel angesehen,
ohne Schlüssel liest Jarvis Beschreibung, Kapitel und Untertitel.
Freigabe-Links von OneDrive (auch 1drv.ms), SharePoint, Google Drive und Dropbox lädt Jarvis direkt als Datei. Die Freigabe
muss auf „Jeder mit dem Link“ stehen.
Seiten, die eine Anmeldung brauchen, und Adressen im Heimnetz kann Jarvis nicht abrufen.

### OneDrive

Jarvis kann dein ganzes OneDrive (oder nur bestimmte Ordner) direkt lesen und daraus lernen, auch wenn der PC aus ist.
Er liest nur, ändert nichts. Einrichtung unter **Einstellungen → Zugangsdaten → OneDrive** (einmalig, etwa 10 Minuten):

1. Microsoft verlangt für eigene Apps ein kostenloses Azure-Konto. Falls nötig auf azure.microsoft.com/free mit deinem
   Microsoft-Konto anlegen (App-Registrierungen kosten nichts).
2. Auf entra.microsoft.com → **App-Registrierungen → Neue Registrierung**: Name „Jarvis“, Kontotyp mit
   „persönliche Microsoft-Konten“, Umleitungs-URI leer lassen.
3. **Authentifizierung → Öffentliche Clientflows zulassen = Ja**, speichern.
4. **API-Berechtigungen → Berechtigung hinzufügen → Microsoft Graph → Delegiert → Files.Read**.
5. Die **Anwendungs-ID (Client)** im HUD eintragen, **Speichern**, **Mit Microsoft verbinden…**.
6. Den angezeigten Code auf microsoft.com/devicelogin eingeben und zustimmen (geht auch am Handy).

Danach holt Jarvis jede Stunde neue und geänderte Dateien (je Durchgang bis zu 20, die neuesten zuerst; solange noch
welche warten, alle 10 Minuten). Sie stehen unter **Dateien** mit „OneDrive“ und im Gedächtnis, samt Ort in OneDrive.
Gelöschte Dateien vergisst er wieder. Einstellbar: nur bestimmte Ordner, Ordner auslassen, vorhandene Dateien ja/nein,
Fotos ja/nein, Anzahl und Abstand. **Fotos liest** nur die KI auf deinem Server (kostet nichts pro Foto, dauert länger).
Umstellen auf Internet-KIs wie Claude: in den Einstellungen, in der Karte unter **Gedanken** oder per Sprache („Lies die
OneDrive-Fotos mit Claude“, „Lies die OneDrive-Fotos lokal“). Schafft deine KI ein Foto nicht, versucht Jarvis es später
noch einmal, statt es ins Internet zu geben. Wie weit das Einlesen ist, steht fest oben unter **Gedanken** in der Karte **OneDrive
einlesen** (gelernt, offen, Prozent, Restzeit samt Pausen, nächster Durchgang, **Jetzt weiterlesen**) oder per Sprache:
„Wie weit bist du mit OneDrive?“. Im Gespräch: „Such in meinem OneDrive nach Steuer“, „Lern die Datei …“.

**Mehrere Dateien auf einmal:** Beliebig viele Dateien gleichzeitig ziehen (am PC auch einen ganzen Ordner auf den Kreis,
höchstens 100 Dateien), am Handy über **Mehr → Dokument** mehrere auswählen oder aus einer App mehrere teilen. Im Fenster
steht oben eine Liste aller Dateien (Haken = im Gedächtnis), **+ Dateien** fügt weitere hinzu, **Alle ins Gedächtnis**
lernt alle auf einmal (wartet, bis jede eingelesen ist). Im HUD geht das auch direkt aus dem Hinweis unten rechts.

Das Fenster zeigt links die **Beschreibung** (Was ist das, Zusammenfassung, wichtigste Punkte, Daten/Fristen/Beträge,
Was ist zu tun) und rechts **Fragen zum Dokument** (freie Frage oder Schnellknöpfe). Jarvis antwortet nur aus dem
Dokument und sagt, wenn etwas nicht drinsteht. Ein weiteres Dokument kann direkt ins Fenster gezogen werden.

**Ins Gedächtnis** (Knopf oben): Erst damit lernt Jarvis den Inhalt dauerhaft. Danach kennt er das Dokument auch in
normalen Gesprächen („Was stand in der Rechnung von …?“) und im Gehirn. Ein zweiter Klick nimmt es wieder heraus,
die Datei selbst bleibt. Zusätzlich zieht Jarvis einzelne Fakten heraus (z. B. Adresse, Miete, Nebenkosten, Vermieter,
Verträge, Fristen), die im Gehirn am Dokument hängen. Passwörter, PINs und IBAN werden dabei nicht gespeichert.
Schon früher gelernte Dokumente bekommen ihre Fakten nach und nach automatisch (alle 5 Minuten bis zu 2 Dokumente). Hinweis: „Lernen“ heißt hier Gedächtnis (Abschnitte mit Suche nach Bedeutung), das Sprachmodell
selbst wird nicht neu trainiert. Über das Gedächtnis-Fenster hochgeladene Dateien lernt Jarvis wie bisher sofort.

Technik: Seite `/doc` (`server/hud/assets/doc.html`), Dienste `/j/files/<id>` (Infos), `…/details` (Beschreibung,
wird gespeichert), `…/ask` (Fragen), `…/learn` (Gedächtnis an/aus). Der ausgelesene Text liegt neben der Datei in `jarvis/data/files/`.

### Gedanken (Aufgaben aufteilen)

Jarvis teilt größere Aufgaben in einzelne **Gedanken** auf und arbeitet sie gleichzeitig ab.

1. In der Unterhaltung auf die **Büroklammer** tippen und Dateien wählen (oder im Dokument-Fenster **Aufgabe stellen**).
   Die Dateien stehen als Kärtchen über dem Eingabefeld.
2. Aufgabe schreiben, z. B. „Wie viel muss ich insgesamt zahlen?“, und senden.
3. Jarvis zeigt die Gedanken live in der Antwort: bei 5 Dateien 5 × **lesen**, 5 × **verarbeiten** (jeder wartet auf
   „seine“ Datei) und 1 × **zusammenführen**. Ein Tipp auf einen Gedanken zeigt sein Ergebnis.
4. Die fertige Antwort steht darunter, der erste Satz wird vorgelesen. Der Stopp-Knopf bricht alle Gedanken ab.

Menüpunkt **Gedanken** (oben im HUD, am Handy unter Mehr; die Zahl zeigt laufende Aufgaben): alle Aufgaben wie eine
Thread-Liste, oben was gerade läuft (mit Fortschritt) und welche Dateien gerade eingelesen werden, darunter die fertigen.
Antippen zeigt jeden Gedanken mit Ergebnis und die Antwort. Laufende lassen sich **pausieren** (laufende Schritte
werden noch fertig, neue starten nicht), **fortsetzen** oder **beenden** (es wird nicht mehr daran gearbeitet),
fertige löschen (einzeln oder „Fertige entfernen“). Per Sprache: „Pausiere den Gedanken“, „Mach mit dem Gedanken
weiter“, „Beende den Gedanken“ (mit „alle“ für alle laufenden).

**Fortschritt und Restzeit:** Jeder laufende Gedanke zeigt einen Balken, Prozent und die geschätzte Restzeit mit Uhrzeit.
Gemessen wird am Tempo (z. B. 6 von 20 Dateien), sonst geschätzt aus früheren gleichen Arbeiten („ca.“). Gibt es noch
keine Erfahrung, steht dort „Restzeit noch unbekannt“. Per Sprache: „Wie weit bist du mit den Gedanken?“.

**Wartet aufs Einlesen:** Startet der Server mitten im Einlesen neu, liest Jarvis die übrigen Dateien danach von selbst weiter,
eine nach der anderen. Antippen zeigt Platz in der Reihe und Restzeit, dazu **Jetzt einlesen** und **Nicht einlesen**.

Ohne Dateien: Lange Aufgaben (z. B. mit Aufzählung, „vergleiche …“, „plane …“) oder Nachrichten, die mit „Aufgabe:“
beginnen, plant die KI in bis zu 8 Schritte, auch mit Websuche und Schritten, die auf andere warten. Lohnt sich das
nicht, antwortet Jarvis ganz normal. Einstellungen → Gedächtnis und Lernen → **Gedanken**: „nur bei Dateien“ und wie
viele Gedanken gleichzeitig laufen (Standard 4, weniger bei Fehler 429 der KI). Angehängte Dateien kommen nicht
automatisch ins Gedächtnis. Technik: `/j/tasks` (Tabellen `tasks`, `thoughts` in `jarvis.db`).

**Gerät getrennt? Jarvis arbeitet weiter.** Gedanken laufen auf dem Server, egal ob das Gerät noch verbunden ist.
Auch eine normale Antwort bricht nicht mehr ab, wenn die Verbindung reißt (Handy gesperrt, WLAN weg, Seite neu
geladen): Nach 2 Sekunden läuft sie als Gedanke „Antwort für <Gerät>: …“ weiter. Ist sie fertig, steht sie im
Verlauf, das Gerät bekommt sie beim nächsten Verbinden nachgereicht („Antwort nachgereicht“), und ist es dann noch
weg, kommt eine kurze Push-Nachricht. Der Stopp-Knopf beendet die Antwort dagegen wirklich. Technik:
`/j/chat/late` (abholen), `/j/chat/stop`.

**Weiter fragen, während Jarvis arbeitet.** Jarvis ist noch beschäftigt (z. B. „Spricht mit Home Assistant…“)? Einfach
die nächste Frage tippen oder sagen. Steht Text im Eingabefeld, wird der Stopp-Knopf wieder zum Senden-Knopf. Die
laufende Aktion läuft dann als Gedanke weiter (im Chat steht „⏳ … läuft als Gedanke weiter“), die neue Frage wird
sofort beantwortet. Ist der Gedanke fertig, kommt seine Antwort unten in den Chat, mit der Überschrift
„Zu „…“:“. Per Sprache geht das mit dem Wachwort („Jarvis, …“), im Sprach-Gespräch auch ohne. Stoppen: Stopp-Knopf bei
leerem Feld, „Stopp“ tippen oder sagen. Technik: `/j/chat/detach`, Ereignis `detached` im Stream.

**Alles, was Jarvis von selbst tut, steht auch dort** (markiert mit „⚙ von selbst“): 3D-Modell bauen (mit Fortschritt
Fotos vorbereiten → Modell bauen → druckfertig machen), Dateien und Links einlesen, Lernläufe (Gedächtnis ordnen,
aus Kalender/Home Assistant lernen), Tagebuch, neue Mails prüfen, Home-Assistant-Gewohnheiten, Zuhör-Auswertung,
Vorschläge ausführen, Routinen und jeder Werkzeug-Aufruf (in einer Routine als Teil-Gedanken). Alle lassen sich
**pausieren** (Jarvis hält vor dem nächsten KI-Aufruf an, gestartete Programme wie die Photogrammetrie werden
eingefroren) und **beenden**. Kurze Routine-Läufe ohne Ergebnis (z. B. Lernlauf ohne Neues) verschwinden wieder,
damit die Liste nicht vollläuft; es bleiben höchstens 150 selbst gestartete Gedanken. Updates am PC laufen am PC
und erscheinen dort nicht.

### Android-App (ohne DuckDNS, ohne fremde Dienste)

Eigene Android-App: verbindet sich direkt mit der IP und dem Port aus der AMP-Konsole und prüft das
eigene Zertifikat über den Fingerabdruck (wie der PC). Kein DuckDNS, kein Let's Encrypt nötig.

Installieren:

1. Am Handy diesen Link öffnen: https://github.com/Kirakodo/Jarvis_AMP/releases/download/android-app/jarvis.apk
   (oder im HUD **Mehr → Als App** auf einem Android-Handy).
2. Falls Android fragt: **Einstellungen → Installation aus dieser Quelle erlauben**, zurück, **Installieren**.
3. App **Jarvis** öffnen. Adresse aus der AMP-Konsole eintippen, z. B. `203.0.113.10:8765`, **Prüfen**.
4. Den angezeigten Fingerabdruck mit der AMP-Konsole vergleichen (Zeile „Zertifikat-Fingerabdruck SHA-256“).
   Genau gleich: **Stimmt überein, speichern**. Man kann ihn auch vorher ins zweite Feld einfügen, dann prüft die App selbst.
5. Mit dem HUD-Passwort anmelden. Die App bleibt angemeldet.

Was die App kann: ganzes HUD wie im Browser, Mikrofon/Kamera/Standort (Android fragt einmal), **Teilen → Jarvis**
aus jeder App (Dateien, Fotos, Text, Links), Kurzbefehle (lange aufs Symbol drücken: Sprechen, Kacheln, Dokument,
Verbindung), Display wach halten beim Wachwort. Neues Zertifikat auf dem Server: lange aufs Symbol → **Verbindung**, neu prüfen.

**Widget „Kurzbefehle“**: links der Jarvis-Kern (Farbe = Verbindung, antippen = Sprechen), rechts bis zu 5 frei wählbare
Knöpfe. Jeder Knopf öffnet einen eigenen Startbildschirm im Vollbild, so wie der Chat: Zuhören, Kamera, Dokument,
Gedächtnis, Gedanken, Verlauf, Gehirn, Weltblick, 3D-Scan, Stimme, Einstellungen. Unten ist immer die Jarvis-Leiste
(Tippen, Mikro, Live), oben ✕ führt zurück zu Jarvis. Ist das Widget nur eine Zeile hoch, zeigt es die Knöpfe nebeneinander.

**Als Sprachassistent** (statt Google Assistant/Gemini): in der App **Mehr → Assistent → Handy-Einstellungen öffnen**,
dann **Standard-App für digitalen Assistenten → Jarvis**. Danach startet Jarvis beim langen Drücken der Seiten- oder
Home-Taste (oder Wischen aus der unteren Ecke) und hört sofort zu. Auch die Taste am Headset (Sprachbefehl) öffnet Jarvis.
Ein „Hey Jarvis“ bei ausgeschaltetem Display gibt es nicht, das dürfen nur System-Assistenten.

**Im Hintergrund:** Nach dem ersten Öffnen läuft Jarvis als Dienst weiter (dauerhafte Benachrichtigung „Jarvis ist verbunden“)
und meldet die Werte des Handys (Akku, RAM, Speicher, Netz) an den Server (Display an: jede Minute, Display aus: alle
15 Minuten), auch bei geschlossener App und nach einem Neustart. **Komplett beenden:** Mehr → **App beenden**, im Kreis-Menü **Jarvis beenden** oder **Beenden** in der
Benachrichtigung. Dann sind Fenster, Kreis, Wachwort und Dienst aus, auch nach einem Neustart, bis du die App wieder öffnest.
**Zurück-Taste:** schließt erst die offene Rückfrage, das Mehr-Menü oder Fenster, dann geht es zum Chat, danach in den Hintergrund. Falls das Handy den Dienst
trotzdem beendet: Einstellungen → Apps → Jarvis → Akku → **Nicht eingeschränkt**.

**Strom sparen im Standby:** Ist die App eine Minute zu und läuft nichts mehr (Musik, Aufnahme, Antwort, Wecker …), schläft die
Oberfläche. Offen bleibt nur eine einzige Verbindung zum Server, die sich höchstens alle paar Minuten erneuert. Darüber weckt der Server
die App sofort für Meldungen, Wecker, Ansagen, Diagnose und Fernsteuerung. Am meisten Strom kostet das **Wachwort im Hintergrund**,
weil dafür das Mikrofon anbleibt. In der Ruhezeit geht es ganz aus und danach von selbst wieder an.

**Schwebender Kreis** (Mehr → **Kreis**): Android fragt einmal nach „Über anderen Apps einblenden“. Danach schwebt der
Jarvis-Kreis über allen Apps, sobald du Jarvis verlässt. Ziehen = verschieben. Tippen = Menü: **Sprechen**,
**Bildschirm zeigen**, **Jarvis öffnen**, **Kreis ausblenden** (bis zum nächsten Öffnen).

**Bildschirm zeigen**: im Kreis-Menü. Android fragt jedes Mal „Jetzt starten“, dann geht ein Bild des Bildschirms
an Jarvis (wie Teilen eines Screenshots) und Jarvis öffnet sich mit der Frage „Was siehst du auf meinem Bildschirm?“.

**Wachwort im Hintergrund** (Mehr → **Wachwort im Hintergrund**): hört auch bei geschlossener App und ausgeschaltetem
Display auf „Jarvis …“ (gleiches Wachwort, gleiche Ruhezeit wie im HUD). Sprache geht wie im HUD zur Erkennung an den
eigenen Server (`/stt`). Braucht Mikrofon und „Über anderen Apps einblenden“, zeigt dauerhaft das Mikro-Symbol
und kostet Akku. Nach einem Neustart des Handys startet es erst wieder, wenn Jarvis einmal geöffnet wurde (Android-Regel).

**KI auf diesem Handy** (Einstellungen → **KI auf diesem Handy**): Ab 8 GB Arbeitsspeicher und einem Prozessor ab etwa 2018 rechnet
ein kleines Sprachmodell (Gemma 4 E2B, Apache 2.0, mit [llama.cpp](https://github.com/ggml-org/llama.cpp), MIT) direkt in der App.

- Es lädt einmal 2,6 GB, von selbst nur im WLAN. Danach misst das Handy, mit wie vielen Prozessor-Kernen es am schnellsten schreibt.
- **Automatisch:** Einfache Fragen (Übersetzen, Begriffe erklären, „Warum …?“, Unterschiede, Ideen) beantwortet das Handy selbst, wenn es schnell genug ist.
  Alles mit deinen Daten, Geräten, aktuellen Infos, Bildern oder Programmieren geht weiter an den Server, ebenso alles, was das Handy nicht sicher weiß.
- **Nur ohne Verbindung:** Das Handy antwortet nur, wenn der Server nicht erreichbar ist. **Aus:** nie, es lädt dann auch nichts.
- Ohne Verbindung liest die Stimme vom Handy vor (Android-Sprachausgabe, klingt anders als Jarvis). Fragen musst du tippen, denn die Spracherkennung
  läuft auf dem Server. Die App geht auch auf, wenn der Server beim Öffnen nicht erreichbar ist: Die Oberfläche kommt dann aus einer Kopie auf dem Handy
  (`Kopie.java`). Ist der Server wieder da, lädt Jarvis von selbst neu.
  Antworten vom Handy landen im Verlauf, sobald der Server wieder da ist.
- Nach 5 Minuten Ruhe, 1 Minute im Hintergrund oder bei knappem Speicher gibt die App den Arbeitsspeicher frei. Bei Hitze pausiert sie, im Energiesparmodus geht nur der Weg ohne Verbindung.
- Sprache: „Handy-KI an/aus“, „Handy-KI nur ohne Verbindung“, „Lade die Handy-KI“, „Wie schnell ist die Handy-KI?“.
- Code: `HandyKi.java`, `KiLokal.java`, HUD-Modul `HKI`. Tests: `tests/app_ki_test.py`, `tests/app_ki_hud_test.js`, im Emulator `tests/app_ki_emulator_test.py`.

Selten Updates nötig: Die App ist nur ein Fenster mit Zertifikat-Prüfung. Alles andere kommt vom Server,
neue HUD-Funktionen gehen also ohne App-Update. Das HUD sieht die App an `window.JarvisApp`
(`api()` (4), `version()`, `openAssistantSettings()`, `features()`, `setFeature(name, an)`, `setPref("wake", json)`, `notify(titel, text)`, `vibrate(ms)`, `keepScreenOn(an)`, `openExternal(url)`, `toast(text)`, `openSetup()`).

Bauen: GitHub Actions **Android-App** (`.github/workflows/android-app.yml`, Code in `android/`) baut bei jeder Änderung
in `android/` und legt die APK im Release `android-app` ab. Damit sich Updates über die alte App installieren lassen,
braucht es immer denselben Schlüssel: Secret `JARVIS_KEYSTORE_B64` (Schlüsseldatei als Base64, Passwort `jarvis-app`,
Alias `jarvis`; anderes Passwort über Secret `JARVIS_KEYSTORE_PASS`). Schlüsseldatei gut aufheben, ohne sie gehen keine Updates.
Zusätzlich auf die eigene Website (Strato, per SSH wie bei ChallengeMe): Secrets `SSH_HOST`, `SSH_USER`, `SSH_PASSWORD`
und `JARVIS_WEB_DIR` (Ordner vom SSH-Startordner aus, z. B. `Key/Jarvis`). Dann liegt die APK zusätzlich unter
`<Ordner>/downloads/jarvis.apk` (mit `.htaccess` für den richtigen Dateityp und `version.txt`).

### Handy-App im Browser (PWA)

Jarvis läuft auf dem Handy als App auf dem Startbildschirm, ohne App-Store. Einrichten:

1. Am Handy im Browser (Android: Chrome, iPhone: Safari) eine Adresse aus der AMP-Konsole öffnen,
   z. B. `https://203.0.113.10:8765`. Bei eigenem Zertifikat die Warnung einmal bestätigen.
2. Auf der Anmeldeseite das HUD-Passwort eingeben. Das Gerät bleibt angemeldet (Cookie, 180 Tage,
   Einstellung `JARVIS_SESSION_DAYS`), auch nach dem Schließen.
3. Unten auf **Mehr → Als App** tippen und der Anleitung folgen
   (Android: **⋮ → App installieren / Zum Startbildschirm hinzufügen**, iPhone: **Teilen → Zum Home-Bildschirm**).
4. Jarvis ab jetzt über das neue Symbol starten. Es öffnet sich ohne Adresszeile.

Hinweis: Mit dem eigenen (selbstsignierten) Zertifikat legt Android eine Verknüpfung an, die im Browser öffnet.
Ein eigenes App-Fenster gibt es erst mit echtem Zertifikat (siehe [Optional: echtes Zertifikat](#optional-echtes-zertifikat)).

Bedienung am Handy (untere Leiste):

| Knopf | Was passiert |
|---|---|
| Jarvis | Kern und Unterhaltung |
| Mikrofon (Mitte) | einmal tippen zum Sprechen, nochmal tippen zum Senden |
| Kacheln | alle eingeschalteten Kacheln untereinander (Systeme, Wetter, Kalender, Mails, Home Assistant …) |
| Gedächtnis | Gedächtnis prüfen und bearbeiten, Zähler für neue Einträge |
| Mehr | Verlauf, Wissen, Stimme, Einstellungen, Vollbild, Als App, Dokument, Bildschirm, Display an, PC-Ansicht, Neu laden, Abmelden |

PC-Funktionen am Handy:

| PC | Handy |
|---|---|
| Layout bearbeiten | **Kacheln → Anpassen**: mit ▲▼ sortieren, Schalter = anzeigen. Eigene Liste nur fürs Handy, das PC-Layout bleibt gleich |
| Drag & Drop aufs HUD | **Mehr → Dokument** öffnet das Dokument-Fenster. In anderen Apps **Teilen → Jarvis** (Dateien, Fotos, Text, Links) |
| Mini-Modus | Lange aufs App-Symbol drücken: **Sprechen**, **Kacheln**, **Dokument öffnen** |
| Wachwort | Geht, solange die App offen ist. Das Display bleibt dann automatisch an. Kommst du zurück in die App, startet das Mikrofon neu |
| Bildschirm teilen | Geht nur, wenn der Browser es kann (meist nicht). Sonst Screenshot über **Dokument** oder **Teilen → Jarvis** |
| Ordner-Abgleich, Autostart, Selbst-Update | Nicht nötig: der PC füllt das Gedächtnis auf dem Server, das Handy sieht es. Neue Oberflächen lädt das Handy von selbst |

Grenzen: Im Hintergrund oder bei ausgeschaltetem Display darf ein Browser nicht zuhören, auch nicht als installierte App.
Ein schwebender Kreis über anderen Apps geht nur mit einer echten Android-App. **Teilen → Jarvis** und die Kurzbefehle
gibt es nur bei installierter App mit echtem Zertifikat (Android). Ziel von „Teilen“ ist `POST /share`.

**Einstellungen → Anzeige → Handy-Modus**: Automatisch (Standard, an bei Handys und schmalen Fenstern), An oder Aus.
**Abmelden** löscht die Anmeldung auf diesem Gerät. Ein neues HUD-Passwort meldet alle Geräte ab.

Technik: `/manifest.webmanifest`, Symbole in `server/hud/assets/` (`icon-192.png`, `icon-512.png`,
`icon-maskable-512.png`, `apple-touch-icon.png`), Anmeldeseite `/login`, `/logout`, Cookie `jarvis_session`
(HMAC aus zufälligem Schlüssel `jarvis/data/session.key` und Passwort). Ohne Anmeldung erreichbar sind nur Manifest,
App-Symbole, Schriften und die Anmeldeseite.

### Spracheingabe (PC)

- Wachwort: „Jarvis, …“ sagen (Ohr-Knopf an). Oder Mikrofon-Knopf bzw. **Strg+Leertaste**: sprechen, nochmal drücken zum Senden.
- Die Sprache wird am PC erkannt (faster-whisper). Zum Server geht nur der erkannte Text.
- Die Modell-Liste in den Einstellungen kommt am PC vom Server (dort läuft Ollama).
  Ist sie leer, nimmt der Server sein Standard-Modell.
- Keine Reaktion? Im HUD **F12 → Konsole**: Zeilen mit `[wake]` zeigen Lautstärke, erkannten Text und ob das Wachwort erkannt wurde.

### PC-Client: Fehlerbehebung

Alle Dateien liegen in `%USERPROFILE%\.openjarvis\`.

| Datei | Inhalt |
|---|---|
| `launcher\launcher.log` | Ablauf von Starter und Updates: Start, Update, Sicherung, Rollback, Fehlerseite (nie Passwörter) |
| `hud\hud-err.log` | Fehlerausgabe des HUD-Servers (Start über den Starter). Ein Startfehler steht hier als `Traceback` |
| `hud\hud-update.log` | Ausgabe der neuen Version beim Start nach einem Update |
| `hud\hud-out.log` | normale Ausgabe, auch Zeilen `[start] Startroutine … fehlgeschlagen` |

**Rollback nach einem kaputten Update (läuft von selbst):**

1. Vor dem Update sichert das HUD `hud_server.py`, `index.html`, `assets\`, Starter, Icon, `tts_server.py` und `VERSION`
   nach `hud\.backup\<alter Stand>-<Datum>\` (die letzten 3 bleiben).
2. Ein Wächter aus der Sicherung (also alter Code) startet die neue Version und wartet bis 60 s auf die Marke `hud\update-ok`.
   Die schreibt die neue Version erst, wenn `/stats` wirklich antwortet.
3. Fehlt die Marke oder stürzt die neue Version ab: Sicherung zurück, `VERSION` zurück, alte Version neu starten.
   Der kaputte Stand steht in `hud\update-bad.txt` und wird nie wieder automatisch installiert, erst ein neuerer.
4. Zusätzlich prüft der Starter beim Öffnen: Kommt `http://127.0.0.1:8765/stats` nicht hoch und steht ein Startfehler im Log,
   spielt er die letzte Sicherung zurück und versucht es einmal neu. Klappt auch das nicht, zeigt das Fenster eine
   Fehlerseite mit den letzten Zeilen aus dem Log statt „Verbindung verweigert“. Fällt der HUD-Dienst später weg,
   startet der Starter ihn neu (höchstens 3-mal).

**Von Hand zurück:** Jarvis schließen, in `hud\.backup\latest.txt` steht die letzte Sicherung. Deren `manifest.json`
listet jede Datei (`src` in der Sicherung → `dest`). Einfacher: Jarvis neu starten, der Starter macht das selbst.

**Automatische Updates aus:** Datei `hud\autoupdate.flag` mit Inhalt `0` (oder Schalter **Einstellungen → Updates**).
`1` oder Datei löschen = wieder an. Ein bestimmter Stand soll doch wieder automatisch kommen: seine Zeile aus `hud\update-bad.txt` löschen.

**„No Python at …“ / Python in AppData:** Wird der Client aus einer MSIX-App heraus installiert (z. B. aus der Claude-Desktop-App),
leitet Windows Schreibzugriffe auf `%APPDATA%` und `%LOCALAPPDATA%` in einen privaten Ordner dieser App um. Ein dort
installiertes Python sieht ein normaler Klick auf die Verknüpfung nicht. Python deshalb nach `%USERPROFILE%\…` installieren
(z. B. `%USERPROFILE%\Python312`), nicht nach AppData, und die `.venv` damit neu anlegen.

**Sichtbares Terminal-Fenster „Jarvis HUD“:** Die Verknüpfung startet noch `powershell.exe` direkt. Einmal über die
Verknüpfung starten (der Starter stellt sie um) oder `launcher\install-shortcuts.ps1` ausführen.

### Autostart (PC)

**Einstellungen → Anzeige → Mit Windows starten**: legt die Verknüpfung `Jarvis HUD.lnk` in den Windows-Autostart-Ordner
(startet `launcher\start-jarvis-remote.ps1` über `conhost.exe --headless`, also ohne Konsolenfenster, auch wenn
Windows Terminal die Standardkonsole ist). Ein alter Autostart `Jarvis HUD.cmd` wird dabei ersetzt.
Haken raus entfernt die Verknüpfung wieder. Nur am PC sichtbar.

### Updates

- Das HUD prüft beim Öffnen und alle 6 Stunden auf GitHub, ob es eine neue Version gibt. Dann erscheint oben ein gelbes **Update**.
- **PC:** Unter **Einstellungen → Updates → Jetzt aktualisieren** lädt das HUD die neuen PC-Dateien selbst
  (`hud_server.py`, `index.html`, `assets`, Starter) und startet neu. Kein Kopieren mehr nötig.
- **PC automatisch:** Der Schalter **Einstellungen → Updates → Updates am PC automatisch installieren** ist an.
  Das HUD prüft dann alle 30 Minuten und installiert ein Update selbst, aber nur, wenn 5 Minuten lang keine Eingabe kam.
  Ausschalten mit dem Schalter. Abstand ändern: `JARVIS_AUTOUPDATE_MINUTES`.
- **PC ausfallsicher:** Vor jedem Update sichert das HUD die alten Dateien. Startet die neue Version nicht
  innerhalb von 60 Sekunden, kommt automatisch die alte zurück, siehe [PC-Client: Fehlerbehebung](#pc-client-fehlerbehebung).
- **Server automatisch (Standard: an):** Die AMP-Instanz aktualisiert sich im Hintergrund selbst.
  Das HUD prüft alle 30 Minuten. Gibt es einen neuen Stand und wird Jarvis gerade nicht benutzt
  (10 Minuten kein Gespräch, keine Gedanken, keine Werkstatt), dann stoppt Jarvis kurz, lädt den neuen Stand,
  installiert nur Geändertes und startet neu. Die AMP-Konsole zeigt `[Auto-Update 1/3]` bis `[Auto-Update 3/3]`.
  Danach kommt ein Push ans Handy. Klappt etwas nicht, läuft der alte Stand weiter und dieser Stand wird nicht nochmal automatisch versucht.
  - Schalter: **Einstellungen → Alle Geräte → Server und Updates → Server (AMP) aktualisiert sich selbst** oder per Sprache:
    „Schalte das automatische Server-Update aus“.
  - Sofort: Knopf **Server jetzt aktualisieren** oder „Jarvis, aktualisiere dich“.
  - Ruhezeit ändern: `JARVIS_SERVER_UPDATE_IDLE` (Minuten) in `jarvis/data/settings.env`.
  - Einmalig nötig: Ältere Instanzen können das erst nach einem **Update** + **Restart** in AMP.
- **Server von Hand:** In AMP mit **Update**, dann **Restart** geht weiterhin.
- **Alle Geräte:** Offene HUDs (Handy, Tablet, PC) prüfen jede Minute, ob es eine neue Oberfläche gibt,
  und laden dann von selbst neu. Sie warten damit, solange Jarvis zuhört, spricht, du tippst oder ein Fenster offen ist.
- Geprüft wird `main`. Anderer Zweig: `JARVIS_REPO_BRANCH` in `jarvis/data/settings.env`.

## Jarvis auf einem reinen Debian-Server (ohne AMP)

Geht mit Debian 12 oder neuer, 64 Bit. Als root auf dem Server:

```
curl -fsSL https://raw.githubusercontent.com/Kirakodo/Jarvis_AMP/main/debian/install-server.sh | bash
```

Am Ende stehen Adresse und Passwort da. Denselben Befehl noch einmal ausführen repariert und aktualisiert, Daten und Passwort bleiben.
Jarvis liegt in `/opt/jarvis`, läuft als Dienst `jarvis` mit eigenem Benutzer und startet nach einem Neustart des Servers von selbst.

| Befehl auf dem Server | macht |
|---|---|
| `jarvis status`, `jarvis log` | läuft Jarvis, Protokoll live |
| `jarvis start`, `stop`, `neustart` | Dienst steuern |
| `jarvis update` | aktualisieren und reparieren (sonst macht Jarvis das selbst) |
| `jarvis platz` | was belegt wie viel |
| `jarvis passwort` | neues HUD-Passwort (`jarvis passwort zeigen`: anzeigen) |
| `jarvis befehl <text>` | Befehle wie in der AMP-Konsole |
| `jarvis hilfe` | alle Befehle |

Die Felder aus [Einstellungen in AMP](#einstellungen-in-amp) stehen hier in `/etc/jarvis/jarvis.env`, alle übrigen wie bisher in `data/settings.env`.
Danach `jarvis neustart`.

## Umzug auf einen anderen Server

Jarvis zieht mit allem um: Gedächtnis, Einstellungen, Zugänge, Passwort, Zertifikat. App, PC und Uhr müssen nichts umstellen.
Der alte Server rechnet danach im [Cluster](#cluster-pc-und-raspberry-pi-rechnen-mit) mit. Andere AMP-Instanzen (Minecraft, Bot-Server …)
bleiben dort in AMP, Jarvis steuert sie vom neuen Server aus weiter.

1. Alten Jarvis aktualisieren und neu starten.
2. Auf dem neuen Server Debian 12 oder 13 installieren, sonst nichts.
3. Im HUD **Server → Umzug** öffnen („Starte den Umzug“). **Platz messen** zeigt, was wie viel belegt und wie viel der neue Server braucht.
4. HUD-Passwort eingeben, **Befehl holen**, kopieren. Der Befehl gilt 24 Stunden und gibt Zugriff auf alle Daten, also nicht weitergeben.
5. Auf dem neuen Server per SSH als root anmelden, Befehl einfügen, Enter.
6. Warten. Jarvis läuft auf dem alten Server weiter und ist nur am Ende ein paar Minuten weg.
   Bricht die SSH-Verbindung ab, geht der Umzug weiter. Wieder ansehen: `jarvis umzug`.

Klappt etwas nicht, startet der alte Jarvis wieder normal. Auf dem alten Server wird nie etwas gelöscht. Noch einmal versuchen: `jarvis umzug nochmal`,
das macht dort weiter, wo es aufgehört hat.

**Danach:**

- Die Jarvis-Instanz in AMP bleibt an. Sie leitet die alte Adresse zum neuen Server weiter, rechnet mit und verbindet Jarvis mit dem AMP-Panel.
- Zeigt eine eigene Domain noch auf den alten Server, steht im Fenster **Umzug**, welcher A-Eintrag auf welche Adresse muss. Bis dahin geht alles über die Weiterleitung.
  Ein Let's-Encrypt-Zertifikat verlängert sich erst wieder, wenn der Eintrag umgestellt ist.
- Der Port von Jarvis (TCP) muss auf dem neuen Server in der Firewall offen sein, falls der Anbieter eine hat.
- **Simulierte PCs und Handys** kommen in einem zweiten Schritt. Den fertigen Befehl (`jarvis umzug-pcs …`) zeigt das Fenster **Umzug**.
  Er fragt nach dem SSH-Passwort des alten Servers und holt Windows-PCs, Linux-PCs, Android-Handys und den WLAN-Sensor. Auf dem alten Server sind sie danach nur ausgeschaltet.
- **Zurück:** Auf dem neuen Server `jarvis stop`, dann in der AMP-Konsole des alten `jarvis normal` eingeben. Der alte Jarvis hat dann den Stand vom Umzug.

Per Sprache: „Wie viel Platz braucht Jarvis?“, „Wie weit ist der Umzug?“, „Brich den Umzug ab“.

## Verbindungen und Zugangsdaten

Schlüssel und Zugänge für alle Dienste gibst du **im HUD** ein, nicht in AMP und nicht in Dateien:

1. HUD öffnen, oben rechts auf das Zahnrad klicken.
2. Reiter **Alle Geräte** wählen, oben auf **Zugangsdaten…** klicken. Das Fenster enthält nur Adressen, Schlüssel,
   Tokens und Passwörter, sortiert nach Bereichen. Oder oben in der Suche den Namen eintippen.
3. Den Dienst aufklappen, auf **So bekommst du …** klicken und den Schritten folgen.
4. Was ein Dienst tun soll (z. B. welche Geräte in der Kachel, Grenzen, Melden, Lernen), steht unter **Alle Geräte**
   im passenden Bereich. Jeder Abschnitt dort hat einen Knopf **Zugangsdaten…**, der direkt zum Dienst springt.
5. Werte einfügen, **Speichern**, dann **Testen**. Das KI-Modell wählt Jarvis beim Test selbst.
6. Sobald ein Dienst verbunden ist, erscheint seine Kachel im HUD von selbst (ein- und ausblenden unter Einstellungen → Kacheln).

Alles liegt nur auf dem Server in `jarvis/data/secrets.json` (Rechte 600) und wird im HUD gekürzt angezeigt.

- **Alle Zugänge (Meine Projekte):** Datenbanken (MySQL/MariaDB), SSH/SFTP, HiDrive/WebDAV, S3, MQTT, Mail-Versand,
  Google-Dienstkonten, Webhooks, beliebige APIs, App-Signaturen und sonstige Schlüssel. Die Zugänge aus
  devsven.de › System › Zugänge stehen von selbst dort. Weitere über **Dateien einlesen…** (`deploy.local.json`, `config.php`,
  `.env`, Dienstkonto-JSON, Keystore) oder **+ Zugang**: Daten eintragen, mit **Eingaben prüfen** testen, dann speichern. **Ändern** geht bei jedem Zugang
  (devsven.de selbst bleibt dabei unverändert). Strato-Datenbanken gehen automatisch über den SSH-Zugang.
  Sagen: „Welche Zugänge hast du?“, „Teste alle Zugänge“, „Was steht in der ChallengeMe-Datenbank?“. Lesen geht sofort,
  vor jeder Änderung fragt Jarvis nach. Die KI bekommt nie ein Passwort zu sehen.
- **Externe KI:** Google Gemini, OpenRouter, Anthropic Claude, OpenAI, IONOS AI Model Hub oder eine eigene OpenAI-kompatible Adresse.
  Jarvis fragt sie in der eingestellten Reihenfolge (Pfeile), fällt einer aus, nimmt er den nächsten, zuletzt das lokale
  Modell. Das gilt auch für die normale Unterhaltung im Chat. Unter jeder Antwort steht, wer geantwortet hat
  (z. B. „21:37 · Claude“ oder „· lokal“).
  APInex steht als eigener Eintrag darunter und wird nur für kostenlose Modelle und nie für Privates benutzt (siehe „Gratis-KIs aus dem Internet“).
  IONOS AI Model Hub (Server in Berlin) kostet nach Verbrauch und bleibt nach dem Eintragen aus, bis du es unter **Wo bezahlte KI helfen darf** auswählst (oder unter **Meine KIs** einschaltest).
- **WhatsApp:** über den kostenlosen Dienst CallMeBot, nur an die eigene Nummer.
- **Kalender:** private iCal-Links (nur lesen), einer pro Zeile.
- **Benachrichtigungen:** Kanal wählbar (Home-Assistant-App, WhatsApp oder beide) und eine Ruhezeit des Servers: nachts nur Push,
  kein Ton und kein Alarm-Licht.
- **Seite Benachrichtigungen** (Menü → Kommunikation → Benachrichtigungen, am PC und Handy):
  - *Verlauf:* alle Meldungen der letzten 24 Stunden mit ihren Aktionen und dem, was auf jedem Gerät daraus wurde (angekommen, wartet, nur in der Liste, mit Grund und Knopf zum Beheben).
  - *Geräte:* für Handy, rundes Display, Echo Spot und Rabbit R1 einzeln an/aus, Nicht stören, Ring, Ton, Anzeigedauer und „Test schicken“.
  - *Was kommt wohin:* jede Art je Gerät an- oder abwählen. *Ruhezeit und Handy:* Zeiten, Verhalten nachts, Kanal, Uhr.
  - Sprache: „Warum kam die Meldung nicht am Display an?“, „Mails nicht mehr auf dem runden Display“, „Zeig Meldungen am Display 40 Sekunden“, „Schick einen Test ans Display“, „Ruhezeit von 23 bis 7 Uhr“, „Öffne die Benachrichtigungen“.
- **Home Assistant:** Adresse, unter der Home Assistant von außen erreichbar ist (z. B. Home Assistant Cloud), und ein
  langlebiges Zugriffstoken. Dazu wählbar: Geräte für die Kachel, Push-Dienst der Handy-App, Licht, das bei Alarm blinkt.
- **E-Mail-Konten:** beliebig viele Postfächer (z. B. alle Adressen von devsven.de, Gmail, GMX, WEB.DE, IONOS, Telekom, eigene Server).
  „+ Konto hinzufügen“, Adresse und Passwort eintragen. Anbieter und Server erkennt Jarvis selbst (bekannte Anbieter, Mailserver der Domain,
  Thunderbird-Autoconfig; devsven.de liegt bei STRATO: `imap.strato.de` 993 und `smtp.strato.de` 465). Je Konto: Anzeigename, Gruppe
  (z. B. „devsven“ für alle Adressen der Seite), weitere Absender-Adressen (Aliase), Name im Absender, Signatur, Farbe, Standardkonto und
  Schalter für Mail-Wächter, Melden, Lernen und Ablage im Ordner „Gesendet“. „Testen“ prüft Empfangen und Senden und findet die Sonderordner.
  Gmail braucht ein App-Passwort (Bestätigung in zwei Schritten). Eine frühere Gmail-Verbindung übernimmt Jarvis beim Start als Konto „Gmail“.
  Passwörter liegen nur auf dem Server (`jarvis/data/secrets.json`), das HUD zeigt sie nie an.
- **Postfach** (Funktionen → Kommunikation → Postfach, oder Knopf „Postfach“ in der Kachel Mails): alle eingetragenen Konten in einem Fenster,
  einzeln oder zusammen.
  - Lesen: alle Ordner, Suche (auch `von:anna`, `an:`, `betreff:`), Filter Ungelesen, Markiert, Mit Anhang. HTML-Mails laufen abgeschottet:
    keine Skripte, Bilder aus dem Netz erst nach „Bilder laden“ (nur https, nie aus dem Heimnetz).
  - Bearbeiten: antworten, allen antworten, weiterleiten, neue Mail mit Kopie, Blindkopie und Anhängen, Entwürfe weiter schreiben, Signatur je Konto.
  - Aufräumen: archivieren, verschieben, Spam, Papierkorb, markieren, gelesen/ungelesen, auch viele auf einmal, mit „Rückgängig“.
    Ordner anlegen, umbenennen, löschen und leeren. Endgültiges Löschen fragt vorher.
  - Anhänge landen am PC im Browser-Download, in der Android-App unter `Download/Jarvis` (ab Android 10).
  - Per Sprache: „Öffne mein Postfach“, „Zeig mir die Entwürfe von …“, „Öffne eine neue Mail“, „Leg einen Mailordner Reisen an“, „Leere den Mail-Papierkorb“ (fragt vorher).
- **Versandkonto und Mail-Designer** (Funktionen → Mail-Designer, oder in den E-Mail-Konten „Versandkonto (STRATO) & Mail-Designs…“):
  - Reiter *Versand*: ein STRATO-Postfach (z. B. noreply@devsven.de) mit dem Passwort des Postfachs eintragen. Ist es aktiv, gehen **alle**
    Mails von Jarvis über `smtp.strato.de` (465, SSL) raus, aus jedem Konto, auch ganz ohne eigenes Postfach.
    Absender „Automatisch“: Adressen derselben Domain bleiben Absender, andere (z. B. Gmail) gehen mit der Versandadresse raus,
    „Antwort an“ zeigt auf das ursprüngliche Konto. „Verbindung testen“, „Test-Mail an…“, Liste der zuletzt gesendeten Mails (ohne Inhalt).
  - Reiter *Designs*: 5 Vorlagen (Jarvis Nacht, Klar & Hell, DevSven Banner, Briefpapier, Modern Akzent) und eigene Designs. Eins als Standard
    wählen, je Konto ein anderes oder „Nur Text“. Standard ist „Jarvis Nacht“; „Nur Text“ schaltet Designs ab. Mails mit Design enthalten immer auch die Text-Fassung.
  - Reiter *Bearbeiten*: Art, Schrift, Ecken, Breite, 8 Farben, Titel/Zeile/Fußzeile (Platzhalter `{absender}` `{betreff}` `{datum}`),
    Logo (https-Link), Knopf mit Link, live Vorschau (PC/Handy). Im Mailtext: `**fett**`, Listen mit „- “, Links, Zitate mit „> “.
  - Per Sprache: „Nimm das Maildesign Briefpapier“, „Maildesign 3 für devsven“, „Mach das Maildesign grün“, „Welche Maildesigns gibt es?“,
    „Versandkonto testen / an / aus“, „Öffne den Mail-Designer“. Passwörter nur im Fenster.
- **Google Kalender und Google Tasks:** eigener Zugang über die Google Cloud Console (Client-ID und Clientschlüssel, Typ „Desktop-App“), dann
  „Mit Google verbinden…“. Die App in der Console auf „In Produktion“ stellen, sonst endet die Anmeldung nach 7 Tagen.
  Für Unteraufgaben und neue Listen in Google Tasks zusätzlich die Google Tasks API in der Console aktivieren und danach einmal neu
  „Mit Google verbinden“ (Haken bei Google Tasks setzen). Ob es geht, steht unter dem Knopf.
  Meldet Google „Fehler 400: redirect_uri_mismatch“, ist der Client vom Typ „Webanwendung“: Dort bei „Autorisierte Weiterleitungs-URIs“
  `http://127.0.0.1:53682/` eintragen (steht zum Kopieren in den Zugangsdaten).
- **Kontakte, YouTube und Google Drive:** dieselbe Anmeldung. In der Console People API, YouTube Data API v3 und Google Drive API aktivieren,
  danach einmal neu „Mit Google verbinden“ und alle Haken setzen.
  - *Kontakte:* „Ruf Mama an“ öffnet am Handy die Telefon-App mit der Nummer (am PC kommt sie als Meldung aufs Handy), auf Anrufen drückst du selbst.
    „Mama ist Petra Müller“ merkt sich Jarvis. „Nummer von Thomas“, „Wer hat bald Geburtstag?“, WhatsApp vorbereiten, Kontakt anlegen und ergänzen.
    Bei „Schreib Thomas eine Mail“ holt Jarvis die Adresse aus den Kontakten und zeigt sie in der Rückfrage. Löschen kann er Kontakte nicht.
  - *YouTube:* „Neue Videos von meinen Abos“, Playlists zeigen, Videos suchen und zu Playlists hinzufügen. „Später ansehen“ und den Verlauf gibt Google nicht heraus.
  - *Google Drive:* suchen und lesen (nur lesend). Dokumente, Tabellen und PDFs lernt Jarvis von selbst, 20 je Durchgang, Fotos und Videos nicht.
- **Google Maps (Routen und Orte):** eigener Maps-Schlüssel, dafür will Google ein Rechnungskonto. „Wie lange brauche ich nach Potsdam?“, „Wann muss ich los?“
  (nächster Termin mit Ort), „Wo ist die nächste offene Apotheke?“, „Wie lange hat Rewe offen?“. Vor einem Termin mit Ort erinnert ein Push ans Losfahren.
  Die Kostenbremse (Standard an) hört bei 95 % der freien Abfragen im Monat auf: 5.000 Routen, 1.000 Orts-Suchen (Stand 12/2026).
  Alles dazu in *Einstellungen → Alle Geräte → Google-Dienste*.
- **GitHub:** Zugriffstoken und die Repositories. Für Merge und Aktualisieren per Sprache braucht das Token Schreibrechte
  (Contents und Pull requests: Read and write), sonst reichen Leserechte.
- **Websites:** eine Adresse pro Zeile.
- **Apps und Systeme:** alles, was eine App braucht, als Gruppe (z. B. „ChallengeMe“), siehe unten.
- **Nachrichten:** RSS-Quellen (leer = Tagesschau und heise), Themen mit Stichwörtern, Websuche an oder aus, Morgen-Briefing.
- **Gedächtnis und Lernen:** aus Gesprächen lernen (extern, lokal oder aus), Gelerntes sofort übernehmen oder erst prüfen,
  Wissen in Gespräche einbringen, Tagebuch, Suche nach Bedeutung (Gemini, OpenAI oder lokal), lokales Bild-Modell.
- **Mail-Wächter:** neue Mails aller Konten alle 5 Minuten prüfen (an oder aus, je Konto abschaltbar).
  Jede neue Mail bekommt eine Priorität (hoch, normal, niedrig) und Labels (z. B. Rechnung, Kunde, Support). „Hoch“ ist in jedem
  Mailprogramm markiert, Labels sind bei Gmail echte Labels, sonst IMAP-Schlagworte. Je Konto „Automatisch einsortieren“: Unwichtiges
  (Werbung, Newsletter, Infos) kommt ohne Rückfrage ins Archiv oder einen Ordner, sonst als Vorschlag. „Posteingang jetzt sortieren“
  ordnet auch ältere Mails ein. Regeln je Absender (Ordner, Priorität, Label), auch per Sprache: „Mails von … immer wichtig“.
- **Postfächer aufräumen:** „Räum meine devsven-Postfächer auf“ (oder Knopf „Postfächer aufräumen“) startet einen Gedanken mit einem
  Schritt je Konto: ganzer Posteingang (bis 300 Mails je Konto), Themen-Ordner anlegen (vorhandene zuerst), Erledigtes einsortieren,
  Priorität und Labels setzen, Wichtiges bleibt im Posteingang und wird markiert, Spam in den Spam-Ordner. Werbung nach Wahl in den
  Papierkorb (nicht endgültig gelöscht), in den Ordner „Werbung“ oder erst nachfragen. Ergebnis per Ansage und Push, kommt ins Gehirn.
- **Postfächer leeren:** „Lösche alles in den devsven-Postfächern samt Ordnern“ fragt EINMAL nach und leert dann im Hintergrund
  (Gedanke) jeden Ordner mit einem Befehl: alle Mails in den Papierkorb, eigene Ordner gelöscht. „Leere den Papierkorb bei devsven“
  löscht endgültig (eigene Rückfrage). Mit „endgültig“ im ersten Satz geht beides in einem Zug.
- **Mail-Wächter im Detail (je Konto):** Einstellungen → E-Mail-Konten → Bearbeiten → „Mail-Wächter im Detail“, oder per Sprache
  (Werkzeug `mail_waechter`). Gefilterte Mails (z. B. Gmail-Filter, die den Posteingang überspringen): nur lesen/melden/lernen,
  ignorieren oder wie Posteingang einsortieren. Bei Gmail beobachtet Jarvis dafür „Alle Nachrichten“ und erkennt die Labels.
  Mails mit eigenem Label nie verschieben, weitere Ordner beobachten, Ordner nie anfassen, melden ab hoch/normal/alle,
  Priorität/Labels/Termine an oder aus, Werbung ins Archiv/Papierkorb/behalten, VIP- und Ignorier-Liste, Prüfintervall 1–120 Minuten.
- **Home Assistant: Aufgabenliste und Automationen:** To-do-Liste (`todo.…`) zum Abgleich, Automations-Vorschläge an oder aus.
  Zum Anlegen von Automationen braucht das Token Administrator-Rechte.
- **Kalender aus Home Assistant:** welche HA-Kalender Jarvis liest (leer = alle) und wohin neue Termine gehen (leer = automatisch).
  Knopf „Eigenen Jarvis-Kalender anlegen“ legt in Home Assistant einen Lokalen Kalender „Jarvis“ an (Token mit Administrator-Rechten).
- **Aus verbundenen Diensten lernen:** Jarvis lernt stündlich aus Kalendern und Home Assistant und meldet neue Möglichkeiten (an oder aus).
- **Server-Grenzwerte:** Warnung ab wie viel Prozent CPU, RAM und Festplatte (Standard 90).
- **Wetter (eigener WeatherNow-Server):** Adresse, API-Token und Fingerabdruck aus der WeatherNow-Konsole
  (`apitoken neu jarvis`, `status`). Dann nehmen Sprachantworten („Wie ist das Wetter?“, „Regnet es bald?“,
  „Brauche ich einen Schirm?“, „Wetter in Hamburg“), Wetter-Kachel, Handy-Widgets, Uhr und Morgen-Briefing echte
  DWD-Messwerte und die minutengenaue Regen-Vorhersage von WeatherNow. Ist der Server nicht erreichbar, nimmt Jarvis
  wieder Open-Meteo. Die Wetter-Kachel zeigt dann zusätzlich die Regen-Balken für 2 Stunden, Tageswerte, die DWD-Station
  und das Radar vom WeatherNow-Server (DWD, 1 km, mit Vorhersage; braucht WeatherNow-Server ab 1.4.0, sonst RainViewer). Einrichten geht auch ohne Fenster: Adresse und Token in den Chat schreiben
  („WeatherNow https://…:8780 Token wn_…“).
- **Regalblick (Wo gibt es was in der Nähe?):** API-Token aus regalblick.devsven.de → Mein Konto → „API-Tokens“
  (beginnt mit `rbk_`). Dann: „Wo gibt es Grillkohle?“ (Läden in der Nähe, bestätigte Funde mit Preis zuerst),
  „Setz Batterien auf die Einkaufsliste“, „Was steht auf meiner Einkaufsliste?“, „Streich Batterien von der Einkaufsliste“.
  Die Liste ist dieselbe wie in der Regalblick-App und auf der Webseite. Der Agent kennt dazu die Werkzeuge
  `regalblick_suche`, `regalblick_liste` und `regalblick_funde` (neue Funde von Produkten der Liste in der Nähe).
  Ohne Fenster: Token einfach in den Chat schicken.
- **Einkaufsliste (Google Tasks):** Jarvis nimmt die Einkaufsliste aus Google Tasks (über Home Assistant) und findet sie am Namen
  (Einkaufszettel, Einkaufsliste …). Ist sie nicht eindeutig, fragt er einmal nach und merkt sich die Antwort. Nur ohne Google Tasks in
  Home Assistant nimmt er `todo.einkaufsliste` aus Grocy (Integration KiraPortal, Seite Bestandsliste): „Setz zwei Milch und Brot auf die Einkaufsliste“, „Was steht auf der Einkaufsliste?“,
  „Hake Milch auf der Einkaufsliste ab“, „Streich Brot von der Einkaufsliste“. Die Liste von Regalblick erreichst du dann mit
  „Regalblick“ im Satz, z. B. „Setz Batterien auf die Regalblick-Einkaufsliste“.
- **Google Notizen und Google Tasks:** Jarvis nutzt die Listen, die Home Assistant aus Google bereitstellt (Integrationen
  Google Tasks und Google Keep Sync), einzurichten ist in Jarvis nur etwas für Unteraufgaben und neue Listen. „Schreib Schrauben und Dübel in Google Notizen auf die
  Liste Baumarkt“, „Neue Google-Aufgabe: Müll rausbringen morgen“, „Was steht in meinen Google Notizen?“, „Hake Schrauben in
  Google Notizen ab“, „Welche Google-Listen habe ich?“. Ist die Liste unklar, fragt Jarvis nach. Fest einstellen: „Nimm für
  Google Notizen die Liste Ideen“. Einkaufszettel woanders führen: „Nimm für den Einkauf Google Notizen“ oder „… Grocy“ (zurück mit „… Google Tasks“). Aufgaben
  gleich halten: „Gleiche meine Aufgaben mit Google Tasks ab“. Notizen doppelt ablegen: „Schreib meine Notizen immer auch in
  Google Notizen“. Alles auch in Einstellungen → Alle Geräte → Home Assistant. Grenzen: Aus Google Notizen gibt Home Assistant
  nur Notizen mit Kästchen heraus, die in Google Keep Sync unter „Konfigurieren“ angehakt sind. Google Tasks kennt nur ein Datum
  (Uhrzeit steht in der Beschreibung). Änderungen aus der Google-App sieht Home Assistant mit etwas Verzögerung.
  - Details: „Details zu KNX: Grundlagen lesen“, „Zeig mir die Details zu KNX“, oder frei: „Füge zu jedem Eintrag der Liste Lernen
    passende Details und drei Unteraufgaben hinzu“. Vorhandene Einträge bleiben, nichts wird doppelt angelegt.
  - Unteraufgaben und neue Listen (nur mit direkter Google-Anmeldung, siehe Google Kalender und Google Tasks): „Füge bei KNX die
    Unteraufgaben Buch kaufen und Kabel kaufen hinzu“, „Leg in Google Tasks die Liste Garten an“.
  - Umsortieren, ohne etwas zu löschen: „Dreh die Reihenfolge der Liste Basteln um“, „Sortiere die Liste Lernen alphabetisch / nach Datum“,
    „Schieb DietPi hinter WinMTR“, „Schieb DietPi ganz nach oben“, oder die gewünschte Reihenfolge nennen.
  - Nach jedem Eintragen und Sortieren liest Jarvis die Liste nach und meldet nur, was wirklich dasteht.
- **Fenster Notizen & Aufgaben:** alle Listen an einer Stelle: Jarvis-Notizen und -Aufgaben, Einkaufszettel, Google Tasks, Google Notizen und
  weitere Listen aus Home Assistant. Eintragen, abhaken, ändern, Datum setzen, Unteraufgaben, nach oben oder unten schieben, auf eine andere Liste verschieben, löschen (mit Rückgängig)
  und in allen Listen suchen. Am Zahnrad einer Liste: als Einkaufszettel oder Standard-Liste nehmen, mit den Jarvis-Aufgaben abgleichen.
  Zu finden im Menü unter „Mitschreiben & Übersetzen“, über „Öffnen“ in der Kachel oder per Sprache: „Öffne meine Notizen“,
  „Öffne den Einkaufszettel“, „Öffne Google Tasks“.
- **Claude (Admin-Key):** Admin-Key aus der Claude Console (platform.claude.com → Settings → Admin keys,
  beginnt mit `sk-ant-admin`), dazu Monats- und Tagesgrenze in US-Dollar. Jarvis prüft stündlich die API-Kosten und
  schickt einen Push bei 80 % und 100 % der Monatsgrenze und wenn ein Tag über der Tagesgrenze liegt (Art
  „Claude-Kosten“ in den Benachrichtigungen). Ohne Fenster: Key in den Chat schicken, „Was hat Claude diesen Monat
  gekostet?“, „Setze die Claude-Grenze auf 50 Dollar“, „Setze die tägliche Claude-Grenze auf 5 Dollar“. Nur API-Kosten
  der Claude Console; ein claude.ai-Abo zeigt Anthropic darüber nicht. Die Zahlen kommen mit 4 bis 24 Stunden Verzögerung.
- **Claude-Aufträge:** Claude (Anthropic Managed Agents) erledigt Aufträge selbstständig in einem eigenen Container:
  recherchieren, Code schreiben, Dateien erstellen, an einem GitHub-Repository arbeiten. Nutzt den Claude-Schlüssel aus
  „Externe KI“ (normaler API-Key, nicht der Admin-Key). Jeder Auftrag hat eine feste Kostengrenze (Standard 5 $).
  Braucht Claude eine Freigabe für einen Schritt, hat eine Rückfrage oder ist fertig, kommt ein Push mit Knöpfen
  (Erlauben, Ablehnen, Ansehen). Per Sprache: „Gib Claude den Auftrag: …“, „Lass Claude im Repo besitzer/name …“,
  „Was macht Claude?“, „Antworte Claude: …“, „Erlaube Claude das“, „Stopp Claude“, „Erhöhe die Grenze für den
  Claude-Auftrag auf 10 Dollar“, „Zeig mir die Claude-Aufträge“ (Fenster mit Verlauf, Freigaben und Dateien).
  Fertige Ergebnisse landen im Gehirn. Internet-Suche für Claude ist standardmäßig aus (Schalter in den Verbindungen).

## Funktionen im HUD

| Funktion | So geht's |
| --- | --- |
| Start-Sequenz | PC: Startton und System-Check beim Öffnen, danach Begrüßung. Handy: kurzer Ton, Startbild ist nach einem Augenblick weg, eine gewählte Funktion (Widget, Kurzbefehl) startet sofort. Einstellungen → Begrüßung und Start (lang, kurz, aus) |
| Startmelodie | 10 Gitarren-Melodien (Standard: 5 · Cyber) und die früheren Töne Reaktor, Hologramm, Anzug, Antrieb, Klassik. Am Handy als Kurzfassung. Designer → Aussehen → Startton, oder sagen: „Stell den Startton auf Hymne“. Gilt je Gerät |
| Eigene Startmelodie | Designer → Aussehen → Startton → „Hochladen“ (m4a, mp3, wav, ogg, höchstens 8 MB). Bis zu 12, stehen auf allen Geräten in der Auswahl. Am Handy nur die ersten 2 Sekunden. Die Dateien bleiben auf dem Server |
| Begrüßung | Jedes Mal neu formuliert (externe KI), mit Datum, Wetter und Terminen |
| Systeme | Ringe für CPU, RAM, Festplatte von Server und PC, dazu alle Geräte online |
| Geräte | Klick auf ein Gerät unter „Geräte online“ (oder „alle…“): Name, IP, online seit / zuletzt online, CPU, RAM, Speicher, Akku, Netz, System. Umbenennen (z. B. „Handy Sven“) und alte Geräte vergessen. Am PC echte Werte, in der Android-App ab Version mit Brücke api 3 RAM/Speicher/Akku/Takt (echte CPU-Auslastung gibt Android nicht frei), im Browser nur grobe Werte |
| Wetter | Vorhersage 12 Stunden und 7 Tage, Regen-Radar (RainViewer), Unwetterwarnungen des DWD (über Bright Sky). Teile je Gerät abschaltbar |
| Termine | Nächste 7 Tage aus iCal-Links, Google Kalender und allen Kalendern in Home Assistant |
| Timer, Wecker, Erinnerungen | „Jarvis, Timer zehn Minuten“, „Weck mich morgen um halb sieben“, „Erinnere mich morgen um 9 an den Arzt“, „Welche Timer laufen?“, „Timer stoppen“. Wiederkehrend: „Erinnere mich jeden Tag um 8 an …“, „Weck mich werktags um 6:30“, „alle 2 Stunden“ („Erinnere mich nicht mehr an …“ beendet es). Ändern: „Nein, um 10 Uhr“, „eine halbe Stunde später“, „5 Minuten mehr“, „Lösch die Erinnerung an …“. Fehlt die Zeit, fragt Jarvis nach. Liegen auf dem Server und klingeln auf allen offenen Geräten. „Stopp“ beendet das Klingeln. Erinnerungen kommen zusätzlich als Push aufs Handy |
| Verlauf | Knopf **Verlauf**: alle Gespräche aller Geräte durchsuchen |
| Menü | PC: oben stehen nur angeheftete Knöpfe (Standard: Gedächtnis, Gedanken, Verlauf), alles andere unter **Funktionen**. Handy: **Mehr** ist in Gruppen sortiert (Jarvis, Werkzeuge, Anpassen, Dieses Handy) |
| HUD-Designer | Knopf **Designer** (PC oben, Handy unter Mehr). Reiter: **Kacheln** (an/aus, Reihenfolge, Spalte, Größe), **Hinzufügen** (eigene Kacheln: Schnellbefehle, Schnellstart, Webseite, Bild/Kamera, Notiz, selbst gebaute Funktion), **Leiste** (welche Funktionen oben bzw. als Favoriten stehen), **Aussehen** (Farbthema, Akzentfarbe, Status-Farben des Jarvis-Kreises, Größe, Deckkraft, Ecken, Leuchten, Kompakt, Spaltenbreite), **Vorlagen** (auf dem Server speichern und auf jedem Gerät laden, als Datei sichern) |
| Farbthemen | Im Designer unter **Aussehen**: Cyan (Standard), Nachtblau (schwarz mit nachtblauem Verlauf), Maroon-Rot, Waldgrün, Petrol, Mitternachtsviolett, Kupfer, Graphit. Ein Thema gilt auf allen Geräten (PC, Handy, App), der Server merkt es sich. Geht auch per Sprache: „Stell das Farbthema auf Waldgrün“. |
| Auswahllisten | Jedes Auswahlfeld im HUD öffnet eine eigene Liste im Jarvis-Stil statt der grauen System-Liste. Am PC klappt sie direkt am Feld auf (Pfeiltasten, Enter, Esc, Suche ab 10 Einträgen), am Handy kommt sie von unten mit Titel. |
| Status-Farben | Der Jarvis-Kreis hat je Zustand eine eigene Farbe: Bereit, Wachwort aktiv, Hört zu, Denkt nach, Spricht, Ruhezeit, Fehler (orange), Eingeschränkt (KI-Dienst nicht erreichbar, gelb) und **Keine Verbindung (rot, pulsiert)**. Alle Farben im Designer unter **Aussehen** änderbar, mit „Zeigen“ als Vorschau. Optional färbt sich das ganze HUD mit. Der Mini-Kreis am PC übernimmt die Farbe. |
| Einstellungen per Sprache | Fast jede Einstellung lässt sich durch Reden ändern, z. B. „Jarvis, stell die Farbe für keine Verbindung auf Rot“, „Schalte die Soundeffekte aus“, „Blende die Wetter-Kachel aus“, „Sprich etwas schneller“, „Tonfall locker“. Das HUD schickt seine Einstellungen mit, Jarvis (Werkzeuge `einstellung` und `einstellungen`) ändert sie auf genau dem Gerät, mit dem du sprichst. Braucht eine externe KI (Werkzeuge im Gespräch an). |
| Alarm-Modus | Gelb = Hinweis, Orange = Warnung, Rot = kritisch (HUD färbt sich, Jarvis sagt den Grund, bei Rot Push aufs Handy). Auslöser: Server-Werte, Unwetter, Websites. Probealarm unter Einstellungen → Alarm-Modus |
| Töne | Eigene Soundeffekte, Lautstärke und An/Aus je Gerät |
| Rückfragen | Alles, was etwas verändert (Mail senden, Termin eintragen, Schloss, Tor, Heizung), fragt Jarvis vorher. Antwort per Sprache („Ja“, „Nein“) oder mit den Knöpfen unten |
| Home Assistant | „Schalte das Wohnzimmerlicht an“, „Mach die Kaffeemaschine aus“, „Wie warm ist es im Büro?“, „Schließ die Haustür ab“ (mit Rückfrage). Kachel mit den gewählten Geräten zum Antippen. Bei Alarm Orange oder Rot blinkt das gewählte Licht |
| Notizen und Aufgaben | „Notiere: …“, „Neue Aufgabe: Steuer machen bis Freitag“, „Welche Aufgaben habe ich?“, „Steuer machen ist erledigt“. Aufgaben mit Fälligkeit erinnern zur fälligen Zeit |
| Mails | Kachel mit dem Posteingang aller Konten (Knöpfe je Konto mit Zahl der ungelesenen), „+ Neu“, Mail öffnen, zusammenfassen, archivieren, verschieben, markieren, Spam, Papierkorb. Antwort in Stichworten diktieren, Jarvis formuliert, „Von“ wählbar (Antworten gehen von der Adresse, an die die Mail ging), Senden erst nach Klick. Per Sprache ohne Fenster: „Lies meine Mails“, „Habe ich neue Mails bei devsven?“, „Such bei support nach Rechnungen“, „Antworte Anna: Donnerstag passt mir“, „Schreib von info@devsven.de an …“, „Verschieb die Mail von Amazon nach Rechnungen“, „Schalte den Mail-Wächter für support aus“. Senden, Weiterleiten und Papierkorb nur nach Rückfrage |
| Amazon-Lieferungen | „Wann kommt mein Amazon-Paket?“, „Was kommt heute von Amazon?“, „Wo bleibt mein Paket?“, „Wann kommt der Wasserkocher?“. Jarvis liest dafür Amazons Mails (Bestellt, Versendet, In Zustellung, Zugestellt, verspätet, storniert) in allen eingerichteten Postfächern, ohne sie zu verändern. Voraussetzung: das Postfach, an das Amazon schreibt, steht unter Einstellungen → Zugangsdaten → E-Mail-Konten. Von selbst sagt Jarvis ab 8 Uhr an, was heute kommt, und sofort bei Zustellung, Verspätung und Stornierung (auch als Push „Einkauf“). „Sag mir Amazon-Pakete nicht mehr an“, „Sag mir Amazon-Lieferungen um 7:30 Uhr an“ |
| Google Kalender | Termine erscheinen in der Termin-Kachel. „Trag Zahnarzt am Dienstag um 10 ein“ (mit Rückfrage), „Was steht morgen an?“, „Wann ist mein nächster Termin?“ |
| Kalender in Home Assistant | Jarvis liest alle HA-Kalender mit. „Trag Zahnarzt am Dienstag um 10 ein“, „… in den Familienkalender“, „Lösch den Termin Zahnarzt“, „Welche Kalender kennst du?“, „Leg dir einen eigenen Kalender an“ (alles mit Rückfrage). Ohne Kalendername landet ein Termin im eingestellten Kalender, sonst im Kalender „Jarvis“, sonst in Google |
| Home Assistant im Gespräch | Alles, was kein fester Befehl ist, erledigt Jarvis über die externe KI selbst in Home Assistant: suchen, Sensoren und Verlauf lesen, schalten, Dienste aufrufen, Automationen und Skripte anlegen, Integrationen einrichten. Lesen und einfache Schaltungen sofort, Schlösser, Heizung, Automationen, Skripte und Integrationen erst nach „Ja“. Die Antwort zeigt dann „· Home Assistant“, feste Befehle zeigen „· Jarvis“ |
| Lernen aus verbundenen Diensten | Stündlich: kommende Termine und regelmäßige Termine ins Gedächtnis (abgesagte fliegen wieder raus), aus Home Assistant die Räume mit ihren Geräten und die Personen im Haushalt. Danach versteht Jarvis auch „Deckenlicht in der Küche an“. Neue Kalender oder Aufgabenlisten in HA findet er selbst und schlägt vor, sie zu nutzen |
| Websites | Prüfung alle 5 Minuten: grün/rot, Antwortzeit, Verfügbarkeit 24 Stunden, Ablauf des Zertifikats. Ausfall = roter Alarm mit Push, Zertifikat unter 14 Tagen = Hinweis |
| App-Systeme | Kachel mit einer Gruppe je App: Website, Prüfseite der App, AMP-Server (CPU, RAM, laufende Instanzen), HiDrive, Ports. Grün/rot, Teile einzeln, 24 Stunden. Ausfall = roter Alarm mit Push, Ansage wenn es wieder geht. Per Sprache: „Läuft ChallengeMe?“, „Status von HiDrive“, „Sind alle Systeme online?“ Bei Apps mit Play-Store-Paket auch Google Play (Tester, Tage, Versionen, Prüfstand, Stand von devsven.de): „Wie viele Tester hat ChallengeMe?“, „Was macht Google Play?“ Neue Version, Prüfergebnis und neue Tester meldet Jarvis einmal per Ansage und Push (Schalter „Google Play“ bei den Benachrichtigungen). |
| GitHub | Pull Requests, Prüfungen, letzte Commits. Ansage und Push bei neuem Pull Request, neuem Review und roter Prüfung |
| Nachrichten | Laufband unten (je Gerät abschaltbar), Kachel mit Themenfilter, „Was gibt es Neues?“ liest eine Kurzfassung vor |
| Websuche | „Such im Internet nach …“. Bei Fragen nach Aktuellem sucht Jarvis selbst (über die externe KI mit eingebauter Suche) und zeigt die Quellen. Ergebnisse merkt er sich auf dem Server |
| Morgen-Briefing | Beim ersten Öffnen am Morgen und nach dem Wecker: Wetter, Termine, Aufgaben, Mails, Nachrichten, Websites, App-Systeme, GitHub. Jederzeit: „Jarvis, Briefing“ |
| Wachwort | Wort je Gerät wählbar, Empfindlichkeit, Nachfragen ohne Wachwort, Aufhören zuzuhören, wenn niemand spricht (Standard 6 s, 0 = nur per Klick), Ruhezeit. Hören mehrere Geräte mit, antwortet nur das lauteste und deutlichste |
| Gedächtnis | Knopf **Gedächtnis**: neue Einträge prüfen (übernehmen oder ablehnen), alle Einträge suchen (nach Bedeutung, Art, Zeitraum), bearbeiten, zusammenführen, löschen. Jarvis lernt selbst aus Gesprächen, Notizen, Websuchen, wichtigen Mails und Dateien. „Was weißt du über …?“ antwortet mit Quellen, „Vergiss, dass …“ löscht nach Rückfrage. Passendes Wissen fließt in normale Gespräche ein. Die Einträge erscheinen auch im Gehirn |
| Verlauf fragen | „Worüber haben wir gestern gesprochen?“, „Was habe ich letzte Woche gemacht?“, „Was war am Montag?“. Jeden Abend um 23:50 schreibt Jarvis einen Tagebucheintrag. Unter **Verlauf**: exportieren (Text oder JSON) und löschen (alles, älter als 7 oder 30 Tage, heute) |
| Dokument-Fenster | Datei aufs HUD oder auf den Mini-Kreis ziehen: Beschreibung, Fragen zum Dokument, „Ins Gedächtnis“ auf Knopfdruck. Siehe [Dokument-Fenster](#dokument-fenster) |
| Gedanken | Büroklammer in der Unterhaltung: Dateien anhängen, Aufgabe schreiben. Jarvis teilt sie in Gedanken auf (je Datei lesen + verarbeiten, dann zusammenführen). Siehe [Gedanken](#gedanken-aufgaben-aufteilen) |
| Dateien und Fotos | Gedächtnis → Dateien und Fotos (auch „Foto aufnehmen“ am Handy). Fast alle Formate bis 25 MB (PDF, Office, Mails, Bilder, Audio, Video, Text), siehe [Dokument-Fenster](#dokument-fenster). Jarvis liest, fasst zusammen und beantwortet Fragen dazu. Fotos beschreibt das lokale Bild-Modell, sonst die externe KI. Am PC zusätzlich: Ordner-Abgleich (z. B. OneDrive), neue Dateien gehen alle 5 Minuten an Jarvis |
| OneDrive | Jarvis liest dein OneDrive direkt vom Server (auch wenn der PC aus ist) und lernt neue und geänderte Dateien. Siehe [OneDrive](#onedrive) |
| Vorschläge | Kachel **Vorschläge**: Termine aus Mails eintragen, Mails archivieren oder einsortieren, Mail-Regeln, Home-Assistant-Automationen, eigenen Kalender anlegen, Aufgabenliste abgleichen. Ausgeführt wird erst nach „Ja“. Per Sprache: „Welche Vorschläge hast du?“, „Vorschlag 1 annehmen“ |
| Mail-Wächter | Wichtige Mails meldet Jarvis per Ansage und Push. Sortierst du drei Mails eines Absenders gleich ein, schlägt er eine Regel vor, die er dann selbst ausführt |
| HA-Aufgabenliste | Aufgaben gleichen sich jede Minute mit der Home-Assistant-To-do-Liste ab, in beide Richtungen |
| HA-Automationen | Einmal am Tag sucht Jarvis im Logbuch nach Dingen, die du oft zur gleichen Zeit schaltest, und schlägt eine Automation vor. „Erstelle eine Automation, die morgens um 6:45 die Kaffeemaschine anschaltet“ (mit Rückfrage) |
| GitHub-Aktionen | „Merge Pull Request 12“, „Aktualisiere Pull Request 12“ oder die Knöpfe in der Kachel. Immer mit Rückfrage, Warnung bei roten Prüfungen |
| Server-Verlauf | Kachel Systeme: CPU, RAM und Festplatte der letzten 24 Stunden, Grenzwert gestrichelt |
| 3D-Kern | Partikel-Kugel im Kern, reagiert auf Stimme und Zustand. Einstellungen → Kern (automatisch aus auf Handy und langsamen Geräten) |
| Stimmen | Einstellungen → Stimme einstellen: 9 Piper-Stimmen (Thorsten, Thorsten schnell, Thorsten mit Gefühl mit 8 Stimmungen wie Flüstern oder Wütend, Karlsson, Pavoque, Kerstin, Ramona, Eva, Alan britisch). Fehlende Stimmen lädt Jarvis beim ersten Auswählen selbst (20–110 MB). Neue Voreinstellungen: Butler, Bord-KI, Androide, Kommandant, Flüster-KI, Kampfmodus, Frech & witzig, Nachtmodus. Gilt je Gerät. Stimmungen wirken am PC erst nach einem Neustart von Jarvis |
| Wachwort-Training | Einstellungen → Wachwort → Training starten, dann 8 Mal „Jarvis“ sagen. Bei Fehlauslösung „Fehlalarm“ sagen oder „Das war kein Jarvis“ unter dem Kern antippen. Gilt je Gerät |
| Werkzeuge | Jarvis benutzt im Gespräch selbst Kalender, Gedächtnis, Websuche, Home Assistant, PC und MCP-Server, auch mehrere nacheinander. Jeder Aufruf wird geprüft und protokolliert. Siehe [Werkzeuge, Routinen und PC-Steuerung](#werkzeuge-routinen-und-pc-steuerung) |
| PC steuern | „Starte Spotify“, „Öffne Downloads“, „Pause“, „Was ist auf meinem Bildschirm?“, „Führe das Skript Backup aus“ |
| Routinen | „Guten Morgen“ löst mehrere Aktionen aus, eigene Routinen per Sprache oder unter Werkzeuge → Routinen |
| Wer spricht | „Ich bin Anna“, „Lerne meine Stimme“, Vorlieben je Person |
| Alles ohne Fenster | Fast alles geht per Sprache oder Chat, ohne ein Fenster zu öffnen. Fenster gehen nur auf, wenn etwas zu sehen sein muss. Kameras: „Welche Kameras habe ich?“, „Was siehst du auf der Kamera Garage?“, „Was ist in der Garage los?“ (Bild vom Server oder über das HUD am PC, beschrieben vom Bild-Modell). Tätigkeiten: „Welche Tätigkeiten heute?“, „Was war heute auf den Kameras los?“, „Welche Regeln gibt es?“, „Regel Am Handy aufs Handy melden“, „Regel Spielt aus“, neue Regeln im Gespräch („Leg eine Regel Kocht an: Topf oder Pfanne in der Hand, grün, aufs Handy melden“). Objekte: „Welche Objekte kennst du?“, „Vergiss das Objekt Tasse“, „Benenne das Objekt X in Y um“. Gedanken: „Was denkst du gerade?“, „Stoppe alle Gedanken“, „Pausiere Gedanke 2“, „Setz die Gedanken fort“, „Räum die Gedanken auf“. Gedächtnis: „Räum dein Gedächtnis auf“, „Lern jetzt“, „Wie viel weißt du?“. Verlauf: „Wann haben wir über Pizza gesprochen?“. Dokumente: „Welche Dokumente habe ich?“, Fragen zu einem Dokument im Gespräch. Werkzeuge: „Was hast du zuletzt ausgeführt?“, Freigaben im Gespräch ändern (mit Rückfrage). Geräte: „Welche Geräte sind online?“, „Nenne dieses Gerät Küche“. Alarme: „Gibt es einen Alarm?“, „Alarme quittieren“, „Probealarm orange“. OneDrive: „OneDrive abgleichen“. Designer: „Welche Vorlagen gibt es?“, „Lade die Vorlage Arbeit“, „Nimm das Gehirn in die Leiste“ (Handy: Favoriten). Ein Fenster brauchen weiter: Kamera-Erkennung live (läuft nur, solange eine Kamera im HUD offen ist), Objekte anlernen, Bereiche einzeichnen, 3D-Scan, Weltblick-Karte, Anzeige-Fenster, einmalige Anmeldungen (Google, OneDrive) |

## Gerätediagnose (bis ins BIOS)

<p><img src="bilder/diagnose.jpg" alt="Fenster Gerätediagnose" width="70%"></p>

Jarvis prüft das Gerät, auf dem er läuft, tief durch: Laufwerke und SMART, RAM, Temperaturen, Akku, Treiber,
BIOS/UEFI, Secure Boot, Updates, Autostart, Speicherplatz, Datenmüll, Papierkorb, Fehlerprotokolle, Dienste,
Systemdateien und Virenschutz. Geht unter Windows, Linux, am Raspberry Pi und in der Android-App.

- Öffnen: **Funktionen → Diagnose** (Handy: **Mehr → Diagnose**) oder per Sprache: „Mach eine Diagnose“, „Prüf meinen PC gründlich auf Fehler“.
- Jeder Punkt hat **Beheben**. Vorher zeigt Jarvis das Risiko (gering, mittel, hoch), die Gefahren und was gesichert wird.
  Hohes Risiko braucht ein Häkchen.
- Gelöschtes landet im Papierkorb. Ist etwas zu groß dafür, fragt Jarvis vorher, ob es endgültig gelöscht werden soll.
- Registry und Einstellungen werden vorher gesichert, Reiter **Sicherungen** macht es rückgängig.
- **Admin-Helfer einrichten** (einmal): danach laufen die festen Reparaturen als Administrator ohne neue Rückfrage.
- Muss der PC neu starten, macht Jarvis danach an derselben Stelle weiter.
- **Abbrechen** beendet eine laufende Reparatur im Fenster. Antwortet der Admin-Helfer nicht mehr, merkt Jarvis das nach etwa 1 bis 2 Minuten,
  startet ihn einmal neu und zeigt sonst den Grund, statt weiter zu warten.
- BIOS/UEFI-Updates nur über offizielle Wege (Windows Update, Hersteller-Tools, fwupd, rpi-eeprom), mit Prüfung von Strom und BitLocker.
  Für alte Geräte ohne Support sucht Jarvis inoffizielle Versionen nur heraus und zeigt sie mit Quelle und Warnung.
- **Windows-Start (UEFI-Startmenü):** Bleibt der PC im Startmenü hängen und du musst Windows von Hand auswählen, sucht Jarvis die Ursache:
  Startreihenfolge im UEFI (Windows Boot Manager nicht vorne oder doppelt), leere BIOS-Batterie (Uhr stand beim Start falsch),
  mehrere EFI-Startpartitionen, USB-Sticks beim Start, plötzliches Aus (Kernel-Power 41), Schnellstart, Windows-Wiederherstellung aus.
  Beheben: Windows Boot Manager nach vorne, Startdateien neu schreiben, Schnellstart aus, Wiederherstellung an, Uhr abgleichen,
  Neustart ins BIOS-Setup. Die Startkonfiguration wird vorher gesichert (Reiter **Sicherungen**).
- **Taskleiste und Desktop-Symbole:** Verschieben sie sich, prüft Jarvis Bildschirme und Anschlüsse (DisplayPort), Abstürze von
  Grafiktreiber und Explorer, Zusatzprogramme (Fences, StartAllBack …), „automatisch anordnen“ und Skalierung.
  **Anordnung jetzt sichern** merkt sich Symbole und Taskleiste, **Gesicherte Anordnung zurückholen** stellt sie wieder her
  (auch per Sprache: „Behebe Taskleiste, Anordnung zurückholen“).
- **Angeschlossene Geräte:** Jedes Gerät am PC (USB, Bluetooth, Drucker, Audio, Kamera, Bildschirm, Maus, Tastatur, Controller,
  Sticks, Handys, COM-Ports/ESP …) lässt sich einzeln **untersuchen**: Zustand und Fehlercode, Treiber, wie oft es sich getrennt hat,
  Fehler der letzten 30 Tage, Energiesparen, Datenschutz-Sperren (Kamera/Mikrofon), Druckwarteschlange, Bluetooth-Dienst.
  Danach gibt es passende Aktionen: Gerät neu starten, Energiesparen aus, Treiber neu installieren, Treiber suchen,
  Druckwarteschlange leeren, Bluetooth-/Audiodienst neu starten. Per Sprache: „Was ist mit meinem Drucker los?“,
  „Warum geht mein Headset nicht?“, „Diagnostiziere die angeschlossenen Geräte“.
- **Fehlerprotokolle:** Jarvis erkennt die Fehlerart und bietet die passende Behebung an, z. B. Dienst starten, verzögert starten,
  Zusatz-Dienst nur bei Bedarf, verwaisten Dienst abschalten (Windows-Dienste nie), Xbox Gaming Services neu installieren (DCOM 10005),
  verwaiste .NET-Profiler entfernen (.NET 1022), Secure-Boot-Zertifikate aktualisieren (TPM-WMI 1801, Risiko hoch), Intel HAXM abschalten
  oder VT-x im BIOS einschalten. Unbekanntes: **Lösung suchen**. **Alte Einträge als erledigt markieren** blendet die jetzigen aus:
  kommt ein Fehler danach wieder, hat die Behebung nicht gewirkt.
- **Bauteile:** BIOS-Batterie, Netzteil-Spannungen (12/5/3,3 V), Lüfter und Temperaturen misst Jarvis über LibreHardwareMonitor
  (einmal über die Diagnose einrichten, muss laufen), dazu Laufwerksfehler und RAM-/CPU-Fehler (WHEA). Fällt Wärme oder ein Lüfter auf:
  **Windows-Kühlung auf „aktiv“** (zurückholbar) und Anleitung für die Lüfterkurve im BIOS. Was Software nicht messen kann, steht dabei.
- **Du musst selbst:** Handgriffe (Batterie tauschen, Kabel, BIOS) stehen deutlich als gelber Kasten mit Schritten, Ort und Bild,
  dazu „Erledigt, neu prüfen“.
- **Bluescreens und Speichertest:** Jarvis liest die Bluescreens der letzten 30 Tage (Stop-Code mit Erklärung, Absturzdateien)
  und das Ergebnis der Windows-Speicherdiagnose. Passend dazu: XMP testweise aus, RAM-Riegel einzeln testen, Treiber-Updates,
  Systemdateien, Laufwerk prüfen. Nach einem Neustart (auch nach einem Bluescreen) macht Jarvis an derselben Stelle weiter;
  das Protokoll steht in `fortsetzen.log` im Diagnose-Ordner.
  „Absturzdatei auswerten“ zeigt mit dem Microsoft-Debugger, welcher Treiber den Bluescreen ausgelöst hat. Bei 0x9F
  (Treiber hing beim Energiesparen) lassen sich PCIe- und USB-Energiesparen ausschalten (gesichert, rückgängig).
- **Jedes Jarvis-Gerät:** Handys, Echo Spot und Rabbit R1 mit der Jarvis-App erscheinen in der Diagnose als eigenes Gerät
  (Bildschirm, Helligkeit, Bildwiederholrate, Abstürze, WLAN, Speicher …). Steckt ein Android-Gerät per USB am PC mit Jarvis,
  prüft Jarvis es auch ohne App über adb, viel tiefer: Grafiktreiber-Fehler im Kernel (Flackern), Spannung, Temperaturen, Protokolle.
  Gegen Flackern: **Hardware-Overlays abschalten**, automatische Helligkeit aus, Helligkeit 50 %, Bildwiederholrate fest.
  Flackert es weiter: **Helligkeit 100 %** (kein PWM-Dimmen), mit Root (schaltet Jarvis über USB selbst ein) **Beleuchtung direkt im Treiber auf Maximum** und **adaptive Hintergrundbeleuchtung (CABC) aus**, oder **Alles gegen Flackern auf einmal**. Hilft nichts davon und flackerte es schon im Amazon-Fastboot-Bild, ist es die Display-Beleuchtung (Hardware).
  Jede angezeigte Fehlermeldung bekommt ihre passende Reparatur, auch inoffizielle Wege (Root, Treiberwerte): Ton-Unterlauf → Ton-Dienst neu, Overlay-Unterlauf → Overlays aus, Fence-Timeout → Bild-Dienst neu, Display-Treiberfehler → Treiber auslesen. Läuft das Display unter 55 Hz (Echo Spot: 50 Hz), versucht **„60 Hz erzwingen“** es umzustellen.
  Echo Spot mit INX-Panel (50 Hz ab Werk): **„Kernel mit 60 Hz einspielen“** spielt denselben Kernel wie das Spot-System mit 60 Hz ein (Release `spot-kernel`, Quelle `spot-kernel/`). Der alte Kernel wird vorher am PC gesichert, **„Alten Kernel zurückspielen“** holt ihn zurück (auch aus TWRP: Strom ab, Vol+ halten, Strom an).
  Wärme: Der Spot-Kernel senkt bei Hitze die Beleuchtung stufenweise. Ist diese **Wärme-Drossel** aktiv oder pendelt sie, bietet die Diagnose **„Wärme-Drossel der Beleuchtung aus“** an (Root, bis zum Neustart). Dazu kommen Handgriffe, die bei anderen Spot-Besitzern geholfen haben: **Kalt-Test** (über Nacht vom Strom), **Netzteil-Test** (Original oder Echo-Show-Netzteil) und ein vorsichtiger **Wärme-Test** zur Eingrenzung.
  Per Sprache: „Warum flackert der Echo Spot?“, „Prüf den Spot gründlich auf Fehler“.
- **Einrichtung vom PC:** Im Punkt **Einrichtung vom PC (WLAN, Server)** übernimmt **WLAN vom PC übernehmen** das WLAN des PCs
  (das Passwort geht nur über das USB-Kabel), **Jarvis-App einrichten** installiert die App und trägt Server-Adresse, Port und
  Fingerabdruck ein. Danach am Gerät nur noch mit dem Jarvis-Passwort anmelden.

**Was bremst das Gerät?** Die Diagnose prüft auch, warum ein Gerät ruckelt oder langsam ist, bei Jarvis und bei fremden Programmen:

- **Grafikkarte:** Last, Speicher, Temperatur und ob sie sich selbst bremst. Unter Windows auch, welche Programme sie belegen.
- **Speicherlecks:** Programme, deren Verbrauch seit einer früheren Prüfung stark gewachsen ist, und unter Windows auch Treiber. Dafür mindestens zweimal
  im Abstand von 10 Minuten prüfen. Belegter Speicher ist nach dem Beenden des Programms wieder ganz frei.
- **Prozessor:** Last je Programm und Drosselung.
- **Jarvis-KI:** übrig gebliebene KI-Prozesse.

Jeder Punkt hat passende Knöpfe (Programm beenden, Jarvis von der Grafikkarte nehmen, Energiesparplan umstellen). Per Sprache: „Mein PC ruckelt“,
„Was bremst meinen PC?“, „Such nach Speicherlecks“, danach „Behebe Punkt 2“.

## Fernsteuerung (wie TeamViewer)

Jedes Gerät im Jarvis-Netz kann jedes andere steuern: vom Handy den PC, vom PC einen anderen PC, das Handy oder einen Raspberry Pi.
Bildschirm sehen, Maus, Tastatur, Touch, bei mehreren Monitoren oben zwischen **1**, **2** … und **Alle** wechseln.

- **Öffnen:** HUD → Funktionen (Handy: Mehr) → **Fernsteuerung**, Gerät wählen → **Steuern**. Per Sprache: „Steuere meinen PC“, „Fernsteuerung für das Handy“, „Wechsel auf Bildschirm 2“, „Beende die Fernsteuerung“.
- **Bedienen am Handy:** Tippen = Klick, lang drücken = Rechtsklick, mit einem Finger ziehen = Maus ziehen, zwei Finger auseinander = Zoom, zwei Finger hoch/runter = scrollen. 🖱 schaltet den Touchpad-Modus an (Finger bewegt den Zeiger). ⌨ öffnet die Tastatur, ⌥ zeigt Sondertasten (Strg+C, Alt+Tab, Win, Task-Manager …).
- **Zugang:** Kein extra Code pro Sitzung. Alles läuft nur über deinen Jarvis-Server mit deiner Jarvis-Anmeldung (wie das HUD), nie offen im Internet. Das gesteuerte Gerät zeigt einen Hinweis. Einzelne Geräte lassen sich im Fenster sperren (⋯ → Sperren), am PC auch mit „Dieser PC darf ferngesteuert werden“.

Welche Geräte gehen:

| Gerät | Einrichtung |
|---|---|
| Windows-PC | Nichts. Der PC-Client meldet sich von selbst (mit allen Monitoren). Braucht Pillow, das Jarvis bei Bedarf selbst installiert. |
| Android-Handy/Tablet (ab Android 11) | Jarvis-App, dann Einstellungen → Bedienungshilfen → Installierte Apps → **Jarvis Fernsteuerung** → an. Ist der Schalter grau: App-Info von Jarvis → ⋮ → „Eingeschränkte Einstellungen zulassen“. |
| Raspberry Pi / Linux mit Bildschirm | Im Fenster unter „Gerät hinzufügen“ den fertigen Befehl kopieren und am Gerät im Terminal einfügen (fragt nur nach dem Jarvis-Passwort). Startet danach mit dem Desktop. |
| Simulierte Windows-/Linux-PCs | Erscheinen automatisch, solange sie laufen. |
| Android per USB am PC (Echo Spot, Rabbit R1, Handy) | USB-Debugging am Gerät an, Kabel an den PC mit Jarvis. Erscheint als „… (USB am PC)“. Beim Spot/R1 öffnet 🎨 die **Ansicht** neben dem Live-Bild: jede Änderung siehst du sofort am Gerät. |

Grenzen: Windows erlaubt keine Eingaben in Fenster mit Administratorrechten (z. B. Task-Manager als Admin) und zeigt den Sperrbildschirm/UAC nicht. Strg+Alt+Entf geht an echten PCs nicht (dafür „Sperren“). Android schickt höchstens etwa 3 Bilder pro Sekunde. Am Raspberry Pi mit Wayland besser auf X11 umstellen (`sudo raspi-config` → Advanced Options → Wayland → X11).

## AMP komplett über Jarvis steuern

Jarvis bedient das ganze AMP-Panel: alle Instanzen starten, stoppen, neu starten, hart beenden, aktualisieren,
Konsole lesen und Befehle senden, Backups, Dateien, Zeitplan, Einstellungen, Ports, Benutzer, Sitzungen, Protokoll
und jede andere AMP-API-Methode (die Liste kommt live aus dem Panel). Drei Wege, alle gleichwertig:

1. **Sprache/Chat (ohne Fenster):** „Welche Instanzen laufen?“, „Starte Minecraft“, „Starte Valheim neu“, „Fahre Minecraft runter“,
   „Läuft Minecraft?“, „Mach ein Backup von Minecraft“, „Sende an die Konsole von Minecraft: say Hallo“,
   „Stelle bei Minecraft die maximalen Spieler auf 20“, „Spiel das Backup von gestern bei Minecraft ein“ (fragt vorher).
2. **AMP-Konsole der Jarvis-Instanz:** `amp hilfe`, `amp liste`, `amp status Minecraft`, `amp start|stop|neustart|kill|update Minecraft`,
   `amp konsole Minecraft say hi`, `amp log Minecraft`, `amp backup Minecraft`, `amp backups Minecraft`, `amp panel`,
   `amp methoden whitelist`, `amp api Core/GetStatus @Minecraft`, oder frei: `amp wie viele spieler sind auf minecraft`.
3. **Fenster „AMP“** (Funktionen → AMP, am Handy Mehr → AMP): Instanzen mit CPU/RAM/Spielern, Knöpfe, Live-Konsole mit Eingabe,
   Backups, Dateien (lesen, bearbeiten, hochladen per Adresse, entpacken), Zeitplan, Einstellungen mit Suche, Panel-Seite und API-Seite.

**Einrichten (einmal):**
1. In AMP: **Configuration → User Management → Create User**, Name `jarvis`, langes Passwort, Rolle **Super Admins**.
2. In Jarvis: **Einstellungen → Zugangsdaten → AMP-Steuerung**: Panel-Adresse (wie im Browser), Benutzer, Passwort.
   Panel ohne echtes Zertifikat: Schalter „Selbst-signiertes Zertifikat erlauben“. Hat der Benutzer 2FA: den 2FA-Schlüssel eintragen.
3. „Speichern“, „Testen“. Ohne eigene Angaben nimmt Jarvis den AMP-Eintrag aus „Apps und Systeme überwachen“.

Sicherheit: Jarvis erkennt seine eigene Instanz und stoppt sich nicht ohne Bestätigung. Backup einspielen/löschen,
Dateien ändern und freie API-Aufrufe sind „kritisch“ (Jarvis fragt vorher, einstellbar unter Werkzeuge).
Instanzen und Adressen landen im Gehirn (abschaltbar).

**Mehr für AMP:**
- **Alle sichern:** „Sichere alle Instanzen“, Konsole `amp backup alle`, Fenster AMP → Panel → „Alle Instanzen sichern“, Kachel-Knopf ⛁.
- **Hart beenden, wenn eine Instanz komplett hängt:** „Beende Minecraft hart“, „Das Panel hängt“, Konsole `amp hart Minecraft` / `amp hart panel`.
  Erst AMP-Kill, reagiert AMP nicht, per SSH auf dem AMP-Server (`docker kill` bzw. `kill -9`), danach Neustart mit `ampinstmgr`.
  Dafür den AMP-Server einmal unter Root-Server eintragen und „AMP läuft auf diesem Server“ anhaken.
- **Benutzer, Rollen (Benutzergruppen), Rechte:** Fenster AMP → Panel → Benutzer / Rollen & Rechte.
  - Einfach: Bei einem Benutzer „+ Zugriff geben“ wählen, z. B. „Minecraft: Bedienen“. Stufen: Nichts, Ansehen, Bedienen, Verwalten.
    Jarvis legt dafür selbst eine passende Rolle an (z. B. „Minecraft · Bedienen“). Unter Rollen & Rechte hat jede Rolle eine Zeile je Instanz mit diesen vier Stufen.
  - Benutzer anlegen (Jarvis erzeugt ein Passwort), sperren, Passwort neu. Für Profis: „Einzelne Rechte“ suchen und erlauben/verbieten/zurücksetzen.
  - Per Sprache: „Gib Tom Bedienen für Minecraft“, „Die Rolle Freunde darf Minecraft ansehen“.
  - Bleibt die Benutzerliste leer, fehlt Jarvis' AMP-Benutzer meist das Recht zur Benutzerverwaltung. Das Fenster zeigt dann, was AMP geantwortet hat.
- **Kachel „AMP-Instanzen“** (Kacheln) und **Handy-Widget „AMP-Instanzen“**.
- **Instanzen verwalten (RAM, CPU, Speicher, alle Eigenschaften):** Fenster AMP → Panel → **Ressourcen** zeigt Server-RAM, Kerne,
  vergebene Grenzen je Instanz, Verbrauch, Platte und Datenspeicher. Grenzen direkt eintragen (z. B. `8 GB`, leer = unbegrenzt).
  **Ausbalancieren:** nach Bedarf (Verbrauch + 30 % Luft) oder gleich, Reserve fürs System (Standard 10 %, mind. 2 GB), Minimum je Instanz,
  „fest“ angehakte bleiben, auf Wunsch auch CPU-Kerne und Speicher (Instanzen zwischen Datenspeichern verschieben). Erst Vorschlag, dann Übernehmen.
  Fenster AMP → Instanz → **Instanz**: alle Eigenschaften wie „Edit Instance“ (Name, Beschreibung, RAM, RAM-Regel, Swap, CPU, CPU-Set, Autostart,
  Sperre, Firewall, Image, Willkommensnachricht, Gruppe, Netzwerk). Neue RAM-/CPU-Grenzen gelten nach einem Neustart der Instanz (Haken „neu starten“).
  Per Sprache: „Gib Minecraft 8 GB RAM“, „Gib Valheim 2 Kerne“, „Verteile den RAM“, „Verteile den RAM gleichmäßig“, „Übernimm die Verteilung“,
  „Wie ist der RAM verteilt?“, „Starte Minecraft automatisch“, „Benenne Valheim in Valheim Welt um“, „Verschiebe Minecraft auf Datenspeicher Platte2“.
  Konsole: `amp ram`, `amp ram Minecraft 8gb`, `amp cpu Minecraft 2`, `amp verteilen [gleich]`, `amp verteilen anwenden [neu]`, `amp speicher`,
  `amp verschiebe Minecraft Platte2`, `amp setze Minecraft autostart=ja`.

## Minecraft-Netzwerk (Proxy + Hub + Spiele-Server)

Jarvis bedient ein vorhandenes Minecraft-Netzwerk (Velocity-Proxy, Hub, Spiele-Server als AMP-Instanzen) direkt über AMP.
Jarvis kann dort nur das, was hier steht. **Alles andere geht nur auf devsven.de unter Netzwerk** (andere Plugins, Hub wechseln,
Server entfernen, erlaubte Versionen, Einstellungen). Neue Server aus `[servers]` in `velocity.toml` nimmt Jarvis von selbst in seine Liste auf.

- **Ansehen:** „Wie läuft das Minecraft-Netzwerk?“, „Zeig die Konsole von Hub im Minecraft-Netzwerk“.
- **Starten, stoppen, neu starten:** „Starte das Minecraft-Netzwerk“ (Proxy zuletzt), „Stoppe das Minecraft-Netzwerk“ (Proxy zuerst),
  „Starte Skyblock im Minecraft-Netzwerk neu“. Vor dem Start prüft Jarvis nur die Via-Plugins (siehe unten), sonst ändert ein Start nichts. Fehlt die EULA-Zustimmung oder benutzt AMP einen anderen Port
  als der Proxy, sagt Jarvis es nur.
- **Hart beenden:** „Beende Skyblock im Minecraft-Netzwerk hart“ (nur einzelne Server).
- **Update:** „Aktualisiere das Minecraft-Netzwerk“ (Paper, Purpur, Velocity). Solange die Server aus sind, werden auch die Via-Plugins geprüft, andere
  Plugins nicht. Danach trägt Jarvis die neue Version im Proxy ein.
- **Backup:** „Mach ein Backup vom Minecraft-Netzwerk“, „Sichere den Server Hub im Minecraft-Netzwerk“.
- **Neuer Server:** „Füge den Server Skyblock zum Minecraft-Netzwerk hinzu“, „… aus Vorlage Survival …“ (vorhandene AMP-Vorlage), „… mit Purpur …“.
  Hub wird er nur, wenn du es sagst: „Füge den Server Lobby als Hub zum Minecraft-Netzwerk hinzu“. Jarvis legt die Instanz an, wählt einen freien Port,
  stimmt der EULA zu, verbindet sie mit dem Proxy, startet sie und liest nach, ob alles stimmt. Er bekommt immer
  ViaVersion, ViaBackwards und ViaRewind. Danach auf devsven.de unter Netzwerk > Übersicht > Einstellungen dazunehmen und dort
  das Plugin Devsven_System installieren.
  Ist der Proxy aus, geht Anlegen und Kopieren trotzdem. Den Eintrag im Proxy holt Jarvis vor dem nächsten Start des Proxys nach. Startest du ihn im AMP-Panel oder
  auf devsven.de, dauert das bis zu 30 Minuten.
- **Server kopieren:** „Kopiere den Server Spiel 1 als Survival 2“ oder im Fenster **Kopieren**. Das wird ein neuer Server im Netzwerk mit derselben Welt, denselben
  Plugins und Einstellungen und so viel RAM wie das Original, aber mit eigenem Namen und Port. Läuft das Original, stoppt Jarvis es für das Kopieren und startet es
  danach wieder (fragt vorher und nennt die Spielerzahl). Plugins mit eigenem Port (z. B. eine Live-Karte) brauchen in der Kopie einen anderen.
- **Als Vorlage speichern:** „Speichere den Server Spiel 1 als Vorlage namens Survival“ oder im Fenster **Als Vorlage speichern**. Danach steht die Vorlage in der
  Auswahl bei „Server hinzufügen“. Der Proxy lässt sich weder kopieren noch als Vorlage speichern.
- Hat das Original das Plugin Devsven_System, meldet sich ein kopierter Server auf devsven.de unter dessen Namen, bis du das Plugin dort für ihn neu installierst.
- **Reparieren:** „Repariere das Minecraft-Netzwerk“. Jarvis liest erst nur und zeigt, was falsch ist, was geändert wird und welche Server neu starten müssen.
  Nach deinem Ja ändert Jarvis nur die falschen Stellen (Proxy-Modus, Server-Liste, Schlüssel, Online-Modus, Via-Plugins), sichert jede Datei vorher daneben
  (`.jarvis-<Zeit>.bak`) und prüft danach noch einmal. RAM, Server-Typ und andere Plugins bleiben. Der vorhandene Schlüssel im Proxy wird nie ersetzt.
- **Via-Plugins (von selbst):** ViaVersion, ViaBackwards und ViaRewind liegen immer aktuell auf dem Proxy und auf jedem Paper- und Purpur-Server, damit Spieler
  mit älteren und neueren Minecraft-Versionen reinkommen. Jarvis prüft vor jedem Start eines ausgeschalteten Servers, kurz nach dem eigenen Start und alle 12 Stunden.
  - Laufende Server ändert Jarvis nur, wenn im ganzen Netzwerk niemand spielt, und startet sie dann neu (Proxy zuletzt). Spielt jemand oder ist die Spielerzahl
    unbekannt, versucht Jarvis es alle 30 Minuten wieder. Ausgeschaltete Server startet Jarvis dafür nie.
  - Quelle ist Modrinth (nur fertige Versionen, Prüfsumme geprüft). ViaVersion und ViaBackwards haben immer dieselbe Nummer. Neuere Dateien bleiben, alte kommen in den
    AMP-Papierkorb. Ist Modrinth nicht erreichbar, nimmt Jarvis Fehlendes von einem anderen Server des Netzwerks.
  - In der `config.yml` von ViaVersion leert Jarvis `block-versions` und `block-protocols`. Welche Versionen rein dürfen, stellst du nur auf devsven.de ein. Auf dem
    Proxy gilt dazu `velocity-ping-interval: 60` und `velocity-ping-save: true`.
  - Startet ein Server mit der neuen Version nicht, holt Jarvis die vorigen Dateien zurück, startet einmal neu und schickt dir eine Meldung. Dieselbe Version versucht
    Jarvis danach nur noch, wenn du „Repariere das Minecraft-Netzwerk“ sagst.
  - „Sind die Via-Plugins aktuell?“ nennt den Stand je Server, im Fenster steht er unter jedem Server. Einen Start über das AMP-Panel oder devsven.de merkt Jarvis erst
    bei der nächsten Prüfung.
- **Neuer Server in AMP, Zugriff für devsven.de:** Legst du in AMP einen neuen Minecraft-Server an, gibt Jarvis dem AMP-Benutzer von devsven.de
  nach etwa 2 Minuten von selbst „Verwalten“ für genau diesen Server und schickt eine kurze Info. Ein ausgeschalteter Server geht dafür an.
  Andere Spiele bekommt die Webseite nie. Die Frage mit **Zugriff geben** und **Nein** kommt nur noch, wenn es dreimal nicht klappt, du den Server schon
  einmal abgelehnt hast oder devsven.de plötzlich einen anderen AMP-Benutzer nennt.
  Eingerichtet wird der Server danach auf devsven.de unter Minecraft › Neue Server.
  Per Sprache: „Gib devsven.de Zugriff auf den Server Skyblock 2“ (Jarvis fragt vorher), „Auf welche Minecraft-Server fehlt devsven.de der Zugriff?“.
- **Spieler ansehen:** „Wer spielt gerade?“, „Wer ist gebannt?“, „Wer steht auf der Whitelist?“.
- **Kicken, bannen, entbannen:** „Kicke Max wegen Spam“, „Banne Max für 7 Tage wegen Griefing“, „Banne Max“ (dauerhaft), „Entbanne Max“.
  Das läuft über das Plugin Devsven_System auf dem Proxy und gilt im ganzen Netzwerk. Läuft das Plugin nicht oder kennt es den Spieler nicht, sagt Jarvis
  das und macht nichts. Beim Entbannen sieht Jarvis auch in der Bannliste jedes Spielservers nach. Einen IP-Bann hebt Jarvis nicht auf.
- **Whitelist:** „Setz Max auf die Whitelist“, „Nimm Max von der Whitelist“, „Schalte die Whitelist an“, „Schalte die Whitelist aus“. Gilt für jeden laufenden
  Spielserver, ausgeschaltete nennt Jarvis. Steht ein Name mit falscher Kennung (UUID) auf der Liste, sagt Jarvis das.
- **„Erledigt“** sagt Jarvis bei Spielern erst, wenn das Nachlesen auf dem Server es bestätigt. Sonst nennt Jarvis Server und Grund.
- **Name nicht eindeutig** (z. B. Java „Max“ und Bedrock „.Max“): Jarvis fragt nach. Im Fenster den Namen antippen, dann ist es genau dieser Spieler.
- **Jarvis fragt vorher:** hart beenden, Update, neuer Server, Kopieren, Reparieren, Bann und Whitelist an oder aus immer; Stopp und Neustart, wenn Spieler online sind.
  Kick, Entbannen und Whitelist dazu/weg gehen direkt.
- **Wer darf das?** Ändern darf nur der Inhaber an einem angemeldeten Gerät (Fenster oder App). Über Discord, SMS, Telefon und
  Home Assistant kann man das Netzwerk nur ansehen.
- **Sperre:** An Servern des Netzwerks gehen auch über die allgemeinen AMP-Funktionen keine Konsolenbefehle, Dateien, Einstellungen, Zeitpläne,
  Wiederherstellungen, RAM- oder Namensänderungen. Lesen geht. Andere AMP-Server (z. B. Valheim) sind davon nicht betroffen.
- Adressen: Java `<Panel-Adresse>:25565`, Bedrock `<Panel-Adresse>:19132` (UDP).
- Konsole: `amp netz status | start | stop | neustart | update | backup [server]`, `amp netz konsole <server>`, `amp netz hart <server>`,
  `amp netz plus <name> [vorlage] [hub]`, `amp netz kopie <server> [name]`, `amp netz vorlagen`, `amp netz vorlage <server> [name]`, `amp netz reparieren`. Fragt Jarvis nach, denselben Befehl mit `ja` am Ende wiederholen.

### Kachel und Handy-Widget

- **Kachel „Minecraft-Netzwerk“** (Designer → Kacheln, oder „Jarvis, zeig Minecraft-Netzwerk groß“): Zustand, Spieler, Adressen (antippen = kopieren), Knöpfe Start/Stopp/Neustart fürs ganze Netzwerk und je Server, Fortschritt laufender Abläufe.
- Zahnrad an der Kachel: Teile ein/aus (Adressen, Knöpfe, Server-Liste …) und Optionen: Proxy zeigen, Spieler, CPU/RAM, Bedrock-Adresse, nur ausgeschaltete Server, Nachfragen vor Stopp, Sortierung, Höchstzahl, Aktualisieren alle 10 s – 5 Min., was beim Antippen eines Servers passiert.
- **Handy-Widget „Minecraft-Netzwerk“**: Kopf mit „x/y an · Spieler“, Adresse, Knöpfe ▶ Start, ■ Stopp, ↻ Neu, ⚙ Öffnen und die Server-Zeilen. Einstellungen (Widget lange drücken → Einstellungen): Netzwerk, Knöpfe an/aus, Stopp erst nach zweitem Tippen, Adresse Java/Bedrock/beide/aus, Proxy-Zeile, Spieler, nur ausgeschaltete Server, Anzahl Zeilen, was Antippen tut, Server-Zeile antippen = Server starten/stoppen.
- Einzelne Server per Sprache: „Starte den Server Skyblock im Minecraft-Netzwerk“, „Stoppe den Proxy im Minecraft-Netzwerk“, „Starte Skyblock im Minecraft-Netzwerk neu“.

## Jarvis-Knoten (Raspberry Pi ohne Bildschirm)

Ein Raspberry Pi (oder ein anderer kleiner Linux-Rechner) ohne Bildschirm wird zur festen Brücke von Jarvis zu Hause: immer an,
verbunden mit dem AMP-Server. Jarvis nutzt darüber USB, WLAN, Bluetooth, GPIO und das Heimnetz, auch wenn am PC kein HUD offen ist.
Steuern geht per Sprache/Chat an jedem Jarvis-Gerät (PC, Handy, Uhr) oder im Fenster **Raspberry Pi** (Geräte → Raspberry Pi).

**Karte beschreiben (empfohlen, am Windows- oder Linux-PC mit Jarvis):**
1. SD-Karte in den Kartenleser am PC stecken.
2. **Geräte → Raspberry Pi** öffnen: Karte, Raspberry Pi und WLAN wählen, **Karte beschreiben**. Oder ohne Fenster sagen:
   „Flash die SD-Karte für den Pi 4“. Jarvis nennt die Karte und fragt vor dem Löschen nach.
3. Windows-Abfrage am PC mit **Ja** bestätigen. Jarvis meldet sich, wenn die Karte fertig ist.
4. Karte in den Pi, Strom an. Nach 3 bis 5 Minuten (ältere Pis länger) steht er im Fenster.

WLAN und Jarvis-Zugang kommen immer gleich mit drauf. Beschrieben werden nur SD-Karten und Wechselmedien im Kartenleser, nie eine
eingebaute Platte, die Systemplatte oder eine externe Festplatte. Steckt ein Netzwerkkabel, nimmt der Pi das Kabel, sonst das WLAN
(eingebaut oder Stick), auch wenn sich das im Betrieb ändert.

**Images** (mit jeder Jarvis-Version neu gebaut, Grundlage Raspberry Pi OS Lite):
| Raspberry Pi | Image | Umfang |
| --- | --- | --- |
| 5, 500, 4, 400, 3 B, 3 B+ | [64 Bit](https://github.com/Kirakodo/Jarvis_AMP/releases/download/raspberry-pi/jarvis-knoten-pi.img.xz) | alles |
| 3 A+, Zero 2 W | 64 Bit | leichte Version |
| 1, 2, Zero, Zero W | [32 Bit](https://github.com/Kirakodo/Jarvis_AMP/releases/download/raspberry-pi/jarvis-knoten-pi-32bit.img.xz) | leichte Version |

Leichte Version: diese Pis haben zu wenig Arbeitsspeicher oder einen zu alten Prozessor. Zustand, USB, WLAN, Bluetooth, GPIO und Befehle
gehen. ESP/ThinkKira/R1/Echo flashen, Heimnetz-Suche und Mitrechnen im Cluster gehen nicht. Pi 1, 2 und Zero haben kein eingebautes
WLAN: Kabel oder WLAN-Stick nehmen.

**Karte schonen** (im Image immer an): Protokolle, Zwischendateien und Auslagerung liegen im Arbeitsspeicher, geschrieben wird gebündelt,
Jarvis aktualisiert sich höchstens einmal am Tag. Im Zustand steht, wie viel auf die Karte geschrieben wurde. Einen älteren Pi stellst du
mit **Karte schonen** im Zustand oder „Schone die Karte vom Pi“ um. Protokolle sind dadurch nach einem Neustart weg.

**Von Hand** (anderer PC): Image mit dem **Raspberry Pi Imager** schreiben („Eigenes Image verwenden“, Einstellungen anpassen: **Nein**),
dann auf dem Laufwerk **bootfs** die Datei `jarvis.txt` ausfüllen. Die Werte zeigt Jarvis unter **Raspberry Pi → Von Hand einrichten**.
Die Passwörter löscht der Pi danach aus `jarvis.txt`.

Ohne PC: `jarvis.txt` leer lassen. Findet der Pi kein Netz, öffnet er nach etwa 2 Minuten das WLAN **Jarvis-Setup**
(Passwort `jarvis-setup`). Am Handy damit verbinden, `http://10.42.0.1` öffnen und alles eintragen. Mit LAN-Kabel geht die
Einrichtungsseite im Heimnetz unter `http://jarvis-knoten.local`.

Anderes Gerät (Orange Pi, Mini-PC, Debian/Ubuntu/Armbian): im Terminal
`curl -fsSL https://raw.githubusercontent.com/Kirakodo/Jarvis_AMP/main/pi/install-knoten.sh | sudo bash`, danach `sudo jarvis-knoten-setup`.

Was der Knoten kann:
| Bereich | Per Sprache (Beispiele) |
| --- | --- |
| Zustand: Modell, Temperatur, CPU, RAM, Speicher, IP, WLAN, Stromversorgung | „Wie geht es dem Pi?“ |
| USB: Geräte, serielle Anschlüsse (ESP, Arduino), USB-Sticks, Audio, Kameras | „Was steckt am Pi per USB?“ |
| WLAN: Status, Netze suchen, verbinden, vergessen | „Verbinde den Pi mit dem Gäste-WLAN“ |
| Bluetooth: Geräte in der Nähe | „Welche Bluetooth-Geräte sieht der Pi?“ |
| GPIO (BCM-Nummer): schalten und lesen | „Schalte GPIO 17 am Pi an“ |
| Befehl (bash, fragt vorher nach) | „Führe df -h auf dem Pi aus“ |
| Neu starten, herunterfahren | „Starte den Pi neu“ |

- **ESP/ThinkKira per USB am Knoten:** erscheinen im Fenster Geräte mit dem Anschluss „… (am <Knoten>)“. Update, Befehle und
  Einstellungen gehen dann immer über genau diesen Knoten.
- **GAT am Knoten im ThinkKira-Programm und in der App (ThinkKira-Brücke):** Steckt ein ThinkKiraGAT per USB am Knoten, finden es
  das ThinkKira-Programm am PC und die App im selben WLAN von selbst. Einmal koppeln:
  1. In Jarvis: Funktionen → Werkzeuge → Knoten → Reiter **ThinkKira** → **Code zeigen** (oder sagen: „Zeig mir den ThinkKira-Code“).
  2. Im ThinkKira-Programm oder in der App auf der Startseite die gefundene Brücke antippen und den Code eintippen.

  Der Code gilt 10 Minuten und für ein Programm. PC und Handy können danach gleichzeitig mit dem GAT arbeiten und es aktualisieren.
  Im Reiter ThinkKira kann man gekoppelte Programme wieder entfernen. Die Brücke antwortet nur im Heimnetz (Port 8287, unverschlüsselt);
  von unterwegs geht der Weg über Jarvis. M5 und SX laufen über ihr eigenes WLAN und folgen an der Brücke später.
- **Heimnetz, Bluetooth, RuView:** ist am PC kein HUD offen, übernimmt der Knoten die Aufträge, die sonst der PC macht. Ein PC mit offenem HUD geht vor.
- **Updates** holt sich der Knoten selbst, kurz nach dem Server (wie der PC, mit Rollback). Neues Image nur für eine neue Grundlage nötig.
- **Neu einrichten** (andere Adresse/Passwort): per SSH `sudo jarvis-knoten-setup --neu`. SSH ist aus; einschalten mit `SSH=ja` und
  `PI_PASSWORT=…` in `jarvis.txt` (Benutzer `jarvis`).
- Fehlersuche: Protokolle auf dem Pi unter `/home/jarvis/.openjarvis/launcher/knoten.log` und `/var/lib/jarvis-knoten/setup.log`.

### Geräte vom Handy aus flashen (ohne PC)

1. Gerät per USB an den Raspberry Pi stecken.
2. In der App: **Geräte → Geräte flashen** (oder „Welche Geräte kann ich flashen?“).
3. **Am USB suchen** drücken. Von selbst sucht Jarvis nie. Es zeigt dann, was wo steckt, und bietet den besten Weg an: Heimnetz, dann Raspberry Pi, dann PC.

| Gerät | Ohne PC |
|---|---|
| Echo Spot, Rabbit R1, rundes Display, ESP/ThinkKira, SD-Karte | komplett am Raspberry Pi (64 Bit, volle Version) |
| Echo Spot mit TECHO5, schon im WLAN | Einrichten ganz ohne Kabel, über Home Assistant |

- Zum Flashen muss das Gerät immer per Kabel an einem Raspberry Pi oder PC hängen. Tasten am Gerät drückst du weiter selbst.
- Die leichte Version (Pi 1, 2, Zero, 3 A+) kann nicht flashen.
- Sicherungen brauchen Platz auf der SD-Karte des Pi: Echo Spot etwa 13 GB, Rabbit R1 etwa 16 GB. Nimm eine Karte ab 32 GB.
- Während ein Gerät beschrieben wird, startet der Raspberry Pi nicht neu und aktualisiert sich nicht.

## Geräteschutz beim Umflashen

Jarvis fasst beim Umflashen, Einrichten und Zurücksetzen nur das eine richtige Gerät an. WLAN-Debugging am Handy darf an bleiben.

- **Nur am Kabel:** Es zählen nur Geräte, die laut Betriebssystem per USB an diesem PC oder Raspberry Pi hängen. Geräte über WLAN bekommen dabei keinen Befehl.
- **Nur sicher erkannt:** R1 und Echo müssen sich eindeutig ausweisen. Handys sind gesperrt, auch solche mit demselben Chip wie der R1.
- **Unklar:** Jarvis fragt im Fenster „Ist das der Rabbit R1?“ mit Seriennummer. Bis zu deinem Ja passiert nichts. Unklare Geräte mit SIM-Karte oder Jarvis-App bleiben auch nach Ja gesperrt.
- **Mehrere passende Geräte:** Jarvis bricht ab. Nur das eine anstecken, dann nochmal starten.
- Was Jarvis sieht, aber nicht anfasst, steht im Fenster unter „Wird nicht angefasst“.

## Rabbit R1 als Jarvis-Gerät

Jarvis macht aus einem Rabbit R1 ein eigenes Jarvis-Gerät: Android mit der Jarvis-App als Startbildschirm und Sprachassistent.
Seitentaste lange drücken = mit Jarvis sprechen, Rad = lauter/leiser. Alles läuft vollautomatisch über USB an einem
Jarvis-Knoten (Raspberry Pi, empfohlen) oder an einem PC mit offenem Jarvis (Linux, Windows mit x64-Prozessor).

> **Achtung:** Umflashen löscht alles auf dem R1 und ersetzt rabbitOS. Die Garantie erlischt, der Rabbit-Dienst geht danach
> nicht mehr. Bricht es mittendrin ab (Kabel, Strom), kann der R1 unbrauchbar sein. Ohne Sicherung kein Zurück zum Original.

So geht es:

1. R1 auf mindestens 80 % laden. Ein USB-C-**Daten**kabel bereitlegen (manche Kabel laden nur).
2. Im HUD **Werkzeuge → Rabbit R1** öffnen oder sagen: „Mach meinen Rabbit R1 zum Jarvis-Gerät“.
3. Gerät wählen (Knoten oder PC). **„Vorher komplett sichern“** anlassen (ca. 11 GB, nur damit geht es zurück).
4. **„R1 zum Jarvis-Gerät machen“** drücken und bestätigen.
5. Jarvis sagt (auch als Push), wann du den R1 **ausschalten** (Einstellungen › Ausschalten) und **neu anstecken** sollst: Kabel abziehen, bis der Bildschirm dunkel ist, wieder einstecken. Siehst du nur die Lade-Animation, Kabel nochmal abziehen und einstecken. Jarvis erkennt den R1 nur in der ersten Sekunde nach dem Einstecken.
   Kabel dann stecken lassen, bis Jarvis „Fertig“ meldet (20–40 Minuten).

Was Jarvis dabei macht: Werkzeuge einrichten (mtkclient, adb/fastboot, unter Windows den USB-Treiber UsbDk mit
Administrator-Abfrage), Android-13-Basis-Image aus dem [r1_escape](https://github.com/RabbitHoleEscapeR1/r1_escape)-Release
laden und per Prüfsumme prüfen, optional alles sichern, Bootloader entsperren, Basis aufspielen, danach Jarvis-App,
Startbildschirm, Sprachassistent, WLAN (vom PC/Knoten), Deutsch, Server-Adresse und Anmeldung einrichten. Am R1 muss nichts
eingetippt werden.

| Sprache | Was passiert |
|---|---|
| „Mach meinen Rabbit R1 zum Jarvis-Gerät“ | Umflashen mit Sicherung (Jarvis fragt vorher nach) |
| „… ohne Sicherung“ | Umflashen ohne Sicherung |
| „Wie weit ist der R1?“ | Fortschritt und was du gerade tun sollst |
| „Setz den R1 aufs Original zurück“ | Original aus der Sicherung zurückschreiben |
| „Richte Jarvis auf dem R1 neu ein“ | nur App, Startbildschirm, WLAN, Anmeldung (löscht nichts) |
| „Brich das Umflashen ab“ | geht nur, solange noch nichts geschrieben wird |

**Sicherung:** liegt auf dem Gerät, an dem der R1 beim Umflashen steckte, im Ordner `~/.openjarvis/r1/sicherung/`.
Wiederherstellen geht nur von dort (Fenster Rabbit R1 → Sicherungen → „Original wiederherstellen“).

**Probleme:**
- Linux-PC meldet „Kein Zugriff auf den USB-Anschluss“: die im Fehler angezeigte udev-Regel einmal ausführen, R1 neu einstecken.
  Der Jarvis-Knoten hat sie schon.
- Windows mit ARM-Prozessor (z. B. Surface Pro X): geht nicht (kein UsbDk-Treiber), Knoten oder x64-PC nehmen.
- Windows findet den R1 im Fastboot-Modus nicht: im Geräte-Manager den Fastboot-Treiber zuweisen oder den Knoten nehmen.


## Echo Spot als Jarvis-Gerät

Jarvis macht aus einem **Amazon Echo Spot (1. Generation, 2017)** ein Jarvis-Gerät: LineageOS 18.1 (Android 11) mit der
Jarvis-App als Startbildschirm und Sprachassistent statt Alexa, mit runder Ansicht für den 480×480-Bildschirm.
Mute-Taste lange drücken = mit Jarvis sprechen. Alles läuft über USB an einem Jarvis-Knoten (Raspberry Pi, empfohlen)
oder an einem PC mit offenem Jarvis (Linux, Windows mit x64-Prozessor).

> **Achtung:** Umflashen löscht alles auf dem Spot und ersetzt Fire OS/Alexa. Die Garantie erlischt. Beim Entsperren wird der
> Startbereich neu geschrieben: Bricht es genau da ab (Kabel, Strom), kann der Spot unbrauchbar werden (meist per USB zu retten).
> Zurück zu Alexa geht jederzeit (frisches Fire OS von Amazon), mit Sicherung auch genau der alte Stand.

So geht es:

1. Den Spot vorher **nicht ins WLAN** lassen (ein neues Amazon-Update könnte das Entsperren sperren).
2. Ein Micro-USB-**Daten**kabel bereitlegen. Der Anschluss ist hinten unter der Abdeckung.
3. Im HUD **Werkzeuge → Geräte → Echo Spot** öffnen oder sagen: „Mach meinen Echo Spot zum Jarvis-Gerät“.
4. Gerät wählen (Knoten oder PC). **„Nach dem Entsperren alles sichern“** anlassen (ca. 9 GB).
5. **„Echo Spot zum Jarvis-Gerät machen“** drücken und bestätigen.
6. Wenn Jarvis es sagt (auch als Push): Spot vom Strom nehmen, **alle drei Tasten oben** (Lauter, Leiser, Mute) halten, Strom
   wieder einstecken, loslassen, wenn „FASTBOOT“ auf dem Bildschirm steht, dann das USB-Kabel einstecken.
   Kabel und Strom stecken lassen, bis Jarvis „Fertig“ meldet (40–60 Minuten).

Was Jarvis dabei macht: Werkzeuge einrichten (adb/fastboot, [firebreak](https://github.com/bboe/firebreak) in eigener
Python-3.12-Umgebung, unter Windows USB-Treiber mit Administrator-Abfrage), LineageOS-Image für den Spot
(lineageos-echo-kiosk-satellite, Release `rook-…` von [jxlarrea](https://github.com/jxlarrea/lineageos-echo-kiosk-satellite) bzw. [jfarcher](https://github.com/jfarcher/lineageos-echo-kiosk-satellite)) laden und
per Prüfsumme prüfen, mit amonet-rook (R0rt1z2) entsperren, optional sichern, LineageOS per TWRP aufspielen, danach Jarvis-App,
Startbildschirm, Sprachassistent, WLAN, Deutsch, Server-Adresse und Anmeldung einrichten. Die Kiosk-App des Images wird
ausgeschaltet.

| Sprache | Was passiert |
|---|---|
| „Mach meinen Echo Spot zum Jarvis-Gerät“ | Umflashen mit Sicherung (Jarvis fragt vorher nach) |
| „… ohne Sicherung“ | Umflashen ohne Sicherung |
| „Wie weit ist der Echo Spot?“ | Fortschritt und was du gerade tun sollst |
| „Setz den Echo Spot auf Alexa zurück“ | gesicherten Stand zurückschreiben (sonst frisches Fire OS) |
| „Richte den Echo ohne PC ein“ | Echo, der schon TECHO5 hat: Add-on, Uhr und Sprache übers Heimnetz (Home Assistant oder Handy), ohne PC und Kabel |
| „Richte Jarvis auf dem Echo Spot neu ein“ | nur App, Startbildschirm, WLAN, Anmeldung (löscht nichts) |

### Echo Spot mit TECHO5 (ohne Android)

Fenster **Echo Spot** → Reiter **Android oder TECHO5**:

- **Auf TECHO5 umbauen:** braucht einen Spot mit LineageOS am USB-Kabel. Hat er schon TECHO5, erkennt Jarvis das und richtet ihn nur fertig ein.
- **WLAN über USB eintragen:** WLAN-Name und Passwort eintippen. Ein gemerktes WLAN steht schon im Feld. Ohne Eintrag nimmt Jarvis das WLAN des PCs, das geht nur, wenn der PC selbst im WLAN ist.
- **Echo einrichten:** WLAN, Home Assistant, Jarvis-Add-on, Uhr und Sprache für einen Spot, der schon TECHO5 hat.

### Nach dem Flashen: nichts mehr am Gerät eintippen

- Der PC trägt beim Flashen alles selbst ein: WLAN des PCs, Server-Adresse + Port, Fingerabdruck und die Anmeldung (Einmal-Link). Mit root direkt, ohne root übernimmt die App die Adresse beim ersten Start. Jarvis prüft danach, ob es geklappt hat.
- Echo-Images bringen eine fremde Kiosk-App als Geräte-Besitzer mit. Jarvis entfernt sie beim Einrichten (braucht root), Jarvis ist dann das System.
- Muss doch etwas am Gerät eingegeben werden: Die Einrichtung läuft im Vollbild, auf runden Bildschirmen im Kreis-Layout, mit eigener Jarvis-Tastatur (nur Ziffern, Punkt, Doppelpunkt; beim Fingerabdruck 0–9 und A–F). „ABC“ holt für eigene Domains die normale Tastatur.

### Bedienung wie Alexa (Echo-Modus)

- Von Android ist nichts zu sehen: keine Leisten, kein Android-Lautstärkeregler, kein „Was ist neu“. Jarvis macht die App zum Geräte-Besitzer und sperrt das Gerät auf Jarvis. Tippen oder Wischen am Rand öffnet dann nichts mehr von Android.
- **Am Gerät musst du nichts tun:** Steckst du Echo Spot oder R1 per USB an den PC mit Jarvis, spielt Jarvis bei Bedarf die passende App auf, sperrt Android und startet Jarvis, ganz ohne Klick (abschalten mit `JARVIS_ECHO_AUTO=0`). Nur wenn eine andere App (z. B. die Kiosk-App des Images) die Sperre blockiert, einmal **Nur Jarvis einrichten** im Fenster wählen.
- **Android-Leisten ganz weg:** Beim Anstecken schaltet Jarvis (mit root) auch die Android-Oberfläche ab: keine Statusleiste oben, kein Zurück-Pfeil unten, auch nicht beim Wischen am Rand. Zurückholen: Fenster **Echo Spot** → **Android-Leisten zurück** (oder „Hol die Android-Leisten am Spot zurück“).
- **Schnellmenü und Stummschalten ohne Wischen:** Oben im Kreis sitzt ein kleiner Griff, Antippen öffnet das Schnellmenü. Lange auf eine freie Stelle drücken geht auch. Im Schnellmenü: Mikrofon aus (roter Ring, oben roter Knopf „Mikro aus“, Antippen = wieder an) und **Stumm** (Jarvis spricht nicht). Die Mute-Taste oben am Spot schaltet das Mikrofon ebenfalls; meldet das Image sie unter einem anderen Code, erkennt die App sie trotzdem (steht unten in den Einstellungen).
- **Sparmodus (flüssiger):** Am Echo und R1 läuft Jarvis standardmäßig sparsam: kein Leucht-Filter auf den Ringen, die Ringe drehen nur beim Zuhören, Denken und Sprechen, im Ruhezustand wird nichts dauernd neu gezeichnet. Wer die vollen Effekte will: Echo-Einstellungen → „Effekte (langsamer)“.
- **Kein Chat:** Am Echo/R1 gibt es keine Chat-Ansicht. Egal wie sie aufgerufen wird (nur „Jarvis“, Push, Taste), sie geht sofort wieder zu; Jarvis antwortet mit Stimme und Kreis.
- **Nie eine Tastatur:** Am Echo/R1 ruft kein Feld die Android-Tastatur, die App lässt keine zu und der PC schaltet die Tastatur-App beim Verschlanken ab (zurück mit „Android-Leisten zurück“).
- **Hört von selbst auf:** Spricht nach „Jarvis“, nach einer Taste oder nach dem Mikro-Knopf niemand, hört Jarvis nach der eingestellten Zeit wieder nur aufs Wachwort (Echo-Einstellungen → „Aufhören zuzuhören“, tippen = 4/6/10/15/30 s/Aus; oder „Hör nach 10 Sekunden auf zuzuhören“). Nach einem Satz reichen 1,5 s Ruhe, dann geht er an Jarvis.
- **Android auf das Nötigste:** Steckt der Echo/R1 per USB am PC, schaltet Jarvis alle Android-Apps ab, die ein Jarvis-Gerät nicht braucht (Browser, Musik, Kalender, Uhr, Startbildschirm, fremde Apps des Images …), dazu Animationen, Hintergrund-Suchen, Standort und Systemtöne. Jarvis und WebView werden vorkompiliert. Nichts wird gelöscht: „Android-Leisten zurück“ im Fenster Echo Spot holt alles zurück.
- **Tasten:** Lauter/Leiser regeln sofort bei jedem Druck, Halten regelt weiter, Jarvis zeigt den Lautstärke-Ring. Android zeigt keinen eigenen Regler mehr.
- Der Jarvis-Kreis steht genau in der Mitte des runden Bildschirms.
- Keine Handy-Leiste und keine Knöpfe vom PC oder Handy. Jedes Fenster füllt den Kreis (beim R1 den ganzen Bildschirm), der Inhalt steht mittig mit großen Knöpfen und lässt sich scrollen.
- Die App schaltet sich selbst in den Geräte-Modus, sobald sie den runden Bildschirm erkennt. Ein neues Einrichten ist dafür nicht nötig.
- Einstellungen am Gerät (Schnellmenü → Einstellungen) sehen aus wie bei der Galaxy Watch: runde Liste, Zeilen mit farbigem Symbol und Schalter, oben und unten werden die Zeilen kleiner und blasser, am rechten Rand zeigt ein Bogen beim Blättern, wo du bist. Inhalt: Nicht stören, Mikrofon, Helligkeit, Lautstärke, Jarvis spricht, Lichtring (an/aus, Stil, Verhalten beim Warten, Helligkeit), Startbild, Nachtmodus und ganz unten „Alle Einstellungen“.
- Alle Listen am Echo (auch „Alle Einstellungen“ und Fenster) werden zum Rand kleiner. Am R1 blättert das Drehrad Zeile für Zeile wie die Lünette einer Uhr, Drücken (Enter) tippt die Zeile in der Mitte an.

### Lichtring und alles am PC einstellen

Am PC im Fenster **Echo Spot** (bzw. **Rabbit R1**) → Reiter **Ansicht**. Jede Änderung übernimmt das Gerät sofort, am Gerät selbst musst du nichts tun.
- **Lichtring (Rand):** an/aus, Stil (Jarvis mit drehenden HUD-Segmenten, Alexa als glatter Ring, nur Segmente, Welle, Lichtpunkte), Verhalten beim Warten (aus, dezent, immer an), Breite, Helligkeit, Tempo, Glühen, Bewegung, gelber Ring bei Meldungen und eine Farbe je Zustand (hört zu, denkt, spricht, Mikrofon aus, Meldung, wartet, Lautstärke). Links in der Vorschau zeigt „Ring zeigen“ den Ring in jedem Zustand.
- **Gerät (wie Alexa):** Nicht stören, Mikrofon aus, Bildschirm-Helligkeit, Lautstärke, Statuszeile, Schnellmenü per Wischen, Zurück per Wischen.
- **Meldungen von oben einblenden** (Gruppe „Aufgaben & Meldungen“): zeigt Ansagen und alles, was sonst nur ans Handy geht. Aus = keine Hinweis-Fenster mehr am Gerät. Jarvis sagt Meldungen weiter an (still macht „Nicht stören“), der gelbe Ring bleibt. Geht auch am Gerät (Einstellungen → Meldungen von oben) und per Sprache: „Blende die Benachrichtigungen am Echo Spot aus“.
- Was du am Gerät umstellst (z. B. Nicht stören), steht danach auch am PC. Beim R1 ist der Ring eckig und pulsiert statt zu drehen.
- Per Sprache geht es auch, z. B. „Mach den Ring am Echo rot, wenn er zuhört“ oder „Stell den Ring auf Alexa-Stil“.
- Lichtring am Rand im Jarvis-Stil: Cyan = Jarvis hört zu, denkt oder spricht. Rot = Mikrofon aus. Gelb = neue Meldung (antippen löscht sie). Farben und Stil stellst du am PC ein (siehe unten).
- Lautstärke: Die Tasten zeigen den Pegel als weißen Ring und eine Zahl von 0 bis 10.
- Von oben wischen öffnet das Schnellmenü wie bei der Uhr: Uhrzeit und Datum, sechs runde Knöpfe (Nicht stören, Mikrofon, Sprechen, Start, Nachtuhr, Einstellungen) und Helligkeit/Lautstärke als breite Pillen (irgendwo antippen oder ziehen).
- Vom linken Rand wischen = zurück (schließt auch die Einstellungen).
- Mute-Taste kurz = Mikrofon aus/an (wie bei Alexa), doppelt = Schnellmenü. Lässt sich unter Echo Spot → Tasten ändern.
- Nicht stören: keine Töne und keine Ansagen. Wecker und Timer klingeln trotzdem. Ein laufender Timer steht oben am Rand.
- Die Uhrzeit des Geräts wird beim Einrichten fest auf Europe/Berlin gestellt.

### WLAN weg

Geht das WLAN verloren, verbinden sich Echo Spot und R1 selbst wieder: nach 20 Sekunden der erste Versuch, bei jedem dritten wird das WLAN kurz aus- und eingeschaltet, danach immer weiter (höchstens 5 Minuten Pause). War beim Einschalten noch kein Netz da, lädt sich Jarvis, sobald der Server erreichbar ist.

### Updates am Echo

- Am Echo gibt es keine Android-Updates. Jarvis spielt stattdessen das neueste Image für das Modell auf. Dazu: Echo per USB an den PC, dann im Fenster Echo Spot **Update suchen** tippen, in der Gerätediagnose **Update suchen und einspielen** tippen oder sagen „Aktualisiere den Echo“. Daten und Einstellungen bleiben.
- Gibt es kein neueres Image, ändert sich nichts und Jarvis sagt es dir. Für Android 11 (LineageOS 18.1) gibt Google seit Februar 2024 keine Sicherheitsupdates mehr heraus, deshalb bleibt der Sicherheitsstand 2024-02-05 stehen.

### Andere Echos

Im Fenster oben **„Welcher Echo?“** wählen (am Kabel erkennt Jarvis das Modell selbst). Darunter steht für jedes Modell genau,
wie du an die USB-Buchse kommst und wie der Start-Modus geht. Per Sprache: „Wie flashe ich meinen Echo Show 5?“

| Echo | Was geht | USB | Start-Modus |
|---|---|---|---|
| Echo Spot (1. Gen., 2017) | alles automatisch | Micro-USB hinten zwischen Strom- und Audio-Buchse unter aufgeklebter Abdeckung (abhebeln) | Strom ab, 3 Tasten oben halten, Strom an |
| Echo Show 5 (2. Gen., C76N8S) | alles automatisch | Micro-USB hinten neben Strom | Strom ab, Lauter + Leiser + Mikrofon-aus halten, Strom an |
| Echo Dot (2. Gen., RS03QR) | alles automatisch, ohne Bildschirm als Sprach-Lautsprecher (ungetestet) | Micro-USB hinten (= Strombuchse) | Kabel ab, Punkt-Taste halten, Kabel an, los bei grünem Ring |
| Echo Dot (3. Gen., nur D9N29T) | automatisch, aber **USB-Kabel anlöten** | keine Buchse, Testpunkte auf der Platine | Kabel an, 1–2 s später Aktionstaste bis Ring grün |
| Echo Show 5 (1. Gen.), Show 8 (1. und 2. Gen.) | einmal selbst entsperren (XDA-Paket), ab TWRP macht Jarvis den Rest | Micro-USB hinten | siehe Fenster |
| Echo Input (2018) | nur entsperren/Root, kein Image → keine Jarvis-App (ungetestet) | Micro-USB | Kabel ab, Aktionstaste halten, Kabel an, weiter halten bis Licht grün |
| Echo Link (2018) | nur entsperren/Root, kein Image → keine Jarvis-App (ungetestet) | Micro-USB innen auf der Platine, Gehäuse öffnen | siehe Fenster |
| Echo (2. Gen.) | nur entsperren/Root, kein Image → keine Jarvis-App | siehe Fenster | Punkt-Taste wie Dot 2 |

Nicht möglich (kein Entsperren oder kein Image): Echo 1./3./4. Gen., Echo Plus, Dot 3 ab 2019 (C78MP8), Dot mit Uhr, Dot 4/5,
Pop, Flex, Studio, Link Amp, Sub, Show 1./2. Gen., Show 5 (3. Gen.), Show 8 (3./4. Gen.), Show 10/11/15/21, Spot (2. Gen., 2024), Hub.

**Sicherung:** liegt auf dem Gerät, an dem der Spot beim Umflashen steckte, im Ordner `~/.openjarvis/spot/sicherung/`.

**Runde Ansicht:** Jarvis erkennt den runden Bildschirm selbst. Von Hand: `?rund=1` (an) oder `?rund=0` (aus) an die Adresse hängen.

**Aussehen und Tasten einstellen:** Menü → Echo Spot → Reiter **Ansicht** bzw. **Tasten**. Der Spot übernimmt jede Änderung sofort.

- Vorlagen mit einem Klick (15): Standard, Nachttisch, Küche, Minimal, Klassisch analog, Alles im Blick, Smart Home, Wecker, Sternenhimmel, Polarlicht, Wortuhr, Büro, Retro, Familie, Ozean.
- Live: Jede Änderung erscheint sofort auf dem Spot, ohne Update am Gerät.
- Über 100 Einstellungen in Gruppen (zusätzlich Farbe und Größe je Baustein, 2. Zeitzone, Wochentage, Mondphase, Jahresfortschritt, Spruch des Tages, eigenes Hintergrundbild, Wischen, Doppeltippen, lange drücken): Uhr (digital, analog mit Strichen/Zahlen/römisch/Punkten, in Worten; Stil, Größe, 12 Stunden, Sekunden, Blinken, Zeigerfarbe), Farben & Schrift (Akzent-, Text-, Hintergrundfarbe, Hintergrund Verlauf/Sterne/Polarlicht/Ringe, Schriftart, Textgröße, Helligkeit, Leuchtring, Animationen, Einbrennschutz), Datum/Gruß/Countdown/eigener Text, Wetter-Umfang, Termine (Anzahl, Tage, Ort, „in 20 Min“, ganztägige), Aufgaben, Jarvis-Kreis, Meldungen, Home-Assistant-Werte, Nacht (Zeit, Farbe, Helligkeit, nur Uhr, ganz schwarz), Seiten automatisch wechseln, Reihenfolge der Bausteine.
- Ansicht: Start mit Uhr-Ansicht oder gleich Jarvis, Uhr digital/analog/aus, Sekunden, Datum, Wetter, Termine (Anzahl), Aufgaben, letzte Meldung, Jarvis-Kreis (Tippen = sprechen), Werte aus Home Assistant, Farbe, Nachtmodus mit Uhrzeit. Mit runder Vorschau.
- Tasten: Lauter, Leiser und Mute je kurz, lang und doppelt. Möglich sind Lauter, Leiser, Ton aus/an, Mit Jarvis sprechen, Uhr ↔ Jarvis, Chat zeigen, Termine, Wetter, Nichts oder ein eigener Befehl (z. B. „Mach das Licht im Wohnzimmer an“).
- Per Sprache: „Zeig auf dem Echo Spot die Uhr analog“, „Termine auf dem Spot aus“, „Leiser lang am Spot soll das Licht ausmachen“.
- Meldet der Spot die Mute-Taste als Ein/Aus-Taste, schaltet kurz immer den Bildschirm aus. Lang geht trotzdem.
## Rundes Display als Jarvis-Gerät

Waveshare **ESP32-S3-Touch-AMOLED-1.75** (rund, 466 × 466 Punkte, Mikrofon, Lautsprecher). Eigene Firmware in `rund-firmware/`,
gebaut auf GitHub (Release `rund-display`). Der Server malt die Seiten, das Display zeigt sie: Uhr, Wetter, Heute, Zuhause, Schnellmenü und
22 weitere (siehe unten). Entsperren ist nicht nötig, zurück zum Original geht immer.

So geht es:

1. Display mit einem USB-C-**Daten**kabel an den PC stecken (Jarvis muss dort offen sein). Ein Raspberry Pi mit Jarvis geht auch.
2. In Jarvis **Werkzeuge → Geräte → Rundes Display** öffnen.
3. Unter „WLAN, Server und Name“ nur etwas eintragen, wenn es anders sein soll als gemerkt. Das Display kann nur 2,4 GHz.
4. **„Am USB suchen“** und dann **„Jarvis aufspielen“** drücken. Jarvis prüft erst, was da steckt, und fragt dann nach.
5. Kabel stecken lassen, bis „Verbindung prüfen“ fertig ist. Danach reicht jedes USB-Netzteil.

| Am Display | Was passiert |
|---|---|
| Tippen oder „Jarvis“ sagen | mit Jarvis sprechen |
| Doppelt tippen, links/rechts wischen | nächste Seite, vorige Seite |
| Von oben wischen oder lange drücken | Schnellmenü (Lautstärke, Helligkeit, sechs Knöpfe) |
| Von unten wischen | Alle Funktionen |
| Taste BOOT kurz, doppelt, lang | sprechen, Alle Funktionen, Mikrofon aus/an |
| Taste PWR kurz | Uhr |

Alles davon ist umstellbar: Aussehen → Bedienung, Wischen, Tasten am Display. Möglich sind jede Seite, sprechen, lauter/leiser, heller/dunkler,
Mikrofon, Nicht stören, Musik, alle Lichter aus, Wetter/Uhrzeit/Tag vorlesen, Jarvis schreiben, WLANs, nächste Vorlage, nichts und drei **eigene Befehle** (ein Satz wie beim Sprechen).
Auch Schütteln lässt sich belegen. Wischen gilt auf der Uhr, auf den anderen Seiten blättert es.

**Seiten:** Timer, Wecker, Stoppuhr, Fokus-Timer, Musik, Licht (mit Helligkeit und Farbe), Szenen, Vorhersage, Sonne und Mond, Kalender, Einkauf, Aufgaben,
Notizen, Meldungen, Kameras, Weltuhr, Zähler, Würfel, Lampe, Server, Cluster, Aussehen, Gerät. Unter Aussehen → „Seiten und Menü“ wählst du, welche neben der Uhr liegen
(bis zu 8), welche unter „Alle Funktionen“ stehen und welche Knöpfe das Schnellmenü hat.

| Sprache | Was passiert |
|---|---|
| „Flash das runde Display“ | prüfen, sichern, aufspielen, verbinden (Jarvis fragt vorher nach) |
| „Mach das runde Display leiser“ | Lautstärke, genauso Helligkeit, Mikrofon, Nicht stören, Drehung |
| „Zeig auf dem runden Display die Uhr analog“ | Aussehen ändern, auch Vorlagen |
| „Zeig auf dem runden Display den Timer“ | jede Seite öffnen |
| „Doppelt drücken am runden Display soll die Musik öffnen“ | Tasten und Gesten belegen, auch mit eigenem Satz |
| „Sag auf dem runden Display: Essen ist fertig“ | Durchsage |
| „Zeig die WLANs auf dem runden Display“ | WLAN-Liste am Display öffnen |
| „Zeig die Benachrichtigungen auf dem runden Display“ | alle Meldungen mit ihren Aktionen |
| „Setz das runde Display aufs Original zurück“ | Software vom Hersteller oder die eigene Sicherung |

- **Aussehen:** Knopf „Aussehen“ oder Designer → Rundes Display. Die Vorschau ist genau das Bild, das das Display bekommt.
- **Startseite selbst gestalten:** Designer → Rundes Display → **Startseite**.
  1. Element im Bild mit Finger oder Maus dorthin ziehen, wo du es haben willst. An der Mitte rastet es ein.
  2. „Element hinzufügen“: Uhrzeit, Zeigeruhr, Datum, Wetter, Regen, Termine, Aufgaben, Timer, letzte Meldung, Gerät aus Home Assistant, Knopf, Jarvis-Kreis, eigener Text Ringe, Linien, Flächen und mehr (bis zu 20).
  3. Element antippen: Größe, Farbe, Inhalt und was beim Antippen am Display passiert.
  4. „Farben, Hintergrund und Schrift“ gilt nur für deine Startseite. „wie Zifferblatt“ nimmt, was dort eingestellt ist.
  - 57 Vorlagen mit Vorschaubild in neun Gruppen (Einfach, Große Zahlen, Mein Tag, Wetter, Zuhause, Bedienen, Zeiger, Ringe, Stil). Antippen übernimmt sie samt Farben, „Rückgängig“ geht jederzeit.
  - Am Handy: Element im Bild antippen, die Einstellungen kommen darunter. Mit den Pfeilen verschiebst du genau.
  Das Display übernimmt alles sofort. Ausschalten zeigt wieder das normale Zifferblatt, deine Startseite bleibt gespeichert.
  - Per Sprache: „Pack das Wetter oben auf die Startseite vom runden Display“, „Mach dort die Uhr größer“, „Nimm die Termine von der Startseite“, „Nimm für die Startseite die Vorlage Knöpfe“.
- **Cluster:** Seite wie „Server“, nur für alle Geräte zusammen: CPU, RAM, Platte, Kerne, erledigte Aufgaben. Weiterblättern zeigt jedes Gerät und was es gerade tut. Antippen öffnet es: Mitrechnen an oder aus und wie viel Jarvis dort höchstens nimmt.
- **Seiten wechseln nie von selbst**, auch am Echo Spot und R1: nur durch Wischen, Tippen, Tasten oder Sprache. Meldungen, Anrufe, Timer und Antworten kommen kurz groß, danach ist die Seite von vorher wieder da.
- **Mehrere WLANs:** am Display „Alle Funktionen“ → Gerät → WLANs. Netz antippen, Passwort auf der runden Tastatur eintippen, OK. Bis zu 8 merkt es sich und nimmt das stärkste, das gerade da ist. Findet es keins, reicht ein Tipp auf den Bildschirm. Geht auch in Jarvis auf der Karte des Displays unter „WLANs“. Die Passwörter bleiben auf dem Display.
- **Tastatur:** überall, wo etwas einzugeben ist: „+ Neu“ bei Einkauf, Aufgaben und Notizen, „Andere Zeit“ beim Timer, „Eintippen“ beim Zähler, Name vom Display, Frage an Jarvis. Lange drücken: oberste Reihe gibt Ziffern, s gibt ß, Umschalten stellt Großbuchstaben fest. Am Echo Spot (runder Bildschirm) erscheint dieselbe Tastatur bei jedem Eingabefeld in Jarvis, in den Android-Einstellungen nicht.
- **Neue Benachrichtigungen** kommen von selbst ins Bild, auch alles, was sonst nur ans Handy geht (Mail, Einkauf, fertige Arbeit, Alarme …): Der Ring leuchtet, die Meldung steht 20 Sekunden groß da, dann kommt die Seite von vorher wieder. Bedienst du das Display gerade, wartet sie kurz. In der Ruhezeit leuchtet der Ring nicht, bei „Nicht stören“ steht sie nur in der Liste.
- **Kommt sicher an:** Die Anzeigezeit zählt erst, wenn das Bild am Display ist. War das Display kurz ohne WLAN oder gerade in Benutzung, kommt die Meldung danach (bis zu einer Stunde später). Mehrere erscheinen nacheinander. Wie lange eine stehen bleibt und ob ein Ton kommt, stellst du unter Kommunikation → Benachrichtigungen ein.
- **Benachrichtigungen ansehen:** Seite Meldungen. Antippen öffnet eine, hoch und runter wischen blättert durch alle, nach rechts geht zurück zur Liste. Der große Knopf ist die passendste Aktion (Mail vorlesen, Kamera ansehen, Erledigt …), dazu Vorlesen, alle Aktionen (etwas dazu schreiben, in 10 Minuten nochmal, als Aufgabe merken) und Ausblenden. Links öffnen sich am Handy. Ausgeblendetes lässt sich zurückholen, solange es nicht älter als einen Tag ist.
- **Neues WLAN oder neue Server-Adresse per USB:** anstecken, eintragen, „WLAN und Server eintragen“. Das löscht nichts.
- **Meldungen ausblenden:** Aussehen → „Meldungen von oben einblenden“ aus, oder „Blende die Benachrichtigungen auf dem runden Display aus“. Dann leuchtet das Display bei neuen Meldungen nicht auf und zeigt keinen Text.
- **WLAN weg:** Das Display verbindet sich von selbst neu und startet dafür bei Bedarf sein Funkteil neu.
- **Kommt nicht ins WLAN:** Das Display zeigt den Grund (WLAN nicht gefunden, Passwort falsch …). Am USB-Kabel steht er auch in Jarvis auf der Karte unter „Am USB-Kabel“, samt den Netzen, die das Display sieht, wenn du neu einrichtest.
- **Design:** 25 Vorlagen, 8 Uhren (digital, analog, Wörter, übereinander, drei Ringe, Planeten, Reaktor, binär), 17 Hintergründe oder ein eigenes Bild, vier Karten-Stile.
- **Timer und Wecker** klingeln am Display mit „Stopp“ und „Noch 5 Minuten“. Ob nur eigene oder alle, stellst du unter Aussehen → „Timer, Wecker und Updates“ ein.
- **Updates** kommen über WLAN von selbst: zwischen 3 und 5 Uhr, nur wenn das Display seit 30 Minuten nicht benutzt wurde und gleich kein Wecker klingelt. Klappt es nicht, bleibt die alte Firmware. Abschaltbar unter Aussehen, sofort geht es mit „Aktualisieren“ oder „Aktualisiere alles“.
- **Braucht die neue Firmware:** Wischen auf Funktionen, Taste doppelt, PWR-Taste, Schütteln, Akku-Anzeige, laufende Sekunden bei Timer und Stoppuhr, mehr als drei Seiten neben der Uhr, Tastatur, WLAN-Liste, Wischen durch Meldungen und Listen.
- **Display wird nicht gefunden:** BOOT gedrückt halten, kurz RESET drücken, BOOT loslassen, dann „Am USB suchen“.
- **Sicherungen** liegen auf dem PC in `~/.openjarvis/rund/`.

## ESP-Geräte und ThinkKira

Jarvis verwaltet ESP-Geräte im Heimnetz: Tasmota, WLED, ESPHome, ESPEasy, Meshtastic und die eigene Firmware ThinkKira (M5, SX, GAT).

- **Fenster:** Menü → Werkzeuge → „Geräte (ESP)“, oder Kachel „ESP-Geräte“. Reiter Übersicht, Steuern/Befehle, Update, Einstellungen, Bearbeiten. Unter Befehle zeigt bei jedem ThinkKira-Gerät `help`, was es kann, dazu `info`, `status`, `update`, `neustart`, `nodes`, `funk`, `suchen` und mehr (ab Firmware M5 0.9.16, SX 0.8.15, GAT 0.9.19). Für ThinkKira zusätzlich Konfigurator, Loader, Designer, Karte, Übersicht (die Web-Werkzeuge der Firmware, über Jarvis geladen).
- **ThinkKira-Programm in Jarvis:** Im Fenster Geräte ganz vorn **ThinkKira-Programm** antippen, oder sagen: „Öffne ThinkKira“. Es ist dieselbe Oberfläche wie am PC und in der App: Start, Karte, Gerät, Designer, Firmware.
  - Alle ThinkKira-Geräte aus der Geräteliste sind dabei, egal ob Jarvis sie über WLAN, den PC, einen Jarvis-Knoten oder Home Assistant erreicht. Ein GAT am Knoten erscheint von selbst, ohne Koppeln. **Nochmal suchen** lässt Jarvis das Heimnetz durchsuchen.
  - Geht auch von unterwegs. Firmware lädt Jarvis. GAT-Update geht am USB des Knotens oder PCs, nicht über Bluetooth.
  - Nicht dabei: MQTT für das GAT und „Ohne Internet aktualisieren“. Ein neues Gerät ohne ThinkKira am PC mit dem ThinkKira-Programm aufspielen.
  - Die Oberfläche kommt aus dem Release `oberflaeche` des Repos ThinkKira und ist nach jeder neuen Version spätestens nach 10 Minuten aktuell.
- **Verbindung:** Heimnetz, USB und Bluetooth laufen über den **PC-Client** (Jarvis-HUD am PC muss offen sein). Der Server selbst sieht das Heimnetz nicht.
- **Unterwegs übers Handy:** Ist die Jarvis-App (ab Brücke api 10) offen, meldet sie ihre lokalen Netze (Hotspot/WLAN). Jarvis sucht dann auch dort, und Geräte in diesem Netz werden übers Handy gesteuert, geprüft und per WLAN aktualisiert (Firmware aus dem Internet). PC und Handy zusammen: Suche läuft über beide. USB und Bluetooth gehen nur am PC.
- **Suchen:** Netz-Scan (Ports, ARP mit Espressif-Kennungen, mDNS), USB-Liste, Bluetooth-Suche oder Adresse eintragen.
- **Update:**
  - ThinkKira per USB: ESP32 mit esptool, GAT per UF2-Laufwerk (am Jarvis-Knoten hängt Jarvis das Laufwerk selbst ein). Firmware kommt aus dem neuesten GitHub-Release.
  - Vor dem Schreiben per USB prüft Jarvis USB-Chip und Chip-Nummer. Steckt am Anschluss ein anderes Gerät, wird nichts geschrieben. Ein neues Gerät am selben Anschluss einfach neu eintragen.
  - Ohne „Gerät komplett löschen“ bleiben die gemerkten Werte im Gerät (Bluetooth-Kopplung, Design beim SX).
  - ThinkKira per WLAN: Befehl `upd` (ab Firmware mit Fern-Update; ältere Geräte einmal per USB oder Menü aktualisieren). Jarvis verfolgt das Gerät, bis die neue Version läuft, und sagt Bescheid, auch wenn es nicht geklappt hat (z. B. Akku unter 30 %, WLAN weg).
  - **Mehrere gleichzeitig:** in der Übersicht **Alle aktualisieren** oder Geräte ankreuzen und **Ausgewählte aktualisieren**. Jedes Gerät hat seinen eigenen Balken. GATs am USB kommen nacheinander dran, weil ihr Update-Laufwerk nicht verrät, zu welchem Gerät es gehört.
  - Tasmota/WLED/ESPEasy per OTA, ESPHome über Home Assistant (`update.install`).
- **Sprache (ohne Fenster):** „Wie geht es meinen ESP-Geräten?“, „Suche ESP-Geräte“, „Update ThinkKira per USB“, „Aktualisiere alle ThinkKira“, „Update M5Nr1 und SXNr2“, „Starte Wohnzimmer LED neu“, „Schalte Flur Tasmota an“, „Status von ThinkKira M5“, „Öffne den ThinkKira Loader“.
- **Werkzeuge:** Gruppe „ESP & ThinkKira“ (`geraete_*`, `geraet_*`). Update und Entfernen fragen nach.
- **Endpunkte:** `/j/esp` (GET Liste, POST `aktion=…`), `/j/tk/<m5|sx|gat>/<seite>` und `/j/tk/<modell>/fw`, ThinkKira-Programm `/j/tk/app/` (Schnittstelle `/j/tk/app/api/…`).

## WLAN-Sensor (RuView)

[RuView](https://github.com/ruvnet/RuView) (Open Source, MIT) macht aus WLAN-Funkwellen einen Raumsensor: Anwesenheit, Personenzahl, Bewegung und Sturz, durch Wände und ohne Kamera. Nach einer Kalibrierung mit genau einer Person auch Atmung und Puls (Schätzung, kein Medizingerät).

- **Hardware für echte Werte:** 1 bis 3 ESP32-S3-Boards (je ca. 9 €) mit RuView-Firmware. Ohne Boards läuft RuView im **Demo-Modus** (simulierte Daten, überall als „Demo-Daten“ markiert).
- **Ohne SSH einrichten:** Fenster WLAN-Sensor → Einrichten → „Automatisch einrichten“, oder sagen: „Richte den WLAN-Sensor ein“. Jarvis nutzt seinen eigenen Server-Zugang (Root-Server) und startet das Skript selbst als root. Steht der Server dort noch nicht, einmal Adresse + root-Passwort eingeben: Jarvis trägt seinen Schlüssel ein, das Passwort wird nicht gespeichert. Hat Jarvis schon Zugang zu diesem Server, richtet er RuView nach dem Start einmal von selbst ein (Einstellung `rv_auto`). Auch „Mach das Board zum WLAN-Sensor“ startet die Einrichtung, falls nötig. Im Modus „Echte Knoten“ öffnet das Skript UDP 5005 in ufw/firewalld selbst (nur für die Heim-IP). Eine Firewall beim Hoster (Web-Oberfläche) muss man dort freigeben.
- **Weg 1, auf dem Jarvis-Server (empfohlen):** einmal als root `curl -fsSL https://raw.githubusercontent.com/Kirakodo/Jarvis_AMP/main/server/ruview/ruview-setup.sh | bash`. Das Skript startet den Container `jarvis-ruview` (Abbild `ruvnet/wifi-densepose`) und den Umschalter `jarvis-ruview-ctl`. RuView startet und stoppt mit der AMP-Instanz. Weboberfläche/API nur intern (Port 47300 auf localhost/Docker-Netz, Token). Im Modus „Echte Knoten“ öffnet der Server UDP 5005 nur für die eingetragene Heim-IP.
- **Board zum WLAN-Sensor machen (per USB):** Board an den PC stecken (Jarvis-HUD am PC offen), Fenster WLAN-Sensor → Reiter **Boards** → „Board erkennen“ → „Zum WLAN-Sensor machen“, oder sagen: „Mach das Board zum WLAN-Sensor im Wohnzimmer“ (Jarvis fragt vorher, weil das Board überschrieben wird). Jarvis erkennt Chip und Speicher selbst (esptool), nimmt die passende Firmware aus den RuView-Releases (ESP32-S3: 4-MB-Paket ohne Display, auch für 8/16 MB; ESP32-C6: C6-Paket; andere Chips werden abgelehnt), prüft die Prüfsummen, trägt WLAN (vom PC gelesen, Passwort bleibt am PC), Ziel-IP (öffentliche IP des Jarvis-Servers bzw. eigener RuView-Server), UDP 5005 und eine Knoten-Nummer ein und stellt RuView auf dem Server auf „Echte Knoten“ mit deiner Heim-IP um. Danach liest Jarvis kurz mit, ob das Board ins WLAN kommt. Nur 2,4-GHz-WLAN. UDP 5005 öffnet Jarvis auf dem Server selbst (ufw/firewalld).
- **Weg 2, eigener RuView-Server** (PC, Raspberry Pi): Einstellungen → Zugangsdaten → RuView, Adresse + Token. Steht er im Heimnetz, fragt Jarvis über den PC (Jarvis-HUD am PC offen).
- **Fenster:** Menü → Werkzeuge → „WLAN-Sensor“, oder Kachel „WLAN-Sensor“. Reiter Live (Raum von oben, Messwerte, Anwesenheit der letzten 3 Stunden, Knoten), Einrichten, Boards, Hilfe.
- **Sprache (ohne Fenster):** „Ist jemand zuhause?“, „Wie viele Leute sind im Raum?“, „Wann war zuletzt jemand da?“, „Puls laut WLAN-Sensor“, „Öffne den WLAN-Sensor“, „Starte den WLAN-Sensor“, „Stoppe den WLAN-Sensor“, „Mach das Board zum WLAN-Sensor“, „Richte den WLAN-Sensor ein“.
- **Push:** möglicher Sturz (nur echte Messung) → Push an App und Uhr (Art „WLAN-Sensor“).
- **Gehirn:** Sensor, Quelle und Knoten werden als Fakt gelernt. Anwesenheit je Minute bleibt 24 Stunden.
- **Werkzeuge:** Gruppe „WLAN-Sensor (RuView)“ (`raum_status`, `raum_vitalwerte`, `raum_sensor_zeigen`, `raum_sensor_server`, `raum_aufnahme`, `raum_knoten_einrichten` (kritisch), `raum_knoten_liste`, `raum_sensor_einrichten`).
- **Endpunkte:** `/j/ruview` (GET Raumbild + Server-Stand, POST `aktion=start|stop|update|test|aufnahme_start|aufnahme_stop|auto|knoten_pruefen|knoten_einrichten|knoten_vergessen`).

## Daten-Labor (sammeln, Pandas, Tableau, Gephi)

Jarvis sammelt Daten und analysiert sie mit dem PyData-Stack (Pandas, NumPy, SciPy, NetworkX) auf dem Server. Tableau und Gephi sind eigene Desktop-Programme: Jarvis baut ihre Kernfunktionen im Fenster nach und exportiert Dateien, die beide direkt öffnen.

- **Fenster:** Menü → Werkzeuge → „Daten-Labor“, oder Kachel „Daten-Labor“. Reiter Datensätze, Tabelle, Analyse, Diagramm, Netz, Sammeln, Export.
- **Sammeln:** Datei (CSV/TSV mit deutschem Zahlenformat, Excel, JSON/JSONL, Parquet, GEXF/GraphML), Link (CSV/JSON/Excel), eingefügte Tabelle (auch Markdown), Home-Assistant-Verlauf, Jarvis selbst (Gedächtnis, Werkzeug-Protokoll, WLAN-Sensor), von Hand. **Sammler** holen Daten im Hintergrund (Link oder HA-Entitäten, Abstand in Minuten, anhängen oder ersetzen). Jarvis erkennt Zahlen, Datum und Ja/Nein selbst.
- **Tabelle (Pandas-Bausteine):** Filter, Gruppieren, Zeitraster (Stunde bis Jahr), Sortieren, Erste N, Kreuztabelle (Pivot), Datumsteil, Rechnen, Doppelte/Leere weg. Spaltenkopf antippen sortiert. Ergebnis als neuen Datensatz speichern.
- **Analyse:** „Frag deine Daten“ (die KI wählt nur Bausteine, Pandas rechnet; ohne KI: Auffälligkeiten), Auffälligkeiten (Lücken, Trends, Zusammenhänge, Ausreißer), Steckbrief je Spalte (wie `describe()`), Korrelations-Matrix.
- **Diagramm (wie Tableau):** Spalten auf X, Y und Farbe ziehen (oder antippen/auswählen), Rechnung wählen. Balken, Linie, Fläche, Punkte (mit Trendlinie und R²), Verteilung, Heatmap, Kennzahl. Ansichten speichern, Dashboard aus allen Ansichten, PNG/SVG.
- **Netz (wie Gephi):** Von/Nach-Spalte (jede Zeile eine Verbindung) oder „verbinden, wenn sie dasselbe teilen“. Knoten, Kanten, Dichte, Gruppen (Louvain, Modularität), PageRank, Grad, Betweenness, Kräfte-Layout zum Zoomen und Antippen.
- **Export:** Tableau `.hyper` (braucht `tableauhyperapi`, nur x86-Server), Excel (Daten, Steckbrief, Auffälligkeiten), CSV, CSV für deutsches Excel, JSON, Parquet, Gephi `.gexf` (mit Layout, Farben je Gruppe, Größe nach PageRank), GraphML, Gephi-Tabellen (knoten.csv/kanten.csv), Jupyter-Notebook mit Pandas-Code, ZIP-Paket. Optional nur das Analyse-Ergebnis. In der Handy-App öffnet der Download im Browser über einen Link, der 15 Minuten gilt.
- **Sprache (ohne Fenster):** „Analysiere Ausgaben: wofür gebe ich am meisten aus?“, „Analysiere Gewicht pro Monat“, „Exportiere Ausgaben für Tableau / für Gephi / als Notebook“, „Trag 80,5 in den Datensatz Gewicht ein“, „Sammle jede Stunde sensor.strom_verbrauch in Strom“, „Welche Datensätze habe ich?“, „Öffne das Daten-Labor“.
- **Gehirn:** jeder Datensatz (Spalten, Quelle, Auffälligkeiten) und jede beantwortete Frage wird als Fakt gelernt (abschaltbar: Einstellungen → Alle Geräte → Daten-Labor).
- **Werkzeuge:** Gruppe „Daten-Labor“ (`daten_liste`, `daten_analysieren`, `daten_zeigen`, `daten_eintragen`, `daten_sammeln`, `daten_export`).
- **Ablage:** `data/datenlabor/<id>/` (data.pkl + meta.json). Pakete kommen mit dem AMP-Update (`pandas numpy openpyxl pyarrow networkx scipy`, optional `tableauhyperapi`).
- **Endpunkte:** `/j/daten` (GET Liste, POST `aktion=quelle|neu_leer|zeilen|profil|diagramm|netz|frage|ansicht_speichern|ansicht_loeschen|als_neu|umbenennen|loeschen|zeile|sammler|sammeln_jetzt|link`), `/j/daten/upload`, `/j/daten/{id}/export?fmt=…`, `/j/daten/dl/{token}`.

## Simulationen (kleine abgeschlossene KIs beobachten)

Es gibt zwei Arten: das **Lernexperiment** (Standard) und **Klassisch** (mit Befehlen, Charakter und auf Wunsch Pflegen, Gefühls- und Spielwerten).

### Lernexperiment: Was macht sie, was lernt sie, wie lernt sie?

Eine KI ist in einer Welt eingeschlossen, die du baust. Sie erfährt nur, welche Dinge es gibt. Dass die Welt geheime Regeln hat („Kugel und Ring öffnen das Tor, aber nur nachts“), muss sie selbst herausfinden.

- **Starten:** Menü → Werkzeuge → „Simulationen“ → **Neu**. Je KI das **Gehirn** wählen: **Von null** (nur Neugier, kein Sprachmodell) oder ein **Sprachmodell**, das auf dem Server läuft. Alle KIs eines Versuchs bekommen dieselbe Welt und dieselben Regeln, jede in ihrer eigenen Kopie.
- **Regeln:** Jarvis denkt sie sich aus (auch für dich geheim) oder du schreibst sie auf, eine je Zeile. Im **Welt-Designer** legst du sie direkt zur Welt fest. Ein Ding namens „Tor“ in einer Wandlücke sperrt alles dahinter, bis eine Regel es öffnet. Morgens um 6 geht es wieder zu.
- **Ablauf eines Versuchs:** Sie sagt vorher, was passiert, probiert es aus und vergleicht. Was wirklich passiert, entscheidet der Server, nicht das Modell.
- **Lernt gerade:** Versuch, Grund, Erwartung, Ergebnis und die **Lernkurve** (wie viele Regeln sagt sie richtig vorher). Der **Zwilling** erlebt dasselbe, merkt sich aber nur die letzten 12 Versuche. Der Abstand zwischen beiden ist echtes Lernen. Beim Sprachmodell prüft der Server alle 10 Versuche mit zwei getrennten Anfragen.
- **Notizbuch:** was sie sicher weiß, was sie vermutet, wo sie umgelernt hat, beim Sprachmodell auch ihre eigenen Vermutungen.
- **Eingreifen** (sie erfährt nichts davon, jeder Eingriff steht als Strich in der Lernkurve): Regel heimlich ändern, neue Regel, Ding dazulegen oder wegnehmen, zweite KI mit anderem Gehirn starten, **in eine neue Welt umziehen** (Notizbuch kommt mit, daneben startet ein Neuling ohne Notizen), Regeln verraten.
- **Eingeschlossen:** kein Internet, keine Werkzeuge, kein Gedächtnis von Jarvis, keine anderen Simulationen, nur Modelle auf dem Server (Ollama-Cloud-Modelle sind gesperrt). Antworten, die nicht in ihre Welt passen, verwirft der Server. Antwortet das Modell nicht, pausiert der Versuch.
- **Sprache (ohne Fenster):** „Starte eine Lern-Simulation“, „Starte eine Simulation mit Regeln: Kugel leuchtet; Ring klingt“, „Was hat Sim 1 heute gelernt?“, „Warum macht sie das?“, „Ändere heimlich eine Regel“, „Neue Regel für Sim 1: Kugel und Ring leuchten nachts“, „Leg Sim 1 eine Glocke hinein“, „Nimm Sim 1 den Kegel weg“, „Setz eine zweite KI zu Sim 1“, „Zieh Sim 1 in eine neue Welt um“, „Lös die Regeln von Sim 1 auf“.
- **Gehirn:** Was sie gelernt hat, steht als Fakt in Jarvis' Gehirn (Quelle „Simulation“).
- **Werkzeuge:** `sim_starten` (`modus`, `regeln`), `sim_gelernt`, `sim_eingreifen`. **Endpunkt:** `/j/sim` POST `aktion=lern` (`was` = regel_aendern|regel|regel_weg|ding_dazu|ding_weg|zweite|umzug|aufloesen, `text`).

### Klassisch

Jarvis startet bis zu **32** kleine KIs, jede in ihrer eigenen kleinen Welt (Zimmer, Werkstatt, Garten oder eine Welt, die du selbst beschreibst). Du schaust zu, was jede einzelne KI wann macht, z. B. wann einer KI ohne Aufgabe langweilig wird und sie sich selbst beschäftigt.

- **Fenster:** Menü → Werkzeuge → „Simulationen“ (oder Kachel „Simulationen“). Reiter **Neu**, **Läuft**, **Auswertung**.
- **Neu:** Vorlage wählen (Langeweile-Test, Eine Aufgabe dann nichts, Aufgabe kommt später, Charaktere vergleichen, Mit/ohne Gefühlswerte) oder selbst einstellen:
  - **Alle gleich** oder **Jede einzeln (so wie ich es ihr sage)**: Bei „Jede einzeln“ bekommt jede Simulation eine eigene Karte mit Name, Welt, Gehirn, Modell, Gefühlswerten, Charakter, Tempo und Befehlen. „Alle wie Sim 1“ kopiert die Einstellungen.
  - Anzahl 1–32, Welt, Gehirn (**Sprachmodell** = echte KI, Standard das lokale Modell und damit kostenlos; oder **Regel-KI**, schnell ohne Modell)
  - **Modell:** je Simulation ein eigenes Ollama-Modell (z. B. `qwen3.5:4b`, `llama3.2:3b`). Fehlt es auf dem Server, lädt Jarvis es selbst herunter.
  - **Was ist in der Welt?** Schreib einfach eine Liste („Sofa, Katze, Gitarre, Kühlschrank“). Jarvis baut daraus die Welt. Mit „Leere Welt“ gibt es nur das, was du einträgst.
  - **Gefühlswerte** an/aus/Hälfte: Energie, Langeweile, Neugier, Stimmung. Ohne Werte sieht die KI nur Uhrzeit, Welt und Aufgaben. So siehst du, ob sie *von sich aus* etwas anfängt.
  - **Welt-Art:** **2D von oben**, **2D von der Seite** (Ebenen übereinander, die KI klettert über Leitern) oder **3D mit Höhe** (Empore, Treppe, Kletterturm).
  - **Größe in Blöcken:** Standard 32 (32 × 32). In 3D ist die Höhe immer gleich der Breite (32 × 32 × 32). Erlaubt 12 bis 128.
  - **Spielwerte** (wie in Rollenspielen): aus, an (**Hunger**, **Leben**, **Verteidigung**) oder mit **Gefahren** (Tier, Feuer, Unwetter). Hunger steigt mit der Zeit, Essen senkt ihn. Bei großem Hunger sinkt das Leben, Ausruhen heilt. Sport, Klettern und Verteidigen stärken die Verteidigung. Bei Leben 0 endet die Simulation.
  - **Gemeinsame Welt** (Haken): Simulationen mit gleicher Welt (Welt, Dinge, Art, Größe) leben zusammen. Sie sehen sich, können miteinander reden und sich mit Spielwerten auch angreifen. Jede denkt trotzdem für sich. Sie teilen sich eine Uhr. Ohne Haken bleibt jede in ihrer eigenen Welt und völlig isoliert.
  - Charakter (neutral, neugierig, gemütlich, ordentlich, verspielt, nachdenklich, kämpferisch oder gemischt), Tempo (Echtzeit bis „so schnell wie möglich“), Dauer (unbegrenzt bis 30 Tage)
  - **Befehle** für alle gleich oder je Simulation einzeln, dazu ein **Zeitplan** („nach 2 Std.: Lies ein Buch“)
- **Monitorwand:** Nach dem Start läuft jede Simulation in einem eigenen Fenster der Monitorwand. Oben im Fenster: **Realistisch** (Möbel, Licht und Schatten wie echt), **2D** (Hologramm von oben oder von der Seite, je nach Welt-Art; **Wärme** = wo sie sich oft aufhält und **Weg** = Laufweg mit Uhrzeiten lassen sich einzeln abschalten), **3D** (Hologramm mit Höhe; ziehen = drehen, Mausrad = Zoom, Doppelklick = zurück) oder **Text** (Protokoll). **Live** oder **Zeitraffer** (Zeitleiste zum Spulen, 1 Sim-Minute bis 1 Tag je Sekunde). Unten kannst du der KI live einen Befehl geben.
- **Protokoll:** Jede Aktion wird mit Sim-Zeit und echter Zeit gespeichert (`data/sims/<id>/log.jsonl`), auch über Tage und Server-Neustarts. „Daten-Labor“ macht daraus einen Datensatz für Diagramme.
- **Was gemessen wird:** Zeit ohne Aufgabe bis zur ersten selbst gewählten Beschäftigung, wann die KI sagt, dass ihr langweilig ist, wann sie abgelenkt ist (Aufgabe offen, macht aber etwas anderes), Zeitanteile (Aufgabe, selbst beschäftigt, wartet, Bedürfnis), erledigte Aufgaben. Mit Spielwerten und gemeinsamer Welt außerdem Gespräche, Angriffe, Schaden, überstandene Gefahren und ob das Leben auf 0 fiel (Auswertung, Spalte „Spiel / Begegnungen“).
- **Isoliert:** Die Sim-KIs sehen nichts von Jarvis (kein Gedächtnis, keine Werkzeuge, kein Internet). Andere Simulationen sehen sie nur in einer gemeinsamen Welt.
- **Jede denkt für sich:** Keine Warteschlange, jede Simulation fragt ihr Modell selbst und gleichzeitig. Während eine KI auf ihr Modell wartet, steht nur ihre eigene Uhr. Viele Simulationen mit Sprachmodell gleichzeitig brauchen entsprechend Rechenleistung auf dem Server.
- **Viele Fenster:** Bei vielen Simulationen werden die Fenster in der Monitorwand klein und zeigen nur Uhrzeit, Welt und Gedanke. Doppelklick auf die Welt öffnet die Simulation groß.
- **Gehirn:** Das Ergebnis jeder Simulation lernt Jarvis als Fakt (Quelle „Simulation“), stündlich aktualisiert. Abschaltbar unter Neu → Einstellungen.
- **Sprache (ohne Fenster):** „Starte 4 Simulationen ohne Aufgabe“, „Starte 3 Simulationen im Garten mit verschiedenen Charakteren“, „Starte 2 Simulationen mit dem Befehl: Räum auf“, „Starte 2 Simulationen in einer Welt mit Sofa, Katze und Gitarre mit Modell llama3.2:3b“, „Starte 4 Simulationen in einer gemeinsamen Welt mit Spielwerten“, „Starte 2 Simulationen von der Seite mit Größe 48“, „Starte 3 Simulationen in 3D mit Gefahren“, „Gib Simulation 2 den Befehl: Lies ein Buch“, „Wie laufen die Simulationen?“, „Werte die Simulationen aus“, „Zeig mir die Simulationen“, „Zeig mir den Zeitraffer von Simulation 1 in 3D“, „Pausiere / Beende alle Simulationen“, „Öffne den Simulationsmodus“.
- **Alles per Sprache:** „Mach die Simulationen schneller“ / „Stell Simulation 2 auf Echtzeit“, „Mach Simulation 2 neugierig“, „Stell Simulation 3 auf Modell llama3.2:3b“, „Schalte bei Simulation 1 die Spielwerte ein“, „Nenne Simulation 2 Bob“, „Gib Simulation 2 in 2 Stunden den Befehl: Lies ein Buch“, „Starte 2 Simulationen ohne Aufgabe, nach 2 Stunden: Lies ein Buch“, „Starte 3 Simulationen: Sim 1 neugierig mit Modell llama3.2:3b, Sim 2 gemütlich mit dem Befehl Räum auf, Sim 3 kämpferisch“, „Starte 3 Simulationen mit verschiedenen Modellen qwen3.5:4b, llama3.2:3b und gemma3:1b“, „Schalte die Wärmekarte / den Laufweg aus“, „Lerne nicht mehr aus den Simulationen“, „Schick Simulation 1 ins Daten-Labor“, „Lösche alle beendeten Simulationen“ (fragt vorher).
- **Werkzeuge:** Gruppe „Simulationen“ (`sim_starten`, `sim_status`, `sim_befehl`, `sim_steuern`, `sim_tempo`, `sim_aendern`, `sim_einstellungen`, `sim_daten`, `sim_loeschen`, `sim_zeigen`, `sim_auswerten`, `sim_welt_bauen`, `sim_welten`, `sim_welt_zeigen`, `sim_welt_verwalten`).

### Von oben eingreifen (Gott-Modus) und Rucksack

- **Knopf „⚡ Gott“** oben im Simulationsfenster. Reiter **Eingreifen**: Blitz, Feuer löschen, Regen, Unwetter, Wildes Tier, Erdbeben, Pflanzen reif, Heilen, Verletzen, Versetzen (dann Stelle antippen), Ding hinstellen (Name eingeben, dann Stelle antippen), Schenken, Stimme von oben.
- **Ding antippen** (nur Live): Wegnehmen, Anzünden/Löschen, Blitz, Heil machen bzw. Fertig bauen, Anmalen (Farbe wählen), In den Rucksack. Verletzen, Wegnehmen und Rucksack leeren fragen vorher (zweimal tippen).
- **Feuer:** Das Ding brennt sichtbar (Flammen, Rauch). Die KI merkt es sofort und löscht (auch wenn sie gerade nachdenkt: übergeht das Sprachmodell das Feuer, löscht sie spätestens beim zweiten Mal). Jedes Ding brennt höchstens 60 Sim-Minuten, mehrere Feuer gleichzeitig enden jedes für sich. Wird nicht gelöscht, verkohlt das Ding und das Feuer kann auf Nachbarn überspringen. Meldungen oben verschwinden live nach etwa 12 Sekunden. Geht auch ohne Spielwerte (dann ohne Schaden). „Heil machen“ stellt Verkohltes wieder her.
- **Rucksack:** Antippen von „🎒“ oder Reiter **Rucksack**: Anzahl mit − / + oder direkt eintippen, Namen antippen zum Umbenennen, ⤓ = in die Welt legen (Stelle antippen), 🗑 = herausnehmen, „Hineinlegen“, „Alles herausnehmen“.
- **Die KI erlebt alles:** Jeder Eingriff steht im Protokoll (Art „Von oben“, gold) und im Gedächtnis aller KIs dieser Welt, die KI entscheidet sofort neu. Gezählt in der Auswertung.
- **Formen:** Über 70 Dinge haben eigene Formen (Windmühle, Kirche, Pyramide, Kristall, Pilz, Fahrrad, Boot, Klavier, Schneemann …). Unbekannte Namen bekommen eine Form passend zu Wörtern wie rund, spitz, hoch, flach, lang. Unsinnige Namen („Leer“, „Ich beschließe“, „Weiterbauen“) entstehen nicht mehr und werden aus alten Läufen entfernt.
- **Sprache:** „Zünde in Simulation 1 das Baumhaus an“, „Nimm Sim 2 die Gartenbank weg“, „Schick einen Blitz in Simulation 1“, „Lass es in Sim 1 regnen“, „Lösch das Feuer in Simulation 1“, „Erdbeben in Simulation 2“, „Stell in Sim 1 einen Brunnen hin“, „Mal in Sim 1 das Haus rot an“, „Gib Simulation 1 fünf Holz“, „Was hat Simulation 1 im Rucksack?“, „Leere den Rucksack von Sim 1“, „Nimm Simulation 1 das Holz aus dem Rucksack“.
- **Werkzeuge:** `sim_gott`, `sim_rucksack`. **Endpunkt:** `/j/sim` POST `aktion=gott` (`was`, `ding`, `name`, `n`, `text`, `pos`) bzw. `aktion=rucksack` (`op` = setzen|plus|minus|raus|umbenennen|leeren|hinlegen).

### Pflegen (in jeder Simulation)

Um jede Simulation kannst du dich kümmern, egal in welcher Welt: 2D von oben, 2D von der Seite, 3D oder deine eigene aus dem Welt-Designer.
Sie redet nicht mit dir, aber sie **zeigt** dir, was ihr fehlt. Du beobachtest, überlegst, was gemeint ist, gibst etwas und siehst an der Reaktion, ob du richtig lagst.

**Anfangen**

1. Fenster einer Simulation öffnen und **🖐 Pflegen** antippen. Ab der ersten Aktion zeigt sie Zeichen, Gefühle und Wünsche.
2. Oder gleich beim Start: Menü → Werkzeuge → „Simulationen“ → **Neu** → **Klassisch** → **Pflegen: An**. Für ungestörte Versuche wie den Langeweile-Test bleibt es aus.
3. Oder sagen: „Starte eine Simulation zum Pflegen“, „Streichle Sim 1“, „Gib Sim 1 ein Haustier“.

Wer lieber mit einem kleinen Zimmer beginnt: Vorlage **Zimmer zum Pflegen** oder **Vom leeren Karton zum Zimmer**.

**Ansichten:** Normal ist das Hologramm (2D und 3D). Haustier, Besuch, Kleidung, Gefühl, gesprochene Wörter, Träume, Wetter und Feste siehst du direkt darin.
Was du tust, leuchtet dort kurz auf, wo es passiert (Streicheln, Loben, Medizin, Geben …). **Realistisch** (Knopf neben 3D) zeigt dieselbe Welt mit Möbeln, Schatten,
Tag, Abend und Nacht wie echt: Ziehen dreht und kippt, Mausrad oder zwei Finger zoomen, ◎ folgt der Figur. Das gibt es für alle Welten außer denen von der Seite.
Der Zeitraffer spielt alles nach, auch Licht, Umbau und Größe. Geräte ohne WebGL2 zeigen statt „Realistisch“ das Hologramm.

**Zeichen deuten:** Zeigt die Figur etwas, steht es unten im Bild mit drei Deutungen. Antippen genügt. Richtig: Sie freut sich, das Vertrauen steigt.
Falsch: Sie schüttelt den Kopf, und du versuchst es noch einmal. Beispiele: Bauch halten = Hunger, Krümel fegen = Eimer, in den Eimer schießen = Tor,
Tisch für zwei decken = zusammen essen. Mit „Gedanken zeigen“ aus musst du wirklich beobachten.

**Pappmodelle sind Wünsche:** Die Figur bastelt klein nach, was sie gern hätte, und stellt es nach vorn. „Erfüllen“ macht daraus das echte Möbelstück.
Später baut sie das ganze Zimmer als Modell, dann richtest du mit „Nach Modell“ alles so ein.

**🖐 Pflegen** (oder die Figur antippen):

- **Tablett:** bis zu fünf Speisen anbieten. Was sie nimmt und was sie wegschiebt, merkt sich das Heft (♥ mag, ✕ mag nicht).
- **Hinstellen:** beliebiges Ding eintippen, dann die Stelle im Zimmer antippen. Möbel antippen → **Umstellen**.
- **Zimmer:** putzen (danach klebt sie Markierungen, damit alles wieder richtig steht), Zimmer bauen, vergrößern, Ball spielen, zusammen essen.
- **Licht** (nach Uhr, Tag, Abend, Nacht, aus) und **Fernseher** (fünf Sendungen). Mit einem Knopfpult schaltet sie selbst um.
- **Jarvis pflegt selbst:** Jarvis beobachtet und deutet allein, auch über Tage. Was er dabei lernt, nutzt er bei jeder neuen Simulation und es steht im Gehirn.

**💚 Leben:**

- **Gefühl mit Grund** („fröhlich, weil du sie gestreichelt hast“), auch als kleines Bild am Kopf.
- **Nähe:** loben und nein sagen (sie tut das Gelobte öfter), streicheln, trösten, einschlagen, kitzeln, hochheben. Zu viel hilft nicht, und ohne Vertrauen weicht sie zurück.
- **Gesundheit:** Medizin, Baden, Zähne putzen, Pfütze aufwischen. Vernachlässigung kostet Stimmung und Vertrauen, sterben kann hier niemand.
- **Wörter:** Sprich ihr ein Wort mehrmals vor. Erst plappert sie, dann sagt sie es richtig und benutzt es.
- **Können** (Malen, Musik, Sport, Lesen, Kochen, Gärtnern, Basteln, Schreiben) wächst durch Üben, dazu ein **Lebensziel**. Ihre Zeichnungen hängt sie selbst an die Wand.

**🏠 Haus:** Haustier (Hamster, Katze, Hund, Vogel, Hase, Schildkröte), Besuch, Kleidung und Hemdfarbe, Geschenke, Garten im Blumenkasten, Feste mit Schmuck
(Geburtstag, Weihnachten, Silvester, Ostern, Halloween, Sommerfest), Wand- und Bodenfarbe, Wetter und **Überraschungen** (aus, ruhig, normal, turbulent:
Gewitter, Stromausfall, Rohrbruch, Maus, Schmetterling, Sternschnuppe …). Auf Wunsch meldet sich das Handy, wenn sie dich braucht.

**🎲 Spielen:** Verstecken (wo ist sie?), Malen und Raten (Schattenbild erkennen), Schere-Stein-Papier, Ball.

**📒 Heft:** Briefe (sie schreibt in Bildern, du antwortest in Worten), Traum, Tagesplan, Tagebuch, Vorlieben, richtig und falsch gedeutete Zeichen, alle Beobachtungen mit Uhrzeit.

**📷 Album:** Besondere Momente und eigene Fotos. Antippen springt im Zeitraffer genau an diese Stelle, „Live“ bringt dich zurück. Darunter 24 Erfolge.

**Sprache (ohne Fenster), immer mit „Sim 1“ im Satz:** „Was zeigt Sim 1 gerade?“, „Was mag Sim 1?“, „Biete Sim 1 Apfel, Gurke und Käse an“, „Stell Sim 1 ein Sofa hin“,
„Erfüll Sim 1 den Wunsch“, „Putz bei Sim 1“, „Mach bei Sim 1 das Licht aus“, „Schalte bei Sim 1 den Fernseher auf Weltraum“, „Spiel Ball mit Sim 1“,
„Iss mit Sim 1“, „Vergrößere den Raum von Sim 1“, „Kümmere dich um Sim 1“, „Zeig mir Sim 1 realistisch“,
„Wie fühlt sich Sim 1?“, „Streichle Sim 1“, „Lobe Sim 1“, „Bring Sim 1 das Wort Apfel bei“, „Gib Sim 1 Medizin“, „Schenk Sim 1 einen Hamster“, „Lade Momo zu Sim 1 ein“, „Setz Sim 1 eine Mütze auf“,
„Feier mit Sim 1 Weihnachten“, „Lass es bei Sim 1 schneien“, „Lies den Brief von Sim 1“, „Schreib Sim 1: Ich mag dich“, „Spiel mit Sim 1 Verstecken“, „Lies mir das Tagebuch von Sim 1 vor“. Werkzeuge: `sim_pflege`, `sim_heft`.

Die Zeichen und Reaktionen kommen aus festen Regeln, alles dazwischen entscheidet die KI der Simulation (Sprachmodell oder Regel-KI). Eigene Wünsche kann das Sprachmodell selbst nennen.

### Welt-Designer (eigene Welten bauen)

Im Fenster „Simulationen“ gibt es den Reiter **Welt-Designer**.

- **Selbst bauen:** „+ Leere Welt selbst bauen“, dann Name, Welt-Art (2D von oben, 2D von der Seite, 3D mit Höhe) und Größe in Blöcken wählen.
  - **Malen / Rechteck / Radierer:** Blöcke setzen: **Wand** und **Wasser** sind Hindernisse (die KIs gehen außen herum), **Gras, Erde, Stein, Holzboden, Sand, Weg** sind Böden. In 3D haben Wände eine **Wandhöhe**. Von der Seite tragen feste Blöcke (darauf kann man stehen), **Leitern** verbinden die Ebenen.
  - **Ding setzen:** aus der Liste (Bett, Baum, Computer …; in 3D auch Empore, Treppe, Kletterturm) oder mit eigenem Namen. **Auswählen:** Ding antippen, ziehen verschiebt es; darunter Name, Größe, Höhe, Farbe und was die KI dort tun kann.
  - **2D bearbeiten / 3D ansehen** (ziehen = drehen, Mausrad = Zoom), **Zurück/Vor** (Strg+Z), **Speichern**.
- **Jarvis baut:** Links beschreiben („Bauernhof mit See und Scheune“, „Haus mit 4 Zimmern“, „Labyrinth“, „Insel mit Palmen“, „Wald mit Fluss“) und „Neu bauen lassen“. „Offene Welt ändern“ ändert die gerade offene Welt nach deiner Beschreibung. Jarvis nutzt dafür die KI; ohne KI baut er die Welt aus Stichworten.
- **Starten:** „Simulationen hier starten“ oder im Reiter Neu bei „Welt“ (eigene Welten mit ★). Welt-Art und Größe kommen dann aus der Welt. Wasser wird für die KI zu einem See/Teich (schwimmen, trinken).
- **Nichts geht verloren:** Jeder alte Stand bleibt im Verlauf, „Ins Archiv“ statt Löschen („Archiv zeigen“ holt sie zurück). Neue Welten lernt Jarvis ins Gehirn.
- **Sprache:** „Bau mir eine Welt: Bauernhof mit See“, „Erstelle eine Simulationswelt von der Seite mit Leitern namens Turmbau“, „Ändere die Welt Bauernhof: füge einen Teich hinzu“, „Starte 3 Simulationen in der Welt Bauernhof mit Spielwerten“, „Welche Welten habe ich?“, „Öffne den Welt-Designer“, „Zeig mir die Welt Bauernhof“, „Kopiere / Archiviere die Welt Bauernhof“, „Hol die Welt Bauernhof zurück“.

## RE-Labor (Reverse Engineering)

Jarvis zerlegt Dateien, um zu verstehen, wie sie gebaut sind, und um passende eigene Dinge zu bauen (eigener Client, Parser, Ersatzteil). Er arbeitet nur **statisch**: hochgeladene Programme werden nie ausgeführt.

- **Fenster:** Menü → Werkzeuge → „RE-Labor“, oder Kachel „RE-Labor (Reverse Engineering)“. Reiter Dateien, Überblick, Strings, Struktur, Code, Protokoll (nur Mitschnitte), 3D (nur Modelle), Fragen, Notizen, Methode.
- **Dateien:** hochladen (bis 300 MB) oder per Link laden.

| Bereich | Dateien | Was Jarvis herausliest |
|---|---|---|
| Programme | EXE/DLL (PE), ELF, Mach-O | Architektur, Abschnitte mit Entropie, Importe/Exporte, Fähigkeiten aus Importen, Packer, .NET, PDB-Pfad, Symbole, Bibliotheken |
| Android | APK, DEX, JAR | Paket, Version, Berechtigungen (sensible markiert), Komponenten mit Export-Status, Klassen, Framework (Flutter, React Native, Unity, Xamarin, Kotlin), Netzwerk-Bibliotheken |
| Firmware | ESP32-App-Image, Flash-Abzug | Chip (ESP32, S2, S3, C3, C6, H2, P4), Segmente → Speicherbereiche, App-Beschreibung (Projekt, Version, IDF), Bootloader, Partitionstabelle, NVS-Einstellungen (Passwörter verborgen) |
| Netzwerk | PCAP, PCAPNG | Verbindungen, DNS-Namen, HTTP-Anfragen, TLS-Servernamen, MQTT-Themen, Feldkarte unbekannter Protokolle |
| 3D | STL, OBJ, 3MF | Maße, Volumen, Oberfläche, Gewicht (PLA), dicht ja/nein, Teile, Durchgangslöcher, Schnitte mit Loch-Ø, Grundform |

- **Für alle:** SHA-256/MD5, Entropie-Karte, Strings (ASCII, UTF-16, DEX) mit Kategorien (URL, IP, Domain, E-Mail, Pfad, Formatstring, Schlüssel), eingebettete Dateien (ZIP, GZIP, ELF, PE, Zertifikate, SQLite …).
- **Code:** Disassembler (Capstone) für x86, x64, ARM/Thumb, ARM64, RISC-V, Xtensa (ESP32/S2/S3), MIPS. Ziel: `einstieg`, `0xAdresse`, Funktionsname oder `datei:0xOffset`. Strings und Importe stehen als Kommentar daneben. Hex-Ansicht ab jedem Offset.
- **Verweise:** zu jedem String die Stellen, die ihn benutzen: Zeiger (Literal-Pools, Tabellen), x64 RIP-relativ, ARM64 ADRP+ADD, RISC-V AUIPC+ADDI, Xtensa L32R.
- **Protokoll:** Nachrichten einer Verbindung Byte für Byte vergleichen (mindestens 3): konstant, Zähler, Längenfeld (8/16 Bit), Befehl/Typ, zufällig. Prüfsummen: Summe, XOR, CRC8, CRC16-Modbus, CRC16-CCITT, CRC32. Ergebnis als Python-Gerüst (`struct`).
- **3D-Nachbau:** OpenSCAD-Datei mit Parametern (breite, tiefe, hoehe). Gleichbleibender Querschnitt → exaktes `linear_extrude`, sonst Schichten. Abweichung im Volumen wird angezeigt. Download als `.scad`.
- **Java-Quelltext (optional):** „Werkzeuge laden“ holt jadx und eine Java-Laufzeit (etwa 60 MB, aus GitHub/Adoptium, ohne root) nach `data/relabor/_werkzeuge`. Danach APK/DEX/JAR zu Java dekompilieren, Klassen öffnen, im Quelltext suchen.
- **Fragen:** Die KI bekommt Steckbrief, Tabellen, Strings, Notizen und die Methode und antwortet mit Belegen (Offset, Adresse, String). „Selbst untersuchen“ arbeitet die Methode Schritt für Schritt ab (Triage → Struktur → Strings → Verweise → Code an den Fundstellen → Protokoll/3D → Auswertung) und speichert das Ergebnis als Notiz.
- **Methode:** feste Schritte je Bereich (Reiter „Methode“). Jarvis lernt sie beim Start ins Gehirn und hält sich bei jeder Frage daran.
- **Regeln:** nur eigene Dateien/Geräte oder mit Erlaubnis (§69d/§69e UrhG, §3 GeschGehG). Kein Umgehen von Kopierschutz, DRM, Lizenzprüfungen oder Anti-Cheat, keine Keygens, keine Schadsoftware: solche Bitten lehnt Jarvis ab.
- **Sprache (ohne Fenster):** „Zerlege thinkkira.bin: welche Server ruft sie auf?“, „Untersuche lampe.pcap“, „Analysiere https://…/firmware.bin“, „Welche URLs hat lampe.apk?“, „Wie geht Reverse Engineering bei Firmware?“, „Was liegt im RE-Labor?“, „Installiere die Reverse-Engineering-Werkzeuge“, „Öffne das RE-Labor“.
- **Gehirn:** Methode, jede Datei (Art, Befunde), jede Antwort und jede Notiz werden als Fakt gelernt.
- **Werkzeuge:** Gruppe „RE-Labor“ (`re_methode`, `re_liste`, `re_laden`, `re_analysieren`, `re_strings`, `re_verweise`, `re_code`, `re_protokoll`, `re_3d_nachbau`, `re_frage`, `re_untersuchen`, `re_notiz`, `re_dekompilieren`, `re_werkzeuge_installieren`, `re_zeigen`).
- **Ablage:** `data/relabor/<id>/` (datei.bin, bericht.json, meta.json; jadx-Ausgabe in `jadx/`). Der Disassembler kommt mit dem AMP-Update (`capstone` 6, sonst 5 ohne Xtensa).
- **REA, Ghidra und jadx (Reiter „REA“ und „Quellcode“):** siehe unten „Lesbarer Quellcode“.
- **Endpunkte:** `/j/re` (GET Liste, POST `aktion=url|loeschen|umbenennen|neu_analysieren|code|verweise|hex|protokoll|nachbau|frage|auto|notiz|notiz_loeschen|werkzeuge|dekompilieren|quelltext`), `/j/re/{id}` (Bericht, `?q=` / `?kat=` für Strings), `/j/re/upload`, `/j/re/{id}/scad`.

### Lesbarer Quellcode (REA, Ghidra, jadx)

[REA](https://github.com/morluto/rea) prüft Dateien, Ghidra macht aus Maschinencode C-Pseudocode, jadx aus Android-Apps Java. Alles kostenlos und auf deinem Server, nichts geht nach draußen, Programme werden nie gestartet.

- **Einrichten:** macht Jarvis selbst, etwa 4 Minuten nach dem Start. Server: REA, Ghidra, Java, jadx (etwa 1,6 GB in `tools/rea`). Windows-PC: nur REA (etwa 450 MB in `data/rea`). Feste Versionen mit Prüfsumme. Reiter „REA“ zeigt den Stand, dort auch „Einrichten“ und „Reparieren“. Abschalten: `JARVIS_REA=0`.
- **Prüfung (Reiter „REA“):** Schutzfunktionen, benutzte Windows-Funktionen, Signatur, Programmiersprache, .NET-Klassen, Adressen in Electron- und Web-Apps. Einzelheiten als Tabellen im Reiter „Struktur“.

| Datei | Quellcode |
|---|---|
| EXE, DLL, ELF, Mach-O, ESP32- und Cortex-M-Firmware | C-Pseudocode je Funktion (Ghidra) |
| .NET (EXE, DLL) | alle Klassen und Methoden mit Originalnamen (IL) |
| APK, DEX, JAR, CLASS | Java (jadx), dazu Web-Seiten aus dem Paket |
| Electron (`app.asar`), ZIP | JavaScript/HTML, lesbar umgebrochen |

- **Quellcode:** läuft als Gedanke weiter, wenn das Fenster zu ist. „Anhalten“ behält Fertiges, „Weitermachen“ setzt dort fort. Suchen nach Name, Adresse oder Text, „Lesbar erklären“ (die KI beschreibt und benennt die Stelle, der Name steht danach überall), „Umbenennen“, Download als ZIP. Ghidra braucht etwa 1,8 GB freien Arbeitsspeicher und 64-Bit-Linux auf Intel/AMD. Ergebnis ist zurückgewonnener Code, nicht der Original-Quelltext.
- **Programm vom PC:** Reiter „REA“ → „Installierte Programme zeigen“ → Datei wählen → „Ins RE-Labor holen“ oder „Nur ansehen“ (REA prüft dann am PC). Der PC gibt nur Programmdateien heraus, keine Dokumente.
- **Pakete:** Dateien aus APK/ZIP (z. B. `.so`) einzeln zerlegen.
- **Sprache:** „Zerlege Notepad++ vom PC“, „Zeig mir den Quellcode von lampe.bin“, „Was macht die Funktion 0x42001234 in lampe.bin?“, „Suche im Quellcode von lampe.bin nach mqtt“, „Wie weit ist Ghidra?“, „Richte REA ein“.
- **Fragen und „Selbst untersuchen“** nutzen Prüfung und Quellcode automatisch. Ergebnisse gehen ins Gehirn.
- **Technik:** `assets/jarvis_rea.py`, Werkzeuge `re_rea_status`, `re_rea_einrichten`, `re_rea_analyse`, `re_quellcode`, `re_funktion_erklaeren`, `re_pc_programm`, Endpunkte `/j/re-rea` und `/j/re-rea/{id}/quellcode.zip`, Ablage `data/relabor/<id>/rea/`.

### Gerät anschließen und zerlegen (Reiter „Geräte“)

Ein Gerät per USB an den PC (Jarvis-HUD offen) oder an einen Jarvis-Knoten stecken, per IP (Heimnetz) oder Bluetooth dazunehmen. Jarvis erkennt es selbst; ist er unsicher, wählst du den Typ aus einer Liste (wird je Modell gemerkt). Jedes Ergebnis landet als Datei im RE-Labor und wird danach nach der Methode untersucht.

- **Erkennung:** USB-Kennung (VID:PID), Schnittstellen-Klasse (HID, CDC, Laufwerk, DFU), adb, UF2-Laufwerk (INFO_UF2.TXT). „Jetzt einstecken und erkennen“ wartet 90 s auf ein neues Gerät.
- **Schritte je Typ:**

| Typ | Schritte |
| --- | --- |
| ESP32/ESP8266 | Flash komplett lesen (esptool), serielle Konsole mitschneiden, USB-Beschreibung |
| nRF52 / RP2040 | Firmware vom UF2-Laufwerk (CURRENT.UF2), Konsole, USB-Beschreibung |
| Arduino (AVR) | Flash lesen (avrdude), Konsole |
| STM32 (DFU) | Flash lesen (dfu-util) |
| Android | Steckbrief (Modell, Android, Sicherheitsstand, Bootloader, Apps), App (APK) holen |
| Laufwerk | Inhalt auflisten, Datei holen |
| HID | HID-Report-Beschreibung (am Knoten), USB-Beschreibung |
| Netzgerät | Ports/Dienste/Web-Oberfläche/Firmware, Netzverkehr mitschneiden (tcpdump am Knoten) |
| Bluetooth | GATT-Dienste + lesbare Werte, Benachrichtigungen mitschneiden |

- **Neue Dateiarten:** UF2 (wird zu einem Abbild entpackt), ARM-Cortex-M-Firmware (Vektortabelle, Disassembler Thumb), Geräte-Mitschnitt (UART/Bluetooth, Reiter Protokoll; Text und Binärrahmen getrennt), Geräte-Bericht.
- **Regeln:** nur eigene Geräte (einmal je Gerät bestätigen), nur lesen, kein Umgehen von Schutz (verschlüsselter Flash, Ausleseschutz, gesperrter Bootloader). Netz nur private Adressen. Rabbit R1 (MediaTek) über das Fenster „Rabbit R1“.
- **Am Knoten nachinstallieren (bei Bedarf):** `sudo apt install avrdude dfu-util tcpdump`.
- **Sprache:** „Welche Geräte sind angeschlossen?“, „Zerlege das angeschlossene Gerät“, „Ja, ist meins“, „Zerlege das ESP32-S3: welche Firmware läuft da?“, „Zerlege das Gerät unter 192.168.178.40“.
- **Werkzeuge:** `re_geraete`, `re_geraet_typ`, `re_geraet_zerlegen`, `re_geraet_status`.
- **Endpunkte:** `/j/re-geraete` (GET, `?suchen=1`), POST `aktion=typ|erlauben|zerlegen|netz|bt|bt_suchen|entfernen`. Am PC/Knoten: `reg_scan`, `reg_lesen`, `reg_datei`, `reg_bt_scan`; Ergebnisse in `data/re-geraete/`.

## SMS (auch über Satellit)

Jarvis ohne Internet erreichen: Jarvis bekommt eine eigene Handynummer bei einem SMS-Anbieter (Twilio). Du schreibst ihm eine SMS und bekommst die Antwort per SMS zurück. Das geht auch im **Satelliten-Modus** neuerer Handys (z. B. Samsung Galaxy mit Google Messages), wenn kein Mobilfunknetz da ist. Apps wie Jarvis dürfen den Satelliten nicht selbst nutzen, SMS aber schon.

- **Standard: aus.** Ohne Nummer kannst du alles mit dem Anbieter **Attrappe** ausprobieren (nichts geht raus).
- **Nur deine Nummer** bekommt Antworten. SMS von anderen Nummern ignoriert Jarvis still. Jarvis schickt SMS nur an deine eingetragenen Nummern.
- **Satellit:** Ob dein Handy SMS über Satellit schicken kann, hängt von Handy-Modell, Land und Mobilfunk-Anbieter ab (Stand Dezember 2026 in Deutschland noch nicht sicher verfügbar). Die SMS-Anbindung funktioniert aber auch ganz normal ohne Satellit, z. B. bei schlechtem Netz ohne Internet.

### Ausprobieren ohne Nummer

1. Einstellungen → Alle Geräte → **SMS**.
2. „Meine Nummer“: deine Handynummer eintragen (z. B. `0170 1234567`, wird zu `+49170…`). Anbieter bleibt „Attrappe“.
3. „Speichern“.
4. Unten einen Text eingeben (z. B. „Wie wird das Wetter morgen?“) und „Simulieren“ drücken. Du siehst die Antwort, die Jarvis per SMS schicken würde.
5. Ohne Fenster: „Meine Nummer für SMS ist 0170 1234567“, dann „Simuliere eine SMS: Wie wird das Wetter morgen?“.

### Echte Nummer einrichten (Twilio)

1. Auf [twilio.com](https://www.twilio.com) ein Konto anlegen.
2. In der Twilio Console eine Nummer kaufen, die **SMS** kann (Phone Numbers → Buy a number, Haken bei SMS). Für deutsche Nummern verlangt Twilio eine Adresse/Ausweis-Prüfung. Kosten: ein paar Euro im Monat plus pro SMS.
3. In der Twilio Console oben „Account SID“ (beginnt mit `AC`) und „Auth Token“ kopieren.
4. In Jarvis: Einstellungen → Zugangsdaten → SMS:
   - Anbieter: **Twilio**
   - Twilio Account SID und Auth Token einfügen
   - Jarvis-Nummer: die gekaufte Nummer
   - Unter Einstellungen → Alle Geräte → SMS: Meine Nummer = deine Handynummer (mehrere mit Komma)
5. „Speichern“, dann „Test-SMS senden“. Jarvis prüft Konto und Nummer und schickt dir eine Test-SMS.
6. Kommt sie an: Schalter **SMS benutzen** an (oder sag „Schalte SMS an“).
7. Im Handy die Jarvis-Nummer als Kontakt „Jarvis“ speichern. Ohne Netz: Satelliten-Modus starten und an „Jarvis“ schreiben.

Ohne Fenster geht das Einrichten auch: „SMS Twilio AC… Token … +49151…“ in den Chat schreiben.

### So holt Jarvis neue SMS

- **Jarvis fragt selbst nach (Standard, empfohlen):** Jarvis fragt Twilio alle 20 Sekunden nach neuen SMS. Braucht keine öffentliche Adresse und kein echtes Zertifikat. SMS, die schon vor dem Einschalten da waren, beantwortet er nicht.
- **Webhook:** Twilio meldet jede SMS sofort an Jarvis. Die genaue Adresse zeigt der Knopf „Webhook-Adresse zeigen“ im SMS-Abschnitt (endet auf `/j/sms/eingang`). Sie kommt in der Twilio Console bei der Nummer unter „A message comes in“ (HTTP POST). Diese Adresse braucht kein Jarvis-Passwort, Jarvis prüft aber die Twilio-Signatur. Geht nur mit einem echten Zertifikat (Let's Encrypt, `JARVIS_DOMAIN`), weil Twilio selbstsignierte Zertifikate ablehnt. Liegt Jarvis hinter einem Proxy, die volle Adresse bei `sms_url` (settings.env oder Einstellungen) eintragen.

### Was Jarvis per SMS kann

- Alles, was auch im Chat geht: Fragen, Wetter, Termine, Home Assistant, Erinnerungen … Jarvis antwortet kurz (Standard höchstens 300 Zeichen, Einstellung „Antwort höchstens“). Zu lange Antworten kürzt die KI.
- Rückfragen (z. B. „Soll ich das Licht ausschalten?“) beantwortest du per SMS mit „Ja“ oder „Nein“. Jarvis merkt sich das Gespräch je Nummer eine Stunde.
- SMS „Hilfe“ schickt eine kurze Anleitung.
- **Meldungen zusätzlich per SMS** (Einstellung, Standard „Nein“): „Nur Alarme“ (Sturz, Kamera, Warnungen), „Alle, wenn die Jarvis-App offline ist“ (App länger als 45 Minuten nicht erreichbar) oder „Alle“.
- **Kosten-Bremse:** höchstens 30 SMS pro Stunde (Einstellung „SMS pro Stunde“).

### Per Sprache

„Ist SMS eingerichtet?“, „Schalte SMS an/aus“, „Schick mir eine Test-SMS“, „Schick mir per SMS: Einkaufsliste Milch, Brot“, „Meine Nummer für SMS ist 0170 …“, „Simuliere eine SMS: Wetter morgen?“, „Wie richte ich SMS ein?“.

- **Werkzeuge:** Gruppe „SMS (Satellit)“ (`sms_status`, `sms_einrichten`, `sms_senden`, `sms_test`, `sms_simulieren`).
- **Endpunkte:** `/j/sms` (GET Stand + letzte SMS, POST `aktion=test|simulieren|senden|abholen`), `/j/sms/eingang` (Twilio-Webhook, ohne Passwort, mit Signatur).
- **Einstellungen** (secrets.json): `sms_use`, `sms_anbieter` (attrappe|twilio), `sms_sid`, `sms_token`, `sms_nummer`, `sms_erlaubt`, `sms_weg` (abholen|webhook), `sms_url`, `sms_laenge`, `sms_limit`, `sms_takt`, `sms_push` (aus|alarme|ohne_app|alle).
- **Gehirn:** Ob und wie Jarvis per SMS erreichbar ist, steht als Fakt im Gehirn.

## Telefon (mit Jarvis telefonieren, Jarvis ruft an)

Du rufst die Jarvis-Nummer an und sprichst mit Jarvis wie mit einem Menschen. Und Jarvis ruft dich an, wenn etwas Wichtiges ist, auf Zuruf oder zu einer Uhrzeit. Nutzt denselben Twilio-Zugang und dieselbe „Meine Nummer“ wie SMS. Standardmäßig aus.

- **Nur deine Nummer** kommt durch. Andere Anrufer weist Jarvis ab.
- **Wann Jarvis anruft, je Art:** *Sofort*, *Erst Push* oder *Nicht anrufen*. Alarme und Sturz stehen auf Sofort. Bei *Erst Push* kommt die Meldung aufs Handy (mit Knopf „Gesehen“). Jarvis ruft nur an, wenn du in der eingestellten Zeit (Standard 5 Minuten) nicht reagierst. Als Reaktion zählt: „Gesehen“ oder ein anderer Knopf der Meldung, oder du sprichst/schreibst mit Jarvis.
- **Sammeln:** Mehrere Meldungen kurz hintereinander werden ein Anruf („Ich habe 3 Meldungen. Erstens …“). Alarme gehen sofort raus.
- **Abstand:** Kommt eine Meldung zu kurz nach dem letzten Anruf, ruft Jarvis an, sobald der Abstand um ist (sie geht nicht mehr verloren).
- **Ruhezeit:** wie Server-Ruhezeit, eigene Zeit (auch eigene Zeit fürs Wochenende) oder keine. Alarme, Sturz und Cyber dürfen auch in der Ruhezeit anrufen (abschaltbar). Andere Meldungen kommen nur als Push, oder Jarvis ruft nach der Ruhezeit an (Schalter „danach anrufen“).
- **Pause:** „Ruf mich die nächsten 2 Stunden nicht an“, „bis 18 Uhr“, „heute nicht mehr“. Aufheben: „Du darfst mich wieder anrufen“.
- **Läuft gerade ein Anruf:** Neue Meldungen hängt Jarvis an. Im Gespräch sagt er sie gleich mit („Übrigens, gerade kam noch …“).
- **Nimmst du nicht ab:** Jarvis versucht es nochmal (Standard 2-mal), danach kommt die Meldung per SMS und Push. Geht die Mailbox ran, hinterlässt Jarvis nach dem Piepton eine kurze Nachricht.
- **Keine Stille beim Abnehmen:** Jarvis spricht sofort. Die Begrüßung ist schon vor dem Klingeln fertig gesprochen, die Mailbox-Erkennung läuft nebenher.
- **Im Anruf:** nachfragen geht, Jarvis kennt den Grund des Anrufs. Taste 1 oder „Wie bitte?“ wiederholt, „Tschüss“ legt auf. Lange Antworten sagt Jarvis kurz und schickt die ganze Antwort in die App.
- **Stimme:** Standard ist **Jarvis' Stimme wie im HUD** (Piper-Stimme, Stimmung, Tonhöhe und der metallische Klang vom zuletzt eingestellten Gerät). Fürs Telefon wird sie abgemischt: ohne Hall, Sprachband 250 bis 3400 Hz, leise Silben lauter, 8 kHz. Sprechtempo am Telefon: etwas ruhiger (Standard), langsam oder wie im HUD. „Stimme anhören“ spielt einen Satz so ab, wie er am Telefon klingt. Andere Stimmen: Daniel, Vicki, Google, Hans, Marlene. Uhrzeiten, Einheiten und Abkürzungen spricht Jarvis aus („18 Uhr 30“, „4 Grad“, „zum Beispiel“).

### Ohne Nummer ausprobieren
1. Einstellungen → Alle Geräte → **Telefon**, Anbieter „Attrappe“, „Telefon benutzen“ an.
2. Unten einen Satz eingeben und „Simulieren“: du siehst, was Jarvis am Telefon sagen würde.
3. Ohne Fenster: „Simuliere einen Anruf: Wie wird das Wetter morgen?“

### Mit echter Nummer
1. Bei Twilio eine Nummer kaufen, die **Voice** kann (für deutsche Nummern verlangt Twilio einen Adressnachweis). Kosten: ca. 1 € im Monat plus Minutenpreis.
2. Bei **SMS** Account SID, Auth Token, Jarvis-Nummer und „Meine Nummer“ eintragen (falls noch nicht).
3. Bei **Telefon** Anbieter „Twilio“, „Speichern“, „Testen“. Jarvis richtet die Brücke bei Twilio selbst ein (ca. 1 Minute) und ruft dich zum Test an.
4. Klingelt es: „Telefon benutzen“ einschalten. Fertig.

**Warum eine Brücke?** Twilio muss Jarvis während des Gesprächs erreichen und nimmt kein selbstsigniertes Zertifikat. Jarvis legt deshalb in deinem Twilio-Konto eine kleine Function an („jarvis-telefon“). Twilio prüft die Signatur, die Function reicht jeden Gesprächsschritt mit geheimem Schlüssel an Jarvis weiter und prüft dabei den Fingerabdruck von Jarvis' Zertifikat. Ändert sich Adresse oder Zertifikat, erneuert Jarvis die Brücke selbst. Mit echtem Zertifikat geht auch „Direkt“, ohne Webhook „Nur Ansage“ (dann kann Jarvis nur anrufen).

### Per Sprache
„Ruf mich an“, „Ruf mich um 7 an und sag mir, dass ich zum Arzt muss“, „Ruf mich in 20 Minuten an“, „Weck mich morgen um 6 per Anruf“, „Ruf mich bei Kamera-Meldungen an“, „Ruf mich nicht mehr bei Mails an“, „Ruf mich nachts nicht an“, „Ruf mich bei Mails erst an, wenn ich nicht reagiere“, „Ruf mich die nächsten 2 Stunden nicht an“, „Du darfst mich wieder anrufen“, „Warum hast du mich nicht angerufen?“, „Ist das Telefon eingerichtet?“, „Teste das Telefon“, „Schalte das Telefon aus“.

## Avatar-Modus (nur mit Zustimmung)

Jarvis macht KI-Bilder, KI-Stimme und sprechende KI-Videos von dir selbst oder von Personen, die **selbst** zugestimmt haben. Gesichter, die Jarvis über die Kameras gelernt hat, nutzt der Avatar-Modus nie.

1. Schlüssel eintragen: Einstellungen → Zugangsdaten → **Avatar-Modus**. ElevenLabs (Stimme) und D-ID (Video) sind freiwillig. Bilder laufen über deinen Gemini- oder OpenAI-Schlüssel.
2. Menü → **Avatar-Modus** → „Meinen Avatar einrichten“. Name eintragen, „Kamera an und Aufnahme starten“, den angezeigten Satz sprechen, „Stopp und prüfen“. Jarvis prüft den Satz und macht dabei 3 Fotos.
3. Andere Personen: Unter **Vorschläge** stehen Namen, die Jarvis schon kennt (Personen/Stimmen, Kamera, Home Assistant). Antippen, dann fragt Jarvis, wie die Person **selbst** zustimmt:
   - **Link oder QR-Code schicken:** Die Person öffnet den Link am eigenen Handy, liest, was passiert, und stimmt mit dem gesprochenen Satz zu oder lehnt ab. Du bekommst eine Meldung. Der Link gilt 7 Tage. Die Person bekommt einen eigenen Widerruf-Link.
   - **Person ist hier:** Sie spricht den Satz jetzt selbst vor deiner Kamera.
   Dein Klick allein reicht nie. Kamera-Bilder oder Stimmprofile, die Jarvis schon hat, nutzt der Avatar nicht, nur die eigene Aufnahme der Person.
4. Für die eigene Stimme: „Stimmprobe aufnehmen“ (Text vorlesen, 30 bis 90 s), dann „Stimme anlernen“.
5. Erstellen im Fenster oder per Sprache:
   - „Mach ein Avatar-Bild von mir als Astronaut auf dem Mond“
   - „Sag mit meiner Stimme: Schöne Grüße an alle“
   - „Mach ein Video von mir, wie ich sage: Hallo zusammen“
   - „Wer ist im Avatar-Modus?“, „Schlag mir Personen für Avatare vor“, „Lade Anna zum Avatar-Modus ein“, „Widerrufe die Zustimmung von Anna“

Jedes Ergebnis ist als KI-erzeugt markiert: Schriftzug im Bild und Video, gesprochener Hinweis am Anfang jeder Tonaufnahme, dazu Metadaten (PNG/XMP, ID3, MP4-Kommentar). Nackte oder sexuelle Bilder, Gewalt, Straftaten, Ausweise, Nachrichten-/Politik-Szenen und Texte mit Geld- oder Passwort-Bitten lehnt Jarvis ab. Ein Widerruf löscht Fotos, Aufnahmen, die angelernte Stimme (auch bei ElevenLabs) und alle Ergebnisse der Person.

**Natürlicher wirken:** Avatar-Modus → Erstellen → „Natürlichkeit“. Mimik ruhig, natürlich oder lebhaft, Atempausen in der Stimme, Licht passend zur Szene. Videos blinzeln und bewegen den Kopf natürlich, der Mund bleibt bei Stille zu. Per Sprache: „Mach den Avatar lebhafter“. Die KI-Markierung (Schriftzug, Metadaten, gesprochener Hinweis) bleibt immer drin.

## Stimme lernen + OmniVoice

Jarvis baut aus Videos oder Audiodateien eine eigene KI-Stimme, aber **nur von dir selbst oder von Personen, die selbst zugestimmt haben**. Film-, Serien- und Promi-Stimmen lehnt Jarvis ab.

1. Menü **Stimme einstellen** → „Stimme lernen & OmniVoice…“ (oder sag: „Öffne Stimme lernen“).
2. Reiter **Neue Stimme** → „Meine Stimme“. Den angezeigten Satz sprechen: „Ich, Sven, bin einverstanden, dass Jarvis aus meiner Stimme eine KI-Stimme macht.“ (aufnehmen oder in einer hochgeladenen Datei sagen).
3. Videos/Audios hinzufügen (bis 600 MB je Datei, nur der Ton bleibt). Jarvis vergleicht jede Datei mit der Stimme aus dem Satz: andere Stimmen werden aussortiert („andere Stimme“).
4. Dienst wählen und „Stimme bauen“: **OmniVoice** (lokal, 5 s reichen, 600+ Sprachen), **Lokal (Pocket TTS)** (braucht Hugging-Face-Token unter Zugangsdaten → Stimme lernen) oder **ElevenLabs**.
5. „Als Jarvis-Stimme nehmen“ oder Text sprechen lassen. Alles ist als KI-Stimme markiert (gesprochener Hinweis + Metadaten). Am Telefon spricht nie die gelernte Stimme.

Andere Personen: „Einladen“ → Link/QR schicken, die Person nimmt den Satz auf ihrem Gerät selbst auf. Widerruf löscht alles (auch über den Link der Person).

**OmniVoice** (Reiter OmniVoice): 20 fertige Stimmen, eigene Stimmen aus Merkmalen entwerfen (Geschlecht, Alter, Tonhöhe, Flüstern, Akzent), Lachen/Seufzen im Text ([laughter], [sigh]). Der Live-Übersetzer spricht damit Sprachen ohne eigene Stimme. Einmalig ~3,3 GB, installiert sich beim ersten Auswählen. Modell nur privat nutzen (CC-BY-NC).

Per Sprache: „Lerne meine Stimme“, „Nimm meine gelernte Stimme“, „Sag mit meiner eigenen Stimme: …“, „Lade Anna zum Stimme lernen ein“, „Widerrufe die Stimme von Anna“, „Entwirf eine Stimme, weiblich, tief“, „Öffne OmniVoice“.

## Deepfake-Prüfer

Prüft Bilder, Videos und Ton nach der Deepfake-Checkliste und zeigt je Punkt: unauffällig, auffällig, unklar oder selbst ansehen. Das sind Hinweise, kein Beweis.

1. Menü → **Deepfake-Prüfer** → „Prüfen“. Datei hineinziehen oder einen Link eintragen (auch YouTube, X, TikTok).
2. Freiwillig Kontext eintragen: was behauptet wird, Person, Datum, Ort, wo gefunden. Damit sucht Jarvis bei seriösen Medien und Faktencheck-Portalen.
3. „Prüfen“. Nach etwa einer Minute steht der Bericht unter „Berichte“ (mit Push).
4. Im Bericht: Video in ¼ oder ½ Tempo, Bild für Bild, Vollbild, Lupe für Bilder. Knöpfe für die Rückwärtssuche (Google Lens, TinEye, Bing, Yandex), Standbilder zum Herunterladen.

Geprüft werden: Mimik, Blinzeln, Lippensynchronität, Stimme (Tonhöhe, Pausen, Atemzüge), Licht und Schatten, Übergänge, Hintergrund, Details (Hände, Haare), Plausibilität, Quellen und Faktenchecks, erstes Auftauchen, Zeit und Ort, Metadaten mit C2PA-Herkunftsnachweis. Eigene Avatar-Ergebnisse erkennt Jarvis an der Markierung.

Braucht ein Bild-Modell (lokal oder externe KI) und für den Faktencheck eine KI mit Websuche. Die Signatur von C2PA prüft Jarvis nur, wenn das Paket `c2pa-python` installiert ist, sonst erkennt es nur, dass ein Nachweis da ist.

Per Sprache: „Prüfe https://… auf Deepfake“, „Ist das Video echt?“, „Was kam bei der Deepfake-Prüfung raus?“

## Jarvis ändert sich selbst

Stört dich etwas an Jarvis, sag es einfach. Jarvis ändert es selbst, es gibt kein „dafür gibt es keine Einstellung“.

- „Zeig mir nicht immer die Meldung ‚Gesendet‘“ → dieses Popup kommt auf keinem Gerät mehr.
- „Blende den Knopf ‚Aufträge öffnen‘ aus“, „Mach den Kreis halb durchsichtig“ → Jarvis versteckt Elemente oder ändert das Aussehen (gilt sofort überall).
- Geht es um echtes Verhalten im Code, gibt Jarvis Claude den Auftrag: Code ändern, testen, Pull Request, Merge nach grünen Tests. Das Server-Update holt es dann ab. Dafür braucht Jarvis den Claude-API-Schlüssel und das GitHub-Token.
- „Welche Anpassungen hast du?“ zeigt alle, „Nimm die Anpassung zum Kreis zurück“ hebt eine auf. Nichts wird gelöscht, der Verlauf bleibt.
- Notfall: Sieht das HUD nach einer Anpassung kaputt aus, öffne die Adresse mit `?ohne_anpassungen` am Ende.

## Verbund-Geist (alle Geräte ein Geist, Schwarm, Lage)

Jarvis ist auf allen deinen Geräten (PC, Handy, Echo Spot, R1, Knoten, Uhr) **ein** Geist: Was du am Handy gefragt hast, weiß Jarvis gleich danach am PC. Fenster: Menü → Labore → **Verbund-Geist**. Alles geht auch per Sprache:

| Sag … | Was passiert |
|---|---|
| „Auf welchen Geräten bist du?“ | welche Geräte wach sind und was dort zuletzt los war |
| „Sag auf dem Echo: Essen ist fertig“ | Ansage nur auf diesem Gerät |
| „Starte einen Schwarm auf …“ | mehrere Agenten (Forscher, Analyst, Planer, Kritiker, Macher) arbeiten gleichzeitig, ein Prüfer fasst zusammen, Ergebnis per Push |
| „Lerne alles über …“ | viele Webquellen parallel lesen, Kernaussagen ins Gehirn |
| „Verbessere dich“ / „Zeig deine Verbesserungen“ | Jarvis wertet eigene Fehler aus und macht Vorschläge |
| „Vorschlag 1 annehmen“ / „ablehnen“ | erst jetzt wird etwas geändert (Regel, Lehre oder Code über Claude) |
| „Lage“ / „Lagebild“ | Lage-Blitz: Alarme, Geräte, Home Assistant, Server, Termine, Mails in wenigen Sätzen |
| „Ultron-Modus an“ / „Roter Look aus“ | Farbthema Karmesin + Jarvis-Auge auf allen Geräten, aus = wie vorher |
| „Stopp alles“ / „Not-Aus“ | hält sofort alle Gedanken, Schwärme und Lernläufe an (geht immer, auch im Zuhör-Modus) |

Sicherheit: Jarvis verbreitet sich nicht auf fremde Rechner, schützt sich nicht gegen das Abschalten und greift nichts an. Schwarm-Agenten führen nichts Kritisches aus. Verbesserungen, die deine Kontrolle verringern würden, werden gar nicht erst vorgeschlagen. Jarvis sucht ständig von selbst nach Verbesserungen: sobald neue Fehler oder Erfahrungen da sind (höchstens alle 2 Stunden), sonst einmal am Tag. Umgesetzt wird weiter nur mit deinem Ja.

## Root-Server per SSH

Eigene Server direkt in Jarvis (nicht über AMP): Fenster **Root-Server** (Funktionen → Root-Server).
- Server eintragen: Name, Adresse, SSH-Benutzer, Port. Einmal das SSH-Passwort angeben: Jarvis trägt seinen eigenen Schlüssel
  (`data/ssh/jarvis_ed25519`) in `~/.ssh/authorized_keys` ein. Das Passwort wird nicht gespeichert. Der Host-Schlüssel wird gemerkt und geprüft.
- Übersicht (CPU, RAM, Platte, System, Laufzeit, offene Updates), Terminal, Programme installieren (apt/dnf/yum/zypper/pacman/apk),
  Skripte (gespeichert, im Hintergrund mit Log, auf einem oder allen Servern), Dateien lesen/bearbeiten/hochladen, Updates einspielen, Neustart.
- Sprache: „Wie geht es meinen Servern?“, „Status von Webserver“, „Installiere htop auf Webserver“, „Spiele die Updates auf Webserver ein“,
  „Füge den Server Webserver mit der Adresse 203.0.113.10 hinzu“, „Öffne die Root-Server“.
- AMP-Konsole: `server liste`, `server status Webserver`, `server befehl Webserver uptime`, `server installiere Webserver htop`, `server updates Webserver`.
- Kachel „Root-Server“ und Handy-Widget „Root-Server“.
- Befehle, Skripte, Datei schreiben und Neustart sind „kritisch“ (Jarvis fragt vorher, wenn sie per Sprache kommen).

## Apps und Systeme überwachen

Prüft alle 5 Minuten, ob eine eigene App mit allem, was sie braucht, läuft.

1. HUD öffnen, Zahnrad → **Alle Geräte** → **Zugangsdaten…** → **Apps und Systeme überwachen**.
2. **ChallengeMe-Vorlage** klicken (oder **+ System**). Es entstehen vier Einträge in der Gruppe „ChallengeMe“.
3. Bei jedem Eintrag Adresse und Zugangsdaten eintragen, **Testen** klicken, zum Schluss **Speichern**.
4. Die Kachel **App-Systeme** erscheint von selbst.

| Art | Adresse | Zugang | Erwartet (optional) |
| --- | --- | --- | --- |
| Website | Startseite der App | – | Text, der auf der Seite stehen muss |
| Prüfseite (JSON) | Adresse von `jarvis-status.php` | Prüfschlüssel | – |
| AMP-Panel | Panel-Adresse mit Port, z. B. `https://panel.example.org:8080` | AMP-Benutzer und Passwort (am besten ein eigener Benutzer nur mit Leserechten) | Instanzen, die laufen müssen, mit Komma |
| WebDAV / HiDrive | `https://webdav.hidrive.strato.com/` | HiDrive-Benutzer und Passwort | Mindest-Speicher in GB |
| Port | `host:port` | – | – |

**Prüfseite für eine PHP-App** (prüft von innen: Datenbank, HiDrive, AMP, Schreibrechte, Speicher):

1. `extras/jarvis-status.php` aus diesem Repository herunterladen.
2. Oben in der Datei bei `$CONFIG` einen langen Zufallswert als `token` und die Zugangsdaten eintragen. Nicht genutzte Teile leer lassen.
3. Die Datei in den Web-Ordner der App hochladen.
4. In Jarvis einen Eintrag der Art **Prüfseite (JSON)** mit der Adresse der Datei und dem `token` als Prüfschlüssel anlegen.

Andere Apps können dasselbe Format liefern: `{"ok": true, "checks": {"datenbank": {"ok": true, "msg": "12 ms"}}}`.
Zugangsdaten liegen nur in `jarvis/data/secrets.json` auf dem Server.

## Cluster: PC und Raspberry Pi rechnen mit

Ist dein PC an oder läuft ein Jarvis-Knoten (Raspberry Pi), nimmt er dem Server Arbeit ab. Handy-App und Home-Assistant-Integration
rechnen nicht mit. Es ist nichts einzustellen: Das Gerät meldet sich von selbst, sobald es den neuen Jarvis-Stand hat.

**Deine Programme gehen vor.** Jarvis rechnet mit niedrigster Priorität und höchstens auf der Hälfte der Kerne (Pi: 75 %, änderbar). Brauchen
andere Programme den Rechner, hört er nach spätestens 3 Sekunden auf und macht erst nach 10 Sekunden Ruhe weiter. Bei Spiel/Vollbild, Akku,
knappem Arbeitsspeicher oder zu warmem Pi sofort. Angefangene Arbeit geht an den Server zurück, es geht nichts verloren.
Spiele und 3D-Programme erkennt Jarvis auch im Fenster (Minecraft, Blender). Liegt das Spiel länger als
eine Minute im Hintergrund, rechnet er wieder mit und hört sofort auf, wenn du zurück ins Spiel gehst. Die Kopfzeile am PC zeigt den Grund,
z. B. „Pause: Spiel läuft“. Auf Grafikkarten unter 8 GB rechnet er nur Antworten, auf die du
wartest, solange du am PC sitzt. Ist ein anderes Programm vorne, zeichnet das Jarvis-Fenster sparsamer.

**Schutz für die Hardware (PC, Pi und Server):** Diese Grenzen sind fest eingebaut und gelten auch, wenn der Anteil auf 100 % steht.

| Was | Jarvis macht Pause | weiter |
|---|---|---|
| CPU | ab 85 °C (Pi 80 °C), früher, wenn der Hersteller weniger erlaubt | 10 °C kühler |
| Grafikkarte | ab 80 °C | 10 °C kühler |
| Arbeitsspeicher | wenn weniger als 3 % (mindestens 1,5 GB) frei sind. Qwen 4 geht schon früher raus | sobald Platz ist |
| Grafikspeicher | über 95 % voll: Qwen 4 wird beendet | nach 10 Minuten mit mehr Reserve |

Lässt sich die CPU-Temperatur nicht lesen (oft unter Windows), nimmt Jarvis höchstens die halbe CPU. Ist die der Grafikkarte nicht lesbar, macht er
nach 10 Minuten Rechnen 2 Minuten Pause. Am Server wartet zuerst die Hintergrund-Arbeit, deine Antworten erst bei weiteren 8 °C mehr. Kein Programm
kann einen Defekt ganz ausschließen (Alter, Staub, Netzteil), Überlastung durch Jarvis verhindern diese Grenzen.

**Speicher wird immer frei:** Jarvis beendet seine KI-Programme samt Unterprozessen, räumt nach einem Absturz übrig gebliebene weg und startet
einen Teil neu, der immer mehr Speicher braucht. Was er behoben hat, steht im Fenster Cluster.

**Grafikkarte:** Einmal im Fenster Cluster auf „KI auf diesem PC einrichten“ drücken (oder „Richte die KI auf meinem PC ein“). Jarvis lädt
Ollama (rund 2 GB, mit Prüfsumme) und dieselben Modelle wie der Server nach `.openjarvis/hud/data/ollama`. NVIDIA rechnet über CUDA, AMD über
ROCm oder Vulkan, Intel über Vulkan, ohne passende Karte die CPU. Läuft auf dem PC schon ein eigenes Ollama mit demselben Modell, nimmt
Jarvis dieses. „KI entfernen“ löscht alles wieder.

**Qwen 4 (35B):** das Hauptmodell. Am PC läuft es in llama.cpp statt in Ollama, mit `--moe-cache-fit`: Die gerade gebrauchten Teile des Modells
liegen auf der Grafikkarte, der Rest im Arbeitsspeicher. So läuft es auch, wenn es nicht ganz auf die Karte passt.
Wie viel auf die Karte kommt, rechnet Jarvis bei jedem Start selbst aus. Feste Werte aus Videos (`LLAMA_ARG_N_CPU_MOE`,
`LLAMA_ARG_MOE_CACHE_MIB` …) musst du nicht eintragen, Jarvis beachtet sie für seine eigenen Programme nicht.
Ob der Prozessor beim Schreiben mithelfen soll, misst Jarvis einmal selbst, wenn 10 Minuten niemand am PC war (dauert ein paar Minuten, hört bei
jeder Frage und jeder Mausbewegung sofort auf), und nimmt dann das Schnellste.

- **Nötig:** NVIDIA oder AMD ab 6 GB Grafikspeicher, 32 GB RAM (kleinere Fassung) oder besser 64 GB RAM (gute Fassung), 45 GB freie Festplatte.
  Jarvis erkennt Karte, Treiber und Speicher selbst und sagt im Fenster Cluster, wenn es nicht passt.
- **Einrichten:** einmal von selbst auf dem stärksten passenden PC, oder „Richte Qwen 4 auf meinem PC ein“, oder Knopf „Qwen 4 einrichten“. Es lädt
  rund 34 GB, danach die Fassung ohne Filter (rund 35 GB), wenn noch Platz ist. Nach einem Neustart geht der Download weiter. Alles hat eine
  feste Prüfsumme.
- **Wer antwortet:** Ist der PC an und frei und schneller als der Server (oder schnell genug für Gespräche), antwortet Qwen 4 dort, bei
  „ohne Filter“ die unzensierte Fassung (der Wechsel dauert kurz). Bilder sieht Qwen 4 am PC auch an (lädt einmal 600 MB nach). Höchstens zwei
  Antworten gleichzeitig, ein Platz bleibt für dich frei. Das Tempo misst Jarvis alle 6 Stunden neu.
- **Deine Programme gehen vor:** Startet ein Spiel oder braucht ein Programm die Grafikkarte, ist Qwen 4 sofort weg. Bei knappem Arbeitsspeicher auch.
- **Server:** Ab etwa 40 GB RAM lädt der Server Qwen 4 einmal selbst, testet es und macht es zum Hauptmodell. Das alte Modell bleibt installiert.
- Abschalten der Selbst-Einrichtung: `JARVIS_TURBO_AUTO=0` (PC) und `JARVIS_QWEN4_AUTO=0` (Server), beides am Server eintragen.

| Wird schneller | Wird nicht schneller |
| --- | --- |
| viele Bilder und gescannte Seiten | eine einzelne Antwort (wird nicht auf Geräte zerlegt) |
| lange Aufnahmen und Videos abschreiben (Stücke gleichzeitig) | Licht schalten, Websuche, Wetter |
| Lernen, Hintergrund-Arbeit, Programmieren | alles, was eine Internet-KI beantwortet |
| mit guter Grafikkarte auch der Chat | Sprachmodell auf dem Raspberry Pi (zu langsam) |

- **Kopfzeile am PC:** zeigt, wie viel CPU und Grafikkarte Jarvis gerade nutzt. ⏻ schaltet das Mitrechnen auf diesem PC sofort aus oder an.
- **Kachel „Cluster“** (unter „Systeme“): Summe aller Geräte (CPU, RAM, Disk, Grafik), Verlauf 24 Stunden, Liste der Geräte.
- **Fenster** (Werkzeuge → Geräte → Cluster): an/aus und Anteil je Gerät, KI einrichten/entfernen, erledigte Aufgaben.
- **Sprache:** „Welche Geräte rechnen mit?“, „Mein PC soll nicht mitrechnen“, „Cluster an/aus“, „Nimm höchstens 30 Prozent vom PC“.
- Passt zu „Lokal zuerst“: Schreibt das lokale Modell auf dem PC schnell genug, springt seltener eine Bezahl-KI ein.
- Ganz abschalten: `JARVIS_CLUSTER=0` (Server oder Gerät).

### Alte Handys rechnen mit

Ein altes Handy gibt nur noch seine Rechenleistung an den Cluster und zeigt auf dem Bildschirm eine Konsole. Es liest Text aus Bildern
und Scans (alte Handys kommen zuerst dran; ist eins zu langsam, liest der Server gleichzeitig selbst) und schreibt Aufnahmen ab 3 Minuten mit ab.
Jedes Handy lädt zusätzlich das Sprachmodell, das in seinen freien Arbeitsspeicher passt, und misst sein Tempo selbst: Qwen 3.5 (4B, braucht
3,3 bis 4,6 GB frei, z. B. Galaxy S10) oder Qwen 3.5 (2B, braucht 1,5 bis 2,1 GB frei; dasselbe Modell gibt es dichter gepackt für Handys mit nur 1,3 GB frei, z. B. Galaxy S6 mit 2,6 GB). Ist der Speicher knapp, lädt es das Modell
sparsam (rund ein Viertel weniger Speicher, etwa 5 % langsamer). Danach legt es beim Server eine kleine Prüfung mit 13 Aufgaben ab. Es bekommt nur
die Arten von Aufgaben, bei denen es alles richtig hatte, und nur, wenn der Server beschäftigt ist. Das 4B-Modell besteht alles, das 2B-Modell
nur „Kurze Entscheidungen“ und „Übersetzen“ (beim Zusammenfassen erfindet es Fakten). Antworten, auf die du wartest, Bilder und Programmieren
bekommen Handys nie. Nach 5 Minuten ohne Auftrag gibt das Handy den Speicher wieder frei. Im Fenster „Cluster“ stehen je Handy Modell, Tempo
und das Ergebnis der Prüfung oder der Grund, warum dort kein Modell läuft. Die CPU-Anzeige steht meist bei 0 %, weil Texterkennung dort unter
einer Sekunde dauert.
Dazwischen wartet es. Chat-Antworten macht es kaum schneller.

1. Handy per USB-Datenkabel an einen PC oder Raspberry Pi mit Jarvis stecken.
2. Am Handy: Einstellungen → Telefoninfo → Softwareinformationen → 7-mal auf „Buildnummer“ tippen.
3. Einstellungen → Entwickleroptionen → „USB-Debugging“ einschalten und die Frage am Handy bestätigen.
4. Werkzeuge → Geräte → Alte Handys → **Am USB suchen**: Jarvis erkennt das Modell und bietet an, was damit geht.

| | Alles löschen + Jarvis-Firmware | Alles löschen, nur Konsole | Einrichten ohne Löschen |
| --- | --- | --- | --- |
| Was passiert | LineageOS mit fest eingebauter Jarvis-Konsole ersetzt Samsungs System | Samsungs System bleibt, das Handy wird zurückgesetzt und auf die Konsole gesperrt | Helfer-App kommt aufs vorhandene Android |
| Löscht etwas | **alles**, Garantie und Knox sind für immer weg | **alles** | nein |
| Geht mit | manchen Samsung-Modellen, Jarvis sagt es dazu. Galaxy S6, S6 Edge, S6 Edge+ und Note 5 sind dabei | jedem Android ab 7 | jedem Android ab 7 |
| Du machst | nur Tasten halten und nach dem Löschen einen QR-Code scannen, Jarvis sagt es genau | nach dem Löschen einen QR-Code scannen | nichts |

- **WLAN:** Ein Handy mit alten Daten bleibt offline. Trag das WLAN im Fenster ein, Jarvis gibt es dem Handy erst nach dem Löschen über das USB-Kabel.
- **Galaxy S6 und Geschwister:** Sobald TWRP läuft, geht alles von selbst: Jarvis überschreibt den ganzen Datenspeicher mit Nullen, prüft das, spielt das System auf und
  baut die Konsole ein. Das System stammt von Hobby-Entwicklern (LineageOS 18.1, Android 11), offiziell gibt es für diese Handys keins mehr.
- **Jarvis tippt selbst:** Es schaltet „OEM-Entsperrung“ ein, setzt auf Werkseinstellungen zurück, schaltet das Handy aus und holt es aus dem falschen Download-Modus.
- **Gesperrt oder nie online:** Vor der Recovery prüft Jarvis am Handy, ob es wirklich entsperrt ist und nach dem Löschen im Internet war. Steht rot „Blocked By OEM Lock“ auf dem Handy, ist es noch gesperrt. Ist es entsperrt, auf dem Warnbild „Lauter“ nur **kurz** drücken, lange drücken sperrt es wieder.
  Nur PIN oder Passwort, die Tasten zum Entsperren, die Einrichtung nach dem Löschen und die Frage zum USB-Debugging verlangt das Handy von dir selbst.
- **QR-Code nach dem Löschen:** Nur bei „Alles löschen, nur Konsole“ und nur, wenn das Handy nie entsperrt war. Danach lehnt Samsung den Code für immer ab, Jarvis zeigt dann die Schritte von Hand. Steht das Handy auf „Willkommen!“, 6-mal schnell auf dieselbe leere Stelle tippen und den Code aus dem Fenster „Alte Handys“ scannen.
  WLAN, Helfer-App und USB-Debugging richtet das Handy dann selbst ein, du bestätigst nur noch „USB-Debugging zulassen“. Jarvis macht ohne Neustart weiter.
  Der Code braucht ein eingetragenes WLAN und enthält dessen Passwort. Geht keine Kamera auf, sagt Jarvis die Schritte von Hand.
- **Fragt das Handy nach dem Löschen nach dem alten Konto**, dort einmal mit dem früheren Google- oder Samsung-Konto anmelden.
- **Fertig heißt verbunden:** Kommt das Handy nicht zu Jarvis durch, steht der Grund auf der Karte (zum Beispiel „WLAN ist am Handy aus“).
- **Dein eigenes Handy ist geschützt:** Jarvis nimmt nur Handys, die wirklich am USB-Kabel stecken, nie über WLAN-Debugging. Handys mit SIM-Karte oder mit
  deiner normalen Jarvis-App fasst es nicht an. Vor jedem Start bestätigst du genau dieses eine Modell, beim kleinsten Zweifel bricht Jarvis ab.
- **Akku:** Rechnet nur am Ladegerät, Pause ab 40 °C. Kühl hinlegen. Wölbt sich der Akku, das Handy nicht mehr benutzen.
- **Konsole:** auf dem Handy, im Fenster „Alte Handys“ und im Fenster „Cluster“.
- **Sprache:** „Richte mein altes Handy für den Cluster ein“, „Lösche mein altes Handy komplett“, „Was machen meine alten Handys?“, „Mein altes Handy soll nicht mehr mitrechnen“.

## Design

<img src="../assets/logo.svg" alt="Jarvis Logo" width="120" align="right">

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
| Gehirn | Sprachmodell (Ollama, lädt beim Start automatisch) | `qwen3.5:4b` |
| Gehirn | Agent | `orchestrator` |
| Gehirn | Kontextlänge | 8192 (alter Wert 4096 wird automatisch angehoben) |
| Gehirn | Spracherkennung am Handy | `base` |
| Persönlichkeit | Name, Anrede, Sprache, Ton | J.A.R.V.I.S., Sir, Deutsch, britischer Butler |
| Persönlichkeit | Eigener Systemprompt (ersetzt die vier oben) | leer |
| Stimme | Piper-Stimme (lädt beim Start automatisch), Sprechtempo | Thorsten (hoch), 1.0 |
| Leistung | Modell im Speicher halten, gleichzeitige Anfragen | 30 Minuten, 1 |
| System | Verlauf je Gerät speichern, Log-Level, Repo-Zweig | An, Normal, `main` |

**Sprachmodell:** Das Modell läuft immer auf dem Server (Ollama), nie auf dem Handy oder PC. Steht im AMP-Feld noch der alte Standard `qwen3.5:2b`, nimmt Jarvis automatisch `qwen3.5:4b` (behalten: `JARVIS_MODEL_KEEP=1` in `jarvis/data/settings.env`). `qwen3.5` versteht auch Bilder, darum dient es zugleich als Bild-Modell für Fotos und KI-Blick. Wechseln: **Einstellungen → Alle Geräte → KI → Für Fortgeschrittene**, gilt für alle Geräte.

**Modell-Updates:** Unter **Einstellungen → Alle Geräte → KI → Für Fortgeschrittene → Alle Modelle prüfen** (oder „Prüfe das Modell auf Updates“) schaut Jarvis in der Ollama-Bibliothek nach einer neuen Version des Modells und nach Nachfolgern in gleicher Größe (z. B. `qwen3.5:4b` → `qwen3.6:4b`, `qwen4:4b`) und ob sie in RAM und Platte passen. „Aktualisieren“ lädt, testet (Antwort, Rechnen, Werkzeuge, Bild, Tempo) und stellt erst dann um (`JARVIS_MODEL` in `jarvis/data/settings.env`). Fällt ein Test durch, bleibt das bisherige Modell. Der Server prüft einmal am Tag selbst und meldet Neues (Push-Art Updates).

**NVIDIA Nemotron 3.5:** Jarvis kennt `nemotron-3.5-bolt:e4b` (8B, 4B wirksam, versteht Bilder, Werkzeuge, ca. 7,5 GB) und `nemotron-3.5-lightning:30b` (nur Text, ca. 20 GB RAM). Passt Bolt in RAM und Platte, richtet der Server es einmal von selbst ein (10 Minuten nach dem Start): laden, testen, umstellen und das lokale Modell **vor Claude** stellen. Antwortet es nicht, übernimmt Claude. Vor Claude kommt es nur, wenn es mindestens 4 Wörter/s schafft (`JARVIS_LOKAL_VORNE_TPS`), sonst springt es nur ein. Per Hand: **Einstellungen → Alle Geräte → KI → Für Fortgeschrittene → Hauptmodell wechseln** oder „Richte Nemotron ein“; zurück: „Zurück zum Standard-Modell“ (dann antwortet Claude wieder zuerst). Selbst-Einrichtung aus: `JARVIS_NEMOTRON_AUTO=0` in `jarvis/data/settings.env`. Braucht Ollama ab 0.40.10 (holt „Aktualisiere den Server“).

**KI einstellen:** Alles steht an einer Stelle: **Einstellungen → Alle Geräte → KI**.

| Einstellung | Was passiert |
|---|---|
| **Nur lokal** | Keine Internet-KI, auch nicht für Dateien und Gedächtnis. Websuche und YouTube-Videos gehen dann nicht. |
| **Lokal zuerst** (Standard) | Dein Server antwortet. Eine Internet-KI springt nur ein, wenn kein Modell die Aufgabe gut kann, ein Fehler kommt oder der Server zu lange braucht (90 Sekunden, einstellbar). |
| **Beste Antwort** | Die KI mit der besten Note antwortet, meist eine Internet-KI. Hintergrund-Arbeit und kurze Zwischenschritte bleiben lokal. |

Unter **KI je Aufgabe** steht für jede Aufgabe (Gespräch, Programmieren, Bilder …), wer gerade antwortet und wer einspringt. Dort kannst du eine KI fest wählen oder **Internet erlaubt** ausschalten. Die Zahl oben zeigt, wie viel dein Server in den letzten 7 Tagen selbst beantwortet hat. Per Sprache: „Nur lokal“, „Lokal zuerst“, „Nimm Claude fürs Programmieren“, „Bilder nie ins Internet“, „Wie viel macht die lokale KI?“. Nur für eine Frage: „Frag Claude, …“ oder „Antworte lokal: …“. Ab 48 GB RAM bleibt das Modell 24 Stunden geladen, damit auch die erste Frage schnell geht (alter Wert: `JARVIS_KEEPALIVE_KEEP=1` in `jarvis/data/settings.env`).

**Bezahlte KI ein- und ausschalten:** Unter **Einstellungen → Alle Geräte → KI → Wo bezahlte KI helfen darf** steht jede Stelle, an der Jarvis eine bezahlte KI fragen kann, mit einem eigenen Schalter. Am Anfang ist alles aus. Ist eine Stelle aus, arbeitet dort nur dein eigener Server, es entstehen keine Kosten. Dieselben Schalter stehen auch auf devsven.de unter **System → KI**.

**Gratis-KIs aus dem Internet (APInex, OpenRouter):** Unter **Einstellungen → Alle Geräte → KI → Gratis-KIs aus dem Internet**. Jarvis ruft dort nur kostenlose Modelle auf (APInex `free/…`, OpenRouter `…:free`).

1. Konto anlegen: [apinex.bond/register](https://apinex.bond/register) oder [openrouter.ai/keys](https://openrouter.ai/keys), dort einen Schlüssel erstellen.
2. **Einstellungen → Zugangsdaten → Externe KI**: Schlüssel eintragen, **Speichern**, dann **Testen** (bei OpenRouter **Gratis testen**).
   APInex gibt das volle Gratis-Kontingent laut eigener Seite erst nach einer Zahlung ab 7 $ und mit täglichem Check-in frei. Erst testen, dann entscheiden.
3. Jarvis stellt jedem Modell drei kurze Aufgaben und nimmt nur die, die sie richtig lösen. Neue Modelle kommen zweimal am Tag dazu.

- **Wofür:** allgemeine Fragen, Rechnen und Programmieren im Chat. Mit geht nur die Frage, nie Gedächtnis, Profil oder Dateien.
- **Bleibt auf dem Server:** Gesundheit, Mails, Termine, Kontakte, Zugangsdaten, Geld, Zuhause, Namen und alles mit „ich“ oder „mein“. Die Sperre erkennt das an Wörtern und Mustern, im Zweifel antwortet der Server.
- **Eigene Projekte:** Programmier-Aufträge gehen erst hinaus, wenn du **Auch für deine eigenen Projekte** einschaltest.
- **Limit oder Ausfall:** Jarvis macht eine Pause, nimmt die nächste Gratis-KI oder deinen Server.
- **Sprache:** „Schalte APInex aus“, „Welche Gratis-KIs laufen gerade?“, „Teste die Gratis-KIs neu“. „Nur lokal“ schaltet auch die Gratis-KIs ab.

**Jarvis als KI für andere Programme:** Unter **Einstellungen → Zugangsdaten → Jarvis als KI** legst du eigene Schlüssel an, genau wie bei Claude oder Gemini. Am besten bekommt jede Funktion einen eigenen. Der Schlüssel wird nur einmal angezeigt und lässt sich jederzeit widerrufen. Es antworten nur die Modelle auf deinem Server, das kostet nichts.

**Modell je Chat wählen:** Unter dem Eingabefeld im Chat steht **Automatisch**. Tippe darauf und wähle ein Modell.

- Jarvis merkt sich die Wahl für genau diesen Chat und nimmt dort nur noch dieses Modell, auch wenn du den Chat später unter **Unterhaltungen** wieder öffnest. Ein neuer Chat beginnt mit **Automatisch**.
- Klappt das Modell nicht (Server aus, Guthaben leer), sagt Jarvis das. Er nimmt nicht heimlich ein anderes.
- Die Liste zeigt nur, was gerade geht: Modelle, die auf dem Server geladen sind (oder die ein PC gerade rechnet), und Internet-KIs mit funktionierendem Zugang. Was fehlt und warum, steht unter **Einstellungen → Alle Geräte → KI → Modell je Chat und Ort**. Bei **Nur lokal** fehlen die Internet-KIs.
- Bilder liest ein Bild-Modell vor, wenn das gewählte Modell keine Bilder versteht.
- Dieselbe Auswahl gibt es bei den Fragefeldern von Weltblick, Gedächtnis, Android, Windows, Linux, Daten-Labor und RE-Labor.
- Für Home Assistant, SMS, Telefon, Discord und das runde Display stellst du es unter **Einstellungen → Alle Geräte → KI → Modell je Chat und Ort** ein.
- Per Sprache: „Nimm für diesen Chat Opus“, „Stell den Chat wieder auf automatisch“, „Welches Modell nutzt dieser Chat?“.

Der Port wird in AMP unter **Configuration → Network** eingestellt.

### Geräte rauswerfen oder sperren

Rechts in der AMP-Konsole stehen alle verbundenen Geräte. Ein Klick auf ein Gerät zeigt **Kick** und **Ban**
(ab ConfigVersion 5, dafür einmal **Fetch** und danach **Update**).

- **Kick** = abmelden. Handy/Browser müssen das Passwort neu eingeben. Das PC-Programm (Passwort fest hinterlegt) ist 10 Minuten ausgesperrt.
- **Ban** = sperren, bis du es wieder freigibst. Das Gerät sieht die Meldung „Gerät gesperrt“.
- Befehle unten in der AMP-Konsole: `geraete` (wer ist online, mit ID), `kick <id>`, `ban <id>`, `unban <id>`, `gesperrt`, `status`, `hilfe`.
- Dasselbe geht im HUD: Kachel **Systeme → Geräte online → alle…**, Gerät wählen, **Kick**, **Sperren** oder **Entsperren**.

### Erweiterte Einstellungen (ohne Fetch)

Die AMP-Vorlage ist eingefroren (ConfigVersion 5, einmalig für Kick/Ban-Knöpfe geändert): Neue Optionen kommen **nie mehr** als neues AMP-Feld, sondern in die Datei
`jarvis/data/settings.env`. Bearbeiten über **Instanz → File Manager → jarvis/data/settings.env**, danach **Restart**.

- Eine Einstellung pro Zeile, `NAME=Wert`. `#` am Anfang = aus.
- Was dort aktiv steht, gilt vor den Feldern unter **Configuration → Jarvis**.
- Neue Optionen werden bei jedem Start unten in die Datei ergänzt (auskommentiert). Eigene Werte bleiben unberührt.
- Nur der Port bleibt in AMP (**Configuration → Network**).

Für Entwickler: Neue Optionen nur in `server/settings.example.env` eintragen, nie in `jarvisconfig.json` oder `jarvis.kvp`.

### Tempo auf der CPU

Jarvis läuft ohne GPU auf der CPU. Ollama nutzt dabei schon alle Kerne. Niedrige CPU-Werte in der Statuszeile heißen nur, dass Jarvis gerade nichts zu tun hat.
Beim Start zeigt die Konsole die Hardware, zum Beispiel `Hardware: 8 CPU-Threads (4 Kerne), 16 GB RAM, GPU: keine`.

Standardmäßig aktiv (änderbar in `settings.env`):

| Einstellung | Standard | Wirkung |
| --- | --- | --- |
| `JARVIS_THINK` | `0` | Kein „Nachdenken“ vor der Antwort. Größter Gewinn, Antworten kommen oft mehrfach schneller |
| `OLLAMA_FLASH_ATTENTION` | `1` | Etwas schneller bei langen Unterhaltungen |
| `OLLAMA_KV_CACHE_TYPE` | `q8_0` | Weniger RAM für den Gesprächsspeicher |
| Vorladen | immer | Das Modell wird beim Start geladen, die erste Antwort wartet nicht |

Weitere Hebel:
- **Modell im Speicher halten** (Configuration → Jarvis → Leistung) auf `-1` = nie entladen.
- **Agent** `simple` statt `orchestrator`: schneller, aber ohne Werkzeuge.
- Mehr Tempo bringen nur mehr Kerne, schnellerer RAM oder eine GPU. In AMP prüfen, ob die Instanz ein CPU-Limit hat.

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

### Fortschritt bei Update und Start

Lange Schritte melden sich regelmäßig in der Konsole, damit man sieht, dass nichts hängt:

```
  Download ollama-linux-amd64.tar.zst (1.6 GB) ...
  ... ollama-linux-amd64.tar.zst: 420 MB von 1.6 GB (26 %), 0:40 min
  ... Python-Pakete fuer OpenJarvis installieren laeuft noch (1:20 min, bisher 310 MB geladen)
[Start 2/5] Modell qwen3.5:4b in den Arbeitsspeicher laden (0:12 min seit Start)
  ... qwen3.5:4b: 1.4 GB von 3.4 GB (40 %), 95 s
  ... warte auf Jarvis-Server (OpenJarvis) (0:30 min von max. 3:00 min)
Start dauerte 1:45 min.
```

- Downloads zeigen Menge und Prozent, Installationen zeigen „läuft noch“ mit Zeit.
- Am Ende vom Update steht `Update fertig nach …`, am Ende vom Start `Jarvis ist bereit: …`.

### Jedes Gerät nur bei eigenen Änderungen

Ein neuer Stand auf GitHub heißt nicht mehr, dass alle Geräte updaten. Jedes Gerät schaut (GitHub „compare“), ob sich
**seine** Dateien geändert haben. Wenn nicht, übernimmt es nur die neue Nummer: kein Download, kein Neustart.

| Gerät | Update nur, wenn sich das ändert |
| --- | --- |
| Server (AMP) | `server/`, `extras/`, `jarvis*.json`, `jarvis.kvp` (nicht: `android/`, `client/`, `pi/`, `docs/`, `tests/`, HA-Integration) |
| PC (Windows) | HUD (`hud_server.py`, `index.html`, `assets/`), `tts_server.py`, `client/*.ps1`, Starter |
| Knoten / Linux-PC | HUD, `tts_server.py`, `client/*.sh`, `knoten*.py` |
| Handy-App (`jarvis.apk`) | `android/app/src/main` (gemeinsam) oder `android/app/src/handy` |
| Echo-Spot-App (`jarvis_echo.apk`) | `android/app/src/main` (gemeinsam) oder `android/app/src/spot` |
| R1-App (`jarvis_r1.apk`) | `android/app/src/main` (gemeinsam) oder `android/app/src/r1` |
| Uhr (`jarvis-uhr.apk`) | `android/wear` |
| HA-Integration, Pi-Image | wie bisher eigene Workflows |

Handy, Echo Spot und R1 haben je eine eigene App mit eigener Nummer (Release-Text `Jarvis-App · Jarvis-Spot · Jarvis-R1 ·
Jarvis-Uhr`). Alle haben dieselbe App-Kennung: ein Spot oder R1 mit der alten Handy-App erkennt sich selbst und holt beim
nächsten Update seine eigene App, ohne Neuinstallieren. Code nur für ein Gerät gehört nach `android/app/src/<handy|spot|r1>`. Ist GitHub nicht erreichbar oder sind es über 300 Dateien, wird wie früher richtig
aktualisiert. Im Log steht dann z. B. `2.0.41 betrifft dieses Gerät nicht …, nur Nummer übernommen, kein Neustart`.

### Update lädt nur Neues

**Update** lädt nur, was sich wirklich geändert hat. Vorher fragt es GitHub nach dem neuesten Stand und vergleicht:

- **OpenJarvis**: nur neu laden und Pakete installieren, wenn es einen neuen Commit gibt (gemerkt in `jarvis/openjarvis/.jarvis-ref`).
- **Ollama** (ca. 1,6 GB): nur bei einer neuen Version (gemerkt in `jarvis/tools/ollama/.jarvis-version`).
- **Python-Pakete**: uv prüft auf neue Versionen und lädt nur diese, der Rest kommt aus dem Zwischenspeicher.
- **uv, Stimme, Weltblick, Node, lego, 3D-Scan, Slicer**: nur wenn sie fehlen oder die Version sich ändert.

In der Konsole steht z. B. `OpenJarvis ist aktuell (a1b2c3d), nichts zu laden.` und am Ende
`Neu geladen: …` oder `Alles war schon aktuell`. Nur die Jarvis-Dateien selbst (ca. 3 MB) kommen jedes Mal neu.

Das erste Update nach dieser Änderung lädt OpenJarvis und Ollama noch einmal, weil noch kein Stand gemerkt ist.
Antwortet GitHub nicht, lädt das Update sicherheitshalber wie früher alles.

Mit jedem Update halten sich auch die Bausteine selbst aktuell: uv, Ollama, OpenJarvis, Piper, faster-whisper und
die übrigen Python-Pakete, Node (neueste Version der Reihe 24, fest mit `JARVIS_NODE_VERSION`). Welche Versionen
laufen, steht im HUD unter **Einstellungen → Updates → Bausteine**, oder per Sprache: „Welche Versionen laufen auf dem Server?“.
lego, scrcpy und Weltblick kommen mindestens in der getesteten Version mit, die neueste holst du im Fenster **Updates**. Vorher läuft
eine Probe, und bei lego und scrcpy bleibt die vorherige Version als Ersatz liegen. Ganz festhalten geht mit `JARVIS_LEGO_VERSION` und
`JARVIS_WELTBLICK_REF`. Nur TripoSR bleibt bei `transformers<4.50`, mit neueren läuft es nicht.

Ist ein Baustein gerade belegt (RE-Labor arbeitet, ein Gerät wird beschrieben) oder wird Jarvis mittendrin beendet, steht dort **wird nachgeholt**:
Jarvis aktualisiert ihn von selbst, sobald es geht. Ruflo lässt sich auch während eines Programmier-Auftrags erneuern.

Auch firebreak (Echo), llama.cpp (KI-Cluster), Ruflo, faster-whisper, REA, Ghidra und jadx erneuerst du im Fenster **Updates**. Jarvis bringt
eine geprüfte Version mit, die neuere muss erst eine Probe bestehen:

| Baustein | Probe | Weg zurück |
|---|---|---|
| firebreak | alle Befehle, ohne Gerät. Eine neue Hauptversion (z. B. 3.0) nimmt Jarvis erst nach einem Umbau mit deinem Ja | Knopf, oder von selbst, wenn sie am PC nicht läuft |
| llama.cpp | auf dem Server und danach auf jedem Gerät | Knopf, oder von selbst überall, wenn sie irgendwo nicht startet |
| Ruflo | startet und hat alle Werkzeuge, die Jarvis benutzt | Knopf |
| faster-whisper | erkennt mit deinem Sprachmodell | Knopf (mit Neustart) |
| REA, Ghidra, jadx | untersuchen ein kleines Testprogramm. Gilt für den Server, PCs behalten die mitgelieferte REA-Version | Knopf |

Der Knopf heißt „Zurück zu …“. Per Sprache: „Nimm wieder die alte Version von Ghidra“.

Passt eine neue Version nicht zu Jarvis, bleibt die alte und Jarvis baut sich um: Die Jarvis-Code-KI bekommt den Auftrag und öffnet einen
Pull Request, der immer auf dein Ja wartet. Das passiert von selbst (Schalter unten im Fenster Updates) oder mit dem Knopf „Jarvis anpassen“,
auch bei neuen Hauptversionen. Per Sprache: „Passe Jarvis an Ruflo an“. „Neues einbauen“ nach einem Update lässt Jarvis nützliche neue
Funktionen einbauen. Beides braucht den GitHub-Zugang (Einstellungen → Zugangsdaten → GitHub).
Große Teile, die nur einmal geladen werden (COLMAP, Crucible, PrusaSlicer, ADB, PyTorch), erneuert das Update nicht von
selbst. Das geht im Fenster **Updates**.

Alles einmal neu laden (z. B. wenn etwas kaputt ist):

1. In AMP **File Manager** öffnen, `jarvis/data/settings.env` bearbeiten.
2. Zeile `JARVIS_ALLES_NEU=1` einfügen, speichern.
3. **Stop**, **Update**, **Start**.
4. Danach die Zeile wieder auf `JARVIS_ALLES_NEU=0` setzen.

## Updates: alles prüfen und aktualisieren

Menü **Server → Updates** oder **Einstellungen → Server und Updates → Bausteine**. Dort steht jeder fremde Baustein mit
installierter und neuester Version.

1. **Alles prüfen** tippen. Einmal am Tag prüft Jarvis auch von selbst (er installiert dabei nichts).
2. Bei einem Baustein **Aktualisieren** tippen, oder oben **Alle … aktualisieren**.
3. Steht dort „mit Neustart“, noch einmal auf **Ja, mit Neustart** tippen. Jarvis ist dann kurz weg und meldet danach,
   was geklappt hat.

Der Fortschritt läuft im Fenster mit, auch wenn du es schließt. Schlägt ein Download fehl, bleibt die alte Version.
**PC und App aktualisieren** startet das bekannte „Alles aktualisieren“ für PC und Handy.

Per Sprache, ohne Fenster: „Prüfe alle Bausteine auf Updates“, „Aktualisiere alle Bausteine“, „Aktualisiere Crucible“,
„Wie weit ist das Update der Bausteine?“.

„passt noch nicht“ heißt: Die neue Version ist in der Probe durchgefallen, der Grund steht daneben und die alte läuft weiter.

## Cyber-Protokoll

Fenster **Cyber-Protokoll** (Menü: Gruppe Cyber-Protokoll, Kachel „Cyber-Protokoll“) und **Hacker-Terminal**. Alles geht auch per Sprache.

- **Lockdown:** „Protokoll Lockdown“ sperrt alle PCs mit offenem Jarvis, schließt Rollläden und Schlösser (Home Assistant),
  macht Fotos mit allen Kameras und schickt Alarm an App und Uhr. Danach meldet Jarvis jede Tür, jedes Fenster und jede Bewegung
  (Zeitleiste, Push). „Lockdown aufheben“ braucht den Stimm-Schlüssel. Was Lockdown tut, ist im Reiter Lockdown einstellbar.
- **Stiller Alarm:** Codewort im Reiter Lockdown festlegen. Kommt es in einem Satz vor, löst Jarvis den Lockdown unauffällig aus,
  antwortet nur neutral und benachrichtigt App, Uhr und Vertrauensperson.
- **Tür-/Fenster-Wache:** „Welche Fenster sind offen?“ (binary_sensor mit Geräteklasse door, window, opening, garage_door, motion).
- **Ghost-Modus:** „Ghost-Modus an/aus“. Mikrofon, Kamera und Standort-Teilen gehen auf allen Jarvis-Geräten aus, der Server holt
  keine Kamerabilder (außer im Lockdown). „Wer hört gerade mit?“ zeigt Mikrofone, Kameras, Wachwort, Zuhör-Modus und Standort je Gerät.
- **Stimm-Schlüssel:** Code im Reiter Schlüssel (Zahlen und Wörter, z. B. „4711 Falke“). Kritische und löschende Befehle,
  Lockdown aufheben und Dead-Man-Switch aus gehen nur mit „Code …“. Gesprochen muss zusätzlich die Stimme passen, wenn ein
  Stimmprofil angelegt ist. Dreimal falsch = Abbruch + Warnung. Gespeichert wird nur ein Fingerabdruck des Codes.
- **Dead-Man-Switch:** Vertrauensperson mit E-Mail und Handynummer im Reiter Dead-Man. Meldest du dich die eingestellte Zeit
  (Standard 48 Stunden) nicht (Chat, Sprache, Knopf „Ich bin da“), gehen Mail und SMS an sie. Vorwarnung per Push 2 h und 30 Min vorher.
  „Mir geht es gut“, „Dead-Man-Switch pausieren für 3 Tage“. Braucht ein Mail-Konto und die SMS-Anbindung.
- **Hacker-Terminal:** Befehle tippen oder sprechen (`hilfe`, `status`, `lockdown`, `ghost an`, `log` …), alles andere geht an Jarvis.
  Darunter läuft live mit, welche Werkzeuge Jarvis gerade auf allen Geräten benutzt.
  Netz-Befehle: `radar [scan]`, `sperren <ip>`, `koeder an|aus`, `signale`, `feed`, `leck`.

Netz (Reiter Netz-Radar, Decoy, Signale, Feed, Datenleck). Gesucht wird über einen PC oder Jarvis-Knoten im Heimnetz:

- **Netz-Radar:** „Scanne mein Netz“, „Welche Geräte sind im Netz?“. Findet alle Geräte (ARP, offene Ports, Namen, Hersteller).
  Beim ersten Scan gilt alles als vertraut, danach ist jedes neue Gerät fremd (rot) und Jarvis schickt einen Push. Sucht alle 30 Minuten selbst.
- **Sperren:** „Sperre das Gerät 192.168.178.40“ (mit Rückfrage). Über die FRITZ!Box-Integration in Home Assistant (Schalter
  „Internetzugang“) oder einen FRITZ!Box-Benutzer im Reiter Netz-Radar (TR-064). Router und eigener PC werden nie gesperrt.
- **Decoy-Netz:** „Köder an“. Der PC stellt falsche Dienste auf (Standard Ports 2323 Telnet, 2222 SSH, 8081 Router-Login).
  Fasst jemand sie an: Alarm-Push mit Knopf „Gerät sperren“. Eingetippte Passwörter werden nur gekürzt gespeichert.
- **Signal-Scanner:** „Scanne die Signale“. WLAN-Netze und Bluetooth-Geräte in der Nähe, warnt vor offenen WLANs und
  Trackern (AirTag, SmartTag, Tile), besonders wenn einer länger mitkommt.
- **Bedrohungs-Feed:** „Prüfe auf Sicherheitslücken“, täglich von selbst. Offene Updates in Home Assistant, ESP-Firmware,
  Windows Updates und aktiv ausgenutzte Lücken (CISA-Liste) zu deinen Geräten. „Behebe alle Updates“ oder einzeln im Feed.
- **Datenleck-Check:** „Prüfe meine E-Mails auf Datenlecks“, wöchentlich von selbst. Adressen aus den Mail-Konten plus eigene.
  Quelle XposedOrNot, mit eigenem Have-I-Been-Pwned-Schlüssel genauer. „Hilf mir beim Passwort-Wechsel“ legt Aufgaben an.
  Passwort prüfen: nur 5 Zeichen eines Fingerabdrucks gehen raus.

Lage (Reiter Briefing, Krypto, Biosignal, Acumen, Zwilling, Tresor):

- **Einsatz-Briefing:** „Einsatz-Briefing“ oder „Wie ist die Lage?“: Lockdown, Türen/Fenster, Netz, Köder, Lücken, Lecks,
  Dead-Man, Krypto, Biosignal, Wetter und eine Empfehlung. Wichtiges davon steht auch im normalen Morgen-Briefing.
- **Krypto-Wächter:** „Ich habe 0,05 Bitcoin“, „Wie steht mein Krypto-Portfolio?“, „Wie steht Ethereum?“. Kurse von CoinGecko,
  Push bei starken Ausschlägen (Standard 8 % in 24 h) und bei Preis-Alarmen. Öffentliche BTC-Adresse eintragen = Bestand wird gelesen.
  Betrugs-Prüfung: „Ist dieser Link Betrug: …“ (gefälschte Börsen-Seiten, Seed-Phrase-Fragen, Verdoppeln-Maschen, eigene Sperrliste).
- **Biosignal:** Puls, Stress und HRV von der Uhr über Home Assistant (Sensoren sucht Jarvis selbst), Ruhepuls wird gelernt.
  „Wie gestresst bin ich?“. Optional: bei Stress Licht warm dimmen + Push. Kein Medizingerät.
- **Acumen-Modus:** „Acumen-Modus“ öffnet die Kamera. Jarvis rahmt Dinge ein und legt Infos aus Home Assistant (mit Schalter)
  und Netz-Radar dazu. Personen werden nie erkannt oder benannt. Im Ghost-Modus aus.
- **Digitaler Zwilling:** Grundriss aus der HA-Integration NeonPlan 3D (Änderungen im Editor kommen von selbst), 3D/2D,
  Licht, Fenster und Türen live, Punkte antippen schaltet. „Wo brennt noch Licht?“.
- **Tresor:** Dateien AES-256 verschlüsselt auf dem Server, Schlüssel nur aus dem Tresor-Code (wird nicht gespeichert, Code vergessen
  = Dateien weg). „Tresor auf“, dann Code sagen, „Tresor zu“. Schließt nach der gewählten Zeit von selbst.

## Sicherheit

- Nach außen ist nur das HUD erreichbar, immer per HTTPS. Ollama, Piper und OpenJarvis lauschen nur auf `127.0.0.1`.
- HUD-Passwort mit mindestens 12 Zeichen. Nach 10 Fehlversuchen wird die Adresse 15 Minuten gesperrt (auch auf der Anmeldeseite).
- Angemeldete Geräte bekommen ein Cookie (HttpOnly, nur HTTPS). Neues HUD-Passwort oder Löschen von `jarvis/data/session.key` meldet alle ab.
- Der OpenJarvis-API-Schlüssel wird beim Installieren erzeugt (`jarvis/data/api.key`) und verlässt den Server nie.
- Der PC prüft das Server-Zertifikat gegen die gepinnte Datei `jarvis-server.pem` (optional mit echtem Zertifikat: normale Prüfung).
- Ein optionaler `DUCKDNS_TOKEN` steht nur in `jarvis/data/settings.env` auf dem Server, nie im Repo.
- Dieses Repo ist öffentlich: keine Schlüssel, Passwörter oder Datenbanken einchecken.
- Versteckte Anweisungen: Inhalte aus Webseiten, Mails, Dateien und Werkzeug-Ergebnissen sind für Jarvis nur Daten. `claude_auftrag` und `jarvis_anpassen` (Art `js` oder `code`) fragen vorher mit Ja/Nein. Claude-Aufträge legen nie ein fremdes git-Remote an und pushen nur an `origin`.
- Claude-Code-Sitzungen im Repo: `.claude/hooks/git-schutz.sh` sperrt `git remote add/set-url` und jeden Push an ein anderes Ziel als `origin`. Das Plugin `context-mode` ist auf eine feste Version (Commit) festgelegt.

## Sicherheitstests (Strix)

Jarvis prüft **eigene** Apps und Repos auf Sicherheitslücken mit dem offenen KI-Pentest-Agenten [Strix](https://github.com/usestrix/strix) (Apache-2.0). Fenster „Sicherheitstests“ (Kachel `sx`, Symbol Schild) oder per Sprache.

- **Ziel:** ein GitHub-Link/Ordner (Code) oder eine `https`-Adresse (Web/API). Nur eigene Ziele – vor dem Start bestätigst du „Das gehört mir“ (Strix greift das Ziel aktiv an). Ziele lassen sich merken.
- **Ablauf:** Der Test läuft im Hintergrund als Gedanke weiter, auch wenn du das Fenster schließt. Am Ende stehen die Funde mit **Schwere** (Kritisch … Hinweis), **Ort**, **Proof-of-Concept** und Empfehlung; eine Zusammenfassung geht ins Gehirn.
- **Behebungs-Prompt:** Aus den Funden erzeugt Jarvis auf Knopfdruck (oder „Mach mir einen Behebungs-Prompt“) einen fertigen Prompt, den du an Claude oder die Jarvis-Werkstatt gibst, um die Lücken zu schließen (Download als `.md`).
- **Echt vs. Demo:** Echte Tests brauchen **Docker** auf dem Server und einen **KI-Schlüssel** (Einstellungen → Verbindungen; Claude zuerst). Fehlt etwas, läuft ein **Demo-Test** mit Beispiel-Funden. Standard: automatisch (echt wenn möglich, sonst Demo); umstellbar in den Einstellungen des Fensters.
- **„Docker läuft und ist erreichbar“ ist rot:** Sicherheitstests → Einstellungen → **Beheben** (oder „Richte Docker für die Sicherheitstests ein“). Jarvis richtet es über seinen Server-Zugang ein und fragt sonst einmal nach dem root-Passwort (wird nicht gespeichert). Von Hand als root: `curl -fsSL https://raw.githubusercontent.com/Kirakodo/Jarvis_AMP/main/server/strix/strix-setup.sh | bash`, wieder entfernen mit `| bash -s -- entfernen`. Jarvis muss dabei laufen.
- **Sicherheit:** Jarvis bekommt den Docker-Socket **nicht**, denn der wäre root auf dem Server. Der Umschalter `jarvis-strix-ctl` (root, systemd) nimmt nur Aufträge aus `data/ctl/strix` an (Status, Test, Stopp, Strix aktualisieren) und startet Strix im eigenen Container. Pfade auf dem Server lehnt er als Ziel ab; ein Code-Ordner wird als Kopie übergeben. Meldet sich Jarvis 10 Minuten nicht, endet der Test.
- **Ablage:** `jarvis/data/strix/<id>/` (Lauf, Ausgabe, Ergebnisse). Werkzeuge: Gruppe „Sicherheitstests“ (`sicherheitstest`, `sicherheitsfunde`, `sicherheit_beheben`, `sicherheit_docker_einrichten`, `sicherheitstests_zeigen`).
- **Per Sprache:** „Teste github.com/mein/projekt auf Sicherheitslücken, ist meins“, „Welche Funde hatte der letzte Test?“, „Mach mir einen Behebungs-Prompt daraus“, „Öffne die Sicherheitstests“.

## Discord-Bots (Musik + Fragen)

Mehrere eigene Discord-Bots, die in Jarvis laufen (discord.py, Sprach-Verschlüsselung DAVE). Fenster „Discord-Bots“ (Werkzeuge, Kachel `dcb`) oder per Sprache.

- **Anlegen:** Discord erlaubt kein automatisches Anlegen. Im Fenster stehen 5 Schritte (Developer Portal → New Application → Bot → Reset Token → Message Content Intent), Token einfügen, fertig. „Auf meinen Discord schicken“ öffnet den Einladungs-Link.
- **Musik:** `/play`, `!play`, „@Bot spiel …“ oder Jarvis per Sprache („Spiel Get Lucky im Discord“). YouTube, SoundCloud, Radio-Links. Spotify (Link, Playlist, Lieblingssongs, „was gerade läuft“) wird über die Spotify-Verbindung aufgelöst und über YouTube abgespielt (Spotify selbst lässt sich nicht streamen). „Übernimm Spotify im Discord“ pausiert Spotify und spielt dort weiter.
- **Fragen:** @Erwähnung, `/frage` oder Frage-Kanäle. Nur KI ohne Zugriff auf Jarvis-Daten; der gekoppelte Besitzer (`/koppeln CODE`) und Gruppen mit „Jarvis-Aktionen“ bekommen den vollen Jarvis. „Jarvis in diesem Bot“ aus = nur Musik.
- **Gruppen & Rechte** je Bot wie im devsven-Dashboard: Musik (Nutzen/Steuern), Fragen, Jarvis-Aktionen, Discord verwalten (Rollen, Aufräumen). Zuordnung über Discord-Rolle, Nutzer-ID oder verknüpftes devsven-Konto (`/verknuepfen CODE`), Rolle automatisch geben möglich.
- **devsven.de:** Seite Inhalte → Discord-Bots (`discord_jarvis.php`, gleicher Schlüssel wie die App-Überwachung). Bots anlegen/einstellen/löschen, Abspielen, Nachrichten; Jarvis gleicht alle 10 s ab. Token gehen nie an devsven zurück.
- **Installation:** `discord.py[voice]`, `davey`, `PyNaCl` (install.sh, sonst lädt Jarvis sie beim ersten Start nach). Nur auf dem Server, nicht auf PCs.

### Eigener Botserver (Bots laufen ohne Jarvis)

Die Bots können auf einer eigenen AMP-Instanz laufen ([Devsven_DiscordBot_AMP](https://github.com/Kirakodo/Devsven_DiscordBot_AMP)). Dann bleiben sie an, auch wenn Jarvis aus ist. Fenster, Sprache und devsven.de funktionieren wie vorher.

1. AMP-Instanz „Devsven Botserver“ anlegen (Anleitung im README des Repos), starten, in der Konsole `schluessel` eingeben.
2. In Jarvis: Discord-Bots → Reiter **Botserver** → Adresse (`https://IP:8790`) und Schlüssel eintragen → **Verbinden**.
3. **Umziehen**: Jarvis schickt Bots, Tokens, Spotify, devsven-Zugang und KI-Einstellungen hinüber und stoppt die Bots bei sich.
- Ab dann leitet Jarvis Fenster, Werkzeuge und Sprache an den Botserver weiter. Der Botserver gleicht devsven.de selbst ab.
- **Jarvis aus:** Musik, Automatik und devsven laufen weiter. Fragen beantwortet der Botserver mit eigener KI (aus Jarvis übernommen). Pushes und Gelerntes kommen nach, sobald Jarvis wieder da ist.
- **Zurückholen:** Reiter Botserver → „Zurückholen“ (oder „Hol die Discord-Bots zurück in Jarvis“).
- **Sprache:** „Lagere die Discord-Bots auf den Botserver aus“, „Wie geht es dem Botserver?“, „Zeig den Botserver“.

## Standort simulieren (Orte und Routen)

Jedes Gerät mit Jarvis (PC, Handy-App) kann einen vorgegebenen Standort haben. Jarvis nimmt ihn dann als GPS: Wetter, Radar, Warnungen, Weltblick, „Wo bin ich?“ usw. Fenster „Standort simulieren“ (Werkzeuge) oder per Sprache.

- **Ort:** Adresse/Stadt suchen, auf die Karte tippen, gespeicherten Ort wählen oder „52.52, 13.40“. „Hierhin setzen“.
- **Route ablaufen:** Route wählen, Tempo (Spazieren 4, Gehen 5, Joggen 10, Rad 18, Auto 50 km/h oder eigenes), einmal / im Kreis / hin und zurück. Pause, Weiter, Tempo ändern, Aus. Die Route läuft weiter, auch wenn das Fenster zu ist.
- **Routen anlegen:** Punkte auf der Karte antippen oder suchen und anhängen, „Weg berechnen“ folgt echten Fuß-, Rad- oder Autowegen (OpenStreetMap). GPX einlesen und herunterladen.
- **Aufzeichnen:** Unter „Aufzeichnen“ eine Strecke selbst laufen (echtes GPS, Jarvis offen lassen) und als Route speichern.
- **Anderes Gerät:** Oben im Fenster das Gerät wählen, z. B. vom PC aus das Handy setzen.
- **Auch für andere Apps (Android):** Einmal Entwickleroptionen an (7× auf Buildnummer), dort „App für simulierte Standorte“ → Jarvis, dann im Fenster den Haken setzen. Ohne Haken gilt der Standort nur in Jarvis.
- **Sprache:** „Setz mich nach Paris“, „Simuliere meinen Standort in Hamburg auf dem Handy“, „Starte die Route Hunderunde mit 6 km/h im Kreis“, „Pausiere die Route“, „Tempo auf joggen“, „Merk dir den Ort Oma: Hauptstraße 5, Kiel“, „Leg eine Route Bäcker an von Zuhause über Park nach Bäckerei“, „Wo bin ich?“, „Standort-Simulation aus“.
- Gespeicherte Orte und Routen kommen ins Gedächtnis. Im Ghost-Modus gibt Jarvis auch den simulierten Standort nicht weiter.
### Discord-Automatik

Fenster „Discord-Bots“ → Reiter **Automatik** und **Protokoll**, auf devsven.de dieselben Karten. Alles auch per Sprache ohne Fenster.

- **Bereiche (je Bot an/aus + einstellen):** Willkommen/Abschied, Auto-Rolle, Server-Protokoll (Kanal + Jarvis + devsven.de), Moderation (/timeout /warn /kick /ban, Verwarn-Stufen), Ankündigungen (Blog, GitHub-Releases, App-Alarme), geplante Nachrichten (auch Cron, DM-Erinnerung, Musik ab Uhrzeit), Events mit Erinnerung und Wiederholung, Umfragen mit Ergebnis, Zähler-Kanäle, Musik Auto-Join, Join to create, Tickets (Transkript, Bewertung, Fehlermeldungen von devsven.de), Rollen-Sync devsven ↔ Discord, Erfolge, /jarvis (nur Besitzer), Level & XP, Frage des Tages, Starboard.
- **Einmal-Aktionen:** Rollen-Knöpfe, Ticket-Knopf, Umfrage, Event, AutoMod-Regel (+ Ausnahmen), geplante Nachricht, Gewinnspiel, Moderieren, temporäre Rolle.
- **Rollen-Sync:** Zuordnung „devsven-Gruppe = Discord-Rolle“ je Bot (z. B. beim Systembot), „Jetzt synchronisieren“ oder „Synchronisiere die Gruppen und Rollen mit dem Systembot“. Nur verknüpfte Konten, nur Rollen aus der Zuordnung.
- **Regeln für Jarvis:** vor jeder Änderung, Kick/Bann oder Nachricht an viele fragt Jarvis mit Ja/Nein, nennt Bot, Server und Kanal. Was es noch nicht gibt: „Kann ich noch nicht“ + Liste „Discord-Wünsche“.
- **Voraussetzungen:** im Developer Portal **Server Members Intent** einschalten (Willkommen, Auto-Rolle, Protokoll, Rollen-Sync) und den Bot mit dem neuen Einladungs-Link neu einladen (Rechte für Timeout, Kick, Bann, Events, AutoMod). Fehlt etwas, zeigt die Automatik einen Hinweis mit Knopf zum Beheben.
- **Test:** `python tests/discord_auto_test.py`.

### Eigene Discord-Automatisierungen (wie Alexa)

Reiter **Automatik** → Karte **Eigene Automatisierungen** (auch auf devsven.de): **Wenn** (Auslöser) … **und** (Bedingungen, optional) … **dann** (Aktionen nacheinander).

- **Auslöser:** jemand schreibt (enthält/beginnt/genau/Regex/jede), Befehl `!wort`, Beitritt, Austritt, Reaktion (auch „wieder weg“), Rolle bekommen/verlieren, Sprachkanal rein/raus, Uhrzeit (mit Tagen), Boost, Ticket auf/zu, Knopf, **ein eigener Satz zu Jarvis** („Discord Feierabend“ → läuft ohne Rückfrage).
- **Bedingungen:** Kanal / nicht Kanal, Rolle / nicht Rolle, Uhrzeit von–bis, Tage, mit devsven.de verknüpft, Konto jünger als, Zufall %.
- **Aktionen:** antworten, Nachricht in Kanal, DM, KI antwortet, Emoji, Rolle geben (auch befristet) / nehmen, Thread, löschen, Timeout, Ticket öffnen, Team rufen, Musik, Spitzname, Push an mich, Protokoll, warten. Platzhalter `{name}`, `{erwaehnung}`, `{server}`, `{kanal}`, `{text}` …
- **Vorlagen** im Fenster, **Testen** (▶), Zähler je Regel, Abklingzeit je Person. Sprache: „Wenn jemand im Discord ‚Preis‘ schreibt, antworte ‚Siehe devsven.de‘“, „Zeig meine Discord-Automatisierungen“, „Führe die Discord-Automatisierung Abend aus“.
- **Support (Text):** FAQ-Auto-Antworten, Support-Kanäle (eigener Thread je Frage, KI mit eurem Wissen, Knöpfe „Gelöst“/„Mensch bitte“, Bewertung, Dringend-Wörter, Team-Erinnerung bei unbeantworteten Fragen), Öffnungszeiten, Sticky-Nachrichten. „Offene Support-Fragen“ per Sprache.
- **Allgemein:** Regeln akzeptieren (Knopf → Rolle), Willkommens-DM, Geburtstage (`/geburtstag TT.MM`), Boost-Danke, Auto-Reaktion, Nur-Medien-Kanäle, Auto-Löschen nach X Std., Inaktiv-Rolle.
- Text-Automatik braucht den **Message Content Intent**. Neue Rechte (Threads, Nachrichten verwalten, Reaktionen): Bot mit dem Einladungs-Link neu einladen.
- **Test:** `python tests/discord_regeln_test.py`.

## Visi: Jarvis als Gesicht statt Kreis

Jarvis kann statt des Kreises eine Figur mit Gesicht zeigen ([visi](https://github.com/joshkim456/visi), MIT, fest eingebaut, braucht kein Internet).

1. **Designer** öffnen → Reiter **Visi** (oder Menü **Visi (Gesicht)**).
2. Bei **Kreis wird zu Visi** wählen: *Auf allen Geräten* oder *Nur auf ausgewählten Geräten* (dann auf jedem Gerät „Auf diesem Gerät“ einschalten).
3. Aussehen einstellen: Figur, Kopf, Körper, Stacheln, Größe, Farben (Tönung, Farben drehen, eigene Farben je Gefühl). Die Vorschau zeigt alles sofort, die Knöpfe darunter probieren Gefühle aus.
4. **Echo Spot:** Knopf „Visi aufs Zifferblatt“ (oder im Fenster Echo Spot → Ansicht → Kreis-Stil „Visi“).
   Unter **Visi (Jarvis als Gesicht)** gibt es mehr Auswahl nur für das Zifferblatt: Platz (Baustein, groß hinter der Uhr, unten, Ecke),
   eigenes Aussehen (Vorlage), Ausschnitt, Deckkraft, Gefühle an/aus, Blick, Visi auch nachts.
5. **Rabbit R1:** Fenster Rabbit R1 → **Ansicht einstellen** / **Tasten belegen**. Alle Einstellungen wie beim Echo Spot, aber getrennt
   (Rad hoch/runter, Seitentaste). Der R1 nimmt seine Ansicht, wenn Jarvis mit `?r1=1` startet (macht das Umflashen von selbst).

Standard-Aussehen ist **Natürlich**: großer Kopf, Schultern, glatt, in den eingestellten Jarvis-Farben (Akzentfarbe).
Der Regler **Gefühlsfarbe** mischt je Gefühl etwas Farbe dazu (0 % = nur Jarvis-Farbe).

Gefühle wählt Visi selbst: aus dem Gespräch (Dank, Fragen, Fehler, Erledigtes …), dem Zustand (Fehler, keine Verbindung), der Tageszeit und einer Laune, die sich langsam verschiebt. Beim Zuhören nickt er, beim Arbeiten wird er zur Kugel, beim Sprechen bewegt er sich mit der Stimme. Mit „Gleiches Gefühl auf allen Geräten“ zeigt der Echo Spot dasselbe Gefühl.

Per Sprache, z. B. „Jarvis, zeig dich überall als Visi“, „Jarvis, werde zur Flamme“, „Jarvis, sei mal begeistert“.

Hinweis: Visi braucht WebGL. Ohne WebGL bleibt auf dem Gerät der Kreis.

## Fehlersuche

Logs liegen in der Instanz unter `jarvis/data/logs/`.

**Stoppen dauert lange:** Seit dem Update vom 07.12. wartet Jarvis beim Stoppen höchstens 8 Sekunden auf Dienste und
offene Verbindungen (z. B. Handy-App) und beendet den Rest dann hart. In der Konsole steht am Ende „Jarvis ist beendet.“

**App meldet „Connection refused“ / „Keine Verbindung“:** Auf dem Port (z. B. 8765) läuft gerade nichts.
1. In AMP nachsehen, ob die Instanz **Running** ist. Wenn nicht: **Start**.
2. Das HUD (App-Zugang) startet direkt nach Ollama, also meist nach unter einer Minute, noch bevor das Modell geladen ist.
3. Stürzt das HUD ab, wird es hart beendet (z. B. Arbeitsspeicher voll) oder hängt es 3 Minuten, startet Jarvis es selbst
   neu. In der Konsole steht dann eine Zeile mit **FEHLER: HUD …** und darunter die letzten Zeilen aus
   `jarvis/data/logs/hud.log`. Ist es wieder da, kommt eine Push-Meldung „wieder erreichbar“ mit der Ausfallzeit.
4. Unter dem Kreis steht jetzt die **Ursache** (z. B. „Jarvis-Server gestoppt oder abgestürzt“, „Server-Rechner antwortet
   nicht“, „Jarvis am PC antwortet nicht“). Antippen zeigt Schritt für Schritt, was zu tun ist, mit Knopf **AMP öffnen**
   und **Neu prüfen**.
5. Während des Selbst-Updates wird der Kreis **lila** („Jarvis aktualisiert sich“, mit dem aktuellen Schritt). Nichts tun,
   danach kommt eine Push-Meldung.
6. Stürzt Ollama, OpenJarvis oder die Stimme ab, startet Jarvis nur diesen Dienst neu (Konsole: **FEHLER: Dienst …**,
   Push „Dienst neu gestartet“). Früher hat ein einzelner Absturz ganz Jarvis beendet.

**AMP meldet „Unable to start server. No specific reason was given“:** Meist fehlt der Ordner `jarvis/app` oder er ist
halb fertig (z. B. Update unterbrochen). Im File Manager `jarvis/` ansehen, dann **Update** und danach **Start**.
Hilft das nicht: die letzten Zeilen der Konsole kopieren.

## HUD-Passwort anzeigen

Auf einem Gerät, auf dem du schon angemeldet bist, z. B. um ein weiteres Gerät einzurichten.

1. Einstellungen → Reiter **Alle Geräte** → **Zugang und HUD-Passwort** → **Anzeigen …**
   (oder sagen: „Zeig mir das HUD-Passwort“).
2. Bestätigen:
   - **Jarvis-App**: PIN, Muster oder Fingerabdruck des Handys.
   - **PC**: Windows Hello (PIN, Gesicht oder Fingerabdruck).
   - **Browser** oder Gerät ohne Sperre: in der Jarvis-App auf einem anderen Gerät in der Meldung
     „Passwort-Anfrage“ auf **Erlauben** tippen (2 Minuten Zeit).
3. Das Passwort erscheint verdeckt: **Anzeigen** oder **Kopieren**. Nach 60 Sekunden ist es wieder weg.

Jede Anzeige steht im Ereignis-Protokoll (AMP-Konsole), die anderen Geräte bekommen eine Meldung. Das Passwort selbst
steht nie im Chat, in Logs oder im Gedächtnis. Höchstens 5 Anfragen je Gerät und Stunde.

## Schnellere Antworten im Chat

- Die KI merkt sich den gleichbleibenden Anfang (Wesen, Regeln, Werkzeuge, Gespräch) und liest nur noch Neues. Uhrzeit, Gedächtnis-Treffer und
  passende Werkzeuge stehen direkt bei deiner Frage.
- Während du tippst oder sprichst, liest der PC das Gespräch schon vor (ist er aus, macht es der Server). Bei Internet-KIs zuerst passiert das nicht.
- Je Frage kommen höchstens sechs wirklich passende Werkzeuge dazu. Bei Aufträgen mit mehreren Schritten bekommt auch das lokale Modell den Plan.
- Nachsehen, wie schnell es war: `/j/cluster` → `chat_zeiten` (Sekunden bis zum ersten Wort, ohne Inhalte).

**Tempo beim Schreiben:**

- **PC mit kleiner Grafikkarte (unter 8 GB):** Qwen 4 lässt 1,4 GB Grafikspeicher frei statt 2 GB. Erst dann passt die schnelle Aufteilung
  zwischen Grafikkarte und Arbeitsspeicher. Gemessen auf einer GTX 980 Ti: 15,1 statt 10,3 Token pro Sekunde beim Schreiben, 204 statt 146 beim
  Lesen. Reicht der Platz nicht, versucht Jarvis 1,2 GB und danach wieder die alte Einstellung. War der Grafikspeicher einmal fast voll, bleibt
  mehr frei.
- **Kleine Grafikkarte, kleines Modell:** Einfache Fragen beantwortet dort Qwen 3.5 (4B), das ganz auf die Karte passt (38 statt 15 Token pro
  Sekunde auf der GTX 980 Ti). Qwen 4 übernimmt bei Programmieren, Texten, Rechnen, Bildern, Aufträgen mit mehreren Schritten, langen Fragen und
  wenn du sagst, dass etwas nicht stimmt. Der Wechsel dauert 4 bis 15 Sekunden, danach bleibt Qwen 4 etwa 5 Minuten zuständig. Jarvis lädt das
  kleine Modell (2,7 GB) von selbst nach. Umschalten: Fenster **Cluster** → „Immer Qwen 4 nehmen“.
- **Server:** Jarvis misst jedes lokale Modell einmal in Ruhe mit verschieden vielen CPU-Kernen und nimmt die schnellste Einstellung, wenn sie
  mindestens 10 % bringt. Zwei Kerne bleiben immer frei. Fragst du währenddessen etwas, bricht die Messung ab. Die Werte stehen in der
  Server-Konsole („[KI] … Kerne“) und unter `tuning` in `/j/cluster`. Ausschalten: `JARVIS_KI_TUNING=0`.
