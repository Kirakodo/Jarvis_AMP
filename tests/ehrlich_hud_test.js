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
  console.log(fehler.length ? "FEHLER:\n- " + fehler.join("\n- ") : "ALLES OK"); process.exit(fehler.length ? 1 : 0);
})();
