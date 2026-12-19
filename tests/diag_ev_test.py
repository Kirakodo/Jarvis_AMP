"""Gerätediagnose, Punkt „Fehlerprotokolle“: je Fehlerart echte Behebungen (Sven 19.12.: nur „Ereignisanzeige öffnen“ half nicht).
Nachgebaut mit Svens echten Einträgen (DCOM 10005 GamingServices, .NET 1022, Dienst 7000/7009/7043, TPM-WMI 1801, HAXM, OVR).
Aufruf: python tests/diag_ev_test.py
"""
import os
import sys
import tempfile
import time
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

ROOT = Path(__file__).resolve().parent.parent
os.environ["JARVIS_DIAG_DIR"] = tempfile.mkdtemp(prefix="diag-ev-")
sys.path.insert(0, str(ROOT / "server" / "hud" / "assets"))
import jarvis_diag as d  # noqa: E402

fehler = []


def check(ok, text):
    print(("OK   " if ok else "FEHL ") + text)
    if not ok:
        fehler.append(text)


T = "2026-12-18T10:00:00"
E = lambda p, i, m="", a=None, t=T: {"p": p, "id": i, "lv": 2, "t": t, "log": "System", "m": m, "a": a or []}  # noqa: E731
ev = ([E("Microsoft-Windows-DistributedCOM", 10005, 'Fehler "87" in DCOM, als der Dienst "GamingServices" mit Argumenten …', ["87", "GamingServices", "Nicht verfügbar"])] * 4
      + [E(".NET Runtime", 1022, ".NET Runtime version 4.0.30319.0 - Fehler beim Initialisieren der Profilerstellungs-Infrastruktur")] * 2
      + [E("Service Control Manager", 7000, 'Der Dienst "Acme Updater" wurde aufgrund folgenden Fehlers nicht gestartet', ["Acme Updater", "%%2"])] * 2
      + [E("Service Control Manager", 7009, "Das Zeitlimit (30000 ms) wurde beim Verbindungsversuch mit dem Dienst Google Update-Dienst (gupdate) erreicht.",
           ["30000", "gupdate"])]
      + [E("Microsoft-Windows-TPM-WMI", 1801, "Die Zertifizierungsstelle/Schlüssel für den sicheren Start müssen aktualisiert werden.")]
      + [E("OVRServiceLauncher", 0, "…")]
      + [E("IntelHaxm", 3, "HAXM Failed to init VMX"), E("IntelHaxm", 6, "HAXM can't work on system without VT support")]
      + [E("Service Control Manager", 7043, 'Der Dienst "Windows-Sicherheitsdienst" konnte nach dem Empfang eines Steuerelements nicht richtig heruntergefahren werden.',
           ["Windows-Sicherheitsdienst"])]
      + [E("Contoso Tool", 42, "Etwas Seltsames")])
svcall = [{"n": "GamingServices", "d": "Gaming Services", "s": "Auto", "st": "Stopped", "p": r'"C:\Program Files\WindowsApps\Microsoft.GamingServices\GamingServices.exe"', "ex": True},
          {"n": "AcmeUpd", "d": "Acme Updater", "s": "Auto", "st": "Stopped", "p": r'"C:\Program Files\Acme\upd.exe"', "ex": False},
          {"n": "gupdate", "d": "Google Update-Dienst (gupdate)", "s": "Auto", "st": "Stopped", "p": r'"C:\Program Files (x86)\Google\Update\GoogleUpdate.exe" /svc', "ex": True},
          {"n": "SecurityHealthService", "d": "Windows-Sicherheitsdienst", "s": "Manual", "st": "Running", "p": r"C:\WINDOWS\system32\SecurityHealthService.exe", "ex": True}]
corprof = {"Machine|COR_ENABLE_PROFILING": "1", "Machine|COR_PROFILER": "{ABC}"}
p = d.ev_punkt(ev, svcall, corprof, {})
fx = {f["id"]: f for f in p["fixes"]}
print("Reparaturen:", ", ".join(fx))
check(len(fx) > 3, "mehr als nur „Ereignisanzeige öffnen“")
check("gaming" in fx, "DCOM 10005 GamingServices -> Gaming Services neu installieren")
check("netprof" in fx and fx["netprof"].get("admin"), ".NET 1022 + COR_PROFILER -> Profiler-Einträge entfernen (Admin)")
check("sbcert" in fx and fx["sbcert"]["gefahr"] == "hoch" and fx["sbcert"].get("neustart") and "BitLocker" in fx["sbcert"]["risiko"],
      "TPM-WMI 1801 -> Secure-Boot-Zertifikate (Risiko hoch, BitLocker-Hinweis)")
check("haxm" in fx and fx["haxm"].get("svc") == "IntelHaxm" and "vtbios" in fx, "HAXM -> abschalten oder VT-x im BIOS")
check("svcoff:AcmeUpd" in fx, "Dienst 7000 mit fehlendem Programm -> verwaisten Dienst abschalten")
check("svcdelay:gupdate" in fx and "svcman:gupdate" in fx, "gupdate-Zeitlimit 7009 -> verzögert starten / nur bei Bedarf")
check(not any(k.endswith("SecurityHealthService") for k in fx), "Windows-Sicherheitsdienst (7043) wird nie angefasst")
check(any(k.startswith("such:") and "Contoso" in fx[k]["name"] for k in fx), "Unbekannter Fehler -> Lösung suchen")
check("gesehen" in fx and "viewer" in fx, "Erledigt markieren + Ereignisanzeige bleiben")
check(all(f.get("gefahr") and f.get("risiko") and f.get("was") for f in fx.values()), "jede Reparatur nennt Gefahr, Risiko, was passiert")
check("Secure-Boot" in p["text"] or "Secure Boot" in p["text"], "Text erklärt die Ursachen")
safe = [f for f in p["fixes"] if f["gefahr"] == "gering" and "markieren" in f["name"]]
check(safe and "markieren" in safe[0]["name"], "„Erledigt markieren“ als solches erkennbar (sichere Punkte lassen es aus)")

# Behoben markieren: ältere Einträge zählen nicht mehr, neue schon
behoben = {"Microsoft-Windows-TPM-WMI|1801": time.mktime(time.strptime("2026-12-18T12:00:00", "%Y-%m-%dT%H:%M:%S"))}
p2 = d.ev_punkt(ev, svcall, corprof, behoben)
check("sbcert" not in {f["id"] for f in p2["fixes"]}, "nach Behebung: alter 1801-Eintrag ausgeblendet")
p3 = d.ev_punkt(ev + [E("Microsoft-Windows-TPM-WMI", 1801, "neu", t="2026-12-19T09:00:00")], svcall, corprof, behoben)
check("sbcert" in {f["id"] for f in p3["fixes"]}, "kommt der Fehler wieder, erscheint er neu")
d._ev_mark("a|1,b|2")
check(set(d._load(d.EV_FIXED)) >= {"a|1", "b|2"}, "Markieren speichert je Fehlerart")

# Routing + Admin-Aktionen
check(d._do_ev("ev.viewer", p, {}, {}, {}) is None, "Ereignisanzeige läuft weiter über den alten Weg")
check({"svc_cfg", "net_prof", "sb_cert"} <= set(d.ADMIN_OK), "Admin-Aktionen registriert")
try:
    d._adm_svc_cfg({"name": "x; rm", "mode": "disabled"})
    check(False, "ungültiger Dienstname abgelehnt")
except ValueError:
    check(True, "ungültiger Dienstname abgelehnt")
try:
    d._adm_svc_cfg({"name": "Spooler", "mode": "boot"})
    check(False, "Start-Modus boot nur für HAXM")
except ValueError:
    check(True, "Start-Modus boot nur für HAXM")
check(d._svc_win({"p": r"C:\WINDOWS\system32\svchost.exe -k netsvcs"}) and not d._svc_win({"p": r"C:\Program Files\Acme\upd.exe"}), "Windows-Dienste erkannt")
check(d.VERSION >= 7, "Admin-Helfer-Version erhöht (alter Helfer erneuert sich)")
# Windows-Startdateien: „/f UEFI“ nur zusammen mit „/s“ (sonst zeigt bcdboot nur seine Hilfe, Svens PC 19.12.)
for c in d._bcdboot_cmds(r"C:\Windows", "S"):
    check("/f" not in c or "/s" in c, f"bcdboot-Aufruf gültig: {' '.join(c)}")
calls = []
orig_run = d._run
d._run = lambda cmd, *x, **k: calls.append(cmd) or ((0, "Startdateien wurden erfolgreich erstellt.") if cmd[0] == "bcdboot" and "/s" in cmd else
                                                  (0, "") if cmd[0] == "mountvol" else (1, "BCDBOOT [/l] [/s] [/f] Hilfe"))
r = d._adm_bcdboot({})
d._run = orig_run
check(r["ok"] and "neu" in r["meldung"] and any(c[0] == "mountvol" and c[-1] == "/d" for c in calls), "Ausweichweg über eingebundene EFI-Partition, danach wieder ausgehängt")
d._run = lambda cmd, *x, **k: (1, "BCDBOOT Hilfe ows /s h:") if cmd[0] == "bcdboot" else (1, "Zugriff verweigert")
r = d._adm_bcdboot({})
d._run = orig_run
check(not r["ok"] and "nicht schreiben" in r["meldung"] and "ows /s" not in r["meldung"], "Fehlschlag klar gemeldet (keine Hilfe-Ausgabe)")
# Bauteile im Tiefenscan (Sven 19.12.): Batterie, Netzteil, Lüfter, Temperaturen; Lüftersteuerung optimieren
lhm = [{"t": "Voltage", "n": "VBAT", "v": 2.41}, {"t": "Voltage", "n": "+12V", "v": 11.9, "mn": 10.9}, {"t": "Voltage", "n": "+5V", "v": 5.02},
       {"t": "Voltage", "n": "+3.3V", "v": 3.31}, {"t": "Voltage", "n": "Vcore", "v": 1.2}, {"t": "Fan", "n": "CPU Fan", "v": 0, "mx": 1400},
       {"t": "Fan", "n": "System Fan #1", "v": 800}, {"t": "Temperature", "n": "CPU Package", "v": 96}, {"t": "Temperature", "n": "GPU Core", "v": 60}]
k = d.komponenten_punkt(lhm, "", [{"id": "0", "rerr": 2, "wear": 10}], 1, "Gigabyte Technology Co., Ltd. Z390 AORUS PRO-CF", False, "passiv")
kf = {f["id"]: f for f in k["fixes"]}
check(k["status"] == "fehler", "Bauteile: Fehler erkannt")
check("leer" in k["wert"] or "leer" in k["text"], "leere BIOS-Batterie (2,41 V) erkannt")
check("12 V" in k["text"], "12-V-Schiene fiel zeitweise zu tief (10,9 V)")
check("CPU-Lüfter steht" in k["text"], "stehender CPU-Lüfter erkannt")
check({"batterie", "strom", "luefter", "cool", "kurve"} <= set(kf), f"passende Behebungen ({', '.join(kf)})")
check(all(kf[x].get("selbst") and kf[x].get("schritte") and kf[x].get("bild") for x in ("batterie", "strom", "luefter", "kurve")), "Handgriffe als „Du musst selbst“ mit Schritten + Bild")
check("Z390 AORUS PRO-CF" in kf["batterie"]["ort"] and kf["batterie"].get("url"), "Ort nennt das Mainboard + Link zum Handbuch")
check("Smart Fan" in " ".join(kf["kurve"]["schritte"]), "Gigabyte: Lüfterkurve über Smart Fan")
check(kf["cool"].get("admin") and kf["cool"]["gefahr"] == "gering", "Windows-Kühlung aktiv als Reparatur")
check("Nicht per Software messbar" in k["text"], "sagt ehrlich, was Software nicht messen kann")
check("Laufwerk 0" in k["text"] and "WHEA" in k["text"], "Laufwerks- und RAM-Fehler mit drin")
k2 = d.komponenten_punkt([], "", [], 0)
check(k2["status"] == "info" and "lhm" in {f["id"] for f in k2["fixes"]}, "ohne Sensoren: LibreHardwareMonitor einrichten anbieten")
k3 = d.komponenten_punkt([{"t": "Voltage", "n": "VBAT", "v": 3.1}, {"t": "Voltage", "n": "+12V", "v": 12.1}, {"t": "Fan", "n": "CPU Fan", "v": 900, "mx": 1400}], "", [], 0)
check(k3["status"] == "ok" and not [f for f in k3["fixes"]], "alles gut: grün, keine Behebungen")
r = d._do_fix({"id": "komp"}, kf["batterie"], {}, {})
check(r.get("manuell") and "selbst" in r["meldung"] and "CR2032" in r["meldung"], "per Sprache: Anleitung statt Ausführung")
check("cool" in d.ADMIN_OK, "Kühlung als Admin-Aktion")
html = (ROOT / "server" / "hud" / "index.html").read_text(encoding="utf-8")
check("Du musst selbst" in html and "selbstCard" in html and "cmos:" in html, "Fenster zeigt „Du musst selbst“ mit Bild")
src = (ROOT / "server" / "hud" / "assets" / "jarvis_diag.py").read_text(encoding="utf-8")
check("$o.svcall=" in src and "$o.corprof=" in src and "a=@($_.Properties" in src, "Windows-Scan liest Dienste, Profiler und Event-Parameter")

# --- Alte Prüfung (vor dem Update) wird erkannt und neu geprüft (Sven 19.12.: sah weiter nur „Ereignisanzeige öffnen“)
d._save(d.LAST_FILE, {"punkte": [{"id": "ev", "fixes": [{"id": "viewer"}]}], "version": d.VERSION - 1, "zeit": time.time()})
check(d.handle({"aktion": "letzte"}).get("veraltet") is True, "Prüfung einer älteren Version gilt als veraltet")
d._save(d.LAST_FILE, {"punkte": [{"id": "ev", "fixes": []}], "version": d.VERSION, "zeit": time.time()})
check(not d.handle({"aktion": "letzte"}).get("veraltet"), "aktuelle Prüfung nicht veraltet")
check("j.veraltet && !scan" in (ROOT / "server" / "hud" / "index.html").read_text(encoding="utf-8"), "Fenster prüft bei veralteter Prüfung neu")

print()
print("Alles gut." if not fehler else f"{len(fehler)} Fehler:\n- " + "\n- ".join(fehler))
sys.exit(1 if fehler else 0)
