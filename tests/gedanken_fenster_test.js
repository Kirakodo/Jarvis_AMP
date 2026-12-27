/* Fenster „Gedanken“ im echten Browser (PC und Handy): nichts flackert, wartende Dateien sind antippbar, Server antwortet nicht = klare Meldung statt ewig „Lade…“, nie mehrere Abfragen gleichzeitig,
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
  window.__G = { lesen: [{ id: 71, ts: t - 90000, name: "Arztbrief 2024.pdf", platz: 1, rest: 45 }, { id: 72, ts: t - 80000, name: "Scan <i>2</i>.pdf", platz: 2, rest: null }], neu: null, modus: "haengt", offen: 0, max: 0, n: 0, post: [], od: { fotos: 2900, foto_an: true, foto_ki: "lokal", foto_halt: "", gelernt: 1240, offen: 3105, fehler: 7, gesamt: 4352, pct: 28, rest: 187000, laeuft: true, pausiert: false, phase: "lernen", geprueft: 4400, datei: "Steuerbescheid 2025 mit sehr langem Dateinamen.pdf", naechster: 0, je_lauf: 20, pause: 600, von_selbst: true, error: "" } };
  /* Wie bei Sven: OneDrive liest ein Bild nach dem anderen ein, alle 3 s kommt ein neuer Gedanke, der alte wird fertig */
  const S0 = { t: 0 }, bildNr = () => Math.floor((Date.now() / 1000 - S0.t) / 3);
  window.__G.einzeln = id => {
    const jetzt = Date.now() / 1000, i = id - 100, an = S0.t + i * 3, fertig = i < bildNr(), od = id === 90, name = `„20230623_${151900 + i}.jpg“ einlesen`, dauer = Math.min(3, jetzt - an);
    return { id, ts: od ? S0.t - 300 : an, ended: fertig && !od ? an + 3 : null, device: "jarvis", text: od ? "OneDrive abgleichen und lernen" : name, files: [], status: od || !fertig ? "denkt" : "fertig", n: 1, count: fertig && !od ? { fertig: 1 } : { denkt: 1 },
      now: od ? `Liest „20230623_${151900 + bildNr()}.jpg“ ein und lernt daraus` : dauer < 1.5 ? "Beginnt: Arbeitet" : "Schaut sich ein Bild an (Bild-Modell)", info: "Die Datei wird gelesen (Text, Bilder, Tabellen) und kommt ins Gedächtnis.",
      fort: od ? { pct: bildNr() * 5 % 100, rest: 600 - bildNr() * 3, art: "gemessen", text: `${bildNr()} von 20 Dateien in diesem Lauf` } : dauer < 1.5 ? { pct: 40, rest: 8, art: "erfahrung", text: "" } : { pct: 95, rest: null, art: "erfahrung", text: "dauert länger als sonst" },
      thoughts: [{ id: 1, n: 1, kind: "schritt", title: "Arbeitet", status: fertig && !od ? "fertig" : "denkt", output: fertig ? "ok" : "Bild wird angesehen", started: an, ended: fertig ? an + 3 : null }], log: [{ ts: an, t: "Gestartet" }, { ts: an, t: "Beginnt: Arbeitet" }] };
  };
  window.__G.liste = () => { S0.t = S0.t || Date.now() / 1000 - 60; const n = bildNr(), t = []; for (let i = n; i >= Math.max(0, n - 12); i--) t.push(window.__G.einzeln(100 + i)); t.splice(1, 0, window.__G.einzeln(90));
    return { tasks: t, reading: [], reading_n: 0, running: 2, onedrive: { ...window.__G.od, laeuft: true, phase: "lernen", gelernt: 1240 + n, datei: `20230623_${151900 + n}.jpg` } }; };
  /* Je Einzelbild: Wo steht jede Zeile? Hin und wieder zurück = Zittern */
  window.__G.messen = ms => new Promise(fertig => {
    const P = new Map(), t0 = performance.now(), aus = { bilder: 0, spruenge: 0, zittern: 0, max: 0, was: {} };
    const alle = () => [...document.querySelectorAll("#th-info, #th-tasks, #th-detail, #th-detail > *, #th-tasks > [data-k]")].filter(e => e.offsetParent);
    (function bild() {
      aus.bilder++; const jetzt = performance.now(), info = document.querySelector("#th-info").textContent;
      for (const e of alle()) {
        const y = Math.round(e.getBoundingClientRect().top + (e.closest("#th-tasks") && e.id !== "th-tasks" ? document.querySelector("#th-tasks").scrollTop : 0)), h = P.get(e) || []; if (!P.has(e)) P.set(e, h);
        const l = h[h.length - 1]; if (l && l.y === y) continue;
        if (l && Math.abs(l.y - y) > 1) { aus.spruenge++; aus.max = Math.max(aus.max, Math.abs(l.y - y)); const v = h[h.length - 2]; if (v && Math.abs(v.y - y) <= 1 && jetzt - l.t < 1500) { aus.zittern++; const k = e.className || e.id || e.tagName; aus.was[k] = (aus.was[k] || 0) + 1; } }
        h.push({ y, t: jetzt });
      }
      if (jetzt - t0 < ms) requestAnimationFrame(bild); else fertig(aus);
    })();
  });
  window.fetch = async (u, o = {}) => {
    const p = new URL(typeof u === "string" ? u : u.url, location.href).pathname;
    if (p === "/j/tasks" && (o.method || "GET") === "GET") {
      const G = window.__G; G.n++; G.offen++; G.max = Math.max(G.max, G.offen);
      try {
        if (G.modus === "haengt") await new Promise((r, j) => { G.los = r; o.signal && o.signal.addEventListener("abort", () => j(new DOMException("x", "AbortError"))); });
        if (G.modus === "kaputt") return json({ detail: "Datenbank gesperrt" }, 500);
        if (G.schnell) return json(G.liste());
        if (G.zaehlen) T[0].fort.pct = Math.min(99, T[0].fort.pct + 1);
        return json({ tasks: G.neu ? [G.neu, ...T] : T, reading: G.lesen, reading_n: G.lesen.length && 25, running: 3, onedrive: G.od });
      } finally { G.offen--; }
    }
    if (window.__G.schnell && /^\/j\/tasks\/\d+$/.test(p)) return json(window.__G.einzeln(+p.split("/").pop()));
    if (/^\/j\/tasks\/\d+$/.test(p)) { const x = T.find(x => x.id === +p.split("/").pop()); return json({ ...x, thoughts: [{ id: 1, n: 1, kind: "schritt", title: "Ordner auf Änderungen prüfen", status: "fertig", started: t - 340, ended: t - 300 }, { id: 2, n: 2, kind: "schritt", title: "Dateien laden und lernen", status: "denkt", started: t - 300 }], log: [{ ts: t - 340, t: "Gestartet" }], info: "" }); }
    const G = window.__G, d = p.match(/^\/j\/files\/(\d+)(\/lesen)?$/);
    if (d && d[2]) { G.post.push(p + (o.body || "")); return json({ ok: true, msg: "ok" }); }
    if (d) return json({ id: +d[1], ts: t - 90000, name: "Arztbrief 2024.pdf", size: 345678, status: "verarbeite", origin: "onedrive", how: "", summary: "" });
    if (p === "/j/onedrive/fotos") { const ki = JSON.parse(o.body).ki; window.__G.od.foto_ki = ki; window.__G.post.push(p + ki); return json({ ok: true, ki, msg: "umgestellt" }); }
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
      const info = () => js(() => document.querySelector("#th-info").textContent), liste = () => js(() => document.querySelector("#th-od").innerText + "\n" + document.querySelector("#th-tasks").innerText);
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
      for (const x of ["1.240 von 4.352 Dateien gelernt", "3.105 warten (2.900 Fotos)", "Fotos liest: deine KI (kostenlos)", "28 %", "noch ca. 2 Tage", "30 % · noch ca. 13 Min. · fertig gegen", "ca. 48 % · noch ca. 20 s", "Restzeit noch unbekannt", "Etwas <b>Neues</b>"]) ok(l.includes(x), `${wo}: „${x}“ fehlt in der Liste: ${l}`);
      ok(!/undefined|NaN|null/.test(l), `${wo}: undefined/NaN in der Liste`);
      ok(await bis(() => js(() => { const e = document.querySelector("#th-detail .th-fort"); return e && !e.hidden && e.innerText.includes("6 von 20 Dateien"); }), 4000, "").catch(() => false), `${wo}: Fortschritt fehlt in den Details`);
      const breit = await js(() => { const b = document.querySelector("#th-dlg .dlg-body"), r = b.getBoundingClientRect(); return [...b.querySelectorAll("*")].filter(e => e.checkVisibility() && !e.closest("svg, .bar")).filter(e => { const q = e.getBoundingClientRect(); return q.width && (q.right > r.right + 1 || q.left < r.left - 1); }).map(e => e.className || e.tagName).slice(0, 5); });
      ok(!breit.length, `${wo}: ragt über den Rand: ${breit.join(" | ")}`);
      await bild("gedanken");
      // Kein Flackern: dieselben Elemente bleiben über mehrere Abfragen stehen, nur Zahlen ändern sich
      await js(() => { const m = {}; document.querySelectorAll("#th-tasks > *, #th-detail .acts button, #th-detail .th-cur .dot, #th-detail .th-row").forEach((e, i) => { e.__m = i + 1; }); __G.alt = document.querySelectorAll("#th-tasks > *").length; __G.n0 = __G.n; __G.zaehlen = true; __G.pct0 = document.querySelector('#th-tasks [data-k="t9"] .fort b').textContent; });
      await bis(() => js(() => __G.n >= __G.n0 + 3), 12000, "drei weitere Abfragen"); await warte(300);
      const fl = await js(() => ({ neu: [...document.querySelectorAll("#th-tasks > *, #th-detail .acts button, #th-detail .th-cur .dot, #th-detail .th-row")].filter(e => !e.__m).map(e => e.outerHTML.slice(0, 80)), n: document.querySelectorAll("#th-tasks > *").length === __G.alt, pct: document.querySelector('#th-tasks [data-k="t9"] .fort b').textContent !== __G.pct0 }));
      ok(!fl.neu.length && fl.n, `${wo}: flackert, neu aufgebaut: ${fl.neu.join(" | ")}`); ok(fl.pct, `${wo}: Fortschritt aktualisiert sich nicht mehr`);
      // Wartende Dateien: Zeit steht da, antippen zeigt Einzelheiten, Knöpfe wirken, danach springt es auf den Gedanken
      ok(/WARTET AUFS EINLESEN/i.test(l) && l.includes("Kommt als Nächstes dran") && l.includes("noch ca. 45 s") && l.includes("Scan <i>2</i>.pdf") && l.includes("und 23 weitere"), `${wo}: wartende Dateien unvollständig: ${l.slice(0, 900)}`);
      const mitte = await js(() => { const b = document.querySelector('#th-tasks [data-k="f71"]'); b.scrollIntoView({ block: "center" }); const q = b.getBoundingClientRect(); return [q.left + q.width / 2, q.top + q.height / 2]; });
      for (const type of ["mousePressed", "mouseReleased"]) { await c("Input.dispatchMouseEvent", { type, x: mitte[0], y: mitte[1], button: "left", clickCount: 1 }); if (type === "mousePressed") await warte(2600); }  // langsam gedrückt, dazwischen eine Aktualisierung
      ok(await bis(() => js(() => { const e = document.querySelector("#th-detail"); return e.textContent.includes("Arztbrief 2024.pdf") && e.innerText.includes("338 KB") && e.innerText.includes("aus OneDrive") && !!document.querySelector('#th-tasks [data-k="f71"].sel'); }), 5000, "").catch(() => false), `${wo}: wartende Datei lässt sich nicht antippen: ${await js(() => document.querySelector("#th-detail").innerText)}`);
      await warte(700); await bild("gedanken-datei");
      for (const a of ["th-lesen", "th-lesen-aus"]) { await js(a => document.querySelector(`#th-detail [data-act="${a}"]`).click(), a); await warte(300); }
      ok(await js(() => JSON.stringify(__G.post)) === JSON.stringify(["/j/files/71/lesen{}", '/j/files/71/lesen{"stopp":true}']), `${wo}: Knöpfe der Datei: ${await js(() => JSON.stringify(__G.post))}`);
      await js(() => { __G.post.length = 0; __G.lesen = []; __G.neu = { id: 8, ts: Date.now() / 1000, device: "jarvis", text: "Gelesen", files: [], status: "denkt", n: 1, count: { denkt: 1 }, now: "", datei: 71, fort: { pct: null, rest: null, art: "offen", text: "" } }; });
      ok(await bis(() => js(() => TASKS.datei === 0 && TASKS.sel === 8), 6000, "").catch(() => false), `${wo}: springt nicht auf den Gedanken der Datei`);
      await js(() => { __G.neu = null; });
      await js(() => { Object.assign(__G.od, { laeuft: false, phase: "", datei: "", naechster: Date.now() / 1000 + 400 }); });
      ok(await bis(async () => (await liste()).includes("Kurze Pause, weiter gegen"), 5000, "").catch(() => false), `${wo}: Pause zwischen zwei Läufen nicht sichtbar`);
      await js(() => document.querySelector('#th-od [data-act="th-od"]').click()); await warte(400);
      ok(await js(() => __G.post.length === 1), `${wo}: „Jetzt weiterlesen“ startet den Abgleich nicht`);
      await bild("gedanken-pause");
      // Welche KI liest die Fotos? Erst nach Rückfrage auf Internet-KI, zurück ohne
      await js(() => { __G.post.length = 0; document.querySelector('#th-od [data-act="th-od-ki"]').click(); }); await warte(300);
      const frage = await js(() => { const t = document.querySelector(".jd-text")?.textContent || ""; document.querySelector(".jd-ok")?.click(); return t; });
      ok(await bis(async () => (await liste()).includes("auch Internet-KI"), 5000, "").catch(() => false) && frage.includes("Geld kosten"), `${wo}: Umstellen auf Internet-KI (mit Rückfrage) geht nicht`);
      await js(() => { document.querySelector('#th-od [data-act="th-od-ki"]').click(); });
      ok(await bis(async () => (await liste()).includes("deine KI (kostenlos)"), 5000, "").catch(() => false) && await js(() => !document.querySelector(".jd-bg") && __G.post.join() === "/j/onedrive/fotosnetz,/j/onedrive/fotoslokal"), `${wo}: Zurück auf die eigene KI geht nicht`);
      await js(() => { __G.od.foto_halt = "Auf deinem Server ist noch kein Modell geladen"; });
      ok(await bis(async () => (await liste()).includes("Fotos warten: Auf deinem Server"), 5000, "").catch(() => false), `${wo}: Grund, warum Fotos warten, fehlt`);
      await js(() => { __G.od.foto_halt = ""; });
      // Schnell wechselnde Aufträge, Einzelheiten offen (Svens Video vom 27.12.: alles unter dem Titel sprang alle 2 s hoch und zurück)
      for (const [fall, id] of [["fertiger Gedanke", 105], ["laufender Gedanke", 90]]) {
        await js(id => { __G.schnell = true; TASKS.datei = 0; TASKS.sel = id; TASKS.load(); }, id);
        await bis(() => js(id => document.querySelector("#th-detail")._id === id, id), 6000, "Einzelheiten"); await warte(1500);
        const z = await js(() => __G.messen(9000)); console.log(`${wo}, ${fall}: ${JSON.stringify(z)}`);
        ok(z.bilder > 100 && !z.zittern, `${wo}: zittert (${fall}): ${JSON.stringify(z)}`);
      }
      // Gesamtstand bleibt sichtbar, egal wie weit Liste und Fenster gescrollt sind (im Video war die Karte aus der Liste gerutscht)
      const sicht = await js(async () => {
        const b = document.querySelector("#th-dlg .dlg-body"), aus = [];
        for (const y of [0, 9999]) {
          b.scrollTop = y; document.querySelector("#th-tasks").scrollTop = y; await new Promise(r => setTimeout(r, 200));
          const e = document.querySelector("#th-od .fort"), q = e.getBoundingClientRect(), o = document.elementFromPoint(q.left + 10, q.top + q.height / 2);
          aus.push(!!o && e.contains(o));
        }
        return aus;
      });
      ok(sicht.every(Boolean), `${wo}: OneDrive-Gesamtstand beim Scrollen verdeckt: ${sicht}`);
      await bild("gedanken-schnell");
      // Gilt für jedes Fenster: Statuszeile, die laufend neu geschrieben wird, bleibt in jedem Einzelbild gleich hoch (auch wenn der Text kürzer wird)
      const hoehen = await js(() => new Promise(r => {
        const e = document.createElement("div"); e.className = "hint"; document.querySelector("#th-detail").prepend(e); const h = new Set(); let n = 0;
        const uhr = setInterval(() => { e.textContent = `Gestartet 27.12.26, 00:55:${n % 2 ? "28" : "2"} · von selbst${n % 2 ? " mit einem langen Zusatz dahinter" : ""} · läuft seit ${n++} s`; }, 90);
        setTimeout(function los() { let b = 0; (function f() { h.add(Math.round(e.getBoundingClientRect().height)); if (b++ < 90) requestAnimationFrame(f); else { clearInterval(uhr); e.remove(); r([...h]); } })(); }, 300);
      }));
      ok(hoehen.length === 1 && hoehen[0] > 40, `${wo}: Statuszeile springt zwischen Höhen ${hoehen}`);
      await cdp("Target.disposeBrowserContext", { browserContextId });
    }
  } catch (e) { fehler.push(e.message); console.log("FEHL " + e.stack); }
  console.log(fehler.length ? `${fehler.length} Fehler` : `Alles gut (${geprueft} Prüfungen)`);
  ende(fehler.length ? 1 : 0);
})();
