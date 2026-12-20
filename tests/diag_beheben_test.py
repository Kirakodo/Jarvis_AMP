"""Diagnose: Beheben auf jedem Gerät (Sven 20.12.: „Die Diagnose gibt mir keine Fehlerbehebung. Baue sie gründlich aus, dass ich damit
alles bis ins kleinste Detail auf jedem Gerät beheben kann.“)
Prüft: jeder Punkt mit Problem hat eine Aktion, Echo/R1-App bekommt die USB-Tiefenprüfung dazu (Reparaturen laufen über den PC),
Home Assistant als Diagnose-Gerät, geschützte Windows-Dienste (Gaming Services, Fehler 5) mit Ausweichwegen, Sprache, App-Quelltext.
Aufruf: python tests/diag_beheben_test.py   Braucht: fastapi, httpx, psutil.
"""
import asyncio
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
tmp = Path(tempfile.mkdtemp(prefix="hud-diag-beheben-"))
shutil.copy2(ROOT / "server" / "hud" / "hud_server.py", tmp / "hud_server.py")
(tmp / "assets").mkdir()
shutil.copy2(ROOT / "server" / "hud" / "assets" / "jarvis_diag.py", tmp / "assets" / "jarvis_diag.py")
(tmp / "autoupdate.flag").write_text("0", encoding="ascii")
for k in [k for k in os.environ if k.startswith(("JARVIS_", "OPENJARVIS_"))]:
    os.environ.pop(k)
os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["JARVIS_DIAG_DIR"] = tempfile.mkdtemp(prefix="diag-state-")
os.chdir(tmp)
sys.path.insert(0, str(tmp))
import hud_server as h  # noqa: E402

fehler = []


def check(ok, msg):
    print(("OK   " if ok else "FEHL ") + str(msg)[:300])
    if not ok:
        fehler.append(str(msg)[:300])


d = h._diag()

# ---- 1. Geschützter Windows-Dienst (Gaming Services): sc.exe -> Fehler 5 -> Registry -> SYSTEM -> ehrliche Meldung
calls = []
modes = {"GamingServices": "auto"}


def fake_run(cmd, timeout=30, **kw):
    calls.append(cmd)
    if cmd[:2] == ["sc.exe", "qc"]:
        m = modes.get(cmd[2], "auto")
        st = {"auto": "2   AUTO_START", "demand": "3   DEMAND_START", "disabled": "4   DISABLED"}[m]
        return 0, f"START_TYPE         : {st}\nBINARY_PATH_NAME   : \"C:\\Program Files\\WindowsApps\\Microsoft.GamingServices\\GamingServices.exe\""
    if cmd[:2] == ["sc.exe", "config"]:
        return 5, "[SC] OpenService FEHLER 5:\n\nZugriff verweigert"
    if cmd[0] == "reg":
        return (0, "ok") if REG_OK[0] else (1, "FEHLER: Zugriff verweigert")
    return 0, ""


REG_OK = [True]
orig_run, orig_sleep = d._run, d.time.sleep
d._run, d.time.sleep = fake_run, (lambda s: None)
try:
    def reg_set(*_a, **_k):
        modes["GamingServices"] = "demand"
    REG_OK[0] = True
    d_run2 = fake_run

    def run_reg(cmd, timeout=30, **kw):
        r = d_run2(cmd, timeout)
        if cmd[0] == "reg" and REG_OK[0] and "Start" in cmd:
            modes["GamingServices"] = "demand"
        return r
    d._run = run_reg
    r = d._adm_svc_cfg({"name": "GamingServices", "mode": "demand"})
    check(r.get("ok") and "Registry" in r.get("meldung", ""), f"Fehler 5: Ausweg über die Registry klappt ({r.get('meldung')})")

    modes["GamingServices"] = "auto"
    REG_OK[0] = False
    calls.clear()
    r = d._adm_svc_cfg({"name": "GamingServices", "mode": "demand"})
    check(not r.get("ok") and r.get("geschuetzt"), "alle Wege verweigert: als geschützt gemeldet")
    check("Zugriff verweigert" in r.get("meldung", "") and "Lösung suchen" in r.get("meldung", "") and "erledigt" in r.get("meldung", ""),
          "klare Meldung mit Ausweichwegen (Lösung suchen, als erledigt markieren)")
    check(any("SYSTEM" in c for c in calls if c and c[0] == "schtasks"), "Ausweg als SYSTEM (geplante Aufgabe) wurde versucht")
    check(any(c[:2] == ["schtasks", "/delete"] for c in calls), "einmalige SYSTEM-Aufgabe wird wieder gelöscht")
    check(d._svc_geschuetzt("GamingServices"), "geschützter Dienst gemerkt: wird nicht mehr zum Umstellen angeboten")
    check(d._verweigert(1, "Access is denied.") and not d._verweigert(1060, "Der angegebene Dienst ist nicht installiert"), "Fehler 5 sicher erkannt (de/en)")
finally:
    d._run, d.time.sleep = orig_run, orig_sleep

# ---- 2. USB-Prüfung (Echo/R1): jeder Problem-Punkt mit Reparatur
heiss = {"prop": {"ro.product.model": "Echo Spot", "ro.product.device": "rook"}, "bmode": "0", "bright": "200", "rates": [60.0],
         "kdisp": [], "ldisp": [], "temps": [78000], "ac": True, "volt": 4500, "level": -1, "present": False,
         "mem": (2000000, 100000), "crash": ["FATAL EXCEPTION: main", "Process: de.devsven.jarvis"], "etags": [("Jarvis", 3)],
         "jarvis": "3.1.200", "wlan": "Zuhause", "jurl": "https://1.2.3.4:8765", "up": 100}
pts = {p["id"]: p for p in d.adb_punkte(heiss)}
for pid, want in (("temp", {"killall", "dimmen", "reboot"}), ("ram", {"killall", "trim", "reboot"}), ("logs", {"jarvisneu", "doze", "logclear"}),
                  ("app", {"jarvisneu", "doze"})):
    got = {f["id"] for f in pts[pid].get("fixes") or []}
    check(want <= got, f"USB-Punkt {pid}: Reparaturen {sorted(want)} (hat {sorted(got)})")
check(pts["strom"]["status"] == "warn" and any(f.get("selbst") for f in pts["strom"]["fixes"]), "schwaches Netzteil: „Du musst selbst“ mit Schritten")
check(all(f.get("gefahr") and f.get("risiko") for p in pts.values() for f in p.get("fixes") or [] if not f.get("selbst")), "jede USB-Reparatur nennt Gefahr + Risiko")
sh = []
d._sh = lambda serial, cmd, timeout=30: (sh.append(cmd), "Added: de.devsven.jarvis")[1]
for fid in ("killall", "trim", "dimmen", "jarvisneu", "doze", "logclear"):
    r = d.adb_fix("ABC123", fid)
    check(r.get("ok"), f"USB-Reparatur {fid} läuft ({r.get('meldung', r.get('fehler'))})")
check(any("deviceidle whitelist +de.devsven.jarvis" in c for c in sh) and any("logcat -c" in c for c in sh), "adb-Befehle wie erwartet")


# ---- 3. Server: Anreichern, USB-Zwilling, Routing, Plan
async def main():
    h._db_init()
    h._diag_cache.clear()
    h._diag_hosts.clear()
    now = h.time.time()
    h._diag_hosts["and-dev42"] = {"name": "Amazon Echo Spot", "art": "android", "os": "Android 11", "seen": now}
    h._diag_hosts["adb-G0X1"] = {"name": "Echo Spot (USB)", "art": "android", "os": "", "seen": now}
    usb_r = {"titel": "Echo Spot (USB)", "jdevice": "dev42", "punkte": [
        {"id": "display", "bereich": "hardware", "titel": "Bildschirm / Flackern", "status": "warn", "wert": "50 Hz", "text": "", "details": [],
         "fixes": [{"id": "kernel60", "name": "Kernel mit 60 Hz einspielen", "gefahr": "hoch", "was": "x", "risiko": "y"},
                   {"id": "maxbright", "name": "Helligkeit 100 %", "gefahr": "gering", "was": "x", "risiko": "y"}], "rat": ""},
        {"id": "os", "bereich": "system", "titel": "OS", "status": "ok", "wert": "", "text": "", "details": [], "fixes": [], "rat": ""}]}
    app_r = {"titel": "Amazon Echo Spot", "plattform": "android", "geraet_art": "spot", "host_id": "dev42", "punkte": [
        {"id": "display", "bereich": "hardware", "titel": "Bildschirm", "status": "warn", "wert": "50 Hz", "text": "", "details": [], "fixes": [], "rat": ""},
        {"id": "up", "bereich": "system", "titel": "Laufzeit", "status": "info", "wert": "20 Tage", "text": "", "details": [], "fixes": [], "rat": ""},
        {"id": "cpu", "bereich": "hardware", "titel": "Prozessor", "status": "ok", "wert": "", "text": "", "details": [], "fixes": [], "rat": ""}]}
    gesendet = []

    async def fake_v2(geraet, args, dev="?", timeout=240):
        gesendet.append((geraet, dict(args)))
        if geraet == "pi:adb-G0X1":
            if args.get("aktion") == "letzte":
                h._diag_cache[geraet] = usb_r
                return usb_r
            if args.get("aktion") == "beheben":
                return {"ok": True, "meldung": "60-Hz-Kernel läuft", "punkt": {**usb_r["punkte"][0], "status": "ok"}}
            if args.get("aktion") == "plan":
                return {"plan": {"fertig": True, "schritte": [{"punkt": s["punkt"], "fix": s["fix"], "status": "fertig", "ergebnis": "ok"} for s in args["schritte"]]}}
        if geraet == "pi:and-dev42":
            if args.get("aktion") == "plan":
                return {"plan": {"fertig": True, "schritte": [{"punkt": s["punkt"], "fix": s["fix"], "status": "fertig"} for s in args["schritte"]]}}
            return dict(app_r, punkte=[dict(p, fixes=list(p["fixes"])) for p in app_r["punkte"]])
        return {"fehler": "?"}
    orig = h._diag_call_v2
    h._diag_call_v2 = fake_v2
    try:
        r = await h.diag_call("pi:and-dev42", {"aktion": "scan"}, "x")
        ids = {p["id"] for p in r["punkte"]}
        check("usb:display" in ids and "usb:os" not in ids, "Echo-App: USB-Tiefenprüfung desselben Geräts hängt dran (nur Punkte mit Problem/Aktion)")
        up = next(p for p in r["punkte"] if p["id"] == "usb:display")
        check(all(f["name"].startswith("🔌") for f in up["fixes"] if not f["id"].startswith("_")), "USB-Reparaturen mit 🔌 gekennzeichnet")
        check(all(any(f["id"] != "_loesung" or True for f in p["fixes"]) and p["fixes"] for p in r["punkte"] if p["status"] != "ok"),
              "jeder Punkt mit Problem hat mindestens eine Aktion")
        check(all(any(f["id"] == "_loesung" for f in p["fixes"]) for p in r["punkte"] if p["status"] in ("warn", "fehler")),
              "jeder Problem-Punkt hat „Schritt-für-Schritt-Lösung von Jarvis“")
        check(r.get("zaehler", {}).get("warn") == 2, f"Zähler neu gerechnet ({r.get('zaehler')})")
        check(r.get("usb", {}).get("geraet") == "pi:adb-G0X1", "Zwilling über die Geräte-ID der App erkannt")
        gesendet.clear()
        r2 = await h.diag_call("pi:and-dev42", {"aktion": "beheben", "punkt": "usb:display", "fix": "kernel60", "bestaetigt": True}, "x")
        check(gesendet and gesendet[0][0] == "pi:adb-G0X1" and gesendet[0][1]["punkt"] == "display", "USB-Reparatur geht an den PC (adb), Punkt ohne usb:")
        check(r2.get("punkt", {}).get("id") == "usb:display", "Ergebnis-Punkt behält usb: (Fenster findet ihn)")
        gesendet.clear()
        r3 = await h.diag_call("pi:and-dev42", {"aktion": "plan", "schritte": [{"punkt": "usb:display", "fix": "maxbright"}, {"punkt": "display", "fix": "bright100"}]}, "x")
        ziele = {g for g, _ in gesendet}
        check({"pi:adb-G0X1", "pi:and-dev42"} <= ziele, f"Plan aufgeteilt: App-Schritte an die App, USB-Schritte an den PC ({ziele})")
        check(len((r3.get("plan") or {}).get("schritte") or []) == 2 and "über USB" in r3.get("meldung", ""), f"Plan-Ergebnis zusammengeführt ({r3.get('meldung')})")
        # Ohne USB: Hinweis-Punkt mit „Du musst selbst“ + Suchen
        h._diag_hosts.pop("adb-G0X1")
        h._diag_cache.pop("pi:adb-G0X1", None)
        r4 = await h.diag_call("pi:and-dev42", {"aktion": "scan"}, "x")
        ut = next((p for p in r4["punkte"] if p["id"] == "usbtief"), None)
        check(ut and any(f.get("selbst") for f in ut["fixes"]) and any(f["id"] == "_usb_suchen" for f in ut["fixes"]),
              "Echo ohne USB: Punkt „Tiefe Reparatur über USB“ mit Anleitung + Suchen")
        r5 = await h.diag_call("pi:and-dev42", {"aktion": "beheben", "punkt": "usbtief", "fix": "_usb_suchen"}, "x")
        check(r5.get("ok") is False and "Kabel" in r5.get("meldung", ""), "USB suchen ohne Gerät: klare Meldung")
    finally:
        h._diag_call_v2 = orig

    # Schritt-für-Schritt-Lösung (KI mit Websuche nachgebaut)
    async def fake_ws(q, fmt=""):
        check("Bildschirm" in q and "50 Hz" in q, "Lösungssuche kennt Gerät + Befund")
        return {"text": "Das Panel läuft mit 50 Hz.\n1. In Jarvis: Kernel mit 60 Hz einspielen antippen.\n2. Neu starten.", "sources": [{"url": "https://x", "title": "x"}]}
    h.web_search = fake_ws
    h._diag_cache["pi:and-dev42"] = r4
    r6 = await h.diag_call("pi:and-dev42", {"aktion": "beheben", "punkt": "display", "fix": "_loesung"}, "x")
    check(r6.get("ok") and r6.get("details") == ["In Jarvis: Kernel mit 60 Hz einspielen antippen.", "Neu starten."] and r6.get("quellen"),
          f"Lösung als nummerierte Schritte mit Quellen ({r6.get('details')})")

    # Sprache: echte Reparatur vor der Lösung, Handgriffe nicht ausführen
    h._diag_cache["g"] = {"punkte": [{"id": "a", "titel": "Akku", "status": "warn", "fixes": [
        {"id": "x", "name": "Echt", "gefahr": "mittel"}, dict(h._DIAG_LOESUNG)]}]}
    _, f = h._diag_pick("g", "1", "")
    check(f["id"] == "x", "per Sprache: echte Reparatur vor „Schritt-für-Schritt-Lösung“")
    h._diag_cache["g"]["punkte"][0]["fixes"] = [{"id": "s", "selbst": True, "name": "Batterie tauschen", "schritte": ["Gehäuse auf"]}]
    try:
        h._diag_pick("g", "1", "")
        check(False, "Handgriff per Sprache abgelehnt")
    except ValueError as exc:
        check("selbst" in str(exc) and "Gehäuse auf" in str(exc), "Handgriff per Sprache: sagt die Schritte statt auszuführen")

    # Home Assistant als Gerät
    h._ha_ready = lambda s=None: True
    check(h._diag_target("home assistant", "x") == "ha" and any(x["id"] == "ha" for x in h.diag_geraete("x")), "„Prüf Home Assistant“ -> Gerät ha in der Liste")
    pts = h.ha_diag_punkte(
        {"version": "2026.12.1", "state": "RUNNING", "location_name": "Zuhause"}, {"result": "invalid", "errors": "configuration.yaml Zeile 3"},
        [{"entry_id": "abc123def", "domain": "shelly", "title": "Shelly Küche", "state": "setup_retry", "reason": "Timeout"},
         {"entry_id": "zzz999yyy", "domain": "hue", "title": "Hue", "state": "loaded"}],
        [{"entity_id": "light.kueche", "state": "unavailable"}, {"entity_id": "light.flur", "state": "on"},
         {"entity_id": "update.home_assistant_core_update", "state": "on", "attributes": {"title": "Home Assistant Core", "installed_version": "2026.12.1",
                                                                                        "latest_version": "2026.12.2", "supported_features": 15}}],
        [{"entity_id": "light.kueche", "config_entry_id": "abc123def"}],
        [{"domain": "hue", "issue_id": "alt", "severity": "warning"}], "2026-12-20 10:00:00 ERROR (MainThread) [homeassistant.components.shelly] Timeout\n",
        {"last": 0}, "http://ha.local:8123")
    P = {p["id"]: p for p in pts}
    check(P["ha_core"]["status"] == "fehler" and {"check", "restart"} <= {f["id"] for f in P["ha_core"]["fixes"]}, "HA: Konfigurationsfehler rot, Prüfen + Neustart")
    check("reload:abc123def" in {f["id"] for f in P["ha_int"]["fixes"]}, "HA: Integration mit Problem -> neu laden")
    check("reload:abc123def" in {f["id"] for f in P["ha_unav"]["fixes"]} and "Shelly" in P["ha_unav"]["details"][0], "HA: nicht erreichbare Geräte -> ihre Integration neu laden")
    upd = next(f for f in P["ha_upd"]["fixes"])
    check(upd["gefahr"] == "hoch" and "Sicherung" in upd["was"], "HA: Core-Update hohes Risiko, mit Sicherung vorher")
    check(any(f["id"].startswith("ign:") for f in P["ha_rep"]["fixes"]) and any(f.get("url") for f in P["ha_rep"]["fixes"]), "HA: Reparatur-Hinweise ausblenden/öffnen")
    check(P["ha_backup"]["status"] == "fehler" and P["ha_backup"]["fixes"][0]["id"] == "backup", "HA: keine Sicherung -> Jetzt sichern")
    check(P["ha_log"]["details"][0].startswith("homeassistant.components.shelly"), "HA: Fehlerprotokoll nach Quelle gezählt")
    reqs = []

    async def fake_req(method, path, body=None, timeout=15.0):
        reqs.append((method, path, body))
        if path == "config/core/check_config":
            return {"result": "invalid", "errors": "Zeile 3"}
        return {}
    h.ha_req = fake_req
    r = await h.ha_diag_fix("ha_core", "restart")
    check(not r.get("ok") and not any(p == "services/homeassistant/restart" for _, p, _ in reqs), "HA-Neustart verweigert bei fehlerhafter Konfiguration")
    r = await h.ha_diag_fix("ha_int", "reload:abc123def")
    check(r.get("ok") and ("POST", "config/config_entries/entry/abc123def/reload", {}) in reqs, "HA: Integration neu laden ruft die HA-API")
    r = await h.ha_diag_fix("ha_int", "reload:../../x")
    check("0 Integration" in r.get("meldung", ""), "HA: unsichere Entry-ID abgelehnt")


asyncio.run(main())

# ---- 4. Fenster + App
html = (ROOT / "server" / "hud" / "index.html").read_text(encoding="utf-8")
check('"/j/diag/anreichern"' in html and '"pi:and-" + host' in html, "Fenster in der App: Ergebnis anreichern, USB/Lösung über den Server")
check('ha: ["Home Assistant", "i-home"]' in html, "Fenster kennt Gerät Home Assistant")
java = (ROOT / "android" / "app" / "src" / "main" / "java" / "de" / "devsven" / "jarvis" / "Diagnose.java").read_text(encoding="utf-8")
for k in ('"host_id"', "SEITEN.contains(id) && jarvisGeraet(ctx)", "setPermissionGrantState", "dpm(ctx).reboot", "setSystemSetting", "case \"wlanneu\"",
          "case \"bright100\"", "static JSONObject uhr(", "case \"uhrping\""):
    check(k in java, f"App: {k}")
uhr = (ROOT / "android" / "app" / "src" / "main" / "java" / "de" / "devsven" / "jarvis" / "UhrDienst.java").read_text(encoding="utf-8")
check('"uhr_ping"' in uhr, "Handy merkt sich die letzte Meldung der Uhr")

print("\n" + ("ALLES OK" if not fehler else f"{len(fehler)} FEHLER"))
sys.exit(1 if fehler else 0)
