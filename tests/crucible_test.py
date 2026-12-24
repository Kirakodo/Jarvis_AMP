"""Crucible 3D in Jarvis: Bauen als Gedanke (mit Nachbessern nach Rezept-Fehler), Bild-Prüfung, Export (GLB, Live-3D),
Video, Ändern mit Versionen (nichts gelöscht), Zurück auf alte Version, Archiv, an den 3D-Designer (ohne Boden),
eigenes GLB, alle Werkzeuge direkt, Sprache ohne Fenster, HTTP-Routen, MCP-Anschluss, Fenster, Gehirn + Push.

Mit Attrappen-KI und einer Attrappe für crucible-mcp (tests/crucible_mcp_attrappe.py), ohne Node/Chrome.
Aufruf: python tests/crucible_test.py
"""
import asyncio
import json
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
tmp = Path(tempfile.mkdtemp(prefix="hud-crucible-"))
shutil.copy2(ROOT / "server" / "hud" / "hud_server.py", tmp / "hud_server.py")
(tmp / "autoupdate.flag").write_text("0", encoding="ascii")
for k in [k for k in os.environ if k.startswith(("JARVIS_", "OPENJARVIS_"))]:
    os.environ.pop(k)
os.environ["HF_HUB_OFFLINE"] = "1"
os.chdir(tmp)
sys.path.insert(0, str(tmp))
import hud_server as h  # noqa: E402
import httpx  # noqa: E402

fehler = []


def check(ok, was):
    print(("OK   " if ok else "FEHL ") + was)
    if not ok:
        fehler.append(was)


LOG = tmp / "mcp-protokoll.jsonl"
os.environ["JARVIS_CRUCIBLE_CMD"] = json.dumps([sys.executable, str(ROOT / "tests" / "crucible_mcp_attrappe.py"), str(h.CR_JOBS), str(LOG),
                                                json.dumps(h._CR_WERKZEUGE)])

REZ = {"format": "crucible.scene", "schemaVersion": 2,
       "materials": [{"id": "stein", "color": [0.7, 0.7, 0.7]}, {"id": "gras", "color": [0.2, 0.5, 0.2]}],
       "nodes": [{"id": "boden", "geo": {"type": "box", "width": 10, "height": 0.2, "depth": 10}, "material": "gras"},
                 {"id": "turm", "geo": {"type": "cylinder", "radiusTop": 0.6, "radiusBottom": 0.9, "height": 4}, "material": "stein",
                  "translation": [0, 2, 0]}],
       "camera": {"eye": [7, 4, 9], "target": [0, 2, 0]}}
KI = []
BILD_ANTWORT = ["Der Turm fehlt das Licht, mach die Laterne heller.", "OK"]


async def fake_ai(messages, max_tokens=300, temperature=0.8, external=True, timeout=45.0, json_mode=False):
    KI.append(messages)
    c = messages[-1]["content"]
    if isinstance(c, list):  # Bild-Prüfung
        return {"text": BILD_ANTWORT.pop(0) if BILD_ANTWORT else "OK", "source": "test"}
    if len(KI) == 1:  # erster Versuch: kaputtes Rezept -> muss nachgebessert werden
        return {"text": "```json\n" + json.dumps({"format": "crucible.scene", "nodes": [{"id": "x", "geo": {"type": "nixda"}}]}) + "\n```", "source": "t"}
    r = json.loads(json.dumps(REZ))
    if "Boot" in str(c):
        r["nodes"].append({"id": "boot", "geo": {"type": "box", "width": 1, "height": 0.3, "depth": 0.5}, "material": "stein", "translation": [3, 0, 2]})
    return {"text": json.dumps(r), "source": "test"}


h.ai_chat = fake_ai
pushes, fakten = [], []
h.push_app = lambda text, **kw: pushes.append((text, kw)) or (True, "")
_fa = h.fact_add


def fact_add(*a, **kw):
    fakten.append(a[0] if a else kw.get("text"))
    try:
        return _fa(*a, **kw)
    except Exception:  # noqa: BLE001
        return None


h.fact_add = fact_add


def protokoll():
    return [json.loads(x) for x in LOG.read_text(encoding="utf-8").splitlines()] if LOG.exists() else []


async def warten(sid, bis=60):
    t = time.time()
    await asyncio.sleep(0.2)
    while not h._cr_runs.get(sid, {}).get("fertig") and time.time() - t < bis:
        await asyncio.sleep(0.2)
    return h._cr_get(sid)


async def main():
    h._db_init()
    for f in ("_notes_init", "_listen_init", "_p3_init", "_as_init", "_thoughts_init", "_agk_init"):
        if hasattr(h, f):
            getattr(h, f)()
    check(h._cr_installiert(), "Crucible gilt als installiert (Befehl aus JARVIS_CRUCIBLE_CMD)")
    check(len(h._CR_WERKZEUGE) == 26, f"alle 26 Crucible-Werkzeuge bekannt ({len(h._CR_WERKZEUGE)})")

    # --- Bauen per Sprache, als Gedanke, mit Video ---
    r = await h.phase2_intent("Bau mir eine 3D-Szene von einem Leuchtturm auf einer Wiese mit Video", "pc")
    check(r and r.get("handled") and "baue" in r.get("say", ""), f"Sprache „Bau mir eine 3D-Szene …“ startet den Bau ({r and r.get('say')})")
    s = h._cr_get()
    check(s and s.get("video") is True, "„mit Video“ erkannt")
    check(s["titel"] == "Leuchtturm auf einer Wiese", f"kurzer Titel ({s['titel']})")
    s = await warten(s["id"])
    check(s["status"] == "fertig", f"Szene fertig ({s['status']}, {s.get('fehler')})")
    texte = " | ".join(x["text"] for x in s["schritte"])
    check("nixda" in texte or "Fehler" in texte or "nachbess" in texte.lower(), f"kaputtes Rezept wurde gemeldet und nachgebessert ({texte[:300]})")
    create = [m for m in protokoll() if m.get("method") == "tools/call" and m["params"]["name"] == "scene_create"]
    check(len(create) >= 2, f"scene_create mehrfach (Fehler + Neuversuch): {len(create)}")
    check(not any("lightingSetup" in m["params"]["arguments"]["recipe"] for m in create), "kein ungültiges lightingSetup im Rezept")
    bildpruef = [m for m in KI if isinstance(m[-1]["content"], list)]
    check(len(bildpruef) >= 2, f"Bild wurde von der KI geprüft und nachgebessert ({len(bildpruef)} Prüfungen)")
    d = h._cr_dir(s["id"])
    for f in ("vorschau.png", "szene.glb", "video.mp4", "live/scene.pack"):
        check((d / f).exists(), f"Datei {f} liegt bei der Szene")
    check(s["version"] >= 1 and (d / f"v{s['version']}.cru").exists(), f"Rezept als Version gespeichert (v{s['version']})")
    check(any("Leuchtturm" in str(x) for x in fakten), "Szene ins Gehirn geschrieben")
    check(any(kw.get("kind") == "crucible" for _, kw in pushes), "Push bei fertig (Art crucible)")
    check("crucible" in h.PUSH_KINDS, "Push-Art crucible in den Einstellungen")
    v1 = s["version"]

    # --- Ändern per Sprache -> neue Version, alte bleibt ---
    r = await h.phase2_intent("Ändere die Szene: stell ein Boot dazu", "pc")
    check(r and r.get("handled"), f"Sprache „Ändere die Szene …“ ({r and r.get('say')})")
    s = await warten(s["id"])
    check(s["status"] == "fertig" and s["version"] > v1, f"neue Version nach Änderung ({v1} -> {s['version']})")
    check((d / f"v{v1}.cru").exists(), "alte Version bleibt (nichts gelöscht)")
    check(any(n["id"] == "boot" for n in h._cr_rezept(s)["nodes"]), "Änderung im Rezept")

    # --- Zurück auf Version 1 (als neue Version) ---
    r = await h._t_crucible_szene({"aktion": "version", "nr": v1}, {})
    s = h._cr_get(s["id"])
    check(r.get("ok") and not any(n["id"] == "boot" for n in h._cr_rezept(s)["nodes"]), f"zurück auf Version {v1}: {r}")

    # --- Video per Sprache ---
    (d / "video.mp4").unlink()
    h._cr_runs.pop(s["id"], None)
    r = await h.phase2_intent("Mach daraus ein Video", "pc")
    check(r and r.get("handled"), f"Sprache „Mach daraus ein Video“ ({r and r.get('say')})")
    await warten(s["id"])
    check((d / "video.mp4").exists(), "Video neu gerendert")
    sub = [m for m in protokoll() if m.get("method") == "tools/call" and m["params"]["name"] == "scene_render_submit"]
    check(sub and sub[-1]["params"]["arguments"]["settings"]["kind"] == "video", "Render-Auftrag als Video")
    vcreate = [m for m in protokoll() if m.get("method") == "tools/call" and m["params"]["name"] == "scene_create"
               and (m["params"]["arguments"]["recipe"].get("motion") or {}).get("tracks")]
    check(bool(vcreate), "Kamerafahrt rundum als Bewegung ins Rezept")

    # --- großes Bild ---
    r = await h._t_crucible_szene({"aktion": "bild"}, {})
    check(r.get("ok") and (d / "bild.png").exists(), f"großes Bild gerendert: {r.get('meldung') or r}")

    # --- an den 3D-Designer (ohne Boden) ---
    try:
        import trimesh  # noqa: F401
        mit_trimesh = True
    except ImportError:
        mit_trimesh = False
    if mit_trimesh:
        r = await h.phase2_intent("Schick die Szene an den 3D-Designer", "pc")
        check(r and r.get("handled") and r.get("scan3d"), f"Sprache „Schick die Szene an den 3D-Designer“ ({r and r.get('say')})")
        letzt = [m for m in protokoll() if m.get("method") == "tools/call" and m["params"]["name"] == "scene_create"][-1]
        ids = [n["id"] for n in letzt["params"]["arguments"]["recipe"]["nodes"]]
        check("boden" not in ids and "turm" in ids, f"Boden für den Druck weggelassen ({ids})")
        check((d / "druck.glb").exists(), "druck.glb bei der Szene")
    else:
        print("SKIP 3D-Designer (trimesh fehlt)")

    # --- Werkzeuge direkt ---
    r = await h._t_crucible({"werkzeug": "scene_capabilities", "argumente": {"topic": ["geometryTypes"]}}, {})
    check(r.get("ok") and "geometryTypes" in r.get("ergebnis", ""), f"Werkzeug crucible scene_capabilities: {str(r)[:120]}")
    r = await h._t_crucible({"werkzeug": "rm_rf", "argumente": {}}, {})
    check("fehler" in r, "unbekanntes Werkzeug wird abgelehnt")
    r = await h._t_crucible_szene({"aktion": "liste"}, {})
    check(r.get("ok") and "Leuchtturm" in r["meldung"], f"Liste: {r.get('meldung')}")
    r = await h._t_crucible_szene({"aktion": "status"}, {})
    check(r.get("ok") and "Crucible" in r["meldung"], f"Status: {r.get('meldung')}")
    r = await h._t_crucible_szene({"aktion": "einstellungen", "runden": 1, "licht": "sunset"}, {})
    check(h.crucible_cfg()["runden"] == 1 and h.crucible_cfg()["licht"] == "sunset", f"Einstellungen per Werkzeug: {r}")

    # --- Sprache: Fenster, Stand ---
    r = await h.phase2_intent("Öffne Crucible", "pc")
    check(r and (r.get("show") or {}).get("url", "").startswith("/j/crucible/fenster"), "„Öffne Crucible“ öffnet das Fenster")
    r = await h.phase2_intent("Wie weit ist die 3D-Szene?", "pc")
    check(r and r.get("handled") and "Leuchtturm" in r.get("say", ""), f"„Wie weit ist die 3D-Szene?“ ({r and r.get('say')})")
    r = await h.phase2_intent("Wie wird das Wetter morgen?", "pc")
    check(not (r or {}).get("say", "").startswith(("Ich baue", "Szene")), "andere Fragen bleiben unberührt")

    # --- Werkzeug-Bereich + Prompt ---
    check(any(b[0] == "crucible" for b in h.TOOL_BEREICHE), "Werkzeug-Bereich Crucible")
    check("crucible_bauen" in h._agent2_system("", "pc", "bau mir eine 3d-szene"), "Agent kennt Crucible bei passender Frage")

    # --- HTTP ---
    tr = httpx.ASGITransport(app=h.app)
    async with httpx.AsyncClient(transport=tr, base_url="http://t") as c:
        r = await c.get("/j/crucible/fenster")
        check(r.status_code == 200 and "Szenen" in r.text and "Werkzeuge" in r.text and "Einstellungen" in r.text, "Fenster /j/crucible/fenster")
        r = await c.get("/j/crucible/stand")
        j = r.json()
        check(r.status_code == 200 and j.get("szenen"), f"Stand mit Szenen ({r.status_code})")
        r = await c.get(f"/j/crucible/szene/{s['id']}/datei/vorschau.png")
        check(r.status_code == 200 and r.content[:4] == b"\x89PNG", "Vorschau-Bild ausgeliefert")
        r = await c.get(f"/j/crucible/szene/{s['id']}/datei/..%2F..%2Fhud_server.py")
        check(r.status_code in (400, 404), f"kein Ausbruch aus dem Szenen-Ordner ({r.status_code})")
        r = await c.get(f"/j/crucible/live/{s['id']}/")
        check(r.status_code == 200 and "crucible-scene" in r.text, "Live-3D-Seite")
        r = await c.post("/j/crucible/aktion", json={"aktion": "werkzeug", "werkzeug": "scene_inspect", "argumente": {}})
        check(r.status_code == 200 and r.json().get("ok"), f"Aktion werkzeug ({r.text[:100]})")
        r = await c.post("/j/crucible/aktion", json={"aktion": "archivieren", "szene": s["id"]})
        check(r.status_code == 200 and h._cr_get(s["id"])["status"] == "archiv", "archivieren")
        r = await c.post("/j/crucible/aktion", json={"aktion": "zurueckholen", "szene": s["id"]})
        check(r.status_code == 200 and h._cr_get(s["id"])["status"] == "fertig", "zurückholen")
        r = await c.post("/j/crucible/aktion", json={"aktion": "bauen", "beschreibung": ""})
        check(r.status_code == 400, "leere Beschreibung abgelehnt")
        r = await c.post("/j/crucible/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}})
        check(r.json().get("result", {}).get("serverInfo", {}).get("name") == "jarvis-crucible", "MCP initialize")
        r = await c.post("/j/crucible/mcp", json={"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
        check(len(r.json()["result"]["tools"]) == 26, "MCP tools/list mit 26 Werkzeugen")
        r = await c.post("/j/crucible/mcp", json={"jsonrpc": "2.0", "id": 3, "method": "tools/call",
                                                  "params": {"name": "scene_capabilities", "arguments": {}}})
        check("geometryTypes" in json.dumps(r.json()), "MCP tools/call")
        r = await c.post("/j/crucible/mcp", json={"jsonrpc": "2.0", "id": 4, "method": "tools/call", "params": {"name": "bash", "arguments": {}}})
        check(r.json()["result"].get("isError"), "MCP: fremde Werkzeuge gesperrt")
        if mit_trimesh:
            import trimesh
            glb = trimesh.creation.box(extents=[1, 1, 1]).export(file_type="glb")
            r = await c.post("/j/crucible/glb", files={"datei": ("kiste.glb", glb, "model/gltf-binary")})
            check(r.status_code == 200 and r.json()["szene"]["status"] == "fertig", f"eigenes GLB als Szene ({r.text[:150]})")
        r = await c.post("/j/crucible/glb", files={"datei": ("x.glb", b"kein glb", "model/gltf-binary")})
        check(r.status_code == 400, "kaputtes GLB abgelehnt")
        r = await c.post("/j/crucible/aktion", json={"aktion": "einstellungen", "werte": {"an": False}})
        check(r.status_code == 200 and not h.CRUCIBLE.laeuft(), "ausschalten stoppt Crucible")
        r = await c.post("/j/crucible/aktion", json={"aktion": "werkzeug", "werkzeug": "scene_inspect"})
        check(r.status_code == 400 and "ausgeschaltet" in r.text, "ausgeschaltet: Werkzeuge gesperrt")
    h.crucible_cfg_set(an=True)
    await h.CRUCIBLE.stop()

    # --- HUD-Menü ---
    html = (ROOT / "server" / "hud" / "index.html").read_text(encoding="utf-8")
    import re
    kreativ = re.search(r'id: "g-kreativ"[^\n]*?hub: \[([^\]]*)\]', html)
    check(bool(kreativ) and '"crucible"' in kreativ.group(1) and "/j/crucible/fenster" in html, "Menü: Crucible in der Gruppe Kreativ")
    inst = (ROOT / "server" / "install.sh").read_text(encoding="utf-8")
    check("crucible_install.sh" in inst and "[11/12]" in inst, "Installation lädt Crucible (Schritt 11/12)")


asyncio.run(main())
print()
print("FEHLER:" if fehler else "Alles OK", *fehler, sep="\n  ")
sys.exit(1 if fehler else 0)
