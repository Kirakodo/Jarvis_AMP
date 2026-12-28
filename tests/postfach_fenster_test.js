/* Fenster „Postfach“ (Gruppe Kommunikation) im echten Browser, PC und Handy, gegen den echten HUD-Server mit nachgebauten Postfächern:
   Ordner, Liste, Lesen, HTML-Mail ohne Skripte und ohne Netz-Bilder, Verschieben + Rückgängig, Mehrfachauswahl, Suche, Antworten mit Anhang, Entwurf, Zurück.
   Aufruf: node tests/postfach_fenster_test.js [Ordner für Bilder]   (nur Node ab 22, Python mit den HUD-Paketen und Chrome) */
"use strict";
const { spawn } = require("child_process"), fs = require("fs"), os = require("os"), path = require("path"), net = require("net");
const ROOT = path.join(__dirname, ".."), BILDER = process.argv[2] || "";
const CHROME = [process.env.CHROME, "/opt/pw-browsers/chromium", "/usr/bin/google-chrome", "/usr/bin/chromium", "/usr/bin/chromium-browser"].find(p => p && fs.existsSync(p) && fs.statSync(p).isFile());
const PY = process.env.PYTHON || "python3";
const warte = ms => new Promise(r => setTimeout(r, ms));
const fehler = []; let geprueft = 0;
const ok = (b, t) => { geprueft++; if (!b) { fehler.push(t); console.log("FEHL " + t); } };
const freierPort = () => new Promise(r => { const s = net.createServer().listen(0, "127.0.0.1", () => { const p = s.address().port; s.close(() => r(p)); }); });
async function bis(f, ms, was) { const t = Date.now(); for (;;) { try { const x = await f(); if (x) return x; } catch {} if (Date.now() - t > ms) throw new Error("Zeit abgelaufen: " + was); await warte(120); } }

(async () => {
  if (!CHROME || typeof WebSocket === "undefined") { console.log("::error::Chrome oder Node ab 22 fehlt"); process.exit(1); }
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), "hud-pfenster-"));
  const env = Object.fromEntries(Object.entries(process.env).filter(([k]) => !/^(OPEN)?JARVIS_/.test(k)));
  const chr = spawn(CHROME, ["--headless=new", "--no-sandbox", "--disable-gpu", "--disable-dev-shm-usage", "--remote-debugging-port=0", "--no-first-run", "--user-data-dir=" + path.join(tmp, "chrome"), "about:blank"], { stdio: "ignore" });
  let srv = null;
  const ende = code => { if (srv) srv.kill("SIGKILL"); chr.kill("SIGKILL"); try { fs.rmSync(tmp, { recursive: true, force: true, maxRetries: 3 }); } catch {} process.exit(code); };
  try {
    const zeile = await bis(() => fs.readFileSync(path.join(tmp, "chrome", "DevToolsActivePort"), "utf8").trim().split("\n"), 30000, "Chrome");
    const ws = new WebSocket(`ws://127.0.0.1:${zeile[0]}${zeile[1]}`); await new Promise((r, j) => { ws.onopen = r; ws.onerror = j; });
    let nr = 0; const offen = new Map(), krach = [], fremd = [];
    ws.onmessage = m => { const d = JSON.parse(m.data), p = offen.get(d.id); if (d.method === "Runtime.exceptionThrown") krach.push(d.params.exceptionDetails.exception?.description || d.params.exceptionDetails.text);
      if (d.method === "Network.requestWillBeSent" && /^https?:\/\/[^/]*(example\.net|boese)/.test(d.params.request.url)) fremd.push(d.params.request.url);
      if (p) { offen.delete(d.id); d.error ? p[1](new Error(d.error.message)) : p[0](d.result); } };
    const cdp = (method, params = {}, sessionId) => new Promise((r, j) => { const id = ++nr; offen.set(id, [r, j]); ws.send(JSON.stringify({ id, method, params, sessionId })); });

    for (const mob of [false, true]) {
      const wo = mob ? "Handy" : "PC", port = await freierPort(), hud = path.join(tmp, "hud" + port), url = `http://127.0.0.1:${port}/`;
      if (srv) srv.kill("SIGKILL");
      fs.cpSync(path.join(ROOT, "server", "hud"), hud, { recursive: true }); fs.writeFileSync(path.join(hud, "autoupdate.flag"), "0");
      const log = fs.openSync(path.join(tmp, "hud.log"), "w");
      srv = spawn(PY, [path.join(__dirname, "postfach_hud.py"), hud, String(port)], { stdio: ["ignore", log, log], env: { ...env, HOME: tmp, USERPROFILE: tmp, HF_HUB_OFFLINE: "1", JARVIS_DATA_DIR: path.join(tmp, "data" + port) } });
      await bis(async () => (await fetch(url)).ok, 90000, "HUD-Server").catch(e => { console.log(fs.readFileSync(path.join(tmp, "hud.log"), "utf8").slice(-3000)); throw e; });
      const { browserContextId } = await cdp("Target.createBrowserContext");
      const { targetId } = await cdp("Target.createTarget", { url: "about:blank", browserContextId });
      const { sessionId } = await cdp("Target.attachToTarget", { targetId, flatten: true });
      const c = (m, p) => cdp(m, p, sessionId);
      await c("Emulation.setDeviceMetricsOverride", { width: mob ? 412 : 1440, height: mob ? 830 : 900, deviceScaleFactor: BILDER ? 2 : 1, mobile: mob });
      if (mob) { await c("Emulation.setTouchEmulationEnabled", { enabled: true }); await c("Emulation.setUserAgentOverride", { userAgent: "Mozilla/5.0 (Linux; Android 14) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130 Mobile Safari/537.36" }); }
      const js = async (f, ...a) => { const r = await c("Runtime.evaluate", { expression: `(${f})(...${JSON.stringify(a)})`, awaitPromise: true, returnByValue: true });
        if (r.exceptionDetails) throw new Error(r.exceptionDetails.exception?.description || r.exceptionDetails.text); return r.result.value; };
      const bild = async n => { if (BILDER) { await warte(700); fs.mkdirSync(BILDER, { recursive: true }); fs.writeFileSync(path.join(BILDER, `${n}-${mob ? "handy" : "pc"}.png`), Buffer.from((await c("Page.captureScreenshot", { format: "png" })).data, "base64")); } };
      await c("Page.enable"); await c("Runtime.enable"); await c("Network.enable");
      await c("Page.navigate", { url });
      await bis(() => js(() => typeof HUB !== "undefined" && typeof PF !== "undefined" && typeof NOSCROLL !== "undefined"), 40000, "HUD geladen"); await warte(BILDER ? 9000 : 1500);
      const klick = sel => js(s => { const b = [...document.querySelectorAll("#pf-dlg " + s)].find(x => x.checkVisibility()); if (!b) return false; b.click(); return true; }, sel);
      const da = (sel, ms = 6000) => bis(() => js(s => [...document.querySelectorAll("#pf-dlg " + s)].some(x => x.checkVisibility()), sel), ms, sel).catch(() => false);
      const wahr = (f, ...a) => bis(() => js(f, ...a), 7000, "").catch(() => false);
      const mail = t => js(t => { const b = [...document.querySelectorAll("#pf-dlg .pf-it")].find(x => x.textContent.includes(t)); if (!b) return false; b.querySelector(".pf-tx").click(); return true; }, t);
      const ja = t => wahr(t => { const b = [...document.querySelectorAll("button")].find(x => x.checkVisibility() && x.textContent.trim() === t && !x.closest("#pf-dlg")); if (!b) return false; b.click(); return true; }, t);
      const tippe = (sel, v) => js((s, v) => { const e = document.querySelector(s); e.focus(); e.value = v; e.dispatchEvent(new Event("input", { bubbles: true })); }, sel, v);
      const rand = async w => { const b = await js(() => { const B = document.querySelector("#pf-dlg .dlg-body").getBoundingClientRect(); return [...document.querySelectorAll("#pf-dlg .dlg-body *")].filter(e => e.checkVisibility() && !e.closest("svg")).filter(e => { const q = e.getBoundingClientRect(); return q.width && (q.right > B.right + 1 || q.left < B.left - 1); }).slice(0, 4).map(e => e.className || e.tagName); }); ok(!b.length, `${wo}: ${w} ragt über den Rand: ${b.join(" | ")}`); };
      const gesendet = async () => (await fetch(url + "j/test-gesendet")).json();

      /* Öffnen über die Gruppe Kommunikation */
      ok(await js(() => HUB.DEF.find(g => g.id === "g-komm").hub[0] === "postfach"), `${wo}: Postfach fehlt in der Gruppe Kommunikation`);
      await js(() => { SHOW.closeAll(); FRONT.clear(); runAct("postfach"); });
      ok(await da(".pf-it"), `${wo}: keine Mails in der Liste`); await warte(700); await bild("1-liste");
      const li = await js(() => ({ n: document.querySelectorAll("#pf-dlg .pf-it").length, b: !!document.querySelector("#pf-dlg .pf-l2 b"), t: document.querySelector("#pf-titel").textContent, erste: document.querySelector("#pf-dlg .pf-it").textContent }));
      ok(li.n === 50 && li.erste.includes("Anna") && /Alle Konten · 76/.test(li.t), `${wo}: gemeinsamer Posteingang (${li.n}, ${li.t})`); ok(!li.b, `${wo}: Betreff nicht maskiert`); await rand("Liste");
      await klick('[data-act="pf-mehr"]'); ok(await wahr(() => document.querySelectorAll("#pf-dlg .pf-it").length === 76), `${wo}: „Weitere Mails“ lädt nicht alles`);

      /* Lesen: Text, Links, gelesen */
      await mail("Treffen am Donnerstag"); ok(await da(".pf-text"), `${wo}: Mail öffnet nicht`);
      ok(await js(() => document.querySelector("#pf-dlg .pf-text a").getAttribute("href") === "https://example.net/plan" && !!document.querySelector("#pf-dlg .pf-text .pf-zit")), `${wo}: Link oder Zitat im Text`);
      ok(await wahr(() => !PF.S.list.find(x => x.subject.startsWith("Treffen")).unread), `${wo}: wird nicht gelesen`); await rand("Mail"); await bild("2-mail");

      /* HTML-Mail: keine Skripte, keine Bilder aus dem Netz ohne Klick, falscher Link warnt */
      if (mob) { ok(await js(() => VIEWS.back()) && await da(".pf-it"), "Handy: Zurück-Taste führt nicht zur Liste"); }
      await mail("Angebot für das Gartenhaus"); ok(await wahr(() => { const f = document.querySelector("#pf-html"); return f && f.contentDocument.body && f.contentDocument.body.textContent.includes("2.480") && f.offsetHeight > 200; }), `${wo}: HTML-Mail wird nicht gezeigt`);
      ok(await js(() => window.HACK === undefined && document.title !== "HACK" && !document.querySelector("#pf-html").contentDocument.querySelector("script, [onerror]") && !/allow-scripts/.test(document.querySelector("#pf-html").sandbox.value)), `${wo}: Skripte in der Mail`);
      ok(!fremd.length, `${wo}: Mail lädt ungefragt aus dem Netz: ${fremd}`); await rand("HTML-Mail"); await bild("3-html");
      await js(() => document.querySelector("#pf-html").contentDocument.querySelector("a").click()); ok(await wahr(() => [...document.querySelectorAll("body *")].some(x => x.checkVisibility() && /boese\.example/.test(x.textContent) && /Vorsicht/.test(x.textContent))), `${wo}: falscher Link ohne Warnung`); await ja("Abbrechen");
      await klick('[data-act="pf-bilder"]'); await bis(() => fremd.length, 5000, "").catch(() => 0); ok(fremd.some(u => u.includes("logo.png")), `${wo}: „Bilder laden“ lädt nichts`); fremd.length = 0;
      ok(await js(() => document.querySelectorAll("#pf-dlg .pf-read .pf-a").length === 2), `${wo}: Anhänge fehlen`);
      await klick('.pf-a [data-nr]:last-of-type'); await js(() => document.querySelectorAll('#pf-dlg [data-act="pf-anh"]')[1].click()); ok(await da("#pf-pop img"), `${wo}: Bild-Anhang ohne Vorschau`); await klick('#pf-pop .icon-btn');

      /* Verschieben mit Rückgängig */
      await klick('[data-act="pf-m"][data-do="verschieben"]'); ok(await da('[data-act="pf-ziel"]'), `${wo}: keine Ordner zur Auswahl`); await warte(300); await bild("4-verschieben");
      await js(() => [...document.querySelectorAll('#pf-pop [data-act="pf-ziel"]')].find(b => b.textContent.trim() === "Garten").click());
      ok(await da("#pf-undo"), `${wo}: kein „Rückgängig“`); ok(await js(() => !PF.S.list.some(x => x.subject.startsWith("Angebot"))), `${wo}: verschobene Mail bleibt stehen`);
      await klick('[data-act="pf-undo"]'); ok(await wahr(() => PF.S.list.some(x => x.subject.startsWith("Angebot"))), `${wo}: Rückgängig holt die Mail nicht zurück`);

      /* Mehrere auf einmal */
      await js(() => [...document.querySelectorAll("#pf-dlg .pf-it")].filter(x => /Bestellung 4(100|099)/.test(x.textContent)).forEach(x => document.querySelector(`#pf-dlg .pf-it[data-key="${CSS.escape(x.dataset.key)}"] .pf-av`).click()));
      ok(await js(() => PF.S.sel.size === 2), `${wo}: Auswahl`); await bild("5-auswahl"); await rand("Auswahl");
      await klick('[data-act="pf-viele"][data-do="papierkorb"]'); ok(await wahr(() => /2 Mails/.test(document.querySelector("#pf-undo").textContent) && !PF.S.sel.size), `${wo}: zwei Mails in den Papierkorb`);

      /* Ordner: Konto aufklappen, Unterordner, Papierkorb endgültig nur mit Ja */
      if (mob) { await klick('[data-act="pf-ordner"]'); await da(".pf-nav"); }
      await klick('[data-act="pf-konto"][data-k="privat"]'); ok(await da('.pf-ord [data-k="privat"][data-o="Projekte/Garten"]'), `${wo}: Ordner des Kontos fehlen`); await bild("6-ordner"); await rand("Ordner");
      await klick('[data-act="pf-ord"][data-k="privat"][data-o="Papierkorb"]'); ok(await wahr(() => PF.S.list.length === 1 && PF.S.list[0].subject === "Alte Werbung"), `${wo}: Papierkorb zeigt falsche Mails`);
      await js(() => document.querySelector("#pf-dlg .pf-it .pf-av").click()); await klick('[data-act="pf-viele"][data-do="endgueltig"]'); await ja("Endgültig löschen"); ok(await wahr(() => !PF.S.list.length && !!document.querySelector("#pf-list .pf-leer")), `${wo}: endgültig löschen`);

      /* Suche */
      await js(() => PF.voice({ konto: "alle", suche: "von:chris paket" })); ok(await wahr(() => PF.S.list.length === 1 && PF.S.list[0].subject.startsWith("Frage")), `${wo}: Suche über alle Ordner`);

      /* Antworten: Von, An, Signatur, Zitat, Anhang, Zurück behält den Text, Senden */
      await mail("Frage zu meiner Bestellung"); await da('[data-act="pf-antw"]'); await klick('[data-act="pf-antw"]'); ok(await da("#pf-c-text"), `${wo}: Antwort öffnet nicht`);
      const an = await js(() => ({ von: document.querySelector("#pf-c-von").value, an: document.querySelector("#pf-c-an").value, b: document.querySelector("#pf-c-betreff").value, t: document.querySelector("#pf-c-text").value }));
      ok(an.von === "firma|info@example.com" && an.an.includes("chris@example.net") && an.b === "Re: Frage zu meiner Bestellung" && an.t.indexOf("Firma Muster") < an.t.indexOf("> wann kommt"), `${wo}: Antwort falsch vorbereitet: ${JSON.stringify(an)}`);
      await tippe("#pf-c-text", "Es kommt morgen." + an.t);
      await js(() => { const d = new DataTransfer(); d.items.add(new File(["Lieferschein"], "Lieferschein.txt", { type: "text/plain" })); const f = document.querySelector("#pf-c-file"); f.files = d.files; f.dispatchEvent(new Event("change", { bubbles: true })); });
      ok(await da("#pf-c-anh .pf-a"), `${wo}: Anhang fehlt`); await rand("Schreiben"); await bild("7-antwort");
      await klick('[data-act="pf-czur"]'); if (mob) { ok(await da('[data-act="pf-weiter"]'), "Handy: angefangene Mail ist weg"); await klick('[data-act="pf-weiter"]'); } else await js(() => PF.S.view !== "schreiben" && document.querySelector('#pf-dlg [data-act="pf-weiter"]').click());
      ok(await wahr(() => document.querySelector("#pf-c-text").value.startsWith("Es kommt morgen.") && !!document.querySelector("#pf-c-anh .pf-a")), `${wo}: Text oder Anhang nach „Zurück“ weg`);
      await klick('[data-act="pf-senden"]'); const g = await bis(async () => (await gesendet())[0], 8000, "").catch(() => null);
      ok(g && g.von === "info@example.com" && g.an[0] === "chris@example.net" && g.anhaenge.join() === "Lieferschein.txt" && g.text.startsWith("Es kommt morgen.") && g.bezug, `${wo}: Senden: ${JSON.stringify(g)}`);
      ok(await wahr(() => !PF.S.comp && PF.S.list.length && PF.S.list[0].answered), `${wo}: nach dem Senden nicht als beantwortet`);

      /* Entwurf weiterschreiben, Konto wechseln tauscht die Signatur */
      await js(() => PF.voice({ ordner: "@drafts" })); ok(await wahr(() => PF.S.list.length === 1 && PF.S.list[0].subject === "Reiseplan"), `${wo}: Entwürfe`); await mail("Reiseplan"); await da('[data-act="pf-bearb"]'); await klick('[data-act="pf-bearb"]'); await da("#pf-c-text");
      await tippe("#pf-c-text", "Neuer Plan"); await klick('[data-act="pf-entw"]'); ok(await wahr(() => !PF.S.comp && PF.S.list.length === 1 && PF.S.list[0].uid !== "1"), `${wo}: Entwurf nicht ersetzt`);
      await js(() => PF.voice({ neu: true })); await da("#pf-c-von"); await js(() => { const s = document.querySelector("#pf-c-von"); s.value = "firma|info@example.com"; s.dispatchEvent(new Event("change", { bubbles: true })); });
      ok(await js(() => /Tel\. 0123/.test(document.querySelector("#pf-c-text").value) && !/Max Muster/.test(document.querySelector("#pf-c-text").value)), `${wo}: Signatur wechselt nicht mit dem Konto`);
      await klick('[data-act="pf-verw"]'); ok(await wahr(() => !PF.S.comp), `${wo}: Verwerfen`);
      ok((await js(() => [...document.querySelectorAll("#pf-dlg")].map(x => x.innerText).join())).match(/undefined|NaN|\[object/) === null, `${wo}: undefined/NaN im Text`);
      if (mob) { await js(() => PF.voice({})); await da(".pf-it"); await js(() => VIEWS.back()); ok(await wahr(() => document.querySelector("#pf-dlg").hidden || !document.querySelector("#pf-dlg").checkVisibility()), "Handy: Zurück schließt das Fenster nicht"); }
      ok(!krach.length, `${wo}: Fehler im HUD: ${krach.slice(0, 3).join(" | ")}`); krach.length = 0;
      await cdp("Target.disposeBrowserContext", { browserContextId });
    }
  } catch (e) { fehler.push(e.message); console.log("FEHL " + (e.stack || e.message)); }
  console.log(fehler.length ? `${fehler.length} Fehler in ${geprueft} Prüfungen` : `ALLES OK (${geprueft} Prüfungen)`);
  ende(fehler.length ? 1 : 0);
})();
