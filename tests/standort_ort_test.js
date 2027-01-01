/* Standort im HUD: nur Gemessenes zählt, sonst Nuthetal (der Standard-Ort). Nimmt die echten Funktionen aus index.html.
   Aufruf: node tests/standort_ort_test.js */
const fs = require("fs"), path = require("path"), assert = require("assert");
const h = fs.readFileSync(path.join(__dirname, "../server/hud/index.html"), "utf8");
const von = h.indexOf("async function permState("), bis = h.indexOf("async function reverseName(", von);
assert(von > 0 && bis > von, "Abschnitt Standort gefunden");
function welt({ acc = 30, recht = "granted", settings = {}, pos = null, app = false } = {}) {
  const ls = pos ? { "jarvis.pos": JSON.stringify(pos) } : {}; let gefragt = 0;
  const w = new Function("navigator", "localStorage", "GSIM", "settings", "window", "fetch",
    h.slice(von, bis) + "; return { getPosition, heimStadt, gemessenerOrt, geocodeCity };")(
    { permissions: { query: async () => ({ state: recht }) }, geolocation: { getCurrentPosition: ok => { gefragt++; ok({ coords: { latitude: 53.5, longitude: 10, accuracy: acc } }); } } },
    { getItem: k => ls[k] ?? null, setItem: (k, v) => { ls[k] = v; } }, { cur: () => null }, settings, app ? { JarvisApp: {} } : {}, async () => { throw new Error("kein Netz"); });
  return { ...w, gefragt: () => gefragt };
}
const ort = w => w.getPosition().then(p => p.latitude, () => "heim");
(async () => {
  assert.equal(await ort(welt()), 53.5, "gemessen: zählt");
  assert.equal(await ort(welt({ acc: 25000 })), "heim", "aus der Internet-Adresse geschätzt: zählt nicht");
  assert.equal(await ort(welt({ recht: "prompt", pos: { latitude: 52.5, longitude: 13.4, t: Date.now() } })), "heim", "früher gemerkt, ohne Genauigkeit: zählt nicht");
  assert.equal(await ort(welt({ recht: "prompt", pos: { latitude: 52.5, longitude: 13.4, acc: 20, t: Date.now() - 864e5 } })), "heim", "von gestern: zählt nicht");
  const alt = welt({ recht: "prompt", pos: { latitude: 52.5, longitude: 13.4, acc: 20, t: Date.now() - 6e5 } });
  assert.equal(await ort(alt), 52.5, "eben gemessen: gilt ohne neue Nachfrage"); assert.equal(alt.gefragt(), 0);
  assert.equal(await ort(welt({ recht: "prompt", app: true, pos: { latitude: 52.5, longitude: 13.4, acc: 20, t: Date.now() - 6e5 } })), 53.5, "App: immer frisch orten");
  assert.equal(welt({ settings: { city: "Berlin" } }).heimStadt(), "Nuthetal", "altes voreingestelltes Berlin");
  assert.equal(welt({ settings: { city: "Berlin", cityOk: true } }).heimStadt(), "Berlin", "selbst eingetragen");
  assert.equal(welt({ settings: { city: "Hamburg" } }).heimStadt(), "Hamburg");
  const g = await welt().geocodeCity("Nuthetal"), py = fs.readFileSync(path.join(__dirname, "../server/hud/hud_server.py"), "utf8");
  assert(py.includes(`HEIM = {"lat": ${g.latitude}, "lon": ${g.longitude}, "label": "${g.label}"}`), "HUD und Server: derselbe Standard-Ort");
  console.log("OK   Standort im HUD");
})().catch(e => { console.error("FEHL " + e.message); process.exit(1); });
