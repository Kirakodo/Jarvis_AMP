"""Claude-Aufträge (Managed Agents): Auftrag starten, Freigabe/Rückfrage/fertig per Push, Sprache, Fenster-Seiten.

Die Anthropic-API wird nachgebaut (kein echter Schlüssel nötig). Aufruf: python tests/claude_auftraege_test.py
"""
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
tmp = Path(tempfile.mkdtemp(prefix="hud-cjob-"))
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
EV = {"s": []}
SID = "sesn_test1"


def ev(t, **kw):
    EV["s"].append({"id": f"sevt_{len(EV['s']) + 1}", "type": t, "processed_at": "2026-12-12T19:00:00Z", **kw})


async def fake_ma(method, path, body=None, params=None, key="", raw=False):
    calls.append((method, path, body))
    if path == "environments":
        return {"id": "env_1"}
    if path == "agents":
        return {"id": "agent_1", "version": 1}
    if path == "sessions":
        assert body["agent"]["id"] == "agent_1" and body["environment_id"] == "env_1", body
        assert body["budget"]["max_list_cost"]["amount"] == "500", body
        return {"id": SID}
    if path == f"sessions/{SID}/events" and method == "POST":
        for e in body["events"]:
            ev(e["type"], **{k: v for k, v in e.items() if k != "type"})
        return {}
    if path == f"sessions/{SID}/events":
        return {"data": list(EV["s"]), "next_page": None}
    if path == "files":
        return {"data": [{"id": "file_1", "filename": "ergebnis.md", "size_bytes": 12}]}
    if path == f"sessions/{SID}":
        return {}
    raise AssertionError(f"unerwartet: {method} {path}")

pushes = []


async def fake_push(text, title="Jarvis", level="info", force=False, url="", kind="sonstiges", actions=None):
    pushes.append({"text": text, "kind": kind, "actions": actions or []})
    return True, "ok"

h._ma = fake_ma
h.push = fake_push


async def main():
    s = h._secrets_load(); s["ai_anthropic_key"] = "sk-ant-api-test"; h._secrets_save(s)
    r = await h.phase2_intent("Gib Claude den Auftrag: Recherchiere die besten Mini-PCs unter 300 Euro", "test")
    print("Start:", r.get("say"))
    if SID not in h._cj_jobs():
        fehler.append(f"Auftrag nicht angelegt: {r}")
    if not any(c[1] == "agents" for c in calls) or not any(c[1] == "environments" for c in calls):
        fehler.append("Agent/Umgebung nicht angelegt")
    # zweiter Auftrag darf Agent nicht neu anlegen
    n_agents = sum(1 for c in calls if c[1] == "agents")
    await h._cj_setup()
    if sum(1 for c in calls if c[1] == "agents") != n_agents:
        fehler.append("Agent wird mehrfach angelegt")
    # Claude will einen Befehl ausführen -> Push mit Erlauben/Ablehnen
    ev("session.status_running")
    ev("agent.message", content=[{"type": "text", "text": "Ich lege los."}])
    ev("agent.tool_use", name="bash", input={"command": "pip install pandas"}, evaluated_permission="ask")
    await h._cj_check_once()
    p = [x for x in pushes if "Freigabe" in x["text"]]
    print("Push Freigabe:", p[-1]["text"] if p else None)
    if not p or [a["l"] for a in p[-1]["actions"]][:2] != ["Erlauben", "Ablehnen"] or p[-1]["kind"] != "claude":
        fehler.append(f"Freigabe-Push fehlt/falsch: {pushes}")
    await h._cj_check_once()
    if len([x for x in pushes if "Freigabe" in x["text"]]) != 1:
        fehler.append("Freigabe doppelt gemeldet")
    # Knopf Erlauben über das Werkzeug
    a = p[-1]["actions"][0]
    res = await h.TOOLS[a["tool"]]["fn"](a["args"], {"dev": "test"})
    print("Erlauben:", res)
    if not any(e["type"] == "user.tool_confirmation" and e.get("result") == "allow" for e in EV["s"]):
        fehler.append("Freigabe nicht gesendet")
    # Claude fragt zurück
    ev("agent.message", content=[{"type": "text", "text": "Soll ich nur Geräte mit 16 GB RAM nehmen?"}])
    ev("session.status_idle", stop_reason={"type": "end_turn"})
    h._cj_ev_cache.clear()
    await h._cj_check_once()
    if not any(x["text"].startswith("Claude fragt") for x in pushes):
        fehler.append(f"Rückfrage-Push fehlt: {[x['text'] for x in pushes]}")
    r = await h.phase2_intent("Antworte Claude: Ja, nur 16 GB", "test")
    print("Antwort:", r.get("say"))
    if not any(e["type"] == "user.message" and "16 GB" in str(e.get("content")) for e in EV["s"]):
        fehler.append("Antwort nicht gesendet")
    # fertig
    ev("session.status_running")
    ev("agent.message", content=[{"type": "text", "text": "Fertig. Tabelle liegt in ergebnis.md."}])
    ev("session.status_idle", stop_reason={"type": "end_turn"})
    h._cj_ev_cache.clear()
    await h._cj_check_once()
    if not any(x["text"].startswith("Claude ist fertig") for x in pushes):
        fehler.append("Fertig-Push fehlt")
    if not h._q("SELECT id FROM facts WHERE ref=?", (f"claude:auftrag:{SID}",), one=True):
        fehler.append("Ergebnis nicht im Gehirn")
    r = await h.phase2_intent("Was macht Claude gerade?", "test")
    print("Stand:", r.get("say"))
    if not r or "fertig" not in r.get("display", ""):
        fehler.append(f"Stand-Frage: {r}")
    r = await h.phase2_intent("Zeig mir die Claude-Aufträge", "test")
    if not r or (r.get("show") or {}).get("url", "").split("#")[0] != "/j/claude/fenster":
        fehler.append(f"Fenster: {r}")
    t = await h.TOOLS["claude_auftraege"]["fn"]({"auftrag": "1"}, {"dev": "test"})
    if t.get("dateien") != ["ergebnis.md"]:
        fehler.append(f"Werkzeug claude_auftraege: {t}")

from fastapi.testclient import TestClient  # noqa: E402
with TestClient(h.app) as cl:
    cl.portal.call(main)
    j = cl.get("/j/claude/auftraege").json()
    if not j.get("items"):
        fehler.append(f"/j/claude/auftraege: {j}")
    j = cl.get(f"/j/claude/auftrag/{SID}").json()
    print("Seite Auftrag:", j.get("status"), len(j.get("verlauf") or []), "Einträge")
    if not j.get("ok") or j.get("status") != "fertig":
        fehler.append(f"/j/claude/auftrag: {j}")
    html = cl.get("/j/claude/fenster")
    if html.status_code != 200 or "Claude-Aufträge" not in html.text:
        fehler.append(f"/j/claude/fenster: {html.status_code}")
if fehler:
    print("FEHLER:\n- " + "\n- ".join(fehler))
    sys.exit(1)
print("OK: Claude-Aufträge")
os._exit(0)
