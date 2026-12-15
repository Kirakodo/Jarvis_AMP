"""Live-Übersetzer: Start per Sprache (Einweg, Dolmetscher, Link, Ausgänge), Übersetzen, Echo-Filter, Beenden per Sprache,
Link-Stream über ffmpeg (Pausen-Schnitt), Datei, Export, einmalige Übersetzung, Werkzeuge.

KI und Spracherkennung werden nachgebaut (kein Netz, kein Modell nötig). Aufruf: python tests/uebersetzer_test.py
"""
import asyncio
import http.server
import os
import shutil
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

ROOT = Path(__file__).resolve().parent.parent
tmp = Path(tempfile.mkdtemp(prefix="hud-ue-"))
shutil.copy2(ROOT / "server" / "hud" / "hud_server.py", tmp / "hud_server.py")
(tmp / "autoupdate.flag").write_text("0", encoding="ascii")
for k in [k for k in os.environ if k.startswith(("JARVIS_", "OPENJARVIS_"))]:
    os.environ.pop(k)
os.environ["HF_HUB_OFFLINE"] = "1"
os.chdir(tmp)
sys.path.insert(0, str(tmp))
import hud_server as h  # noqa: E402

fehler = []
ki = []
WOERTER = {"Good morning, how are you?": "Guten Morgen, wie geht es Ihnen?", "Hola, ¿dónde está la estación?": "Hallo, wo ist der Bahnhof?",
           "Wo ist der Bahnhof?": "¿Dónde está la estación?", "Guten Morgen": "Good morning"}


async def fake_ai(messages, max_tokens=300, temperature=0.8, external=True, timeout=45.0, json_mode=False):
    sys_p, user = messages[0]["content"], messages[-1]["content"]
    text = user.split("TEXT: ", 1)[-1]
    ki.append((sys_p, text, external))
    if "Live-Dolmetscher" in sys_p:
        return {"text": WOERTER.get(text, f"[{sys_p.split(' ins ')[1].split('.')[0]}] {text}"), "source": "test", "provider": "test"}
    return {"text": "", "source": "test"}


h.ai_chat = fake_ai


def check(cond, msg):
    if not cond:
        fehler.append(msg)
        print("FEHLER:", msg)


async def main():
    h._db_init()
    h._notes_init()
    h._listen_init()
    h._meet_init()
    dev = "testgeraet"
    h._devices[dev] = {"seen": h.time.time(), "name": "Test-PC", "ua": "Mozilla/5.0 (Windows NT 10.0)"}
    h._devices["handy1"] = {"seen": h.time.time(), "name": "Svens Handy", "ua": "Mozilla/5.0 (Linux; Android 15) Mobile"}

    # Sprachen erkennen
    for v, c in [("Englisch", "en"), ("englische", "en"), ("Französisch", "fr"), ("franzoesisch", "fr"), ("en-US", "en"),
                 ("Türkisch", "tr"), ("Holländisch", "nl"), ("Auto", "auto"), ("Klingonisch", "")]:
        check(h.ue_code(v) == c, f"ue_code({v}) = {h.ue_code(v)}, erwartet {c}")

    # Per Sprache: was wird verstanden?
    faelle = [
        ("Übersetze live aus dem Englischen ins Deutsche", {"von": "en", "nach": "de"}),
        ("Starte die Live-Übersetzung auf Spanisch", {"nach": "es"}),
        ("Übersetze live Englisch", {"von": "en", "nach": "de"}),
        ("Dolmetsche zwischen Deutsch und Türkisch", {"modus": "gespraech", "sprachen": ["de", "tr"]}),
        ("Dolmetscher Spanisch", {"modus": "gespraech", "sprachen": ["de", "es"]}),
        ("Übersetze das Video https://www.youtube.com/watch?v=abc live auf Deutsch", {"url": "https://www.youtube.com/watch?v=abc", "nach": "de"}),
        ("Übersetze den Ton vom PC live ins Deutsche als Untertitel", {"pc_ton": "ja", "untertitel_nur": "ja", "nach": "de"}),
        ("Übersetze live auf Englisch und gib es auf dem Handy aus", {"nach": "en", "ausgang_geraete": "handy"}),
    ]
    for satz, soll in faelle:
        r = await h.ue_nl(satz, dev)
        args = (r or {}).get("tool", (None, {}))[1] if r and r.get("tool") else {}
        name = r["tool"][0] if r and r.get("tool") else None
        ok = name == "ue_starten" and all(args.get(k) == v or (k == "ausgang_geraete" and v in str(args.get(k))) for k, v in soll.items())
        check(ok, f"Sprache „{satz}“ -> {r}")
    r = await h.ue_nl("Übersetze Guten Morgen ins Englische", dev)
    check(r and r.get("tool") == ("ue_text", {"text": "Guten Morgen", "nach": "Englisch"}), f"Einmal übersetzen: {r}")
    r = await h.ue_nl("Jarvis, Übersetzung beenden", dev)
    check(r and r.get("tool", ("",))[0] == "ue_beenden", f"Beenden: {r}")
    check(await h.ue_nl("Wie spät ist es?", dev) is None, "Fremder Satz wurde als Übersetzung erkannt")

    # Einmalige Übersetzung per Sprache: Antwort spricht der Client in der Zielsprache
    r = await h.phase2_intent("Übersetze Guten Morgen ins Englische", dev)
    check(r.get("handled") and (r.get("ue_say") or {}).get("text") == "Good morning" and r["ue_say"]["lang"] == "en", f"Einmal: {r}")

    # Start per Sprache: Englisch -> Deutsch, Ausgang auch aufs Handy
    r = await h.phase2_intent("Übersetze live aus dem Englischen ins Deutsche und gib es auf dem Handy aus", dev)
    print("Start:", r.get("say"))
    check(r.get("handled") and "uebersetzer" in r and "Englisch nach Deutsch" in r.get("say", ""), f"Start: {r}")
    sid = r["uebersetzer"]["id"]
    s = h._ue_get(sid)
    check(s["ein"] == [{"art": "mikro", "geraet": dev}], f"Eingang: {s['ein']}")
    check([a.get("geraet") for a in s["aus"]] == ["handy1"], f"Ausgang Handy: {s['aus']}")

    # Feed: Handy sieht seine Rolle, PC seine
    feed = h.JSONResponse  # noqa: F841
    v = h._ue_view(s, "handy1")
    check(v["rolle"]["aus"] and v["rolle"]["aus"]["geraet"] == "handy1" and v["rolle"]["ein"] == [], f"Rolle Handy: {v['rolle']}")
    v = h._ue_view(s, dev)
    check(v["rolle"]["ein"] == ["mikro"] and not v["rolle"]["aus"], f"Rolle PC: {v['rolle']}")

    # Text kommt rein -> übersetzt
    r = await h.ue_input(sid, "Good morning, how are you?", "en", "mikro", "", dev)
    check(r["zeile"]["ue"] == {"de": "Guten Morgen, wie geht es Ihnen?"}, f"Übersetzung: {r}")
    check(ki[-1][2] is True, "Externe KI nicht gefragt")
    # Echo (eigene Übersetzung kommt im Mikro wieder an)
    n = len(ki)
    r = await h.ue_input(sid, "Guten Morgen, wie geht es ihnen", "de", "mikro", "", "handy1")
    check(r.get("echo") and len(ki) == n, f"Echo nicht erkannt: {r}")
    # Schon Zielsprache -> keine KI
    r = await h.ue_input(sid, "Das ist schon deutsch und neu.", "de", "mikro", "", dev)
    check(r["zeile"]["ue"]["de"] == "Das ist schon deutsch und neu." and len(ki) == n, "Zielsprache wurde übersetzt")
    check([x["n"] for x in h.ue_lines(sid, 0)] == [1, 2], f"Zeilen: {h.ue_lines(sid, 0)}")
    check([x["n"] for x in h.ue_lines(sid, 1)] == [2], "since geht nicht")

    # Export
    txt, _ = h.ue_export(sid, "txt")
    srt, _ = h.ue_export(sid, "srt")
    check("Guten Morgen, wie geht es Ihnen?" in txt and "Good morning" in txt, f"TXT: {txt}")
    check(srt.startswith("1\n00:00:") and "-->" in srt, f"SRT: {srt[:80]}")

    # Datei (Text) in die Sitzung
    r = await h.ue_file_input(sid, "Good morning, how are you?\n\nSecond line here.".encode(), "brief.txt", dev)
    check(r.get("teile") == 2, f"Datei: {r}")

    # Beenden per Sprache im Mikro ("Jarvis, Übersetzung beenden")
    r = await h.ue_input(sid, "Jarvis, Übersetzung beenden.", "de", "mikro", "", dev)
    check(r.get("gestoppt") and not h._ue_get(sid)["aktiv"], f"Stopp im Mikro: {r}")
    try:
        await h.ue_input(sid, "noch was", "en", "mikro", "", dev)
        fehler.append("Eingabe nach dem Ende angenommen")
    except RuntimeError:
        pass

    # Dolmetscher: Richtung je Sprache
    s = h.ue_start({"modus": "gespraech", "sprachen": ["Deutsch", "Spanisch"], "lokal": True}, dev)
    r1 = await h.ue_input(s["id"], "Hola, ¿dónde está la estación?", "es", "mikro", "", "handy1")
    r2 = await h.ue_input(s["id"], "Wo ist der Bahnhof?", "de", "mikro", "", "handy1")
    r3 = await h.ue_input(s["id"], "Wo ist der Bahnhof?", "", "text", "", dev)  # getippt: gilt als erste Sprache
    check(r1["zeile"]["ue"] == {"de": "Hallo, wo ist der Bahnhof?"}, f"Dolmetscher es->de: {r1}")
    check(r2["zeile"]["ue"] == {"es": "¿Dónde está la estación?"}, f"Dolmetscher de->es: {r2}")
    check(list(r3["zeile"]["ue"]) == ["es"], f"Dolmetscher getippt: {r3}")
    check(ki[-1][2] is False, "Nur lokal wurde nicht beachtet")
    check(r1["zeile"]["quelle"] == "Svens Handy", f"Quelle: {r1['zeile']['quelle']}")
    try:
        h.ue_start({"modus": "gespraech", "sprachen": ["Deutsch", "Deutsch"]}, dev)
        fehler.append("Dolmetscher mit zwei gleichen Sprachen angenommen")
    except RuntimeError:
        pass
    h.ue_stop(s["id"])

    # Mehrere Ziele: Gerät Englisch + Push Französisch -> beide Sprachen
    pushes = []
    h.push_app = lambda text, **k: pushes.append(text) or (True, "")
    s = h.ue_start({"von": "de", "nach": "en", "aus": [{"art": "geraet", "geraet": dev}, {"art": "push", "sprache": "Französisch"}]}, dev)
    r = await h.ue_input(s["id"], "Hallo zusammen", "de", "text", "", dev)
    await asyncio.sleep(0.05)
    check(set(r["zeile"]["ue"]) == {"en", "fr"}, f"Zwei Ziele: {r['zeile']['ue']}")
    check(pushes and pushes[-1].startswith("[Französisch]"), f"Push: {pushes}")
    h.ue_stop(s["id"])

    # Ungültige Eingänge
    try:
        h.ue_start({"ein": [{"art": "link", "url": "file:///etc/passwd"}]}, dev)
        fehler.append("file:// als Link angenommen")
    except RuntimeError:
        pass

    # Pausen-Schnitt im Ton
    sr = 16000
    ton = (0.3 * h.np.sin(h.np.arange(sr * 3) / sr * 2 * h.np.pi * 220)).astype(h.np.float32)
    still = h.np.zeros(int(sr * 0.8), dtype=h.np.float32)
    cut = h._ue_vad_cut(h.np.concatenate([ton, still, ton[: sr]]))
    check(sr * 3 <= cut <= sr * 3.8, f"Schnitt in der Pause: {cut / sr:.2f} s")
    check(h._ue_vad_cut(ton[: sr]) == 0, "Zu kurz geschnitten")
    check(h._ue_vad_cut(h.np.concatenate([ton] * 4)) == sr * 12, "Ohne Pause nicht nach max. Länge geschnitten")

    # Link-Stream: ffmpeg holt den Ton, Abschnitte gehen in die Spracherkennung
    if h._ffmpeg():
        wav = tmp / "rede.wav"
        subprocess.run([h._ffmpeg(), "-loglevel", "error", "-y", "-f", "lavfi", "-i", "sine=f=300:d=2.5", "-f", "lavfi", "-i", "anullsrc=r=16000:cl=mono:d=1",
                        "-f", "lavfi", "-i", "sine=f=500:d=2.5", "-filter_complex", "[0][1][2]concat=n=3:v=0:a=1", "-ar", "16000", "-ac", "1", str(wav)], check=True)
        os.chdir(tmp)
        srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), lambda *a: http.server.SimpleHTTPRequestHandler(*a, directory=str(tmp)))
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        gehoert = []

        def fake_stt(pcm, lang="", pair=None):
            gehoert.append(round(pcm.size / sr, 1))
            return {"text": f"Stück {len(gehoert)}", "lang": "en"}
        h._ue_stt_pcm = fake_stt
        s = h.ue_start({"von": "auto", "nach": "de", "ein": [{"art": "link", "url": f"http://127.0.0.1:{srv.server_address[1]}/rede.wav", "echtzeit": False}]}, dev)
        for _ in range(100):
            await asyncio.sleep(0.1)
            if "fertig" in str(h._ue_state.get(s["id"], {}).get("ein", {}).get(0, "")):
                break
        zeilen = h.ue_lines(s["id"])
        print("Stream:", h._ue_state.get(s["id"]), gehoert, [z["text"] for z in zeilen])
        check(len(gehoert) == 2 and len(zeilen) == 2, f"Stream nicht in 2 Abschnitte geteilt: {gehoert}")
        check(all(z["art"] == "link" and z["ue"]["de"].startswith("[Deutsch]") for z in zeilen), f"Stream-Zeilen: {zeilen}")
        h.ue_stop(s["id"])
        srv.shutdown()
    else:
        print("ffmpeg fehlt: Stream-Teil übersprungen")

    # Werkzeuge vorhanden und im Bereich
    for t in ("ue_starten", "ue_beenden", "ue_text", "ue_zeigen"):
        check(t in h.TOOLS, f"Werkzeug {t} fehlt")
    check(any(b[0] == "uebersetzer" for b in h.TOOL_BEREICHE), "Bereich fehlt")
    r = await h.tool_run("ue_starten", {"nach": "Italienisch", "lautsprecher": "Wohnzimmer"}, {"dev": dev, "origin": "test"})
    check("fehler" in r and "Lautsprecher" in r["fehler"], f"Lautsprecher ohne HA: {r}")
    r = await h.tool_run("ue_starten", {"nach": "Italienisch", "eingang_geraete": "Handy"}, {"dev": dev, "origin": "test"})
    s = h._ue_get(r.get("_client", {}).get("uebersetzer", {}).get("id", ""))
    check(s and s["ein"] == [{"art": "mikro", "geraet": "handy1"}] and s["nach"] == "it", f"Werkzeug Start: {r}")
    r = await h.tool_run("ue_beenden", {}, {"dev": dev, "origin": "test"})
    check(not h.ue_active(), f"Werkzeug Ende: {r}")


asyncio.run(main())
print("\nFEHLER:" if fehler else "\nAlles in Ordnung.", *fehler, sep="\n- ")
sys.exit(1 if fehler else 0)
