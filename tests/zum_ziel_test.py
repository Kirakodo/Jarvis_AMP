"""Gespräche zum Ziel führen (Svens Chat vom 29.12.):
* 21:58 „Erstelle mir 3 adguard Blacklisten …“ -> „Das hat leider nicht geklappt: Keine KI erreichbar.“ Jetzt: warten und weiter versuchen.
* 22:26 „Versuche neu“ -> Jarvis suchte im Internet nach „Versuche neu“. Jetzt: die letzte echte Bitte noch einmal.
* Neustart mitten in einer Aufgabe oder Antwort: geht danach weiter, ohne etwas doppelt zu tun.
Nachgebaute KI, kein Netz. Aufruf: python tests/zum_ziel_test.py [andere hud_server.py]
"""
import asyncio
import json
import re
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
tmp = Path(tempfile.mkdtemp(prefix="hud-ziel-"))
shutil.copy2(sys.argv[1] if len(sys.argv) > 1 else ROOT / "server" / "hud" / "hud_server.py", tmp / "hud_server.py")
for k in [k for k in os.environ if k.startswith(("JARVIS_", "OPENJARVIS_"))]:
    os.environ.pop(k)
os.environ["OPENJARVIS_HOME"] = str(tmp / "daten")
os.environ["HOME"] = os.environ["USERPROFILE"] = str(tmp)
sys.path.insert(0, str(tmp))
os.chdir(tmp)
import httpx  # noqa: E402
import hud_server as h  # noqa: E402

ADGUARD = ("Erstelle mir 3 adguard Blacklisten\n1. Für Werbung bei streaming Diensten\n2. Werbung bei bekannten pornoseiten\n"
           "4. Eine Liste um paywals zu umgehen")
FEHLER = "Das hat leider nicht geklappt: Keine KI erreichbar."
fehler: list[str] = []


def ok(c, m):
    print(("ok   " if c else "FEHLT ") + m, flush=True)
    if not c:
        fehler.append(m)


SEC = {"ai_openai_key": "attrappe", "ai_openai_model": "gpt-test"}
h._secrets_load = lambda: dict(SEC)
AUS = {"n": 0, "grund": "HTTP 503: überlastet"}   # so oft fällt die KI noch aus
GEFRAGT: list[list[dict]] = []
ANTWORT: list[str] = []
SUCHE: list[str] = []


async def fake_stream(conf, messages, *a):
    GEFRAGT.append([dict(m) for m in messages])
    if AUS["n"] > 0:
        AUS["n"] -= 1
        h._ai_last_error[conf["provider"]] = AUS["grund"]
        raise RuntimeError(AUS["grund"])
    yield ANTWORT.pop(0) if ANTWORT else "Hier ist deine Antwort."


async def fake_call(conf, messages, *a):
    if "Du bist der Planer von Jarvis" in str(messages[0]["content"]):
        return json.dumps({"steps": [{"title": f"Liste {i}", "prompt": f"Schreibe Liste {i}", "web": False, "after": []} for i in (1, 2, 3)]})
    try:
        return "".join([p async for p in fake_stream(conf, messages)])
    except RuntimeError:
        return None


async def suche(q, *a, **k):
    SUCHE.append(q)
    return {"text": "Treffer", "sources": [], "provider": "openai"}


async def nichts(*a, **k):
    return []


async def leer_text(*a, **k):
    return ""


async def leer(*a, **k):
    return "", []

h._kia_prev_ai_stream, h._kia_prev_ai_call = fake_stream, fake_call
h.web_search, h._ollama_installed_refresh, h.mem_context_hits = suche, nichts, leer
h._local_agent_conf = lambda: None
h._ai_off = lambda s: {"lokal"}
h.agk_cfg = lambda _f=h.agk_cfg: {**_f(), "planen": False, "pruefen": False, "lernen": False}
h.ZIEL_PAUSEN = (0.05,)
PUSH: list = []


async def push(text, *a, **k):
    PUSH.append(text)
h.push = push
TAT: list = []


@h._tool("test_schalten", "Testlicht schalten", {}, "normal")
async def _t1(a, ctx):
    TAT.append(1)
    await asyncio.sleep(30)
    return {"ok": True}


def frage_von(msgs):
    return next(m["content"] for m in reversed(msgs) if m["role"] == "user")


async def chat(c, msgs, dev="handy1"):
    r = await c.post("/j/chat/stream", json={"messages": msgs}, headers={"X-Jarvis-Device": dev})
    if "json" in r.headers["content-type"]:
        return [r.json()]
    return [json.loads(z[6:]) for z in r.text.splitlines() if z.startswith("data: ")]


async def aufgabe(c, tid, s=15.0):
    t0 = time.time()
    while time.time() - t0 < s:
        t = (await c.get(f"/j/tasks/{tid}?full=1")).json()
        if t["status"] != "denkt":
            return t
        await asyncio.sleep(0.05)
    return t


U = lambda t: {"role": "user", "content": t}  # noqa: E731
A = lambda t, **k: {"role": "assistant", "content": t, **k}  # noqa: E731


async def main():
    KATALOG = {"t": time.time(), "zeilen": ["- Smart-TV: Werbung am Fernseher https://katalog.example/filter_7.txt"]}   # kein Netz im Test
    for f in (h._db_init, h._notes_init, h._listen_init, h._p3_init, h._as_init, h._thoughts_init, h._agk_init):
        f()
    h._kv_set("ziel_filterkatalog", KATALOG)
    abnahme, h.ziel_abnahme = h.ziel_abnahme, leer_text   # erst ab Punkt 10, die Attrappe liefert vorher nichts Fertiges
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=h.app, client=("127.0.0.1", 0)), base_url="http://t", timeout=60) as c:
        # 1. Svens Chat: Die KI fällt mitten in der Aufgabe aus und kommt wieder
        AUS["n"] = 5
        t = (await c.post("/j/tasks", json={"text": ADGUARD, "messages": [U(ADGUARD)]}, headers={"X-Jarvis-Device": "handy1"})).json()
        t = await aufgabe(c, t["id"])
        ok(t["status"] == "fertig" and "Keine KI" not in t["result"], f"Aufgabe kommt trotz Ausfall ans Ziel: {t['status']} {t['result'][:80]}")
        # 2. „Versuche neu“: die Bitte von vorhin, nicht die Wörter (das HUD schickt Fehlermeldungen nicht mit)
        GEFRAGT.clear()
        ev = await chat(c, [U("Aktualisier alles"), A("Ich aktualisiere alles."), U(ADGUARD), U("Versuche neu")])
        ok(ev[-1].get("t") == "done" and "adguard" in frage_von(GEFRAGT[-1]).lower(), f"Chat: „Versuche neu“ = letzte Bitte ({frage_von(GEFRAGT[-1])[:60]!r})")
        GEFRAGT.clear()
        ANTWORT[:] = [json.dumps({"tool": "websuche", "args": {"frage": "Versuche neu"}}), "Fertig."]
        await chat(c, [U(ADGUARD), A(FEHLER), U("Versuche neu")])
        ok(SUCHE and "Versuche neu" not in SUCHE and "adguard" in SUCHE[-1].lower(), f"Websuche nie nach „Versuche neu“: {SUCHE}")
        if len(sys.argv) > 1:
            return

        # 3. Welche Sätze sind Folgesätze?
        kaputt, gut = [U(ADGUARD), A(FEHLER, error=True)], [U(ADGUARD), A("Hier sind die drei Listen: …")]
        for s in ("Versuche neu", "versuch es nochmal", "Versuch das bitte noch mal", "Jarvis, probier es erneut", "Mach das nochmal", "Bitte noch einmal versuchen",
                  "Kannst du es nochmal versuchen?", "neuer Versuch"):
            ok(h.ziel_folge(s, kaputt).get("neu") == ADGUARD and h.ziel_folge(s, gut).get("neu") == ADGUARD, f"noch einmal: {s}")
        for s in ("nochmal", "mach weiter", "weiter", "und jetzt?", "Und?", "wiederhole das", "ja mach das", "Leg los", "Hat es geklappt?", "Bist du fertig?"):
            ok(h.ziel_folge(s, kaputt).get("neu") == ADGUARD and h.ziel_folge(s, gut).get("thema") == ADGUARD, f"je nach letzter Antwort: {s}")
        for s in ("Mach das Licht nochmal an", "Starte neu", "Starte den Server neu", "Versuche den Drucker neu zu verbinden", "Wie wird das Wetter?", "Ja", "Nein", "Danke",
                  "Weiter mit Musik", "Mach die Heizung aus", "Und morgen?", "Was ist jetzt mit dem Paket?", "Spiel das nochmal ab", "Erinnere mich noch einmal um 8", ""):
            ok(not h.ziel_folge(s, kaputt), f"eigene Bitte: {s!r}")
        ok(h.ziel_folge("Versuche neu", [*kaputt, U("Versuche neu"), A(FEHLER), U("ok")]).get("neu") == ADGUARD, "über mehrere „Versuche neu“ hinweg")
        ok(h.ziel_folge("Versuche neu", []) == {}, "ohne Verlauf bleibt der Satz, wie er ist")
        r = (await c.post("/j/folge", json={"text": "Versuche neu", "messages": kaputt})).json()
        ok(r == {"neu": ADGUARD, "i": 0}, f"/j/folge: {str(r)[:60]}")
        h._pending["handy1"] = {"id": "x"}
        ok(h.ziel_verlauf([*kaputt, U("ja mach das")], "handy1")[1] == {}, "offene Ja/Nein-Frage geht vor")
        h._pending.clear()
        GEFRAGT.clear()
        await chat(c, [*gut, U("und jetzt?")])
        ok("kurzer Folgesatz" in GEFRAGT[-1][0]["content"] and frage_von(GEFRAGT[-1]) == "und jetzt?", "Folgesatz nach guter Antwort: KI weiß, worum es geht")
        GEFRAGT.clear()
        res = await h._ha_assist_run("Versuche neu", [U("Erkläre mir Photosynthese"), U("Versuche neu")])
        ok("Photosynthese" in frage_von(GEFRAGT[-1]) and res["text"], "Home Assistant/SMS/Telefon/Discord ebenso")

        # 4. Gespräch wartet, statt aufzugeben, und nennt sonst den echten Grund
        AUS["n"] = 3
        ev = await chat(c, [U("Erkläre mir Photosynthese")])
        ok(ev[-1].get("t") == "done" and any("versuche es weiter" in str(e.get("text")) for e in ev if e.get("t") == "status"), f"Chat wartet sichtbar: {ev[-1]}")
        AUS.update(n=99, grund="HTTP 401: invalid key")
        t0 = time.time()
        ev = await chat(c, [U("Erkläre mir Photosynthese")])
        ok(ev[-1].get("t") == "local" and time.time() - t0 < 5 and "Schlüssel" in h.ziel_grund(["openai"]), "falscher Schlüssel: kein sinnloses Warten")
        t = (await c.post("/j/tasks", json={"text": ADGUARD, "messages": []})).json()
        t = await aufgabe(c, t["id"])
        ok(t["status"] == "Fehler" and "Schlüssel wird nicht angenommen" in t["result"] and "Versuche neu" in t["result"], f"echter Grund: {t['result'][:120]}")
        ok(h._ZF_FEHLER.search(t["result"]) is not None, "eigene Fehlermeldung wird als Fehlschlag erkannt")
        # nur das Zusammenführen scheitert: fertige Teile kommen trotzdem
        AUS["n"] = 0
        alt = h.ziel_gedanke

        async def nur_teile(t, *a, **k):
            if t["kind"] == "zusammenführen":
                raise RuntimeError("Keine KI hat geantwortet")
            return await alt(t, *a, **k)
        h.ziel_gedanke = nur_teile
        t = await aufgabe(c, (await c.post("/j/tasks", json={"text": ADGUARD, "messages": []})).json()["id"])
        h.ziel_gedanke = alt
        ok(t["status"] == "fertig" and t["result"].count("## Liste") == 3, "fertige Teile gehen nicht verloren")

        # 5. Neustart mitten in der Aufgabe
        AUS.update(n=9999, grund="All connection attempts failed")
        t = (await c.post("/j/tasks", json={"text": ADGUARD, "messages": []})).json()
        await asyncio.sleep(0.3)
        th = h._q("SELECT id FROM thoughts WHERE task=? ORDER BY n", (t["id"],))
        job = h._task_jobs[t["id"]]
        await h._ziel_shutdown()
        job.cancel()
        await asyncio.sleep(0.05)
        h._ziel_aus.clear()
        h._q("UPDATE thoughts SET status='fertig', output='Liste eins steht' WHERE id=?", (th[0]["id"],))
        bg = h._q("INSERT INTO tasks(ts, device, text, files, status) VALUES(?, 'x', 'Lernlauf', '[]', 'denkt')", (time.time(),))
        AUS["n"] = 0
        GEFRAGT.clear()
        h._thoughts_init()
        await h.ziel_nach_neustart()
        t = await aufgabe(c, t["id"])
        ok(t["status"] == "fertig" and t["thoughts"][0]["output"] == "Liste eins steht" and len(GEFRAGT) == 3, f"Aufgabe geht nach dem Neustart weiter ({t['status']}, {len(GEFRAGT)} KI-Fragen)")
        AUS["n"] = 9999
        x = (await c.post("/j/tasks", json={"text": ADGUARD, "messages": []})).json()
        await asyncio.sleep(0.2)
        await c.post(f"/j/tasks/{x['id']}/stop")
        ok((await aufgabe(c, x["id"], 2))["status"] == "abgebrochen", "„Beenden“ beendet auch beim Warten auf die KI")
        AUS["n"] = 0
        ok(h._q("SELECT status FROM tasks WHERE id=?", (bg,), one=True)["status"] == "abgebrochen", "Hintergrund-Arbeit bleibt abgebrochen")

        # 6. Neustart mitten in einer Chat-Antwort
        ok(not h._ziel_offene(), f"beantwortete Bitten bleiben nicht offen: {h._ziel_offene()}")
        AUS["n"] = 9999
        lauf = asyncio.create_task(chat(c, [U("Erkläre mir Photosynthese")], "handy2"))
        await asyncio.sleep(0.3)
        ok(len(h._ziel_offene()) == 1, "laufende Bitte ist gemerkt")
        await h._ziel_shutdown()
        h._chat_runs["handy2"].task.cancel()
        await lauf
        h._ziel_aus.clear()
        AUS["n"] = 0
        await h.ziel_nach_neustart()
        late = (await c.get("/j/chat/late", headers={"X-Jarvis-Device": "handy2"})).json()["items"]
        ok(len(late) == 1 and late[0]["ok"] and late[0]["text"] == "Hier ist deine Antwort." and not h._ziel_offene(), f"Antwort nach Neustart nachgereicht: {late}")
        # schon etwas getan: nicht doppelt
        ANTWORT[:] = [json.dumps({"tool": "test_schalten", "args": {}})]
        lauf = asyncio.create_task(chat(c, [U("Schalte bitte das Testgerät um")], "handy2"))
        await asyncio.sleep(0.5)
        await h._ziel_shutdown()
        h._chat_runs["handy2"].task.cancel()
        await lauf
        h._ziel_aus.clear()
        await h.ziel_nach_neustart()
        late = (await c.get("/j/chat/late", headers={"X-Jarvis-Device": "handy2"})).json()["items"]
        ok(len(TAT) == 1 and len(late) == 1 and not late[0]["ok"] and "neu gestartet" in late[0]["text"], f"Aktion nicht doppelt: {len(TAT)}x, {late}")
        ok(h.ziel_folge("Mach weiter", [U("Schalte bitte das Testgerät um"), A(late[0]["text"])]).get("neu"), "danach geht „Mach weiter“")
        # Stopp durch den Nutzer bleibt Stopp
        AUS["n"] = 9999
        lauf = asyncio.create_task(chat(c, [U("Erkläre mir Photosynthese")], "handy2"))
        await asyncio.sleep(0.3)
        await c.post("/j/chat/stop", headers={"X-Jarvis-Device": "handy2"})
        await lauf
        ok(not h._ziel_offene(), "Stopp: wird nicht wieder aufgenommen")
        AUS["n"] = 0
        ANTWORT.clear()

        # 7. „Gib mir die Listen“ meint die Bitte von vorhin
        for s in ("Gib mir die listen", "Gib mir die Listen als Datei", "zeig mir die Listen", "wo bleiben die Listen?", "als Datei bitte", "Schick mir das Ergebnis"):
            ok(h.ziel_folge(s, [U(ADGUARD), A(FEHLER)]).get("neu") == ADGUARD, f"nach Fehler neu: {s}")
            f = h.ziel_folge(s, [U(ADGUARD), A("Hier sind drei Listen: a, b, c.")])
            ok(f.get("thema") == ADGUARD and f.get("gib"), f"nach Antwort: gehört dazu: {s} {f}")
        for s in ("Gib mir die Einkaufsliste", "Zeig mir die Kameras", "Wo ist mein Handy?", "Mach das Licht an", "Ich will ein Rezept für Pizza"):
            ok(not h.ziel_folge(s, [U(ADGUARD), A(FEHLER)]), f"eigene Bitte: {s}")
        ok(h.ziel_folge("Gib mir die Listen", [U(ADGUARD), A(FEHLER), U("Gib mir die listen"), A(FEHLER)]).get("neu") == ADGUARD, "auch beim zweiten Nachfragen")

        # 8. Fertiges als Datei
        LISTE = "! Werbung\n||ads.example.com^\n||track.example.net^"
        ANTWORT[:] = [f"Hier ist deine Liste.\n```datei:streaming.txt\n{LISTE}\n```\nViel Spaß."]
        ev = await chat(c, [U("Erstelle mir eine Sperrliste mit zwei Einträgen")])
        fertig = ev[-1]["text"]
        m = re.search(r"\[📄 streaming\.txt\]\((/j/files/\d+/raw)\) · 3 Zeilen", fertig)
        ok(m and "||ads" not in fertig and "Viel Spaß" in fertig, f"Datei statt Block: {fertig!r}")
        ok("||ads" not in "".join(e.get("text", "") for e in ev if e.get("t") == "delta"), "Inhalt wird nicht vorgelesen")
        r = await c.get(m.group(1)) if m else None
        ok(r is not None and r.text.strip() == LISTE and "streaming.txt" in r.headers["content-disposition"], "Datei lässt sich laden, Inhalt vollständig")
        ok("ads.example.com" in h.ziel_datei_ctx([A(fertig)]), "Folgefrage kennt den Inhalt")
        ok("📄" in h.ziel_dateien("Deine Domains:\n```\na.de\nb.de\n```", "Gib mir Domains"), "namenloser Block geht nicht verloren")
        fb = '```fragebogen\n{"titel": "x"}\n```'
        ok(h.ziel_dateien(fb, "frag mich") == fb, "Fragebogen bleibt")
        ok(h.ziel_dateien("[📄 x.txt](/j/files/99999/raw)", "") == "x.txt", "erfundene Datei wird nicht angeboten")
        ok("📄" in h.ziel_dateien("Ein langer Text. " * 30, "Schreib mir das als Datei"), "„als Datei“ wird immer eine Datei")
        ok(h._datei_name("datei:../../etc/passwd", "") == "passwd.txt", "Dateiname ohne Pfad")
        strom = h._DateiStrom()
        ok("".join(strom.rein(z) for z in "Los `x` ```datei:a.txt\ngeheim\n``` Ende") == "Los `x`  Ende", "Strom auch Zeichen für Zeichen")

        # 9. Eigene Filterliste mit Link für AdGuard: nur bei gültigem Zertifikat, ohne Anmeldung, gleicher Link nach Änderung
        ok("Link für AdGuard" not in fertig, "ohne gültiges Zertifikat kein Link")
        h._kv_set("jarvis_url", "https://jarvis.example")
        h._kv_set("ziel_link_ok", "https://jarvis.example")
        eins = h.ziel_dateien(f"```datei:sperr.txt\n{LISTE}\n```", "")
        zwei = h.ziel_dateien(f"```datei:sperr.txt\n{LISTE}\n||neu.example^\n```", "")
        li = [re.search(r"https://jarvis\.example(/j/liste/[\w-]{30,}\.txt)", z) for z in (eins, zwei)]
        ok(all(li) and li[0].group(1) == li[1].group(1), f"fester Link: {eins!r}")
        r = await c.get(li[1].group(1))
        ok(r.status_code == 200 and "neu.example" in r.text and r.headers["content-type"].startswith("text/plain") and li[1].group(1) in h.PUBLIC_PATHS, f"Link liefert den neuen Stand als Text: {r.status_code} {r.headers} {r.text!r}")
        ok("sperr.txt https://jarvis.example/j/liste/" in await h.ziel_quellen(ADGUARD), "Jarvis kennt seine eigenen Listen mit Link")
        ok((await c.get("/j/liste/falsch.txt")).status_code == 404 and "/j/liste/falsch.txt" not in h.PUBLIC_PATHS, "falscher Schlüssel: nichts")
        ok("Link für AdGuard" not in h.ziel_dateien("```datei:privat.txt\nMein Tagebuch\nTag 1\n```", ""), "andere Dateien bleiben privat")

        # 10. Liefern statt reden, Links prüfen
        h.ziel_abnahme = abnahme
        GRUND = {"https://tot.example/liste.txt": "gibt es nicht (Fehler 404)"}

        async def pruef(_c, u, _f):
            return GRUND.get(u, "")
        h._zl_pruef = pruef
        ok("katalog.example" in await h.ziel_quellen(ADGUARD) and not await h.ziel_quellen("Wie wird das Wetter?"), "geprüfte Quellen nur beim Thema")
        GEFRAGT.clear()
        ANTWORT[:] = ["Soll ich dir die Listen zusammenstellen?", "Hier: https://gut.example/liste.txt"]
        ev = await chat(c, [U(ADGUARD)])
        ok(ev[-1]["text"].startswith("Hier: https://gut.example") and len(GEFRAGT) == 2 and "ERGEBNIS FEHLT" in frage_von(GEFRAGT[1]), f"„Soll ich?“ wird nachgebessert: {ev[-1]}")
        ANTWORT[:] = ["Hier: https://tot.example/liste.txt", "Hier: https://tot.example/liste.txt und https://gut.example/liste.txt"]
        ev = await chat(c, [U(ADGUARD)])
        ok("tot.example" not in ev[-1]["text"] and "Link entfernt" in ev[-1]["text"] and "gut.example" in ev[-1]["text"], f"toter Link kommt nicht an: {ev[-1]['text']!r}")
        GEFRAGT.clear()
        ANTWORT[:] = ["Photosynthese ist die Umwandlung von Licht. Soll ich dir mehr erzählen?"]
        await chat(c, [U("Was ist Photosynthese?")])
        ok(len(GEFRAGT) == 1, "normale Fragen kosten keine zweite Runde")
        ok(h.ziel_will_link("Such mir 3 AdGuard-Listen") and not h.ziel_will_link("Wie wird das Wetter?"), "Websuche behält Adressen nur, wenn sie gefragt sind")
        # Schritte einer Aufgabe: fertige Dateien gehen beim Zusammenführen nicht verloren
        ANTWORT[:] = [f"```datei:l{i}.txt\n{LISTE}\n||x{i}.example^\n```" for i in (1, 2, 3)] + ["Alle drei Listen sind fertig."]
        t = (await c.post("/j/tasks", json={"text": ADGUARD, "messages": [U(ADGUARD)]}, headers={"X-Jarvis-Device": "handy1"})).json()
        t = await aufgabe(c, t["id"])
        ok(all(f"[📄 l{i}.txt]" in t["result"] for i in (1, 2, 3)), f"alle Dateien im Ergebnis: {t['result'][:300]!r}")

try:
    asyncio.run(asyncio.wait_for(main(), 100))
except BaseException as exc:  # noqa: BLE001
    import traceback
    traceback.print_exc()
    fehler.append(repr(exc))
print("ALLES OK" if not fehler else f"{len(fehler)} FEHLER:\n- " + "\n- ".join(fehler), flush=True)
os._exit(1 if fehler else 0)
