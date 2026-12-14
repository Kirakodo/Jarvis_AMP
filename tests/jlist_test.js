// Listen (Modul JLIST): Aufzählungen im Fließtext werden echte Listen, Stichwort vor ":" hervorgehoben.
// Aufruf: node tests/jlist_test.js
const fs = require("fs"), path = require("path");
const s = fs.readFileSync(path.join(__dirname, "..", "server", "hud", "index.html"), "utf8");
eval(s.slice(s.indexOf("function escapeHtml"), s.indexOf("function msgEl")));
const fehler = [], ok = (c, m) => { if (!c) fehler.push(m); };
const r = listHtml("Regeln: 1) Nur eigene Dateien (§3 Abs. 1 Nr. 2 GeschGehG). 2) Statisch arbeiten: nie ausführen. 3) Ende.");
ok(r.startsWith('<p class="jl-lead">Regeln:</p><ol class="jl">'), "Einleitung + Liste: " + r);
ok((r.match(/<li>/g) || []).length === 3, "3 Punkte: " + r);
ok(r.includes('<b class="jl-k">Statisch arbeiten:</b>'), "Stichwort hervorgehoben: " + r);
ok(renderMarkdown("Ich habe 2) Sachen.") === "<p>Ich habe 2) Sachen.</p>", "einzelne Zahl bleibt Text");
ok(renderMarkdown("- a\n- b") === '<ul class="jl"><li>a</li><li>b</li></ul>', "Strichliste");
ok(renderMarkdown("1. x\n2. y").startsWith('<ol class="jl">'), "Nummernliste");
ok(/\.jl > li[^{]*\{[^}]*margin: 0 0 8px/.test(s), "Abstand je Punkt (CSS)");
if (fehler.length) { console.log("FEHLER:\n" + fehler.join("\n")); process.exit(1); }
console.log("Listen OK");
