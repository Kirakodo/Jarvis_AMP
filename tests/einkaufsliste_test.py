"""Einkaufsliste aus Grocy über Home Assistant: Sprache, Werkzeug für den Agenten, Regalblick bleibt getrennt.
Home Assistant ist nachgebaut, kein Netz nötig. Aufruf: python tests/einkaufsliste_test.py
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
tmp = Path(tempfile.mkdtemp(prefix="hud-ek-"))
shutil.copy2(ROOT / "server" / "hud" / "hud_server.py", tmp / "hud_server.py")
(tmp / "autoupdate.flag").write_text("0", encoding="ascii")
for k in [k for k in os.environ if k.startswith(("JARVIS_", "OPENJARVIS_"))]:
    os.environ.pop(k)
os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["JARVIS_HUD_PASSWORD"] = "geheimes-passwort-123"

os.chdir(tmp)
sys.path.insert(0, str(tmp))
import httpx  # noqa: E402
import hud_server as h  # noqa: E402

fehler = []
rufe = []
liste = [{"uid": "1", "summary": "Milch (2 Packungen)", "status": "needs_action"}, {"uid": "2", "summary": "Kerzen", "status": "completed"}]
ha = {"da": True, "state": "1", "kaputt": False}
rb = ["Grillkohle"]


def check(ok, msg):
    print(("OK   " if ok else "FEHL ") + str(msg))
    if not ok:
        fehler.append(str(msg))


async def ha_req(method, path, body=None, timeout=15.0):
    if path == "states/todo.einkaufsliste":
        if ha["da"]:
            return {"entity_id": "todo.einkaufsliste", "state": ha["state"]}
        q = httpx.Request("GET", "http://ha/api/" + path)
        raise httpx.HTTPStatusError("404", request=q, response=httpx.Response(404, request=q))
    if path.startswith("services/todo/get_items"):
        return {"service_response": {"todo.einkaufsliste": {"items": [dict(i) for i in liste]}}}
    if ha["kaputt"]:
        raise httpx.ConnectError("weg")
    if path.startswith("services/todo/"):
        rufe.append((path.rsplit("/", 1)[1], body))
        assert body["entity_id"] == "todo.einkaufsliste"
        if path.endswith("add_item"):
            liste.append({"uid": str(len(rufe) + 10), "summary": body["item"], "status": "needs_action"})
        elif path.endswith("update_item"):
            next(i for i in liste if i["uid"] == body["item"])["status"] = body["status"]
        elif path.endswith("remove_item"):
            liste[:] = [i for i in liste if i["uid"] not in body["item"]]
        return []
    return []


async def rb_call(method, path, params=None, body=None):
    if method == "POST":
        rb.append(body["produkt"])
        return {"produkt": body["produkt"], "liste": rb}
    return {"liste": rb}


async def main():
    h._db_init()
    h._p3_init()
    h._notes_init()
    h._listen_init()
    h._meet_init()
    h._thoughts_init()
    h._as_init()
    h.ha_req = ha_req
    h.rb_call = rb_call
    h._secrets_save({**h._secrets_load(), "ha_url": "http://ha", "ha_token": "x", "rb_token": "rbk_" + "a" * 48})
    dev = "testgeraet"

    async def sag(t):
        return ((await h.phase2_intent(t, dev)) or {}).get("say") or ""

    r = await sag("Was steht auf der Einkaufsliste?")
    check(r == "Auf der Einkaufsliste steht: Milch (2 Packungen).", f"zeigen ohne Abgehaktes: {r}")
    r = await sag("Jarvis, setz bitte zwei Butter, Brot und noch eine Gurke auf die Einkaufsliste")
    check([b["item"] for a, b in rufe if a == "add_item"] == ["2 Butter", "Brot", "Gurke"], f"mehrere eintragen: {rufe}")
    check(r == "2 Butter, Brot und Gurke stehen auf der Einkaufsliste.", r)
    for satz, will in (("Füge Eier zur Einkaufsliste hinzu", "Eier"), ("Kannst du Salz auf den Einkaufszettel schreiben?", "Salz"),
                       ("Schreib Tee auf meine Einkaufsliste", "Tee"), ("Drei Zitronen auf die Einkaufsliste", "3 Zitronen")):
        await sag(satz)
        check(liste[-1]["summary"] == will, f"{satz} -> {liste[-1]['summary']}")
    n = len(liste)
    for satz in ("Schau mal auf die Einkaufsliste", "Ist Milch auf der Einkaufsliste?", "Warum ist Milch auf die Einkaufsliste gekommen?"):
        check(h._EK_ADD.match(satz) is None and h._EK_ADD2.match(satz) is None, f"trägt nichts ein: {satz}")
    await sag("Kannst du Tee von der Einkaufsliste streichen?")
    check(len(liste) == n - 1 and all(i["summary"] != "Tee" for i in liste), "streichen mit Verb am Ende")
    r = await sag("Hake Milch auf der Einkaufsliste ab")
    check(rufe[-1] == ("update_item", {"entity_id": "todo.einkaufsliste", "item": "1", "status": "completed"}), f"abhaken trotz Menge: {r}")
    n = len(rufe)
    r = await sag("Streich Raumschiff von der Einkaufsliste")
    check(len(rufe) == n and "finde ich dort nicht" in r, f"Unbekanntes löscht nichts: {r}")
    r = await sag("Streich Brot von der Einkaufsliste")
    check(rufe[-1][0] == "remove_item" and all(i["summary"] != "Brot" for i in liste), f"streichen: {r}")

    # Regalblick nur, wenn es genannt wird
    n = len(rufe)
    r = await sag("Setz Batterien auf die Regalblick-Einkaufsliste")
    check(rb[-1] == "Batterien" and len(rufe) == n, f"Regalblick ausdrücklich: {r}")

    # Grocy oder HA weg: Fehler sagen, nicht still auf die andere Liste schreiben
    ha["state"] = "unavailable"
    r = await sag("Setz Reis auf die Einkaufsliste")
    check("nicht erreichbar" in r and "Reis" not in rb and len(rufe) == n, f"Grocy aus: {r}")
    ha.update(state="1", kaputt=True)
    r = await sag("Setz Reis auf die Einkaufsliste")
    check("nicht geklappt" in r and "Reis" not in rb, f"HA weg: {r}")
    ha["kaputt"] = False

    # Werkzeug für den Agenten
    w = h.TOOLS["einkaufsliste"]["fn"]
    out = await w({"aktion": "hinzufügen", "produkte": ["3 Joghurt"]}, {})
    check(out.get("ok") and "3 Joghurt" in out["offen"], f"Werkzeug hinzufügen: {out}")
    out = await w({"aktion": "entfernen", "produkte": ["Joghurt"]}, {})
    check(out["geaendert"] == ["Joghurt"] and "3 Joghurt" not in out["offen"], f"Werkzeug entfernen: {out}")
    check("fehler" in await w({"aktion": "leeren"}, {}), "Werkzeug: leeren gibt es nicht")

    # Ohne Liste in Home Assistant bleibt alles wie bisher
    ha["da"] = False
    r = await sag("Setz Kohle auf die Einkaufsliste")
    check(rb[-1] == "Kohle", f"ohne HA-Liste weiter Regalblick: {r}")

    print()
    print("FEHLER:" if fehler else "Alles OK", *fehler, sep="\n  ")
    sys.exit(1 if fehler else 0)


asyncio.run(main())
