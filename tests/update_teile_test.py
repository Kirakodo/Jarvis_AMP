"""Updates je Gerät getrennt (Sven 19.12.: "nicht alles updaten, nur weil man am PC etwas ändert").
Prüft: welche Datei welches Gerät betrifft (Server, Windows-PC, Knoten), GitHub-compare (Attrappe) -> nur Nummer
übernehmen ohne Neustart, unbekannt/zu viele Dateien -> richtiges Update wie früher, /update/status und /update/install
am PC, Server "jetzt aktualisieren". Ohne Netz. Aufruf: python tests/update_teile_test.py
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
tmp = Path(tempfile.mkdtemp(prefix="hud-teile-"))
shutil.copy2(ROOT / "server" / "hud" / "hud_server.py", tmp / "hud_server.py")
(tmp / "autoupdate.flag").write_text("0", encoding="ascii")
for k in [k for k in os.environ if k.startswith(("JARVIS_", "OPENJARVIS_"))]:
    os.environ.pop(k)
os.environ["HF_HUB_OFFLINE"] = "1"
os.environ.update({"JARVIS_DATA_DIR": str(tmp / "data"), "JARVIS_HUD_PASSWORD": "x", "JARVIS_EVENT_LOG": str(tmp / "events.log")})
os.chdir(tmp)
sys.path.insert(0, str(tmp))

import hud_server as h  # noqa: E402
import httpx  # noqa: E402

h._db_init()
L = asyncio.new_event_loop()
fehler = []


def run(coro):
    return L.run_until_complete(coro)


def check(ok, msg):
    print(("OK   " if ok else "FEHLER ") + msg)
    if not ok:
        fehler.append(msg)


def sha(i):
    return f"{i:02x}" * 20


# 1) Welche Datei braucht wer?
S = h._teil_server
check(not S("android/app/src/main/java/de/devsven/jarvis/Hud.java"), "Server: Android-App egal")
check(not S("android/wear/build.gradle"), "Server: Uhr egal")
check(not S("client/install-jarvis.ps1") and not S("client/knoten.py"), "Server: PC-/Knoten-Dateien egal")
check(not S("pi/build-image.sh") and not S("docs/ANLEITUNG.md") and not S("tests/x_test.py"), "Server: Pi-Image, Doku, Tests egal")
check(not S(".github/workflows/android-app.yml") and not S("custom_components/jarvis/manifest.json"), "Server: Workflows + HA-Integration egal")
check(not S("README.md") and not S("version-basis.txt"), "Server: README und version-basis egal")
check(S("server/hud/hud_server.py") and S("server/hud/index.html") and S("server/start.sh") and S("jarvis.kvp"), "Server: eigener Code zählt")
check(S("server/tts/tts_server.py") and S("extras/visi/x.js"), "Server: TTS + extras zählen")

P = h._teil_pc
check(P("server/hud/hud_server.py", True) and P("server/hud/index.html", False), "PC + Knoten: HUD zählt")
check(P("server/hud/assets/update_guard.py", True) and P("server/hud/assets/x.js", False), "PC + Knoten: assets zählen")
check(P("client/install-jarvis.ps1", True) and not P("client/install-jarvis.ps1", False), "PowerShell nur Windows")
check(P("client/jarvis-launcher.cs", True) and not P("client/jarvis-launcher.cs", False), "Starter (.cs) nur Windows")
check(P("client/knoten.py", False) and not P("client/knoten.py", True), "knoten.py nur Knoten/Linux")
check(P("client/start-jarvis.sh", False) and not P("client/start-jarvis.sh", True), ".sh nur Linux")
check(not P("android/app/src/main/AndroidManifest.xml", True), "PC: Android-App egal")
check(not P("server/start.sh", True) and not P("server/install.sh", False), "PC: Server-Skripte egal")
check(not P("pi/build-image.sh", False) and not P("docs/x.md", True), "PC: Pi-Image/Doku egal")

# 2) GitHub compare (Attrappe)
compare = {}
calls = []


class FakeResp:
    def __init__(self, code, data):
        self.status_code, self._d, self.text, self.headers = code, data, "", {}

    def json(self):
        return self._d


class FakeClient:
    def __init__(self, *a, **k):
        pass

    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        return False

    async def get(self, url, **k):
        calls.append(url)
        if "/compare/" in url:
            key = url.rsplit("/compare/", 1)[1]
            if key in compare:
                return FakeResp(200, {"files": [{"filename": f} for f in compare[key]]})
            return FakeResp(404, {})
        raise httpx.ConnectError("offline")


h.httpx.AsyncClient = FakeClient
A, B, C, D = sha(1), sha(2), sha(3), sha(4)
compare[f"{A}...{B}"] = ["android/app/src/main/java/de/devsven/jarvis/Hud.java", "README.md"]
compare[f"{A}...{C}"] = ["client/install-jarvis.ps1"]
compare[f"{A}...{D}"] = [f"server/hud/assets/f{i}.js" for i in range(300)]

check(run(h._changed_files(A, B)) == compare[f"{A}...{B}"], "compare liefert geänderte Dateien")
n = len(calls)
run(h._changed_files(A, B))
check(len(calls) == n, "compare-Ergebnis wird zwischengespeichert")
check(run(h._changed_files(A, sha(9))) is None, "GitHub-Fehler -> unbekannt")
check(run(h._changed_files(A, D)) is None, "300 Dateien (GitHub kürzt) -> unbekannt")
check(run(h._changed_files("abc", B)) is None, "kein ganzer Stand -> unbekannt")

# 3) Server-Betrieb (IS_PC False): App-Änderung -> nur Nummer, Server-Änderung -> richtiges Update
check(not h.IS_PC, "Test läuft im Server-Betrieb")
check(run(h._update_noetig(A, B)) is False, "Server: nur Android geändert -> kein Update nötig")
check(run(h._update_noetig(A, C)) is False, "Server: nur PC-Starter geändert -> kein Update nötig")
check(run(h._update_noetig(A, D)) is True, "Server: unbekannt -> Update wie früher")
check(run(h._update_noetig(A, sha(9))) is True, "Server: GitHub weg -> Update wie früher")
check(run(h._update_noetig(B, B)) is False, "gleicher Stand -> nichts")

h.VERSION_FILE.write_text(A, encoding="ascii")
check(run(h._stand_pruefen(A, B, "Test")) is True and h._current_version() == B, "Server: Nummer auf neuen Stand übernommen")
last = h._kv_get("srv_upd_last", None) or {}
check(last.get("nur_nummer") is True and last.get("ok") is True, "Server: als ok + nur Nummer vermerkt")
h.VERSION_FILE.write_text(A, encoding="ascii")
check(run(h._stand_pruefen(A, D, "Test")) is False and h._current_version() == A, "Server: echtes Update nicht übersprungen")

# /update/status im Server-Betrieb: App-Stand gilt nicht als verfügbares Server-Update
h._latest.update(sha=B, t=h.time.time())
from fastapi.testclient import TestClient  # noqa: E402
cl = TestClient(h.app)
auth = ("jarvis", "x")
h.VERSION_FILE.write_text(A, encoding="ascii")
st = cl.get("/update/status", auth=auth).json()
check(st.get("available") is False and h._current_version() == B, f"/update/status: kein Server-Update für App-Stand ({st.get('available')})")
h.VERSION_FILE.write_text(A, encoding="ascii")
h._latest.update(sha=D, t=h.time.time())
st = cl.get("/update/status", auth=auth).json()
check(st.get("available") is True and h._current_version() == A, "/update/status: echtes Server-Update bleibt sichtbar")

# Server "jetzt aktualisieren": App-Stand -> kein Neustart
os.environ["JARVIS_SELFUPDATE"] = "1"
h.VERSION_FILE.write_text(A, encoding="ascii")
h._latest.update(sha=B, t=h.time.time())
_lv = h._latest_version


async def _lv_fake(force=False):
    return h._latest["sha"]


h._latest_version = _lv_fake
r = run(h._srv_update_now())
check(r.get("ok") and r.get("nur_nummer") and not h.SELFUPDATE_REQ.exists(), f"Server jetzt: App-Stand -> kein Neustart ({r.get('text')})")
h.VERSION_FILE.write_text(A, encoding="ascii")
h._latest.update(sha=D, t=h.time.time())
r = run(h._srv_update_now())
check(r.get("ok") and not r.get("nur_nummer") and h.SELFUPDATE_REQ.exists(), "Server jetzt: Server-Stand -> Selbst-Update angefordert")
h.SELFUPDATE_REQ.unlink(missing_ok=True)

# 4) PC-Betrieb: /update/install mit App-Stand -> nur Nummer, kein Download/Neustart
h.IS_PC = True
applied = []
h._apply_update = lambda s, why: applied.append(s) or 1
h._local_only = lambda request: None
h.VERSION_FILE.write_text(A, encoding="ascii")
j = cl.post("/update/install", json={"sha": B}, auth=auth).json()
check(j.get("aktuell") and j.get("nur_nummer") and not applied and h._current_version() == B, f"PC: App-Stand -> nur Nummer ({j})")
h.VERSION_FILE.write_text(A, encoding="ascii")
win = os.name == "nt"
j = cl.post("/update/install", json={"sha": C}, auth=auth).json()
if win:
    check(applied == [C], "PC (Windows): PowerShell-Änderung -> richtiges Update")
else:
    check(not applied and j.get("nur_nummer"), "Knoten/Linux: PowerShell-Änderung -> nur Nummer")
applied.clear()
h.VERSION_FILE.write_text(A, encoding="ascii")
cl.post("/update/install", json={"sha": D}, auth=auth)
check(applied == [D], "PC: unbekannt -> richtiges Update wie früher")

h._latest_version = _lv

# 5) Eigene App je Gerät: Release-Text -> Version + Link je Gerät
h.IS_PC = False
body = ("Jarvis-App 2.0.50 · Jarvis-Spot 2.0.47 · Jarvis-R1 2.0.44 · Jarvis-Uhr 2.0.38 (2026-12-20).\n"
        "<!-- app:" + A + " spot:" + B + " r1:" + C + " uhr:" + D + " -->")


class RelClient(FakeClient):
    async def get(self, url, **k):
        if url.endswith("/releases/tags/android-app"):
            return FakeResp(200, {"body": body})
        return await FakeClient.get(self, url, **k)


h.httpx.AsyncClient = RelClient
h._app_latest.update(v="", t=0.0, etag="", je={})
j = cl.get("/j/app/latest", params={"have": "2.0.40", "geraet": "spot", "force": 1}, auth=auth).json()
check(j["version"] == "2.0.47" and j["url"].endswith("/android-app/jarvis_echo.apk") and j["available"], f"Spot bekommt eigene App ({j})")
j = cl.get("/j/app/latest", params={"have": "2.0.47", "geraet": "spot"}, auth=auth).json()
check(not j["available"], "Spot aktuell, obwohl die Handy-App neuer ist")
j = cl.get("/j/app/latest", params={"have": "2.0.44", "geraet": "r1"}, auth=auth).json()
check(j["version"] == "2.0.44" and j["url"].endswith("/jarvis_r1.apk") and not j["available"], "R1: eigene Version, kein Update")
j = cl.get("/j/app/latest", params={"have": "2.0.44"}, auth=auth).json()
check(j["version"] == "2.0.50" and j["url"].endswith("/android-app/jarvis.apk") and j["available"], "ohne Gerät (alte App) = Handy-App")
check(h._app_geraet("Echo Spot") == "spot" and h._app_geraet("Rabbit") == "r1" and h._app_geraet("quatsch") == "handy", "Gerätenamen")
body = "Jarvis-App 2.0.38 (Branch main, 2026-12-19). jarvis.apk am Handy öffnen"
h._app_latest.update(v="", t=0.0, etag="", je={})
j = cl.get("/j/app/latest", params={"have": "2.0.30", "geraet": "spot", "force": 1}, auth=auth).json()
check(j["version"] == "2.0.38" and j["url"].endswith("/jarvis_echo.apk"), f"alter Release ohne Spot-Zeile: Spot-Datei, nie jarvis.apk ({j})")
check(h._app_apk_urls("spot")[-1].endswith("/jarvis-spot.apk") and all(not u.endswith("/jarvis.apk") for g in ("spot", "r1") for u in h._app_apk_urls(g)),
      "Echo/R1: alter Name als Rückfall, nie die Handy-App")
print()
if fehler:
    print(f"{len(fehler)} FEHLER")
    sys.exit(1)
print("Alle Prüfungen OK")
