// Echo Spot: Zifferblatt (SPOTFACE.html) und Tasten (kurz/lang/doppelt -> Aktion) ohne Browser prüfen.
// Aufruf: node tests/spot_face_test.js
const fs = require("fs"), path = require("path");
const s = fs.readFileSync(path.join(__dirname, "..", "server", "hud", "index.html"), "utf8");
const fehler = [], ok = (c, m) => { if (!c) fehler.push(m); };
// --- kleine Attrappen für Browser und HUD ---
function escapeHtml(x) { return x.replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c])); }
const vol = [], said = [], listened = [];
const el = () => ({ hidden: true, innerHTML: "", addEventListener() {}, classList: { contains: () => false } });
const faceEl = el();
global.window = { jarvisListen: () => listened.push(1) };
global.JarvisApp = window.JarvisApp = { api: () => 18, keys() {}, volume: d => vol.push(d) };
global.document = { body: { classList: { contains: c => c === "rund" }, append() {} }, querySelector: () => null, createElement: () => (faceEl.created = true, faceEl) };
global.$ = q => (q === "#spot-face" && faceEl.created ? faceEl : null);
faceEl.created = false;
global.localStorage = { getItem: () => null };
global.addEventListener = () => {};
global.onServerEvent = () => {};
global.send = t => said.push(t);
const cfg = { ansicht: { start: "zifferblatt", uhr: "digital", sekunden: false, datum: true, wetter: true, termine: true, termine_anzahl: 2, aufgaben: true,
  meldungen: true, kreis: true, ha: ["sensor.t"], farbe: "#ff0000", nacht: true, nacht_von: "22:00", nacht_bis: "07:00", zurueck_sek: 30 },
  tasten: { laut_kurz: "lauter", laut_lang: "sprechen", laut_doppelt: "ansicht", leise_kurz: "leiser", leise_lang: "stumm", leise_doppelt: "nichts",
    mute_kurz: "stumm", mute_lang: "befehl:Mach das Licht aus", mute_doppelt: "nichts" } };
const face = { wetter: { temp: 7, desc: "bewölkt", icon: "☁", min: 2, max: 8 }, termine: [{ title: "Zahnarzt", start: "2026-12-19T09:30:00+01:00" }, { title: "B" }, { title: "C" }],
  aufgaben: ["Müll raus"], ha: [{ name: "Wohnzimmer", wert: "21.5 °C" }] };
global.fetch = async u => ({ json: async () => (u.includes("ansicht") ? cfg : face) });
const a = s.indexOf("const SPOTFACE = (() => {"), b = s.indexOf("})();", a) + 5;
ok(a > 0, "Modul SPOTFACE gefunden");
global.setTimeout = global.setTimeout; // echte Zeitgeber
eval(s.slice(a, b).replace("const SPOTFACE", "global.SPOTFACE"));
const tag = new Date(2026, 11, 19, 14, 5, 9), nacht = new Date(2026, 11, 19, 23, 10);
const h = SPOTFACE.html(cfg.ansicht, face, tag, true);
ok(h.includes("14:05") && !h.includes(":09"), "Digitaluhr ohne Sekunden: " + h.slice(0, 200));
ok(h.includes("Samstag") && h.includes("Dezember"), "Datum deutsch");
ok(h.includes("7°") && h.includes("bewölkt") && h.includes("2–8°"), "Wetter");
ok(h.includes("Zahnarzt") && h.includes("B") && !h.includes(">C<") && !h.includes(" C</li>"), "Termine auf Anzahl 2 begrenzt");
ok(h.includes("Müll raus") && h.includes("21.5 °C") && h.includes("Wohnzimmer"), "Aufgaben + HA-Werte");
ok(h.includes("--sf-acc:#ff0000") && h.includes("sf-kreis") && !h.includes("sf-nacht"), "Farbe + Kreis, tagsüber kein Nachtmodus");
ok(SPOTFACE.html(cfg.ansicht, face, nacht, true).includes("sf-nacht"), "Nachtmodus 22–7 Uhr (über Mitternacht)");
ok(SPOTFACE.html({ ...cfg.ansicht, uhr: "analog", sekunden: true }, face, tag, true).includes("sf-analog") &&
   SPOTFACE.html({ ...cfg.ansicht, uhr: "analog", sekunden: true }, face, tag, true).includes("sf-s"), "Analoguhr mit Sekundenzeiger");
const leer = SPOTFACE.html({ uhr: "aus", termine: false }, face, tag, true);
ok(!leer.includes("sf-zeit") && !leer.includes("Zahnarzt") && !leer.includes("sf-kreis"), "ausgeschaltete Teile fehlen");
ok(SPOTFACE.html({ ...cfg.ansicht }, { ha: [{ name: "<b>x</b>", wert: "1" }] }, tag, true).includes("&lt;b&gt;x"), "HA-Namen werden escaped");
const sleep = ms => new Promise(r => setTimeout(r, ms));
(async () => {
  await SPOTFACE.init();
  ok(typeof window.jarvisKey === "function" && faceEl.hidden === false, "Spot erkannt: Zifferblatt an, Tasten-Hook da");
  const key = SPOTFACE.key;
  // kurz (mit doppelt belegt: wartet 350 ms)
  key("laut", true); key("laut", false); await sleep(450);
  ok(vol.join() === "1", "Lauter kurz = lauter: " + vol);
  // doppelt
  key("laut", true); key("laut", false); await sleep(80); key("laut", true); key("laut", false); await sleep(450);
  ok(vol.join() === "1", "Lauter doppelt löst kein lauter aus: " + vol);
  // lang
  key("laut", true); await sleep(700); key("laut", false); await sleep(50);
  ok(listened.length === 1, "Lauter lang = sprechen");
  // Leiser kurz: doppelt = nichts -> sofort
  key("leise", true); key("leise", false); await sleep(20);
  ok(vol.join() === "1,-1", "Leiser kurz sofort = leiser: " + vol);
  key("leise", true); await sleep(700); key("leise", false); await sleep(20);
  ok(vol.join() === "1,-1,0", "Leiser lang = Ton aus: " + vol);
  key("mute", true); await sleep(700); key("mute", false); await sleep(20);
  ok(said.includes("Mach das Licht aus"), "Mute lang = eigener Befehl: " + said);
  SPOTFACE.run("termine"); SPOTFACE.run("wetter");
  ok(said.some(t => /Kalender/.test(t)) && said.some(t => /Wetter/.test(t)), "Termine/Wetter fragen Jarvis");
  ok(window.jarvisAssistKey() === true && said.filter(t => t === "Mach das Licht aus").length === 2, "Assistent-Aufruf nimmt Mute lang");
  if (fehler.filter(Boolean).length) { console.log("FEHLER:\n" + fehler.filter(Boolean).join("\n")); process.exit(1); }
  console.log("Spot-Zifferblatt + Tasten OK");
  process.exit(0);
})();
