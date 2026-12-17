"""Gesicht & Mimik an den Kameras: Einstellungen, Live-Stand je Kamera (bereinigt), Müdigkeits-Push mit Sperrzeit,
Lippenlesen und Stift-Spur (Bild-Modell nachgebaut, VSR-Dienst nachgebaut), Werkzeuge für Sprache ohne Fenster
(kamera_mimik live + Einzelbild-Ersatz, Stress-Hinweis nie als Lügenbeweis, kamera_versteckt, kamera_mimik_einstellen).
Aufruf: python tests/mimik_test.py   Braucht: fastapi, httpx.
"""
import asyncio
import base64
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
tmp = Path(tempfile.mkdtemp(prefix="hud-mimik-"))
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
IMG = "data:image/jpeg;base64," + base64.b64encode(b"\xff\xd8\xff\xe0 kein echtes Bild").decode()


def check(ok, msg):
    print(("OK   " if ok else "FEHL ") + str(msg)[:300])
    if not ok:
        fehler.append(str(msg)[:300])


async def main():
    h._db_init()
    c = httpx.AsyncClient(transport=httpx.ASGITransport(app=h.app), base_url="http://test")
    prompts, pushes = [], []

    async def fake_describe(raw, mime, prompt="", max_tokens=0, local_only=False):
        prompts.append(prompt)
        if "Stiftspitze" in prompt:
            return '{"text": "wir sind fertig", "sicher": 0.6}', "lokal:test"
        if "sprechenden Mundes" in prompt:
            return 'Gern: {"text": "Hallo Jarvis", "sicher": 0.4}', "lokal:test"
        return "Eine Person lächelt und schaut in die Kamera.", "lokal:test"

    async def fake_push(text, title="Jarvis", level="info", **kw):
        pushes.append(text)
        return True, "ok"

    h.vision_describe = fake_describe
    h.push = fake_push

    # Einstellungen
    j = (await c.get("/j/vision/mimik")).json()
    check(j["opts"]["on"] is False and j["opts"]["stress"] is True and "kein Lügendetektor" in j["hinweis"], f"Standard: {j['opts']}")
    j = (await c.post("/j/vision/mimik/opts", json={"lippen": True})).json()
    check(j["opts"]["lippen"] and j["opts"]["on"], "Lippenlesen schaltet Mimik mit ein")
    r = await c.post("/j/vision/mimik/opts", json={"vsr_url": "ftp://x"})
    check(r.status_code == 400, "VSR-Adresse nur http(s)")

    # Live-Stand: Werte werden begrenzt, unsicherer Puls fällt weg, unbekanntes Gefühl -> neutral
    face = {"nr": 1, "emo": "Freude", "emo_p": 0.81, "mimik": ["lächelt"], "blink": 31, "muede": 0.2, "puls": 88, "puls_q": 0.7,
            "atem": 14, "blick": "nach links (im Bild)", "spricht": True, "stress": 72, "gruende": ["Puls höher (+14)", "blinzelt mehr als sonst"], "basis": True}
    bad = {"nr": 2, "emo": "<script>", "emo_p": 5, "puls": 300, "puls_q": 0.1, "muede": "x"}
    r = await c.post("/j/vision/mimik", json={"cam": "dev", "cam_name": "Büro", "faces": [face, bad],
                                              "versteckt": [{"name": "Würfel", "unter": "Tasse", "seit": 4}]})
    check(r.status_code == 200 and not r.json()["pushed"], "Live-Stand angenommen, kein Push (nicht müde)")
    live = (await c.get("/j/vision/mimik")).json()["live"]["dev"]
    f2 = live["faces"][1]
    check(f2["emo"] == "neutral" and f2["emo_p"] == 1 and f2["puls"] is None and f2["muede"] == 0, f"Bereinigt: {f2}")
    check(live["faces"][0]["puls"] == 88 and live["versteckt"][0]["unter"] == "Tasse", "Gute Werte bleiben")
    r = await c.post("/j/vision/mimik", json={"faces": []})
    check(r.status_code == 400, "Ohne Kamera: 400")

    # Müdigkeit: Push nur wenn eingeschaltet, dann höchstens alle 10 Minuten
    tired = dict(face, muede=0.9)
    await c.post("/j/vision/mimik", json={"cam": "dev", "cam_name": "Büro", "faces": [tired]})
    check(not pushes, "Müdigkeit melden ist aus: kein Push")
    await c.post("/j/vision/mimik/opts", json={"muede_melden": True})
    r1 = (await c.post("/j/vision/mimik", json={"cam": "dev", "cam_name": "Büro", "faces": [tired]})).json()
    r2 = (await c.post("/j/vision/mimik", json={"cam": "dev", "cam_name": "Büro", "faces": [tired]})).json()
    check(r1["pushed"] and not r2["pushed"] and len(pushes) == 1 and "müde" in pushes[0], f"Ein Push mit Sperrzeit: {pushes}")
    await c.post("/j/vision/mimik", json={"cam": "dev", "cam_name": "Büro", "faces": [face], "versteckt": [{"name": "Würfel", "unter": "Tasse", "seit": 4}]})

    # Werkzeuge (Sprache ohne Fenster)
    T = h.TOOLS
    out = await T["kamera_mimik"]["fn"]({"luege": "ja"}, {"dev": "pc"})
    txt = " ".join(out.get("gesichter", []))
    check(out.get("quelle") == "live" and "Freude" in txt and "Puls etwa 88" in txt and "Stress-Hinweis hoch" in txt, f"kamera_mimik live: {out}")
    check("kein Lügendetektor" in out.get("wichtig", ""), "Bei Lügen-Frage immer der Hinweis: kein Lügendetektor")
    out = await T["kamera_versteckt"]["fn"]({"ding": "würfel"}, {})
    check(out.get("liste") and "Tasse" in out["liste"][0], f"kamera_versteckt: {out}")
    out = await T["kamera_mimik_einstellen"]["fn"]({"was": "Lügen", "an": "aus"}, {})
    check(out.get("ok") and h._mimik_opts()["stress"] is False, f"Stress-Hinweis aus per Sprache: {out}")
    out = await T["kamera_mimik_einstellen"]["fn"]({"was": "alles", "an": "an"}, {})
    o = h._mimik_opts()
    check(o["on"] and o["lippen"] and o["stress"] and o["puls"] and o["versteckt"], f"Alles an: {o}")
    out = await T["kamera_mimik_einstellen"]["fn"]({"was": "quatsch", "an": "an"}, {})
    check("fehler" in out, "Unbekannte Einstellung: Fehler")

    # Kein Live-Stand -> Einzelbild der Kamera mit dem Bild-Modell
    h._mimik_live.clear()

    async def cams(fresh=False):
        return [{"id": "garten", "name": "Garten", "kind": "http"}]

    async def snap(cam, dev):
        return b"bild", "image/jpeg", ""
    h._cams_all, h._nf_cam_image = cams, snap
    out = await T["kamera_mimik"]["fn"]({"kamera": "Garten"}, {"dev": "pc"})
    check(out.get("beschreibung", "").startswith("Eine Person lächelt") and "Einzelbild" in out.get("quelle", ""), f"Ersatz Einzelbild: {out}")
    check("nie, dass jemand lügt" in prompts[-1] or "Behaupte nie" in prompts[-1], "Prompt verbietet Lügen-Behauptung")
    out = await T["kamera_mimik"]["fn"]({"kamera": "Keller"}, {"dev": "pc"})
    check("fehler" in out, f"Unbekannte Kamera: {out}")

    # Lippenlesen über das Bild-Modell
    j = (await c.post("/j/vision/lippen", json={"image": IMG, "n": 12, "fps": 6, "cam": "dev", "cam_name": "Büro"})).json()
    check(j.get("text") == "Hallo Jarvis" and j["sicher"] == 0.4 and "12 Ausschnitte" in prompts[-1], f"Lippen: {j}")
    r = await c.post("/j/vision/lippen", json={"image": "kein bild"})
    check(r.status_code == 400, "Lippen ohne Bild: 400")
    out = await T["kamera_lippen"]["fn"]({}, {})
    check(out.get("liste") and "Hallo Jarvis" in out["liste"][-1], f"kamera_lippen: {out}")

    # Lippenlesen über eigenen VSR-Dienst (nachgebaut)
    seen = {}

    class FakeResp:
        status_code = 200

        def raise_for_status(self):
            pass

        def json(self):
            return {"text": "guten morgen", "confidence": 0.7}

    class FakeClient:
        def __init__(self, *a, **k):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        async def post(self, url, json=None, **k):
            seen.update(url=url, frames=len(json.get("frames") or []))
            return FakeResp()
    await c.post("/j/vision/mimik/opts", json={"vsr_url": "http://vsr.local:9000/lesen"})
    real = h.httpx.AsyncClient
    h.httpx.AsyncClient = FakeClient
    try:
        j = (await c.post("/j/vision/lippen", json={"image": IMG, "frames": [IMG, IMG, IMG], "n": 3})).json()
    finally:
        h.httpx.AsyncClient = real
    check(j.get("text") == "guten morgen" and j["how"] == "VSR-Dienst" and seen.get("frames") == 3, f"VSR-Dienst: {j} {seen}")

    # Stift-Spur
    j = (await c.post("/j/vision/schrift", json={"image": IMG.replace("jpeg", "png"), "cam": "dev", "cam_name": "Büro", "punkte": 300})).json()
    check(j.get("text") == "wir sind fertig", f"Stift-Spur gelesen: {j}")
    out = await T["kamera_schrift"]["fn"]({}, {})
    check(out.get("liste") and "wir sind fertig" in out["liste"][-1], f"kamera_schrift: {out}")

    # Modell-Route liegt vor der Weltblick-Auffangseite
    paths = [getattr(r, "path", "") for r in h.app.router.routes]
    check(paths.index("/vision/mpm/face_landmarker.task") < paths.index("/{path:path}"), "Modell-Route vor der Auffangseite")
    # Sprach-Bereich Kameras greift bei Mimik-Fragen
    kam = next(b for b in h.TOOL_BEREICHE if b[0] == "kamera")
    check(all(w in kam[3] for w in ("mimik", "lipp", "lueg", "stift")), "Stichwörter im Kamera-Bereich")


asyncio.run(main())
print("\nFEHLER:" if fehler else "\nAlles OK", *fehler, sep="\n")
sys.exit(1 if fehler else 0)
