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
      // Das HUD holt echte Wetterwarnungen; bei einer Warnung wechselt es mitten im Test die Akzentfarbe. Der Farbvergleich braucht einen festen Stand.
      await js(() => { applyAlarms = () => {}; document.body.classList.remove("alarm-gelb", "alarm-orange", "alarm-rot"); document.getElementById("alarm-banner").hidden = true; });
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

    async function gruppen(mob, teil, von, nur) {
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
      const alle = (await s.js(() => ACTS.filter(a => a.hub).map(a => ({ id: a.id, n: a.n, ms: HUB.members(a) })))).filter((g, i) => nur ? nur.includes(g.n) : i % von === teil);
      for (const g of alle) {
        await s.js(allesZu); await s.js(id => { runAct(id); }, g.id); await gleich(`Gruppe „${g.n}“ aus dem Menü`);
        const ms = g.ms.filter(m => !KEIN_FENSTER.includes(m));
        if (await s.js(() => !document.querySelector("#hub-pop:not([hidden])"))) for (const m of [...ms.slice(1), ms[0]]) {
          if (ms.length < 2) break;
          ok(await s.js(tippReiter, m), `${wo}: ${g.n}: Reiter ${m} fehlt`); await gleich(`${g.n}, Reiter ${m}`, m);
        }
        for (const m of ms) { await s.js(allesZu); await s.js(id => { runAct(id); }, m); await gleich(`${g.n}, ${m} direkt`, m); }
      }
      if (teil === 0 && !nur) {
        // Server-Seiten: Schrift wirklich geladen, kein zweiter Titel, Sprung mit #… ist dieselbe Funktion
        for (const u of ["/j/code/fenster", "/j/claude/fenster#x", "/j/crucible/fenster", "/j/geist/fenster", "/j/cluster/fenster", "/j/clianything/fenster", "/j/programme/fenster", "/j/bausteine/fenster", "/j/regeln/fenster"]) {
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
    /* Handy: Rückfrage/Meldung antippen, während die Kacheln noch auf „Anpassen“ standen (Sven 25.12.: „Bestätigungsabfrage öffnet nur das“, leerer Chat) */
    async function rueckfrage() {
      const s = await seite(true, "?app=1");
      const da = sel => s.js(q => { const e = document.querySelector(q); if (!e || !e.checkVisibility({ visibilityProperty: true, opacityProperty: true })) return false; const r = e.getBoundingClientRect(); return r.height > 10 && r.top >= 0 && r.bottom <= innerHeight; }, sel);
      for (const [weg, auf] of [["Meldung angetippt", () => { jarvisOpen("/?act=chatonly&push=0"); }], ["Mikrofon lang gedrückt", () => { MLP.open(); }]]) {
        await s.js(() => { setMobileTab("tiles"); document.querySelector("#m-sort-btn").click(); });
        ok(await s.js(() => document.body.classList.contains("m-sort")), "Handy: Kacheln anpassen an");
        await s.js(auf); await s.js(() => { history.push({ role: "assistant", content: "Soll ich GIMP installieren?" }); renderMessages(); CONFIRM.show({ id: "x", text: "Soll ich GIMP auf dem Server installieren? Das lädt etwa 300 MB." }); });
        ok(await wird(() => da("#messages .msg:last-child")), `Handy: ${weg}: Frage steht im Chat`);
        ok(await wird(() => da(".composer")), `Handy: ${weg}: Eingabefeld da`);
        ok(await s.js(() => { const c = document.querySelector("#confirm-bar").getBoundingClientRect(), e = document.querySelector(".composer").getBoundingClientRect(); return c.width > innerWidth * .85 && c.bottom <= e.top; }), `Handy: ${weg}: Ja/Nein-Leiste breit und über dem Eingabefeld`);
        await s.js(() => { CONFIRM.hide(); setMobileTab("tiles"); });
        ok(await s.js(() => !document.body.classList.contains("m-sort") && document.querySelector("#m-sort-btn").textContent === "Anpassen"), "Handy: Anpassen ist beim Zurückkommen beendet");
      }
      await s.zu();
    }
    /* Designer › Gruppen (Sven 25.12.: „alle Gruppen und was darin ist selbst einstellen, gilt bei allen Geräten“): am PC ändern, am Handy ankommen.
       Danach müssen selbst angelegte Gruppen genauso aussehen wie die eingebauten. Läuft nach den anderen, weil es für alle offenen Seiten gilt. */
    async function eigeneGruppen() {
      const pc = await seite(false), handy = await seite(true);
      const menue = s => s.js(() => ACTS.filter(a => !a.in).map(a => a.hub ? `${a.n}(${HUB.members(a).join(" ")})` : a.id).join(" | "));
      const std = await menue(pc);
      ok(await menue(handy) === std, "Gruppen: PC und Handy starten gleich");
      const auf = (s, ziel) => s.js(z => { DS.open(true, "gruppen", z); return !!document.querySelector("#ds .gr") && document.querySelector("#ds .gr").checkVisibility(); }, ziel);
      for (const [s, wo, eig] of [[pc, "PC", "pc"], [handy, "Handy", "handy"]]) for (const z of ["pc", "handy", "spot", "r1"]) ok(await auf(s, z), `Gruppen: Reiter im Designer am ${wo} für ${z}${z === eig ? " (dieses Gerät)" : ""}`);
      await auf(pc, "pc");
      const klick = q => pc.js(q => { const e = [...document.querySelectorAll("#ds .gr " + q)].find(e => e.checkVisibility()); if (!e) return false; e.click(); return true; }, q);
      const setz = (q, v) => pc.js((q, v) => { const e = document.querySelector("#ds .gr " + q); if (!e) return false; e.value = v; e.dispatchEvent(new Event("change", { bubbles: true })); return true; }, q, v);
      // neue Gruppe über den Dialog
      ok(await klick("[data-gr=neu]"), "Gruppen: Knopf Neue Gruppe"); await warte(400);
      await pc.js(() => { document.querySelector(".jd-input").value = "Lieblinge"; document.querySelector(".jd-ok").click(); });
      ok(await wird(() => pc.js(() => !!document.querySelector("#ds .gr-k.auf") && HUB.stand().gruppen.some(g => g.n === "Lieblinge"))), "Gruppen: neue Gruppe angelegt und offen");
      ok(!(await menue(pc)).includes("Lieblinge"), "Gruppen: leere Gruppe steht nicht im Menü");
      for (const f of ["crucible", "think", "amp", "code"]) ok(await setz(".gr-k.auf [data-gr=plus]", f), `Gruppen: ${f} hinzufügen`);
      ok((await menue(pc)).includes("Lieblinge(crucible think amp code)"), "Gruppen: Inhalt stimmt: " + await menue(pc));
      await klick('.gr-k.auf [data-grf="amp"] [data-gr=fup]'); ok((await menue(pc)).includes("Lieblinge(crucible amp think code)"), "Gruppen: Reihenfolge in der Gruppe");
      ok(await setz('.gr-k.auf [data-gr=name]', "Meine Lieblinge"), "Gruppen: Name ändern");
      await klick(".gr-k.auf [data-gr=sym]"); await klick('.gr-k.auf [data-i="i-star"]');
      const n0 = await pc.js(() => ACTS.filter(a => a.hub && a.g === "tools").findIndex(a => a.n === "Meine Lieblinge"));
      await klick(".gr-k.auf [data-gr=up]"); ok(await pc.js(() => ACTS.filter(a => a.hub && a.g === "tools").findIndex(a => a.n === "Meine Lieblinge")) === n0 - 1 && await pc.js(() => ACTS.find(a => a.n === "Meine Lieblinge").i) === "i-star", "Gruppen: verschieben und Symbol");
      // Gruppe löschen: Funktionen bleiben erreichbar
      await klick('[data-grg="g-labor"] [data-gr=auf]'); await klick('.gr-k.auf [data-gr=del]');
      ok(await pc.js(() => !ACT("g-labor") && ["geist", "daten", "cyacu", "cyzw"].every(id => ACT(id) && !ACT(id).in)), "Gruppen: Löschen lässt die Funktionen im Menü");
      // Handy bekommt es (Ereignis), auch nach dem Neuladen sofort
      const soll = await menue(pc);
      ok(await wird(async () => await menue(handy) === soll, 8000), `Gruppen: Handy übernimmt\n  ${await menue(handy)}\n  ${soll}`);
      ok(await handy.js(() => { DS.open(false); return document.querySelector("#m-sheet-groups").textContent.includes("Meine Lieblinge"); }), "Gruppen: im Handy-Menü sichtbar");
      ok(await handy.js(() => { const d = document.querySelector("#ds"); DS.open(true, "gruppen"); const b = d.querySelector(".ds-body"), r = b.scrollWidth <= b.clientWidth + 1; DS.open(false); return r; }), "Gruppen: am Handy ragt nichts über den Rand");
      // Sprache
      await pc.js(() => DS.open(false));
      const sag = (s, t) => s.js(async t => { const r = await tryIntent(t, true); return r && r.say || ""; }, t);
      ok(/Lieblinge/.test(await sag(handy, "Jarvis, verschiebe das Daten-Labor in die Gruppe Meine Lieblinge")), "Gruppen: Sprachbefehl am Handy");
      ok(await wird(() => pc.js(() => ACT("daten").in && ACT(ACT("daten").in).n === "Meine Lieblinge"), 8000), "Gruppen: Sprachbefehl vom Handy kommt am PC an");
      ok(/offen/.test(await sag(pc, "Öffne meine Lieblinge")), "Gruppen: eigene Gruppe per Sprache öffnen");
      ok(JSON.stringify(await pc.js(() => ["Verschiebe Crucible in die Gruppe Labore.", "Nimm AMP aus der Gruppe Server raus", "Benenne die Gruppe Labore in Forschung um", "Erstelle eine Gruppe Werkbank mit AMP und Knoten", "Lösche die Gruppe Kreativ", "Mach die Gruppe Wohnzimmer an", "Erstelle eine Gruppe Familie", "Gruppen rückgängig"].map(t => HUB.befehl(t)))) === JSON.stringify([
        { aktion: "verschieben", funktion: "Crucible", ziel: "Labore" }, { aktion: "herausnehmen", funktion: "AMP" }, { aktion: "umbenennen", gruppe: "Labore", ziel: "Forschung" }, { aktion: "anlegen", gruppe: "Werkbank", funktion: "AMP und Knoten" },
        { aktion: "loeschen", gruppe: "Kreativ" }, null, null, { aktion: "rueckgaengig" }]), "Gruppen: Sätze richtig verstanden, Lichtgruppen nicht");
      // Gruppe mit einer Funktion ohne eigenes Fenster: Karten-Seite, alles bleibt erreichbar
      await pc.js(() => SHOW.closeAll()); await sag(pc, "Verschiebe Dokument in die Gruppe Meine Lieblinge"); await wird(() => pc.js(() => !!ACT("doc").in));
      ok(await pc.js(() => { runAct(ACT("doc").in); const p = document.querySelector("#hub-pop"); const r = p && !p.hidden && p.querySelectorAll(".hub-page-grid [data-hid]").length; p.hidden = true; return r; }) === 6, "Gruppen: mit Dokument als Karten-Seite");
      await sag(pc, "Nimm Dokument aus der Gruppe Meine Lieblinge"); ok(await wird(() => pc.js(() => !ACT("doc").in)), "Gruppen: herausnehmen per Sprache");
      await pc.zu(); await handy.zu();
      // gleiches Aussehen wie alle anderen Gruppen; herausgenommene Funktion ohne Reiter, aber mit genau einem Kopf
      await Promise.all([gruppen(false, 0, 1, ["Meine Lieblinge"]), gruppen(true, 0, 1, ["Meine Lieblinge"])]);
      const s = await seite(false);
      ok(await menue(s) !== std && await s.js(() => !!ACTS.find(a => a.n === "Meine Lieblinge")), "Gruppen: neues Gerät bekommt die Einteilung");
      await s.js(() => { runAct("geist"); }); await wird(async () => (await s.js(messen))?.koepfe === 1);
      const m = await s.js(messen) || await s.js(() => [...document.querySelectorAll(".sw")].map(e => e.outerHTML.slice(0, 900)).join() + " // " + document.elementFromPoint(innerWidth / 2, 300)?.outerHTML.slice(0, 200)); ok(m && m.koepfe === 1 && m.reiter === 0 && m.zu, "Gruppen: Verbund-Geist ohne Gruppe: ein Kopf, keine Reiter " + JSON.stringify(m));
      // Standard und Rückgängig
      await s.js(() => { SHOW.closeAll(); DS.open(true, "gruppen"); });
      const k2 = q => s.js(q => { document.querySelector("#ds .gr " + q).click(); }, q);
      await k2("[data-gr=std]"); await warte(400); await s.js(() => { document.querySelector(".jd-ok").click(); });
      ok(await wird(async () => await menue(s) === std), "Gruppen: Standard stellt alles wieder her");
      await k2("[data-gr=zurueck]"); ok(await wird(() => s.js(() => !!ACTS.find(a => a.n === "Meine Lieblinge"))), "Gruppen: Rückgängig holt die eigene Einteilung zurück");
      await s.zu();
    }
    /* Handy: Designer-Einstellungen hatten unter Gerätewahl und Vorschau nur einen schmalen Streifen (Sven 28.12.: „Nicht einstellbar“) */
    async function designer() {
      const s = await seite(true, "?app=1");
      const mass = () => s.js(() => { const b = document.querySelector("#ds .ds-body"), t = [...document.querySelectorAll("#ds .ds-tabs")].find(e => !e.hidden).getBoundingClientRect(), r = b.getBoundingClientRect();
        return { frei: Math.min(r.bottom, innerHeight - 64) - t.bottom, reiter: t.top - r.top, quer: b.scrollWidth - b.clientWidth }; });
      const gut = m => m.frei > 430 && Math.abs(m.reiter) < 2 && m.quer <= 1;
      await s.js(() => { DS.open(true); const q = document.querySelector("#ds .set-q"); q.value = "akzentfarbe"; q.dispatchEvent(new Event("input", { bubbles: true })); }); await warte(400);
      ok(await s.js(() => { const h = [...document.querySelectorAll("#ds .set-sec:not([hidden]) > h3")].find(h => /akzentfarbe/i.test(h.textContent) && h.checkVisibility()); return !!h && h.getBoundingClientRect().bottom < innerHeight * .6; }), "Handy: Designer-Suche zeigt den Treffer sofort");
      await s.js(() => { const q = document.querySelector("#ds .set-q"); q.value = ""; q.dispatchEvent(new Event("input", { bubbles: true })); });
      for (const z of ["handy", "pc", "spot", "r1", "rund"]) {
        await s.js(z => { DS.open(true, undefined, z); }, z); await warte(700);
        for (const t of await s.js(() => [...[...document.querySelectorAll("#ds .ds-tabs")].find(e => !e.hidden).querySelectorAll("[data-dstab], [data-ztab]")].map(b => b.dataset.dstab || b.dataset.ztab))) {
          await s.js(t => { const b = document.querySelector(`#ds .ds-tabs:not([hidden]) :is([data-dstab="${t}"], [data-ztab="${t}"])`); b.click(); }, t); await warte(300);
          const lang = await s.js(() => { const b = document.querySelector("#ds .ds-body"); return b.scrollHeight - b.clientHeight > 300; }), m = await mass();
          ok(lang ? gut(m) : m.frei > 200 && m.quer <= 1, `Handy: Designer ${z}/${t}: genug Platz zum Einstellen ${JSON.stringify(m)}`);
          await s.js(() => { const b = document.querySelector("#ds .ds-body"); b.scrollTop = b.scrollHeight; });
          if (lang) { const u = await mass(); ok(gut(u), `Handy: Designer ${z}/${t}: Reiter bleiben beim Scrollen oben ${JSON.stringify(u)}`); }
        }
      }
      /* Startseite des runden Displays (Sven 30.12.): Element ziehen, wird gespeichert, bleibt nach dem Neuladen */
      const ans = () => s.js(async () => (await (await fetch("/j/spot/ansicht?geraet=rund")).json()).ansicht);
      await s.js(() => SPOT.voice({ tab: "startseite" }));
      ok(await wird(() => s.js(() => document.querySelectorAll(".rst-k").length === 5 && document.querySelector(".rst-rund img").naturalWidth === 466), 15000), "Startseite: Bild und Kästen da");
      await s.js(() => { const k = document.querySelector('.rst-k[aria-label="Uhrzeit"]'), r = k.getBoundingClientRect(), x = r.x + r.width / 2, y = r.y + r.height / 2;
        for (const [t, dx, dy] of [["pointerdown", 0, 0], ["pointermove", 0, 20], ["pointermove", 2, 58], ["pointerup", 2, 58]]) k.dispatchEvent(new PointerEvent(t, { bubbles: true, cancelable: true, isPrimary: true, pointerId: 1, button: 0, clientX: x + dx, clientY: y + dy })); });
      ok(await wird(async () => { const a = await ans(), u = a.eigen.find(e => e.art === "uhr"); return a.eigen_an && u.x === 233 && u.y > 240; }), "Startseite: Ziehen speichert und rastet in der Mitte ein");
      await s.js(() => document.querySelector('[data-rst="weg"]').click()); ok(await wird(async () => (await ans()).eigen.length === 4), "Startseite: Entfernen");
      await s.js(() => document.querySelector('[data-rst="zurueck"]').click()); ok(await wird(async () => (await ans()).eigen.length === 5), "Startseite: Rückgängig");
      await s.zu();
      const p = await seite(false); await p.js(() => { DS.open(true); }); await warte(500);
      ok(await p.js(() => !document.querySelector(".ds-body #ds-ziel") && document.querySelector("#ds-tabs-hud").nextElementSibling.matches(".ds-body")), "PC: Designer-Kopf bleibt fest über dem Inhalt");
      await p.zu();
    }
    if (process.env.NUR !== "gruppen") await designer();
    if (!process.env.NUR) await Promise.all([gruppen(false, 0, 2), gruppen(false, 1, 2), gruppen(true, 0, 2), gruppen(true, 1, 2), tippen(), rueckfrage()]);
    if (process.env.NUR !== "designer") await eigeneGruppen();
    console.log(fehler.length ? `\n${fehler.length} von ${geprueft} Prüfungen falsch` : `ALLES OK (${geprueft} Prüfungen)`);
    ende(fehler.length ? 1 : 0);
  } catch (e) { console.log("::error::" + (e.stack || e)); try { console.log(fs.readFileSync(path.join(tmp, "hud.log"), "utf8").slice(-1500)); } catch {} ende(1); }
})();
