"""Live-Bild vom Android-Handy (scrcpy): beide Sprachen des Datenstroms (3.x und ab 4.0), neue Version mit automatischem Zurück, großer Bildschirm.

Handy und adb sind Attrappen, das Format stammt aus dem scrcpy-Quelltext (Streamer.java). Aufruf: python tests/scrcpy_test.py
"""
import asyncio
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
tmp = Path(tempfile.mkdtemp(prefix="hud-sc-"))
hud = tmp / "app" / "server" / "hud"
hud.mkdir(parents=True)
(tmp / "tools").mkdir()
shutil.copy2(ROOT / "server" / "hud" / "hud_server.py", hud)
(hud / "autoupdate.flag").write_text("0", encoding="ascii")
for k in [k for k in os.environ if k.startswith(("JARVIS_", "OPENJARVIS_"))]:
    os.environ.pop(k)
os.environ.update(HF_HUB_OFFLINE="1", JARVIS_DATA_DIR=str(tmp / "data"))
os.chdir(hud)
sys.path.insert(0, str(hud))
import hud_server as h  # noqa: E402

fehler = []


def check(ok, was):
    print(("OK   " if ok else "FEHL ") + was)
    if not ok:
        fehler.append(was)


# adb-Attrappe: „forward“ merkt sich den Port, „shell … Server <version>“ ist das Handy
(tmp / "adb").write_text(f"#!{sys.executable}\nT = {str(tmp)!r}\n" + r'''
import json, os, socket, struct, sys
a = sys.argv[1:]
if "forward" in a:
    open(T + "/port", "w").write(a[a.index("forward") + 1].split(":")[1])
if "shell" not in a:
    sys.exit(0)
v = a[a.index("com.genymobile.scrcpy.Server") + 1]
open(T + "/aufrufe", "a").write(json.dumps(a) + "\n")
art = open(T + "/art").read() if os.path.exists(T + "/art") else ""
gross = [x for x in a if x.startswith("new_display=")]
if v in art.split() or ("altes_android" in art and gross):
    sys.stderr.write("ERROR: geht hier nicht"); sys.exit(1)
neu = int(v.split(".")[0]) >= 4
s = socket.create_server(("127.0.0.1", int(open(T + "/port").read())))
v1, _ = s.accept(); v1.sendall(b"\0"); c, _ = s.accept()
w, hh = (1280, 800) if gross else (608, 1080)
F = 62 if neu else 63
p = lambda bit, d: v1.sendall(struct.pack(">QI", (1 << bit if bit else 0) | 5, len(d)) + d)
sess = lambda w, h: v1.sendall(struct.pack(">III", 0x80000000, w, h))
if "fremd" in art and neu: v1.sendall(b"av01" + b"\0" * 40)
elif neu: v1.sendall(b"h264"); sess(w, hh)
else: v1.sendall(b"h264" + struct.pack(">II", w, hh))
p(F, b"CONFIG"); p(F - 1, b"KEY"); p(0, b"BILD")
if neu: sess(hh, w); p(F, b"CONFIG2"); p(F - 1, b"KEY2")
while True:
    d = c.recv(4096)
    if not d: break
    open(T + "/ctl", "ab").write(d)
''', encoding="utf-8")
(tmp / "adb").chmod(0o755)


async def connect(*a, **k):
    return "handy:5555"


async def shell(cmd, *a, **k):
    return ""
h.and_connect, h.and_shell, h._adb_path = connect, shell, lambda: str(tmp / "adb")


def jars(*v):
    for f in (tmp / "tools").glob("*"):
        f.unlink()
    for x in v:
        (tmp / "tools" / f"scrcpy-server-v{x}").write_bytes(b"x")


def aufrufe():
    f = tmp / "aufrufe"
    z = [json.loads(x) for x in f.read_text().splitlines()] if f.exists() else []
    f.unlink(missing_ok=True)
    return z


async def ansehen(gross=-1, n=3):
    """n Pakete aus dem echten Endpunkt lesen -> [(Art, Daten)]"""
    r = await h.android_stream(gross)
    if r.status_code != 200:
        return json.loads(r.body)
    out, it = [], r.body_iterator
    while len(out) < n:
        p = await asyncio.wait_for(it.__anext__(), 10)
        if p[0]:
            out.append((p[0], bytes(p[5:])))
    await it.aclose()
    return out


async def main():
    h._db_init()
    (tmp / "art").write_text("")
    for v, drehen in (("3.3.4", False), ("5.2", True)):
        jars(v)
        p = await ansehen(n=6 if drehen else 3)
        i = json.loads(p[0][1])
        check((i["w"], i["h"], i["version"]) == (608, 1080, v) and p[1:3] == [(2, b"CONFIG"), (3, b"KEY")], f"scrcpy {v}: Größe, Codec-Daten und Schlüsselbild ({p})")
        if drehen:
            i2 = [json.loads(d) for a, d in p[1:] if a == 1]
            check(i2 and (i2[0]["w"], i2[0]["h"]) == (1080, 608) and (2, b"CONFIG2") in p, "ab scrcpy 4: Drehen meldet die neue Größe an das Fenster")
        a = aufrufe()[0]
        check(("keep_active=true" in a) == drehen, f"scrcpy {v}: neue Optionen nur für die neue Version")
        (tmp / "ctl").unlink(missing_ok=True)
        h._sc_send(h._sc_msg({"t": "app", "s": "org.example.app"}))
        await asyncio.sleep(0.3)
        check((tmp / "ctl").read_bytes().endswith(b"\x10\x0forg.example.app"), "App öffnen kommt beim Handy an")
        check(h._sc_msg({"t": "app", "s": "a; reboot"}) == b"", "Nur Paketnamen")
        await h._sc_stop()

    # Neue Version läuft nicht: von selbst die vorherige, ohne den Umweg bei jedem Mal
    for art, was in (("9.0", "startet nicht"), ("fremd", "schickt ein anderes Format")):
        h._sc_kaputt.clear()
        jars("9.0", "3.3.4")
        (tmp / "art").write_text(art)
        i = json.loads((await ansehen())[0][1])
        check(i["version"] == "3.3.4" and "9.0" in h._sc_kaputt, f"Neue Version {was}: die vorherige übernimmt")
        aufrufe()
        await h._sc_stop()
        await ansehen()
        check([x[x.index("com.genymobile.scrcpy.Server") + 1] for x in aufrufe()] == ["3.3.4"], "Danach gleich die funktionierende")
        await h._sc_stop()
    h._sc_kaputt.clear()
    (tmp / "art").write_text("9.0 3.3.4")
    r = await ansehen()
    check("geht hier nicht" in r["detail"] and not h._sc_kaputt, "Läuft keine, liegt es am Handy: Grund wird gezeigt, keine Version gesperrt")

    # Großer Bildschirm
    jars("5.2", "3.3.4")
    (tmp / "art").write_text("")
    aufrufe()
    i = json.loads((await ansehen(1))[0][1])
    check(i["gross"] and (i["w"], i["h"]) == (1280, 800) and any(x == f"new_display={h.SC_GROSS}" for x in aufrufe()[0]), "Großer Bildschirm neben dem Handy-Bild")
    check(json.loads((await ansehen(n=2))[0][1])["gross"] and not aufrufe(), "Neu verbinden behält ihn")
    check(not json.loads((await ansehen(0))[0][1])["gross"], "Zurück zum Handy-Bild")
    (tmp / "art").write_text("altes_android")
    r = await ansehen(1)
    check("detail" in r and not h._sc_kaputt, "Altes Android: klare Meldung, keine Version gesperrt")
    check(not json.loads((await ansehen(0))[0][1])["gross"], "und das Handy-Bild geht weiter")
    await h._sc_stop()

asyncio.run(main())
print(f"\n{'ALLES OK' if not fehler else str(len(fehler)) + ' FEHLER: ' + '; '.join(fehler)}")
os._exit(1 if fehler else 0)
