// Antworten schon beim Bilden vorlesen (Sven, 21.12.): Jarvis spricht den ersten Satz, während die folgenden noch kommen
// und der Sprachdienst sie schon baut. Prüft die Sprech-Warteschlange SPQ aus server/hud/index.html mit nachgebauter Stimme.
// Aufruf: node tests/vorlesen_test.js
const fs = require("fs"), path = require("path");
const s = fs.readFileSync(path.join(__dirname, "..", "server", "hud", "index.html"), "utf8");
const fehler = [], ok = (c, m) => { if (!c) fehler.push(m); };
const sleep = ms => new Promise(r => setTimeout(r, ms));

// --- Umgebung nachbauen ---
const log = [];   // Ereignisse mit Zeit: synth-start, synth-ende, play-start, play-ende
let t0 = Date.now(); const now = () => Date.now() - t0;
var settings = { engine: "piper", piperVoice: "pocket-juergen", voice: true, fx: { pitch: 1, tempo: 1, reverb: 0, expr: 0.7, pause: 0.3 } };
var voices = [], coreState = "", lastVoice = false, done = 0;
const out = { ctx: { createBufferSource() { const n = { connect() {}, start() { log.push(["play", n.buffer.text, now()]); setTimeout(() => { log.push(["play-ende", n.buffer.text, now()]); n.onended && n.onended(); }, 60); }, stop() {}, playbackRate: {} }; return n; } },
  nodes: { input: {} }, playing: false, token: 0, said: "", next: "" };
function ensureOut() {}
function setCore(st) { coreState = st; }
function speakDone() { out.playing = false; done++; }
let synthMs = 80;
function synth(text) { log.push(["synth", text, now()]); return new Promise(r => setTimeout(() => { log.push(["synth-ende", text, now()]); r({ text }); }, synthMs)); }
function stopSpeaking() { out.token++; out.playing = false; }
function isSpeaking() { return out.playing; }
var BARGE;
global.speechSynthesis = { speak() {}, cancel() {} };

const a = s.indexOf("const SPQ = {"), b = s.indexOf("/* ---- HUD/App per Sprache bedienen");
ok(a > 0 && b > a, "SPQ im HUD gefunden");
eval(s.slice(a, b).replace("const SPQ =", "global.SPQ =").replace(/\{ const _stop = stopSpeaking;[^\n]*\n/, "").replace(/\{ const _isSp = isSpeaking;[^\n]*\n/, ""));

(async () => {
  // 1. Gestreamte Antwort: erster Satz klingt, bevor der Rest da ist; der zweite wird gebaut, während der erste läuft
  SPQ.begin();
  SPQ.push("Gewiss, Sir. ");
  SPQ.push("Morgen wird es in Berlin sonnig ");
  await sleep(100);
  const p1 = log.find(e => e[0] === "play");
  ok(p1 && p1[1] === "Gewiss, Sir.", "erster Satz läuft schon, während der Text noch kommt: " + JSON.stringify(log));
  SPQ.push("mit bis zu zwölf Grad. Am Abend zieht Regen auf. ");
  SPQ.push("Nimm besser einen Schirm mit.");
  await sleep(5);
  const s2 = log.filter(e => e[0] === "synth").map(e => e[1]);
  ok(s2.includes("Morgen wird es in Berlin sonnig mit bis zu zwölf Grad.") && s2.includes("Am Abend zieht Regen auf."),
    "langsame Stimme (Pocket): Satz für Satz, beide schon in Arbeit: " + JSON.stringify(s2));
  SPQ.end();
  for (let i = 0; i < 60 && !done; i++) await sleep(20);
  ok(done === 1, "fertig gemeldet: " + done);
  const plays = log.filter(e => e[0] === "play").map(e => e[1]);
  ok(plays.join(" | ") === "Gewiss, Sir. | Morgen wird es in Berlin sonnig mit bis zu zwölf Grad. | Am Abend zieht Regen auf. | Nimm besser einen Schirm mit.",
    "Reihenfolge stimmt: " + plays.join(" | "));
  // Vorbauen: jedes Stück (ab dem zweiten) wurde angefordert, bevor das vorige zu Ende gesprochen war
  for (let i = 1; i < plays.length; i++) {
    const st = log.find(e => e[0] === "synth" && e[1] === plays[i])[2], prevEnd = log.find(e => e[0] === "play-ende" && e[1] === plays[i - 1])[2];
    ok(st <= prevEnd, `„${plays[i]}“ schon gebaut, während das vorige lief (${st} <= ${prevEnd})`);
  }
  ok(log.filter(e => e[0] === "synth").length === 4, "kein Stück doppelt gebaut: " + log.filter(e => e[0] === "synth").length);

  // 2. Piper (schnell): längere Stücke für natürliche Betonung, erster Satz trotzdem kurz
  log.length = 0; done = 0; settings.piperVoice = "de_DE-thorsten-high";
  SPQ.begin(); SPQ.push("Sehr gern. Das ist ein Satz. Und noch einer hier. Und ein dritter. "); SPQ.end();
  for (let i = 0; i < 60 && !done; i++) await sleep(20);
  const pp = log.filter(e => e[0] === "play").map(e => e[1]);
  ok(pp[0] === "Sehr gern. Das ist ein Satz." && pp.length === 2, "Piper: erster Satz kurz, Rest zusammen: " + JSON.stringify(pp));

  // 3. Sehr langer erster Satz ohne Punkt: schon am Komma anfangen
  log.length = 0; done = 0; settings.piperVoice = "pocket-juergen";
  SPQ.begin(); SPQ.push("Ich habe mir die Wettervorhersage für die nächsten Tage in deiner Gegend angesehen, und es sieht nach einem eher wechselhaften ");
  await sleep(5);
  const k = log.find(e => e[0] === "synth");
  ok(k && k[1].endsWith("angesehen,"), "langer erster Satz: Start am Komma: " + (k && k[1]));
  SPQ.push("Wochenende aus."); SPQ.end();
  for (let i = 0; i < 60 && !done; i++) await sleep(20);
  ok(done === 1, "langer Satz fertig");

  // 4. Stopp mitten drin: nichts mehr sprechen, nicht fertig melden
  log.length = 0; done = 0;
  SPQ.begin(); SPQ.push("Eins ist hier. Zwei ist da. Drei ist dort. "); await sleep(30);
  stopSpeaking(); SPQ.abort(); await sleep(400);
  ok(log.filter(e => e[0] === "play").length <= 1 && done === 0, "nach Stopp still: " + JSON.stringify(log.filter(e => e[0] === "play")));

  // 5. Code im Text des HUD: speak() geht über die Warteschlange, bei "replace" ohne say nicht neu anfangen
  ok(/if \(typeof SPQ !== "undefined"\) \{ SPQ\.begin\(\); SPQ\.push\(text\); SPQ\.end\(\); return; \}/.test(s), "speak() nutzt die Warteschlange");
  ok(s.includes("const keep = !!raw.trim() && !(fin.replace && fin.say);"), "gestreamte Antwort beginnt bei replace nicht von vorn");
  ok(/SPQ\.begin\(\); ctl\.spq = true;/.test(s), "lokales Modell (Ersatz) spricht auch schon beim Schreiben");

  if (fehler.length) { console.error("FEHLER:\n- " + fehler.join("\n- ")); process.exit(1); }
  console.log("Vorlesen beim Bilden: alles ok");
})();
