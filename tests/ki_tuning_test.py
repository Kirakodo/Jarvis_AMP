"""Modelle am Server stellen sich selbst auf das beste Tempo ein (Sven, 30.12.: „Antworten sollten viel schneller kommen“, „Überarbeite alle Modelle“).
Geprüft: Jarvis misst jedes Modell mit verschieden vielen CPU-Kernen, behält nur klar schnellere Werte und gibt sie bei jeder Rechnung am Server mit.
Nachgebautes Ollama, kein Netz. Aufruf: python tests/ki_tuning_test.py [andere hud_server.py]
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
tmp = Path(tempfile.mkdtemp(prefix="hud-tuning-"))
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


M = "qwen3.5:4b"
TEMPO: dict = {}            # Kerne -> Token/s beim Schreiben, None = Vorgabe von Ollama
GEFRAGT: list[dict] = []
STOER = {"bei": 0}


def ollama(req: httpx.Request) -> httpx.Response:
    b = json.loads(req.content or b"{}")
    GEFRAGT.append(b)
    if STOER["bei"] and len(GEFRAGT) >= STOER["bei"]:
        h._ki_live["n"] = 1   # Sven fragt mitten in der Messung
    s = TEMPO.get((b.get("options") or {}).get("num_thread"), 1.0)
    return httpx.Response(200, json={"message": {"role": "assistant", "content": "Hallo"}, "done": True, "prompt_eval_count": 400,
                                     "prompt_eval_duration": int(400 / (s * 10) * 1e9), "eval_count": 48, "eval_duration": int(48 / s * 1e9)})


_echt = httpx.AsyncClient


def client(*a, **k):
    k["transport"] = httpx.MockTransport(ollama)
    return _echt(*a, **k)


async def main():
    h._db_init()
    h._kt_kerne = lambda: (8, 16)   # 8 echte Kerne, 16 mit Hyperthreading
    h.httpx.AsyncClient = client
    w = h._kt_wahl()
    ok(w[0] == 0 and {4, 6, 8} <= set(w) and max(w) <= 14, f"probiert die Vorgabe und mehrere Kernzahlen, lässt immer zwei Kerne frei: {w}")

    TEMPO.update({None: 3.0, 4: 4.0, 6: 5.0, 8: 3.2})
    r = await h.kt_messen(M)
    ok(r.get("kerne") == 6 and r.get("vorher") == 3.0 and r.get("tempo") == 5.0, f"nimmt die schnellste Einstellung: {r}")
    p = [str(b["messages"]) for b in GEFRAGT]
    ok(len(set(p)) == len(p), "jede Probe hat einen anderen Text, sonst misst der Zwischenspeicher mit")
    ok(all(b.get("think") is False and (b["options"].get("num_ctx") == h.KI_CTX) for b in GEFRAGT), "gemessen wird mit denselben Werten wie im Chat")
    ok(h._kt_body({"model": M, "options": {"temperature": 0.4}})["options"] == {"temperature": 0.4, "num_thread": 6}, "der Wert geht bei jeder Rechnung mit")
    ok("num_thread" not in str(h._kt_body({"model": "anderes:7b"})), "nur beim gemessenen Modell")
    ok(h._kt_body({"model": M, "options": {"num_thread": 2}})["options"]["num_thread"] == 2, "eine ausdrückliche Vorgabe bleibt")

    # Wirklich an Ollama: beide Wege des Chats
    GEFRAGT.clear()
    async with h.httpx.AsyncClient() as c:
        await h._ollama_post(c, "/api/chat", {"model": M, "messages": [{"role": "user", "content": "Hi"}]})
        async with h._clu_strom(c, {"model": M, "messages": []}, True, False) as s:
            async for _ in s.aiter_lines():
                pass
    ok([b["options"].get("num_thread") for b in GEFRAGT] == [6, 6], f"Server rechnet damit: {[b.get('options') for b in GEFRAGT]}")

    TEMPO.update({4: 3.1, 6: 3.1, 8: 3.1})
    r = await h.kt_messen(M)
    ok(r.get("kerne") == 0 and "num_thread" not in str(h._kt_body({"model": M})), f"kaum schneller: Vorgabe bleibt: {r}")

    alt = h._kv_get("ki_tuning", {})
    GEFRAGT.clear()
    STOER["bei"] = 2
    r = await h.kt_messen(M)
    ok("fehler" in r and len(GEFRAGT) == 2 and h._kv_get("ki_tuning", {}) == alt, f"du fragst etwas: Messung bricht ab und verwirft alles: {r}")
    STOER["bei"], h._ki_live["n"] = 0, 0

    ok(h._kt_faellig([M, "neu:4b"]) == ["neu:4b"], "gemessen wird jedes Modell einmal")
    h._kt_kerne = lambda: (4, 4)
    ok(M in h._kt_faellig([M]), "andere Hardware: neu messen")

try:
    asyncio.run(asyncio.wait_for(main(), 60))
except BaseException as exc:  # noqa: BLE001
    import traceback
    traceback.print_exc()
    fehler.append(repr(exc))
print("ALLES OK" if not fehler else f"{len(fehler)} FEHLER:\n- " + "\n- ".join(fehler), flush=True)
os._exit(1 if fehler else 0)
