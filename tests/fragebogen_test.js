// Klickbarer Fragebogen + Gesprächs-Zusammenhang (Sven, 17.12.): Parser, Umwandlung von Fragelisten, Folgefragen-Erkennung.
// Aufruf: node tests/fragebogen_test.js
const fs = require("fs"), path = require("path");
const s = fs.readFileSync(path.join(__dirname, "..", "server", "hud", "index.html"), "utf8");
global.document = { addEventListener() {}, querySelectorAll: () => [] };
global.localStorage = { getItem: () => null, setItem() {} };
var history = [], sent = [];
function send(t) { sent.push(t); }
function toast() {}
var SPQ = { clean: t => t };
function $() { return null; }
var ATTACH = { list: [], render() {}, take() { const o = this.list; this.list = []; return o.length ? o : null; } };
var CONV = { fresh() { return "neu"; }, pick() {} };
function speak(t) { return t; }
function tryIntent() { return "fest"; }
function histContent(m) { return m.content; }
eval(s.slice(s.indexOf("function escapeHtml"), s.indexOf("function msgEl")));
function msgEl(m) { return { querySelector: () => ({ querySelectorAll: () => [], innerHTML: "" }), querySelectorAll: () => [] }; }
const JA = s.indexOf("const JFB = (() => {"), blk = s.slice(JA, s.indexOf("</script>", JA));
eval(blk.replace(/^const (JFB|FOLLOW) =/gm, "global.$1 ="));
const fehler = [], ok = (c, m) => { if (!c) fehler.push(m); };

// 1. Block -> Formular
const json = '{"titel":"Stellungnahme","fragen":[{"frage":"Wofür?","art":"einzeln","optionen":["Rente","GdB"],"eigene":true},{"frage":"Ursache nennen?","art":"ja_nein"},{"frage":"Stärke?","art":"skala","von":1,"bis":5},{"frage":"Sonst noch?","art":"text"}]}';
const h = renderMarkdown("Gern, Sir.\n```fragebogen\n" + json + "\n```");
ok(h.includes('class="jfb"') && (h.match(/class="jfb-q"/g) || []).length === 4, "4 Fragen als Formular: " + h.slice(0, 200));
ok(h.includes('type="radio"') && h.includes("Antworten senden") && h.includes("<p>Gern, Sir.</p>"), "Optionen, Knopf, Einleitung");
ok(!h.includes("&quot;fragen&quot;"), "kein rohes JSON");
ok(renderMarkdown("Moment\n```fragebogen\n{\"titel\":").includes("wird erstellt"), "halb gestreamt: Platzhalter");

// 2. Liste wie im echten Chat -> automatisch Fragebogen
const liste = `Sehr gerne, Sir. Hier sind meine Fragen:

---

**1. Zweck des Textes**
Wofür ist der Text gedacht? *(z. B. Rentenantrag, Schwerbehindertenausweis, Krankenkasse, persönliches Dokument, Arzt)*

**2. Ton / Stil**
Wie soll er klingen?
- Sachlich-medizinisch
- Persönlich-erzählend
- Beides gemischt

**3. Zeitraum**
Soll der Text den gesamten Verlauf abdecken, oder nur einen bestimmten Abschnitt?

**4. Psychische Belastung**
Darf / soll die seelische Belastung erwähnt werden?

---

Beantworten Sie einfach, was Sie möchten, Sir.`;
const a = JFB.auto(liste);
ok(a && a.fb.fragen.length === 4, "4 Fragen erkannt: " + JSON.stringify(a && a.fb.fragen.length));
if (a) {
  ok(a.fb.fragen[0].art === "einzeln" && a.fb.fragen[0].optionen.includes("Rentenantrag"), "z. B.-Liste wird Auswahl: " + JSON.stringify(a.fb.fragen[0]));
  ok(a.fb.fragen[1].art === "einzeln" && a.fb.fragen[1].optionen.length === 3, "Strich-Optionen: " + JSON.stringify(a.fb.fragen[1]));
  ok(a.fb.fragen[3].art === "ja_nein", "Darf/soll -> Ja/Nein: " + JSON.stringify(a.fb.fragen[3]));
  ok(a.intro.startsWith("Sehr gerne") && a.outro.startsWith("Beantworten"), "Einleitung/Nachsatz bleiben: " + JSON.stringify([a.intro, a.outro]));
}
ok(JFB.auto("1. Licht an\n2. Heizung aus") === null, "normale Liste bleibt Liste");
ok(JFB.auto("Schritte:\n1. Öffne die App.\n2. Tippe auf Einstellungen.\n3. Fertig?") === null, "Anleitung bleibt Liste");

// 3. Folgefragen gehen nicht an feste Befehle (Weltblick & Co.)
history.push({ role: "user", content: "Hilf mir einen Text zu schreiben", ts: Date.now() / 1000 - 60 },
             { role: "assistant", content: "Gern. Welche Punkte?", ts: Date.now() / 1000 - 50 });
ok(FOLLOW.is("Dann bitte erstelle mir jetzt den Fragebogen passend zu dem was du über mein Krankheitsbild weißt und zu der Stellungnahme passt"), "Folgefrage erkannt");
ok(FOLLOW.is("Analysiere erstmal das Bild und stelle mir Fragen dazu"), "das Bild / dazu");
ok(!FOLLOW.is("Mach das Licht im Wohnzimmer an"), "Licht bleibt fester Befehl");
// Links (Sven, 26.12.): Adressen erkennen, auch ohne https://, und Rückfragen dazu gehen an die KI
global.LINK_RE = eval(/const LINK_RE = (.*);/.exec(s)[1]);
global.LINKS = eval("(" + s.slice(s.indexOf("const LINKS = {") + 14, s.indexOf("\n};", s.indexOf("const LINKS = {")) + 2) + ")");
ok(LINKS.find("Prüfe den Link https://shop.example.com/a-b.")[0] === "https://shop.example.com/a-b" && LINKS.find("was kostet das auf shop.example.com/abc?")[0] === "https://shop.example.com/abc", "Links erkannt");
ok(!LINKS.find("Mail an sven@devsven.de, siehe main.py, 24.12. um 16.30 Uhr").length, "Mail/Datei/Datum sind keine Links");
for (const [t, soll] of [["Ist dieser Link Betrug: X", 1], ["Ist der Link sicher X", 1], ["Merk dir den Link X", 1], ["Notiere X", 1], ["Öffne X am PC", 1], ["Spiel X", 1], ["Verbinde den Discord-Bot-Server X", 1],
  ["Starte die Simulation X", 1], ["Teste X auf Sicherheitslücken", 1], ["Prüfe den Link X", 0], ["Merk dir was auf der Seite steht X", 0], ["Was steht da? X", 0], ["Übersetze X", 0], ["X", 0]])
  ok(LINKS.BEFEHL.test(LINKS.ohne(t.replace("X", "https://shop.example.com/a"))) === !!soll, (soll ? "fester Befehl: " : "an die KI: ") + t);
const altHist = history; history = [{ role: "user", content: "https://shop.example.com/a-b" }, { role: "assistant", content: "Ein Ticket-Shop." }];
ok(FOLLOW.is("Was kostet das Parken?"), "Rückfrage zum Link"); ok(!FOLLOW.is("Mach das Licht im Wohnzimmer an"), "Licht nach Link bleibt fester Befehl");
history = altHist;
ok(!FOLLOW.is("Ja"), "Ja geht an Rückfrage");
ok(!FOLLOW.is("Wie spät ist es?"), "normale Frage bleibt");

// 4. Anhänge: alter Anhang + leeres Feld schickt nichts, frischer schon; alte werden beim Senden verworfen
(async () => {
  ATTACH.list = [{ id: 7, name: "screenshot-musik.png", t: Date.now() - 25 * 60000 }];
  sent.length = 0; await send("");
  ok(sent.length === 0 && ATTACH.list.length === 1, "alter Anhang + leeres Feld: nichts gesendet");
  ok(ATTACH.take() === null, "alter Anhang wird beim Senden verworfen");
  ATTACH.list = [{ id: 8, name: "karte.jpg", t: Date.now() }]; await send("");
  ok(sent.length === 1, "frischer Anhang + leeres Feld: wird gesendet");
  ATTACH.list = [{ id: 9, name: "x.png", t: Date.now() }]; CONV.fresh();
  ok(ATTACH.list.length === 0, "neue Unterhaltung: Anhänge weg");
  // Video 17.12.: Antwort antippen schob die ganze Seite weg (schwarzer Chat). Auswahlfeld muss im Knopf bleiben, Seite scrollt nie.
  ok(/\.jfb-o \{ position: relative;/.test(s) && /\.jfb-o input \{ position: absolute; left: 0; top: 0;/.test(s), "Auswahlfeld bleibt im Knopf");
  ok(s.includes('addEventListener("scroll", () => { if (scrollX || scrollY) scrollTo(0, 0); }'), "HUD-Seite springt zurück, wenn der Browser sie wegscrollt");
  ok(s.includes('"jarvis.fbDraft"'), "angefangene Antworten werden gemerkt");
  if (fehler.length) { console.log("FEHLER:\n" + fehler.join("\n")); process.exit(1); }
  console.log("Fragebogen OK");
})();
