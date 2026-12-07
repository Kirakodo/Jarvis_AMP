// Jarvis: God's Eye View (MIT, github.com/bilawalsidhu/gods-eye-view) als Seite "Weltblick" hinter dem HUD.
// Laeuft unter /weltblick/, damit es neben dem HUD auf demselben Port liegt. Ohne Hot-Reload (kein WebSocket).
// GEV_DIR zeigt auf den Quellcode (jarvis/weltblick/app), siehe install.sh und start.sh.
import path from 'node:path';
import { pathToFileURL } from 'node:url';

const dir = process.env.GEV_DIR;
const { standaloneConfig } = await import(pathToFileURL(path.join(dir, 'server/standalone/vite.config.js')).href);

export default async (env) => {
  const c = await standaloneConfig(env);
  return { ...c, base: '/weltblick/', server: { ...(c.server || {}), hmr: false } };
};
