"""Sprachausgabe: Aussprache-Regeln (Versionen, Datum, Zahlen …), zentrale Stimme für alle Geräte und das Telefon.

Piper wird nachgebaut (kein Netz). Aufruf: python tests/sprache_test.py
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
tmp = Path(tempfile.mkdtemp(prefix="hud-sprache-"))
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


FAELLE = [
    ("Version 2.19 ist da.", "Version zwei Punkt neunzehn ist da."),
    ("Jarvis 2.19.3 läuft.", "Jarvis zwei Punkt neunzehn Punkt drei läuft."),
    ("Update auf v1.4 bitte.", "Update auf Version eins Punkt vier bitte."),
    ("Am 21.12. um 18:30 Uhr.", "Am einundzwanzigsten Dezember um achtzehn Uhr dreißig."),
    ("Seit dem 1.3.2026 läuft es.", "Seit dem ersten März zweitausendsechsundzwanzig läuft es."),
    ("Es sind 3,5 °C und 85 % Luftfeuchte.", "Es sind drei Komma fünf Grad und fünfundachtzig Prozent Luftfeuchte."),
    ("PR #402 hat 1.000 Zeilen, z. B. 12 GB.", "PR Nummer vierhundertzwei hat eintausend Zeilen, zum Beispiel zwölf Gigabyte."),
    ("Der 3. Versuch kostet 12 €.", "Der dritte Versuch kostet zwölf Euro."),
    ("Temperatur -5 °C, Puls 72 bpm.", "Temperatur minus fünf Grad, Puls zweiundsiebzig Schläge pro Minute."),
    ("Seite 3-5 (siehe oben).", "Seite drei bis fünf, siehe oben."),
    ("Es kostet 1.299,99 €.", "Es kostet eintausendzweihundertneunundneunzig Komma neunundneunzig Euro."),
    ("Es ist 1:15 Uhr, 1 Grad.", "Es ist ein Uhr fünfzehn, ein Grad."),
    ("Das war 1998.", "Das war neunzehnhundertachtundneunzig."),
]


def piper(req: httpx.Request) -> httpx.Response:
    return httpx.Response(200, content=json.loads(req.content)["text"].encode(), headers={"content-type": "audio/wav"})


_Orig = httpx.AsyncClient


class Mock(_Orig):
    def __init__(self, *a, **kw):
        kw["transport"] = httpx.MockTransport(piper)
        super().__init__(*a, **kw)


class Req:
    def __init__(self, body):
        self._b, self.method, self.headers = json.dumps(body).encode(), "POST", {"content-type": "application/json", "x-jarvis-device": "pc"}

    async def body(self):
        return self._b

    async def json(self):
        return json.loads(self._b)


async def main():
    h._db_init()
    for ein, aus in FAELLE:
        n = h.sprech_norm(ein)
        check(n == aus, f"„{ein}“ -> „{n}“")
    check(h.zahl_wort(2026) == "zweitausendsechsundzwanzig" and h.zahl_wort(1_000_001) == "eine Million eins", "Zahlwörter")
    check(h.sprech_norm("Good evening, version 2.19.", "en") == "Good evening, version 2 point 19.", "Englisch: nur Versionen")

    # /tts/synthesize schreibt den Text um, bevor die Stimme spricht (alle Stimmen, Geräte, HA)
    h.httpx.AsyncClient = Mock
    r = await h.tts_proxy("synthesize", Req({"text": "Jarvis 2.19 am 21.12.", "voice": "de_DE-thorsten-high"}))
    check(r.body.decode() == "Jarvis zwei Punkt neunzehn am einundzwanzigsten Dezember", f"Sprachdienst bekommt sprechbaren Text: {r.body.decode()}")
    r = await h.tts_proxy("synthesize", Req({"text": "Version 2.19", "voice": "en_GB-alan-medium"}))
    check(r.body.decode() == "Version 2 point 19", "Englische Stimme: englische Regeln")
    r = await h.tts_proxy("synthesize", Req({"text": "2.19", "norm": False}))
    check(r.body.decode() == "2.19", "norm=false lässt den Text unverändert")

    # Zentrale Stimme: gilt für alle Geräte und das Telefon
    r = await h.hud_shared_put(Req({"vals": {"engine": "piper", "piperVoice": "irisch-warm", "preset": "irisch", "piperSpeaker": "",
                                             "fx": {"tempo": 1.0, "pitch": 1.0, "expr": 0.6, "pause": 0.18, "metal": 0.0, "bogus": 1},
                                             "piperVoice2": "x"}}))
    v = json.loads((await h.hud_shared_get()).body)["vals"]
    check(v.get("piperVoice") == "irisch-warm" and v.get("preset") == "irisch" and v.get("engine") == "piper", "Stimme zentral gespeichert")
    check("bogus" not in v.get("fx", {}) and "piperVoice2" not in v, "Nur bekannte Stimm-Werte")
    await h.hud_shared_put(Req({"vals": {"piperVoice": "boese/../stimme"}}))
    check(json.loads((await h.hud_shared_get()).body)["vals"]["piperVoice"] == "irisch-warm", "Unbekannte Stimme abgelehnt")
    (Path("data") / "devices").mkdir(parents=True, exist_ok=True)
    (Path("data") / "devices" / "handy.json").write_text(json.dumps({"settings": {"engine": "piper", "piperVoice": "de_DE-karlsson-low",
                                                                                     "fx": {"tempo": 1.2}}}), encoding="utf-8")
    h.DATA_DIR = Path("data")
    h._tel_state.pop("stimm_cfg", None)
    c = h._tel_stimm_cfg()
    check(c["voice"] == "irisch-warm", f"Telefon nimmt die zentrale Stimme: {c['voice']}")

    # 21.12. Sven: Standard bleibt lokal -> keine Microsoft-Stimmen im Katalog
    cat = json.loads((await h.voice_catalog()).body)["voices"]
    check(not any(v["id"].startswith("ms-") for v in cat), "Keine Online-Stimmen außer „Irisch, warm“")
    h._hud_cat["pc"] = [{"k": "preset", "n": "Stimme: Voreinstellung", "t": "sel", "v": "jarvis", "o": [["jarvis", "Jarvis"], ["natuerlich", "Natürlich"]]}]
    r = await h._t_einstellung({"name": "Stimme", "wert": "natürlicher, wie ein Mensch"}, {"dev": "pc"})
    check((r.get("_client") or {}).get("set") == [{"k": "preset", "v": "natuerlich"}], "Sprache: „natürliche Stimme“ -> Natürlich")

    html = (ROOT / "server" / "hud" / "index.html").read_text(encoding="utf-8")
    check('"engine", "piperVoice", "piperSpeaker", "preset", "fx"]' in html and "function voiceShare()" in html, "HUD teilt die Stimme mit allen Geräten")
    check("Gilt auf allen Geräten und beim Telefonieren." in html, "Hinweis im Stimmen-Fenster")
    check('natuerlich: { name: "Natürlich",     voice: "pocket-juergen", tempo: 0.95' in html and 'settings.preset = "natuerlich";' in html, "Standard-Stimme „Natürlich“ (lokal, ohne Effekte)")
    check("settings._voiceMigr = true" in html and "!(migr && VOICE_KEYS.includes(k))" in html, "Alte Standard-Stimme wird einmal umgestellt und verteilt")
    check("noise_w_scale: 1.0" in html, "Freierer Rhythmus (noise_w 1.0)")
    check(h.TEL_FX_JARVIS["metal"] == 0.0, "Telefon ohne Metall-Klang als Standard")
    check("(?<=\\d)\\.\\s(?=\\d|\\p{Ll})" in html, "HUD teilt Sätze nicht in Datum/Version")

    # Natürliche lokale Stimmen (Pocket TTS): im Katalog, zentral teilbar, am Telefon erlaubt, Umstellung einmalig
    ids = {v["id"] for v in cat}
    check({"pocket-charles", "pocket-george", "pocket-stuart_bell", "pocket-juergen"} <= ids, "Pocket-Stimmen im Katalog")
    check(h.POCKET_STANDARD in ids, "Standard-Pocket-Stimme im Katalog")
    await h.hud_shared_put(Req({"vals": {"piperVoice": "pocket-charles"}}))
    check(json.loads((await h.hud_shared_get()).body)["vals"]["piperVoice"] == "pocket-charles", "Pocket-Stimme zentral gespeichert")
    h._tel_state.pop("stimm_cfg", None)
    check(h._tel_stimm_cfg()["voice"] == "pocket-charles", "Telefon nimmt die Pocket-Stimme")
    check("settings.voiceNat2" in html and "v.pocket && v.installed" in html, "HUD stellt einmal auf Pocket um + Hinweis")
    tts = (ROOT / "server" / "tts" / "tts_server.py").read_text(encoding="utf-8")
    check('vname.startswith("pocket-")' in tts and "vname = DEFAULT_VOICE" in tts, "Sprachdienst: Pocket mit Piper als Ersatz")
    inst = (ROOT / "server" / "install.sh").read_text(encoding="utf-8")
    check("pocket-tts" in inst and "download.pytorch.org/whl/cpu" in inst, "install.sh lädt Pocket TTS (CPU)")


asyncio.run(main())
print("\n" + ("ALLES OK" if not fehler else f"{len(fehler)} FEHLER"))
sys.exit(1 if fehler else 0)
