// Vorlesen im HUD (Modul VORLESEN): Beim Tippen, am Mikrofon-Knopf und nach „Jarvis“ das Gespräch einmal vorab an die KI geben.
// Aufruf: node tests/chat_tempo_hud_test.js [andere index.html]
const fs = require("fs"), path = require("path");
const s = fs.readFileSync(process.argv[2] || path.join(__dirname, "..", "server", "hud", "index.html"), "utf8");
const fehler = [], ok = (c, m) => { if (!c) fehler.push(m); };
const a = s.indexOf("const chatVerlauf ="), e = s.indexOf("function startFollowup()", a);
if (a < 0 || e < 0) { console.log("Modul VORLESEN fehlt"); process.exit(1); }
var history = [], abortCtl = null, status = 200, post = [];
const histContent = m => m.content;
globalThis.fetch = async (u, o) => { post.push([u, JSON.parse(o.body)]); return { status }; };
var HKI = { n: 0, warm() { this.n++; } }, VORLESEN; eval(s.slice(a, e).replace("const chatVerlauf =", "globalThis.chatVerlauf =").replace("const VORLESEN =", "VORLESEN ="));
(async () => {
  history = [{ role: "assistant", content: "Hallo", greet: true }, { role: "user", content: "Frage" }, { role: "assistant", content: "Antwort" }, { role: "assistant", content: "x", error: true }];
  VORLESEN.los(); VORLESEN.los();
  ok(post.length === 1 && post[0][0] === "/j/chat/vorlesen", "einmal je Gesprächsstand, nicht bei jedem Buchstaben: " + post.length);
  ok(JSON.stringify(post[0][1].messages.map(m => m.content)) === '["Frage","Antwort"]', "ohne Begrüßung und Fehler: " + JSON.stringify(post[0][1]));
  ok(HKI.n === 2, "die KI auf dem Handy wärmt sich dabei auch auf");
  history.push({ role: "user", content: "Weiter" }, { role: "assistant", content: "Gut" });
  abortCtl = {}; VORLESEN.los(); ok(post.length === 1, "nicht, während Jarvis antwortet"); abortCtl = null;
  status = 405; VORLESEN.los(); ok(post.length === 2, "neue Antwort: wieder vorlesen");
  await new Promise(r => setTimeout(r, 5)); history.push({ role: "user", content: "Noch" });
  VORLESEN.los(); ok(post.length === 2, "älterer Server: nicht weiter fragen");
  ok((s.match(/VORLESEN\.los\(\)/g) || []).length >= 3, "Tippen, Mikrofon-Knopf und Wachwort lösen es aus");
  console.log(fehler.length ? "FEHLER:\n- " + fehler.join("\n- ") : "ALLES OK"); process.exit(fehler.length ? 1 : 0);
})();
