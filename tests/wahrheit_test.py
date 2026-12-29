"""Anweisungen gelten wirklich, der Richtige arbeitet, „läuft/erledigt“ stimmt (Attrappen-KI, kein Netz).

Sven (23.12.): „überprüfe, dass so etwas egal wie und mit was nie mehr passiert“. Geprüft wird jeder Eingabeweg: Chat (HUD/Handy), Sprache,
Home Assistant, SMS, Telefon, Discord, Routinen, das Ja nach einer Rückfrage, das lokale Modell ohne Werkzeuge und Hintergrund-Arbeit.
Aufruf: python tests/wahrheit_test.py
"""
import asyncio
import json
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
tmp = Path(tempfile.mkdtemp(prefix="hud-wahr-"))
shutil.copy2(ROOT / "server" / "hud" / "hud_server.py", tmp / "hud_server.py")
(tmp / "autoupdate.flag").write_text("0", encoding="ascii")
for k in [k for k in os.environ if k.startswith(("JARVIS_", "OPENJARVIS_"))]:
    os.environ.pop(k)
os.environ["HF_HUB_OFFLINE"] = "1"
os.chdir(tmp)
sys.path.insert(0, str(tmp))
import hud_server as h  # noqa: E402
import httpx  # noqa: E402

fehler = []


def check(ok, was, zeig=None):
    print(("OK   " if ok else "FEHL ") + was + ("" if ok or zeig is None else f"\n       -> {zeig!r}"))
    if not ok:
        fehler.append(was)


# ---------------- Attrappen ----------------
SEC = {"ai_openai_key": "attrappe", "ai_openai_model": "gpt-test", "ai_gemini_key": "attrappe", "ai_gemini_model": "gemini-test"}
h._secrets_load = lambda: dict(SEC)
ANTWORT: list = []      # was die Gesprächs-KI der Reihe nach sagt
GEFRAGT: list = []      # (Anbieter, Nachrichten) jedes Aufrufs
TOT: set = set()        # Anbieter, die nicht antworten


async def fake_stream(conf, messages, max_tokens, temperature, timeout):
    GEFRAGT.append((conf["provider"], [dict(m) for m in messages]))
    if conf["provider"] in TOT:
        raise RuntimeError("HTTP 500")
    t = ANTWORT.pop(0) if ANTWORT else "Alles klar."
    for i in range(0, len(t), 7):
        yield t[i:i + 7]


async def fake_call(conf, messages, max_tokens, temperature, timeout):
    return "".join([p async for p in fake_stream(conf, messages, max_tokens, temperature, timeout)])

INTERN: list = []       # Antworten für interne KI-Fragen: (Stichwort im Prompt, Antwort)
INTERN_LOG: list = []


async def fake_chat(messages, max_tokens=300, temperature=0.8, external=True, timeout=45.0, json_mode=False):
    p = " ".join(str(m["content"]) for m in messages)
    INTERN_LOG.append(p)
    return {"text": next((a for s, a in INTERN if s in p), ""), "source": "test"}


async def nichts(*a, **kw):
    return []

# Weiche „KI je Aufgabe“ soll echt mitlaufen: nur das Netz darunter ersetzen
h._kia_prev_ai_stream, h._kia_prev_ai_call = fake_stream, fake_call
h.ai_chat = fake_chat
h._ollama_installed_refresh = nichts
h._local_agent_conf = lambda: None
h.ZIEL_CHAT = h.ZIEL_ORT = h.ZIEL_GEDANKE = 0   # Ausfälle hier sind von Dauer: gleich das Ende prüfen (Warten: zum_ziel_test.py)
h.mem_context_hits = lambda *a, **k: _leer()
pushes: list = []
h._wahr_prev_push_app = lambda text, *a, **kw: pushes.append(text) or (True, "")


async def _leer():
    return ("", [])

LAEUFE: list = []


@h._tool("test_schalten", "Testlicht schalten", {"an": ("text", False, "")}, "normal")
async def _t1(a, ctx):
    LAEUFE.append("schalten")
    return {"ok": True, "meldung": "Testlicht geschaltet."}


@h._tool("test_kaputt", "geht immer schief", {}, "normal")
async def _t2(a, ctx):
    LAEUFE.append("kaputt")
    return {"ok": False, "meldung": "Gerät antwortet nicht"}   # ohne „fehler“: galt früher als Erfolg


@h._tool("test_lesen", "liest nur", {}, "lesen")
async def _t3(a, ctx):
    return {"ok": False, "stand": "aus"}


@h._tool("test_lang", "lange Arbeit", {"wie": ("text", True, "")}, "normal")
async def _t4(a, ctx):
    async def arbeit():
        await asyncio.sleep(0.05)
        if a["wie"] == "schlecht":
            raise RuntimeError("Platte voll")
        if a["wie"] == "still":
            return {"ok": False, "msg": "abgelehnt"}
        return {"meldung": "Ergebnis 42"}
    h._bg_spawn("Testarbeit " + a["wie"], arbeit)
    return {"meldung": "Läuft im Hintergrund, ich sage Bescheid."}

for n in ("mail_senden", "github_pr", "home_assistant", "sms_senden", "tel_anrufen", "mail_papierkorb", "code_auftrag"):
    def _mach(n):
        async def fn(a, ctx):
            LAEUFE.append(n)
            return {"ok": True, "meldung": n + " ok"}
        return fn
    h.TOOLS[n]["fn"] = _mach(n)

W = lambda n, **a: json.dumps({"tool": n, "args": a})  # noqa: E731


async def chat(c, text, dev="handy1", antworten=(), hist=()):
    ANTWORT[:] = list(antworten)
    GEFRAGT.clear()
    r = await c.post("/j/chat/stream", json={"messages": [*hist, {"role": "user", "content": text}]}, headers={"X-Jarvis-Device": dev})
    evs = [json.loads(z[6:]) for z in r.text.splitlines() if z.startswith("data: ")] if "event-stream" in r.headers["content-type"] else [r.json()]
    done = next((e for e in evs if e.get("t") in ("done", "error", "local")), evs[-1])
    return done, "".join(e.get("text", "") for e in evs if e.get("t") == "delta"), evs


def regeln_leer():
    h._kv_set(h.RULES_KEY, [])


async def main():
    tr = httpx.ASGITransport(app=h.app, client=("127.0.0.1", 0))
    for f in (h._db_init, h._notes_init, h._listen_init, h._p3_init, h._as_init, h._thoughts_init, h._agk_init):
        f()
    async with httpx.AsyncClient(transport=tr, base_url="http://test", timeout=60) as c:
        print("--- 3. Behauptungen brauchen einen Beleg (Chat) ---")
        d, gez, _ = await chat(c, "Schalte das Testlicht ein", antworten=["Ich habe das Testlicht eingeschaltet.", W("test_schalten"), "Das Testlicht ist jetzt eingeschaltet."])
        check(LAEUFE == ["schalten"] and "eingeschaltet" in d["text"], "gelogen -> Jarvis hakt nach, das Werkzeug läuft wirklich", d)
        check(gez.count("eingeschaltet") == 1, "die falsche Aussage wurde nie angezeigt (auch nicht vorgelesen)", gez)
        LAEUFE.clear()
        d, gez, _ = await chat(c, "Schalte das Testlicht ein", antworten=["Erledigt, das Licht ist an.", "Ich habe das Licht wirklich eingeschaltet."])
        check(h.WAHR_NICHTS in d["text"] and "wirklich eingeschaltet" not in d["text"] + gez and not LAEUFE, "KI bleibt bei der Lüge -> ehrlich ersetzt", d)
        d, _, _ = await chat(c, "Starte den Umbau", antworten=["Der Umbau läuft jetzt im Hintergrund.", "Dafür fehlt mir gerade ein Werkzeug, Sir."])
        check("fehlt mir" in d["text"] and "läuft jetzt" not in d["text"], "„läuft“ ohne Arbeit -> ehrliche Antwort", d)
        d, _, _ = await chat(c, "Schalte das Testlicht ein", antworten=[W("test_kaputt"), "Ich habe das Licht eingeschaltet.", "Ich habe es eingeschaltet."])
        check("Gerät antwortet nicht" in d["text"] and "eingeschaltet" not in d["text"], "gescheitertes Werkzeug kann nicht „erledigt“ heißen, Grund steht dabei", d)
        d, _, _ = await chat(c, "Schalte beides", antworten=[W("test_schalten"), W("test_kaputt"), "Ich habe beides eingeschaltet."])
        check("Nicht geklappt" in d["text"] and "Gerät antwortet nicht" in d["text"], "Teil gescheitert -> wird genannt", d)
        n = len(GEFRAGT)
        d, gez, _ = await chat(c, "Erzähl was über Paris", antworten=["Paris ist die Hauptstadt von Frankreich. Der Turm wurde 1889 eröffnet."])
        check(d["text"].endswith("eröffnet.") and gez == d["text"] and len(GEFRAGT) == 1, "normale Antworten bleiben unverändert, keine Extra-Runde", (d, n))
        d, _, _ = await chat(c, "Korrigier den Text: ich gehn", antworten=["Ich habe den Text angepasst: Ich gehe."])
        check(d["text"] == "Ich habe den Text angepasst: Ich gehe.", "Textarbeit im Chat ist keine Behauptung", d)
        d, _, _ = await chat(c, "Was kannst du?", antworten=["Ich kann das Licht einschalten. Soll ich es jetzt einschalten?"])
        check("Soll ich" in d["text"] and "Ehrlich" not in d["text"], "Können und Fragen bleiben erlaubt", d)
        LAEUFE.clear()
        d, _, _ = await chat(c, "Schalte das Testlicht ein", dev="neu1", antworten=[W("test_schalten"), "Ich habe das Licht eingeschaltet."])
        d, _, _ = await chat(c, "Hast du das Licht eingeschaltet?", dev="neu1", antworten=["Ja, ich habe das Licht eingeschaltet."])
        check(d["text"].startswith("Ja, ich habe") and "test_schalten" in GEFRAGT[0][1][0]["content"], "Nachfrage: das echte Protokoll belegt es", d)
        d, _, _ = await chat(c, "Hast du das Licht eingeschaltet?", dev="neu2", antworten=["Ja, ich habe das Licht eingeschaltet.", "Ja, ich habe es eingeschaltet."])
        check(h.WAHR_NICHTS in d["text"], "Nachfrage ohne Protokoll: kein erfundenes Ja", d)

        print("--- alle anderen Eingabewege ---")
        for dev in (h.HA_ASSIST_DEV, h.SMS_DEV, h.TEL_DEV, "discord"):
            ANTWORT[:] = ["Ich habe die Mail verschickt.", "Ich habe sie verschickt."]
            r = await h._ha_assist_run("Schick Anna Bescheid", [{"role": "user", "content": "Schick Anna Bescheid"}], dev=dev, wer="1")
            check(h.WAHR_NICHTS in r["text"] and "verschickt" not in r["text"], f"Weg „{dev}“: unbelegt -> ehrlich", r)
            r = await h._tool_say(dev, "test_kaputt", {}, "Erledigt, Sir.")
            check(r["say"] == "Gerät antwortet nicht", f"Weg „{dev}“: fester Befehl meldet den Fehlschlag statt „Erledigt“", r)
        ANTWORT[:] = ["Ich habe das Licht eingeschaltet.", "Ich habe das Licht eingeschaltet."]
        r = await h.routine_run({"name": "Abend", "steps": ["bring alles in Abendstimmung"]}, {"dev": "handy1", "origin": "routine"})
        check(h.WAHR_NICHTS in r["say"], "Routine: unbelegt -> ehrlich", r)
        h.TOOLS["test_kaputt"]["risk"] = "kritisch"
        d, _, _ = await chat(c, "Mach das kaputte", antworten=[W("test_kaputt")])
        check(bool(d.get("confirm")), "kritisches Werkzeug fragt nach", d)
        ANTWORT[:] = ["Erledigt, ich habe es gestartet.", "Ich habe es gestartet."]
        r = (await c.post("/j/intent", json={"text": "Ja"}, headers={"X-Jarvis-Device": "handy1"})).json()
        check("Gerät antwortet nicht" in r.get("display", "") and "habe es gestartet" not in r.get("display", ""), "nach dem Ja: Fehlschlag bleibt Fehlschlag", r)
        h.TOOLS["test_kaputt"]["risk"] = "normal"
        TOT.update(("openai", "gemini"))
        d, _, _ = await chat(c, "Mach das Licht an")
        check(d.get("t") == "local" and "KEINE Werkzeuge" in d["system"], "keine KI erreichbar: das lokale Modell weiß, dass es nichts tun kann", d)
        INTERN[:] = [("KEINE Werkzeuge", "Erledigt. Ich habe das Licht eingeschaltet.")]
        r = await h._ha_assist_run("Mach das Licht an", [{"role": "user", "content": "Mach das Licht an"}], dev=h.SMS_DEV)
        check(r["text"] == h.WAHR_NICHTS, "lokales Modell ohne Werkzeuge: Behauptung ersetzt", r)
        INTERN.clear()
        TOT.clear()
        r = (await c.post("/j/wahr", json={"text": "Klar. Ich habe das Licht eingeschaltet.", "frage": "Licht an"})).json()
        check(r["geaendert"] and r["text"] == "Klar. " + h.WAHR_NICHTS, "HUD prüft die Antwort des lokalen Modells", r)
        r = (await c.post("/j/wahr", json={"text": "Paris liegt in Frankreich.", "frage": "Paris"})).json()
        check(not r["geaendert"], "HUD-Prüfung lässt normale Antworten in Ruhe", r)

        print("--- Werkzeuge: „nicht ok“ ist ein Fehler ---")
        ctx = {"dev": "handy1", "origin": "gespräch"}
        r = await h.tool_run("test_kaputt", {}, ctx)
        check(r.get("fehler") == "Gerät antwortet nicht", "ok=false ohne „fehler“ wird ein Fehler", r)
        z = h._q("SELECT decision FROM tool_log WHERE tool='test_kaputt' ORDER BY id DESC LIMIT 1", one=True)
        check(z["decision"] == "fehler", "und steht so im Protokoll", z)
        r = await h.tool_run("test_lesen", {}, ctx)
        check(not r.get("fehler"), "Lese-Werkzeuge dürfen „nicht ok“ als Auskunft liefern", r)
        check(h._bg_text({"ok": False, "msg": "x"}) == ("Fehler", "x"), "Hintergrund-Arbeit: ok=false gilt nicht als fertig")

        print("--- Hintergrund-Arbeit meldet sich ---")
        for wie, soll in (("schlecht", "Platte voll"), ("still", "abgelehnt"), ("gut", "Ergebnis 42")):
            pushes.clear()
            h._kv_set("chat_late:handy1", [])
            await h.tool_run("test_lang", {"wie": wie}, dict(ctx))
            await asyncio.sleep(0.3)
            late = h._kv_get("chat_late:handy1", []) or []
            check(len(pushes) == 1 and soll in pushes[0] and len(late) == 1 and (("NICHT" in pushes[0]) == (wie != "gut")),
                  f"Arbeit endet „{wie}“ -> genau eine ehrliche Meldung (Chat + Push)", (pushes, late))
        check(not h._kv_get("wahr_offen", {}), "nichts bleibt als offen stehen")
        h._kv_set("wahr_offen", {"9": {"dev": "handy1", "titel": "Video rendern", "t": time.time()}})
        pushes.clear()
        h.wahr_nach_neustart()
        check(len(pushes) == 1 and "Video rendern" in pushes[0] and "neu gestartet" in pushes[0], "Neustart mitten in der Arbeit wird gemeldet", pushes)

        print("--- 1. Anweisungen werden erzwungen ---")
        faelle = [
            ("Schick nie Mails ohne mich zu fragen", "mail_senden", {"an": "a@b.de", "betreff": "x", "text": "y"}, "fragen"),
            ("Schick niemals SMS", "sms_senden", {"text": "x"}, "nie"),
            ("Ruf mich nie an", "tel_anrufen", {"text": "x"}, "nie"),
            ("Ruf mich nachts nie an", "tel_anrufen", {"text": "x"}, "fragen"),
            ("Frag mich immer, bevor du etwas mergst", "github_pr", {"aktion": "merge", "repo": "a/b", "nummer": 1}, "fragen"),
            ("Schalte nie die Heizung aus ohne nachzufragen", "home_assistant", {"auftrag": "Schalte die Heizung aus"}, "fragen"),
            ("Lösch nie Mails", "mail_papierkorb", {"konto": "a", "uid": "1"}, "nie"),
            ("Ändere nie Code ohne meine Freigabe", "code_auftrag", {"auftrag": "x"}, "fragen"),
        ]
        for regel, tool, args, soll in faelle:
            regeln_leer()
            h.rules_add(regel, regel)
            for dev, origin in (("handy1", "gespräch"), ("telefon", "sprachbefehl"), ("jarvis", "routine")):
                LAEUFE.clear()
                r = await h.tool_run(tool, dict(args), {"dev": dev, "origin": origin})
                ok = (r.get("_needs_ok") if soll == "fragen" else "verbietet das" in str(r.get("fehler"))) and not LAEUFE
                check(bool(ok), f"„{regel}“ -> {tool} über {origin}: {soll}", r)
            if soll == "fragen":
                r = await h.tool_run(tool, dict(args), {"dev": "handy1"}, confirmed=True)
                check(not r.get("fehler") and LAEUFE == [tool], "   nach dem Ja läuft es", r)
        regeln_leer()
        h.rules_add("Schalte nie die Heizung aus ohne nachzufragen", "x")
        LAEUFE.clear()
        await h.tool_run("home_assistant", {"auftrag": "Schalte das Licht im Flur ein"}, dict(ctx))
        await h.tool_run("home_assistant", {"auftrag": "Wie warm ist die Heizung?"}, dict(ctx))
        check(LAEUFE == ["home_assistant"] * 2, "andere Geräte und Fragen bleiben frei", LAEUFE)
        for t in ("Erzähl mir nie von meinen Mails", "Nenn mich nie Herr", "Antworte immer auf Deutsch"):
            check(h._regel_zwang_text(t) == [], f"„{t}“ sperrt kein Werkzeug", h._regel_zwang_text(t))
        check("nicht hart erzwingen" in h.regel_ehrlich({"text": "Antworte immer freundlich"}) and "Ohne dein Ja" in h.regel_ehrlich({"text": faelle[0][0]}),
              "Jarvis sagt ehrlich, ob eine Anweisung fest eingebaut ist")
        check("kommt die Ja/Nein-Frage" in h.regel_ehrlich({"text": "Frag mich nie nach, mach einfach"}), "„nie nachfragen“: ehrlich, dass Kritisches trotzdem fragt")
        pr = {"repo": "a/b", "nummer": 7, "branch": "x", "titel": "T", "t": 0, "auto_merge": True}
        regeln_leer()
        h.rules_add("Merge nie ohne Rückfrage", "Merge nie ohne Rückfrage")
        h._kv_set("code_prs", [dict(pr)])
        m = await h._code_pr_mergen(None, pr, {"head": {"ref": "x", "sha": "1"}, "mergeable": True}, [{"conclusion": "success"}])
        check("NICHT gemergt" in m and not pr["auto_merge"], "auch der Selbst-Merge der Code-KI hält sich daran", m)

        regeln_leer()
        h.rules_add("Antworte höchstens zwei Sätze lang ohne Emojis", "x")
        d, _, _ = await chat(c, "Wie geht es dir?", antworten=["Gut 😀. Und dir? Mir ist langweilig. Noch was."])
        check(d["text"] == "Gut. Und dir?" or d["text"] == "Gut . Und dir?", "Satzgrenze und Emojis setzt der Code durch", d)
        regeln_leer()
        h.rules_add("Nenn den Nutzer immer Chef", "x")
        INTERN[:] = [("Verstößt die ANTWORT", json.dumps({"verstoss": True, "text": "Guten Morgen, Chef!"}))]
        d, _, _ = await chat(c, "Guten Morgen", antworten=["Guten Morgen, Herr Muster!"])
        check(d["text"] == "Guten Morgen, Chef!" and d.get("replace"), "nicht erzwingbare Anweisung: Antwort wird nachgeprüft und berichtigt", d)
        INTERN[:] = [("Verstößt die ANTWORT", json.dumps({"verstoss": True, "text": "Chef, ich habe das Licht eingeschaltet."}))]
        d, _, _ = await chat(c, "Guten Abend", antworten=["Guten Abend, Herr Muster, wie gehts?"])
        check("eingeschaltet" not in d["text"], "die Nachprüfung kann keine neue Lüge einbauen", d)
        regeln_leer()
        INTERN[:] = [("DAUERHAFTE Anweisung", json.dumps({"anweisung": True, "regel": "Sag immer Moin.", "ausnahme": ""}))]
        d, _, _ = await chat(c, "Sag bitte Moin", antworten=["Verstanden, ab jetzt sage ich immer Moin."])
        check([r["text"] for r in h.rules_all()] == ["Sag immer Moin."] and "nicht hart erzwingen" in d["text"], "„ab jetzt …“ versprochen -> wirklich gespeichert", d)
        INTERN.clear()

        print("--- 2. Es arbeitet, wen Sven eingestellt hat ---")
        regeln_leer()
        SEC.update(ai_order="openai,gemini")
        await chat(c, "Hallo du", antworten=["Hallo."])
        check(GEFRAGT[0][0] == "openai", "Reihenfolge gilt", GEFRAGT[0][0])
        h.rules_add("Benutze nie ChatGPT", "Benutze nie ChatGPT")
        await chat(c, "Hallo du", antworten=["Hallo."])
        check([g[0] for g in GEFRAGT] == ["gemini"], "verbotene KI wird nie gefragt", [g[0] for g in GEFRAGT])
        gespeichert = []
        h._secrets_save, alt_save = (lambda s: gespeichert.append(dict(s))), h._secrets_save
        r = await h.tool_run("ki_reihenfolge", {"aktion": "an", "ki": "chatgpt"}, dict(ctx))
        await h.tool_run("ki_reihenfolge", {"aktion": "aus", "ki": "openrouter"}, dict(ctx))
        h._secrets_save = alt_save
        check("Anweisung" in str(r.get("fehler")) and [g["ai_off"] for g in gespeichert] == ["openrouter"],
              "Einschalten gegen die Anweisung wird erklärt, die Sperre landet nicht dauerhaft in den Einstellungen", (r, gespeichert))
        TOT.add("gemini")
        await chat(c, "Hallo du", antworten=["Hallo."])
        check("openai" not in [g[0] for g in GEFRAGT], "auch nicht als Ersatz, wenn die erlaubte ausfällt", GEFRAGT)
        TOT.clear()
        regeln_leer()
        h.rules_add("Nutze nur lokale KI", "Nutze nur lokale KI")
        check(h._ai_confs() == [] and all(h._ai_one(SEC, p) is None for p in h.AI_PRESETS), "„nur lokal“: keine externe KI bekommt mehr etwas", h._ai_confs())
        regeln_leer()
        h._kia_wahl_org = h._kia_wahl
        h._kia_wahl = lambda: {**h._kia_wahl_org(), "chat": "gemini"}
        TOT.add("gemini")
        d, _, _ = await chat(c, "Hallo du", antworten=["Hallo."])
        check("Ersatz, Gemini war nicht erreichbar" in d["via"] and d.get("ersatz_fuer") == "gemini", "Ersatz-KI steht an der Antwort", d)
        TOT.clear()
        d, _, _ = await chat(c, "Hallo du", antworten=["Hallo."])
        check("Ersatz" not in d["via"], "sonst nicht", d["via"])

    print("\n" + ("ALLES GRÜN" if not fehler else f"{len(fehler)} FEHLER:\n- " + "\n- ".join(fehler)))
    return 1 if fehler else 0

rc = asyncio.run(main())
shutil.rmtree(tmp, ignore_errors=True)
sys.stdout.flush()
os._exit(rc)
