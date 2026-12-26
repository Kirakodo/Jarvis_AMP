"""Bild-, Video- und Datei-Analyse schneller (Sven 17.12.: kleines Bild über 5 Minuten).
Prüft: Bild wird für die Bild-KI verkleinert, KI-Reihenfolge gilt (Standard extern zuerst, lokal als Ersatz),
lokale Antwortlänge begrenzt, gleiche Bilder aus dem Zwischenspeicher, Datei ist sofort "fertig" (Lernen danach),
Video ohne Gemini: Standbilder + Abschrift gleichzeitig. Alles mit Attrappen, kein Modell nötig.
Aufruf: python tests/bild_tempo_test.py   (braucht pillow)
"""
import asyncio
import io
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

from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
tmp = Path(tempfile.mkdtemp(prefix="hud-bild-"))
shutil.copy2(ROOT / "server" / "hud" / "hud_server.py", tmp / "hud_server.py")
(tmp / "autoupdate.flag").write_text("0", encoding="ascii")
for k in [k for k in os.environ if k.startswith(("JARVIS_", "OPENJARVIS_"))]:
    os.environ.pop(k)
os.environ["HF_HUB_OFFLINE"] = "1"
os.chdir(tmp)
sys.path.insert(0, str(tmp))

import hud_server as h  # noqa: E402

fehler = []


def check(ok, msg):
    print(("OK   " if ok else "FEHLER ") + msg)
    if not ok:
        fehler.append(msg)


def jpeg(w, hgt):
    b = io.BytesIO()
    Image.new("RGB", (w, hgt), (200, 30, 30)).save(b, "JPEG")
    return b.getvalue()


# 1) Verkleinern
big = jpeg(4000, 3000)
small, mime = h._vision_fit(big, "image/jpeg", h.VISION_PX_LOCAL)
check(max(Image.open(io.BytesIO(small)).size) == h.VISION_PX_LOCAL and mime == "image/jpeg",
      f"großes Foto auf {h.VISION_PX_LOCAL} px verkleinert")
tiny = jpeg(300, 200)
check(h._vision_fit(tiny, "image/jpeg", 1024)[0] is tiny, "kleines Bild bleibt unverändert")
check(h.VISION_PX_DETAIL > h.VISION_PX_LOCAL, "Text abschreiben nutzt mehr Pixel")

# 2) Reihenfolge + Zwischenspeicher
h._db_init()
h.ki_modus_setzen("beste")  # hier geht es um die Reihenfolge der Internet-KIs; „Lokal zuerst“ prüft ki_lokal_test.py
calls = []
SECRETS = {"ai_anthropic_key": "k", "ai_anthropic_model": "claude"}


async def fake_local(model, raw, mime, prompt, max_tokens, detail, timeout):
    calls.append(("lokal", timeout, detail))
    return "Lokale Beschreibung eines roten Bildes, ausführlich genug."


async def fake_ext(raw, mime, prompt, max_tokens):
    calls.append(("extern",))
    return "Externe Beschreibung eines roten Bildes, ausführlich genug.", "anthropic"


async def fake_model():
    return "qwen3.5:4b"


ORIG_LOCAL = h._vision_local
h._vision_local, h._vision_external, h._vision_model = fake_local, fake_ext, fake_model
h._secrets_load = lambda: SECRETS
h._ai_confs = lambda: [{"provider": "anthropic", "model": "claude", "url": "x", "key": "k"}]


async def run_order():
    calls.clear()
    t, how = await h.vision_describe(jpeg(10, 10), "image/jpeg", "Bild A")
    check(how == "anthropic" and calls == [("extern",)], f"Beste Antwort: externe KI zuerst, lokal nicht gefragt ({calls})")
    calls.clear()
    await h.vision_describe(jpeg(10, 10), "image/jpeg", "Bild A")
    check(calls == [], "gleiches Bild + gleiche Frage kommt aus dem Zwischenspeicher")
    h.ki_modus_setzen("sparsam")
    calls.clear()
    t, how = await h.vision_describe(jpeg(11, 11), "image/jpeg", "Bild B")
    check(how.startswith("lokal") and calls[0][0] == "lokal" and calls[0][1] <= 90,
          f"Lokal zuerst: lokal gefragt, höchstens 90 s Wartezeit wenn extern als Ersatz da ({calls})")
    calls.clear()
    await h.vision_describe(jpeg(12, 12), "image/jpeg", "Bild C", local_only=True, detail=True)
    check(calls and all(c[0] == "lokal" for c in calls) and calls[0][2] is True, "local_only fragt nur lokal, detail wird weitergegeben")


asyncio.run(run_order())


# 3) Lokale Anfrage: Bild klein, Antwortlänge begrenzt, Modell bleibt geladen
class FakeResp:
    def raise_for_status(self):
        pass

    def json(self):
        return {"message": {"content": "<think>x</think>Ein rotes Bild mit nichts darauf."}}


sent = {}


class FakeClient:
    def __init__(self, *a, **kw):
        pass

    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        return False

    async def post(self, url, json=None, **kw):
        sent.update(json)
        return FakeResp()


h2 = h
h2.httpx.AsyncClient = FakeClient
out = asyncio.run(ORIG_LOCAL("qwen3.5:4b", big, "image/jpeg", "Was?", 2500, False, 30))
img = Image.open(io.BytesIO(__import__("base64").b64decode(sent["messages"][0]["images"][0])))
check(out.startswith("Ein rotes Bild"), "Antwort ohne <think>")
check(max(img.size) <= h2.VISION_PX_LOCAL, f"lokales Modell bekommt verkleinertes Bild ({img.size})")
check(sent["options"]["num_predict"] <= h2.VISION_LOCAL_TOKENS, f"Antwortlänge begrenzt ({sent['options']['num_predict']})")
check(bool(sent.get("keep_alive")), "Modell bleibt geladen (keep_alive)")

# 4) Datei sofort fertig, Fakten danach
log = []
h._q = lambda sql, args=(), one=False: log.append((sql, args)) or None
h.emit = lambda *a, **k: None
async def _lern_attrappe(f, t, s):
    return 1
h._file_learn = _lern_attrappe


async def slow_facts(f, text=""):
    await asyncio.sleep(3)
    log.append(("facts",))


h._file_facts = slow_facts


async def run_finish():
    t0 = time.time()
    await h._file_finish({"id": 7, "name": "foto.jpg", "path": str(tmp / "foto.jpg"), "learned": 1}, "Ein rotes Bild.", "Bild (anthropic)")
    dt = time.time() - t0
    st = [a for s, *a in log if isinstance(s, str) and s.startswith("UPDATE files SET status")]
    check(dt < 1 and st and st[0][0][0] == "fertig", f"Datei ist sofort fertig ({dt:.2f} s), Fakten laufen im Hintergrund")
    await asyncio.sleep(3.2)
    check(("facts",) in log, "Fakten werden danach trotzdem gelernt")


asyncio.run(run_finish())

# 5) Video ohne Gemini: Standbilder + Abschrift gleichzeitig
h._ffmpeg = lambda: "ffmpeg"
h.df_probe = lambda p: {"dauer": 65.0, "video": True, "audio": True}


zeiten = {}      # Überschneidung messen statt Gesamtdauer: langsame Runner brauchen allein drumherum über 1 s


def frames(path, dauer, n, width=448):
    zeiten["bilder"] = [time.monotonic()]
    time.sleep(1)
    zeiten["bilder"].append(time.monotonic())
    return [jpeg(64, 36)] * n


def transcribe(path, limit_s=1800):
    zeiten["ton"] = [time.monotonic()]
    time.sleep(1)
    zeiten["ton"].append(time.monotonic())
    return "Hallo Jarvis, das ist ein Test."


async def vis(raw, mime, prompt="", max_tokens=2500, local_only=False, detail=False):
    return "Ein Mann geht durch einen Garten.", "anthropic"


h._media_frames, h._media_transcribe, h.vision_describe = frames, transcribe, vis


async def run_media():
    t0 = time.time()
    txt, how = await h._media_local(Path("x.mp4"), "Video")
    dt = time.time() - t0
    check("Garten" in txt and "Abschrift: Hallo Jarvis" in txt and "1:05" in txt, "Video: Beschreibung + Abschrift + Dauer")
    check("Standbilder" in how and "Whisper" in how, f"Quelle genannt ({how})")
    (b0, b1), (a0, a1) = zeiten["bilder"], zeiten["ton"]
    check(max(b0, a0) < min(b1, a1), f"Bilder und Ton laufen gleichzeitig ({dt:.1f} s, Überschneidung {min(b1, a1) - max(b0, a0):.1f} s)")


asyncio.run(run_media())

print()
if fehler:
    print(f"{len(fehler)} Fehler")
    sys.exit(1)
print("Alles OK")
