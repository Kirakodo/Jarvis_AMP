"""Haus schalten: Licht, Rollläden, Heizung und Musik mit Raum, Zeit und Zusammenhang, ohne KI und ohne falsches Gerät.

Mit nachgebautem Home Assistant. Aufruf: python tests/haus_test.py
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
tmp = Path(tempfile.mkdtemp(prefix="haus-"))
shutil.copytree(ROOT / "server" / "hud", tmp, dirs_exist_ok=True)
(tmp / "autoupdate.flag").write_text("0", encoding="ascii")
for k in [k for k in os.environ if k.startswith(("JARVIS_", "OPENJARVIS_"))]:
    os.environ.pop(k)
os.environ.update({"JARVIS_EVENT_LOG": str(tmp / "events.log"), "JARVIS_DATA_DIR": str(tmp / "data"), "HF_HUB_OFFLINE": "1", "JARVIS_OLLAMA": "http://127.0.0.1:1"})
os.chdir(tmp)
sys.path.insert(0, str(tmp))
import httpx  # noqa: E402
import hud_server as h  # noqa: E402

fehler = []


def check(ok, msg):
    print(("ok   " if ok else "FEHL ") + msg)
    if not ok:
        fehler.append(msg)


def e(i, name, st, **a):
    return {"entity_id": i, "state": st, "attributes": {"friendly_name": name, **a}, "last_changed": "", "last_updated": ""}


HELL, BUNT = {"supported_color_modes": ["brightness"]}, {"supported_color_modes": ["color_temp", "rgb"]}


def haus():
    return [e("light.wz_decke", "Wohnzimmer Decke", "on", **BUNT), e("light.wz_steh", "Wohnzimmer Stehlampe", "off", **HELL), e("light.kueche", "Küche Licht", "off", **HELL),
            e("light.flur", "Flur Licht", "on", supported_color_modes=["onoff"]), e("light.schlafzimmer", "Schlafzimmer Licht", "off", **HELL),
            e("climate.bad", "Bad Heizung", "heat", temperature=21, current_temperature=20.4, min_temp=5, max_temp=30, hvac_modes=["off", "heat"]),
            e("climate.wz", "Wohnzimmer Heizung", "heat", temperature=20, current_temperature=19.2, min_temp=5, max_temp=30, hvac_modes=["off", "heat"]),
            e("cover.wz", "Wohnzimmer Rollladen", "open"), e("cover.sz", "Schlafzimmer Rollladen", "closed"), e("cover.garage", "Garage Tor", "closed", device_class="garage"),
            e("binary_sensor.haustuer", "Haustür", "off", device_class="door"), e("lock.haustuer", "Haustür Schloss", "locked"),
            e("media_player.wz", "Wohnzimmer Lautsprecher", "playing"), e("switch.kaffee", "Kaffeemaschine", "off"), e("switch.tv", "Fernseher", "on"),
            e("sensor.fenster_akku", "Fenstersensor Akku", "12", device_class="battery"), e("sensor.uhr_akku", "Uhr Akku", "80", device_class="battery"),
            e("person.anna", "Anna", "home"), e("person.ben", "Ben", "not_home")]


STATES, RUFE = [], []


async def ha_req(method, path, body=None, timeout=15.0):
    if path.startswith("services/"):
        ids = body["entity_id"] if isinstance(body.get("entity_id"), list) else [body.get("entity_id")]
        RUFE.append((path[9:], sorted(ids), {k: v for k, v in body.items() if k != "entity_id"}))
        for st in STATES:
            if st["entity_id"] in ids:
                st["state"] = {"turn_on": "on", "turn_off": "off", "open_cover": "open", "close_cover": "closed", "media_pause": "paused"}.get(path.split("/")[-1], st["state"])
                if "temperature" in body:
                    st["attributes"]["temperature"] = body["temperature"]
    return "" if path == "template" else []


async def ha_states(force=False):
    return STATES


async def main():
    for n in ("_db_init", "_notes_init", "_listen_init", "_p3_init", "_as_init", "_thoughts_init", "_agk_init"):
        getattr(h, n)()
    h.ha_req, h.ha_states, h._ha_ready, h._agent_ok = ha_req, ha_states, lambda *a, **k: True, lambda: False
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=h.app, client=("127.0.0.1", 0)), base_url="http://t", timeout=60) as c:
        nr = [0]

        async def spiel(*saetze):
            """Neues Haus, neues Gerät. Gibt je Satz (Antwort, Aufrufe) zurück."""
            STATES[:] = haus()
            nr[0] += 1
            aus = []
            for s in saetze:
                RUFE.clear()
                r = (await c.post("/j/intent", json={"text": s}, headers={"X-Jarvis-Device": f"g{nr[0]}"})).json()
                aus.append((str(r.get("say") or "") if r.get("handled") else "", list(RUFE)))
            return aus

        wz, licht5 = ["light.wz_decke", "light.wz_steh"], ["light.flur", "light.kueche", "light.schlafzimmer", "light.wz_decke", "light.wz_steh"]
        an, ab = "light/turn_on", "light/turn_off"
        # Raum
        r = await spiel("Mach das Licht im Wohnzimmer aus", "Und im Schlafzimmer auch", "Und in der Küche an?")
        check([x[1] for x in r] == [[(ab, wz, {})], [(ab, ["light.schlafzimmer"], {})], [(an, ["light.kueche"], {})]], f"Nur der genannte Raum: {r}")
        r = await spiel("Schalte das Licht im Flur und in der Küche ein", "Mach es heller", "Und wieder aus")
        check(r[0][1] == [(an, ["light.flur", "light.kueche"], {})] and r[1][1] == [(an, ["light.kueche"], {"brightness_step_pct": 20})] and "Flur Licht kann das nicht" in r[1][0] and r[2][1][0][0] == ab, f"Zwei Räume, heller, wieder aus: {r}")
        r = await spiel("Jarvis, mach bitte das Küchenlicht an", "Kannst du das Licht im Flur ausmachen?", "Mach das Licht im Flur an und in der Küche aus")
        check(r[0][1] == [(an, ["light.kueche"], {})] and r[1][1] == [(ab, ["light.flur"], {})] and r[2][1] == [(an, ["light.flur"], {}), (ab, ["light.kueche"], {})], f"Küchenlicht, höfliche Frage, zwei Richtungen: {r}")
        r = await spiel("Mach das Licht im Keller an")
        check(not r[0][1] and "kenne ich kein Licht" in r[0][0], f"Unbekannter Raum schaltet nichts anderes: {r}")
        # worum es gerade ging: Fürwörter, „Noch ein bisschen“, geplante Uhrzeit ändern
        r = await spiel("Läuft der Fernseher noch?", "Dann mach ihn aus", "Mach die Kaffeemaschine an", "Mach sie in 10 Minuten wieder aus", "Lösch das wieder", "Was ist geplant?")
        check(r[0][0].startswith("Ja") and r[1][1] == [("switch/turn_off", ["switch.tv"], {})] and r[2][1] == [("switch/turn_on", ["switch.kaffee"], {})] and "Kaffeemaschine" in r[3][0] and "Abgebrochen" in r[4][0] and not h._eh_geplant(), f"„Läuft der Fernseher noch?“ „Mach ihn aus“: {r}")
        r = await spiel("Wie warm ist es im Bad?", "Mach es dort wärmer", "Noch ein bisschen", "Doch wieder auf 21")
        check([x[1][0][2].get("temperature") for x in r[1:] if x[1]] == [22.0, 23.0, 21.0], f"„Mach es dort wärmer“, „Noch ein bisschen“: {r}")
        r = await spiel("Mach das Licht im Wohnzimmer dunkler", "Noch ein bisschen", "Mach das Licht im Wohnzimmer aus", "Noch ein bisschen")
        check(r[1][1] == [(an, wz, {"brightness_step_pct": -20})] and not r[3][1], f"„Noch ein bisschen“ schaltet nichts ein: {r}")
        r = await spiel("Schalte das Licht im Wohnzimmer um 22 Uhr aus", "Doch erst um 23 Uhr")
        check(len(h._eh_geplant()) == 1 and "23:00" in r[1][0], f"„Doch erst um 23 Uhr“ ändert die Schaltung: {r}")
        h._kv_set("haus_geplant", [])
        r = await spiel("Mach den Rollladen im Wohnzimmer runter", "Und im Schlafzimmer hoch", "Nur halb", "Mach das Licht im Flur aus", "Und die Kaffeemaschine auch", "Und den Fernseher auch", "Und die Milch auch")
        check(r[1][1] == [("cover/open_cover", ["cover.sz"], {})] and r[2][1] == [("cover/set_cover_position", ["cover.sz"], {"position": 50})] and r[4][1] == [("switch/turn_off", ["switch.kaffee"], {})] and r[5][1] == [("switch/turn_off", ["switch.tv"], {})] and not r[6][1], f"„Und im Schlafzimmer hoch“, „Und den Fernseher auch“: {r}")
        r = await spiel("Ist im Schlafzimmer das Licht an?", "Mach es an", "Mach die Heizung im Bad auf 23", "Wie warm ist es dort?")
        check(r[1][1] == [(an, ["light.schlafzimmer"], {})] and "20" in r[3][0], f"„Mach es an“ nach der Frage, „Wie warm ist es dort?“: {r}")
        r = await spiel("Ist die Haustür zu?", "Und ist sie abgeschlossen?", "Läuft der Marathon noch?")
        check("abgeschlossen" in r[1][0] and not r[2][0], f"„Und ist sie abgeschlossen?“: {r}")
        # ohne Raum
        r = await spiel("Mach alle Lichter aus", "Mach das Licht aus", "Welche Lichter sind an?")
        check(r[0][1] == [(ab, ["light.flur", "light.wz_decke"], {})] and "kein Licht an" in r[1][0] and "kein Licht an" in r[2][0], f"Alle Lichter: {r}")
        r = await spiel("Mach das Licht an", "Im Schlafzimmer")
        check(not r[0][1] and "welchem Raum" in r[0][0] and r[1][1] == [(an, ["light.schlafzimmer"], {})], f"Ohne Raum wird gefragt, die Antwort zählt: {r}")
        r = await spiel("Licht aus", "Alle")
        check("Flur" in r[0][0] and r[1][1] == [(ab, ["light.flur", "light.wz_decke"], {})], f"Rückfrage nennt, wo Licht an ist: {r}")
        r = await spiel("Welche Lichter sind an?", "Mach sie aus")
        check("Wohnzimmer Decke, Flur Licht" in r[0][0] and r[1][1] == [(ab, ["light.flur", "light.wz_decke"], {})], f"Nach der Liste „Mach sie aus“: {r}")
        r = await spiel("Mach alle Lichter an", "Stell den Wecker auf 7 Uhr", "Mach es aus")
        check(r[0][1] == [(an, licht5, {})] and not r[2][1], f"Nach einem anderen Thema meint „es“ nicht mehr das Licht: {r}")
        r = await spiel("Dieses Gerät steht im Schlafzimmer", "Licht an", "Mach das Licht im Flur aus", "Mach das Licht aus", "Dieses Gerät ist nicht mehr im Schlafzimmer")
        check("Schlafzimmer" in r[0][0] and r[1][1] == [(an, ["light.schlafzimmer"], {})] and r[2][1] == [(ab, ["light.flur"], {})] and "vergesse" in r[4][0] and not h._kv_get("haus_raum", {}), f"Raum des Geräts: {r}")
        r = await spiel("Rollladen Schlafzimmer auf 30", "Stopp", "Küche an", "Das Licht in der Küche kann wieder aus", "Ich brauche Licht im Flur", "Licht im Flur auf 40")
        check(r[0][1] == [("cover/set_cover_position", ["cover.sz"], {"position": 30})] and r[1][1] and r[1][1][0][0] == "cover/stop_cover"
              and [x[1] for x in r[2:5]] == [[(an, ["light.kueche"], {})], [(ab, ["light.kueche"], {})], [(an, ["light.flur"], {})]], f"Kurze Sätze und Zahlen ohne Prozent: {r}")
        # Planen: zwei Uhrzeiten, jeden Tag, absagen
        h._kv_set("haus_geplant", [])
        r = await spiel("Mach das Licht um 18 Uhr an und um 22 Uhr wieder aus", "Im Flur")
        g = h._eh_geplant()
        check("welchem Raum" in r[0][0] and not r[1][1] and len(g) == 2 and all("Flur" in x["text"] for x in g) and g[0]["due"] < g[1]["due"], f"An und wieder aus, der Raum kommt nach: {r} {g}")
        r = await spiel("Licht im Flur von 18 bis 22 Uhr an", "Doch nicht")
        check(h._eh_geplant() == g and "lasse ich" in r[1][0], f"„Doch nicht“ nimmt nur das eben Geplante zurück: {r}")
        h._kv_set("haus_geplant", [])
        r = await spiel("Jeden Abend um 20 Uhr Licht im Flur an", "Was ist geplant")
        g = h._eh_geplant()
        check(len(g) == 1 and g[0]["r"].startswith("t:") and "jeden Tag um 20:00" in r[1][0], f"Jeden Abend: {r} {g}")
        await h._eh_faellig(g[0]["due"] + 1)
        n = h._eh_geplant()
        check(len(n) == 1 and 80000 < n[0]["due"] - g[0]["due"] < 90100, f"Danach steht der nächste Tag an: {n}")
        h._kv_set("haus_geplant", [])
        r = await spiel("Dieses Gerät steht im Schlafzimmer", "Um 22 Uhr Licht aus", "Dieses Gerät ist nicht mehr im Schlafzimmer")
        check("im Schlafzimmer" in h._eh_geplant()[0]["text"], f"Geplant wird mit dem Raum des Geräts: {h._eh_geplant()}")
        h._kv_set("haus_geplant", [])
        r = await spiel("Mach alles aus außer dem Flur", "Es ist zu dunkel im Schlafzimmer", "Mach die Heizung im Schlafzimmer an und um 7 aus und um 8 an und um 9 aus")
        check(r[0][1] == [(ab, ["light.wz_decke"], {})] and r[1][1] == [(an, ["light.schlafzimmer"], {})] and not r[2][1], f"Außer, zu dunkel, zu verschachtelt: {r}")
        # Helligkeit und Farbe
        r = await spiel("Dimm die Stehlampe auf 30 Prozent", "Mach das Licht im Wohnzimmer blau", "Mach das Licht im Wohnzimmer warmweiß", "Mach das Licht im Flur grün")
        check([x[1] for x in r] == [[(an, ["light.wz_steh"], {"brightness_pct": 30})], [(an, ["light.wz_decke"], {"color_name": "blue"})], [(an, ["light.wz_decke"], {"color_temp_kelvin": 2700})], []] and "nicht in der Farbe" in r[3][0], f"Dimmen und Farbe nur, was die Lampe kann: {r}")
        # Heizung und Rollläden
        r = await spiel("Stell die Heizung im Bad auf 22 Grad", "Mach es zwei Grad wärmer", "Heizung im Bad auf 45 Grad", "Mach die Heizung im Wohnzimmer aus")
        check([x[1] for x in r] == [[("climate/set_temperature", ["climate.bad"], {"temperature": 22.0})], [("climate/set_temperature", ["climate.bad"], {"temperature": 24.0})], [], [("climate/set_hvac_mode", ["climate.wz"], {"hvac_mode": "off"})]] and "5 bis 30 Grad" in r[2][0], f"Heizung: {r}")
        r = await spiel("Rollläden runter", "Mach den Rollladen im Schlafzimmer hoch", "Fahr alle Rollläden auf 50 Prozent", "Mach im Schlafzimmer das Licht an und die Rollläden runter")
        check([x[1] for x in r] == [[("cover/close_cover", ["cover.sz", "cover.wz"], {})], [("cover/open_cover", ["cover.sz"], {})], [("cover/set_cover_position", ["cover.sz", "cover.wz"], {"position": 50})],
                                    [(an, ["light.schlafzimmer"], {}), ("cover/close_cover", ["cover.sz"], {})]], f"Rollläden ohne Garagentor, Raum gilt für beide Teile: {r}")
        # Fragen
        r = await spiel("Ist die Haustür zu?", "Ist die Haustür abgeschlossen?", "Ist die Kaffeemaschine an?", "Ist im Wohnzimmer das Licht an?", "Sind alle Lichter aus?")
        check(r[0][0].startswith("Ja, Haustür ist geschlossen") and r[1][0].startswith("Ja, ") and r[2][0].startswith("Nein, Kaffeemaschine ist aus") and r[3][0].startswith("Ja, an ist im Wohnzimmer") and r[4][0].startswith("Nein, an sind") and not any(x[1] for x in r), f"Fragen mit Ja/Nein: {r}")
        r = await spiel("Mach die Musik leiser", "Mach die Musik aus", "Mach die Musik im Schlafzimmer aus")
        check(r[0][1][0][0] == "media_player/volume_down" and r[1][1] == [("media_player/media_pause", ["media_player.wz"], {})] and "keine Musik" in r[2][0], f"Musik: {r}")
        r = await spiel("Mach den Fernseher aus und die Kaffeemaschine an", "Mach die Kaffeemaschine und den Fernseher aus", "Mach das Licht im Flur und die Kaffeemaschine an", "Mach den Fernseher und die Disco-Kugel aus")
        tv, kaffee = lambda x: ("switch/turn_" + x, ["switch.tv"], {}), lambda x: ("switch/turn_" + x, ["switch.kaffee"], {})  # noqa: E731
        check([x[1] for x in r] == [[tv("off"), kaffee("on")], [kaffee("off"), tv("off")], [(an, ["light.flur"], {}), kaffee("on")], []], f"Zwei Geräte mit eigenem Namen, halb Verstandenes schaltet nichts: {r}")
        r = await spiel("Ich mach das Licht selber aus", "Gestern war das Licht im Kino aus", "Ich habe das Licht ausgemacht", "Zieh die Schuhe aus", "Wie stelle ich die Heizung sparsam ein")
        check(not any(x[1] for x in r), f"Erzählen ist kein Auftrag: {r}")
        # Zurücknehmen
        r = await spiel("Mach das Licht im Wohnzimmer aus", "Doch nicht", "Mach die Heizung im Bad auf 25 Grad", "Mach das rückgängig", "Mach das rückgängig")
        check(r[1][1] == [("light/turn_on", ["light.wz_decke"], {})] or sorted(x[1] for x in [(y[0], tuple(y[1])) for y in r[1][1]]) == [("light.wz_decke",), ("light.wz_steh",)], f"„Doch nicht“ stellt das Licht zurück: {r[1]}")
        check(("climate/set_temperature", ["climate.bad"], {"temperature": 21}) in r[3][1] and "Zurückgenommen" in r[3][0] and not r[4][1] and "Zurück" not in r[4][0], f"Heizung zurück, und nur einmal: {r[3:]}")
        r = await spiel("Mach das Licht im Flur aus", "Wie spät ist es?", "Rückgängig", "Mach das Licht im Flur aus", "Erzähl mir etwas über Rom", "Doch nicht")
        check(r[2][1] == [(an, ["light.flur"], {})] and not r[5][1], f"Eine Frage dazwischen stört nicht, ein anderes Thema schon: {r}")
        r = await spiel("Mach das Licht im Flur aus und stell einen Timer auf 3 Minuten", "Mach das rückgängig")
        check(r[0][1] == [(ab, ["light.flur"], {})] and r[1][1] == [(an, ["light.flur"], {})] and "Timer" in r[1][0], f"Zwei Wünsche in einem Satz werden zusammen zurückgenommen: {r}")
        # Akkus und wer zu Hause ist
        r = await spiel("Welcher Akku ist leer?", "Sind alle Akkus voll?", "Wer ist zuhause?", "Wer ist unterwegs?", "Wer ist Ben?", "Ist Ben zuhause?", "Wo ist Anna?", "Ist jemand zuhause?", "Wo ist Berlin?")
        check(all("Fenstersensor 12 %" in x[0] and "Uhr" not in x[0] for x in r[:2]) and "Zu Hause: Anna" in r[2][0] and "Unterwegs: Ben" in r[3][0] and "Unterwegs" not in str(r[4][0]) and r[5][0].startswith("Nein, Ben") and r[6][0] == "Anna ist zu Hause." and r[7][0].startswith("Ja, Anna") and not r[8][0] and not any(x[1] for x in r), f"Akkus und Anwesenheit: {r}")
        # Zeit
        h._kv_set("haus_geplant", [])
        r = await spiel("Schalt den Fernseher um 23:59 Uhr aus", "Schalte in 10 Minuten das Licht in der Küche an", "Welche Schaltungen sind geplant?", "Schaltung abbrechen")
        check(not any(x[1] for x in r) and "23:59" in r[0][0] and "Fernseher" in r[2][0] and "Küche" in r[2][0] and "Küche" in r[3][0] and len(h._eh_geplant()) == 1, f"Später schalten, Liste, absagen: {r}")
        g = h._eh_geplant()[0]
        RUFE.clear()
        await h._eh_faellig(g["due"] - 5)
        vorher = list(RUFE)
        await h._eh_faellig(g["due"] + 1)
        check(not vorher and RUFE == [("switch/turn_off", ["switch.tv"], {})] and not h._eh_geplant(), f"Zur Zeit genau einmal: {RUFE}")
        r = await spiel("Mach das Licht im Flur für 5 Minuten an")
        g = h._eh_geplant()
        RUFE.clear()
        await h._eh_faellig(g[0]["due"] + 1)
        check(r[0][1] == [(an, ["light.flur"], {})] and abs(g[0]["due"] - time.time() - 300) < 5 and RUFE == [(ab, ["light.flur"], {})], f"Für 5 Minuten, danach wieder aus: {r} {RUFE}")
        h._eh_planen("Mach das Licht im Flur an", time.time() - 3600, "g1")
        gesagt, alt = [], h.announce
        h.announce = lambda t, *a, **k: gesagt.append(t)
        RUFE.clear()
        await h._eh_faellig()
        h.announce = alt
        check(not RUFE and gesagt and "verpasst" in gesagt[0], f"Nach einem Ausfall wird nicht nachträglich geschaltet: {gesagt}")
        # Kein Befehl
        r = await spiel("Schreib mir einen Text über das Licht im Wohnzimmer", "Mach das Licht im Text heller", "Was kostet eine Lampe?", "Wenn es dunkel wird, mach das Licht an", "Mach das Licht im Wohnzimmer nicht aus", "Bau mir eine Lichtsteuerung für meine Webseite")
        check(not any(x[1] for x in r), f"Reden über Licht und Bedingungen schalten nichts: {r}")
    print("ALLES OK" if not fehler else "FEHLER:\n" + "\n".join(fehler))
    return 1 if fehler else 0


rc = asyncio.run(main())
sys.stdout.flush()
os._exit(rc)
