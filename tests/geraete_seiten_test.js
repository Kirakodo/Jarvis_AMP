/* Gruppe „Geräte“ im Aufbau der Cluster-Seite (Sven 25.12.: „alle Seiten in der Gruppe Geräte … wie die Unterseite Cluster“).
   Startet das HUD und Chrome, gibt den Seiten nachgestellte Geräte und prüft am PC und am Handy: Kacheln oben, Karten je Gerät, Hinweise unten,
   nichts ragt über den Rand, Detailseiten kommen zurück zur Übersicht, Knöpfe treffen das richtige Gerät, Eingaben überleben das Auffrischen.
   Aufruf: node tests/geraete_seiten_test.js [Ordner für Bilder]   (nur Node ab 22 und Chrome, keine Pakete) */
"use strict";
const { spawn } = require("child_process"), fs = require("fs"), os = require("os"), path = require("path"), net = require("net");
const ROOT = path.join(__dirname, ".."), BILDER = process.argv[2] || "";
const CHROME = [process.env.CHROME, "/opt/pw-browsers/chromium", "/usr/bin/google-chrome", "/usr/bin/chromium", "/usr/bin/chromium-browser"].find(p => p && fs.existsSync(p) && fs.statSync(p).isFile());
const PY = process.env.PYTHON || "python3";
const warte = ms => new Promise(r => setTimeout(r, ms));
const fehler = []; let geprueft = 0;
const ok = (b, t) => { geprueft++; if (!b) { fehler.push(t); console.log("FEHL " + t); } };
const freierPort = () => new Promise(r => { const s = net.createServer().listen(0, "127.0.0.1", () => { const p = s.address().port; s.close(() => r(p)); }); });
async function bis(f, ms, was) { const t = Date.now(); for (;;) { try { const x = await f(); if (x) return x; } catch {} if (Date.now() - t > ms) throw new Error("Zeit abgelaufen: " + was); await warte(150); } }

/* Läuft in der Seite vor allem anderen: nachgestellte Geräte statt Server, Aufträge werden nur notiert */
function attrappe() {
  const jetzt = Date.now() / 1000, min = Date.now() / 60000 | 0;
  const bef = [{ id: "neustart", n: "Neu starten", hint: "Startet das Gerät neu.", kritisch: true }, { id: "app_update", n: "App aktualisieren", hint: "Lädt die neue App." }];
  const D = window.__D = {
    "/j/esp": { geraete: [
      { id: "e1", name: "Lampe Flur", typ: "tasmota", typ_name: "Tasmota", verbindung: "wlan", adresse: "192.168.178.51", version: "14.2.0", neueste: "14.3.0", update: true, online: true, seen: jetzt - 40, status: { online: true, rssi: -58 } },
      { id: "e2", name: "ThinkKira M5", typ: "thinkkira", typ_name: "ThinkKira", modell: "m5", verbindung: "wlan", adresse: "192.168.178.60", version: "0.9.4", neueste: "0.9.4", online: true, seen: jetzt - 90, status: { online: true, akku: 76, rssi: -67 } },
      { id: "e3", name: "Lichtband <b>Küche</b>", typ: "wled", typ_name: "WLED", verbindung: "wlan", adresse: "192.168.178.52", version: "0.15.1", online: false, seen: jetzt - 90000, status: {} }],
      pc: true, handy: [], ha: true, ha_bruecke: [], suche: {}, vorschlaege: [], jobs: [], typen: { tasmota: "Tasmota" }, modelle: { m5: { name: "ThinkKira M5", geraet: "M5", repo: "x/y", seiten: ["konfigurator", "loader"], neueste: "0.9.4" } } },
    "/j/knoten": { knoten: [{ id: "k1", name: "Pi Wohnzimmer", online: true, seen: jetzt, ip: "192.168.178.70" }, { id: "k2", name: "Pi Werkstatt", online: false, seen: jetzt - 86400, ip: "192.168.178.71" }], image: "", skript: "" },
    "/j/pi": { job: null, modelle: [{ id: "pi4", n: "Raspberry Pi 4", wlan: true }, { id: "pi5", n: "Raspberry Pi 5", wlan: true }], wlan_gemerkt: "Heimnetz", name: "Pi", leicht: false },
    "/j/r1": { wlan_gemerkt: "Heimnetz", job: null, geraet: { jarvis: true, t: jetzt - 864000, ueber: "PC", sicherung: "r1-sicherung.img" }, risiko: "Beim Umflashen kann etwas schiefgehen.", text: "" },
    "/j/spot": { wlan_gemerkt: "Heimnetz", job: null, geraet: { jarvis: true, t: jetzt - 432000 }, risiko: "Beim Umflashen kann etwas schiefgehen.", text: "", modelle: {}, wege: {}, nein: [], geste: "" },
    "/j/rund": { geraete: [{ id: "aabbccddeeff", name: "Schreibtisch", online: true, gesehen: jetzt, version: "2.0.182", ip: "192.168.178.90", rssi: -57, akku: 76, laedt: true, codec: true, mikro: true, update: "2.0.190", stufe: 3, netze: ["Heimnetz", "Garten <b>x</b>"], wlan_an: "Heimnetz", zustand: { laut: 60, hell: 80, mikro_aus: false, dnd: false, wachwort: true, drehung: 0 } },
        { id: "aabbccddee00", name: "Bad <b>oben</b>", online: false, gesehen: jetzt - 7200, version: "2.0.190", ip: "", zustand: { laut: 40, hell: 50, mikro_aus: true, dnd: false, wachwort: false, drehung: 90 } }],
      firmware: "2.0.190", job: null, wlan_gemerkt: "Heimnetz", server: "https://192.168.178.10:8443", text: "", risiko: "Die Software auf dem Display wird ersetzt.", rettung: "BOOT halten, RESET drücken.",
      schritte: ["Display prüfen", "Sicherung", "Firmware laden", "Firmware aufspielen", "Display startet", "WLAN und Server eintragen", "Verbindung prüfen"], seiten: { uhr: "Uhr" } },
    "/j/handy": { job: null, wlan_gemerkt: "Heimnetz", nutzen: "Texterkennung und Aufnahmen laufen mit.", risiko: "Umflashen löscht alles.", text: "",
      handys: [{ id: "hd-0123456789", name: "Samsung Galaxy S10", modell: "SM-G973F", seit: jetzt - 86400, online: true, an: true, zustand: "bereit", grund: "", akku: 81, grad: 31, app: "2.0.200", erledigt: 12, konsole: ["12:00:01 Mit Jarvis verbunden", "12:00:09 Fertig: Texterkennung in 0,8 s"] },
        { id: "hd-0123456780", name: "Altes <b>A52</b>", modell: "SM-A525F", seit: jetzt - 86400, online: false, an: true, zustand: "", grund: "", akku: null, grad: null, app: "", erledigt: 0, konsole: [] }] },
    "/j/wege": {},
    "/j/techo5/stand": { geraete: [{ name: "Echo Küche", verbunden: true, version: "1.2", fehler: [] }], eintrag: "", adresse: "", fingerabdruck: "" },
    "/j/ruview": { conf: true, art: "server", url: "", ok: true, msg: "", server: { eingerichtet: true, zustand: "running", laeuft: true, modus: "esp32", erlaubt: "192.168.178.0/24", version: "0.6" }, zuletzt: "gerade eben",
      hist: Array.from({ length: 180 }, (_, i) => [min - 179 + i, i > 60 && i < 150 ? 1 : 0, 1]), knoten: [{ mac: "aa:bb", nr: 1, name: "Board Wohnzimmer", chip: "ESP32-S3", ssid: "Heimnetz", fertig: true }], job: null, setup: {},
      raum: { anwesend: true, personen: 1, bewegung_kraft: 34, bewegung_text: "bewegt sich leicht", rssi: -55, atmung: 14, puls: 68, sturz: false, demo: false, quelle: "esp32", frisch: true, sicherheit: 91, knoten: [{ id: 1, rssi: -54, hz: 20 }], plaetze: [], keypoints: [] } },
    "/j/cyber/netz": { pc: true, auto: true, koeder: {}, feed: [], lecks: [], leck_mails: [], fritz: { host: "", user: "", pass: false }, netz: { t: jetzt - 300, netze: ["192.168.178.0/24"], gateway: "192.168.178.1", ms: 900 },
      radar: [{ id: "n1", anzeige: "fritz.box", ip: "192.168.178.1", mac: "aa:01", hersteller: "AVM", art: "Router", dienste: ["http"], online: true, router: true }, { id: "n2", anzeige: "PC Büro", ip: "192.168.178.20", mac: "aa:02", hersteller: "ASUS", art: "PC", online: true, ich: true },
        { id: "n3", anzeige: "Unbekannt", ip: "192.168.178.99", mac: "aa:03", hersteller: "Tuya", art: "Smart Home", online: true, fremd: true }, { id: "n4", anzeige: "Tablet", ip: "192.168.178.41", mac: "aa:04", hersteller: "Samsung", art: "Tablet", online: false, gesperrt: true }],
      signale: { t: jetzt - 600, fehler: [], wlan: [{ ssid: "Heimnetz", bssid: "aa:10", signal: 88, kanal: 6, auth: "WPA3", bekannt: true }, { ssid: "Gast offen", bssid: "aa:11", signal: 41, kanal: 11, auth: "offen", offen: true }],
        bluetooth: [{ name: "", adresse: "bb:01", rssi: -71, tracker: "AirTag" }, { name: "Kopfhörer", adresse: "bb:02", rssi: -52 }] } },
    "/j/devices": { devices: [{ id: "d1", name: "Echo Spot Schlafzimmer", own_name: "Echo Spot", online: true, seen: jetzt, ip: "192.168.178.80", wake: true, stats: { cpu: 22, ram_percent: 61, ram_used_gb: .6, ram_total_gb: 1, disk_percent: 48, battery: { temp_c: 41 }, net: "WLAN", os: "Android 11", app_version: "2.0.180" }, befehle: bef },
      { id: "d3", name: "Altes Echo", online: false, seen: jetzt - 172800, stats: { os: "Android 11", host: "Amazon Echo Spot", app_version: "2.0.71" }, befehle: [] },
      { id: "d2", name: "Handy", online: true, seen: jetzt, stats: { os: "Android 15" }, befehle: bef }] },
  };
  window.__POST = [];
  const echt = window.fetch.bind(window), antwort = o => new Response(JSON.stringify(o), { status: 200, headers: { "Content-Type": "application/json" } });
  window.fetch = async (u, o = {}) => {
    const p = new URL(typeof u === "string" ? u : u.url, location.href).pathname, m = (o.method || (u && u.method) || "GET").toUpperCase();
    if (m === "GET" && D[p]) return antwort(D[p]);
    if (m === "DELETE" && p.startsWith("/j/devices/")) { const l = D["/j/devices"]; l.devices = l.devices.filter(x => "/j/devices/" + x.id !== p); return antwort({ ok: true }); }
    if (m === "POST" && (D[p] || p === "/j/geraet-befehl")) {
      const b = JSON.parse(o.body || "{}"); __POST.push([p, b]);
      if (window.__ohnePC && b.aktion === "suchen") return antwort({ ziele: [], leer: "Kein PC und kein Pi an." });
      if (p === "/j/wege") return antwort({ geraete: [], laeuft: [], orte: [], hinweise: b.suchen ? ["Kein PC und kein Pi an."] : [], gesucht: !!b.suchen });
      if (p === "/j/knoten" && b.aktion === "info") return antwort({ ok: true, daten: { modell: "Raspberry Pi 4 Model B", system: "Raspberry Pi OS", temperatur_c: 52, cpu_prozent: 12, ram_mb: [812, 3792], speicher_gb: [6.4, 29], laufzeit_h: 120, ips: ["192.168.178.70"], wlan: { ssid: "Heimnetz", signal: 74 }, jarvis: "verbunden", karte: { geraet: "sd", geschont: true, geschrieben_mb: 120, pro_tag_mb: 24 } } });
      if (p === "/j/handy" && b.aktion === "suchen") return antwort({ ziele: [{ id: "pc1", name: "PC Büro", geraete: [
        { serie: "R58M1234567", zustand: "adb", name: "Samsung Galaxy S20", modell: "SM-G980F", android: "13", ram_gb: 7.4, akku: 80, app: true, flash: true, flash_grund: "" },
        { serie: "RFCX7654321", zustand: "adb", name: "Samsung Galaxy S24", modell: "SM-S921B", android: "16", ram_gb: 7.4, akku: 64, eigen: true, app: false, flash: false, app_grund: "Geschützt: In diesem Handy steckt eine SIM-Karte, es sieht nach deinem eigenen aus.", flash_grund: "x" }] }] });
      if (p === "/j/rund" && b.aktion === "suchen") return antwort({ ziele: [{ id: "pc1", name: "PC Büro", os: "windows", server: "", displays: [{ port: "COM7", mac: "aabbccddee11", jarvis: false }, { port: "COM8", mac: "aabbccddeeff", jarvis: true, name: "Schreibtisch", version: "2.0.182", ssid: "Heimnetz", wlan: true, ip: "192.168.178.90", url: "https://192.168.178.10:8443" }],
        sicherungen: [{ name: "a.bin", mb: 16, datum: "25.12.2026 21:00" }] }, { id: "k1", name: "Pi Wohnzimmer", knoten: true, displays: [], sicherungen: [] }] });
      if (p === "/j/rund" && b.aktion === "pruefen") return antwort(b.port === "COM7" ? { port: "COM7", mac: "aabbccddee11", chip: "ESP32-S3 (QFN56)", flash: "16MB", psram: "8MB", passt: true } : { passt: false, grund: "Anderes Gerät" });
      if (p === "/j/rund" && b.aktion === "flash") { D[p].job = { titel: "Jarvis auf das runde Display", ziel_name: "PC Büro", art: "rund_flash", prozent: 42, schritt: "Firmware aufspielen", sicherung: true, fertig: false, abbrechbar: false, log: "Schreibe 42 %" }; return antwort({ meldung: "Läuft" }); }
      if (p === "/j/pi") return antwort({ ziele: [] });
      if (p === "/j/esp" && b.aktion === "update_viele") return antwort({ meldung: "Update läuft auf 2 Geräten gleichzeitig.", jobs: [{ job: "j1", name: "Lampe neu", id: "e1" }, { job: "j2", name: "ThinkKira M5", id: "e2" }], ergebnisse: [] });
      return antwort({ ok: true, meldung: "OK" });
    }
    return echt(u, o);
  };
}

(async () => {
  if (!CHROME || typeof WebSocket === "undefined") { console.log("::error::Chrome oder Node ab 22 fehlt"); process.exit(1); }
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), "hud-gseiten-")), port = await freierPort();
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
    let nr = 0; const offen = new Map(), krach = [];
    ws.onmessage = m => { const d = JSON.parse(m.data), p = offen.get(d.id); if (d.method === "Runtime.exceptionThrown") krach.push(d.params.exceptionDetails.exception?.description || d.params.exceptionDetails.text); if (p) { offen.delete(d.id); d.error ? p[1](new Error(d.error.message)) : p[0](d.result); } };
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
      const bild = async n => { if (BILDER) { await warte(500); fs.mkdirSync(BILDER, { recursive: true }); fs.writeFileSync(path.join(BILDER, `${n}-${mob ? "handy" : "pc"}.png`), Buffer.from((await c("Page.captureScreenshot", { format: "png" })).data, "base64")); } };
      await c("Page.enable"); await c("Runtime.enable");
      await c("Page.addScriptToEvaluateOnNewDocument", { source: `(${attrappe})()` });
      await c("Page.navigate", { url });
      await bis(() => js(() => typeof HUB !== "undefined" && typeof NOSCROLL !== "undefined"), 40000, "HUD geladen"); await warte(BILDER ? 9000 : 1500);
      const auf = id => js(id => { SHOW.closeAll(); FRONT.clear(); runAct(id); }, id);
      const klick = (dlg, sel) => js((d, s) => { const b = document.querySelector(`#${d} ${s}`); if (!b) return false; b.click(); return true; }, dlg, sel);
      const da = (dlg, sel, was) => bis(() => js((d, s) => { const e = document.querySelector(`#${d} ${s}`); return !!e && e.checkVisibility(); }, dlg, sel), 6000, was).catch(() => false);
      /* Ragt etwas über den Rand? (Text darf mit … enden) */
      const breit = dlg => js(d => { const b = document.querySelector(`#${d} .dlg-body`), r = b.getBoundingClientRect(); return [...b.querySelectorAll("*")].filter(e => e.checkVisibility() && !e.closest("svg, canvas, .rv-strip")).filter(e => { const q = e.getBoundingClientRect(); return q.width && q.right > r.right + 1; }).slice(0, 3).map(e => e.tagName + "." + e.className + " " + e.textContent.trim().slice(0, 30)); }, dlg);

      const SEITEN = [["espdev", "esp-dlg", 3], ["knoten", "knot-dlg", 2], ["r1", "r1-dlg", 1], ["spot", "spot-dlg", 2], ["rund", "rund-dlg", 5], ["handys", "handy-dlg", 4], ["ruview", "rv-dlg", 2], ["cynetz", null, 4], ["cysig", null, 4]];
      /* Sven (29.12.): Kein Fenster sucht von selbst am USB. Erst der Knopf sucht, und „kein PC an“ ist ein ruhiger Hinweis statt roter Meldung */
      const suchen = () => js(() => __POST.filter(([p, b]) => b.aktion === "suchen" || (p === "/j/wege" && b.suchen !== false)).map(([p]) => p).join());
      const SUCH = { r1: "r1-reload", rund: "rund-reload", handys: "handy-reload", knoten: "knot-pisuch", wege: "wege-reload" };
      await js(() => { __POST.length = 0; window.__ohnePC = true; document.querySelectorAll("#toast .tp").forEach(t => t.remove()); });
      for (const [id, knopf] of Object.entries(SUCH)) {
        await auf(id); const dlg = { knoten: "knot-dlg", handys: "handy-dlg" }[id] || id + "-dlg"; ok(await da(dlg, `.dlg-body [data-act="${knopf}"]`, id), `${wo}: ${id}: Such-Knopf fehlt`);
        await warte(id === "handys" ? 6500 : 900); ok(!(await suchen()), `${wo}: ${id}: sucht von selbst am USB`);
        ok(await js(d => /Noch nicht gesucht|SD-Karte suchen“ drücken/.test(document.querySelector(`#${d} .dlg-body`).innerText), dlg), `${wo}: ${id}: sagt nicht, dass noch nicht gesucht wurde`); await bild("ohne-suche-" + id);
        await klick(dlg, `.dlg-body [data-act="${knopf}"]`);
        ok(await bis(() => js(d => /Kein PC und kein Pi an/.test(document.querySelector(`#${d} .dlg-body`).innerText), dlg), 4000, "").catch(() => false), `${wo}: ${id}: Grund steht nach dem Suchen nicht im Fenster`);
        ok(await js(d => ![...document.querySelectorAll(`#${d} .gk-fe`)].some(e => /Kein PC/.test(e.textContent)) && ![...document.querySelectorAll("#toast .tp")].some(t => /Kein PC/.test(t.textContent)), dlg), `${wo}: ${id}: „kein PC“ kommt als Fehler`);
        await js(() => { __POST.length = 0; });
      }
      await auf("spot"); await da("spot-dlg", ".gk-g", "Spot");
      for (const t of ["umflashen", "techo5"]) { await klick("spot-dlg", `[data-act="spot-tab"][data-t="${t}"]`); await da("spot-dlg", ".gk-zur", t); await warte(700); ok(!(await suchen()), `${wo}: spot ${t}: sucht von selbst am USB`); await bild("ohne-suche-spot-" + t); await klick("spot-dlg", ".gk-zur"); await da("spot-dlg", ".gk-su", "zurück"); }
      /* „Umflashen“ ohne vorherige Suche sieht selbst nach und startet ohne Computer nichts */
      await klick("spot-dlg", '[data-act="spot-tab"][data-t="umflashen"]'); await da("spot-dlg", '[data-act="spot-start"]', "umflashen"); await js(() => { __POST.length = 0; }); await klick("spot-dlg", '[data-act="spot-start"]');
      ok(await bis(() => js(() => [...document.querySelectorAll("#toast .tp")].some(t => /Kein PC und kein Pi an/.test(t.textContent))), 4000, "").catch(() => false), `${wo}: spot: kein Grund beim Start ohne Computer`);
      ok(await js(() => __POST.map(([, b]) => b.aktion).join() === "suchen"), `${wo}: spot: startet ohne Computer`);
      await js(() => { __POST.length = 0; window.__ohnePC = false; });

      for (const [id, dlgFest, karten] of SEITEN) {
        await auf(id);
        if (["r1", "rund", "handys"].includes(id)) { await da(dlgFest, `.dlg-body [data-act="${SUCH[id]}"]`, id); await klick(dlgFest, `.dlg-body [data-act="${SUCH[id]}"]`); }
        const dlg = await bis(() => js(d => { const e = d ? document.getElementById(d) : [...document.querySelectorAll("section.gk-dlg")].find(x => !x.hidden && x.checkVisibility()); return e && !e.hidden && e.querySelector(".gk-su") ? e.id : ""; }, dlgFest), 8000, `${wo}: ${id} zeigt keine Kacheln`).catch(e => { ok(false, e.message); return ""; });
        if (!dlg) { await bild(id + "-FEHLER"); continue; }
        await bis(() => js((d, n) => document.querySelectorAll(`#${d} .gk-g`).length >= n, dlg, karten), 6000, "").catch(() => 0);
        const m = await js(d => { const e = document.getElementById(d), B = e.querySelector(".dlg-body"), k = e.querySelector(".gk-k"), cs = getComputedStyle(k), h = getComputedStyle(k.querySelector("h2")); return { n: e.querySelectorAll(".gk-g").length, ueber: [...e.querySelectorAll(".gk-k h2")].map(x => x.textContent), info: !!e.querySelector(".gk-ul"),
          mass: `${cs.borderTopLeftRadius} ${h.fontSize} ${h.textTransform}`, kaputt: /undefined|NaN|\[object/.test(B.innerText), zurueck: !!e.querySelector(".gk-zur") }; }, dlg);
        ok(m.n >= karten, `${wo}: ${id}: ${m.n} Karten statt ${karten}`);
        ok(m.info, `${wo}: ${id}: „Gut zu wissen“ fehlt`);
        ok(m.mass === "12px 10.5px uppercase", `${wo}: ${id}: anderes Maß als Cluster (${m.mass})`);
        ok(!m.kaputt, `${wo}: ${id}: undefined/NaN im Text`);
        ok(!m.zurueck, `${wo}: ${id}: Übersicht hat einen Zurück-Knopf`);
        ok(await bis(() => js(d => { const s = document.querySelector(`#${d} > .hub-tabs`), o = s && s.querySelector(".on"); if (!o) return false; const a = s.getBoundingClientRect(), r = o.getBoundingClientRect(); return r.left >= a.left - 1 && r.right <= a.right + 1; }, dlg), 3000, "").catch(() => false), `${wo}: ${id}: offener Reiter steht nicht im Bild`);
        const b = await breit(dlg); ok(!b.length, `${wo}: ${id}: ragt über den Rand: ${b.join(" | ")}`);
        await bild(id);
        if (BILDER) { await js(d => { const b = document.querySelector(`#${d} .dlg-body`); b.scrollTop = b.clientHeight * .85; }, dlg); await bild(id + "-unten"); }
      }

      /* ESP: Knopf in der Karte trifft genau dieses Gerät, Detailseite und zurück, Auswahl und Filter überleben das Auffrischen */
      await auf("espdev"); await da("esp-dlg", ".gk-g", "ESP");
      ok(await js(() => !document.querySelector("#esp-dlg .gk-g b b")), `${wo}: ESP: Name nicht maskiert`);
      await js(() => { __POST.length = 0; }); await klick("esp-dlg", '[data-act="esp-cmd"][data-g="e1"][data-c="an"]'); await warte(500);
      ok(await js(() => __POST.some(([p, b]) => p === "/j/esp" && b.aktion === "befehl" && b.id === "e1" && b.befehl === "an")), `${wo}: ESP: „An“ geht nicht an die Lampe`);
      await js(() => { const c = document.querySelector('#esp-dlg [data-sel="e3"]'); c.click(); __D["/j/esp"].geraete[0].name = "Lampe neu"; });
      ok(await da("esp-dlg", '.gk-g[data-q*="lampe neu"]', "auffrischen"), `${wo}: ESP: Übersicht hält sich nicht frisch`);
      ok(await js(() => document.querySelector('#esp-dlg [data-sel="e3"]').checked), `${wo}: ESP: Auswahl geht beim Auffrischen verloren`);
      /* Mehrere gleichzeitig updaten: Knopf für alle mit Update, Knopf für die Auswahl, je Gerät ein eigener Balken */
      await js(() => { __D["/j/esp"].geraete[1].update = true; __D["/j/esp"].geraete[1].neueste = "0.9.19"; });
      ok(await bis(() => js(() => /Alle aktualisieren \(2\)/.test(document.querySelector('#esp-dlg [data-act="esp-all-upd"]')?.textContent || "")), 9000, "").catch(() => false), `${wo}: ESP: „Alle aktualisieren (2)“ fehlt`);
      ok(await js(() => { const b = document.querySelector('#esp-dlg [data-act="esp-sel-upd"]'); return !b.disabled && b.textContent.includes("(1)"); }), `${wo}: ESP: „Ausgewählte aktualisieren (1)“ fehlt`);
      await js(() => { __POST.length = 0; }); await klick("esp-dlg", '[data-act="esp-all-upd"]');
      const frage = await bis(() => js(() => document.querySelector(".jd .jd-text")?.textContent), 4000, "Rückfrage zum Update").catch(() => ""); await js(() => document.querySelector(".jd-ok")?.click());
      ok(await bis(() => js(() => __POST.some(([p, b]) => p === "/j/esp" && b.aktion === "update_viele" && b.ids.join() === "e1,e2")), 4000, "").catch(() => false), `${wo}: ESP: Update für mehrere geht nicht hinaus`);
      ok(/2 Geräten gleichzeitig/.test(frage), `${wo}: ESP: Rückfrage nennt nicht beide Geräte`);
      ok(await bis(() => js(() => document.querySelectorAll("#esp-job .esp-j").length === 2), 4000, "").catch(() => false), `${wo}: ESP: kein Balken je Gerät`);
      await js(() => { onServerEvent({ type: "esp-job", data: { job: "j1", name: "Lampe neu", prozent: 40, fertig: false, schritt: "Lädt <b>…" } }); onServerEvent({ type: "esp-job", data: { job: "j2", name: "ThinkKira M5", prozent: 100, fertig: true, ok: true, meldung: "ThinkKira 0.9.19 ist installiert." } }); });
      const jt = await js(() => [...document.querySelectorAll("#esp-job .esp-j")].map(e => e.innerText.replace(/\s+/g, " ") + e.querySelectorAll("b").length));
      ok(jt.length === 2 && /40 % · Lädt <b>…/.test(jt[0]) && /0\.9\.19 ist installiert/.test(jt[1]) && jt[0].endsWith("1"), `${wo}: ESP: Balken falsch: ${jt.join(" | ")}`);
      { const b = await breit("esp-dlg"); ok(!b.length, `${wo}: ESP-Updates ragen über den Rand: ${b.join(" | ")}`); }
      await js(() => document.querySelector("#esp-job").scrollIntoView({ block: "center" })); await bild("espdev-updates");
      await klick("esp-dlg", '[data-act="esp-pick"][data-id="e2"]'); ok(await da("esp-dlg", '.gk-zur', "Detail"), `${wo}: ESP: Detail ohne Zurück`); await bild("espdev-geraet");
      { const b = await breit("esp-dlg"); ok(!b.length, `${wo}: ESP-Detail ragt über den Rand: ${b.join(" | ")}`); }
      await klick("esp-dlg", ".gk-zur"); ok(await da("esp-dlg", ".gk-su", "zurück"), `${wo}: ESP: Zurück führt nicht zur Übersicht`);

      /* Raspberry Pi: Werte von selbst, Detail, zurück, Name ändern */
      await auf("knoten"); ok(await da("knot-dlg", ".gk-b", "Pi-Werte"), `${wo}: Pi: keine Balken`);
      await js(() => { __POST.length = 0; }); await klick("knot-dlg", '[data-act="knot-sel"][data-id="k1"]'); ok(await da("knot-dlg", '[data-act="knot-alle"]', "Pi-Detail"), `${wo}: Pi: Detail ohne Zurück`); await warte(600); await bild("knoten-geraet");
      ok(await js(() => __POST.some(([p, b]) => p === "/j/knoten" && b.id === "k1")), `${wo}: Pi: Detail fragt den Pi nicht`);
      { const b = await breit("knot-dlg"); ok(!b.length, `${wo}: Pi-Detail ragt über den Rand: ${b.join(" | ")}`); }
      await klick("knot-dlg", '[data-act="knot-alle"]'); ok(await da("knot-dlg", ".gk-su", "zurück"), `${wo}: Pi: Zurück führt nicht zur Übersicht`);

      /* Echo Spot: alle Unterseiten gehen auf und zurück, nur Echos in der Liste, Befehl geht an das Echo */
      await auf("spot"); await da("spot-dlg", ".gk-g", "Spot");
      ok(await js(() => !/Handy/.test([...document.querySelectorAll("#spot-dlg .gk-g .gk-n")].map(x => x.textContent).join())), `${wo}: Spot: fremdes Gerät in der Liste`);
      await js(() => { __POST.length = 0; }); await klick("spot-dlg", '[data-act="spot-bef"][data-b="app_update"]'); await warte(500);
      ok(await js(() => __POST.some(([p, b]) => p === "/j/geraet-befehl" && b.geraet === "d1" && b.befehl === "app_update")), `${wo}: Spot: Befehl geht nicht an das Echo`);
      ok(await js(() => document.querySelectorAll('#spot-dlg [data-act="spot-weg"]').length === 1), `${wo}: Spot: „Entfernen“ soll nur beim Echo stehen, das weg ist`);
      await bild("spot-entfernen"); await klick("spot-dlg", '[data-act="spot-weg"][data-id="d3"]'); await warte(500); await js(() => document.querySelector(".jd-ok").click());
      ok(await bis(() => js(() => { const t = document.querySelector("#spot-dlg .gk-g").innerText; return /Schlafzimmer/.test(t) && !/Altes Echo/.test(t); }), 6000, "").catch(() => false), `${wo}: Spot: entferntes Echo steht noch da`);
      for (const t of ["ansicht", "tasten", "umflashen", "techo5"]) {
        ok(await klick("spot-dlg", `[data-act="spot-tab"][data-t="${t}"]`), `${wo}: Spot: Knopf ${t} fehlt`);
        ok(await da("spot-dlg", ".gk-zur", t), `${wo}: Spot: ${t} ohne Zurück`); await warte(500); await bild("spot-" + t);
        await klick("spot-dlg", ".gk-zur"); ok(await da("spot-dlg", ".gk-su", "zurück"), `${wo}: Spot: ${t}: Zurück führt nicht zur Übersicht`);
      }
      /* R1: Ansicht führt ins gemeinsame Fenster und zurück zum R1 */
      await auf("r1"); await da("r1-dlg", '[data-act="r1-ansicht"]', "R1"); await klick("r1-dlg", '[data-act="r1-ansicht"]');
      ok(await da("spot-dlg", '[data-act="spot-r1"]', "R1-Ansicht"), `${wo}: R1: Ansicht ohne Zurück`); await klick("spot-dlg", '[data-act="spot-r1"]'); ok(await da("r1-dlg", ".gk-su", "R1"), `${wo}: R1: Zurück führt nicht zum R1`);

      /* Rundes Display: Regler und Schalter treffen das richtige Gerät, Aussehen mit Server-Bild und zurück, Flashen erst nach Prüfung und Ja */
      await auf("rund"); await klick("rund-dlg", '[data-act="rund-reload"]'); await da("rund-dlg", '[data-act="rund-flash"]', "Rund");
      ok(await js(() => !document.querySelector("#rund-dlg .gk-n b b")), `${wo}: Rund: Name nicht maskiert`);
      ok(await bis(() => js(() => { const i = document.querySelector("#rund-dlg .rund-bild"); return i && i.naturalWidth === 466; }), 9000, "").catch(() => false), `${wo}: Rund: Bild vom Display fehlt`);
      ok(await js(() => /Akku, lädt/.test(document.querySelector("#rund-body").innerText)), `${wo}: Rund: Akku fehlt`);
      await js(() => { __POST.length = 0; const q = k => document.querySelector(`#rund-dlg [data-k="${k}"][data-id="aabbccddeeff"]`); q("mikro").click(); const l = q("laut"); l.value = 35; l.dispatchEvent(new Event("input", { bubbles: true })); l.dispatchEvent(new Event("change", { bubbles: true })); }); await warte(400);
      ok(await js(() => __POST.some(([p, b]) => p === "/j/rund" && b.aktion === "setzen" && b.id === "aabbccddeeff" && b.mikro_aus === true) && __POST.some(([, b]) => b.laut === 35)), `${wo}: Rund: Mikrofon/Lautstärke kommen nicht an`);
      await klick("rund-dlg", '[data-act="rund-ansicht"]'); ok(await da("spot-dlg", '[data-act="spot-rund"]', "Aussehen"), `${wo}: Rund: Aussehen ohne Zurück`);
      ok(await bis(() => js(() => { const i = document.querySelector("#spot-dlg .spot-prev img"); return i && i.naturalWidth === 466 && document.querySelectorAll("#spot-dlg .spot-grp").length > 6; }), 9000, "").catch(() => false), `${wo}: Rund: Vorschau oder Einstellungen fehlen`);
      ok(await js(() => ![...document.querySelectorAll("#spot-dlg .spot-grp")].some(g => g.children.length < 2) && !/undefined|Echo Spot/.test(document.querySelector("#spot-body").innerText)), `${wo}: Rund: leere Gruppe oder falsches Gerät im Text`);
      { const b = await breit("spot-dlg"); ok(!b.length, `${wo}: Rund-Aussehen ragt über den Rand: ${b.join(" | ")}`); }
      { const alt = await js(() => document.querySelector("#spot-dlg .spot-prev img").src); await js(() => { const s = document.querySelector('#spot-dlg select[data-k="uhr"]'); s.value = "analog"; s.dispatchEvent(new Event("change", { bubbles: true })); });
        ok(await bis(() => js(a => { const i = document.querySelector("#spot-dlg .spot-prev img"); return i.src !== a; }, alt), 6000, "").catch(() => false), `${wo}: Rund: Vorschau bleibt nach einer Änderung stehen`); await warte(700); await bild("rund-aussehen");
        ok(await js(async () => (await (await fetch("/j/spot/ansicht?geraet=rund")).json()).ansicht.uhr === "analog"), `${wo}: Rund: Aussehen nicht gespeichert`); }
      /* Seiten wählen, Belegung, Vorschau jeder Seite (Sven 29.12.) */
      { const roh = await js(() => [...document.querySelectorAll("#spot-dlg .spot-form option, #spot-dlg .spot-order li > span")].map(o => o.textContent).filter(t => /^[a-z]+(_[a-z0-9]+)*$/.test(t)));
        ok(!roh.length, `${wo}: Rund: Einstellung ohne Namen: ${roh.join(", ")}`);
        const wahl = () => js(() => fetch("/j/spot/ansicht?geraet=rund").then(r => r.json()).then(j => j.ansicht));
        await js(() => { const s = document.querySelector('#spot-dlg select[data-act="spot-dazu"][data-k="seiten"]'); s.closest("details").open = true; s.value = "musik"; s.dispatchEvent(new Event("change", { bubbles: true })); });
        ok(await bis(async () => (await wahl()).seiten.at(-1) === "musik", 6000, "").catch(() => false), `${wo}: Rund: Seite kommt nicht dazu`);
        await js(() => document.querySelector('#spot-dlg [data-act="spot-raus"][data-k="seiten"][data-i="0"]').click());
        ok(await bis(async () => !(await wahl()).seiten.includes("wetter"), 6000, "").catch(() => false), `${wo}: Rund: Seite lässt sich nicht entfernen`);
        await js(() => { const s = document.querySelector('#spot-dlg select[data-k="wisch_hoch"]'); s.closest("details").open = true; s.value = "timer"; s.dispatchEvent(new Event("change", { bubbles: true })); });
        ok(await bis(async () => (await wahl()).wisch_hoch === "timer", 6000, "").catch(() => false), `${wo}: Rund: Wischen nicht gespeichert`);
        await js(() => { document.querySelectorAll("#spot-dlg .spot-grp").forEach(g => { g.open = true; }); const s = document.querySelector('#spot-dlg select[data-act="spot-prev-wahl"]'); s.value = [...s.options].find(o => o.textContent === "Timer").value; s.dispatchEvent(new Event("change", { bubbles: true })); });
        ok(await bis(() => js(() => /seite=timer/.test(document.querySelector("#spot-dlg .spot-prev img").src)), 6000, "").catch(() => false), `${wo}: Rund: Vorschau zeigt die gewählte Seite nicht`);
        const b = await breit("spot-dlg"); ok(!b.length, `${wo}: Rund-Belegung ragt über den Rand: ${b.join(" | ")}`);
        await js(() => document.querySelector('#spot-dlg [data-g="Tasten am Display"]').scrollIntoView()); await warte(400); await bild("rund-belegung");
        await js(() => document.querySelector('#spot-dlg [data-g="Seiten und Menü"]').scrollIntoView()); await warte(300); await bild("rund-seiten"); }
      await klick("spot-dlg", '[data-act="spot-rund"]'); await da("rund-dlg", '.dlg-body [data-act="rund-reload"]', "Rund"); await klick("rund-dlg", '.dlg-body [data-act="rund-reload"]'); await da("rund-dlg", '[data-act="rund-flash"][data-p="COM7"]', "Rund");
      await js(() => { __POST.length = 0; document.querySelector("#rund-ssid").value = "Neues Netz"; document.querySelector("#rund-url").value = "192.168.178.11:8443"; });
      await klick("rund-dlg", '[data-act="rund-flash"][data-p="COM7"]'); const jw = await bis(() => js(() => { const b = [...document.querySelectorAll("button")].find(x => x.checkVisibility() && x.textContent.trim() === "Flashen"); return !!b; }), 6000, "").catch(() => false);
      ok(jw && await js(() => __POST.some(([, b]) => b.aktion === "pruefen") && !__POST.some(([, b]) => b.aktion === "flash")), `${wo}: Rund: Flashen fragt nicht vorher`); await bild("rund-frage");
      await js(() => [...document.querySelectorAll("button")].find(x => x.checkVisibility() && x.textContent.trim() === "Flashen").click()); ok(await da("rund-dlg", "#rund-job", "Auftrag"), `${wo}: Rund: kein Fortschritt`);
      ok(await js(() => __POST.some(([, b]) => b.aktion === "flash" && b.ja === true && b.port === "COM7" && b.mac === "aabbccddee11" && b.ssid === "Neues Netz" && b.server === "192.168.178.11:8443")), `${wo}: Rund: WLAN/Server/Anschluss gehen beim Flashen verloren`); await bild("rund-flashen");
      await js(() => { __D["/j/rund"].job = null; });
      /* mehrere WLANs je Display, Eingaben auf einem runden Bildschirm (Echo Spot) mit der runden Tastatur */
      await js(() => { __D["/j/rund"].job = null; RUND.open(true); }); await da("rund-dlg", '[data-act="rund-netzneu"]', "Rund");
      ok(await js(() => { const d = document.querySelector('#rund-dlg [data-act="rund-netzneu"][data-id="aabbccddeeff"]').closest("details"); d.open = true; d.scrollIntoView(); return /Heimnetz · verbunden/.test(d.innerText) && /Garten <b>x<\/b>/.test(d.innerText); }), `${wo}: Rund: WLAN-Liste fehlt`); await warte(300); await bild("rund-wlans");
      await js(() => { __POST.length = 0; const q = s => document.querySelector(s); q("#rund-nn-aabbccddeeff").value = "Werkstatt"; q("#rund-np-aabbccddeeff").value = "geheim-1234"; q('#rund-dlg [data-act="rund-netzneu"][data-id="aabbccddeeff"]').click(); });
      ok(await bis(() => js(() => __POST.some(([, b]) => b.aktion === "wlan_neu" && b.id === "aabbccddeeff" && b.ssid === "Werkstatt" && b.passwort === "geheim-1234") && !document.querySelector("#rund-np-aabbccddeeff").value), 4000, "").catch(() => false), `${wo}: Rund: WLAN hinzufügen`);
      await c("Emulation.setDeviceMetricsOverride", { width: 480, height: 480, deviceScaleFactor: 1, mobile: true });
      const tast = await js(async () => {
        const w = ms => new Promise(r => setTimeout(r, ms)), aus = [], P = (el, t, x, y) => el.dispatchEvent(new PointerEvent(t, { bubbles: true, cancelable: true, pointerId: 1, clientX: x, clientY: y }));
        const f = document.createElement("input"); f.setAttribute("aria-label", "Probe"); f.style.cssText = "position:fixed;left:200px;top:200px;z-index:2147483000"; let enter = 0, eing = 0; f.addEventListener("keydown", e => { if (e.key === "Enter") enter++; }); f.addEventListener("input", () => eing++);
        document.body.append(f); f.focus(); await w(50); if (RTAST.offen) aus.push("geht ohne runden Bildschirm auf"); f.blur();
        document.body.classList.add("rund"); await w(1000); f.focus(); await w(50); if (RTAST.offen) aus.push("geht ohne Tippen auf"); f.blur();
        P(f, "pointerdown", 210, 210); f.focus(); f.click(); await w(80);
        if (!RTAST.offen || f.inputMode !== "none") aus.push("geht beim Tippen nicht auf");
        const T = document.querySelector("#rtast"), taste = async (z, ms = 20) => { const t = [...T.querySelectorAll(".rt-t")].find(x => x.dataset.z === z); if (!t) { aus.push("fehlt: " + z); return; } const r = t.getBoundingClientRect(), x = r.left + r.width / 2, y = r.top + r.height / 2; P(T, "pointerdown", x, y); await w(ms); P(T, "pointerup", x, y); };
        for (const e of ["abc", "zahl", "zeichen"]) { for (const t of T.querySelectorAll(".rt-t")) { const r = t.getBoundingClientRect(); for (const [x, y] of [[r.left, r.top], [r.right, r.top], [r.left, r.bottom], [r.right, r.bottom]]) if (Math.hypot(x - 240, y - 240) > 241) aus.push("Taste ragt über den Kreis: " + e + t.textContent); } await taste(e === "abc" ? "1" : e === "zahl" ? "#" : "a"); }
        f.value = ""; RTAST.auf(f);
        for (const z of ["O", "m", "a", "_", "ö", "1", "&", "#", "‗", "a", "ß"]) await taste(z);
        await taste("w", 650); await taste("x"); await taste("⌫");
        if (f.value !== "Oma ö&_ß2") aus.push("getippt wurde „" + f.value + "“"); if (eing < 8) aus.push("Eingabe-Ereignis fehlt");
        window.__rt = { f, enter: () => enter, taste }; return aus; });
      await bild("rund-tastatur");
      const tast2 = await js(async () => { const { f, enter, taste } = window.__rt; await taste("O"); const aus = []; if (![...document.querySelectorAll("#rtast .rt-t")].length) aus.push("leer"); const okT = [...document.querySelectorAll("#rtast .rt-t")].at(-1), r = okT.getBoundingClientRect(), T = document.querySelector("#rtast");
        if (RTAST.offen) for (const t of ["pointerdown", "pointerup"]) T.dispatchEvent(new PointerEvent(t, { bubbles: true, cancelable: true, pointerId: 1, clientX: r.left + 9, clientY: r.top + 9 }));
        if (RTAST.offen || enter() !== 1 || document.activeElement === f) aus.push("OK schließt nicht oder schickt nicht ab"); f.remove(); document.body.classList.remove("rund"); return aus; });
      ok(!tast.length && !tast2.length, `${wo}: Runde Tastatur: ${[...tast, ...tast2].join(", ")}`);
      await c("Emulation.setDeviceMetricsOverride", { width: mob ? 412 : 1440, height: mob ? 830 : 900, deviceScaleFactor: BILDER ? 2 : 1, mobile: mob });
      /* und im Designer */
      await js(() => { SHOW.closeAll(); FRONT.clear(); DS.open(true); }); await bis(() => js(() => { const b = document.querySelector('#ds-ziel [data-ziel="rund"]'); if (b) b.click(); return !!b; }), 6000, "").catch(() => 0);
      ok(await bis(() => js(() => { const i = document.querySelector("#ds-dev .spot-prev img"); return i && i.naturalWidth === 466; }), 9000, "").catch(() => false), `${wo}: Rund: fehlt im Designer`); await bild("rund-designer"); await js(() => DS.open(false));

      /* WLAN-Sensor: Schalter schaltet wirklich, Reiter zurück */
      await auf("ruview"); await da("rv-dlg", '[data-act="rv-an"]', "Sensor");
      for (const t of ["setup", "knoten", "hilfe"]) { await klick("rv-dlg", `[data-act="rv-tab"][data-tab="${t}"]`); ok(await da("rv-dlg", ".gk-zur", t), `${wo}: Sensor: ${t} ohne Zurück`); await bild("ruview-" + t); await klick("rv-dlg", ".gk-zur"); ok(await da("rv-dlg", ".gk-su", "zurück"), `${wo}: Sensor: ${t}: Zurück geht nicht`); }
      await js(() => { __D["/j/ruview"].server.laeuft = false; __D["/j/ruview"].server.zustand = "exited"; }); await auf("ruview"); await bis(() => js(() => { const i = document.querySelector('#rv-dlg [data-act="rv-an"]'); return i && !i.checked; }), 6000, "Sensor aus").catch(() => ok(false, `${wo}: Sensor: Schalter zeigt nicht „aus“`));
      await js(() => { __POST.length = 0; }); await klick("rv-dlg", '[data-act="rv-an"]'); await warte(500);
      ok(await js(() => __POST.some(([p, b]) => p === "/j/ruview" && b.aktion === "start" && b.modus === "esp32" && b.erlaubt === "192.168.178.0/24")), `${wo}: Sensor: Einschalten startet nicht mit den alten Einstellungen`);

      /* Netz-Radar: Filter, Eintippen bleibt beim Auffrischen */
      await auf("cynetz"); const nd = await bis(() => js(() => { const e = [...document.querySelectorAll("section.gk-dlg")].find(x => !x.hidden && x.checkVisibility() && x.querySelector("#cy-fu")); return e && e.id; }), 6000, "Netz-Radar");
      await klick(nd, '[data-act="cy-nfil"][data-f="fremd"]'); ok(await js(d => document.querySelectorAll(`#${d} .gk-g`).length === 1, nd), `${wo}: Radar: Filter „Fremd“ geht nicht`);
      await js(() => { const i = document.querySelector("#cy-fu"); i.focus(); i.value = "sven"; __D["/j/cyber/netz"].radar[2].anzeige = "Steckdose"; }); await warte(7000);
      ok(await js(() => document.querySelector("#cy-fu").value === "sven"), `${wo}: Radar: Eingabe geht beim Auffrischen verloren`);
      await js(() => document.activeElement.blur()); ok(await bis(() => js(d => /Steckdose/.test(document.querySelector(`#${d} .gk-gs`).textContent), nd), 9000, "").catch(() => false), `${wo}: Radar: hält sich nicht frisch`);
      ok(await js(() => document.querySelector("#cy-fu").value === "sven"), `${wo}: Radar: Eingabe nach dem Auffrischen weg`);
      await cdp("Target.disposeBrowserContext", { browserContextId });
    }
    ok(!krach.length, "Fehler in der Seite: " + [...new Set(krach)].slice(0, 5).join(" || "));
    console.log(fehler.length ? `${fehler.length} von ${geprueft} Prüfungen falsch` : `OK: ${geprueft} Prüfungen, Gruppe Geräte wie Cluster (PC und Handy)`);
    ende(fehler.length ? 1 : 0);
  } catch (e) { console.log("::error::" + (e.stack || e)); try { console.log(fs.readFileSync(path.join(tmp, "hud.log"), "utf8").slice(-2000)); } catch {} ende(1); }
})();
