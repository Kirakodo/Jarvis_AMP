// Simulationen zeigen, was entsteht: Formen statt Kästen (Haus mit Dach, Baumhaus, Turm, Wandbild, Mandala, Feuer …), Baustelle wächst in der fertigen Form.
// Aufruf: node tests/simform_test.js
const fs = require("fs"), path = require("path");
const s = fs.readFileSync(path.join(__dirname, "..", "server", "hud", "index.html"), "utf8");
const hex = (c, a) => c + a, performance = { now: () => 0 };
eval(s.slice(s.indexOf("/* SIMFORM */"), s.indexOf("/* /SIMFORM */")));
const fehler = [], ok = (c, m) => { if (!c) fehler.push(m); };
const D = (n, ex) => ({ id: "x_" + n.toLowerCase(), n, x: 4, y: 4, b: 3, t: 3, z: 0, hoehe: 2.4, farbe: "#ffb74d", ...ex });
const art = p => p.roof ? "dach" : p.cone ? "kegel" : p.cyl ? "säule" : p.sph ? "kugel" : p.deko ? "deko:" + p.deko : "kasten";
const arten = n => parts3d(D(n)).map(art);
ok(arten("Gartenhaus").includes("dach") && arten("Gartenhaus").includes("kasten"), "Haus hat Wände und Dach");
ok(["dach", "säule", "kugel"].every(a => arten("Baumhaus").includes(a)), "Baumhaus: Stamm, Krone, Haus mit Dach");
ok(arten("Turm").includes("säule") && arten("Turm").includes("kegel"), "Turm rund mit Spitze");
ok(arten("Abstraktes Wandgemälde").includes("deko:bild"), "Wandgemälde ist ein Bild");
ok(arten("Steinmandala").includes("deko:mandala"), "Mandala liegt als Muster am Boden");
ok(arten("Lagerfeuer").includes("deko:feuer"), "Lagerfeuer brennt");
ok(arten("Bodenskizze").includes("deko:skizze"), "Skizze am Boden");
ok(arten("Kartenhaus").every(a => a === "dach"), "Kartenhaus aus Karten-Dreiecken");
ok(arten("Brunnen").includes("deko:wasser"), "Brunnen mit Wasser");
ok(arten("Apfelbaum").includes("kugel") && arten("Apfelbaum").includes("säule"), "Baum mit Stamm und Krone");
ok(arten("Kiste").length === 2, "Kiste mit Deckel");
for (const n of ["Papierschnipsel", "Krümel", "Leere Tasse", "Bauschutt", "Spielzeug", "Erde verstreut"]) {
  const M = parts3d(D(n, { muell: true, b: 1, t: 1 }));
  ok(M.length >= 1 && M.every(p => (p.z || 0) + (p.h || p.r || 0) <= .5 && (p.x || 0) >= 4 && (p.x || 0) <= 5.1), "Unordnung bleibt klein und in ihrem Feld: " + n);
}
const bau = parts3d(D("Baumhaus", { _bau: 40 }));
ok(bau.some(p => p.geist && p.roof) && bau.some(p => p.geruest), "Baustelle zeigt die fertige Form als Umriss und ein Gerüst");
ok(!bau.some(p => !p.geist && p.roof), "Dach kommt erst, wenn die Wände stehen");
ok(bau.filter(p => !p.geist && !p.geruest).every(p => p.sph || p.deko || p.z + (p.h || 0) <= 2.4 * .4 + .05), "Gebautes reicht nur bis zum Fortschritt");
const F = polyFaces({ roof: 1, x: 0, y: 0, z: 0, b: 2, t: 1, h: 1 });
ok(F.length === 5 && F.every(f => f.length >= 3), "Dach: 5 Flächen");
ok(polyFaces({ cyl: 1, x: 0, y: 0, z: 0, r: 1, h: 2 }).length === 14 && polyFaces({ cone: 1, x: 0, y: 0, z: 0, r: 1, h: 2 }).length === 13, "Säule/Kegel aus Flächen");
// Runde 3 (Gott-Modus): kaum noch reine Kästen, Feuer sichtbar
const art2 = p => p.pyr ? "pyr" : art(p);
ok(arten("Runde Steinhaus").includes("säule") && arten("Runde Steinhaus").includes("kegel"), "Rundes Haus: Säule + Kegeldach");
ok(parts3d(D("Abstraktes Parts-Arrangement")).length >= 4 && new Set(parts3d(D("Abstraktes Parts-Arrangement")).map(art2)).size >= 2, "Abstraktes: viele verschiedene Teile");
ok(parts3d(D("Stück")).length >= 3, "Stück/Haufen: mehrere kleine Teile");
const namen = ["Windmühle", "Pyramide", "Kristall", "Pilz", "Kaktus", "Iglu", "Kirche", "Schneemann", "Fahrrad", "Auto", "Ruderboot", "Klavier", "Gitarre", "Vase", "Kuchen",
  "Thron", "Brunnen", "Zielscheibe", "Vogelscheuche", "Uhr", "Quatschwort", "Blubberding", "Zwirbelgerät"];
for (const n of namen) { const P = parts3d(D(n)); ok(P.some(p => art2(p) !== "kasten") || P.length >= 3, n + ": echte Form statt einem Kasten (" + P.map(art2).join(",") + ")"); }
ok(polyFaces({ pyr: 1, x: 0, y: 0, z: 0, b: 2, t: 2, h: 2 }).length === 5, "Pyramide: 5 Flächen");
const brennt = parts3d(D("Holzhaus", { brennt: true })), kohle = parts3d(D("Holzhaus", { verbrannt: true }));
ok(brennt.some(p => p.deko === "feuer" || p.feuer) && brennt.some(p => p.deko === "rauch" || p.rauch), "Brennendes Ding: Flammen + Rauch");
ok(kohle.some(p => p.deko === "rauch" || p.rauch) && !kohle.some(p => p.deko === "feuer" || p.feuer), "Verkohlt: nur Rauch, keine Flammen");
if (fehler.length) { console.log("FEHLER:\n" + fehler.join("\n")); process.exit(1); }
console.log("Simulations-Formen OK");
