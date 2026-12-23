"""Unterhaltungen auf allen Geräten gleich: zentrale Liste (/j/convs), Zusammenführen, Löschen, Ereignis für /j/poll.

Aufruf: python tests/unterhaltungen_sync_test.py
"""
import asyncio
import json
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
tmp = Path(tempfile.mkdtemp(prefix="hud-convs-"))
shutil.copy2(ROOT / "server" / "hud" / "hud_server.py", tmp / "hud_server.py")
(tmp / "autoupdate.flag").write_text("0", encoding="ascii")
for k in [k for k in os.environ if k.startswith(("JARVIS_", "OPENJARVIS_"))]:
    os.environ.pop(k)
os.environ["HF_HUB_OFFLINE"] = "1"
os.chdir(tmp)
sys.path.insert(0, str(tmp))
import hud_server as h  # noqa: E402

fehler = []


def check(ok, msg):
    print(("ok   " if ok else "FEHL ") + msg)
    if not ok:
        fehler.append(msg)


class Req:
    def __init__(self, body, dev="pc-aaaa1111"):
        self._b, self.method, self.headers = json.dumps(body).encode(), "PUT", {"content-type": "application/json", "x-jarvis-device": dev}

    async def json(self):
        return json.loads(self._b)


def conv(i, title="T"):
    return {"id": i, "title": title, "ts": i, "msgs": [{"role": "user", "content": title}]}


async def liste():
    return json.loads((await h.hud_convs_get()).body)


async def main():
    h._db_init()
    check((await liste())["convs"] == [], "Am Anfang leer")
    # Früher je Gerät gespeicherte Listen werden einmal übernommen, auch wenn das Gerät gerade aus ist
    d = h.DATA_DIR / "devices"
    d.mkdir(parents=True, exist_ok=True)
    (d / "alt-cccc3333.json").write_text(json.dumps({"layout": {}, "convs": [conv(5, "Altes Tablet")]}), "utf-8")
    h._kv_set("hud_convs_alt", 0)
    check([c["id"] for c in (await liste())["convs"]] == [5], "Alte Geräte-Liste übernommen")
    await h.hud_convs_put(Req({"convs": [], "deleted": [5]}))
    check((await liste())["convs"] == [], "Übernahme nur einmal, Gelöschtes kommt nicht wieder")
    # PC und Handy legen ihre bisherigen Listen ab -> beide zusammen, neueste zuerst
    await h.hud_convs_put(Req({"convs": [conv(30, "PC b"), conv(10, "PC a")]}))
    j = json.loads((await h.hud_convs_put(Req({"convs": [conv(20, "Handy")]}, "handy-bbbb2222"))).body)
    ids = [c["id"] for c in (await liste())["convs"]]
    check(ids == [30, 20, 10], f"Listen zusammengeführt, gleiche Reihenfolge überall: {ids}")
    check([c["id"] for c in j["convs"]] == ids, "Antwort enthält die gemeinsame Liste")
    # Löschen auf dem Handy: ein PC mit alter Liste holt sie nicht zurück
    await h.hud_convs_put(Req({"convs": [conv(30), conv(10)], "deleted": [20]}, "handy-bbbb2222"))
    await h.hud_convs_put(Req({"convs": [conv(30), conv(20), conv(10)]}))
    ids = [c["id"] for c in (await liste())["convs"]]
    check(ids == [30, 10], f"Gelöschte Unterhaltung bleibt gelöscht: {ids}")
    # Umbenennen (neuere Änderung gewinnt), ältere Fassung überschreibt nicht
    await h.hud_convs_put(Req({"convs": [{**conv(30, "Neu"), "mt": 99}]}))
    await h.hud_convs_put(Req({"convs": [conv(30, "Alt")]}, "handy-bbbb2222"))
    check((await liste())["convs"][0]["title"] == "Neu", "Umbenennung bleibt erhalten")
    # Ereignis für /j/poll, damit alle Geräte sofort neu laden
    evs = h._q("SELECT type, data FROM events WHERE type='convs'")
    check(len(evs) >= 3 and json.loads(evs[-1]["data"]).get("device"), "Ereignis 'convs' für alle Geräte")
    n = len(evs)
    await h.hud_convs_put(Req({"convs": []}))
    check(len(h._q("SELECT id FROM events WHERE type='convs'")) == n, "Ohne Änderung kein Ereignis")
    # Höchstens 100, Unsinn wird ignoriert
    await h.hud_convs_put(Req({"convs": [conv(1000 + i) for i in range(130)] + ["x", {"id": "boese"}, {"id": True}]}))
    check(len((await liste())["convs"]) == 100, "Höchstens 100 Unterhaltungen")
    r = await h.hud_convs_put(Req([1, 2]))
    check(r.status_code == 400, "Ungültige Daten abgelehnt")


asyncio.run(main())
print("FEHLER: " + "; ".join(fehler) if fehler else "Alles ok")
sys.exit(1 if fehler else 0)
