"""Cyber-Protokoll Teil 3 „Lage“ (Sven, 14.12.): Krypto-Wächter, Biosignal, Acumen-Modus, Digitaler Zwilling (NeonPlan 3D),
Tresor, Einsatz-Briefing. Mit nachgebautem Home Assistant, Kursdienst und Bild-Modell. Aufruf: python tests/cyber_lage_test.py
"""
import asyncio
import base64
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
tmp = Path(tempfile.mkdtemp(prefix="cyberlage-"))
shutil.copy2(ROOT / "server" / "hud" / "hud_server.py", tmp / "hud_server.py")
(tmp / "autoupdate.flag").write_text("0", encoding="ascii")
for k in [k for k in os.environ if k.startswith(("JARVIS_", "OPENJARVIS_"))]:
    os.environ.pop(k)
os.environ.update({"JARVIS_HUD_PASSWORD": "x", "JARVIS_EVENT_LOG": str(tmp / "events.log"), "JARVIS_DATA_DIR": str(tmp / "data"),
                   "HF_HUB_OFFLINE": "1"})
os.chdir(tmp)
sys.path.insert(0, str(tmp))
import hud_server as h  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

fehler = []


def check(ok, msg):
    print(("ok   " if ok else "FEHL ") + msg)
    if not ok:
        fehler.append(msg)


CALLS, PUSH = [], []
NOW = h._dt.datetime.now(h._dt.timezone.utc).isoformat()
STATES = [
    {"entity_id": "sensor.pixel_watch_heart_rate", "state": "72", "last_updated": NOW, "attributes": {"unit_of_measurement": "bpm", "friendly_name": "Uhr Puls"}},
    {"entity_id": "sensor.pixel_watch_resting_heart_rate", "state": "58", "last_updated": NOW, "attributes": {"unit_of_measurement": "bpm"}},
    {"entity_id": "light.wohnzimmer", "state": "on", "attributes": {"friendly_name": "Wohnzimmer Licht", "brightness": 200, "rgb_color": [255, 200, 120]}},
    {"entity_id": "light.kueche", "state": "off", "attributes": {"friendly_name": "Küche Licht"}},
    {"entity_id": "media_player.wohnzimmer_tv", "state": "playing", "attributes": {"friendly_name": "Wohnzimmer TV", "media_title": "Tagesschau"}},
    {"entity_id": "binary_sensor.fenster_kueche", "state": "on", "attributes": {"friendly_name": "Fenster Küche", "device_class": "window"}},
    {"entity_id": "sensor.temp_wohnzimmer", "state": "21.5", "attributes": {"unit_of_measurement": "°C"}},
]
BUILDING = {"revision": 7, "building": {"floors": [{"id": "eg", "name": "Erdgeschoss", "elevation": 0, "rooms": [
    {"id": "wz", "name": "Wohnzimmer", "points": [[0, 0], [5, 0], [5, 4], [0, 4]], "climate": {"temperature": "sensor.temp_wohnzimmer"}},
    {"id": "ku", "name": "Küche", "points": [[5, 0], [8, 0], [8, 4], [5, 4]]}],
    "openings": [{"room_id": "ku", "edge": 1, "offset": 2, "width": 1.2, "type": "window", "contact": "binary_sensor.fenster_kueche"},
                 {"room_id": "wz", "edge": 0, "offset": 1, "width": 0.9, "type": "door"}],
    "walls": [{"a": [0, 0], "b": [8, 0]}],
    "placements": [{"entity_id": "light.wohnzimmer", "x": 2, "z": 2}, {"entity_id": "light.kueche", "x": 6, "z": 2},
                   {"entity_id": "media_player.wohnzimmer_tv", "x": 1, "z": 3}, {"entity_id": "switch.geheim", "x": 1, "z": 1, "marker": "never"}],
    "furniture": []}]}}
WS = []


async def fake_req(method, path, body=None, timeout=15.0):
    CALLS.append((method, path, body))
    return []


async def fake_states(force=False):
    return STATES


async def fake_ws(msg, timeout=20.0):
    WS.append(msg)
    if msg.get("type") == "neonplan3d/building/get":
        return BUILDING
    return []


def fake_push(text, title="Jarvis", level="info", url="", kind="sonstiges", quiet=False, actions=None):
    PUSH.append((text, title, kind, actions))
    return True, ""


KURSE = {"bitcoin": {"eur": 90000.0, "ch24": 2.5}, "ethereum": {"eur": 3000.0, "ch24": -11.2}}


async def fake_kurse(ids):
    return {i: dict(KURSE[i], t=time.time()) for i in ids if i in KURSE}


async def fake_saldo(addr):
    return 0.25


VISION = []


async def fake_vision(raw, mime, prompt="", max_tokens=2500, local_only=False):
    VISION.append(prompt)
    return ('{"objekte":[{"name":"Fernseher","box":[100,100,500,400],"text":"LG","sicher":0.9},'
            '{"name":"Person","box":[600,100,800,900],"sicher":0.9},{"name":"Lampe","box":[850,50,950,300],"sicher":0.7}],"ort":"Wohnzimmer"}', "lokal")


h.ha_req, h.ha_states, h.ha_ws, h.push_app = fake_req, fake_states, fake_ws, fake_push
h._ha_ready = lambda s=None: True
h.cy_kurse, h.cy_btc_saldo, h.vision_describe = fake_kurse, fake_saldo, fake_vision


async def fake_wx():
    return "8 Grad, bewölkt"
h._wx_brief = fake_wx
L = asyncio.new_event_loop()


def run(coro):
    return L.run_until_complete(coro)


async def say(text, dev="pc1"):
    return await h.phase2_intent(text, dev)


with TestClient(h.app) as cl:
    hd = {"X-Jarvis-Device": "pc1"}
    cl.auth = ("jarvis", "x")
    h._devices["pc1"] = {"seen": time.time(), "mode": "pc", "name": "PC Büro"}

    # 1) Krypto: Bestand per Sprache, Portfolio, Ausschlag-Push, Preisgrenze, Wallet
    r = run(say("Ich habe 0,5 Bitcoin"))
    check(r and "Bitcoin" in r.get("say", "") and h.cy_krypto_conf()["portfolio"][0]["menge"] == 0.5, f"„Ich habe 0,5 Bitcoin“ ({(r or {}).get('say', '')[:60]})")
    run(say("Ich habe 2 eth"))
    r = run(say("Wie steht mein Krypto-Portfolio?"))
    check("51.000" in r["say"] and "Ethereum" in r["say"], f"Portfolio-Wert ({r['say'][:90]})")
    r = run(say("Wie steht Bitcoin?"))
    check("90.000" in r["say"] and "+2,5 %" in r["say"], f"Einzelkurs ({r['say'][:70]})")
    res = run(h.tool_run("cyber_krypto_eintragen", {"coin": "btc", "grenze": "85000", "richtung": "unter"}, {"dev": "pc1", "person": "", "origin": "test"}))
    check("unter" in res.get("meldung", ""), "Preis-Alarm eintragen")
    PUSH.clear()
    m = run(h.cy_krypto_tick())
    check(len(m) == 1 and "Ethereum fällt" in m[0] and PUSH, f"Ausschlag ≥ 8 % -> Push ({m})")
    check(run(h.cy_krypto_tick()) == [], "Nicht doppelt melden")
    KURSE["bitcoin"]["eur"] = 84000.0
    m = run(h.cy_krypto_tick())
    check(m and "unter" in m[0] and not h.cy_krypto_conf()["grenzen"], "Preisgrenze -> Push, danach weg")
    r = cl.post("/j/cyber/lage", json={"aktion": "krypto_conf", "portfolio": [{"coin": "btc", "menge": "0", "wallet": "bc1qar0srrr7xfkvy5l643lydnw9re59gtzzwf5mdq"}],
                                        "grenzen": [], "an": True, "alarm_pct": 8}, headers=hd).json()
    p = run(h.cy_portfolio())
    check(p["zeilen"][0]["menge"] == 0.25, "BTC-Wallet: Bestand wird gelesen")
    r = cl.post("/j/cyber/lage", json={"aktion": "krypto_conf", "portfolio": [{"coin": "quatschcoin", "menge": 1}]}, headers=hd).json()
    check("unbekannt" in str(r.get("fehler")), "Unbekannte Münze abgelehnt")

    # 2) Betrug/Phishing
    r = h.cy_krypto_pruefen("Ihr Konto wird gesperrt! Bitte sofort verifizieren: https://coinbase-verify.support/login")
    check(r["stufe"] == 3 and any("coinbase" in g for g in r["gruende"]), "Gefälschte Börsen-Seite erkannt")
    check(h.cy_krypto_pruefen("Gib deine 12 Wörter Seed Phrase ein")["stufe"] == 3, "Seed-Phrase-Frage erkannt")
    check(h.cy_krypto_pruefen("https://www.coinbase.com/login")["stufe"] == 0, "Echte Börse ist sauber")
    r = run(say("Ist dieser Link Betrug: https://binance-airdrop.click/claim"))
    check("Betrug" in r.get("say", "") or "Achtung" in r.get("say", ""), f"Per Sprache prüfen ({r.get('say', '')[:60]})")

    # 3) Biosignal
    r = run(say("Wie gestresst bin ich?"))
    check("Puls 72 (Ruhepuls etwa 58)" in r.get("say", "") and "Stress" in r["say"], f"Biosignal per Sprache ({r.get('say', '')[:80]})")
    b = run(h.cy_bio())
    check(b["sensoren"]["puls"] == "sensor.pixel_watch_heart_rate", "Puls-Sensor gefunden (nicht der Ruhepuls)")
    STATES[0]["state"] = "135"
    cl.post("/j/cyber/lage", json={"aktion": "bio_conf", "licht": "light.wohnzimmer", "auto": True, "grenze": 70}, headers=hd)
    PUSH.clear()
    CALLS.clear()
    for _ in range(3):
        run(h.cy_bio_tick())
    check(PUSH and "Stress" in PUSH[0][0] and any(c[1] == "services/light/turn_on" and c[2]["brightness_pct"] == 35 for c in CALLS),
          "Stress 3 Minuten hoch -> Licht dimmen + Push")
    run(h.cy_bio_tick())
    check(len(PUSH) == 1, "Nicht gleich wieder melden")
    check(len(h._kv_get("cyber_bio_hist", [])) >= 4, "Verlauf wird gesammelt")

    # 4) Acumen
    img = "data:image/jpeg;base64," + base64.b64encode(b"\xff\xd8" + b"x" * 200).decode()
    r = cl.post("/j/cyber/acumen", json={"image": img}, headers=hd).json()
    names = [o["name"] for o in r.get("objekte", [])]
    tv = next((o for o in r["objekte"] if o["name"] == "Fernseher"), {})
    check("Wohnzimmer TV: playing" in tv.get("zeilen", []) and any("Tagesschau" in z for z in tv["zeilen"]), f"Fernseher mit HA-Infos ({tv.get('zeilen')})")
    check(tv.get("aktion", {}).get("entity_id") == "media_player.wohnzimmer_tv", "Schalter für das Gerät")
    pers = next((o for o in r["objekte"] if o["art"] == "person"), {})
    check(pers.get("name") == "Person" and "nicht" in pers["zeilen"][0], "Person wird nicht erkannt oder benannt")
    check("Personen NIE" in VISION[-1], "Bild-Modell bekommt die Personen-Regel")
    lamp = next((o for o in r["objekte"] if o["name"] == "Lampe"), {})
    check(any("Wohnzimmer Licht" in z for z in lamp.get("zeilen", [])), "Lampe im Raum Wohnzimmer zugeordnet")
    h._kv_set("cyber_ghost", {"an": True})
    check(cl.post("/j/cyber/acumen", json={"image": img}, headers=hd).status_code == 423, "Ghost-Modus sperrt Acumen")
    h._kv_set("cyber_ghost", {"an": False})

    # 5) Digitaler Zwilling
    z = run(h.cy_zwilling(force=True))
    f = z["floors"][0]
    check(len(f["rooms"]) == 2 and f["opens"][0]["a"] == [8.0, 1.4] and f["opens"][0]["b"] == [8.0, 2.6], f"Grundriss aus NeonPlan ({f['opens'][0]})")
    check(not any(s["e"] == "switch.geheim" for s in f["spots"]), "„marker: never“ bleibt weg")
    check(z["zustaende"]["light.wohnzimmer"]["s"] == "on", "Live-Zustände dabei")
    r = run(say("Wo brennt noch Licht?"))
    check("Licht an in Wohnzimmer" in r["say"] and "Küche (Fenster)" in r["say"] and "21.5 °C" in r["say"], f"Zwilling per Sprache ({r['say'][:100]})")
    check(h._q("SELECT id FROM facts WHERE ref='cyber:zwilling'"), "Wohnung steht im Gehirn")
    j = cl.get("/j/cyber/lage?teil=zwilling", headers=hd).json()
    check(j["zwilling_lage"]["raeume"][1]["offen"] == ["window"], "Fenster-Kontakt offen im Fenster")
    CALLS.clear()
    cl.post("/j/cyber/lage", json={"aktion": "schalten", "entity_id": "light.kueche"}, headers=hd)
    check(CALLS and CALLS[-1][1] == "services/homeassistant/toggle", "Punkt antippen schaltet")
    r = cl.post("/j/cyber/lage", json={"aktion": "schalten", "entity_id": "lock.haustuer"}, headers=hd).json()
    check(r.get("fehler"), "Schlösser schaltet der Zwilling nicht")
    BUILDING_ALT = dict(BUILDING)

    async def ws_fehler(msg, timeout=20.0):
        raise RuntimeError("Unknown command.")
    h.ha_ws = ws_fehler
    h._cy_zw_cache.update(plan=None)
    z = run(h.cy_zwilling(force=True))
    check("nicht installiert" in z.get("fehler", ""), "Ohne NeonPlan: verständlicher Hinweis")
    h.ha_ws = fake_ws

    # 6) Tresor
    r = cl.post("/j/cyber/lage", json={"aktion": "tresor_auf", "code": "1234"}, headers=hd).json()
    check("nicht eingerichtet" in r.get("fehler", ""), "Tresor erst einrichten")
    r = cl.post("/j/cyber/lage", json={"aktion": "tresor_einrichten", "code": "4711 Falke"}, headers=hd).json()
    check("eingerichtet" in r.get("meldung", ""), "Tresor einrichten")
    geheim = b"Svens geheime Notiz " * 50
    r = cl.post("/j/cyber/lage", json={"aktion": "tresor_rein", "name": "notiz.txt", "daten": "data:text/plain;base64," + base64.b64encode(geheim).decode()}, headers=hd).json()
    check("verschlüsselt" in r.get("meldung", ""), "Datei hineinlegen")
    bins = [p for p in h.CY_TRESOR_DIR.iterdir() if p.name != "index.bin"]
    check(len(bins) == 1 and b"geheime" not in bins[0].read_bytes() and b"notiz" not in (h.CY_TRESOR_DIR / "index.bin").read_bytes(),
          "Inhalt und Dateiname liegen verschlüsselt")
    li = cl.get("/j/cyber/lage?teil=tresor", headers=hd).json()["tresor_liste"]
    rr = cl.get(f"/j/cyber/tresor/{li[0]['id']}", headers=hd)
    check(rr.status_code == 200 and rr.content == geheim, "Datei wieder holen")
    r = run(say("Tresor zu"))
    check("zu" in r.get("say", "") and not h.cy_tresor_info()["offen"], "„Tresor zu“")
    check(cl.get(f"/j/cyber/tresor/{li[0]['id']}", headers=hd).status_code == 423, "Zu = nichts holbar")
    r = run(say("Tresor auf"))
    check("Code" in r.get("say", ""), "„Tresor auf“ fragt nach dem Code")
    r = run(say("vier sieben eins eins falke"))
    check("offen" in r.get("say", "") and h.cy_tresor_info()["offen"], f"Code gesprochen öffnet ({r.get('say', '')[:50]})")
    h.cy_tresor_zu()
    r = cl.post("/j/cyber/lage", json={"aktion": "tresor_auf", "code": "falsch"}, headers=hd).json()
    check("stimmt nicht" in r.get("fehler", ""), "Falscher Code")
    r = cl.post("/j/cyber/lage", json={"aktion": "tresor_auf", "code": "4711 falke", "minuten": 5}, headers=hd).json()
    r = cl.post("/j/cyber/lage", json={"aktion": "tresor_einrichten", "alt": "4711 falke", "code": "neu 99"}, headers=hd).json()
    h.cy_tresor_zu()
    h.cy_tresor_auf("neu 99")
    check(h.cy_tresor_raus(li[0]["id"])[1] == geheim, "Code ändern: alles neu verschlüsselt, weiter lesbar")
    h._cy_tresor["bis"] = time.time() - 1
    check(not h.cy_tresor_info()["offen"] and h._cy_tresor["key"] is None, "Schließt von selbst (Schlüssel weg)")

    # 7) Einsatz-Briefing
    r = run(say("Einsatz-Briefing"))
    s = r.get("say", "")
    check(s.startswith("Einsatz-Briefing") and "kein Lockdown" in s and "Krypto" in s and "Wetter: 8 Grad" in s and "Biosignal" in s, f"Einsatz-Briefing ({s[:120]})")
    bd = run(h.briefing_data())
    check("sicherheit" in bd and "biosignal" in bd["sicherheit"], "Normales Briefing bekommt die Sicherheitslage")

    # 8) Werkzeuge, Terminal, Fenster per Sprache
    check(h._tb_of("cyber_krypto") == "cyber_lage" and h._tb_of("cyber_radar") == "cyber_netz" and h._tb_of("cyber_lockdown") == "cyber", "Werkzeug-Bereiche")
    r = run(h._t_werkzeuge_bereich({"bereich": "cyber_lage"}, {"dev": "pc1"}))
    check("cyber_tresor" in r["werkzeuge"], "werkzeuge_bereich cyber_lage")
    out = run(h.cy_term("krypto btc", "pc1"))
    check("Bitcoin" in out[0], "Terminal: krypto")
    r = run(say("Öffne den Krypto-Wächter"))
    check(r.get("cyber") == {"tab": "krypto"}, "Fenster per Sprache")
    r = run(say("Acumen-Modus"))
    check(r.get("cyber") == {"tab": "acumen"} and "Personen" in r["say"], "„Acumen-Modus“ öffnet die Kamera-Ansicht")

L.close()
print()
print("alles ok" if not fehler else f"{len(fehler)} FEHLER")
sys.exit(1 if fehler else 0)
