"""Schneller antworten (Sven, 30.12.: „optimiere das Antworten schneller kommen, gerne dafür mehr vom Cluster nutzen“).
Die KI liest nur neu, was hinter der ersten geänderten Stelle steht. Uhrzeit, Gedächtnis-Treffer und Werkzeuge zur Frage standen vorne,
also las der PC bei jeder Frage alles neu (gemessen: 10 bis 40 s bis zum ersten Wort). Geprüft wird:
* Der Anfang der Anfrage bleibt von Frage zu Frage gleich, das Wechselnde steht direkt vor der neuesten Frage, nichts geht verloren.
* /j/chat/vorlesen lässt das Gespräch schon lesen, während Sven noch tippt oder spricht; die echte Frage wartet darauf.
Nachgebaute KI, kein Netz. Aufruf: python tests/chat_tempo_test.py [andere hud_server.py]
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
tmp = Path(tempfile.mkdtemp(prefix="hud-tempo-"))
shutil.copy2(sys.argv[1] if len(sys.argv) > 1 else ROOT / "server" / "hud" / "hud_server.py", tmp / "hud_server.py")
for k in [k for k in os.environ if k.startswith(("JARVIS_", "OPENJARVIS_"))]:
    os.environ.pop(k)
os.environ["OPENJARVIS_HOME"] = str(tmp / "daten")
os.environ["HOME"] = os.environ["USERPROFILE"] = str(tmp)
sys.path.insert(0, str(tmp))
os.chdir(tmp)
import httpx  # noqa: E402
import hud_server as h  # noqa: E402

fehler: list[str] = []


def ok(c, m):
    print(("ok   " if c else "FEHLT ") + m, flush=True)
    if not c:
        fehler.append(m)


SEC: dict = {}
h._secrets_load = lambda: dict(SEC)
TREFFER = {"t": ""}
GEFRAGT: list[tuple[list, int]] = []
DAUER = {"s": 0.0}


async def treffer(q):
    return TREFFER["t"], []


async def nichts(*a, **k):
    return []


async def leer(*a, **k):
    return ""


async def stueck(model, messages, max_tokens, *a, **k):
    GEFRAGT.append(([dict(m) for m in messages], max_tokens))
    await asyncio.sleep(DAUER["s"])
    yield "Gewiss, Sir."

h.mem_context_hits, h._ollama_installed_refresh, h._chat_docs, h._ollama_stueck = treffer, nichts, leer, stueck
h.learn_once = nichts
h.agk_cfg = lambda _f=h.agk_cfg: {**_f(), "planen": False, "pruefen": False, "lernen": False}
h._ai_off = lambda s: set()
h._ai_order_full = lambda s: ["lokal"]
h._ai_local_ready = lambda p: True
UHR = {"m": 0}
_dt_echt = h._dt.datetime


class Uhr(_dt_echt):
    @classmethod
    def now(cls, tz=None):
        return _dt_echt(2026, 12, 30, 18, UHR["m"], tzinfo=tz)


def fakt(text, ts, status="ok"):
    h._q("INSERT INTO facts(text, kind, status, ts, source) VALUES(?,?,?,?,'chat')", (text, h._PROFILE_KINDS[0], status, ts))


async def frage(verlauf, text):
    """So baut j_chat_stream die Anfrage, dann _local_convo für das lokale Modell."""
    UHR["m"] += 1
    h._dt.datetime = Uhr
    try:
        hist = [*verlauf, {"role": "user", "content": text}]
        ctx = {"dev": "pc1", "text": text, "base_system": await h._chat_context(hist, text, "pc1")}
        convo = [{"role": "system", "content": "für Internet-KIs"}] + hist
        return h._local_convo(convo, ctx), convo, ctx
    finally:
        h._dt.datetime = _dt_echt


def gleich(a, b):
    """Zeichen, die am Anfang beider Anfragen übereinstimmen, und Länge der zweiten."""
    x, y = ("".join(f"<{m['role']}>{m['content']}" for m in z) for z in (a, b))
    return next((i for i, (p, q) in enumerate(zip(x, y)) if p != q), min(len(x), len(y))), len(y)


U = lambda t: {"role": "user", "content": t}  # noqa: E731
A = lambda t: {"role": "assistant", "content": t}  # noqa: E731


async def main():
    h._db_init()
    h._listen_init()
    h._p3_init()
    h._as_init()
    h._thoughts_init()
    h._brain_init()
    h._learn2_init()
    h._agk_init()
    for i in range(12):
        fakt(f"Sven mag Sache {i}", 1000 + i)
    h.rules_add("Quellen immer weglassen", "Lass die Quellen immer weg")
    TREFFER["t"] = "Aus dem Gedächtnis: Zahnarzt am 3. Januar."
    a, _, _ = await frage([], "Wann ist mein Termin beim Zahnarzt?")
    v = [U("Wann ist mein Termin beim Zahnarzt?"), A("Am dritten Januar, Sir. " * 20)]
    TREFFER["t"] = "Aus dem Gedächtnis: Der Drucker heißt Ender."
    b, _, _ = await frage(v, "Wie heißt mein Drucker, und wie voll ist die Festplatte?")
    ok(a[0] == b[0], "Der feste Teil ist bei der nächsten Frage Zeichen für Zeichen gleich")
    s, letzte = b[0]["content"], b[-1]["content"]
    ok("Quellen immer weglassen" in s and "Sven mag Sache 11" in s and "J.A.R.V.I.S." in s and "- gedaechtnis(" in s and h.INJEKTION_REGEL in s,
       "Regeln, Wissen über Sven, Werkzeuge und Sicherheit stehen im festen Teil")
    ok("18:02" not in s and "18:02" in letzte and "Ender" in letzte and "Ender" not in s, "Uhrzeit und Gedächtnis-Treffer stehen bei der Frage")
    ok(letzte.endswith("Wie heißt mein Drucker, und wie voll ist die Festplatte?"), "die Frage steht ganz am Ende")
    ok([m["role"] for m in b] == ["system", "user", "assistant", "user"], "genau eine System-Nachricht, ganz vorne")
    ok(letzte.count("- gedaechtnis(") == 0 and letzte.count("Regeln:\n- Ohne Werkzeug") == 0, "nichts steht doppelt da")
    extra = h._lc_extra("Wie heißt mein Drucker, und wie voll ist die Festplatte?", "pc1")
    ok(extra and all(f"- {n}(" in letzte for n in extra), f"passende Werkzeuge zur Frage sind dabei: {extra}")

    # Nur wenige, wirklich passende Werkzeuge: Zehn unpassende kosteten am PC rund 10 s und lenkten das Modell ab
    for satz, muss in (("Stell einen Timer auf zehn Minuten", ""), ("Wie viel Speicher ist auf der Festplatte frei?", ""), ("Starte die Minecraft-Instanz auf AMP neu", "amp_"),
                       ("Bestell mir Batterien für die Fernbedienung bei Amazon", "amazon_bestellen"), ("Spiel Musik auf Spotify", "spotify"), ("Schreib eine Mail an Max", "mail"),
                       ("Was hat die Kamera im Garten gesehen?", "kamera")):
        namen = h._lc_extra(satz, "pc1")
        ok(len(namen) <= h.LC_EXTRA and (not muss or any(muss in n for n in namen)), f"„{satz}“: {namen}")

    v += [U("Wie heißt mein Drucker, und wie voll ist die Festplatte?"), A("Ender, Sir. " * 40)]
    c, _, _ = await frage(v, "Danke. Und das Wetter?")
    g, n = gleich(b, c)
    ok(c[:3] == b[:3], "der ältere Verlauf bleibt gleich")
    print(f"     neu zu lesen: {n - g} von {n} Zeichen", flush=True)

    # Neues Wissen ändert den festen Teil nicht sofort, Gelöschtes verschwindet sofort
    fakt("Sven hat jetzt einen Hund namens Rex", 5000)
    d, _, _ = await frage(v, "Und morgen?")
    ok(d[0] == c[0] and "Rex" in d[-1]["content"], "neu Gelerntes steht bei der Frage, der feste Teil bleibt")
    h._q("UPDATE facts SET status='abgelehnt' WHERE text='Sven mag Sache 5'")
    e, _, _ = await frage(v, "Und übermorgen?")
    ok("Sache 5" not in str(e) and "Rex" in str(e), "Vergessenes ist sofort weg")

    # Lange Gespräche: der Anfang des Ausschnitts wandert nicht bei jeder Frage
    lang, vorher, treu, groesse = [], None, 0, 0
    for i in range(20):
        x, _, _ = await frage(lang[-15:], f"Frage {i}")
        treu += bool(vorher and x[0] == vorher[0] and x[1]["content"] == vorher[1]["content"] and len(x) > 2)
        vorher, groesse = x, max(groesse, len(x))
        lang += [U(f"Frage {i}"), A(f"Antwort {i}")]
        if i == 19:
            ok(x[1]["role"] == "user", "der Ausschnitt beginnt mit dem Nutzer")
    ok(treu >= 14 and groesse <= 14, f"langes Gespräch: {treu} von 19 Fragen mit gleichem Anfang, höchstens {groesse} Nachrichten")

    # Werkzeug-Schritte: Hintergrund und Frage bleiben, wo sie waren
    x, convo, ctx = await frage(v, "Wie wird das Wetter in Berlin?")
    convo += [A('{"tool": "wetter", "args": {}}'), U('Ergebnis: {"grad": 3}')]
    y = h._local_convo(convo, ctx)
    ok(y[:len(x)] == x and len(y) == len(x) + 2 and y[-1]["content"].startswith("Ergebnis:"), "nach einem Werkzeug wird nur das Ergebnis neu gelesen")

    # Lösungen liefern: Der Plan für mehrteilige Aufträge kam beim lokalen Modell nie an
    _, convo, ctx = await frage([], "Such mir ein Rezept und dann schick es mir per Mail")
    ctx = {k: x for k, x in ctx.items() if k != "_lc"}
    gesehen = []
    h._agk_plan = lambda t: plan()
    async def plan():
        return ["Rezept suchen", "Mail schicken"]
    h.agk_cfg, alt_cfg = (lambda: {"planen": True, "pruefen": False, "lernen": False, "ablaeufe": False}), h.agk_cfg
    GEFRAGT.clear()
    async for ev in h.agent_events(convo, ctx):
        gesehen.append(ev)
    h.agk_cfg = alt_cfg
    ok("1. Rezept suchen" in GEFRAGT[0][0][-1]["content"] and "Rezept suchen" not in GEFRAGT[0][0][0]["content"], "das lokale Modell bekommt den Plan, und zwar bei der Frage")
    ok("Löse die Aufgabe ganz" in GEFRAGT[0][0][0]["content"], "Auftrag im festen Teil: fertige Ergebnisse statt Wege dorthin")
    ok("Höchstens 4 Werkzeuge" in str(GEFRAGT[0][0]), "kleines Modell: höchstens 4 Werkzeuge")
    alt_m, h.LOCAL_MODEL = h.LOCAL_MODEL, h._MDL_QWEN4
    y, _, _ = await frage([], "Hallo")
    h.LOCAL_MODEL = alt_m
    ok("Höchstens 6 Werkzeuge" in y[0]["content"], "Qwen 4 darf so viele Schritte, wie eingestellt sind")
    import importlib.util
    spec = importlib.util.spec_from_file_location("jc", ROOT / "server" / "hud" / "assets" / "jarvis_cluster.py")
    jc = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(jc)
    ok(jc.llama_anfrage(h._ki_ruhig({"model": "qwen4:35b-a3b", "messages": [U("x")]}))["presence_penalty"] == 0.3, "die Einstellung gegen Englisch mittendrin gilt auch in llama.cpp am PC")

    # ---- Vorlesen, während du tippst ----
    trans = httpx.ASGITransport(app=h.app)
    async with httpx.AsyncClient(transport=trans, base_url="http://127.0.0.1") as cl:
        kopf = {"X-Jarvis-Device": "pc1"}
        async def vor(msgs):
            return (await cl.post("/j/chat/vorlesen", json={"messages": msgs}, headers=kopf)).json()
        GEFRAGT.clear()
        DAUER["s"] = 0.6
        r = await vor(v)
        ok(r.get("ok") is True, f"Vorlesen startet: {r}")
        await asyncio.sleep(0.1)
        ok(len(GEFRAGT) == 1 and GEFRAGT[0][1] == 1, "die KI liest vor und schreibt dabei nur ein Wort")
        ok((await vor(v)).get("ok") is False and len(GEFRAGT) == 1, "beim Weitertippen kein zweites Mal")
        t0 = time.time()
        r = await cl.post("/j/chat/stream", json={"messages": [*v, U("Erzähl mir etwas über Ender")]}, headers=kopf)
        ok("Gewiss" in r.text and len(GEFRAGT) == 2, f"die echte Frage kommt an: {r.text[-200:]!r}")
        ok(time.time() - t0 >= 0.9, "sie wartet auf das Vorlesen, statt daneben alles doppelt zu lesen")
        ok(GEFRAGT[0][0][:-1] == GEFRAGT[1][0][:-1], "vorgelesen wurde genau der Anfang der echten Anfrage")
        DAUER["s"] = 0.0
        # Fragt Jarvis zuerst eine Internet-KI, bringt Vorlesen nichts
        await asyncio.sleep(0.1)
        GEFRAGT.clear()
        h._LC_VOR.clear()
        SEC.update(ai_openai_key="attrappe", ai_openai_model="gpt-test")
        h._ai_order_full = lambda s: ["openai", "lokal"]
        ok((await vor(v)).get("ok") is False and not GEFRAGT, "Internet-KI zuerst: kein Vorlesen")

try:
    asyncio.run(asyncio.wait_for(main(), 60))
except BaseException as exc:  # noqa: BLE001
    import traceback
    traceback.print_exc()
    fehler.append(repr(exc))
print("ALLES OK" if not fehler else f"{len(fehler)} FEHLER:\n- " + "\n- ".join(fehler), flush=True)
os._exit(1 if fehler else 0)
