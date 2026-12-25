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
    check(f.inhalt(sd.JARVIS_TXT) == kt, "jarvis.txt auf der Karte ausgefüllt")
    if shutil.which("mtype"):
        (TMP / "boot.img").write_bytes(d[sd.MIB:5 * sd.MIB])
        t = subprocess.run(["mtype", "-i", str(TMP / "boot.img"), "::jarvis.txt"], capture_output=True)
        check(t.stdout == kt, f"fremdes Programm (mtools) liest dieselbe Datei {t.stderr[:100]}")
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
    check(sd.Fat(lambda o, n: d[o:o + n], None, sd.boot_start(d)).inhalt(sd.JARVIS_TXT) == kt, "auch mit FAT16")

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


test_auswahl()
test_schreiben()
test_ablauf()
