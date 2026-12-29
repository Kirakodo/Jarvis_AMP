"""Alte Handys per USB in den Jarvis-Cluster holen. Läuft am PC oder Raspberry Pi, an dem das Handy steckt (hud_server.py ruft es auf).

Drei Wege:
  einrichten  Helfer-App aufs vorhandene Android spielen. Löscht nichts, geht mit jedem Android ab 7.
  leeren      Alles löschen (Werkseinstellungen), danach zeigt das Handy nur noch die Konsole. Geht mit jedem Android ab 7, Samsungs System bleibt.
  umflashen   Alles löschen und die Jarvis-Firmware aufspielen: LineageOS plus ein kleines Paket (jarvis_firmware/), das alles Unnötige entfernt
              und die Konsole fest einbaut. Nur Modelle aus samsung_lineage.json. Offizielle Modelle laufen wie in der LineageOS-Anleitung,
              für S6, S6 Edge, S6 Edge+ und Note 5 (art „twrp“) macht Jarvis über TWRP alles selbst und überschreibt vorher den ganzen Speicher.

Ein Auftrag zum Umflashen besteht aus Schritten, zwischen denen am Handy Tasten gedrückt werden müssen. Jarvis erkennt am USB-Kabel,
wann es weitergeht. Schutz für fremde Geräte: Angefasst wird nur das eine Handy, dessen Seriennummer der Nutzer bestätigt hat und die das Betriebssystem
am USB-Kabel sieht (nie über WLAN), und nie ein Handy mit SIM-Karte oder normaler Jarvis-App. Im Zweifel bricht Jarvis ab. Bricht der Ablauf ab, macht ein neuer Start dort weiter, wo das Handy gerade steht (stand.json).
"""
from __future__ import annotations

import base64
import hashlib
import html
import json
import os
import re
import sys
import time
import urllib.request
import zipfile
from pathlib import Path

HIER = Path(__file__).resolve().parent
PKG = "de.devsven.jarvis.helfer"
API = os.environ.get("JARVIS_LINEAGE_API", "https://download.lineageos.org/api/v2/devices/{code}/builds")
SAMLOADER = "https://github.com/topjohnwu/samloader-rs/releases/download/3.0.0/samloader-v3.0.0-{os}.zip"
SAMLOADER_SHA = {"linux-x86_64": "da8517eaef5934df3717c76c6b4e383b269b145e1adece43674eb93097ab769e", "linux-aarch64": "db4a3ad7f446fa0d6641b6f92a0cf9860725ebf0c5bfc071d322e5a832c21064",
                 "windows-x86_64": "37e3b6a62add0626b25a3f8a777b27cf2df5cb2253919f93de07de5c79752932", "windows-aarch64": "2db2517ef43164818f369fe282e2e4fa6f90421f2355a3cd13309ae189755894"}
MIN_SDK = 24
VID, DOWNLOAD_PIDS = "04e8", ("685d", "6601", "68c3")
GITHUB_FEST = "https://github.com/fakemanoan/"
RISIKO = ("Umflashen löscht ALLES auf dem Handy: Fotos, Chats, Apps, Konten. Samsung-Garantie und Knox (Samsung Pay, Secure Folder) sind danach für immer weg, "
          "auch wenn du später wieder Samsungs System aufspielst. Geht etwas schief, kann das Handy unbrauchbar werden. "
          "Entferne vorher am Handy dein Google- und Samsung-Konto, sonst sperrt es sich danach.")
RISIKO_LEEREN = ("Das löscht ALLES auf dem Handy: Fotos, Chats, Apps, Konten. Danach zeigt es nur noch die Jarvis-Konsole. Samsungs System bleibt drauf, die Garantie auch. "
                 "Entferne vorher am Handy dein Google- und Samsung-Konto, sonst sperrt es sich danach.")
HOBBY = ("Das System dafür baut ein Hobby-Entwickler (fakemanoan), nicht LineageOS selbst. Root-Rechte (KernelSU) sind darin eingebaut. "
         "Jarvis nimmt nur genau die geprüfte Fassung.")
ENTWICKLER = ("Einstellungen → Telefoninfo → Softwareinformationen → 7-mal auf „Buildnummer“ tippen. Danach Einstellungen → Entwickleroptionen")
WILLKOMMEN = ("Das Handy ist an, aber USB-Debugging ist noch aus. Steht es auf „Willkommen!“: Einrichtung durchtippen, mit dem WLAN verbinden, kein Konto anmelden. " + ENTWICKLER
              + " → „USB-Debugging“ einschalten und die Frage am Handy bestätigen. Dann macht Jarvis von selbst weiter.")
QR_TEXT = ("Steht das Handy auf „Willkommen!“: 6-mal schnell auf dieselbe leere Stelle tippen (nicht auf „Starten“). Die Kamera geht auf, damit den QR-Code im Fenster „Alte Handys“ scannen "
           "und allem zustimmen. WLAN und USB-Debugging schaltet das Handy dann selbst ein, du bestätigst nur noch „USB-Debugging zulassen“. ")
FRAGE = "Fast fertig: Am Handy nur noch die Frage „USB-Debugging zulassen“ bestätigen (Haken bei „Immer von diesem Computer zulassen“). Ist sie nicht zu sehen, das Kabel kurz abziehen und wieder anstecken."


def offen(i: dict) -> bool:
    """Bootloader entsperrt? Der geprüfte Start zählt mehr als der Schalter: grün heißt immer gesperrt."""
    return i["vb"] == "orange" if i.get("vb") else i.get("sperre") == "0"


def apk_zertifikat(b: bytes) -> bytes:
    """Zertifikat, mit dem die App unterschrieben ist (APK-Signatur v2/v3). Bleibt bei jedem Update gleich, anders als die Prüfsumme der Datei."""
    zahl = lambda p, n=4: int.from_bytes(b[p:p + n], "little")  # noqa: E731
    cd = zahl(b.rindex(b"PK\x05\x06") + 16)
    if b[cd - 16:cd] != b"APK Sig Block 42":
        raise ValueError("ohne Signatur-Block")
    p, ende = cd - zahl(cd - 24, 8), cd - 24
    while p < ende:
        n, art = zahl(p, 8), zahl(p + 8)
        if art in (0x7109871A, 0xF05368C0):
            q0 = p + 12 + 4 + 4 + 4           # Liste der Unterschriften, erste Unterschrift, deren Daten
            q0 += 4 + zahl(q0) + 4            # Prüfsummen überspringen, Liste der Zertifikate
            return b[q0 + 4:q0 + 4 + zahl(q0)]
        p += 8 + n
    raise ValueError("ohne Unterschrift v2")


def qr_inhalt(apk: bytes, url: str, ssid: str, passwort: str) -> str:
    """Android-eigene Einrichtung per QR-Code (6-mal auf „Willkommen!“ tippen): WLAN, dann die Helfer-App als Geräte-Besitzer. Die schaltet USB-Debugging ein."""
    x = "android.app.extra.PROVISIONING_"
    return json.dumps({x + "DEVICE_ADMIN_COMPONENT_NAME": f"{PKG}/{PKG}.Besitzer", x + "DEVICE_ADMIN_PACKAGE_DOWNLOAD_LOCATION": url,
                       x + "DEVICE_ADMIN_SIGNATURE_CHECKSUM": base64.urlsafe_b64encode(hashlib.sha256(apk_zertifikat(apk)).digest()).decode().rstrip("="),
                       x + "WIFI_SSID": ssid, x + "WIFI_SECURITY_TYPE": "WPA" if passwort else "NONE", **({x + "WIFI_PASSWORD": passwort} if passwort else {}),
                       x + "SKIP_ENCRYPTION": True, x + "LEAVE_ALL_SYSTEM_APPS_ENABLED": True}, ensure_ascii=False, separators=(",", ":"))
WACH = "input keyevent KEYCODE_WAKEUP; wm dismiss-keyguard"
CODE = re.compile(r"pinEntry|passwordEntry|password_entry|lockPattern|bouncer|keyguard", re.I)   # PIN, Muster oder Passwort: tippt nur der Mensch
WERK = re.compile(r"Werkseinstellung|Werksreset|factory (data )?reset|erase all data", re.I)
ALLES_WEG = re.compile(r"(Alles|Alle|Alle Daten) löschen|(Delete|Erase) (all|everything|all data)", re.I)
RESET_KNOPF = re.compile(r"(Handy |Telefon |Smartphone |Gerät )?zurücksetzen|Reset( phone| device)?|Alle Daten löschen|Erase all data", re.I)
RESET_ZEILE = re.compile(r"(Auf )?Werkseinstellungen( zurücksetzen)?|Zurücksetzen auf Werkseinstellungen|Alle Daten löschen( \(.*\))?|Factory data reset|Erase all data( \(.*\))?", re.I)
# Menüs auf dem Weg dorthin, wenn Android keinen direkten Sprung kennt (Samsung: Allgemeine Verwaltung → Zurücksetzen, sonst System → Optionen zum Zurücksetzen)
RESET_WEG = re.compile(r"Allgemeine Verwaltung|General management|System|Erweitert|Advanced|Zurücksetzen|Reset|(Optionen zum Zurücksetzen|Reset options)|Sichern (&|und) zurücksetzen|Backup (&|and) reset", re.I)
RESET_SEITEN = ("-n 'com.android.settings/.Settings$FactoryResetActivity'", "-a android.settings.BACKUP_AND_RESET_SETTINGS", "-a android.settings.SETTINGS")
PROPS = {"hersteller": "ro.product.manufacturer", "modell": "ro.product.model", "geraet": "ro.product.device", "name": "ro.product.marketname", "android": "ro.build.version.release",
         "sdk": "ro.build.version.sdk", "abi": "ro.product.cpu.abi", "oneui": "ro.build.version.oneui", "sperre": "ro.boot.flash.locked", "vb": "ro.boot.verifiedbootstate",
         "oem": "sys.oem_unlock_allowed", "boot": "ro.boot.bootloader", "lineage": "ro.lineage.version", "serie": "ro.serialno"}


def tabelle() -> dict:
    return json.loads((HIER / "samsung_lineage.json").read_text(encoding="utf-8"))["modelle"]


def fest(code: str) -> dict:
    """Feste Dateien (Adresse, Größe, Prüfsumme) für Modelle ohne offizielles LineageOS."""
    return json.loads((HIER / "samsung_lineage.json").read_text(encoding="utf-8"))["fest"].get(code) or {}


def modell_kurz(m: str) -> str:
    return re.split(r"[/\s]", str(m or "").strip().upper())[0]


def q(s: str) -> str:
    return "'" + str(s).replace("'", "'\\''") + "'"


def geschuetzt(grund: str) -> str:
    return (f"Geschützt: Das sieht nach deinem eigenen Handy aus, {grund}. Ist es wirklich ein altes, nimm erst die SIM heraus und deinstalliere dort die normale Jarvis-App."
            if grund else "")


def bewerten(i: dict) -> dict:
    """Was geht mit diesem Handy? {app, app_grund, flash, flash_grund, art, name}"""
    m = modell_kurz(i.get("modell"))
    e = tabelle().get(m) or {}
    samsung = "samsung" in (i.get("hersteller") or "").lower() or bool(e)
    name = e.get("name") or i.get("name") or i.get("modell") or "Handy"
    if samsung and not name.lower().startswith("samsung"):
        name = "Samsung " + name
    r = {"name": name, "modell": m, "app": True, "app_grund": "", "flash": False, "flash_grund": "", "art": e.get("art", ""), "hinweis": HOBBY if e.get("art") == "twrp" else ""}
    sdk = int(i.get("sdk") or 0) if str(i.get("sdk") or "0").isdigit() else 0
    if sdk and sdk < MIN_SDK:
        r.update(app=False, app_grund=f"Android {i.get('android')} ist zu alt, die Helfer-App braucht mindestens Android 7.")
    elif "arm" not in (i.get("abi") or "arm"):
        r.update(app=False, app_grund="Dieser Prozessor passt nicht zur Helfer-App.")
    fest = i.get("sperre") != "0" and i.get("vb") != "orange"
    oneui = int(i["oneui"]) if str(i.get("oneui") or "").isdigit() else 0
    if not samsung:
        g = "Eine eigene Firmware gibt es nur für Samsung-Handys. „Alles löschen“ geht aber auch hier, danach zeigt es nur noch die Konsole."
    elif i.get("lineage"):
        g = f"Läuft schon mit LineageOS {i['lineage']}."
    elif not e:
        g = f"Für das Modell {m or '?'} gibt es kein LineageOS."
    elif e.get("sonder"):
        g = "Dieses Modell braucht einen Sonderweg beim Umflashen, den Jarvis nicht kann."
    elif not e.get("art"):
        g = "Für dieses Modell wird LineageOS nicht mehr gebaut, es gibt also keine sichere Datei zum Aufspielen."
    elif fest and oneui >= 80000:
        g = "Mit One UI 8 oder neuer lässt Samsung das Entsperren nicht mehr zu."
    elif i.get("android") and i["android"].split(".")[0] not in e["android"]:
        soll = " oder ".join(e["android"])
        alt = int(i["android"].split(".")[0]) < min(int(x) for x in e["android"])
        g = (f"Braucht erst Android {soll} von Samsung, drauf ist {i['android']}. Am Handy: Einstellungen → Software-Update." if alt else
             f"LineageOS braucht hier Android {soll} von Samsung, drauf ist schon {i['android']}. Zurückstufen macht Jarvis nicht, dabei gehen Handys leicht kaputt.")
    elif e.get("boot") and i.get("boot") and i["boot"] not in e["boot"]:
        g = f"LineageOS braucht hier genau den Samsung-Stand {' oder '.join(e['boot'])}, drauf ist {i['boot']}."
    else:
        r["flash"], g = True, ""
    r["flash_grund"], r["leeren"] = g, r["app"]
    if e1 := geschuetzt(i.get("eigen") or ""):
        r.update(app=False, app_grund=e1, flash=False, flash_grund=e1, leeren=False, eigen=True)
    return r


class Weg(RuntimeError):
    """Das Handy ist gerade nicht am Kabel (zum Beispiel, weil es neu startet)."""


class Handy:
    """d = Dienste vom HUD: run(cmd, timeout), stream(job, log, cmd, p0, p1, timeout, fehler), download(job, log, url, ziel, sha, groesse, p0, p1),
    treiber (None oder Windows-Treiberhilfe mit fehlt(art) und einrichten(job, log, art)),
    schutz (Modul jarvis_geraeteschutz: Kabel und „eigenes Handy“), step(job, log, name, pct, hinweis), tools(job, log, p0, p1), adb(), sudo (bool), ordner (Path), fremd(props) -> bool, Stop (Ausnahme beim Abbrechen)."""

    def __init__(self, d):
        self.d = d
        self.takt = 2.0
        self.qr = ""   # Inhalt des QR-Codes für die Einrichtung nach dem Löschen (enthält das WLAN-Passwort, nie ins Protokoll)

    # ---------------- Was steckt am Kabel? ----------------
    def kabel(self) -> list[tuple[str, str, str]]:
        """(Hersteller, Produkt, Seriennummer) von allem am USB-Kabel, auch ohne oder mit doppelter Seriennummer. Nur zum Zählen im Download-Modus,
        ob ein Handy angefasst werden darf, entscheidet am_kabel()."""
        if os.name == "nt":
            _c, out = self.d.run(["powershell", "-NoProfile", "-Command", "(Get-PnpDevice -PresentOnly -InstanceId 'USB\\VID_*' -ErrorAction SilentlyContinue).InstanceId"], 20)
            return [(v.lower(), p.lower(), n.strip()) for v, p, n in re.findall(r"USB\\VID_([0-9A-F]{4})&PID_([0-9A-F]{4})\\([^\s\\]+)", out, re.I)]
        r = []
        for p in Path(os.environ.get("JARVIS_USB_SYSFS", "/sys/bus/usb/devices")).glob("*/idVendor"):
            try:
                n = p.parent / "serial"
                r.append((p.read_text().strip().lower(), (p.parent / "idProduct").read_text().strip().lower(), n.read_text().strip() if n.exists() else ""))
            except OSError:
                pass
        return r

    def usb(self) -> list[str]:
        """Produktnummern aller Samsung-Geräte am USB-Kabel, auch wenn adb sie nicht sieht."""
        return sorted(p for v, p, _n in self.kabel() if v == VID)

    def am_kabel(self, serie: str) -> bool:
        """Gemeinsamer Geräteschutz: nur echte USB-Geräte, WLAN-Debugging und Emulatoren fallen immer raus."""
        return bool(re.fullmatch(r"[A-Za-z0-9]{4,40}", str(serie or ""))) and self.d.schutz.hat_kabel(str(serie))

    def pruefen(self, serie: str) -> None:
        if not self.am_kabel(serie):
            raise Weg("Das ausgewählte Handy steckt nicht (mehr) am USB-Kabel. Jarvis hat angehalten, damit kein anderes Gerät getroffen wird.")

    def pruefen_eigen(self, serie: str) -> dict:
        """Vor jedem Eingriff: richtiges Gerät am Kabel und nicht das Handy, das jemand benutzt."""
        self.pruefen(serie)
        i = self.info(serie)
        if not i.get("modell"):
            raise RuntimeError("Das Handy nennt sein Modell nicht. Jarvis fasst es deshalb nicht an.")
        if i.get("serie") and i["serie"].lower() != serie.lower():
            raise RuntimeError("Die Seriennummer am Kabel passt nicht zum Handy. Jarvis fasst es deshalb nicht an.")
        if g := geschuetzt(self.d.schutz.eigenes(serie)):
            raise RuntimeError(g)
        return i

    def adb(self, serie: str, *args, timeout: float = 60) -> tuple[int, str]:
        self.pruefen(serie)
        return self.d.run([self.d.adb(), "-s", serie, *args], timeout)

    def sh(self, serie: str, cmd: str, timeout: float = 30) -> str:
        return self.adb(serie, "shell", cmd, timeout=timeout)[1].strip()

    def liste(self) -> list[tuple[str, str]]:
        if not self.d.adb():
            return []
        _c, out = self.d.run([self.d.adb(), "devices"], 15)
        return [(n, z) for n, z in self.d.schutz.adb_zeilen(out) if self.am_kabel(n)]

    def info(self, serie: str) -> dict:
        cmd = "; ".join(f'echo "{k}=$(getprop {p})"' for k, p in PROPS.items()) + '; echo "ram=$(head -1 /proc/meminfo)"; dumpsys battery | grep -E "^ *(level|temperature):"; ' \
            f"dumpsys package {PKG} | grep -m1 versionName"
        i: dict = {}
        for ln in self.sh(serie, cmd).splitlines():
            k, _, v = ln.strip().partition("=")
            if k in PROPS:
                i[k] = v.strip()
            elif k == "ram" and (m := re.search(r"(\d+)", v)):
                i["ram_gb"] = round(int(m[1]) / 1024 / 1024, 1)
            elif k == "versionName":
                i["helfer"] = v.strip()
            elif m := re.match(r"level:\s*(\d+)", ln.strip()):
                i["akku"] = int(m[1])
        return i

    def finden(self) -> list[dict]:
        """Alle Handys am Kabel. zustand: adb | gesperrt | download | recovery | sideload | ohne_debug"""
        out, liste = [], self.liste()
        usb = [] if any(a in ("device", "recovery", "sideload") for _s, a in liste) else self.usb()   # sagt adb schon alles, braucht es die Anschluss-Liste nicht
        for serie, art in liste:
            if art in ("device", "recovery"):
                i = self.info(serie)
                if self.d.fremd(i):
                    continue
                if not (art == "recovery" and self.stand().get("serie") == serie):   # in der Recovery antwortet nur das Handy, das Jarvis gerade umflasht
                    i["eigen"] = self.d.schutz.eigenes(serie)
                elif not i.get("lineage"):   # TWRP nennt sein eigenes Modell
                    i.update(modell=self.stand().get("modell", ""), hersteller="samsung")
                    out.append({"serie": serie, "zustand": "recovery", **i, **bewerten({"modell": i["modell"], "hersteller": "samsung"}), "app": False, "leeren": False, "flash": True, "flash_grund": ""})
                    continue
                out.append({"serie": serie, "zustand": "adb" if art == "device" else "recovery", **i, **bewerten(i)})
            elif art == "sideload" and self.stand().get("serie") == serie:   # nur, wenn Jarvis hier gerade umflasht: das kann auch ein R1 sein
                m = self.stand().get("modell", "")
                out.append({"serie": serie, "zustand": "sideload", **bewerten({"modell": m, "hersteller": "samsung"}), "app": False, "flash": True, "flash_grund": ""})
            elif art == "unauthorized" and usb:
                out.append({"serie": serie, "zustand": "gesperrt", "name": "Samsung-Handy", "app": True, "flash": False})
        if not out and any(p in DOWNLOAD_PIDS[:1] for p in usb):
            m = self.stand().get("modell", "")
            out.append({"serie": self.stand().get("serie", ""), "zustand": "download", "name": bewerten({"modell": m})["name"] if m else "Samsung-Handy", "modell": m,
                        "app": False, "flash": bool(m), "flash_grund": "" if m else "Handy normal starten, damit Jarvis das Modell erkennt."})
        elif not out and usb:
            out.append({"serie": "", "zustand": "ohne_debug", "name": "Samsung-Handy", "app": True, "flash": False})
        return out

    # ---------------- Merken, wie weit ein Umflashen ist ----------------
    def stand(self) -> dict:
        try:
            return json.loads((self.d.ordner / "stand.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    def merken(self, **kw) -> dict:
        s = {**self.stand(), **kw}
        self.d.ordner.mkdir(parents=True, exist_ok=True)
        (self.d.ordner / "stand.json").write_text(json.dumps(s, ensure_ascii=False), encoding="utf-8")
        return s

    # ---------------- Warten ----------------
    def warte(self, job: dict, bis, dauer: float, fehler: str, weiter: bool = False):
        """Bis bis() etwas liefert. weiter=True: im Fenster gibt es zusätzlich „Erledigt, weiter“ (für Dinge, die am Kabel nicht zu sehen sind)."""
        t0 = time.time()
        job["weiter"], job["frage"] = False, weiter
        try:
            while time.time() - t0 < dauer:
                if job.get("abbrechen") and job.get("abbrechbar"):
                    raise self.d.Stop()
                try:
                    r = bis()
                except Weg:   # beim Warten startet das Handy oft neu
                    r = None
                if r:
                    return r
                if weiter and job.get("weiter"):
                    return True
                time.sleep(self.takt)
        finally:
            job["frage"] = False
        raise RuntimeError(fehler)

    def ist(self, serie: str, *arten) -> bool:
        return any(s == serie and a in arten for s, a in self.liste())

    def mit_treiber(self, job: dict, log, serie: str, bis, art: str = "adb"):
        """Windows kennt alte Handys in der Recovery oft nicht (kein Treiber). Dann fragt Jarvis und richtet ihn selbst ein."""
        st = {"t": time.time(), "fertig": getattr(self.d, "treiber", None) is None}

        def f():
            if r := bis():
                return r
            if not st["fertig"] and time.time() - st["t"] > self.takt * 10:
                st["t"] = time.time()
                if self.d.treiber.fehlt(art):
                    st["fertig"], alt = True, job.get("hinweis") or ""
                    job["hinweis"] = ("Windows hat für das Handy in diesem Zustand keinen USB-Treiber. Jarvis richtet dafür den Windows-eigenen Treiber WinUSB ein und prüft danach, "
                                      "ob alle anderen USB-Geräte weiter gehen. Einverstanden? Dann „Erledigt, weiter“ drücken und die Windows-Abfrage mit „Ja“ bestätigen.")
                    self.warte(job, lambda: None, 3600, "Ohne den USB-Treiber sieht Windows das Handy nicht. Einfach nochmal starten, es geht dann hier weiter.", weiter=True)
                    self.d.treiber.einrichten(job, log, art)
                    job["hinweis"] = alt
            return None
        return f

    # ---------------- Am Handy tippen: Jarvis liest den Bildschirm über adb und tippt selbst ----------------
    def _schirm(self, serie: str) -> list[dict]:
        """Alles, was gerade auf dem Bildschirm steht. Leer = Android verrät es gerade nicht. Alte Handys sind langsam: nochmal lesen, „App reagiert nicht“ mit „Warten“ wegtippen."""
        k: list[dict] = []
        for _ in range(4):
            k = self._lesen(serie)
            if k and not (w := next((n for n in k if (n.get("resource-id") or "").endswith("/aerr_wait")), None)):
                return k
            if k:
                self._tippen(serie, w)
            time.sleep(self.takt)
        return k

    def _lesen(self, serie: str) -> list[dict]:
        f = "/data/local/tmp/jarvis-ui.xml"
        out = self.sh(serie, f"rm -f {f}; uiautomator dump {f} >/dev/null 2>&1; cat {f}; rm -f {f}", 40)
        r = []
        for n in re.findall(r"<node\b[^>]*>", out):
            x = {k: html.unescape(v) for k, v in re.findall(r'([\w-]+)="([^"]*)"', n)}
            if m := re.fullmatch(r"\[(-?\d+),(-?\d+)\]\[(-?\d+),(-?\d+)\]", x.get("bounds", "")):
                x["b"] = [int(v) for v in m.groups()]
                r.append(x)
        return r

    def _tippen(self, serie: str, n: dict) -> None:
        a, b, c, d = n["b"]
        self.sh(serie, f"input tap {(a + c) // 2} {(b + d) // 2}")
        time.sleep(self.takt / 2)

    def _weiter_unten(self, serie: str, knoten: list[dict]) -> None:
        w, h = max(n["b"][2] for n in knoten), max(n["b"][3] for n in knoten)
        self.sh(serie, f"input swipe {w // 3} {h * 7 // 10} {w // 3} {h * 35 // 100} 600")
        time.sleep(self.takt / 4)

    @staticmethod
    def _code(knoten: list[dict]) -> bool:
        return any(n.get("password") == "true" or CODE.search(n.get("resource-id") or "") for n in knoten)

    def _gesperrt(self, serie: str) -> bool:
        """Fragt das Handy nach PIN, Muster oder Passwort? Ein Sperrbild zum Wischen räumt Jarvis selbst weg."""
        if not self._code(self._schirm(serie)):
            return False
        self.sh(serie, WACH)
        time.sleep(self.takt / 2)
        return self._code(self._schirm(serie))

    @staticmethod
    def _einst(knoten: list[dict]) -> bool:
        return any(n.get("package") == "com.android.settings" for n in knoten)

    def _seite(self, job: dict, serie: str, ziel: str) -> bool:
        """Seite der Einstellungen öffnen und warten, bis sie wirklich da ist. Alte Handys brauchen dafür lange, vorher darf Jarvis nirgends tippen."""
        start = lambda: self.sh(serie, WACH + "; am force-stop com.android.settings; am start " + ziel)  # noqa: E731
        out = start()
        if "unable to resolve" in out:   # gleich nach dem Beenden kennt Android 7 die Seite kurz nicht
            time.sleep(self.takt * 2)
            out = start()   # nicht „am start -S“: Android 7 findet damit keine Seite
        if re.search(r"Error|Exception", out):
            return False
        for _ in range(12):
            self._halt(job)
            time.sleep(self.takt)
            k = self._schirm(serie)
            if self._code(k) or self._einst(k):
                return True
        return False

    def _halt(self, job: dict) -> None:
        if job.get("abbrechen") and job.get("abbrechbar"):
            raise self.d.Stop()

    def _oem_schalter(self, job: dict, serie: str, name: str = r"\bOEM\b") -> str:
        """Entwickleroptionen öffnen, „OEM-Entsperrung“ suchen und einschalten. an | grau | fehlt | code (PIN nötig) | leer = nicht lesbar"""
        if self._gesperrt(serie):
            return "code"
        if not self._seite(job, serie, "-a com.android.settings.APPLICATION_DEVELOPMENT_SETTINGS --es :settings:fragment_args_key oem_unlock_enable"):
            return ""
        vorher, getippt = None, 0
        for _ in range(100):   # die Liste ist lang, auf kleinen Bildschirmen über 40-mal wischen
            self._halt(job)
            k = self._schirm(serie)
            if self._code(k):
                return "code"
            if not self._einst(k):   # Einstellungen nicht (mehr) vorn: nirgends sonst tippen
                return ""
            ja = next((n for n in k if n.get("resource-id") == "android:id/button1"), None)
            if ja and getippt:   # „OEM-Entsperrung zulassen?“
                self._tippen(serie, ja)
                continue
            schalter = None
            for t in (n for n in k if re.search(name, n.get("text") or "")):
                m = (t["b"][1] + t["b"][3]) // 2
                schalter = schalter or next((n for n in k if (n.get("class", "").endswith("Switch") or n.get("checkable") == "true") and n["b"][1] - 60 <= m <= n["b"][3] + 60), None)
            if schalter:
                if schalter.get("checked") == "true":
                    return "an"
                if schalter.get("enabled") == "false":
                    return "grau"
                if getippt >= 3:
                    return ""
                getippt += 1
                self._tippen(serie, schalter)
                continue
            jetzt = [(n.get("text"), n["b"]) for n in k]
            if jetzt == vorher:
                return "fehlt"
            vorher = jetzt
            self._weiter_unten(serie, k)
        return ""

    def _oem_warten(self, job: dict, log, serie: str, dauer: float, hand: str, wlan: bool, fertig=lambda: False) -> None:
        """Bis die OEM-Entsperrung an ist. Jarvis schaltet selbst, der Mensch nur, wo Android es verlangt (PIN) oder der Bildschirm nicht lesbar ist."""
        st = {"naechst": 0.0, "wlan": False, "zuletzt": None}
        normal = job.get("hinweis") or ""
        aus = ("Das Handy meldet, dass „OEM-Entsperrung“ noch AUS ist, so lässt es sich nicht entsperren. Bitte einschalten: " + ENTWICKLER + " → „OEM-Entsperrung“. Ist der Schalter grau oder fehlt er: "
               "alle Google- und Samsung-Konten entfernen (Einstellungen → Konten), " + ("WLAN einschalten, " if wlan else "") + "Handy neu starten und nochmal schauen."
               + (" Manche Handys zeigen ihn erst nach einer Woche im WLAN." if wlan else ""))

        def an():
            if fertig():
                return True
            if not self.ist(serie, "device"):
                return False
            if self.info(serie).get("oem") == "1":
                return True
            if time.time() < st["naechst"]:
                return False
            r = self._oem_schalter(job, serie)
            if r != st["zuletzt"]:
                st["zuletzt"] = r
                log({"an": "Am Handy geprüft: „OEM-Entsperrung“ ist an.", "code": "Das Handy fragt nach PIN, Muster oder Passwort.", "grau": "„OEM-Entsperrung“ ist grau, Samsung gibt sie noch nicht frei.",
                     "fehlt": "„OEM-Entsperrung“ fehlt in den Entwickleroptionen.", "": "Der Bildschirm ist gerade nicht lesbar."}[r])
            if r == "an":
                return self.info(serie).get("oem") != "0"   # sagt das Handy selbst „aus“, zählt das
            st["naechst"] = time.time() + self.takt * {"code": 2, "an": 2, "": 15}.get(r, 150)
            if r in ("grau", "fehlt") and wlan and not st["wlan"]:   # Sven 28.12.: mit alten Daten nicht ins WLAN. Deshalb nur mit seinem Ja.
                job["hinweis"] = ("Samsung gibt „OEM-Entsperrung“ auf diesem Handy nur mit Internet frei. Dafür muss es mit den alten Daten kurz ins WLAN. "
                                  "Einverstanden? Dann „Erledigt, weiter“ drücken, Jarvis schaltet das WLAN ein und schaut nochmal.")
                return False
            job["hinweis"] = "Bitte am Handy PIN, Muster oder Passwort eingeben. Den Rest tippt Jarvis selbst." if r == "code" else normal if r == "an" else aus if r else hand
            return False
        ende = time.time() + dauer
        while True:
            self.warte(job, an, max(0.0, ende - time.time()), "Die OEM-Entsperrung ist noch aus. Es wurde nichts verändert.", weiter=True)
            if job.get("weiter") and wlan and not st["wlan"] and st["zuletzt"] in ("grau", "fehlt") and self.ist(serie, "device"):
                st["wlan"], st["naechst"], job["hinweis"] = True, time.time() + self.takt * 10, "Jarvis hat das WLAN eingeschaltet und schaut gleich nochmal nach dem Schalter."
                self.sh(serie, "svc wifi enable")
                log("WLAN am Handy eingeschaltet.")
                continue
            if not (job.get("weiter") and self.ist(serie, "device") and self.info(serie).get("oem") == "0"):
                return
            log("Das Handy meldet: OEM-Entsperrung ist noch aus.")
            job["hinweis"], st["naechst"] = aus, time.time() + self.takt * 15

    def _alles_loeschen(self, job: dict, serie: str, druecken: bool = True) -> str:
        for ziel in RESET_SEITEN:
            if self._seite(job, serie, ziel) and (r := self._zuruecksetzen(job, serie, druecken)):
                return r
        return ""

    def _zuruecksetzen(self, job: dict, serie: str, druecken: bool = True) -> str:
        """Von der offenen Seite der Einstellungen bis „Alles löschen“ durchtippen. los | code (PIN nötig) | leer = kommt nicht weiter | bereit = letzter Knopf ist da (druecken=False)"""
        vorher, zeile, werk, menues, erste, letzte, mal = None, False, False, set(), None, 0, 0   # erste = Seite mit dem ersten Knopf, letzte = wie oft der letzte gedrückt ist
        for _ in range(50):
            self._halt(job)
            k = self._schirm(serie)
            if self._code(k):
                return "code"
            if not self._einst(k):
                return "los" if letzte else ""
            texte = [n.get("text") for n in k if n.get("text")]
            passt = lambda rx, art="": [n for n in k if rx.fullmatch((n.get("text") or n.get("content-desc") or "").strip()) and n.get("enabled") != "false" and n.get("class", "").endswith(art)]  # noqa: E731
            werk = werk or any(WERK.search(n.get("text") or n.get("content-desc") or "") for n in k)
            if erste and texte != erste and (n := passt(ALLES_WEG, "Button") or passt(RESET_KNOPF, "Button")):   # beide Seiten haben oft denselben Knopf
                if not druecken:
                    return "bereit"
                if letzte >= 2:
                    return "los"
                letzte += 1
                self._tippen(serie, n[-1])
            elif werk and not letzte and (n := passt(RESET_KNOPF, "Button")):
                erste, mal = texte, mal + 1
                if mal > 5:   # der Knopf tut nichts
                    return ""
                self._tippen(serie, n[-1])
            elif not zeile and not erste and (n := passt(RESET_ZEILE)) and len([x for x in k if x.get("text")]) > 1 and vorher is not None:
                zeile = True
                self._tippen(serie, n[-1])
            elif not werk and (n := [x for x in passt(RESET_WEG) if (x.get("text") or "").strip() and x["text"].strip().lower() not in menues]):
                menues.add(n[-1]["text"].strip().lower())
                vorher = None
                self._tippen(serie, n[-1])
            else:
                jetzt = [(n.get("text"), n["b"]) for n in k]
                if jetzt == vorher:
                    return "los" if letzte else ""
                vorher = jetzt
                self._weiter_unten(serie, k)
        return ""

    def _aus(self, job: dict, log, serie: str) -> bool:
        """Handy ausschalten, damit der Mensch nur noch die Tasten halten muss."""
        if not self.ist(serie, "device"):
            return False
        self.pruefen_eigen(serie)
        self.sh(serie, "reboot -p")
        t0 = time.time()
        while time.time() - t0 < self.takt * 20:
            self._halt(job)
            if not self.ist(serie, "device"):
                log("Jarvis hat das Handy ausgeschaltet.")
                return True
            time.sleep(self.takt / 2)
        return False

    def _aus_download(self, log, exe: str) -> bool:
        """Normalen Download-Modus verlassen: samloader liest nur die Aufteilung und startet das Handy dann neu. Geschrieben wird nichts."""
        wie = self.download_da(exe)   # prüft auch: genau eins und das richtige Modell
        if not wie:
            return False
        c, out = self.d.run(self._sam(exe, *wie, "print-pit"), 90)
        log("Das Handy war im normalen Download-Modus. Jarvis startet es neu." if c == 0 else f"Neustart aus dem Download-Modus ging nicht: {out[-160:]}")
        return c == 0

    def _online(self, serie: str) -> bool:
        """Kommt das Handy wirklich ins Internet? „WLAN verbunden“ allein reicht Samsungs Prüfung nicht."""
        return "NETZ_DA" in self.sh(serie, "(ping -c 1 -W 3 connectivitycheck.gstatic.com >/dev/null 2>&1 || dumpsys connectivity | grep NetworkAgentInfo | grep -qE '[&_ ]VALIDATED|lastValidated.true') && echo NETZ_DA", 30)

    def _wlan(self, log, serie: str, a: dict, mal: int = 1) -> None:
        """Nach dem Löschen: WLAN aus dem Fenster eintragen, ab Android 11 geht das übers Kabel."""
        sdk = self.sh(serie, "getprop ro.build.version.sdk")
        self.sh(serie, "svc wifi enable")
        if a.get("ssid") and sdk.isdigit() and int(sdk) >= 30:
            for _ in range(10):   # gleich nach dem Einschalten kennt das Handy noch kein Netz, dann heißt es „Connection failed“
                if "enabled" in self.sh(serie, "cmd wifi status"):
                    break
                time.sleep(self.takt / 2)
            self.sh(serie, "cmd wifi start-scan")
            time.sleep(self.takt * 2)
            art = ("wpa3" if mal % 3 == 0 else "wpa2") + f" {q(a['passwort'])}" if a.get("passwort") else "open"
            r = self.sh(serie, f"cmd wifi connect-network {q(a['ssid'])} {art}", 40)
            log(f"WLAN „{a['ssid']}“, Versuch {mal}: {r[-120:] or 'eingetragen'}")

    def _qr_bauen(self, log, a: dict, apk: Path, serie: str) -> None:
        """Nur für Handys, die nie entsperrt waren. Danach steht Samsungs Knox-Merker für immer auf 1 und der Assistent lehnt den Code ab:
        „Erstellen des Arbeitsprofils nicht möglich … angepasstes Betriebssystem“ (echtes S10 am 29.12.). Beim Umflashen gibt es deshalb keinen Code."""
        self.qr = ""
        knox = self.sh(serie, "getprop ro.boot.warranty_bit; getprop ro.vendor.boot.warranty_bit; getprop ro.warranty_bit").split()
        if "1" in knox or offen(self.info(serie)):
            log("Das Handy war schon einmal entsperrt. Samsung lehnt den QR-Code dann ab, es bleibt bei den Schritten von Hand.")
        elif a.get("qr") and a.get("ssid"):   # ohne WLAN könnte das Handy die App nicht laden, „qr“: der Server kann den Code zeichnen
            try:
                self.qr = qr_inhalt(apk.read_bytes(), str(a["apk"]), str(a["ssid"]), str(a.get("passwort") or ""))
            except (OSError, ValueError, IndexError) as exc:
                log(f"QR-Code für die Einrichtung geht nicht ({exc}), es bleibt bei den Schritten von Hand.")

    def _frisch(self, job: dict, serie: str) -> str:
        """Das Handy ist oder wird gleich leer: QR-Code zeigen und sagen, was am Handy zu tun ist. Zurück: der Hinweis."""
        if any(s == serie and z == "unauthorized" for s, z in self.liste()):
            job["qr"] = ""
            return FRAGE
        job["qr"] = self.qr
        return QR_TEXT + "Geht keine Kamera auf oder lehnt das Handy den Code ab: " + WILLKOMMEN.split("„Willkommen!“: ")[1] if self.qr else WILLKOMMEN

    def _willkommen(self, serie: str) -> bool:
        """Das Handy ist an und steckt am Kabel, gibt USB-Debugging aber nicht frei: meist steht es nach dem Löschen auf „Willkommen!“."""
        u = self.usb()
        return bool(u) and not any(x in DOWNLOAD_PIDS for x in u) and not any(s == serie and z != "unauthorized" for s, z in self.liste())

    def _wieder_zu(self, log, serie: str) -> bool:
        """Gemerkt ist „entsperrt“. Sagt das eingeschaltete Handy etwas anderes, gilt das Handy (S10 am 29.12.: „Blocked By OEM Lock“)."""
        i = self.info(serie) if self.ist(serie, "device") else {}
        if not (i.get("vb") or i.get("sperre")) or offen(i):
            return False
        log("Das Handy ist wieder gesperrt. Jarvis entsperrt es nochmal.")
        self.merken(offen=False, online=False)
        return True

    def _bereit(self, job: dict, log, exe: str, serie: str, e: dict, a: dict) -> None:
        """Entsperrt und nach dem Löschen einmal im Internet gewesen. Erst dann nimmt Samsung die Recovery an."""
        for _ in range(4):
            if not self.stand().get("offen") or self._wieder_zu(log, serie):
                self._entsperren(job, log, exe, serie, e, {}, a)
            elif self.stand().get("online"):
                return
            else:
                self._nach_loeschen(job, log, exe, serie, a, 51)
        raise RuntimeError("Das Handy sperrt sich immer wieder. Auf dem Warnbild „Lauter“ nur KURZ drücken, lange drücken sperrt es wieder. Bitte nochmal starten.")

    def _nach_loeschen(self, job: dict, log, exe: str, serie: str, a: dict, pct: float) -> None:
        """Samsung nimmt fremde Systeme erst an, wenn das Handy nach dem Löschen einmal im Internet war und „OEM-Entsperrung“ wieder zu sehen ist.
        Ohne Internet lehnt es die Recovery ab („LOKE returned general failure“, echtes S10 am 29.12.). Darum geht es hier erst weiter, wenn es wirklich online war."""
        im_download = lambda: not self.ist(serie, "device") and any(x in DOWNLOAD_PIDS for x in self.usb())  # noqa: E731
        if im_download():
            self.d.step(job, log, "Handy startet neu", pct, "Das Handy muss erst einmal normal starten und ins Internet. Jarvis startet es gerade neu, du musst nichts tun.")
            self._aus_download(log, exe)
        ruhig = "Jarvis verbindet das Handy mit dem WLAN und prüft das selbst, das Handy bitte nur eingeschaltet lassen."
        self.d.step(job, log, "Handy geht einmal ins Internet", pct, ruhig if self.ist(serie, "device") or im_download() else self._frisch(job, serie))
        st = {"naechst": 0.0, "mal": 0, "online": 0.0, "t0": time.time(), "kg": ""}

        def da():
            if im_download():
                if time.time() - st["t0"] > 30 * self.takt:
                    job["hinweis"] = ("Das Handy steht im Download-Modus, muss aber erst einmal normal starten und ins Internet. "
                                      "„Leiser“ + „Ein/Aus“ länger als 7 Sekunden halten, bis es neu startet. Jarvis macht dann von selbst weiter.")
                return False
            if self._willkommen(serie):
                job["hinweis"] = self._frisch(job, serie)
            if not self.ist(serie, "device") or time.time() < st["naechst"] or self.sh(serie, "getprop sys.boot_completed") != "1":
                return False
            job["qr"] = ""
            if self._wieder_zu(log, serie):
                return "zu"
            st["naechst"] = time.time() + self.takt * 8
            if not self._online(serie):
                st["online"], st["mal"] = 0.0, st["mal"] + 1
                job["hinweis"] = ruhig if st["mal"] <= 3 and a.get("ssid") else (
                    "Das Handy kommt nicht ins Internet, vorher nimmt Samsung kein neues System an. Bitte am Handy: Einstellungen → Verbindungen → WLAN, dein WLAN antippen und das Passwort eingeben. "
                    "Jarvis merkt es und macht von selbst weiter.")
                if st["mal"] <= 6:
                    self._wlan(log, serie, a, st["mal"])
                return False
            if not st["online"]:
                st["online"] = time.time()
                log("Das Handy ist im Internet.")
            job["hinweis"] = "Das Handy ist im Internet. Samsung prüft es jetzt, das dauert ein paar Minuten. Bitte eingeschaltet lassen."
            kg = self.sh(serie, "getprop knox.kg.state")
            if kg != st["kg"]:
                st["kg"] = kg
                log(f"Samsungs Schutz (KG) meldet: {kg[:40]}")
            seit = time.time() - st["online"]
            if seit < self.takt * 45 or ("prenormal" in kg.lower() and seit < self.takt * 300):   # etwa 90 Sekunden, höchstens 10 Minuten
                return False
            r = self._oem_schalter(job, serie)
            if r in ("an", "grau", ""):   # grau = schon entsperrt
                return True
            job["hinweis"] = ("Bitte am Handy PIN, Muster oder Passwort eingeben." if r == "code" else
                              "Das Handy ist im Internet, zeigt „OEM-Entsperrung“ aber noch nicht wieder an. Bitte eingeschaltet im WLAN lassen, Jarvis prüft von selbst weiter.")
            return False
        if self.warte(job, da, 7200, "Das Handy war noch nicht im Internet oder zeigt „OEM-Entsperrung“ noch nicht wieder an. Es muss im WLAN sein. Danach einfach nochmal starten, es geht dann hier weiter.", weiter=True) != "zu":
            self.merken(online=True)

    def helfer_stand(self, serie: str) -> dict:
        """Was die Helfer-App über sich sagt: verbunden, verbindung, wlan, besitzer, gesperrt, zeilen"""
        x = re.findall(r"^\s*jarvis\.(\w+)=(.*?)\s*$", self.sh(serie, f"dumpsys activity service {PKG}/.Dienst", 20), re.M)
        return {**dict(x), "zeilen": [v for k, v in x if k == "zeile"]}

    def verbunden(self, serie: str, dauer: float = 120) -> str:
        """Wartet, bis das Handy wirklich bei Jarvis angemeldet ist. Rückgabe: leer oder der Grund, warum nicht."""
        t0, s = time.time(), {}
        while time.time() - t0 < dauer * min(1.0, self.takt / 2):
            s = self.helfer_stand(serie)
            if s.get("verbunden") == "1":
                return ""
            time.sleep(self.takt)
        if s.get("wlan") == "aus":
            return "WLAN ist am Handy aus"
        if s.get("wlan") == "kein Netz":
            return "das Handy ist mit keinem WLAN verbunden"
        letzte = next((z for z in reversed(s.get("zeilen") or []) if "erreichbar" in z), "")
        return (s.get("verbindung") or "die Helfer-App antwortet nicht") + (f" ({letzte[-160:]})" if letzte else "")

    def apk_holen(self, job: dict, log, a: dict, p0: float, p1: float) -> Path:
        apk = self.d.ordner / "jarvis_helfer.apk"
        apk.unlink(missing_ok=True)   # immer die neueste
        self.d.download(job, log, a["apk"], apk, "", 0, p0, p1)
        return apk

    # ---------------- Weg 1: Helfer-App ----------------
    def einrichten(self, job: dict, log, a: dict, p0: float = 0, p1: float = 99) -> str:
        serie, p = str(a.get("serie") or ""), lambda x: p0 + (p1 - p0) * x
        if p0 == 0:
            self.d.step(job, log, "Werkzeuge vorbereiten", 1, "")
            self.d.tools(job, log, 1, 8)
        if not serie:   # nie „irgendein“ Handy nehmen
            raise RuntimeError("Es ist kein Handy ausgewählt. Bitte anstecken und im Fenster „Alte Handys“ auswählen.")
        if not self.ist(serie, "device"):   # auch: erkannt, aber noch gesperrt
            self.d.step(job, log, "Warte auf das Handy", p(0.08), "Am Handy „USB-Debugging zulassen“ bestätigen (Haken bei „Immer von diesem Computer zulassen“).")
            self.warte(job, lambda: self.ist(serie, "device"), 900, "USB-Debugging wurde am Handy nicht zugelassen.")
        i = self.pruefen_eigen(serie)
        b = bewerten(i)
        if self.d.fremd(i):
            raise RuntimeError("Das ist kein Handy, sondern ein Rabbit R1 oder Echo. Dafür gibt es eigene Fenster.")
        if a.get("ja") != b["modell"]:
            raise RuntimeError(f"Ohne deine Bestätigung für genau dieses Handy ({b['modell']}) fängt Jarvis nicht an.")
        if not b["app"]:
            raise RuntimeError(b["app_grund"])
        log(f"{b['name']} ({b['modell']}), Android {i.get('android')}, {i.get('ram_gb', '?')} GB RAM")
        konsole = bool(a.get("konsole"))   # nach dem Löschen: nur noch die Konsole, sonst nichts
        sdk = int(i["sdk"]) if str(i.get("sdk") or "").isdigit() else 0
        if konsole and a.get("firmware"):   # Einrichtung ist mit der Jarvis-Firmware weg, hier als erledigt eintragen
            self.sh(serie, "settings put global device_provisioned 1; settings put secure user_setup_complete 1; settings put secure tv_user_setup_complete 1")
        if konsole:
            self.sh(serie, "svc wifi enable")
        if a.get("ssid"):
            if sdk >= 30:
                self.sh(serie, "svc wifi enable")
                r = self.sh(serie, f"cmd wifi connect-network {q(a['ssid'])} " + (f"wpa2 {q(a['passwort'])}" if a.get("passwort") else "open"), 40)
                log(f"WLAN „{a['ssid']}“: {r[-120:] or 'eingetragen'}")
            else:
                log("Das WLAN trägt gleich die Helfer-App ein." if konsole else "WLAN bitte am Handy selbst einrichten, dieses Android nimmt es nicht per Kabel an.")
        self.d.step(job, log, "Helfer-App aufspielen", p(0.2), "")
        apk = self.d.ordner / "jarvis_helfer.apk"
        if not (a.get("apk_da") and apk.is_file()):
            self.apk_holen(job, log, a, p(0.2), p(0.55))
        c, out = self.adb(serie, "install", "-r", "-g", str(apk), timeout=600)
        if "INSTALL_FAILED_UPDATE_INCOMPATIBLE" in out or "INSTALL_FAILED_VERSION_DOWNGRADE" in out:
            log("Eine andere Fassung der Helfer-App ist drauf, sie wird ersetzt.")
            self.adb(serie, "uninstall", PKG)
            c, out = self.adb(serie, "install", "-r", "-g", str(apk), timeout=600)
        if c != 0 or "Success" not in out:
            raise RuntimeError("Die Helfer-App ließ sich nicht installieren: " + out[-200:] + (" Am Handy Platz schaffen." if "STORAGE" in out else ""))
        self.d.step(job, log, "Nur noch Helfer: Startbildschirm, Akku, Schlaf", p(0.7), "")
        # alte Server-Daten weg, sonst nimmt die App keine neuen an. Als Geräte-Besitzer lässt sie sich nicht von außen leeren, dann macht sie es selbst.
        besitzer = PKG in self.sh(serie, "dumpsys device_policy | grep -A6 'Device Owner'")
        self.sh(serie, f"am broadcast --include-stopped-packages -n {PKG}/.Neu" if besitzer else f"am force-stop {PKG}; pm clear {PKG}")
        for cmd in (f"pm grant {PKG} android.permission.POST_NOTIFICATIONS", f"cmd appops set {PKG} REQUEST_INSTALL_PACKAGES allow", f"cmd appops set {PKG} RUN_ANY_IN_BACKGROUND allow",
                    f"dumpsys deviceidle whitelist +{PKG}", f"cmd package set-home-activity {PKG}/.Konsole", "settings put global wifi_sleep_policy 2", "settings put system screen_off_timeout 60000"):
            log(f"· {cmd[:76]} {self.sh(serie, cmd)[-60:]}")
        if "samsung" in (i.get("hersteller") or "").lower():
            self.sh(serie, "settings put global protect_battery 1")   # lädt nur bis etwa 80 bis 85 %, schont den alten Akku am Dauerstrom
        if konsole and not besitzer:
            r = self.sh(serie, f"dpm set-device-owner {PKG}/.Besitzer", 60)
            log(f"· Handy gehört der Konsole: {r[-160:]}")
            if "account" in r.lower() and "success" not in r.lower():
                raise RuntimeError("Am Handy ist noch ein Konto angemeldet, darum lässt Android die Sperre auf die Konsole nicht zu. Bitte am Handy unter Einstellungen → Konten "
                                   "alle Konten entfernen und hier nochmal starten.")
            besitzer = "success" in r.lower()
        self.d.step(job, log, "Mit deinem Jarvis verbinden", p(0.85), "")
        if not str(a.get("url") or "").startswith("https://"):
            raise RuntimeError("Die Adresse deines Jarvis-Servers ist unbekannt. Bitte Jarvis am PC einmal öffnen und nochmal versuchen.")
        start = f"am start -n {PKG}/.Konsole --es url {q(a['url'])} --es fp {q(a.get('fp') or '')} --es id {q(a['id'])} --es token {q(a['token'])}" \
            + (" --ez nur_konsole true" + (f" --es ssid {q(a['ssid'])} --es passwort {q(a.get('passwort') or '')}" if a.get("ssid") else "") if konsole else "")
        soll = hashlib.sha256(str(a["token"]).encode()).hexdigest()[:12]
        for mal in range(3):
            r = self.sh(serie, start)
            if "Error" in r:
                raise RuntimeError("Die Helfer-App startet nicht: " + r[-200:])
            t0 = time.time()
            while time.time() - t0 < 15 and not self.sh(serie, f"pidof {PKG}"):
                time.sleep(min(1.0, self.takt))
            if not self.sh(serie, f"pidof {PKG}"):
                raise RuntimeError("Die Helfer-App ist nach dem Start gleich wieder zugegangen.")
            # Neue Zugangsdaten nimmt die App nur ohne alte an. Hat sie die alten behalten, wäre „verbunden“ gelogen: nochmal leeren und starten.
            t0 = time.time()
            while (s := self.helfer_stand(serie)).get("schluessel", soll if "verbindung" in s else "") != soll and time.time() - t0 < 10 * min(1.0, self.takt):
                time.sleep(min(1.0, self.takt))
            if s.get("schluessel", soll) == soll:   # ältere Helfer-Apps nennen keinen
                break
            log("Die Helfer-App hat noch die alten Zugangsdaten, Jarvis leert sie nochmal.")
            self.sh(serie, f"am broadcast --include-stopped-packages -n {PKG}/.Neu")
        else:
            raise RuntimeError("Das Handy hat die neuen Zugangsdaten nicht übernommen. Bitte nochmal starten.")
        self.d.step(job, log, "Warte, bis das Handy bei Jarvis angemeldet ist", p(0.92), "")
        offen = self.verbunden(serie)
        s = self.helfer_stand(serie)
        for z in (s.get("zeilen") or [])[-6:]:
            log("  " + z)
        job["offen"] = offen
        job["geraet"] = {"serie": serie, "name": b["name"], "modell": b["modell"], "android": i.get("android"), "lineage": i.get("lineage") or "", "offen": offen,
                         "konsole": bool(konsole and s.get("besitzer") == "1")}
        nur = "" if not konsole else " Es zeigt nur noch die Konsole." if s.get("besitzer") == "1" else " Die feste Sperre auf die Konsole hat Android nicht erlaubt, die Konsole ist aber der Startbildschirm."
        if offen:
            return (f"{b['name']} ist eingerichtet, aber noch NICHT mit Jarvis verbunden: {offen}.{nur} Am Handy auf der Konsole „Android“ tippen und das WLAN einrichten. "
                    "Es meldet sich dann von selbst, du musst hier nichts nochmal starten.")
        return f"{b['name']} ist jetzt Cluster-Helfer und mit Jarvis verbunden.{nur} Lass es am Ladegerät und im WLAN."

    # ---------------- Weg 2: Alles löschen, Samsungs System behalten ----------------
    def leeren(self, job: dict, log, a: dict) -> str:
        serie = str(a.get("serie") or "")
        self.d.step(job, log, "Werkzeuge vorbereiten", 1, "")
        self.d.tools(job, log, 1, 5)
        if not serie:
            raise RuntimeError("Es ist kein Handy ausgewählt. Bitte anstecken und im Fenster „Alte Handys“ auswählen.")
        if not str(a.get("url") or "").startswith("https://"):
            raise RuntimeError("Die Adresse deines Jarvis-Servers ist unbekannt. Bitte Jarvis am PC einmal öffnen und nochmal versuchen.")
        self.d.step(job, log, "Warte auf das Handy", 5, "" if self.ist(serie, "device") else "Am Handy „USB-Debugging zulassen“ bestätigen.")
        self.warte(job, lambda: self.ist(serie, "device"), 900, "USB-Debugging wurde am Handy nicht zugelassen.")
        i = self.pruefen_eigen(serie)
        b = bewerten(i)
        if self.d.fremd(i):
            raise RuntimeError("Das ist kein Handy, sondern ein Rabbit R1 oder Echo. Dafür gibt es eigene Fenster.")
        if a.get("ja") != b["modell"]:
            raise RuntimeError(f"Ohne deine Bestätigung für genau dieses Handy ({b['modell']}) fängt Jarvis nicht an.")
        if not b["leeren"]:
            raise RuntimeError(b["app_grund"])
        # Android vergibt beim Zurücksetzen eine neue Kennung. Daran sieht Jarvis, dass wirklich gelöscht wurde. Gemerkt, falls der Ablauf unterbrochen wird.
        kennung = lambda: (re.findall(r"^[0-9a-f]{8,16}$", self.sh(serie, "settings get secure android_id"), re.M) or [""])[0]  # noqa: E731
        merk = self.d.ordner / "leeren.json"
        try:
            alt = json.loads(merk.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            alt = {}
        if alt.get("serie") != serie or time.time() - alt.get("t", 0) > 86400:
            alt = {"serie": serie, "kennung": kennung(), "t": time.time()}
            if not alt["kennung"]:
                raise RuntimeError("Das Handy nennt seine Kennung nicht, Jarvis könnte das Löschen deshalb nicht prüfen. Es wurde nichts verändert.")
            self.d.ordner.mkdir(parents=True, exist_ok=True)
            merk.write_text(json.dumps(alt), encoding="utf-8")
        if kennung() == alt["kennung"]:
            self._qr_bauen(log, a, self.apk_holen(job, log, a, 8, 14), serie)
            danach = " Danach startet es neu. " + QR_TEXT if self.qr else (" Danach startet es neu: Einrichtung überspringen, KEIN Konto und KEIN WLAN. " + ENTWICKLER + " → „USB-Debugging“ einschalten und die Frage am Handy bestätigen. Den Rest macht Jarvis.")
            hand = ("Jetzt am Handy: Einstellungen → Allgemeine Verwaltung (oder System) → Zurücksetzen → „Auf Werkseinstellungen zurücksetzen“ → „Alles löschen“. "
                    "Fragt es nach einem Konto, dort abmelden (Einstellungen → Konten)." + danach)
            self.d.step(job, log, "Alles löschen", 15, "Jarvis tippt sich selbst zum Zurücksetzen auf Werkseinstellungen durch, bitte nicht dazwischen tippen." + danach)
            v = {"mal": 0, "naechst": 0.0, "los": 0.0}

            def neu():
                if v["los"] and self._willkommen(serie):
                    job["hinweis"] = self._frisch(job, serie)
                if not self.ist(serie, "device") or not (k := kennung()):
                    return False
                if k != alt["kennung"]:
                    return True
                if v["los"] and time.time() - v["los"] > self.takt * 90:   # bestätigt, aber es läuft einfach weiter
                    v.update(los=0.0, mal=v["mal"] + 1)
                    log("Das Handy hat trotz Bestätigung nicht gelöscht.")
                    if v["mal"] >= 3:
                        job["hinweis"] = hand
                if v["los"] or v["mal"] >= 3 or time.time() < v["naechst"]:
                    return False
                r = "code" if self._gesperrt(serie) else ""
                if not r:
                    self.pruefen_eigen(serie)
                    r = self._alles_loeschen(job, serie)
                v["naechst"] = time.time() + self.takt * (2 if r == "code" else 10)
                if r == "code":
                    job["hinweis"] = "Bitte am Handy PIN, Muster oder Passwort eingeben, dann geht es weiter. Fragt es nach dem Samsung-Konto, dessen Passwort eingeben." + danach
                elif r == "los":
                    v["los"], job["qr"] = time.time(), self.qr
                    log("Jarvis hat das Löschen am Handy bestätigt.")
                else:
                    v["mal"] += 1
                    if v["mal"] >= 3:
                        log("Jarvis kommt in den Einstellungen dieses Handys nicht selbst weiter.")
                        job["hinweis"] = hand
                return False
            self.warte(job, neu, 14400, "Das Handy meldet sich noch nicht gelöscht zurück. Ist USB-Debugging an, einfach nochmal starten, es geht dann hier weiter.")
            job["qr"] = ""
        log("Das Handy ist komplett gelöscht (neue Android-Kennung).")
        text = self.einrichten(job, log, {**a, "serie": serie, "konsole": True, "apk_da": bool(self.qr)}, 45, 99)
        merk.unlink(missing_ok=True)
        return "Alles gelöscht. " + text

    # ---------------- Weg 3: Umflashen ----------------
    def werkzeug(self, job: dict, log, p0: float, p1: float) -> str:
        import platform  # noqa: PLC0415
        m = platform.machine().lower()
        arch = "x86_64" if m in ("amd64", "x86_64") else "aarch64" if m in ("arm64", "aarch64") else ""
        osn = "windows" if os.name == "nt" else "linux" if sys.platform.startswith("linux") else ""
        if not arch or not osn:
            raise RuntimeError("Umflashen geht nur an einem Windows- oder Linux-PC oder einem Raspberry Pi mit 64-Bit-System.")
        k = f"{osn}-{arch}"
        exe = self.d.ordner / "samloader-3.0.0" / ("samloader.exe" if osn == "windows" else "samloader")
        if not exe.is_file():
            z = self.d.download(job, log, SAMLOADER.format(os=k), self.d.ordner / f"samloader-{k}.zip", SAMLOADER_SHA[k], 0, p0, p1)
            with zipfile.ZipFile(z) as f:
                n = next(x for x in f.namelist() if Path(x).name == exe.name)
                exe.parent.mkdir(parents=True, exist_ok=True)
                exe.write_bytes(f.read(n))
            exe.chmod(0o755)
        return str(exe)

    def _sam(self, exe: str, *args) -> list[str]:
        return [*(["sudo", "-n"] if self.d.sudo else []), exe, *args]

    def download_da(self, exe: str) -> list[str]:
        """Handy im Download-Modus erreichbar? Liefert die Anschluss-Art für samloader."""
        if not self.nur_eins():
            return []
        for b in ("nusb", "vcom") if os.name == "nt" else ("nusb",):
            c, out = self.d.run(self._sam(exe, "--usb-backend", b, "detect", "--json"), 25)
            if c == 0:
                x = lambda k: (re.search(rf'"{k}"\s*:\s*"([^"]*)"', out) or ["", ""])[1]  # noqa: E731
                soll, ist, nr = self.stand().get("modell", ""), modell_kurz(x("modelName")), x("serialNumber")
                if not ist or not soll:
                    raise RuntimeError("Das Handy im Download-Modus nennt sein Modell nicht. Jarvis schreibt deshalb nichts darauf.")
                if ist != soll:
                    raise RuntimeError(f"Am Kabel steckt ein {ist}, umgeflasht werden soll aber {soll}. Es wurde nichts verändert.")
                if nr and self.stand().get("dl", nr) != nr:
                    raise RuntimeError(f"Am Kabel steckt ein anderes {ist} als beim Anfang. Es wurde nichts verändert.")
                if nr:
                    self.merken(dl=nr)
                return ["--usb-backend", b]
        return []

    def nur_eins(self) -> bool:
        """samloader nimmt das erste Gerät im Download-Modus, deshalb darf dort nur ein einziges sein."""
        n = sum(p in DOWNLOAD_PIDS for p in self.usb())
        if n > 1:
            raise RuntimeError("Es stecken mehrere Samsung-Geräte im Download-Modus. Bitte alle anderen abziehen und nochmal starten.")
        return n == 1

    def in_download(self, job: dict, log, exe: str, serie: str, e: dict, pct: float) -> list[str]:
        befehl = {"n": 0, "t": 0.0}

        def los() -> None:
            """Neustart in den Download-Modus schicken. Kommt das Handy stattdessen normal hoch oder war es gerade nicht erreichbar: später nochmal, höchstens 3-mal."""
            if befehl["n"] < 3 and time.time() - befehl["t"] > 30 * self.takt and self.ist(serie, "device", "recovery"):
                if self.ist(serie, "device"):
                    self.pruefen_eigen(serie)
                if befehl["n"]:
                    log("Das Handy ist noch im normalen Betrieb, Jarvis schickt es nochmal in den Download-Modus.")
                befehl["n"], befehl["t"] = befehl["n"] + 1, time.time()
                self.adb(serie, "reboot", "download")
        los()
        self.d.step(job, log, "In den Download-Modus", pct, "Das Handy startet in den Download-Modus (blaues Bild, „Downloading“). Klappt das nicht von selbst: " + e["down"]
                    + " Beim Warnbild „Lauter“ nur einmal KURZ drücken. Lange drücken sperrt das Handy wieder und löscht es.")
        t0 = time.time()

        def da():
            los()
            if time.time() - t0 > 20 * self.takt and self._willkommen(serie):
                job["hinweis"] = self._frisch(job, serie)
            if os.name == "nt" and time.time() - t0 > 90 and "685d" in self.usb():
                job["hinweis"] = ("Windows gibt das Handy im Download-Modus nicht frei. Am einfachsten steckst du es an einen Raspberry Pi mit Jarvis und startest dort nochmal, "
                                  "es geht dann genau hier weiter.")
            return self.download_da(exe)
        return self.warte(job, self.mit_treiber(job, log, serie, da, "download"), 1800, "Das Handy ist nicht im Download-Modus angekommen. Es wurde nichts verändert, du kannst jederzeit neu starten.")

    def dateien(self, job: dict, log, e: dict, p0: float, p1: float) -> dict:
        """Neuestes LineageOS für genau dieses Modell laden, jede Datei mit Prüfsumme."""
        req = urllib.request.Request(API.format(code=e["code"]), headers={"User-Agent": "Mozilla/5.0"})
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                bs = json.loads(r.read(4 << 20))
        except (OSError, ValueError) as exc:
            raise RuntimeError(f"LineageOS antwortet nicht ({exc}). Bitte später nochmal.") from exc
        bs = [b for b in bs if isinstance(b, dict) and b.get("files")]
        if not bs:
            raise RuntimeError("Für dieses Modell gibt es gerade keinen LineageOS-Bau zum Herunterladen.")
        b = max(bs, key=lambda x: x.get("datetime") or 0)
        f = {x["filename"]: x for x in b["files"]}
        zipn = next((n for n in f if n.endswith(".zip") and e["code"] in n), "")
        soll = {"system": zipn, "recovery": "recovery.img" if "recovery.img" in f else "", **({"vbmeta": "vbmeta.img" if "vbmeta.img" in f else ""} if e["art"] == "qcom" else {})}
        if not all(soll.values()):
            raise RuntimeError("Beim aktuellen LineageOS-Bau fehlt eine Datei. Es wurde nichts verändert.")
        ziel = self.d.ordner / "lineage" / f"{e['code']}-{b.get('date')}"
        ziel.mkdir(parents=True, exist_ok=True)
        for alt in ziel.parent.iterdir():   # nur ein Bau je Computer, jeder ist über 1 GB groß
            if alt != ziel and alt.is_dir():
                for x in alt.iterdir():
                    x.unlink(missing_ok=True)
                alt.rmdir()
        out, p = {"version": b.get("version")}, p0
        for k, n in soll.items():
            x = f[n]
            if not re.fullmatch(r"[0-9a-f]{64}", str(x.get("sha256") or "")) or not re.match(r"https://[\w.-]+\.lineageos\.org/|http://127\.0\.0\.1:", x.get("url") or ""):
                raise RuntimeError("LineageOS nennt für eine Datei keine Prüfsumme oder eine fremde Adresse. Abgebrochen, es wurde nichts verändert.")
            q1 = p1 if k == "vbmeta" or (k == "recovery" and "vbmeta" not in soll) else p + (p1 - p0) * (0.9 if k == "system" else 0.05)
            out[k] = str(self.d.download(job, log, x["url"], ziel / n, x["sha256"], int(x.get("size") or 0), p, q1))
            p = q1
        return out

    def flash(self, job: dict, log, exe: str, wie: list[str], part: str, datei: str, p0: float, p1: float, bleiben: bool) -> None:
        if not self.nur_eins():
            raise RuntimeError("Das Handy ist nicht mehr im Download-Modus. Bitte nochmal starten.")
        job["abbrechbar"] = False
        try:
            self.d.stream(job, log, self._sam(exe, *wie, "flash", "--partition", part, datei, *(["--no-reboot"] if bleiben else [])), p0, p1, 900, f"{part} aufspielen ging nicht")
        finally:
            job["abbrechbar"] = True

    def umflashen(self, job: dict, log, a: dict) -> str:
        d, serie = self.d, str(a.get("serie") or "")
        st = self.stand() if self.stand().get("serie") == serie or not serie else {}
        serie = serie or st.get("serie", "")
        if not serie:
            raise RuntimeError("Es ist kein Handy ausgewählt. Bitte anstecken und im Fenster „Alte Handys“ auswählen.")
        d.step(job, log, "Werkzeuge vorbereiten", 1, "")
        d.tools(job, log, 1, 4)
        exe = self.werkzeug(job, log, 4, 5)
        an = self.ist(serie, "device")
        i = self.pruefen_eigen(serie) if an else {}
        if an and d.fremd(i):
            raise RuntimeError("Das ist kein Samsung-Handy.")
        b = bewerten(i if an else {"modell": st.get("modell"), "hersteller": "samsung"})
        e = tabelle().get(b["modell"]) or {}
        fertig = bool(i.get("lineage"))
        if not e.get("art") or (an and not fertig and not b["flash"]):
            raise RuntimeError(b["flash_grund"] or "Für dieses Handy hat Jarvis keinen sicheren Weg zum Umflashen.")
        if a.get("ja") != b["modell"]:
            raise RuntimeError(f"Ohne deine Bestätigung für genau dieses Handy ({b['modell']}) fängt Jarvis nicht an.")
        if an and not fertig and i.get("akku", 100) < 50:
            raise RuntimeError(f"Der Akku hat nur {i['akku']} %. Bitte erst auf mindestens 50 % laden, sonst geht das Handy mittendrin aus.")
        if st.get("modell") != b["modell"] or st.get("fertig"):
            st = {}
            (d.ordner / "stand.json").unlink(missing_ok=True)
        st = self.merken(serie=serie, modell=b["modell"], **({"leer": False, "system": ""} if an and not fertig else {}))   # läuft wieder Samsungs System, gibt es neue Daten zu löschen
        log(f"{b['name']} ({b['modell']}), Weg {e['art']}")
        if not str(a.get("url") or "").startswith("https://"):   # vor dem Löschen prüfen, nicht danach
            raise RuntimeError("Die Adresse deines Jarvis-Servers ist unbekannt. Bitte Jarvis am PC einmal öffnen und nochmal versuchen.")

        if not fertig:
            d.step(job, log, "Jarvis-Firmware zusammenstellen", 5, "")
            apk = self.apk_holen(job, log, a, 5, 6)
            paket = self.firmware(apk)
        if not fertig and e["art"] == "twrp":
            self._twrp(job, log, exe, serie, e, paket)
        elif not fertig:
            d.step(job, log, "LineageOS laden und prüfen", 5, "")
            dat = self.dateien(job, log, e, 5, 35)
            log(f"LineageOS {dat['version']} für {e['code']} ist geladen und geprüft.")
            if not self.ist(serie, "sideload"):
                if not st.get("recovery"):
                    self._entsperren(job, log, exe, serie, e, st, a)
                    if e["art"] == "qcom" and not self.stand().get("vbmeta"):
                        self._vbmeta(job, log, exe, serie, e, dat, a)
                    self._recovery(job, log, exe, serie, e, dat, a)
                else:
                    self._ins_recovery(job, log, serie, e)
            d.step(job, log, "LineageOS aufspielen", 62, "")
            self.pruefen(serie)
            job["abbrechbar"] = False
            try:
                d.stream(job, log, [d.adb(), "-s", serie, "sideload", dat["system"]], 62, 82, 3600, "LineageOS aufspielen ging nicht")
            except RuntimeError as exc:   # adb meldet nach einem guten Lauf oft „failed to read command: Success“
                if not re.search(r"failed to read command: (Success|No error|Undefined error: 0)|Total xfer", str(exc)):
                    raise RuntimeError(f"{exc} Das Handy steht noch in der Recovery: Dort wieder „Apply update“ → „Apply from ADB“ wählen und hier nochmal starten.") from exc
            finally:
                job["abbrechbar"] = True
            self.merken(system=dat["version"])
            self._paket_sideload(job, log, serie, paket)
            d.step(job, log, "Erster Start mit der Jarvis-Firmware", 84, "Am Handy: Zurück → „Reboot system now“. Der erste Start dauert bis zu 10 Minuten, dann geht alles von selbst weiter. "
                   "Erscheint stattdessen eine Einrichtung: durchklicken, kein Konto. Dann Einstellungen → Über das Telefon → 7-mal auf „Build-Nummer“ tippen, Einstellungen → System → "
                   "Entwickleroptionen → „USB-Debugging“ einschalten und die Frage am Handy bestätigen.")
            self._erster_start(job, log, serie, 7200)
        text = self.einrichten(job, log, {**a, "serie": serie, "konsole": True, "firmware": True, "apk_da": not fertig}, 87, 99)
        self.merken(fertig=True)
        return "Alles gelöscht, Jarvis-Firmware ist drauf. " + text

    def _erster_start(self, job: dict, log, serie: str, dauer: float) -> None:
        def da():
            return self.ist(serie, "device") and self.info(serie).get("lineage") and self.sh(serie, "getprop sys.boot_completed") == "1"
        self.warte(job, self.mit_treiber(job, log, serie, da), dauer, "Das Handy meldet sich noch nicht mit dem neuen System. Startet es, einfach nochmal starten, es geht dann hier weiter.")

    # ---- Jarvis-Firmware: kleines Paket, das in der Recovery nach LineageOS eingespielt wird ----
    def adb_schluessel(self) -> str:
        """Öffentlicher adb-Schlüssel dieses Computers. Steht er in der Firmware, vertraut das Handy genau diesem Computer von Anfang an."""
        d = Path.home() / ".android"
        if not (d / "adbkey").is_file():
            self.d.run([self.d.adb(), "start-server"], 30)   # legt den Schlüssel beim ersten Mal an
        texte = [self.d.run([self.d.adb(), "pubkey", str(d / "adbkey")], 20)[1]]
        try:
            texte.append((d / "adbkey.pub").read_text(encoding="utf-8", errors="replace"))
        except OSError:
            pass
        for t in texte:
            if m := re.search(r"(?:^|\s)([A-Za-z0-9+/]{600,800}={0,2})(?:\s|$)", t):
                return m[1]
        raise RuntimeError("Der adb-Schlüssel dieses Computers ist nicht lesbar. Es wurde nichts verändert.")

    def firmware(self, apk: Path) -> Path:
        ziel, q0 = self.d.ordner / "jarvis-firmware.zip", HIER / "jarvis_firmware"
        text = lambda n: (q0 / n).read_bytes().replace(b"\r\n", b"\n")  # noqa: E731 - unter Windows ausgecheckt
        with zipfile.ZipFile(ziel, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("META-INF/com/google/android/update-binary", text("update-binary"))
            z.writestr("META-INF/com/google/android/updater-script", b"# siehe update-binary\n")
            z.writestr("jarvis/weg.txt", text("weg.txt"))
            z.writestr("jarvis/adb_keys", self.adb_schluessel() + " jarvis\n")
            z.write(apk, "jarvis/helfer.apk", zipfile.ZIP_STORED)
        return ziel

    def _paket_sideload(self, job: dict, log, serie: str, paket: Path) -> None:
        """Offizielle Modelle: zweites Paket direkt nach LineageOS. Geht es schief, läuft trotzdem LineageOS, nur mit Einrichtung."""
        t0 = time.time()
        while self.ist(serie, "sideload") and time.time() - t0 < 60 * min(1.0, self.takt):   # die Recovery beendet den ersten Durchgang
            time.sleep(self.takt)
        self.d.step(job, log, "Konsole einbauen", 82, "Jetzt gleich nochmal am Handy: „Apply update“ → „Apply from ADB“. Fragt es, ob es für weitere Pakete neu in die Recovery starten soll, „Yes“ wählen. "
                    "Kommt danach „Signature verification failed, install anyway?“, ebenfalls „Yes“ (das Paket baut dein Jarvis selbst).")
        self.warte(job, self.mit_treiber(job, log, serie, lambda: self.ist(serie, "sideload")), 3600, "Das Handy wartet noch nicht auf das zweite Paket. Einfach nochmal starten.")
        job["abbrechbar"] = False
        try:
            self.d.stream(job, log, [self.d.adb(), "-s", serie, "sideload", str(paket)], 82, 84, 900, "Konsole einbauen ging nicht")
        except RuntimeError as exc:
            log(f"{str(exc)[:200]}")   # ob es geklappt hat, zeigt der erste Start
        finally:
            job["abbrechbar"] = True

    # ---- Weg über TWRP (Galaxy S6, S6 Edge, S6 Edge+, Note 5): ab der Recovery ohne Tippen ----
    def _in_twrp(self, serie: str) -> bool:
        if not self.ist(serie, "recovery") or "TWRP-DA" not in self.sh(serie, "[ -x /sbin/twrp ] && echo TWRP-DA"):
            return False
        boot, soll = self.sh(serie, "getprop ro.bootloader"), self.stand().get("modell", "")
        if boot and boot != "unknown" and not boot.upper().startswith(soll[3:]):
            raise RuntimeError(f"Das Handy in der Recovery gehört nicht zu {soll} (Bootloader {boot}). Jarvis schreibt nichts darauf.")
        return True

    def _twrp(self, job: dict, log, exe: str, serie: str, e: dict, paket: Path) -> None:
        d, f = self.d, fest(e["code"])
        d.step(job, log, "System laden und prüfen", 6, "")
        dat = {}
        for k, p0, p1 in (("twrp", 6, 7), ("rom", 7, 30)):
            x = f[k]
            if not x["url"].startswith(GITHUB_FEST) or not re.fullmatch(r"[0-9a-f]{64}", x["sha256"]):
                raise RuntimeError("Für dieses Modell fehlt eine geprüfte Datei. Es wurde nichts verändert.")
            ziel = d.ordner / "fest" / x["url"].rsplit("/", 1)[1]
            dat[k] = str(d.download(job, log, x["url"], ziel, x["sha256"], x["size"], p0, p1))
        log(f"LineageOS {f['version']} für {e['code']} und TWRP sind geladen und geprüft.")
        if not self._in_twrp(serie):
            if self.ist(serie, "device") and not self.stand().get("offen"):
                hand = ("Am Handy in den Entwickleroptionen muss „OEM-Entsperrung“ AN sein (WLAN brauchst du dafür nicht). Sind sie nicht offen: " + ENTWICKLER
                        + ". Ist der Schalter an, hier „Erledigt, weiter“ drücken. Danach wird alles auf dem Handy gelöscht.")
                d.step(job, log, "OEM-Entsperrung prüfen", 31, "Jarvis öffnet die Entwickleroptionen und schaltet „OEM-Entsperrung“ selbst ein (WLAN brauchst du dafür nicht). Danach wird alles auf dem Handy gelöscht.")
                self._oem_warten(job, log, serie, 7200, hand, wlan=False)   # mit alten Daten nie ins WLAN
                self.merken(offen=True)
            wie = self.in_download(job, log, exe, serie, e, 33)
            d.step(job, log, "Werkzeug-System TWRP aufspielen", 35, "")
            self.flash(job, log, exe, wie, "RECOVERY", dat["twrp"], 35, 37, True)
            self.merken(recovery=True)
            d.step(job, log, "Am Handy TWRP starten", 38, "WICHTIG, ohne Pause: „Leiser“ + „Ein/Aus“ etwa 10 Sekunden halten, bis der Bildschirm schwarz wird. SOFORT danach: " + e["reco"]
                   + " Danach musst du am Handy nichts mehr tippen. Startet stattdessen Samsungs System, brich hier ab und starte neu.")
            self.warte(job, self.mit_treiber(job, log, serie, lambda: self._in_twrp(serie)), 3600, "TWRP ist noch nicht da. Einfach nochmal starten, es geht dann hier weiter.")
        self.pruefen(serie)
        t = f["teile"]
        if not self.stand().get("leer"):
            d.step(job, log, "Alles löschen: ganzen Speicher überschreiben", 39, "")
            self._frei(serie, t + "USERDATA", "/data")
            self._frei(serie, t + "CACHE", "/cache")
            self._nullen(job, log, serie, t + "USERDATA", 39, 60)
            self._nullen(job, log, serie, t + "CACHE", 60, 61)
            self.merken(leer=True, system="")
            log("Der Speicher ist komplett mit Nullen überschrieben und geprüft. Die alten Daten sind weg.")
        if not self.stand().get("system"):
            self._system(job, log, serie, t, dat["rom"], f["version"])
        d.step(job, log, "Konsole einbauen", 82, "")
        c, out = self.adb(serie, "push", str(paket), "/tmp/jarvis.zip", timeout=300)
        if c != 0:
            raise RuntimeError("Das Paket kam nicht aufs Handy: " + out[-200:])
        # | cat: adb gibt einen Socket als Ausgabe, /proc/self/fd/1 lässt sich aber nur bei einer Pipe öffnen
        out = self.sh(serie, "cd /tmp && rm -rf jb && mkdir jb && unzip -o -q /tmp/jarvis.zip META-INF/com/google/android/update-binary -d jb && sh jb/META-INF/com/google/android/update-binary 3 1 /tmp/jarvis.zip | cat; "
                      "rm -rf /tmp/jb /tmp/jarvis.zip", 300)
        for z in out.splitlines():
            if z.startswith("ui_print ") and z[9:].strip():
                log("  " + z[9:].strip())
        if "JARVIS-FERTIG" not in out:
            raise RuntimeError("Die Konsole ließ sich nicht einbauen: " + ((re.search(r"JARVIS-FEHLER: (.*)", out) or ["", out[-200:]])[1]) + " Einfach nochmal starten, es geht dann hier weiter.")
        self.sh(serie, "rm -f /data/jarvis-system.zip; sync", 60)
        self.adb(serie, "reboot")
        d.step(job, log, "Erster Start mit der Jarvis-Firmware", 84, "Der erste Start dauert bis zu 10 Minuten. Am Handy musst du nichts tun.")
        self._erster_start(job, log, serie, 2400)

    def _frei(self, serie: str, teil: str, wo: str) -> str:
        """Partition aushängen. Rückgabe: Gerätedatei"""
        dev = self.sh(serie, f"readlink -f {teil}").strip()
        if not re.fullmatch(r"/dev/block/[\w/.-]+", dev) or dev == teil:
            raise RuntimeError(f"Der Speicherbereich {teil.rsplit('/', 1)[1]} wurde nicht gefunden. Es wurde nichts gelöscht.")
        for cmd in ("true", f"umount /sdcard; umount {wo}", f"twrp unmount {wo}; sync; umount {wo}"):
            self.sh(serie, cmd + " 2>/dev/null", 60)
            if "FREI" in self.sh(serie, f"grep -qE '^({dev}|{teil}) ' /proc/mounts || echo FREI"):
                return dev
        raise RuntimeError("Der Speicher ist noch in Benutzung. Am Handy in TWRP auf „Mount“ tippen, dort „Disable MTP“ und den Haken bei „Data“ wegnehmen, dann hier nochmal starten.")

    def _nullen(self, job: dict, log, serie: str, teil: str, p0: float, p1: float) -> None:
        # Das dd in TWRP kennt kein conv=. Auf einer Partition braucht es das auch nicht, dort lässt sich nichts abschneiden.
        dev, stueck = self.sh(serie, f"readlink -f {teil}").strip(), 512
        m = re.search(r"^(\d{6,})$", self.sh(serie, f"blockdev --getsize64 {dev}"), re.M)
        if not m:
            raise RuntimeError("Die Größe des Speichers ist nicht lesbar. Es wurde nichts gelöscht.")
        gross = int(m[1])
        mb, rest = gross >> 20, (gross & 0xFFFFF) >> 12
        teile = [(1048576, n, min(stueck, mb - n)) for n in range(0, mb, stueck)] + ([(4096, mb << 8, rest)] if rest else [])
        for n, (bs, ab, zahl) in enumerate(teile):
            if job.get("abbrechen") and job.get("abbrechbar"):
                raise self.d.Stop()
            out = self.sh(serie, f"dd if=/dev/zero of={dev} bs={bs} seek={ab} count={zahl} 2>&1; r=$?; sync; echo RC=$r", 600)
            if "RC=0" not in out:
                raise RuntimeError("Beim Überschreiben des Speichers kam ein Fehler: " + out[-200:])
            log(f"{min(gross, (ab + zahl) * bs) / 1e9:.1f} von {gross / 1e9:.1f} GB überschrieben", p0 + (p1 - p0) * (n + 1) / len(teile))
        self.sh(serie, "echo 3 > /proc/sys/vm/drop_caches")   # sonst liest die Prüfung nur aus dem Arbeitsspeicher
        null = hashlib.md5(bytes(1 << 20)).hexdigest()   # Prüfsumme statt Zählen: eine leere Antwort gilt so nie als gelöscht
        for ab in sorted({0, mb // 3, mb // 2, max(0, mb - 1)}):
            if self.sh(serie, f"dd if={dev} bs=1048576 skip={ab} count=1 2>/dev/null | md5sum", 60).split()[:1] != [null]:
                raise RuntimeError("Nach dem Überschreiben stehen noch Daten im Speicher. Bitte nochmal starten.")

    def _system(self, job: dict, log, serie: str, t: str, rom: str, version: str) -> None:
        d = self.d
        d.step(job, log, "System aufspielen", 62, "")
        data, cache = self._frei(serie, t + "USERDATA", "/data"), self._frei(serie, t + "CACHE", "/cache")
        # 20480 Bytes am Ende bleiben frei, dort legt Android den Schlüssel der Verschlüsselung ab
        self.sh(serie, "twrp format data", 300)
        if " /data " not in self.sh(serie, "cat /proc/mounts"):
            gross = self.sh(serie, f"blockdev --getsize64 {data}").split()[-1:] or [""]   # hier rechnen: die Shell in TWRP kann nur bis 2 GB
            if not gross[0].isdigit():
                raise RuntimeError("Die Größe des Speichers ist nicht lesbar. Bitte nochmal starten, es geht dann hier weiter.")
            self.sh(serie, f"mke2fs -F -t ext4 -b 4096 {data} {(int(gross[0]) - 20480) // 4096}; mount -t ext4 {data} /data", 300)
        self.sh(serie, f"mke2fs -F -t ext4 -b 4096 {cache}; mount -t ext4 {cache} /cache", 120)
        if "GEHT" not in self.sh(serie, f"grep -qE '^({data}|{t}USERDATA) /data ' /proc/mounts && echo x > /data/.jarvis && rm /data/.jarvis && echo GEHT"):
            raise RuntimeError("Der leere Speicher ließ sich nicht neu anlegen. Bitte nochmal starten, es geht dann hier weiter.")
        d.stream(job, log, [d.adb(), "-s", serie, "push", rom, "/data/jarvis-system.zip"], 63, 68, 1200, "Das System kam nicht aufs Handy")
        soll, ist = Path(rom).stat().st_size, self.sh(serie, "wc -c < /data/jarvis-system.zip", 60)
        if ist.split()[-1:] != [str(soll)]:
            raise RuntimeError("Das System kam nicht vollständig aufs Handy. Bitte nochmal starten, es geht dann hier weiter.")
        # Der Installer schreibt BOOT ganz zum Schluss. Vorher geleert, beweist ein gültiger Kopf danach, dass er bis zum Ende lief.
        self.sh(serie, f"dd if=/dev/zero of={t}BOOT bs=4096 count=256; sync", 60)
        # Erst über TWRP. Nimmt TWRP den Befehl nicht an, startet Jarvis den Installer aus dem Paket selbst.
        for cmd in ("twrp install /data/jarvis-system.zip", "cd /tmp && mkdir -p js1 && unzip -o -q /data/jarvis-system.zip META-INF/com/google/android/update-binary -d js1 && chmod 755 js1/META-INF/com/google/android/update-binary "
                    "&& js1/META-INF/com/google/android/update-binary 3 1 /data/jarvis-system.zip; rm -rf /tmp/js1"):
            job["abbrechbar"] = False
            try:
                d.stream(job, log, [d.adb(), "-s", serie, "shell", cmd], 68, 81, 2400, "System aufspielen ging nicht")
            except RuntimeError as exc:
                log(str(exc)[:200])
            finally:
                job["abbrechbar"] = True
            out = self.sh(serie, f"sync; mkdir -p /tmp/js; mount -t ext4 -o ro {t}SYSTEM /tmp/js 2>/dev/null; grep -h '^ro.lineage.version=' /tmp/js/system/build.prop; umount /tmp/js; "
                          f"echo KOPF=$(dd if={t}BOOT bs=8 count=1 2>/dev/null)", 120)
            if f"ro.lineage.version={version}" in out and "KOPF=ANDROID!" in out:
                break
        else:
            raise RuntimeError("Das System ist nicht vollständig aufgespielt. Das Handy bleibt in TWRP, bitte einfach nochmal starten, es geht dann hier weiter.")
        self.merken(system=version)
        log(f"LineageOS {version} ist vollständig drauf.")

    def _entsperren(self, job: dict, log, exe: str, serie: str, e: dict, st: dict, a: dict) -> None:
        """Bootloader entsperren. Jarvis macht alles, was über das Kabel geht. Tasten halten und bestätigen verlangt Samsung am Handy selbst."""
        if st.get("offen") and not self._wieder_zu(log, serie):
            log("Der Bootloader ist schon entsperrt.")
            return
        if not self.ist(serie, "device") and self._aus_download(log, exe):   # vom letzten Versuch noch im Download-Modus
            self.d.step(job, log, "Handy startet neu", 36, "Das Handy war im Download-Modus. Jarvis startet es gerade normal, du musst nichts tun.")
            self.warte(job, lambda: self.ist(serie, "device"), 600, "Das Handy meldet sich nach dem Neustart nicht. „Leiser“ + „Ein/Aus“ länger als 7 Sekunden halten, bis es neu startet, dann nochmal starten.")
        i = self.info(serie) if self.ist(serie, "device") else {}
        if offen(i):
            self.merken(offen=True)
            log("Der Bootloader ist schon entsperrt.")
            return
        if i.get("oem") != "1":
            datum = "Zuerst Einstellungen → Allgemeine Verwaltung → Datum und Uhrzeit: von Hand auf heute vor 2 Jahren stellen und das Handy neu starten. Dann " if e["art"] == "a21s" else ""
            hand = ("Jetzt am Handy: " + datum + ENTWICKLER + " → „OEM-Entsperrung“ einschalten."
                    + (" Das Handy löscht sich dabei." if e["art"] == "universal7904" else "") + " Fehlt der Schalter, das Handy eine Woche lang im WLAN eingeschaltet lassen und dann nochmal schauen.")
            self.d.step(job, log, "OEM-Entsperrung einschalten", 36, hand if datum else "Jarvis öffnet die Entwickleroptionen und schaltet „OEM-Entsperrung“ selbst ein. Fragt das Handy nach der PIN, bitte eingeben.")
            self._oem_warten(job, log, serie, 7200, hand, wlan=True, fertig=lambda: e["art"] == "universal7904" and not self.usb())
        sdk = str(i.get("sdk") or "")
        selbst = bool(a.get("ssid")) and sdk.isdigit() and int(sdk) >= 30
        nochmal = "Danach löscht sich das Handy und startet neu. Dann: Einrichtung überspringen, kein Konto anmelden" + (". " if selbst else ", mit dem WLAN verbinden. ") + ENTWICKLER + \
            " → „USB-Debugging“ einschalten und die Frage am Handy bestätigen. Den Rest macht Jarvis."
        if e["art"] == "universal7904":
            self.d.step(job, log, "Handy neu einrichten", 42, nochmal)
            self.warte(job, lambda: self.ist(serie, "device") and self.info(serie).get("oem") == "1", 14400, "Das Handy meldet sich noch nicht. Ist USB-Debugging an, einfach nochmal starten.")
        else:
            tasten = lambda: (e["down"].replace("Handy ausschalten.", "Jarvis hat das Handy ausgeschaltet. Das USB-Kabel abziehen.") if self._aus(job, log, serie) else e["down"]) \
                + " Auf dem Warnbild „Lauter“ LANG drücken, bis die Frage zum Entsperren kommt, dann mit „Lauter“ bestätigen. Das verlangt Samsung am Handy selbst. " + nochmal  # noqa: E731
            self.d.step(job, log, "Bootloader am Handy entsperren", 42, "Jetzt wird das Handy gelöscht. " + tasten())
            falsch = ("Das Handy ist im normalen Download-Modus („Downloading…“), dort lässt es sich NICHT entsperren. „Leiser“ + „Ein/Aus“ länger als 7 Sekunden halten, bis es neu startet. "
                      "Dann nochmal: " + e["down"] + " Auf dem Warnbild „Lauter“ LANG halten, nicht kurz drücken, bis die Frage zum Entsperren kommt, und mit „Lauter“ bestätigen. " + nochmal)
            v = {"seit": 0.0, "mal": 0, "wieder": False}

            def entsperrt():
                if self.ist(serie, "device"):
                    v["seit"] = 0.0
                    x = self.info(serie)
                    if offen(x):
                        return True
                    if v["wieder"] and x.get("modell") and self.sh(serie, "getprop sys.boot_completed") == "1":   # Jarvis hat es aus dem Download-Modus geholt: neuer Anlauf
                        v["wieder"] = False
                        if x.get("oem") == "0":
                            log("„OEM-Entsperrung“ ist wieder aus, Jarvis schaltet sie nochmal ein.")
                            self._oem_schalter(job, serie)
                        job["hinweis"] = "Nochmal, das Handy war im falschen Modus („Lauter“ wurde nur kurz gedrückt). " + tasten()
                    return False
                if not any(p in DOWNLOAD_PIDS for p in self.usb()):
                    v["seit"] = 0.0
                    if self._willkommen(serie):
                        job["hinweis"] = self._frisch(job, serie)
                    return False
                v["seit"] = v["seit"] or time.time()
                if job["hinweis"] == falsch or time.time() - v["seit"] < self.takt * 5:   # kurz warten: vielleicht ist es noch unterwegs
                    return False
                log("Das Handy ist im normalen Download-Modus statt auf dem Bild zum Entsperren.")
                v["mal"] += 1
                if v["mal"] <= 5 and self._aus_download(log, exe):
                    v.update(wieder=True, seit=0.0)
                    job["hinweis"] = "Das Handy war im falschen Modus. Jarvis startet es neu und schaltet es dann wieder aus, bitte kurz warten."
                else:
                    job["hinweis"] = falsch
                    v["wieder"] = True
                return False
            self.warte(job, entsperrt, 14400,
                       "Das Handy meldet sich noch nicht entsperrt. Ist USB-Debugging an, einfach nochmal starten, es geht dann hier weiter.")
        self.merken(offen=True)

    def _vbmeta(self, job: dict, log, exe: str, serie: str, e: dict, dat: dict, a: dict) -> None:
        wie = self.in_download(job, log, exe, serie, e, 46)
        self.d.step(job, log, "Prüfung beim Start abschalten (vbmeta)", 48, "")
        self.flash(job, log, exe, wie, "VBMETA", dat["vbmeta"], 48, 50, False)
        self.merken(vbmeta=True)
        self.d.step(job, log, "Handy nochmal neu einrichten", 50, "Das Handy verlangt jetzt „Auf Werkseinstellungen zurücksetzen“: bestätigen. Danach: " + self._frisch(job, serie))

        def wieder():
            if self._willkommen(serie):
                job["hinweis"] = self._frisch(job, serie)
            return self.ist(serie, "device")
        self.warte(job, wieder, 14400, "Das Handy meldet sich noch nicht. Ist USB-Debugging an, einfach nochmal starten, es geht dann hier weiter.")

    def _recovery(self, job: dict, log, exe: str, serie: str, e: dict, dat: dict, a: dict) -> None:
        for mal in (1, 2):
            self._bereit(job, log, exe, serie, e, a)   # auch nach Abbruch und Neustart: Sonst wartet Jarvis stumm, während das Handy auf „Willkommen!“ steht (Sven, 29.12.)
            wie = self.in_download(job, log, exe, serie, e, 52)
            self.d.step(job, log, "Lineage-Recovery aufspielen", 54, "")
            try:
                self.flash(job, log, exe, wie, "RECOVERY", dat["recovery"], 54, 57, True)
                break
            except RuntimeError as exc:
                if not re.search(r"LOKE|FAIL", str(exc)):
                    raise
                self.merken(online=False)
                if mal == 2:
                    raise RuntimeError("Das Handy hat die Recovery zweimal abgelehnt, es wurde nichts verändert. Bitte mach ein Foto vom Bildschirm im Download-Modus (Zeilen „KG STATE“, „FRP LOCK“, "
                                       f"„OEM LOCK“ und roter Text). Steht dort „Blocked By OEM Lock“, ist es noch gesperrt. Steht dort „KG STATE: PRENORMAL“, muss das Handy länger eingeschaltet im WLAN bleiben, manchmal 7 Tage. ({str(exc)[-120:]})") from exc
                log("Das Handy hat die Recovery abgelehnt: Es ist wieder gesperrt oder war nach dem Löschen noch nicht im Internet. Jarvis startet es normal, prüft beides und versucht es dann nochmal.")
        self.merken(recovery=True)
        self._ins_recovery(job, log, serie, e)

    def _ins_recovery(self, job: dict, log, serie: str, e: dict) -> None:
        self.d.step(job, log, "Am Handy in die Recovery", 58, "WICHTIG, ohne Pause: „Leiser“ + „Ein/Aus“ etwa 10 Sekunden halten, bis der Bildschirm schwarz wird. SOFORT danach: " + e["reco"]
                    + " In der Recovery: „Factory reset“ → „Format data / factory reset“ → bestätigen. Zurück, dann „Apply update“ → „Apply from ADB“. "
                    "Startet stattdessen das Samsung-System, brich hier ab und starte neu.")
        try:
            self.warte(job, self.mit_treiber(job, log, serie, lambda: self.ist(serie, "sideload")), 3600, "Das Handy wartet noch nicht auf das neue System. Einfach nochmal starten, es geht dann hier weiter.")
        except (RuntimeError, self.d.Stop):
            if self.ist(serie, "device") and not self.info(serie).get("lineage"):
                self.merken(recovery=False)   # Samsung-System lief wieder und hat die Recovery überschrieben: neu aufspielen
            raise
