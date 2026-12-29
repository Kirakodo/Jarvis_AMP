// Stream-Deck-Plugin "DevSven Status": Tasten zeigen den echten Stand, auch wenn er woanders geaendert wurde.
// PC-Ton, Mikrofon, Programme und Medien kommen direkt aus Windows (jarvis-audio.ps1, laeuft auch ohne Jarvis).
// Rollos kommen direkt vom Shelly im Heimnetz.
// Jarvis und Home Assistant kommen ueber das offene Jarvis-Fenster auf diesem PC. Hier liegen keine Zugangsdaten.
// Ausserdem: Verknuepfungen "Profil gehoert zu Programm" nach Programm-Updates nachziehen (verknuepfung.js).
"use strict";
const fs = require("node:fs"), path = require("node:path"), http = require("node:http"), { spawn } = require("node:child_process");
const { wache } = require("./verknuepfung.js");

const JARVIS = process.env.JARVIS_ADRESSE || "http://127.0.0.1:8765";
const SYMBOLE = JSON.parse(fs.readFileSync(path.join(__dirname, "symbole.json"), "utf8"));
const FARBE = { an: "#8FA8FF", gut: "#5DC98A", licht: "#FFD166", stumm: "#F0605A", aus: "#7C86A0" };
const JARVIS_TASTEN = {  // Einstellung: [Feld im Stand, Befehl beim Druecken, an, aus]
  aufnahme: ["aufnahme", "mic", ["mic", "Hört zu", "gut"], ["mic", "Sprechen", "an"]],
  vorlesen: ["vorlesen", "stumm", ["message-square", "Stimme an", "an"], ["message-square-off", "Stimme aus", "stumm"]],
  zuhoeren: ["zuhoeren", "zuhoeren", ["notebook-pen", "Schreibt mit", "gut"], ["notebook-pen", "Mitschrift", "aus"]],
  taetig: ["", "still", ["orbit", "Bereit", "an"], ["orbit", "Bereit", "an"]],
};

const ROLLO = {  // Shelly mit Rollladen-Steuerung im Heimnetz: [Symbol, Beschriftung, Befehl]
  auf: ["arrow-up-from-line", "Rollo auf", "go=open"], zu: ["arrow-down-to-line", "Rollo zu", "go=close"], halt: ["circle-pause", "Halt", "go=stop"],
  25: ["blinds", "25 % offen", "go=to_pos&roller_pos=25"], 50: ["blinds", "50 % offen", "go=to_pos&roller_pos=50"], 75: ["blinds", "75 % offen", "go=to_pos&roller_pos=75"],
};
const HEIMNETZ = /^(10\.\d{1,3}|192\.168|172\.(1[6-9]|2\d|3[01]))\.\d{1,3}\.\d{1,3}$/;

const esc = s => String(s).replace(/[&<>"']/g, c => `&#${c.charCodeAt(0)};`);
const kurz = (s, n) => (s = String(s || "").trim(), s.length > n ? s.slice(0, n - 1).trim() + "…" : s);

/** Ein Bild: Symbol, Beschriftung, zweite Zeile. Balken (0..100) fuer die Lautstaerke. */
function bild(symbol, text, farbe, unten = "", balken = null) {
  const c = FARBE[farbe] || FARBE.aus, t = kurz(text, 13), gr = Math.min(23, Math.floor(134 / (Math.max(1, t.length) * 0.64)));
  const zwei = unten || balken !== null;
  return `<svg xmlns="http://www.w3.org/2000/svg" width="144" height="144" viewBox="0 0 144 144"><defs><linearGradient id="g" x1="0" y1="0" x2="0.4" y2="1"><stop offset="0" stop-color="#1d2436"/><stop offset="1" stop-color="#0a0d16"/></linearGradient></defs>`
    + GRUND
    + `<g transform="translate(${zwei ? 42 : 35} ${zwei ? 10 : 14}) scale(${zwei ? 2.5 : 3.08})" fill="none" stroke="${c}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">${SYMBOLE[symbol] || SYMBOLE.power}</g>`
    + `<text x="72" y="${zwei ? 98 : 124}" font-family="Segoe UI, DejaVu Sans, sans-serif" font-weight="bold" font-size="${gr}" fill="#ffffff" text-anchor="middle">${esc(t)}</text>`
    + (balken !== null ? `<rect x="22" y="114" width="100" height="8" rx="4" fill="#2b344b"/><rect x="22" y="114" width="${Math.max(0, Math.min(100, balken))}" height="8" rx="4" fill="${c}"/>`
      : unten ? `<text x="72" y="126" font-family="Segoe UI, DejaVu Sans, sans-serif" font-weight="bold" font-size="20" fill="${c}" text-anchor="middle">${esc(kurz(unten, 13))}</text>` : "")
    + `</svg>`;
}

/** Welches Bild gehoert zu welcher Taste? Unbekannter Stand wird grau gezeigt, nie geraten. */
function zeichne(art, e, s) {
  if (art === "ton" || art === "mikro") {
    const v = s.audio && s.audio[art === "ton" ? "ausgabe" : "eingabe"], ton = art === "ton";
    if (!v) return bild(ton ? "volume-x" : "mic-off", ton ? "PC-Ton" : "Mikrofon", "aus", s.audio ? "fehlt" : "…");
    if (ton && (e.druck === "lauter" || e.druck === "leiser"))
      return bild(e.druck === "lauter" ? "volume-2" : "volume-1", v.stumm ? "Stumm" : `${v.lautstaerke} %`, v.stumm ? "stumm" : "an", "", v.lautstaerke);
    if (v.stumm) return bild(ton ? "volume-x" : "mic-off", ton ? "PC-Ton" : "Mikrofon", "stumm", "stumm");
    return bild(ton ? "volume-2" : "mic", ton ? "PC-Ton" : "Mikrofon", ton ? "an" : "gut", ton ? `an, ${v.lautstaerke} %` : "an");
  }
  if (art === "programm") {
    const n = e.name || "", p = s.programme[n.toLowerCase()];
    if (!n) return bild("music", "Programm", "aus", "auswählen");
    if (!p) return bild("music", n, "aus", "kein Ton");
    return bild(p.stumm ? "volume-x" : "music", n, p.stumm ? "stumm" : "an", p.stumm ? "stumm" : `an, ${p.lautstaerke} %`);
  }
  if (art === "medien") {
    const m = s.medien;
    if (!m || !m.da) return bild("play", "Medien", "aus", m ? "nichts da" : "…");
    return m.spielt ? bild("pause", "Medien", "gut", "läuft") : bild("play", "Medien", "an", "Pause");
  }
  if (art === "jarvis") {
    const j = s.jarvis, t = JARVIS_TASTEN[e.was] || JARVIS_TASTEN.taetig;
    if (!j) return bild(t[2][0], "Jarvis", "aus", "nicht offen");
    if (t[0]) return bild(...(j[t[0]] ? t[2] : t[3]));
    if (j.aufnahme) return bild("mic", "Jarvis", "gut", "hört zu");
    if (j.arbeitet) return bild("orbit", "Jarvis", "licht", "arbeitet");
    if (j.spricht) return bild("message-square", "Jarvis", "gut", "spricht");
    return bild("orbit", "Jarvis", "an", j.hoert ? "hört hin" : "bereit");
  }
  if (art === "ha") {
    const id = e.geraet || "", typ = id.split(".")[0], z = s.ha[id];
    const sy = { light: ["lightbulb", "lightbulb-off"], fan: ["fan", "fan"], media_player: ["tv", "tv"], switch: ["plug", "plug"] }[typ] || ["power", "power"];
    const name = e.name || id.split(".")[1] || "Gerät";
    if (!id) return bild("power", "Gerät", "aus", "auswählen");
    if (!s.jarvis) return bild(sy[1], name, "aus", "Jarvis zu");
    if (z === undefined || z === "unavailable" || z === "unknown") return bild(sy[1], name, "aus", z === undefined ? "…" : "nicht da");
    const an = z !== "off" && z !== "standby";
    return bild(sy[an ? 0 : 1], name, an ? "licht" : "aus", typ === "media_player" ? { playing: "läuft", paused: "Pause" }[z] || (an ? "an" : "aus") : an ? "an" : "aus");
  }
  if (art === "rollo") {
    const r = s.rollo[e.adresse], t = ROLLO[e.was], auf = r && r.state === "open", zu = r && r.state === "close";
    if (!r) return bild(t ? t[0] : "blinds", t ? t[1] : "Rollo", "aus", e.adresse ? "nicht da" : "Adresse?");
    if (!t) return bild("blinds", "Rollo", auf || zu ? "licht" : "an", auf ? "fährt auf" : zu ? "fährt zu" : r.current_pos >= 100 ? "offen" : r.current_pos <= 0 ? "zu" : `${r.current_pos} % offen`);
    if (e.was === "halt") return bild(t[0], t[1], auf || zu ? "stumm" : "aus");
    if (e.was === "auf" || e.was === "zu") return bild(t[0], t[1], (e.was === "auf" ? auf : zu) ? "licht" : "an");
    return bild(t[0], t[1], !auf && !zu && Math.abs(r.current_pos - e.was) <= 3 ? "gut" : "an", "", +e.was);
  }
  return bild("power", "?", "aus");
}
const GRUND = '<rect width="144" height="144" fill="url(#g)"/>';

/** Dauerlaufender Windows-Helfer: eine Zeile hin, eine Zeile zurueck. */
class Helfer {
  constructor(befehl, args) { this.befehl = befehl; this.args = args; this.reihe = Promise.resolve(); this.p = null; this.pause = 0; }
  start() {
    const p = this.p = spawn(this.befehl, this.args, { windowsHide: true, stdio: ["pipe", "pipe", "ignore"] });
    let rest = ""; p.erste = true;
    p.stdout.setEncoding("utf8");
    p.stdout.on("data", d => { rest += d; let i; while ((i = rest.indexOf("\n")) >= 0) { const z = rest.slice(0, i); rest = rest.slice(i + 1); if (p.antwort) p.antwort(z); } });
    const weg = () => { if (this.p === p) { this.p = null; this.pause = Date.now() + 5000; } if (p.antwort) p.antwort(null); };
    p.on("error", weg); p.on("exit", weg); p.stdin.on("error", () => {});
  }
  frage(op, args = {}) {
    const r = this.reihe.then(() => new Promise(fertig => {
      if (!this.p) { if (Date.now() < this.pause) return fertig(null); this.start(); }
      const p = this.p, uhr = setTimeout(() => { p.antwort = null; p.kill(); if (this.p === p) this.p = null; fertig(null); }, p.erste ? 45000 : 8000);  // erster Start uebersetzt C#
      p.antwort = z => { clearTimeout(uhr); p.antwort = null; p.erste = false; let j = null; try { j = JSON.parse(z); } catch {} fertig(j); };
      p.stdin.write(JSON.stringify({ op, args }).replace(/[\u0080-\uffff]/g, c => "\\u" + c.charCodeAt(0).toString(16).padStart(4, "0")) + "\n");
    }));
    this.reihe = r.catch(() => {});
    return r;
  }
  ende() { if (this.p) this.p.kill(); }
}

/** Bewusst nicht fetch(): das schickt wie ein Browser Sec-Fetch-Mode mit, und Jarvis lehnt Browser hier ab. */
function hole(url) {
  return new Promise(fertig => {
    http.get(url, { signal: AbortSignal.timeout(4000) }, r => {
      let t = "";
      r.setEncoding("utf8").on("data", d => { t += d; }).on("error", () => fertig(null))
        .on("end", () => { try { fertig(r.statusCode === 200 ? JSON.parse(t) : null); } catch { fertig(null); } });
    }).on("error", () => fertig(null));
  });
}
const jarvis = (weg, params) => hole(`${JARVIS}${weg}?${new URLSearchParams(params)}`);
/** Nur Adressen im Heimnetz (oder das nachgebaute Shelly im Test). */
const shelly = (adresse, befehl) => HEIMNETZ.test(adresse || "") || adresse && adresse === process.env.SHELLY_TEST ? hole(`http://${adresse}/roller/0${befehl ? "?" + befehl : ""}`) : Promise.resolve(null);

function starte({ port, uuid, register }, helfer) {
  const ws = new WebSocket(`ws://127.0.0.1:${port}`), tasten = new Map();
  const stand = { audio: null, programme: {}, medien: null, jarvis: null, ha: {}, rollo: {} };
  const sende = (event, context, payload, mehr) => ws.readyState === 1 && ws.send(JSON.stringify({ event, context, payload, ...mehr }));
  const hat = (...a) => [...tasten.values()].filter(t => a.includes(t.art));

  function male() {
    for (const [ctx, t] of tasten) {
      let b = zeichne(t.art, t.e, stand);
      if (t.e.grund === "ohne") b = b.replace(GRUND, "");
      if (b !== t.bild) { t.bild = b; sende("setImage", ctx, { image: "data:image/svg+xml;charset=utf8," + encodeURIComponent(b), target: 0 }); }
    }
  }
  async function windows() {
    if (hat("ton", "mikro").length) { const r = await helfer.frage("kurz"); stand.audio = r && !r.fehler ? r : null; }
    for (const n of new Set(hat("programm").map(t => (t.e.name || "").toLowerCase()).filter(Boolean))) {
      const r = await helfer.frage("app", { name: n }), a = r && r.apps && r.apps.length ? r.apps : null;
      stand.programme[n] = a && { stumm: a.every(x => x.stumm), lautstaerke: Math.max(...a.map(x => x.lautstaerke)) };
    }
    if (hat("medien").length) { const r = await helfer.frage("medien"); stand.medien = r && !r.fehler ? r : null; }
  }
  async function vonJarvis() {
    const ids = [...new Set(hat("ha").map(t => t.e.geraet).filter(Boolean))].slice(0, 60);
    if (!hat("jarvis", "ha").length) return;
    const r = await jarvis("/local/taste/stand", { ha: ids.join(",") });
    stand.jarvis = r && r.hud ? r.jarvis : null; stand.ha = r && r.hud ? r.ha : {};
  }
  async function vomRollo() {
    for (const a of new Set(hat("rollo").map(t => t.e.adresse).filter(Boolean))) { const r = await shelly(a); stand.rollo[a] = r && r.state ? r : null; }
  }
  function schleife(fn, ms) {
    let laeuft = false, nochmal = false;
    const lauf = async () => {
      if (laeuft) { nochmal = true; return; }
      laeuft = true;
      try { do { nochmal = false; await fn(); male(); } while (nochmal); } catch (e) { console.error(e); } finally { laeuft = false; }
    };
    setInterval(() => { if (!laeuft) lauf(); }, ms);
    return lauf;
  }
  const jetztWin = schleife(windows, 500), jetztJar = schleife(vonJarvis, 1000), jetztRollo = schleife(vomRollo, 1000);

  async function druck(t) {
    const e = t.e;
    let r = null;
    if (t.art === "ton" && (e.druck === "lauter" || e.druck === "leiser")) r = await helfer.frage("lautstaerke", { art: "ausgabe", delta: e.druck === "lauter" ? 5 : -5 });
    else if (t.art === "ton" || t.art === "mikro") r = await helfer.frage("stumm", { art: t.art === "ton" ? "ausgabe" : "eingabe" });
    else if (t.art === "programm" && e.name) { const p = stand.programme[e.name.toLowerCase()]; r = p ? await helfer.frage("app", { name: e.name, stumm: !p.stumm }) : null; }
    else if (t.art === "medien") { r = await helfer.frage("medien", { umschalten: true }); if (r && !r.da) r = null; }
    else if (t.art === "jarvis") r = await jarvis("/local/taste", { act: (JARVIS_TASTEN[e.was] || JARVIS_TASTEN.taetig)[1] });
    else if (t.art === "ha" && e.geraet) r = await jarvis("/local/taste", { ha: e.geraet });
    else if (t.art === "rollo") { r = await shelly(e.adresse, (ROLLO[e.was] || ROLLO.halt)[2]); jetztRollo(); return !!r; }
    (t.art === "jarvis" || t.art === "ha" ? jetztJar : jetztWin)();
    return !!r && !r.fehler;
  }

  ws.addEventListener("open", () => { ws.send(JSON.stringify({ event: register, uuid })); wache(message => ws.readyState === 1 && ws.send(JSON.stringify({ event: "logMessage", payload: { message } }))); });
  ws.addEventListener("close", () => { helfer.ende(); process.exit(0); });
  ws.addEventListener("message", async m => {
    let j; try { j = JSON.parse(m.data); } catch { return; }
    const ctx = j.context, art = String(j.action || "").split(".").pop();
    if (j.event === "willAppear" || j.event === "didReceiveSettings") {
      if (j.event === "didReceiveSettings" && !tasten.has(ctx)) return;
      tasten.set(ctx, { art, e: (j.payload && j.payload.settings) || {}, bild: "" }); male(); jetztWin(); jetztJar(); jetztRollo();
    } else if (j.event === "willDisappear") tasten.delete(ctx);
    else if (j.event === "keyDown" && tasten.has(ctx)) { if (!await druck(tasten.get(ctx))) sende("showAlert", ctx); }
    else if (j.event === "sendToPlugin" && j.payload && j.payload.frage) {   // Einstellungen: Auswahl-Listen
      let liste = null;
      if (j.payload.frage === "programme") { const r = await helfer.frage("liste"); liste = r && r.apps ? [...new Set(r.apps.map(a => a.name))].sort().map(n => ({ id: n, name: n })) : null; }
      if (j.payload.frage === "geraete") for (let i = 0; i < 8 && !(liste && liste.length); i++) {
        if (i) await new Promise(f => setTimeout(f, 1000));
        const r = await jarvis("/local/taste/stand", { auswahl: 1 }); liste = r && r.hud ? r.auswahl : null;
      }
      sende("sendToPropertyInspector", ctx, { liste }, { action: j.action });
    }
  });
}

module.exports = { bild, zeichne, Helfer };
if (require.main === module) {
  const a = process.argv.slice(2), nimm = n => a[a.indexOf(n) + 1];
  const probe = process.env.STATUS_HELFER ? JSON.parse(process.env.STATUS_HELFER) : null;   // nur fuer den Test
  const helfer = probe ? new Helfer(probe[0], probe.slice(1))
    : new Helfer("powershell.exe", ["-NoProfile", "-ExecutionPolicy", "Bypass", "-File", path.join(__dirname, "jarvis-audio.ps1"), "-Serve"]);
  starte({ port: nimm("-port"), uuid: nimm("-pluginUUID"), register: nimm("-registerEvent") }, helfer);
}
