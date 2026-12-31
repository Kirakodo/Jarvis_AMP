// Nachgereichte Antworten im HUD (Modul LATE): erst in den Chat, dann bestätigen, nie doppelt, nichts verloren.
// Aufruf: node tests/ehrlich_hud_test.js
const fs = require("fs"), path = require("path");
const s = fs.readFileSync(path.join(__dirname, "..", "server", "hud", "index.html"), "utf8");
const lager = {}, fehler = [], ok = (c, m) => { if (!c) fehler.push(m); };
var localStorage = { getItem: k => lager[k] ?? null, setItem: (k, v) => { lager[k] = v; } };
var history = [], abortCtl = null, J = { ok: true }, settings = {}, bestaetigt = [], server = [], netzWeg = false;
const saveHistory = () => {}, renderMessages = () => {}, nowTime = () => "12:00", isSpeaking = () => false, sfx = () => {}, toast = () => {}, cleanReply = t => t, setCore = () => {};
const CHATBG = { unhold: () => false, head: (q, t) => t }, CONFIRM = { show() {} }, ASSIST = { client() {} }, ZIEL = { spaeter() {} };
const jpost = async (u, b) => { if (netzWeg) throw new Error("weg"); bestaetigt.push(b.ids); server = server.filter(x => !b.ids.includes(x.id)); };
globalThis.fetch = async u => ({ json: async () => ({ items: u.includes("ack=1") ? server.slice() : server.splice(0) }) });
const a = s.indexOf("const LATE = {"), e = s.indexOf("\n};", a);
if (a < 0 || e < 0) { console.log("Modul LATE fehlt"); process.exit(1); }
var LATE; eval(s.slice(a, e + 3).replace("const LATE =", "LATE ="));
(async () => {
  server = [{ id: "a1", ts: 1, q: "x", text: "Antwort A", ok: true }];
  netzWeg = true; await LATE.fetch(); await 0;
  ok(history.length === 1 && server.length === 1, "Verbindung reißt vor der Bestätigung ab: Antwort steht da, Server behält sie");
  netzWeg = false; server.push({ id: "b2", ts: 2, q: "y", text: "Antwort B", ok: true }); await LATE.fetch(); await 0;
  ok(history.map(m => m.content).join() === "Antwort A,Antwort B" && !server.length, "danach nichts doppelt und nichts verloren: " + history.map(m => m.content));
  server = [{ ts: 3, q: "z", text: "Ohne Kennung", ok: true }]; await LATE.fetch(); ok(history.length === 3, "alter Eintrag ohne Kennung kommt an");
  // „Sprich langsamer“, „Sprich lauter“: dieselben Werte wie im Stimm-Labor, in deren Grenzen
  const h0 = s.indexOf("const HUDCMD = {"), h1 = s.indexOf("\n};", h0);
  var HUDCMD, gespeichert = 0; const saveSettings = () => { gespeichert++; }, applyFx = () => {};
  eval(s.slice(h0, h1 + 3).replace("const HUDCMD =", "HUDCMD ="));
  settings = { fx: { tempo: 1, volume: 0.9, pitch: 0.9 } };
  HUDCMD.run("sprich_langsamer"); HUDCMD.run("stimme_lauter");
  ok(settings.fx.tempo === 0.88 && settings.fx.volume === 1.1 && settings.fx.pitch === 0.9 && gespeichert === 2, "Tempo und Lautstärke der Stimme: " + JSON.stringify(settings.fx));
  for (let i = 0; i < 12; i++) { HUDCMD.run("sprich_schneller"); HUDCMD.run("stimme_leiser"); }
  ok(settings.fx.tempo === 1.4 && settings.fx.volume === 0.2, "bleibt in den Grenzen der Regler: " + JSON.stringify(settings.fx));
  console.log(fehler.length ? "FEHLER:\n- " + fehler.join("\n- ") : "ALLES OK"); process.exit(fehler.length ? 1 : 0);
})();
