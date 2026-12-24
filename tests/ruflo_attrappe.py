"""Nachgebauter Ruflo-MCP-Server (stdio) für tests/ruflo_test.py. Schreibt jeden Aufruf in $RF_LOG (Datei neben dem Skript)."""
import json
import os
import sys
from pathlib import Path

LOG = Path(sys.argv[1])
n = 0
# Umgebung festhalten: Jarvis darf keine Schlüssel weitergeben
LOG.with_suffix(".env.json").write_text(json.dumps(dict(os.environ)), encoding="utf-8")


def antwort(name, a):
    global n
    n += 1
    if name == "swarm_init":
        return {"success": True, "swarmId": f"swarm-{n}"}
    if name == "agent_spawn":
        return {"success": True, "agentId": f"agent-{n}"}
    if name == "task_create":
        return {"taskId": f"task-{n}"}
    if name == "hooks_model-route":
        return {"model": "opus", "complexity": 0.6} if "hard" in a.get("task", "") else {"model": "haiku", "complexity": 0.1}
    if name == "analyze_file-risk":
        return {"file": a["path"], "risk": "high" if "login" in a["path"] else "low"}
    if name == "hooks_codemod":
        return {"success": True, "output": a["code"].replace("var ", "const "), "edits": a["code"].count("var ")}
    if name == "system_status" and Path("kaputt").exists():
        return {"error": "policy-anchor-log-missing"}
    return {"success": True}


for z in sys.stdin:
    d = json.loads(z)
    if "id" not in d:
        continue
    if d["method"] == "initialize":
        r = {"protocolVersion": "2025-06-18", "serverInfo": {"name": "ruflo", "version": "test"}, "capabilities": {}}
    elif d["method"] == "tools/list":
        r = {"tools": [{"name": "swarm_init"}]}
    else:
        p = d["params"]
        with LOG.open("a", encoding="utf-8") as f:
            f.write(json.dumps([p["name"], p["arguments"]]) + "\n")
        r = {"content": [{"type": "text", "text": json.dumps(antwort(p["name"], p["arguments"]))}]}
    print("[ruflo] Hinweis, kein JSON", flush=True)
    print(json.dumps({"jsonrpc": "2.0", "id": d["id"], "result": r}), flush=True)
