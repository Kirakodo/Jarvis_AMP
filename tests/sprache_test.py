"""Kein Englisch mitten in deutschen Antworten: Erkennung, Reparatur auf allen Wegen, Einstellungen des lokalen Modells. KI nachgebaut, kein Netz."""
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
tmp = Path(tempfile.mkdtemp(prefix="hud-sprache-"))
shutil.copy2(ROOT / "server" / "hud" / "hud_server.py", tmp / "hud_server.py")
for k in [k for k in os.environ if k.startswith(("JARVIS_", "OPENJARVIS_"))]:
    os.environ.pop(k)
os.environ["OPENJARVIS_HOME"] = str(tmp / "daten")
os.environ["HOME"] = os.environ["USERPROFILE"] = str(tmp)
sys.path.insert(0, str(tmp))
os.chdir(tmp)
import hud_server as h  # noqa: E402

fehler: list[str] = []


def ok(c, m):
    print(("ok   " if c else "FEHLT ") + m, flush=True)
    if not c:
        fehler.append(m)


SCHLECHT = ["Ich meine nur die Leute, die so things tun.", "Das Licht ist an, but die Heizung läuft noch.", "Der Drucker ist bereit and wartet auf dich.", "Das ist 非常 wichtig für dich, Sir.",
            "Die Datei liegt im Ordner. This is because the server was not ready.", "Ich habe das für dich geprüft with allen Daten.", "Das wird теперь besser, wenn du es neu startest."]
GUT = ["Der Film „The Last of Us“ läuft heute und morgen.", "Ich empfehle dir Lord of the Rings, das ist ein guter Film.", "Mit Work and Travel kommst du nach Australien, das ist nicht teuer.",
       "Das Update ist fertig, der Server läuft und die App ist up to date.", "Nimm den Kaffee to go, das ist schneller.", "Führ `git add this and that` aus, dann ist es fertig.",
       "Das Backup ist im Cloud-Speicher und das Feedback war gut.", "Ich war so müde, also bin ich um 10 im Bett gewesen.", "Der Fehler heißt \"connection to the server was lost\" und ist harmlos.",
       "Schau unter https://example.com/the/and/you nach, das ist die Seite.", "Das Handy hat ein Display, einen Akku und ist im Sale.", "Der Status ist OK, IT und TO DO sind erledigt.",
       "```\nfor x in the_list: print(this)\n```\nDas ist der Code und er ist fertig.", "The Beatles sind eine Band und die Musik ist gut."]
RICHTIG = {"Ich meine nur die Leute, die so things tun.": "Ich meine nur die Leute, die so etwas tun.", "Es sind 3 things übrig, die du nicht brauchst.": "Es sind Dinge übrig, die du nicht brauchst."}
RUFE: list = []
ANTWORT = {"text": ""}


async def fake(messages, max_tokens=300, temperature=0.8, external=True, timeout=45.0, json_mode=False):
    RUFE.append((messages, external))
    if json_mode and "gerutscht" in str(messages[0]["content"]):
        return {"text": json.dumps({"saetze": [RICHTIG.get(s, s) for s in json.loads(messages[1]["content"])["saetze"]]})}
    return {"text": ANTWORT["text"], "source": "lokal"}


async def main():
    for s in SCHLECHT:
        ok(h.sprach_mix(s), f"erkannt: {s} -> {[w for _s, w in h.sprach_mix(s)]}")
    for s in GUT:
        ok(not h.sprach_mix(s), f"bleibt: {s[:70]!r} {h.sprach_mix(s)}")
    s = SCHLECHT[0]
    ok(not h.sprach_mix(s, "Übersetze das ins Englische") and not h.sprach_mix("Das heißt the und ist ein Artikel.", "Was heißt the?"), "gewolltes Englisch bleibt")
    ok(not h.sprach_mix("This is the answer you wanted, and it is short.", "Answer me"), "ganz englische Antwort ist kein Mischtext")

    h._spm_prev_ai_chat = fake
    ANTWORT["text"] = f"Alles gut, Sir. {s} Mehr nicht."
    r = await h.ai_chat([{"role": "user", "content": "Fass das zusammen"}])
    ok(r["text"] == "Alles gut, Sir. Ich meine nur die Leute, die so etwas tun. Mehr nicht." and r["source"] == "lokal", f"nur der eine Satz geändert: {r['text']}")
    ok("Alles gut" not in str(RUFE[1][0][1]["content"]), "die KI bekommt nur den betroffenen Satz")
    RUFE.clear()
    ANTWORT["text"] = "Alles ist gut und das Licht ist an."
    await h.ai_chat([{"role": "user", "content": "Und?"}])
    ok(len(RUFE) == 1, "saubere Antwort kostet nichts extra")
    zahl = "Es sind 3 things übrig, die du nicht brauchst."
    ok(await h.sprache_richten(zahl) == zahl, "Reparatur, die eine Zahl verliert, wird verworfen")

    async def alt(convo, ctx, stream=True):
        yield {"t": "delta", "text": s}
        yield {"t": "done", "text": s, "say": s}
    h._spm_prev_agent_events = alt
    RUFE.clear()
    ev = [e async for e in h.agent_events([{"role": "user", "content": "Hallo"}], {"no_external": True})]
    ok(ev[-1]["text"] == ev[-1]["say"] == RICHTIG[s] and ev[-1]["replace"] and "_roh" not in ev[-1] and len(RUFE) == 1, f"Gespräch, auch das Vorgelesene: {ev[-1]}")
    ok(RUFE[0][1] is False, "nur lokal erlaubt: auch die Reparatur bleibt lokal")

    b = h._ki_ruhig({"model": "qwen4:35b-a3b", "messages": [{}], "options": {"temperature": 0.6}})
    ok(b["options"]["presence_penalty"] == 0.3 and b["options"]["temperature"] == 0.6, f"lokales Modell ruhiger eingestellt: {b['options']}")
    ok("options" not in h._ki_ruhig({"model": "gemma4:12b", "messages": [{}]}) and "options" not in h._ki_ruhig({"model": "qwen3-embedding", "input": ["x"]}), "andere Modelle und Vektoren unverändert")
    gesendet = {}

    class C:
        def stream(self, _m, _u, json):
            gesendet.update(json)
    clu = h._clu_strom
    h._clu_strom = None
    h._ollama_strom(C(), {"model": "qwen3.5:4b", "messages": [{}]})
    h._clu_strom = lambda c, body, live, sammeln: gesendet.update(cluster=body)
    h._ollama_strom(C(), {"model": "qwen3.5:4b", "messages": [{}]})
    h._clu_strom = clu
    ok(gesendet["options"]["presence_penalty"] == gesendet["cluster"]["options"]["presence_penalty"] == 0.3, "gilt am Server und im Cluster")


asyncio.run(main())
print("ALLES OK" if not fehler else "FEHLER:\n- " + "\n- ".join(fehler))
sys.stdout.flush()
os._exit(1 if fehler else 0)
