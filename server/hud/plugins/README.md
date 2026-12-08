# Erweiterungen aus der Werkstatt

Hier speichert Jarvis die Funktionen, die er sich selbst gebaut hat (im Gespräch: „Bau dir …“).
Jede Datei `<name>.py` ist eine Erweiterung mit `META` und mindestens einem von `handle`, `router`, `page`, `tick`.
Beim Start lädt der HUD-Server alle Dateien hier und aus `data/plugins` (der Stand auf dem Server gewinnt).
Die Schnittstelle steht in `hud_server.py` (Abschnitt „Werkstatt“, `WK_GUIDE` und `JarvisAPI`).
