"""Gruppen im Menü selbst einstellen (Designer › Gruppen, Sprache), gilt für alle Geräte.

Prüft ohne Browser: Katalog aus index.html, /j/hud/gruppen (Standard, speichern, Prüfung, Ereignis, Rückgängig, Standard),
neue Funktionen aus Updates verschwinden nie, Sprachbefehle/Werkzeug design_gruppen. Die Oberfläche prüft fenster_browser_test.js.
Aufruf: python tests/gruppen_test.py
"""
import asyncio
import os
import shutil
import sys
import tempfile
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

ROOT = Path(__file__).resolve().parent.parent
fehler = []


def check(ok, msg):
    print(("OK   " if ok else "FEHL ") + msg)
    if not ok:
        fehler.append(msg)


tmp = Path(tempfile.mkdtemp(prefix="gruppen-test-"))
hud = tmp / "hud"
shutil.copytree(ROOT / "server" / "hud", hud, ignore=shutil.ignore_patterns("data"))
(hud / "autoupdate.flag").write_text("0", encoding="ascii")
for k in [k for k in os.environ if k.startswith(("JARVIS_", "OPENJARVIS_"))]:
    os.environ.pop(k)
os.environ["HF_HUB_OFFLINE"] = "1"
os.chdir(hud)
sys.path.insert(0, str(hud))
import hud_server as h  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

events = []
_emit = h.emit
h.emit = lambda t, d: (events.append((t, d)), _emit(t, d))[1]
h._db_init()
h._p3_init()
c = TestClient(h.app)
U = "/j/hud/gruppen"
grp = lambda gid: next((g for g in h.hud_gruppen_stand()["gruppen"] if g["id"] == gid), None)  # noqa: E731
wo = lambda fid: [g["id"] for g in h.hud_gruppen_stand()["gruppen"] if fid in g["ids"]]  # noqa: E731

# 1. Katalog: jede Funktion der Standard-Gruppen hat einen Namen
k = h._hud_grp_katalog()
check(len(k["gruppen"]) >= 14 and {"g-server", "g-labor", "g-dev", "g-ki"} <= {g["id"] for g in k["gruppen"]}, f"Standard-Gruppen gelesen ({len(k['gruppen'])})")
ohne = [x for g in k["gruppen"] for x in g["ids"] if x not in k["funktionen"]]
check(not ohne, f"alle Funktionen der Gruppen haben Namen {ohne}")
check(k["funktionen"].get("think") == "Gedanken" and k["funktionen"].get("crucible") == "Crucible", "Funktionsnamen gelesen")

print("     " + ", ".join(f"{i}={n}" for i, n in k["funktionen"].items()))

# 2. Standard
r = c.get(U).json()
check(r["gruppen"] is None and r["kann_zurueck"] is False, "Standard: nichts gespeichert")
check([g["id"] for g in h.hud_gruppen_stand()["gruppen"]] == [g["id"] for g in k["gruppen"]], "Stand = Standard-Gruppen")

# 3. Speichern + Prüfung
r = c.put(U, json={"gruppen": [{"id": "g-server", "n": "  Meine   Server ", "i": "i-cpu", "g": "tools", "ids": ["amp", "amp", "crucible", "../x", "g-labor"]},
                               {"id": "g-uabc", "n": "Doppelt", "i": "javascript:", "g": "quatsch", "ids": ["amp", "think"]},
                               {"id": "g-server", "n": "nochmal", "ids": []}, {"id": "g-leer", "n": "  "}, "kaputt"],
                   "einzeln": ["rootsrv", "amp"], "weg": ["g-labor", "g-server"]}).json()
check(r.get("ok") and [g["id"] for g in r["gruppen"]] == ["g-server", "g-uabc"], "doppelte, namenlose und kaputte Gruppen fallen raus")
check(r["gruppen"][0] == {"id": "g-server", "n": "Meine Server", "i": "i-cpu", "g": "tools", "ids": ["amp", "crucible"]}, "Name und Inhalt geprüft")
check(r["gruppen"][1]["ids"] == ["think"] and r["gruppen"][1]["i"] == "i-layout" and r["gruppen"][1]["g"] == "tools", "jede Funktion nur in einer Gruppe, Symbol/Bereich geprüft")
check(r["einzeln"] == ["rootsrv"] and r["weg"] == ["g-labor"], "einzeln/weg ohne Widerspruch")
check(any(t == "hud-gruppen" and d["gruppen"] for t, d in events), "Ereignis hud-gruppen an alle Geräte")
check(c.get(U).json()["ts"] == r["ts"], "gespeichert")
n = len(events)
c.put(U, json={k2: r[k2] for k2 in ("gruppen", "einzeln", "weg")})
check(len(events) == n, "nichts geändert: kein Ereignis")

# 4. Neue Funktionen (Update) gehen nie verloren
check(wo("cterm") == ["g-server"] and wo("rootsrv") == [], "neue Funktion kommt in ihre Standard-Gruppe, Herausgenommenes bleibt draußen")
check(grp("g-labor") is None and wo("daten") == [], "gelöschte Gruppe kommt nicht zurück, ihre Funktionen stehen einzeln")
check(grp("g-dev") is not None, "neue Standard-Gruppe erscheint")

# 5. Fehler
for body in ({}, {"gruppen": "x"}, []):
    check(c.put(U, json=body).status_code == 400, f"abgelehnt: {body}")
check(c.put(U, content=b"kein json", headers={"content-type": "application/json"}).status_code == 400, "kein JSON abgelehnt")

# 6. Standard und Rückgängig
r = c.put(U, json={"standard": True}).json()
check(r["gruppen"] is None and r["kann_zurueck"], "Standard, aber die eigene Einteilung ist nicht verloren")
r = c.put(U, json={"rueckgaengig": True}).json()
check(r["gruppen"][0]["n"] == "Meine Server", "Rückgängig holt die eigene Einteilung zurück")
r = c.put(U, json={"rueckgaengig": True}).json()
check(r["gruppen"] is None and not r["kann_zurueck"], "noch einmal: wieder am Anfang")
check(c.put(U, json={"rueckgaengig": True}).status_code == 409, "nichts mehr rückgängig zu machen")

# 7. Sprache (Werkzeug und direkter Befehl)
run = lambda **a: asyncio.run(h.TOOLS["design_gruppen"]["fn"](a, {}))  # noqa: E731
m = run(aktion="verschieben", funktion="Crucible", ziel="Labore")
check(wo("crucible") == ["g-labor"] and "Labore" in m.get("meldung", "") and "allen Geräten" in m["meldung"], "„Verschiebe Crucible in Labore“")
check("think" in h.hud_gruppen_get()["einzeln"] and "crucible" not in h.hud_gruppen_get()["einzeln"], "Einzelnes bleibt nach Updates einzeln")
m = run(aktion="anlegen", gruppe="lieblinge", funktion="AMP, Gehirn und Digitaler Zwilling")
u = next((g for g in h.hud_gruppen_stand()["gruppen"] if g["n"] == "Lieblinge"), {})
check(u.get("ids") == ["amp", "kg", "cyzw"] and wo("amp") == [u["id"]], "Gruppe anlegen mit Funktionen")
check("fehler" in run(aktion="anlegen", gruppe="Lieblinge"), "gleicher Name: Fehler")
run(aktion="umbenennen", gruppe="Lieblinge", ziel="favoriten")
check(grp(u["id"])["n"] == "Favoriten", "umbenennen")
run(aktion="position", gruppe="Favoriten", position=1)
check([g["id"] for g in h.hud_gruppen_stand()["gruppen"] if g["g"] == "tools"][0] == u["id"], "ganz nach vorn")
run(aktion="herausnehmen", funktion="AMP")
check(wo("amp") == [], "herausnehmen")
m = run(aktion="löschen", gruppe="Kreativ")
check(grp("g-kreativ") is None and "Avatar" in m["meldung"] and "avatar" in h.hud_gruppen_get()["einzeln"], "löschen: Funktionen bleiben einzeln")
run(aktion="rückgängig")
check(grp("g-kreativ") is not None, "rückgängig per Sprache")
check("Favoriten" in run(aktion="zeigen")["meldung"], "zeigen")
vorher = h.hud_gruppen_get()
for a in (dict(aktion="verschieben", funktion="Waschmaschine", ziel="Labore"), dict(aktion="verschieben", funktion="AMP", ziel="Küche"),
          dict(aktion="loeschen", gruppe="Wohnzimmer"), dict(aktion="tanzen", gruppe="Labore"), dict(aktion="umbenennen", gruppe="Labore")):
    check("fehler" in run(**a) and h.hud_gruppen_get() == vorher, f"Fehler ohne Änderung: {a}")
r = c.post(U + "/befehl", json={"aktion": "verschieben", "funktion": "das Daten-Labor", "ziel": "Server"}).json()
check("meldung" in r and wo("daten") == ["g-server"], "direkter Befehl aus dem HUD")
check(h._tb_of("design_gruppen") == "visi" and "visi" in h._tb_match("Leg eine neue Gruppe Lieblinge im Menü an"), "Werkzeug-Bereich gefunden")

h._kv_set("hud_gruppen", {"gruppen": "kaputt", "ts": "x"})
check(c.get(U).json()["gruppen"] is None, "kaputter Speicher = Standard")

shutil.rmtree(tmp, ignore_errors=True)
print("\n" + (f"{len(fehler)} FEHLER" if fehler else "ALLES OK"))
os._exit(1 if fehler else 0)
