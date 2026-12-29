import { starten, THREE, zufall } from "jarvis-spiel";
const s = await starten({ titel: "Seeschlacht", text: "Versenke 8 Piratenschiffe.", steuerung: "WASD steuern, Q links und E rechts feuern", physik: false,
  knoepfe: [{ name: "Links", taste: "q" }, { name: "Rechts", taste: "e" }] });
await s.himmel({ uhrzeit: 17, wolken: 0.55, nebel: 0.3 });
await s.kino({ glanz: 0.6, strahlen: 0.4 });
const w = s.wasser({ wellen: 0.9 }), r = zufall(9);
const schiff = (farbe, segel) => { const g = new THREE.Group(), t = (gr, p, f) => { const m = s.kiste({ groesse: gr, pos: p, farbe: f }); g.add(m); };
  t([3, 1.6, 10], [0, 0.4, 0], farbe); t([2.2, 1.2, 2.4], [0, 0.6, -5.6], farbe); t([3.2, 1.4, 2.6], [0, 1.8, 3.8], farbe);
  for (const z of [-2.6, 1.2]) { t([0.25, 8, 0.25], [0, 5, z], 0x4a3222); t([5, 4.2, 0.15], [0, 5.6, z - 0.25], segel); } s.szene.add(g); g.userData = { hp: 3, tempo: 0, lade: 0 }; return g; };
const schwimmen = (g, t) => { const p = g.position, h = (x, z) => w.hoeheAn(p.x + x, p.z + z), c = Math.cos(g.rotation.y), n = Math.sin(g.rotation.y); p.y = h(0, 0) + 0.3;
  g.rotation.x = (h(-n * 4, -c * 4) - h(n * 4, c * 4)) * 0.09; g.rotation.z = (h(c * 2, -n * 2) - h(-c * 2, n * 2)) * 0.12; };
const ich = schiff(0x7a4a26, 0xf2ead8); ich.rotation.order = "YXZ"; ich.userData.hp = 6; s.folgen(ich, { art: "hinten", abstand: 24, hoehe: 10, blick: 3 });
const gegner = []; let versenkt = 0, kugeln = [];
const neu = () => { const g = schiff(0x2c2a2e, 0xa02020), a = r() * 6.28; g.rotation.order = "YXZ"; g.position.set(ich.position.x + Math.cos(a) * 90, 0, ich.position.z + Math.sin(a) * 90); gegner.push(g); };
const feuer = (g, seite, von) => { const q = new THREE.Vector3(seite, 0, 0).applyAxisAngle(new THREE.Vector3(0, 1, 0), g.rotation.y);
  for (const z of [-3, 0, 3]) { const p = new THREE.Vector3(seite * 1.8, 1.2, z).applyAxisAngle(new THREE.Vector3(0, 1, 0), g.rotation.y).add(g.position); const k = s.kugel({ radius: 0.32, pos: p, farbe: 0x111111, metall: 0.8 });
    kugeln.push({ k, v: q.clone().multiplyScalar(38).setY(6.5), von }); s.effekt("staub", p, { groesse: 0.9 }); } s.ton("explosion", { laut: 0.35, tempo: 1.5, pos: g.position }); };
const treffer = (g, p) => { s.effekt("explosion", p, { groesse: 0.7 }); g.userData.hp--; };
neu(); s.ton("meer", { laut: 0.35, dauer: true }); s.musik("spannend");
s.jedesBild((dt, t) => {
  const u = ich.userData; u.tempo += (s.eingabe.y * 12 - u.tempo) * dt * 0.6; u.lade -= dt; ich.rotation.y -= s.eingabe.x * dt * 0.7; ich.position.x -= Math.sin(ich.rotation.y) * u.tempo * dt; ich.position.z -= Math.cos(ich.rotation.y) * u.tempo * dt; schwimmen(ich, t);
  if (u.lade <= 0 && (s.taste("q") || s.taste("e"))) { feuer(ich, s.taste("q") ? -1 : 1, ich); u.lade = 1.2; }
  s.anzeige("Schiff", "▮".repeat(Math.max(0, u.hp))); s.anzeige("Versenkt", `${versenkt}/8`);
  if (gegner.length < Math.min(3, 1 + Math.floor(versenkt / 3)) && versenkt + gegner.length < 8) neu();
  for (const g of [...gegner]) { const d = ich.position.clone().sub(g.position).setY(0), weit = d.length(), ziel = Math.atan2(-d.x, -d.z) + (weit < 40 ? 1.5 : 0), dr = Math.atan2(Math.sin(ziel - g.rotation.y), Math.cos(ziel - g.rotation.y));
    g.rotation.y += Math.sign(dr) * Math.min(Math.abs(dr), dt * 0.5); g.position.x -= Math.sin(g.rotation.y) * 6 * dt; g.position.z -= Math.cos(g.rotation.y) * 6 * dt; schwimmen(g, t); g.userData.lade -= dt;
    if (weit < 48 && t > 6 && g.userData.lade <= 0) { const re = new THREE.Vector3(1, 0, 0).applyAxisAngle(new THREE.Vector3(0, 1, 0), g.rotation.y).dot(d.normalize()); if (Math.abs(re) > 0.8) { feuer(g, Math.sign(re), g); g.userData.lade = 4; } }
    if (g.userData.hp <= 0) { s.effekt("explosion", g.position, { groesse: 2.4 }); s.entfernen(g); gegner.splice(gegner.indexOf(g), 1); versenkt++; s.punkt(250); s.meldung("Versenkt!"); } }
  kugeln = kugeln.filter(b => { b.v.y -= 14 * dt; b.k.position.addScaledVector(b.v, dt); const p = b.k.position; let weg = false;
    for (const g of [ich, ...gegner]) if (g !== b.von && Math.hypot(p.x - g.position.x, p.z - g.position.z) < 4 && p.y < g.position.y + 4) { treffer(g, p); weg = true; break; }
    if (!weg && p.y < w.hoeheAn(p.x, p.z)) { s.effekt("platsch", p); weg = true; } if (weg) s.entfernen(b.k); return !weg; });
  if (versenkt >= 8) { s.punkt(u.hp * 100); s.ende({ gewonnen: true, text: "Das Meer gehört dir!" }); } else if (u.hp <= 0) { s.effekt("explosion", ich.position, { groesse: 3 }); s.ende({ text: "Dein Schiff ist gesunken." }); }
});
s.los();
