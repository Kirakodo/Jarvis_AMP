"""Fenster-Design: jedes Server-Fenster (/j/…/fenster) im Jarvis-Look, gleiche Kopfzeile in allen Gruppen-Fenstern.

Prüft die feste Regel auf dem Server (dunkle Grundfarbe in jeder /fenster-Seite, nie weiß) und im HUD
(Farbthema in eigenen Fenstern, keine Pfad-/Hinweisleiste, große Kopfzeile mit Neu laden).
Aufruf: python tests/fenster_design_test.py
"""
import os
import re
import shutil
import sys
import tempfile
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

ROOT = Path(__file__).resolve().parent.parent
tmp = Path(tempfile.mkdtemp(prefix="hud-fdesign-"))
shutil.copy2(ROOT / "server" / "hud" / "hud_server.py", tmp / "hud_server.py")
(tmp / "autoupdate.flag").write_text("0", encoding="ascii")
for k in [k for k in os.environ if k.startswith(("JARVIS_", "OPENJARVIS_"))]:
    os.environ.pop(k)
os.environ["HF_HUB_OFFLINE"] = "1"
os.chdir(tmp)
sys.path.insert(0, str(tmp))
import hud_server as h  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

fehler = []


def ok(bed, text):
    print(("OK   " if bed else "FEHL ") + text)
    if not bed:
        fehler.append(text)


# 1) Server: jede /fenster-Seite bekommt die dunkle Grundfarbe
pfade = sorted({r.path for r in h.app.routes if getattr(r, "path", "").startswith("/j/")
                and r.path.endswith("/fenster") and "GET" in (getattr(r, "methods", None) or set())
                and "{" not in r.path})
ok(len(pfade) >= 4, f"Server-Fenster gefunden: {', '.join(pfade)}")
with TestClient(h.app) as c:
    for p in pfade:
        r = c.get(p)
        if r.status_code != 200 or "text/html" not in r.headers.get("content-type", ""):
            ok(r.status_code in (401, 403, 404), f"{p}: kein HTML (Status {r.status_code})")
            continue
        t = r.text
        ok('id="jarvis-basis"' in t, f"{p}: Jarvis-Grundfarbe drin")
        ok(t.count('id="jarvis-basis"') == 1, f"{p}: Grundfarbe genau einmal")
        i_head = t.lower().find("<head>")
        ok(i_head < 0 or t.find('id="jarvis-basis"') > i_head, f"{p}: Grundfarbe im <head>")
        ok("content-length" not in r.headers or int(r.headers["content-length"]) == len(r.content),
           f"{p}: Länge stimmt")
        ok(not re.search(r"(html|body)\s*\{[^}]*background\s*:\s*(#fff\b|#ffffff\b|white\b)", t, re.I),
           f"{p}: kein weißer Hintergrund")
    # Andere Seiten bleiben unverändert
    r = c.get("/stats")
    ok('jarvis-basis' not in r.text, "andere Seiten unverändert")

# 2) HUD: eigene Fenster im Farbthema, ohne Technik-Leisten, gleiche Kopfzeile
html = (ROOT / "server" / "hud" / "index.html").read_text(encoding="utf-8")
ok("const FTHEME" in html, "Modul FTHEME (Farbthema in Server-Fenster) da")
ok('id="jarvis-thema"' in html or "jarvis-thema" in html, "FTHEME setzt <style id=jarvis-thema>")
m = re.search(r"if \(FTHEME\.intern\(u\)\)\s*\{(.{0,900}?)\n\s*\}", html, re.S)
ok(bool(m), "Web-Fenster: eigener Zweig für /j/-Seiten")
if m:
    ok("sw-tools" not in m.group(1) and "sw-foot" not in m.group(1),
       "eigene Fenster ohne Pfadleiste/„Im Browser öffnen“/Hinweis")
    ok("data-jt" in m.group(1), "eigene Fenster werden ins Farbthema genommen")
ok(".sw-web.sw-intern iframe" in html, "eigene Fenster nie mit weißem Hintergrund")
ok("function kopf(" in html, "HUB: Kopfzeile für jedes Gruppen-Fenster")
ok("hub-head" in html and "data-hubre" in html, "Kopfzeile mit Titel + Neu laden")
ok("hub-devx" in html, "Gruppen-Dialoge bekommen die große Überschrift (devx)")
ok("function neuLaden(" in html, "Neu laden für Web-, SHOW- und Dialog-Fenster")
# Alle Gruppen gleich (Sven 22.12.): auch Mitschreiben/Anzeige mit Reitern, Stimme ganzseitig, Ton beim Öffnen jeder Gruppe
ok("for (const h of ACTS.filter(a => a.hub)) for (const id of members(h))" in html, "Reiter auch in Mitschreiben/Anzeige-Fenstern")
ok('`<div class="hub-tabs" aria-label=' in html, "Gruppen-Seite (Karten) hat dieselbe Reiterzeile")
ok("section.lab.hub-win:not(.in-sw)" in html and 'el.matches("section.dlg, section.lab")' in html, "Stimme ganzseitig wie die übrigen Gruppen")
ok(re.search(r'if \(!was\.get\(key\)\) \{\s*if \(!H\.parking && scanT\) sfx\("open"\)', html) is not None, "Öffnen-Ton für jede Ansicht (nicht nur Anzeige-Fenster)")
ok('if (pop.hidden) sfx("open")' in html, "Öffnen-Ton für Gruppen-Seiten")
ok('name === "open" || name === "close"' in html, "Öffnen/Schließen-Ton nie doppelt")
S = re.search(r"const S = \{\s*\n\s*click:(.*?)\n  \};", html, re.S)
namen = ["click"] + re.findall(r"^\s{4}(\w+):", S.group(1), re.M) if S else []
ok(len(namen) >= 19, f"Töne definiert: {len(namen)}")
benutzt = set(re.findall(r'(?:SFX\.play|sfx)\("(\w+)"\)', html)) | {"alarm", "timer", "gelb", "orange", "rot"}  # Alarm/Timer/Stufen über Variablen
for n in namen:
    ok(n in benutzt, f"Ton „{n}“ wird irgendwo gespielt")

print()
if fehler:
    print(f"{len(fehler)} Fehler")
    sys.exit(1)
print("Alles gut")
