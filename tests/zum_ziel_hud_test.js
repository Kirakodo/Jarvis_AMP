// Zum Ziel führen im HUD (Modul ZIEL): Bitte merken, von selbst nachholen, begrenzt versuchen, nichts doppelt.
// Aufruf: node tests/zum_ziel_hud_test.js
const fs = require("fs"), path = require("path");
const s = fs.readFileSync(path.join(__dirname, "..", "server", "hud", "index.html"), "utf8");
const lager = {}, gesendet = [], fehler = [], ok = (c, m) => { if (!c) fehler.push(m); };
var localStorage = { getItem: k => lager[k] ?? null, setItem: (k, v) => { lager[k] = v; }, removeItem: k => { delete lager[k]; } };
var history = [], abortCtl = null, J = { ok: true }, antwort = {}, geschickt = null;
Object.defineProperty(globalThis, "navigator", { value: { onLine: true }, configurable: true });
const saveHistory = () => {}, renderMessages = () => {}, nowTime = () => "12:00", isSpeaking = () => false;
const send = (t, o) => gesendet.push([t, o]);
globalThis.fetch = async (u, o) => { geschickt = JSON.parse(o.body); return { json: async () => antwort }; };
const a = s.indexOf("const ZIEL = {"), e = s.indexOf("setInterval(() => ZIEL.lauf()", a);
if (a < 0 || e < 0) { console.log("Modul ZIEL fehlt"); process.exit(1); }
var ZIEL; eval(s.slice(a, e).replace("const ZIEL =", "ZIEL ="));
const reif = () => { const o = ZIEL.get(); o.dran = 0; ZIEL.set(o); };
(async () => {
  const F = [{ id: 3, name: "a.pdf" }];
  history = [{ role: "user", content: "Lies das", files: F }];
  ZIEL.spaeter("Lies das", F, "Failed to fetch");
  ok(history.length === 2 && history[1].wartet && history[1].content.includes("von selbst weiter") && !history[1].content.includes("fetch"), "Hinweis: " + history[1].content);
  ZIEL.lauf(); ok(!gesendet.length, "nicht sofort wieder");
  reif(); J.ok = false; ZIEL.lauf(); ok(!gesendet.length && ZIEL.get().n === 1, "Server weg: warten, zählt nicht");
  J.ok = true; abortCtl = {}; ZIEL.lauf(); ok(!gesendet.length, "Jarvis arbeitet gerade: warten"); abortCtl = null;
  const h = history; history = []; ZIEL.lauf(); ok(!gesendet.length && ZIEL.get(), "andere Unterhaltung: warten"); history = h;
  ZIEL.lauf(); ok(gesendet.length === 1 && gesendet[0][0] === "Lies das" && gesendet[0][1].wieder.files[0].id === 3 && !ZIEL.get() && history.length === 1, "holt nach, mit Datei, Hinweis weg");
  ZIEL.lauf(); ok(gesendet.length === 1, "nur einmal");
  let n = 0;
  ZIEL.jetzt = gesendet[0][1].wieder;
  for (; n < 20; n++) { ZIEL.spaeter("Lies das", F, "x"); if (!ZIEL.get()) break; ZIEL.jetzt = ZIEL.get(); }
  ok(n < 10 && history.filter(m => m.error).length === 1 && /Versuche neu/.test(history.at(-1).content), "nicht endlos, am Ende ehrlich: " + n);
  ZIEL.jetzt = null; ZIEL.spaeter("Frage A", null, "x"); ZIEL.erledigt("Frage A"); ok(!ZIEL.get() && !history.some(m => m.wartet), "selbst noch einmal gefragt: nichts doppelt");
  history = [{ role: "assistant", content: "Hallo", greet: true }, { role: "user", content: "Lies das", files: F }, { role: "assistant", content: "Fehler", error: true }, { role: "user", content: "Versuche neu" }];
  antwort = { neu: "Lies das", i: 0 }; const f = await ZIEL.folge("Versuche neu");
  ok(f && f.text === "Lies das" && f.files[0].id === 3 && geschickt.messages.length === 2 && geschickt.messages[1].error === true, "„Versuche neu“ mit den Dateien von vorhin");
  antwort = {}; ok(await ZIEL.folge("Versuche neu") === null, "Server sagt nein: normaler Satz");
  geschickt = null; await ZIEL.folge("Erkläre mir bitte ganz genau, wie Photosynthese in Pflanzen abläuft und warum sie wichtig ist"); ok(!geschickt, "lange Sätze fragen nicht nach");
  console.log(fehler.length ? "FEHLER:\n- " + fehler.join("\n- ") : "ALLES OK"); process.exit(fehler.length ? 1 : 0);
})();
