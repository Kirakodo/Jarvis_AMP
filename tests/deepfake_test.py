"""Deepfake-Prüfer (Metadaten, Jarvis-Markierung, Ton-Analyse, Bericht je Punkt, Sprache) und natürlicherer Avatar.

Bild-Modell, Websuche und Spracherkennung werden nachgebaut (kein Netz, kein Schlüssel nötig). Aufruf: python tests/deepfake_test.py
"""
import asyncio
import io
import math
import os
import random
import shutil
import struct
import subprocess
import sys
import tempfile
import wave
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

ROOT = Path(__file__).resolve().parent.parent
tmp = Path(tempfile.mkdtemp(prefix="hud-deepfake-"))
shutil.copy2(ROOT / "server" / "hud" / "hud_server.py", tmp / "hud_server.py")
(tmp / "autoupdate.flag").write_text("0", encoding="ascii")
for k in [k for k in os.environ if k.startswith(("JARVIS_", "OPENJARVIS_"))]:
    os.environ.pop(k)
os.environ["HF_HUB_OFFLINE"] = "1"
os.chdir(tmp)
sys.path.insert(0, str(tmp))
import hud_server as h  # noqa: E402
from PIL import Image  # noqa: E402

fehler = []


def check(ok, msg):
    print(("ok   " if ok else "FEHL ") + msg)
    if not ok:
        fehler.append(msg)


def png(color=(30, 60, 120), info=None) -> bytes:
    from PIL import PngImagePlugin
    b = io.BytesIO()
    pi = PngImagePlugin.PngInfo()
    for k, v in (info or {}).items():
        pi.add_text(k, v)
    Image.new("RGB", (256, 256), color).save(b, "PNG", pnginfo=pi)
    return b.getvalue()


def jpg_exif() -> bytes:
    im = Image.new("RGB", (256, 256), (120, 100, 90))
    ex = im.getexif()
    ex[0x010F] = "Canon"
    ex[0x0110] = "EOS R6"
    ex[0x0132] = "2026:12:01 10:00:00"
    b = io.BytesIO()
    im.save(b, "JPEG", exif=ex)
    return b.getvalue()


def jpg_plain() -> bytes:
    b = io.BytesIO()
    Image.new("RGB", (256, 256), (90, 90, 90)).save(b, "JPEG")
    return b.getvalue()


def wav(seconds: float, natural: bool) -> bytes:
    """natural: Tonhöhe wandert, Sätze mit Pausen und leisen Atemzügen. Sonst: gleicher Ton ohne Pause."""
    sr = 16000
    out = []
    t = 0
    random.seed(1)
    while t < seconds * sr:
        if natural:
            seg = int(sr * random.uniform(1.2, 2.2))
            f0 = random.uniform(95, 190)
            for i in range(seg):
                f = f0 * (1 + 0.15 * math.sin(2 * math.pi * 1.3 * i / sr))
                out.append(0.4 * math.sin(2 * math.pi * f * (t + i) / sr) * (0.6 + 0.4 * math.sin(2 * math.pi * 4 * i / sr) ** 2))
            gap = int(sr * random.uniform(0.5, 0.9))
            for i in range(gap):  # Stille mit Atemzug (leises Rauschen) darin
                br = 0.012 * random.uniform(-1, 1) if gap * 0.3 < i < gap * 0.3 + sr * 0.25 else 0.0005 * random.uniform(-1, 1)
                out.append(br)
            t += seg + gap
        else:
            for i in range(sr):
                out.append(0.4 * math.sin(2 * math.pi * 140 * (t + i) / sr))
            t += sr
    b = io.BytesIO()
    with wave.open(b, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(b"".join(struct.pack("<h", int(max(-1, min(1, v)) * 32000)) for v in out))
    return b.getvalue()


VISION = {"prompts": []}


async def fake_vision(raw, mime, prompt="", max_tokens=0, local_only=False):
    VISION["prompts"].append(prompt)
    if "Bildfolge" in prompt:
        return ('{"gesicht":true,"mimik":{"status":"auffaellig","grund":"starr"},"blinzeln":{"status":"auffaellig","grund":"kein Blinzeln"},'
                '"lippen":{"status":"ok","grund":"passt"},"hintergrund":{"status":"ok","grund":"ruhig"}}'), "test"
    return ('{"gesicht":true,"licht":{"status":"ok","grund":"passt"},"uebergaenge":{"status":"unklar","grund":"Halskante weich"},'
            '"hintergrund":{"status":"ok","grund":""},"details":{"status":"auffaellig","grund":"sechs Finger"},"mimik":{"status":"ok","grund":""}}'), "test"

SEARCH = {"q": []}


async def fake_search(q, fmt=""):
    SEARCH["q"].append(q)
    return {"text": '{"plausibel":{"status":"auffaellig","grund":"passt nicht"},"quellen":{"status":"auffaellig","grund":"nur Foren",'
                    '"faktenchecks":[{"titel":"dpa-Faktencheck","url":"https://example.org/fc","urteil":"falsch"}]},'
                    '"rueckwaerts":{"status":"unklar","grund":"nichts gefunden"},"zeitort":{"status":"ok","grund":"passt"}}',
            "sources": [{"title": "x", "url": "https://example.org"}]}


h.vision_describe = fake_vision
h.web_search = fake_search
h._stt_run = lambda raw, hot="Jarvis": {"text": "Das habe ich nie gesagt."}


async def wait(rid, sec=120):
    for _ in range(sec * 5):
        r = h._df_get(rid)
        if r and r.get("status") != "läuft":
            return r
        await asyncio.sleep(0.2)
    return h._df_get(rid)


async def main():
    h._db_init()
    h._notes_init()
    h._listen_init()
    h._meet_init()
    h._thoughts_init()
    h._as_init()
    dev = "testgeraet"
    keys = [p[0] for p in h.DF_PUNKTE]
    check(len(keys) == 14 and {"mimik", "blinzeln", "lippen", "stimme", "licht", "uebergaenge", "hintergrund", "details", "zeitlupe",
                               "plausibel", "quellen", "rueckwaerts", "zeitort", "metadaten"} == set(keys), "alle 14 Punkte der Checkliste")

    # --- Avatar natürlicher, Markierung bleibt ---
    n = h.av_natur()
    check(n == {"mimik": "natuerlich", "pausen": True, "licht": True}, f"Avatar-Natur Standard: {n}")
    t = h.av_speech_text("Hallo zusammen. Wie geht es euch? Mir geht es gut – danke!", True)
    check(t.startswith(h._AV_SAY_HINT), "KI-Hinweis bleibt vorne in der Stimme")
    check(t.count("<break") >= 3, f"Atempausen eingefügt: {t}")
    check("<script" not in h.av_speech_text("a <script> b", True), "Spitze Klammern aus Nutzertext entfernt")
    t2 = h.av_speech_text("Eins. Zwei.", False)
    check(t2.startswith(h._AV_SAY_HINT) and "<break" not in t2, "Pausen aus: Hinweis bleibt trotzdem")
    many = h.av_speech_text(". ".join(["Satz"] * 40), True)
    check(many.count("<break") <= 15, f"höchstens 15 Pausen ({many.count('<break')})")
    vs = h.av_voice_settings("lebhaft")
    check(vs["stability"] < h.av_voice_settings("ruhig")["stability"] and vs["use_speaker_boost"], "lebhaft = weniger Stabilität")
    cfg = h.av_did_config("natuerlich")
    check(cfg["fluent"] and cfg["pad_audio"] > 0 and "driver_url" not in cfg and cfg["driver_expressions"]["expressions"][0]["expression"] == "happy",
          f"D-ID: Treiber automatisch (Blinzeln), Ausdruck, Ton-Polster: {cfg}")
    pr = h._av_prompt({"name": "Sven"}, "am Strand", {"mimik": "lebhaft", "pausen": True, "licht": True})
    check("Licht, Schatten" in pr and "Hautton" in pr and "lebhafte" in pr and "Keine Schrift" in pr, "Bild-Prompt mit Licht/Mimik")
    pr2 = h._av_prompt({"name": "Sven"}, "am Strand", {"mimik": "ruhig", "pausen": True, "licht": False})
    check("Licht, Schatten" not in pr2, "Licht abschaltbar")
    r = await h.phase2_intent("Mach den Avatar lebhafter", dev)
    check(r and "lebhaft" in r.get("say", "") and "Markierung" in r.get("say", ""), f"Sprache: Avatar lebhafter: {r and r.get('say')}")
    check(h.av_natur()["mimik"] == "lebhaft", "Mimik gespeichert")
    try:
        h.av_natur_set(mimik="wild")
        check(False, "falsche Mimik abgelehnt")
    except RuntimeError:
        check(True, "falsche Mimik abgelehnt")
    marked = h.av_mark_image(png(), "Test")
    check(b"Jarvis Avatar-Modus" in marked and b"trainedAlgorithmicMedia" in marked, "Avatar-Bild weiter markiert")

    # --- Erkennung Dateiart ---
    check(h.df_kind(jpg_plain()[:64]) == "bild" and h.df_kind(png()[:64]) == "bild", "Bild erkannt")
    check(h.df_kind(wav(1, False)[:64]) == "audio", "WAV als Ton erkannt")
    check(h.df_kind(b"\x00\x00\x00\x18ftypmp42" + b"\x00" * 40) == "video", "MP4 als Video erkannt")

    # --- Metadaten ---
    h.DF_DIR.mkdir(parents=True, exist_ok=True)

    def meta_of(raw, name):
        p = h.DF_DIR / name
        p.write_bytes(raw)
        return h.df_meta(p, h.df_kind(raw[:64], name), {})
    m = meta_of(marked, "m1.png")
    check(m["status"] == "ki" and m["jarvis"], f"Jarvis-Avatar-Markierung erkannt: {m['grund']}")
    m = meta_of(png(info={"parameters": "a cat\nSteps: 20, Sampler: Euler a, CFG scale: 7"}), "m2.png")
    check(m["status"] == "ki" and not m["jarvis"], f"Stable-Diffusion-Parameter = KI: {m['grund']}")
    m = meta_of(png(info={"Software": "Midjourney v7"}), "m3.png")
    check(m["status"] == "auffaellig" and "Midjourney" in m["grund"], f"KI-Werkzeug im Software-Feld: {m['grund']}")
    m = meta_of(jpg_plain(), "m4.jpg")
    check(m["status"] == "auffaellig" and "Keine Metadaten" in m["grund"], f"fehlende Metadaten = Hinweis: {m['grund']}")
    m = meta_of(jpg_exif(), "m5.jpg")
    check(m["status"] == "ok" and "Canon" in m["grund"], f"Kamera-EXIF unauffällig: {m['grund']}")
    fake_c2pa = jpg_plain()[:2] + b"\xff\xeb\x00\x20JPjumb....jumdc2pa......" + jpg_plain()[2:]
    m = meta_of(fake_c2pa, "m6.jpg")
    check(m["c2pa"]["da"], f"C2PA-Manifest erkannt: {m['grund']}")
    mp3 = h.av_mark_mp3(b"\xff\xfb\x90\x00" + b"\x00" * 3000, "KI-Stimme Sven", "Test")
    m = meta_of(mp3, "m7.mp3")
    check(m["status"] == "ki" and m["jarvis"], f"Jarvis-MP3 erkannt: {m['grund']}")

    # --- Ton-Analyse ---
    def pcm(b):
        with wave.open(io.BytesIO(b)) as w:
            return w.readframes(w.getnframes())
    a_robot = h.df_audio(pcm(wav(30, False)))
    check(a_robot["status"] in ("auffaellig", "unklar") and "monoton" in a_robot["grund"], f"monotone Stimme ohne Pausen: {a_robot['grund']}")
    a_nat = h.df_audio(pcm(wav(30, True)))
    check(a_nat["pausen"] >= 8 and a_nat["status"] in ("ok", "unklar"), f"natürliche Stimme: {a_nat['grund']}")
    check(a_nat["atem"] >= 1, f"Atemzüge gefunden: {a_nat['atem']}")
    check(h.df_audio(b"\x00\x00" * 16000)["status"] == "offen", "Stille = nicht prüfbar")

    # --- ganze Prüfung: Bild ohne Metadaten mit Kontext ---
    r = await h.df_start(jpg_plain(), "foto.jpg", "", {"aussage": "Politiker X sagt Y", "person": "X"})
    r = await wait(r["pruefung"]["id"])
    check(r["status"] == "fertig", f"Bild-Prüfung fertig: {r.get('fehler')}")
    p = r.get("punkte") or {}
    check(set(keys) <= set(p), f"Bericht hat alle Punkte: fehlt {set(keys) - set(p)}")
    check((p.get("details") or {}).get("status") == "auffaellig" and (p.get("blinzeln") or {}).get("status") == "offen",
          "Bild: Details auffällig, Blinzeln nur bei Video")
    check((p.get("quellen") or {}).get("status") == "auffaellig" and (r.get("faktenchecks") or [{}])[0].get("urteil") == "falsch", "Faktencheck übernommen")
    check((r.get("urteil") or {}).get("stufe") == "hoch" and "kein Beweis" in (r.get("urteil") or {}).get("text", ""), f"Urteil: {r.get('urteil')}")
    check(SEARCH["q"] and "Politiker X sagt Y" in SEARCH["q"][-1], "Websuche mit Aussage")
    check((p.get("rueckwaerts") or {}).get("status") == "selbst" and len(r.get("links") or []) == 4, "Rückwärtssuche-Knöpfe")

    # Bild ohne Kontext: Kontextpunkte offen, Jarvis-Bild = KI
    r = await wait((await h.df_start(marked, "avatar.png"))["pruefung"]["id"])
    check((r.get("urteil") or {}).get("stufe") == "ki" and "Jarvis" in (r.get("urteil") or {}).get("text", ""), f"eigenes Avatar-Bild erkannt: {r.get('urteil')}")
    check(((r.get("punkte") or {}).get("plausibel") or {}).get("status") == "offen", "ohne Angaben: Plausibilität nicht geprüft")

    # --- Video mit Ton (nur wenn ffmpeg da ist) ---
    exe = h._ffmpeg()
    if exe:
        (tmp / "t.wav").write_bytes(wav(8, True))
        subprocess.run([exe, "-y", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc=size=320x240:rate=15", "-i", str(tmp / "t.wav"),
                        "-t", "8", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(tmp / "v.mp4")], check=True)
        VISION["prompts"].clear()
        r = await wait((await h.df_start((tmp / "v.mp4").read_bytes(), "clip.mp4"))["pruefung"]["id"])
        p = r.get("punkte") or {}
        check(r["status"] == "fertig" and r["art"] == "video", f"Video-Prüfung fertig: {r.get('fehler')}")
        check(any("Bildfolge" in x for x in VISION["prompts"]), "Bildfolge fürs Blinzeln/Lippen ans Bild-Modell")
        check((p.get("blinzeln") or {}).get("status") == "auffaellig" and (p.get("lippen") or {}).get("status") == "ok", "Blinzeln/Lippen bewertet")
        check((p.get("stimme") or {}).get("status") != "offen", f"Stimme im Video bewertet: {p.get('stimme')}")
        check(r.get("transkript") == "Das habe ich nie gesagt.", "Transkript gespeichert")
        check((h.DF_DIR / f"{r['id']}-f0.jpg").is_file() and r.get("bilder", 0) >= 3, "Standbilder gespeichert")
    else:
        print("info ffmpeg fehlt, Video-Teil übersprungen")

    # --- Sprache ---
    r = await h.phase2_intent("Mach einen Deepfake von Anna", dev)
    check(r and "Zustimmung" in r.get("say", ""), f"Deepfake ERSTELLEN bleibt abgelehnt: {r and r.get('say')}")
    r = await h.phase2_intent("Ist das Video echt?", dev)
    check(r and r.get("deepfake") is not None and "Deepfake-Prüfer" in r.get("say", ""), f"ohne Link: Prüfer öffnet: {r}")
    r = await h.phase2_intent("Öffne den Deepfake-Prüfer", dev)
    check(r and r.get("deepfake") is not None, "Prüfer öffnen per Sprache")
    started = {}

    async def fake_start(raw=b"", fname="", url="", kontext=None):
        started.update(url=url, kontext=kontext)
        return {"ok": True, "pruefung": {"id": "abc"}, "meldung": "Ich prüfe das Video."}
    old = h.df_start
    h.df_start = fake_start
    await h.phase2_intent("Prüfe https://example.org/clip.mp4 auf Deepfake, angeblich hat er gesagt: wir erhöhen die Steuern", dev)
    h.df_start = old
    check(started.get("url") == "https://example.org/clip.mp4" and "Steuern" in (started.get("kontext") or {}).get("aussage", ""),
          f"Prüfen per Sprache mit Link und Aussage: {started}")
    r = await h.phase2_intent("Was kam bei der Deepfake-Prüfung raus?", dev)
    check(bool(r) and ("Deepfake-Verdacht" in r.get("say", "") or "Jarvis" in r.get("say", "")), f"Ergebnis per Sprache: {r and r.get('say')}")

    # --- HTTP ---
    from fastapi.testclient import TestClient
    c = TestClient(h.app)
    resp = c.get("/j/deepfake")
    j = resp.json() if resp.status_code == 200 else {"pruefungen": [], "punkte": []}
    if resp.status_code != 200:
        print(resp.status_code, resp.text[:300])
    check(len(j["pruefungen"]) >= 2 and len(j["punkte"]) == 14, "GET /j/deepfake")
    one = j["pruefungen"][0]["id"]
    check(bool(c.get(f"/j/deepfake/p/{one}").json().get("punkte")), "GET Bericht")
    check(c.get(f"/j/deepfake/datei/{one}").status_code == 200, "Datei abrufbar")
    j = c.post("/j/deepfake", files={"datei": ("x.txt", b"hallo welt", "text/plain")}).json()
    check("fehler" in j, f"Textdatei abgelehnt: {j}")
    j = c.post("/j/deepfake", json={"aktion": "loeschen", "id": one}).json()
    check(j.get("ok") and not h._df_get(one), "Prüfung löschen")
    j = c.get("/j/avatar").json()
    check(j.get("natur", {}).get("mimik") == "lebhaft", "Avatar-GET liefert Natürlichkeit")
    j = c.post("/j/avatar", json={"aktion": "natur", "mimik": "ruhig", "pausen": False}).json()
    check(j.get("ok") and j["natur"]["mimik"] == "ruhig" and j["natur"]["pausen"] is False and "Markierung" in j["meldung"], "Avatar-Natur speichern")


asyncio.run(main())
print()
if fehler:
    print(f"{len(fehler)} Fehler:")
    for f in fehler:
        print(" - " + f)
    sys.exit(1)
print("Alles ok.")
