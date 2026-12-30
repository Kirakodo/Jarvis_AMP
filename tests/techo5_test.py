"""Jarvis auf TECHO5 (Echo Spot ohne Android): Seiten, Kreis-Bilder, Brücken-Takt und Ereignisse.

Prüft assets/jarvis_techo5.py ohne Echo und ohne Server gegen die Grenzen der TECHO5-Add-on-API
(docs/addon-api.md bei HuskerMinion/techo5): Szene ≤ 64 KB, ≤ 500 Blöcke, IDs, Bar ≤ 4 Chips, kein Ziffernblock,
Bilder ≤ 256 KB / 600×600, Kreis-Paket ≤ 120 Bilder und ≤ 12 MB. Dazu die Routen in hud_server.py und der Umbau-Knopf.

Aufruf: python tests/techo5_test.py
"""
from __future__ import annotations

import asyncio
import base64
import importlib.util
import io
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HUD = ROOT / "server" / "hud"
FEHLER: list[str] = []


def ok(bed: bool, text: str) -> None:
    print(("OK   " if bed else "FEHL ") + text)
    if not bed:
        FEHLER.append(text)


spec = importlib.util.spec_from_file_location("jarvis_techo5", HUD / "assets" / "jarvis_techo5.py")
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)

ID = re.compile(r"^[a-z][a-z0-9_]{0,31}$")


def bloecke(b: dict):
    yield b
    for k in b.get("children") or []:
        yield from bloecke(k)
    for k in b.get("bar") or []:
        yield from bloecke(k)
    for sek in b.get("sections") or []:
        for k in sek.get("items") or []:
            yield from bloecke(k)


def szene_pruefen(name: str, sz: dict) -> None:
    j = json.dumps(sz, ensure_ascii=False)
    bl = list(bloecke(sz))
    ok(len(j.encode()) <= 64 * 1024, f"{name}: Szene ≤ 64 KB ({len(j)} Bytes)")
    ok(len(bl) <= 500, f"{name}: ≤ 500 Blöcke ({len(bl)})")
    ids = [b["id"] for b in bl if "id" in b]
    ok(all(ID.match(i) for i in ids), f"{name}: alle IDs gültig ({ids[:6]}…)")
    ok(len(ids) == len(set(ids)), f"{name}: IDs eindeutig")
    ok(len(sz.get("bar") or []) <= 4, f"{name}: höchstens 4 Chips in der Leiste")
    ok(all(("label" in b or "icon" in b) and "id" in b for b in bl if b["type"] in ("chip", "button")), f"{name}: Chips/Knöpfe mit id + Name/Zeichen")
    ziffern = [b for b in bl if b["type"] in ("chip", "button") and re.fullmatch(r"\W*\d\W*", str(b.get("label", "")))]
    ok(len(ziffern) < 10, f"{name}: kein Ziffernblock")
    for b in bl:
        if b["type"] == "text":
            ok(len(b["text"]) <= 1000 and not re.search(r"[\x00-\x09\x0b-\x1f\x7f-\x9f]", b["text"]), f"{name}: Text sauber ({b['text'][:30]!r})")
        if b["type"] == "stepper":
            ok(b["min"] <= b["value"] <= b["max"] and (b["max"] - b["min"]) / b.get("step", 1) <= 1000, f"{name}: Regler im Bereich")


D = {"wetter": {"temp": 3.4, "feel": 1, "desc": "bewölkt", "max": 5, "min": -1, "rain": 40, "wind": 12, "hum": 80, "place": "Berlin"},
     "termine": [{"title": f"Termin {i}\u202e", "start": "2026-12-24T10:00:00", "allday": i == 0} for i in range(30)],
     "aufgaben": [f"Aufgabe {i}" for i in range(40)],
     "ha": [{"id": "light.wohnzimmer", "name": "Wohnzimmer", "wert": "on"}, {"id": "sensor.temp", "name": "Temperatur", "wert": "21.5 °C"}]}
A = {"kreis": True, "datum": True, "wetter": True, "termine": True, "farbe": "#22d3ee"}
import datetime as dt  # noqa: E402

jetzt = dt.datetime(2026, 12, 23, 21, 5)
uhr = m.seite_uhr(D, A, jetzt)
szene_pruefen("Uhr", uhr)
ok(any(b.get("text") == "21:05" for b in bloecke(uhr)), "Uhr zeigt die Zeit")
ok(any("Mittwoch, 23. Dezember" == b.get("text") for b in bloecke(uhr)), "Uhr zeigt das Datum auf Deutsch")
menue = m.seite_menue(D, A, {"volume": 0.42, "speaker_muted": True, "muted": True})
szene_pruefen("Schnellmenü", menue)
st = next(b for b in bloecke(menue) if b.get("id") == "lautstaerke")
ok(st["value"] == 40, "Lautstärke aus device.state (0.42 → 40 %)")
ok(any(b.get("type") == "toggle" and b.get("label") == "Wohnzimmer" for b in bloecke(menue)), "HA-Licht als Schalter im Schnellmenü")
ok(not any(b.get("type") == "toggle" and b.get("label") == "Temperatur" for b in bloecke(menue)), "HA-Sensor nur als Wert, nicht als Schalter")
szene_pruefen("Wetter", m.seite_wetter(D, A))
szene_pruefen("Wetter leer", m.seite_wetter({}, A))
heute = m.seite_heute(D, A)
szene_pruefen("Heute", heute)
ok(not any("\u202e" in str(b.get("text", "")) for b in bloecke(heute)), "Steuerzeichen (Textrichtung) aus Terminen entfernt")
ok(m.ueberblick_text(D, jetzt).startswith("Es ist 21:05 Uhr.") and len(m.ueberblick_text(D, jetzt)) <= 400, "Tagesüberblick ≤ 400 Zeichen")

# Bilder
try:
    from PIL import Image
    pak = m.kreis_paket("#22d3ee")
    frames = [o for o in pak if o["op"] == "turn.frame"]
    groesse = 0
    for f in frames:
        b = base64.b64decode(f["args"]["data"])
        im = Image.open(io.BytesIO(b))
        groesse += im.width * im.height * 4
        ok(len(b) <= 256 * 1024 and im.width <= 600 and im.height <= 600 and im.format == "PNG", f"Kreis-Bild {f['args']['name']} ({len(b) // 1024} KB, {im.size})")
    ok(len(frames) <= 120 and groesse <= 12 * 1024 * 1024, f"Kreis-Paket: {len(frames)} Bilder, {groesse // 1024} KB entpackt")
    pack = pak[-1]
    ok(pack["op"] == "turn.pack" and "listening" in pack["args"]["phases"], "turn.pack mit Phase listening")
    namen = {f["args"]["name"] for f in frames}
    benutzt = {n for ph in pack["args"]["phases"].values() for k in ("frames", "loud") for n in ph.get(k, [])}
    ok(benutzt <= namen, "Pack nennt nur geschickte Bilder")
    ok(all(2 <= len(ph["loud"]) <= 8 for ph in pack["args"]["phases"].values() if "loud" in ph), "loud: 2 bis 8 Bilder")
    h = m.haut("#ff8800")["pack"]
    ok(h["colors"]["accent"] == "#ff8800" and all(re.fullmatch(r"#[0-9a-f]{6}", v) for v in h["colors"].values()), "Jarvis-Haut mit Akzentfarbe")
except ImportError:
    print("(Pillow fehlt: Bilder nicht geprüft)")


# Brücke: Takt + Ereignisse
async def bruecke():
    m.TAKT_WARTE = 0.3

    async def daten():
        return D
    m.DATEN = daten
    m.ANSICHT = lambda: A
    geschaltet = []

    async def schalten(eid):
        geschaltet.append(eid)
    m.HA_SCHALTEN = schalten
    m.LOG = lambda t: None
    g = m.geraet("techo5-test")
    await g.ereignis("addon.start", {"version": "0.1.0"})
    t = await g.takt(0)
    ops = [o["op"] for o in t["ops"]]
    ok(ops[:2] == ["image.put", "scene.set"], f"Start: erst Kreis-Bild, dann Seite ({ops[:3]})")
    ok("turn.pack" in ops and "skin.pack" in ops, "Start schickt Kreis-Paket und Jarvis-Haut")
    rest = t
    while rest["ops"]:
        n = rest["n"]
        rest = await g.takt(n)
    ok(rest["ops"] == [] and rest["n"] == g.n, "Takt ohne Neues wartet und kommt leer zurück")
    await g.ereignis("touch", {"id": "sicht_menue", "on": "page"})
    t = await g.takt(n)
    ok(t["ops"] and t["ops"][-1]["op"] == "scene.set" and t["ops"][-1]["args"]["scene"]["type"] == "list", "Tipp auf Menü zeigt das Schnellmenü")
    n = t["n"]
    await g.ereignis("change", {"id": "lautstaerke", "on": "page", "value": 55})
    t = await g.takt(n)
    ok({"op": "volume.set", "args": {"level": 55}} in t["ops"], "Lautstärke-Regler stellt die Lautstärke")
    n = t["n"]
    await g.ereignis("change", {"id": "ton_aus", "on": "page", "value": True})
    t = await g.takt(n)
    ok({"op": "volume.set", "args": {"muted": True}} in t["ops"], "Ton aus schaltet stumm")
    n = t["n"]
    await g.ereignis("change", {"id": m._id("ha", "light.wohnzimmer"), "on": "page", "value": False})
    ok(geschaltet == ["light.wohnzimmer"], "HA-Schalter schaltet in Home Assistant")
    await g.ereignis("touch", {"id": "sag_wetter", "on": "page"})
    t = await g.takt(g.n - 1 if g.n else 0)
    sp = [o for o in (await g.takt(n))["ops"] if o["op"] == "speak"]
    ok(sp and "3 Grad" in sp[-1]["args"]["text"], "„Wetter sagen“ spricht über den Echo")
    n = g.n
    await g.ereignis("swipe", {"direction": "left"})
    ok(g.sicht == "wetter", "Wischen nach links: nächste Ansicht")
    await g.ereignis("back", {})
    ok(g.sicht == "uhr", "Zurück-Geste: Uhr")
    g.sicht, g.letzte_taste = "heute", 0
    await g.minute()
    ok(g.sicht == "heute", "Ohne Tippen bleibt die Seite (kein selbständiger Wechsel)")
    ok((await g.takt(g.n + 50))["n"] <= g.n, "Server neu gestartet: Brücke fängt von vorn an")
    # große Antwort in Teile
    for i in range(30):
        g.auftrag("image.put", {"name": f"b{i}", "data": "x" * 200_000})
    t = await g.takt(n)
    ok(0 < len(t["ops"]) < 32 and t["n"] < g.n, f"Große Takte werden geteilt ({len(t['ops'])} Aufträge)")
    await g.ereignis("op.fehler", {"n": 1, "fehler": [{"op": "scene.set", "fehler": "bad_request: x"}]})
    ok(g.bericht()["fehler"][-1].startswith("scene.set"), "Fehler vom Echo landen im Bericht")

asyncio.run(bruecke())

# Server, Fenster, Add-on
srv = (HUD / "hud_server.py").read_text(encoding="utf-8")
for r in ("/j/techo5/takt", "/j/techo5/ereignis", "/j/techo5/stand", "/j/techo5/eintrag.json", "/j/techo5/ping"):
    ok(f'"{r}"' in srv, f"Route {r}")
ok('PUBLIC_PATHS.add("/j/techo5/eintrag.json")' in srv, "Eintrag ohne Passwort erreichbar (Setup-Seite des Echos)")
ok('if not a.get("ja")' in srv and 'd.get("ja") is not True' in srv, "Umbau auf TECHO5 nur mit ausdrücklichem Ja")
# Sven (24.12.): CERTIFICATE_VERIFY_FAILED beim Release-Manifest am PC
_lauf = srv[srv.index("def _t5_lauf"):srv.index("def _t5_lauf") + 1500]
ok("env=_spot_env()" in _lauf, "TECHO5-Werkzeuge bekommen dieselben Zertifikate wie Jarvis (certifi)")
_um = srv[srv.index("def _spot_techo5(job"):]
ok(_um.index("_t5_release_pruefen(log)") < _um.index('job["abbrechbar"] = False') < _um.index("install-spot.py"),
   "Release wird geprüft, bevor am Spot etwas geändert wird")
ok("_spot_techo5_sicher(j, log, a)" in srv and "am start -n {R1_PKG}/.MainActivity" in srv[srv.index("def _spot_techo5_sicher"):srv.index("def _t5_release_pruefen")],
   "Abbruch bei laufendem Android startet Jarvis wieder")
ok("verify_mode" not in _lauf and "CERT_NONE" not in srv[srv.index("def _t5_release_pruefen"):srv.index("def _t5_release_pruefen") + 2500],
   "Zertifikatsprüfung bleibt an")
ok("--include-system" in srv and srv.index("backup-spot.py") < srv.index("install-spot.py\"), *args"), "Erst ganze Sicherung, dann Umbau")
html = (HUD / "index.html").read_text(encoding="utf-8")
ok('["techo5", "Android oder TECHO5"]' in html and 'aktion: "techo5", ja: true' in html, "Fenster Echo Spot: Reiter Android oder TECHO5, TECHO5 mit Bestätigung")
ok('aktion: "android", ja: true' in html and 'data-act="spot-t5-android"' in html, "Fenster Echo Spot: Zurück zu Android mit Bestätigung")
ok('if a in ("techo5", "android")' in srv and 'action == "spot_android"' in srv, "Zurück zu Android nur mit ausdrücklichem Ja")

# Rückweg TECHO5 -> Android ohne Echo: Ablauf von _spot_android mit nachgebauten Geräte-Helfern
import ast as _ast
baum = _ast.parse(srv)
teile = [n for n in baum.body if (isinstance(n, _ast.FunctionDef) and n.name == "_spot_android")
         or (isinstance(n, _ast.Assign) and any(getattr(t, "id", "") in ("_T5_KONSOLE", "_T5_FASTBOOT") for t in n.targets))]
ok(len(teile) == 3, "_spot_android und _T5_KONSOLE vorhanden")
schritte = []
def _rueck(zustand, lineage=""):
    schritte.clear()
    ns = {"os": __import__("os"), "_sys": sys, "Path": Path, "RuntimeError": RuntimeError}
    ns.update(
        _r1_step=lambda j, log, name, *a: schritte.append("schritt:" + name),
        _spot_tools=lambda *a: schritte.append("werkzeuge"),
        _spot_image=lambda *a: (schritte.append("image"), Path("/x/lineage.zip"))[1],
        _spot_state=lambda: {"zustand": zustand, "geraet": "G0"},
        _ziel_binden=lambda art, st: st,
        _r1_sh=lambda c, t=0: lineage,
        _t5_werkzeuge=lambda log: Path("/tmp/t5"),
        _spot_dir=lambda: Path("/nicht/da"),
        _r1_run=lambda cmd, t=0, env=None: (schritte.append("konsole:" + cmd[-1]), (0, "SERIAL=G0\nOK"))[1],
        _spot_env=lambda: {},
        _spot_twrp=lambda *a: schritte.append("twrp"),
        _spot_lineage=lambda job, log, img, p0, p1, daten_neu=True: schritte.append(f"lineage:{img.name}:{daten_neu}"),
        _spot_img_merken=lambda *a: schritte.append("merken"),
        _r1_einrichten=lambda j, log, a, p0, p1, art="": (schritte.append("einrichten:" + art), "Jarvis eingerichtet.")[1],
    )
    exec(compile(_ast.Module(body=teile, type_ignores=[]), "srv", "exec"), ns)
    job = {}
    return job, ns["_spot_android"](job, lambda *a: None, {"serial": "G0"})
job, msg = _rueck("keins")
ok(schritte.index("konsole:G0") < schritte.index("twrp") < schritte.index("lineage:lineage.zip:True") < schritte.index("einrichten:spot"),
   "Rückweg: TECHO5-Konsole -> TWRP -> LineageOS -> Jarvis einrichten")
ok(job.get("abbrechbar") is False and msg.startswith("Android ist zurück."), "Rückweg: ab LineageOS nicht abbrechbar, Meldung")
job, msg = _rueck("twrp")
ok(not any(x.startswith("konsole") for x in schritte) and "twrp" in schritte, "Rückweg: steht schon im TWRP, ohne Konsole")
try:
    _rueck("adb", "18.1"); ok(False, "Rückweg bei laufendem Android bricht ab")
except RuntimeError as e:
    ok("Nur Jarvis einrichten" in str(e) and "lineage:lineage.zip:True" not in schritte, "Rückweg bei laufendem Android: nichts gelöscht, Hinweis")
# Sven (27.12.): „KEINE-ANTWORT“ -> nicht ewig auf firebreak warten, keine Tasten (dunkel = Boot-ROM), klare Meldung
_alt_run = None
def _rueck_still():
    schritte.clear()
    ns = {"os": __import__("os"), "_sys": sys, "Path": Path, "RuntimeError": RuntimeError}
    ns.update(_r1_step=lambda j, log, name, *a: schritte.append("schritt:" + name), _spot_tools=lambda *a: None,
              _spot_image=lambda *a: Path("/x/lineage.zip"), _spot_state=lambda: {"zustand": "keins"}, _ziel_binden=lambda a, s: s,
              _r1_sh=lambda c, t=0: "", _t5_werkzeuge=lambda log: Path("/tmp/t5"), _spot_dir=lambda: Path("/nicht/da"), _spot_env=lambda: {},
              _r1_run=lambda cmd, t=0, env=None: (0, "SERIAL=G0\nKEINE-ANTWORT"),
              _spot_twrp=lambda *a: schritte.append("twrp"), _spot_lineage=lambda *a, **k: schritte.append("lineage"),
              _spot_img_merken=lambda *a: None, _r1_einrichten=lambda *a, **k: "")
    exec(compile(_ast.Module(body=teile, type_ignores=[]), "srv", "exec"), ns)
    ns["_spot_android"]({}, lambda *a: None, {"serial": "G0"})
try:
    _rueck_still(); ok(False, "Konsole still: Abbruch erwartet")
except RuntimeError as e:
    ok("nichts verändert" in str(e) and "Keine Tasten" in str(e) and "twrp" not in schritte, "Konsole still: klare Meldung, kein Warten auf firebreak, keine Tasten")
_k = [x for x in teile if isinstance(x, _ast.Assign) and any(getattr(t, "id", "") == "_T5_KONSOLE" for t in x.targets)][0]
_lib5 = Path("/tmp/claude-0/ext/techo5-spot/tools")
if (_lib5 / "techo5lib.py").is_file():
    import subprocess as _sp5, tempfile as _tf5, os as _os5
    with _tf5.TemporaryDirectory() as _d5:
        _d5 = Path(_d5)
        (_d5 / "k.py").write_text(_ast.literal_eval(_k.value), encoding="utf-8")
        (_d5 / "sim.py").write_text("""import sys, os
c = sys.argv[2]; n = sys.argv[0] + ".n"
k = int(open(n).read()) if os.path.exists(n) else 0
open(n, "w").write(str(k + 1))
if "UNIT-OK" in c and k >= 2: print("UNIT-OK")
elif "rebootto recovery" in c: open(sys.argv[0] + ".rb", "w").write(c)
""", encoding="utf-8")
        _r5 = _sp5.run([sys.executable, str(_d5 / "k.py"), str(_lib5), "G070"], capture_output=True, text=True, timeout=120,
                       env={**_os5.environ, "TECHO5_CONSOLE_SIM": str(_d5 / "sim.py")})
        _rb = (_d5 / "sim.py.rb").read_text() if (_d5 / "sim.py.rb").exists() else ""
        ok("OK" in _r5.stdout.split() and "&" in _rb, f"Konsole antwortet erst beim 3. Mal: wartet, dann TWRP-Neustart im Hintergrund ({_r5.stdout.strip()[-80:]})")
else:
    print("--   Konsolen-Probe übersprungen (techo5-spot fehlt)")
# Sven (24.12.): WLAN per USB auf den Spot mit TECHO5 (wie tools/show-wifi.py), ohne Echo mit nachgebauter Konsole
import hashlib as _hl, os as _os, subprocess as _sp, tempfile as _tf
_n = [x for x in baum.body if isinstance(x, _ast.Assign) and any(getattr(t, "id", "") == "_T5_WLAN" for t in x.targets)]
ok(len(_n) == 1, "_T5_WLAN vorhanden")
_lib = Path("/tmp/claude-0/ext/techo5-spot/tools")
if len(_n) == 1 and (_lib / "techo5lib.py").is_file():
    with _tf.TemporaryDirectory() as _d:
        _d = Path(_d)
        (_d / "w.py").write_text(_ast.literal_eval(_n[0].value).replace("time.sleep(20)", "time.sleep(0)"), encoding="utf-8")
        (_d / "pw.txt").write_text("geheimespasswort", encoding="utf-8")
        (_d / "sim.py").write_text("""import sys, os
c = sys.argv[2]; st = sys.argv[0] + ".st"
if "UNIT-OK" in c: print("UNIT-OK")
elif "WIFI-OK" in c: open(st, "w").write(c); print("WIFI-OK")
elif "ip -4 addr" in c: print("192.168.1.77" if os.path.exists(st) else "\\nwifi: not associated")
""", encoding="utf-8")
        _env = {**_os.environ, "TECHO5_CONSOLE_SIM": str(_d / "sim.py")}
        _r = _sp.run([sys.executable, str(_d / "w.py"), str(_lib), "G070", "Lucky_Camp", str(_d / "pw.txt"), "1"], capture_output=True, text=True, env=_env, timeout=60)
        ok(_r.returncode == 4 and "NICHT-IM-WLAN" in _r.stdout, "WLAN-Prüfung: nicht im WLAN wird erkannt, nichts geschrieben")
        _r = _sp.run([sys.executable, str(_d / "w.py"), str(_lib), "G070", "Lucky_Camp", str(_d / "pw.txt"), "0"], capture_output=True, text=True, env=_env, timeout=60)
        _cmd = (_d / "sim.py.st").read_text() if (_d / "sim.py.st").exists() else ""
        _psk = _hl.pbkdf2_hmac("sha1", b"geheimespasswort", b"Lucky_Camp", 4096, 32).hex()
        ok(_r.returncode == 0 and "IP=192.168.1.77" in _r.stdout, "WLAN eintragen: Echo verbindet sich, IP gemeldet")
        ok(_psk in _cmd and b"Lucky_Camp".hex() in _cmd and "geheimespasswort" not in _cmd and "/data/techo5-linux/wpa_supplicant.conf" in _cmd,
           "Nur der WPA-Schlüssel geht auf den Echo, nie das Passwort")
else:
    print("HINWEIS: techo5-spot nicht geklont, Konsolen-Test übersprungen")
ok('aktion: "t5_wlan"' in html and 'data-act="spot-t5-wlan"' in html, "Fenster: WLAN über USB eintragen")
ok('if a == "t5_wlan"' in srv and 'action == "spot_t5_wlan"' in srv, "Server: Aktion WLAN über USB")
_um2 = srv[srv.index("def _spot_techo5(job"):srv.index("def _spot_techo5(job") + 6000]
ok("_t5_wlan_sicher(" in _um2 and "nur_pruefen=True" in srv[srv.index("def _t5_wlan_sicher("):][:1500], "Nach dem Umbau prüft Jarvis das WLAN und trägt es sonst ein")
ad = json.loads((ROOT / "techo5-addon" / "addon.json").read_text(encoding="utf-8"))
ok(ad["root"] is False and ad["id"] == "jarvis" and "screen.face" in ad["capabilities"], "addon.json: ohne root, Gesicht")
go = (ROOT / "techo5-addon" / "main.go").read_text(encoding="utf-8")
erlaubt = set(re.findall(r'"([a-z]+(?:\.[a-z]+)?)": true', go))
gebraucht = {"scene.set", "image.put", "turn.frame", "turn.pack", "skin.pack", "volume.set", "speak", "awake.hold", "device.status"}
ok(gebraucht <= erlaubt, f"Brücke reicht alle Aufträge des Servers weiter ({sorted(gebraucht - erlaubt)})")

print()
if FEHLER:
    print(f"{len(FEHLER)} Fehler")
    sys.exit(1)
print("Alles gut.")
