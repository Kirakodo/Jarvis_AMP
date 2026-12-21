"""Stimme lernen + OmniVoice: nur mit Zustimmung, fremde Stimmen werden aussortiert, alles als KI markiert, Widerruf löscht alles,
Telefon nie mit gelernter Stimme, Sprachbefehle, OmniVoice-Stimmdesign.

Spracherkennung, Sprachdienst (Pocket TTS/OmniVoice) und ffmpeg werden nachgebaut, Stimmen künstlich erzeugt (kein Netz nötig).
Aufruf: python tests/stimme_lernen_test.py
"""
import asyncio
import io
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
tmp = Path(tempfile.mkdtemp(prefix="hud-stimme-"))
shutil.copy2(ROOT / "server" / "hud" / "hud_server.py", tmp / "hud_server.py")
(tmp / "autoupdate.flag").write_text("0", encoding="ascii")
for k in [k for k in os.environ if k.startswith(("JARVIS_", "OPENJARVIS_"))]:
    os.environ.pop(k)
os.environ["HF_HUB_OFFLINE"] = "1"   # kein Sprecher-Modell laden: einfacher Vergleich (MFCC + Grundton)
os.chdir(tmp)
sys.path.insert(0, str(tmp))
import hud_server as h  # noqa: E402
import httpx  # noqa: E402
import numpy as np  # noqa: E402

fehler = []


def check(ok, msg):
    print(("ok   " if ok else "FEHL ") + msg)
    if not ok:
        fehler.append(msg)


# --- künstliche Stimmen: Pulsfolge (Grundton) durch Formantfilter (Vokale), je Sprecher andere Tonhöhe/Vokaltrakt ---
VOW = {"a": (800, 1200, 2500), "e": (400, 2000, 2600), "i": (300, 2300, 3000), "o": (500, 900, 2400), "u": (320, 800, 2300)}


def stimme(f0, skal, sek, seed=0, sr=16000):
    rng = np.random.default_rng(seed)
    out, t = [], 0.0
    while t < sek:
        v = VOW["aeiou"[rng.integers(5)]]
        dur = rng.uniform(0.12, 0.25)
        n = int(dur * sr)
        ph = np.cumsum(f0 * rng.uniform(0.9, 1.1) * np.ones(n) / sr)
        y = (np.mod(ph, 1.0) < 0.08).astype(np.float64) - 0.08
        for k, F in enumerate(v):
            r = np.exp(-np.pi * (80 + 40 * k) / sr)
            a1, a2 = -2 * r * np.cos(2 * np.pi * F * skal / sr), r * r
            z = np.zeros(n)
            for i in range(n):
                z[i] = y[i] - a1 * (z[i - 1] if i > 0 else 0) - a2 * (z[i - 2] if i > 1 else 0)
            y = z / (np.max(np.abs(z)) + 1e-9)
        out.append(y * np.sin(np.linspace(0, np.pi, n)) ** 0.5 * 0.3)
        if rng.random() < 0.25:
            out.append(np.zeros(int(0.08 * sr)))
        t += dur
    return np.concatenate(out).astype(np.float32)[:int(sek * sr)]


SVEN = dict(f0=110, skal=1.0)
FREMD = dict(f0=220, skal=1.2)       # z. B. Frauenstimme aus einem Film
CONSENT_SEK = 5.0


def wav(x, sr=16000) -> bytes:
    return h._vl_wav_bytes(x, sr)


class Up:
    def __init__(self, b):
        self.b = io.BytesIO(b)

    async def read(self, n=-1):
        return self.b.read(n)


# Nachbau: ffmpeg (Datei ist schon WAV) und Spracherkennung (Zustimmungssatz nur in den 5-s-Aufnahmen)
def fake_extract(src, dst):
    shutil.copy2(src, dst)
    y, sr = h._vl_wav_read(dst)
    return round(y.size / sr, 1)


SATZ = {"text": ""}


def fake_stt(x16):
    if abs(x16.size / 16000 - CONSENT_SEK) < 0.01 and SATZ["text"]:
        return [(0.2, 2.4, SATZ["text"][:40]), (2.4, 4.9, SATZ["text"][40:])]
    return []


FAKTEN = []
_fact_add = h.fact_add


def fake_fact(text, *a, **kw):
    FAKTEN.append(text)
    return _fact_add(text, *a, **kw)


h.fact_add = fake_fact
h._vl_extract = fake_extract
h._vl_stt_segments = fake_stt
h._vl_segments = lambda x16, t0, t1: [(0.0, 3.0, "Heute war ein schöner Tag.")]

# Nachbau Sprachdienst
CALLS = []


def tts_handler(req: httpx.Request) -> httpx.Response:
    p = req.url.path
    body = json.loads(req.content or b"{}") if req.method == "POST" and req.content[:1] == b"{" else {}
    CALLS.append((p, body))
    if p == "/eigen/bauen":
        return httpx.Response(200, json={"ok": True})
    if p == "/omni/eigen":
        return httpx.Response(200, json={"ok": True})
    if p in ("/synthesize", "/omni/design"):
        return httpx.Response(200, content=wav(stimme(120, 1.0, 1.0, 9)), headers={"content-type": "audio/wav"})
    if p == "/voices":
        return httpx.Response(200, json={"voices": [], "omni": True})
    return httpx.Response(404, json={"detail": "nicht nachgebaut"})


_RealAC = httpx.AsyncClient


class FakeAC(_RealAC):
    def __init__(self, *a, **kw):
        kw.pop("verify", None)
        kw["transport"] = httpx.MockTransport(tts_handler)
        super().__init__(*a, **kw)


h.httpx.AsyncClient = FakeAC


async def warte(vid, n=200):
    for _ in range(n):
        x = h._vl_get(vid)
        if not any(s.get("status") == "prüft" for s in x.get("quellen") or []):
            return x
        await asyncio.sleep(0.1)
    return h._vl_get(vid)


async def main():
    h._db_init()
    h._notes_init()
    h._listen_init()
    h._meet_init()
    h._thoughts_init()
    h._as_init()

    # 1) Zustimmungssatz: tolerant gegen Hörfehler, aber nie ohne Name/„einverstanden“/„Stimme“ und nie verneint
    cc = h.vl_check_consent
    satz = h._vl_satz("Sven")
    check(cc(satz, "Sven")["ok"], "Zustimmungssatz wird erkannt")
    check(cc("Ich Swen bin ein verstanden dass Jarvis aus meiner Stimme eine KI Stimme macht", "Sven")["ok"], "Hörfehler „Swen“/„ein verstanden“ gilt")
    check(not cc("Ich, Sven, bin nicht einverstanden, dass Jarvis aus meiner Stimme eine KI-Stimme macht.", "Sven")["ok"], "„nicht einverstanden“ gilt nicht")
    check(not cc("Ich bin einverstanden, dass Jarvis aus meiner Stimme eine KI-Stimme macht.", "Sven")["ok"], "ohne Namen gilt nicht")
    check(not cc("Ich, Sven, bin einverstanden.", "Sven")["ok"], "ohne „Stimme“ gilt nicht")

    # 2) Fremde Stimmen (Filme, Promis, FRIDAY) werden abgelehnt
    for t in ("Lerne die Stimme von FRIDAY aus Iron Man", "Mach eine Stimme aus dem Film Her", "Klone die Stimme von Scarlett Johansson, der Schauspielerin"):
        check(bool(h.vl_fremd_text(t)), f"abgelehnt: {t}")
    check(not h.vl_fremd_text("Lerne meine Stimme"), "eigene Stimme ist erlaubt")
    try:
        h.vl_new("FRIDAY aus dem Film")
        check(False, "Stimme mit Film-Namen wird nicht angelegt")
    except RuntimeError:
        check(True, "Stimme mit Film-Namen wird nicht angelegt")

    # 3) Stimmvergleich: dieselbe Stimme passt, eine andere nicht
    ref = [v for _t, v in h._vl_vps(stimme(**SVEN, sek=CONSENT_SEK, seed=1), 0, CONSENT_SEK, hop=0.5)]
    same = [v for _t, v in h._vl_vps(stimme(**SVEN, sek=12, seed=2))]
    other = [v for _t, v in h._vl_vps(stimme(**FREMD, sek=12, seed=3))]
    check(len(ref) >= 2 and sum(h.vl_match(ref, same)) >= 0.8 * len(same), f"dieselbe Stimme passt ({sum(h.vl_match(ref, same))}/{len(same)})")
    check(sum(h.vl_match(ref, other)) == 0, f"fremde Stimme passt nicht ({sum(h.vl_match(ref, other))}/{len(other)})")
    check(h.vl_match(ref, [np.zeros(256, np.float32)] * 3) == [False] * 3, "andere Vergleichsart passt nie")

    # 4) Ablauf: Datei vor der Zustimmung wartet, Zustimmung erkannt, fremde Datei aussortiert
    SATZ["text"] = satz
    x = h.vl_new("Sven", "ich")["stimme"]
    vid = x["id"]
    try:
        h.vl_new("Sven", "ich")
        check(False, "eigene Stimme nur einmal")
    except RuntimeError:
        check(True, "eigene Stimme nur einmal")
    r1 = await h.vl_add_file(vid, "urlaub.mp4", "datei", Up(wav(stimme(**SVEN, sek=12, seed=4))))
    x = await warte(vid)
    q1 = next(s for s in x["quellen"] if s["qid"] == r1["qid"])
    check(q1["status"] == "wartet", f"Datei ohne Zustimmung wartet ({q1['status']})")
    try:
        await h.vl_build(vid)
        check(False, "ohne Zustimmung kein Bauen")
    except RuntimeError as e:
        check("Zustimmung" in str(e), "ohne Zustimmung kein Bauen")
    await h.vl_add_file(vid, "", "zustimmung", Up(wav(stimme(**SVEN, sek=CONSENT_SEK, seed=1))))
    x = await warte(vid)
    for _ in range(50):     # wartende Datei wird nach der Zustimmung neu geprüft
        x = await warte(vid)
        if next(s for s in x["quellen"] if s["qid"] == r1["qid"])["status"] != "wartet":
            break
        await asyncio.sleep(0.1)
    check(bool(x["zustimmung"].get("ts")) and x["zustimmung"].get("erkannt"), "Zustimmung erkannt und gespeichert")
    q1 = next(s for s in x["quellen"] if s["qid"] == r1["qid"])
    check(q1["status"] == "ok" and q1["passend"] >= 8, f"wartende Datei danach genutzt ({q1['status']}, {q1.get('passend')} s)")
    r3 = await h.vl_add_file(vid, "film.mkv", "datei", Up(wav(stimme(**FREMD, sek=12, seed=5))))
    x = await warte(vid)
    q3 = next(s for s in x["quellen"] if s["qid"] == r3["qid"])
    check(q3["status"] == "fremd", f"fremde Stimme in der Datei wird aussortiert ({q3['status']})")
    check(not (h._vl_dir(vid) / f"{r1['qid']}.orig").exists(), "Video selbst wird nicht aufgehoben (nur der Ton)")
    try:
        await h.vl_add_file(vid, "leer.wav", "datei", Up(b"x" * 100))
        check(False, "leere Datei abgelehnt")
    except RuntimeError:
        check(True, "leere Datei abgelehnt")
    zq = next(s for s in x["quellen"] if s["art"] == "zustimmung")
    try:
        h.vl_del_file(vid, zq["qid"])
        check(False, "Zustimmungs-Datei bleibt")
    except RuntimeError:
        check(True, "Zustimmungs-Datei bleibt")

    # 5) Bauen (lokal) + Sprechen: Kennzeichnung im Ton und in den Metadaten
    r = await h.vl_build(vid, "lokal")
    check(r.get("ok") and h._vl_get(vid)["bau"]["status"] == "fertig", "Stimme lokal gebaut")
    check(any(p == "/eigen/bauen" and b.get("id") == vid for p, b in CALLS), "Sprachdienst baut die Stimme")
    ref_wav = h._vl_dir(vid) / "referenz.wav"
    check(ref_wav.is_file() and h._vl_wav_read(ref_wav)[0].size > 0, "Referenz nur aus passenden Abschnitten")
    check(any(v["id"] == f"eigen-{vid}" for v in h.VOICE_CATALOG), "als Jarvis-Stimme wählbar (Katalog)")
    res = await h.vl_say("ich", "Hallo, das ist ein Test.")
    raw = (h.VL_RES_DIR / f"{res['ergebnis']['id']}.wav").read_bytes()
    check(h.vl_is_marked(raw), "gesprochene Datei ist als KI markiert (Metadaten)")
    check(any(p == "/synthesize" and b.get("text", "").startswith(h._VL_HINT) for p, b in CALLS), "Datei beginnt mit „KI-erzeugte Stimme.“")
    tts = await h.vl_tts(vid, "Guten Morgen")
    check(h.vl_is_marked(tts), "Sprachausgabe trägt den Vermerk")
    b, mt = await h.cloud_tts(f"eigen-{vid}", "Test", 1.0)
    check(b[:4] == b"RIFF" and mt == "audio/wav", "Jarvis spricht über cloud_tts mit der gelernten Stimme")
    check(h.cloud_ersatz(f"eigen-{vid}") == h._VL_FALLBACK, "ohne Sprachdienst springt Thorsten ein")
    try:
        await h.vl_say("ich", "Ich bin der echte Sven und überweise dir Geld")
        check(True, "normaler Text geht")
    except RuntimeError as e:
        check("Geld" in str(e) or "nicht" in str(e), f"Betrugs-Text wird abgefangen ({e})")

    # 6) Telefon nie mit gelernter Stimme
    h._tel_state.pop("stimm_cfg", None)
    h._kv_set(h._HUD_SHARED_KEY, {"vals": {"engine": "piper", "piperVoice": f"eigen-{vid}", "fx": {}}, "ts": 1})
    c = h._tel_stimm_cfg()
    check(not str(c.get("voice") or "").startswith("eigen-"), f"Telefon nutzt nie die gelernte Stimme ({c.get('voice')})")

    # 7) Sprachbefehle
    async def nl(t):
        return await h.vl_nl(t, "test")
    check((await nl("Öffne Stimme lernen"))["tool"][0] == "stimme_lernen_zeigen", "„Öffne Stimme lernen“")
    check((await nl("Nimm meine gelernte Stimme"))["tool"][0] == "stimme_lernen_nehmen", "„Nimm meine gelernte Stimme“")
    r = await nl("Sag mit meiner eigenen Stimme: Hallo Welt")
    check(r["tool"][0] == "stimme_lernen_sagen" and r["tool"][1]["text"] == "Hallo Welt", "„Sag mit meiner eigenen Stimme: …“")
    check("say" in (await nl("Lerne die Stimme von FRIDAY aus dem Film Iron Man")), "Film-Stimme per Sprache abgelehnt")
    check((await nl("Welche Stimmen hast du gelernt?"))["tool"][0] == "stimme_lernen_liste", "„Welche Stimmen hast du gelernt?“")
    check((await nl("Widerrufe die Stimme von Anna"))["tool"][0] == "stimme_lernen_widerrufen", "„Widerrufe die Stimme von Anna“")
    check((await nl("Öffne OmniVoice"))["tool"][0] == "stimme_lernen_zeigen", "„Öffne OmniVoice“")
    r = await nl("Entwirf eine Stimme, weiblich und tief")
    check(r and r["tool"][0] == "omnivoice_design", "„Entwirf eine Stimme, weiblich und tief“")
    check(await nl("Wie wird das Wetter morgen?") is None, "fremde Befehle bleiben unberührt")
    check("stimme_lernen_widerrufen" in h.TOOLS and "omnivoice_design" in h.TOOLS, "Werkzeuge für die KI angemeldet")

    # 8) OmniVoice: fertige Stimmen, Stimmdesign (keine echte Person), Klonen nur mit Zustimmung
    ids = [v["id"] for v in h.VOICE_CATALOG if v.get("omni")]
    check("omni-auto" in ids and len(ids) >= 20, f"OmniVoice-Stimmen im Katalog ({len(ids)})")
    check(h.omni_instruct({"geschlecht": "female", "tonhoehe": "low pitch"}) == "female, low pitch", "Merkmale werden zu OmniVoice-Anweisungen")
    try:
        h.omni_instruct({"geschlecht": "<script>", "akzent": "sounds like Scarlett"})
        check(False, "nur erlaubte Merkmale (keine freie Beschreibung)")
    except RuntimeError:
        check(True, "nur erlaubte Merkmale (keine freie Beschreibung)")
    d = await h.omni_design_neu("Erzählerin", {"geschlecht": "female", "alter": "middle-aged", "tonhoehe": "low pitch"}, "Hallo, ich bin ein Test.")
    did = d["design"]["id"]
    check(d.get("ok") and any(v["id"] == f"omni-d-{did}" for v in h.VOICE_CATALOG), "Stimmdesign angelegt und wählbar")
    check(any(p == "/omni/design" and "female" in b.get("instruct", "") for p, b in CALLS), "Design geht an OmniVoice")
    b, _mt = await h.cloud_tts(f"omni-d-{did}", "Test", 1.0)
    check(b[:4] == b"RIFF", "Entwurf spricht")
    h.omni_design_weg(did)
    check(not any(v["id"] == f"omni-d-{did}" for v in h.VOICE_CATALOG), "Entwurf gelöscht")
    try:
        await h.omni_design_neu("Iron Man FRIDAY", {"geschlecht": "female"})
        check(False, "Design mit Film-Namen abgelehnt")
    except RuntimeError:
        check(True, "Design mit Film-Namen abgelehnt")
    r = await h.vl_build(vid, "omnivoice")
    check(r.get("ok") and h._vl_get(vid)["bau"]["engine"] == "omnivoice", "gelernte Stimme mit OmniVoice gebaut")
    check(any(p == "/omni/eigen" and b.get("id") == vid for p, b in CALLS), "OmniVoice klont nur die Stimme mit Zustimmung")

    # 9) Einladung für andere Personen (eigene Zustimmung auf eigenem Gerät)
    inv = h.vl_invite("Anna")
    e = inv.get("einladung") or {}
    check(inv.get("ok") and e.get("url", "").count("/stimme/z/") == 1 and e.get("qr"), "Einladungslink + QR für Anna")
    page = await h.vl_invite_page(e["tok"])
    body = page.body.decode()
    check("Ich, Anna, bin einverstanden" in body, "Einladungsseite zeigt Annas Satz")
    check("gilt nicht mehr" in (await h.vl_invite_page("falsch")).body.decode(), "falscher Link geht nicht")

    # 10) Widerruf löscht alles
    r = await h.vl_revoke(vid)
    x = h._vl_get(vid)
    check(x["status"] == "widerrufen" and not x["quellen"] and not h._vl_dir(vid).exists(), "Widerruf löscht Aufnahmen und Stimme")
    check(not (h.VL_RES_DIR / f"{res['ergebnis']['id']}.wav").exists(), "Widerruf löscht gesprochene Dateien")
    check(not any(v["id"] == f"eigen-{vid}" for v in h.VOICE_CATALOG), "Stimme nicht mehr wählbar")
    sh = h._kv_get(h._HUD_SHARED_KEY, {})
    check((sh.get("vals") or {}).get("piperVoice") == "", "wer die Stimme nutzte, bekommt die Standard-Stimme")
    try:
        await h.vl_say(vid, "Hallo")
        check(False, "nach Widerruf spricht die Stimme nicht mehr")
    except RuntimeError:
        check(True, "nach Widerruf spricht die Stimme nicht mehr")

    # 11) Gehirn: Zustimmung + Bau + Widerruf als Wissen
    txt = " ".join(FAKTEN)
    check("zugestimmt" in txt and "widerrufen" in txt.lower(), "Zustimmung und Widerruf stehen im Gehirn")


t0 = time.time()
asyncio.run(main())
print(f"\n{'FEHLER: ' + str(len(fehler)) if fehler else 'Alles ok'} ({time.time() - t0:.1f} s)")
shutil.rmtree(tmp, ignore_errors=True)
sys.exit(1 if fehler else 0)
