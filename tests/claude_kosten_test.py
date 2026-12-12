"""Claude-Kosten: Admin-API-Antwort auswerten, Grenzen per Push melden, Sprache/Chat, Seite /j/claude/kosten.

Die Anthropic-API wird nachgebaut (kein echter Key nötig). Aufruf: python tests/claude_kosten_test.py
"""
import asyncio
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
tmp = Path(tempfile.mkdtemp(prefix="hud-claude-"))
shutil.copy2(ROOT / "server" / "hud" / "hud_server.py", tmp / "hud_server.py")
(tmp / "autoupdate.flag").write_text("0", encoding="ascii")
for k in [k for k in os.environ if k.startswith(("JARVIS_", "OPENJARVIS_"))]:
    os.environ.pop(k)
os.environ["HF_HUB_OFFLINE"] = "1"
os.chdir(tmp)
sys.path.insert(0, str(tmp))
import hud_server as h  # noqa: E402

fehler = []
calls = []
now = time.time()
day = lambda off: h._cl_iso(now - off * 86400)[:10] + "T00:00:00Z"  # noqa: E731


async def fake_get(path, params, key):
    calls.append((path, dict(params), key))
    assert path == "analytics/cost"
    return {"data": [
        {"starting_at": day(0), "group": {"model": "claude-opus-5-5"}, "cost": {"amount": "250.000000", "currency": "USD"}},
        {"starting_at": day(1), "group": {"model": "claude-opus-5-5"}, "cost": {"amount": "700.000000", "currency": "USD"}},
        {"starting_at": day(1), "group": {"model": "claude-haiku-5-5"}, "cost": {"amount": "50.000000", "currency": "USD"}},
    ], "has_more": False, "next_page": None, "data_refreshed_at": h._cl_iso(now - 3600)}

pushes = []


async def fake_push(text, title="Jarvis", level="info", force=False, url="", kind="sonstiges", actions=None):
    pushes.append((title, text, level, kind))
    return True, "ok"

h._cl_get = fake_get
h.push = fake_push


async def main():
    # Nicht eingerichtet -> klare Meldung
    try:
        await h.claude_costs(force=True)
        fehler.append("ohne Key keine Fehlermeldung")
    except h.ClaudeCostError as exc:
        print("ohne Key:", exc)
    # Key per Chat
    r = await h.phase2_intent("Hier mein Key: sk-ant-admin01-abcdefghijklmnopqrstuvwxyz", "test")
    print("Chat-Key:", r.get("say"))
    if not r or "eingerichtet" not in r.get("say", ""):
        fehler.append(f"Key per Chat: {r}")
    if h._secrets_load().get("claude_admin_key") != "sk-ant-admin01-abcdefghijklmnopqrstuvwxyz":
        fehler.append("Key nicht gespeichert")
    p = calls[-1][1]
    for k in ("starting_at", "ending_at", "group_by[]", "time_bucket_width"):
        if k not in p:
            fehler.append(f"Parameter {k} fehlt")
    c = await h.claude_costs(force=True)
    print("Kosten:", {k: c[k] for k in ("heute", "gestern", "woche", "monat")})
    if abs(c["heute"] - 250) > 0.01 or abs(c["gestern"] - 750) > 0.01 or abs(c["woche"] - 1000) > 0.01:
        fehler.append(f"Summen falsch: {c}")
    # Grenze per Sprache
    r = await h.phase2_intent("Setze die Claude-Grenze auf 12 Dollar", "test")
    print("Grenze:", r.get("say"))
    if h._secrets_load().get("claude_limit_month") != "12":
        fehler.append("Monatsgrenze nicht gesetzt")
    r = await h.phase2_intent("Setze die tägliche Claude-Grenze auf 5 Dollar", "test")
    if h._secrets_load().get("claude_limit_day") != "5":
        fehler.append("Tagesgrenze nicht gesetzt")
    # Frage per Sprache
    r = await h.phase2_intent("Was hat Claude diesen Monat gekostet?", "test")
    print("Frage:", r.get("display"))
    if not r or "Claude-API-Kosten" not in r.get("display", ""):
        fehler.append(f"Frage nicht beantwortet: {r}")
    # Warnungen: Monat (Summe ab Monatsanfang) und gestern über 5 $ -> Push, zweiter Lauf -> kein neuer Push
    await h._cl_check_limits()
    print("Pushes:", pushes)
    if not any(k == "claude" and "Tagesgrenze" in t for _, t, _, k in pushes):
        fehler.append("kein Push für Tagesgrenze (gestern 7,50 $ > 5 $)")
    n = len(pushes)
    await h._cl_check_limits()
    if len(pushes) != n:
        fehler.append("Warnung doppelt geschickt")
    # Werkzeug
    t = await h.TOOLS["claude_kosten"]["fn"]({"grenze_monat": 40}, {"dev": "test"})
    if h._secrets_load().get("claude_limit_month") != "40" or "antwort" not in t:
        fehler.append(f"Werkzeug: {t}")


from fastapi.testclient import TestClient  # noqa: E402
with TestClient(h.app) as cl:  # Start-Ereignisse legen die Datenbank an
    cl.portal.call(main)
    # Seite (muss vor der Auffangseite stehen, sonst 404)
    j = cl.get("/j/claude/kosten").json()
    print("Seite:", j.get("say"))
    if not j.get("ok"):
        fehler.append(f"/j/claude/kosten: {j}")
    sec = cl.get("/j/secrets").json()
    if "sk-ant-admin01" in str(sec):
        fehler.append("Key unmaskiert in /j/secrets")
if fehler:
    print("FEHLER:\n- " + "\n- ".join(fehler))
    sys.exit(1)
print("OK: Claude-Kosten")
os._exit(0)
