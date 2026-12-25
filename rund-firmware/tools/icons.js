// Backt die Symbole fürs runde Display: Jarvis-Symbole aus index.html und Wetter-Symbole, weiß auf durchsichtig.
// Aufruf: node rund-firmware/tools/icons.js  ->  server/hud/assets/rund/icons.png (ein Streifen, 128 px je Symbol, Reihenfolge = ICONS in jarvis_rund.py)
const fs = require("fs"), path = require("path");
const { chromium } = require("playwright");
const WURZEL = path.resolve(__dirname, "../..");
const html = fs.readFileSync(path.join(WURZEL, "server/hud/index.html"), "utf8");
const HUD = ["mic", "mute", "speaker", "sun", "bell", "cal", "home", "chat", "cloud", "bulb", "plug", "power", "clock", "gear"];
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
