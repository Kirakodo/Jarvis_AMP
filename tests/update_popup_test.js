// Während des Server-Updates (server/wartung.py: 503 + jarvis_wartung) kein rotes „Fehler 503“-Popup (Sven 22.12.), echte Fehler bleiben rot.
// Aufruf: node tests/update_popup_test.js
const fs = require("fs"), path = require("path");
const s = fs.readFileSync(path.join(__dirname, "..", "server", "hud", "index.html"), "utf8");
const a = s.indexOf("window.AUTO_MSG = (() => {"), b = s.indexOf("\n})();", a);
if (a < 0 || b < 0) throw new Error("AUTO_MSG nicht gefunden");
const horcher = {}, fehler = [];
global.window = {}; global.J = { ok: true }; global.sfx = () => {};
global.addEventListener = (n, f) => { horcher[n] = f; };
let popups = [];
global.toast = (m, art) => { popups.push([art, m]); toast.log.push({ t: Date.now(), art }); }; toast.log = [];
new Function(s.slice(a, b + 6))();
const antwort = (status, j, statusText = "") => Promise.resolve(new Response(j === null ? "" : JSON.stringify(j), { status, statusText, headers: j === null ? {} : { "content-type": "application/json" } }));
const WARTUNG = { jarvis_wartung: true, grund: "update", text: "Jarvis aktualisiert sich gerade und ist gleich wieder da." };
async function fall(name, url, p, soll, j = {}) {
  popups = []; toast.log.length = 0; Object.assign(J, { ok: true, wartung: 0 }, j);
  horcher.pointerdown({ target: null });   // kurz vorher aufs Auge getippt
  p.catch(() => {}); window.AUTO_MSG.check(url, { method: "POST" }, p);
  await new Promise(r => setTimeout(r, 620));
  const ist = popups.map(x => x[0] + (/aktualisiert sich/.test(x[1]) ? ":update" : "")).join(",");
  if (ist !== soll) { fehler.push(name); console.log("FEHLER:", name, "soll", soll, "ist", JSON.stringify(popups)); }
}
(async () => {
  const weg = () => Promise.reject(new TypeError("Failed to fetch"));
  await fall("Hintergrund-Puls im Update: still", "/j/cyber/puls", antwort(503, WARTUNG, "Service Unavailable"), "");
  await fall("Geräte-Werte im Update: still", "/j/device-stats", antwort(503, WARTUNG, "Service Unavailable"), "");
  await fall("Eigene Aktion im Update: Hinweis statt rot", "/j/notes", antwort(503, WARTUNG, "Service Unavailable"), "warn:update");
  await fall("Port kurz zu, Update lief gerade: Hinweis", "/j/notes", weg(), "warn:update", { ok: false, wartung: Date.now() - 60000 });
  await fall("Echter 503 ohne Update: rot", "/j/notes", antwort(503, null, "Service Unavailable"), "err");
  await fall("Echter Fehler mit Text: rot", "/j/notes", antwort(500, { detail: "Kaputt" }), "err");
  await fall("Verbindung weg ohne Update: rot", "/j/notes", weg(), "err", { ok: false });
  await fall("Verbindung weg, Update lange her: rot", "/j/notes", weg(), "err", { ok: false, wartung: Date.now() - 6 * 60000 });
  console.log(fehler.length ? fehler.length + " Fehler" : "OK: Popups im Update"); process.exit(fehler.length ? 1 : 0);
})();
