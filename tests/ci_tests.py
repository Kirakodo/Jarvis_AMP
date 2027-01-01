"""Alle CI-Tests des PC-Clients an einer Stelle, aufteilbar auf mehrere Runner (Teile).

Warum: nacheinander brauchte Windows ~35 Min. (jeder Test ~30-60 s, vor allem der Start von hud_server.py).
Aufgeteilt auf mehrere Runner läuft alles gleichzeitig: jeder Teil braucht nur wenige Minuten.

Tempo (28.12.2026, Ziel: höchstens 15 Min. je Lauf):
- hud_server.py wird je Runner nur einmal übersetzt (tests/ci_schnell/sitecustomize.py), vorher bei jedem Test neu.
- Es laufen nur Tests, die zu den geänderten Dateien gehören (auswahl()), auf so vielen Runnern wie nötig (--plan).
- Dauer je Test: gemessene Werte in tests/ci_zeiten.json, sonst s=. Auffrischen: Logs der Teile (gh api …/jobs/ID/logs)
  in einen Ordner legen, dann python tests/ci_tests.py --zeiten-aus ORDNER

Aufruf:
  python tests/ci_tests.py --teil 1 --von 10     # Teil 1 von 10 (so in .github/workflows/pc-client.yml)
  python tests/ci_tests.py --plan dateien.txt    # geänderte Dateien -> welche Tests, wie viele Runner (für GitHub)
  python tests/ci_tests.py                       # alles nacheinander (lokal)
  python tests/ci_tests.py --liste --teil 2 --von 10   # nur zeigen, was Teil 2 machen würde

Neuer Test: unten in TESTS eintragen (Name, Befehle, ungefähre Windows-Sekunden, optional nur Linux/Windows).
Die Sekunden dienen nur dazu, die Teile gleich lang zu machen (fehlen sie, gelten 40 s).
Fallen in einem Teil höchstens 2 Tests durch, laufen genau diese am Ende einmal neu (Zeitmessungen wackeln auf
langsamen Runnern). Klappt es dann, ist der Teil grün, der Test steht aber als "WACKELIG" mit Warnung im Ergebnis.
Zusätzliche pip-Pakete gehören in tests/ci-requirements.txt (wird einmal je Runner installiert und gecacht).
"""
from __future__ import annotations

import argparse
import json
import math
import os
import platform
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PY = sys.executable
WIN = platform.system() == "Windows"

# (Name, [Befehle], Windows-Sekunden, Bedingung). Bedingung: None = überall, "linux", "windows".
# Ein Befehl ist eine Liste; "py" wird durch den laufenden Python ersetzt.
# Optional: optional=True heißt "nur wenn die Datei schon existiert" (für Tests aus noch offenen PRs).
TESTS: list[dict] = [
    dict(name="HUD startet im PC-Betrieb und im Server-Betrieb", cmd=[["py", "tests/hud_start_test.py", "beide"]], s=63),
    dict(name="Umzug auf einen anderen Server (Daten, Abbruch, Weiterleitung, Tunnel, Rechenhelfer)", on="linux", cmd=[["py", "tests/umzug_test.py"]], s=60),
    dict(name="Auto-Update mit Rollback (kaputtes und gutes Update)", cmd=[["py", "tests/update_rollback_test.py"]], s=114),
    dict(name="Changelog „Was ist neu“ (Versionen, neu seit, Sprache)", cmd=[["py", "tests/changelog_test.py"]], s=73),
    dict(name="Rechtstexte direkt in Jarvis (HUD + App-Einrichtung)", cmd=[["py", "tests/recht_test.py"]], s=2),
    dict(name="Updates je Gerät getrennt (Server/PC/Knoten nur bei eigenen Dateien, sonst nur Nummer)", cmd=[["py", "tests/update_teile_test.py"]], s=52),
    dict(name="Versionsnummern (X.Y.N statt Commit-Kürzel)", cmd=[["py", "tests/versionen_test.py"]], s=55, optional=True),
    dict(name="Gerätediagnose (Scan, Risiko-Hinweise, Papierkorb)", cmd=[["py", "tests/diag_test.py"]], s=29),
    dict(name="Gerätediagnose als Gedanke (Fenster zu, läuft weiter)", cmd=[["py", "tests/diag_gedanke_test.py"]], s=82),
    dict(name="Gerätediagnose: Windows-Start (UEFI-Startmenü) + Taskleiste/Desktop-Symbole", cmd=[["py", "tests/diag_start_test.py"]], s=9),
    dict(name="Gerätediagnose: angeschlossene Geräte untersuchen (USB, Bluetooth, Drucker, Audio, Kamera …)", cmd=[["py", "tests/diag_geraete_test.py"]], s=6),
    dict(name="Gerätediagnose: Fehlerprotokolle mit echten Behebungen je Fehlerart (DCOM, .NET, Dienste, Secure Boot, HAXM)", cmd=[["py", "tests/diag_ev_test.py"]], s=5),
    dict(name="Gerätediagnose: Admin-Helfer antwortet nicht (Uhrzeit abgleichen hängt), Abbrechen", cmd=[["py", "tests/diag_haenger_test.py"]], s=40),
    dict(name="Gerätediagnose: Bluescreens erklären + nach Bluescreen weitermachen (Speichertest)", cmd=[["py", "tests/diag_bsod_test.py"]], s=5),
    dict(name="Gerätediagnose: Was bremst das Gerät (Grafikkarte, Speicherlecks, Drosselung, KI-Reste)", cmd=[["py", "tests/diag_bremsen_test.py"]], s=30),
    dict(name="Diagnose auf jedem Jarvis-Gerät: Spot/R1/Handy per USB prüfen, fernsteuern, WLAN/Server vom PC", cmd=[["py", "tests/diag_usb_test.py"]], s=67),
    dict(name="Diagnose: Beheben auf jedem Gerät (Lösung je Punkt, Echo/R1 über USB, Home Assistant, geschützte Dienste)", cmd=[["py", "tests/diag_beheben_test.py"]], s=64),
    dict(name="Claude-Kosten (nachgebaute Admin-API)", cmd=[["py", "tests/claude_kosten_test.py"]], s=72),
    dict(name="Claude-Aufträge (nachgebaute Managed-Agents-API)", cmd=[["py", "tests/claude_auftraege_test.py"]], s=70),
    dict(name="Sprachausgabe (Aussprache Zahlen/Versionen/Datum, zentrale Stimme, Telefon)", cmd=[["py", "tests/sprache_test.py"]], s=63),
    dict(name="Wer programmiert: Jarvis-Code-KI statt Claude (Auftrag, Pull Request, Merge nach grünen Prüfungen)", cmd=[["py", "tests/code_wer_test.py"]], s=63),
    dict(name="Unterhaltungen auf allen Geräten gleich (zentrale Liste, Löschen, Echtzeit-Ereignis)", cmd=[["py", "tests/unterhaltungen_sync_test.py"]], s=65),
    dict(name="Stimme „Irisch, warm“ (ElevenLabs/Microsoft/Piper-Ersatz, Sprachbefehl)", cmd=[["py", "tests/stimme_irisch_test.py"]], s=65),
    dict(name="Avatar-Modus (nur mit Zustimmung, KI-Markierung, Widerruf)", cmd=[["py", "tests/avatar_test.py"]], s=55),
    dict(name="Stimme lernen + OmniVoice (Zustimmung, fremde Stimmen raus, KI-Markierung, Widerruf, Stimmdesign)", cmd=[["py", "tests/stimme_lernen_test.py"]], s=68),
    dict(name="Deepfake-Prüfer + natürlicher Avatar (Metadaten, Ton, Bericht, Sprache)", cmd=[["py", "tests/deepfake_test.py"]], s=55),
    dict(name="Holo-Desk (Sprache, Drucken SD/OctoPrint/Klipper, Drucker-Kamera)", cmd=[["py", "tests/holo_test.py"]], s=68),
    dict(name="HUD-Passwort anzeigen (Bestätigung, einmalig, Protokoll, kein Klartext in Logs)", cmd=[["py", "tests/hud_passwort_test.py"]], s=85),
    dict(name="HA-Wissen (Sicherung vor Änderung, entity_id, Rückfragen, Gehirn)", cmd=[["py", "tests/ha_wissen_test.py"]], s=68),
    dict(name="Licht-Regeln (wann Jarvis über HA Licht schaltet: Zeit, Dunkel, Anwesend, Ruhezeit, Quellen, Ausnahmen)", cmd=[["py", "tests/licht_regeln_test.py"]], s=73),
    dict(name="Haus schalten (Licht, Rollläden, Heizung mit Raum, Zeit und Folgesätzen, nie das falsche Gerät)", cmd=[["py", "tests/haus_test.py"]], s=25),
    dict(name="Status-Lampe (HA-Lampe je Auslöser: Muster, Farben, Anzahl, Anrufe Handy/Jarvis, Meldungen, Wichtigkeit)", cmd=[["py", "tests/statuslampe_test.py"]], s=60),
    dict(name="Cyber-Protokoll (Lockdown, stiller Alarm, Wache, Ghost, Stimm-Schlüssel, Dead-Man, Terminal)", cmd=[["py", "tests/cyber_test.py"]], s=76),
    dict(name="Cyber-Protokoll Netz (Radar, Sperren, Decoy, Signale, Bedrohungs-Feed, Datenleck)", cmd=[["py", "tests/cyber_netz_test.py"]], s=107),
    dict(name="Cyber-Protokoll Lage (Krypto, Biosignal, Acumen, Zwilling, Tresor, Einsatz-Briefing)", cmd=[["py", "tests/cyber_lage_test.py"]], s=58),
    dict(name="Wahrheit und Regeln (Anweisungen erzwungen, richtige KI, „läuft/erledigt“ nur mit Beleg, alle Eingabewege)", cmd=[["py", "tests/wahrheit_test.py"]], s=96),
    dict(name="Regeln im Gehirn (alle Quellen, schalten, Gehirn-Knoten, Sprache, Gedanken in der Gruppe)", cmd=[["py", "tests/regeln_test.py"]], s=60),
    dict(name="Schneller antworten (fester Anfang der Anfrage, Wechselndes bei der Frage, Vorlesen beim Tippen und Sprechen)", cmd=[["py", "tests/chat_tempo_test.py"], ["node", "tests/chat_tempo_hud_test.js"]], s=25),
    dict(name="Modelle am Server stellen sich selbst auf das beste Tempo ein (CPU-Kerne je Modell messen)", cmd=[["py", "tests/ki_tuning_test.py"]], s=15),
    dict(name="Gespräche zum Ziel führen (KI-Ausfall, „Versuche neu“, Neustart, Bitte von selbst nachholen, Ergebnis als Datei oder Link)", cmd=[["py", "tests/zum_ziel_test.py"], ["node", "tests/zum_ziel_hud_test.js"]], s=70),
    dict(name="Kein Englisch mitten in deutschen Antworten (alle Wege, Titel und Code bleiben)", cmd=[["py", "tests/sprache_test.py"]], s=40),
    dict(name="Nachrichten schreiben (Rückmeldungen, Aussagen gelten, Fragen, Gestrichenes bleibt draußen, alle Bilder)", cmd=[["py", "tests/texte_test.py"]], s=70),
    dict(name="Links immer selbst lesen (JavaScript-Seiten im Browser, jede Formulierung, Ersatzsuche, Heimnetz gesperrt)", cmd=[["py", "tests/link_lesen_test.py"], ["node", "tests/fragebogen_test.js"]], s=75),
    dict(name="Ehrlich programmieren und antworten (Stand ohne KI, Liefertermine, Aussetzer des lokalen Modells, Vorschau, nichts geht verloren)", cmd=[["py", "tests/ehrlich_test.py"], ["node", "tests/ehrlich_hud_test.js"]], s=35),
    dict(name="Agenten-Kern (Planen, Selbstprüfung, Erfahrungen, Abläufe, Ziele, Sprache)", cmd=[["py", "tests/agent_kern_test.py"]], s=69),
    dict(name="Meeting-Modus (Themen, Info-Karten)", cmd=[["py", "tests/meeting_test.py"]], s=49),
    dict(name="Bild-, Video- und Datei-Analyse schneller (verkleinern, KI-Reihenfolge, sofort fertig)", cmd=[["py", "tests/bild_tempo_test.py"]], s=67),
    dict(name="Aufnahmen lesen mit neuestem PyAV (Spracherkennung brach mit HTTP 500 ab)", cmd=[["py", "tests/ton_test.py"]], s=15),
    dict(name="Mikrofon-Empfindlichkeit (leise Sprache, Vortrag)", cmd=[["py", "tests/mikrofon_test.py"], ["node", "tests/stille_test.js"]], s=49),
    dict(name="Tasten am PC (Stream Deck: nur dieser PC, keine Webseiten, HUD führt aus)", cmd=[["py", "tests/taste_test.py"]], s=48),
    dict(name="Stream-Deck-Plugin: echter Stand auf den Tasten, schalten, Paket, Audio-Helfer", cmd=[["py", "tests/streamdeck_plugin_test.py"]], s=60),
    dict(name="Stumm / nicht mehr zuhören (Sprachbefehle, Knöpfe)", cmd=[["py", "tests/stumm_test.py"]], s=48),
    dict(name="Gesicht & Mimik (Lippenlesen, Puls, Stress-Hinweis, versteckte Dinge, Stift-Spur)", cmd=[["py", "tests/mimik_test.py"]], s=69),
    dict(name="Husten, Niesen, Klopfen wecken Jarvis nicht (erfundenes „Hallo Jarvis“)", cmd=[["py", "tests/husten_test.py"]], s=48),
    dict(name="Live-Übersetzer (Sprache, Dolmetscher, Echo, Link-Stream, Datei, Export)", cmd=[["py", "tests/uebersetzer_test.py"]], s=64),
    dict(name="Sicherheitstests (Strix: Funde parsen, Behebungs-Prompt, Demo, Erlaubnis, Sprache)", cmd=[["py", "tests/strix_test.py"]], s=56),
    dict(name="Discord-Bots (Musik, Spotify, Fragen, Rechte-Gruppen, devsven-Abgleich, Sprache)", cmd=[["py", "tests/discord_test.py"]], s=66),
    dict(name="Discord: Ja/Nein-Rückfrage nur von der Person, die sie ausgelöst hat", cmd=[["py", "tests/discord_rueckfrage_test.py"]], s=69),
    dict(name="Discord-Musik: Ton-Wächter (kein Ton -> Grund, Ersatzweg, Recht Sprechen)", cmd=[["py", "tests/discord_ton_test.py"]], s=111, optional=True),
    dict(name="Discord-Musik: YouTube ausfallsicher (Cookies, Abgleich, Heimweg über Home Assistant)", cmd=[["py", "tests/youtube_zugang_test.py"]], s=40, optional=True),
    dict(name="Discord-Musik: YouTube-Suche ohne 403-Schleife (Ergebnis-Seite, yt-dlp aktuell)", cmd=[["py", "tests/youtube_suche_test.py"]], s=69),
    dict(name="Discord-Steuerung schnell (Befehle nebenher, nächster Titel vorab)", cmd=[["py", "tests/befehle_tempo_test.py"]], s=60),
    dict(name="Discord-Ton: davey passt zu discord.py (DAVE bereit, sonst kein Ton)", cmd=[["py", "tests/dave_test.py"]], s=48),
    dict(name="AMP-Stop hängt nie (Token-Helfer, Kill von außen)", cmd=[["py", "tests/stop_absicherung_test.py"]], s=2),
    dict(name="AMP-Konsole gut lesbar (Tafeln, Bereiche, AMP-Muster passen weiter, uv ohne Paketlisten)", cmd=[["py", "tests/konsole_test.py"]], s=63),
    dict(name="HUD-Wächter (Absturz/Kill/Hängen melden + neu starten, App-Zugang bleibt)", on="linux",
         cmd=[["bash", "tests/hud_waechter_test.sh"]], s=40),
    dict(name="Server-Ausfall: Dienste neu starten statt Jarvis zu beenden, Update-Anzeige, Ursache im HUD", on="linux",
         cmd=[["bash", "tests/server_ausfall_test.sh"]], s=30),
    dict(name="Visi: Gesicht statt Kreis (eingebaut, Einstellungen, Gefühle an alle Geräte, Sprache, Echo Spot)", cmd=[["py", "tests/visi_test.py"]], s=65),
    dict(name="Jarvis-Kreis-Stil je Gerät (Auge, Glut-Kugel, Gyroskop, Designer, Sprache)", cmd=[["py", "tests/kern_test.py"]], s=66),
    dict(name="Designer: PC und Handy getrennt, Echo Spot / R1 im Designer (Server, Sprache, HUD)", cmd=[["py", "tests/design_test.py"]], s=66),
    dict(name="Minecraft-Netzwerk auf AMP (verwalten, anlegen, reparieren, Sperre für alles andere, Attrappe)", cmd=[["py", "tests/mc_netzwerk_test.py"]], s=122),
    dict(name="Neuer Minecraft-Server: Zugriff für devsven.de von selbst (Attrappe)", cmd=[["py", "tests/mc_zugriff_test.py"]], s=63),
    dict(name="Minecraft-Spieler (kicken, bannen, entbannen, Whitelist, Rückfragen, nur Inhaber, keine IPs, Attrappe)", cmd=[["py", "tests/mc_spieler_test.py"]], s=82),
    dict(name="AMP-Stopp über das Panel, wenn die Instanz die Anmeldung ablehnt (Session.Exists/401)", cmd=[["py", "tests/amp_stop_ersatz_test.py"]], s=52),
    dict(name="Standort im HUD (nur Gemessenes zählt, sonst Nuthetal)", cmd=[["node", "tests/standort_ort_test.js"]], s=2),
    dict(name="Standort simulieren (Orte, Routen, Tempo, Geräte, Sprache)", cmd=[["py", "tests/standort_sim_test.py"]], s=68),
    dict(name="Discord-Automatik (Willkommen, Protokoll, Moderation, Geplant, Level, Hinweise, devsven-Abgleich, Sprache)", cmd=[["py", "tests/discord_auto_test.py"]], s=65),
    dict(name="Discord eigene Automatisierungen (Wenn/Dann, Support, FAQ, Allgemein, Sprache)", cmd=[["py", "tests/discord_regeln_test.py"]], s=54),
    dict(name="Devsven Botserver (Verbinden, Umziehen, Weiterleiten, Brücke, Zurückholen, Sprache)", cmd=[["py", "tests/discord_botserver_test.py"]], s=65),
    dict(name="WLAN-Sensor (RuView)", cmd=[["py", "tests/ruview_test.py"]], s=75),
    dict(name="Daten-Labor (Pandas, Tableau, Gephi)", cmd=[["py", "tests/daten_test.py"]], s=66),
    dict(name="SMS-Anbindung (Satelliten-SMS, Twilio-Attrappe)", cmd=[["py", "tests/sms_test.py"]], s=69),
    dict(name="Telefon (mit Jarvis telefonieren, Jarvis ruft an, Twilio-Brücke)", cmd=[["py", "tests/telefon_test.py"]], s=108),
    dict(name="Regalblick (Produktsuche, Einkaufsliste, Attrappe)", cmd=[["py", "tests/regalblick_test.py"]], s=69),
    dict(name="Einkaufsliste aus Grocy über Home Assistant (Sprache, Werkzeug, Regalblick getrennt, Attrappe)", cmd=[["py", "tests/einkaufsliste_test.py"]], s=69),
    dict(name="Google Tasks direkt und Dazulernen (Unteraufgaben, Umsortieren, Nachlesen, „geht nicht“, Attrappe)", cmd=[["py", "tests/google_tasks_test.py"]], s=69),
    dict(name="Google-Dienste (Kontakte, Routen, Orte, YouTube, Drive, Kostenbremse, Attrappe)", cmd=[["py", "tests/google_dienste_test.py"]], s=69),
    dict(name="Challenges (Ziele, Serien, Joker, Nachtragen, Sprache, Erinnern, Widget)", cmd=[["py", "tests/challenges_test.py"]], s=60),
    dict(name="Google Notizen und Google Tasks über Home Assistant (Sprache, Rückfrage, Einkauf, Abgleich, Attrappe)", cmd=[["py", "tests/google_listen_test.py"]], s=69),
    dict(name="App-Überwachung devsven.de (Apps im Detail, Zugänge, Attrappe)", cmd=[["py", "tests/dsv_test.py"]], s=66),
    dict(name="Alle Zugänge (devsven-Kopie, Dateien einlesen, geheim halten, nur lesen, Attrappe)", cmd=[["py", "tests/zugaenge_test.py"]], s=20),
    dict(name="Zugangsdaten: Punkt je Bereich, gleiche Schlüssel, tägliche Prüfung (Attrappe)", cmd=[["py", "tests/zugaenge_bereiche_test.py"]], s=20),
    dict(name="KI-Schlüssel über devsven.de prüfen und ersetzen (Übernahme, Meldung, Botserver, Attrappe)", cmd=[["py", "tests/ki_keys_test.py"]], s=20),
    dict(name="Gratis-KIs APInex und OpenRouter (nur kostenlos, Sperre für Privates, Messen, Limits, Sprache, Attrappe)", cmd=[["py", "tests/gratis_ki_test.py"]], s=25),
    dict(name="Bezahlte KI je Stelle an/aus und Jarvis als KI mit eigenen Schlüsseln (Attrappe)", cmd=[["py", "tests/ki_schalter_test.py"]], s=20),
    dict(name="Google Play in Jarvis (neue Version, Prüfstand, Tester: Meldungen, Fragen, Anzeige)", cmd=[["py", "tests/dsv_play_test.py"]], s=10),
    dict(name="Nemotron 3.5 (lokales Modell vor Claude, Selbsttest, Attrappe)", cmd=[["py", "tests/nemotron_test.py"]], s=110),
    dict(name="KI-Reihenfolge (alle KIs inkl. Nemotron, an/aus, Attrappe)", cmd=[["py", "tests/ki_reihenfolge_test.py"]], s=51),
    dict(name="Qwen 4 unzensiert (Selbst-Einrichtung, Rückfall, Sprache, Attrappe)", cmd=[["py", "tests/unzensiert_test.py"]], s=85),
    dict(name="KI lokal zuerst (Nur lokal, Einspringen, Sperre, Zahlen, Sprache, Attrappe)", cmd=[["py", "tests/ki_lokal_test.py"]], s=60),
    dict(name="KI je Aufgabe (Modell je Aufgabe, Steckbrief, Optimieren, Sprache, Attrappe)", cmd=[["py", "tests/ki_aufgaben_test.py"]], s=57),
    dict(name="KI-Modell je Chat (fest gewählt, kein Ersatz, Sperren, Sprache, Orte, Attrappe)", cmd=[["py", "tests/modellwahl_test.py"]], s=75),
    dict(name="Android-Handys: Google Play als Option (HUD, Sprache, Umschalter)", on="linux",
         cmd=[["py", "tests/android_gplay_test.py"], ["bash", "tests/android_gplay_ctl_test.sh"]], s=10),
    dict(name="Fragen zum Verlauf (gezielt suchen, kurzer Kontext, keine abgeschnittenen Antworten)", cmd=[["py", "tests/verlauf_test.py"]], s=84),
    dict(name="Gedächtnis findet Gelerntes (Synonyme, alle Einträge, Dokument-Volltext, andere Unterhaltungen, Chat-Dateien lernen)",
         cmd=[["py", "tests/gedaechtnis_suche_test.py"]], s=83),
    dict(name="Früher geschickte Bilder wiederfinden (getrennt geschriebene Wörter, Gespräch zum Bild, Bild zeigen)", cmd=[["py", "tests/bilder_finden_test.py"]], s=70),
    dict(name="Gedächtnis-Fragen beantwortet das Server-Modell (nichts ins Internet, Vorrang, PC wartet lange genug)", cmd=[["py", "tests/gedaechtnis_lokal_test.py"]], s=20),
    dict(name="Gehirn ohne Schein-Einträge (Bild-Infos, Lese-Aufgaben) + Rubriken (Tiere, Orte, Firmen, Ereignisse, Gesundheit …)",
         cmd=[["py", "tests/gehirn_saubern_test.py"]], s=68),
    dict(name="Programmier-KI (Projekte, Kontext, Suchen/Ändern, Sperren, Tests, Diff/Rückgängig, Auftrag-Agent, Review, MCP)", on="linux",
         cmd=[["py", "tests/programmieren_test.py"]], s=30),
    dict(name="Programmier-KI Teil 2 (Plan-Modus, Rewind, Regeln, Skills, Hooks, Worktrees, Zeitpläne, API, PR-Review, PR-Wächter)", on="linux",
         cmd=[["py", "tests/programmieren2_test.py"]], s=30),
    dict(name="Verbund-Geist (alle Geräte ein Geist, Schwarm, Wissen aufsaugen, Selbst verbessern mit Ja, Lage-Blitz, roter Look, Not-Aus)",
         cmd=[["py", "tests/geist_test.py"]], s=67),
    dict(name="Lange Listen ins Fenster statt in den Chat (alle Befehle, SMS/Telefon unverändert)", cmd=[["py", "tests/liste_fenster_test.py"]], s=60),
    dict(name="Cluster (PC und Raspberry Pi rechnen mit, Vorrang für andere Programme, Ausfall, Summe, Kopfzeile, Sprache)",
         cmd=[["py", "tests/cluster_test.py"]], s=150),
    dict(name="Qwen 4 (35B) am PC mit llama.cpp (Download, Grafikkarte, ohne Filter, Vorrang für Spiele, Server-Umstellung, Attrappen)",
         cmd=[["py", "tests/qwen4_test.py"]], s=130),
    dict(name="Schutz (Temperatur, RAM, Grafikspeicher, Spiele im Fenster, übrig gebliebene KI-Prozesse, wachsender Verbrauch, Server-Pause)",
         cmd=[["py", "tests/schutz_test.py"]], s=25),
    dict(name="Programmier-KI Teil 3 (Code-Index/Systemkarte, Repo-Fragen, Ehrlichkeits-Prüfungen, Pakete, Wissens-DB, Repos, Oberfläche)", on="linux",
         cmd=[["py", "tests/programmieren3_test.py"]], s=30),
    dict(name="Ruflo + sparsame Code-KI (lokal zuerst, Bezahl-KI nur nach Ja, KI-Team, Sperrliste, Programmier-Test, Sprache)", on="linux",
         cmd=[["py", "tests/ruflo_test.py"]], s=25),
    dict(name="ECC (Fachwissen laden mit Prüfsumme/Herkunft, Auswahl, KI-Team, Lernen, AgentShield, Sprache, Fenster)", on="linux",
         cmd=[["py", "tests/ecc_test.py"]], s=25),
    dict(name="Crucible 3D (Bauen als Gedanke, Bild-Prüfung, Versionen, Video, 3D-Designer, Sprache, Fenster, MCP)", on="linux",
         cmd=[["py", "tests/crucible_test.py"]], s=30),
    dict(name="Spiele + Blender (bauen per Sprache, selbst testen, Vorlage als Rückfall, Versionen, 3D-Designer, Abschottung, Fenster)", on="linux",
         cmd=[["py", "tests/spiele_test.py"]], s=30),
    dict(name="CLI-Anything (Aufgabe -> Programm wählen, Rückfrage vor dem Installieren, Schutz, PC-Weg, selbst bauen, Sprache, Fenster)",
         cmd=[["py", "tests/clianything_test.py"]], s=45),
    dict(name="Programme lernen (Abläufe über mehrere Programme, Datenschutz, Standard aus, vormachen, im Hintergrund bedienen mit Rückfrage, Tastenkürzel, Sofort-Befehle)",
         cmd=[["py", "tests/programme_test.py"]], s=75),
    dict(name="Programme lernen auf echtem Windows (Fenster lesen, verdeckt bedienen, Ja/Nein am Bildschirm, Passwortfeld gesperrt)",
         on="windows", cmd=[["py", "tests/programme_windows_test.py"]], s=90),
    dict(name="Rabbit R1 umflashen (nachgebauter R1, Sicherung, Wiederherstellen, Einmal-Anmeldung)", on="linux",
         cmd=[["py", "tests/r1_test.py"]], s=25),
    dict(name="Geräteschutz (Umflashen trifft nie das Handy, auch nicht über WLAN-Debugging)", cmd=[["py", "tests/geraeteschutz_test.py"]], s=210),
    dict(name="Echo Spot umflashen (nachgebauter Spot, firebreak, LineageOS, zurück zu Alexa) + Zifferblatt/Tasten", on="linux",
         cmd=[["py", "tests/spot_test.py"], ["node", "tests/spot_face_test.js"]], s=25),
    dict(name="Echo Spot ohne Android (TECHO5): Jarvis-Add-on, Uhr, Schnellmenü, Fenster, Kreis, Umbau nur mit Ja",
         cmd=[["py", "tests/techo5_test.py"]], s=70),
    dict(name="Echo Spot mit TECHO5 ohne Handarbeit einrichten (HA-Anmeldung, Setup-Seite, Jarvis-Add-on, Uhr/Sprache)", on="linux",
         cmd=[["py", "tests/techo5_einrichten_test.py"]], s=70),
    dict(name="Geräte am Jarvis-Knoten vom Handy flashen, ohne PC (Übersicht, bester Weg, WLAN, Neustart-Schutz, ganzer Weg)", on="linux",
         cmd=[["py", "tests/knoten_flashen_test.py"]], s=60),
    dict(name="Alte Handys (erkennen, als Cluster-Helfer einrichten, umflashen am nachgebauten Samsung, echter App-Kern gegen den Server)", on="linux",
         cmd=[["py", "tests/handy_test.py"]], s=60),
    dict(name="KI direkt in der Handy-App (Programm starten, Antwort, Stopp, Speicher frei, Modell laden, Chat ohne und mit Verbindung)", on="linux",
         cmd=[["py", "tests/app_ki_test.py"], ["node", "tests/app_ki_hud_test.js"]], s=60),
    dict(name="Rundes Display (ESP32-S3): prüfen, sichern, flashen, WLAN/Server, Seiten, Sprache, Update (nachgebautes Display)",
         cmd=[["py", "tests/rund_test.py"]], s=70),
    dict(name="Echo Spot am Windows-PC: Werkzeuge + USB-Treiber wirklich einrichten (adb/fastboot, UsbDk, Fastboot/MediaTek, libusb, firebreak)",
         on="windows", cmd=[["py", "tests/spot_windows_test.py"]], s=72),
    dict(name="Rabbit R1 am Windows-PC: WinUSB-Treiber selbst einrichten (wie Zadig, Speicherintegrität bleibt an) + Rückbau",
         on="windows", cmd=[["py", "tests/r1_winusb_windows_test.py"]], s=90),
    dict(name="Alte Handys am Windows-PC: USB-Treiber für Recovery und Download-Modus selbst einrichten + Rückbau",
         on="windows", cmd=[["py", "tests/handy_windows_test.py"]], s=60),
    dict(name="Audio am PC/Handy/Echo Spot (Ausgabe/Eingang wählen, Pegel, Programme, Sprache, Fenster)", cmd=[["py", "tests/audio_test.py"]], s=48),
    dict(name="Simulationen (isolierte KIs, Protokoll, Langeweile-Messung)", cmd=[["py", "tests/sim_test.py"]], s=68),
    dict(name="Simulationen Lernexperiment (geheime Regeln, Notizbuch, Lernkurve, Zwilling, Isolation, Eingriffe, Umzug, Sprache)",
         cmd=[["py", "tests/sim_lernen_test.py"]], s=40),
    dict(name="Simulationen verändern ihre Welt (Bauen, Pflanzen, Ernten, Zeitraffer)",
         cmd=[["py", "tests/sim_welt_test.py"], ["node", "tests/simwelt_test.js"], ["node", "tests/simform_test.js"]], s=64),
    dict(name="Simulationen Gott-Modus (Eingreifen, Rucksack, Feuer, Sprache)", cmd=[["py", "tests/sim_gott_test.py"]], s=66),
    dict(name="Simulationen Puppenhaus (Zeichen deuten, Pappmodelle, Tablett, Licht, Fernseher, Ball, Heft, Ansicht Haus)",
         cmd=[["py", "tests/sim_haus_test.py"], ["py", "tests/sim_leben_test.py"], ["node", "tests/simhaus_test.js"]], s=158),
    dict(name="Listen schön (Aufzählungen im Fließtext werden echte Listen)", cmd=[["node", "tests/jlist_test.js"]], s=1),
    dict(name="Vorlesen beim Bilden (erster Satz sofort, nächste Sätze werden parallel gebaut)", cmd=[["node", "tests/vorlesen_test.js"]], s=2),
    dict(name="Meldungen: verständlich, beim Öffnen kein rotes Popup, Fehler mit Knopf zum Beheben", cmd=[["node", "tests/meldungen_test.js"]], s=6),
    dict(name="Kein rotes Fehler-Popup während des Server-Updates (echte Fehler bleiben)", cmd=[["node", "tests/update_popup_test.js"]], s=5),
    dict(name="Android-App: Strom im Standby (eine Verbindung, HUD schläft, Server weckt)", cmd=[["py", "tests/app_strom_test.py"]], s=60),
    dict(name="Handy scrollt nicht wackelig (Seite fest, kein Federn, Fenster nicht seitwärts)", cmd=[["node", "tests/noscroll_test.js"]], s=1),
    dict(name="Jarvis-Felder (Häkchen, Regler, Farbe, Zeit im Jarvis-Look, Echo-Einstellungen übernehmen alles)", cmd=[["node", "tests/felder_test.js"]], s=1),
    dict(name="Monitorwand (Wand-Ansichten speichern, Verlauf, Archiv)", cmd=[["py", "tests/wall_test.py"]], s=48),
    dict(name="Werkzeuge in Bereichen (kürzerer KI-Prompt, Nachladen, Namen bleiben)", cmd=[["py", "tests/werkzeuge_test.py"]], s=70),
    dict(name="Handy-Start flott (Startbild kurz, Funktion sofort, Oberfläche gepackt + 304)", cmd=[["py", "tests/start_flott_test.py"]], s=54),
    dict(name="Gesamtprüfung (unbekannte Namen, doppelte Werkzeuge, Datenbank, Fensterköpfe, Dauerschleifen)", cmd=[["py", "tests/gesamtpruefung_test.py"]], s=80),
    dict(name="Fenster im echten Browser (jede Gruppe auf jedem Weg gleich, PC und Handy, Symbole beim Tippen)", on="linux",
         cmd=[["node", "tests/fenster_browser_test.js"]], s=150),
    dict(name="Bedienung am Handy (jedes Fenster, jeder Reiter, alle Einstellungen: erreichbar, groß genug, nicht abgeschnitten)", on="linux",
         cmd=[["node", "tests/handy_bedienung_test.js"]], s=240),
    dict(name="Einstellungen: alles aus der Suche ist auch beim Durchscrollen zu finden (alle Einstellungsfenster, echter Browser)", on="linux",
         cmd=[["node", "tests/einstellungen_finden_test.js"]], s=40),
    dict(name="Am PC wie zuletzt öffnen: Funktion mit Reiter, Gruppen-Seite, freie Fenster (echter Browser)", on="linux",
         cmd=[["node", "tests/zuletzt_test.js"]], s=60),
    dict(name="Am PC wie zuletzt öffnen: Platz, Größe, Bildschirm, maximiert, Vollbild (unter Windows mit echtem Edge)",
         cmd=[["py", "tests/fenster_platz_test.py"]], s=75),
    dict(name="Geräte-Seiten wie Cluster (Kacheln, Karten, Zurück, Auffrischen, PC und Handy)", on="linux",
         cmd=[["node", "tests/geraete_seiten_test.js"]], s=110),
    dict(name="OneDrive-Fotos: nur die eigene KI, umstellbar, nichts heimlich ins Internet", cmd=[["py", "tests/onedrive_fotos_test.py"]], s=60),
    dict(name="Gedanken: Fortschritt, Restzeit, OneDrive-Gesamtstand, Server bleibt beim Lernen bedienbar", cmd=[["py", "tests/gedanken_fortschritt_test.py"]], s=60),
    dict(name="Fenster Gedanken im echten Browser (Server hängt, Fortschritt, PC und Handy)", on="linux", cmd=[["node", "tests/gedanken_fenster_test.js"]], s=70),
    dict(name="Gruppen im Menü selbst einstellen (Designer, Sprache, alle Geräte, Rückgängig)", cmd=[["py", "tests/gruppen_test.py"]], s=60),
    dict(name="Fenster-Design (Server-Fenster nie weiß, gleiche Kopfzeile in allen Gruppen-Fenstern)", cmd=[["py", "tests/fenster_design_test.py"]], s=69),
    dict(name="Postfach (alle Konten: Ordner, Suche, Lesen, Verschieben, Senden, Sprache)", cmd=[["py", "tests/postfach_test.py"]], s=69),
    dict(name="Amazon-Liefertermine (Mails lesen, Frage per Sprache, Ansage, Teillieferung, Verspätung)", cmd=[["py", "tests/amazon_lieferung_test.py"]], s=65),
    dict(name="Chat-Export im echten Browser (PDF mit Bildern, geteilt wird nur die Datei, Kopieren nur den Text)", on="linux", cmd=[["node", "tests/export_test.js"]], s=8),
    dict(name="Fenster Postfach im echten Browser (PC und Handy)", on="linux", cmd=[["node", "tests/postfach_fenster_test.js"]], s=120),
    dict(name="Fenster Challenges im echten Browser (eintragen, anlegen, Kalender, Kachel, PC und Handy)", on="linux", cmd=[["node", "tests/challenges_fenster_test.js"]], s=120),
    dict(name="Fenster Notizen & Aufgaben im echten Browser (Google Tasks, Google Notizen, PC und Handy)", on="linux", cmd=[["node", "tests/notizen_fenster_test.js"]], s=120),
    dict(name="Versandkonto + Mail-Designer", cmd=[["py", "tests/maildesign_test.py"]], s=69),
    dict(name="Selbst-Anpassung (Popups abbestellen, CSS, Code-Auftrag)", cmd=[["py", "tests/anpassen_test.py"]], s=65),
    dict(name="Schutz vor versteckten Anweisungen (Prompt-Injection, git-Backup-Kampagne)", cmd=[["py", "tests/injektion_test.py"]], s=57),
    dict(name="Home Assistant als Brücke zu ESP-/ThinkKira-Geräten (Bluetooth, USB, WLAN)", cmd=[["py", "tests/ha_bruecke_test.py"]], s=68),
    dict(name="Home-Assistant-Werte ohne HUD (HA-API, Integration, Sprache)", cmd=[["py", "tests/ha_werte_test.py"]], s=68),
    dict(name="Nicht vorhandene Geräte nirgends zeigen (neu aufgespielt, entfernt, ohne Kennung)", cmd=[["py", "tests/geraete_weg_test.py"]], s=55),
    dict(name="Geräte-Fenster: Neustart/Update/beides je Gerät (PC, Knoten, App, HA, Sprache)", cmd=[["py", "tests/geraete_befehle_test.py"]], s=55),
    dict(name="RE-Labor (Reverse Engineering: Firmware, PE, APK, PCAP, 3D)", cmd=[["py", "tests/re_test.py"]], s=48),
    dict(name="RE-Labor: Geräte anschließen, erkennen, zerlegen (nachgebaute Brücken)", cmd=[["py", "tests/re_geraete_test.py"]], s=56),
    dict(name="Zertifikat (lego 4 und 5, Umzug, Rückfall auf die alte Version)", on="linux", cmd=[["py", "tests/acme_test.py"]], s=10),
    dict(name="Android-Livebild (scrcpy 3 und 5, Rückfall, großer Bildschirm)", on="linux", cmd=[["py", "tests/scrcpy_test.py"]], s=30),
    dict(name="Komplett-Update (Alexa/Home Assistant, Reihenfolge, Neustart, Fehler, Szene)", cmd=[["py", "tests/komplett_update_test.py"]], s=30),
    dict(name="Alexa-Befehle (Lockdown, Silvester, eigene: Ablauf, wie vorher, Nachfrage, Uhr, Sprache, Szenen)", cmd=[["py", "tests/alexa_befehle_test.py"]], s=30),
    dict(name="Alexa-Befehle: Fenster am Handy (eigenen anlegen, Geräte wählen, Trockenlauf, starten, beenden)", on="linux", cmd=[["node", "tests/alexa_befehle_fenster_test.js"]], s=30),
    dict(name="Updates für alle Bausteine (prüfen, einzeln/zusammen aktualisieren, Neustart, Sprache, install.sh)", cmd=[["py", "tests/bausteine_test.py"]], s=45),
    dict(name="RE-Labor: REA, Ghidra, jadx (Quellcode, Programme vom PC, Sprache)", cmd=[["py", "tests/rea_test.py"]], s=60),
    dict(name="ThinkKira per USB: richtiges Gerät prüfen, Werte behalten, GAT am Knoten, Wetter mit Ort", cmd=[["py", "tests/tk_usb_test.py"]], s=60),
    dict(name="ThinkKira per WLAN, während die ThinkKira-App verbunden ist: Status, Befehle, Einstellungen", cmd=[["py", "tests/tk_geteilt_test.py"]], s=60),
    dict(name="ThinkKira-Update per WLAN: bis zur neuen Version verfolgen, mehrere Geräte gleichzeitig, Sprache", cmd=[["py", "tests/tk_wlan_update_test.py"]], s=120),
    dict(name="Raspberry Pi: SD-Karte beschreiben (nur Karten, WLAN + Zugang drauf), alte Pis, Sprache", cmd=[["py", "tests/pi_sd_test.py"]], s=60),
    dict(name="ThinkKira-Brücke am Knoten: koppeln, zwei Programme am GAT, Sperre, Update", cmd=[["py", "tests/tk_bruecke_test.py"]], s=60),
    dict(name="ThinkKira-Brücke in Home Assistant: GAT am USB, koppeln, mehrere Programme, Firmware per Kabel", on="linux",
         cmd=[["py", "tests/ha_thinkkira_test.py"]], s=60),
    dict(name="Filterlisten für AdGuard Home (HA-Integration): bauen, geheime Adresse, auffrischen, eintragen", on="linux",
         cmd=[["py", "tests/ha_filterlisten_test.py"]], s=5),
    dict(name="ThinkKira-Konsole: help, info, status, update, ältere Firmware", cmd=[["py", "tests/tk_konsole_test.py"]], s=10),
    dict(name="ThinkKira-Programm in Jarvis: Oberfläche, Geräteliste, mehrere Fenster, Update", cmd=[["py", "tests/tk_programm_test.py"]], s=60),
    dict(name="HUD: wiederhergestellte Fenster bleiben nicht leer (Was ist neu & Co.)", cmd=[["py", "tests/fenster_arten_test.py"]], s=1),
    dict(name="HUD: jede Kachel hat ihre eigene Vorlage (sonst startet das HUD nicht)", cmd=[["py", "tests/kachel_vorlagen_test.py"]], s=1),
    dict(name="Starter-Skript ohne Syntaxfehler", on="windows", s=1, cmd=[[
        "pwsh", "-NoProfile", "-Command",
        "foreach ($f in 'client/start-jarvis-remote.ps1', 'client/install-shortcuts.ps1', 'server/hud/assets/jarvis-mini.ps1', 'server/hud/assets/jarvis-audio.ps1') {"
        " $t = $null; $e = $null;"
        " [void][System.Management.Automation.Language.Parser]::ParseFile((Resolve-Path $f), [ref]$t, [ref]$e);"
        " if ($e) { $e | ForEach-Object { Write-Host ($f + ' : ' + $_) }; exit 1 }; Write-Host ($f + ' OK') }"]]),
]


ZEITEN = ROOT / "tests" / "ci_zeiten.json"
JE_RUNNER = 330             # so viele Test-Sekunden soll ein Runner höchstens bekommen (dazu ~3 Min. Vorbereitung)
MAX_RUNNER = {"windows": 9, "linux": 5}   # GitHub lässt 20 Runner gleichzeitig zu, Pi-Image und Installer brauchen auch welche

# Betrifft keinen Test
OHNE_TEST = re.compile(r"^(docs/|\.claude/)|\.(md|png|jpe?g|gif|webp|svg)$")
# Betrifft alle: HUD und Server stecken in fast jedem Test, dazu der Testlauf selbst
ALLE = re.compile(r"^(server/|tests/ci|\.github/workflows/pc-client\.yml$)")


def _texte(t: dict) -> str:
    """Quelltext eines Tests samt der Hilfsdateien aus tests/, die er nennt."""
    offen = [ROOT / x for c in t["cmd"] for x in c if x.startswith("tests/")]
    text, fertig = " ".join(x for c in t["cmd"] for x in c), set()
    while offen:
        p = offen.pop()
        if p in fertig or not p.is_file():
            continue
        fertig.add(p)
        neu = p.read_text(encoding="utf-8", errors="replace")
        text += "\n" + p.name + "\n" + neu
        offen += [h for h in HELFER if h not in fertig and re.search(rf"\b{re.escape(h.stem)}\b", neu)]
    return text


HELFER = [p for p in (ROOT / "tests").rglob("*") if p.suffix in (".py", ".js", ".sh", ".ps1") and "_test" not in p.stem
          and not p.name.startswith("ci_") and p.parent.name != "ci_schnell"]


def auswahl(dateien: list[str]) -> list[int] | None:
    """Nummern der Tests, die zu den geänderten Dateien gehören. None = alle (im Zweifel immer alle)."""
    dateien = [d for d in dateien if d.strip()]
    if not dateien:
        return None
    dateien = [d for d in dateien if not OHNE_TEST.search(d)]
    if any(ALLE.search(d) for d in dateien):
        return None
    if not dateien:
        return []
    treffer = {0}   # der Starttest läuft immer mit
    for i, t in enumerate(TESTS):
        text = _texte(t)
        for d in dateien:
            ordner = "" if d.startswith("tests/") or "/" not in d else d.split("/")[0]
            if Path(d).name in text or (ordner and re.search(rf"[\"'/]{re.escape(ordner)}[\"'/]", text)):
                treffer.add(i)
                break
    return sorted(treffer)


def dauer(t: dict, system: str) -> float:
    gemessen = _zeiten().get(t["name"], {}).get(system)
    return gemessen if gemessen is not None else t.get("s", 40)


def _zeiten(_merker: dict = {}) -> dict:  # noqa: B006
    if not _merker:
        _merker["z"] = json.loads(ZEITEN.read_text(encoding="utf-8")) if ZEITEN.exists() else {}
    return _merker["z"]


def plan(datei_liste: str) -> int:
    """Schreibt für GitHub: testen=ja/nein, nur=Nummern (leer = alle), matrix=Runner."""
    nr = auswahl(Path(datei_liste).read_text(encoding="utf-8").splitlines())
    matrix = []
    for system in ("windows", "linux"):
        meine = [t for i, t in enumerate(TESTS) if (nr is None or i in nr) and t.get("on") in (None, system)]
        if meine:
            von = min(MAX_RUNNER[system], len(meine), math.ceil(sum(dauer(t, system) for t in meine) / JE_RUNNER) or 1)
            os_name = "windows-latest" if system == "windows" else "ubuntu-latest"
            matrix += [{"os": os_name, "von": von, "teil": k + 1} for k in range(von)]
    print("alle Tests" if nr is None else "Nur diese Tests:\n" + "\n".join(f" - {TESTS[i]['name']}" for i in nr), file=sys.stderr)
    print("testen=" + ("ja" if matrix else "nein"))
    print("nur=" + ("" if nr is None else ",".join(map(str, nr))))
    print("matrix=" + json.dumps({"include": matrix}))
    return 0


def zeiten_aus(ordner: str) -> int:
    """Gemessene Sekunden aus Job-Logs übernehmen (längster Wert je Test und System)."""
    neu: dict[str, dict] = {}
    namen = {t["name"] for t in TESTS}
    for log in sorted(Path(ordner).iterdir()):
        text = log.read_text(encoding="utf-8", errors="replace")
        m = re.search(r"Teil \d+/\d+ auf (Windows|Linux)", text)
        if not m:
            continue
        for sek, name in re.findall(r"  (?:OK |WACKELIG) +([\d.]+) s  (.+)", text):
            if name.strip() in namen:
                e = neu.setdefault(name.strip(), {})
                e[m[1].lower()] = max(e.get(m[1].lower(), 0), round(float(sek)))
    alt = {k: v for k, v in _zeiten().items() if k in namen}
    for k, v in neu.items():
        alt[k] = {**alt.get(k, {}), **v}
    ZEITEN.write_text(json.dumps(alt, ensure_ascii=False, indent=0, sort_keys=True) + "\n", encoding="utf-8")
    print(f"{len(neu)} Tests gemessen, {len(namen - set(alt))} ohne Messwert")
    return 0


def passt(t: dict) -> bool:
    on = t.get("on")
    return on is None or (on == "windows") == WIN


def datei(t: dict) -> Path:
    c = t["cmd"][0]
    return ROOT / (c[1] if c[0] in ("py", "node", "bash") else "")


def verteilen(tests: list[dict], n: int) -> list[list[dict]]:
    """Längste zuerst auf den gerade kürzesten Teil legen, damit alle Teile etwa gleich lang sind."""
    teile: list[list[dict]] = [[] for _ in range(n)]
    summe = [0] * n
    system = "windows" if WIN else "linux"
    for t in sorted(tests, key=lambda t: -dauer(t, system)):
        i = summe.index(min(summe))
        teile[i].append(t)
        summe[i] += dauer(t, system)
    reihenfolge = {id(t): k for k, t in enumerate(tests)}
    return [sorted(p, key=lambda t: reihenfolge[id(t)]) for p in teile]


def ausfuehren(t: dict) -> bool:
    for c in t["cmd"]:
        c = [PY if x == "py" else x for x in c]
        if shutil.which(c[0]) is None and c[0] != PY:
            print(f"::error::{c[0]} fehlt auf diesem Runner")
            return False
        r = subprocess.run(c, cwd=ROOT)
        if r.returncode != 0:
            return False
    return True


def main() -> int:
    for strom in (sys.stdout, sys.stderr):   # Windows schreibt sonst Umlaute kaputt ins Log (--zeiten-aus liest es)
        strom.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--teil", type=int, default=1)
    ap.add_argument("--von", type=int, default=1)
    ap.add_argument("--liste", action="store_true", help="nur anzeigen, nichts ausführen")
    ap.add_argument("--nur", default="", help="Nummern der Tests aus --plan (leer = alle)")
    ap.add_argument("--plan", metavar="DATEI", help="Liste geänderter Dateien -> Tests und Runner")
    ap.add_argument("--zeiten-aus", metavar="ORDNER", help="gemessene Sekunden aus Job-Logs übernehmen")
    a = ap.parse_args()
    if a.plan:
        return plan(a.plan)
    if a.zeiten_aus:
        return zeiten_aus(a.zeiten_aus)
    if not 1 <= a.teil <= a.von:
        print("--teil muss zwischen 1 und --von liegen")
        return 2

    fehlt = [t["name"] for t in TESTS if not t.get("optional") and t["cmd"][0][0] in ("py", "node", "bash") and not datei(t).exists()]
    if fehlt:
        print("::error::Test-Datei fehlt: " + "; ".join(fehlt))
        return 1
    nur = {int(x) for x in a.nur.split(",") if x}
    aktiv = [t for i, t in enumerate(TESTS) if (not nur or i in nur) and passt(t) and (not t.get("optional") or datei(t).exists())]
    meine = verteilen(aktiv, a.von)[a.teil - 1]
    print(f"Teil {a.teil}/{a.von} auf {platform.system()}: {len(meine)} von {len(aktiv)} Tests, "
          f"geschätzt {sum(dauer(t, 'windows' if WIN else 'linux') for t in meine):.0f} s")
    if a.liste:
        for t in meine:
            print(" -", t["name"])
        return 0

    os.environ.setdefault("PYTHONIOENCODING", "utf-8")
    os.environ.setdefault("PYTHONUNBUFFERED", "1")  # sonst fehlt bei os._exit() die Ausgabe, auch die Fehlermeldung
    # hud_server.py nur einmal übersetzen, alle weiteren Tests nehmen das fertige Ergebnis
    schnell = tempfile.mkdtemp(prefix="ci-bytecode-")
    os.environ["CI_BYTECODE_DIR"] = schnell
    os.environ["PYTHONPATH"] = os.pathsep.join(x for x in (str(ROOT / "tests" / "ci_schnell"), os.environ.get("PYTHONPATH")) if x)
    rot, zeiten = [], []
    for t in meine:
        print(f"::group::{t['name']}", flush=True)
        t0 = time.monotonic()
        ok = ausfuehren(t)
        gebraucht = time.monotonic() - t0
        print("::endgroup::", flush=True)
        zeiten.append((t["name"], gebraucht, ok))
        if not ok:
            print(f"ROT im ersten Versuch: {t['name']}", flush=True)
            rot.append(t["name"])

    # Wackelige Tests: ein zweiter Versuch, wenn nur wenige rot sind. Ein echter Fehler fällt auch beim zweiten Mal durch.
    wackelig: list[str] = []
    if 0 < len(rot) <= 2:
        for t in [t for t in meine if t["name"] in rot]:
            print(f"::group::Zweiter Versuch: {t['name']}", flush=True)
            ok = ausfuehren(t)
            print("::endgroup::", flush=True)
            if ok:
                print(f"::warning::WACKELIG (erst rot, dann grün): {t['name']}", flush=True)
                wackelig.append(t["name"])
                rot.remove(t["name"])

    for name in rot:   # erst hier als Fehler melden: sonst steht bei einem grünen Lauf trotzdem „ROT“ auf der Seite
        print(f"::error::ROT: {name}", flush=True)

    gesamt = sum(x[1] for x in zeiten)
    if gesamt > 600:
        print(f"::warning::Dieser Teil brauchte {gesamt / 60:.0f} Min. (Ziel: unter 10). Zeiten auffrischen: --zeiten-aus, siehe tests/ci_tests.py", flush=True)
    print("\nErgebnis:")
    for name, dauer_s, ok in zeiten:
        print(f"  {'OK ' if ok else 'WACKELIG' if name in wackelig else 'ROT'} {dauer_s:6.1f} s  {name}")
    zf = os.environ.get("GITHUB_STEP_SUMMARY")
    if zf:
        with open(zf, "a", encoding="utf-8") as f:
            f.write(f"### Teil {a.teil}/{a.von} ({platform.system()})\n\n| | Test | Sekunden |\n|---|---|---|\n")
            for name, dauer_s, ok in zeiten:
                f.write(f"| {'✅' if ok else '⚠️ wackelig' if name in wackelig else '❌'} | {name} | {dauer_s:.0f} |\n")
    return 1 if rot else 0


if __name__ == "__main__":
    sys.exit(main())
