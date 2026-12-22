// Mikrofon-Aufnahme: endet von selbst, ohne leise/entfernte Sprache zu verwerfen (Echo Spot, 22.12.), und bleibt am Echo mit „Mikro aus“ zu.
// Aufruf: node tests/stille_test.js   (optional: Datei mit Messreihen [{n, ende, rms: [je 100 ms]}] zum Auswerten)
const fs = require("fs"), path = require("path");
const s = fs.readFileSync(path.join(__dirname, "..", "server", "hud", "index.html"), "utf8");
const teil = (a, b) => { const i = s.indexOf(a), j = s.indexOf(b, i); if (i < 0 || j < 0) throw new Error("Nicht gefunden: " + a); return s.slice(i, j + b.length); };
const fehler = [], ok = (c, m) => { if (!c) { fehler.push(m); console.log("FEHLER:", m); } };
let echo = false;
global.settings = { stille: 6, wakeSens: 1 };
global.document = { body: { classList: { contains: c => c === "echo" && echo } }, querySelectorAll: () => [], getElementById: () => null, addEventListener() {} };
global.setInterval = () => 0; global.saveSettings = () => {}; global.toast = () => {};
const { STILLE, MIC } = new Function(teil("const MIC = (() => {", "\n})();") + teil("const STILLE = {", "\n};") + "\nreturn { STILLE, MIC };")();

/* Spielt eine Messreihe ab wie watch(): wann und warum endet die Aufnahme? */
function lauf(rms, sens) {
  const w = [];
  for (let k = 1; k <= 600; k++) {
    w.push({ t: k * 100, dt: 100, rms: k <= rms.length ? rms[k - 1] : rms[k % 5] });
    const x = STILLE.werte(w, sens);
    if (x.voiced < 300 && k >= 60) return { ende: "leer", t: k * 100 };
    if (x.voiced >= 300 && x.ruhig >= 1500) return { ende: "fertig", t: k * 100 };
  }
  return { ende: "max", t: 60000 };
}
if (process.argv[2]) {
  const z = {};
  for (const e of [false, true]) { echo = e; for (const d of JSON.parse(fs.readFileSync(process.argv[2]))) {
    const r = lauf(d.rms, MIC.get("button").sens), k = (e ? "Echo " : "Handy/PC ") + d.n, u = r.ende === "leer" ? "verworfen" : r.t < d.ende ? "abgeschnitten" : r.ende === "max" ? "max" : "ok";
    (z[k] = z[k] || {})[u] = (z[k][u] || 0) + 1; } }
  console.log(z); process.exit(0);
}
const raum = (n, r) => Array.from({ length: n }, (_, i) => r * (1 + 0.15 * Math.sin(i * 1.7)));
const satz = (l, r) => Array.from({ length: 20 }, (_, i) => i % 5 === 4 ? r * 1.2 : l * (1 + 0.3 * Math.sin(i)));
const s1 = MIC.get("button").sens; echo = true; const sE = MIC.get("button").sens;
ok(s1 === 1, "Handy/PC: Empfindlichkeit unverändert"); ok(sE === 3 && MIC.get("wake").sens === 2, "Echo hört aus der Entfernung");
settings.mic = { button: { p: "eigen", sens: 1 } }; ok(MIC.get("button").sens === 1, "Eigene Einstellung gilt auch am Echo"); delete settings.mic;
const f = []; MIC.fd({ append: (k, v) => f.push(k + "=" + v) }, "button"); ok(f.includes("fern=1"), "Echo meldet fern=1");
echo = false; f.length = 0; MIC.fd({ append: (k, v) => f.push(k + "=" + v) }, "button"); ok(!f.includes("fern=1"), "Handy/PC meldet kein fern");

let r = lauf([...raum(8, .0012), ...satz(.007, .0012), ...raum(30, .0012)], sE);
ok(r.ende === "fertig" && r.t >= 2800, "Echo: leiser Satz aus dem Raum wird erkannt " + JSON.stringify(r));
r = lauf([...satz(.007, .0012), ...raum(30, .0012)], sE); ok(r.ende === "fertig" && r.t >= 2000, "Echo: sofort losgeredet " + JSON.stringify(r));
r = lauf(raum(80, .0012), sE); ok(r.ende === "leer" && r.t === 6000, "Echo: niemand spricht -> nach 6 s Schluss " + JSON.stringify(r));
r = lauf(raum(80, .012), sE); ok(r.ende === "leer", "Echo: lauter Lüfter allein ist keine Sprache " + JSON.stringify(r));
r = lauf([...raum(8, .008), ...satz(.06, .008), ...raum(30, .008)], s1); ok(r.ende === "fertig" && r.t < 5000, "Lauter Raum: Ende wird erkannt " + JSON.stringify(r));
r = lauf([.0012, .2, .15, .05, ...raum(80, .0012)], sE); ok(r.ende === "leer", "Eigener Signalton ist keine Sprache " + JSON.stringify(r));

/* „Mikro aus“ am Echo: nach einer Antwort öffnet sich das Mikrofon nicht von selbst */
(async () => {
  let auf = 0, aus = true;
  Object.defineProperty(global, "navigator", { value: { mediaDevices: { getUserMedia() {} } }, configurable: true });
  const wake = { on: false, start() { auf++; }, pause() {} };
  const B = new Function("wake", "ECHO", "dlog", "return { temp: false, " + teil("async tempMic() {", "\n  },") + " }")(wake, { mikroAus: () => aus }, () => {});
  await B.tempMic(); ok(auf === 0, "Mikro aus: bleibt zu"); aus = false; await B.tempMic(); ok(auf === 1, "Mikro an: Nachfragen gehen wie bisher");
  console.log(fehler.length ? fehler.length + " Fehler" : "OK"); process.exit(fehler.length ? 1 : 0);
})();
