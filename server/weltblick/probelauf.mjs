// Probelauf vor dem Austausch: Startet der neue Weltblick mit den Jarvis-Anpassungen und kann Jarvis mit ihm reden?
// Aufruf: node probelauf.mjs <Quellordner>   Ausgabe: "ok" oder ein Satz mit dem Grund (Rueckgabe 1). Laeuft nur auf 127.0.0.1.
import { spawn } from 'node:child_process';
import net from 'node:net';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const dir = path.resolve(process.argv[2]);
const here = path.dirname(fileURLToPath(import.meta.url));
const port = await new Promise((ok) => { const s = net.createServer().listen(0, '127.0.0.1', () => { const p = s.address().port; s.close(() => ok(p)); }); });
const url = `http://127.0.0.1:${port}`;
let log = '';
const kind = spawn(process.execPath, ['node_modules/vite/bin/vite.js', '--config', path.join(here, 'vite.config.mjs')],
  { cwd: dir, env: { ...process.env, HOST: '127.0.0.1', PORT: String(port), GEV_DIR: dir }, stdio: ['ignore', 'pipe', 'pipe'] });
for (const s of [kind.stdout, kind.stderr]) s.on('data', (d) => { log = (log + d).slice(-4000); });
const ende = (text, code) => { console.log(text.replace(/\s+/g, ' ').slice(0, 240)); kind.kill('SIGKILL'); process.exit(code); };
const hole = async (p, o) => { const r = await fetch(url + p, { signal: AbortSignal.timeout(30000), ...o }); return [r.status, await r.text()]; };

async function mcp(method, params = {}) {
  const [, t] = await hole('/mcp', { method: 'POST', headers: { 'Content-Type': 'application/json', Accept: 'application/json, text/event-stream' },
    body: JSON.stringify({ jsonrpc: '2.0', id: 1, method, params }) });
  return JSON.parse(t.trimStart().startsWith('{') ? t : (t.split('\n').find((z) => z.startsWith('data:')) || 'data:{}').slice(5)).result || {};
}

const bis = Date.now() + 90000;
let seite = null;
while (!seite) {
  if (kind.exitCode !== null) ende(`Weltblick startet nicht: ${log.trim().split('\n').filter((z) => /error:/i.test(z)).join(' ') || log.trim().slice(-200)}`, 1);
  if (Date.now() > bis) ende('Weltblick antwortet nach 90 Sekunden nicht.', 1);
  await new Promise((r) => setTimeout(r, 500));
  seite = await hole('/weltblick/').catch(() => null);
}
try {
  if (seite[0] !== 200 || !seite[1].includes('/weltblick/__jarvis/jarvis.js')) ende('Das Jarvis-Design passt nicht mehr zur Seite.', 1);
  const start = [...seite[1].matchAll(/<script[^>]+src="([^"]+)"/g)].map((m) => m[1]).filter((s) => s.startsWith('/'));
  for (const s of start) { const [c] = await hole(s); if (c !== 200) ende(`Ein Teil der Seite fehlt (${s}).`, 1); }
  const [c, de] = await hole('/weltblick/src/i18n/locales/de.json');
  if (c !== 200 || Object.keys(JSON.parse(de)).length < 1000) ende('Die deutschen Texte fehlen.', 1);
  const w = (await mcp('tools/list')).tools || [];
  const zeig = w.find((x) => x.name === 'show_in_gods_eye_view');
  const p = zeig && zeig.inputSchema && zeig.inputSchema.properties;
  if (!p || !p.layers || !p.area || !p.camera) ende('Jarvis kann die Karte nicht mehr steuern (Werkzeug für die Ansicht fehlt oder ist anders).', 1);
  const a = await mcp('tools/call', { name: 'show_in_gods_eye_view', arguments: { layers: ['flights'], camera: { lat: 51, lon: 10, altitude_m: 2000000 } } });
  if (a.isError || !String((a.structuredContent || {}).url || '').includes('#')) ende('Jarvis kann keine Ansicht mehr öffnen.', 1);
} catch (e) { ende(`Prüfung abgebrochen: ${e.message}`, 1); }
ende('ok', 0);
