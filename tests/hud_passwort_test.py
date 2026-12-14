"""HUD-Passwort auf einem angemeldeten Gerät anzeigen: nur angemeldet, nur nach Bestätigung, einmalig, mit Protokoll und Push.

Prüft auch, dass das Passwort nie im Ereignis-Log, in Push-Meldungen oder bei der KI landet. Aufruf: python tests/hud_passwort_test.py
"""
import base64
import os
import shutil
import sys
import tempfile
import time
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

ROOT = Path(__file__).resolve().parent.parent
tmp = Path(tempfile.mkdtemp(prefix="hud-pw-"))
shutil.copy2(ROOT / "server" / "hud" / "hud_server.py", tmp / "hud_server.py")
(tmp / "autoupdate.flag").write_text("0", encoding="ascii")
for k in [k for k in os.environ if k.startswith(("JARVIS_", "OPENJARVIS_"))]:
    os.environ.pop(k)
PW = "Geheim-Test-1234!"
LOG = tmp / "events.log"
os.environ.update({"JARVIS_HUD_PASSWORD": PW, "JARVIS_EVENT_LOG": str(LOG), "JARVIS_DATA_DIR": str(tmp / "data"),
                   "HF_HUB_OFFLINE": "1"})
os.chdir(tmp)
sys.path.insert(0, str(tmp))
import hud_server as h  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

fehler = []


def check(ok, msg):
    print(("ok   " if ok else "FEHL ") + msg)
    if not ok:
        fehler.append(msg)


APP_UA = "Mozilla/5.0 (Linux; Android 14) JarvisApp/1.0"
BASIC = "Basic " + base64.b64encode(f"jarvis:{PW}".encode()).decode()

with TestClient(h.app) as c:
    # 1) ohne Anmeldung: kein Zugriff
    r = c.post("/j/auth/pw/start", json={"art": "geraet"}, headers={"X-Jarvis-Device": "fremd1", "Accept": "application/json"})
    check(r.status_code == 401, f"ohne Anmeldung abgewiesen ({r.status_code})")

    # Anmelden wie ein Browser (Cookie)
    r = c.post("/login", data={"password": PW}, follow_redirects=False)
    check(r.status_code == 303 and h.SESSION_COOKIE in r.cookies, "Anmeldung per Anmeldeseite gibt Cookie")
    ck = {h.SESSION_COOKIE: r.cookies[h.SESSION_COOKIE]}
    c.cookies.clear()

    # 2) normaler Browser darf sich nicht selbst bestätigen
    r = c.post("/j/auth/pw/start", json={"art": "geraet"}, headers={"X-Jarvis-Device": "browser1"}, cookies=ck)
    j = r.json()
    check(not j.get("ok") and j.get("need") == "anderes", "Browser: Selbst-Bestätigung abgelehnt, Freigabe nötig")

    # 3) App mit Gerätesperre: einmal holen, zweites Mal nicht
    hdr = {"X-Jarvis-Device": "handy1", "User-Agent": APP_UA}
    j = c.post("/j/auth/pw/start", json={"art": "geraet"}, headers=hdr, cookies=ck).json()
    check(j.get("ok") and j.get("id"), "App: Anfrage angelegt")
    r = c.post("/j/auth/pw/reveal", json={"id": j["id"]}, headers=hdr, cookies=ck)
    check(r.json().get("pw") == PW, "App: Passwort nach Bestätigung erhalten")
    check("no-store" in r.headers.get("cache-control", ""), "Antwort wird nicht zwischengespeichert")
    r = c.post("/j/auth/pw/reveal", json={"id": j["id"]}, headers=hdr, cookies=ck)
    check(r.status_code == 403 and "pw" not in r.json(), "gleiche Anfrage nur einmal nutzbar")
    j2 = c.post("/j/auth/pw/start", json={"art": "geraet"}, headers=hdr, cookies=ck).json()
    r = c.post("/j/auth/pw/reveal", json={"id": j2["id"]}, headers={"X-Jarvis-Device": "anderes1"}, cookies=ck)
    check(r.status_code == 403, "fremdes Gerät kann Anfrage nicht abholen")

    # 4) PC-Client (per Passwort angemeldet) darf selbst bestätigen (Windows Hello läuft lokal am PC)
    j = c.post("/j/auth/pw/start", json={"art": "geraet"}, headers={"X-Jarvis-Device": "pc1", "Authorization": BASIC}).json()
    check(j.get("ok"), "PC-Client (Basic): Selbst-Bestätigung erlaubt")

    # 5) Freigabe auf anderem Gerät
    h._push_seen["handy1"] = time.time()
    bh = {"X-Jarvis-Device": "browser1"}
    j = c.post("/j/auth/pw/start", json={"art": "anderes"}, headers=bh, cookies=ck).json()
    check(j.get("ok"), f"Browser: Freigabe-Anfrage gesendet ({j.get('fehler', '')})")
    cid = j["id"]
    check(c.get(f"/j/auth/pw/state?id={cid}", headers=bh, cookies=ck).json()["state"] == "wait", "wartet auf Freigabe")
    r = c.post("/j/auth/pw/reveal", json={"id": cid}, headers=bh, cookies=ck)
    check(r.status_code == 403, "vor der Freigabe kein Passwort")
    it = next(x for x in h._push_state["q"] if any((a.get("args") or {}).get("id") == cid for a in x.get("actions") or []))
    check(PW not in it["text"], "Push-Anfrage enthält kein Passwort")
    # der anfragende Browser drückt selbst auf Erlauben -> abgelehnt
    r = c.post("/j/push/act", json={"id": it["id"], "i": 0}, headers=bh, cookies=ck).json()
    check(not r.get("ok"), "Freigabe vom anfragenden Gerät selbst abgelehnt")
    # KI kann das Werkzeug nicht nutzen
    check(h._tool_policy("hud_passwort_freigabe", "knopf") == "aus", "Freigabe-Werkzeug für die KI aus")
    import asyncio
    res = asyncio.run(h.TOOLS["hud_passwort_freigabe"]["fn"]({"id": cid, "ok": "ja"}, {"dev": "handy1"}))
    check(bool(res.get("fehler")), "Werkzeug ohne Push-Knopf verweigert")
    r = c.post("/j/push/act", json={"id": it["id"], "i": 0}, headers={"X-Jarvis-Device": "handy1", "User-Agent": APP_UA}, cookies=ck).json()
    check(r.get("ok"), f"Handy-App erlaubt per Knopf ({r.get('text')})")
    check(c.get(f"/j/auth/pw/state?id={cid}", headers=bh, cookies=ck).json()["state"] == "ok", "Zustand ok")
    r = c.post("/j/auth/pw/reveal", json={"id": cid}, headers=bh, cookies=ck)
    check(r.json().get("pw") == PW, "Browser: Passwort nach Freigabe erhalten")

    # Ablehnen
    j = c.post("/j/auth/pw/start", json={"art": "anderes"}, headers=bh, cookies=ck).json()
    it = next(x for x in h._push_state["q"] if any((a.get("args") or {}).get("id") == j["id"] for a in x.get("actions") or []))
    c.post("/j/push/act", json={"id": it["id"], "i": 1}, headers={"X-Jarvis-Device": "handy1"}, cookies=ck)
    check(c.get(f"/j/auth/pw/state?id={j['id']}", headers=bh, cookies=ck).json()["state"] == "nein", "Ablehnen wirkt")

    # 6) Grenze: höchstens 5 Anfragen je Gerät und Stunde
    codes = [c.post("/j/auth/pw/start", json={"art": "geraet"}, headers={"X-Jarvis-Device": "handy9", "User-Agent": APP_UA},
                    cookies=ck).status_code for _ in range(6)]
    check(codes[-1] == 429 and codes[:5].count(200) == 5, f"Grenze je Stunde ({codes})")

    # 7) Protokoll und Push ohne Klartext
    time.sleep(0.3)
    log = LOG.read_text(encoding="utf-8") if LOG.exists() else ""
    check("HUD-Passwort angezeigt auf" in log, "Anzeige steht im Ereignis-Protokoll")
    check(PW not in log, "Passwort steht nicht im Ereignis-Protokoll")
    check(all(PW not in (x.get("text") or "") for x in h._push_state["q"]), "keine Push-Meldung enthält das Passwort")
    check(any("Passwort wurde gerade" in (x.get("text") or "") for x in h._push_state["q"]), "andere Geräte bekommen Push nach Anzeige")
    ev = h._q("SELECT data FROM events WHERE type='hud_passwort'") if hasattr(h, "_q") else []
    check(bool(ev) and all(PW not in str(e) for e in ev), "Datenbank-Protokoll ohne Passwort")

    # 8) Sprache: öffnet nur das Fenster
    for t in ("Zeig mir das HUD-Passwort", "Jarvis, wie lautet mein Passwort?", "HUD Passwort anzeigen", "lies mir das Jarvis-Passwort vor"):
        check(h._hud_match(t) == "passwort_zeigen", f"Sprache erkannt: {t}")
    for t in ("Zeig mir das WLAN-Passwort", "Ändere das Passwort von Gmail"):
        check(h._hud_match(t) != "passwort_zeigen", f"nicht verwechselt: {t}")
    import asyncio as _aio
    for t in ("Zeig mir das HUD-Passwort", "zeig mir mein Jarvis Passwort", "Zeig mir das HUD Passwort bitte"):
        r = _aio.run(h.phase2_intent(t, "handy1"))
        check(bool(r) and r.get("hud") == "passwort_zeigen" and "show" not in r, f"geht vor das Anzeige-Fenster: {t}")
    check("geöffnet" in h._show_say({"type": "text", "title": "Wetter", "text": "x"}), "Anzeige sagt im Chat, welches Fenster offen ist")
    check("passwort_zeigen" in h.TOOLS["hud_bedienen"]["desc"], "KI kennt die Aktion passwort_zeigen")
    check(PW not in str(h.HUD_ACTIONS["passwort_zeigen"]), "Sprach-Antwort ohne Passwort")

    # 9) /local/hudpw am Server: verweist auf Freigabe
    r = c.post("/local/hudpw", json={}, headers={"X-Jarvis-Device": "browser1"}, cookies=ck).json()
    check(r.get("need") == "anderes" and "pw" not in r, "Server ohne Windows Hello: Freigabe auf anderem Gerät")

print()
if fehler:
    print(f"{len(fehler)} Fehler")
    sys.exit(1)
print("Alles ok")
