/* Meldungen (Sven 29.12.): verständlich statt Technik-Englisch, Eingabe-Hinweise nicht rot, beim Öffnen eines Fensters kein rotes Popup,
   Hintergrund-Fehler nicht in Dauerschleife, jeder Fehler mit Knopf zum Beheben. Ansagen vom Server verschwinden nie.
   Aufruf: node tests/meldungen_test.js */
"use strict";
const fs = require("fs"), path = require("path"), { execFileSync } = require("child_process");
const s = fs.readFileSync(path.join(__dirname, "..", "server", "hud", "index.html"), "utf8");
const teil = (a, e = "\n})();") => { const i = s.indexOf(a); if (i < 0) throw new Error(a + " fehlt"); return s.slice(i, s.indexOf(e, i) + e.length); };
let n = 0; const fehler = [], ok = (b, t) => { n++; if (!b) { fehler.push(t); console.log("FEHL " + t); } };
const horcher = {}; let fenster = null, jetzt = 1e12;
const uhr = Date.now; Date.now = () => jetzt;
Object.assign(global, { window: {}, J: { ok: true }, sfx() {}, console: { ...console, info() {} }, addEventListener: (k, f) => (horcher[k] = horcher[k] || []).push(f), document: { querySelector: () => fenster } });
const M = new Function(teil("const MELDUNG = (() => {") + "; return MELDUNG;")();
const klar = (roh, soll) => ok(M.klar(roh) === soll, `„${roh}“ wird „${M.klar(roh)}“ statt „${soll}“`);
klar("Failed to fetch", "Keine Verbindung zum Server");
klar("Lernen: TypeError: Failed to fetch", "Lernen: keine Verbindung zum Server");
klar("Unexpected token '<', \"<html>\" is not valid JSON", "Unerwartete Antwort vom Server");
klar("Fehler 500 Internal Server Error", "Das hat im Server nicht geklappt (500)");
klar("Server nicht erreichbar: All connection attempts failed", "Server nicht erreichbar: keine Verbindung");
klar("Client error '429 Too Many Requests' for url 'https://x.de/a' For more information check: https://httpstatuses.com/429", "Gerade zu viele Anfragen (429), bitte kurz warten");
klar("Pi: ReadTimeout", "Pi: keine Antwort");
for (const t of ["Das Gerät ist nicht am USB-Kabel.", "Gespeichert", "Möglicher Sturz im Bad!", "An COM7 steckt ein anderes Gerät als vorhin geprüft. Nichts geschrieben."]) klar(t, t);
ok(M.art("Bitte einen Namen eingeben.", "err") === "warn" && M.art("Was soll laufen?", "err") === "warn", "Eingabe-Hinweis soll gelb sein");
ok(M.art("Bildschirmfreigabe abgebrochen", "err") === "info", "selbst abgebrochen ist kein Fehler");
ok(M.art("Kein Zugriff (401). Bitte neu anmelden.", "err") === "err" && M.art("An COM7 steckt ein anderes Gerät.", "err") === "err" && M.art("Flashen abgebrochen: Kabel weg", "err") === "err", "echte Fehler bleiben rot");
ok(!M.wieder("X weg") && M.wieder("X weg"), "gleicher Fehler aus dem Hintergrund kommt sofort nochmal");
horcher.pointerdown.forEach(f => f({ target: null })); ok(!M.wieder("X weg"), "nach einem Klick muss derselbe Fehler wieder kommen");
jetzt += 11 * 60000; ok(!M.wieder("X weg"), "nach 10 Minuten darf er wieder kommen");
ok(M.tun("Irgendwas ging nicht")[0] === "Jarvis beheben lassen" && M.tun("Home Assistant: Adresse und Token fehlen.")[0] === "Zugangsdaten öffnen" && M.tun("Bitte neu anmelden.")[0] === "Neu anmelden", "Knopf zum Beheben passt nicht");
J.ok = false; ok(M.tun("Keine Verbindung zum Server")[0] === "So geht es wieder", "offline: Hilfe fehlt"); J.ok = true;
ok(/toast\(tx, [^;]+, true\)/.test(s), "Ansagen vom Server dürfen nie unterdrückt werden");

Date.now = uhr;
let popups = []; global.toast = (m, a) => { popups.push([a, m]); toast.log.push({ t: Date.now(), art: a }); }; toast.log = [];
new Function(teil("window.AUTO_MSG = (() => {"))();
const knopf = sel => ({ tagName: "BUTTON", textContent: "Rundes Display", dataset: {}, matches: q => q.includes(sel), closest(q) { return q.startsWith("button") ? this : null; } });
const antwort = (st, j) => Promise.resolve(new Response(JSON.stringify(j), { status: st, headers: { "content-type": "application/json" } }));
async function fall(name, b, offen, p, soll) {
  popups = []; toast.log.length = 0; fenster = offen ? {} : null; horcher.click.forEach(f => f({ target: b }));
  window.AUTO_MSG.check("/j/rund", { method: "POST" }, p); await new Promise(r => setTimeout(r, 620));
  ok(soll === null ? !popups.length : popups.length === 1 && soll.test(popups[0].join(" ")), `${name}: ${JSON.stringify(popups)}`);
}
(async () => {
  await fall("Fenster geöffnet, Daten kommen nicht: still", knopf("[data-mact]"), true, antwort(200, { fehler: "Dafür brauche ich einen PC" }), null);
  await fall("Menüpunkt ohne Fenster: Fehler zeigen", knopf("[data-mact]"), false, antwort(200, { fehler: "Ging nicht" }), /^err .*Ging nicht/);
  await fall("Knopf im Fenster: Fehler zeigen", knopf("nix"), true, antwort(200, { fehler: "Falsches Gerät" }), /^err .*Falsches Gerät/);
  await fall("403 mit Grund: Grund statt „neu anmelden“", knopf("nix"), true, antwort(403, { detail: "Nur am PC verfügbar" }), /Nur am PC/);
  await fall("401: neu anmelden", knopf("[data-mact]"), true, antwort(401, {}), /neu anmelden/);
  // Server-Seite: gleiche Übersetzung, unbekannte Texte unverändert
  const py = `
import re, pathlib
t = pathlib.Path("server/hud/hud_server.py").read_text(encoding="utf-8")
i = t.index("def _klar_code("); j = t.index("@app.exception_handler(Exception)", i)
g = {"_re": re}; exec(t[i:j], g); k = g["_klartext"]
assert k("Update: ConnectError: All connection attempts failed") == "Update: keine Verbindung"
assert k("Mail: [Errno -2] Name or service not known") == "Mail: Adresse nicht gefunden"
assert k("Server error '503 Service Unavailable' for url 'https://a.de'\\nFor more information check: https://b.de") == "der Dienst ist gerade gestört (503)"
assert k("Möglicher Sturz im Bad!") == "Möglicher Sturz im Bad!"
`;
  try { execFileSync(process.env.PYTHON || (process.platform === "win32" ? "python" : "python3"), ["-X", "utf8", "-c", py], { cwd: path.join(__dirname, ".."), stdio: ["ignore", "ignore", "pipe"] }); ok(true); } catch (e) { ok(false, "Server-Klartext: " + String(e.stderr || e).slice(-300)); }
  console.log(fehler.length ? `${fehler.length} von ${n} falsch` : `OK: ${n} Prüfungen, Meldungen`); process.exit(fehler.length ? 1 : 0);
})();
