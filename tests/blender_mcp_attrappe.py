"""Attrappe für „MCP for Blender“ (stdio, JSON-RPC je Zeile) für tests/spiele_test.py. Aufruf: python blender_mcp_attrappe.py <protokoll.jsonl>"""
import json
import os
import re
import sys
from pathlib import Path


def lauf(code):
    if "import os" in code:
        return "Error executing code: Blocked by safe mode: import of 'os' is not allowed"
    m = re.search(r'^ZIEL = (".*")$', code, re.M)
    if m:
        from PIL import Image
        for i, n in enumerate(("schraeg", "vorne")):
            Image.linear_gradient("L").resize((64, 64)).convert("RGB").save(json.loads(m[1]) + n + ".png")
        return "Code executed successfully: MASSE 1.0 x 0.5 x 2.0 m OBJEKTE 2 FLAECHEN 40"
    if "export_scene.gltf" in code:
        import trimesh
        glb, blend = [json.loads(x) for x in re.findall(r'filepath=("[^"]*")', code)]
        Path(glb).write_bytes(trimesh.creation.box(extents=[1, 2, 0.5]).export(file_type="glb"))
        Path(blend).write_bytes(b"BLENDER")
    return "Code executed successfully: "


for zeile in sys.stdin:
    m = json.loads(zeile)
    with open(sys.argv[1], "a", encoding="utf-8") as f:
        f.write(json.dumps({"m": m, "env": dict(os.environ)}) + "\n")
    if "id" not in m:
        continue
    if m["method"] == "initialize":
        r = {"protocolVersion": m["params"]["protocolVersion"], "capabilities": {"tools": {}}, "serverInfo": {"name": "attrappe", "version": "1"}}
    elif m["method"] == "tools/list":
        r = {"tools": [{"name": "execute_blender_code", "description": "", "inputSchema": {"type": "object"}}]}
    else:
        r = {"content": [{"type": "text", "text": lauf(m["params"]["arguments"].get("code", ""))}]}
    print(json.dumps({"jsonrpc": "2.0", "id": m["id"], "result": r}), flush=True)
