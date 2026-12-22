"""Ja/Nein-Rückfragen über Discord: nur wer die Rückfrage ausgelöst hat, darf sie beantworten (alle schreiben als Gerät "discord").
Prüft den echten Weg dc_frage/Brücke -> _ha_assist_run -> /j/intent bzw. /j/chat/stream. Kein Netz, kein Discord nötig.
Aufruf: python tests/discord_rueckfrage_test.py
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
tmp = Path(tempfile.mkdtemp(prefix="hud-dcr-"))
shutil.copy2(ROOT / "server" / "hud" / "hud_server.py", tmp / "hud_server.py")
(tmp / "autoupdate.flag").write_text("0", encoding="ascii")
for k in [k for k in os.environ if k.startswith(("JARVIS_", "OPENJARVIS_"))]:
    os.environ.pop(k)
os.environ["JARVIS_DISCORD_OFF"] = "1"
os.chdir(tmp)
sys.path.insert(0, str(tmp))
import hud_server as h  # noqa: E402
import httpx  # noqa: E402

fehler = []


def check(ok, msg):
    print(("OK   " if ok else "FEHL ") + str(msg)[:300])
    if not ok:
        fehler.append(str(msg)[:300])


SVEN, TOM = 999, 333  # beide als Besitzer gekoppelt: beide dürfen den vollen Jarvis nutzen
KEY = "k" * 40


async def main():
    for f in ("_db_init", "_notes_init", "_listen_init", "_p3_init", "_as_init", "_thoughts_init", "_agk_init", "_meet_init", "_sys_init"):
        getattr(h, f)()
    getan, hist_ki = [], []

    async def run_pending(p):
        getan.append(p["data"]["was"])
        return "Gemacht: " + p["data"]["was"]
    h._run_pending = run_pending
    echt_intent = h.phase2_intent

    async def intent(text, dev):
        if "Frage direkt" in text:
            return h._ask(dev, "test", {"was": text}, "Soll ich das machen?")
        return await echt_intent(text, dev)
    h.phase2_intent = intent

    async def agent(convo, ctx, stream=True):  # Rückfrage aus dem Werkzeug-Agenten (anderer Weg: Stream in eigener Aufgabe)
        hist_ki.append([m["content"] for m in convo if m["role"] != "system"])
        if "Frage Agent" in ctx["text"]:
            a = h._ask(ctx["dev"], "test", {"was": ctx["text"]}, "Soll ich das wirklich?")
            yield {"t": "done", "text": "Soll ich das wirklich?", "confirm": a["confirm"]}
        else:
            yield {"t": "done", "text": "Nur geplaudert."}
    h.agent_events = agent
    h._ai_confs = lambda *a, **k: [{"provider": "test", "model": "m", "key": "", "url": ""}]

    b = {"id": "b1", "name": "DJ", "jarvis": True}
    h._dc_is_owner = lambda uid: str(uid) in (str(SVEN), str(TOM))
    h._dc_stufe = lambda b, u, r: 1

    async def sagt(uid, text, kanal="k1"):
        return await h.dc_frage(b, text, uid, {SVEN: "Sven", TOM: "Tom"}[uid], kanal, "Server")

    for art in ("direkt", "Agent"):
        getan.clear()
        a = await sagt(SVEN, f"Frage {art}")
        check("Antworte mit" in a, f"{art}: Sven bekommt die Rückfrage")
        await sagt(TOM, "Ja")
        check(getan == [], f"{art}: Toms „Ja“ löst nichts aus")
        await sagt(TOM, "Nein")
        a = await sagt(SVEN, "Ja")
        check(getan == [f"Frage {art}"] and "Gemacht" in a, f"{art}: Svens „Ja“ gilt, auch nach Toms „Nein“ ({a})")
        await sagt(SVEN, "Ja")
        check(len(getan) == 1, f"{art}: zweites „Ja“ macht nichts doppelt")

    getan.clear()
    await sagt(SVEN, "Frage direkt S")
    await sagt(TOM, "Frage direkt T")
    await sagt(SVEN, "Ja")
    check(getan == ["Frage direkt S"], f"Zwei offene Rückfragen: jeder bestätigt seine eigene ({getan})")
    await sagt(TOM, "Ja")
    check(len(getan) == 2 and getan[1].endswith("Frage direkt T"), "Auch Tom kann seine eigene bestätigen")

    hist_ki.clear()
    await sagt(TOM, "Wie geht es dir?")
    check(hist_ki and not any("Sven" in x or x == "Frage direkt S" for x in hist_ki[-1]), "Tom hat einen eigenen Verlauf (Svens Rückfrage steht nicht darin)")

    # Fenster und andere Geräte wie bisher
    r = h._ask("pc-1", "test", {"was": "pc"}, "?")
    check("pc-1" in h._pending and "discord" not in h._pending, "Andere Geräte unverändert")
    tr = httpx.ASGITransport(app=h.app, client=("127.0.0.1", 1))
    async with httpx.AsyncClient(transport=tr, base_url="http://t", headers={"X-Jarvis-Device": "pc-1"}) as c:
        x = (await c.post("/j/confirm", json={"id": r["confirm"]["id"], "yes": True})).json()
        check(x.get("ok") and getan[-1] == "pc", "Knopf „Ja“ im Fenster geht")

        # Brücke vom Bot-Server
        s = h._secrets_load()
        s["discord_server"] = {"url": "http://bot", "key": KEY, "an": True}
        h._secrets_save(s)

        async def bruecke(text, **kw):
            q = await c.post("/j/discord/bruecke", json={"art": "assist", "text": text, "hist": [{"role": "user", "content": text}], **kw},
                             headers={"X-Bot-Key": KEY})
            return q.json().get("antwort") or {}
        getan.clear()
        x = await bruecke("Frage direkt B", wer=str(SVEN))
        check(bool(x.get("confirm")), "Brücke: Rückfrage kommt an")
        await bruecke("Ja", wer=str(TOM))
        check(getan == [], "Brücke: fremdes „Ja“ löst nichts aus")
        await bruecke("Ja", wer=str(SVEN))
        check(getan == ["Frage direkt B"], "Brücke: eigenes „Ja“ gilt")
        getan.clear()
        x = await bruecke("Frage direkt alt")
        check(not x.get("confirm") and "Bot-Server aktualisiert" in x.get("text", ""), "Alter Bot-Server ohne Person: Hinweis statt offener Rückfrage")
        await bruecke("Ja")
        check(getan == [] and not h._pending, "Alter Bot-Server: „Ja“ löst nichts aus, nichts bleibt offen")


t0 = time.time()
asyncio.run(main())
print(f"\n{'ALLES OK' if not fehler else 'FEHLER: ' + '; '.join(fehler)} ({time.time() - t0:.1f} s)")
sys.stdout.flush()
os._exit(1 if fehler else 0)
