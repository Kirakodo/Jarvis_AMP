// Store-Programme wie Claude liegen in einem Ordner mit Versionsnummer. Nach jedem Update zeigt die Verknuepfung
// "Profil gehoert zu Programm" ins Leere. Hier wird sie nachgezogen: gleiches Paket, gleiche Datei, neue Version.
// Weg: die KI-Schnittstelle des Stream-Deck-Programms auf diesem PC (MCP, ab Stream Deck 8). Ist sie aus, passiert nichts.
"use strict";
const net = require("node:net"), fs = require("node:fs"), { StringDecoder } = require("node:string_decoder");

const PIPES = "\\\\.\\pipe\\", NAME = /^elgato-mcp-streamdeck-S-[\d-]+$/;   // am Ende steht die Kennung des Windows-Benutzers
/** Adresse der Schnittstelle, sonst eine klare Meldung. */
function adresse() {
  if (process.env.STREAMDECK_PIPE) return process.env.STREAMDECK_PIPE;   // nur fuer den Test
  const n = fs.readdirSync(PIPES).find(x => NAME.test(x));
  if (!n) throw new Error("KI-Schnittstelle im Stream-Deck-Programm ist aus");
  return PIPES + n;
}
const PAKET = /^(.*\\WindowsApps\\)([^\\_]+)_([\d.]+)_([^\\]*)_([^\\_]+)\\(.+)$/i;   // Name_Version_Architektur_(Sprache)_Herausgeber
const teile = p => { const m = PAKET.exec(p || ""); return m && { basis: m[1], id: `${m[2]}_${m[4]}_${m[5]}`.toLowerCase(), version: m[3], datei: m[6], ordner: p.slice(0, -m[6].length) }; };
const neuer = (a, b) => { const x = a.split("."), y = b.split("."); for (let i = 0; i < 4; i++) { const d = (+x[i] || 0) - (+y[i] || 0); if (d) return d; } return 0; };

/** Neuer Pfad fuer eine Verknuepfung oder null (stimmt noch, kein Store-Programm, nicht installiert). */
function neuerPfad(alt, programme) {
  const a = teile(alt);
  if (!a) return null;
  // Eintraege mit einem Pfad als Kennung kommen nicht aus dem Store und koennen veraltet sein.
  const da = programme.filter(p => p && String(p.bundle_id).includes("!")).map(p => teile(p.app_path)).filter(p => p && p.id === a.id);
  if (!da.length || da.some(p => p.version === a.version)) return null;
  const n = da.reduce((x, y) => neuer(y.version, x.version) > 0 ? y : x);
  if (!da.some(p => p.version === n.version && p.datei.toLowerCase() === a.datei.toLowerCase())) return null;
  return n.ordner + a.datei;   // Schreibweise der Datei behalten: das Stream Deck vergleicht genau
}

/** Kurze Verbindung: ruft Werkzeuge des Stream-Deck-Programms auf. Eine Zeile je Nachricht (JSON-RPC). */
function verbinde() {
  return new Promise((gut, schlecht) => {
    const s = net.createConnection(adresse()), offen = new Map(), dec = new StringDecoder("utf8");
    let rest = "", nr = 0;
    const weg = e => { for (const o of offen.values()) { clearTimeout(o.uhr); o.schlecht(e); } offen.clear(); schlecht(e); };
    s.setTimeout(35000, () => s.destroy(new Error("keine Antwort")));
    s.on("error", weg); s.on("close", () => weg(new Error("getrennt")));
    s.on("data", d => {
      rest += dec.write(d); let i;
      while ((i = rest.indexOf("\n")) >= 0) {
        const z = rest.slice(0, i); rest = rest.slice(i + 1);
        let j; try { j = JSON.parse(z); } catch { continue; }
        const o = j && !j.method && offen.get(j.id);
        if (!o) continue;
        clearTimeout(o.uhr); offen.delete(j.id);
        j.error ? o.schlecht(new Error(j.error.message || "Fehler")) : o.gut(j.result || {});
      }
    });
    const schreib = j => s.write(JSON.stringify({ jsonrpc: "2.0", ...j }) + "\n");
    const frage = (method, params) => new Promise((g, b) => {
      const id = ++nr;
      offen.set(id, { gut: g, schlecht: b, uhr: setTimeout(() => { offen.delete(id); b(new Error("keine Antwort: " + (params.name || method))); }, 30000) });
      schreib({ id, method, params });
    });
    const ruf = async (name, args) => {
      const r = await frage("tools/call", { name, arguments: args }), text = r.content && r.content[0] && r.content[0].text || "";
      if (r.isError) throw new Error(`${name}: ${text.slice(0, 200)}`);
      return r.structuredContent || JSON.parse(text);
    };
    s.on("connect", () => frage("initialize", { protocolVersion: "2025-11-25", capabilities: {}, clientInfo: { name: "devsven-status", version: "1" } })
      .then(() => { schreib({ method: "notifications/initialized" }); gut({ ruf, zu: () => s.destroy() }); }).catch(e => { s.destroy(); schlecht(e); }));
  });
}

/** Einmal nachsehen und nachziehen. Die Programmliste (gross) nur, wenn eine Datei fehlt, und jedes 6. Mal: der alte Ordner bleibt manchmal noch liegen. */
async function ziehNach(merker, melde) {
  const v = await verbinde();
  try {
    merker.gen ||= (await v.ruf("generation_start", { task_description: "Keep profile to application links valid after an application update. List profiles, update a link only if its application moved." })).generation_id;
    const g = { generation_id: merker.gen }, pruefen = [], alle = merker.lauf++ % 6 === 0;
    for (const d of (await v.ruf("device_list", g)).devices || [])
      for (const p of (await v.ruf("profile_list", { ...g, device_id: d.id })).profiles || [])
        if (teile(p.app_path) && (alle || !fs.existsSync(p.app_path))) pruefen.push(p);
    if (!pruefen.length) return 0;
    const programme = (await v.ruf("application_list", g)).applications || [];
    let n = 0;
    for (const p of pruefen) {
      const neu = neuerPfad(p.app_path, programme);
      if (!neu) continue;
      await v.ruf("profile_set_app", { ...g, profile_id: p.id, app_path: neu });
      melde(`Profil "${p.name}" neu verknuepft: Version ${teile(p.app_path).version} -> ${teile(neu).version}`); n++;
    }
    return n;
  } catch (e) { merker.gen = null; throw e; } finally { v.zu(); }
}

/** Kurz nach dem Start und dann alle 5 Minuten. */
function wache(melde) {
  const merker = { gen: null, lauf: 0 }; let laeuft = false, zuletzt = "";
  const lauf = async () => {
    if (laeuft) return;
    laeuft = true;
    try { await ziehNach(merker, melde); zuletzt = ""; }
    catch (e) { if (e.message !== zuletzt) melde("Verknuepfungen nicht geprueft: " + (zuletzt = e.message)); }
    finally { laeuft = false; }
  };
  setTimeout(lauf, +process.env.STREAMDECK_WARTEN || 15000); setInterval(lauf, 300000);
}

module.exports = { neuerPfad, wache };
