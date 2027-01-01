/* Fenster „Challenges“ im echten Browser, PC und Handy, gegen den echten HUD-Server: Übersicht, eintragen, nachtragen, anlegen (Satz, Vorlage), ändern, Pause, Archiv, Sprache, Kachel.
   Aufruf: node tests/challenges_fenster_test.js [Ordner für Bilder] */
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
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), "hud-chfenster-"));
  const env = Object.fromEntries(Object.entries(process.env).filter(([k]) => !/^(OPEN)?JARVIS_/.test(k)));
  const chr = spawn(CHROME, ["--headless=new", "--no-sandbox", "--disable-gpu", "--disable-dev-shm-usage", "--remote-debugging-port=0", "--no-first-run", "--user-data-dir=" + path.join(tmp, "chrome"), "about:blank"], { stdio: "ignore" });
  let srv = null;
  const ende = code => { if (srv) srv.kill("SIGKILL"); chr.kill("SIGKILL"); try { fs.rmSync(tmp, { recursive: true, force: true, maxRetries: 3 }); } catch {} process.exit(code); };
  try {
    const zeile = await bis(() => fs.readFileSync(path.join(tmp, "chrome", "DevToolsActivePort"), "utf8").trim().split("\n"), 30000, "Chrome");
    const ws = new WebSocket(`ws://127.0.0.1:${zeile[0]}${zeile[1]}`); await new Promise((r, j) => { ws.onopen = r; ws.onerror = j; });
    let nr = 0; const offen = new Map(), krach = [];
    ws.onmessage = m => { const d = JSON.parse(m.data), p = offen.get(d.id); if (d.method === "Runtime.exceptionThrown") krach.push(d.params.exceptionDetails.exception?.description || d.params.exceptionDetails.text);
      if (p) { offen.delete(d.id); d.error ? p[1](new Error(d.error.message)) : p[0](d.result); } };
    const cdp = (method, params = {}, sessionId) => new Promise((r, j) => { const id = ++nr; offen.set(id, [r, j]); ws.send(JSON.stringify({ id, method, params, sessionId })); });

    for (const mob of [false, true]) {
      const wo = mob ? "Handy" : "PC", port = await freierPort(), hud = path.join(tmp, "hud" + port), url = `http://127.0.0.1:${port}/`;
      if (srv) srv.kill("SIGKILL");
      fs.cpSync(path.join(ROOT, "server", "hud"), hud, { recursive: true }); fs.writeFileSync(path.join(hud, "autoupdate.flag"), "0");
      const log = fs.openSync(path.join(tmp, "hud.log"), "w");
      srv = spawn(PY, [path.join(__dirname, "notizen_hud.py"), hud, String(port)], { stdio: ["ignore", log, log], env: { ...env, HOME: tmp, USERPROFILE: tmp, HF_HUB_OFFLINE: "1", JARVIS_DATA_DIR: path.join(tmp, "data" + port) } });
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
      await c("Emulation.setTimezoneOverride", { timezoneId: "Europe/Berlin" });   // wie der Server, sonst ist „morgen“ abends ein anderer Tag
      await c("Page.enable"); await c("Runtime.enable"); await c("Network.enable");
      await c("Page.navigate", { url });
      await bis(() => js(() => typeof HUB !== "undefined" && typeof CHW !== "undefined" && typeof NOSCROLL !== "undefined"), 40000, "HUD geladen"); await warte(BILDER ? 9000 : 1500); krach.length = 0;
      const da = (sel, ms = 6000) => bis(() => js(s => [...document.querySelectorAll("#ch-dlg " + s)].some(x => x.checkVisibility()), sel), ms, sel).catch(() => false);
      const klick = async sel => { await da(sel, 3000); return js(s => { const b = [...document.querySelectorAll("#ch-dlg " + s)].find(x => x.checkVisibility() && !x.disabled); if (!b) return false; b.click(); return true; }, sel); };
      const wahr = (f, ...a) => bis(() => js(f, ...a), 7000, "").catch(() => false);
      const setz = (sel, v, ev = "input") => js((s, v, ev) => { const e = document.querySelector("#ch-dlg " + s); e.value = v; e.dispatchEvent(new Event(ev, { bubbles: true })); }, sel, v, ev);
      const text = (t, ja = true) => wahr((t, ja) => document.querySelector("#chw").innerText.includes(t) === ja, t, ja);
      const rand = async w => { const b = await js(() => { const B = document.querySelector("#ch-dlg .dlg-body").getBoundingClientRect(); return [...document.querySelectorAll("#ch-dlg .dlg-body *")].filter(e => e.checkVisibility() && !e.closest("svg, .chw-vl")).filter(e => { const q = e.getBoundingClientRect(); return q.width && (q.right > B.right + 1 || q.left < B.left - 1); }).slice(0, 4).map(e => e.className || e.tagName); }); ok(!b.length, `${wo}: ${w} ragt über den Rand: ${b.join(" | ")}`); };
      const akt = async b => (await fetch(url + "j/challenges/aktion", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(b) })).json();
      const stand = async () => (await (await fetch(url + "j/challenges")).json()), sag = async t => (await fetch(url + "j/test-sag?t=" + encodeURIComponent(t))).json();
      const tag = n => js(n => { const d = new Date(); d.setDate(d.getDate() + n); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`; }, n);

      /* Liegestütze mit Vorgeschichte: vor 20 Tagen angefangen, ein Tag verpasst */
      const LS = "liegestuetze"; await akt({ aktion: "aendern", id: LS, c: { start: await tag(-20), ende: await tag(344), saetze: 4 } });
      for (let i = 20; i > 0; i--) if (i !== 6) await akt({ aktion: "eintragen", id: LS, tag: await tag(-i), menge: 21 - i + (i % 5 ? 0 : 3) });
      await js(() => { SHOW.closeAll(); FRONT.clear(); runAct("challenges"); });
      ok(await text("Liegestütze") && await text("0 von 21"), `${wo}: Übersicht`); await rand("Übersicht"); await bild("1-uebersicht");

      /* Eintragen, geschafft, rückgängig */
      await klick('[data-act="chw-plus"][data-n="5"]'); ok(await text("5 von 21"), `${wo}: +5`); await klick('[data-act="chw-fertig"]'); ok(await text("Geschafft") && await text("Serie", false) !== undefined && await text("21 von 21"), `${wo}: Geschafft`); await bild("2-geschafft");
      await klick('[data-act="chw-undo"]'); ok(await text("5 von 21"), `${wo}: Rückgängig`);

      /* Eine Challenge: Zahlen, Sätze, Kalender, Nachtragen, Verlauf */
      await klick('[data-act="chw-auf"]'); ok(await text("Beste Serie") && await text("In Sätzen"), `${wo}: Einzelansicht`); await rand("Einzelansicht"); await bild("3-einzeln");
      const v = await tag(-6); if (v.slice(0, 7) !== (await tag(0)).slice(0, 7)) await klick('[data-act="chw-mon"][data-n="-1"]');
      ok(await js(t => document.querySelector(`#ch-dlg [data-t="${t}"]`).className.includes("nein"), v), `${wo}: verpasster Tag nicht markiert`); await klick(`[data-act="chw-tag"][data-t="${v}"]`); await klick('.chw-ein [data-act="chw-fertig"]');
      ok(await wahr(t => document.querySelector(`#ch-dlg [data-t="${t}"]`).className.includes("ok"), v), `${wo}: Nachtragen`); ok(await js(() => CHW.S.det.kurz.serie) === 20, `${wo}: Serie nach dem Nachtragen: ${await js(() => CHW.S.det.kurz.serie)}`);
      await js(() => { document.querySelector("#ch-dlg .chw-kal").scrollIntoView({ block: "start" }); document.querySelector('#ch-dlg [data-chwbar="3"]').dispatchEvent(new MouseEvent("click", { bubbles: true })); }); ok(await wahr(() => / von /.test(document.querySelector("#chw-tip").textContent)), `${wo}: Balken antippen`); await bild("4-kalender");
      await setz("#chw-tag", await tag(0), "change"); await setz("#chw-menge", "7,5"); await js(() => document.querySelector("#chw-mf").requestSubmit()); ok(await text("12,5 von 21"), `${wo}: eigene Menge mit Komma`);

      /* Ändern */
      await klick('[data-act="chw-edit"]'); ok(await da("#chw-form") && await wahr(() => /Am Ende/.test(document.querySelector("#chw-regel").textContent)), `${wo}: Ändern mit Ausblick`);
      await js(() => document.querySelectorAll("#ch-dlg .chw-form details").forEach(d => { d.open = true; })); await warte(300); await rand("Formular"); await bild("5-aendern");
      await setz("#chf-joker", "2"); await js(() => document.querySelector("#chw-form").requestSubmit()); ok(await text("Joker übrig"), `${wo}: Ändern gespeichert`);

      /* Neue Challenge: aus einem Satz, aus einer Vorlage, falsche Eingabe */
      await js(() => CHW.raus()); await klick('[data-act="chw-neu"]'); ok(await da(".chw-vl"), `${wo}: Vorlagen`); await rand("Neu"); await bild("6-neu");
      await setz("#chw-satz", "jeden Tag 2 Liter Wasser trinken"); await klick('[data-act="chw-satz"]'); ok(await wahr(() => document.querySelector("#chf-name").value === "Wasser trinken" && /2 Liter am Tag/.test(document.querySelector("#chw-regel").textContent)), `${wo}: Satz ausfüllen`); await bild("7-ausgefuellt");
      await setz("#chf-ziel", "abc"); ok(await wahr(() => /Zahl/.test(document.querySelector("#chw-regel .err").textContent)), `${wo}: falsche Zahl ohne Hinweis`); await setz("#chf-ziel", "2,5");
      await js(() => document.querySelector("#chw-form").requestSubmit()); ok(await text("0 von 2,5 Liter"), `${wo}: angelegt`);
      await js(() => CHW.raus()); await klick('[data-act="chw-neu"]'); await js(() => [...document.querySelectorAll("#ch-dlg .chw-vl button")].find(b => /Ohne Zucker/.test(b.textContent)).click());
      ok(await wahr(() => document.querySelector("#chf-name").value === "Ohne Zucker" && document.querySelector("#chf-ende").value), `${wo}: Vorlage`); await js(() => document.querySelector("#chw-form").requestSubmit()); ok(await text("Heute noch offen"), `${wo}: Haken-Challenge`);
      await klick('[data-act="chw-fertig"]'); ok(await text("Heute geschafft"), `${wo}: abgehakt`); await klick('[data-act="chw-leeren"]'); ok(await text("Heute noch offen"), `${wo}: Doch nicht`);
      await klick('[data-w="pause"]'); ok(await text("Pausiert"), `${wo}: Pause`); await klick('[data-w="weiter"]'); ok(await text("Heute noch offen"), `${wo}: weiter`);
      await klick('[data-w="archiv"]'); ok(await text("Ohne Zucker", false), `${wo}: Archiv`); ok((await stand()).archiv.length === 1, `${wo}: nicht im Archiv`);
      await js(() => document.querySelector('#ch-dlg [data-k="opt"]').open = true); await klick('[data-act="chw-archiv"]'); ok(await text("Ohne Zucker"), `${wo}: Archiv zeigen`); await js(() => CHW.raus());

      /* Live aus der Sprache, Fenster per Sprache */
      await sag("Ich habe 0,5 Liter Wasser getrunken"); ok(await text("0,5 von 2,5 Liter"), `${wo}: Sprache kommt nicht live an`); ok((await sag("Öffne die Challenges")).challenges, `${wo}: Öffnen per Sprache`); await bild("8-zwei");
      await js(() => CHW.voice({ neu: true })); ok(await da("#chw-form"), `${wo}: „Neue Challenge“ öffnet das Formular nicht`);
      ok(await js(() => VIEWS.back()) && await da(".chw-k"), `${wo}: Zurück aus dem Formular`);

      /* Kachel mit Auswahl */
      await js(() => { CHW.open(false); layout.hidden = layout.hidden.filter(x => x !== "challenges"); for (const c of ["left", "center", "right"]) layout[c] = layout[c].filter(x => x !== "challenges"); layout.left.unshift("challenges"); layout.tcfg = { ...layout.tcfg, challenges: { opt: { knopf: 3 } } }; renderLayout(); toast.log.length = 0; document.querySelectorAll(".toast").forEach(t => t.remove()); });
      if (mob) await js(() => { setMobileTab("tiles"); mSortAct("challenges", "on", true); layout.mOrder = ["challenges", ...layout.mOrder.filter(x => x !== "challenges")]; applyMobileTiles(); });
      await wahr(() => { CHW.tile(); return /Wasser/.test(document.querySelector("#cht-box").innerText); }); const box = await js(() => document.querySelector("#cht-box").innerText);
      ok(/Liegestütze/.test(box) && /Wasser/.test(box) && /\+1/.test(box), `${wo}: Kachel: ${box}`); await bild("9-kachel");
      ok(await js(() => { const o = CHW.opts()[0][4], n = o.find(x => x[1] === "Wasser trinken")[0]; layout.tcfg.challenges.opt.wahl = n; CHW.malK(); const t = document.querySelector("#cht-box").innerText; return /Wasser/.test(t) && !/Liegest/.test(t); }), `${wo}: Kachel zeigt nur die gewählte Challenge`);
      ok(await js(() => PANELS.challenges && TC), `${wo}: Kachel nicht angemeldet`);
      if (!mob) { await js(() => document.querySelector('#cht-box [data-act="cht-fertig"]').click()); ok(await wahr(() => /2,5 von 2,5/.test(document.querySelector("#cht-box").innerText)), "PC: Geschafft in der Kachel"); }
      else await js(() => setMobileTab("core"));
      ok((await js(() => document.querySelector("#ch-dlg").innerText)).match(/undefined|NaN|\[object|null/) === null, `${wo}: undefined/NaN im Text`);
      ok(!await js(() => toast.log.some(x => x.art === "err")), `${wo}: rote Meldung`); if (mob) { await js(() => CHW.open(true)); await da(".chw-k"); await js(() => VIEWS.back()); ok(await wahr(() => !document.querySelector("#ch-dlg").checkVisibility()), "Handy: Zurück schließt das Fenster nicht"); }
      ok(!krach.length, `${wo}: Fehler im HUD: ${krach.slice(0, 3).join(" | ")}`); krach.length = 0;
      await cdp("Target.disposeBrowserContext", { browserContextId });
    }
  } catch (e) { fehler.push(e.message); console.log("FEHL " + (e.stack || e.message)); }
  console.log(fehler.length ? `${fehler.length} Fehler in ${geprueft} Prüfungen` : `ALLES OK (${geprueft} Prüfungen)`);
  ende(fehler.length ? 1 : 0);
})();
