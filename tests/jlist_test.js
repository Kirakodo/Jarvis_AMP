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
// Verläufe mit " · " (Telefon "Zuletzt: …", Status-Felder) werden je Eintrag eine Zeile
const v = listHtml("Das Telefon ist an. Brücke: x.twil.io. Zuletzt: 15.12., 13:54 ⟶ (Gespräch beendet, 20 s) (erreicht) · 15.12., 13:54 ⟶ Sie wollten, dass ich Sie anrufe. (abgenommen) · 15.12., 13:49 ⟶ (nicht erreicht)");
ok(v.startsWith('<p class="jl-lead">Das Telefon ist an. Brücke: x.twil.io. Zuletzt:</p><ul class="jl">'), "Verlauf: Einleitung bis Zuletzt: " + v);
ok((v.match(/<li>/g) || []).length === 3 && v.includes("<li>15.12., 13:54 ⟶ (Gespräch beendet"), "Verlauf: 3 Einträge, Uhrzeit bleibt ganz: " + v);
ok((listHtml("Kanäle: 1: Foo · 2: Bar · 3: Baz").match(/<li>/g) || []).length === 3 && listHtml("Kanäle: 1: Foo · 2: Bar · 3: Baz").includes('jl-lead">Kanäle:'), "Einleitung vor nummerierten Einträgen");
ok(renderMarkdown("Akku 80 % · WLAN") === "<p>Akku 80 % · WLAN</p>", "2 Teile mit · bleiben eine Zeile");
const z = listHtml("Zuletzt: vor 2 min web_suche (ok); vor 5 min ha_set (ok); vor 9 min mail (ok).");
ok(z.startsWith('<p class="jl-lead">Zuletzt:</p><ul class="jl">') && (z.match(/<li>/g) || []).length === 3, "Zuletzt: a; b; c -> Liste: " + z);
ok(renderMarkdown("Ich gehe; du bleibst; wir sehen.") === "<p>Ich gehe; du bleibst; wir sehen.</p>", "Semikolon ohne Verlauf-Wort bleibt Text");
const m = listHtml("Status ok.\n\nLetzte Anrufe:\n- **15.12. 13:54** ⟶ Test\n- **15.12. 13:49** ⟶ Test 2");
ok(m.includes('<p class="jl-lead">Letzte Anrufe:</p><ul class="jl"><li><b>15.12. 13:54</b>'), "Telefon-Liste mit Zeit fett: " + m);
ok(/function jlAuto/.test(s) && /\.hint, \.st, \.jl-auto/.test(s), "Auto-Liste für Hinweis-/Status-Felder");
ok(/jlOut\(o,\(d\.antwort/.test(s), "Telefon-Stand nutzt Liste");
// Einfrieren (30.12.2026): ein langer Status mit " · ", der keine Liste wird, darf nicht endlos neu gesetzt werden
{ let n = 0; const el = { childElementCount: 0, _t: "x", get textContent() { return this._t; }, set textContent(v) { n++; this._t = v; }, classList: { add() {}, remove() {} } };
  const t = "1 Bereich geht nicht, 2 mit gleichem Schlüssel · geprüft vor 3 Min.";
  jlOut(el, t); jlOut(el, t); jlOut(el, t);
  ok(n === 1, "gleicher Text wird nur einmal gesetzt: " + n);
  ok(/class="st jl-nie" id="zp-st"/.test(s), "Status der Zugangsdaten wird nie zur Liste"); }
if (fehler.length) { console.log("FEHLER:\n" + fehler.join("\n")); process.exit(1); }
console.log("Listen OK");
