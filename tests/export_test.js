// Chat-Export: mit Bildern als PDF, geteilt wird nur die Datei; Kopieren nimmt nur den geschriebenen Text. Echter Browser, erfundene Inhalte.
// Aufruf: node tests/export_test.js [PDF-Ablage]   (nur Node ab 22 und Chrome, keine Pakete)
const fs = require("fs"), path = require("path"), os = require("os"), http = require("http"), { spawn } = require("child_process");
const CHROME = [process.env.CHROME, "/opt/pw-browsers/chromium", "/usr/bin/google-chrome", "/usr/bin/chromium", "/usr/bin/chromium-browser"].find(p => p && fs.existsSync(p) && fs.statSync(p).isFile());
const s = fs.readFileSync(path.join(__dirname, "..", "server", "hud", "index.html"), "utf8");
const stueck = (von, bis) => { const a = s.indexOf(von), e = s.indexOf(bis, a); if (a < 0 || e < 0) { console.log("Fehlt im HUD: " + von); process.exit(1); } return s.slice(a, e); };
const code = stueck("const nurEntwurf = ", "const jConfirm = ");
const fehler = [], ok = (c, m) => { console.log((c ? "ok   " : "FEHLT ") + m); if (!c) fehler.push(m); };
(async () => {
  const srv = http.createServer((q, a) => {
    const n = (q.url.match(/files\/(\d+)\/raw/) || [])[1];
    if (n === "1" || n === "2") { a.writeHead(200, { "Content-Type": "image/svg+xml" }); return a.end(`<svg xmlns="http://www.w3.org/2000/svg" width="900" height="1900"><rect width="900" height="1900" fill="${n === "1" ? "#cde" : "#edc"}"/><text x="60" y="200" font-size="80">Beispiel ${n}</text></svg>`); }
    if (n) { a.writeHead(404); return a.end("weg"); }
    a.writeHead(200, { "Content-Type": "text/html; charset=utf-8" }); a.end("<!doctype html><meta charset=utf-8><body>");
  });
  await new Promise(r => srv.listen(0, "127.0.0.1", r));
  const profil = fs.mkdtempSync(path.join(os.tmpdir(), "export-"));
  const chrome = spawn(CHROME, ["--headless", "--no-sandbox", "--disable-gpu", "--no-proxy-server", "--remote-debugging-port=0", `--user-data-dir=${profil}`, `http://127.0.0.1:${srv.address().port}/`], { stdio: "ignore" });
  const warte = ms => new Promise(r => setTimeout(r, ms)); let ziel = null;
  for (let i = 0; i < 150 && !ziel; i++) {
    await warte(200);
    try { const port = fs.readFileSync(path.join(profil, "DevToolsActivePort"), "utf8").split("\n")[0]; ziel = (await (await fetch(`http://127.0.0.1:${port}/json`)).json()).find(t => t.type === "page" && t.url.includes("127.0.0.1")); } catch { /* startet noch */ }
  }
  if (!ziel) { console.log("Chrome startet nicht"); process.exit(1); }
  const ws = new WebSocket(ziel.webSocketDebuggerUrl), offen = new Map(); let nr = 0;
  await new Promise((r, j) => { ws.onopen = r; ws.onerror = () => j(new Error("Keine Verbindung zu Chrome")); });
  ws.onmessage = m => { const d = JSON.parse(m.data), f = offen.get(d.id); if (f) { offen.delete(d.id); f(d); } };
  const js = async ausdruck => {
    const d = await new Promise(r => { offen.set(++nr, r); ws.send(JSON.stringify({ id: nr, method: "Runtime.evaluate", params: { expression: ausdruck, awaitPromise: true, returnByValue: true } })); });
    if (d.error || d.result.exceptionDetails) throw new Error(JSON.stringify(d.error || d.result.exceptionDetails).slice(0, 500));
    return d.result.result.value;
  };
  const p = { evaluate: (f, arg) => js(`(${f})(${JSON.stringify(arg)})`) };
  await js(`{ const x = document.createElement("script"); x.textContent = ${JSON.stringify(`var history = [], abortCtl = null, meldungen = [], toast = (t, a) => meldungen.push([t, a]);\n${code}\nwindow.nurEntwurf = nurEntwurf; window.exportChat = exportChat;`)}; document.head.append(x); }`);
  const lauf = (msgs, art) => p.evaluate(async ([msgs, art]) => {
    // „history“ ist im Browser belegt, im HUD eine eigene Liste
    Object.defineProperty(window, "history", { value: msgs, configurable: true, writable: true });
    meldungen.length = 0; const spur = []; delete window.JarvisApp;
    const lies = async f => ({ name: f.name, type: f.type, b64: btoa(String.fromCharCode(...new Uint8Array(await f.arrayBuffer()))) });
    if (art.api) {
      window.JarvisApp = { api: () => art.api, exportText: (n, t) => { spur.push(["text", n, t]); return "Download/Jarvis/" + n; }, saveFile: (n, m, b) => { spur.push(["speichern", n, m, b]); return "Download/Jarvis/" + n; } };
      if (art.api >= 28) JarvisApp.shareFile = (n, m, b) => { spur.push(["teilen", n, m, b]); return "Download/Jarvis/" + n; };
    }
    Object.defineProperty(navigator, "userAgent", { value: art.handy ? "Android" : "Windows", configurable: true });
    navigator.canShare = () => true; navigator.share = async d => { spur.push(["share", Object.keys(d), await lies(d.files[0])]); };
    const klick = HTMLAnchorElement.prototype.click; HTMLAnchorElement.prototype.click = function () { spur.push(["download", this.download]); };
    try { await exportChat(); } finally { HTMLAnchorElement.prototype.click = klick; }
    return { spur, meldungen: [...meldungen] };
  }, [msgs, art]);
  const T = "Straße, Übergröße, „Zitat“ – 5 € … 😀 👍🏽 " + "Wort ".repeat(60) + "https://beispiel.test/" + "a".repeat(200);
  const mit = [{ role: "user", time: "10:00", content: "Schau dir das an", files: [{ id: 1, name: "eins.jpg" }, { id: 2, name: "zwei.PNG" }, { id: 9, name: "weg.jpg" }, { id: 8, name: "liste.csv" }] },
    { role: "assistant", time: "10:01", via: "Testmodell", content: "**Gern**\n\n" + (T + "\n").repeat(12) }], ohne = [{ role: "user", time: "10:00", content: "Hallo" }, { role: "assistant", time: "10:01", content: "Guten Tag" }];

  let r = await lauf(mit, { api: 28 }), z = r.spur[0];
  ok(r.spur.length === 1 && z[0] === "teilen" && z[1].endsWith(".pdf") && z[2] === "application/pdf", "neue App: nur die PDF-Datei wird geteilt");
  const pdf = Buffer.from(z[3], "base64"), l = pdf.toString("latin1");
  if (process.argv[2]) fs.writeFileSync(process.argv[2], pdf);
  ok(l.startsWith("%PDF-1.4") && l.trimEnd().endsWith("%%EOF"), "PDF hat Anfang und Ende");
  const xr = +l.match(/startxref\n(\d+)/)[1], orte = [...l.slice(xr).matchAll(/^(\d{10}) 00000 n/gm)].map(m => +m[1]);
  ok(l.startsWith("xref", xr) && orte.length > 6 && orte.every((o, i) => l.startsWith(`${i + 1} 0 obj`, o)), "Verzeichnis im PDF stimmt");
  ok((l.match(/\/Filter \/DCTDecode/g) || []).length === 4, "zwei Bilder und zwei Emojis drin: " + (l.match(/\/Filter \/DCTDecode/g) || []).length);
  ok(+l.match(/\/Count (\d+)/)[1] >= 3, "mehrere Seiten");
  const text = [...l.matchAll(/<([0-9a-f]+)> Tj/g)].map(m => Buffer.from(m[1], "hex").toString("latin1")).join("\n");
  ok(text.includes("Straße, Übergröße") && text.includes("Bild nicht verfügbar") && text.includes("liste.csv") && !text.includes("**"), "Umlaute, fehlendes Bild und andere Anhänge genannt");
  ok(text.includes("Jarvis (Testmodell):"), "Modell steht an der Antwort");
  ok(r.meldungen.some(m => m[0].includes("Ein Bild ist nicht mehr da")), "fehlendes Bild wird gemeldet");
  r = await lauf(ohne, { api: 28 }); ok(r.spur.length === 1 && r.spur[0][0] === "teilen" && r.spur[0][1].endsWith(".txt") && Buffer.from(r.spur[0][3], "base64").toString("utf8").includes("Du: Hallo"), "ohne Bilder: Textdatei");
  r = await lauf(mit, { api: 27 }); ok(r.spur.length === 1 && r.spur[0][0] === "speichern" && r.spur[0][1].endsWith(".pdf"), "App von vorher: PDF speichern: " + JSON.stringify(r.spur.map(x => x.slice(0, 2))));
  r = await lauf(ohne, { api: 27 }); ok(r.spur[0][0] === "text", "App von vorher ohne Bilder: wie bisher");
  r = await lauf(mit, { api: 20 }); ok(r.spur[0][0] === "text" && r.spur[0][1].endsWith(".txt"), "alte App: Textdatei");
  r = await lauf(mit, { handy: true }); ok(r.spur[0][0] === "share" && r.spur[0][1].join() === "files" && r.spur[0][2].type === "application/pdf", "Handy-Browser: nur die Datei, kein Text dazu");
  r = await lauf(mit, {}); ok(r.spur[0][0] === "download" && r.spur[0][1].endsWith(".pdf"), "PC: Download");

  const e = t => p.evaluate(t => nurEntwurf(t), t), brief = "Hallo Tom,\n\nden Rasenmäher habe ich mir nie ausgeliehen.\n\nViele Grüße";
  ok(await e(`Hier ist der Text, Sir:\n\n---\n\n${brief}\n\n---\n\nEin Hinweis.`) === brief, "Kopieren nimmt nur den Text");
  const lang = `# Teil 1\n${brief}\n\n---\n\n${brief}\n\n---\n\n${brief}`;
  ok(await e(lang) === lang && await e("Kurz") === "Kurz", "andere Antworten werden ganz kopiert");
  ws.close(); chrome.kill(); srv.close();
  console.log(fehler.length ? "FEHLER:\n- " + fehler.join("\n- ") : "ALLES OK"); process.exit(fehler.length ? 1 : 0);
})();
