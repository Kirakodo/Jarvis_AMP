// Probe für eine neue Ruflo-Version, bevor Jarvis sie benutzt: startet den MCP-Server wie das HUD (leere Umgebung, ohne Netz) und
// prüft, ob es alle Werkzeuge noch gibt, die Jarvis benutzt. Aufruf: node ruflo_probe.mjs <mcp-server.js>. Rückgabe 0 = passt.
import { spawn } from "node:child_process";
import { mkdtempSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join, resolve } from "node:path";

// dieselbe Liste wie _RF_ERLAUBT in server/hud/hud_server.py (tests/bausteine_test.py vergleicht beide)
const WERKZEUGE = ["swarm_init", "swarm_status", "swarm_shutdown", "agent_spawn", "agent_list", "agent_status", "agent_update", "agent_terminate",
  "task_create", "task_list", "task_status", "task_update", "task_complete", "task_assign", "hooks_model-route",
  "hooks_model-outcome", "hooks_model-stats", "hooks_codemod", "analyze_file-risk", "hive-mind_init", "hive-mind_status",
  "hive-mind_consensus", "workflow_create", "workflow_list", "workflow_status", "system_status", "system_health"];
const heim = mkdtempSync(join(tmpdir(), "ruflo-probe-"));
const tot = "http://127.0.0.1:9";
const p = spawn(process.execPath, [resolve(process.argv[2])], { cwd: heim, stdio: ["pipe", "pipe", "ignore"], env: {
  PATH: "/usr/bin:/bin", HOME: heim, LANG: "C.UTF-8", NODE_ENV: "production", NO_COLOR: "1", RUFLO_AUTO_UPDATE: "0", CLAUDE_FLOW_AUTO_UPDATE: "false",
  RUFLO_FUNNEL: "0", DO_NOT_TRACK: "1", npm_config_offline: "true", npm_config_registry: tot + "/", HF_HUB_OFFLINE: "1",
  HTTP_PROXY: tot, HTTPS_PROXY: tot, NODE_USE_ENV_PROXY: "1", ...(process.env.LD_LIBRARY_PATH ? { LD_LIBRARY_PATH: process.env.LD_LIBRARY_PATH } : {}) } });
let fertig = false;
function ende(text) {
  if (fertig) return;
  fertig = true;
  p.kill("SIGKILL");
  setTimeout(() => { rmSync(heim, { recursive: true, force: true, maxRetries: 3 }); if (text) console.log(text); process.exit(text ? 1 : 0); }, 300);
}
setTimeout(() => ende("antwortet nicht"), 90000).unref();
p.on("exit", () => ende("startet nicht"));
p.stdin.on("error", () => {});
const sende = m => p.stdin.write(JSON.stringify({ jsonrpc: "2.0", ...m }) + "\n");
let rest = "";
p.stdout.on("data", d => {
  rest += d;
  const z = rest.split("\n");
  rest = z.pop();
  for (const t of z) {
    let m;
    try { m = JSON.parse(t); } catch { continue; }
    if (m.id === 1) {
      sende({ method: "notifications/initialized" });
      sende({ id: 2, method: "tools/list", params: {} });
    } else if (m.id === 2) {
      const da = new Set((m.result?.tools ?? []).map(x => x.name));
      const fehlt = WERKZEUGE.filter(x => !da.has(x));
      if (fehlt.length) return ende("kennt nicht mehr: " + fehlt.slice(0, 5).join(", "));
      sende({ id: 3, method: "tools/call", params: { name: "swarm_status", arguments: {} } });
    } else if (m.id === 3) ende(m.error ? "Werkzeuge antworten mit einem Fehler" : "");
  }
});
sende({ id: 1, method: "initialize", params: { protocolVersion: "2024-11-05", capabilities: {}, clientInfo: { name: "jarvis-probe", version: "1" } } });
