"""Tasten am PC (Stream Deck): /local/taste nimmt nur Aufrufe von Programmen auf diesem PC an, keine von Webseiten;
das wartende HUD bekommt jeden Druck genau einmal, alte Drücke verfallen; das HUD kennt alle Aktionen und Fenster.
Aufruf: python tests/taste_test.py
"""
import asyncio
import os
import re
import shutil
import sys
import tempfile
import time
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

ROOT = Path(__file__).resolve().parent.parent
tmp = Path(tempfile.mkdtemp(prefix="hud-taste-"))
shutil.copy2(ROOT / "server" / "hud" / "hud_server.py", tmp / "hud_server.py")
(tmp / "autoupdate.flag").write_text("0", encoding="ascii")
for k in [k for k in os.environ if k.startswith(("JARVIS_", "OPENJARVIS_"))]:
    os.environ.pop(k)
os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["JARVIS_TASTE_WARTEN"] = "0.5"
os.chdir(tmp)
sys.path.insert(0, str(tmp))

import httpx  # noqa: E402
import hud_server as h  # noqa: E402

FAIL = []


def check(ok, msg):
    print(("ok   " if ok else "FAIL ") + msg)
    if not ok:
        FAIL.append(msg)


HUD = {"x-jarvis-device": "test-geraet"}
vorn = []
h._hud_nach_vorn = lambda: vorn.append(1)


def client(ip="127.0.0.1", host="127.0.0.1:8765"):
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=h.app, client=(ip, 5000)), base_url=f"http://{host}", timeout=30)


async def druck(q, kopf=None, **kw):
    async with client(**kw) as c:
        return (await c.get("/local/taste", params=q, headers=kopf or {})).status_code


async def warten(kopf=HUD, **kw):
    async with client(**kw) as c:
        r = await c.get("/local/taste/warten", headers=kopf)
        return r.status_code, r.json()


async def main():
    h.IS_PC = False
    check(await druck({"act": "mic"}) == 403, "auf dem Server gesperrt")
    h.IS_PC = True
    check(await druck({"act": "mic"}) == 503, "HUD zu: Taste meldet Fehler")
    check(not h._taste["liste"], "HUD zu: nichts bleibt liegen")

    check(await warten() == (200, {}), "HUD wartet, kein Druck: leere Antwort")
    check((await warten({}))[0] == 403, "Warten ohne Geräte-Kennung gesperrt")
    for q in ({"act": "mic"}, {"run": "mem"}, {"ask": "Mach das  Licht an"}):
        t = asyncio.create_task(warten())
        await asyncio.sleep(0.15)
        check(await druck(q) == 200, f"Druck angenommen: {q}")
        soll = {k: " ".join(v.split()) for k, v in q.items()}
        check(await t == (200, soll), f"HUD bekommt {soll}")
    check(len(vorn) == 1, "nur beim Öffnen eines Fensters kommt das HUD nach vorn")
    check(await warten() == (200, {}), "jeder Druck nur einmal")

    for kopf in ({"Sec-Fetch-Site": "cross-site"}, {"Sec-Fetch-Mode": "no-cors"}, {"Origin": "https://boese.example"}, {"Referer": "https://boese.example/"}):
        check(await druck({"act": "mic"}, kopf) == 403, f"Webseite gesperrt: {kopf}")
    check(await druck({"act": "mic"}, host="boese.example:8765") == 403, "fremder Name (DNS-Trick) gesperrt")
    check(await druck({"act": "mic"}, ip="192.168.1.50") == 403, "anderes Gerät gesperrt")
    for q in ({}, {"act": "format"}, {"act": "mic", "ask": "x"}, {"run": "../x"}, {"ask": "x" * 301}):
        check(await druck(q) == 400, f"ungültig abgelehnt: {str(q)[:40]}")
    check(not h._taste["liste"], "Abgelehntes landet nicht beim HUD")

    h._taste["liste"] = [{"run": "", "ask": "alt", "act": "", "t": time.time() - 60}]
    check(await warten() == (200, {}), "alter Druck verfällt")


asyncio.run(main())

html = (ROOT / "server" / "hud" / "index.html").read_text(encoding="utf-8")
block = html[html.index("const TASTE = "):]
for a in h._TASTE_ACT:
    check(re.search(rf"\b{a}: \(\) =>", block) is not None, f"HUD kennt Aktion {a}")
for r in ("kg mem think hist postfach amp espdev diag fern cyber meeting uebersetzer wb camwin wall code claude scan3d daten sim designer settings").split():
    check(f'id: "{r}"' in html, f"HUD kennt Fenster {r}")

os.chdir(ROOT)
shutil.rmtree(tmp, ignore_errors=True)
print("\nFEHLER: " + str(len(FAIL)) if FAIL else "\nAlles ok")
sys.exit(1 if FAIL else 0)
