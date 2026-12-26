/* Fenster „Gedanken“ im echten Browser (PC und Handy): Server antwortet nicht = klare Meldung statt ewig „Lade…“, nie mehrere Abfragen gleichzeitig,
   danach Liste mit Fortschritt und Restzeit, OneDrive-Karte mit Gesamtstand, nichts ragt über den Rand.
   Aufruf: node tests/gedanken_fenster_test.js [Ordner für Bilder]   (nur Node ab 22 und Chrome, keine Pakete) */
"use strict";
const { spawn } = require("child_process"), fs = require("fs"), os = require("os"), path = require("path"), net = require("net");
const ROOT = path.join(__dirname, ".."), BILDER = process.argv[2] || "";
const CHROME = [process.env.CHROME, "/opt/pw-browsers/chromium", "/usr/bin/google-chrome", "/usr/bin/chromium", "/usr/bin/chromium-browser"].find(p => p && fs.existsSync(p) && fs.statSync(p).isFile());
const PY = process.env.PYTHON || "python3", warte = ms => new Promise(r => setTimeout(r, ms));
const fehler = []; let geprueft = 0;
const ok = (b, t) => { geprueft++; if (!b) { fehler.push(t); console.log("FEHL " + t); } };
const freierPort = () => new Promise(r => { const s = net.createServer().listen(0, "127.0.0.1", () => { const p = s.address().port; s.close(() => r(p)); }); });
async function bis(f, ms, was) { const t = Date.now(); for (;;) { try { const x = await f(); if (x) return x; } catch {} if (Date.now() - t > ms) throw new Error("Zeit abgelaufen: " + was); await warte(150); } }

function attrappe() {
  const t = Date.now() / 1000, echt = window.fetch.bind(window), json = (o, s = 200) => new Response(JSON.stringify(o), { status: s, headers: { "Content-Type": "application/json" } });
  const T = [
    { id: 9, ts: t - 340, device: "jarvis", text: "OneDrive abgleichen und lernen", files: [], status: "denkt", n: 2, count: { fertig: 1, denkt: 1 }, now: "Liest „Steuerbescheid 2025 mit sehr langem Dateinamen.pdf“ ein und lernt daraus (7/20)", fort: { pct: 30, rest: 756, art: "gemessen", text: "6 von 20 Dateien in diesem Lauf" } },
    { id: 8, ts: t - 20, device: "jarvis", text: "„Steuerbescheid 2025 mit sehr langem Dateinamen.pdf“ einlesen", files: [], status: "denkt", n: 1, count: { denkt: 1 }, now: "Zusammenfassung wird geschrieben", fort: { pct: 48, rest: 22, art: "erfahrung", text: "" } },
    { id: 7, ts: t - 9, device: "jarvis", text: "Etwas <b>Neues</b>", files: [], status: "denkt", n: 1, count: { denkt: 1 }, now: "", fort: { pct: null, rest: null, art: "offen", text: "" } },
    { id: 6, ts: t - 4000, device: "PC", text: "Vergleiche die Verträge", files: [], status: "fertig", n: 3, count: { fertig: 3 } }];
  window.__G = { modus: "haengt", offen: 0, max: 0, n: 0, post: [], od: { gelernt: 1240, offen: 3105, fehler: 7, gesamt: 4352, pct: 28, rest: 187000, laeuft: true, pausiert: false, phase: "lernen", geprueft: 4400, datei: "Steuerbescheid 2025 mit sehr langem Dateinamen.pdf", naechster: 0, je_lauf: 20, pause: 600, von_selbst: true, error: "" } };
  window.fetch = async (u, o = {}) => {
    const p = new URL(typeof u === "string" ? u : u.url, location.href).pathname;
    if (p === "/j/tasks" && (o.method || "GET") === "GET") {
      const G = window.__G; G.n++; G.offen++; G.max = Math.max(G.max, G.offen);
      try {
        if (G.modus === "haengt") await new Promise((r, j) => { G.los = r; o.signal && o.signal.addEventListener("abort", () => j(new DOMException("x", "AbortError"))); });
        if (G.modus === "kaputt") return json({ detail: "Datenbank gesperrt" }, 500);
        return json({ tasks: T, reading: [], running: 3, onedrive: G.od });
      } finally { G.offen--; }
    }
    if (/^\/j\/tasks\/\d+$/.test(p)) { const x = T.find(x => x.id === +p.split("/").pop()); return json({ ...x, thoughts: [{ id: 1, n: 1, kind: "schritt", title: "Ordner auf Änderungen prüfen", status: "fertig", started: t - 340, ended: t - 300 }, { id: 2, n: 2, kind: "schritt", title: "Dateien laden und lernen", status: "denkt", started: t - 300 }], log: [{ ts: t - 340, t: "Gestartet" }], info: "" }); }
    if (p === "/j/onedrive/sync") { window.__G.post.push(p); return json({ ok: true, msg: "" }); }
    return echt(u, o);
  };
}

(async () => {
  if (!CHROME || typeof WebSocket === "undefined") { console.log("::error::Chrome oder Node ab 22 fehlt"); process.exit(1); }
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), "hud-gedanken-")), port = await freierPort();
  fs.cpSync(path.join(ROOT, "server", "hud"), path.join(tmp, "hud"), { recursive: true });
  fs.writeFileSync(path.join(tmp, "hud", "autoupdate.flag"), "0");
  const env = Object.fromEntries(Object.entries(process.env).filter(([k]) => !/^(OPEN)?JARVIS_/.test(k)));
  const log = fs.openSync(path.join(tmp, "hud.log"), "w");
  const srv = spawn(PY, ["hud_server.py"], { cwd: path.join(tmp, "hud"), stdio: ["ignore", log, log],
    env: { ...env, HOME: tmp, USERPROFILE: tmp, HF_HUB_OFFLINE: "1", JARVIS_HUD_PORT: String(port), JARVIS_DATA_DIR: path.join(tmp, "data") } });
  const chr = spawn(CHROME, ["--headless=new", "--no-sandbox", "--disable-gpu", "--disable-dev-shm-usage", "--remote-debugging-port=0", "--no-first-run", "--user-data-dir=" + path.join(tmp, "chrome"), "about:blank"], { stdio: "ignore" });
  const ende = code => { srv.kill("SIGKILL"); chr.kill("SIGKILL"); try { fs.rmSync(tmp, { recursive: true, force: true, maxRetries: 3 }); } catch {} process.exit(code); };
  try {
    const url = `http://127.0.0.1:${port}/`;
    const zeile = await bis(() => fs.readFileSync(path.join(tmp, "chrome", "DevToolsActivePort"), "utf8").trim().split("\n"), 30000, "Chrome");
    await bis(async () => (await fetch(url)).ok, 90000, "HUD-Server");
    const ws = new WebSocket(`ws://127.0.0.1:${zeile[0]}${zeile[1]}`); await new Promise((r, j) => { ws.onopen = r; ws.onerror = j; });
    let nr = 0; const offen = new Map();
    ws.onmessage = m => { const d = JSON.parse(m.data), p = offen.get(d.id); if (p) { offen.delete(d.id); d.error ? p[1](new Error(d.error.message)) : p[0](d.result); } };
    const cdp = (method, params = {}, sessionId) => new Promise((r, j) => { const id = ++nr; offen.set(id, [r, j]); ws.send(JSON.stringify({ id, method, params, sessionId })); });
    for (const mob of [false, true]) {
      const wo = mob ? "Handy" : "PC";
      const { browserContextId } = await cdp("Target.createBrowserContext");
      const { targetId } = await cdp("Target.createTarget", { url: "about:blank", browserContextId });
      const { sessionId } = await cdp("Target.attachToTarget", { targetId, flatten: true });
      const c = (m, p) => cdp(m, p, sessionId);
      await c("Emulation.setDeviceMetricsOverride", { width: mob ? 412 : 1440, height: mob ? 830 : 900, deviceScaleFactor: BILDER ? 2 : 1, mobile: mob });
      if (mob) { await c("Emulation.setTouchEmulationEnabled", { enabled: true }); await c("Emulation.setUserAgentOverride", { userAgent: "Mozilla/5.0 (Linux; Android 14) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130 Mobile Safari/537.36" }); }
      const js = async (f, ...a) => { const r = await c("Runtime.evaluate", { expression: `(${f})(...${JSON.stringify(a)})`, awaitPromise: true, returnByValue: true });
        if (r.exceptionDetails) throw new Error(r.exceptionDetails.exception?.description || r.exceptionDetails.text); return r.result.value; };
      const bild = async n => { if (BILDER) { await warte(900); fs.mkdirSync(BILDER, { recursive: true }); fs.writeFileSync(path.join(BILDER, `${n}-${mob ? "handy" : "pc"}.png`), Buffer.from((await c("Page.captureScreenshot", { format: "png" })).data, "base64")); } };
      const info = () => js(() => document.querySelector("#th-info").textContent), liste = () => js(() => document.querySelector("#th-tasks").innerText);
      await c("Page.enable"); await c("Runtime.enable");
      await c("Page.addScriptToEvaluateOnNewDocument", { source: `(${attrappe})()` });
      await c("Page.navigate", { url });
      await bis(() => js(() => typeof HUB !== "undefined" && typeof TASKS !== "undefined" && typeof NOSCROLL !== "undefined"), 40000, "HUD geladen"); await warte(BILDER ? 9000 : 1500);
      await js(() => { SHOW.closeAll(); FRONT.clear(); TASKS.open(true); });
      ok(await bis(async () => (await info()).includes("beschäftigt"), 9000, "").catch(() => false), `${wo}: hängt der Server, steht weiter nur „${await info()}“ da`);
      await warte(2500);
      ok(await js(() => __G.max) === 1, `${wo}: ${await js(() => __G.max)} Abfragen gleichzeitig statt 1`);
      await js(() => { __G.modus = "kaputt"; __G.los && __G.los(); });
      ok(await bis(async () => (await info()).includes("Datenbank gesperrt"), 6000, "").catch(() => false), `${wo}: Serverfehler wird nicht gezeigt: ${await info()}`);
      await js(() => { __G.modus = "gut"; });
      await bis(async () => (await info()).startsWith("3 läuft"), 8000, "Liste lädt nach dem Fehler von selbst");
      const l = await liste();
      for (const x of ["1.240 von 4.352 Dateien gelernt", "3.105 warten", "28 %", "noch ca. 2 Tage", "30 % · noch ca. 13 Min. · fertig gegen", "ca. 48 % · noch ca. 20 s", "Restzeit noch unbekannt", "Etwas <b>Neues</b>"]) ok(l.includes(x), `${wo}: „${x}“ fehlt in der Liste: ${l}`);
      ok(!/undefined|NaN|null/.test(l), `${wo}: undefined/NaN in der Liste`);
      ok(await bis(() => js(() => { const e = document.querySelector("#th-detail .th-fort"); return e && !e.hidden && e.innerText.includes("6 von 20 Dateien"); }), 4000, "").catch(() => false), `${wo}: Fortschritt fehlt in den Details`);
      const breit = await js(() => { const b = document.querySelector("#th-dlg .dlg-body"), r = b.getBoundingClientRect(); return [...b.querySelectorAll("*")].filter(e => e.checkVisibility() && !e.closest("svg, .bar")).filter(e => { const q = e.getBoundingClientRect(); return q.width && (q.right > r.right + 1 || q.left < r.left - 1); }).map(e => e.className || e.tagName).slice(0, 5); });
      ok(!breit.length, `${wo}: ragt über den Rand: ${breit.join(" | ")}`);
      await bild("gedanken");
      await js(() => { Object.assign(__G.od, { laeuft: false, phase: "", datei: "", naechster: Date.now() / 1000 + 400 }); });
      ok(await bis(async () => (await liste()).includes("Kurze Pause, weiter gegen"), 5000, "").catch(() => false), `${wo}: Pause zwischen zwei Läufen nicht sichtbar`);
      await js(() => document.querySelector('#th-tasks [data-act="th-od"]').click()); await warte(400);
      ok(await js(() => __G.post.length === 1), `${wo}: „Jetzt weiterlesen“ startet den Abgleich nicht`);
      await bild("gedanken-pause");
      await cdp("Target.disposeBrowserContext", { browserContextId });
    }
  } catch (e) { fehler.push(e.message); console.log("FEHL " + e.stack); }
  console.log(fehler.length ? `${fehler.length} Fehler` : `Alles gut (${geprueft} Prüfungen)`);
  ende(fehler.length ? 1 : 0);
})();
