// Kein Wackel-Scrollen am Handy (Sven 21.12.: „scrollt nach oben, unten, links, rechts – für immer beheben“).
// Aufruf: node tests/noscroll_test.js
const fs = require("fs"), path = require("path");
const s = fs.readFileSync(path.join(__dirname, "..", "server", "hud", "index.html"), "utf8");
const java = fs.readFileSync(path.join(__dirname, "..", "android", "app", "src", "main", "java", "de", "devsven", "jarvis", "MainActivity.java"), "utf8");
const fehler = [], ok = (c, m) => { if (!c) fehler.push(m); };
const ende = s.lastIndexOf("</body>"), st = s.indexOf('<style id="tk-noscroll">'), sc = s.indexOf('<script id="noscroll">');
ok(st > 0 && sc > st && sc < ende, "Modul NOSCROLL (Stil + Skript) am Ende vor dem letzten </body>");
ok(/html:has\(> body\.mobile\), body\.mobile \{ overflow: hidden !important; overscroll-behavior: none !important; \}/.test(s), "Seite selbst scrollt/federt am Handy nie");
ok(!/body\.mobile \* \{ overscroll-behavior: none/.test(s), "innere Bereiche reichen Wischen weiter (sonst scrollt ein Fenster mit Tabelle/Leiste nicht, Sven 22.12.)");
ok(/body\.mobile :is\(\.drawer-body, \.dlg-body, \.lab-body, \.sw-body, \.col\) \{ overflow-x: hidden !important; \}/.test(s), "Fenster/Gruppen/Einstellungen nicht seitwärts");
ok(java.includes("web.setOverScrollMode(View.OVER_SCROLL_NEVER)"), "App: WebView ohne Überscroll-Dehnen");
ok(java.includes("s.setSupportZoom(false)"), "App: WebView zoomt nicht");
ok(/<meta name="viewport" content="[^"]*maximum-scale=1, user-scalable=no/.test(s), "Seite nicht zoombar");
ok(/body\.mobile :is\(\.core-wrap, \[data-panel="core"\]\) \{ overflow-x: clip; \}/.test(s), "3D-Kreis ragt nicht über den Rand");
ok(/body\.mobile\.qc-zu \.qc-float \{ display: none !important; \}/.test(s) && /function qcPruefen\(\)/.test(s) && /closest\('#grid \[data-panel="core"\]'\)/.test(s), "Schnellknöpfe nur über der Hauptansicht, nie über Fenstern");
ok(/document\.addEventListener\("touchmove", e => \{[\s\S]{0,200}e\.touches\.length > 1\) \{ e\.preventDefault\(\)/.test(s) && /\}, \{ passive: false \}\);\r?\n  window\.NOSCROLL/.test(s), "Wischen ohne Scroll-Ziel wird nicht an Android weitergegeben, kein Zwei-Finger-Zoom");
// Logik: kleine Überstände sperren, große freigeben, Leisten (≤ 96 px) seitwärts nicht anfassen
const js = s.slice(sc, s.indexOf("</script>", sc));
const p0 = js.indexOf("const KLEIN_Y"), p1 = js.indexOf("function ab(e)");
const el = (o) => { const cl = new Set(o.cl || []); return { ...o, scrollTop: 5, scrollLeft: 5, classList: { contains: c => cl.has(c), toggle: (c, on) => on ? cl.add(c) : cl.delete(c) }, has: c => cl.has(c) }; };
var getComputedStyle = e => e.cs;
eval(js.slice(p0, p1).replace(/^\s*const /gm, "var "));
let e = el({ cs: { overflowY: "auto", overflowX: "auto" }, scrollHeight: 520, clientHeight: 500, scrollWidth: 330, clientWidth: 300 });
pruefe(e); ok(e.has("tk-nsy") && e.scrollTop === 0, "20 px zu hoch -> senkrecht gesperrt"); ok(e.has("tk-nsx") && e.scrollLeft === 0, "30 px zu breit -> seitwärts gesperrt");
e.scrollHeight = 2000; pruefe(e); ok(!e.has("tk-nsy"), "Inhalt gewachsen -> wieder scrollbar");
e = el({ cs: { overflowY: "hidden", overflowX: "auto" }, scrollHeight: 40, clientHeight: 40, scrollWidth: 330, clientWidth: 300 });
pruefe(e); ok(!e.has("tk-nsx"), "Leiste (HSCR) bleibt seitwärts scrollbar");
if (fehler.length) { console.log("FEHLER:\n" + fehler.join("\n")); process.exit(1); }
console.log("NOSCROLL OK");
