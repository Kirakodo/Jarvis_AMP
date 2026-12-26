"""Alte Handys per USB in den Jarvis-Cluster holen. Läuft am PC oder Raspberry Pi, an dem das Handy steckt (hud_server.py ruft es auf).

Zwei Wege:
  einrichten  Helfer-App aufs vorhandene Android spielen. Löscht nichts, geht mit jedem Android ab 7.
  umflashen   Samsung-Handys mit LineageOS neu aufsetzen (löscht alles), danach einrichten. Nur Modelle, für die LineageOS gerade
              gebaut wird (samsung_lineage.json aus dem LineageOS-Wiki). Ablauf wie in der Anleitung dort, mit samloader-rs.

Ein Auftrag zum Umflashen besteht aus Schritten, zwischen denen am Handy Tasten gedrückt werden müssen. Jarvis erkennt am USB-Kabel,
wann es weitergeht. Schutz für fremde Geräte: Angefasst wird nur das eine Handy, dessen Seriennummer der Nutzer bestätigt hat und die das Betriebssystem
am USB-Kabel sieht (nie über WLAN), und nie ein Handy mit SIM-Karte oder normaler Jarvis-App. Im Zweifel bricht Jarvis ab. Bricht der Ablauf ab, macht ein neuer Start dort weiter, wo das Handy gerade steht (stand.json).
"""
from __future__ import annotations

import json
import os
import re
import sys
import time
import urllib.request
from pathlib import Path

HIER = Path(__file__).resolve().parent
PKG = "de.devsven.jarvis.helfer"
NORMAL = "de.devsven.jarvis"
API = os.environ.get("JARVIS_LINEAGE_API", "https://download.lineageos.org/api/v2/devices/{code}/builds")
SAMLOADER = "https://github.com/topjohnwu/samloader-rs/releases/download/3.0.0/samloader-v3.0.0-{os}.zip"
SAMLOADER_SHA = {"linux-x86_64": "da8517eaef5934df3717c76c6b4e383b269b145e1adece43674eb93097ab769e", "linux-aarch64": "db4a3ad7f446fa0d6641b6f92a0cf9860725ebf0c5bfc071d322e5a832c21064",
                 "windows-x86_64": "37e3b6a62add0626b25a3f8a777b27cf2df5cb2253919f93de07de5c79752932", "windows-aarch64": "2db2517ef43164818f369fe282e2e4fa6f90421f2355a3cd13309ae189755894"}
MIN_SDK = 24
VID, DOWNLOAD_PIDS = "04e8", ("685d", "6601", "68c3")
RISIKO = ("Umflashen löscht ALLES auf dem Handy: Fotos, Chats, Apps, Konten. Samsung-Garantie und Knox (Samsung Pay, Secure Folder) sind danach für immer weg, "
          "auch wenn du später wieder Samsungs System aufspielst. Geht etwas schief, kann das Handy unbrauchbar werden. "
          "Entferne vorher am Handy dein Google- und Samsung-Konto, sonst sperrt es sich danach.")
ENTWICKLER = ("Einstellungen → Telefoninfo → Softwareinformationen → 7-mal auf „Buildnummer“ tippen. Danach Einstellungen → Entwickleroptionen")
PROPS = {"hersteller": "ro.product.manufacturer", "modell": "ro.product.model", "geraet": "ro.product.device", "name": "ro.product.marketname", "android": "ro.build.version.release",
         "sdk": "ro.build.version.sdk", "abi": "ro.product.cpu.abi", "oneui": "ro.build.version.oneui", "sperre": "ro.boot.flash.locked", "vb": "ro.boot.verifiedbootstate",
         "oem": "sys.oem_unlock_allowed", "boot": "ro.boot.bootloader", "lineage": "ro.lineage.version", "serie": "ro.serialno", "sim": "gsm.sim.state"}


def tabelle() -> dict:
    return json.loads((HIER / "samsung_lineage.json").read_text(encoding="utf-8"))["modelle"]


def modell_kurz(m: str) -> str:
    return re.split(r"[/\s]", str(m or "").strip().upper())[0]


def q(s: str) -> str:
    return "'" + str(s).replace("'", "'\\''") + "'"


def eigenes(i: dict) -> str:
    """Grund, warum das ein Handy in Benutzung ist und nie angefasst wird, sonst leer."""
    if any(x.strip().upper() in ("READY", "LOADED", "PIN_REQUIRED", "PUK_REQUIRED", "NETWORK_LOCKED", "PERM_DISABLED") for x in str(i.get("sim") or "").split(",")):
        return "Geschützt: In diesem Handy steckt eine SIM-Karte, es sieht nach deinem eigenen aus. Ist es wirklich ein altes, nimm erst die SIM heraus (eSIM am Handy löschen)."
    if i.get("jarvis"):
        return "Geschützt: Auf diesem Handy ist deine normale Jarvis-App, es sieht nach deinem eigenen aus. Ist es wirklich ein altes, deinstalliere dort erst die Jarvis-App."
    return ""


def bewerten(i: dict) -> dict:
    """Was geht mit diesem Handy? {app, app_grund, flash, flash_grund, art, name}"""
    m = modell_kurz(i.get("modell"))
    e = tabelle().get(m) or {}
    samsung = "samsung" in (i.get("hersteller") or "").lower() or bool(e)
    name = e.get("name") or i.get("name") or i.get("modell") or "Handy"
    if samsung and not name.lower().startswith("samsung"):
        name = "Samsung " + name
    r = {"name": name, "modell": m, "app": True, "app_grund": "", "flash": False, "flash_grund": "", "art": e.get("art", "")}
    sdk = int(i.get("sdk") or 0) if str(i.get("sdk") or "0").isdigit() else 0
    if sdk and sdk < MIN_SDK:
        r.update(app=False, app_grund=f"Android {i.get('android')} ist zu alt, die Helfer-App braucht mindestens Android 7.")
    elif "arm" not in (i.get("abi") or "arm"):
        r.update(app=False, app_grund="Dieser Prozessor passt nicht zur Helfer-App.")
    fest = i.get("sperre") != "0" and i.get("vb") != "orange"
    oneui = int(i["oneui"]) if str(i.get("oneui") or "").isdigit() else 0
    if not samsung:
        g = "Umflashen baut Jarvis nur für Samsung-Handys. Die Helfer-App reicht aber völlig."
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
    r["flash_grund"] = g
    if e1 := eigenes(i):
        r.update(app=False, app_grund=e1, flash=False, flash_grund=e1, eigen=True)
    return r


class Handy:
    """d = Dienste vom HUD: run(cmd, timeout), stream(job, log, cmd, p0, p1, timeout, fehler), download(job, log, url, ziel, sha, groesse, p0, p1),
    step(job, log, name, pct, hinweis), tools(job, log, p0, p1), adb(), sudo (bool), ordner (Path), fremd(props) -> bool, Stop (Ausnahme beim Abbrechen)."""

    def __init__(self, d):
        self.d = d
        self.takt = 2.0

    # ---------------- Was steckt am Kabel? ----------------
    def kabel(self) -> list[tuple[str, str, str]]:
        """(Hersteller, Produkt, Seriennummer) von allem, was das Betriebssystem wirklich am USB-Kabel sieht. Nicht lesbar = leer = nichts erlaubt."""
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
        """Nur echte USB-Geräte. WLAN-Debugging (IP:Port, adb-…_adb-tls-connect._tcp) und Emulatoren fallen immer raus."""
        serie = str(serie or "")
        if not re.fullmatch(r"[A-Za-z0-9]{4,40}", serie):
            return False
        return any(n.lower() == serie.lower() for _v, _p, n in self.kabel())

    def pruefen(self, serie: str) -> None:
        if not self.am_kabel(serie):
            raise RuntimeError("Das ausgewählte Handy steckt nicht (mehr) am USB-Kabel. Jarvis hat angehalten, damit kein anderes Gerät getroffen wird.")

    def pruefen_eigen(self, serie: str) -> dict:
        """Vor jedem Eingriff: richtiges Gerät am Kabel und nicht das Handy, das jemand benutzt."""
        self.pruefen(serie)
        i = self.info(serie)
        if not i.get("modell"):
            raise RuntimeError("Das Handy nennt sein Modell nicht. Jarvis fasst es deshalb nicht an.")
        if i.get("serie") and i["serie"].lower() != serie.lower():
            raise RuntimeError("Die Seriennummer am Kabel passt nicht zum Handy. Jarvis fasst es deshalb nicht an.")
        if g := eigenes(i):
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
        am = {n.lower() for _v, _p, n in self.kabel()}
        return [(t[0], t[1]) for t in (ln.split() for ln in out.splitlines()[1:]) if len(t) >= 2 and re.fullmatch(r"[A-Za-z0-9]{4,40}", t[0]) and t[0].lower() in am]

    def info(self, serie: str) -> dict:
        cmd = "; ".join(f'echo "{k}=$(getprop {p})"' for k, p in PROPS.items()) + '; echo "ram=$(head -1 /proc/meminfo)"; dumpsys battery | grep -E "^ *(level|temperature):"; ' \
            f"dumpsys package {PKG} | grep -m1 versionName; echo \"jarvis=$(pm path {NORMAL})\""
        i: dict = {}
        for ln in self.sh(serie, cmd).splitlines():
            k, _, v = ln.strip().partition("=")
            if k in PROPS:
                i[k] = v.strip()
            elif k == "ram" and (m := re.search(r"(\d+)", v)):
                i["ram_gb"] = round(int(m[1]) / 1024 / 1024, 1)
            elif k == "jarvis":
                i["jarvis"] = v.strip().startswith("package:")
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
                if r := bis():
                    return r
                if weiter and job.get("weiter"):
                    return True
                time.sleep(self.takt)
        finally:
            job["frage"] = False
        raise RuntimeError(fehler)

    def ist(self, serie: str, *arten) -> bool:
        return any(s == serie and a in arten for s, a in self.liste())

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
        if a.get("ssid"):
            if int(i.get("sdk") or 0) >= 30:
                self.sh(serie, "svc wifi enable")
                r = self.sh(serie, f"cmd wifi connect-network {q(a['ssid'])} " + (f"wpa2 {q(a['passwort'])}" if a.get("passwort") else "open"), 40)
                log(f"WLAN „{a['ssid']}“: {r[-120:] or 'eingetragen'}")
            else:
                log("WLAN bitte am Handy selbst einrichten, dieses Android nimmt es nicht per Kabel an.")
        self.d.step(job, log, "Helfer-App aufspielen", p(0.2), "")
        apk = self.d.ordner / "jarvis_helfer.apk"
        apk.unlink(missing_ok=True)   # immer die neueste
        self.d.download(job, log, a["apk"], apk, "", 0, p(0.2), p(0.55))
        c, out = self.adb(serie, "install", "-r", "-g", str(apk), timeout=600)
        if "INSTALL_FAILED_UPDATE_INCOMPATIBLE" in out or "INSTALL_FAILED_VERSION_DOWNGRADE" in out:
            log("Eine andere Fassung der Helfer-App ist drauf, sie wird ersetzt.")
            self.adb(serie, "uninstall", PKG)
            c, out = self.adb(serie, "install", "-r", "-g", str(apk), timeout=600)
        if c != 0 or "Success" not in out:
            raise RuntimeError("Die Helfer-App ließ sich nicht installieren: " + out[-200:] + (" Am Handy Platz schaffen." if "STORAGE" in out else ""))
        self.d.step(job, log, "Nur noch Helfer: Startbildschirm, Akku, Schlaf", p(0.7), "")
        self.sh(serie, f"am force-stop {PKG}; pm clear {PKG}")   # alte Server-Daten weg, sonst nimmt die App keine neuen an
        for cmd in (f"pm grant {PKG} android.permission.POST_NOTIFICATIONS", f"cmd appops set {PKG} REQUEST_INSTALL_PACKAGES allow", f"cmd appops set {PKG} RUN_ANY_IN_BACKGROUND allow",
                    f"dumpsys deviceidle whitelist +{PKG}", f"cmd package set-home-activity {PKG}/.Konsole", "settings put global wifi_sleep_policy 2", "settings put system screen_off_timeout 60000"):
            log(f"· {cmd[:76]} {self.sh(serie, cmd)[-60:]}")
        if "samsung" in (i.get("hersteller") or "").lower():
            self.sh(serie, "settings put global protect_battery 1")   # lädt nur bis etwa 80 bis 85 %, schont den alten Akku am Dauerstrom
        self.d.step(job, log, "Mit deinem Jarvis verbinden", p(0.88), "")
        if not str(a.get("url") or "").startswith("https://"):
            raise RuntimeError("Die Adresse deines Jarvis-Servers ist unbekannt. Bitte Jarvis am PC einmal öffnen und nochmal versuchen.")
        r = self.sh(serie, f"am start -n {PKG}/.Konsole --es url {q(a['url'])} --es fp {q(a.get('fp') or '')} --es id {q(a['id'])} --es token {q(a['token'])}")
        if "Error" in r:
            raise RuntimeError("Die Helfer-App startet nicht: " + r[-200:])
        t0 = time.time()
        while time.time() - t0 < 15 and not self.sh(serie, f"pidof {PKG}"):
            time.sleep(min(1.0, self.takt))
        if not self.sh(serie, f"pidof {PKG}"):
            raise RuntimeError("Die Helfer-App ist nach dem Start gleich wieder zugegangen.")
        job["geraet"] = {"serie": serie, "name": b["name"], "modell": b["modell"], "android": i.get("android"), "lineage": i.get("lineage") or ""}
        return f"{b['name']} ist jetzt Cluster-Helfer. Lass es am Ladegerät und im WLAN, auf dem Bildschirm siehst du die Konsole."

    # ---------------- Weg 2: Umflashen ----------------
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
            import zipfile  # noqa: PLC0415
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
        if self.ist(serie, "device", "recovery"):
            if self.ist(serie, "device"):
                self.pruefen_eigen(serie)
            self.adb(serie, "reboot", "download")
        self.d.step(job, log, "In den Download-Modus", pct, "Das Handy startet in den Download-Modus (blaues Bild, „Downloading“). Klappt das nicht von selbst: " + e["down"]
                    + " Beim Warnbild einmal kurz „Lauter“ drücken.")
        t0 = time.time()

        def da():
            if os.name == "nt" and time.time() - t0 > 90 and "685d" in self.usb():
                job["hinweis"] = ("Windows gibt das Handy im Download-Modus nicht frei. Am einfachsten steckst du es an einen Raspberry Pi mit Jarvis und startest dort nochmal, "
                                  "es geht dann genau hier weiter.")
            return self.download_da(exe)
        return self.warte(job, da, 1800, "Das Handy ist nicht im Download-Modus angekommen. Es wurde nichts verändert, du kannst jederzeit neu starten.")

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
        st = self.merken(serie=serie, modell=b["modell"])
        log(f"{b['name']} ({b['modell']}), Weg {e['art']}")

        if not fertig:
            d.step(job, log, "LineageOS laden und prüfen", 5, "")
            dat = self.dateien(job, log, e, 5, 35)
            log(f"LineageOS {dat['version']} für {e['code']} ist geladen und geprüft.")
            if not self.ist(serie, "sideload"):
                if not st.get("recovery"):
                    self._entsperren(job, log, serie, e, st)
                    if e["art"] == "qcom" and not self.stand().get("vbmeta"):
                        self._vbmeta(job, log, exe, serie, e, dat)
                    self._recovery(job, log, exe, serie, e, dat)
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
            d.step(job, log, "Erster Start mit LineageOS", 83, "Steht am Handy eine Frage, „Yes“ wählen. Dann „Reboot system now“. Der erste Start dauert bis zu 10 Minuten. Danach: Einrichtung durchklicken "
                   "und mit dem WLAN verbinden, kein Konto nötig. Dann Einstellungen → Über das Telefon → 7-mal auf „Build-Nummer“ tippen, Einstellungen → System → Entwickleroptionen → "
                   "„USB-Debugging“ einschalten und die Frage am Handy bestätigen.")
            self.warte(job, lambda: self.ist(serie, "device") and self.info(serie).get("lineage"), 7200,
                       "Das Handy meldet sich noch nicht mit LineageOS. Ist USB-Debugging an, einfach nochmal starten, es geht dann hier weiter.")
        text = self.einrichten(job, log, {**a, "serie": serie}, 85, 99)
        self.merken(fertig=True)
        return "Umgeflasht: " + text

    def _entsperren(self, job: dict, log, serie: str, e: dict, st: dict) -> None:
        """Bootloader entsperren. Das Entscheidende passiert mit Absicht am Handy selbst: Schalter umlegen, Taste halten, bestätigen."""
        i = self.info(serie) if self.ist(serie, "device") else {}
        offen = lambda x: x.get("sperre") == "0" or x.get("vb") == "orange"  # noqa: E731
        if offen(i) or st.get("offen"):
            self.merken(offen=True)
            log("Der Bootloader ist schon entsperrt.")
            return
        if i.get("oem") != "1":
            datum = "Zuerst Einstellungen → Allgemeine Verwaltung → Datum und Uhrzeit: von Hand auf heute vor 2 Jahren stellen und das Handy neu starten. Dann " if e["art"] == "a21s" else ""
            self.d.step(job, log, "OEM-Entsperrung einschalten", 36, "Jetzt am Handy, WLAN muss an sein: " + datum + ENTWICKLER + " → „OEM-Entsperrung“ einschalten."
                        + (" Das Handy löscht sich dabei." if e["art"] == "universal7904" else "") + " Fehlt der Schalter, das Handy eine Woche lang im WLAN eingeschaltet lassen und dann nochmal schauen.")
            self.warte(job, lambda: (self.ist(serie, "device") and self.info(serie).get("oem") == "1") or (e["art"] == "universal7904" and not self.usb()), 7200,
                       "Die OEM-Entsperrung ist noch aus. Es wurde nichts verändert.", weiter=True)
        nochmal = "Danach löscht sich das Handy und startet neu. Dann: Einrichtung überspringen, mit dem WLAN verbinden, kein Konto anmelden. " + ENTWICKLER + \
            ": „OEM-Entsperrung“ muss noch an sein, dazu „USB-Debugging“ einschalten und die Frage am Handy bestätigen."
        if e["art"] == "universal7904":
            self.d.step(job, log, "Handy neu einrichten", 42, nochmal)
            self.warte(job, lambda: self.ist(serie, "device") and self.info(serie).get("oem") == "1", 14400, "Das Handy meldet sich noch nicht. Ist USB-Debugging an, einfach nochmal starten.")
        else:
            self.d.step(job, log, "Bootloader am Handy entsperren", 42, "Jetzt wird das Handy gelöscht. " + e["down"] + " Auf dem Warnbild „Lauter“ LANG drücken, bis die Frage zum Entsperren kommt, "
                        "dann mit „Lauter“ bestätigen. " + nochmal)
            self.warte(job, lambda: self.ist(serie, "device") and offen(self.info(serie)), 14400,
                       "Das Handy meldet sich noch nicht entsperrt. Ist USB-Debugging an, einfach nochmal starten, es geht dann hier weiter.")
        self.merken(offen=True)

    def _vbmeta(self, job: dict, log, exe: str, serie: str, e: dict, dat: dict) -> None:
        wie = self.in_download(job, log, exe, serie, e, 46)
        self.d.step(job, log, "Prüfung beim Start abschalten (vbmeta)", 48, "")
        self.flash(job, log, exe, wie, "VBMETA", dat["vbmeta"], 48, 50, False)
        self.merken(vbmeta=True)
        self.d.step(job, log, "Handy nochmal neu einrichten", 50, "Das Handy verlangt jetzt „Auf Werkseinstellungen zurücksetzen“: bestätigen. Dann wieder: Einrichtung überspringen, WLAN, kein Konto. "
                    + ENTWICKLER + ": „OEM-Entsperrung“ muss an sein, „USB-Debugging“ einschalten und die Frage bestätigen.")
        self.warte(job, lambda: self.ist(serie, "device"), 14400, "Das Handy meldet sich noch nicht. Ist USB-Debugging an, einfach nochmal starten, es geht dann hier weiter.")

    def _recovery(self, job: dict, log, exe: str, serie: str, e: dict, dat: dict) -> None:
        wie = self.in_download(job, log, exe, serie, e, 52)
        self.d.step(job, log, "Lineage-Recovery aufspielen", 54, "")
        self.flash(job, log, exe, wie, "RECOVERY", dat["recovery"], 54, 57, True)
        self.merken(recovery=True)
        self._ins_recovery(job, log, serie, e)

    def _ins_recovery(self, job: dict, log, serie: str, e: dict) -> None:
        self.d.step(job, log, "Am Handy in die Recovery", 58, "WICHTIG, ohne Pause: „Leiser“ + „Ein/Aus“ etwa 10 Sekunden halten, bis der Bildschirm schwarz wird. SOFORT danach: " + e["reco"]
                    + " In der Recovery: „Factory reset“ → „Format data / factory reset“ → bestätigen. Zurück, dann „Apply update“ → „Apply from ADB“. "
                    "Startet stattdessen das Samsung-System, brich hier ab und starte neu.")
        try:
            self.warte(job, lambda: self.ist(serie, "sideload"), 3600, "Das Handy wartet noch nicht auf das neue System. Einfach nochmal starten, es geht dann hier weiter.")
        except (RuntimeError, self.d.Stop):
            if self.ist(serie, "device") and not self.info(serie).get("lineage"):
                self.merken(recovery=False)   # Samsung-System lief wieder und hat die Recovery überschrieben: neu aufspielen
            raise
