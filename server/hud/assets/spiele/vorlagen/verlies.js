import { starten, THREE, zufall } from "jarvis-spiel";
const s = await starten({ titel: "Das alte Verlies", text: "Besiege die Monster, finde 3 Schätze und geh dann durch das blaue Tor.", steuerung: "WASD laufen, F Schwert, E Heiltrank",
  knoepfe: [{ name: "Schwert", taste: "f" }, { name: "Trank", taste: "e" }] });
await s.himmel({ uhrzeit: 14, wolken: 0.2, nebel: 0 });
await s.kino({ glanz: 0.7, vignette: 0.5 });
// Karte: # Mauer, . Weg, H Held, M Monster, B Endgegner, S Schatz, T Trank, Z Tor
const karte = ["#############", "#H..#..M..S.#", "#...#.###.#.#", "#.........#.#", "###.##.####.#", "#T..#..M....#", "#.#.#.##.##.#", "#.#...#S..#.#", "#.###.###.#.#", "#...M.....#T#", "#.#.###.#.#.#", "#S#.....B..Z#", "#############"], F = 4;
const ort = (x, z) => [(x - 6) * F, 0, (z - 6) * F], r = zufall(9);
s.boden({ groesse: 90, farbe: 0x7a6648 });
let gegner = [], schaetze = [], traenke = [], tor, start = [0, 2, 0];
karte.forEach((reihe, z) => [...reihe].forEach((c, x) => {
  const [px, , pz] = ort(x, z);
  if (c === "#") s.kiste({ groesse: [F, 3 + r() * 0.5, F], pos: [px, 1.6, pz], farbe: r() < 0.5 ? 0xb08a5c : 0x96744c, physik: "fest" });
  if (c === "H") start = [px, 2, pz];
  if (c === "M" || c === "B") { const boss = c === "B", g = boss ? 1.5 : 0.8, m = s.kugel({ radius: g, pos: [px, g, pz], farbe: boss ? 0x8a2be2 : 0xc8372d, leuchten: boss ? 0x40108a : 0x501008 });
    for (const a of [-0.35, 0.35]) { const auge = new THREE.Mesh(new THREE.SphereGeometry(g * 0.18, 10, 8), new THREE.MeshStandardMaterial({ color: 0xffffff, emissive: 0xffe060, emissiveIntensity: 1.5 })); auge.position.set(a * g, g * 0.35, -g * 0.85); m.add(auge); }
    m.userData = { boss, g, hp: boss ? 90 : 30, kraft: boss ? 18 : 9, tempo: boss ? 2.4 : 2.8, warte: 0, heim: m.position.clone() }; gegner.push(m); }
  if (c === "S") { const k = s.kiste({ groesse: [1.2, 0.8, 0.8], pos: [px, 0.5, pz], farbe: 0xd9a520, metall: 0.8, rau: 0.3, leuchten: 0x7a5200 }); schaetze.push(k); }
  if (c === "T") traenke.push(s.kugel({ radius: 0.4, pos: [px, 0.8, pz], farbe: 0xff3b6b, leuchten: 0xff1040 }));
  if (c === "Z") { tor = new THREE.Mesh(new THREE.TorusGeometry(1.4, 0.2, 12, 32), new THREE.MeshStandardMaterial({ color: 0x3b82f6, emissive: 0x3b82f6, emissiveIntensity: 0.3 })); tor.position.set(px, 1.6, pz); s.szene.add(tor); }
}));
const f = s.figur({ pos: start, tempo: 6 });
const schwert = new THREE.Mesh(new THREE.BoxGeometry(0.1, 0.1, 1.3), new THREE.MeshStandardMaterial({ color: 0xdfe8f2, metalness: 0.9, roughness: 0.2 })); schwert.position.set(0.5, 0.1, -0.7); f.mesh.add(schwert);
const licht = new THREE.PointLight(0xffc27a, 60, 20); s.szene.add(licht);
s.folgen(f, { art: "oben", abstand: innerHeight > innerWidth ? 24 : 17, hoehe: 1, weich: 25 });
let leben = 100, stufe = 1, erfahrung = 0, flaschen = 1, gold = 0, hieb = 0, schutz = 3, gemeldet = false;
const voll = () => 80 + stufe * 20;
s.musik("spannend");
s.jedesBild((dt, t) => {
  hieb -= dt; schutz -= dt; licht.position.set(f.pos.x, 3.5, f.pos.z); schwert.rotation.y = hieb > 0.2 ? (hieb - 0.4) * 8 : 0;
  if (s.gedrueckt("f") && hieb <= 0) { hieb = 0.4; s.ton("schuss", { laut: 0.25, tempo: 1.8 });
    for (const m of [...gegner]) { const u = m.userData; if (!s.bei(m, f, 2.6 + u.g)) continue; u.hp -= 10 + stufe * 5; s.effekt("funken", m.position); s.ton("treffer");
      m.position.addScaledVector(m.position.clone().sub(f.pos).setY(0).normalize(), 0.3);
      if (u.hp > 0) continue; s.effekt("explosion", m.position, { groesse: 0.6 }); s.entfernen(m); gegner.splice(gegner.indexOf(m), 1); s.punkt(u.boss ? 500 : 100); erfahrung += u.boss ? 100 : 50;
      if (erfahrung >= stufe * 50) { erfahrung -= stufe * 50; stufe++; leben = voll(); s.meldung(`Stufe ${stufe}! Du bist stärker.`); s.effekt("konfetti", f.pos); } } }
  if (s.gedrueckt("e") && flaschen > 0 && leben < voll()) { flaschen--; leben = Math.min(voll(), leben + 50); s.ton("sammeln"); s.meldung("Der Trank heilt dich."); }
  for (const m of gegner) { const u = m.userData, zu = f.pos.clone().sub(m.position).setY(0), d = zu.length(), frei = d < 11 && !["fest"].includes(s.strahl([m.position.x, 1, m.position.z], zu.clone().normalize(), d)?.koerper?.art);
    u.warte -= dt; const ziel = frei && t > 3 ? f.pos : u.heim, weg = ziel.clone().sub(m.position).setY(0), w = weg.length();
    if (w > (frei ? u.g + 0.7 : 0.2)) { m.position.addScaledVector(weg.normalize(), Math.min(w, u.tempo * dt)); m.rotation.y = Math.atan2(-weg.x, -weg.z); }
    m.position.y = u.g + Math.abs(Math.sin(t * 4 + u.heim.x)) * 0.2;
    if (frei && d < u.g + 1.2 && u.warte <= 0 && schutz <= 0) { u.warte = 1.1; leben -= u.kraft; s.ton("aufprall"); s.wackeln(0.4); s.effekt("funken", f.pos, { farbe: 0xff3030 }); } }
  schaetze = schaetze.filter(k => { k.rotation.y += dt; if (!s.bei(k, f, 1.9)) return true; gold++; s.punkt(200); s.effekt("sammeln", k.position); s.ton("sammeln"); s.entfernen(k); return false; });
  traenke = traenke.filter(k => { if (!s.bei(k, f, 1.6)) return true; flaschen++; s.meldung("Heiltrank gefunden"); s.ton("sammeln"); s.entfernen(k); return false; });
  const offen = !schaetze.length; tor.rotation.y += dt; tor.material.emissiveIntensity = offen ? 2.5 : 0.3; if (offen && !gemeldet) { gemeldet = true; s.meldung("Das Tor ist offen!"); }
  s.anzeige("Leben", `${Math.max(0, leben)}/${voll()}`); s.anzeige("Stufe", stufe); s.anzeige("Schätze", `${gold}/3`); s.anzeige("Tränke", flaschen);
  if (leben <= 0) s.ende({ text: "Die Monster haben dich besiegt." }); else if (offen && s.bei(tor, f, 2)) { s.effekt("konfetti", f.pos); s.ende({ gewonnen: true, text: `Du bist entkommen, auf Stufe ${stufe}!` }); }
});
s.los();
