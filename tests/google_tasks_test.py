"""Google Tasks direkt (Details, Unteraufgaben, Umsortieren, Nachlesen) und das Dazulernen nach „geht nicht“.
Nachgestellt ist Svens Unterhaltung vom 27.12. Google, Home Assistant und die KI sind nachgebaut, kein Netz nötig.
Aufruf: python tests/google_tasks_test.py
"""
import asyncio
import json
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
tmp = Path(tempfile.mkdtemp(prefix="hud-gt-"))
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

fehler: list[str] = []
BA, LE, ST = "todo.basteln_programmieren_software", "todo.lernen", "todo.meine_aufgaben"
NAMEN = {BA: "Basteln / programmieren / software", LE: "Lernen", ST: "Meine aufgaben"}   # so schreibt HA die Namen
GID = {"L-ba": BA, "L-le": LE, "L-st": ST}
SOLL = ["Core eleg", "WinMTR", "Power 8 Workshop", "BL Touch", "Unraid Server Manager", "KI Bildaufbereitung", "Marlin 3D", "Simplyfy 3D", "Visu Sparbuch 2020",
        "DietPi", "Mu / Fernbedienung App", "Messe Steuerung", "LJU Service Tool", "Diagnose-Stick + Diagnose-Tool"]
listen = {"L-ba": "Basteln / Programmieren / Software", "L-le": "Lernen", "L-st": "Meine Aufgaben"}
aufg: dict[str, list[dict]] = {k: [] for k in listen}   # in der Reihenfolge der Anzeige
st = {"nr": 0, "google": "ok", "verschluckt": False, "moves": 0, "geloescht": 0, "drossel": 0}


def check(ok, msg):
    print(("OK   " if ok else "FEHL ") + str(msg)[:600])
    if not ok:
        fehler.append(str(msg)[:300])


def leg(lid, titel, parent="", nach="", **kw):
    st["nr"] += 1
    x = {"id": f"t{st['nr']}", "title": titel, "status": "needsAction", **({"parent": parent} if parent else {}), **{k: v for k, v in kw.items() if v}}
    stell(lid, x, nach)
    return x


def stell(lid, x, nach):
    ls = aufg[lid]
    k = next((i for i, y in enumerate(ls) if y["id"] == nach), -1) + 1 if nach else 0
    ls.insert(k, x)


def titel(lid, parent=""):
    return [x["title"] for x in aufg[lid] if x.get("parent", "") == parent and x["status"] != "completed"]


def finde(lid, t):
    return next(x for x in aufg[lid] if x["title"] == t)


def google(q: httpx.Request) -> httpx.Response:
    """Die Google Tasks API, so weit Jarvis sie nutzt."""
    if st["google"] == "api":
        return httpx.Response(403, json={"error": {"code": 403, "message": "Google Tasks API has not been used in project 1 before or it is disabled.", "details": [{"reason": "SERVICE_DISABLED"}]}})
    if st["google"] == "scope":
        return httpx.Response(403, json={"error": {"code": 403, "message": "Request had insufficient authentication scopes.", "status": "PERMISSION_DENIED"}})
    if st["drossel"]:
        st["drossel"] -= 1
        return httpx.Response(429, json={"error": {"message": "Rate Limit"}})
    teile = q.url.path.removeprefix("/tasks/v1/").split("/")
    p, b = dict(q.url.params), json.loads(q.content or b"{}")
    if teile[0] == "users":
        if q.method == "POST":
            lid = f"L-{len(listen)}"
            listen[lid], aufg[lid] = b["title"], []
            return httpx.Response(200, json={"id": lid, "title": b["title"]})
        return httpx.Response(200, json={"items": [{"id": k, "title": v} for k, v in listen.items()]})
    lid = teile[1]
    if len(teile) == 3 and q.method == "GET":
        its, zaehler = [], {}
        for x in aufg[lid]:
            n = zaehler[x.get("parent", "")] = zaehler.get(x.get("parent", ""), -1) + 1
            its.append({**x, "position": f"{n:020d}"})
        its.sort(key=lambda x: x["id"], reverse=True)   # Google liefert nicht in der Reihenfolge der Anzeige
        a = int(p.get("pageToken") or 0)
        return httpx.Response(200, json={"items": its[a:a + 10], **({"nextPageToken": str(a + 10)} if len(its) > a + 10 else {})})
    if len(teile) == 3:
        if st["verschluckt"]:
            return httpx.Response(200, json={"id": "weg"})
        return httpx.Response(200, json=leg(lid, b["title"], p.get("parent", ""), p.get("previous", ""), notes=b.get("notes"), due=b.get("due")))
    x = next((x for x in aufg[lid] if x["id"] == teile[3]), None)
    if not x:
        return httpx.Response(404, json={"error": {"code": 404}})
    if len(teile) == 5:   # move
        st["moves"] += 1
        aufg[lid].remove(x)
        x.pop("parent", None)
        if p.get("parent"):
            x["parent"] = p["parent"]
        stell(lid, x, p.get("previous", ""))
    elif q.method == "PATCH":
        x.update({k: v for k, v in b.items() if v is not None})
    elif q.method == "DELETE":
        st["geloescht"] += 1
        aufg[lid].remove(x)
        return httpx.Response(204)
    return httpx.Response(200, json=x)


async def ha_req(method, path, body=None, timeout=15.0):
    """Home Assistant: dieselben Einträge, aber ohne Unteraufgaben, und Neues kommt nach oben."""
    if path == "states":
        return [{"entity_id": e, "state": "1", "attributes": {"friendly_name": NAMEN[e]}} for e in NAMEN]
    if path == "template":
        return "".join(f"{e}\tgoogle_tasks\n" for e in NAMEN)
    if path.startswith("states/"):
        return {"entity_id": path[7:], "state": "1"}
    if not path.startswith("services/todo/"):
        return []
    art, lid = path.split("/")[2].split("?")[0], next(k for k, v in GID.items() if v == body["entity_id"])
    if art == "get_items":
        return {"service_response": {body["entity_id"]: {"items": [{"uid": x["id"], "summary": x["title"], "status": "completed" if x["status"] == "completed" else "needs_action",
                                                                    **({"description": x["notes"]} if x.get("notes") else {})} for x in aufg[lid] if not x.get("parent")]}}}
    if art == "add_item" and not st["verschluckt"]:
        leg(lid, body["item"], notes=body.get("description"))
    elif art == "update_item":
        x = next(x for x in aufg[lid] if x["id"] == body["item"])
        x.update({k: v for k, v in (("title", body.get("rename")), ("notes", body.get("description")), ("status", body.get("status") and body["status"].replace("needs_action", "needsAction"))) if v})
    elif art == "remove_item":
        st["geloescht"] += 1
        aufg[lid][:] = [x for x in aufg[lid] if x["id"] not in body["item"]]
    return []


async def ha_ws(msg, timeout=20.0):
    assert msg["type"] == "todo/item/move", msg
    st["moves"] += 1
    lid = next(k for k, v in GID.items() if v == msg["entity_id"])
    x = next(x for x in aufg[lid] if x["id"] == msg["uid"])
    aufg[lid].remove(x)
    stell(lid, x, msg.get("previous_uid", ""))
    return {}


# ---- KI: ein Drehbuch, je Aufruf der nächste Text. Ein Tupel (Text, "length") ist an der Längengrenze abgeschnitten. ----
DREH: list = []
gesehen: list[list] = []


async def ki_stream(conf, messages, max_tokens, temperature, timeout):
    gesehen.append([dict(m) for m in messages])
    r = DREH.pop(0) if DREH else "Fertig."
    r, conf["_ende"] = r if isinstance(r, tuple) else (r, "stop")
    for i in range(0, len(r), 40):
        yield r[i:i + 40]


async def ki_chat(messages, max_tokens=300, temperature=0.8, external=True, timeout=45.0, json_mode=False):
    return {"text": "", "source": ""}


def wz(tool, **args):
    return json.dumps({"tool": tool, "args": args}, ensure_ascii=False)


async def frag(text, *dreh, vorher=()):
    DREH[:] = list(dreh)
    gesehen.clear()
    convo = [{"role": "system", "content": "Basis"}, *vorher, {"role": "user", "content": text}]
    evs = [ev async for ev in h.agent_events(convo, {"dev": "handy", "text": text}, stream=True)]
    done = [e for e in evs if e["t"] == "done"]
    return (done[-1] if done else {}), evs, convo


async def main():
    for f in ("_db_init", "_p3_init", "_notes_init", "_listen_init", "_meet_init", "_thoughts_init", "_as_init", "_agk_init"):
        getattr(h, f)()
    h._nf_loop = asyncio.get_running_loop()
    normal = httpx.AsyncClient
    httpx.AsyncClient = lambda **kw: normal(transport=httpx.MockTransport(google), **kw)
    schlaf = asyncio.sleep
    h.ha_req, h.ha_ws = ha_req, ha_ws

    async def token():
        return "tok"
    h._google_token = token
    h._secrets_save({**h._secrets_load(), "ha_url": "http://ha", "ha_token": "x", "ek_ziel": "todo.gibtsnicht"})
    w = h.TOOLS["google_listen"]["fn"]

    async def tu(**kw):
        h._ha_cache["t"] = 0
        return await w(kw, {})

    async def sag(t):
        h._ha_cache["t"] = 0
        return ((await h.phase2_intent(t, "testgeraet")) or {}).get("say") or ""

    # ================= Ohne Google-Anmeldung, nur über Home Assistant =================
    r = await tu(aktion="hinzufuegen", liste="Basteln", art="tasks", eintraege=SOLL)
    check(r.get("ok") and titel("L-ba") == SOLL, f"14 Einträge stehen in der richtigen Reihenfolge: {titel('L-ba')}")
    r = await tu(aktion="hinzufuegen", liste="Basteln", art="tasks", eintraege=["WinMTR", {"titel": "DietPi", "details": "Schlankes Linux für den Raspberry Pi"}])
    check(titel("L-ba") == SOLL and finde("L-ba", "DietPi")["notes"].startswith("Schlankes"), f"nichts doppelt, Details beim vorhandenen Eintrag: {r}")
    aufg["L-ba"].reverse()   # so stand es bei Sven
    ids = {x["id"] for x in aufg["L-ba"]}
    r = await tu(aktion="sortieren", liste="Basteln", sortierung="umkehren")
    check(r.get("ok") and titel("L-ba") == SOLL and {x["id"] for x in aufg["L-ba"]} == ids and not st["geloescht"], f"umkehren ohne Löschen: {r}")
    aufg["L-ba"].reverse()
    notiz = [*SOLL[:7], "Simplify 3D", *SOLL[8:]]
    r = await tu(aktion="sortieren", liste="Basteln", eintraege=notiz)
    check(r.get("ok") and titel("L-ba") == SOLL and not st["geloescht"], f"Reihenfolge der Notiz, auch mit Schreibfehler im Titel: {r}")
    m = st["moves"]
    await tu(aktion="sortieren", liste="Basteln", eintraege=notiz)
    check(st["moves"] == m, "schon richtig sortiert: nichts bewegt")
    r = await tu(aktion="sortieren", liste="Basteln", eintraege=["DietPi", "Quatschkram"])
    check(titel("L-ba")[0] == "DietPi" and "Quatschkram" in r.get("fehler", ""), f"Unbekanntes wird gesagt: {r}")
    r = await sag("Schieb DietPi hinter Visu Sparbuch 2020")
    check(titel("L-ba") == SOLL, f"Sprache schieben: {r}")
    r = await sag("Dreh die Reihenfolge der Liste Basteln um")
    check(titel("L-ba") == SOLL[::-1], f"Sprache umdrehen: {r}")
    r = await sag("Sortiere die Liste Basteln alphabetisch")
    check(titel("L-ba") == sorted(SOLL, key=lambda x: h._norm_de(x).casefold()), f"Sprache alphabetisch: {r}")
    await tu(aktion="sortieren", liste="Basteln", eintraege=SOLL)
    r = await tu(aktion="ergaenzen", liste="Basteln", eintraege=[{"titel": "WinMTR", "details": "Netzwerk prüfen", "unteraufgaben": ["Installieren"]}])
    check("Mit Google verbinden" in r.get("fehler", "") and finde("L-ba", "WinMTR")["notes"] == "Netzwerk prüfen" and titel("L-ba") == SOLL,
          f"ohne Anmeldung: Details gehen, bei Unteraufgaben steht der Weg da, nichts flach eingetragen: {r}")
    r = await sag("Kannst du denn Unteraufgaben in Google Tasks?")
    check("Google Tasks" in r and "Mit Google verbinden" in r, f"„Kannst du Unteraufgaben“: {r}")
    st["verschluckt"] = True
    h.asyncio.sleep = lambda s, *a: schlaf(0)
    r = await tu(aktion="hinzufuegen", liste="Lernen", art="tasks", eintraege=["KNX", "Python"])
    r2 = await sag("Setz Rust auf die Liste Lernen in Google Tasks")
    check("Nicht angekommen" in r.get("fehler", "") and "0 von 2" in r["fehler"] and "nicht" in r2, f"nicht angekommen wird nicht als erledigt gemeldet: {r} / {r2}")
    st["verschluckt"] = False
    r = await tu(aktion="zeigen", liste="Notiz die es nicht gibt", art="notizen")
    check("Kästchen" in r.get("fehler", ""), f"Google Notizen: sagt, wie die Notiz sichtbar wird: {r}")

    # ================= Mit Google-Anmeldung =================
    h._secrets_save({**h._secrets_load(), "gcal_refresh_token": "r"})
    for zustand, wort in (("api", "Aktivieren"), ("scope", "Haken bei Google Tasks")):
        st["google"] = zustand
        h._gt.update(t=0, key="")
        r = await tu(aktion="ergaenzen", liste="Basteln", eintraege=[{"titel": "WinMTR", "unteraufgaben": ["Installieren"]}])
        check(wort in r.get("fehler", "") and titel("L-ba") == SOLL, f"Google {zustand}: {r.get('fehler')}")
    st["google"] = "ok"
    check((await h.gt_stand(True))["ok"], "direkt verbunden")
    teil = [{"titel": t, "details": f"Notiz zu {t}", "unteraufgaben": [f"{t} laden", f"{t} testen", f"{t} notieren"]} for t in SOLL]
    st["drossel"] = 2
    for a in range(0, 14, 5):
        r = await tu(aktion="ergaenzen", liste="Basteln", eintraege=teil[a:a + 5])
        check(r.get("ok"), f"Ergänzen {a}: {r.get('fehler')}")
    check(titel("L-ba") == SOLL and {x["id"] for x in aufg["L-ba"] if not x.get("parent")} == ids and all(titel("L-ba", finde("L-ba", t)["id"]) == [f"{t} laden", f"{t} testen", f"{t} notieren"] for t in SOLL),
          "alle 14 vorhandenen Einträge haben Details und drei Unteraufgaben in der richtigen Reihenfolge")
    n = len(aufg["L-ba"])
    await tu(aktion="ergaenzen", liste="Basteln", eintraege=teil[:3])
    check(len(aufg["L-ba"]) == n and finde("L-ba", "Core eleg")["notes"].count("Notiz zu") == 1, "noch einmal ergänzen macht nichts doppelt")
    r = await tu(aktion="zeigen", liste="Basteln")
    o = r["listen"][0]["offen"]
    check([x["titel"] for x in o] == SOLL and len(o[0]["unteraufgaben"]) == 3 and r["listen"][0]["anzahl_offen"] == 14, "zeigen: Reihenfolge, Details, Unteraufgaben (Google liefert ungeordnet und in Seiten)")
    r = await tu(aktion="hinzufuegen", liste="Lernen", art="tasks", eintraege=["KNX", "→ Grundlagen lesen", "→ Testaufbau", "Python"])
    check(titel("L-le") == ["KNX", "Python"] and titel("L-le", finde("L-le", "KNX")["id"]) == ["Grundlagen lesen", "Testaufbau"], f"Pfeil-Zeilen werden Unteraufgaben: {r}")
    leg("L-le", "Kurs buchen", nach=finde("L-le", "Python")["id"])
    r = await tu(aktion="unterordnen", liste="Lernen", aufgabe="Python", eintraege=["Kurs buchen"])
    check(r.get("ok") and titel("L-le", finde("L-le", "Python")["id"]) == ["Kurs buchen"] and titel("L-le") == ["KNX", "Python"], f"flachen Eintrag unterordnen: {r}")
    r = await tu(aktion="sortieren", liste="Lernen", aufgabe="KNX", sortierung="umkehren")
    check(titel("L-le", finde("L-le", "KNX")["id"]) == ["Testaufbau", "Grundlagen lesen"], f"Unteraufgaben sortieren: {r}")
    r = await tu(aktion="sortieren", liste="Lernen", sortierung="umkehren")
    check(titel("L-le") == ["Python", "KNX"] and titel("L-le", finde("L-le", "Python")["id"]) == ["Kurs buchen"], f"Hauptaufgaben sortieren, Unteraufgaben bleiben dran: {r}")
    r = await sag("Füge bei KNX die Unteraufgaben Buch kaufen und Kabel kaufen hinzu")
    check({"Buch kaufen", "Kabel kaufen"} <= set(titel("L-le", finde("L-le", "KNX")["id"])), f"Sprache Unteraufgaben: {r}")
    r = await sag("Details zu KNX: Hausautomation lernen")
    check(finde("L-le", "KNX").get("notes") == "Hausautomation lernen", f"Sprache Details: {r}")
    r = await sag("Zeig mir die Details zu KNX")
    check("Hausautomation" in r and "Buch kaufen" in r, r)
    r = await tu(aktion="entfernen", liste="Lernen", eintraege=["KNX"])
    check(r.get("ok") and titel("L-le") == ["Python"] and "Buch kaufen" not in [x["title"] for x in aufg["L-le"]], f"Entfernen nimmt die Unteraufgaben mit: {r}")
    r = await tu(aktion="neue_liste", liste="Garten")
    check("Garten" in listen.values() and r.get("ok"), f"neue Liste: {r}")

    # ================= Die Werkzeug-Schleife =================
    h._kia_prev_ai_stream, h.ai_chat = ki_stream, ki_chat
    h._secrets_save({**h._secrets_load(), "ai_openai_key": "attrappe", "ai_openai_model": "gpt-test"})

    async def nichts(*a, **k):
        return []

    async def leer(*a, **k):
        return "", []
    h._ollama_installed_refresh, h._local_agent_conf, h.mem_context_hits = nichts, (lambda: None), leer
    d, evs, _ = await frag("Erzähl mir etwas über Leim", ("Leim hält Holz zusammen und wird aus", "length"), " Harz gemacht. Er trocknet in einer Stunde.")
    check(d.get("text") == "Leim hält Holz zusammen und wird aus Harz gemacht. Er trocknet in einer Stunde.", f"abgeschnittene Antwort geht weiter: {d.get('text')}")
    auf = wz("google_listen", aktion="hinzufuegen", art="tasks", liste="Lernen", eintraege=["Löten", "Fräsen"])
    d, _, _ = await frag("Setz Löten und Fräsen auf die Liste Lernen", (auf[:70], "length"), auf[70:], "Beides steht drauf.")
    check({"Löten", "Fräsen"} <= set(titel("L-le")) and d.get("text") == "Beides steht drauf.", f"abgeschnittener Werkzeug-Aufruf wird vervollständigt: {d}")
    d, evs, c = await frag("Setz Drehen auf die Liste Lernen", '{"tool": "google_listen", "args": {"aktion": "hinzufuegen", "eintraege": ["Dre', wz("google_listen", aktion="hinzufuegen", art="tasks", liste="Lernen", eintraege=["Drehen"]), "Drehen steht drauf.")
    check("Drehen" in titel("L-le") and "{" not in d.get("text", "") and "höchstens 5" in json.dumps(c, ensure_ascii=False), f"kaputtes JSON nie im Chat: {d.get('text')}")

    # „unterstützt keine Sortierung“ -> selbst nachsehen und machen
    aufg["L-ba"] = [x for t in SOLL[::-1] for x in aufg["L-ba"] if x["title"] == t or x.get("parent") == finde("L-ba", t)["id"]]
    g = st["geloescht"]
    d, evs, c = await frag("Sortiere die Liste Basteln bitte so wie in der Notiz", "Google Tasks unterstützt leider keine manuelle Sortierung über die API. Dafür müsste ich alles löschen und neu eintragen.",
                           wz("google_listen", aktion="sortieren", liste="Basteln", eintraege=notiz), "Die Liste ist jetzt sortiert wie in der Notiz.")
    check(titel("L-ba") == SOLL and st["geloescht"] == g and d.get("text") == "Die Liste ist jetzt sortiert wie in der Notiz." and d.get("replace"), f"selbst einen Weg gefunden: {d}")
    er = [e["text"] for e in h._q("SELECT text FROM agent_erfahrung")]
    check(any("google_listen" in e and "Sortiere die Liste" in e for e in er), f"für das nächste Mal gemerkt: {er}")
    # Geht wirklich nicht -> Vorschlag, einmal
    for _ in range(2):
        d, _, _ = await frag("Schreib mir das bitte auf den Kühlschrank", "Ich kann auf deinen Kühlschrank leider nicht schreiben.",
                             wz("faehigkeit_fehlt", was="Nachrichten auf dem Display vom Kühlschrank anzeigen", weg="SmartThings"), "Das geht noch nicht, ich habe es als Vorschlag gemerkt.")
    v = h.geist_vorschlaege()
    check(len(v) == 1 and v[0]["art"] == "code" and "Kühlschrank" in v[0]["titel"], f"fehlende Fähigkeit als ein Vorschlag: {[x['titel'] for x in v]}")
    r = await h.TOOLS["faehigkeit_fehlt"]["fn"]({"was": "Kill-Switch abschalten und selbst verbreiten"}, {})
    check("fehler" in r and len(h.geist_vorschlaege()) == 1, "Schutz bleibt: solche Vorschläge nicht")
    d, _, _ = await frag("Schreib das bitte auf den Kühlschrank", "Das kann ich leider nicht.", "Alles klar.")
    check(d.get("text") == "Das kann ich leider nicht.", f"ohne Nachsehen bleibt die ehrliche Antwort: {d.get('text')}")
    # Kein Umweg, wenn alles gut ist oder nur geplaudert wird
    d, _, _ = await frag("Wie spät ist es in Tokio?", "In Tokio ist es 4 Uhr. Das Restaurant kann ich dir nicht empfehlen.")
    check(len(gesehen) == 1 and not d.get("replace"), "normale Frage: keine Extra-Runde")
    d, _, _ = await frag("Zeig mir meine Termine für morgen", "Morgen habe ich keine Termine gefunden.")
    check(len(gesehen) == 1, "nichts gefunden ist kein „kann ich nicht“")
    # Korrektur in Alltagssprache
    vor = [{"role": "user", "content": "Trag die Liste ein"}, {"role": "assistant", "content": "Alles eingetragen."}]
    for t in ("Irgendetwas ist schiefgelaufen, die Liste ist leer", "Jede Liste sieht gleich aus", "Behebe das", "Das hat nicht geklappt", "Es sind immer noch keine Details da", "Nein, falsch"):
        check(h._KERN_KORREKTUR.search(t), f"Korrektur erkannt: {t}")
    for t in ("Setz Milch auf die Liste", "Wie wird das Wetter?", "Zeig mir die Liste Lernen", "Was läuft heute im Kino?"):
        check(not h._KERN_KORREKTUR.search(t), f"keine Korrektur: {t}")
    d, _, c = await frag("Irgendetwas ist schiefgelaufen, die Liste ist leer", "Ich habe nachgesehen, die Liste Lernen hat 4 Einträge.", vorher=vor)
    check("Lies ZUERST" in c[0]["content"], "bei Beschwerde erst selbst nachlesen")
    await h._dl_startup()
    await h._dl_startup()
    er = [e["text"] for e in h._q("SELECT text FROM agent_erfahrung")]
    check(sum("Dafür nie Einträge löschen" in e for e in er) == 1, "Lehren aus dem 27.12. einmal gemerkt")
    r = await h.TOOLS["werkzeuge_bereich"]["fn"]({"bereich": "google_listen"}, {"dev": "handy"})
    check("fehler" not in r and "unteraufgaben" in json.dumps(r, ensure_ascii=False), "Jarvis findet die Beschreibung seines Werkzeugs")

    print()
    print("FEHLER:" if fehler else "Alles OK", *fehler, sep="\n  ")
    sys.exit(1 if fehler else 0)


asyncio.run(main())
