"""Google Notizen (Keep) und Google Tasks über Home Assistant: Sprache, Rückfrage, Werkzeuge, Einstellungen, Gehirn.
Home Assistant ist nachgebaut, kein Netz nötig. Aufruf: python tests/google_listen_test.py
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
tmp = Path(tempfile.mkdtemp(prefix="hud-gl-"))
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

fehler, rufe = [], []
KB, KE, KI = "todo.google_keep_baumarkt", "todo.google_keep_einkaufsliste", "todo.google_keep_ideen"
TA, TW, GR, LO = "todo.meine_aufgaben", "todo.arbeit", "todo.einkaufsliste", "todo.lokal"
TE = "todo.einkaufszettel"
listen = {
    KB: ["google_keep_sync", "Google Keep Baumarkt", [("1", "Schrauben", "needs_action", None), ("2", "Leim", "completed", None)]],
    KE: ["google_keep_sync", "Einkaufsliste", []],
    KI: ["google_keep_sync", "Ideen", [("3", "Hochbeet bauen", "needs_action", None)]],
    TA: ["google_tasks", "Meine Aufgaben", [("4", "Steuer machen", "needs_action", "2026-12-31")]],
    TW: ["google_tasks", "Arbeit", []],
    GR: ["kiraportal", "Einkaufsliste", []],
    LO: ["local_todo", "Lokal", []],
}
st = {"vorlage": True, "aus": set(), "nr": 10}


def check(ok, msg):
    print(("OK   " if ok else "FEHL ") + str(msg))
    if not ok:
        fehler.append(str(msg))


def http_fehler(code, path):
    q = httpx.Request("GET", "http://ha/api/" + path)
    return httpx.HTTPStatusError(str(code), request=q, response=httpx.Response(code, request=q))


async def ha_req(method, path, body=None, timeout=15.0):
    if path == "states":
        return [{"entity_id": e, "state": "unavailable" if e in st["aus"] else "1", "attributes": {"friendly_name": v[1]}} for e, v in listen.items()]
    if path.startswith("states/"):
        if path[7:] not in listen:
            raise http_fehler(404, path)
        return {"entity_id": path[7:], "state": "unavailable" if path[7:] in st["aus"] else "1"}
    if path == "template":
        if not st["vorlage"]:
            raise http_fehler(401, path)
        return "".join(f"{e}\t{v[0]}\n" for e, v in listen.items()) if "states.todo" in body["template"] else ""
    if path.startswith("services/todo/get_items"):
        its = [dict(uid=u, summary=s, status=z, **({"due": d} if d else {})) for u, s, z, d in listen[body["entity_id"]][2]]
        return {"service_response": {body["entity_id"]: {"items": its}}}
    if path.startswith("services/todo/"):
        art, e = path.rsplit("/", 1)[1], body["entity_id"]
        if listen[e][0] == "google_tasks" and "due_datetime" in body:
            raise http_fehler(500, path)
        rufe.append((art, body))
        if art == "add_item":
            st["nr"] += 1
            listen[e][2].append((str(st["nr"]), body["item"], "needs_action", body.get("due_date")))
        elif art == "update_item":
            listen[e][2] = [(u, s, body.get("status", z), d) if u == body["item"] else (u, s, z, d) for u, s, z, d in listen[e][2]]
        elif art == "remove_item":
            listen[e][2] = [x for x in listen[e][2] if x[0] not in body["item"]]
        return []
    if path.startswith("services/"):
        rufe.append((path[9:], body))
    return []


def drin(e):
    return [s for _, s, z, _ in listen[e][2] if z != "completed"]


async def main():
    h._db_init()
    h._p3_init()
    h._notes_init()
    h._listen_init()
    h._meet_init()
    h._thoughts_init()
    h._as_init()
    echt_req, h.ha_req = h.ha_req, ha_req
    h._nf_loop = asyncio.get_running_loop()
    h._secrets_save({**h._secrets_load(), "ha_url": "http://ha", "ha_token": "x"})
    dev = "testgeraet"

    async def sag(t):
        h._ha_cache["t"] = 0
        return ((await h.phase2_intent(t, dev)) or {}).get("say") or ""

    ls = {li["id"]: li["art"] for li in await h.gl_listen()}
    check(ls == {KB: "notizen", KE: "notizen", KI: "notizen", TA: "tasks", TW: "tasks"}, f"nur Google-Listen erkannt: {ls}")
    r = await sag("Welche Google-Listen habe ich?")
    check("„Baumarkt“" in r and "„Arbeit“" in r and "Lokal" not in r, r)

    # Zeigen
    r = await sag("Was steht in meinen Google Notizen?")
    check("Baumarkt: Schrauben." in r and "Hochbeet" in r and "Leim" not in r and "Steuer" not in r, r)
    check(any(a == "google_keep_sync/request_sync" for a, _ in rufe), "vor dem Lesen bei Google nachgefragt")
    r = await sag("Zeig mir Google Tasks")
    check("Steuer machen (bis 31.12.)" in r, r)
    r = await sag("Was steht auf der Liste Baumarkt in Google Notizen?")
    check(r == "Auf „Baumarkt“ steht: Schrauben.", r)

    # Eintragen
    r = await sag("Schreib Dübel, Farbe und Pinsel auf die Baumarkt-Liste in Google Notizen")
    check(drin(KB)[1:] == ["Dübel", "Farbe", "Pinsel"], f"{r} {drin(KB)}")
    r = await sag("Jarvis, setz bitte Holz in Google Keep auf die Liste Baumarkt")
    check(drin(KB)[-1] == "Holz", r)
    r = await sag("Setz Nägel auf die Liste Baumarkt")
    check(drin(KB)[-1] == "Nägel", f"ohne das Wort Google: {r}")
    r = await sag("Kannst du Kleber in Google Notizen auf die Liste Baumarkt schreiben?")
    check(drin(KB)[-1] == "Kleber", r)
    r = await sag("Neue Google-Aufgabe: Müller und Söhne anrufen")
    check(drin(TA)[-1] == "Müller und Söhne anrufen", f"Standard-Liste, Satz bleibt ganz: {r} {drin(TA)}")
    r = await sag("Trag Müll rausbringen morgen um 18 Uhr in Google Tasks ein")
    b = rufe[-1][1]
    check(b["item"] == "Müll rausbringen" and b.get("due_date") and b.get("description") == "um 18:00 Uhr", f"mit Datum: {r} {b}")

    r = await sag("Setz Reifen bestellen bis 5.1. in Google Tasks")
    check(rufe[-1][1]["item"] == "Reifen bestellen" and rufe[-1][1].get("due_date", "").endswith("-01-05") and "description" not in rufe[-1][1], f"{r} {rufe[-1]}")

    # Rückfrage, wenn unklar ist, welche Liste
    n = len(rufe)
    r = await sag("Notiere in Google Notizen: Garage streichen")
    check("Auf welche Liste?" in r and len(rufe) == n, r)
    r = await sag("Ideen")
    check(drin(KI)[-1] == "Garage streichen", f"Antwort auf Rückfrage: {r}")
    r = await sag("Ideen")
    check(drin(KI).count("Garage streichen") == 1 and "Garage" not in r, "Rückfrage gilt nur einmal")
    r = await sag("Nimm für Google Notizen die Liste Ideen")
    check(h._secrets_load().get("g_notizen") == KI, r)
    r = await sag("Schreib Teich anlegen in meine Google Notizen")
    check(drin(KI)[-1] == "Teich anlegen", r)

    # Abhaken und streichen
    r = await sag("Hake Schrauben in Google Notizen ab")
    check(rufe[-1] == ("update_item", {"entity_id": KB, "item": "1", "status": "completed"}), r)
    r = await sag("Streich Holz von der Liste Baumarkt in Google Notizen")
    check(rufe[-1][0] == "remove_item" and "Holz" not in drin(KB), r)
    n = len(rufe)
    r = await sag("Lösch Raumschiff aus Google Tasks")
    check("finde ich dort nicht" in r and not [x for x in rufe[n:] if x[0] == "remove_item"], r)
    n = len(rufe)
    await sag("Lösch alles aus Google Notizen")
    check(not [x for x in rufe[n:] if x[0] == "remove_item"], "alles löschen nie per festem Befehl")
    r = await sag("Schreib Hammer auf die Liste Garten in Google Notizen")
    check("finde ich dort nicht" in r and "„Ideen“" in r, r)

    # Was nicht gemeint ist, bleibt wie es war
    for satz in ("Setz Milch auf die Aufgabenliste", "Pack das Lied auf die Playlist", "Was steht auf der Liste?", "Google mal Notizen",
                 "Öffne Google Tasks", "Notiere Reifen wechseln", "Setz Eier auf die Regalblick-Einkaufsliste", "Kannst du Google Notizen?"):
        check(h.gl_parse(satz) is None, f"nicht für Google: {satz}")
    check(await h.gl_answer("Schreib Max auf die Liste Unbekannt", dev) is None, "unbekannte Liste ohne Google: weiter wie bisher")

    # Einkaufszettel: fest die Einkaufsliste in Google Tasks, auch wenn es die von Grocy gibt
    r = await sag("Setz Milch auf die Einkaufsliste")
    check("Welche Liste in Google Tasks" in r and "„Arbeit“" in r and not drin(GR), f"keine Einkaufsliste in Tasks: fragen, nicht still Grocy: {r}")
    r = await sag("Arbeit")
    check(drin(TW) == ["Milch"] and h._ek_liste() == TW, f"Antwort gemerkt und eingetragen: {r}")
    listen[TW][2].clear()
    h._secrets_save({**h._secrets_load(), "ek_ziel": ""})
    listen[TE] = ["google_tasks", "Einkaufszettel", []]
    listen["todo.alt"] = ["google_tasks", "Einkaufsliste alt", []]
    r = await sag("Setz zwei Milch und Brot auf die Einkaufsliste")
    check(drin(TE) == ["2 Milch", "Brot"] and not drin(GR) and not drin(KE), f"Einkauf in Google Tasks: {r}")
    listen[TE][2].append(("99", "Eier", "needs_action", None))
    r = await sag("Was steht auf dem Einkaufszettel?")
    check("2 Milch, Brot und Eier" in r and ("homeassistant/update_entity", {"entity_id": TE}) in rufe, f"zeigen, vorher aufgefrischt: {r}")
    await sag("Hake Milch auf der Einkaufsliste ab")
    check(drin(TE) == ["Brot", "Eier"], "abhaken in Google Tasks")
    out = await h.TOOLS["einkaufsliste"]["fn"]({"aktion": "hinzufuegen", "produkte": ["Salz"]}, {})
    check(out.get("ok") and drin(TE)[-1] == "Salz" and not drin(GR), f"Werkzeug der KI: {out}")
    st["vorlage"] = False
    h._gl_dom.update(t=0, d={})
    await sag("Setz Mehl auf die Einkaufsliste")
    check(drin(TE)[-1] == "Mehl" and not drin(GR), "Herkunft gerade nicht lesbar: trotzdem die bekannte Liste")
    st["vorlage"] = True
    await sag("Setz Tee auf die Einkaufsliste in Google Notizen")
    check(drin(KE) == ["Tee"], "Einkaufsliste ausdrücklich in Google Notizen")
    r = await sag("Nimm für den Einkauf Google Notizen")
    check(h._ek_liste() == KE, r)
    await sag("Setz Brot auf den Einkaufszettel")
    check(drin(KE) == ["Tee", "Brot"], "Einkauf jetzt in Google Notizen")
    h._secrets_save({**h._secrets_load(), "ek_ziel": "todo.weg"})
    r = await sag("Setz Reis auf die Einkaufsliste")
    check("nicht mehr" in r and "Reis" not in drin(GR) + drin(TE), r)
    r = await sag("Einkäufe ab jetzt wieder auf Grocy")
    check(h._ek_liste() == GR, r)
    r = await sag("Nimm für den Einkauf Google Tasks")
    check(h._ek_liste() == TE, r)

    # Aufgaben abgleichen, Notizen spiegeln
    h.note_add("task", "Reifen wechseln", h.time.time() + 86400)
    r = await sag("Gleiche meine Aufgaben mit Google Tasks ab")
    check("Reifen wechseln" in drin(TA) and "due_date" in next(b for a, b in reversed(rufe) if a == "add_item"), f"{r} {drin(TA)}")
    check(any(x["text"] == "Steuer machen" for x in h._q("SELECT text FROM notes WHERE kind='task'")), "Google-Aufgabe kommt zu Jarvis")
    r = await sag("Gleiche meine Aufgaben nicht mehr mit Google Tasks ab")
    check(not h._secrets_load().get("ha_todo"), r)
    n = len(drin(KI))
    h.note_add("note", "Nur bei Jarvis")
    r = await sag("Schreib meine Notizen immer auch in Google Notizen")
    check(h._secrets_load().get("g_spiegel") is True, r)
    h.note_add("note", "Auch bei Google")
    await asyncio.sleep(0.3)
    check(drin(KI)[n:] == ["Auch bei Google"], f"Spiegeln: {drin(KI)}")
    r = await sag("Schreib meine Notizen nicht mehr in Google Notizen")
    check(h._secrets_load().get("g_spiegel") is False, r)

    # Werkzeuge für die KI
    w, e = h.TOOLS["google_listen"]["fn"], h.TOOLS["google_listen_einstellen"]["fn"]
    out = await w({"aktion": "hinzufügen", "art": "tasks", "liste": "Arbeit", "eintraege": ["Angebot"], "faellig": "24.12."}, {})
    check(out.get("ok") and drin(TW) == ["Angebot"] and listen[TW][2][-1][3], f"Werkzeug eintragen: {out}")
    out = await w({"aktion": "zeigen", "art": "tasks", "liste": "Arbeit"}, {})
    check(out["listen"][0]["offen"][0]["titel"] == "Angebot" and out["listen"][0]["offen"][0]["faellig"], f"Werkzeug zeigen: {out}")
    check("fehler" in await w({"aktion": "hinzufuegen"}, {}), "Werkzeug ohne Einträge")
    check("fehler" in await e({"was": "quatsch"}, {}), "Werkzeug: unbekannte Einstellung")

    # Gehirn: je Liste ein Eintrag, Einkäufe nicht
    await h._discover_ha()
    f = [x["text"] for x in h._q("SELECT text FROM facts WHERE ref LIKE 'glist:%'")]
    check(any("„Ideen“" in x and "Teich anlegen" in x for x in f) and not any("Einkauf" in x for x in f), f"Gehirn: {f}")

    # Nicht erreichbar, und ohne Vorlagen-Recht
    st["aus"].add(KB)
    r = await sag("Schreib Lack auf die Liste Baumarkt in Google Notizen")
    check("nicht erreichbar" in r, r)
    st["vorlage"] = False
    h._gl_dom.update(t=0, d={})
    check({li["id"] for li in await h.gl_listen()} == {KB, KE, KI}, "ohne Vorlagen-Recht am Namen erkannt")

    # Das echte Home Assistant antwortet auf Vorlagen mit reinem Text, nicht mit JSON
    def antwort(q):
        if q.url.path == "/api/template":
            return httpx.Response(200, text=f"{TE}\tgoogle_tasks\n{GR}\tkiraportal")
        return httpx.Response(200, json=[{"entity_id": e, "state": "1", "attributes": {}} for e in (TE, GR)])

    normal = httpx.AsyncClient
    httpx.AsyncClient = lambda **kw: normal(transport=httpx.MockTransport(antwort), **kw)
    h.ha_req = echt_req
    h._ha_cache["t"] = 0
    h._gl_dom.update(t=0, d={})
    ls = [(li["id"], li["art"]) for li in await h.gl_listen()]
    httpx.AsyncClient = normal
    check(ls == [(TE, "tasks")], f"Text-Antwort der Vorlage gelesen: {ls}")

    print()
    print("FEHLER:" if fehler else "Alles OK", *fehler, sep="\n  ")
    sys.exit(1 if fehler else 0)


asyncio.run(main())
