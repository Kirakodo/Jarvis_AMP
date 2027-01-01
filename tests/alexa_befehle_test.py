"""Alexa-Befehle (Lockdown, Silvester, eigene): Ablauf, „wie vorher“, Nachfrage am Handy, Uhr, Sprache, HTTP und die HA-Szenen.

Ohne Internet, Home Assistant nachgebaut. Aufruf: python tests/alexa_befehle_test.py
"""
import asyncio
import datetime as dt
import importlib.util as iu
import json
import os
import shutil
import sys
import tempfile
import types
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

ROOT = Path(__file__).resolve().parent.parent
tmp = Path(tempfile.mkdtemp(prefix="hud-alx-"))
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
h._ALX_SEK = 0.01
h._ha_ready = lambda s=None: True
RUFE, PUSH, SAGT, WELT = [], [], [], {}
BUNT = {"supported_color_modes": ["rgb"], "color_mode": "rgb"}


def welt():
    WELT.clear()
    WELT.update({
        "light.kueche": ("on", {**BUNT, "brightness": 120, "rgb_color": [1, 2, 3], "friendly_name": "Küche"}), "light.flur": ("off", {"supported_color_modes": ["brightness"], "friendly_name": "Flur"}),
        "light.gruppe": ("on", {**BUNT, "entity_id": ["light.kueche"]}), "light.weg": ("unavailable", {}),
        "cover.wohnen": ("open", {"current_position": 70, "friendly_name": "Wohnzimmer"}), "cover.bad": ("closed", {"current_position": 0}),
        "cover.garage": ("closed", {"device_class": "garage", "friendly_name": "Garage"}), "lock.haus": ("unlocked", {"friendly_name": "Haustür"}), "fan.bad": ("on", {}),
        "binary_sensor.fenster": ("on", {"device_class": "window", "friendly_name": "Fenster Küche"}), "person.sven": ("home", {}), "notify.echo": ("unknown", {"friendly_name": "Echo Küche"})})
    for x in (RUFE, PUSH, SAGT):
        x.clear()


async def ha_req(method, path, body=None, timeout=15):
    if method == "GET":
        return [{"entity_id": k, "state": s, "attributes": a} for k, (s, a) in WELT.items()] if path == "states" else [{"domain": "notify", "services": {"alexa_media_bad": {}, "mobile_app_x": {}}}]
    RUFE.append((path[9:], body))
    if path == "services/fan/turn_off" and WELT.get("kaputt"):
        raise RuntimeError("Lüfter klemmt")
    ids = body.get("entity_id")
    for i in [ids] if isinstance(ids, str) else ids or []:
        s, a = WELT[i]
        a = {**a, **({"current_position": body["position"]} if "position" in body else {}), **({"rgb_color": body["rgb_color"]} if "rgb_color" in body else {})}
        n = path.split("/")[-1]
        WELT[i] = ({"turn_on": "on", "turn_off": "off", "close_cover": "closed", "open_cover": "open", "set_cover_position": "open", "lock": "locked", "unlock": "unlocked"}.get(n, s), a)


async def push(text, title="", level="info", force=False, url="", kind="", actions=None):
    PUSH.append({"text": text, "actions": actions or []})
    return True, ""

h.ha_req, h.push = ha_req, push
h.announce = lambda text, *a, **kw: SAGT.append(text)


async def fertig(bid):
    for _ in range(600):
        if h._alx_jobs.get(bid) is None or h._alx_jobs[bid].done():
            return
        await asyncio.sleep(0.01)
    raise AssertionError("läuft endlos")


def dienste():
    return [p for p, _b in RUFE]


async def main():
    for f in ("_db_init", "_p3_init", "_notes_init", "_listen_init", "_as_init", "_thoughts_init", "_agk_init"):
        getattr(h, f)()
    # 1. Von Anfang an da, alles gültig
    check([b["name"] for b in h.alx_befehle()] == ["Lockdown", "Silvester", "Abriegelung"], "Lockdown, Silvester, Abriegelung sind von Anfang an da")
    for v in h.ALX_VORLAGEN:
        b = h.alx_norm(v)
        check(len(b["schritte"]) == len(v["schritte"]) and h.alx_norm(b) == b, f"Vorlage {v['name']} ist gültig")

    # 2. Silvester: starten, melden, wieder wie vorher
    welt()
    r = await h.alx_start("silvester", "Alexa", "homeassistant", fern=True)
    await fertig("silvester")
    zu = next(b["entity_id"] for p, b in RUFE if p == "cover/close_cover")
    check(r["ok"] and set(zu) == {"cover.wohnen", "cover.bad", "cover.garage"} and "fan/turn_off" in dienste(), f"Silvester: Rollläden zu, Lüfter aus: {dienste()}")
    check("Fenster Küche" in SAGT[0] and "{" not in SAGT[0] and any("Fenster Küche" in p["text"] for p in PUSH), f"Offene Fenster werden gesagt und gemeldet: {SAGT}")
    z = h._alx_laeuft()["silvester"]
    check(z["bis"] > 0 and dt.datetime.fromtimestamp(z["bis"], h._tz()).strftime("%H:%M") == "08:00", "Endet von selbst um 08:00")
    await h.alx_start("silvester")
    await fertig("silvester")
    check(h._alx_laeuft()["silvester"]["vorher"] == z["vorher"], "Zweimal starten: der Zustand von vor dem ersten Mal bleibt")
    RUFE.clear()
    await h._alx_tick(dt.datetime.fromtimestamp(z["bis"] + 5, h._tz()))
    await fertig("silvester")
    check(("cover/set_cover_position", {"entity_id": "cover.wohnen", "position": 70}) in RUFE and "fan/turn_on" in dienste() and "silvester" not in h._alx_laeuft(), f"Danach alles wie vorher: {RUFE}")
    check(not any(b["entity_id"] == "cover.garage" and p != "cover/close_cover" for p, b in RUFE), "Das Tor geht nicht auf")

    # 3. Fehler halten den Rest nicht auf und stehen ehrlich da
    welt()
    WELT["kaputt"] = ("", {})
    await h.alx_start("silvester")
    await fertig("silvester")
    del WELT["kaputt"]
    l = h._kv_get("alexa_log")[0]
    check([s["ok"] for s in l["schritte"]] == [True, False, True, True] and any("klemmt" in p["text"] for p in PUSH), "Ein Fehler hält den Rest nicht auf, Push nennt den Grund")
    await h.alx_ende("silvester")
    await fertig("silvester")

    # 4. Beenden über Alexa: nur wenn freigegeben, sonst fragt das Handy. Schloss bleibt zu
    welt()
    await h.alx_start("abriegelung", "Alexa", "homeassistant", fern=True)
    await fertig("abriegelung")
    check(WELT["lock.haus"][0] == "locked", "Abriegelung schließt ab")
    PUSH.clear()
    r = await h.alx_ende("abriegelung", "Alexa", "homeassistant", fern=True)
    check(r.get("gefragt") and "abriegelung" in h._alx_laeuft() and PUSH[0]["actions"][0]["tool"] == "alexa_befehl_ja", "Beenden über Alexa fragt erst am Handy")
    k = PUSH[0]["actions"][0]
    alt = await h._push_knopf({"id": 1, "actions": [{**k, "args": {**k["args"], "bis": 1}}]}, 0, "handy")
    check(not alt["ok"] and "zu alt" in alt["text"], "Eine alte Frage gilt nicht mehr")
    await h._push_knopf({"id": 1, "actions": [k]}, 0, "handy")
    await fertig("abriegelung")
    check("abriegelung" not in h._alx_laeuft() and "lock/unlock" not in dienste() and WELT["lock.haus"][0] == "locked", "Ja am Handy beendet, aufgeschlossen wird nie")

    # 5. Was ein Schloss oder Tor öffnet, fragt bei Alexa nach, im Fenster nicht
    for sch in ({"art": "ha", "ziel": ["lock.haus"], "tun": "aufschliessen"}, {"art": "ha", "ziel": ["cover.garage"], "tun": "auf"}):
        welt()
        b = h.alx_speichern({"id": "heim", "name": "Heimkommen", "schritte": [sch]})
        r = await h.alx_start("heim", "Alexa", "homeassistant", fern=True)
        check(r.get("gefragt") and not RUFE, f"{sch['tun']}: über Alexa erst nach Ja")
        await h.alx_start("heim", "Fenster", "handy")
        await fertig("heim")
        check(len(RUFE) == 1, f"{sch['tun']}: im Fenster sofort")
    h.alx_speichern({**b, "schritte": [{"art": "ha", "ziel": ["alle:cover"], "tun": "auf"}]})
    welt()
    await h.alx_start("heim", "Alexa", "homeassistant", fern=True)
    await fertig("heim")
    check(RUFE and "cover.garage" not in RUFE[0][1]["entity_id"], "„Alle Rollläden auf“ lässt Tore zu")
    r = await h.tool_run("alexa_befehl_ja", {"id": "heim", "was": "starten"}, {"dev": "handy"})
    check(r.get("fehler"), "Den Ja-Knopf kann die KI nicht selbst drücken")

    # 6. Licht: Farbe nur für bunte Lampen, Show stellt zurück, auch beim Abbrechen
    welt()
    h.alx_speichern({"id": "kino", "name": "Kinoabend", "schritte": [{"art": "ha", "ziel": ["alle:light"], "tun": "an", "hell": 8, "farbe": "#FF0000"}], "ende": {"art": "zurueck", "alexa": True}})
    await h.alx_start("kino")
    await fertig("kino")
    check(RUFE == [("light/turn_on", {"entity_id": ["light.kueche"], "brightness_pct": 8, "rgb_color": [255, 0, 0]}), ("light/turn_on", {"entity_id": ["light.flur"], "brightness_pct": 8})], f"Farbe nur an bunte Lampen: {RUFE}")
    await h.alx_ende("kino")
    await fertig("kino")
    check(("light/turn_on", {"entity_id": "light.kueche", "brightness": 120, "rgb_color": [1, 2, 3]}) in RUFE and WELT["light.flur"][0] == "off", "Licht wieder wie vorher")
    h.alx_speichern({"id": "party", "name": "Party", "schritte": [{"art": "lichtshow", "ziel": ["alle:light"], "muster": "party", "dauer": 600}], "ende": {"art": "zurueck", "alexa": True}})
    await h.alx_start("party")
    await asyncio.sleep(0.15)
    await h.alx_ende("party")
    await fertig("party")
    check(len(RUFE) > 5 and WELT["light.kueche"][1]["rgb_color"] == [1, 2, 3], "Show bricht sofort ab, Lampen wie vorher")

    # 7. Lockdown mit Schlüssel: Alexa kann starten, aufheben nur mit Code. Woanders aufgehoben räumt auf
    welt()
    await h.alx_start("lockdown", "Alexa", "homeassistant", fern=True)
    await fertig("lockdown")
    check(h._cy_ld().get("an") and "lockdown" in h._alx_laeuft(), "Lockdown über Alexa läuft")
    h.cy_key_set("4711")
    r = await h.alx_ende("lockdown", "Handy", "handy")
    check("Schlüssel" in r.get("fehler", "") and h._cy_ld().get("an") and "lockdown" in h._alx_laeuft(), "Ohne Stimm-Schlüssel bleibt alles zu")
    await h.cy_lockdown_aus()
    st = h._alx_laeuft()["lockdown"]
    h._alx_laeuft_setzen("lockdown", {**st, "t": st["t"] - 100})
    await h._alx_tick()
    await fertig("lockdown")
    check("lockdown" not in h._alx_laeuft(), "An anderer Stelle aufgehoben: Befehl ist auch hier beendet")
    h._kv_set("cyber_key", {})

    # 8. Bedingungen, Uhr, Selbstaufruf
    b = h.alx_norm({"name": "Test", "schritte": [{"art": "pruefen"}], "bedingung": {"von": "22:00", "bis": "06:00", "tage": ["fr"]}})
    tz = h._tz()
    fr, mi = dt.datetime(2027, 1, 1, 23, 0, tzinfo=tz), dt.datetime(2027, 1, 6, 23, 0, tzinfo=tz)
    check(not await h.alx_sperre(b, fr) and await h.alx_sperre(b, mi) and await h.alx_sperre(b, fr.replace(hour=12)), "Zeit und Wochentag gelten")
    b["bedingung"] = {"von": "", "bis": "", "tage": [], "zuhause": "niemand"}
    check("niemand" in await h.alx_sperre(b, fr), "„Nur wenn niemand da ist“ gilt")
    si = next(x for x in h.alx_befehle() if x["id"] == "silvester")
    h.alx_speichern({**si, "auto": {**si["auto"], "an": True}})
    await h._alx_tick(dt.datetime(2027, 12, 30, 22, 0, tzinfo=tz))
    check("silvester" not in h._alx_laeuft(), "Am 30.12. startet nichts")
    await h._alx_tick(dt.datetime(2027, 12, 31, 22, 1, tzinfo=tz))
    check("silvester" in h._alx_laeuft(), "Am 31.12. um 22 Uhr startet Silvester von selbst")
    await fertig("silvester")
    await h.alx_ende("silvester")
    await fertig("silvester")
    await h._alx_tick(dt.datetime(2027, 12, 31, 22, 2, tzinfo=tz))
    check("silvester" not in h._alx_laeuft(), "Am selben Tag kein zweites Mal")
    h.alx_speichern({"id": "kreis", "name": "Kreislauf", "schritte": [{"art": "jarvis", "text": "Kreislauf"}]})
    await h.alx_start("kreis")
    await fertig("kreis")
    check("selbst" in h._kv_get("alexa_log")[0]["schritte"][0]["info"], "Ein Befehl kann sich nicht endlos selbst rufen")

    # 9. Ungültiges wird mit einem Satz abgewiesen
    for raw in ({"name": "", "schritte": [{"art": "pc"}]}, {"name": "X", "schritte": []}, {"name": "X", "schritte": [{"art": "push", "text": " "}]}, {"name": "X", "schritte": [{"art": "quatsch"}]},
                {"name": "lockdown", "schritte": [{"art": "pc"}]}, {"name": "X", "schritte": [{"art": "pc"}], "auto": {"an": True}}):
        try:
            h.alx_speichern(raw)
            check(False, f"abgewiesen: {raw}")
        except ValueError as exc:
            check(len(str(exc)) > 20, f"abgewiesen: {exc}")

    # 10. Sprache: eigene anlegen, starten, beenden
    async def sag(t, dev="handy"):
        r = await h._alx_nl(t, dev)
        return r and r["say"]
    r = await sag("Erstelle einen Alexa-Befehl Leseabend: Rollläden zu, alle Lichter aus, warte 1 Sekunde, sag: Viel Spaß")
    b = h.alx_finde("Leseabend")
    check(b and [s["art"] for s in b["schritte"]] == ["ha", "ha", "warten", "ansage"] and "angelegt" in r, f"Eigenen Befehl per Sprache anlegen: {r}")
    welt()
    check("gestartet" in await sag("Jarvis, starte Leseabend"), "„Starte Leseabend“")
    check("beendet" in await sag("Leseabend beenden"), "„Leseabend beenden“")
    await fertig(b["id"])
    check(await sag("Lockdown") is None, "Unveränderter Lockdown bleibt beim Sicherheits-Protokoll")
    for t in ("Was ist ein Leseabend?", "Leseabend aus", "Wie wird das Wetter an Silvester", "Silvester?", "Mach das Licht an"):
        check(await sag(t) is None, f"„{t}“ startet nichts")
    check("Silvester" in await sag("Welche Alexa-Befehle gibt es?") and (await h._alx_nl("Öffne die Alexa-Befehle", "handy"))["show"]["url"] == "/j/alexa/fenster", "Liste und Fenster per Sprache")
    r = await h.phase2_intent("Leseabend", "discord")
    check(b["id"] not in h._alx_laeuft(), "Über Discord geht es nicht")

    # 11. HTTP wie aus dem Fenster und aus Home Assistant
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=h.app, client=("127.0.0.1", 1)), base_url="http://127.0.0.1") as c:
        ha = {"x-jarvis-device": "homeassistant"}
        j = (await c.get("/j/alexa/szenen", headers=ha)).json()["szenen"]
        n = {(x["name"], x["was"]) for x in j}
        check(("Lockdown", "start") in n and ("Silvester beenden", "beenden") in n and not any(x == "Lockdown beenden" for x, _ in n), f"Szenen für Alexa: {sorted(x for x, _ in n)}")
        check((await c.post("/j/alexa", json={"aktion": "speichern", "befehl": {"name": "Y", "schritte": [{"art": "pc"}]}}, headers=ha)).status_code == 403, "Home Assistant kann Befehle nicht ändern")
        await c.post("/j/alexa", json={"aktion": "ha_stand", "szenen": {"befehl-lockdown-start": "scene.lockdown"}}, headers=ha)
        j = (await c.get("/j/alexa")).json()
        check(j["ha"]["szenen"] and len(j["befehle"]) >= 6 and all(len(b["kurz"]) == len(b["schritte"]) for b in j["befehle"]), "Übersicht")
        j = (await c.get("/j/alexa/geraete")).json()
        check({e["id"] for e in j["echos"]} == {"notify.echo", "dienst:alexa_media_bad"} and any(g["id"] == "light.kueche" for g in j["geraete"]), f"Auswahl: {j['echos']}")
        welt()
        r = (await c.post("/j/alexa", json={"aktion": "probe", "befehl": h.ALX_VORLAGEN[2]})).json()
        check(len(r["schritte"]) == 5 and "Wohnzimmer" in r["schritte"][0]["info"] and not RUFE and not PUSH and not SAGT, "Trockenlauf schaltet nichts")
        r = await c.post("/j/alexa", json={"aktion": "schalter", "id": "silvester", "an": False})
        r = await c.post("/j/alexa", json={"aktion": "start", "id": "silvester"}, headers=ha)
        check(r.status_code == 409 and "ausgeschaltet" in PUSH[0]["text"], "Ausgeschaltet: Alexa startet nichts, der Grund kommt als Push")
        r = await c.post("/j/alexa", json={"aktion": "loeschen", "id": "silvester"})
        r2 = await c.post("/j/alexa", json={"aktion": "zurueckholen", "id": "silvester"})
        check(r.status_code == r2.status_code == 200 and h.alx_finde("Silvester"), "Löschen und zurückholen")
        r = await c.post("/j/alexa", json={"aktion": "vorlage", "id": "ablieferung"})
        check(r.status_code == 200 and (await c.post("/j/alexa", json={"aktion": "vorlage", "id": "ablieferung"})).status_code == 409, "Vorlage übernehmen, nicht doppelt")
        check("Eigenen Befehl erstellen" in (await c.get("/j/alexa/fenster")).text and (await c.post("/j/alexa", json=[1])).status_code == 400, "Fenster da, Unsinn abgewiesen")


def szenen():
    """scene.py mit nachgebautem Home Assistant (das echte ist für die CI zu groß)."""
    def mod(name, **kw):
        m = types.ModuleType(name)
        m.__dict__.update(kw)
        m.__path__ = []
        sys.modules[name] = m
        return m

    class Scene:
        hass = None
        entity_id = None

        async def async_added_to_hass(self):
            pass

        def async_write_ha_state(self):
            geschrieben.append(self._attr_name)
    geschrieben, frei, eintraege, rufe = [], [], {}, []
    Fehler = type("Fehler", (Exception,), {})
    for n in ("homeassistant", "homeassistant.components", "homeassistant.components.homeassistant", "homeassistant.helpers"):
        mod(n)
    mod("homeassistant.components.homeassistant.exposed_entities", async_expose_entity=lambda hs, a, e, an: frei.append((a, e, an)))
    mod("homeassistant.components.scene", Scene=Scene)
    mod("homeassistant.config_entries", ConfigEntry=object)
    mod("homeassistant.core", HomeAssistant=object)
    mod("homeassistant.exceptions", HomeAssistantError=Fehler)
    reg = types.SimpleNamespace(async_remove=lambda e: eintraege.pop(next(k for k, v in eintraege.items() if v == e)), async_get_entity_id=lambda d, p, u: eintraege.get(u))
    sys.modules["homeassistant.helpers"].entity_registry = mod("homeassistant.helpers.entity_registry", async_get=lambda hs: reg, async_entries_for_config_entry=lambda r, i: [
        types.SimpleNamespace(unique_id=k, entity_id=v) for k, v in eintraege.items()])
    mod("homeassistant.helpers.entity_platform", AddEntitiesCallback=object)
    mod("homeassistant.helpers.event", async_track_time_interval=lambda *a: None)
    mod("jx")
    JF = type("JarvisError", (Exception,), {})
    mod("jx.api", JarvisError=JF)
    mod("jx.const", device_info=lambda e: {})
    sp = iu.spec_from_file_location("jx.scene", ROOT / "custom_components" / "jarvis" / "scene.py")
    m = iu.module_from_spec(sp)
    sp.loader.exec_module(m)
    antwort = [{"szenen": [{"id": "lockdown", "name": "Lockdown", "was": "start"}, {"id": "b-1", "name": "Kino", "was": "start"}]}]

    class Client:
        async def get_json(self, pfad, **kw):
            if isinstance(antwort[0], Exception):
                raise antwort[0]
            return antwort[0]

        async def post_json(self, pfad, body):
            rufe.append(body)
    e = types.SimpleNamespace(entry_id="x", title="Jarvis", runtime_data=Client())
    eintraege["x-befehl-b-1-start"] = "scene.kino"   # schon bekannt: Freigabe nicht anfassen
    da = []

    def add(neu):
        for s in neu:
            s.hass = 1
            s.entity_id = eintraege.setdefault(s._attr_unique_id, "scene." + s._attr_name.lower())
            da.append(s)
            asyncio.get_running_loop().create_task(s.async_added_to_hass())

    async def lauf():
        b = m.Befehle(None, e, add)
        await b.abgleichen()
        await asyncio.sleep(0)
        check([s._attr_name for s in da] == ["Lockdown", "Kino"] and frei == [("cloud.alexa", "scene.lockdown", True)], f"Szenen angelegt, nur neue für Alexa freigegeben: {frei}")
        await da[0].async_activate()
        check({"aktion": "start", "id": "lockdown"} in rufe, "Szene startet den Befehl")
        for a in (JF("weg"), {}, {"detail": "nicht angemeldet"}):
            antwort[0] = a
            await b.abgleichen()
        check(len(eintraege) == 2, "Jarvis nicht erreichbar: keine Szene verschwindet")
        antwort[0] = {"szenen": [{"id": "lockdown", "name": "Abschottung", "was": "start"}]}
        await b.abgleichen()
        check(list(eintraege.values()) == ["scene.lockdown"] and geschrieben == ["Abschottung"] and len(da) == 2, "Gelöschter Befehl verschwindet, neuer Name kommt an")
        check(rufe[-1] == {"aktion": "ha_stand", "szenen": {"befehl-lockdown-start": "scene.lockdown"}}, "Jarvis erfährt, was angelegt ist")
    asyncio.run(lauf())
    v = json.loads((ROOT / "custom_components" / "jarvis" / "manifest.json").read_text(encoding="utf-8"))["version"]
    check(tuple(map(int, v.split("."))) >= (1, 9, 0), "Integration hat eine neue Version")


if "--server" in sys.argv:  # für tests/alexa_befehle_fenster_test.js: echtes Fenster, nachgebautes Home Assistant
    import uvicorn
    welt()

    @h.app.middleware("http")
    async def _rufe(req, weiter):
        from fastapi.responses import JSONResponse
        return JSONResponse(RUFE) if req.url.path == "/test/rufe" else await weiter(req)
    uvicorn.run(h.app, host="127.0.0.1", port=int(sys.argv[-1]), log_level="warning")
    os._exit(0)
asyncio.run(main())
szenen()
print(f"\n{len(fehler)} Fehler" if fehler else "\nAlles OK")
sys.stdout.flush()
os._exit(1 if fehler else 0)
