// Puppenhaus-Ansicht der Simulationen: Größe/Ausbau/Licht zu jeder Sim-Minute (simWeltAt), Möbel, Pappmodelle, Figur-Haltungen und Pfleger (Modul PUPPE)
// ergeben gültige Formen, das Antippen trifft die richtige Stelle im Zimmer.
// Aufruf: node tests/simhaus_test.js
const fs = require("fs"), path = require("path");
const s = fs.readFileSync(path.join(__dirname, "..", "server", "hud", "index.html"), "utf8");
const cut = (a, b) => { const i = s.indexOf(a), j = s.indexOf(b, i); if (i < 0 || j < 0) { console.log("FEHLT: " + a); process.exit(1); } return s.slice(i, j); };
eval(cut("/* SIMWELT", "/* /SIMWELT */") + "\n;globalThis.simWeltAt = simWeltAt;");
const PUPPE = eval(cut("/* PUPPE:", "/* /PUPPE */") + "\n;PUPPE");
const fehler = [], ok = (c, m) => { if (!c) fehler.push(m); };

const W = { w: 20, h: 10, haus: true, stufe: "zimmer", licht: "nacht", dinge: [], haus0: { w: 14, stufe: "karton", licht: "auto" }, haus_hist: [[60, { stufe: "zimmer" }], [300, { w: 20 }], [900, { licht: "nacht" }]] };
const at = T => { const { w, stufe, licht } = simWeltAt(W, T); return [w, stufe, licht].join(); };
ok(at(10) === "14,karton,auto", "Anfang: Karton, klein"); ok(at(60) === "14,zimmer,auto", "Zimmer gebaut"); ok(at(400) === "20,zimmer,auto", "Raum vergrößert"); ok(at(1000) === "20,zimmer,nacht", "Licht aus");
ok(PUPPE.lichtVon({ licht: "auto" }, 0) === "tag" && PUPPE.lichtVon({ licht: "auto" }, 12 * 60) === "abend" && PUPPE.lichtVon({ licht: "auto" }, 15 * 60) === "nacht" && PUPPE.lichtVon({ licht: "tag" }, 15 * 60) === "tag", "Tageszeit aus Uhr oder Schalter");

const C = { W: { w: 14, h: 10, dinge: [] }, cam: [7, 30, 15] };
const maße = M => { const g = [9e9, 9e9, 9e9, -9e9, -9e9, -9e9]; for (let i = 0; i < M.o.length; i += 10) for (let k = 0; k < 3; k++) { g[k] = Math.min(g[k], M.o[i + k]); g[k + 3] = Math.max(g[k + 3], M.o[i + k]); } return g; };
const gut = M => M.o.length > 0 && M.o.length % 30 === 0 && M.o.every(v => Number.isFinite(v));
const MOEBEL = ["Bett", "Tisch", "Stuhl", "Sofa", "Sessel", "Vorratsregal", "Bücherregal", "Regal", "Kommode", "Knopfpult", "Fernseher", "Lampe", "Teppich", "Uhr", "Bild", "Fenster", "Eimer", "Bad", "Tor", "Ball", "Zimmerpflanze", "Gitarre", "Radio",
  "Staffelei", "Tasse", "Decke", "Schale", "Trampolin", "Tablett", "Krümelhaufen", "Pfosten mit Tuch", "Pappfigur", "Zwei Teller", "Etwas Unbekanntes",
  "Kühlschrank", "Herd", "Kamin", "Ofen", "Klavier", "Schlagzeug", "Schaukel", "Rutsche", "Zelt", "Spiegel", "Nachtlicht", "Kerze", "Teleskop", "Globus", "Aquarium", "Kuscheltier", "Blumenkasten", "Werkbank", "Computer", "Waschbecken",
  "Kleines Puppenhaus", "Geschenk", "Brief für dich", "Pfütze", "Tannenbaum", "Kürbis", "Osternest", "Geburtstagstorte"];
for (const n of MOEBEL) {
  const d = { id: n.toLowerCase(), n, x: 3, y: 2, z: 0, b: 2, t: 2, hoehe: 1.2, farbe: "#c0706a", teile: ["Apfel", "Suppe"], tv: n === "Fernseher" ? { an: true, kanal: 2 } : undefined };
  const M = PUPPE.Mesh(); PUPPE.moebel(M, d, C); ok(gut(M), "Form ungültig: " + n);
  const g = maße(M); ok(g[0] > 2 && g[3] < 6 && g[1] > 1 && g[4] < 5.2 && g[2] > -.2, `Form neben ihrem Platz: ${n} ${g.map(v => v.toFixed(1))}`);
  const P = PUPPE.Mesh(); PUPPE.ding(P, { id: "modell_1", n: "Pappmodell", modell: n, x: 5, y: 5, b: 1, t: 1, hoehe: .8 }, C); ok(gut(P), "Pappmodell ungültig: " + n);
  const h = maße(P); ok(h[3] - h[0] < 1.5 && h[4] - h[1] < 1.5 && h[5] < 1.6, `Pappmodell zu groß: ${n} ${h.map(v => v.toFixed(1))}`);
}
for (const p of new Set([...Object.values(PUPPE.POSE_AKT), "gehen", "stehen", "bauch", "traurig", "winken", "getragen", "baden", "kauern", "kochen"])) for (let t = 0; t < 4; t += .37) {
  const M = PUPPE.Mesh(); PUPPE.figur(M, { pose: p, seed: 2, hemd: "#f0c23c", haut: "#f0c39c", haar: "#5b3a24", essen: "Käse", jubel: t > 2 }, t); if (!gut(M)) { ok(false, "Haltung ungültig: " + p); break; }
}
for (const m of ["pfleger", "tier", "gast", "sonne", "haus", "essen", "traum"]) for (const stufe of [1, 5]) { const M = PUPPE.Mesh(); PUPPE.moebel(M, { id: "z" + m, n: "Zeichnung: x", motiv: m, stufe, x: 3, y: 0, z: 1.5, b: 1, t: 1, hoehe: .9 }, C); const g = maße(M); ok(gut(M) && g[1] > .035 && g[4] < .3, `Zeichnung verschwindet in der Wand: ${m} ${g.map(v => v.toFixed(2))}`); }
for (const n of ["Tomate", "Sonnenblume", "Tulpe", "Erdbeere"]) for (const stufe of [-1, 0, 2, 4]) { const M = PUPPE.Mesh(); PUPPE.moebel(M, { id: "p", n, stufe, frucht: 3, pflanze: { art: /blume|Tulpe/.test(n) ? "blume" : "gemuese", ff: "#e23b4e" }, x: 3, y: 3, b: 1, t: 1, hoehe: .7 }, C); ok(gut(M), "Pflanze ungültig: " + n + stufe); }
for (const k of ["hamster", "katze", "hund", "vogel", "hase", "schildkroete", "unbekannt"]) for (const [g, s] of [[0, 0], [1, 0], [0, 1]]) { const M = PUPPE.Mesh(); PUPPE.haustier(M, k, 1.3, g, s); const q = maße(M); ok(gut(M) && q[2] > -.12 && q[5] < 1.2, `Haustier ungültig: ${k} ${q.map(v => v.toFixed(2))}`); }
for (const [ort, k] of [["kopf", "muetze"], ["kopf", "strohhut"], ["kopf", "krone"], ["kopf", "zipfel"], ["kopf", "party"], ["kopf", "schleife"], ["gesicht", "brille"], ["hals", "schal"], ["ruecken", "umhang"]]) { const F = { pose: "stehen", seed: 2, hemd: "#f0c23c", haut: "#f0c39c", haar: "#5b3a24" }, A = PUPPE.Mesh(), B = PUPPE.Mesh(); PUPPE.figur(A, F, 1); PUPPE.figur(B, { ...F, kleid: { [ort]: k } }, 1); ok(gut(B) && B.o.length > A.o.length, "Kleidung unsichtbar: " + k); }
for (const w of ["sonne", "wolken", "regen", "gewitter", "schnee", "wind", "regenbogen"]) for (const nacht of [false, true]) { const M = PUPPE.Mesh(); PUPPE.himmel(M, { x: 3, y: 0, z: 1.6, b: 2, t: 1, hoehe: 1.3 }, 7.2, w, nacht, .4); const g = maße(M); ok(gut(M) && g[0] >= 3 && g[3] <= 5 && g[2] >= 1.6 && g[5] <= 2.95, `Wetter ragt aus dem Fenster: ${w} ${g.map(v => v.toFixed(2))}`); }
for (const fest of Object.keys(PUPPE.FEST)) { const M = PUPPE.Mesh(), N = PUPPE.Mesh(), Z = { ...C.W, stufe: "zimmer", haus: true, boden: "#e8dcc0", wand: "#8aabb5" }; PUPPE.haus(N, Z, C); PUPPE.haus(M, { ...Z, fest }, C); ok(gut(M) && M.o.length > N.o.length, "Fest ohne Schmuck: " + fest); }
ok(PUPPE.lichtVon({ licht: "tag", strom: false }, 13 * 60) === "aus" && PUPPE.lichtVon({ licht: "auto", strom: false }, 120) !== "aus", "Stromausfall: nachts dunkel, am Tag noch Licht von draußen");
{ const w2 = { ...W, haus0: { ...W.haus0, wetter: "sonne", fest: null }, haus_hist: [[100, { wetter: "schnee" }], [200, { fest: "ostern" }]] }; delete w2._at; ok(simWeltAt(w2, 50).wetter === "sonne" && simWeltAt(w2, 150).wetter === "schnee" && !simWeltAt(w2, 150).fest && simWeltAt(w2, 250).fest === "ostern", "Zeitraffer: Wetter und Fest zur richtigen Zeit"); }
for (const form of ["daumen", "finger", "faust"]) { const M = PUPPE.Mesh(); PUPPE.pfleger(M, "wesen", C.W, { blick: [7, 5], hand: { s: 1, p: [9, 4, 1.7], greif: .5, form } }, 1); ok(gut(M), "Handform ungültig: " + form); }
for (const x of [{ augen: 1 }, { beide: [6, 5] }, { hand: { s: 1, p: [7, 5, 1.5], greif: .1, kipp: 1.3 } }]) { const M = PUPPE.Mesh(); PUPPE.pfleger(M, "wesen", C.W, { blick: [7, 5], hand: null, ...x }, 1); ok(gut(M), "Hände ungültig: " + JSON.stringify(x)); }
for (const k of Object.keys(PUPPE.HALT)) { const M = PUPPE.Mesh(); PUPPE.HALT[k](M, [5, 5, 3], 1); ok(gut(M), "Hand hält nichts: " + k); }
for (const a of ["wesen", "jarvis", "haende"]) { const M = PUPPE.Mesh(); PUPPE.pfleger(M, a, C.W, { blick: [7, 5], hand: { s: 1, p: [9, 4, 1.7], greif: .5 } }, 1); ok(gut(M), "Pfleger ungültig: " + a); }
{ const M = PUPPE.Mesh(); PUPPE.pfleger(M, "aus", C.W, { blick: [7, 5] }, 1); ok(M.o.length === 0, "„Niemand“ zeigt trotzdem jemanden"); }
for (const st of ["karton", "zimmer"]) { const M = PUPPE.Mesh(); PUPPE.haus(M, { ...C.W, stufe: st, haus: true, boden: "#e8dcc0", wand: "#8aabb5" }, C); ok(gut(M), "Haus ungültig: " + st); }

/* Kamera: ganzes Haus im Bild (Handy hoch, PC quer, mit offenem Seitenfeld), links bleibt links, Antippen trifft den Boden genau */
for (const [cw, ch, o] of [[390, 560, {}], [1200, 600, {}], [1200, 600, { rechts: 370 }], [300, 160, { pfleger: "aus" }], [900, 500, { rotH: .8, kippH: .9 }], [900, 500, { zoomH: 3, zielH: [3, 4, 1.2] }]]) {
  const K = PUPPE.kamera({ w: 14, h: 10, stufe: "zimmer" }, o, cw, ch), was = JSON.stringify([cw, ch, o]);
  if (!o.zoomH) for (const p of [[0, 0, 0], [14, 0, 0], [0, 10, 0], [14, 10, 0], [0, 0, 4], [14, 0, 4]]) { const q = K.pj(...p); ok(q[0] > -1 && q[0] < cw - (o.rechts || 0) * .9 + 1 && q[1] > -1 && q[1] < ch + 1, `Ecke außerhalb ${was} ${p} -> ${q.map(Math.round)}`); }
  if (!o.rotH) ok(K.pj(2, 5)[0] < K.pj(12, 5)[0] && K.pj(5, 2)[1] < K.pj(5, 8)[1], "Bild gespiegelt " + was);
  for (const p of [[3, 4], [7, 5], [11, 8]]) { const q = K.pj(p[0], p[1], 0), r = K.s2w(q[0], q[1]); ok(Math.hypot(r[0] - p[0], r[1] - p[1]) < .02, `Antippen trifft daneben ${was} ${p} -> ${r}`); }
}
if (fehler.length) { console.log("FEHLER:\n" + fehler.join("\n")); process.exit(1); }
console.log("Puppenhaus-Ansicht OK");
