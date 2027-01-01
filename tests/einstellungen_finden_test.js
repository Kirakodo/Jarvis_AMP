/* Suche und Durchscrollen müssen dasselbe finden: In jedem Einstellungsfenster (Einstellungen, Zugangsdaten, Stimme, Designer, Werkzeuge)
   ist jedes Bedienfeld, das die Suche zeigt, auch ohne Suche zu sehen, sobald man die Abschnitte aufklappt (im Designer: im genannten Reiter).
   Aufruf: node tests/einstellungen_finden_test.js   (BILDER=ordner legt Bilder ab) */
"use strict";
const { spawn } = require("child_process"), fs = require("fs"), os = require("os"), path = require("path"), net = require("net");
const ROOT = path.join(__dirname, ".."), BILDER = process.env.BILDER, PY = process.env.PYTHON || "python3", BREITE = 384, HOEHE = 800;
const CHROME = [process.env.CHROME, "/opt/pw-browsers/chromium", "/usr/bin/google-chrome", "/usr/bin/chromium", "/usr/bin/chromium-browser"].find(p => p && fs.existsSync(p) && fs.statSync(p).isFile());
const warte = ms => new Promise(r => setTimeout(r, ms));
const freierPort = () => new Promise(r => { const s = net.createServer().listen(0, "127.0.0.1", () => { const p = s.address().port; s.close(() => r(p)); }); });
async function bis(f, ms, was) { const t = Date.now(); for (;;) { try { const x = await f(); if (x) return x; } catch {} if (Date.now() - t > ms) throw new Error("Zeit abgelaufen: " + was); await warte(100); } }
let fehl = 0; const ok = (b, was) => { if (!b) fehl++; console.log((b ? "ok   " : "FEHL ") + was); };

/* Im Browser: alle Bedienfelder eines Fensters, mit Suche und beim Durchscrollen */
function vergleiche(sel) {
  const root = document.querySelector(sel), q = root.querySelector(".set-q"), F = ".set-sec > h3, .set-sec .row label, button, input, select, textarea, summary";
  const suche = t => { q.value = t; q.dispatchEvent(new Event("input", { bubbles: true })); };
  const auf = () => { root.querySelectorAll("details").forEach(d => d.open = true); root.querySelectorAll("button[aria-expanded=false]").forEach(b => { if (b.checkVisibility() && /zeigen/.test(b.textContent)) b.click(); }); };
  const sicht = () => [...root.querySelectorAll(F)].filter(e => !e.closest(".set-tools, .ds-wo") && e.checkVisibility());
  const name = e => (e.id || e.dataset.act || e.textContent.trim().replace(/\s+/g, " ").slice(0, 50) || e.className) + " in " + (e.closest("[data-sec]")?.dataset.sec || e.closest("[data-dspane]")?.dataset.dspane || sel);
  const reiter = [...root.querySelectorAll("[data-dstab]")], gesehen = new Set(), gefunden = new Map();
  const ansehen = () => { root.querySelectorAll(".set-sec").forEach(s => { if (s.checkVisibility() && !s.classList.contains("open")) s.querySelector("h3").click(); }); auf(); sicht().forEach(e => gesehen.add(e)); };
  if (reiter.length) for (const b of reiter) { b.click(); ansehen(); } else ansehen();
  const fragen = ["a", "e", "i", "n", "r", "t", ...[...root.querySelectorAll(".set-sec > h3")].map(h => h.textContent.trim())], ohneOrt = [];
  for (const f of fragen) { suche(f); auf(); for (const e of sicht()) { if (!gefunden.has(e)) gefunden.set(e, f);
      const p = e.closest("[data-dspane]"); if (p && !p.querySelector(":scope > .ds-wo")?.checkVisibility()) ohneOrt.push(name(e)); } }
  suche("");
  return { gesehen: gesehen.size, gefunden: gefunden.size, fehlt: [...gefunden].filter(([e]) => e.isConnected && !gesehen.has(e)).map(([e, f]) => name(e) + " (Suche „" + f + "“)"), ohneOrt: [...new Set(ohneOrt)] };
}

(async () => {
  if (!CHROME || typeof WebSocket === "undefined") { console.log("::error::Chrome oder Node ab 22 fehlt"); process.exit(1); }
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), "hud-finden-")), port = await freierPort();
  fs.cpSync(path.join(ROOT, "server", "hud"), path.join(tmp, "hud"), { recursive: true });
  fs.writeFileSync(path.join(tmp, "hud", "autoupdate.flag"), "0");
  const env = Object.fromEntries(Object.entries(process.env).filter(([k]) => !/^(OPEN)?JARVIS_/.test(k)));
  const log = fs.openSync(path.join(tmp, "hud.log"), "w");
  const srv = spawn(PY, ["hud_server.py"], { cwd: path.join(tmp, "hud"), stdio: ["ignore", log, log],
    env: { ...env, HOME: tmp, USERPROFILE: tmp, HF_HUB_OFFLINE: "1", JARVIS_HUD_PORT: String(port), JARVIS_DATA_DIR: path.join(tmp, "data") } });
  const chr = spawn(CHROME, ["--headless=new", "--no-sandbox", "--disable-gpu", "--disable-dev-shm-usage", "--remote-debugging-port=0", "--use-fake-device-for-media-stream",
    "--use-fake-ui-for-media-stream", "--no-first-run", "--user-data-dir=" + path.join(tmp, "chrome"), "about:blank"], { stdio: "ignore" });
  const ende = code => { srv.kill("SIGKILL"); chr.kill("SIGKILL"); try { fs.rmSync(tmp, { recursive: true, force: true, maxRetries: 3 }); } catch {} process.exit(code); };
  try {
    const url = `http://127.0.0.1:${port}/`;
    const zeile = await bis(() => fs.readFileSync(path.join(tmp, "chrome", "DevToolsActivePort"), "utf8").trim().split("\n"), 30000, "Chrome");
    await bis(async () => (await fetch(url)).ok, 90000, "HUD-Server");
    const ws = new WebSocket(`ws://127.0.0.1:${zeile[0]}${zeile[1]}`); await new Promise((r, j) => { ws.onopen = r; ws.onerror = j; });
    let nr = 0; const offen = new Map();
    ws.onmessage = m => { const d = JSON.parse(m.data), p = offen.get(d.id); if (p) { offen.delete(d.id); d.error ? p[1](new Error(d.error.message)) : p[0](d.result); } };
    const cdp = (method, params = {}, sessionId) => new Promise((r, j) => { const id = ++nr; offen.set(id, [r, j]); ws.send(JSON.stringify({ id, method, params, sessionId })); });
    async function seite() {
      const { browserContextId } = await cdp("Target.createBrowserContext");
      const { targetId } = await cdp("Target.createTarget", { url: "about:blank", browserContextId });
      const { sessionId } = await cdp("Target.attachToTarget", { targetId, flatten: true });
      const c = (m, p) => cdp(m, p, sessionId);
      await c("Emulation.setDeviceMetricsOverride", { width: BREITE, height: HOEHE, deviceScaleFactor: BILDER ? 2 : 1, mobile: true });
      await c("Emulation.setTouchEmulationEnabled", { enabled: true });
      await c("Emulation.setUserAgentOverride", { userAgent: "Mozilla/5.0 (Linux; Android 14) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130 Mobile Safari/537.36" });
      const js = async (f, ...a) => { const r = await c("Runtime.evaluate", { expression: `(${f})(...${JSON.stringify(a)})`, awaitPromise: true, returnByValue: true });
        if (r.exceptionDetails) throw new Error(r.exceptionDetails.exception?.description || r.exceptionDetails.text); return r.result.value; };
      await c("Page.enable"); await c("Page.navigate", { url: url + "?app=1" });
      await bis(() => js(() => typeof HUB !== "undefined" && typeof NOSCROLL !== "undefined"), 60000, "HUD geladen");
      await js(() => { applyAlarms = () => {}; document.body.classList.remove("alarm-gelb", "alarm-orange", "alarm-rot"); document.getElementById("alarm-banner").hidden = true; const s = document.createElement("style"); s.textContent = "*, *::before, *::after { animation-duration: .01s !important; transition: none !important; }"; document.head.append(s); });
      await warte(2000);
      return { c, js };
    }
    const s = await seite(), { js } = s;
    const bild = async n => { if (!BILDER) return; await warte(400); fs.mkdirSync(BILDER, { recursive: true }); fs.writeFileSync(path.join(BILDER, n + ".png"), Buffer.from((await s.c("Page.captureScreenshot", { format: "png" })).data, "base64")); };
    // Zuletzt war „Alle Geräte“ gewählt (so blieb „KI auf diesem Handy“ beim Durchscrollen unsichtbar)
    await js(() => { localStorage.setItem("jarvis.setTab", "all"); }); await s.c("Page.reload"); await warte(1000);
    await bis(() => js(() => typeof SETUI !== "undefined" && typeof SETX !== "undefined" && typeof NOSCROLL !== "undefined"), 60000, "HUD geladen"); await warte(2000);
    const fenster = [["Einstellungen", ".drawer[aria-label='Einstellungen']", () => runAct("settings")], ["Zugangsdaten", "#conn-dlg", () => CONN.open(true)], ["Stimme", "#lab", () => runAct("lab")],
      ["Designer", "#ds", () => DS.open(true, "tiles")], ["Werkzeuge", "#as-dlg", () => AS.open(true)]];
    for (const [n, sel, oeffnen] of fenster) {
      await js(`() => { (${oeffnen})(); }`); await bis(() => js(x => document.querySelector(x + " .set-q")?.checkVisibility(), sel), 15000, n + " offen"); await warte(1500);
      const m = await js(vergleiche, sel);
      ok(m.gefunden > 3 && m.gesehen > 3, `${n}: ${m.gefunden} Bedienfelder über die Suche, ${m.gesehen} beim Durchscrollen`);
      ok(!m.fehlt.length, `${n}: alles aus der Suche ist auch beim Durchscrollen da` + (m.fehlt.length ? ` (${m.fehlt.length} fehlen: ${m.fehlt.slice(0, 12).join("; ")})` : ""));
      ok(!m.ohneOrt.length, `${n}: jeder Treffer sagt, in welchem Reiter er liegt` + (m.ohneOrt.length ? " " + m.ohneOrt.slice(0, 8).join("; ") : ""));
      if (n === "Einstellungen") {
        const e = await js(async () => { const w = ms => new Promise(r => setTimeout(r, ms)), dw = document.querySelector(".drawer[aria-label='Einstellungen']"), b = dw.querySelector(".drawer-body"), q = dw.querySelector(".set-q");
          const an = () => dw.querySelector("[data-settab].on").dataset.settab, k = t => dw.querySelector(`.set-bereich[data-scope="${t}"]`);
          dw.querySelectorAll(".set-sec.open > h3").forEach(h => h.click()); const r = {};
          dw.querySelector('[data-settab="all"]').click(); await w(200); r.all = an(); r.oben = Math.round(k("all").getBoundingClientRect().top - b.getBoundingClientRect().top);
          b.scrollTop = 0; await w(200); r.dev = an();
          q.value = "standort"; q.dispatchEvent(new Event("input")); r.koepfe = [...dw.querySelectorAll(".set-bereich, .set-grp")].filter(x => x.checkVisibility()).map(x => x.textContent);
          r.ohne = [...dw.querySelectorAll(".set-sec")].filter(x => x.checkVisibility()).filter(x => !k(x.dataset.scope).checkVisibility()).length; return r; });
        ok(e.all === "all" && e.oben >= 0 && e.oben < 60 && e.dev === "dev", "Reiter springen zum Bereich und folgen dem Scrollen " + JSON.stringify(e));
        ok(e.koepfe.includes("Dieses Gerät") && !e.ohne, "über jedem Treffer steht sein Bereich: " + e.koepfe.join(", ")); await bild("suche_standort");
        await js(() => { document.querySelector(".set-q-x").click(); document.querySelector('[data-settab="dev"]').click(); }); await bild("liste_oben");
        await js(() => { const b = document.querySelector(".drawer[aria-label='Einstellungen'] .drawer-body"); document.querySelector('[data-settab="all"]').click(); b.scrollTop -= 330; }); await bild("liste_uebergang");
        await js(() => { document.querySelector(".set-sec[data-sec=stimme] h3").click(); document.querySelector(".mic-grp").previousElementSibling.scrollIntoView({ block: "center" }); });
        ok(await js(() => document.querySelector(".drawer[aria-label='Einstellungen']").scrollTop === 0), "Kopf mit Suche bleibt beim Springen stehen"); await bild("feinwerte");
      }
      if (n === "Designer") { await js(() => { const q = document.querySelector("#ds .set-q"); q.value = "kreis"; q.dispatchEvent(new Event("input")); }); await bild("designer_suche");
        ok(await js(() => [...document.querySelectorAll("#ds .ds-wo")].filter(x => x.checkVisibility()).every(x => [...x.parentElement.querySelectorAll(".set-sec, .set-hit")].some(h => h.checkVisibility() && h.innerText.trim()))), "Designer: unter jedem Reiter-Namen steht ein Treffer");
        const r = await js(() => { const w = [...document.querySelectorAll("#ds .ds-wo")].find(x => x.checkVisibility()), p = w.parentElement.dataset.dspane; w.click(); return [p, document.querySelector("#ds [data-dstab].on").dataset.dstab, document.querySelector("#ds .set-q").value]; });
        ok(r[0] === r[1] && !r[2], "Designer: Antippen öffnet den Reiter des Treffers " + JSON.stringify(r));
        const f = await js(async () => { document.querySelector('#ds [data-ziel="spot"], #ds [data-ziel="pc"]').click(); await new Promise(r => setTimeout(r, 1500)); const q = document.querySelector("#ds .set-q"), ds = document.querySelector("#ds");
          q.value = "e"; q.dispatchEvent(new Event("input")); const r = [...ds.querySelectorAll("[data-dspane]")].filter(p => p.checkVisibility()).map(p => p.dataset.dspane); q.value = ""; q.dispatchEvent(new Event("input")); const z = document.querySelector('#ds [data-dspane="z"]').checkVisibility(); document.querySelector('#ds [data-ziel="handy"]').click(); return { r, z }; });
        ok(f.z && f.r.every(x => x === "z"), "Designer für ein anderes Gerät: die Suche zeigt nur dessen Einstellungen " + JSON.stringify(f)); }
      await js(() => { $("#drawer-bg").click(); SHOW.closeAll(); FRONT.clear(); if (!$("#ds").hidden) DS.open(false); });
    }
    console.log(fehl ? `\n${fehl} Fehler` : "ALLES OK"); ende(fehl ? 1 : 0);
  } catch (e) { console.log("::error::" + (e.stack || e)); ende(1); }
})();
