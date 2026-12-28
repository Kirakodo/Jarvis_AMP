/* Jarvis am PC wie zuletzt öffnen (Sven 28.12.): Funktion mit Reiter, Gruppen-Seite und freie Fenster sind nach dem Neustart wieder da,
   Geschlossenes bleibt zu, Handy und Kurzbefehl-Aufrufe bleiben unberührt. Echtes HUD in echtem Chrome.
   Aufruf: node tests/zuletzt_test.js   (nur Node ab 22 und Chrome, keine Pakete) */
"use strict";
const { spawn } = require("child_process"), fs = require("fs"), os = require("os"), path = require("path"), net = require("net");
const ROOT = path.join(__dirname, "..");
const CHROME = [process.env.CHROME, "/opt/pw-browsers/chromium", "/usr/bin/google-chrome", "/usr/bin/chromium", "/usr/bin/chromium-browser"].find(p => p && fs.existsSync(p) && fs.statSync(p).isFile());
const warte = ms => new Promise(r => setTimeout(r, ms));
let falsch = 0; const ok = (b, t) => { console.log((b ? "OK   " : "FEHL ") + t); if (!b) falsch++; };
const freierPort = () => new Promise(r => { const s = net.createServer().listen(0, "127.0.0.1", () => { const p = s.address().port; s.close(() => r(p)); }); });
async function bis(f, ms, was) { const t = Date.now(); for (;;) { try { const x = await f(); if (x) return x; } catch {} if (Date.now() - t > ms) throw new Error("Zeit abgelaufen: " + was); await warte(150); } }
const wird = async (f, ms = 8000) => { try { return await bis(f, ms, ""); } catch { return false; } };

(async () => {
  if (!CHROME || typeof WebSocket === "undefined") { console.log("::error::Chrome oder Node ab 22 fehlt"); process.exit(1); }
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), "hud-zuletzt-")), port = await freierPort(), url = `http://127.0.0.1:${port}/`;
  fs.cpSync(path.join(ROOT, "server", "hud"), path.join(tmp, "hud"), { recursive: true });
  fs.writeFileSync(path.join(tmp, "hud", "autoupdate.flag"), "0");
  const env = Object.fromEntries(Object.entries(process.env).filter(([k]) => !/^(OPEN)?JARVIS_/.test(k))), log = fs.openSync(path.join(tmp, "hud.log"), "w");
  const srv = spawn(process.env.PYTHON || "python3", ["hud_server.py"], { cwd: path.join(tmp, "hud"), stdio: ["ignore", log, log],
    env: { ...env, HOME: tmp, USERPROFILE: tmp, HF_HUB_OFFLINE: "1", JARVIS_HUD_PORT: String(port), JARVIS_DATA_DIR: path.join(tmp, "data") } });
  const chr = spawn(CHROME, ["--headless=new", "--no-sandbox", "--disable-gpu", "--disable-dev-shm-usage", "--remote-debugging-port=0", "--no-first-run", "--user-data-dir=" + path.join(tmp, "chrome"), "about:blank"], { stdio: "ignore" });
  const ende = code => { srv.kill("SIGKILL"); chr.kill("SIGKILL"); try { fs.rmSync(tmp, { recursive: true, force: true, maxRetries: 3 }); } catch {} process.exit(code); };
  try {
    const zeile = await bis(() => fs.readFileSync(path.join(tmp, "chrome", "DevToolsActivePort"), "utf8").trim().split("\n"), 30000, "Chrome");
    await bis(async () => (await fetch(url)).ok, 90000, "HUD-Server");
    const ws = new WebSocket(`ws://127.0.0.1:${zeile[0]}${zeile[1]}`); await new Promise((r, j) => { ws.onopen = r; ws.onerror = j; });
    let nr = 0; const offen = new Map();
    ws.onmessage = m => { const d = JSON.parse(m.data), p = offen.get(d.id); if (p) { offen.delete(d.id); d.error ? p[1](new Error(d.error.message)) : p[0](d.result); } };
    const cdp = (method, params = {}, sessionId) => new Promise((r, j) => { const id = ++nr; offen.set(id, [r, j]); ws.send(JSON.stringify({ id, method, params, sessionId })); });
    /* Fenster auf und zu wie im echten Leben: neuer Tab im selben Browser-Profil, schließen = Tab zu */
    async function auf(ctx, qs = "", mob = false) {
      const { targetId } = await cdp("Target.createTarget", { url: "about:blank", browserContextId: ctx });
      const { sessionId } = await cdp("Target.attachToTarget", { targetId, flatten: true }), c = (m, p) => cdp(m, p, sessionId);
      await c("Emulation.setDeviceMetricsOverride", { width: mob ? 412 : 1440, height: mob ? 830 : 860, deviceScaleFactor: 1, mobile: mob });
      if (mob) await c("Emulation.setUserAgentOverride", { userAgent: "Mozilla/5.0 (Linux; Android 14) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130 Mobile Safari/537.36" });
      const js = async (f, ...a) => { const r = await c("Runtime.evaluate", { expression: `(${f})(...${JSON.stringify(a)})`, awaitPromise: true, returnByValue: true });
        if (r.exceptionDetails) throw new Error(r.exceptionDetails.exception?.description || r.exceptionDetails.text); return r.result.value; };
      await c("Page.enable"); await c("Page.navigate", { url: url + qs });
      await bis(() => js(() => typeof ZULETZT !== "undefined"), 40000, "HUD geladen");
      return { js, fertig: () => bis(() => js(() => ZULETZT.bereit), 15000, "Start fertig"), zu: async () => { await c("Page.navigate", { url: "about:blank" }); await warte(300); await cdp("Target.closeTarget", { targetId }); } };
    }
    const { browserContextId: pc } = await cdp("Target.createBrowserContext");
    let s = await auf(pc); await s.fertig();
    ok(await s.js(() => ZULETZT.jetzt() === null), "erster Start: nichts offen");

    // Funktion mit Reiter
    await s.js(() => { runAct("mem"); }); await warte(1500);
    const reiter = await s.js(() => { const bs = [...document.querySelectorAll("#mem-dlg .tabs > button, #mem-dlg .mem-tabs > button")].filter(b => b.checkVisibility() && !b.disabled); const b = bs[1]; if (b) b.click(); return b ? b.textContent.trim() : ""; });
    await warte(500); const stand = await s.js(() => JSON.stringify(ZULETZT.jetzt())); await s.zu();
    s = await auf(pc);
    ok(await wird(() => s.js(() => VIEWS.isOpen("mem"))), "Gedächtnis ist nach dem Neustart wieder offen");
    ok(await wird(() => s.js(x => JSON.stringify(ZULETZT.jetzt()) === x, stand)), `gleicher Reiter wie vorher (${reiter || "keiner"}): ${stand}`);
    await s.fertig();

    // Fenster zu, freies Fenster an eigener Stelle
    await s.js(() => { FRONT.clear(); SHOW.open({ type: "text", title: "Zettel", text: "Hallo" }, { g: { x: 111, y: 122, w: 433, h: 244 } }); });
    await warte(400); await s.zu(); s = await auf(pc); await s.fertig();
    ok(await s.js(() => ZULETZT.jetzt() === null), "Geschlossenes bleibt zu");
    ok(await s.js(() => { const W = SHOW.list()[0], r = W && W.el.getBoundingClientRect(); return !!r && [r.left, r.top, r.width, r.height].join() === "111,122,433,244"; }), "freies Fenster an derselben Stelle");

    // Gruppen-Seite
    await s.js(() => { SHOW.closeAll(); HUB.open("g-anzeige"); }); await warte(300); await s.zu(); s = await auf(pc);
    ok(await wird(() => s.js(() => ZULETZT.jetzt()?.gruppe === "g-anzeige")), "Gruppen-Seite ist wieder offen");
    await s.fertig();

    // PC geht einfach aus (kein pagehide): der Takt hat es schon gemerkt
    await s.js(() => { document.getElementById("hub-pop").hidden = true; runAct("hist"); });
    ok(await wird(() => s.js(() => JSON.parse(localStorage.getItem("jarvis.zuletzt"))?.fn === "hist")), "wird auch ohne Schließen gemerkt");
    await s.zu();

    // Kurzbefehl-Aufruf: nur das Gewünschte, danach gilt der neue Stand
    s = await auf(pc, "?run=amp"); await s.fertig();
    ok(await s.js(() => VIEWS.isOpen("amp") && !VIEWS.isOpen("hist")), "Aufruf mit Funktion öffnet nur diese"); await s.zu();

    // Handy: unverändert
    const { browserContextId: handy } = await cdp("Target.createBrowserContext");
    s = await auf(handy, "", true); await s.js(() => { localStorage.setItem("jarvis.zuletzt", '{"fn":"mem"}'); }); await s.zu();
    s = await auf(handy, "", true); await s.fertig();
    ok(await s.js(() => !VIEWS.isOpen("mem")), "Handy startet wie bisher auf der Hauptansicht"); await s.zu();
    console.log(falsch ? `${falsch} falsch` : "ALLES OK"); ende(falsch ? 1 : 0);
  } catch (e) { console.log("::error::" + (e.stack || e)); try { console.log(fs.readFileSync(path.join(tmp, "hud.log"), "utf8").slice(-1500)); } catch {} ende(1); }
})();
