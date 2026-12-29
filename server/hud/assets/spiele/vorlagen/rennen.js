import { starten, THREE, zufall } from "jarvis-spiel";
const s = await starten({ titel: "Nachtrennen", text: "Fahre 3 Runden durch alle Tore, so schnell du kannst.", steuerung: "WASD fahren, Leertaste bremsen, R zurück auf die Strecke",
  knoepfe: [{ name: "Bremse", taste: "Leer" }, { name: "Zurück", taste: "r" }] });
await s.himmel({ uhrzeit: 20.4, wolken: 0.2, nebel: 0.3 });
await s.kino({ glanz: 1 });
s.boden({ groesse: 600, farbe: 0x2a3138 });
const N = 16, punkt = i => { const w = i / N * Math.PI * 2, d = 90 + 26 * Math.sin(w * 3); return new THREE.Vector3(Math.sin(w) * d, 0, -Math.cos(w) * d + 90); };
const kurve = new THREE.CatmullRomCurve3(Array.from({ length: N }, (_, i) => punkt(i)), true);
const TEILE = 220, pos = [], idx = [];
for (let i = 0; i <= TEILE; i++) { const p = kurve.getPointAt(i / TEILE % 1), t = kurve.getTangentAt(i / TEILE % 1), n = new THREE.Vector3(-t.z, 0, t.x);
  for (const k of [-7, 7]) pos.push(p.x + n.x * k, 0.02, p.z + n.z * k); if (i < TEILE) idx.push(i * 2, i * 2 + 1, i * 2 + 2, i * 2 + 1, i * 2 + 3, i * 2 + 2);
  if (i % 5 === 0) for (const k of [-8, 8]) s.kiste({ groesse: [0.4, 1, 0.4], pos: [p.x + n.x * k, 0.5, p.z + n.z * k], leuchten: k < 0 ? 0xff3cac : 0x39c5f0, leuchtkraft: 3, physik: "fest" }); }
const geo = new THREE.BufferGeometry(); geo.setAttribute("position", new THREE.Float32BufferAttribute(pos, 3)); geo.setIndex(idx); geo.computeVertexNormals();
const bahn = new THREE.Mesh(geo, new THREE.MeshStandardMaterial({ color: 0x14181d, roughness: 0.6, side: THREE.DoubleSide })); bahn.receiveShadow = true; s.szene.add(bahn);
const richtung = u => { const t = kurve.getTangentAt(u); return Math.atan2(-t.x, -t.z); }, start = kurve.getPointAt(0);
const a = s.auto({ pos: [start.x, 1, start.z], kraft: 34, farbe: 0xffb020 }); a.setzen([start.x, 1, start.z], richtung(0));
s.folgen(a, { art: "hinten", abstand: 9, hoehe: 3.6 });
let tor = 1, runde = 1; const TORE = 12;
const ring = new THREE.Mesh(new THREE.TorusGeometry(6, 0.35, 10, 40), new THREE.MeshStandardMaterial({ color: 0xffd23c, emissive: 0xffd23c, emissiveIntensity: 2.5 })); s.szene.add(ring);
const setzen = () => { const u = tor / TORE % 1, p = kurve.getPointAt(u); ring.position.set(p.x, 2, p.z); ring.rotation.y = richtung(u); }; setzen();
const motor = s.ton("motor", { laut: 0.25, dauer: true }); s.musik("spannend");
s.jedesBild((dt, t) => {
  motor.tempo(0.6 + a.kmh / 90); s.anzeige("Tempo", a.kmh + " km/h"); s.anzeige("Runde", `${runde}/3`); s.anzeige("Zeit", t.toFixed(1)); s.anzeige("Tor", `${tor}/${TORE}`);
  if (s.gedrueckt("r") || a.pos.y < -5) { const u = ((tor - 1 + TORE) % TORE) / TORE, p = kurve.getPointAt(u); a.setzen([p.x, 1, p.z], richtung(u)); }
  if (Math.hypot(a.pos.x - ring.position.x, a.pos.z - ring.position.z) < 6.5) { s.effekt("sammeln", ring.position, { groesse: 2 }); s.punkt(50); if (++tor > TORE) { tor = 1; runde++; s.meldung(runde <= 3 ? `Runde ${runde}` : "Ziel!"); } setzen(); }
  if (runde > 3) { motor.aus(); s.punkt(Math.max(0, Math.round(3000 - t * 10))); s.effekt("konfetti", a.pos, { groesse: 2 }); s.ende({ gewonnen: true, text: `Zeit: ${t.toFixed(1)} Sekunden` }); }
  else if (t > 420) { motor.aus(); s.ende({ text: "Zu langsam, versuch es nochmal." }); }
});
s.los();
