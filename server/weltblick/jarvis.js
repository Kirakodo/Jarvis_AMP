// Jarvis-Look: Name, Logo und Ladebild des Weltblicks wie im HUD, Ecken-Anzeige auf Deutsch
const LOGO = '/assets/logo.svg';
const SUB = 'J.A.R.V.I.S · LIVE-DATEN DER WELT';
const inHud = window.top !== window.self;
if (inHud) document.documentElement.classList.add('jarvis-embed');

// Die Ecken-Anzeige (Ort, Region, Quellen) ist fest englisch im Code: nur die Anzeige uebersetzen.
const HUD_WORDS = [
  ['ALL-SOURCE', 'J.A.R.V.I.S'], ['OSINT', 'WELTBLICK'], ['CLEARANCE:', 'FREIGABE:'],
  ['PASSIVE COLLECT', 'PASSIVE ERFASSUNG'], ['BUS:', 'QUELLEN:'],
  ['NORTH AMERICA', 'NORDAMERIKA'], ['CENTRAL AMERICA', 'MITTELAMERIKA'], ['SOUTH AMERICA', 'SÜDAMERIKA'],
  ['SOUTHEAST ASIA', 'SÜDOSTASIEN'], ['CENTRAL ASIA', 'ZENTRALASIEN'], ['EAST ASIA', 'OSTASIEN'],
  ['SOUTH ASIA', 'SÜDASIEN'], ['MIDDLE EAST', 'NAHER OSTEN'], ['EUROPE', 'EUROPA'], ['AFRICA', 'AFRIKA'],
  ['OCEANIA', 'OZEANIEN'], ['ANTARCTIC', 'ANTARKTIS'], ['ARCTIC', 'ARKTIS'],
  ['NORTH PACIFIC', 'NORDPAZIFIK'], ['SOUTH PACIFIC', 'SÜDPAZIFIK'], ['NORTH ATLANTIC', 'NORDATLANTIK'],
  ['SOUTH ATLANTIC', 'SÜDATLANTIK'], ['INDIAN OCEAN', 'INDISCHER OZEAN'], ['GLOBAL', 'WELTWEIT'],
  ['STALE', 'VERALTET'], ['DEGRADED', 'GESTÖRT'], ['PARTIAL', 'TEILWEISE'],
  ['FALLBACK', 'ERSATZ'], ['SUN:', 'SONNE:'], ['ALT:', 'HÖHE:'], ['LAT:', 'BREITE:'], ['LON:', 'LÄNGE:'],
];
const HUD_RE = new RegExp(
  '(^|[^A-Z])(' + HUD_WORDS.map(([e]) => e.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')).join('|') + ')(?![A-Z])', 'g');
const HUD_MAP = new Map(HUD_WORDS);
function germanHud(root) {
  const walk = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
  for (let n = walk.nextNode(); n; n = walk.nextNode()) {
    const v = n.nodeValue;
    if (!v || !/[A-Z]{3}/.test(v)) continue;
    const d = v.replace(HUD_RE, (_, pre, w) => pre + HUD_MAP.get(w));
    if (d !== v) n.nodeValue = d;
  }
}

function brand() {
  const wm = document.getElementById('title-wordmark');
  if (wm && !wm.textContent.includes('BLICK')) wm.innerHTML = 'WELT<span class="title-accent">BLICK</span>';
  const sub = document.querySelector('#title-bar .subtitle');
  if (sub && sub.textContent !== SUB) sub.textContent = SUB;
  for (const img of document.querySelectorAll('.brand-logo img, .loader-logo img, img[src$="/logo.svg"]')) {
    if (!img.src.endsWith(LOGO)) img.src = LOGO;
  }
  for (const l of document.querySelectorAll('link[rel~="icon"], link[rel="apple-touch-icon"]')) {
    if (!l.href.endsWith('/assets/favicon.svg')) l.href = '/assets/favicon.svg';
  }
  for (const c of document.querySelectorAll('#intel-hud .hud-corner')) germanHud(c);
}

let queued = false;
function soon() {
  if (queued) return;
  queued = true;
  requestAnimationFrame(() => { queued = false; brand(); });
}
brand();
new MutationObserver(soon).observe(document.documentElement, { childList: true, subtree: true, characterData: true });
