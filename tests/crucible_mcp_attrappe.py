"""Attrappe für crucible-mcp (stdio, JSON-RPC je Zeile) für tests/crucible_test.py.
Aufruf: python crucible_fake_mcp.py <jobs-ordner> <protokoll.jsonl> <werkzeug-namen als JSON>
"""
import base64
import json
import sys
from pathlib import Path

JOBS, LOG, NAMEN = Path(sys.argv[1]), Path(sys.argv[2]), json.loads(sys.argv[3])
JOBS.mkdir(parents=True, exist_ok=True)
PNG = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==")
SITZ = {}
N = [0]


def glb(rezept):
    try:
        import trimesh
        teile = []
        for i, n in enumerate(rezept.get("nodes") or []):
            b = trimesh.creation.box(extents=[1, 1 + i * 0.1, 1])
            b.apply_translation(n.get("translation") or [0, 0, 0])
            teile.append(b)
        return trimesh.util.concatenate(teile).export(file_type="glb") if teile else b"glTF"
    except ImportError:
        return b"glTF-attrappe"


def ok(daten, bilder=()):
    c = [{"type": "text", "text": json.dumps(daten)}] + [{"type": "image", "data": base64.b64encode(b).decode(), "mimeType": "image/png"} for b in bilder]
    return {"content": c, "structuredContent": daten}


def fehler(text):
    return {"content": [{"type": "text", "text": text}], "isError": True}


def werkzeug(name, a):
    N[0] += 1
    if name in ("scene_create", "scene_create_asset"):
        r = a.get("recipe") or {}
        for nd in r.get("nodes") or []:
            if (nd.get("geo") or {}).get("type") == "nixda":
                return fehler("Recipe error: nodes[0].geo.type 'nixda' is not a geometry type")
        if "lightingSetup" in r:
            return fehler("Recipe error: unrecognized key lightingSetup")
        sid = f"s{N[0]}"
        SITZ[sid] = r
        return ok({"sessionId": sid, "revision": 1})
    if name == "scene_dispose":
        SITZ.pop(a.get("sessionId"), None)
        return ok({"disposed": True})
    if name == "scene_capabilities":
        return ok({"geometryTypes": ["box", "sphere", "cylinder", "cone"], "lightingSetups": ["daylight", "sunset"]})
    if name in ("scene_look", "scene_snapshot"):
        if a.get("sessionId") not in SITZ:
            return fehler("unknown session")
        return ok({"width": a.get("width")}, [PNG])
    if name == "scene_export_glb":
        p = JOBS / f"export-{N[0]}.glb"
        p.write_bytes(glb(SITZ.get(a.get("sessionId")) or {}))
        return ok({"path": str(p)})
    if name == "scene_export_web":
        d = JOBS / f"web-{N[0]}"
        d.mkdir()
        (d / "scene.pack").write_bytes(b"PACK")
        (d / "crucible-scene.js").write_text("customElements.define('crucible-scene', class extends HTMLElement {});")
        return ok({"directory": str(d)})
    if name == "scene_render_submit":
        return ok({"jobId": f"job{N[0]}", "kind": (a.get("settings") or {}).get("kind")})
    if name == "scene_render_status":
        return ok({"state": "completed"})
    if name == "scene_render_result":
        mp4, png = JOBS / f"{a['jobId']}.mp4", JOBS / f"{a['jobId']}.png"
        mp4.write_bytes(b"\x00\x00\x00\x18ftypmp42")
        png.write_bytes(PNG)
        return ok({"artifacts": [{"mimeType": "video/mp4", "path": str(mp4)}, {"mimeType": "image/png", "path": str(png)}]})
    if name == "scene_inspect":
        r = SITZ.get(a.get("sessionId")) or (list(SITZ.values()) or [{}])[-1]
        return ok({"nodes": len(r.get("nodes") or [])})
    return ok({"werkzeug": name})


for line in sys.stdin:
    try:
        m = json.loads(line)
    except ValueError:
        continue
    with LOG.open("a", encoding="utf-8") as f:
        f.write(json.dumps(m) + "\n")
    if "id" not in m:
        continue
    meth, p = m.get("method"), m.get("params") or {}
    if meth == "initialize":
        res = {"protocolVersion": "2025-06-18", "serverInfo": {"name": "crucible", "version": "0.31.0-attrappe"}, "instructions": "Attrappe", "capabilities": {"tools": {}}}
    elif meth == "tools/list":
        res = {"tools": [{"name": n, "description": n, "inputSchema": {"type": "object"}} for n in NAMEN]}
    elif meth == "tools/call":
        res = werkzeug(p.get("name"), p.get("arguments") or {})
    else:
        res = {}
    sys.stdout.write(json.dumps({"jsonrpc": "2.0", "id": m["id"], "result": res}) + "\n")
    sys.stdout.flush()
