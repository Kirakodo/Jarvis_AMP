/* Alexa-Befehle: das echte Fenster am Handy (360 px) gegen den echten Server, Home Assistant nachgebaut. Ohne Zusatzpakete (Chrome direkt).
   Geklickt wird an der Stelle auf dem Bildschirm: Verdeckte Knöpfe fallen auf.
   Aufruf: node tests/alexa_befehle_fenster_test.js   (BILDER=ordner speichert Bilder, PYTHON=venv-Python) */
const fs = require("fs"), os = require("os"), path = require("path"), net = require("net"), { spawn } = require("child_process");
const CHROME = [process.env.CHROME, "/opt/pw-browsers/chromium", "/usr/bin/google-chrome", "/usr/bin/chromium", "/usr/bin/chromium-browser"].find(p => p && fs.existsSync(p) && fs.statSync(p).isFile());
const BILDER = process.env.BILDER, fehler = [], warte = ms => new Promise(r => setTimeout(r, ms));
const check = (ok, was) => { console.log((ok ? "OK   " : "FEHL ") + was); if (!ok) fehler.push(was); };
const freierPort = () => new Promise(r => { const s = net.createServer(); s.listen(0, "127.0.0.1", () => { const p = s.address().port; s.close(() => r(p)); }); });
async function bis(f, ms, was) { for (const e = Date.now() + ms; ;) { try { const r = await f(); if (r) return r; } catch { } if (Date.now() > e) throw new Error("Kommt nicht: " + was); await warte(100); } }

/* im Browser: sichtbares Element suchen. wo = CSS-Auswahl, text = genauer Knopftext oder Teil davon, nr = -1 für das letzte */
function finde(wo, text, nr, karte) {
  const sicht = e => e.checkVisibility(), t = e => (e.getAttribute("aria-label") || e.textContent).trim();
  const in_ = karte ? [...document.querySelectorAll("section.card")].find(s => s.textContent.includes(karte)) : document;
  if (!in_) return null;
  const a = [...in_.querySelectorAll(wo)].filter(sicht), g = text ? a.filter(e => t(e) === text) : a, l = g.length ? g : a.filter(e => t(e).includes(text));
  return l.at(nr) || null;
}

(async () => {
  if (!CHROME || typeof WebSocket === "undefined") { console.log("::error::Chrome oder Node ab 22 fehlt"); process.exit(1); }
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), "alx-")), port = await freierPort(), url = `http://127.0.0.1:${port}`;
  const srv = spawn(process.env.PYTHON || "python3", [path.join(__dirname, "alexa_befehle_test.py"), "--server", String(port)], { stdio: ["ignore", "ignore", "inherit"] });
  const chr = spawn(CHROME, ["--headless=new", "--no-sandbox", "--disable-gpu", "--disable-dev-shm-usage", "--remote-debugging-port=0", "--no-first-run", "--user-data-dir=" + path.join(tmp, "chrome"), "about:blank"], { stdio: "ignore" });
  try {
    const zeile = await bis(() => fs.readFileSync(path.join(tmp, "chrome", "DevToolsActivePort"), "utf8").trim().split("\n"), 30000, "Chrome");
    await bis(async () => (await fetch(url + "/j/alexa")).ok, 120000, "Server");
    const ws = new WebSocket(`ws://127.0.0.1:${zeile[0]}${zeile[1]}`); await new Promise((r, j) => { ws.onopen = r; ws.onerror = j; });
    let nr = 0; const offen = new Map(), jsFehler = [];
    ws.onmessage = m => { const d = JSON.parse(m.data), p = offen.get(d.id); if (d.method === "Runtime.exceptionThrown") jsFehler.push(d.params.exceptionDetails.exception?.description || d.params.exceptionDetails.text); if (p) { offen.delete(d.id); d.error ? p[1](new Error(d.error.message)) : p[0](d.result); } };
    const cdp = (method, params = {}, sessionId) => new Promise((r, j) => { const id = ++nr; offen.set(id, [r, j]); ws.send(JSON.stringify({ id, method, params, sessionId })); });
    const { targetId } = await cdp("Target.createTarget", { url: "about:blank" }), { sessionId } = await cdp("Target.attachToTarget", { targetId, flatten: true });
    const c = (m, p) => cdp(m, p, sessionId);
    const js = async (f, ...a) => { const r = await c("Runtime.evaluate", { expression: `(${f})(...${JSON.stringify(a)})`, awaitPromise: true, returnByValue: true }); if (r.exceptionDetails) throw new Error(r.exceptionDetails.exception?.description || r.exceptionDetails.text); return r.result.value; };
    await c("Emulation.setDeviceMetricsOverride", { width: 360, height: 740, deviceScaleFactor: BILDER ? 2 : 1, mobile: true });
    await c("Runtime.enable"); await c("Page.enable"); await c("Page.navigate", { url: url + "/j/alexa/fenster" });

    const bild = async n => { if (!BILDER) return; fs.mkdirSync(BILDER, { recursive: true }); fs.writeFileSync(path.join(BILDER, n + ".png"), Buffer.from((await c("Page.captureScreenshot", { format: "png", captureBeyondViewport: true })).data, "base64")); };
    const breit = async n => check(await js(() => document.documentElement.scrollWidth <= innerWidth), `${n}: nichts ragt über den Rand`);
    const da = (wo, text = "", karte = "") => js(`(w,t,k)=>!!(${finde})(w,t,-1,k)`, wo, text, karte);
    const wert = wo => js(w => document.querySelector(w)?.value, wo);
    async function klick(wo, text = "", n = 0, karte = "") {
      const was = `${wo} „${text}“`;
      const p = await bis(() => js(`(w,t,n,k)=>{const e=(${finde})(w,t,n,k);if(!e||e.disabled)return null;e.scrollIntoView({block:"center"});const r=e.getBoundingClientRect(),x=r.x+r.width/2,y=r.y+r.height/2,o=document.elementFromPoint(x,y);return{x,y,frei:!!o&&(e.contains(o)||o.contains(e))}}`, wo, text, n, karte), 15000, was);
      if (!p.frei) throw new Error("Verdeckt: " + was);
      for (const type of ["mousePressed", "mouseReleased"]) await c("Input.dispatchMouseEvent", { type, x: p.x, y: p.y, button: "left", clickCount: 1 });
      await warte(60);
    }
    async function tippe(wo, text) { await klick(wo); await js(w => document.querySelector(w).select(), wo); text ? await c("Input.insertText", { text }) : await js(w => { const e = document.querySelector(w); e.value = ""; e.dispatchEvent(new Event("input", { bubbles: true })); }, wo); await warte(60); }
    const plus = async art => { await js(a => { const e = document.querySelector("[data-plus=schritte]"); e.value = a; e.dispatchEvent(new Event("change", { bubbles: true })); }, art); await warte(60); };
    const rufe = async () => (await fetch(url + "/test/rufe")).json();

    await bis(() => da("div", "„Alexa, aktiviere Lockdown“"), 15000, "Übersicht"); await breit("Übersicht"); await bild("uebersicht");
    await klick("button", "Eigenen Befehl erstellen");
    await tippe("[data-p=name]", "Kinoabend");
    check(await da("#satz", "„Alexa, aktiviere Kinoabend“"), "Der Alexa-Satz steht sofort unter dem Namen");
    await plus("ha");
    await bis(() => da(".wahl .ck", "Alle Lichter"), 15000, "Geräte-Auswahl");
    await tippe("[data-suche]", "küche");
    check(await js(() => document.querySelectorAll(".wahl .ck").length) === 1, "Suche findet die Küche");
    await klick(".wahl .ck"); await tippe("[data-suche]", "");
    await breit("Geräte-Auswahl"); await bild("geraete");
    await klick("button", "Auswahl schließen");
    await tippe("[data-p='schritte.0.hell']", "15");
    await plus("ansage"); await tippe("[data-p='schritte.1.text']", "Viel Spaß beim Film");
    await klick("[data-wo='schritte.1|notify.echo']");
    const arten = ["ha", "push", "lichtshow", "pruefen", "pc", "fotos", "ghost", "lockdown", "kontakt", "jarvis", "warten"];
    for (const a of arten) await plus(a);
    await breit("Editor mit allen Schritt-Arten"); await bild("editor-alle");
    for (const _ of arten) await klick("button", "Schritt entfernen", -1);
    await klick("button", "Nach unten");
    check(await wert("[data-p='schritte.1.hell']") === "15", "Verschieben behält die Werte");
    await klick("button", "Nach oben", -1);
    await klick("summary", "Nur erlauben");
    await klick("[data-tag='bedingung.tage|fr']");
    check(await js(() => B.bedingung.tage.join()) === "fr", "Wochentag lässt sich antippen");
    await klick("[data-tag='bedingung.tage|fr']");
    await klick("button", "Trockenlauf"); await bis(() => da("#probe", "Es wurde nichts geschaltet"), 15000, "Trockenlauf");
    check(!(await rufe()).length, "Trockenlauf schaltet nichts");
    await breit("Editor"); await bild("editor");
    await klick("button", "Speichern");
    const K = "„Alexa, aktiviere Kinoabend“";
    await klick("button", "Starten", 0, K); await klick("button", "Ja, jetzt starten", 0, K);
    await bis(() => da("button", "Beenden", K), 15000, "Befehl ist aktiv");
    const r = await bis(async () => { const x = JSON.stringify(await rufe()); return x.includes("send_message") && x; }, 15000, "Ansage am Echo");
    check(r.includes('"brightness_pct":15') && r.includes("notify.echo"), "Starten schaltet das Licht und der Echo spricht: " + r);
    check(await da("li", "Küche einschalten (15 %)", K), "Die Karte nennt Geräte beim Namen");
    await bild("aktiv");
    await klick("button", "Beenden", 0, K); await klick("button", "Ja, beenden", 0, K);
    await bis(() => da("button", "Starten", K), 15000, "Befehl ist beendet");

    await klick("#tabs button", "Vorlagen"); await breit("Vorlagen"); await bild("vorlagen");
    await klick("button", "Übernehmen", 0, "Ablieferung");
    await bis(() => da("h2", "Befehl einstellen"), 15000, "Editor der Vorlage");
    check(await wert("[data-p=name]") === "Ablieferung", "Vorlage öffnet gleich den Editor");
    await tippe("[data-p=name]", "Paketbote");
    await klick("#tabs button", "Verlauf");
    check(await da("#msg", "Nicht gespeichert") && await da("[data-p=name]"), "Ungespeichertes geht nicht aus Versehen verloren");
    await klick("#tabs button", "Verlauf");
    await bis(() => da("section.card", "Kinoabend"), 15000, "Verlauf"); await breit("Verlauf"); await bild("verlauf");
    await klick("#tabs button", "Mit Alexa verbinden"); await breit("Einrichten"); await bild("einrichten");
    check(!jsFehler.length, "Keine JavaScript-Fehler " + jsFehler.join(" | "));
  } catch (e) { check(false, String(e)); }
  srv.kill("SIGKILL"); chr.kill("SIGKILL");
  try { fs.rmSync(tmp, { recursive: true, force: true, maxRetries: 3 }); } catch { }
  console.log(fehler.length ? `\n${fehler.length} Fehler` : "\nAlles OK");
  process.exit(fehler.length ? 1 : 0);
})();
