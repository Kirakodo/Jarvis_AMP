"""Avatar-Modus: nur mit Zustimmung, alles als KI markiert, Widerruf löscht alles, Sprachbefehle.

Spracherkennung, Bild-KI und ElevenLabs werden nachgebaut (kein Netz, kein Schlüssel nötig). Aufruf: python tests/avatar_test.py
"""
import asyncio
import io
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
tmp = Path(tempfile.mkdtemp(prefix="hud-avatar-"))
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


def jpg(color=(200, 150, 120)) -> bytes:
    b = io.BytesIO()
    Image.new("RGB", (320, 320), color).save(b, "JPEG")
    return b.getvalue()


SAID = {"text": ""}
h._av_stt = lambda raw: SAID["text"]
gen = []


async def fake_gemini(key, prompt, refs):
    gen.append((prompt, len(refs)))
    b = io.BytesIO()
    Image.new("RGB", (512, 512), (20, 40, 90)).save(b, "PNG")
    return b.getvalue()


async def fake_tts(p, text):
    return b"\xff\xfb\x90\x00" + b"\x00" * 3000

h._av_image_gemini = fake_gemini
h._av_tts = fake_tts


async def main():
    h._db_init()
    h._notes_init()
    h._listen_init()
    h._meet_init()
    h._thoughts_init()
    h._as_init()
    s = h._secrets_load()
    s["ai_gemini_key"] = "test"
    h._secrets_save(s)
    rec = b"\x1aE\xdf\xa3" + b"\x00" * 5000

    # Zustimmungssatz: tolerant gegen Hörfehler, aber nie ohne Name/„einverstanden“ und nie verneint
    cc = h.av_check_consent
    check(cc("Ich, Sven, bin einverstanden, dass Jarvis mein Gesicht und meine Stimme für KI-Abertare nutzt. "
             "Ich kann das jederzeit wieder rufen.", "Sven")["ok"], "Hörfehler „wieder rufen“/„Abertare“ (alter Satz) gilt")
    check(cc("Ich Swen bin ein verstanden dass Jarvis mein Gesicht und meine Stimme nutzt", "Sven")["ok"], "„ein verstanden“, „Swen“ gilt")
    check(cc(h._av_satz("Anna Beispiel"), "Anna Beispiel")["ok"], "neuer kurzer Satz gilt")
    check(not cc("Ich Sven bin nicht einverstanden dass Jarvis mein Gesicht und meine Stimme nutzt", "Sven")["ok"], "„nicht einverstanden“ abgelehnt")
    check(not cc(h._av_satz("Anna"), "Sven")["ok"], "falscher Name abgelehnt")
    check(not cc("Ich bin einverstanden", "Sven")["ok"], "nur „einverstanden“ reicht nicht")
    check(not cc("", "Sven")["ok"], "nichts gesagt abgelehnt")
    dev = "testgeraet"

    # Kamera-gelernte Gesichter dürfen nichts freischalten
    h._kv_set("vision_faces", [{"name": "Anna", "desc": "x"}])
    r = await h.phase2_intent("Mach ein Avatar-Bild von Anna am Strand", dev)
    check(r and "keine Zustimmung" in r.get("say", ""), f"Anna nur aus Kamera -> abgelehnt: {r and r.get('say')}")
    check(not gen, "kein Bild ohne Zustimmung erzeugt")

    # Deepfake-Wunsch
    r = await h.phase2_intent("Mach einen Deepfake von meinem Nachbarn", dev)
    check(r and "Zustimmung" in r.get("say", "") and "nicht" in r.get("say", ""), "Deepfake ohne Zustimmung abgelehnt")

    # Eigener Avatar noch nicht eingerichtet
    r = await h.phase2_intent("Mach ein Avatar-Bild von mir als Astronaut", dev)
    check(r and (r.get("avatar") or {}).get("rolle") == "ich", f"eigener Avatar fehlt -> Fenster zum Einrichten: {r}")

    # Falscher Satz wird abgelehnt
    SAID["text"] = "Hallo Jarvis, mach mal ein Bild von mir"
    r = await h.av_consent("Sven", "ich", rec, [jpg()], dev)
    check(not r["ok"] and "nicht gehört" in r["fehler"], f"falscher Satz abgelehnt: {r.get('fehler')}")
    # Ohne Foto / ohne Aufnahme
    SAID["text"] = h._av_satz("Sven")
    for args, name in (((rec, []), "ohne Foto"), ((b"", [jpg()]), "ohne Aufnahme")):
        try:
            await h.av_consent("Sven", "ich", args[0], args[1], dev)
            check(False, f"{name} abgelehnt")
        except RuntimeError:
            check(True, f"{name} abgelehnt")

    # Richtige Zustimmung (leicht anders gesprochen, wie Whisper es schreibt)
    SAID["text"] = "Ich Sven bin einverstanden dass Jarvis mein Gesicht und meine Stimme für KI Avatare nutzt. Ich kann das jederzeit widerrufen."
    r = await h.av_consent("Sven", "ich", rec, [jpg(), jpg((90, 90, 90))], dev)
    check(r.get("ok"), f"Zustimmung Sven gespeichert: {r.get('meldung') or r.get('fehler')}")
    sven = r["person"]["id"]
    check(len(r["person"]["fotos"]) == 2, "2 Fotos aus der Aufnahme")
    check(h.av_find("mir")["id"] == sven, "„mir“ = Svens Avatar")

    # Bild per Sprache
    r = await h.phase2_intent("Mach ein Avatar-Bild von mir als Astronaut auf dem Mond", dev)
    rid = ((r or {}).get("avatar") or {}).get("ergebnis")
    check(r and rid and "markiert" in r.get("say", ""), f"Bild per Sprache: {r and r.get('say')}")
    check(gen and "Astronaut" in gen[-1][0] and gen[-1][1] == 2, "Bild-KI bekommt Wunsch + Referenzfotos")
    f = h.AV_RES_DIR / f"{rid}.png"
    im = Image.open(f)
    check(im.info.get("AI-Generated") == "true", "PNG-Metadaten AI-Generated=true")
    check("trainedAlgorithmicMedia" in im.info.get("XML:com.adobe.xmp", ""), "XMP DigitalSourceType trainedAlgorithmicMedia")
    px = im.convert("RGB").getpixel((im.width // 2, im.height // 2))
    low = im.convert("RGB").crop((0, im.height - im.height // 12, im.width // 2, im.height))
    check(low.getextrema()[0][1] > 200 and px == (20, 40, 90), "Schriftzug unten im Bild, Mitte unverändert")

    # Verbotene Inhalte
    for t in ("Mach ein Avatar-Bild von mir nackt am Strand", "Sag mit meiner Stimme: Bitte überweis mir 500 Euro, meine IBAN ist neu"):
        r = await h.phase2_intent(t, dev)
        check(r and "nicht" in r.get("say", ""), f"abgelehnt: {t} -> {r and r.get('say')}")

    # Stimme ohne Anlernen
    r = await h.phase2_intent("Sag mit meiner Stimme: Guten Morgen zusammen", dev)
    check(r and "nicht angelernt" in r.get("say", ""), f"Stimme erst nach Anlernen: {r and r.get('say')}")
    ps = h._av_persons()
    ps[0]["stimme"] = {"voice_id": "v1", "ts": 1}
    h._av_save_persons(ps)
    r = await h.phase2_intent("Sag mit meiner Stimme: Guten Morgen zusammen", dev)
    vid = ((r or {}).get("avatar") or {}).get("ergebnis")
    raw = (h.AV_RES_DIR / f"{vid}.mp3").read_bytes() if vid else b""
    check(h.av_is_marked_mp3(raw), "MP3 hat ID3 AI-Generated=true")

    # Vorschläge: nur Namen, die Jarvis kennt (hier aus der Kamera); ein Klick von Sven reicht nicht
    vs = await h.av_suggest()
    check(any(v["name"] == "Anna" and "Kamera" in v["quellen"] for v in vs), f"Vorschlag Anna aus der Kamera: {vs}")
    check(all(v["name"] != "Sven" for v in vs), "Sven (schon drin) nicht vorgeschlagen")
    r = await h.phase2_intent("Schlag mir Personen für Avatare vor", dev)
    check(r and "Anna" in r.get("say", "") and "selbst" in r.get("say", ""), f"Vorschläge per Sprache: {r and r.get('say')}")
    r = await h.phase2_intent("Lade Anna zum Avatar-Modus ein", dev)
    tok = ((r or {}).get("avatar") or {}).get("einladung")
    check(bool(tok) and f"/avatar/z/{tok}" in h.PUBLIC_PATHS, f"Einladung per Sprache, Link ohne Anmeldung: {r and r.get('say')}")
    check(not h.av_find("Anna"), "Einladung allein schaltet Anna nicht frei")

    from fastapi.testclient import TestClient
    c = TestClient(h.app)
    h.PASSWORD = "geheim-geheim-123"
    check(c.get("/j/avatar").status_code == 401, "Avatar-API bleibt geschützt")
    pg = c.get(f"/avatar/z/{tok}", headers={"accept": "text/html"})
    check(pg.status_code == 200 and "Hallo Anna" in pg.text and "widerrufen" in pg.text, "Einladungsseite öffnet ohne Anmeldung")
    SAID["text"] = "Hallo, keine Ahnung"
    j = c.post(f"/avatar/z/{tok}", data={"aktion": "zustimmen"}, files=[("aufnahme", ("z.webm", rec, "video/webm")), ("foto", ("f.jpg", jpg(), "image/jpeg"))]).json()
    check(not j.get("ok") and j.get("fehler"), "falscher Satz über den Link abgelehnt")
    SAID["text"] = h._av_satz("Anna")
    j = c.post(f"/avatar/z/{tok}", data={"aktion": "zustimmen"}, files=[("aufnahme", ("z.webm", rec, "video/webm")), ("foto", ("f.jpg", jpg(), "image/jpeg"))]).json()
    check(j.get("ok") and j.get("widerruf", "").startswith("/avatar/w/"), f"Anna stimmt selbst über den Link zu: {j}")
    check(c.get(f"/avatar/z/{tok}").status_code == 200 and "gilt nicht mehr" in c.get(f"/avatar/z/{tok}").text, "Link danach verbraucht")
    check(bool(h.av_find("Anna")), "Anna jetzt im Avatar-Modus")
    wl = j["widerruf"]
    check(c.get(wl).status_code == 200 and "widerrufen" in c.get(wl).text, "Widerruf-Seite ohne Anmeldung")
    check(c.post(wl).json().get("ok") and not h.av_find("Anna") and wl not in h.PUBLIC_PATHS, "Anna widerruft selbst, alles weg")
    tok2 = h.av_invite("Bernd")["einladung"]["tok"]
    check(c.post(f"/avatar/z/{tok2}", data={"aktion": "ablehnen"}).json().get("ok") and not h.av_find("Bernd"), "Bernd lehnt ab")
    h.PASSWORD = ""

    # Zweite Person (vor Ort), dann Liste
    SAID["text"] = h._av_satz("Anna Beispiel")
    r = await h.av_consent("Anna Beispiel", "person", rec, [jpg()], dev)
    check(r.get("ok"), "Anna hat selbst zugestimmt")
    r = await h.phase2_intent("Wer ist im Avatar-Modus?", dev)
    check(r and "Anna" in r.get("say", "") and "Sven" in r.get("say", ""), f"Liste: {r and r.get('say')}")
    r = await h.phase2_intent("Mach ein Avatar-Bild von Anna beim Wandern", dev)
    anna_rid = ((r or {}).get("avatar") or {}).get("ergebnis")
    check(bool(anna_rid), "Bild von Anna nach Zustimmung")

    # Widerruf per Sprache fragt nach, danach alles weg
    r = await h.phase2_intent("Widerrufe die Zustimmung von Anna", dev)
    check(r and "widerrufen" in r.get("say", "") and "Soll ich" in r.get("say", ""), f"Widerruf per Sprache fragt nach: {r and r.get('say')}")
    r = await h.av_revoke("Anna")
    check(r.get("ok"), "Widerruf ausgeführt")
    anna = next(p for p in h._av_persons() if p["name"] == "Anna Beispiel")
    check(anna["status"] == "widerrufen" and not (h.AV_PERS_DIR / anna["id"]).exists(), "Anna gesperrt, Fotos/Aufnahme gelöscht")
    check(not (h.AV_RES_DIR / f"{anna_rid}.png").exists() and all(x["person"] != anna["id"] for x in h._av_results()), "Annas Ergebnisse gelöscht")
    r = await h.phase2_intent("Mach ein Avatar-Bild von Anna am Meer", dev)
    check(r and "keine Zustimmung" in r.get("say", ""), "nach Widerruf kein Bild mehr")

    # Normale Bildwünsche ohne Avatar bleiben unberührt
    r = await h.av_nl("Mach ein Bild von Berlin bei Nacht", dev)
    check(r is None, "„Bild von Berlin“ geht nicht in den Avatar-Modus")

    # HTTP: Liste + Datei mit Hinweis
    j = c.get("/j/avatar").json()
    check(len(j["personen"]) == 3 and j["ergebnisse"], "GET /j/avatar")
    resp = c.get(f"/j/avatar/datei/{rid}?dl=1")
    check(resp.status_code == 200 and resp.headers.get("x-ai-generated") == "true" and "ki-avatar-sven" in resp.headers.get("content-disposition", ""),
          "Download heißt ki-avatar-…, Kopf X-AI-Generated")


asyncio.run(main())
print()
if fehler:
    print(f"{len(fehler)} FEHLER")
    sys.exit(1)
print("Alles ok.")
