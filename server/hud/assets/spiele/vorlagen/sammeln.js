import { starten, THREE, zufall } from "jarvis-spiel";
const s = await starten({ titel: "Kristalljagd", text: "Sammle 12 Kristalle, bevor die Zeit abläuft. Die roten Wächter jagen dich.", steuerung: "WASD laufen, Leertaste springen, Maus umsehen",
  knoepfe: [{ name: "Sprung", taste: "Leer" }] });
await s.himmel({ uhrzeit: 17.5, wolken: 0.45, nebel: 0.3 });
await s.kino({ glanz: 0.6, strahlen: 0.4 });
const g = s.gelaende({ groesse: 260, hoehe: 22, saat: 11, flachBei: 18 });
const f = s.figur({ pos: [0, 3, 0], tempo: 8, sprung: 8 });
s.folgen(f, { art: "frei", abstand: 10 });
const r = zufall(4), frei = () => { const w = r() * 6.28, d = 14 + r() * 60; return [Math.cos(w) * d, Math.sin(w) * d]; };
for (let i = 0; i < 60; i++) { const [x, z] = frei(), y = g.hoeheAn(x, z), h = 3 + r() * 3;
  s.zylinder({ radius: 0.25, hoehe: h, pos: [x, y + h / 2 - 0.3, z], farbe: 0x5a4030, physik: "fest" });
  const k = new THREE.Mesh(new THREE.ConeGeometry(1.7, h, 9), new THREE.MeshStandardMaterial({ color: 0x2f6b3a, roughness: 0.9 })); k.position.set(x, y + h * 1.2, z); k.castShadow = true; s.szene.add(k); }
let kristalle = [];
for (let i = 0; i < 12; i++) { const [x, z] = frei(), m = new THREE.Mesh(new THREE.OctahedronGeometry(0.7), new THREE.MeshStandardMaterial({ color: 0x39c5f0, emissive: 0x39c5f0, emissiveIntensity: 1.6 }));
  m.position.set(x, g.hoeheAn(x, z) + 1.3, z); s.szene.add(m); kristalle.push(m); }
const waechter = [0, 1, 2].map(i => { const [x, z] = frei(); return s.kugel({ radius: 0.8, pos: [x, g.hoeheAn(x, z) + 1, z], farbe: 0xd8342c, leuchten: 0xff2010, leuchtkraft: 1.2 }); });
let zeit = 120, leben = 3, schutz = 3;
s.anzeige("Leben", leben); s.musik("spannend");
s.jedesBild((dt, t) => {
  zeit -= dt; schutz -= dt; s.anzeige("Zeit", Math.ceil(zeit)); s.anzeige("Kristalle", `${12 - kristalle.length}/12`);
  kristalle = kristalle.filter(k => { k.rotation.y += dt * 2; if (!s.bei(k, f, 1.9)) return true; s.effekt("sammeln", k.position); s.entfernen(k); s.punkt(100); return false; });
  for (const w of waechter) { const d = f.pos.clone().sub(w.position).setY(0); if (t > 3 && d.length() < 45) w.position.addScaledVector(d.normalize(), dt * (3 + t / 40)); w.position.y = g.hoeheAn(w.position.x, w.position.z) + 1;
    if (schutz <= 0 && s.bei(w, f, 1.7)) { leben--; schutz = 2.5; s.anzeige("Leben", leben); s.ton("treffer"); s.wackeln(0.6); s.effekt("funken", f.pos); } }
  if (!kristalle.length) { s.punkt(Math.ceil(zeit) * 10); s.effekt("konfetti", f.pos); s.ende({ gewonnen: true, text: "Alle Kristalle gefunden!" }); }
  else if (leben <= 0) s.ende({ text: "Die Wächter haben dich erwischt." }); else if (zeit <= 0) s.ende({ text: "Die Zeit ist um." });
});
s.los();
