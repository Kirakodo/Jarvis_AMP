import { starten, THREE, zufall } from "jarvis-spiel";
const s = await starten({ titel: "Turmwacht", text: "Verteidige den Turm. Schieße die Angreifer ab, bevor sie ihn erreichen.", steuerung: "Maus oder Finger zielen, Klick oder F schießen, G Bombe", stick: false,
  knoepfe: [{ name: "Schuss", taste: "f" }, { name: "Bombe", taste: "g" }] });
await s.himmel({ uhrzeit: 19, wolken: 0.4, nebel: 0.4 });
await s.kino({ glanz: 0.8 });
const g = s.gelaende({ groesse: 240, hoehe: 12, saat: 5, flachBei: 26 }), r = zufall(3);
s.zylinder({ radius: 3, unten: 3.6, hoehe: 9, pos: [0, 4.5, 0], farbe: 0x8a8378, physik: "fest", name: "turm" });
for (let i = 0; i < 10; i++) { const w = i / 10 * 6.28; s.kiste({ groesse: [1, 1, 0.8], pos: [Math.cos(w) * 2.9, 9.4, Math.sin(w) * 2.9], farbe: 0x7a7268, drehung: [0, -w, 0] }); }
s.kamera.position.set(0, 11.2, 0); let gier = 0, neig = -0.18, leben = 10, welle = 0, offen = 0, lade = 0, bomben = 3, gegner = [];
const nase = new THREE.Vector3(), fadenkreuz = new THREE.Mesh(new THREE.RingGeometry(0.012, 0.016, 24), new THREE.MeshBasicMaterial({ color: 0x39c5f0, depthTest: false, fog: false })); fadenkreuz.position.z = -1; s.kamera.add(fadenkreuz); s.szene.add(s.kamera);
const neueWelle = () => { welle++; offen = 4 + welle * 2; s.meldung(`Welle ${welle}`); s.anzeige("Welle", `${welle}/6`); if (welle > 1) bomben++; };
const angreifer = () => { const w = r() * 6.28, x = Math.cos(w) * 75, z = Math.sin(w) * 75, gross = r() < 0.15 + welle * 0.03; const m = s.kiste({ groesse: gross ? [2, 2.6, 2] : [1.1, 1.7, 1.1], pos: [x, g.hoeheAn(x, z) + 1, z], farbe: gross ? 0x7b2cff : 0xd8342c, leuchten: gross ? 0x5010c0 : 0x801008, physik: { art: "kinematisch", name: "gegner" } });
  m.userData.hp = gross ? 3 : 1; m.userData.tempo = (gross ? 3.2 : 5) + welle * 0.5; gegner.push(m); };
const tot = m => { s.effekt("explosion", m.position, { groesse: 0.7 }); s.entfernen(m); gegner.splice(gegner.indexOf(m), 1); s.punkt(m.userData.tempo > 6 ? 20 : 10); };
s.nach(2.5, neueWelle); s.alle(0.9, () => { if (offen > 0) { offen--; angreifer(); } }); s.musik("spannend");
s.jedesBild((dt, t) => {
  const z = s.eingabe.zeiger; gier -= z.dx * 0.0045 + s.eingabe.x * dt * 1.6; neig = THREE.MathUtils.clamp(neig - z.dy * 0.004 + s.eingabe.y * dt, -1.1, 0.7); s.kamera.rotation.set(neig, gier, 0, "YXZ"); lade -= dt;
  s.kamera.getWorldDirection(nase); s.anzeige("Turm", leben); s.anzeige("Bomben", bomben); s.anzeige("Punkte", s.punkte);
  if ((z.unten || s.taste("f")) && lade <= 0) { lade = 0.18; s.ton("laser", { laut: 0.3 }); const h = s.strahl(s.kamera.position, nase, 200); const ziel = h ? h.punkt : s.kamera.position.clone().addScaledVector(nase, 120);
    s.effekt("funken", ziel, { groesse: 0.6, farbe: 0x39c5f0 }); if (h?.koerper?.name === "gegner") { const m = h.koerper.mesh; if (--m.userData.hp <= 0) tot(m); else s.ton("treffer", { laut: 0.4 }); } }
  if (s.gedrueckt("g") && bomben > 0) { const h = s.strahl(s.kamera.position, nase, 200); if (h) { bomben--; s.effekt("explosion", h.punkt, { groesse: 2.5 }); [...gegner].filter(m => m.position.distanceTo(h.punkt) < 11).forEach(tot); } }
  for (const m of [...gegner]) { const p = m.position, d = Math.hypot(p.x, p.z); p.x -= p.x / d * m.userData.tempo * dt; p.z -= p.z / d * m.userData.tempo * dt; p.y = g.hoeheAn(p.x, p.z) + 1 + Math.abs(Math.sin(t * 6 + d)) * 0.35; m.rotation.y = Math.atan2(p.x, p.z);
    if (d < 4.6) { leben--; s.effekt("explosion", p, { groesse: 1 }); s.wackeln(0.7); s.entfernen(m); gegner.splice(gegner.indexOf(m), 1); } }
  if (leben <= 0) s.ende({ text: `Der Turm fiel in Welle ${welle}.` });
  else if (welle > 0 && !offen && !gegner.length) { if (welle >= 6) { s.effekt("konfetti", [0, 12, -8], { groesse: 2 }); s.ende({ gewonnen: true, text: "Der Turm steht noch!" }); } else neueWelle(); }
});
s.los();
