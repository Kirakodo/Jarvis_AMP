// Jarvis: God's Eye View (MIT, github.com/bilawalsidhu/gods-eye-view) als Seite "Weltblick" hinter dem HUD.
// Laeuft unter /weltblick/, damit es neben dem HUD auf demselben Port liegt. Ohne Hot-Reload (kein WebSocket).
// Dazu: Jarvis-Look (jarvis.css, jarvis.js), deutsche Texte (de-extra.json) und ein Fix fuer das Laden der Sprache.
// GEV_DIR zeigt auf den Quellcode (jarvis/weltblick/app), siehe install.sh und start.sh.
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

const dir = process.env.GEV_DIR;
const here = path.dirname(fileURLToPath(import.meta.url));
const read = (f) => fs.readFileSync(path.join(here, f), 'utf8');
const { standaloneConfig } = await import(pathToFileURL(path.join(dir, 'server/standalone/vite.config.js')).href);

// Jarvis-Logo statt des fremden Augen-Logos (ohne die Augen-Animation)
const jarvisLogo = (code) => code
  .replace(/ data-logo-gaze data-logo-src="\/logo\.svg"/g, '')
  .replace(/<img src="\/logo\.svg"/g, '<img src="/assets/logo.svg"');

function jarvisPlugin() {
  return {
    name: 'jarvis-weltblick',
    enforce: 'pre',
    transform(code, id) {
      const file = id.split('?')[0].replace(/\\/g, '/');
      // Im Entwicklungsserver liefert Vite JSON als JS-Modul; mit "with { type: 'json' }" lehnt der Browser das ab
      // und die Seite bleibt englisch. Ohne das Attribut laedt die Sprache.
      if (file.includes('/src/') && /\.(js|mjs|vue)$/.test(file) && code.includes("type: 'json'")) {
        return code.replace(/,\s*\{\s*with:\s*\{\s*type:\s*'json'\s*\}\s*\}/g, '');
      }
      // Name: "Weltblick" statt der fremden Marke (Lizenz erlaubt den Code, nicht den Namen)
      if (file.includes('/src/') && file.endsWith('.vue') && (code.includes("GOD'S EYE") || code.includes('data-logo-gaze'))) {
        return jarvisLogo(code)
          .replace(/GOD'S EYE <span class="title-accent">VIEW<\/span>/g, 'WELT<span class="title-accent">BLICK</span>')
          .replace(/GOD'S EYE <b>VIEW<\/b>/g, 'WELT<b>BLICK</b>');
      }
      if (file.endsWith('/src/i18n/locales/de.json')) {
        const de = JSON.parse(code);
        const extra = JSON.parse(read('de-extra.json'));
        for (const [k, v] of Object.entries(extra)) if (!k.startsWith('//')) de[k] = v;
        // Fremde Marke auch in den Texten durch "Weltblick" ersetzen
        for (const [k, v] of Object.entries(de)) {
          if (typeof v === 'string') de[k] = v.replace(/God[’']s Eye View|God[’']s Eye|\bGEV\b/g, 'Weltblick');
        }
        return JSON.stringify(de);
      }
      return null;
    },
    transformIndexHtml(html) {
      return jarvisLogo(html)
        .replace(/<title>[^<]*<\/title>/, '<title>Jarvis · Weltblick</title>')
        .replace(/GOD'S EYE <span class="title-accent">VIEW<\/span>/g, 'WELT<span class="title-accent">BLICK</span>')
        .replace(/content="God's Eye"/g, 'content="Weltblick"')
        .replace(/<html lang="en"/, '<html lang="de"')
        .replace('<head>', '<head>\n<script src="/weltblick/__jarvis/jarvis-early.js"></script>')
        .replace('</head>', '<link rel="stylesheet" href="/weltblick/__jarvis/jarvis.css" />\n<script type="module" src="/weltblick/__jarvis/jarvis.js"></script>\n</head>');
    },
    // Eigene Dateien als echte Dateien ausliefern: die Seite erlaubt keine eingebetteten Skripte (CSP).
    configureServer(server) {
      server.middlewares.use((req, res, next) => {
        const m = /^\/weltblick\/__jarvis\/(jarvis-early\.js|jarvis\.js|jarvis\.css)(\?|$)/.exec(req.url || '');
        if (!m) return next();
        res.setHeader('Content-Type', m[1].endsWith('.css') ? 'text/css; charset=utf-8' : 'text/javascript; charset=utf-8');
        res.setHeader('Cache-Control', 'no-cache');
        res.end(read(m[1]));
      });
    },
  };
}

// Das HUD zeigt den Weltblick in einem Fenster (iframe) auf derselben Adresse: Einbetten nur dort erlauben.
function frameable(headers = {}) {
  const h = { ...headers };
  delete h['X-Frame-Options'];
  if (h['Content-Security-Policy']) {
    h['Content-Security-Policy'] = h['Content-Security-Policy'].replace("frame-ancestors 'none'", "frame-ancestors 'self'");
  }
  return h;
}

export default async (env) => {
  const c = await standaloneConfig(env);
  return {
    ...c,
    base: '/weltblick/',
    plugins: [jarvisPlugin(), ...(c.plugins || [])],
    server: { ...(c.server || {}), hmr: false, headers: frameable((c.server || {}).headers) },
  };
};
