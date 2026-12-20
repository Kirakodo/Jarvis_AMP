"""Audio am PC/Handy/Echo Spot: Ziele, Werkzeuge (audio_*), feste Sprachbefehle, Gerätesuche nach Namen, Fenster + Knöpfe im HUD,
Windows-Helfer und App-Schnittstelle (api 19). Das Gerät selbst wird nachgebaut (pc_call), echter Ton wird nicht geprüft.
Aufruf: python tests/audio_test.py
"""
import asyncio
import os
import re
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
tmp = Path(tempfile.mkdtemp(prefix="hud-audio-"))
shutil.copy2(ROOT / "server" / "hud" / "hud_server.py", tmp / "hud_server.py")
(tmp / "autoupdate.flag").write_text("0", encoding="ascii")
for k in [k for k in os.environ if k.startswith(("JARVIS_", "OPENJARVIS_"))]:
    os.environ.pop(k)
os.environ["HF_HUB_OFFLINE"] = "1"
os.chdir(tmp)
sys.path.insert(0, str(tmp))

import hud_server as h  # noqa: E402

FAIL = []


def check(ok, msg):
    print(("ok   " if ok else "FAIL ") + msg)
    if not ok:
        FAIL.append(msg)


# --- nachgebaute Geräte: ein Windows-PC und ein Echo Spot mit der Jarvis-App ---
PC = {"ausgabe": [{"id": "{0.0.0}.{lsp}", "name": "Lautsprecher (Realtek(R) Audio)", "standard": True, "standard_komm": True, "lautstaerke": 40, "stumm": False, "kanaele": 2, "balance": 0},
                  {"id": "{0.0.0}.{kh}", "name": "Kopfhörer (WH-1000XM4 Stereo)", "standard": False, "standard_komm": False, "lautstaerke": 60, "stumm": False, "kanaele": 2, "balance": 0},
                  {"id": "{0.0.0}.{mon}", "name": "DELL U2720Q (NVIDIA High Definition Audio)", "standard": False, "standard_komm": False, "lautstaerke": 100, "stumm": False, "kanaele": 2, "balance": 0}],
      "eingabe": [{"id": "{0.0.1}.{mic}", "name": "Mikrofonarray (Realtek(R) Audio)", "standard": True, "standard_komm": True, "lautstaerke": 70, "stumm": False, "kanaele": 2, "balance": 0},
                  {"id": "{0.0.1}.{cam}", "name": "Mikrofon (C920 HD Pro Webcam)", "standard": False, "standard_komm": False, "lautstaerke": 80, "stumm": False, "kanaele": 1, "balance": 0}],
      "apps": [{"pid": 4242, "name": "Spotify", "lautstaerke": 100, "stumm": False}, {"pid": 99, "name": "Discord", "lautstaerke": 80, "stumm": False}],
      "ducking": 1, "system": "windows"}
SPOT = {"android": True, "streams": [{"art": "medien", "name": "Medien", "lautstaerke": 50, "stumm": False}], "mikro_stumm": False}
CALLS = []


async def fake_pc_call(dev, action, args, timeout=25.0, target=""):
    CALLS.append((target, action, dict(args)))
    assert action == "audio"
    op = args.get("op")
    if target == "spot1":
        if op == "liste":
            return dict(SPOT)
        if op == "lautstaerke":
            return {"ok": True, "lautstaerke": args.get("prozent")}
        return {"ok": True, "stumm": True}
    if op == "liste":
        return {k: (list(v) if isinstance(v, list) else v) for k, v in PC.items()}
    if op == "lautstaerke":
        return {"ok": True, "lautstaerke": args.get("prozent", 50)}
    if op == "stumm":
        return {"ok": True, "stumm": args.get("an") is not False}
    if op == "app":
        return {"ok": True, "apps": [{"pid": 4242, "name": "Spotify", "lautstaerke": args.get("prozent", 85), "stumm": bool(args.get("stumm"))}]}
    return {"ok": True}

h._db_init()
h.pc_call = fake_pc_call
now = time.time()
h._devices.clear()
h._devices.update({"pc1": {"seen": now, "mode": "pc", "art": "", "name": "Kirakodo-MSI"},
                   "spot1": {"seen": now, "mode": "server", "art": "", "name": "Echo Spot", "aud": True},
                   "handy0": {"seen": now, "mode": "server", "art": "", "name": "Pixel"},
                   "knot": {"seen": now, "mode": "pc", "art": "knoten", "name": "Knoten"}})

ts = h._audio_targets("handy0")
check([t["id"] for t in ts] == ["pc1", "spot1"] or sorted(t["id"] for t in ts) == ["pc1", "spot1"], f"Ziele: PC + App mit Ton, ohne Knoten/alte App ({[t['id'] for t in ts]})")
check(h._audio_pick("handy0")["id"] == "pc1", "ohne Angabe vom Handy aus: der PC")
check(h._audio_pick("spot1")["id"] == "spot1", "vom Spot aus: der Spot selbst")
check(h._audio_pick("handy0", "Echo Spot")["id"] == "spot1", "„Echo Spot“ -> Spot")
check(h._audio_pick("spot1", "pc")["id"] == "pc1", "„pc“ -> PC")
check(h._audio_pick("handy0", "Toaster") is None, "unbekanntes Gerät -> keins")

def F(items, name):
    return h._aud_find(items, name) or {"id": ""}


check(F(PC["ausgabe"], "Kopfhörer")["id"].endswith("{kh}"), "Kopfhörer gefunden")
check(F(PC["ausgabe"], "kopfhoerer")["id"].endswith("{kh}"), "kopfhoerer (ohne Umlaut) gefunden")
check(F(PC["ausgabe"], "Lautsprecher")["id"].endswith("{lsp}"), "Lautsprecher gefunden")
check(F(PC["ausgabe"], "Monitor")["id"].endswith("{mon}"), "Monitor -> DELL (Display-Ton)")
check(F(PC["eingabe"], "Webcam")["id"].endswith("{cam}"), "Webcam-Mikrofon gefunden")
check(h._aud_find(PC["ausgabe"], "Fernsehturm") is None, "Unsinn -> nichts")

ctx = {"dev": "handy0"}
r = asyncio.run(h._t_audio_ausgabe({"name": "Kopfhörer"}, ctx))
check(r.get("ok") and "WH-1000XM4" in r.get("meldung", ""), f"audio_ausgabe: {r}")
check(CALLS[-1][2] == {"op": "standard", "id": "{0.0.0}.{kh}", "komm": True}, "Standard-Wechsel mit Geräte-ID und auch für Anrufe")
r = asyncio.run(h._t_audio_eingabe({"name": "Webcam"}, ctx))
check(r.get("ok") and CALLS[-1][2].get("id") == "{0.0.1}.{cam}", f"audio_eingabe: {r}")
r = asyncio.run(h._t_audio_ausgabe({"name": "Fernsehturm"}, ctx))
check("nicht gefunden" in r.get("fehler", "") and "Kopfhörer" in r.get("fehler", ""), "unbekannte Ausgabe: Fehler nennt die vorhandenen")
r = asyncio.run(h._t_audio_lautstaerke({"art": "eingabe", "prozent": 80}, ctx))
check(r.get("ok") and "Mikrofon-Pegel 80" in r.get("meldung", "") and CALLS[-1][2]["art"] == "eingabe", f"Mikrofon-Pegel: {r}")
r = asyncio.run(h._t_audio_lautstaerke({"delta": -10}, ctx))
check(CALLS[-1][2].get("delta") == -10 and "prozent" not in CALLS[-1][2], "Lautstärke relativ (delta)")
r = asyncio.run(h._t_audio_lautstaerke({}, ctx))
check("fehler" in r, "ohne Wert -> Fehler")
r = asyncio.run(h._t_audio_stumm({"art": "Mikrofon", "an": "an"}, ctx))
check(r.get("ok") and CALLS[-1][2] == {"op": "stumm", "art": "eingabe", "an": True}, f"Mikrofon stumm: {CALLS[-1]}")
r = asyncio.run(h._t_audio_stumm({}, ctx))
check(CALLS[-1][2].get("an") is None, "stumm ohne Angabe = umschalten")
r = asyncio.run(h._t_audio_app({"name": "Spotify", "prozent": 30}, ctx))
check(r.get("ok") and "Spotify" in r.get("meldung", ""), f"audio_app: {r}")
r = asyncio.run(h._t_audio_balance({"wert": -40}, ctx))
check(CALLS[-1][2] == {"op": "balance", "art": "ausgabe", "wert": -40}, "Balance")
r = asyncio.run(h._t_audio_lautstaerke({"prozent": 30, "geraet": "Echo Spot"}, ctx))
check(CALLS[-1][0] == "spot1" and CALLS[-1][2]["art"] == "medien" and r.get("meldung"), f"Echo Spot: Lautstärke = Medien ({CALLS[-1]})")
r = asyncio.run(h._t_audio_ausgabe({"name": "Kopfhörer", "geraet": "Echo Spot"}, ctx))
check("nicht gefunden" in r.get("fehler", "") or "Android" in r.get("fehler", ""), f"Spot: Ausgabe wählen geht nicht ({r})")
r = asyncio.run(h._t_audio_status({}, ctx))
check(len(r.get("ausgaben", [])) == 3 and "Spotify: 100 %" in r.get("programme", []), "audio_status fasst zusammen")
r = asyncio.run(h._t_audio_fenster({}, ctx))
check(r.get("_client", {}).get("audio", {}).get("open"), "audio_fenster öffnet das Fenster")
check("audio" in h._CLIENT_KEYS, "_client audio wird ans HUD gegeben")
for t in ("audio_status", "audio_ausgabe", "audio_eingabe", "audio_lautstaerke", "audio_stumm", "audio_app", "audio_balance", "audio_ducking", "audio_fenster"):
    check(t in h.TOOLS, f"Werkzeug {t}")

# --- feste Sprachbefehle ---
SAY = {
    "Stelle die Tonausgabe auf Kopfhörer": ("audio_ausgabe", {"name": "Kopfhörer"}),
    "Jarvis, wechsle den Ton auf die Lautsprecher": ("audio_ausgabe", {"name": "Lautsprecher"}),
    "Schalte das Mikrofon auf die Webcam": ("audio_eingabe", {"name": "Webcam"}),
    "Stell den Toneingang auf Webcam um": ("audio_eingabe", {"name": "Webcam"}),
    "Stelle das Mikrofon auf 80 Prozent": ("audio_lautstaerke", {"art": "eingabe", "prozent": 80.0}),
    "Mikrofonpegel 55 %": ("audio_lautstaerke", {"art": "eingabe", "prozent": 55.0}),
    "Schalte das Mikrofon am PC stumm": ("audio_stumm", {"art": "eingabe", "an": "an"}),
    "Mikrofon wieder an": ("audio_stumm", {"art": "eingabe", "an": "aus"}),
    "Stelle Spotify auf 30 Prozent": ("audio_app", {"name": "Spotify", "prozent": 30.0}),
    "Mach Discord leiser": ("audio_app", {"name": "Discord", "delta": -15}),
    "Mach Discord stumm": ("audio_app", {"name": "Discord", "stumm": "an"}),
}
seen = []
_orig = h._tool_say


async def spy_say(dev, name, args, ok, ctx=None):
    seen.append((name, {k: v for k, v in args.items() if k != "geraet"}))
    return {"handled": True, "say": "ok"}

h._tool_say = spy_say
for satz, (tool, args) in SAY.items():
    seen.clear()
    r = asyncio.run(h._audio_intent(satz, satz.lower(), "handy0"))
    got = seen[0] if seen else None
    check(bool(r) and got == (tool, args), f"{satz!r} -> {got}")
for satz in ("Stelle das Licht auf 30 Prozent", "Mach die Heizung leiser", "Stelle Netflix auf 30 Prozent", "Wie ist das Wetter", "Lautstärke 30 Prozent"):
    seen.clear()
    r = asyncio.run(h._audio_intent(satz, satz.lower(), "handy0"))
    check(not r and not seen, f"{satz!r} -> kein Audio-Befehl")
r = asyncio.run(h._audio_intent("Öffne die Audio-Einstellungen", "öffne die audio-einstellungen", "handy0"))
check(bool(r) and r.get("audio", {}).get("open"), "„Öffne die Audio-Einstellungen“ öffnet das Fenster")
h._tool_say = _orig
for satz, soll in {"Schalte das Mikrofon aus": "zuhoeren_aus", "Sei stumm": "stumm_an"}.items():
    check(h._hud_match(satz) == soll, f"bestehender Befehl bleibt: {satz!r} -> {soll}")

h._devices.clear()
check(asyncio.run(h._audio_intent("Stelle die Tonausgabe auf Kopfhörer", "x", "handy0")) is None, "ohne Gerät: kein Audio-Befehl")
r = asyncio.run(h.audio_call("handy0", "liste"))
check("Kein Gerät" in r.get("fehler", ""), "ohne Gerät: klare Meldung")

# --- Werkzeug-Bereich, PC-Aktion, Linux ohne pactl ---
check(any(b[0] == "audio" for b in h._TOOL_AREAS) if hasattr(h, "_TOOL_AREAS") else "(\"audio\", \"Audio & Ton\"" in (ROOT / "server/hud/hud_server.py").read_text(encoding="utf-8"), "KI-Bereich Audio & Ton")
r = h._pc_do("audio", {"op": "quatsch"})
check("Unbekannte Audio-Aktion" in r.get("fehler", ""), "PC: unbekannte Audio-Aktion abgelehnt")
if os.name != "nt" and not shutil.which("pactl"):
    r = h._pc_do("audio", {"op": "liste"})
    check("pactl" in r.get("fehler", ""), "Linux ohne pactl: klare Meldung")

# --- HUD, Windows-Helfer, App ---
html = (ROOT / "server/hud/index.html").read_text(encoding="utf-8")
for frag in ('id="qc-core"', 'data-qc="audio"', 'data-act="aud-open"', 'id="i-eq"', "const AUD = (() => {", "const APPAUD = {", 'F("audio", "Audio", "i-eq", "#aud-dlg")',
             'id: "audio", n: "Audio"', "AUD.voice(c.audio)", "AUD.voice(j.audio)", "AUD.sinkOf(c)", "deviceId: settings.audIn", "aud: typeof APPAUD", 'audio: ["audio"',
             "body:not(.mobile) .qc.qc-core { display: flex;"):
    check(frag in html, "HUD enthält " + frag)
check(html.count('data-qc="audio"') >= 3, "Audio-Knopf in Chat-Kopf, unter dem Kreis (PC) und schwebend (Handy)")
ps = (ROOT / "server/hud/assets/jarvis-audio.ps1").read_text(encoding="utf-8")
for frag in ("IPolicyConfig", "SetDefaultEndpoint", "IAudioEndpointVolume", "IAudioMeterInformation", "IAudioSessionManager2", "ISimpleAudioVolume", "UserDuckingPreference", "-Serve", "[PreserveSig]"):
    check(frag in ps, "Windows-Helfer enthält " + frag)
java = (ROOT / "android/app/src/main/java/de/devsven/jarvis/MainActivity.java").read_text(encoding="utf-8")
ac = (ROOT / "android/app/src/main/java/de/devsven/jarvis/AudioCtl.java").read_text(encoding="utf-8")
check(int((re.search(r"int api\(\) \{ return (\d+);", java) or [0, 0])[1]) >= 19 and "audioState()" in java and "setAudio(String json)" in java, "App: api 19 mit audioState/setAudio")
check("setMicrophoneMute" in ac and "setStreamVolume" in ac and "ADJUST_MUTE" in ac, "App: Lautstärken, stumm, Mikrofon stumm")

print("\nFEHLER: " + str(len(FAIL)) if FAIL else "\nAlles ok")
sys.exit(1 if FAIL else 0)
