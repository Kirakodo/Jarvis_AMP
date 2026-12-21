"""AMP-Stopp/Neustart, wenn die Instanz Jarvis' Anmeldung ablehnt (Session.Exists, 401, schlafende Instanz):
Jarvis weicht auf ADSModule/StopInstance bzw. RestartInstance aus. Fachfehler (z. B. Kill) werden nicht umgeleitet.

Aufruf: python tests/amp_stop_ersatz_test.py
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
tmp = Path(tempfile.mkdtemp(prefix="hud-ampstop-"))
shutil.copy2(ROOT / "server" / "hud" / "hud_server.py", tmp / "hud_server.py")
(tmp / "autoupdate.flag").write_text("0", encoding="ascii")
for k in [k for k in os.environ if k.startswith(("JARVIS_", "OPENJARVIS_"))]:
    os.environ.pop(k)
os.environ.update({"JARVIS_DATA_DIR": str(tmp / "data"), "HF_HUB_OFFLINE": "1"})
os.chdir(tmp)
sys.path.insert(0, str(tmp))
import hud_server as h  # noqa: E402

h._db_init()
fehler = []


def check(ok, msg):
    print(("ok   " if ok else "FEHL ") + msg)
    if not ok:
        fehler.append(msg)


INST = {"id": "11111111-2222-3333-4444-555555555555", "name": "Devsven_Proxy", "iname": "Devsven_Proxy01",
        "selbst": False, "instanz_an": True, "zustand": "Schläft"}
calls = []
mode = {"inst": "session"}


async def fake_find(name, strict=False):
    return dict(INST)


async def fake_call(method, args=None, iid="", timeout=30.0):
    calls.append((method, iid, dict(args or {})))
    if iid:
        if mode["inst"] == "session":
            raise h.AmpSessionError(f"AMP {method}: Die Instanz nimmt Jarvis' Anmeldung gerade nicht an (Session.Exists)")
        if mode["inst"] == "401":
            raise h.AmpError(f"AMP {method}: HTTP 401")
        if mode["inst"] == "fach":
            raise h.AmpError(f"AMP {method}: Server läuft nicht")
        return None
    if method.startswith("ADSModule/") and mode.get("ads") == "nein":
        return {"Status": False, "Reason": "Keine Rechte"}
    return {"Status": True}


h.amp_find = fake_find
h.amp_call = fake_call


async def main():
    r = await h.amp_action("Devsven_Proxy", "stop")
    check(r.get("ok") and ("ADSModule/StopInstance", "", {"InstanceName": "Devsven_Proxy01"}) in calls,
          "Session.Exists beim Stoppen → ADSModule/StopInstance")
    check("Panel" in r.get("meldung", ""), "Meldung sagt, dass über das Panel gestoppt wurde")

    calls.clear(); mode["inst"] = "401"
    r = await h.amp_action("Devsven_Proxy", "neustart")
    check(any(c[0] == "ADSModule/RestartInstance" for c in calls), "HTTP 401 beim Neustart → ADSModule/RestartInstance")

    calls.clear(); mode["inst"] = "ok"
    r = await h.amp_action("Devsven_Proxy", "stop")
    check([c[0] for c in calls] == ["Core/Stop"], "Instanz nimmt an → nur Core/Stop, kein Ausweichen")

    calls.clear(); mode["inst"] = "fach"
    try:
        await h.amp_action("Devsven_Proxy", "stop")
        check(False, "Fachfehler wird gemeldet")
    except h.AmpError as exc:
        check("läuft nicht" in str(exc) and not any(c[0].startswith("ADSModule/") for c in calls), "Fachfehler wird nicht umgeleitet")

    calls.clear(); mode["inst"] = "session"
    try:
        await h.amp_action("Devsven_Proxy", "kill")
        check(False, "Kill mit Session-Fehler meldet Fehler")
    except h.AmpError:
        check(not any(c[0].startswith("ADSModule/") for c in calls), "Kill weicht nicht auf das Panel aus")

    calls.clear(); mode["ads"] = "nein"
    try:
        await h.amp_action("Devsven_Proxy", "stop")
        check(False, "Panel lehnt auch ab → Fehler")
    except h.AmpError as exc:
        check("auch über das Panel abgelehnt" in str(exc) and "Keine Rechte" in str(exc), "Panel lehnt auch ab → klare Meldung mit Grund")


asyncio.run(main())
print("FEHLER: " + "; ".join(fehler) if fehler else "ALLES OK")
sys.exit(1 if fehler else 0)
