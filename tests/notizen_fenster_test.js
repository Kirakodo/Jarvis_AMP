/* Fenster „Notizen & Aufgaben“ im echten Browser, PC und Handy, gegen den echten HUD-Server mit nachgebautem Home Assistant:
   Listen, eintragen, abhaken, ändern, verschieben, löschen + Rückgängig, Suche, Einstellungen, Sprache, Zurück, HA nicht erreichbar.
   Aufruf: node tests/notizen_fenster_test.js [Ordner für Bilder]   (nur Node ab 22, Python mit den HUD-Paketen und Chrome) */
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
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), "hud-nfenster-"));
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
      await bis(() => js(() => typeof HUB !== "undefined" && typeof NTW !== "undefined" && typeof NOSCROLL !== "undefined"), 40000, "HUD geladen"); await warte(BILDER ? 9000 : 1500);
      const da = (sel, ms = 6000) => bis(() => js(s => [...document.querySelectorAll("#nt-dlg " + s)].some(x => x.checkVisibility()), sel), ms, sel).catch(() => false);
      const klick = async sel => { await da(sel, 3000); return js(s => { const b = [...document.querySelectorAll("#nt-dlg " + s)].find(x => x.checkVisibility()); if (!b) return false; b.click(); return true; }, sel); };
      const wahr = (f, ...a) => bis(() => js(f, ...a), 7000, "").catch(() => false);
      const setz = (sel, v, ev = "input") => js((s, v, ev) => { const e = document.querySelector("#nt-dlg " + s); e.value = v; e.dispatchEvent(new Event(ev, { bubbles: true })); }, sel, v, ev);
      const texte = () => js(() => [...document.querySelectorAll("#nt-dlg .ntw-e:not(.done) .ntw-tx > span")].map(x => x.textContent));
      const hat = (t, ja = true) => wahr((t, ja) => !NTW.S.laedt && [...document.querySelectorAll("#nt-dlg .ntw-e:not(.done) .ntw-tx > span")].some(x => x.textContent === t) === ja, t, ja);
      const in_ = (t, sel) => js((t, s) => { const z = [...document.querySelectorAll("#nt-dlg .ntw-e")].find(x => x.querySelector(".ntw-tx > span").textContent === t); if (!z) return false; z.querySelector(s).click(); return true; }, t, sel);
      const liste = async id => { if (mob) await klick('[data-act="ntw-menu"]'); await klick(`[data-act="ntw-liste"][data-l="${id}"]`); return wahr(id => NTW.S.liste === id && !NTW.S.laedt, id); };
      const neu = async (t, d) => { await setz("#ntw-text", t); if (d) await setz("#ntw-dat", d, "change"); await klick("#ntw-neu .go"); };
      const ha = async (p = "") => (await fetch(url + "j/test-listen" + p)).json();
      const sag = async t => (await fetch(url + "j/test-sag?t=" + encodeURIComponent(t))).json();
      const ja = t => wahr(t => { const b = [...document.querySelectorAll("button")].find(x => x.checkVisibility() && x.textContent.trim() === t && !x.closest("#nt-dlg")); if (!b) return false; b.click(); return true; }, t);
      const rand = async w => { const b = await js(() => { const B = document.querySelector("#nt-dlg .dlg-body").getBoundingClientRect(); return [...document.querySelectorAll("#nt-dlg .dlg-body *")].filter(e => e.checkVisibility() && !e.closest("svg")).filter(e => { const q = e.getBoundingClientRect(); return q.width && (q.right > B.right + 1 || q.left < B.left - 1); }).slice(0, 4).map(e => e.className || e.tagName); }); ok(!b.length, `${wo}: ${w} ragt über den Rand: ${b.join(" | ")}`); };
      const tag = n => js(n => { const d = new Date(); d.setDate(d.getDate() + n); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`; }, n);

      /* Öffnen aus dem Menü: alles Offene, abgelaufenes Datum rot */
      ok(await js(() => HUB.DEF.find(g => g.id === "g-mit").hub.includes("notizfenster")), `${wo}: fehlt in der Gruppe Mitschreiben`);
      await js(() => { SHOW.closeAll(); FRONT.clear(); runAct("notizfenster"); });
      ok(await hat("Steuer machen") && await hat("Zahnarzt anrufen"), `${wo}: offene Aufgaben fehlen: ${await texte()}`); ok(!(await texte()).includes("Milch"), `${wo}: Einkäufe gehören nicht zu den Aufgaben`);
      ok(await js(() => /gestern|\./.test(document.querySelector("#nt-dlg .spaet").textContent) && document.querySelectorAll("#nt-dlg .spaet").length === 1), `${wo}: überfällig nicht markiert`);
      await rand("Alle"); await bild("1-alle");
      if (mob) { await klick('[data-act="ntw-menu"]'); await da(".ntw-nav"); await rand("Listen"); await bild("2-listen"); ok(await js(() => VIEWS.back()) && await da(".ntw-list"), "Handy: Zurück aus den Listen"); }
      ok(await js(() => { const l = [...document.querySelectorAll("#nt-dlg .ntw-li")]; return l.map(x => x.dataset.l).join() === "alle,jarvis:task,jarvis:note,todo.einkaufszettel,todo.weg,todo.meine_aufgaben,todo.google_keep_ideen,todo.werkstatt" && l.find(x => x.dataset.l === "todo.weg").disabled; }), `${wo}: Listen falsch: ${await js(() => [...document.querySelectorAll("#nt-dlg .ntw-li")].map(x => x.dataset.l).join())}`);

      /* Einkaufszettel: mehrere auf einmal, abhaken, Erledigte zeigen und löschen */
      ok(await liste("todo.einkaufszettel") && await hat("Milch"), `${wo}: Einkaufszettel`); await neu("Eier, Käse und Äpfel");
      ok(await hat("Käse") && await hat("Äpfel"), `${wo}: Aufzählung nicht getrennt: ${await texte()}`); await in_("Milch", "input"); ok(await hat("Milch", false), `${wo}: Abhaken`);
      ok((await ha()).listen["todo.einkaufszettel"].find(x => x.uid === "e1").status === "completed", `${wo}: Abhaken kommt nicht in Google an`);
      if (!await js(() => NTW.S.erl)) await klick('[data-act="ntw-erl"]'); ok(await da(".ntw-e.done"), `${wo}: Erledigte fehlen`); await rand("Einkauf"); await bild("3-einkauf");
      await in_("Milch", "input"); ok(await hat("Milch"), `${wo}: wieder öffnen`); await klick('[data-act="ntw-raeum"]'); await ja("Löschen");
      ok(await wahr(() => !document.querySelector("#nt-dlg .ntw-e.done")) && !(await ha()).listen["todo.einkaufszettel"].some(x => x.uid === "e3"), `${wo}: Erledigte löschen`); await klick('[data-act="ntw-erl"]');

      /* Google Tasks: mit Datum anlegen, Text, Details und Datum ändern, Datum entfernen */
      await liste("todo.meine_aufgaben"); await neu("Paket abholen", await tag(1)); ok(await hat("Paket abholen"), `${wo}: neue Aufgabe`);
      ok((await ha()).listen["todo.meine_aufgaben"].find(x => x.summary === "Paket abholen").due === await tag(1), `${wo}: Datum kommt nicht an`); ok(await js(() => !document.querySelector("#ntw-text").value && !document.querySelector("#ntw-dat").value), `${wo}: Eingabe nicht geleert`);
      await in_("Steuer machen", ".ntw-tx"); ok(await da(".ntw-b"), `${wo}: Bearbeiten öffnet nicht`); await rand("Bearbeiten"); await bild("4-bearbeiten");
      ok(await js(() => !document.querySelector("#nt-dlg .ntw-b [name=zeit]")), `${wo}: Google Tasks kennt keine Uhrzeit`);
      await setz(".ntw-b [name=text]", "Steuer abgeben"); await setz(".ntw-b [name=beschreibung]", "Neu"); await setz(".ntw-b [name=datum]", "", "change"); await klick(".ntw-b .go");
      ok(await hat("Steuer abgeben"), `${wo}: Ändern`); { const x = (await ha()).listen["todo.meine_aufgaben"].find(x => x.uid === "t1"); ok(x.summary === "Steuer abgeben" && x.description === "Neu" && !x.due, `${wo}: Ändern kommt falsch an: ${JSON.stringify(x)}`); }

      /* Umsortieren geht ohne Google-Anmeldung, bei Unteraufgaben steht der Weg da */
      { await in_("Reifen wechseln", ".ntw-tx"); ok(await da('[data-act="ntw-google"]') && !await js(() => !!document.querySelector("#nt-dlg .ntw-b [name=unter]")), `${wo}: Hinweis auf die Anmeldung fehlt`);
        const vor = (await texte()).indexOf("Reifen wechseln"), um = vor ? "ntw-hoch" : "ntw-runter"; await klick(`[data-act="${um}"]`);
        ok(await wahr((n, v) => { const i = [...document.querySelectorAll("#nt-dlg .ntw-e:not(.done) .ntw-tx > span")].findIndex(x => x.textContent === n); return i >= 0 && i !== v; }, "Reifen wechseln", vor), `${wo}: Verschieben um eine Stelle`); }

      /* Neu laden wirft nicht weg, was gerade getippt wurde */
      if (!await js(() => !!document.querySelector("#nt-dlg .ntw-b"))) await in_("Reifen wechseln", ".ntw-tx");
      await da(".ntw-b"); await setz(".ntw-b [name=beschreibung]", "Halb getippt"); const lauf = await js(() => { document.querySelector("#nt-dlg .ntw-b").dataset.alt = "1"; return NTW.S.lauf; }); await klick('[data-act="ntw-reload"]');
      ok(await wahr(n => NTW.S.lauf > n && !document.querySelector("#nt-dlg .ntw-b[data-alt]") && document.querySelector("#nt-dlg .ntw-b [name=beschreibung]").value === "Halb getippt", lauf), `${wo}: Neu laden wirft Getipptes weg`);

      /* Mit Google verbunden: Unteraufgaben anlegen, abhaken, mit der Hauptaufgabe löschen und zurückholen */
      await ha("?google=1"); await liste("todo.einkaufszettel"); await liste("todo.meine_aufgaben"); await klick('[data-act="ntw-reload"]'); await hat("Reifen wechseln");
      if (!await js(() => !!document.querySelector("#nt-dlg .ntw-b"))) await in_("Reifen wechseln", ".ntw-tx");
      ok(await da(".ntw-b [name=unter]"), `${wo}: Feld für Unteraufgaben fehlt`); await setz(".ntw-b [name=unter]", "Termin machen"); await klick('[data-act="ntw-unter"]'); await hat("Termin machen");
      await setz(".ntw-b [name=unter]", "Reifen einladen"); await js(() => { const u = document.querySelector("#nt-dlg .ntw-b [name=unter]"); u.focus(); u.form.requestSubmit(); });
      ok(await hat("Reifen einladen") && await js(() => [...document.querySelectorAll("#nt-dlg .ntw-e.unter .ntw-tx > span")].map(x => x.textContent).join() === "Termin machen,Reifen einladen"), `${wo}: Unteraufgaben stehen nicht der Reihe nach unter der Aufgabe: ${await texte()}`);
      { const l = (await ha()).listen["todo.meine_aufgaben"], h = l.find(x => x.summary === "Reifen wechseln"); ok(l.filter(x => x.oben === h.uid).length === 2, `${wo}: Unteraufgaben kommen nicht in Google an`); }
      await rand("Unteraufgaben"); await bild("9-unteraufgaben");
      await in_("Termin machen", "input"); ok(await hat("Termin machen", false) && await wahr(() => /1 von 2 erledigt/.test(document.querySelector("#ntw-list").textContent)), `${wo}: Unteraufgabe abhaken`);

      /* Löschen und Rückgängig */
      await in_("Reifen wechseln", ".ntw-del"); ok(await hat("Reifen wechseln", false) && await da("#ntw-undo"), `${wo}: Löschen`); await bild("5-rueckgaengig"); await klick('[data-act="ntw-undo"]');
      ok(await hat("Reifen wechseln") && (await ha()).listen["todo.meine_aufgaben"].find(x => x.summary === "Reifen wechseln").due === await tag(1), `${wo}: Rückgängig`);
      { const l = (await ha()).listen["todo.meine_aufgaben"], h = l.find(x => x.summary === "Reifen wechseln"); ok(l.filter(x => x.oben).length === 2 && l.filter(x => x.oben === h.uid).length === 2, `${wo}: Rückgängig bringt die Unteraufgaben nicht mit: ${JSON.stringify(l)}`); }
      await ha("?google=0");

      /* Google Notizen: kein Datum, HTML bleibt Text; verschieben nach Google Tasks */
      await liste("todo.google_keep_ideen"); ok(await hat("<b>Regal</b> für den Keller") && await js(() => !document.querySelector("#ntw-dat")), `${wo}: Google Notizen`); await neu("Lampe tauschen"); ok(await hat("Lampe tauschen"), `${wo}: Punkt in Google Notizen`);
      await in_("Hochbeet bauen", ".ntw-tx"); await da(".ntw-b"); await setz(".ntw-b [name=ziel]", "todo.meine_aufgaben", "change"); await klick(".ntw-b .go"); ok(await hat("Hochbeet bauen", false), `${wo}: Verschieben`);
      { const l = (await ha()).listen; ok(l["todo.meine_aufgaben"].some(x => x.summary === "Hochbeet bauen") && !l["todo.google_keep_ideen"].some(x => x.uid === "k1"), `${wo}: Verschieben kommt nicht an`); }

      /* Liste mit Uhrzeit, Jarvis-Notizen mit mehreren Zeilen */
      await liste("todo.werkstatt"); await in_("Säge schärfen", ".ntw-tx"); ok(await wahr(() => /^\d\d:00$/.test(document.querySelector("#nt-dlg .ntw-b [name=zeit]").value)), `${wo}: Uhrzeit`); await setz(".ntw-b [name=zeit]", "07:30", "change"); await klick(".ntw-b .go");
      ok(await wahr(() => /07:30 Uhr/.test(document.querySelector("#ntw-list").textContent)), `${wo}: Uhrzeit ändern`);
      await liste("jarvis:note"); await neu("Idee\nzweite Zeile"); ok(await hat("Idee\nzweite Zeile"), `${wo}: Notiz mit zwei Zeilen`); await rand("Notizen"); await bild("6-notizen");

      /* Suche über alle Listen, Zurück beendet sie */
      await setz("#ntw-q", "keller"); ok(await wahr(() => { const t = document.querySelector("#ntw-list").textContent; return /Keller aufräumen/.test(t) && /für den Keller/.test(t) && !/Milch/.test(t); }), `${wo}: Suche`); await rand("Suche"); await bild("7-suche");
      ok(await js(() => VIEWS.back()) && await wahr(() => !NTW.S.q && document.querySelector("#ntw-titel").textContent === "Notizen"), `${wo}: Zurück beendet die Suche nicht`);

      /* Einstellungen je Liste */
      await liste("todo.meine_aufgaben"); await klick('[data-act="ntw-opt"]'); ok(await da(".ntw-opt"), `${wo}: Einstellungen`); await rand("Einstellungen"); await bild("8-einstellungen"); await js(() => document.querySelector('#nt-dlg [data-ntwopt="standard"]').click());
      ok(await bis(async () => (await ha()).einst.g_tasks === "todo.meine_aufgaben", 5000, "").catch(() => false), `${wo}: Standard-Liste nicht gespeichert`);

      /* Sprache: Öffne … macht das Fenster mit der Liste auf, „Zeig mir“ liest weiter vor */
      for (const [t, l] of [["Öffne meine Notizen", "jarvis:note"], ["Öffne den Einkaufszettel", "todo.einkaufszettel"], ["Öffne Google Tasks", "todo.meine_aufgaben"], ["Öffne die Liste Ideen", "todo.google_keep_ideen"], ["Öffne Notizen und Aufgaben", undefined], ["Mach meine Aufgaben auf", "alle"]]) {
        const r = await sag(t); ok(r.ntfenster && r.ntfenster.liste === l, `${wo}: „${t}“: ${JSON.stringify(r)}`); }
      ok(!(await sag("Was steht auf dem Einkaufszettel?")).ntfenster, `${wo}: Vorlesen öffnet das Fenster`);
      await js(() => NTW.voice({ liste: "todo.google_keep_ideen" })); ok(await wahr(() => document.querySelector("#ntw-titel").textContent === "Ideen"), `${wo}: Sprache wählt die Liste nicht`);

      /* Home Assistant weg: klare Meldung, Jarvis-Listen gehen weiter */
      await ha("?kaputt=1"); await neu("Geht nicht"); ok(await js(() => document.querySelector("#ntw-text").value === "Geht nicht"), `${wo}: Text bei Fehler verloren`); await klick('[data-act="ntw-reload"]'); ok(await da(".ntw-warn"), `${wo}: keine Meldung`); await rand("Fehler"); await bild("9-fehler");
      ok(await liste("jarvis:task") && await hat("Keller aufräumen"), `${wo}: Jarvis-Aufgaben ohne Home Assistant`); await ha();
      ok((await js(() => document.querySelector("#nt-dlg").innerText)).match(/undefined|NaN|\[object|null/) === null, `${wo}: undefined/NaN im Text`);
      if (mob) { await js(() => VIEWS.back()); ok(await wahr(() => !document.querySelector("#nt-dlg").checkVisibility()), "Handy: Zurück schließt das Fenster nicht"); }
      ok(!krach.length, `${wo}: Fehler im HUD: ${krach.slice(0, 3).join(" | ")}`); krach.length = 0;
      await cdp("Target.disposeBrowserContext", { browserContextId });
    }
  } catch (e) { fehler.push(e.message); console.log("FEHL " + (e.stack || e.message)); }
  console.log(fehler.length ? `${fehler.length} Fehler in ${geprueft} Prüfungen` : `ALLES OK (${geprueft} Prüfungen)`);
  ende(fehler.length ? 1 : 0);
})();
