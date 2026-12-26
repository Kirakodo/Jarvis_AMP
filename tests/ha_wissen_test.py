"""HA-Wissen (Sven, 14.12.): Wissen im HA-Agenten und im Gehirn, Sicherung vor Änderungen, entity_id statt device_id,
Handy-Notify zur Laufzeit wählen, Rückfrage bei Notfall/Automation einschalten.

Mit nachgebautem Home Assistant (ha_req/ha_ws/ha_states ersetzt) und Attrappen-KI. Aufruf: python tests/ha_wissen_test.py
"""
import asyncio
import json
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
tmp = Path(tempfile.mkdtemp(prefix="ha-wissen-"))
shutil.copy2(ROOT / "server" / "hud" / "hud_server.py", tmp / "hud_server.py")
(tmp / "autoupdate.flag").write_text("0", encoding="ascii")
for k in [k for k in os.environ if k.startswith(("JARVIS_", "OPENJARVIS_"))]:
    os.environ.pop(k)
os.environ.update({"JARVIS_HUD_PASSWORD": "x", "JARVIS_EVENT_LOG": str(tmp / "events.log"), "JARVIS_DATA_DIR": str(tmp / "data"),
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


# ---- nachgebautes Home Assistant ----
HA = {
    "automation": {"flur_licht": {"id": "flur_licht", "alias": "Flur Licht", "triggers": [], "actions": []}},
    "script": {}, "scene": {},
    "lovelace": {"zuhause-neu": {"views": [{"title": "Alt"}]}},
    "entreg": {"light.kuche": {"entity_id": "light.kuche", "labels": ["licht"]}},
    "notify": {"mobile_app_sm_s948b_kirakodo_s26ultra": {}},
}
CALLS = []
STATES = [{"entity_id": "automation.flur_licht", "state": "on", "attributes": {"id": "flur_licht", "friendly_name": "Flur Licht"}},
          {"entity_id": "light.kuche", "state": "off", "attributes": {"friendly_name": "Küche"}},
          {"entity_id": "input_boolean.status_emergency", "state": "off", "attributes": {"friendly_name": "Notfall"}}]


async def fake_req(method, path, body=None, timeout=15.0):
    CALLS.append((method, path, body))
    if path == "config":
        return {"location_name": "Zuhause", "version": "2026.12.0"}
    if path == "services":
        return [{"domain": "notify", "services": HA["notify"]}, {"domain": "light", "services": {"turn_on": {}}}]
    if path.startswith("config/") and "/config/" in path:
        dom, cid = path.split("/")[1], path.split("/")[-1]
        if method == "GET":
            if cid not in HA[dom]:
                raise RuntimeError("404 not found")
            return HA[dom][cid]
        if method == "POST":
            HA[dom][cid] = body
            return {"result": "ok"}
        if method == "DELETE":
            HA[dom].pop(cid, None)
            return {"result": "ok"}
    if path.startswith("services/"):
        return []
    return {}


async def fake_ws(msg, timeout=20.0):
    CALLS.append(("WS", msg["type"], msg))
    if msg["type"] == "lovelace/config":
        return HA["lovelace"][msg.get("url_path", "")]
    if msg["type"] == "lovelace/config/save":
        HA["lovelace"][msg.get("url_path", "")] = msg["config"]
        return None
    if msg["type"] == "config/entity_registry/get":
        return HA["entreg"][msg["entity_id"]]
    if msg["type"] == "config/entity_registry/update":
        HA["entreg"][msg["entity_id"]].update({k: v for k, v in msg.items() if k not in ("type", "entity_id")})
        return HA["entreg"][msg["entity_id"]]
    if msg["type"] == "config/label_registry/list":
        return [{"label_id": "licht", "name": "licht"}]
    return {}


async def fake_states(force=False):
    return STATES


echt_req = h.ha_req
h.ha_req, h.ha_ws, h.ha_states = fake_req, fake_ws, fake_states
h._ha_area_of["light.kuche"] = "Küche"


def run(coro):
    return asyncio.new_event_loop().run_until_complete(coro)


with TestClient(h.app):
    # 1) Gehirn: jede Zeile als Fakt, Quelle HA-Wissen, kein Doppel beim zweiten Mal
    n_zeilen = sum(len(v[1]) for v in h.HA_WISSEN.values())
    rows = h._q("SELECT ref, text FROM facts WHERE source='HA-Wissen'")
    check(len(rows) == n_zeilen, f"Gehirn: {len(rows)} von {n_zeilen} Zeilen gelernt")
    h._ha_wissen_teach_brain()
    check(len(h._q("SELECT id FROM facts WHERE source='HA-Wissen'")) == n_zeilen, "Gehirn: zweites Lernen macht keine Doppel")
    check(any("cover.shellyplus2pm_80646fdb7c3c" in r["text"] for r in rows), "Gehirn kennt den Wohnzimmer-Rollladen")

    # 2) System-Text des Agenten: Kurzfassung + neue Werkzeuge, format() geht
    sp = h._AGENT_SYS.format(now="x", tz="x", info="x", title="Sir", steps=10, entities="x", memory="")
    check("Svens Home Assistant (fest gelernt" in sp and "- wissen {" in sp and "sicherung_lesen" in sp, "System-Text enthält Wissen + Werkzeuge")
    check("mobile_app_sm_s948b_fernzugriff" in sp and "Erst sichern, dann ändern" in sp, "System-Text: Notify-Regel und Sicherungsregel")
    check("Dashboards, Theme, Labels" in h.HA_CHAT_HINT, "Chat leitet Dashboard/Theme/Labels an den HA-Agenten")

    # 3) Werkzeug wissen
    w = run(h._agent_tool("wissen", {"thema": "theme"}))["wissen"]
    check("#22d3ee" in w and "frontend.reload_themes" in w, "wissen theme liefert Farben + Vorgehen")
    w = run(h._agent_tool("wissen", {"thema": "neon"}))["wissen"]
    check("Theme Neon" in w, "wissen versteht Synonym neon")
    w = run(h._agent_tool("wissen", {"thema": ""}))["wissen"]
    check(w.startswith("Themen:"), "wissen ohne Thema listet die Themen")
    check(not h._agent_needs_ok("wissen", {}), "wissen fragt nicht nach")

    # 4) Sicherung vor Ändern einer Automation, Inhalt = alter Stand
    r = run(h._agent_tool("automation", {"id": "flur_licht", "config": {"alias": "Flur Licht neu", "triggers": [{"trigger": "state", "entity_id": "light.kuche"}],
                                                                           "actions": [{"action": "light.turn_on", "target": {"entity_id": "light.flur"}}]}}))
    check(r.get("sicherung", "").startswith(h._dt.datetime.now(h._tz()).strftime("%Y-%m-%d")) and "-vor-aendern" in r["sicherung"],
          f"Automation ändern legt Sicherung mit Datum an ({r.get('sicherung')})")
    alt = json.loads((h.HA_BACKUP_DIR / r["sicherung"]).read_text(encoding="utf-8"))
    check(alt["daten"]["config"]["alias"] == "Flur Licht", "Sicherung enthält den alten Stand")
    check(HA["automation"]["flur_licht"]["alias"] == "Flur Licht neu", "Änderung wurde trotzdem gespeichert")

    # 5) Neue Automation: keine Sicherung nötig, device_id wird abgewiesen, bthome-Knopf erlaubt
    r = run(h._agent_tool("automation", {"config": {"alias": "Neu", "triggers": [{"trigger": "state", "entity_id": "light.kuche"}],
                                                    "actions": [{"action": "cover.set_cover_position", "target": {"device_id": "abc"}, "data": {"position": 50}}]}}))
    check("fehler" in r and "device_id" in r["fehler"], "Neue Automation mit device_id abgewiesen")
    r = run(h._agent_tool("automation", {"config": {"alias": "Knopf", "triggers": [{"trigger": "device", "domain": "bthome", "device_id": "k1", "type": "press"}],
                                                    "actions": [{"action": "light.toggle", "target": {"entity_id": "light.kuche"}}]}}))
    check(r.get("ok") and "sicherung" not in r, "bthome-Knopf-Trigger mit device_id erlaubt, neu = keine Sicherung")
    r = run(h._agent_tool("automation", {"id": "flur_licht", "config": {"alias": "Flur", "triggers": [{"trigger": "state", "entity_id": "x"}],
                                                                           "actions": [{"action": "light.turn_on", "target": {"device_id": "d1"}}]}}))
    check(r.get("ok") and "device_id" in r.get("hinweis", ""), "Bestehende Automation mit device_id: gespeichert + Hinweis")

    # 6) Dashboard speichern und Entität ändern -> Sicherung
    r = run(h._agent_tool("ws", {"type": "lovelace/config/save", "url_path": "zuhause-neu", "config": {"views": [{"title": "Neu"}]}}))
    alt = json.loads((h.HA_BACKUP_DIR / r["sicherung"]).read_text(encoding="utf-8"))
    check(alt["daten"]["views"][0]["title"] == "Alt", "Dashboard: alter Stand gesichert")
    r = run(h._agent_tool("ws", {"type": "config/entity_registry/update", "entity_id": "light.kuche", "labels": ["licht", "alltagslicht"]}))
    alt = json.loads((h.HA_BACKUP_DIR / r["sicherung"]).read_text(encoding="utf-8"))
    check(alt["daten"]["labels"] == ["licht"], "Entität: alte Labels gesichert")
    r = run(h._agent_tool("ws", {"type": "config/label_registry/list"}))
    check("sicherung" not in r, "Nur lesen: keine Sicherung")

    # 7) Löschen: erst Sicherung, ohne Sicherung kein Löschen
    r = run(h._agent_tool("delete", {"entity_id": "automation.flur_licht"}))
    check(r.get("ok") and "sicherung" in r and "flur_licht" not in HA["automation"], "Löschen mit Sicherung")
    async def kaputt(method, path, body=None, timeout=15.0):
        if method == "GET" and "/config/" in path:
            raise RuntimeError("HA weg")
        return await fake_req(method, path, body, timeout)
    HA["automation"]["flur_licht"] = {"id": "flur_licht", "alias": "Flur Licht"}
    h.ha_req = kaputt
    r = run(h._agent_tool("delete", {"entity_id": "automation.flur_licht"}))
    check("fehler" in r and "flur_licht" in HA["automation"], "Ohne Sicherung wird nicht gelöscht")
    h.ha_req = fake_req

    # 8) Sicherungen auflisten und lesen
    lst = run(h._agent_tool("sicherungen", {}))["sicherungen"]
    check(len(lst) >= 4, f"sicherungen listet {len(lst)} Dateien")
    r = run(h._agent_tool("sicherung_lesen", {"datei": "../../etc/passwd"}))
    check("fehler" in r, "sicherung_lesen bleibt im Sicherungsordner")
    r = run(h._agent_tool("sicherung_lesen", {"datei": lst[0]}))
    check("inhalt" in r, "sicherung_lesen liest eine Sicherung")

    # 9) Notify: nicht vorhandene Verbindung -> vorhandene nehmen
    CALLS.clear()
    run(h._agent_tool("call", {"domain": "notify", "service": "mobile_app_sm_s948b_fernzugriff", "data": {"message": "Test"}}))
    check(any(c[1] == "services/notify/mobile_app_sm_s948b_kirakodo_s26ultra" for c in CALLS), "Notify nimmt die vorhandene Handy-Verbindung")

    # 10) Rückfragen
    check(h._agent_needs_ok("call", {"domain": "automation", "service": "turn_on", "data": {"entity_id": "automation.x"}}),
          "Automation einschalten fragt nach")
    check(h._agent_needs_ok("call", {"domain": "input_boolean", "service": "turn_on", "data": {"entity_id": "input_boolean.status_emergency"}}),
          "Notfall einschalten fragt nach")
    check(not h._agent_needs_ok("call", {"domain": "input_boolean", "service": "turn_on", "data": {"entity_id": "input_boolean.chillen"}}),
          "Modus chillen schalten fragt nicht (Svens direkter Wunsch)")
    check(not h._agent_needs_ok("call", {"domain": "automation", "service": "turn_off", "data": {"entity_id": "automation.x"}}),
          "Automation ausschalten fragt nicht")
    check(h._agent_needs_ok("call", {"domain": "homeassistant", "service": "restart"}), "HA-Neustart fragt weiter nach")
    check("Notfall" in h._agent_say("call", {"domain": "input_boolean", "service": "turn_on", "data": {"entity_id": "input_boolean.status_emergency"}}),
          "Rückfrage Notfall in Klartext")

    # 11) Ganzer Agent mit Attrappen-KI: liest wissen, ändert Theme-relevantes nicht ohne Werkzeug
    seen = []
    plan = [{"tool": "wissen", "args": {"thema": "labels"}},
            {"tool": "ws", "args": {"type": "config/entity_registry/update", "entity_id": "light.kuche", "labels": ["licht", "alltagslicht"]}},
            {"answer": "Erledigt, Sir. Küche hat jetzt das Label Alltagslicht, alter Stand ist gesichert."}]

    async def fake_ai(messages, **kw):
        seen.append(messages[0]["content"])
        if len(messages) > 1 and messages[-1]["content"].startswith("Ergebnis:"):
            seen.append(messages[-1]["content"])
        return {"text": json.dumps(plan.pop(0), ensure_ascii=False)}
    h.ai_chat = fake_ai
    async def no_mem(q):
        return ("", [])
    h.mem_context_hits = no_mem
    a = run(h.ha_agent("Gib der Küche das Label Alltagslicht", [], "test"))
    check("Alltagslicht" in a.get("say", ""), "Agent antwortet")
    check("Svens Home Assistant (fest gelernt" in seen[0], "Agent bekommt das Wissen im System-Text")
    check(any("Helfer-Kategorien" in s for s in seen) and any('"sicherung"' in s for s in seen), "Agent liest wissen, Ergebnis nennt Sicherung")

    # 12) Gelernt am 26.12.: neue Themen, Synonyme, nichts Geheimes (Repo ist öffentlich)
    for wort, muss in (("govee", "script.lichtvorhang_gross"), ("fehler", "system_log/list"), ("löschen", "search/related"),
                       ("update", "update.install"), ("kiraportal", "Webhook-Adressen"), ("neustart", "VORHER"),
                       ("zusammenarbeit", "eigenen Port")):
        check(muss in run(h._agent_tool("wissen", {"thema": wort}))["wissen"], f"wissen {wort}: {muss}")
    check("VORHER Bescheid" in sp and "integrationen_pflegen" in sp, "System-Text: Neustart-Regel und neue Themen")
    alles = " ".join(z for v in h.HA_WISSEN.values() for z in v[1])
    check(not h._re.search(r"\b\d{1,3}(\.\d{1,3}){3}\b|/api/webhook/|pass(word|wort)?=|\bkg\b", alles), "keine Adressen, Links oder Messwerte im HA-Wissen")

    # 13) Neustart-Sperre 19:50 bis 20:10, auf dem gemeinsamen Weg ha_req
    um = lambda st, mi: h._dt.datetime(2026, 12, 26, st, mi)  # noqa: E731
    p = "services/homeassistant/restart"
    check(all(h._ha_neustart_sperre("POST", p, um(*t)) for t in ((19, 50), (20, 0), (20, 9))), "Neustart um 20 Uhr gesperrt")
    check(not any(h._ha_neustart_sperre("POST", p, um(*t)) for t in ((19, 49), (20, 10), (20, 15))), "Neustart sonst erlaubt")
    check(not h._ha_neustart_sperre("POST", "services/light/turn_on", um(20, 0)), "Licht um 20 Uhr bleibt erlaubt")
    alt_sperre, h._ha_neustart_sperre = h._ha_neustart_sperre, lambda *a: "gesperrt"
    try:
        run(echt_req("POST", p, {}))
        check(False, "ha_req hält die Sperre ein")
    except RuntimeError as exc:
        check("gesperrt" in str(exc), "ha_req hält die Sperre ein")
    h._ha_neustart_sperre = alt_sperre

    # 14) Fest Gelerntes wird auch hinter 20000 neueren Einträgen gefunden (ohne Wortsuche, nur Grundsuche)
    with h._db_lock, h._db() as con:
        con.executemany("INSERT INTO facts(ts, kind, text, source, ref, status, updated) VALUES(?, 'foto', ?, 'x.jpg', '', 'ok', ?)",
                        [(h.time.time() + 60 + i, f"Bild {i}", h.time.time()) for i in range(20000)])
    hits = run(h._mem_search_p0("Lichtvorhang Szene über beide Vorhänge", k=5))
    check(any(x["source"] == "HA-Wissen" and "lichtvorhang" in x["ref"] for x in hits), "HA-Wissen hinter 20000 neueren Einträgen gefunden")

print(f"\n{len(fehler)} Fehler" if fehler else "\nalles ok")
shutil.rmtree(tmp, ignore_errors=True)
sys.exit(1 if fehler else 0)
