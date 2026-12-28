"""Raspberry Pi: SD-Karte über Jarvis beschreiben. Kein Pi, keine Karte und kein Netz nötig.

1. Kartenauswahl (Windows/Linux): Systemplatte, feste/externe Festplatten, NVMe, eMMC und eingehängte Speicher kommen nie in die Liste.
2. Schreiben auf eine nachgebaute Karte (Datei): Inhalt, Prüfung, Anfang zuletzt, WLAN + Jarvis-Zugang in jarvis.txt,
   Fehler (falsche Prüfsumme, defekte Karte, Abbruch) lassen die Karte leer statt halb startfähig.
3. Server: Ziel wählen, WLAN merken, Rückfrage, Fortschritt, Sprache, Image-Wahl je Pi.
4. Leichter Knoten (alte Pis): meldet sich direkt am Server, führt die Knoten-Aktionen ohne HUD-Dienst aus.
Aufruf: python tests/pi_sd_test.py
"""
import asyncio
import hashlib
import importlib.util
import json
import lzma
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass
ROOT = Path(__file__).resolve().parent.parent
TMP = Path(tempfile.mkdtemp(prefix="pi-sd-"))
fehler = []


def check(ok, msg):
    print(("OK   " if ok else "FEHL ") + msg, flush=True)
    if not ok:
        fehler.append(msg)


def laden(name, pfad):
    sp = importlib.util.spec_from_file_location(name, pfad)
    m = importlib.util.module_from_spec(sp)
    sp.loader.exec_module(m)
    return m


sd = laden("jarvis_sd", ROOT / "server/hud/assets/jarvis_sd.py")
GB = 10**9


# ------------------------------------------------------------------ 1) Kartenauswahl
def win(**k):
    return {"nr": 2, "name": "Generic- SD/MMC USB Device", "groesse": 31914983424, "bus": "USB", "boot": False, "system": False, "ro": False,
            "medium": "Removable Media", "faehig": [3, 4, 7], "pnp": "USBSTOR\\DISK&VEN_GENERIC\\1", "lw": [{"b": "E", "n": "KAMERA"}], **k}


def test_auswahl():
    f = lambda *d: sd.filter_windows({"sys": "C:", "disks": list(d)})  # noqa: E731
    r = f(win())
    check(len(r) == 1 and r[0]["gb"] == "32 GB" and "KAMERA" in r[0]["text"] and r[0]["sd"], f"Windows: SD-Karte im USB-Leser: {r}")
    check(len(sd.filter_windows({"sys": "C:", "disks": win()})) == 1, "Windows: einzelnes Laufwerk (ohne Liste)")
    nie = {"Systemplatte": dict(boot=True), "Startplatte": dict(system=True), "NVMe": dict(bus="NVMe"), "SATA": dict(bus="SATA"),
           "externe USB-Festplatte": dict(medium="External hard disk media", faehig=[3, 4]), "feste USB-Platte": dict(medium="Fixed hard disk media"),
           "ohne Wechselmedium": dict(faehig=[3, 4]), "enthält C:": dict(lw=[{"b": "C", "n": ""}]), "leeres Fach": dict(groesse=0),
           "4-TB-Platte": dict(groesse=4 * 10**12), "ohne Kennung": dict(pnp=""), "Angabe fehlt": dict(boot=None)}
    for n, k in nie.items():
        check(f(win(**k)) == [], f"Windows: nie anbieten: {n}")
    check(f(win(ro=True))[0]["gesperrt"], "Windows: Schreibschutz erkannt")
    check(f(win(bus="SD", name="SD", lw=None))[0]["laufwerke"] == [], "Windows: eingebauter SD-Leser, leere Karte")

    def li(**k):
        return {"name": "sdb", "size": 63864569856, "type": "disk", "tran": "usb", "rm": True, "ro": False, "mountpoint": None, "label": None,
                "model": "STORAGE DEVICE", "vendor": "Generic", "serial": "123", "children": [{"name": "sdb1", "type": "part", "mountpoint": "/media/u/X", "label": "X"}], **k}
    g = lambda *d, root=(), typ="SD": sd.filter_linux({"blockdevices": list(d)}, set(root), lambda n: typ)  # noqa: E731
    r = g(li())
    check(len(r) == 1 and r[0]["gb"] == "64 GB" and r[0]["id"].startswith("lin|sdb|123|"), f"Linux: Karte im USB-Leser: {r}")
    check(len(g(li(name="mmcblk0", tran=None, rm=False, children=[]))) == 1, "Linux: eingebauter SD-Leser")
    check(g(li(name="mmcblk0", tran=None, children=[]), typ="MMC") == [], "Linux: nie anbieten: eMMC")
    check(g(li(), root=["sdb"]) == [], "Linux: nie anbieten: Laufwerk des Systems")
    kind = lambda m, t="part": [{"name": "sdb1", "type": "part", "children": [{"name": "x", "type": t, "mountpoint": m}]}]  # noqa: E731
    for n, k in {"eingehängt als /": dict(children=kind("/")), "Auslagerung": dict(children=kind("[SWAP]")), "/home": dict(children=kind("/home")),
                 "verschlüsselt": dict(children=kind(None, "crypt")), "nicht wechselbar": dict(rm=False), "SATA": dict(tran="sata"),
                 "NVMe": dict(name="nvme0n1"), "Loop": dict(type="loop")}.items():
        check(g(li(**k)) == [], f"Linux: nie anbieten: {n}")
    if os.name != "nt":
        check(isinstance(sd._linux_root(), set), f"Linux: Laufwerke dieses Rechners: {sd._linux_root()}")


# ------------------------------------------------------------------ 2) Schreiben
def fat_bauen(mb, txt, fat32=True):
    """Kleines FAT mit JARVIS.TXT, ohne fremde Werkzeuge (läuft auch unter Windows)."""
    sek, spc, res, nfat = 512, 1 if fat32 else 4, 32 if fat32 else 1, 2
    n = mb * 2048
    fatsz = 1024 if fat32 else 64
    root = 0 if fat32 else 512
    b = bytearray(n * sek)
    b[0:3] = b"\xeb\x58\x90"
    struct.pack_into("<HBHBHH", b, 11, sek, spc, res, nfat, root, 0)
    b[21] = 0xF8
    struct.pack_into("<HH", b, 24, 32, 64)
    struct.pack_into("<H", b, 22, 0 if fat32 else fatsz)
    struct.pack_into("<I", b, 32, n)
    if fat32:
        struct.pack_into("<I", b, 36, fatsz)
        struct.pack_into("<I", b, 44, 2)
    b[510:512] = b"\x55\xaa"
    daten = (res + nfat * fatsz) * sek + root * 32
    cl = sek * spc
    kette = {2: None, 5: 9, 9: 12, 12: 13, 13: None} if fat32 else {5: 9, 9: None}   # Datei zerstückelt
    for i in range(nfat):
        o = (res + i * fatsz) * sek
        for c, z in kette.items():
            struct.pack_into("<I" if fat32 else "<H", b, o + c * (4 if fat32 else 2), z if z else (0x0FFFFFFF if fat32 else 0xFFFF))
    wurzel = daten if fat32 else daten - root * 32
    e = bytearray(64)
    e[0:11] = b"CONFIG  TXT"
    e[32:43] = b"JARVIS  TXT"
    e[43] = 0x20
    struct.pack_into("<H", e, 32 + 26, 5)
    struct.pack_into("<I", e, 32 + 28, len(txt))
    b[wurzel:wurzel + 64] = e
    i, c = 0, 5
    while c:
        b[daten + (c - 2) * cl:daten + (c - 2) * cl + len(txt[i:i + cl])] = txt[i:i + cl]
        i, c = i + cl, kette.get(c)
    return bytes(b)


def image(fat32=True):
    boot = fat_bauen(4, (ROOT / "pi/jarvis.txt").read_bytes()[:1900], fat32)
    kopf = bytearray(sd.MIB)
    kopf[450] = 0x0C if fat32 else 0x0E
    struct.pack_into("<II", kopf, 454, 2048, len(boot) // 512)
    kopf[510:512] = b"\x55\xaa"
    return bytes(kopf) + boot + os.urandom(3 * sd.MIB) + b"\0" * (5 * sd.MIB) + b"ENDE" * 256


KONF = {"NAME": "Jarvis-Pi 1", "WLAN_NAME": 'Mein "Netz" #1', "WLAN_PASSWORT": " geheim=ü€ ", "WLAN_LAND": "DE", "JARVIS_ADRESSE": "https://jarvis.example:8443",
        "JARVIS_PASSWORT": "p'w\"", "FINGERABDRUCK": "AB:" * 31 + "CD"}


def test_schreiben():
    img = image()
    xz = lzma.compress(img[:7 * sd.MIB]) + lzma.compress(img[7 * sd.MIB:])   # zwei Teile hintereinander
    ein = lzma.compress(img)
    sha = hashlib.sha256(xz).hexdigest()
    check(sd.xz_groesse(ein[-65536:]) == len(img), "Größe aus dem Dateiende gelesen")
    check(sd.xz_groesse(b"x" * 100) == 0, "keine xz-Datei: Größe unbekannt")
    p = TMP / "karte.img"

    def frisch():
        p.write_bytes(b"\xee" * (20 * sd.MIB))
        return sd.DateiZiel(str(p), excl=False)

    def teile(b, stop=lambda: False):
        for i in range(0, len(b), 100_000):
            if stop():
                raise sd.Abbruch
            yield b[i:i + 100_000]
    kt = sd.konfig_text(KONF)
    stand = []
    z = frisch()
    r = sd.aufspielen(z, teile(xz), sha, len(img), kt, lambda s, pr, a=False: stand.append((s, pr)))
    z.zu()
    d = p.read_bytes()
    check(r["bytes"] == len(img) and d[:sd.MIB] == img[:sd.MIB] and d[5 * sd.MIB:len(img)] == img[5 * sd.MIB:], "Image vollständig auf der Karte")
    check([s for i, (s, _p) in enumerate(stand) if not i or stand[i - 1][0] != s][-4:] == ["Karte fertig schreiben", "Karte prüfen", "WLAN und Jarvis-Zugang eintragen", "Karte auswerfen"]
          and all(a[1] <= b[1] + 0.01 for a, b in zip(stand, stand[1:])), f"Fortschritt läuft vorwärts: {stand[-1]}")
    f = sd.Fat(lambda o, n: d[o:o + n], None, sd.boot_start(d))
    check(f.inhalt(sd.JARVIS_TXT).rstrip() == kt.rstrip(), "jarvis.txt auf der Karte ausgefüllt")
    # kürzer als die Vorlage: Größe muss trotzdem zur Clusterkette passen (sonst meldet fsck einen Fehler)
    kurz = bytearray(d)
    fk = sd.Fat(lambda o, n: bytes(kurz[o:o + n]), lambda o, b: kurz.__setitem__(slice(o, o + len(b)), b), sd.boot_start(d))
    n = len(fk.kette(struct.unpack("<H", fk.eintrag(sd.JARVIS_TXT)[1][26:28])[0]))
    fk.ersetzen(sd.JARVIS_TXT, b"NAME=x\r\n")
    g = struct.unpack("<I", fk.eintrag(sd.JARVIS_TXT)[1][28:32])[0]
    check(n > 1 and (n - 1) * fk.cl < g <= n * fk.cl and fk.inhalt(sd.JARVIS_TXT).strip() == b"NAME=x", f"kurzer Text passt zur Clusterkette ({n} Cluster, {g} Bytes)")
    if shutil.which("mtype"):
        (TMP / "boot.img").write_bytes(d[sd.MIB:5 * sd.MIB])
        t = subprocess.run(["mtype", "-i", str(TMP / "boot.img"), "::jarvis.txt"], capture_output=True)
        check(t.stdout.rstrip() == kt.rstrip(), f"fremdes Programm (mtools) liest dieselbe Datei {t.stderr[:100]}")
    if os.name != "nt":
        ks = laden("knoten_setup", ROOT / "client/knoten_setup.py")
        (TMP / "jarvis.txt").write_bytes(kt)
        ks.BOOT_TXT = [TMP / "jarvis.txt"]
        got = ks.read_txt()
        check({k: got.get(k) for k in KONF} == KONF, f"Der Pi liest genau die eingetragenen Werte: {got}")

    img16 = image(False)
    z = frisch()
    sd.aufspielen(z, teile(lzma.compress(img16)), "", len(img16), kt)
    z.zu()
    d = p.read_bytes()
    check(sd.Fat(lambda o, n: d[o:o + n], None, sd.boot_start(d)).inhalt(sd.JARVIS_TXT).rstrip() == kt.rstrip(), "auch mit FAT16")

    def scheitert(was, text, **k):
        z = frisch()
        if k.get("defekt"):
            lesen = z.lesen
            z.lesen = lambda o, n: (b"\x01" + lesen(o, n)[1:]) if o >= 5 * sd.MIB else lesen(o, n)
        try:
            sd.aufspielen(z, teile(k.get("xz", xz), k.get("stop2", lambda: False)), k.get("sha", sha), len(img), k.get("konf", kt), stop=k.get("stop", lambda: False))
            check(False, f"{was}: hätte abbrechen müssen")
        except (RuntimeError, sd.Abbruch) as exc:
            check(text in str(exc), f"{was}: {exc}")
        z.zu()
        return p.read_bytes()[:512]
    leer = b"\0" * 512
    check(scheitert("falsche Prüfsumme", "Prüfsumme", sha="0" * 64) == leer, "… Karte bleibt leer")
    check(scheitert("defekte Karte", "defekt oder gefälscht", defekt=True) == leer, "… Karte bleibt leer")
    check(scheitert("beschädigtes Image", "beschädigt", xz=xz[:3_000_000] + b"\0" * 1000 + xz[3_001_000:]) == leer, "… Karte bleibt leer")
    check(scheitert("abgeschnittenes Image", "unvollständig", xz=ein[:-5000]) == leer, "… Karte bleibt leer")
    check(scheitert("zu lange Werte", "passen nicht", konf=b"x" * 9000) == leer, "… Karte bleibt leer")
    n = [0]

    def nach_drei():
        n[0] += 1
        return n[0] > 3
    check(scheitert("Abbruch beim Schreiben", "", stop=nach_drei) in (leer, b"\xee" * 512), "… Karte leer oder unberührt")
    check(scheitert("kein Image", "Boot-Partition", xz=lzma.compress(b"hallo" * 10**6)) == b"\xee" * 512, "… Karte unberührt")
    try:
        sd.konfig_text({"WLAN_NAME": "a\nJARVIS_ADRESSE=x"})
        check(False, "Zeilenumbruch in Werten")
    except RuntimeError as exc:
        check("Zeilenumbruch" in str(exc), "Zeilenumbruch in Werten abgelehnt")


def test_ablauf():
    """start() bis fertig mit echtem zweiten Prozess (ohne Admin-Rechte, Karte = Datei)."""
    img = image()
    xz = lzma.compress(img)
    q = TMP / "i.xz"
    q.write_bytes(xz)
    ziel = TMP / "karte2.img"
    ziel.write_bytes(b"\xee" * (20 * sd.MIB))
    kn = {"id": f"lin|{ziel.name}|1|{4 * GB}", "name": "Test", "groesse": 4 * GB, "gb": "4 GB", "bus": "SD", "laufwerke": [], "sd": True, "gesperrt": "", "text": "Test, 4 GB"}
    helfer = TMP / "schreiber.py"
    helfer.write_text(f"""import sys, importlib.util as u
s=u.spec_from_file_location('m',{str(ROOT / 'server/hud/assets/jarvis_sd.py')!r}); m=u.module_from_spec(s); s.loader.exec_module(m)
m.IS_WIN=False; m.karten=lambda: [{kn!r}]; m._linux_aushaengen=lambda n: None
D=m.DateiZiel; m.DateiZiel=lambda p: D({str(ziel)!r}, False); m.shutil.which=lambda n: None
sys.exit(m._schreiber(sys.argv[1]))""", encoding="utf-8")
    alt = sd.karten, sd._starten, sd._image_holen
    auftraege = []

    def starten(pa):
        auftraege.append(pa)
        if os.name != "nt":
            check(oct(pa.stat().st_mode)[-3:] == "600", "Auftrag mit Passwörtern nur für den Benutzer lesbar")
        sd._job["proc"] = subprocess.Popen([sys.executable, str(helfer), str(pa)])
    sd.karten, sd._starten = lambda: [kn], starten
    sd._image_holen = lambda j, x: {"datei": str(q), "groesse": len(xz), "sha256": x["sha256"]}
    quelle = {"url": "https://github.com/Kirakodo/x", "groesse": len(xz), "sha256": hashlib.sha256(xz).hexdigest()}

    def warten():
        end = time.time() + 60
        while time.time() < end and not sd.stand().get("fertig"):
            time.sleep(0.1)
        return sd.stand()
    try:
        sd.start(kn["id"], quelle, KONF)
        try:
            sd.start(kn["id"], quelle, KONF)
            check(False, "zweiter Start gleichzeitig")
        except RuntimeError as exc:
            check("schon eine Karte" in str(exc), "nur eine Karte gleichzeitig")
        s = warten()
        check(s.get("ok") and s["prozent"] == 100, f"Ablauf bis fertig: {s}")
        check(not auftraege[0].exists() and not auftraege[0].parent.exists(), "Auftrag mit Passwörtern danach gelöscht")
        check("geheim" not in json.dumps(s), "keine Passwörter im Fortschritt")
        sd.start(kn["id"], {**quelle, "sha256": "0" * 64}, KONF)
        s = warten()
        check(s["ok"] is False and "Prüfsumme" in s["meldung"], f"Fehler kommt an: {s['meldung']}")
        sd._starten = lambda pa: (_ for _ in ()).throw(RuntimeError("Die Windows-Abfrage wurde abgelehnt. Es wurde nichts gelöscht."))
        sd.start(kn["id"], quelle, KONF)
        check("abgelehnt" in warten()["meldung"], "abgelehnte Admin-Abfrage wird gemeldet")
        sd.karten = lambda: []
        try:
            sd.start(kn["id"], quelle, KONF)
            check(False, "fehlende Karte")
        except RuntimeError as exc:
            check("nicht mehr da" in str(exc), "Karte weg: kein Start")
    finally:
        sd.karten, sd._starten, sd._image_holen = alt



# ------------------------------------------------------------------ 3) Server + Gerät
def hud():
    t = Path(tempfile.mkdtemp(prefix="hud-pi-"))
    shutil.copy2(ROOT / "server/hud/hud_server.py", t / "hud_server.py")
    (t / "assets").mkdir()
    shutil.copy2(ROOT / "server/hud/assets/jarvis_sd.py", t / "assets/jarvis_sd.py")
    (t / "autoupdate.flag").write_text("0", encoding="ascii")
    for k in [k for k in os.environ if k.startswith(("JARVIS_", "OPENJARVIS_"))]:
        os.environ.pop(k)
    os.environ["HF_HUB_OFFLINE"] = "1"
    os.chdir(t)
    sys.path.insert(0, str(t))
    import hud_server
    return hud_server


async def test_server():
    h = hud()
    h._db_init()
    h._p3_init()
    for f in ("_listen_init", "_notes_init", "_thoughts_init", "_as_init", "_meet_init"):
        getattr(h, f)()

    def da():
        n = time.time()
        h._devices.clear()
        h._devices.update({"pc1": {"seen": n, "mode": "pc", "name": "Büro-PC", "art": ""}, "handy": {"seen": n, "mode": "app", "name": "Handy", "art": ""},
                           "knoten-a1b2c3d4e5f6": {"seen": n, "mode": "pc", "name": "Alter-Pi", "art": "knoten", "leicht": True}})
    da()
    check(h._pc_target("handy") == "pc1" and h._knoten_ids(voll=True) == [] and len(h._knoten_ids()) == 1, "leichter Knoten bekommt keine PC-Aufträge")
    h._devices.pop("pc1")
    check(h._pc_target("handy") == "", "nur ein leichter Knoten da: kein PC-Ziel")
    da()
    m = {"Pi 4": "pi4", "Raspberry Pi 5": "pi5", "pi vier": "pi4", "Zero 2 W": "zero2", "Pi Zero W": "zerow", "zero": "zero", "Pi 3 A+": "pi3a", "Pi 3 B+": "pi3",
         "Raspberry 1": "pi1", "Pi 400": "pi4", "zero2": "zero2", "Flash die SD-Karte": "", "Pi 7": ""}
    check(all(h._pi_modell(k) == v for k, v in m.items()), f"Pi-Modelle erkannt: { {k: h._pi_modell(k) for k in m} }")
    a, b = win(), win(nr=3, name="Mass Storage", groesse=63864569856, pnp="USB\\2", lw=[{"b": "F", "n": ""}])
    karten = {"l": sd.filter_windows({"sys": "C:", "disks": [a]})}
    rufe, stand = [], {"i": 0}

    async def pc(dev, action, args, timeout=25.0, target=""):
        rufe.append((action, args, target))
        if action == "sd_karten":
            return {"karten": karten["l"], "wlan": karten.get("wlan", "PC-Netz"), "os": "windows"}
        if action == "sd_start":
            return {"job": "j1"}
        if action == "sd_stand":
            stand["i"] += 1
            return {"id": "j1", "schritt": "Karte beschreiben", "prozent": 40, "fertig": False} if stand["i"] < 2 else {"id": "j1", "prozent": 100, "fertig": True, "ok": True, "schritt": "Fertig"}
        return {"meldung": "Wird abgebrochen."}
    h.pc_call = pc
    images = []

    async def img(d):
        images.append(d)
        return {"url": "https://github.com/Kirakodo/x/" + d, "groesse": 5, "sha256": "a" * 64}
    h._pi_image = img
    sagt = []
    h.announce = lambda t, *a, **k: sagt.append(t)

    async def warte():
        for _ in range(100):
            await asyncio.sleep(0.1)
            if not h._pi_srv["watch"] and (h._pi_srv["job"] or {}).get("fertig"):
                return
    r = await h.phase2_intent("Flash die SD-Karte für den Pi 4", "handy")
    check(r and "E: KAMERA" in r.get("say", "") and "löschen" in r["say"] and not any(x[0] == "sd_start" for x in rufe), f"Sprache: fragt vorher und nennt die Karte: {r and r.get('say')}")
    karten["l"] = sd.filter_windows({"sys": "C:", "disks": [b]})   # Karte getauscht, bevor „Ja“ kommt
    tool = {"modell": "pi4", "karte": sd.filter_windows({"sys": "C:", "disks": [a]})[0]["id"]}
    r = await h._t_pi_beschreiben(tool, {"dev": "handy"})
    st = [x for x in rufe if x[0] == "sd_start"]
    check(all("DISK&VEN_GENERIC" in x[1]["karte"] for x in st), f"getauschte Karte wird nie genommen: {r}")
    h._pi_srv["job"] = None
    h._kv_set("pi_namen", [])
    h._pi_srv["watch"] = False
    rufe.clear()
    stand["i"] = 0
    karten["l"] = sd.filter_windows({"sys": "C:", "disks": [a]})
    await h.pi_suchen("handy")
    r = await h.pi_start("handy", "", "pi4")
    x = next(x for x in rufe if x[0] == "sd_start")
    check(x[2] == "pc1" and x[1]["wlan"] == {"vom_pc": True} and x[1]["name"] == "Jarvis-Pi 1" and images[-1] == h._PI64, f"Start am PC mit dessen WLAN, Name automatisch: {x[1]}")
    check("passwor" not in json.dumps(x[1]).lower(), "Jarvis-Zugang geht nicht über die Leitung")
    try:
        await h.pi_start("handy", "", "pi4")
        check(False, "zweiter Auftrag")
    except RuntimeError as exc:
        check("schon eine Karte" in str(exc), "nur ein Auftrag gleichzeitig")
    await warte()
    check(any("„Jarvis-Pi 1“ ist fertig" in t for t in sagt) and "fertig" in h.pi_status_text(), f"meldet sich, wenn die Karte fertig ist: {sagt[-1:]}")
    check(h._pi_name() == "Jarvis-Pi 2", "nächster Name")
    # WLAN merken, alter Pi, Kabel
    for mod, wl, soll in (("zero", dict(wlan="neu", ssid="Heim", passwort="geheim99"), {"ssid": "Heim", "passwort": "geheim99"}), ("pi1", {}, {"ssid": "Heim", "passwort": "geheim99"}),
                          ("pi2", dict(wlan="kein"), {})):
        rufe.clear()
        stand["i"] = 0
        await h.pi_suchen("handy")
        r = await h.pi_start("handy", "E:", mod, **wl)
        x = next(x for x in rufe if x[0] == "sd_start")
        check(x[1]["wlan"] == soll and images[-1] == h._PI32 and "Leichte Version" in r["meldung"] and "WLAN-Stick" in r["meldung"], f"{mod}: 32 Bit, WLAN {soll}, sagt was nicht geht")
        await warte()
    # zwei Karten: nachfragen (Geräte zählen nur 20 s nach der letzten Meldung als offen, auf langsamen Runnern dauerte es bis hier länger)
    for v in h._devices.values():
        v["seen"] = time.time()
    karten["l"] = sd.filter_windows({"sys": "C:", "disks": [a, b]})
    r = await h.phase2_intent("Jarvis, flaschen wir mal die Speicherkarte", "handy")
    check(r and r.get("say") == h.PI_FRAGE, f"ohne Modell: fragt nach dem Pi: {r and r.get('say')}")
    r = await h.phase2_intent("Zero 2 W", "handy")
    check(r and "2 Karten" in r["say"] and "Welche" in r["say"], f"zwei Karten: fragt welche: {r and r.get('say')}")
    r = await h.phase2_intent("Laufwerk F", "handy")
    check(r and "Mass Storage" in r["say"] and "Zero 2 W" in r["say"], f"richtige Karte in der Rückfrage: {r and r.get('say')}")
    for t in ("Flash das ThinkKira M5", "Was ist ein Raspberry Pi?", "Bestell eine SD-Karte für den Pi", "Wie spät ist es?", "Flash den Rabbit R1 am Pi"):
        check(await h.pi_nl(t, "handy") is None, f"nicht gemeint: {t}")
    karten["l"] = []
    r = await h.phase2_intent("Flash die SD-Karte für den Pi 5", "handy")
    check(r and "keine SD-Karte" in r["say"], f"keine Karte: {r and r.get('say')}")
    # Fenster
    from fastapi.testclient import TestClient
    c = TestClient(h.app)
    g = c.get("/j/pi", headers={"X-Jarvis-Device": "handy"}).json()
    check(len(g["modelle"]) == len(h.PI_MODELLE) and g["wlan_gemerkt"] == "Heim" and "geheim99" not in json.dumps(g), "Fenster-Daten ohne Passwort")
    da()
    check(c.post("/j/pi", json={"aktion": "start", "modell": "pi4"}, headers={"X-Jarvis-Device": "handy"}).json().get("fehler"), "Start ohne Karte abgelehnt")

    # ---- am Gerät ----
    base = Path(h.HERE).parent
    (base / "remote.json").write_text(json.dumps({"url": "https://jarvis.example:8443", "password": "pw1", "fingerprint": "AB:CD"}), encoding="utf-8")
    try:
        mod = h._sd()
        got = {}
        mod.start = lambda k, q, konf, direkt=False: got.update(k=k, konf=konf, direkt=direkt) or {"job": "x"}
        h._rv_wlan_pc = lambda: {"ssid": "PC-Netz", "passwort": "pcpw"}
        r = h._pc_do("sd_start", {"karte": "win|2|x|1", "quelle": {}, "name": "Keller", "wlan": {"vom_pc": True}})
        check(r == {"job": "x"} and got["konf"] == {"NAME": "Keller", "WLAN_NAME": "PC-Netz", "WLAN_PASSWORT": "pcpw", "WLAN_LAND": "DE", "JARVIS_ADRESSE": "https://jarvis.example:8443",
                                                    "JARVIS_PASSWORT": "pw1", "FINGERABDRUCK": "AB:CD"}, f"WLAN und Jarvis-Zugang vom Gerät selbst: {got}")
        h._rv_wlan_pc = lambda: {"ssid": "Firma", "passwort": ""}
        check("WLAN-Passwort" in h._pc_do("sd_start", {"wlan": {"vom_pc": True}}).get("fehler", ""), "WLAN-Passwort nicht lesbar: klare Meldung statt Karte ohne WLAN")
        (base / "remote.json").write_text(json.dumps({"url": "https://127.0.0.1:8443", "password": "pw1"}), encoding="utf-8")
        check("localhost" in h._pc_do("sd_start", {"wlan": {}}).get("fehler", ""), "Adresse localhost abgelehnt")
    finally:
        (base / "remote.json").unlink()
    vf = h.VERSION_FILE
    vf.write_text("x", encoding="ascii")
    h.HEADLESS = True
    check(h._knoten_update_pause(), "Knoten: höchstens ein Update am Tag")
    os.utime(vf, (time.time() - 90000,) * 2)
    check(not h._knoten_update_pause(), "Knoten: nach einem Tag wieder")
    h.HEADLESS = False
    check(not h._knoten_update_pause(), "PC: Updates wie bisher")


# ------------------------------------------------------------------ 4) Pi: Einrichtung und leichter Knoten
def test_pi():
    if os.name == "nt":
        return
    ks = laden("ks2", ROOT / "client/knoten_setup.py")
    d = Path(tempfile.mkdtemp())
    ks.BOOT_TXT = [d / "jarvis.txt"]
    (d / "jarvis.txt").write_bytes(sd.konfig_text(KONF))
    fertig, erg = [], ["Jarvis-Server nicht erreichbar (Router startet)", "Jarvis-Server nicht erreichbar", ""]
    ks.configured = lambda: bool(fertig)
    ks.hotspot_benutzt = ks.hotspot_active = lambda: False
    ks.online = lambda: True
    ks.hotspot_off = lambda: None
    ks.serve_setup = lambda: None
    n = []

    def apply(c, w=0):
        n.append(c)
        e = erg.pop(0)
        if not e:
            fertig.append(1)
        return e
    ks.apply = apply
    ks.dienst(pause=0.02, nochmal=0.05)
    check(len(n) == 3 and not ks.read_txt().get("WLAN_PASSWORT"), "Pi versucht es weiter, bis der Server da ist, und löscht dann die Passwörter")
    cmds = []
    ks2 = laden("ks3", ROOT / "client/knoten_setup.py")

    def run(cmd, timeout=30):
        cmds.append(cmd)
        return 0, "eth0:ethernet\nwlan1:wifi" if "DEVICE,TYPE" in cmd else ""
    ks2.run = run
    ks2.shutil = type("S", (), {"which": staticmethod(lambda n: "/usr/bin/" + n)})
    check(ks2.wlan_connect("Netz", "pw123456", "DE"), "WLAN eingerichtet")
    add = next(c for c in cmds if "add" in c)
    check(add[add.index("ifname") + 1] == "*" and add[add.index("connection.autoconnect-retries") + 1] == "0", "WLAN gilt für eingebautes WLAN und Stick, verbindet sich immer wieder")
    # leichter Knoten: Update nur mit Probelauf, nur geänderte Dateien
    home = Path(tempfile.mkdtemp())
    la = home / ".openjarvis/launcher"
    la.mkdir(parents=True)
    for f in ("knoten.py", "knoten_setup.py", "knoten_leicht.py"):
        shutil.copy2(ROOT / "client" / f, la / f)
    alt = os.environ.get("HOME")
    os.environ["HOME"] = str(home)
    try:
        kl = laden("kl", la / "knoten_leicht.py")
        check(kl.leicht(), "ohne HUD-Dienst: leichte Version")
        holen = lambda sha, p: (ROOT / p).read_bytes()  # noqa: E731
        check(kl.update("1" * 40, holen) == 1 and kl._stand() == "1" * 40, "Update schreibt nur, was sich geändert hat")
        check(kl.update("2" * 40, holen) == 0, "gleicher Inhalt: nichts geschrieben")
        kaputt = lambda sha, p: b"def x(:" if p.endswith("knoten.py") else holen(sha, p)  # noqa: E731
        try:
            kl.update("3" * 40, kaputt)
            check(False, "kaputtes Update")
        except RuntimeError as exc:
            check("der alte bleibt" in str(exc) and kl._stand() == "2" * 40 and (la / "knoten.py").read_bytes() == holen("", "client/knoten.py"), "kaputtes Update: alter Stand bleibt")
        r = kl.ausfuehren("esp_flash", {})
        check("leichte Version" in r.get("fehler", ""), "nicht unterstützt: klare Meldung")
        kn = laden("kn", la / "knoten.py")
        kn.logs_ins_ram()
        kn.log("hallo")
        check((la / "knoten.log").is_symlink() and "hallo" in (la / "knoten.log").read_text(encoding="utf-8"), "Protokoll liegt im Arbeitsspeicher")
    finally:
        os.environ["HOME"] = alt or ""
        shutil.rmtree("/dev/shm/jarvis-logs", ignore_errors=True)


test_auswahl()
test_schreiben()
test_ablauf()
test_pi()
asyncio.run(test_server())
print()
if fehler:
    print(f"{len(fehler)} FEHLER:", *fehler, sep="\n  ")
print("Alles OK" if not fehler else "", flush=True)
os._exit(1 if fehler else 0)
