"""Startet das HUD mit nachgebautem Home Assistant (Google Tasks, Google Notizen, eigene Liste) für tests/notizen_fenster_test.js.
Aufruf: py notizen_hud.py HUD-Ordner Port"""
import datetime
import os
import sys

os.chdir(sys.argv[1])
sys.path.insert(0, sys.argv[1])
import httpx  # noqa: E402
import hud_server as h  # noqa: E402
import uvicorn  # noqa: E402

TAG = lambda n=0: (datetime.datetime.now(h._tz()) + datetime.timedelta(days=n)).strftime("%Y-%m-%d")  # noqa: E731


def item(uid, summary, due=None, status="needs_action", **k):
    return {"uid": uid, "summary": summary, "status": status, **({"due": due} if due else {}), **k}


# Entität -> [Herkunft, Name, Fähigkeiten, Einträge]; 87 = anlegen, löschen, ändern, Datum, Beschreibung (wie Google Tasks in HA), 7 = ohne Datum (wie Keep)
L = {
    "todo.einkaufszettel": ["google_tasks", "Einkaufszettel", 87, [item("e1", "Milch"), item("e2", "Brot"), item("e3", "Butter", status="completed")]],
    "todo.meine_aufgaben": ["google_tasks", "Meine Aufgaben", 87, [item("t1", "Steuer machen", TAG(-2), description="Belege liegen im blauen Ordner"), item("t2", "Reifen wechseln", TAG(1))]],
    "todo.google_keep_ideen": ["google_keep_sync", "Google Keep Ideen", 7, [item("k1", "Hochbeet bauen"), item("k2", "<b>Regal</b> für den Keller")]],
    "todo.werkstatt": ["local_todo", "Werkstatt", 119, [item("w1", "Säge schärfen", TAG(3) + "T18:00:00+01:00")]],
    "todo.weg": ["google_tasks", "Alte Liste", 87, []],
}
rufe, st = [], {"nr": 0, "kaputt": False}
FELD = {"rename": "summary", "status": "status", "due_date": "due", "due_datetime": "due", "description": "description"}
BRAUCHT = {"due_date": 16, "due_datetime": 32, "description": 64}


async def ha_req(method, path, body=None, timeout=15.0):
    if st["kaputt"] and "todo" in path:
        raise httpx.ConnectError("aus")
    if path == "states":
        return [{"entity_id": e, "state": "unavailable" if e == "todo.weg" else str(sum(i["status"] != "completed" for i in v[3])),
                 "attributes": {"friendly_name": v[1], "supported_features": v[2]}} for e, v in L.items()]
    if path == "template":
        return "".join(f"{e}\t{v[0]}\n" for e, v in L.items()) if "states.todo" in body["template"] else ""
    if path.startswith("services/todo/get_items"):
        return {"service_response": {body["entity_id"]: {"items": [dict(i) for i in L[body["entity_id"]][3]]}}}
    if path.startswith("services/todo/"):
        art, v = path.rsplit("/", 1)[1], L[body["entity_id"]]
        rufe.append([art, body])
        if any(k in body and not v[2] & b for k, b in BRAUCHT.items()):   # so streng ist Home Assistant auch
            raise httpx.HTTPStatusError("500", request=httpx.Request("POST", "http://ha"), response=httpx.Response(500))
        neu = {FELD[k]: x for k, x in body.items() if k in FELD}
        if art == "add_item":
            st["nr"] += 1
            v[3].append({**item(f"n{st['nr']}", body["item"]), **neu})
        elif art == "update_item":
            next(i for i in v[3] if i["uid"] == body["item"]).update(neu)
        elif art == "remove_item":
            v[3][:] = [i for i in v[3] if i["uid"] not in body["item"]]
    return []


h.ha_req = ha_req
h._db_init()
h._notes_init()
h._secrets_save({**h._secrets_load(), "ha_url": "http://ha", "ha_token": "x"})
_t = datetime.datetime.now(h._tz()).replace(hour=9, minute=0, second=0, microsecond=0)
h.note_add("task", "Zahnarzt anrufen", (_t + datetime.timedelta(days=1)).timestamp())
h.note_add("task", "Keller aufräumen")
h.note_add("note", "WLAN-Kabel im Flur\nliegt hinter der Leiste, zweite Dose von links")


@h.app.get("/j/test-listen")
async def test_listen(kaputt: int = 0):
    st["kaputt"] = bool(kaputt)
    return h.JSONResponse({"listen": {e: v[3] for e, v in L.items()}, "rufe": rufe, "einst": {k: h._secrets_load().get(k) for k in ("ek_ziel", "g_tasks", "ha_todo")}})


@h.app.get("/j/test-sag")
async def test_sag(t: str):
    return h.JSONResponse(await h.phase2_intent(t, "testgeraet") or {})


for r in [r for r in h.app.router.routes if getattr(r, "path", "").startswith("/j/test-")]:
    h.app.router.routes.remove(r)
    h.app.router.routes.insert(0, r)
uvicorn.run(h.app, host="127.0.0.1", port=int(sys.argv[2]), log_level="warning")
