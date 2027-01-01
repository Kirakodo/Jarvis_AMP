/* KI direkt auf dem Handy im HUD (Modul HKI): welche Fragen das Handy selbst beantwortet, Antwort im Chat, „WEITER“ an den Server,
   ohne Verbindung, Verlauf nachreichen, Sprachbefehle, Einstellungen am Handy bedienbar. Echtes HUD + Chrome, nachgebaute App-Brücke.
   Aufruf: node tests/app_ki_hud_test.js   (BILDER=ordner legt Bilder ab) */
"use strict";
const { spawn } = require("child_process"), fs = require("fs"), os = require("os"), path = require("path"), net = require("net");
const ROOT = path.join(__dirname, ".."), BILDER = process.env.BILDER, PY = process.env.PYTHON || "python3";
const CHROME = [process.env.CHROME, "/opt/pw-browsers/chromium", "/usr/bin/google-chrome", "/usr/bin/chromium", "/usr/bin/chromium-browser"].find(p => p && fs.existsSync(p) && fs.statSync(p).isFile());
const warte = ms => new Promise(r => setTimeout(r, ms));
const freierPort = () => new Promise(r => { const s = net.createServer().listen(0, "127.0.0.1", () => { const p = s.address().port; s.close(() => r(p)); }); });
async function bis(f, ms, was) { const t = Date.now(); for (;;) { try { const x = await f(); if (x) return x; } catch {} if (Date.now() - t > ms) throw new Error("Zeit abgelaufen: " + was); await warte(100); } }
let fehl = 0; const ok = (b, was) => { if (!b) fehl++; console.log((b ? "ok   " : "FEHL ") + was); };

const HANDY = ["Übersetze ins Englische: Ich komme zehn Minuten später.", "Was heißt „break a leg“ auf Deutsch?", "Was bedeutet das Wort „ambivalent“?", "Erkläre mir den Unterschied zwischen Barock und Rokoko",
  "Jarvis, was ist eine Wärmepumpe?", "Warum ist der Himmel blau?", "Nenne mir drei Ideen für ein schnelles Abendessen", "Wie funktioniert ein Quantencomputer?", "Kannst du mir bitte erklären was ein Schwarzes Loch ist?",
  "Ein anderes Wort für schön", "Wie sagt man Danke auf Spanisch?"];
const SERVER = ["Wie wird das Wetter morgen?", "Mach das Licht aus", "Was ist mit meinem Drucker?", "Warum ist der Server so langsam?", "Was ist das?", "Erkläre das genauer", "Übersetze das ins Englische", "Wie heißt meine Schwester?",
  "Was kostet eine RTX 5090 gerade?", "Wer ist Bundeskanzler?", "Wie viele Gramm hat ein Pfund?", "Was bedeutet hoher Blutdruck?", "Erkläre mir den Code", "Warum geht das nicht?", "Was ist Crucible?", "Was gibt es Neues von Claude?",
  "Erinnere mich um 18 Uhr an die Wäsche", "Was ist ein Haftbefehl https://example.org", "Wie funktioniert die Heizung?", "Nenne mir meine Termine", "Warum hast du das Licht ausgemacht?", "Hallo", "Danke"];
const PASST_NICHT = ["WEITER", "Weiter.", "Als KI habe ich keinen Zugriff auf deine Daten.", "Das tut mir leid, ich kann keine Geräte steuern.", "Ich habe keine aktuellen Preisinformationen", "Ich kann dir das nicht sagen, da ich", "Das habe ich leider nicht.", "Ich brauche Zugriff auf aktuelle Informationen"];
const PASST = ["Ich empfehle dir Pasta mit Pesto.", "Eine Wärmepumpe ist eine Anlage", "Weitere Ideen: Omelett", "Das ist Rayleigh-Streuung.", "I'll be ten minutes late.", "Ich kann = I can"];

(async () => {
  if (!CHROME || typeof WebSocket === "undefined") { console.log("::error::Chrome oder Node ab 22 fehlt"); process.exit(1); }
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), "hud-hki-")), port = await freierPort();
  fs.cpSync(path.join(ROOT, "server", "hud"), path.join(tmp, "hud"), { recursive: true });
  fs.writeFileSync(path.join(tmp, "hud", "autoupdate.flag"), "0");
  const env = Object.fromEntries(Object.entries(process.env).filter(([k]) => !/^(OPEN)?JARVIS_/.test(k))), log = fs.openSync(path.join(tmp, "hud.log"), "w");
  const srv = spawn(PY, ["hud_server.py"], { cwd: path.join(tmp, "hud"), stdio: ["ignore", log, log], env: { ...env, HOME: tmp, USERPROFILE: tmp, HF_HUB_OFFLINE: "1", JARVIS_HUD_PORT: String(port), JARVIS_DATA_DIR: path.join(tmp, "data") } });
  const chr = spawn(CHROME, ["--headless=new", "--no-sandbox", "--disable-gpu", "--disable-dev-shm-usage", "--remote-debugging-port=0", "--no-first-run", "--user-data-dir=" + path.join(tmp, "chrome"), "about:blank"], { stdio: "ignore" });
  const ende = code => { srv.kill("SIGKILL"); chr.kill("SIGKILL"); try { fs.rmSync(tmp, { recursive: true, force: true, maxRetries: 3 }); } catch {} process.exit(code); };
  try {
    const zeile = await bis(() => fs.readFileSync(path.join(tmp, "chrome", "DevToolsActivePort"), "utf8").trim().split("\n"), 30000, "Chrome");
    await bis(async () => (await fetch(`http://127.0.0.1:${port}/`)).ok, 90000, "HUD-Server");
    const ws = new WebSocket(`ws://127.0.0.1:${zeile[0]}${zeile[1]}`); await new Promise((r, j) => { ws.onopen = r; ws.onerror = j; });
    let nr = 0; const offen = new Map();
    let sperre = false;
    ws.onmessage = m => { const d = JSON.parse(m.data); if (d.method === "Fetch.requestPaused") { const u = new URL(d.params.request.url); const s = d.sessionId, id = d.params.requestId;
        return void (sperre && u.pathname !== "/" ? cdp("Fetch.failRequest", { requestId: id, errorReason: "ConnectionRefused" }, s) : cdp("Fetch.continueRequest", { requestId: id }, s)).catch(() => {}); }
      const p = offen.get(d.id); if (p) { offen.delete(d.id); d.error ? p[1](new Error(d.error.message)) : p[0](d.result); } };
    const cdp = (method, params = {}, sessionId) => new Promise((r, j) => { const id = ++nr; offen.set(id, [r, j]); ws.send(JSON.stringify({ id, method, params, sessionId })); });
    const { targetId } = await cdp("Target.createTarget", { url: "about:blank" }), { sessionId } = await cdp("Target.attachToTarget", { targetId, flatten: true }), c = (m, p) => cdp(m, p, sessionId);
    const js = async (f, ...a) => { const r = await c("Runtime.evaluate", { expression: `(${f})(...${JSON.stringify(a)})`, awaitPromise: true, returnByValue: true });
      if (r.exceptionDetails) throw new Error(r.exceptionDetails.exception?.description || r.exceptionDetails.text); return r.result.value; };
    await c("Emulation.setDeviceMetricsOverride", { width: 384, height: 800, deviceScaleFactor: 2, mobile: true });
    await c("Emulation.setTouchEmulationEnabled", { enabled: true });
    await c("Emulation.setUserAgentOverride", { userAgent: "Mozilla/5.0 (Linux; Android 14) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130 Mobile Safari/537.36" });
    await c("Page.enable");
    // Nachgebaute App: antwortet wie HandyKi.java
    await c("Page.addScriptToEvaluateOnNewDocument", { source: `(${() => {
      const K = window.__K = { st: { name: "Gemma", geht: true, grund: "", da: true, bytes: 2620370976, laedt: false, geladen: 0, laeuft: true, fehler: "", tempo: 20, lesen: 200, wlan: true, auto: true, frei: 5000, sparen: false }, fragen: [], ruf: [], antwort: "", stumm: false };
      delete window.speechSynthesis;   // wie in der echten App (WebView)
      K.gesagt = []; K.stimme = true;
      const fest = { api: () => 30, sprich(id, t) { K.gesagt.push(t); if (K.stimme) { setTimeout(() => window.__sprich(id, "start"), 5); setTimeout(() => window.__sprich(id, "ende"), 30); } else setTimeout(() => window.__sprich(id, "fehler"), 5); }, geraet: () => false, geraetArt: () => "handy", version: () => "2.0.999", kiStand: () => JSON.stringify(K.st),
        kiFrage(id, j) { const f = JSON.parse(j); K.fragen.push(f); if (K.stumm) return; const t = K.antwort, m = Math.ceil(t.length / 2);
          setTimeout(() => window.__kiTeil(id, t.slice(0, m)), 20); setTimeout(() => window.__kiTeil(id, t.slice(m)), 60);
          setTimeout(() => window.__kiEnde(id, JSON.stringify({ text: t, grund: "stop", tempo: 20, lesen: 200, n: 30 })), 90); } };
      for (const n of ["kiErlaubt", "kiLaden", "kiAnhalten", "kiLoeschen", "kiWarm", "kiStopp", "sprichStopp"]) fest[n] = (...a) => { K.ruf.push([n, ...a]); return n === "kiLaden" ? K.laden || "" : undefined; };
      window.JarvisApp = new Proxy(fest, { get: (o, k) => k in o ? o[k] : typeof k === "string" && k !== "then" ? () => "" : undefined });
    }})()` });
    await c("Page.navigate", { url: `http://127.0.0.1:${port}/?app=1` });
    await bis(() => js(() => typeof HKI !== "undefined" && typeof SETUI !== "undefined" && typeof NOSCROLL !== "undefined" && J.ok), 60000, "HUD geladen");
    await warte(1500);
    const bild = async n => { if (!BILDER) return; await warte(300); fs.mkdirSync(BILDER, { recursive: true }); fs.writeFileSync(path.join(BILDER, n + ".png"), Buffer.from((await c("Page.captureScreenshot", { format: "png" })).data, "base64")); };

    ok(await js(() => HKI.da() && __K.ruf.some(r => r[0] === "kiErlaubt" && r[1] === true)), "HUD erkennt die Handy-KI und erlaubt das Laden");
    const w = await js((a, b) => [a.filter(t => !HKI.passt(t)), b.filter(t => HKI.passt(t))], HANDY, SERVER);
    ok(!w[0].length, "einfache Fragen macht das Handy " + w[0].join(" | ")); ok(!w[1].length, "alles andere macht der Server " + w[1].join(" | "));
    const n = await js((a, b) => [a.filter(t => !HKI.NEIN.test(t)), b.filter(t => HKI.NEIN.test(t))], PASST_NICHT, PASST);
    ok(!n[0].length && !n[1].length, "erkennt, wann das Modell passen muss " + JSON.stringify(n));

    // Server-Antworten nachstellen, ohne echte KI
    await js(() => { settings.voice = false; window.__S = []; window.__aus = false; const f = window.fetch;
      window.fetch = (u, o) => { const p = String(u); if (window.__aus && p.startsWith("/")) return Promise.reject(new TypeError("Failed to fetch"));
        if (p === "/j/chat/stream") { __S.push(JSON.parse(o.body).messages.at(-1).content); return Promise.resolve(new Response('data: {"t":"delta","text":"Antwort vom Server"}\n\ndata: {"t":"done","text":"Antwort vom Server"}\n\n', { headers: { "content-type": "text/event-stream" } })); }
        if (p === "/j/history" && o && o.method === "POST") (window.__H = window.__H || []).push(JSON.parse(o.body));
        return f(u, o); }; setMobileTab("chat"); });
    const frag = async (t, a) => { await js((t, a) => { __K.antwort = a; __K.fragen = []; __S.length = 0; return send(t); }, t, a); return js(() => { const m = history.at(-1); return { text: m.content, via: m.via || "", wartet: !!m.wartet, handy: __K.fragen.length, server: __S.length, frage: __K.fragen[0], html: $("#messages").lastElementChild.innerText, frei: !abortCtl }; }); };
    let r = await frag("Was ist eine Wärmepumpe?", "Eine Wärmepumpe holt Wärme aus der Luft oder dem Boden und heizt damit das Haus.");
    ok(r.handy === 1 && r.server === 0 && /holt Wärme/.test(r.html) && r.via === "KI auf dem Handy" && r.frei, "einfache Frage: Antwort vom Handy, Server bleibt frei " + JSON.stringify(r).slice(0, 200));
    ok(r.frage.messages[0].role === "system" && r.frage.messages.length === 2 && r.frage.temperature === 0, "eigenständige Frage ohne Verlauf");
    await bild("handyki_antwort");
    ok(await js(() => __H.some(h => h.role === "assistant" && /holt Wärme/.test(h.content))), "steht im gemeinsamen Verlauf");
    r = await frag("Was ist eine Quittung?", "WEITER"); ok(r.handy === 1 && r.server === 1 && r.text === "Antwort vom Server", "Handy sagt WEITER: der Server antwortet");
    r = await frag("Was ist eine Monstera?", "Als KI habe ich keinen Zugriff auf diese Informationen, tut mir leid."); ok(r.server === 1 && r.text === "Antwort vom Server", "Ausrede des Modells: der Server antwortet");
    r = await frag("Wie wird das Wetter morgen in Köln?", "Sonnig"); ok(r.handy === 0, "Aktuelles geht nie ans Handy");
    await js(() => { __K.st.tempo = 6; }); r = await frag("Was ist eine Wärmepumpe?", "x".repeat(80)); ok(r.handy === 0 && r.server === 1, "zu langsames Handy: der Server antwortet"); await js(() => { __K.st.tempo = 20; });
    await js(() => { __K.st.laeuft = false; __K.ruf = []; HKI.warmT = 0; }); r = await frag("Was ist eine Wärmepumpe?", "x".repeat(80));
    ok(r.server === 1 && await js(() => __K.ruf.some(x => x[0] === "kiWarm")), "Modell noch nicht im Speicher: Server antwortet, Handy lädt es für die nächste Frage"); await js(() => { __K.st.laeuft = true; });
    await js(() => { __K.stumm = true; __K.ruf = []; }); const t0 = Date.now(); r = await frag("Was ist eine Wärmepumpe?", ""); ok(r.server === 1 && Date.now() - t0 < 7000 && await js(() => __K.ruf.some(x => x[0] === "kiStopp")), "Handy hängt: nach 4 s übernimmt der Server"); await js(() => { __K.stumm = false; });
    await js(() => KIW.setzen("chat", "ollama:x", "X", true)); r = await frag("Was ist eine Wärmepumpe?", "x".repeat(80)); ok(r.handy === 0, "Chat fest auf ein Modell gestellt: gilt weiter"); await js(() => KIW.setzen("chat", "auto", "", true));

    // Ohne Verbindung
    await js(() => { window.__aus = true; window.__off = STATUS.offline; STATUS.offline = () => true; });
    r = await frag("Wie bekomme ich einen Knoten aus der Schnur?", "Lockere zuerst die äußeren Schlaufen und zieh dann vorsichtig mit einer Nadel.");
    ok(r.handy === 1 && r.server === 0 && /Schlaufen/.test(r.text) && r.frage.messages.length > 2, "ohne Verbindung antwortet das Handy, mit Verlauf " + r.text);
    await bild("handyki_offline");
    r = await frag("Mach das Licht aus", "Erledigt, das Licht ist aus."); ok(r.handy === 0 && r.wartet, "Befehl ohne Verbindung: wird gemerkt, nichts behauptet: " + r.text);
    r = await frag("Wie heißt meine Schwester?", "WEITER"); ok(r.handy === 1 && r.wartet, "Persönliches ohne Verbindung: wird gemerkt");
    r = await frag("Wie spät ist es?", ""); ok(/^Es ist \d\d:\d\d Uhr/.test(r.text), "Uhrzeit auch ohne Verbindung");
    await js(() => { settings.voice = true; __K.gesagt = []; });
    r = await frag("Wie faltet man ein Papierboot?", "Falte das Blatt zuerst in der Mitte. Klappe dann die Ecken nach innen, bis ein Dreieck entsteht.");
    ok(await bis(() => js(() => /Falte das Blatt.*Dreieck entsteht/s.test(__K.gesagt.join(" ")) && !isSpeaking() && !out.playing), 8000, "Vorlesen"), "ohne Verbindung liest die Stimme vom Handy die ganze Antwort vor");
    await frag("Wie spät ist es?", ""); ok(await bis(() => js(() => __K.gesagt.some(t => /^Es ist/.test(t)) && !isSpeaking()), 8000, "Uhrzeit"), "auch die Uhrzeit");
    await js(() => { __K.stimme = false; }); await frag("Wie spät ist es?", ""); ok(await bis(() => js(() => !isSpeaking() && !out.playing), 8000, "ohne Stimme"), "Handy ohne deutsche Stimme: nichts bleibt hängen");
    await js(() => { __K.stimme = true; __K.ruf = []; speechSynthesis.speak(new SpeechSynthesisUtterance("Ein langer Satz")); stopSpeaking(); }); ok(await js(() => !isSpeaking() && __K.ruf.some(x => x[0] === "sprichStopp")), "Stopp hält die Stimme an");
    await js(() => { settings.voice = false; });
    ok(await js(() => HKI.offen().some(m => m.role === "assistant" && /Schlaufen/.test(m.content))), "Gespräch wird gemerkt");
    await js(() => { STATUS.offline = () => false; }); r = await frag("Wie faltet man ein Papierschiff?", "Falte das Blatt zuerst in der Mitte und klappe dann die Ecken nach innen."); ok(r.handy === 1 && /Ecken/.test(r.text), "Verbindung bricht erst beim Fragen ab: Handy übernimmt " + r.text);
    await js(async () => { window.__aus = false; STATUS.offline = __off; ZIEL.set(null); J.ok = true; __H = []; await HKI.nachreichen(); });
    ok(await js(() => !HKI.offen().length && __H.some(h => (h.items || []).some(m => /Schlaufen/.test(m.content)))), "wieder da: Verlauf wird nachgereicht");

    // Sprache und Einstellungen
    const sag = async t => (await frag(t, "")).text;
    ok(/aus/.test(await sag("Handy-KI aus")) && await js(() => settings.handyKi === "aus" && __K.ruf.at(-1)[0] === "kiErlaubt" && __K.ruf.at(-1)[1] === false), "„Handy-KI aus“");
    r = await frag("Was ist eine Wärmepumpe?", "x".repeat(80)); ok(r.handy === 0 && r.server === 1, "aus heißt aus");
    ok(/nur noch, wenn/.test(await sag("Handy-KI nur ohne Verbindung")) && await js(() => HKI.modus() === "offline"), "„nur ohne Verbindung“");
    ok(/ist an/.test(await sag("Schalte die Handy KI ein")) && await js(() => HKI.modus() === "auto"), "„einschalten“");
    ok(/15 Wörter pro Sekunde/.test(await sag("Wie schnell ist die Handy-KI?")), "„Wie schnell ist die Handy-KI?“");
    ok(await js(() => !HKI.befehl("Welches Handy hat eine gute KI") && !HKI.befehl("Mach das Licht aus")), "andere Sätze bleiben, was sie sind");
    await js(() => { Object.assign(__K.st, { da: false, laedt: false }); __K.laden = "Kein WLAN"; });
    ok(/nicht im WLAN/.test(await sag("Lade die Handy-KI")), "ohne WLAN erst fragen"); await warte(400);
    ok(await js(() => { const b = [...document.querySelectorAll("button")].find(x => x.checkVisibility() && x.textContent.trim() === "Auf WLAN warten"); if (b) b.click(); return !!b; }), "Rückfrage im Jarvis-Stil");
    ok(await js(() => !__K.ruf.some(x => x[0] === "kiLaden" && x[1] === true)), "ohne Ja nichts über Mobilfunk");
    ok(await js(async () => { localStorage.setItem("jarvis.setTab", "all"); setMobileTab("chat"); runAct("settings"); await new Promise(r => setTimeout(r, 500)); document.querySelector('[data-settab="all"]').click();
      const h = document.querySelector('[data-sec="handyki"] > h3'), b = h.closest(".drawer-body"); b.scrollTop = 0; for (let i = 0; i < 40; i++) { const r = h.getBoundingClientRect(); if (r.height && r.top >= 0 && r.bottom < innerHeight && h.checkVisibility()) return true; b.scrollTop += 200; await new Promise(x => setTimeout(x, 20)); } return false; }), "„KI auf diesem Handy“ ist beim Durchscrollen zu finden, ohne Suche");
    for (const [name, st, sicht] of [["laedt", { da: false, laedt: true, geladen: 1.1e9 }, ["hki-modus", "hki-halt"]], ["bereit", { da: true, laedt: false }, ["hki-modus", "hki-test", "hki-weg"]], ["fehlt", { da: false, laedt: false, geladen: 0 }, ["hki-modus", "hki-laden"]]]) {
      const m = await js(async (st) => { Object.assign(__K.st, st); setMobileTab("chat"); runAct("settings"); document.querySelector('[data-settab="dev"]').click(); const s = document.querySelector('[data-sec="handyki"]'); if (!s.classList.contains("open")) s.querySelector("h3").click(); HKI.zeigen(); s.scrollIntoView(); await new Promise(r => setTimeout(r, 500));
        return { text: $("#hki-stat").innerText, felder: [...s.querySelectorAll("button, select")].filter(e => e.checkVisibility()).map(e => { const r = (e.closest(".jsel") || e).getBoundingClientRect(); return [e.id || e.className, Math.round(r.left), Math.round(r.right), Math.round(r.height)]; }) }; }, st);
      ok(sicht.every(i => m.felder.some(f => f[0] === i)) && m.felder.every(f => f[1] >= 0 && f[2] <= 384 && f[3] >= 36), `Einstellungen (${name}) am Handy bedienbar: ${m.text} ${JSON.stringify(m.felder)}`);
      await bild("handyki_einstellungen_" + name);
    }
    // Server beim Öffnen nicht da: Oberfläche aus der Kopie auf dem Handy (Kopie.java), alles andere scheitert
    await js(() => { settings.voice = false; settings.handyKi = "auto"; history.push({ role: "user", content: "Alte Frage von gestern" }); saveHistory(); }); await warte(1500);
    await c("Fetch.enable", { patterns: [{ urlPattern: "*" }] }); sperre = true;
    await c("Page.navigate", { url: `http://127.0.0.1:${port}/?app=1&leise=1&offline=1` });
    await bis(() => js(() => /offline=1/.test(location.search) && typeof HKI !== "undefined" && typeof NOSCROLL !== "undefined" && typeof KOPIE !== "undefined" && KOPIE.an && J.why), 40000, "Oberfläche ohne Server");
    await warte(2500);
    ok(await js(() => !J.ok && HKI.offline() && history.some(m => m.content === "Alte Frage von gestern")), "Server nicht da: Jarvis geht auf, mit dem alten Verlauf");
    await js(() => { setMobileTab("chat"); __K.antwort = "Lockere zuerst die äußeren Schlaufen und zieh dann vorsichtig."; return send("Wie bekomme ich einen Knoten auf?"); });
    ok(await js(() => /Schlaufen/.test(history.at(-1).content) && history.at(-1).via === "KI auf dem Handy"), "und die KI auf dem Handy antwortet");
    await bild("handyki_start_ohne_server");
    sperre = false;
    await bis(() => js(() => !/offline=1/.test(location.search) && typeof J !== "undefined" && J.ok), 40000, "zurück am Server");
    ok(await js(() => history.some(m => /Schlaufen/.test(m.content)) && !HKI.offen().length), "Server wieder da: normale Oberfläche von selbst, Gespräch bleibt");
    console.log(fehl ? `${fehl} FEHLER` : "ALLES OK"); ende(fehl ? 1 : 0);
  } catch (e) { console.log("::error::" + (e.stack || e)); try { console.log(fs.readFileSync(path.join(tmp, "hud.log"), "utf8").slice(-1500)); } catch {} ende(1); }
})();
