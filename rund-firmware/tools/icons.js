// Backt die Symbole fürs runde Display: Jarvis-Symbole aus index.html und Wetter-Symbole, weiß auf durchsichtig.
// Aufruf: node rund-firmware/tools/icons.js  ->  server/hud/assets/rund/icons.png (ein Streifen, 128 px je Symbol, Reihenfolge = ICONS in jarvis_rund.py)
const fs = require("fs"), path = require("path");
const { chromium } = require("playwright");
const WURZEL = path.resolve(__dirname, "../..");
const html = fs.readFileSync(path.join(WURZEL, "server/hud/index.html"), "utf8");
const HUD = ["mic", "mute", "speaker", "sun", "bell", "cal", "home", "chat", "cloud", "bulb", "plug", "power", "clock", "gear",
  "cam", "play", "pause", "next", "prev", "stop", "timer", "apps", "globe", "brush", "note", "refresh", "plus", "news", "mail"];
const W = 'fill="none" stroke="#fff" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"';
const WOLKE = '<path d="M7 18.5h9.5a4 4 0 0 0 .6-7.95A5.6 5.6 0 0 0 6.4 11.2 3.7 3.7 0 0 0 7 18.5z"/>';
const HOCH = '<path d="M7 14.5h9.5a4 4 0 0 0 .6-7.95A5.6 5.6 0 0 0 6.4 7.2 3.7 3.7 0 0 0 7 14.5z"/>';
const EIGEN = {
  mond: '<path d="M19.5 14.2A8 8 0 1 1 9.8 4.5a6.4 6.4 0 0 0 9.7 9.7z"/>',
  w_sonne: '<circle cx="12" cy="12" r="4.4"/><path d="M12 2.5v2.4M12 19.1v2.4M2.5 12h2.4M19.1 12h2.4M5.3 5.3 7 7M17 17l1.7 1.7M18.7 5.3 17 7M7 17l-1.7 1.7"/>',
  w_heiter: '<path d="M9 3v1.6M3.6 5.6l1.1 1.1M14.4 5.6l-1.1 1.1M2.4 10.6H4M5.7 10.4a3.6 3.6 0 0 1 6.6-2"/><path d="M8.6 19.5h8a3.5 3.5 0 0 0 .5-6.96 4.9 4.9 0 0 0-9.3.6 3.2 3.2 0 0 0 .8 6.36z"/>',
  w_wolke: WOLKE,
  w_nebel: '<path d="M7 11.5h9.6a3.6 3.6 0 0 0 .4-7.1A5.2 5.2 0 0 0 7.2 5.2 3.2 3.2 0 0 0 7 11.5zM4 15h16M6.5 18.2h11M9 21.3h6"/>',
  w_regen: HOCH + '<path d="m8.5 17.4-1 3M12.4 17.4l-1 3M16.3 17.4l-1 3"/>',
  w_schnee: HOCH + '<path d="M8 18.2h.01M12 17.6h.01M16 18.2h.01M10 21h.01M14 21h.01" stroke-width="2.2"/>',
  w_gewitter: HOCH + '<path d="m12.6 13-2.6 4h3.6L11.2 21"/>',
  w_wind: '<path d="M3 9h10.5a2.7 2.7 0 1 0-2.6-3.4M3 13h15a2.7 2.7 0 1 1-2.6 3.4M3 17h8.4a2.2 2.2 0 1 1-2.1 2.8"/>',
  // Seiten zum Öffnen
  stoppuhr: '<circle cx="12" cy="13.5" r="7.5"/><path d="M12 13.5V9M9.6 2.8h4.8M12 2.8V6M17.6 7.9l1.5-1.5"/>',
  wecker: '<circle cx="12" cy="13" r="7"/><path d="M12 9.2V13l2.6 1.8M4.2 6.6 7 4.2M19.8 6.6 17 4.2M7.2 18.4l-1.7 2M16.8 18.4l1.7 2"/>',
  musik: '<circle cx="7" cy="17.6" r="2.7"/><circle cx="17" cy="15.6" r="2.7"/><path d="M9.7 17.6V6.2l10-2v11.4M9.7 9.6l10-2"/>',
  szene: '<path d="M12 3.2l1.9 5.1 5.1 1.9-5.1 1.9L12 17.2l-1.9-5.1L5 10.2l5.1-1.9zM18.6 16.2l.8 2 2 .8-2 .8-.8 2-.8-2-2-.8 2-.8z"/>',
  korb: '<path d="M2.8 4.2h2.6l2.2 11h10.2l2.4-8.2H6"/><circle cx="9.2" cy="19.4" r="1.5"/><circle cx="16.4" cy="19.4" r="1.5"/>',
  haken: '<path d="M4.5 12.6l5 5L19.5 7"/>',
  aufgabe: '<rect x="4" y="4" width="16" height="16" rx="3.4"/><path d="M8 12.3l2.8 2.8L16.2 9.4"/>',
  wuerfel: '<rect x="4" y="4" width="16" height="16" rx="3.6"/><path d="M8.6 8.6h.01M15.4 8.6h.01M12 12h.01M8.6 15.4h.01M15.4 15.4h.01" stroke-width="2.6"/>',
  server: '<rect x="3.6" y="4.4" width="16.8" height="6.4" rx="1.8"/><rect x="3.6" y="13.2" width="16.8" height="6.4" rx="1.8"/><path d="M7.2 7.6h.01M7.2 16.4h.01M11 7.6h5.6M11 16.4h5.6"/>',
  minus: '<path d="M5 12h14"/>',
  zurueck: '<path d="M14.6 5.4 8 12l6.6 6.6"/>',
  vor: '<path d="M9.4 5.4 16 12l-6.6 6.6"/>',
  sonnenlauf: '<path d="M2.8 18.4h18.4M6.6 18.4a5.4 5.4 0 0 1 10.8 0M12 4v4.4M9.8 6.2 12 4l2.2 2.2M4 11.6l1.6 1.4M20 11.6 18.4 13"/>',
  lampe: '<path d="M8.4 3.4h7.2l3.2 8.6H5.200zM12 12v8M8.2 20.600h7.6"/>',
  fokus: '<circle cx="12" cy="12" r="8.4"/><circle cx="12" cy="12" r="4.600"/><path d="M12 12h.01" stroke-width="2.6"/>',
  chip: '<rect x="6.4" y="6.4" width="11.2" height="11.2" rx="2"/><path d="M9.6 3.4v3M14.400 3.4v3M9.6 17.600v3M14.400 17.600v3M3.4 9.6h3M3.4 14.400h3M17.600 9.6h3M17.600 14.400h3"/>',
  zaehler: '<path d="M6 5v14M10 5v14M14 5v14M18 5v14M3.4 16.400 20.600 7.600"/>',
  muell: '<path d="M4.6 6.800h14.800M9.400 6.600V4.200h5.200v2.400M6.600 6.800l.8 13h9.200l.8-13M10.200 10.400v6M13.800 10.400v6"/>',
  offen: '<rect x="4" y="4" width="16" height="16" rx="3.4"/>',
  akku: '<rect x="2.800" y="7.400" width="16" height="9.200" rx="2"/><path d="M21.200 10.600v2.800"/>',
};
(async () => {
  const s = [];
  for (const n of HUD) {
    const m = html.match(new RegExp(`<symbol id="i-${n}"([^>]*)>([\\s\\S]*?)</symbol>`));
    if (!m) throw new Error("Symbol fehlt: i-" + n);
    s.push(`<svg viewBox="${(m[1].match(/viewBox="([^"]+)"/) || [0, "0 0 24 24"])[1]}" ${W}>${m[2].replace(/currentColor/g, "#fff")}</svg>`);
  }
  for (const n of Object.keys(EIGEN)) s.push(`<svg viewBox="0 0 24 24" ${W}>${EIGEN[n]}</svg>`);
  const b = await chromium.launch();
  const p = await b.newPage({ viewport: { width: 128 * s.length, height: 128 }, deviceScaleFactor: 1 });
  await p.setContent(`<style>*{margin:0}body{background:transparent;display:flex;color:#fff}svg{width:128px;height:128px;flex:none}</style>${s.join("")}`);
  await p.screenshot({ path: path.join(WURZEL, "server/hud/assets/rund/icons.png"), omitBackground: true });
  await b.close();
  console.log([...HUD, ...Object.keys(EIGEN)].join(" "));
})();
