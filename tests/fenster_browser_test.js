/* Fenster im echten Browser (Sven 25.12.: „Develop landet im falschen Design“, „beim Tippen verschwinden die Symbole oben“).
   Startet das HUD und Chrome, öffnet am PC und am Handy jede Gruppe über das Menü und jede Funktion einmal über die Reiter und
   einmal direkt (Sprache/Chat) und misst, was wirklich zu sehen ist: genau ein Kopf, gleiche Höhe, gleiche Schrift/Farbe, gleicher Hintergrund,
   gleiche Knöpfe, ganzer Bildschirm. Dazu: Schrift in den Server-Seiten geladen, Symbole im Chat bleiben beim Tippen, Zurück-Taste.
   Aufruf: node tests/fenster_browser_test.js   (nur Node ab 22 und Chrome, keine Pakete; Python wie bei den anderen Tests) */
"use strict";
const { spawn } = require("child_process"), fs = require("fs"), os = require("os"), path = require("path"), net = require("net");
const ROOT = path.join(__dirname, "..");
const CHROME = [process.env.CHROME, "/opt/pw-browsers/chromium", "/usr/bin/google-chrome", "/usr/bin/chromium", "/usr/bin/chromium-browser"].find(p => p && fs.existsSync(p) && fs.statSync(p).isFile());
const PY = process.env.PYTHON || "python3";
const warte = ms => new Promise(r => setTimeout(r, ms));
const fehler = []; let geprueft = 0;
const ok = (b, t) => { geprueft++; if (!b) { fehler.push(t); console.log("FEHL " + t); } };
const freierPort = () => new Promise(r => { const s = net.createServer().listen(0, "127.0.0.1", () => { const p = s.address().port; s.close(() => r(p)); }); });
/* Eigene Seiten/Modi statt Fenster: Zuhören (Leiste auf der Hauptansicht), Bildschirm teilen, Monitorwand */
const KEIN_FENSTER = ["listen", "screen", "wall"];

async function bis(f, ms, was) { const t = Date.now(); for (;;) { try { const x = await f(); if (x) return x; } catch {} if (Date.now() - t > ms) throw new Error("Zeit abgelaufen: " + was); await warte(150); } }

(async () => {
  if (!CHROME || typeof WebSocket === "undefined") { console.log("::error::Chrome oder Node ab 22 fehlt"); process.exit(1); }
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), "hud-fbrowser-")), port = await freierPort();
  fs.cpSync(path.join(ROOT, "server", "hud"), path.join(tmp, "hud"), { recursive: true });
  fs.writeFileSync(path.join(tmp, "hud", "autoupdate.flag"), "0");
  const env = Object.fromEntries(Object.entries(process.env).filter(([k]) => !/^(OPEN)?JARVIS_/.test(k)));
  const log = fs.openSync(path.join(tmp, "hud.log"), "w");
  const srv = spawn(PY, ["hud_server.py"], { cwd: path.join(tmp, "hud"), stdio: ["ignore", log, log],
    env: { ...env, HOME: tmp, USERPROFILE: tmp, HF_HUB_OFFLINE: "1", JARVIS_HUD_PORT: String(port), JARVIS_DATA_DIR: path.join(tmp, "data") } });
  const chr = spawn(CHROME, ["--headless=new", "--no-sandbox", "--disable-gpu", "--disable-dev-shm-usage", "--remote-debugging-port=0", "--use-fake-device-for-media-stream",
    "--use-fake-ui-for-media-stream", "--no-first-run", "--user-data-dir=" + path.join(tmp, "chrome"), "about:blank"], { stdio: "ignore" });
  /* Erwarteter Zustand darf einen Moment brauchen (Animation, langsamer Rechner) */
  const wird = async (f, ms = 6000) => { try { return await bis(f, ms, ""); } catch { return false; } };
  const ende = code => { srv.kill("SIGKILL"); chr.kill("SIGKILL"); try { fs.rmSync(tmp, { recursive: true, force: true, maxRetries: 3 }); } catch {} process.exit(code); };
  try {
    const url = `http://127.0.0.1:${port}/`;
    const zeile = await bis(() => fs.readFileSync(path.join(tmp, "chrome", "DevToolsActivePort"), "utf8").trim().split("\n"), 30000, "Chrome");
    await bis(async () => (await fetch(url)).ok, 90000, "HUD-Server");
    const ws = new WebSocket(`ws://127.0.0.1:${zeile[0]}${zeile[1]}`); await new Promise((r, j) => { ws.onopen = r; ws.onerror = j; });
    let nr = 0; const offen = new Map();
    ws.onmessage = m => { const d = JSON.parse(m.data), p = offen.get(d.id); if (p) { offen.delete(d.id); d.error ? p[1](new Error(d.error.message)) : p[0](d.result); } };
    const cdp = (method, params = {}, sessionId) => new Promise((r, j) => { const id = ++nr; offen.set(id, [r, j]); ws.send(JSON.stringify({ id, method, params, sessionId })); });

    async function seite(mob, qs = "") {
      const { browserContextId } = await cdp("Target.createBrowserContext");
      const { targetId } = await cdp("Target.createTarget", { url: "about:blank", browserContextId });
      const { sessionId } = await cdp("Target.attachToTarget", { targetId, flatten: true });
      const c = (m, p) => cdp(m, p, sessionId);
      const groesse = (w, h) => c("Emulation.setDeviceMetricsOverride", { width: w, height: h, deviceScaleFactor: 1, mobile: mob });
      await (mob ? groesse(412, 830) : groesse(1440, 860));
      if (mob) { await c("Emulation.setTouchEmulationEnabled", { enabled: true }); await c("Emulation.setUserAgentOverride", { userAgent: "Mozilla/5.0 (Linux; Android 14) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130 Mobile Safari/537.36" }); }
      const js = async (f, ...a) => { const r = await c("Runtime.evaluate", { expression: `(${f})(...${JSON.stringify(a)})`, awaitPromise: true, returnByValue: true });
        if (r.exceptionDetails) throw new Error(r.exceptionDetails.exception?.description || r.exceptionDetails.text); return r.result.value; };
      await c("Page.enable"); await c("Page.navigate", { url: url + qs });
      await bis(() => js(() => typeof HUB !== "undefined" && typeof NOSCROLL !== "undefined"), 40000, "HUD geladen");
      await warte(1500);
      return { c, js, groesse, zu: () => cdp("Target.disposeBrowserContext", { browserContextId }) };
    }

    /* Was ist vom obersten Fenster zu sehen? */
    const messen = () => {
      const sicht = e => e.checkVisibility({ visibilityProperty: true }) && e.getBoundingClientRect().width > 5;
      const el = document.elementFromPoint(innerWidth / 2, 300)?.closest("section.dlg, section.lab, #kg, #s3, #wb, #hub-pop, .sw");
      if (!el) return null;
      const r = el.getBoundingClientRect(), koepfe = [...el.querySelectorAll(".sw-head, .hub-head, .drawer-head, .kg-head, .hub-page-head")].filter(sicht);
      const k = koepfe[0], t = k && k.querySelector("h2, b"), ts = t && getComputedStyle(t), cs = getComputedStyle(el), reiter = [...el.querySelectorAll(".hub-tabs")].filter(sicht);
      const kn = k ? [...k.querySelectorAll("button")].filter(sicht) : [];
      return { was: el.id || el.className, lage: [r.left, r.top, r.width, r.height].map(Math.round).join(","), koepfe: koepfe.length, hoehe: k ? Math.round(k.getBoundingClientRect().height) : 0,
        titel: t ? [ts.fontFamily.split(",")[0].replace(/"/g, ""), ts.fontSize, ts.letterSpacing, ts.color, ts.textTransform].join(" ") : "", reiter: reiter.length, reiterOben: reiter[0] ? Math.round(reiter[0].getBoundingClientRect().top) : 0,
        rahmen: cs.borderTopWidth + " " + cs.borderTopLeftRadius, links: kn[0] ? Math.round(kn[0].getBoundingClientRect().left) : -1, rechts: kn.length ? Math.round(innerWidth - kn.at(-1).getBoundingClientRect().right) : -1,
        zu: kn.some(b => /schlie|zurück/i.test((b.title || "") + (b.getAttribute("aria-label") || "")) || !!b.querySelector('use[href="#i-x"]') || /close/.test(b.dataset.act || "") || b.textContent.trim() === "✕"), aktiv: reiter[0]?.querySelector(".on")?.dataset.hubtab || "" };
    };
    const tippReiter = id => { const b = [...document.querySelectorAll(`.hub-tabs [data-hubtab="${id}"]`)].filter(e => { const r = e.getBoundingClientRect(); return e.checkVisibility() && r.width; }).pop(); if (!b) return false; b.click(); return true; };
    const allesZu = () => { SHOW.closeAll(); FRONT.clear(); const p = document.getElementById("hub-pop"); if (p) p.hidden = true; };

    async function gruppen(mob, teil, von) {
      const wo = mob ? "Handy" : "PC", s = await seite(mob);
      // Maßstab ist „Geräte“
      await s.js(() => { runAct("g-geraete"); }); await bis(async () => (await s.js(messen))?.reiter, 8000, "Geräte"); await warte(500);
      const M = await s.js(messen);
      const gleich = async (weg, id) => {
        let m, falsch = [];
        for (let i = 0; i < 20; i++) {   // kurz Zeit geben (Seite lädt), dann zählt das Ergebnis
          await warte(250); m = await s.js(messen); if (!m) { falsch = ["nichts zu sehen"]; continue; }
          falsch = [];
          if (id && m.aktiv && m.aktiv !== id) falsch.push(`Reiter ${m.aktiv}`);
          if (m.koepfe !== 1) falsch.push(`${m.koepfe} Kopfzeilen`);
          for (const k of ["lage", "titel", "reiterOben", "rahmen", "reiter"]) if (m[k] !== M[k]) falsch.push(`${k} ${m[k]} statt ${M[k]}`);
          if (Math.abs(m.hoehe - M.hoehe) > 1) falsch.push(`Kopf ${m.hoehe} statt ${M.hoehe} px`);
          if (mob ? m.links !== M.links : m.rechts !== M.rechts) falsch.push(`Knöpfe ${m.links}/${m.rechts} statt ${M.links}/${M.rechts}`);
          if (!m.zu) falsch.push("kein Schließen/Zurück");
          if (!falsch.length) break;
        }
        ok(!falsch.length, `${wo}: ${weg}: ${falsch.join(", ")} (${m?.was})`);
      };
      const alle = (await s.js(() => ACTS.filter(a => a.hub).map(a => ({ id: a.id, n: a.n, ms: HUB.members(a) })))).filter((_, i) => i % von === teil);
      for (const g of alle) {
        await s.js(allesZu); await s.js(id => { runAct(id); }, g.id); await gleich(`Gruppe „${g.n}“ aus dem Menü`);
        const ms = g.ms.filter(m => !KEIN_FENSTER.includes(m));
        if (await s.js(() => !document.querySelector("#hub-pop:not([hidden])"))) for (const m of [...ms.slice(1), ms[0]]) {
          if (ms.length < 2) break;
          ok(await s.js(tippReiter, m), `${wo}: ${g.n}: Reiter ${m} fehlt`); await gleich(`${g.n}, Reiter ${m}`, m);
        }
        for (const m of ms) { await s.js(allesZu); await s.js(id => { runAct(id); }, m); await gleich(`${g.n}, ${m} direkt`, m); }
      }
      if (teil === 0) {
        // Server-Seiten: Schrift wirklich geladen, kein zweiter Titel, Sprung mit #… ist dieselbe Funktion
        for (const u of ["/j/code/fenster", "/j/claude/fenster#x", "/j/crucible/fenster", "/j/geist/fenster", "/j/cluster/fenster", "/j/clianything/fenster"]) {
          await s.js(allesZu); await s.js(u => { SHOW.open({ type: "web", title: "Test", url: u }); }, u); await gleich(`${u} aus Sprache/Chat`);
          const f = await bis(() => s.js(async () => { const d = document.querySelector(".sw iframe").contentDocument; if (!d.getElementById("jarvis-thema")) return null; await d.fonts.load("15px Rajdhani"); await d.fonts.ready;
            const h = d.querySelector(".top h1"); return { rajdhani: [...d.fonts].some(x => x.family.includes("Rajdhani") && x.status === "loaded"), h1: !!h && h.checkVisibility(), h2: getComputedStyle(d.querySelector("h2")).fontFamily }; }), 8000, "Seite " + u);
          ok(f.rajdhani && /Orbitron/.test(f.h2), `${wo}: ${u}: Jarvis-Schrift geladen (${JSON.stringify(f)})`); ok(!f.h1, `${wo}: ${u}: Titel steht doppelt`);
        }
        await s.js(allesZu); await s.js(() => { runAct("g-dev"); runAct("g-dev"); runAct("code"); }); await warte(500);
        ok(await s.js(() => SHOW.list().length) === 1, `${wo}: Programmieren mehrfach gewählt öffnet nur ein Fenster`);
        if (mob) { await s.js(() => { jarvisBack(); }); ok(await wird(() => s.js(() => !SHOW.list().length)), "Handy: Zurück-Taste schließt Programmieren"); }
        else {
          await s.js(() => { document.querySelector(".hub-frei").click(); });
          ok(await wird(() => s.js(() => document.querySelector(".sw > .sw-head").checkVisibility() && document.querySelector(".sw").getBoundingClientRect().width < innerWidth)), "PC: als freies Fenster kommt die Fensterleiste zurück");
        }
      }
      await s.zu();
    }

    /* Handy: Chat, Eingabefeld antippen (Tastatur macht die Seite flach), Text tippen */
    async function tippen() {
      const s = await seite(true, "?act=chatonly");
      const symbole = () => s.js(() => [...document.querySelectorAll('[data-panel="chat"] .panel-head button')].filter(b => { const r = b.getBoundingClientRect(); return b.checkVisibility({ visibilityProperty: true, opacityProperty: true }) && r.width > 20 && r.top >= 0 && r.bottom <= innerHeight; }).map(b => b.dataset.act).join(","));
      const vorher = await symbole(); ok(vorher.split(",").length >= 7, `Handy: Symbole oben im Chat da (${vorher})`);
      await s.js(() => { document.querySelector("#input").focus(); }); await s.groesse(412, 480); await warte(500);
      ok(await wird(() => s.js(() => document.body.classList.contains("typing"))), "Handy: Eingabefeld aktiv");
      ok(await symbole() === vorher, `Handy: Symbole oben bleiben bei offener Tastatur (${await symbole()})`);
      await s.c("Input.insertText", { text: "Hallo Jarvis" }); await warte(500);
      ok(await symbole() === vorher, `Handy: Symbole oben bleiben beim Tippen (${await symbole()})`);
      ok(await s.js(() => { const r = document.querySelector("#input").getBoundingClientRect(); return r.bottom <= innerHeight && r.height > 20; }), "Handy: Eingabefeld sichtbar über der Tastatur");
      await s.zu();
    }
    await Promise.all([gruppen(false, 0, 2), gruppen(false, 1, 2), gruppen(true, 0, 2), gruppen(true, 1, 2), tippen()]);
    console.log(fehler.length ? `\n${fehler.length} von ${geprueft} Prüfungen falsch` : `ALLES OK (${geprueft} Prüfungen)`);
    ende(fehler.length ? 1 : 0);
  } catch (e) { console.log("::error::" + (e.stack || e)); try { console.log(fs.readFileSync(path.join(tmp, "hud.log"), "utf8").slice(-1500)); } catch {} ende(1); }
})();
