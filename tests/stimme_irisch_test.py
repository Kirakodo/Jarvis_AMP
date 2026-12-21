"""Stimme „Irisch, warm“: fertige KI-Stimme (kein Klon), ElevenLabs -> Microsoft -> Piper-Ersatz, Sprachbefehl.

ElevenLabs, Microsoft (edge-tts) und Piper werden nachgebaut (kein Netz, kein Schlüssel). Aufruf: python tests/stimme_irisch_test.py
"""
import asyncio
import json
import os
import shutil
import sys
import tempfile
import types
import wave
import io
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

ROOT = Path(__file__).resolve().parent.parent
tmp = Path(tempfile.mkdtemp(prefix="hud-irisch-"))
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


def check(ok, msg):
    print(("ok   " if ok else "FEHL ") + msg)
    if not ok:
        fehler.append(msg)


calls = []


def handler(req: httpx.Request) -> httpx.Response:
    calls.append((req.method, req.url.path, dict(req.url.params)))
    p = req.url.path
    if p == "/v1/voices":
        return httpx.Response(200, json={"voices": []})
    if p == "/v1/shared-voices":
        return httpx.Response(200, json={"voices": [
            {"voice_id": "laut1", "public_owner_id": "o1", "name": "Loud Narrator", "description": "energetic", "category": "professional"},
            {"voice_id": "ruhig2", "public_owner_id": "o2", "name": "Aoife", "description": "calm warm friendly irish woman", "category": "professional"}]})
    if p.startswith("/v1/voices/add/"):
        return httpx.Response(200, json={"voice_id": "meine-" + p.rsplit("/", 1)[-1]})
    if p.startswith("/v1/text-to-speech/"):
        body = json.loads(req.content)
        assert body["model_id"].startswith("eleven_multilingual")
        return httpx.Response(200, content=b"\x00\x01" * 2400)
    if p == "/synthesize":   # Piper
        body = json.loads(req.content)
        return httpx.Response(200, content=("PIPER:" + body.get("voice", "")).encode(), headers={"content-type": "audio/wav"})
    return httpx.Response(404)


_Orig = httpx.AsyncClient


class Mock(_Orig):
    def __init__(self, *a, **kw):
        kw["transport"] = httpx.MockTransport(handler)
        super().__init__(*a, **kw)


h.httpx.AsyncClient = Mock
h._ffmpeg = lambda: ""


class Req:
    def __init__(self, body, method="POST"):
        self._b, self.method = json.dumps(body).encode(), method
        self.headers = {"content-type": "application/json"}

    async def body(self):
        return self._b

    async def json(self):
        return json.loads(self._b)


async def main():
    h._db_init()
    h._as_init()
    # Katalog: Stimme da, gilt als installiert, neutraler Name (kein Filmname)
    cat = json.loads((await h.voice_catalog()).body)
    v = next((x for x in cat["voices"] if x["id"] == "irisch-warm"), None)
    check(v and v["installed"] and v["name"] == "Irisch, warm", "Katalog: „Irisch, warm“ wählbar und sofort benutzbar")
    check("friday" not in json.dumps(cat).lower(), "Katalog nennt keinen Filmnamen")
    r = await h.voice_install(type("R", (), {"headers": {"x-jarvis-device": "pc"}, "json": staticmethod(lambda: asyncio.sleep(0, {"id": "irisch-warm"}))})())
    check(json.loads(r.body).get("installed") is True, "Installieren lädt nichts herunter (Online-Stimme)")

    check(h.irisch_lang("Guten Abend, alle Systeme laufen.") == "de", "Sprache: Deutsch erkannt")
    check(h.irisch_lang("Good evening, how can I help you?") == "en", "Sprache: Englisch erkannt")

    # 1. ElevenLabs: Bibliothek durchsuchen, ruhige irische Stimme übernehmen, WAV liefern
    h._secrets_save({"elevenlabs_key": "sk_test"})
    audio, mt = await h.irisch_tts("Guten Abend. Alle Systeme laufen.")
    check(mt == "audio/wav" and audio[:4] == b"RIFF", "ElevenLabs: WAV zurück")
    with wave.open(io.BytesIO(audio)) as w:
        check(w.getframerate() == 24000 and w.getnchannels() == 1, "ElevenLabs: 24 kHz mono")
    sv = [c for c in calls if c[1] == "/v1/shared-voices"]
    check(sv and sv[0][2].get("accent") == "irish" and sv[0][2].get("gender") == "female", "Bibliothek: Akzent irisch, weiblich gesucht")
    add = [c for c in calls if c[1].startswith("/v1/voices/add/")]
    check(len(add) == 1 and add[0][1].endswith("/o2/ruhig2"), "Ruhige, warme Stimme bevorzugt und übernommen")
    tts = [c for c in calls if c[1].startswith("/v1/text-to-speech/")]
    check(tts and tts[0][1].endswith("/meine-ruhig2"), "Sprechen mit der übernommenen Stimme")
    check(not any("clone" in c[1] or c[1].endswith("/voices/add") for c in calls), "Kein Stimmklon-Aufruf")
    n = len(calls)
    await h.irisch_tts("Guten Abend. Alle Systeme laufen.")
    check(len(calls) == n, "Gleicher Satz kommt aus dem Zwischenspeicher")
    await h.irisch_tts("Noch ein Satz.")
    check(not [c for c in calls[n:] if c[1] == "/v1/shared-voices"], "Stimme wird nicht jedes Mal neu gesucht")

    # Feste Voice-ID aus den Einstellungen hat Vorrang
    h._secrets_save({"elevenlabs_key": "sk_test", "irisch_voice_id": "fest123"})
    n = len(calls)
    await h.irisch_tts("Feste Stimme bitte.")
    check(any(c[1] == "/v1/text-to-speech/fest123" for c in calls[n:]), "Feste Voice-ID wird genutzt")

    # 2. Ohne Schlüssel: Microsoft (edge-tts), Englisch = irische Stimme, Deutsch = warme Frauenstimme
    h._secrets_save({})
    used = []

    class Com:
        def __init__(self, text, voice, rate="+0%", pitch="+0Hz"):
            used.append((voice, rate))

        async def stream(self):
            yield {"type": "audio", "data": b"ID3mp3daten"}

    sys.modules["edge_tts"] = types.SimpleNamespace(Communicate=Com)
    audio, mt = await h.irisch_tts("Good evening. How can I help?")
    check(mt == "audio/mpeg" and audio.startswith(b"ID3"), "Ohne ElevenLabs: Microsoft-Stimme liefert Ton")
    check(used[-1][0] == "en-IE-EmilyNeural", "Englisch mit irischer Microsoft-Stimme")
    await h.irisch_tts("Guten Morgen, Sven.", tempo=1.1)
    check(used[-1][0].startswith("de-DE-") and used[-1][1] == "+10%", "Deutsch mit deutscher Frauenstimme, Tempo übernommen")

    # 3. Nichts erreichbar: /tts/synthesize fällt auf Piper „Kerstin“ zurück (nie stumm)
    sys.modules["edge_tts"] = None
    r = await h.tts_proxy("synthesize", Req({"text": "Hallo ohne Dienst", "voice": "irisch-warm", "length_scale": 1.0}))
    check(r.body == b"PIPER:de_DE-kerstin-low", "Kein Online-Dienst: Ersatz Kerstin (lokal)")
    st = json.loads((await h.voice_irisch_status()).body)
    check(bool(st.get("fehler")), "Fehler wird für den Hinweis gemerkt")
    # andere Stimmen gehen unverändert an Piper
    r = await h.tts_proxy("synthesize", Req({"text": "Hallo", "voice": "de_DE-thorsten-high"}))
    check(r.body == b"PIPER:de_DE-thorsten-high", "Piper-Stimmen unverändert")
    # über /tts/synthesize mit ElevenLabs
    h._secrets_save({"elevenlabs_key": "sk_test"})
    r = await h.tts_proxy("synthesize", Req({"text": "Über den Proxy.", "voice": "irisch-warm", "length_scale": 0.9}))
    check(r.media_type == "audio/wav" and r.body[:4] == b"RIFF", "/tts/synthesize spricht „Irisch, warm“ (HUD, App, HA)")

    # 4. Sprachbefehl: „Nimm die FRIDAY-Stimme“ / „irische Stimme“ -> Voreinstellung irisch
    h._hud_cat["pc"] = [{"k": "preset", "n": "Stimme: Voreinstellung", "t": "sel", "v": "jarvis",
                         "o": [["jarvis", "Jarvis"], ["butler", "Butler"], ["irisch", "Irisch, warm"]]}]
    for name, wert in (("Stimme", "FRIDAY-Stimme"), ("Stimme", "irische Stimme"), ("Voreinstellung", "Irisch, warm")):
        r = await h._t_einstellung({"name": name, "wert": wert}, {"dev": "pc"})
        check((r.get("_client") or {}).get("set") == [{"k": "preset", "v": "irisch"}] and r.get("neu") == "Irisch, warm",
              f"Sprache: „{wert}“ -> Irisch, warm")
    r = await h._t_einstellung({"name": "Stimme", "wert": "Butler"}, {"dev": "pc"})
    check((r.get("_client") or {}).get("set") == [{"k": "preset", "v": "butler"}], "Sprache: andere Voreinstellung „Butler“")

    # HUD: Voreinstellung + Auswahl vorhanden, kein Filmname im HUD
    html = (ROOT / "server" / "hud" / "index.html").read_text(encoding="utf-8")
    check('irisch:     { name: "Irisch, warm",  voice: "irisch-warm"' in html, "HUD: Voreinstellung „Irisch, warm“")
    check("function applyVoicePreset" in html and "applyVoicePreset(String(v), false)" in html, "HUD: Voreinstellung per Sprache ohne offenes Fenster")
    check("friday" not in html.lower(), "HUD nennt keinen Filmnamen")


asyncio.run(main())
print("\n" + ("ALLES OK" if not fehler else f"{len(fehler)} FEHLER"))
sys.exit(1 if fehler else 0)
