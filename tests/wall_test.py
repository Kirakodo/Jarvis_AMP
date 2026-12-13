"""Monitorwand: Wand-Ansichten speichern, überschreiben (alte Fassung in den Verlauf), auflisten, löschen (ins Archiv).
Aufruf: python tests/wall_test.py   Braucht: fastapi, httpx.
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
tmp = Path(tempfile.mkdtemp(prefix="hud-wall-"))
shutil.copy2(ROOT / "server" / "hud" / "hud_server.py", tmp / "hud_server.py")
(tmp / "autoupdate.flag").write_text("0", encoding="ascii")
for k in [k for k in os.environ if k.startswith(("JARVIS_", "OPENJARVIS_"))]:
    os.environ.pop(k)
os.environ["HF_HUB_OFFLINE"] = "1"
os.chdir(tmp)
sys.path.insert(0, str(tmp))
import hud_server as h  # noqa: E402
import httpx  # noqa: E402

fehler = []


def check(ok, msg):
    print(("OK   " if ok else "FEHL ") + str(msg)[:300])
    if not ok:
        fehler.append(str(msg)[:300])


def item(typ, r, **d):
    return {"data": {"type": typ, "title": typ, **d}, "r": r, "op": 100, "clear": False}


async def main():
    h._db_init()
    c = httpx.AsyncClient(transport=httpx.ASGITransport(app=h.app), base_url="http://test")
    r = (await c.get("/j/wall/views")).json()
    check(r == {"views": []}, f"Anfangs leer: {r}")

    wand = {"name": "Überwachung", "layout": "fokus", "screen": {"w": 1600, "h": 900},
            "items": [item("cam", [0, 0.05, 0.7, 0.95], cam="garten", fps=5, q=1280, main=True),
                      item("sim", [0.7, 0.05, 0.3, 0.3], sid="s1", zr=True, speed=120, ansicht="3d"),
                      item("fn", [0.7, 0.35, 0.3, 0.3], fn="amp", st={"tabs": [2], "scroll": [120]}),
                      item("meeting", [0.7, 0.65, 0.3, 0.35])]}
    r = await c.put("/j/wall/views", json=wand, headers={"X-Jarvis-Device": "pc-test"})
    check(r.status_code == 200 and r.json().get("ok") and r.json()["items"] == 4 and not r.json()["updated"], f"Speichern: {r.text[:200]}")

    v = (await c.get("/j/wall/views")).json()["views"]
    check(len(v) == 1 and v[0]["name"] == "Überwachung" and v[0]["layout"] == "fokus", f"Liste: {[x['name'] for x in v]}")
    it = v[0]["items"]
    check(it[1]["data"] == {"type": "sim", "title": "sim", "sid": "s1", "zr": True, "speed": 120, "ansicht": "3d"}, f"Einstellungen bleiben (Sim): {it[1]['data']}")
    check(it[2]["data"]["st"] == {"tabs": [2], "scroll": [120]}, "Stand der Funktion bleibt (Reiter, Bildlauf)")
    check(it[0]["r"] == [0, 0.05, 0.7, 0.95], "Platz relativ zur Bildschirmgröße")

    # Überschreiben: alte Fassung kommt in den Verlauf
    wand2 = {**wand, "layout": "raster", "items": wand["items"][:2]}
    r = (await c.put("/j/wall/views", json={**wand2, "name": "überwachung"})).json()
    check(r.get("ok") and r["updated"], f"Überschreiben (Groß/klein egal): {r}")
    raw = h._kv_get(h._WALL_KEY)
    check(len(raw) == 1 and len(raw[0]["verlauf"]) == 1 and len(raw[0]["verlauf"][0]["items"]) == 4, "Alte Fassung im Verlauf")

    # Ungültiges
    r = await c.put("/j/wall/views", json={"name": "", "items": []})
    check(r.status_code == 400, "Ohne Name/Fenster: 400")
    r = await c.put("/j/wall/views", json={"name": "Kaputt", "items": [{"data": {"title": "ohne Typ"}}]})
    check(r.status_code == 400, "Fenster ohne Typ: 400")

    # Zweite Wand, Sortierung (neueste zuerst)
    await asyncio.sleep(0.01)
    r = (await c.put("/j/wall/views", json={"name": "Sims", "layout": "raster", "items": [item("sim", [0, 0, 1, 1], sid="x")]})).json()
    v = (await c.get("/j/wall/views")).json()["views"]
    check([x["name"] for x in v] == ["Sims", "Überwachung"], f"Neueste zuerst: {[x['name'] for x in v]}")

    # Löschen = Archiv
    r = await c.delete("/j/wall/views", params={"name": "Sims"})
    check(r.status_code == 200 and r.json().get("ok"), f"Löschen: {r.text[:120]}")
    v = (await c.get("/j/wall/views")).json()["views"]
    arch = h._kv_get(h._WALL_ARCH_KEY)
    check([x["name"] for x in v] == ["Überwachung"] and arch and arch[-1]["name"] == "Sims", "Gelöschte Wand liegt im Archiv")
    r = await c.delete("/j/wall/views", params={"name": "gibtsnicht"})
    check(r.status_code == 404, "Unbekannte Wand löschen: 404")

    await c.aclose()
    print()
    print("FEHLER:" if fehler else "Alles OK", *fehler, sep="\n  ")
    os._exit(1 if fehler else 0)


asyncio.run(main())
