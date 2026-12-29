"""Stream-Deck-Plugin "DevSven Status": der Stand im Jarvis-Dienst (nur dieser PC, keine kritischen Geräte, HUD zu = unbekannt),
das Plugin selbst (nachgebautes Stream Deck, Helfer und Jarvis: zeigt Änderungen von außen, schaltet richtig) und das Paket.
Unter Windows zusätzlich der echte Audio-Helfer. Aufruf: python tests/streamdeck_plugin_test.py
"""
import asyncio
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import zipfile
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

ROOT = Path(__file__).resolve().parent.parent
PLUGIN = ROOT / "extras" / "streamdeck" / "com.devsven.status.sdPlugin"
tmp = Path(tempfile.mkdtemp(prefix="hud-deck-"))
shutil.copy2(ROOT / "server" / "hud" / "hud_server.py", tmp / "hud_server.py")
(tmp / "autoupdate.flag").write_text("0", encoding="ascii")
for k in [k for k in os.environ if k.startswith(("JARVIS_", "OPENJARVIS_"))]:
    os.environ.pop(k)
os.environ["HF_HUB_OFFLINE"] = "1"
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


async def ruf(art, weg, ip="127.0.0.1", **kw):
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=h.app, client=(ip, 5000)), base_url="http://127.0.0.1:8765", timeout=30) as c:
        r = await c.request(art, weg, **kw)
        return r.status_code, r.json()


async def dienst():
    st = "/local/taste/stand"
    h.IS_PC = False
    check((await ruf("GET", st))[0] == 403, "Stand: auf dem Server gesperrt")
    h.IS_PC = True
    check((await ruf("GET", st, headers={"Origin": "https://boese.example"}))[0] == 403, "Stand: Webseite gesperrt")
    check((await ruf("GET", st, ip="192.168.1.50"))[0] == 403, "Stand: anderes Gerät gesperrt")
    check((await ruf("POST", st, json={}))[0] == 403, "Melden ohne Geräte-Kennung gesperrt")
    for x in ("lock.haustuer", "cover.tor", "climate.bad", "light.a/../x"):
        check((await ruf("GET", st, params={"ha": x}))[0] == 400 and (await ruf("GET", "/local/taste", params={"ha": x}))[0] == 400, f"nicht erlaubt: {x}")
    r = await ruf("GET", st, params={"ha": "light.a,switch.b"})
    check(r == (200, {"hud": False, "jarvis": {}, "ha": {}}), "HUD zu: Stand unbekannt")
    r = await ruf("POST", st, headers=HUD, json={"jarvis": {"vorlesen": True}, "ha": {"light.a": "on", "light.fremd": "on"}})
    check(r[0] == 200 and set(r[1]["ha"]) == {"light.a", "switch.b"} and not r[1]["auswahl"], "HUD erfährt, welche Geräte gefragt sind")
    r = (await ruf("GET", st, params={"ha": "light.a"}))[1]
    check(r == {"hud": True, "jarvis": {"vorlesen": True}, "ha": {"light.a": "on"}}, "Stand kommt an, nur gefragte Geräte")
    await ruf("GET", st, params={"auswahl": 1})
    r = await ruf("POST", st, headers=HUD, json={"auswahl": [{"id": "light.a", "name": "Küche"}]})
    check(r[1]["auswahl"] and (await ruf("GET", st, params={"auswahl": 1}))[1]["auswahl"] == [{"id": "light.a", "name": "Küche"}], "Geräteliste für die Einstellungen")
    h._taste["hud"] = time.time()
    check((await ruf("GET", "/local/taste", params={"ha": "light.a"}))[0] == 200 and h._taste["liste"].pop()["ha"] == "light.a", "Gerät schalten geht ans HUD")
    h._taste["stand"]["t"] -= 60
    check(not (await ruf("GET", st))[1]["hud"], "alter Stand gilt als unbekannt")


asyncio.run(dienst())

html = (ROOT / "server" / "hud" / "index.html").read_text(encoding="utf-8")
block = html[html.index("const TASTE = "):]
js = (PLUGIN / "plugin.js").read_text(encoding="utf-8")
for f in set(re.findall(r"\bj\.(\w+)\)? ?(?:return|\?)", js)) | {"aufnahme", "vorlesen", "zuhoeren", "arbeitet", "spricht", "hoert"}:
    if f not in ("da",):
        check(re.search(rf"\b{f}:", block) is not None, f"HUD meldet {f}")

# ---- Paket ----
sys.path.insert(0, str(ROOT / "extras" / "streamdeck"))
import bauen  # noqa: E402

with zipfile.ZipFile(bauen.bauen(tmp / "paket")) as z:
    namen = set(z.namelist())
    z.extractall(tmp / "aus")
pfad = PLUGIN.name + "/"
m = json.loads((PLUGIN / "manifest.json").read_text(encoding="utf-8"))
soll = {m["CodePath"], "verknuepfung.js", "symbole.json", "package.json", "jarvis-audio.ps1"} | {a["PropertyInspectorPath"] for a in m["Actions"]}
for b in {m["Icon"], m["CategoryIcon"]} | {a["Icon"] for a in m["Actions"]} | {s["Image"] for a in m["Actions"] for s in a["States"]}:
    soll |= {b + ".png", b + "@2x.png"}
check(all(pfad + s in namen for s in soll), f"Paket vollständig: {[s for s in soll if pfad + s not in namen] or len(soll)}")
check(all(a["UUID"].startswith(m["UUID"] + ".") for a in m["Actions"]), "Aktionen gehören zum Plugin")

# ---- Plugin gegen nachgebautes Stream Deck ----
node = shutil.which("node")
ver = int(subprocess.run([node, "-p", "process.versions.node.split('.')[0]"], capture_output=True, text=True).stdout or 0) if node else 0
if ver >= 22:
    r = subprocess.run([node, str(ROOT / "tests" / "streamdeck_plugin_test.cjs"), str(tmp / "aus" / PLUGIN.name / "plugin.js")],
                       capture_output=True, text=True, encoding="utf-8", timeout=120)
    print(r.stdout + r.stderr)
    check(r.returncode == 0, "Plugin gegen nachgebautes Stream Deck")
else:
    print(f"--   Node 22 oder neuer fehlt ({ver}): Plugin-Ablauf nicht geprüft")

# ---- echter Audio-Helfer (Windows PowerShell wie im Plugin) ----
if os.name == "nt":
    p = subprocess.run(["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(tmp / "aus" / PLUGIN.name / "jarvis-audio.ps1"), "-Serve"],
                       input='{"op":"kurz","args":{}}\n{"op":"medien","args":{}}\n', capture_output=True, text=True, encoding="utf-8", timeout=120)
    print(p.stdout + p.stderr[-800:])
    z = [json.loads(x) for x in p.stdout.splitlines() if x.strip()]
    check(len(z) == 2 and "fehler" not in z[0], "Helfer: kurz antwortet (auch ohne Tongerät)")
    check(len(z) == 2 and ("da" in z[1] or "fehler" in z[1]), f"Helfer: medien antwortet: {z[1:] }")

os.chdir(ROOT)
shutil.rmtree(tmp, ignore_errors=True)
print("\nFEHLER: " + str(len(FAIL)) if FAIL else "\nAlles ok")
sys.exit(1 if FAIL else 0)
