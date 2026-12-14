// Simulations-Welt zu jeder Sim-Minute (Funktion simWeltAt): Baustelle wächst, Pflanzen wachsen, Umstellen/Anmalen, Abbauen – live und im Zeitraffer gleich.
// Aufruf: node tests/simwelt_test.js
const fs = require("fs"), path = require("path");
const s = fs.readFileSync(path.join(__dirname, "..", "server", "hud", "index.html"), "utf8");
eval(s.slice(s.indexOf("/* SIMWELT"), s.indexOf("/* /SIMWELT */")));
const fehler = [], ok = (c, m) => { if (!c) fehler.push(m); };
const W = { w: 20, h: 14, dinge: [
  { id: "bett", n: "Bett", x: 1, y: 1, farbe: "#111111", orig: { x: 1, farbe: "#111111" }, hist: [[50, { x: 8 }], [90, { farbe: "#1e88e5" }]] },
  { id: "bau_haus", n: "Haus", neu_t: 10, bau: { p: 60, seg: [[12, 72, 0, 40], [100, 130, 40, 60]] } },
  { id: "pfl", n: "Tomate", neu_t: 20, stufe: 3, hoehe: .9, orig: { stufe: 0, hoehe: .05 }, hist: [[80, { stufe: 1, hoehe: .2 }], [200, { stufe: 3, hoehe: .9 }]], pflanze: {} },
], entfernt: [{ id: "werk", n: "Vogelhaus", neu_t: 30, weg_t: 60 }] };
const at = T => simWeltAt(W, T), get = (T, id) => at(T).dinge.find(d => d.id === id);
ok(!get(5, "bau_haus") && get(12, "bau_haus"), "Baustelle erscheint erst ab ihrer Entstehung");
ok(Math.abs(get(42, "bau_haus")._bau - 20) < 1e-6 && get(42, "bau_haus")._baut, "Baustelle wächst während des Bauens (halb = 20 %)");
ok(get(80, "bau_haus")._bau === 40 && !get(80, "bau_haus")._baut, "Pause: Fortschritt bleibt stehen");
ok(get(130, "bau_haus")._bau === 60, "Zweiter Bauabschnitt");
ok(get(40, "bett").x === 1 && get(60, "bett").x === 8, "Umstellen zur richtigen Zeit");
ok(get(60, "bett").farbe === "#111111" && get(95, "bett").farbe === "#1e88e5", "Anmalen zur richtigen Zeit");
ok(get(25, "pfl").stufe === 0 && get(100, "pfl").stufe === 1 && get(300, "pfl").hoehe === .9, "Pflanze wächst über die Zeit");
ok(!get(25, "werk") && get(40, "werk") && !get(61, "werk"), "Gebasteltes: erst neu, dann abgebaut");
ok(W.dinge[0].x === 1 && W.dinge[0].farbe === "#111111", "Ausgangsdaten bleiben unverändert");
if (fehler.length) { console.log("FEHLER:\n" + fehler.join("\n")); process.exit(1); }
console.log("Simulations-Welt OK");
