/* Bedienung am Handy (Sven 30.12.: „Prüfe überall immer, ob das Einstellen und die Bedienung auch auf dem Handy gut ist“).
   Startet das HUD und Chrome in Handy-Größe, öffnet jede Funktion aus dem Menü mit allen Reitern und jeden Einstellungs-Abschnitt
   und misst jedes Bedienfeld: erreichbar (nicht hinter dem Rand), groß genug für den Finger, nicht verdeckt, Text nicht abgeschnitten,
   Eingaben breit genug. Neue Funktionen im Menü werden von selbst mitgeprüft.
   Knöpfe zu klein? <style id="tk-finger"> in index.html ist die Regel für alle Fenster.
   Aufruf: node tests/handy_bedienung_test.js            (wie fenster_browser_test.js: nur Node ab 22 und Chrome)
           BILDER=ordner NUR=amp,diag node tests/…       (Bilder je Ansicht, nur einzelne Funktionen)
           BREITE=360 node tests/…                       (schmales Handy) */
"use strict";
const { spawn } = require("child_process"), fs = require("fs"), os = require("os"), path = require("path"), net = require("net");
const ROOT = path.join(__dirname, "..");
const CHROME = [process.env.CHROME, "/opt/pw-browsers/chromium", "/usr/bin/google-chrome", "/usr/bin/chromium", "/usr/bin/chromium-browser"].find(p => p && fs.existsSync(p) && fs.statSync(p).isFile());
const PY = process.env.PYTHON || "python3", BILDER = process.env.BILDER, NUR = (process.env.NUR || "").split(",").filter(Boolean);
const BREITE = +process.env.BREITE || 384, HOEHE = 800, SEITEN = +process.env.SEITEN || 4;
const warte = ms => new Promise(r => setTimeout(r, ms));
const freierPort = () => new Promise(r => { const s = net.createServer().listen(0, "127.0.0.1", () => { const p = s.address().port; s.close(() => r(p)); }); });
async function bis(f, ms, was) { const t = Date.now(); for (;;) { try { const x = await f(); if (x) return x; } catch {} if (Date.now() - t > ms) throw new Error("Zeit abgelaufen: " + was); await warte(150); } }

/* Läuft im Browser: misst alle Bedienfelder des obersten Fensters (auch in der eigenen Server-Seite darin) */
function messen() {
  const MIN = 36, aus = [];
  document.querySelectorAll(".toast .tp").forEach(t => t.remove());   // Meldungen verschwinden von selbst
  const wand = document.getElementById("wall-bar"), oben = wand?.checkVisibility() ? wand : document.elementFromPoint(innerWidth / 2, 300)?.closest("section.dlg, section.lab, aside.drawer, #ds, #kg, #s3, #wb, #hub-pop, .sw, .m-sheet, #grid") || document.getElementById("grid");
  const fr = [...oben.querySelectorAll("iframe")].find(f => { try { return f.checkVisibility() && f.contentDocument?.body?.children.length; } catch { return false; } });
  const lauf = (wurzel, D, W) => {
    const sicht = e => e.checkVisibility({ visibilityProperty: true, opacityProperty: true }) && e.getBoundingClientRect().width > 0;
    const Q = 'button, a[href], input:not([type=hidden]), select, textarea, summary, [role=button], [role=tab], [role=switch], [role=slider]';
    const name = e => { const t = (e.getAttribute("aria-label") || e.innerText || e.title || e.placeholder || e.id || "").trim().replace(/\s+/g, " ").slice(0, 34);
      return `${e.tagName.toLowerCase()}${e.type && e.tagName === "INPUT" ? ":" + e.type : ""}${e.id ? "#" + e.id : ""}${typeof e.className === "string" && e.className ? "." + e.className.trim().split(/\s+/).slice(0, 2).join(".") : ""} „${t}“`; };
    const melde = (art, e, mehr) => { const p = e.parentElement; aus.push({ art, was: name(e), in: (p?.id ? "#" + p.id : "") + "." + (typeof p?.className === "string" ? p.className.split(" ")[0] : ""), mehr }); };
    // Seitwärts-Leiste, in der man wischen kann (dann darf etwas rechts hinausragen)
    const wischbar = (e, achse) => { for (let p = e.parentElement; p && p !== D.documentElement; p = p.parentElement) { const s = W.getComputedStyle(p); if (achse === "x" ? /auto|scroll/.test(s.overflowX) && p.scrollWidth > p.clientWidth : /auto|scroll/.test(s.overflowY) && p.scrollHeight > p.clientHeight) return p; if (p === wurzel) break; } return null; };
    const rolle = e => { for (let p = e; p && p !== D.documentElement; p = p.parentElement) { const s = W.getComputedStyle(p); if (s.position === "sticky" || s.position === "fixed" || (p !== e && /auto|scroll/.test(s.overflowY + s.overflowX))) return p; } return null; };
    const alle = [...wurzel.querySelectorAll(Q)].filter(e => sicht(e) && !e.disabled && !e.closest("svg, [inert]"));
    for (const e of alle) {
      let r = e.getBoundingClientRect(); if (r.width < 2 && r.height < 2) continue;   // Vorlese-/Dateifelder ohne Fläche
      if (e.type === "file" && W.getComputedStyle(e).opacity === "0") continue;
      const lab = e.matches("input") && /checkbox|radio/.test(e.type) ? e.closest("label") || (e.id && D.querySelector(`label[for="${CSS.escape(e.id)}"]`)) : null;
      e.scrollIntoView({ block: "center", inline: "center" }); r = e.getBoundingClientRect();
      let mx = r.left + r.width / 2, my = r.top + r.height / 2;
      if (r.right > W.innerWidth + 1.5 || r.left < -1.5) { if (!(wischbar(e, "x") && r.width > W.innerWidth)) { melde("hinter dem Rand", e, `${Math.round(r.left)}–${Math.round(r.right)} von ${W.innerWidth}`); continue; } }
      if (my < 0 || my > W.innerHeight) { melde("nicht erreichbar", e, `oben ${Math.round(r.top)}`); continue; }
      // Von einem Kasten mit festem Rand abgeschnitten (sieht man, kann man aber nicht hinwischen)
      for (let p = e.parentElement; p && p !== D.body; p = p.parentElement) { const s = W.getComputedStyle(p); if (s.position === "fixed") break; if (s.overflowX === "visible") continue; const q = p.getBoundingClientRect();
        if (q.width > 20 && (r.right > q.right + 6 || r.left < q.left - 6) && r.width <= q.width && !e.matches(".rst-k")) { melde("abgeschnitten", e, `${Math.round(r.left)}–${Math.round(r.right)}, Kasten ${Math.round(q.left)}–${Math.round(q.right)}`); break; } if (/auto|scroll/.test(s.overflowX) && p.scrollWidth > p.clientWidth) break; }
      const treffer = () => D.elementFromPoint(Math.min(W.innerWidth - 1, Math.max(0, mx)), my);
      let h = treffer();
      // Unter einer mitlaufenden Leiste/Vorschau? Dann zählt, ob es sich darunter hervorscrollen lässt
      for (const block of ["end", "mitte", "start"]) if (h && h !== e && !e.contains(h) && !h.contains(e) && !lab?.contains(h) && !h.closest("label")?.contains(e)) { if (block === "mitte") { const k = wischbar(e, "y"); if (k) k.scrollTop += 60; } else e.scrollIntoView({ block, inline: "center" }); r = e.getBoundingClientRect(); mx = r.left + r.width / 2; my = r.top + r.height / 2; h = treffer(); }
      if (h && h !== e && !e.contains(h) && !h.contains(e) && !(lab && (lab === h || lab.contains(h))) && !(h.closest("label") && h.closest("label").contains(e))) { if (D.documentElement.contains(h)) melde("verdeckt", e, "von " + name(h)); }
      // Tippfläche: das Feld selbst, bei Häkchen auch die Beschriftung; unsichtbar vergrößerte Flächen (::after) zählen
      const trifft = (x, y) => { const t = D.elementFromPoint(x, y); return !!t && (t === e || e.contains(t) || !!(lab && lab.contains(t))); };
      const reich = (dx, dy) => { let n = 0; while (n < 24 && trifft(mx + dx * (n + 1), my + dy * (n + 1))) n++; return n; };
      const fh = Math.max(r.height, reich(0, -1) + reich(0, 1) + 1), fb = Math.max(r.width, reich(-1, 0) + reich(1, 0) + 1);
      // .rst-k: Elemente auf der Vorschau des runden Displays liegen, wo sie am Gerät liegen (auch über die Liste wählbar)
      const imText = e.tagName === "A" && W.getComputedStyle(e).display === "inline";
      if (!imText && e.type !== "range" && !e.matches(".rst-k") && (fh < MIN || fb < Math.min(MIN, 30))) melde("zu klein", e, `${Math.round(fb)}×${Math.round(fh)}`);
      if (e.type === "range" && r.width < 110) melde("Regler zu kurz", e, `${Math.round(r.width)}`);
      if (e.matches("input:not([type=checkbox]):not([type=radio]):not([type=range]):not([type=color]):not([type=number]):not([type=time]):not([type=file]), textarea") && r.width < 110) e.placeholder !== "Port" && melde("Feld zu schmal", e, `${Math.round(r.width)}`);
      if (e.matches("button, a") && (e.innerText || "").trim()) { const s = W.getComputedStyle(e);
        const tw = D.createTreeWalker(e, 4); let raus = false; for (let n; (n = tw.nextNode());) if (n.data.trim() && W.getComputedStyle(n.parentElement).textOverflow !== "ellipsis") { const g = D.createRange(); g.selectNodeContents(n); const q = g.getBoundingClientRect(), b = e.getBoundingClientRect(); if (q.width > 1 && (q.right > b.right + 2 || q.left < b.left - 2)) raus = true; }
        if (raus && s.display !== "inline") melde("Text ragt heraus", e, `${e.scrollWidth} in ${e.clientWidth}`);
        if (e.scrollHeight > e.clientHeight + 6 && s.overflowY !== "visible") melde("Text abgeschnitten", e, `${e.scrollHeight} in ${e.clientHeight}`);
        if (parseFloat(s.fontSize) && parseFloat(s.fontSize) < 10.5) melde("Schrift zu klein", e, s.fontSize); }
    }
    // Was in einem zu breiten Kasten rechts übersteht (Element oder langes Wort)
    const zuWeit = k => { k.scrollLeft = 0; const re = k.getBoundingClientRect().left + k.clientWidth, tw = D.createTreeWalker(k, 5), g = D.createRange(); let was = "?";
      for (let n; (n = tw.nextNode());) { const t = n.nodeType === 3, el = t ? n.parentElement : n; if (t) g.selectNodeContents(n); if ((t ? g : n).getBoundingClientRect().right > re + 2 && el.checkVisibility()) { const w = wischbar(el, "x"); if (!w || w === k || w === D.body) was = name(el); } }
      return was; };
    // Überlappende Bedienfelder
    const kasten = alle.map(e => [e, e.getBoundingClientRect()]);
    for (let i = 0; i < kasten.length; i++) for (let k = i + 1; k < Math.min(kasten.length, i + 12); k++) { const [a, ra] = kasten[i], [b, rb] = kasten[k]; if (a.contains(b) || b.contains(a) || rolle(a) !== rolle(b)) continue;
      const x = Math.min(ra.right, rb.right) - Math.max(ra.left, rb.left), y = Math.min(ra.bottom, rb.bottom) - Math.max(ra.top, rb.top); if (x > 6 && y > 6) melde("überlappt", a, "mit " + name(b)); }
    // Inhalt breiter als das Fenster
    for (const e of wurzel.querySelectorAll("*")) { if (!sicht(e) || e.closest("svg")) continue; const r = e.getBoundingClientRect(); if (r.width > W.innerWidth + 2 && !wischbar(e, "x") && !e.matches("canvas, img, video, iframe") && !e.closest("canvas, [aria-hidden=true]")) { const s = W.getComputedStyle(e); let kurz = false; for (let p = e; p && p !== wurzel; p = p.parentElement) kurz ||= W.getComputedStyle(p).textOverflow === "ellipsis";
      if (!kurz && s.position !== "absolute" && s.position !== "fixed" && e.innerText?.trim()) { melde("breiter als das Handy", e, `${Math.round(r.width)}`); break; } } }
    // Senkrechte Liste, deren Inhalt rechts übersteht (seitwärts wischen ist dort gesperrt, Knöpfe rechts wären abgeschnitten)
    for (const e of wurzel.querySelectorAll("*")) { if (e.matches("textarea, pre, code, select, table, input") || !sicht(e)) continue; const s = W.getComputedStyle(e);
      if (/auto|scroll|hidden/.test(s.overflowX) && /auto|scroll/.test(s.overflowY) && e.scrollHeight > e.clientHeight + 4 && e.scrollWidth > e.clientWidth + 4) {
        aus.push({ art: "Liste breiter als ihr Kasten", was: name(e).split(" „")[0], in: "", mehr: `${e.scrollWidth} in ${e.clientWidth}, wegen ${zuWeit(e)}` }); } }
    // Eigene Server-Seite lässt sich seitwärts schieben
    if (W !== window && D.documentElement.scrollWidth > W.innerWidth + 2) aus.push({ art: "Seite breiter als das Handy", was: W.location.pathname, in: "", mehr: `${D.documentElement.scrollWidth} von ${W.innerWidth}, wegen ${zuWeit(D.documentElement)}` });
    return alle.length;
  };
  const n = fr ? lauf(fr.contentDocument.body, fr.contentDocument, fr.contentWindow) : lauf(oben, document, window);
  return { wo: oben.id || oben.className, n, aus };
}
/* Reiter innerhalb des Fensters (nicht die Gruppen-Reiter): Liste, bzw. einen antippen */
function reiter(i) {
  const oben = document.elementFromPoint(innerWidth / 2, 300)?.closest("section.dlg, section.lab, aside.drawer, #ds, #kg, #s3, #wb, .sw"); if (!oben) return [];
  const fr = [...oben.querySelectorAll("iframe")].find(f => { try { return f.checkVisibility() && f.contentDocument?.body?.children.length; } catch { return false; } }), w = fr ? fr.contentDocument : oben;
  const l = [...w.querySelectorAll(':is([class*="tabs"], [role=tablist], nav):not(.hub-tabs) button')].filter(b => b.checkVisibility() && !b.disabled && !b.closest(".hub-tabs"));
  if (i === undefined) return l.map(b => b.innerText.trim().replace(/\s+/g, " "));
  if (l[i]) l[i].click(); return l[i] ? l[i].innerText.trim().replace(/\s+/g, " ") : null;
}

(async () => {
  if (!CHROME || typeof WebSocket === "undefined") { console.log("::error::Chrome oder Node ab 22 fehlt"); process.exit(1); }
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), "hud-bedien-")), port = await freierPort();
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
    const funde = []; let felder = 0, ansichten = 0;
    async function pruefe(s, wo) {
      if (BILDER) { await s.js(() => { for (const e of document.querySelectorAll(".dlg-body, .drawer-body, .ds-body, .lab-body")) e.scrollTop = 0; }); await bild(s, wo); }
      const m = await s.js(messen); felder += m.n; ansichten++;
      for (const f of m.aus) funde.push({ wo, ...f });
    }
    async function bild(s, wo) { const b = await s.c("Page.captureScreenshot", { format: "png" }); fs.mkdirSync(BILDER, { recursive: true }); fs.writeFileSync(path.join(BILDER, wo.replace(/[^\wäöüÄÖÜß-]+/g, "_").slice(0, 80) + ".png"), Buffer.from(b.data, "base64")); }
    const zu = s => s.js(() => { document.querySelector('[data-wl="close"]')?.checkVisibility() && document.querySelector('[data-wl="close"]').click(); $("#drawer-bg").click(); document.querySelectorAll(".toast .tp").forEach(t => t.remove()); SHOW.closeAll(); FRONT.clear(); const p = document.getElementById("hub-pop"); if (p) p.hidden = true; document.querySelectorAll(".jd-cancel").forEach(b => b.click()); });

    async function funktion(s, a) {
      await zu(s); await s.js(id => { runAct(id); }, a.id); await warte(1400);
      await pruefe(s, a.n);
      const l = await s.js(reiter); if (l.length > 30) return;
      const gesehen = new Set();
      for (let i = 0; i < 40; i++) {
        const j = await s.js(reiter), n = j.findIndex((t, k) => t && !gesehen.has(t) ); if (n < 0) break;
        gesehen.add(j[n]); await s.js(reiter, n); await warte(700); await pruefe(s, `${a.n} › ${j[n]}`);
      }
    }
    async function einstellungen(s, bereich) {
      await zu(s); await s.js(() => { runAct("settings"); }); await warte(500);
      await s.js(b => { document.querySelector(`[data-settab="${b}"]`).click(); }, bereich); await warte(400);
      const secs = await s.js(b => [...document.querySelectorAll(`.drawer .set-sec[data-scope="${b}"]`)].map(e => e.dataset.sec), bereich);
      for (const k of secs) {
        const t = await s.js(k => { const e = document.querySelector(`.drawer .set-sec[data-sec="${k}"]`); if (!e.checkVisibility()) return null; document.querySelectorAll(".drawer .set-sec.open > h3").forEach(h => { if (h.parentElement !== e) h.click(); }); if (!e.classList.contains("open")) e.querySelector("h3").click(); return e.querySelector("h3").innerText.trim(); }, k);
        if (!t) continue; await warte(500);
        if (BILDER) await s.js(k => { document.querySelector(`.drawer .set-sec[data-sec="${k}"]`).scrollIntoView(); }, k);
        if (BILDER) await bild(s, `Einstellungen_${bereich}_${t}`);
        const m = await s.js(messen); felder += m.n; ansichten++;
        for (const f of m.aus) funde.push({ wo: `Einstellungen › ${t}`, ...f });
      }
    }
    const s0 = await seite();
    const acts = (await s0.js(() => ACTS.filter(a => !a.hub).map(a => ({ id: a.id, n: a.n })))).filter(a => !["settings", "listen", "screen"].includes(a.id));
    const arbeit = [];
    for (const a of acts) if (!NUR.length || NUR.includes(a.id)) arbeit.push([a.n, s => funktion(s, a)]);
    for (const b of ["dev", "all"]) if (!NUR.length || NUR.includes("settings")) arbeit.push(["Einstellungen " + b, s => einstellungen(s, b)]);
    if (!NUR.length || NUR.includes("haupt")) arbeit.unshift(["Hauptansichten", async s => { for (const t of ["core", "tiles", "chat"]) { await zu(s); await s.js(t => { setMobileTab(t); }, t); await warte(800); await pruefe(s, "Hauptansicht " + t); }
      await s.js(() => { setMobileTab("more"); }); await warte(500); await pruefe(s, "Menü Mehr"); }]);
    // Antwortet der Server langsam, darf die Monitorwand nicht nachträglich über der nächsten Funktion aufgehen
    if (!NUR.length || NUR.includes("wall")) arbeit.push(["Monitorwand, langsamer Server", async s => { await zu(s);
      await s.js(() => { const f = window.fetch; window.fetch = async (u, ...a) => { if (String(u).startsWith("/j/sim")) await new Promise(r => setTimeout(r, 1500)); return f(u, ...a); }; window._f0 = f; runAct("wall"); });
      await warte(300); await s.js(() => { runAct("assist"); }); await warte(2800);
      const offen = await s.js(() => !document.getElementById("wall-bar").hidden); await s.js(() => { window.fetch = window._f0; }); await zu(s);
      if (offen) funde.push({ wo: "Monitorwand", art: "zu spät auf", was: "liegt über der nächsten Funktion", in: "#wall-bar", mehr: "" }); }]);
    const arbeiter = async (s) => { for (;;) { const w = arbeit.shift(); if (!w) return; let uhr; const t0 = Date.now();
      try { await Promise.race([w[1](s), new Promise((_, j) => { uhr = setTimeout(() => j(new Error("hängt länger als 2 Min.")), 120000); })]); } catch (e) { funde.push({ wo: w[0], art: "Fehler im Test", was: String(e.message || e).slice(0, 200), in: "", mehr: "" }); s = await seite(); }
      clearTimeout(uhr); if (process.env.ZEIT) console.log(`${((Date.now() - t0) / 1000).toFixed(0)} s ${w[0]}`); } };
    const weitere = await Promise.all(Array.from({ length: Math.min(SEITEN, arbeit.length) - 1 }, seite));
    await Promise.all([s0, ...weitere].map(arbeiter));
    // gleiche Funde nur einmal
    const eindeutig = new Map(); for (const f of funde) { const k = f.art + f.was + f.in; if (eindeutig.has(k)) eindeutig.get(k).n++; else eindeutig.set(k, { ...f, n: 1 }); }
    const l = [...eindeutig.values()].sort((a, b) => a.art.localeCompare(b.art) || a.wo.localeCompare(b.wo));
    for (const f of l) console.log(`FEHL ${f.art}: ${f.wo}: ${f.was} in ${f.in} (${f.mehr})${f.n > 1 ? ` ×${f.n}` : ""}`);
    console.log(l.length ? `\n${l.length} Bedienfelder am Handy nicht gut (${felder} geprüft, ${ansichten} Ansichten)` : `ALLES OK (${felder} Bedienfelder in ${ansichten} Ansichten)`);
    ende(l.length ? 1 : 0);
  } catch (e) { console.log("::error::" + (e.stack || e)); try { console.log(fs.readFileSync(path.join(tmp, "hud.log"), "utf8").slice(-1500)); } catch {} ende(1); }
})();
