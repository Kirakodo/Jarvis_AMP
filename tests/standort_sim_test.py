"""Standort simulieren: Position auf Routen (einmal, Runde, hin und zurück, Pause, Tempo), Orte/Routen speichern,
GPX lesen/schreiben, HTTP-Endpunkte je Gerät, Werkzeuge mit Geräte-Auswahl (Handy/PC/Name) und die Sprache ohne Fenster.
Kein Netz nötig (Orte als „lat, lon“ oder gespeichert, Routen mit geraden Linien).
Aufruf: python tests/standort_sim_test.py
"""
import asyncio
import os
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
tmp = Path(tempfile.mkdtemp(prefix="hud-gs-"))
shutil.copy2(ROOT / "server" / "hud" / "hud_server.py", tmp / "hud_server.py")
(tmp / "autoupdate.flag").write_text("0", encoding="ascii")
for k in [k for k in os.environ if k.startswith(("JARVIS_", "OPENJARVIS_"))]:
    os.environ.pop(k)
os.chdir(tmp)
sys.path.insert(0, str(tmp))
import hud_server as h  # noqa: E402
import httpx  # noqa: E402

fehler = []


def check(ok, msg):
    print(("OK   " if ok else "FEHL ") + str(msg)[:300])
    if not ok:
        fehler.append(str(msg)[:300])


async def main():
    h._db_init()
    h._notes_init()
    h._listen_init()
    h._p3_init()
    tr = httpx.ASGITransport(app=h.app)
    PC, HANDY = "pc-test1234", "handy-test5678"
    c = httpx.AsyncClient(transport=tr, base_url="http://test", headers={"X-Jarvis-Device": PC})
    ch = httpx.AsyncClient(transport=tr, base_url="http://test", headers={"X-Jarvis-Device": HANDY})
    now = time.time()
    h._devices[PC] = {"seen": now, "name": "Büro-PC"}
    h._devices[HANDY] = {"seen": now - 5, "name": "S26"}

    # ---------- Standard-Ort: Nuthetal, solange nichts gemessen ist ----------
    check(h._standort()["label"] == "Nuthetal" and h._standort_echt() is None, "Ohne Standort: Nuthetal")
    h._kv_set("location", {"lat": 52.52, "lon": 13.405, "label": "Berlin"})
    check(h._standort()["label"] == "Nuthetal", "Alter Eintrag ohne Zeit (kann geraten sein): Nuthetal")
    for d in ({}, {"acc": 25000}, {"acc": "x"}):
        await c.post("/j/location", json={"lat": 52.52, "lon": 13.405, "label": "Berlin", **d})
        check(h._standort()["label"] == "Nuthetal", f"Geratener Ort zählt nicht {d}")
    await c.post("/j/location", json={"lat": 53.55, "lon": 9.99, "label": "Hamburg", "acc": 40})
    check(h._standort()["label"] == "Hamburg", "Gemessener Ort zählt")
    wo = []

    async def wetter(loc=None):
        wo.append((loc or h._standort())["label"])
        return {"temp": 1, "place": wo[-1]}
    echt, h._widget_weather = h._widget_weather, wetter
    await c.get("/j/spot/face")
    await c.get("/j/spot/face?lat=48.1&lon=11.5&ort=Muenchen")
    await c.get("/j/widget")
    check(wo == ["Nuthetal", "Muenchen", "Hamburg"], f"Echo bleibt zu Hause, Handy-Widget geht mit {wo}")
    h._widget_weather = echt
    h._kv_set("location", {**h._kv_get("location"), "t": time.time() - 13 * 3600})
    check(h._standort()["label"] == "Nuthetal", "Nach 12 Stunden wieder Nuthetal")
    h._kv_set("location", {})

    # ---------- Rechnen ----------
    a, b = [52.0, 13.0], [52.0, 13.01]
    d = h._gs_dist(a, b)
    check(680 < d < 690, f"Abstand 0,01° Länge bei 52° ≈ 685 m: {d:.0f}")
    pts = [[52.0, 13.0], [52.0, 13.01], [52.01, 13.01]]
    L = h._gs_len(pts)
    r = {"id": "r1", "name": "Test", "pts": pts}
    t0 = 1000.0
    cfg = {"an": True, "art": "route", "route_id": "r1", "kmh": 36.0, "modus": "einmal", "t0": t0, "start_m": 0, "pause_t": 0}  # 10 m/s
    p = h._gs_pos(cfg, r, t0 + 34.25)
    check(abs(p["lat"] - 52.0) < 1e-6 and 13.0049 < p["lon"] < 13.0051, f"Einmal: nach 342 m halb auf Teil 1: {p}")
    p = h._gs_pos(cfg, r, t0 + 10000)
    check(p["fertig"] and abs(p["lat"] - 52.01) < 1e-6 and p["kmh"] == 0, f"Einmal: am Ziel angekommen, steht: {p}")
    cfg2 = dict(cfg, modus="runde")
    total_r = h._gs_len(h._gs_path(r, "runde"))
    check(total_r > L + 1000, f"Runde: Rückweg zum Start zählt mit ({total_r:.0f} > {L:.0f})")
    p = h._gs_pos(cfg2, r, t0 + (total_r + 10) / 10)
    check(p["runde"] == 2 and not p["fertig"] and p["gelaufen_m"] < 20, f"Runde: zweite Runde beginnt am Start: {p}")
    cfg3 = dict(cfg, modus="hin_zurueck")
    p = h._gs_pos(cfg3, r, t0 + (L + 100) / 10)
    check(abs(p["gelaufen_m"] - (L - 100)) < 2, f"Hin und zurück: 100 m nach dem Ziel wieder auf dem Rückweg: {p}")
    # Pause und Tempo: Anker neu setzen, Strecke bleibt
    h._kv_set("geosim", {"orte": [], "routen": [dict(r, m=round(L))], "geraete": {PC: dict(cfg, t0=time.time() - 50)}})
    s1 = h._gs_strecke(h._gs_load()["geraete"][PC])
    h.gs_pause(PC, True)
    time.sleep(0.05)
    g = h._gs_load()["geraete"][PC]
    check(g["pause_t"] and abs(h._gs_strecke(g) - s1) < 2 and h._gs_pos(g, r)["pause"], "Pause hält die Position fest")
    t_weiter = time.time()      # vor dem Aufruf: Die Route läuft schon weiter, während er noch speichert
    h.gs_pause(PC, False)
    g = h._gs_load()["geraete"][PC]
    check(not g["pause_t"] and abs(g["start_m"] - s1) < 2, "Weiter: läuft ab der Pausenstelle")
    h.gs_tempo(PC, 5)
    # Zwischen „weiter“ und Tempo-Wechsel läuft die Route echt mit 10 m/s weiter; auf langsamen CI-Rechnern
    # (Windows) dauert das schon mal > 0,3 s. Toleranz darum aus der echten Zeit statt fest 3 m.
    lauf = 10 * (time.time() - t_weiter)
    g = h._gs_load()["geraete"][PC]
    check(g["kmh"] == 5 and -2 < g["start_m"] - s1 < lauf + 3, f"Tempo ändern: gleiche Stelle, neues Tempo ({g['start_m'] - s1:.1f} m, erlaubt {lauf + 3:.1f})")
    h.gs_aus(PC)

    # ---------- Orte, GPX ----------
    o = h.gs_ort_speichern("Büro", 52.52, 13.405, "Alexanderplatz, Berlin")
    check(o["id"].startswith("o-") and h._gs_load()["orte"][0]["name"] == "Büro", "Ort speichern")
    o2 = h.gs_ort_speichern("büro", 52.53, 13.41)
    check(len(h._gs_load()["orte"]) == 1 and o2["lat"] == 52.53, "Gleicher Name: Ort wird aktualisiert, nicht doppelt")
    facts = h._q("SELECT text FROM facts WHERE source=?", (h._GSG,))
    check(any("Büro" in f["text"] for f in facts), f"Ort steht im Gedächtnis: {facts[:1]}")
    g = await h._gs_geocode("52.1, 13.2")
    check(g and g["lat"] == 52.1 and g["lon"] == 13.2, f"Geocode „lat, lon“: {g}")
    g = await h._gs_geocode("büro")
    check(g and g["lat"] == 52.53 and g["label"] == "Büro", f"Geocode: gespeicherter Ort per Name: {g}")
    gpx = '<gpx><trk><trkseg><trkpt lat="52.0" lon="13.0"/><trkpt lon="13.001" lat="52.001"><ele>3</ele></trkpt><trkpt lat="52.002" lon="13.002"/></trkseg></trk></gpx>'
    check(len(h._gs_gpx(gpx)) == 3, f"GPX lesen (beide Attribut-Reihenfolgen): {h._gs_gpx(gpx)}")

    # ---------- HTTP ----------
    j = (await c.post("/j/geosim", json={"aktion": "gpx", "name": "Hunderunde", "text": gpx})).json()
    check(j.get("ok") and j["route"]["m"] > 200, f"GPX einlesen über HTTP: {j}")
    rid = j["route"]["id"]
    gx = await c.get(f"/j/geosim/route/{rid}/gpx")
    check(gx.status_code == 200 and gx.text.count("<trkpt") == 3 and "Hunderunde" in gx.text, "Route als GPX herunterladen")
    j = (await c.post("/j/geosim", json={"aktion": "route_speichern", "name": "Karte", "pts": [[52, 13], [52.001, 13.001], ["x", 1]], "weg": "gerade"})).json()
    check(j.get("ok") and j["route"]["m"] > 100, f"Route von der Karte speichern (kaputte Punkte fallen weg): {j}")
    j = (await c.post("/j/geosim", json={"aktion": "route_speichern", "name": "Einzeln", "pts": [[52, 13]]})).json()
    check(j.get("fehler"), f"Route mit einem Punkt: Fehler: {j}")
    j = (await c.post("/j/geosim", json={"aktion": "ort_setzen", "lat": 48.137, "lon": 11.575, "label": "München"})).json()
    check(j.get("ok") and "München" in j["meldung"], f"PC auf Ort setzen: {j}")
    me = (await c.get("/j/geosim/me")).json()
    check(me["an"] and me["pos"]["lat"] == 48.137 and me["cfg"]["art"] == "ort", f"/me am PC: {me}")
    me = (await ch.get("/j/geosim/me")).json()
    check(not me["an"], "Handy bleibt echt (Simulation gilt je Gerät)")
    j = (await c.post("/j/geosim", json={"aktion": "route_starten", "geraet": HANDY, "route_id": rid, "kmh": 6, "modus": "runde", "systemweit": True})).json()
    check(j.get("ok"), f"Route vom PC aus aufs Handy legen: {j}")
    me = (await ch.get("/j/geosim/me")).json()
    check(me["an"] and me["route"]["id"] == rid and len(me["route"]["pts"]) == 4 and me["cfg"]["systemweit"], f"Handy bekommt Route (Runde schließt den Kreis), systemweit: {me.get('cfg')}")
    ov = (await c.get("/j/geosim")).json()
    # Kartenkacheln über den Server (freie OSM-Kacheln, Zwischenspeicher): ohne Netz aus dem Speicher
    png = b"\x89PNG\r\n\x1a\n" + b"x" * 40
    kf = h._KARTE_DIR / "3" / "4" / "2.png"; kf.parent.mkdir(parents=True, exist_ok=True); kf.write_bytes(png)
    r = await c.get("/j/karte/3/4/2.png")
    check(r.status_code == 200 and r.content == png and r.headers["content-type"] == "image/png", f"Kachel aus Zwischenspeicher: {r.status_code}")
    r = await c.get("/j/karte/3/12/2.png")
    check(r.status_code == 200 and r.content == png, f"Kachel x läuft um die Welt (12 -> 4): {r.status_code}")
    r = await c.get("/j/karte/3/4/9.png")
    check(r.status_code == 404, f"Kachel außerhalb: {r.status_code}")
    _src = h._KARTE_SRC; h._KARTE_SRC = ["http://127.0.0.1:9/{z}/{x}/{y}.png"]
    r = await c.get("/j/karte/5/1/1.png")
    check(r.status_code == 502, f"Kachel ohne Netz und ohne Speicher: {r.status_code}")
    h._KARTE_SRC = _src
    check(ov["me"] == PC and len(ov["geraete"]) == 2 and any(x["id"] == HANDY for x in ov["devs"]), "Übersicht: Geräte, Simulationen")
    check(all("pts" not in x for x in ov["routen"]), "Übersicht schickt keine langen Punktlisten")
    j = (await c.post("/j/geosim", json={"aktion": "pause", "geraet": HANDY})).json()
    check(j.get("ok") and "pausiert" in j["meldung"], f"Pause per Fenster: {j}")
    j = (await c.post("/j/geosim", json={"aktion": "pause"})).json()
    check(j.get("fehler"), "Pause am PC (steht auf Ort): Fehler")
    ev = h._q("SELECT data FROM events WHERE type='geosim' ORDER BY id DESC LIMIT 1", one=True)
    check(ev and HANDY in ev["data"], "Ereignis geosim für das Handy (HUD lädt neu)")

    # ---------- Werkzeuge + Geräte-Auswahl ----------
    check(h._gs_dev("", PC) == PC and h._gs_dev("handy", PC) == HANDY and h._gs_dev("pc", HANDY) == PC, "Geräte: hier/Handy/PC")
    check(h._gs_dev("Büro-PC", HANDY) == PC and h._gs_dev("s26", PC) == HANDY, "Geräte: nach Name")
    check(h._gs_dev("", "telefon") == HANDY, "Vom Telefon/HA aus: das Handy")
    ctx = {"dev": PC, "origin": "test"}
    r = await h.tool_run("standort_sim_ort", {"ort": "Büro", "geraet": "handy"}, ctx)
    check("Büro" in r.get("meldung", "") and h._gs_load()["geraete"][HANDY]["art"] == "ort", f"Werkzeug Ort aufs Handy: {r}")
    r = await h.tool_run("standort_sim_route", {"route": "hunde", "tempo": "joggen", "modus": "hin und zurück"}, ctx)
    g = h._gs_load()["geraete"][PC]
    check(g["art"] == "route" and g["kmh"] == 10 and g["modus"] == "hin_zurueck", f"Werkzeug Route (Teilname, joggen, hin/zurück): {r}")
    r = await h.tool_run("standort_sim_route", {"route": "gibtsnicht"}, ctx)
    check("Hunderunde" in r.get("fehler", ""), f"Unbekannte Route nennt die vorhandenen: {r}")
    r = await h.tool_run("standort_sim_steuern", {"aktion": "tempo", "tempo": "12 km/h"}, ctx)
    check(h._gs_load()["geraete"][PC]["kmh"] == 12, f"Tempo per Werkzeug: {r}")
    r = await h.tool_run("standort_sim_status", {"geraet": "alle"}, ctx)
    check("Büro-PC" in r["meldung"] and "S26" in r["meldung"], f"Status alle: {r['meldung']}")
    r = await h.tool_run("standort_route_anlegen", {"name": "Weg", "punkte": ["52.0, 13.0", "Büro"], "weg": "gerade"}, ctx)
    check("angelegt" in r.get("meldung", ""), f"Route aus Orten anlegen (Luftlinie): {r}")
    r = await h.tool_run("standort_sim_aus", {"geraet": "alle"}, ctx)
    check("(2)" in r.get("meldung", "") and not h._gs_load()["geraete"], f"Alle aus: {r}")
    j = (await c.post("/j/geosim", json={"aktion": "route_loeschen", "id": rid})).json()
    check(j.get("ok") and not h._gs_route(h._gs_load(), rid), "Route löschen")

    # ---------- Sprache ----------
    def tl(t):
        x = h.gs_nl(t)
        return x["tool"] if isinstance(x, dict) and x.get("tool") else x
    s = tl("Simuliere meinen Standort in Paris")
    check(s == ("standort_sim_ort", {"ort": "Paris"}), f"Sprache Ort: {s}")
    s = tl("Setz mich nach Hamburg auf dem Handy")
    check(s and s[0] == "standort_sim_ort" and s[1]["ort"] == "Hamburg" and s[1]["geraet"].lower() == "handy", f"Sprache Ort + Gerät: {s}")
    s = tl("Starte die Route Hunderunde mit 6 km/h im Kreis")
    check(s and s[0] == "standort_sim_route" and s[1]["route"] == "Hunderunde" and "6" in s[1]["tempo"] and "kreis" in s[1]["modus"].lower(), f"Sprache Route: {s}")
    check(h._gs_modus(s[1]["modus"]) == "runde" and h._gs_kmh(s[1]["tempo"]) == 6.0, "Modus/Tempo aus der Sprache")
    s = tl("Lauf die Route Arbeitsweg")
    check(s and s[0] == "standort_sim_route" and s[1]["route"] == "Arbeitsweg", f"Sprache Route kurz: {s}")
    s = tl("Standort-Simulation aus")
    check(s and s[0] == "standort_sim_aus", f"Sprache aus: {s}")
    s = tl("Beende die GPS-Simulation auf dem PC")
    check(s and s[0] == "standort_sim_aus" and s[1].get("geraet", "").lower() == "pc", f"Sprache aus + Gerät: {s}")
    s = tl("Wo bin ich?")
    check(s and s[0] == "standort_sim_status", f"Sprache wo bin ich: {s}")
    s = tl("Merk dir den Ort Oma: Hauptstraße 5, Kiel")
    check(s and s[0] == "standort_ort_speichern" and s[1]["name"] == "Oma" and "Kiel" in s[1]["ort"], f"Sprache Ort merken: {s}")
    s = tl("Leg eine Route Bäcker an von Zuhause über Park nach Bäckerei")
    check(s and s[0] == "standort_route_anlegen" and s[1]["punkte"] == ["Zuhause", "Park", "Bäckerei"], f"Sprache Route anlegen: {s}")
    s = tl("Pausiere die Route")
    check(s and s[1] == {"aktion": "pause"}, f"Sprache Pause: {s}")
    s = tl("Öffne Standort simulieren")
    check(s and s[0] == "standort_sim_zeigen", f"Sprache Fenster: {s}")
    s = tl("Setz das Tempo der Route auf joggen")
    check(s and s[1] == {"aktion": "tempo", "tempo": "joggen"}, f"Sprache Tempo: {s}")
    for t in ("Pausiere die Simulation", "Setz das Tempo der Simulation auf 3", "Simulation aus", "Simulation weiter"):
        check(tl(t) is None, f"Simulationen (Sim-KIs) bleiben unberührt: {t}")
    for t in ("Wie wird das Wetter in Paris?", "Starte die Musik", "Setz einen Timer auf 5 Minuten", "Wo ist der Schlüssel?"):
        check(tl(t) is None, f"Kein Treffer: {t}")
    out = await h.phase2_intent("Setz mich nach 50.0, 8.0", PC)
    check(out and out.get("handled") and h._gs_load()["geraete"][PC]["lat"] == 50.0, f"Ganzer Weg über phase2_intent: {out}")

    await c.aclose()
    await ch.aclose()


asyncio.run(main())
print(f"\n{'ALLES OK' if not fehler else f'{len(fehler)} FEHLER'}")
sys.exit(1 if fehler else 0)
