// Jarvis-Felder (Sven 20.12.): Häkchen/Regler/Farbe/Zeit/Auswahl im Jarvis-Look, Echo-Einstellungen übernehmen jede Änderung, kein Flackern.
// Aufruf: node tests/felder_test.js
const fs = require("fs"), path = require("path");
const s = fs.readFileSync(path.join(__dirname, "..", "server", "hud", "index.html"), "utf8");
const fehler = [], ok = (c, m) => { if (!c) fehler.push(m); };
// Look: jede Feldart hat eigene Regeln, Ausnahme data-native
for (const t of ["checkbox", "radio", "range", "color", "time"]) ok(new RegExp(`input\\[type=${t}\\][^{]*:not\\([^)]*\\[data-native\\]`).test(s), "Look für " + t);
ok(/select:not\(\[multiple\], \[size\], \[data-native\], \.cam-src\) \{[^}]*appearance: none/.test(s), "Auswahl mit eigenem Pfeil");
ok(/width: var\(--jf-cb, 18px\) !important/.test(s), "Häkchen fest groß (kein Zusammenschrumpfen bei width:auto)");
// Popups
ok(/const JFELD = \(\(\) => \{/.test(s) && /TYPEN = \["color", "time", "date"\]/.test(s), "Modul JFELD für Farbe/Zeit/Datum");
const a = s.indexOf("const hex2hsl"), b = s.indexOf("function farbe(box");
eval(s.slice(a, b).replace(/^\s*const /gm, "var "));
for (const c of ["#22d3ee", "#ff3b3b", "#000000", "#ffffff", "#a855f7"]) { const [h, sa, l] = hex2hsl(c), r = hsl2hex(h, sa, l);
  ok(parseInt(r.slice(1), 16) - parseInt(c.slice(1), 16) === 0 || [0, 2, 4].every(i => Math.abs(parseInt(r.slice(1 + i, 3 + i), 16) - parseInt(c.slice(1 + i, 3 + i), 16)) <= 3), `Farbe hin und zurück ${c} -> ${r}`); }
// Echo-Einstellungen: Änderungen sammeln statt verwerfen, Server dreht offene Werte nicht zurück, kein komplettes Neuzeichnen
const sp0 = s.indexOf("const SPOT = (() => {"), sp = s.slice(sp0, s.indexOf("return { open, mount, unmount", sp0));
ok(/Object\.assign\(o\.ansicht, body\.ansicht \|\| \{\}\)/.test(sp), "saveSoon sammelt alle Änderungen");
ok(!/clearTimeout\(S\.save\);\s*S\.save = setTimeout\(async \(\) => \{\s*const r = await post0\("\/j\/spot\/ansicht", body\)/.test(sp), "alte Variante (nur letzte Änderung) weg");
ok(/S\.cfg = mitOffenen\(\{ \.\.\.S\.cfg, \.\.\.ev\.data \}\)/.test(sp) && /formAbgleich\(\); redrawPrev\(\);/.test(sp), "Server-Meldung: offene Werte bleiben, nur abgleichen");
// mitOffenen verhält sich richtig
const m0 = sp.indexOf("function mitOffenen"), m1 = sp.indexOf("function saveSoon");
var S = { offen: { ansicht: { nacht_rand: true }, tasten: {} } };
eval(sp.slice(m0, m1));
const c = mitOffenen({ ansicht: { nacht_rand: false, nacht: true }, tasten: { a: "x" } });
ok(c.ansicht.nacht_rand === true && c.ansicht.nacht === true && c.tasten.a === "x", "mitOffenen legt offene Werte drüber");
// Dauerschleife der Fenster-Beobachter: Klassen nur setzen, wenn sie fehlen
ok(/if \(!el\.classList\.contains\("pg"\)\) el\.classList\.add\("pg"\)/.test(s) && /!el\.classList\.contains\("hub-win"\)\) el\.classList\.add\("hub-win"\)/.test(s), "keine Beobachter-Dauerschleife");
if (fehler.length) { console.log("FEHLER:\n" + fehler.join("\n")); process.exit(1); }
console.log("Felder OK");
