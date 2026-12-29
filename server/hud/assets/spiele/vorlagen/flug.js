import { starten, THREE, zufall } from "jarvis-spiel";
const s = await starten({ titel: "Ringflieger", text: "Fliege durch 15 Ringe, ohne abzustürzen.", steuerung: "A/D kurven, W/S sinken und steigen, Leertaste Turbo", physik: false, knoepfe: [{ name: "Turbo", taste: "Leer" }] });
await s.himmel({ uhrzeit: 18, wolken: 0.5, nebel: 0.25 });
await s.kino({ glanz: 0.6, strahlen: 0.5 });
const w = s.wasser({ hoehe: 0, wellen: 0.7 }), g = s.gelaende({ groesse: 1600, hoehe: 150, saat: 21, flachBei: 60 }), r = zufall(8); g.mesh.position.y = -12;
const f = new THREE.Group(), t_ = (gr, p, c) => f.add(s.kiste({ groesse: gr, pos: p, farbe: c, metall: 0.3, rau: 0.4 }));
t_([1, 1, 5.5], [0, 0, 0], 0xe8edf2); t_([9, 0.18, 1.5], [0, 0.1, -0.2], 0xd8342c); t_([3.2, 0.15, 0.9], [0, 0.2, 2.5], 0xd8342c); t_([0.15, 1.4, 0.9], [0, 0.9, 2.5], 0xd8342c); t_([0.7, 0.5, 1.3], [0, 0.65, -0.7], 0x10202c);
const prop = s.kiste({ groesse: [2.6, 0.16, 0.08], pos: [0, 0, -2.85], farbe: 0x222222 }); f.add(prop); s.szene.add(f); f.position.set(0, 60, 0); f.rotation.order = "YXZ";
s.folgen(f, { art: "hinten", abstand: 15, hoehe: 4.5, weich: 4 });
const ringe = []; let p = new THREE.Vector3(0, 60, -90), kurs = 0;
for (let i = 0; i < 15; i++) { const m = new THREE.Mesh(new THREE.TorusGeometry(7, 0.5, 10, 40), new THREE.MeshStandardMaterial({ color: 0xffd23c, emissive: 0xffb020, emissiveIntensity: i ? 0.4 : 3 })); m.position.copy(p); m.rotation.y = kurs; s.szene.add(m); ringe.push(m);
  kurs += (r() - 0.5) * 1.1; p = p.clone().add(new THREE.Vector3(-Math.sin(kurs) * 95, 0, -Math.cos(kurs) * 95)); p.y = Math.max(28, g.hoeheAn(p.x, p.z) + 16, Math.min(110, p.y + (r() - 0.5) * 40)); }
let i = 0, tempo = 26, verpasst = 0; const spur = s.effekt("spur", f, { groesse: 0.8 }), motor = s.ton("motor", { laut: 0.2, dauer: true }); s.musik("ruhig");
s.jedesBild((dt, t) => {
  const e = s.eingabe; f.rotation.y -= e.x * dt * 0.95; f.rotation.z += (-e.x * 0.75 - f.rotation.z) * dt * 3; f.rotation.x += (-e.y * 0.5 - f.rotation.x) * dt * 2.5; tempo += ((s.taste("Leer") ? 46 : 27) - tempo) * dt; prop.rotation.z += dt * 40; motor.tempo(tempo / 22);
  f.position.addScaledVector(new THREE.Vector3(0, 0, -1).applyEuler(f.rotation), tempo * dt); const q = f.position;
  s.anzeige("Ringe", `${i}/15`); s.anzeige("Höhe", Math.round(q.y) + " m"); s.anzeige("Verpasst", `${verpasst}/4`);
  const z = ringe[i], lokal = z.worldToLocal(q.clone());
  if (lokal.length() < 7.2) { s.effekt("sammeln", z.position, { groesse: 5 }); s.punkt(100 + Math.round(tempo)); weiter(); } else if (lokal.z < -14) { verpasst++; s.meldung("Verpasst!"); weiter(); }
  if (i >= 15) ende(true, "Alle Ringe geschafft!"); else if (verpasst >= 4) ende(false, "Zu viele Ringe verpasst."); else if (q.y < Math.max(w.hoeheAn(q.x, q.z), g.hoeheAn(q.x, q.z) - 12) + 0.8) { s.effekt(q.y < 2 ? "platsch" : "explosion", q, { groesse: 3 }); ende(false, "Abgestürzt."); }
});
function weiter() { s.entfernen(ringe[i]); i++; if (ringe[i]) ringe[i].material.emissiveIntensity = 3; }
function ende(gewonnen, text) { motor.aus(); spur.aus(); s.ende({ gewonnen, text }); }
s.los();
