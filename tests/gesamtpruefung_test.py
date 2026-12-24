"""Gesamtprüfung (24.12.2026): Fehlerarten, die beim Durchsehen von ganz Jarvis auffielen und nie wieder unbemerkt durchrutschen sollen.

Prüft: keine unbekannten Namen im Server-Code, kein Werkzeug-Name doppelt vergeben, Bausteine-Versionen werden gelesen,
„geraet_neustart“ startet auch ESP-/ThinkKira-Geräte, Datenbank-Verbindung (bleibt offen, merkt eine ersetzte Datei),
und im HUD: keine doppelten Symbole, Absturz-Bericht im Echo-Fenster, Meeting-Start, keine Dauerschleife der Fenster-Beobachter,
gleiche Fensterköpfe.

Aufruf: python tests/gesamtpruefung_test.py
"""
import asyncio
import collections
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

ROOT = Path(__file__).resolve().parent.parent
tmp = Path(tempfile.mkdtemp(prefix="hud-gesamt-"))
shutil.copy2(ROOT / "server" / "hud" / "hud_server.py", tmp / "hud_server.py")
(tmp / "autoupdate.flag").write_text("0", encoding="ascii")
for k in [k for k in os.environ if k.startswith(("JARVIS_", "OPENJARVIS_"))]:
    os.environ.pop(k)
os.environ.update({"JARVIS_DATA_DIR": str(tmp / "data"), "HF_HUB_OFFLINE": "1"})
os.chdir(tmp)
sys.path.insert(0, str(tmp))
import hud_server as h  # noqa: E402

h._db_init()
fehler = []


def check(ok, msg):
    print(("ok   " if ok else "FEHL ") + msg)
    if not ok:
        fehler.append(msg)


# ---- Server-Code ----
quelle = (ROOT / "server" / "hud" / "hud_server.py").read_text(encoding="utf-8")
r = subprocess.run([sys.executable, "-X", "utf8", "-m", "pyflakes", str(tmp / "hud_server.py")], capture_output=True, text=True, encoding="utf-8")
check("No module named" not in r.stderr, "pyflakes ist da")
unbekannt = [z.split("hud_server.py:")[-1] for z in r.stdout.splitlines() if "undefined name" in z]
check(not unbekannt, f"keine unbekannten Namen im Server ({unbekannt[:5]})")

namen = collections.Counter(re.findall(r'^@_tool\(\s*"(\w+)"', quelle, re.M))
gewollt = {"gedaechtnis"}  # spätere Fassung ersetzt die frühere absichtlich (kann alles, was die alte konnte)
doppelt = [n for n, z in namen.items() if z > 1 and n not in gewollt]
check(len(namen) > 300 and not doppelt, f"kein Werkzeug-Name doppelt ({len(namen)} Werkzeuge, doppelt: {doppelt})")

h.DATA_DIR.mkdir(parents=True, exist_ok=True)
(h.DATA_DIR / "bausteine.json").write_text(json.dumps({"ollama": "1.2.3"}), encoding="utf-8")
check(h._bausteine() == {"ollama": "1.2.3"}, "Versionen der Bausteine werden gelesen")

# ---- geraet_neustart: ein Werkzeug für Jarvis-Geräte und ESP/ThinkKira ----
esp = [{"id": "e1", "name": "Flurlampe", "typ": "tasmota", "adresse": "192.0.2.5"}, {"id": "e2", "name": "Mein GAT", "typ": "thinkkira", "port": "x"}]
gestartet, befehle = [], []


async def _restart(dev, x):
    gestartet.append(x["name"])
    return f"{x['name']} startet neu."


async def _befehl(ger, bef, by="?"):
    befehle.append((ger, bef))
    return {"meldung": "ok"}

h._esp_list, h.esp_restart, h.geraet_befehl = (lambda: esp), _restart, _befehl
h._devb_pick = lambda q: {"id": "pc-1", "name": "Büro-PC"} if "pc" in q.lower() else None
tool = h.TOOLS["geraet_neustart"]
check(tool["risk"] == "kritisch", "Neustart fragt weiterhin vorher nach")
args, err = h._tool_check(tool, {"geraet": "Flurlampe"})
check(not err, f"Befehl darf fehlen (heißt Neustart) {err}")
r = asyncio.run(tool["fn"](args, {"dev": "t"}))
check(gestartet == ["Flurlampe"] and "startet neu" in r.get("ergebnis", ""), f"ESP-Gerät startet neu ({r})")
r = asyncio.run(tool["fn"]({"geraet": "GAT", "befehl": "neustart"}, {"dev": "t"}))
check(gestartet == ["Flurlampe", "Mein GAT"], f"ThinkKira-Gerät startet neu ({r})")
asyncio.run(tool["fn"]({"geraet": "Büro-PC", "befehl": "neustart"}, {"dev": "t"}))
asyncio.run(tool["fn"]({"geraet": "Flurlampe", "befehl": "herunterfahren"}, {"dev": "t"}))
check(befehle == [("Büro-PC", "neustart"), ("Flurlampe", "herunterfahren")] and len(gestartet) == 2, f"PC und andere Befehle gehen den alten Weg ({befehle})")

# ---- Datenbank ----
h._kv_set("probe", {"a": 1})
check(h._kv_get("probe") == {"a": 1}, "Datenbank: schreiben und lesen")
con = sqlite3.connect(h.DB_FILE)
check(con.execute("SELECT COUNT(*) FROM kv WHERE k='probe'").fetchone()[0] == 1, "Datenbank: sofort gespeichert (andere Verbindung sieht es)")
con.close()
if os.name != "nt":
    with h._db_lock:
        a, b = h._db(), h._db()
    check(a is b, "Datenbank: Verbindung bleibt offen")
    kopie = h.DB_FILE.with_suffix(".neu")
    shutil.copy2(h.DB_FILE, kopie)
    c2 = sqlite3.connect(kopie)
    c2.execute("UPDATE kv SET v='{\"a\": 2}' WHERE k='probe'")
    c2.commit()
    c2.close()
    os.replace(kopie, h.DB_FILE)
    check(h._kv_get("probe") == {"a": 2}, "Datenbank: ersetzte Datei (Sicherung zurück) wird bemerkt")
try:
    h._q("INSERT INTO gibtsnicht(x) VALUES(1)")
except sqlite3.OperationalError:
    pass
h._kv_set("probe", 3)
check(h._kv_get("probe") == 3, "Datenbank: nach einem Fehler geht es weiter")

# ---- HUD ----
html = (ROOT / "server" / "hud" / "index.html").read_text(encoding="utf-8")
sym = collections.Counter(re.findall(r'<symbol id="([\w-]+)"', html))
check(not [s for s, z in sym.items() if z > 1], f"kein Symbol doppelt ({[s for s, z in sym.items() if z > 1]})")
i = html.index("function berichtHtml(")
modul = html[html.rindex("\nconst ", 0, i):i]
check(modul.startswith("\nconst SPOT"), f"Absturz-Bericht steckt im Echo-Fenster ({modul[:20].strip()})")
check("MEET.show" not in html and re.search(r"sync, meetWin\b", html) and "LISTEN.meetWin()" in html, "Meeting-Start holt das laufende Meeting nach vorne")
check(not re.search(r'if \(!mob\(\) \|\| !qf\) \{ document\.body\.classList\.remove\("qc-zu"\)', html), "Schnellknöpfe-Prüfung stößt sich am PC nicht selbst an")
check(html.count("const wichtig = m =>") == 2, "Fenster-Beobachter sehen nur Änderungen an Fenstern an")
kopf = html[html.index('<style id="tk-head-fit">'):]
kopf = kopf[:kopf.index("</style>")]
check(".drawer-head > h2 { margin-right: auto; }" in kopf, "Fensterköpfe: Titel links, Knöpfe zusammen rechts")
check(":where(.am-row)" in kopf and ":where(.am-card)" in kopf, "Karten und Zeilen haben in jedem Fenster eine Grundform")

shutil.rmtree(tmp, ignore_errors=True)
print("\n" + ("ALLES OK" if not fehler else f"{len(fehler)} FEHLER: " + "; ".join(fehler)))
sys.stdout.flush()
os._exit(1 if fehler else 0)
