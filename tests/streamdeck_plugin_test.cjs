// Nachgebautes Stream Deck (WebSocket-Server ohne Pakete), Windows-Helfer und Jarvis. Aufruf: node … <plugin.js>
"use strict";
const http = require("node:http"), crypto = require("node:crypto"), fs = require("node:fs"), os = require("node:os"), path = require("node:path"), { spawn } = require("node:child_process");
const datei = path.join(fs.mkdtempSync(path.join(os.tmpdir(), "deck-")), "ton.json");
const welt = { aus: { lautstaerke: 40, stumm: false }, ein: { lautstaerke: 70, stumm: false }, spielt: true };
const speichere = () => fs.writeFileSync(datei, JSON.stringify(welt)), lade = () => Object.assign(welt, JSON.parse(fs.readFileSync(datei, "utf8")));
speichere();
const helfer = `const fs=require("fs");require("readline").createInterface({input:process.stdin}).on("line",l=>{const {op,args:a}=JSON.parse(l),f=${JSON.stringify(datei)},w=JSON.parse(fs.readFileSync(f));let r={ok:true};
const g=w[a.art==="eingabe"?"ein":"aus"];
if(op==="kurz")r={ausgabe:w.aus,eingabe:w.ein};else if(op==="stumm")g.stumm=!g.stumm;else if(op==="lautstaerke")g.lautstaerke+=a.delta;
else if(op==="medien"){r={da:true,spielt:w.spielt};if(a.umschalten)w.spielt=!w.spielt}else if(op==="app")r={fehler:"nichts"};else if(op==="liste")r={apps:[{name:"Über"}]};
fs.writeFileSync(f,JSON.stringify(w));console.log(JSON.stringify(r))})`;
let fehler = 0; const check = (ok, t) => { console.log((ok ? "ok   " : "FAIL ") + t); if (!ok) fehler++; };
const jar = { hud: true, jarvis: { vorlesen: true }, ha: { "light.a": "off" } }, rufe = [];
const jarvis = http.createServer((q, s) => {
  const u = new URL(q.url, "http://x"); s.setHeader("Content-Type", "application/json");
  if (Object.keys(q.headers).some(k => k === "origin" || k === "referer" || k.startsWith("sec-fetch-"))) { s.statusCode = 403; return s.end('{"detail":"Nicht erlaubt"}'); }  // wie _taste_erlaubt
  if (u.pathname === "/local/taste") { rufe.push(u.search); if (u.searchParams.get("ha")) jar.ha["light.a"] = "on"; return s.end('{"ok":true}'); }
  s.end(JSON.stringify({ ...jar, auswahl: [{ id: "light.a", name: "Küche" }] }));
});
const rollo = { state: "stop", current_pos: 100 }, fahrten = [];
const shelly = http.createServer((q, s) => { const u = new URL(q.url, "http://x"); if (u.search) { fahrten.push(u.pathname + u.search); rollo.state = u.searchParams.get("go") === "stop" ? "stop" : "close"; } s.end(JSON.stringify(rollo)); });
// Stream-Deck-Programm (KI-Schnittstelle): ein veraltetes Store-Programm, ein normales, eins das es nicht mehr gibt
const net = require("node:net"), W = "C:\\Program Files\\WindowsApps\\", pipe = process.platform === "win32" ? "\\\\.\\pipe\\devsven-test-" + process.pid : path.join(path.dirname(datei), "deck.sock");
const app = (v, d, id) => ({ app_path: `${W}Claude_${v}_x64__abc\\app\\${d}`, bundle_id: id || "Claude_abc!Claude" }), gesetzt = [];
const profile = [{ id: "c", name: "Claude", app_path: app("20.9.1.0", "claude.exe").app_path }, { id: "e", name: "Edge", app_path: "C:\\weg\\msedge.exe" }, { id: "s", name: "Standard", app_path: "*" }, { id: "x", name: "Weg", app_path: W + "Weg_1.0_x64__abc\\weg.exe" }];
const programme = [app("20.10.0.0", "Claude.exe"), app("20.9.9.0", "Claude.exe"), app("20.9.1.0", "claude.exe", app("20.9.1.0", "claude.exe").app_path)];
const ki = net.createServer(s => { let r = ""; s.on("error", () => {}); s.on("data", d => { r += d; let i; while ((i = r.indexOf("\n")) >= 0) {
  const j = JSON.parse(r.slice(0, i)), a = j.params && j.params.arguments, n = j.params && j.params.name; r = r.slice(i + 1);
  if (!("id" in j)) continue;
  const antwort = result => s.write(JSON.stringify({ jsonrpc: "2.0", method: "notifications/x" }) + "\n" + JSON.stringify({ jsonrpc: "2.0", id: j.id, result }) + "\n");
  if (j.method === "initialize") { antwort({ protocolVersion: j.params.protocolVersion }); continue; }
  const e = n === "generation_start" ? { generation_id: "g1" } : a.generation_id !== "g1" ? null : n === "device_list" ? { devices: [{ id: "d" }] }
    : n === "profile_list" ? { profiles: profile } : n === "application_list" ? { applications: programme } : (gesetzt.push(a), profile.find(p => p.id === a.profile_id).app_path = a.app_path, { ok: true });
  antwort({ content: [{ type: "text", text: e ? JSON.stringify(e) : "generation_id fehlt" }], isError: !e }); } }); });
let sock; const kam = [], bilder = {};
const deck = http.createServer().on("upgrade", (q, s) => {
  sock = s; let buf = Buffer.alloc(0);
  s.write("HTTP/1.1 101 x\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Accept: " + crypto.createHash("sha1").update(q.headers["sec-websocket-key"] + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").digest("base64") + "\r\n\r\n");
  s.on("error", () => {});
  s.on("data", d => { buf = Buffer.concat([buf, d]);
    for (;;) { if (buf.length < 6) return; let n = buf[1] & 127, o = 2; if (n === 126) { n = buf.readUInt16BE(2); o = 4; } if (buf.length < o + 4 + n) return;
      const k = buf.subarray(o, o + 4), t = Buffer.from(buf.subarray(o + 4, o + 4 + n)).map((b, i) => b ^ k[i % 4]), op = buf[0] & 15; buf = buf.subarray(o + 4 + n);
      if (op !== 1) continue; const j = JSON.parse(t.toString()); kam.push(j); if (j.event === "setImage") bilder[j.context] = decodeURIComponent(j.payload.image.split(",").slice(1).join(",")); } });
});
const sende = o => { const t = Buffer.from(JSON.stringify(o)), k = t.length < 126 ? Buffer.from([129, t.length]) : Buffer.from([129, 126, t.length >> 8, t.length & 255]); sock.write(Buffer.concat([k, t])); };
const da = (ctx, art, settings = {}) => sende({ event: "willAppear", action: "com.devsven.status." + art, context: ctx, payload: { settings } });
const bis = async (f, t) => { for (let i = 0; i < 80; i++) { if (f()) return check(true, t); await new Promise(r => setTimeout(r, 100)); } check(false, t + "  -> " + JSON.stringify(kam.slice(-2)).slice(0, 300)); };
const zeigt = (ctx, t) => () => (bilder[ctx] || "").includes(">" + t + "<");
(async () => {
  await new Promise(r => deck.listen(0, "127.0.0.1", r)); await new Promise(r => jarvis.listen(0, "127.0.0.1", r)); await new Promise(r => shelly.listen(0, "127.0.0.1", r));
  await new Promise(r => ki.listen(pipe, r));
  const adresse = "127.0.0.1:" + shelly.address().port;
  const p = spawn(process.execPath, [process.argv[2], "-port", deck.address().port, "-pluginUUID", "u1", "-registerEvent", "registerPlugin", "-info", "{}"],
    { stdio: "inherit", env: { ...process.env, STREAMDECK_PIPE: pipe, STREAMDECK_WARTEN: 200, SHELLY_TEST: adresse, JARVIS_ADRESSE: "http://127.0.0.1:" + jarvis.address().port, STATUS_HELFER: JSON.stringify([process.execPath, "-e", helfer]) } });
  await bis(() => kam.some(j => j.event === "registerPlugin" && j.uuid === "u1"), "meldet sich an");
  await bis(() => kam.some(j => j.event === "logMessage" && j.payload.message.includes("20.9.1.0 -> 20.10.0.0")), "Claude-Update: Profil neu verknüpft");
  check(gesetzt.length === 1 && gesetzt[0].profile_id === "c" && gesetzt[0].app_path === app("20.10.0.0", "claude.exe").app_path, "nur Claude, höchste Version, Schreibweise bleibt");
  const { neuerPfad } = require(path.join(path.dirname(process.argv[2]), "verknuepfung.js"));
  check(neuerPfad(app("20.10.0.0", "claude.exe").app_path, programme) === null, "aktuelle Verknüpfung bleibt"); check(neuerPfad(app("1.0", "anders.exe").app_path, programme) === null, "andere Datei: nicht geraten");
  check(neuerPfad(W + "Claude_1.0_x64__fremd\\app\\claude.exe", programme) === null, "anderer Herausgeber: nicht verknüpft");
  da("ton", "ton"); da("laut", "ton", { druck: "lauter" }); da("mik", "mikro"); da("med", "medien"); da("jar", "jarvis", { was: "vorlesen" }); da("li", "ha", { geraet: "light.a", name: "Küche <1>" }); da("pr", "programm", { name: "Spotify" });
  await bis(zeigt("ton", "an, 40 %"), "PC-Ton an"); await bis(zeigt("mik", "an"), "Mikrofon an"); await bis(zeigt("med", "läuft"), "Medien laufen");
  await bis(zeigt("jar", "Stimme an"), "Jarvis-Stimme an"); await bis(zeigt("li", "aus"), "Licht aus"); check(!bilder.li.includes("<1>"), "Name wird sicher geschrieben"); await bis(zeigt("pr", "kein Ton"), "Programm ohne Ton");
  lade(); welt.aus.stumm = true; welt.ein.stumm = true; speichere(); jar.jarvis.vorlesen = false;
  await bis(zeigt("ton", "stumm"), "in Windows stumm geschaltet: Taste zeigt es"); await bis(zeigt("mik", "stumm"), "Mikrofon ebenso"); await bis(zeigt("laut", "Stumm"), "Lauter-Taste zeigt stumm"); await bis(zeigt("jar", "Stimme aus"), "Jarvis ebenso");
  sende({ event: "keyDown", action: "com.devsven.status.ton", context: "ton", payload: {} }); await bis(zeigt("ton", "an, 40 %"), "Drücken hebt stumm auf");
  sende({ event: "keyDown", action: "com.devsven.status.ton", context: "laut", payload: {} }); await bis(zeigt("laut", "45 %"), "Drücken macht lauter");
  sende({ event: "keyDown", action: "com.devsven.status.medien", context: "med", payload: {} }); await bis(zeigt("med", "Pause"), "Drücken pausiert");
  sende({ event: "keyDown", action: "com.devsven.status.ha", context: "li", payload: {} }); await bis(zeigt("li", "an"), "Licht geschaltet"); check(rufe.includes("?ha=light.a"), "über Jarvis");
  sende({ event: "keyDown", action: "com.devsven.status.programm", context: "pr", payload: {} }); await bis(() => kam.some(j => j.event === "showAlert" && j.context === "pr"), "geht nicht: Warndreieck");
  sende({ event: "sendToPlugin", action: "com.devsven.status.ha", context: "li", payload: { frage: "geraete" } }); await bis(() => kam.some(j => j.event === "sendToPropertyInspector" && j.payload.liste?.[0]?.name === "Küche"), "Geräteliste");
  sende({ event: "sendToPlugin", action: "com.devsven.status.programm", context: "pr", payload: { frage: "programme" } }); await bis(() => kam.some(j => j.event === "sendToPropertyInspector" && j.payload.liste?.[0]?.name === "Über"), "Programmliste");
  da("ro", "rollo", { adresse, grund: "ohne" }); da("r50", "rollo", { adresse, was: "50" }); da("rx", "rollo", { adresse: "example.org" });
  await bis(zeigt("ro", "offen"), "Rollo offen"); check(!bilder.ro.includes('fill="url(#g)"') && bilder.r50.includes('fill="url(#g)"'), "Hintergrund abschaltbar"); await bis(zeigt("rx", "nicht da"), "Rollo: nur Heimnetz");
  sende({ event: "keyDown", action: "com.devsven.status.rollo", context: "r50", payload: {} }); await bis(zeigt("ro", "fährt zu"), "Rollo fährt"); check(fahrten[0] === "/roller/0?go=to_pos&roller_pos=50", "auf 50 %");
  sende({ event: "keyDown", action: "com.devsven.status.rollo", context: "ro", payload: {} }); await bis(() => fahrten[1] === "/roller/0?go=stop", "Drücken hält an"); rollo.current_pos = 50; await bis(zeigt("ro", "50 % offen"), "neuer Stand");
  jarvis.close(); jarvis.closeAllConnections(); await bis(zeigt("li", "Jarvis zu"), "Jarvis zu: kein geratener Stand"); await bis(zeigt("jar", "nicht offen"), "Jarvis-Taste ebenso"); check(zeigt("ton", "an, 45 %")(), "PC-Ton läuft ohne Jarvis weiter");
  const n = kam.length; await new Promise(r => setTimeout(r, 1500)); check(kam.length === n, "ohne Änderung wird nichts gesendet");
  const zu = new Promise(r => p.on("exit", r)); sock.destroy(); await Promise.race([zu, new Promise(r => setTimeout(r, 4000))]); check(p.exitCode !== null, "beendet sich mit dem Stream Deck"); p.kill();
  process.exit(fehler ? 1 : 0);
})();
