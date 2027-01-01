"""Komplett-Update (Szene „Jarvis Update“ für Alexa): Reihenfolge, Neustart des Servers, Fehler, Auswahl, Sprache, HTTP und die HA-Szene.

Ohne Internet, alle Geräte nachgebaut. Aufruf: python tests/komplett_update_test.py
"""
import asyncio
import importlib.util as _iu
import json
import os
import shutil
import sys
import tempfile
import time
import types
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

ROOT = Path(__file__).resolve().parent.parent
tmp = Path(tempfile.mkdtemp(prefix="hud-ku-"))
shutil.copy2(ROOT / "server" / "hud" / "hud_server.py", tmp / "hud_server.py")
shutil.copytree(ROOT / "server" / "hud" / "assets", tmp / "assets", ignore=lambda d, n: [x for x in n if (Path(d) / x).is_file() and not x.endswith(".py")])
(tmp / "autoupdate.flag").write_text("0", encoding="ascii")
for k in [k for k in os.environ if k.startswith(("JARVIS_", "OPENJARVIS_"))]:
    os.environ.pop(k)
os.environ.update(HF_HUB_OFFLINE="1", JARVIS_DATA_DIR=str(tmp / "data"))
(tmp / "data").mkdir()
os.chdir(tmp)
sys.path.insert(0, str(tmp))
import httpx  # noqa: E402
import hud_server as h  # noqa: E402

fehler = []


def check(ok, was):
    print(("OK   " if ok else "FEHL ") + was)
    if not ok:
        fehler.append(was)


h.IS_PC = False
h._KU_TAKT = 0.01
h._KU_WARTEN = 0.3
h._KU_HELFER = 1.5
folge, pushes = [], []
geraete = [
    dict(id="pc-1", name="Büro-PC", online=True, art="pc"), dict(id="app-1", name="Handy", online=True, art="app"),
    dict(id="kn-1", name="Knoten", online=True, art="knoten"), dict(id="pc-2", name="Laptop", online=False, art="pc", seen=time.time() - 3600),
    dict(id="web-1", name="Browser", online=True, art="web"),
]
esps = [dict(id="e1", name="M5", typ="thinkkira", verbindung="wlan", neu=True), dict(id="e2", name="GAT", typ="thinkkira", verbindung="usb", neu=True),
        dict(id="e3", name="Lampe", typ="wled", verbindung="wlan", neu=False)]
bst = dict(zeilen=[], antwort=None, neustart=False)


async def _push(text, title="", **kw):
    pushes.append(text)


async def _pruefen(ids=None):
    folge.append("pruefen")
    return {}


async def _bst_akt(ids=None, dev="", zurueck=""):
    folge.append("bausteine")
    if bst["antwort"]:
        return bst["antwort"]
    h._bst_job.clear()
    h._bst_job.update(t=int(time.time()), fertig=False, punkte=[dict(id="jarvis", name="Jarvis", status="läuft", text="")])
    h._kv_set(h._BST_LAUF, dict(h._bst_job))

    async def lauf():
        await asyncio.sleep(0.03)
        if bst["neustart"]:
            h._bst_job["punkte"][0]["status"] = "neustart"
            h._kv_set(h._BST_LAUF, dict(h._bst_job))
            h._srv_upd["state"] = "startet"
        else:
            h._bst_job["punkte"][0]["status"] = "fertig"
            h._bst_job["fertig"] = True
    asyncio.create_task(lauf())
    return {"ok": True, "laeuft": True}


async def _rund_alle():
    folge.append("display")
    return ["Küche"]


async def _fw(frisch=False):
    return {"version": "1"}


async def _latest(x):
    return {}


async def _viele(dev, ids=None, alle=""):
    folge.append(("esp", tuple(ids)))
    for i in ids:
        h._esp_watch["j" + i] = dict(fertig=True, ok=True, meldung="")
    return {"jobs": [{"job": "j" + i} for i in ids], "ergebnisse": [dict(id=i, name="M5", ok=True, meldung="", job="j" + i) for i in ids]}


async def _devs():
    return geraete


async def _befehl(g, b, by="?"):
    folge.append((g, b))
    return {"fehler": "keine Antwort"} if g == kaputt["id"] else {"ok": True}


async def _ha(bef, name):
    folge.append(("ha", bef))
    return {"ok": True, "meldung": "2 Updates werden installiert."}

kaputt = {"id": ""}
h.push = _push
h.announce = lambda *a, **k: None
h.bausteine_pruefen, h.bausteine_aktualisieren, h.bausteine_stand = _pruefen, _bst_akt, lambda: {"zeilen": bst["zeilen"]}
h._rund_da, h._rund_firmware, h.rund_alle_update = (lambda: True), _fw, _rund_alle
h._rund = lambda: types.SimpleNamespace(GERAETE={"k": types.SimpleNamespace(name="Küche", online=lambda: True)})
h._esp_alle, h.esp_latest, h.esp_update_viele = (lambda art: esps), _latest, _viele
h._esp_public = lambda x: {"update": x["neu"]}
h.nf_devices, h._devb_devices, h._devb_art = (lambda: geraete), _devs, lambda d: d["art"]
h.geraet_befehl, h._devb_ha, h._ha_ready = _befehl, _ha, lambda: True
# Helfer-Handys: eins alt und an (holt die App, sobald der Server „jetzt“ sagt), eins aktuell, eins alt und aus
handys = [dict(id="hd-0000000001", name="S10", online=True, app="2.0.5"), dict(id="hd-0000000002", name="S8", online=True, app="2.0.9"),
          dict(id="hd-0000000003", name="S6", online=False, app="2.0.1")]
h._handy_liste = lambda: handys
h._handy_app = lambda: {"version": "2.0.9", "url": "https://github.com/Kirakodo/Jarvis_AMP/releases/download/android-app/jarvis_helfer.apk"}


async def _appv(force=False):
    folge.append("helfer")
    return "2.0.9"
h._app_latest_version = _appv


async def fertig(sek=8):
    t = time.time()
    while not h._ku_stand().get("fertig") and time.time() - t < sek:
        await asyncio.sleep(0.02)
    await asyncio.sleep(0.05)
    return h._ku_stand()


def neu():
    folge.clear()
    pushes.clear()
    h._bst_job.clear()
    h._kv_set(h._BST_LAUF, None)
    h._kv_set(h._KU_KV, None)
    h._srv_upd["state"] = ""
    bst.update(zeilen=[], antwort=None, neustart=False)
    kaputt["id"] = ""
    handys[0]["app"] = "2.0.5"
    h._kv_set("handy_geraete", {g["id"]: {} for g in handys})
    h._clu_helfer.clear()
    h._clu_helfer["hd-0000000001"] = {"id": "hd-0000000001", "ev": asyncio.Event(), "t": time.time(), "warte": [], "zurueck": 0, "tempo": {}, "zahl": {}}


REST = ["display", ("esp", ("e1",)), ("pc-1", "update"), ("app-1", "update"), ("kn-1", "update"), "helfer", ("ha", "ha_update")]


def st(z):
    return {s["id"]: s["status"] for s in z["schritte"]}


def tx(z):
    return {s["id"]: s["text"] for s in z["schritte"]}


async def main():
    for f in ("_db_init", "_p3_init", "_notes_init", "_listen_init", "_as_init", "_thoughts_init", "_agk_init"):
        getattr(h, f)()
    # 1. Ohne Neustart: Reihenfolge, USB und Browser bleiben unberührt
    neu()
    r = await h.ku_start("Test")
    r2 = await h.ku_start("Test")
    z = await fertig()
    check(r.get("ok") and set(st(z).values()) == {"fertig"}, "Komplett-Update läuft durch")
    check(r2.get("laeuft") and folge.count("bausteine") == 1, "Zweiter Auftrag startet nichts doppelt")
    check(folge == ["pruefen", "bausteine", *REST], f"Reihenfolge stimmt: {folge}")
    check("GAT" in tx(z)["esp"] and "Laptop" in tx(z)["geraete"], "USB-Gerät und ausgeschalteter PC werden genannt")
    check(len(pushes) == 1 and "Jarvis" in pushes[0], "Genau ein Push am Ende")
    hh = h._clu_helfer["hd-0000000001"]
    check(hh.get("app_jetzt") and hh["ev"].is_set() and "Lädt noch" in tx(z)["helfer"] and "S10" in tx(z)["helfer"] and "S6" in tx(z)["helfer"] and "S8" not in tx(z)["helfer"],
          f"Helfer-Handy mit alter App bekommt sofort Bescheid, ausgeschaltetes wird genannt: {tx(z)['helfer']}")
    # das Handy fragt nach Arbeit: Die Antwort sagt „jetzt“, aber nur einmal
    h._handy_ausweis = lambda request: "hd-0000000001"
    h.CLU_AN = True
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=h.app, client=("127.0.0.1", 1)), base_url="http://127.0.0.1") as c:
        frage = {"status": {"id": "hd-0000000001", "name": "S10", "an": True, "ts": 0}, "warten": 0}
        a1 = (await c.post("/j/cluster/holen", json=frage)).json().get("app") or {}
        a2 = (await c.post("/j/cluster/holen", json=frage)).json().get("app") or {}
    check(a1.get("jetzt") is True and a1.get("version") == "2.0.9" and "jetzt" not in a2 and a2.get("version") == "2.0.9", f"Helfer-App bekommt „jetzt“ genau einmal: {a1} {a2}")
    neu()
    bst["antwort"] = {"ok": True, "aktuell": True}

    async def laden():
        while not h._clu_helfer["hd-0000000001"].get("app_jetzt"):   # erst wenn der Server „jetzt“ gesagt hat
            await asyncio.sleep(0.01)
        handys[0]["app"] = "2.0.9"
    asyncio.create_task(laden())
    await h.ku_start("Test")
    z = await fertig()
    check(tx(z)["helfer"].startswith("Aktualisiert: S10."), f"Hat das Handy die neue App, steht das da: {tx(z)['helfer']}")

    # 2. Server startet neu: Rest erst danach, kein zweiter Neustart
    neu()
    bst["neustart"] = True
    await h.ku_start("Test")
    t = time.time()
    while st(h._ku_stand())["server"] != "neustart" and time.time() - t < 15:   # langsamer Windows-Runner: warten statt feste Zeit
        await asyncio.sleep(0.02)
    await asyncio.sleep(0.1)   # der Rest darf danach nicht von selbst weiterlaufen
    z = h._ku_stand()
    check(st(z)["server"] == "neustart" and not z["fertig"] and h._ku_laeuft(z) and "display" not in folge, "Beim Neustart bleibt der Rest offen")
    h._srv_upd["state"] = ""
    h._bst_job["punkte"][0]["status"] = "fertig"
    h._bst_job["fertig"] = True
    await h._ku_weiter()
    z = await fertig()
    check(z["fertig"] and folge == ["pruefen", "bausteine", *REST], f"Nach dem Neustart geht es genau einmal weiter: {folge}")
    folge.clear()
    await h._ku_weiter()
    await asyncio.sleep(0.05)
    check(not folge, "Ein fertiger Lauf wird nicht wieder aufgenommen")

    # 3. Herunterfahren mitten im Schritt: bleibt offen. „Beenden“ am Gedanken: bricht ab
    for nutzer in (False, True):
        neu()
        halt = asyncio.Event()
        merk = h._rund_firmware

        async def hang(frisch=False):
            halt.set()
            await asyncio.sleep(30)
        h._rund_firmware = hang
        await h.ku_start("Test")
        await asyncio.wait_for(halt.wait(), 5)
        if nutzer:
            next(j for j in h._bg_jobs.values() if j.title == "Alles aktualisieren").user_stop = True
        h._ku_task[0].cancel()
        await asyncio.sleep(0.2)
        z = h._ku_stand()
        h._rund_firmware = merk
        check(z["fertig"] is nutzer and "display" not in folge, "Beenden bricht den Lauf ab" if nutzer else "Herunterfahren lässt den Lauf offen")
    neu()
    h._kv_set(h._KU_KV, dict(t=time.time(), von="", fertig=False, neustart=0, versuche=3, online=[], schritte=[dict(id="ha", name="HA", status="läuft", text="")]))
    await h._ku_weiter()
    check(h._ku_stand()["fertig"] and not folge, "Nach drei Abbrüchen gibt es keine Endlosschleife")

    # 4. Fehler: der Rest läuft trotzdem, alles wird ehrlich genannt
    neu()
    kaputt["id"] = "pc-1"
    bst["antwort"] = {"ok": True, "aktuell": True}
    bst["zeilen"] = [dict(id="jarvis", name="Jarvis", status="update", knopf="")]
    await h.ku_start("Test")
    z = await fertig()
    check(st(z) == dict(server="fehler", display="fertig", esp="fertig", geraete="fehler", helfer="fertig", ha="fertig"), f"Fehler halten den Rest nicht auf: {st(z)}")
    check("AMP" in tx(z)["server"] and "Büro-PC (keine Antwort)" in tx(z)["geraete"] and "Handy" in tx(z)["geraete"], "Gründe stehen dabei")
    check("nicht alles" in pushes[0], "Der Push sagt, dass nicht alles geklappt hat")

    neu()
    bst["antwort"] = {"ok": True, "spaeter": True, "meldung": "Später."}
    bst["zeilen"] = [dict(id="piper", name="Piper", status="update", knopf="Aktualisieren")]
    h._kv_set("bausteine_spaeter", {"piper": {"t": time.time(), "text": "„R1 umflashen“ läuft noch.", "mal": 0}})
    await h.ku_start("Test")
    z = await fertig()
    h._kv_set("bausteine_spaeter", {})
    check(st(z)["server"] == "fertig" and "Hole ich nach" in tx(z)["server"] and "Piper" in tx(z)["server"] and "nicht alles" not in pushes[0], f"Gerade belegt ist kein Fehler: {tx(z)['server']}")

    # 5. Auswahl und HTTP (so ruft die Szene in Home Assistant auf)
    neu()
    bst["antwort"] = {"ok": True, "aktuell": True}
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=h.app, client=("127.0.0.1", 1)), base_url="http://127.0.0.1") as c:
        ha = {"x-jarvis-device": "homeassistant"}
        r = await c.post("/j/komplett-update", json={"aktion": "teile", "teile": {"esp": False, "display": False, "ha_neustart": True, "quatsch": True}})
        check(r.status_code == 200 and not r.json()["teile"]["esp"] and "quatsch" not in r.json()["teile"], "Auswahl speichern")
        r = await c.post("/j/komplett-update", json={"aktion": "start", "von": "Home Assistant"}, headers=ha)
        z = await fertig()
        check(r.status_code == 200 and folge[2:] == [("pc-1", "update"), ("app-1", "update"), ("kn-1", "update"), "helfer", ("ha", "update_neustart")], f"Start über HTTP mit Auswahl: {folge}")
        r = await c.get("/j/komplett-update")
        check(r.json()["laeuft"] is False and len(r.json()["teile"]) == 7 and r.json()["lauf"]["von"] == "Home Assistant", "Stand über HTTP")
        check((await c.post("/j/komplett-update", json={"aktion": "x"})).status_code == 400, "Unbekannte Aktion wird abgewiesen")
        neu()
        alt, h._bst_flash = h._bst_flash, lambda: "„Display beschreiben“ läuft noch."
        r = await c.post("/j/komplett-update", json={"aktion": "start"}, headers=ha)
        h._bst_flash = alt
        check(r.status_code == 409 and not folge and "läuft noch" in pushes[0], "Während ein Gerät beschrieben wird startet nichts, der Grund kommt als Push")
        s = (await c.get("/j/bausteine/fenster")).text
        check('id="ku-los"' in s and "Jarvis Update" in s, "Karte im Fenster Updates")
    h.ku_teile_setzen({"esp": True, "display": True, "ha_neustart": False})

    # 6. Sprache und Werkzeug
    starts = []

    async def start(von=""):
        starts.append(von)
        return {"ok": True, "meldung": "Los."}
    echt, h.ku_start = h.ku_start, start
    for satz, dev, soll in (("Aktualisiere wirklich alles", "handy", True), ("Jarvis, mach ein Komplett-Update", "handy", True),
                            ("Aktualisiere alles", "homeassistant", True), ("Aktualisiere alles", "handy", True), ("Bring alles auf den neuesten Stand", "pc", True),
                            ("Aktualisiere wirklich alles", "discord", False), ("Aktualisiere die Einkaufsliste", "homeassistant", False)):
        starts.clear()
        try:
            await h.phase2_intent(satz, dev)
        except Exception as exc:  # noqa: BLE001 - was danach mit fremden Sätzen passiert, prüft ein anderer Test
            print("     ", satz, exc)
        check(bool(starts) is soll, f"„{satz}“ von {dev}: {'startet' if soll else 'startet das Komplett-Update nicht'}")
    r = await h.phase2_intent("Wie weit ist das Komplett-Update?", "handy")
    check(r and "Komplett-Update" in r["say"], "Stand per Sprache")
    w = h.TOOLS["alles_aktualisieren"]
    f = w.get("fn") or w.get("run") if isinstance(w, dict) else w[0]
    starts.clear()
    r1 = await f({"aktion": "jetzt"}, {"dev": "handy"})
    r = await f({"aktion": "jetzt"}, {"dev": "discord"})
    r2 = await f({}, {"dev": "discord"})
    check(len(starts) == 1 and r.get("fehler") and r2.get("fehler") and r1["_client"] == {"update_all": "start"}, "Werkzeug startet das Komplett-Update und die Leiste, aber nicht über Discord")
    r = await h.phase2_intent("Aktualisiere alles", "handy")
    check(r.get("update_all") == "start", "Per Sprache zeigt das HUD die Leiste")
    hud = (ROOT / "server" / "hud" / "index.html").read_text(encoding="utf-8")
    check('jpost("/j/komplett-update", { aktion: "start", von: "HUD" })' in hud and "startAlt" in hud, "Knopf und Chip im HUD starten das Komplett-Update")
    await f({"aktion": "teil_aus", "teil": "ha"}, {"dev": "handy"})
    check(h.ku_teile()["ha"] is False and h.ku_teile()["server"], "Teil per Werkzeug abwählen")
    h.ku_start = echt


def szene():
    """scene.py mit nachgebautem Home Assistant (das echte ist für die CI zu groß)."""
    class Fehler(Exception):
        pass

    def mod(name, **kw):
        m = types.ModuleType(name)
        m.__dict__.update(kw)
        m.__path__ = []
        sys.modules[name] = m
    for n in ("homeassistant", "homeassistant.components", "homeassistant.components.homeassistant", "homeassistant.helpers"):
        mod(n)
    # Die Szenen der Alexa-Befehle in derselben Datei prüft tests/alexa_befehle_test.py
    mod("homeassistant.components.homeassistant.exposed_entities", async_expose_entity=None)
    sys.modules["homeassistant.helpers"].entity_registry = None
    mod("homeassistant.helpers.event", async_track_time_interval=lambda *a: None)
    mod("homeassistant.components.scene", Scene=object)
    mod("homeassistant.config_entries", ConfigEntry=object)
    mod("homeassistant.core", HomeAssistant=object)
    mod("homeassistant.exceptions", HomeAssistantError=Fehler)
    mod("homeassistant.helpers.entity_platform", AddEntitiesCallback=object)
    mod("jx")
    mod("jx.api", JarvisError=type("JarvisError", (Exception,), {}))
    mod("jx.const", device_info=lambda e: {"name": e.title})
    sp = _iu.spec_from_file_location("jx.scene", ROOT / "custom_components" / "jarvis" / "scene.py")
    m = _iu.module_from_spec(sp)
    sp.loader.exec_module(m)
    rufe = []

    class Client:
        async def post_json(self, pfad, body):
            rufe.append((pfad, body))
            if len(rufe) > 1:
                raise sys.modules["jx.api"].JarvisError("HTTP 409: läuft noch")
    neu_ = []
    e = types.SimpleNamespace(entry_id="x", title="Jarvis", runtime_data=Client(), async_on_unload=lambda f: None, async_create_background_task=lambda hs, c, n: c.close())
    asyncio.run(m.async_setup_entry(None, e, neu_.extend))
    s = neu_[0]
    asyncio.run(s.async_activate())
    check(rufe == [("/j/komplett-update", {"aktion": "start", "von": "Home Assistant"})] and s._attr_name == "Update", "Szene „Jarvis Update“ startet das Komplett-Update")
    try:
        asyncio.run(s.async_activate())
        check(False, "Szene meldet Fehler")
    except Fehler as exc:
        check("läuft noch" in str(exc), "Szene meldet Fehler an Home Assistant")
    v = json.loads((ROOT / "custom_components" / "jarvis" / "manifest.json").read_text(encoding="utf-8"))["version"]
    check(tuple(map(int, v.split("."))) >= (1, 8, 0) and "Platform.SCENE" in (ROOT / "custom_components/jarvis/__init__.py").read_text(encoding="utf-8"), "Integration lädt die Szene, Version erhöht")


asyncio.run(main())
szene()
print(f"\n{len(fehler)} Fehler" if fehler else "\nAlles OK")
sys.stdout.flush()
os._exit(1 if fehler else 0)
