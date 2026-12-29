// Jarvis-Spiele: Baukasten über three.js, Rapier, three-geospatial, three.quarks, postprocessing und howler.js.
// Ein Spiel ruft nur starten() und die Bausteine auf, die es braucht. Jede Bibliothek lädt erst, wenn sie gebraucht wird.
// Läuft in einem abgeschotteten Rahmen (kein Zugriff auf Jarvis, kein Internet), siehe rahmen.html.
import * as THREE from "three";
export { THREE };

const V3 = THREE.Vector3;
const LIB = window.__SPIEL_LIB || "/j/spiele/lib/";
const PROBE = !!window.__SPIEL_PROBE;
const HANDY = matchMedia("(pointer:coarse)").matches;
const melden = (art, d = {}) => parent.postMessage({ spiel: 1, art, ...d }, "*");
const zahl = (v, d) => (Number.isFinite(+v) && v !== null && v !== "" ? +v : d);
const v3 = (p, d = [0, 0, 0]) => (p?.isVector3 ? p.clone() : Array.isArray(p) ? new V3(...p) : p && typeof p === "object" && "x" in p ? new V3(p.x, p.y, p.z) : new V3(...d));
const klemme = THREE.MathUtils.clamp;
const farbe = (f, d = 0xffffff) => new THREE.Color(f ?? d);

export function zufall(saat = 1) {   // gleiche Saat = gleiche Zahlen
  let a = (saat * 2654435761) >>> 0;
  return () => { a = (a + 0x6d2b79f5) >>> 0; let t = Math.imul(a ^ (a >>> 15), 1 | a); t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t; return ((t ^ (t >>> 14)) >>> 0) / 4294967296; };
}
function rauschen(saat) {            // weiches 2D-Rauschen, -1..1
  const r = zufall(saat), p = Array.from({ length: 256 }, (_, i) => i);
  for (let i = 255; i > 0; i--) { const j = Math.floor(r() * (i + 1)); [p[i], p[j]] = [p[j], p[i]]; }
  const h = (x, y) => (p[(p[x & 255] + y) & 255] / 127.5) - 1, g = t => t * t * (3 - 2 * t);
  return (x, y) => { const i = Math.floor(x), j = Math.floor(y), a = g(x - i), b = g(y - j);
    return (h(i, j) * (1 - a) + h(i + 1, j) * a) * (1 - b) + (h(i, j + 1) * (1 - a) + h(i + 1, j + 1) * a) * b; };
}

const CSS = `html,body{margin:0;height:100%;overflow:hidden;background:#050b14;color:#eaf4ff;font:15px/1.35 system-ui,sans-serif;touch-action:none;user-select:none;-webkit-user-select:none}
canvas{display:block;outline:none}.js-ui{position:fixed;inset:0;pointer-events:none;z-index:5}
.js-felder{position:absolute;left:max(14px,env(safe-area-inset-left));top:max(12px,env(safe-area-inset-top));display:flex;flex-direction:column;gap:6px}
.js-feld{background:#07131fb0;border:1px solid #2b557a80;border-radius:10px;padding:5px 11px;width:max-content;max-width:60vw;font-variant-numeric:tabular-nums}
.js-meld{position:absolute;left:50%;top:18%;transform:translateX(-50%);font-size:clamp(20px,4vw,34px);font-weight:700;text-align:center;text-shadow:0 2px 14px #000;opacity:0;transition:opacity .25s}
.js-tafel{position:absolute;inset:0;display:none;place-items:center;background:#030810a8;pointer-events:auto;text-align:center;padding:16px;overflow:auto}
.js-tafel.an{display:grid}.js-tafel h1{font-size:clamp(24px,6vw,46px);margin:0 0 8px}.js-tafel p{margin:6px auto;max-width:560px;opacity:.9;white-space:pre-line}
.js-tafel button{margin-top:16px;font:600 17px system-ui;color:#04121d;background:#39c5f0;border:0;border-radius:12px;padding:12px 28px;cursor:pointer}
.js-stick{position:absolute;left:calc(22px + env(safe-area-inset-left));bottom:calc(22px + env(safe-area-inset-bottom));width:124px;height:124px;border-radius:50%;background:#ffffff14;border:1px solid #ffffff38;pointer-events:auto;touch-action:none}
.js-stick i{position:absolute;left:37px;top:37px;width:50px;height:50px;border-radius:50%;background:#ffffff5e}
.js-kn{position:absolute;right:calc(18px + env(safe-area-inset-right));bottom:calc(24px + env(safe-area-inset-bottom));display:flex;gap:12px;flex-wrap:wrap-reverse;justify-content:flex-end;max-width:52vw}
.js-kn button{min-width:70px;height:70px;padding:0 10px;border-radius:35px;border:1px solid #ffffff4a;background:#ffffff1f;color:#fff;font:600 13px system-ui;pointer-events:auto;touch-action:none}
.js-kn button.an{background:#39c5f088}`;

// ---------------- Töne (howler.js), alle selbst erzeugt, keine Dateien nötig ----------------
function wav(sek, fn, rate = 22050) {
  const n = Math.floor(sek * rate), b = new DataView(new ArrayBuffer(44 + n * 2)), s = (o, t) => [...t].forEach((c, i) => b.setUint8(o + i, c.charCodeAt(0)));
  s(0, "RIFF"); b.setUint32(4, 36 + n * 2, true); s(8, "WAVEfmt "); b.setUint32(16, 16, true); b.setUint16(20, 1, true); b.setUint16(22, 1, true);
  b.setUint32(24, rate, true); b.setUint32(28, rate * 2, true); b.setUint16(32, 2, true); b.setUint16(34, 16, true); s(36, "data"); b.setUint32(40, n * 2, true);
  for (let i = 0; i < n; i++) b.setInt16(44 + i * 2, klemme(fn(i / rate, i / n), -1, 1) * 32000, true);
  return URL.createObjectURL(new Blob([b], { type: "audio/wav" }));
}
const sinus = (f, t) => Math.sin(2 * Math.PI * f * t);
function tonDatei(name) {
  let tief = 0;
  const r = () => Math.random() * 2 - 1, dumpf = k => (tief += (r() - tief) * k);
  const T = {
    explosion: [1.4, (t, p) => (dumpf(0.09 * (1 - p) + 0.01) * 3 + sinus(48 - 20 * p, t) * 0.6) * Math.pow(1 - p, 2.2)],
    schuss: [0.22, (t, p) => (sinus(900 - 3000 * t, t) * 0.5 + r() * 0.4) * Math.pow(1 - p, 3)],
    laser: [0.28, (t, p) => Math.sign(sinus(1300 * Math.pow(1 - p, 1.5) + 160, t)) * 0.35 * (1 - p)],
    sprung: [0.24, (t, p) => sinus(260 + 900 * t, t) * 0.5 * (1 - p)],
    sammeln: [0.34, (t, p) => sinus(p < 0.3 ? 988 : 1319, t) * 0.45 * (1 - p)],
    treffer: [0.2, (t, p) => (r() * 0.5 + sinus(150, t) * 0.6) * Math.pow(1 - p, 2)],
    aufprall: [0.3, (t, p) => (dumpf(0.2) * 1.5 + sinus(80, t) * 0.6) * Math.pow(1 - p, 3)],
    klick: [0.05, (t, p) => sinus(1500, t) * 0.4 * (1 - p)],
    platsch: [0.7, (t, p) => dumpf(0.35) * 1.2 * Math.pow(1 - p, 1.6) * Math.min(1, p * 25)],
    gewonnen: [1.1, (t, p) => sinus([523, 659, 784, 1047][Math.min(3, Math.floor(t / 0.16))], t) * 0.45 * (1 - p * 0.9)],
    verloren: [1.0, (t, p) => sinus([392, 330, 262, 196][Math.min(3, Math.floor(t / 0.22))], t) * 0.45 * (1 - p * 0.9)],
    motor: [1, t => Math.sign(sinus(70, t)) * 0.16 + sinus(140, t) * 0.14 + sinus(35, t) * 0.2],
    wind: [3, (t, p) => dumpf(0.04) * 1.6 * (0.65 + 0.35 * Math.sin(2 * Math.PI * p))],
    meer: [6, (t, p) => dumpf(0.1) * 1.3 * (0.35 + 0.3 * (1 + Math.sin(2 * Math.PI * p * 2 - 1)))],
  };
  const [sek, fn] = T[name] || T.klick;
  return wav(sek, fn);
}
function musikDatei(art) {
  const S = { ruhig: [66, [[57, 60, 64], [53, 57, 60], [48, 52, 55], [55, 59, 62]], 0.9], spannend: [124, [[45, 48, 52], [45, 48, 53], [43, 47, 50], [44, 47, 52]], 0.35],
    froh: [116, [[60, 64, 67], [55, 59, 62], [57, 60, 64], [53, 57, 60]], 0.4] }[art] || null;
  if (!S) return null;
  const [bpm, akk, lang] = S, schlag = 60 / bpm, takt = schlag * 4, hz = n => 440 * Math.pow(2, (n - 69) / 12);
  return wav(takt * 4, t => {
    const a = akk[Math.floor(t / takt) % 4], tt = t % takt, s = Math.floor(tt / (schlag / 2)), ts = tt - s * schlag / 2;
    const flaeche = a.reduce((x, n) => x + sinus(hz(n), t), 0) * 0.07 * Math.min(1, tt * 4, (takt - tt) * 4);
    const zupf = sinus(hz(a[s % 3] + 12), t) * 0.16 * Math.exp(-ts / (schlag * lang) * 3);
    const bass = sinus(hz(a[0] - 12), t) * 0.2 * Math.exp(-(tt % schlag) * (art === "spannend" ? 6 : 2));
    return flaeche + zupf + bass;
  });
}

// ---------------- Himmel ----------------
const HELL = 10;                      // echte Leuchtdichte der Atmosphäre -> Bildhelligkeit
const NACHT = new THREE.Color(0x3a5590);
function sonnenRichtung(uhr) {       // 6 Uhr Aufgang, 13 Uhr oben, 20 Uhr Untergang; x = Osten, -z = Norden
  const w = (uhr < 20 && uhr >= 6 ? (uhr - 6) / 14 : 1 + ((uhr + 4) % 24) / 10) * Math.PI;
  return new V3(Math.cos(w) * 0.85, Math.sin(w), Math.cos(w) * 0.35 + 0.3).normalize();
}

export async function starten(opt = {}) {
  const css = document.createElement("style"); css.textContent = CSS; document.head.append(css);
  // Qualität: hoch = echte Wolken und Atmosphäre (three-geospatial), mittel = einfacher Himmel mit Kino-Look, niedrig = ohne Nachbearbeitung
  let stufe = window.__SPIEL_STUFE || opt.qualitaet || (HANDY ? "mittel" : "hoch");
  if (!["hoch", "mittel", "niedrig"].includes(stufe)) stufe = "mittel";
  const renderer = new THREE.WebGLRenderer({ antialias: stufe !== "hoch", powerPreference: "high-performance", preserveDrawingBuffer: PROBE });
  if (stufe !== "niedrig" && /swiftshader|llvmpipe|software/i.test(renderer.getContext().getParameter(renderer.getContext().getExtension("WEBGL_debug_renderer_info")?.UNMASKED_RENDERER_WEBGL || 0x1F01) || "")
      && !window.__SPIEL_STUFE) stufe = "niedrig";
  renderer.setPixelRatio(Math.min(devicePixelRatio, stufe === "hoch" ? 1.5 : stufe === "mittel" ? 1.25 : 1));
  renderer.setSize(innerWidth, innerHeight);
  renderer.shadowMap.enabled = opt.schatten !== false;
  renderer.shadowMap.type = THREE.PCFShadowMap;
  renderer.toneMapping = THREE.NeutralToneMapping;
  document.body.append(renderer.domElement);
  renderer.domElement.tabIndex = 0;
  const szene = new THREE.Scene();
  szene.background = farbe(opt.hintergrund, 0x0b1a2c);
  const kamera = new THREE.PerspectiveCamera(zahl(opt.sichtfeld, 60), innerWidth / innerHeight, 0.1, zahl(opt.sichtweite, 6000));
  kamera.position.set(0, 4, 10);
  const jeBild = [], aufraeumen = [];
  const s = { THREE, szene, kamera, renderer, stufe, zeit: 0, laeuft: false, vorbei: false, punkte: 0, handy: HANDY };

  // ---------------- Licht ----------------
  const himmelLicht = new THREE.HemisphereLight(0xbfdcff, 0x4a4238, 0.9);
  const sonne = new THREE.DirectionalLight(0xfff1dc, 2.6);
  sonne.position.set(60, 90, 40); sonne.castShadow = opt.schatten !== false;
  const sk = sonne.shadow; sk.mapSize.setScalar(stufe === "hoch" ? 2048 : 1024); sk.bias = -0.0004; sk.normalBias = 0.05;
  const sg = zahl(opt.schattenGroesse, 60);
  Object.assign(sk.camera, { left: -sg, right: sg, top: sg, bottom: -sg, near: 1, far: 600 });
  szene.add(himmelLicht, sonne, sonne.target);
  s.licht = { sonne, himmel: himmelLicht };
  const sonnenDir = new V3(60, 90, 40).normalize();
  let verfolgt = null;

  // ---------------- Eingabe: Tastatur, Maus, Touch, Gamepad ----------------
  const tasten = new Set(), neu = new Set(), zeiger = { x: 0, y: 0, dx: 0, dy: 0, unten: false, klick: false };
  const stick = { x: 0, y: 0 };
  const ALIAS = { leer: "Space", leertaste: "Space", space: "Space", " ": "Space", enter: "Enter", shift: "ShiftLeft", umschalt: "ShiftLeft", strg: "ControlLeft", hoch: "ArrowUp", runter: "ArrowDown", links: "ArrowLeft", rechts: "ArrowRight", escape: "Escape" };
  const code = t => { const k = String(t); return ALIAS[k.toLowerCase()] || (/^[a-z]$/i.test(k) ? "Key" + k.toUpperCase() : /^\d$/.test(k) ? "Digit" + k : k); };
  const runter = c => { if (!tasten.has(c)) neu.add(c); tasten.add(c); };
  addEventListener("keydown", e => { if (!e.repeat) runter(e.code); if (/Arrow|Space|Tab/.test(e.code)) e.preventDefault(); if (e.code === "KeyP") s.pause(); });
  addEventListener("keyup", e => tasten.delete(e.code));
  addEventListener("blur", () => { tasten.clear(); zeiger.unten = false; stick.x = stick.y = 0; });
  const cv = renderer.domElement;
  const wo = e => { zeiger.x = e.clientX / innerWidth * 2 - 1; zeiger.y = 1 - e.clientY / innerHeight * 2; };
  let schau = null;
  cv.addEventListener("pointerdown", e => { cv.focus(); wo(e); zeiger.unten = zeiger.klick = true; schau = { id: e.pointerId, x: e.clientX, y: e.clientY }; try { cv.setPointerCapture(e.pointerId); } catch { /* weg */ }
    if (opt.mausFangen && !HANDY && !PROBE) cv.requestPointerLock?.()?.catch?.(() => {}); });
  cv.addEventListener("pointermove", e => { wo(e); if (document.pointerLockElement === cv) { zeiger.dx += e.movementX; zeiger.dy += e.movementY; }
    else if (schau?.id === e.pointerId) { zeiger.dx += e.clientX - schau.x; zeiger.dy += e.clientY - schau.y; schau.x = e.clientX; schau.y = e.clientY; } });
  const los = e => { if (!schau || schau.id === e.pointerId) { zeiger.unten = false; schau = null; } };
  cv.addEventListener("pointerup", los); cv.addEventListener("pointercancel", los); cv.addEventListener("contextmenu", e => e.preventDefault());
  let pad = null;
  s.eingabe = {
    get x() { return klemme((s.taste("d") || s.taste("rechts") ? 1 : 0) - (s.taste("a") || s.taste("links") ? 1 : 0) + stick.x + (pad?.x || 0), -1, 1); },
    get y() { return klemme((s.taste("w") || s.taste("hoch") ? 1 : 0) - (s.taste("s") || s.taste("runter") ? 1 : 0) + stick.y + (pad?.y || 0), -1, 1); },
    zeiger,
  };
  s.taste = t => tasten.has(code(t));          // wird gehalten
  s.gedrueckt = t => neu.has(code(t));         // in diesem Bild neu gedrückt

  // ---------------- Anzeige ----------------
  const ui = document.createElement("div"); ui.className = "js-ui";
  ui.innerHTML = '<div class="js-felder"></div><div class="js-meld"></div><div class="js-tafel"><div><h1></h1><p></p><button></button></div></div>';
  document.body.append(ui);
  const felder = new Map(), elF = ui.querySelector(".js-felder"), elM = ui.querySelector(".js-meld"), tafel = ui.querySelector(".js-tafel");
  s.anzeige = (name, text) => { let f = felder.get(name); if (text === null) { f?.remove(); felder.delete(name); return; }
    if (!f) { f = document.createElement("div"); f.className = "js-feld"; elF.append(f); felder.set(name, f); } const t = text === undefined ? String(name) : `${name}: ${text}`; if (f.textContent !== t) f.textContent = t; };
  let meldAb = 0;
  s.meldung = (text, sek = 2) => { elM.textContent = String(text); elM.style.opacity = 1; meldAb = performance.now() + sek * 1000; };
  s.punkt = (n = 1) => { s.punkte += n; s.anzeige("Punkte", s.punkte); return s.punkte; };
  let weiter = null;
  const tafelZeigen = (h, p, b, fn) => { tafel.querySelector("h1").textContent = h; tafel.querySelector("p").textContent = p || ""; tafel.querySelector("button").textContent = b; weiter = fn; tafel.classList.add("an"); };
  const tafelWeg = () => { tafel.classList.remove("an"); const f = weiter; weiter = null; f?.(); cv.focus(); };
  tafel.querySelector("button").onclick = tafelWeg;
  addEventListener("keydown", e => { if (weiter && (e.code === "Enter" || e.code === "Space") && !e.repeat && document.activeElement?.tagName !== "BUTTON") tafelWeg(); });
  const STEUER = HANDY ? "Kreis links: steuern. Auf dem Bild ziehen: umsehen." : opt.steuerung || "";
  s.pause = () => { if (s.vorbei || !s.laeuft) return; s.laeuft = false; hl?.Howler.mute(true); tafelZeigen("Pause", STEUER, "Weiter", () => { s.laeuft = true; hl?.Howler.mute(stumm); }); };
  document.addEventListener("visibilitychange", () => { if (document.hidden) s.pause(); });
  let rekord = zahl(window.__SPIEL_REKORD, 0);
  s.ende = ({ gewonnen = false, text = "", punkte = s.punkte } = {}) => {
    if (s.vorbei) return; s.vorbei = true; s.laeuft = false; s.ton(gewonnen ? "gewonnen" : "verloren");
    const neuR = punkte > rekord; if (neuR) rekord = punkte;
    melden("ende", { gewonnen: !!gewonnen, punkte: zahl(punkte, 0) });
    tafelZeigen(gewonnen ? "Gewonnen!" : "Vorbei", [text, punkte ? `Punkte: ${punkte}` : "", punkte ? (neuR ? "Neuer Rekord!" : `Rekord: ${rekord}`) : ""].filter(Boolean).join("\n"), "Nochmal", () => melden("neustart"));
  };
  // Touch-Bedienung (nur auf Geräten ohne Maus): Stick links, eigene Knöpfe rechts
  if (HANDY && opt.touch !== false) {
    if (opt.stick !== false) {
      const st = document.createElement("div"); st.className = "js-stick"; st.innerHTML = "<i></i>"; ui.append(st);
      const kn = st.firstChild, zug = e => { const r = st.getBoundingClientRect(); let x = (e.clientX - r.left - 62) / 48, y = (e.clientY - r.top - 62) / 48; const l = Math.hypot(x, y); if (l > 1) { x /= l; y /= l; }
        stick.x = Math.abs(x) < 0.12 ? 0 : x; stick.y = Math.abs(y) < 0.12 ? 0 : -y; kn.style.transform = `translate(${x * 37}px,${y * 37}px)`; };
      st.addEventListener("pointerdown", e => { st.setPointerCapture(e.pointerId); zug(e); });
      st.addEventListener("pointermove", e => { if (st.hasPointerCapture(e.pointerId)) zug(e); });
      const auf = () => { stick.x = stick.y = 0; kn.style.transform = ""; }; st.addEventListener("pointerup", auf); st.addEventListener("pointercancel", auf);
    }
    const box = document.createElement("div"); box.className = "js-kn"; ui.append(box);
    for (const k of opt.knoepfe || []) { const b = document.createElement("button"), c = code(k.taste || "Space"); b.textContent = k.name || k.taste; box.append(b);
      b.addEventListener("pointerdown", e => { e.preventDefault(); b.setPointerCapture(e.pointerId); b.classList.add("an"); runter(c); });
      const auf = () => { b.classList.remove("an"); tasten.delete(c); }; b.addEventListener("pointerup", auf); b.addEventListener("pointercancel", auf); }
  }

  // ---------------- Ton: howler.js ----------------
  let hl = null, stumm = !!window.__SPIEL_STUMM || PROBE, musik = null;
  const toene = new Map();
  const tonLib = import("howler").then(m => { const g = m.Howl ? m : m.default?.Howl ? m.default : window; hl = { Howl: g.Howl, Howler: g.Howler }; hl.Howler.mute(stumm); return hl; }).catch(() => null);
  s.ton = (name, { laut = 0.7, tempo = 1, pos = null, dauer = false } = {}) => {
    const griff = { h: null, id: null, aus() { this.weg = true; this.h?.stop(this.id); }, tempo(r) { this.h?.rate(klemme(r, 0.5, 4), this.id); }, laut(l) { this.h?.volume(klemme(l, 0, 1), this.id); } };
    tonLib.then(l => { if (!l || griff.weg) return; let h = toene.get(name + dauer); if (!h) toene.set(name + dauer, h = new l.Howl({ src: [tonDatei(name)], format: ["wav"], loop: !!dauer }));
      const nah = pos ? klemme(1 - v3(pos).distanceTo(kamera.position) / 220, 0.04, 1) : 1; griff.h = h; griff.id = h.play(); h.volume(klemme(laut * nah, 0, 1), griff.id); h.rate(klemme(tempo, 0.5, 4), griff.id); });
    return griff;
  };
  s.musik = art => { tonLib.then(l => { musik?.stop(); musik = null; const d = l && art && art !== "aus" ? musikDatei(art) : null; if (d) { musik = new l.Howl({ src: [d], format: ["wav"], loop: true, volume: 0.35 }); musik.play(); } }); };

  // ---------------- Physik: Rapier ----------------
  let R = null, welt = null, schlange = null, rest = 0;
  const koerper = [], proHandle = new Map(), beiTreffer = [], figuren = [], autos = [];
  if (opt.physik !== false) {
    R = await import("@dimforge/rapier3d-compat"); R = R.init ? R : R.default; await R.init();
    const g = opt.physik?.schwerkraft ?? opt.schwerkraft; const gv = Array.isArray(g) ? g : [0, zahl(g, -9.81), 0];
    welt = new R.World({ x: gv[0], y: gv[1], z: gv[2] }); schlange = new R.EventQueue(true);
    s.welt = welt; s.RAPIER = R;
  }
  const brauchtPhysik = () => { if (!welt) throw new Error("Dieses Spiel hat physik:false, der Baustein braucht aber Physik."); };
  function formAus(obj, form) {
    obj.updateWorldMatrix(true, true);
    const inv = new THREE.Matrix4().copy(obj.matrixWorld).invert(), sk3 = new V3(); obj.matrixWorld.decompose(new V3(), new THREE.Quaternion(), sk3);
    const pkt = [], idx = [], p = new V3();
    obj.traverse(m => { const po = m.geometry?.attributes?.position; if (!m.isMesh || !po) return; const st = pkt.length / 3, mat = new THREE.Matrix4().multiplyMatrices(inv, m.matrixWorld);
      for (let i = 0; i < po.count; i++) { p.fromBufferAttribute(po, i).applyMatrix4(mat).multiply(sk3); pkt.push(p.x, p.y, p.z); }
      if (m.geometry.index) for (const i of m.geometry.index.array) idx.push(st + i); else for (let i = 0; i < po.count; i++) idx.push(st + i); });
    const arr = new Float32Array(pkt), box = new THREE.Box3(); for (let i = 0; i < arr.length; i += 3) box.expandByPoint(p.set(arr[i], arr[i + 1], arr[i + 2]));
    if (box.isEmpty()) box.set(new V3(-0.5, -0.5, -0.5), new V3(0.5, 0.5, 0.5));
    const gr = box.getSize(new V3()), mi = box.getCenter(new V3()), min = 0.01, typ = obj.geometry?.type || "";
    let f = form; if (!f || f === "auto") f = /Sphere|Icosahedron|Dodecahedron/.test(typ) ? "kugel" : /Capsule/.test(typ) ? "kapsel" : /Cylinder/.test(typ) ? "zylinder" : /Box|Plane/.test(typ) || arr.length < 12 ? "box" : "huelle";
    let c = null; const rad = Math.max(gr.x, gr.z) / 2;
    if (f === "kugel") c = R.ColliderDesc.ball(Math.max(min, Math.max(gr.x, gr.y, gr.z) / 2));
    else if (f === "kapsel") c = R.ColliderDesc.capsule(Math.max(min, gr.y / 2 - rad), Math.max(min, rad));
    else if (f === "zylinder") c = R.ColliderDesc.cylinder(Math.max(min, gr.y / 2), Math.max(min, rad));
    else if (f === "netz") return R.ColliderDesc.trimesh(arr, new Uint32Array(idx));
    else if (f === "huelle") { c = R.ColliderDesc.convexHull(arr); if (c) return c; }
    c ||= R.ColliderDesc.cuboid(Math.max(min, gr.x / 2), Math.max(min, gr.y / 2), Math.max(min, gr.z / 2));
    return c.setTranslation(mi.x, mi.y, mi.z);
  }
  s.koerper = (mesh, { art = "dynamisch", form = "auto", masse, reibung = 0.7, federn = 0.1, sensor = false, drehen = true, daempfung = 0, schnell = false, name = "" } = {}) => {
    brauchtPhysik(); if (!mesh.parent) szene.add(mesh);
    const p = mesh.getWorldPosition(new V3()), q = mesh.getWorldQuaternion(new THREE.Quaternion());
    const D = R.RigidBodyDesc, d = (art === "fest" ? D.fixed() : art === "kinematisch" ? D.kinematicPositionBased() : D.dynamic()).setTranslation(p.x, p.y, p.z).setRotation(q).setLinearDamping(daempfung).setAngularDamping(daempfung).setCcdEnabled(schnell);
    const b = welt.createRigidBody(d); if (!drehen) b.lockRotations(true, true);
    const cd = formAus(mesh, form).setFriction(reibung).setRestitution(federn).setSensor(sensor).setActiveEvents(R.ActiveEvents.COLLISION_EVENTS)
      .setActiveCollisionTypes(R.ActiveCollisionTypes.DEFAULT | R.ActiveCollisionTypes.KINEMATIC_FIXED | R.ActiveCollisionTypes.KINEMATIC_KINEMATIC);
    if (masse) cd.setMass(masse);
    const collider = welt.createCollider(cd, b);
    const k = { mesh, body: b, collider, art, name: name || mesh.name, weg: false,
      get pos() { return mesh.position; }, get tempo() { const t = b.linvel(); return new V3(t.x, t.y, t.z); }, set tempo(v) { const t = v3(v); b.setLinvel(t, true); },
      stoss(v, wo) { const t = v3(v); wo ? b.applyImpulseAtPoint(t, v3(wo), true) : b.applyImpulse(t, true); return k; },
      kraft(v) { const t = v3(v).multiplyScalar(1 / 60); b.applyImpulse(t, true); return k; }, drehmoment(v) { b.applyTorqueImpulse(v3(v), true); return k; },
      setzen(p2, q2) { const t = v3(p2); b.setTranslation(t, true); if (q2) b.setRotation(q2, true); if (art === "dynamisch") { b.setLinvel(new V3(), true); b.setAngvel(new V3(), true); } mesh.position.copy(t); return k; },
      entfernen() { if (!k.weg) s.entfernen(k); } };
    mesh.userData.koerper = k; koerper.push(k); proHandle.set(collider.handle, k); return k;
  };
  s.fest = (mesh, o = {}) => s.koerper(mesh, { ...o, art: "fest" });
  const wegListe = [];
  s.entfernen = x => { if (!x) return; const k = x.body ? x : x.userData?.koerper, m = x.mesh || x; if (k && !k.weg) { k.weg = true; wegListe.push(k); } m?.parent?.remove(m); };
  s.beiTreffer = fn => { beiTreffer.push(fn); };       // fn(a, b): a, b = Körper-Griffe
  s.strahl = (von, richtung, weit = 500, ohne = null) => { brauchtPhysik(); const o = v3(von), d = v3(richtung).normalize();
    const h = welt.castRay(new R.Ray(o, d), weit, true, undefined, undefined, ohne?.collider, ohne?.body); if (!h) return null;
    return { abstand: h.timeOfImpact, punkt: o.addScaledVector(d, h.timeOfImpact), koerper: proHandle.get(h.collider.handle) || null }; };
  s.bei = (mesh1, mesh2, abstand = 1.5) => v3((mesh1.mesh || mesh1).position).distanceTo((mesh2.mesh || mesh2).position) < abstand;

  // Spielfigur: läuft, springt, geht Stufen und Hänge hoch
  s.figur = ({ mesh, pos = [0, 3, 0], hoehe = 1.8, radius = 0.35, tempo = 6, sprung = 7, steuern = true } = {}) => {
    brauchtPhysik();
    if (!mesh) { mesh = new THREE.Group(); const k = new THREE.Mesh(new THREE.CapsuleGeometry(radius, hoehe - radius * 2, 6, 14), new THREE.MeshStandardMaterial({ color: 0x39c5f0, roughness: 0.5 })); k.castShadow = true;
      const g = new THREE.Mesh(new THREE.BoxGeometry(radius * 1.3, radius * 0.5, radius * 0.4), new THREE.MeshStandardMaterial({ color: 0x07131f, roughness: 0.2 })); g.position.set(0, hoehe * 0.3, -radius * 0.85); mesh.add(k, g); }
    if (!mesh.parent) szene.add(mesh);
    const p = v3(pos), b = welt.createRigidBody(R.RigidBodyDesc.kinematicPositionBased().setTranslation(p.x, p.y, p.z));
    const c = welt.createCollider(R.ColliderDesc.capsule(Math.max(0.05, hoehe / 2 - radius), radius).setActiveEvents(R.ActiveEvents.COLLISION_EVENTS)
      .setActiveCollisionTypes(R.ActiveCollisionTypes.DEFAULT | R.ActiveCollisionTypes.KINEMATIC_FIXED | R.ActiveCollisionTypes.KINEMATIC_KINEMATIC), b);
    const st = welt.createCharacterController(0.02); st.enableAutostep(0.45, 0.2, true); st.enableSnapToGround(0.4); st.setMaxSlopeClimbAngle(50 * Math.PI / 180); st.setApplyImpulsesToDynamicBodies(true);
    mesh.position.copy(p);
    const f = { mesh, body: b, collider: c, art: "figur", name: "figur", tempoWert: tempo, sprung, steuern, vy: 0, amBoden: false, richtung: new V3(), get pos() { return mesh.position; },
      springen(k = f.sprung) { if (f.amBoden) { f.vy = k; f.amBoden = false; s.ton("sprung", { laut: 0.4 }); } }, setzen(q) { const t = v3(q); b.setTranslation(t, true); b.setNextKinematicTranslation(t); mesh.position.copy(t); f.vy = 0; },
      schritt(dt) {
        const v = f.richtung;
        if (f.steuern) { const vor = kamera.getWorldDirection(new V3()).setY(0).normalize(), re = new V3().crossVectors(vor, kamera.up); v.set(0, 0, 0).addScaledVector(vor, s.eingabe.y).addScaledVector(re, s.eingabe.x); if (v.lengthSq() > 1) v.normalize();
          if (s.taste("Space")) f.springen(); }
        f.vy += welt.gravity.y * 2 * dt;
        st.computeColliderMovement(c, { x: v.x * f.tempoWert * dt, y: f.vy * dt, z: v.z * f.tempoWert * dt }, R.QueryFilterFlags.EXCLUDE_SENSORS);
        const m = st.computedMovement(), t = b.translation(); f.amBoden = st.computedGrounded(); if (f.amBoden && f.vy < 0) f.vy = 0; else if (f.vy > 0 && m.y < f.vy * dt * 0.3) f.vy = 0;
        b.setNextKinematicTranslation({ x: t.x + m.x, y: t.y + m.y, z: t.z + m.z });
        if (v.lengthSq() > 0.01) { const z = Math.atan2(-v.x, -v.z), d = Math.atan2(Math.sin(z - mesh.rotation.y), Math.cos(z - mesh.rotation.y)); mesh.rotation.y += d * Math.min(1, dt * 12); }
      } };
    mesh.userData.koerper = f; proHandle.set(c.handle, f); figuren.push(f); return f;
  };
  // Auto mit Federung: vorne = -z
  s.auto = ({ mesh, pos = [0, 2, 0], breite = 1.9, laenge = 4.2, kraft = 26, lenkung = 0.55, bremse = 0.6, farbe: fb = 0xd8342c, steuern = true } = {}) => {
    brauchtPhysik(); const eigen = !mesh; mesh ||= new THREE.Group();
    if (eigen) { const m = new THREE.MeshStandardMaterial({ color: fb, metalness: 0.5, roughness: 0.3 }), gl = new THREE.MeshStandardMaterial({ color: 0x0a1722, metalness: 0.8, roughness: 0.1 });
      const u = new THREE.Mesh(new THREE.BoxGeometry(breite, 0.5, laenge), m), o = new THREE.Mesh(new THREE.BoxGeometry(breite * 0.8, 0.5, laenge * 0.45), gl); o.position.set(0, 0.48, laenge * 0.06); u.castShadow = o.castShadow = true; mesh.add(u, o);
      for (const x of [-0.32, 0.32]) { const l = new THREE.Mesh(new THREE.BoxGeometry(0.34, 0.14, 0.06), new THREE.MeshStandardMaterial({ color: 0xffffff, emissive: 0xfff2cc, emissiveIntensity: 3 })); l.position.set(x * breite, 0.06, -laenge / 2); mesh.add(l); } }
    if (!mesh.parent) szene.add(mesh); const p = v3(pos); mesh.position.copy(p);
    const b = welt.createRigidBody(R.RigidBodyDesc.dynamic().setTranslation(p.x, p.y, p.z).setAngularDamping(1.2).setCanSleep(false).setCcdEnabled(true));
    const c = welt.createCollider(R.ColliderDesc.cuboid(breite / 2, 0.25, laenge / 2).setDensity(0).setFriction(0.2).setActiveEvents(R.ActiveEvents.COLLISION_EVENTS), b);
    b.setAdditionalMassProperties(8, { x: 0, y: -0.35, z: 0 }, { x: 14, y: 16, z: 5 }, { x: 0, y: 0, z: 0, w: 1 }, true);
    const vc = welt.createVehicleController(b), raeder = [], rr = 0.36; vc.indexUpAxis = 1; vc.setIndexForwardAxis = 2;
    for (const [x, z] of [[-1, -1], [1, -1], [-1, 1], [1, 1]]) { vc.addWheel({ x: x * breite * 0.46, y: -0.05, z: z * laenge * 0.32 }, { x: 0, y: -1, z: 0 }, { x: -1, y: 0, z: 0 }, 0.35, rr);
      const i = raeder.length; vc.setWheelSuspensionStiffness(i, 38); vc.setWheelSuspensionCompression(i, 2.6); vc.setWheelSuspensionRelaxation(i, 3.4); vc.setWheelFrictionSlip(i, z < 0 ? 2.6 : 2.2); vc.setWheelMaxSuspensionTravel(i, 0.3);
      const g = new THREE.CylinderGeometry(rr, rr, 0.26, 18); g.rotateZ(Math.PI / 2); const r = new THREE.Mesh(g, new THREE.MeshStandardMaterial({ color: 0x14171b, roughness: 0.9 })); r.castShadow = true; r.rotation.order = "YXZ"; mesh.add(r); raeder.push(r); }
    const a = { mesh, body: b, collider: c, art: "auto", name: "auto", steuern, gas: 0, lenken: 0, bremsen: 0, kmh: 0, weg: false, get pos() { return mesh.position; }, get tempo() { const t = b.linvel(); return new V3(t.x, t.y, t.z); },
      stoss(v) { b.applyImpulse(v3(v), true); }, setzen(q, dreh = 0) { b.setTranslation(v3(q), true); b.setRotation(new THREE.Quaternion().setFromAxisAngle(new V3(0, 1, 0), dreh), true); b.setLinvel(new V3(), true); b.setAngvel(new V3(), true); },
      schritt(dt) { if (a.steuern) { a.gas = s.eingabe.y; a.lenken = -s.eingabe.x; a.bremsen = s.taste("Space") ? 1 : 0; }
        const vor = new V3(0, 0, -1).applyQuaternion(b.rotation()), v = a.tempo.dot(vor); a.kmh = Math.round(Math.abs(v) * 3.6);
        const br = a.gas * v < -0.5 ? 1 : a.bremsen, l = a.lenken * lenkung / (1 + Math.abs(v) * 0.035);
        for (let i = 0; i < 4; i++) { if (i > 1) vc.setWheelEngineForce(i, br ? 0 : -a.gas * kraft * (a.gas < 0 ? 0.5 : 1)); else vc.setWheelSteering(i, l); vc.setWheelBrake(i, br * bremse + (a.gas ? 0 : 0.03)); }
        vc.updateVehicle(dt, R.QueryFilterFlags.EXCLUDE_SENSORS, undefined, k => k.handle !== c.handle);
        raeder.forEach((r, i) => { const q = vc.wheelChassisConnectionPointCs(i); r.position.set(q.x, q.y - (vc.wheelSuspensionLength(i) ?? 0.35), q.z); r.rotation.set(-(vc.wheelRotation(i) ?? 0), i < 2 ? l : 0, 0); });
      } };
    mesh.userData.koerper = a; proHandle.set(c.handle, a); autos.push(a); koerper.push(a); return a;
  };

  // ---------------- Bauteile ----------------
  const matAus = o => o.material || new THREE.MeshStandardMaterial({ color: farbe(o.farbe, 0x8fa3b8), roughness: zahl(o.rau, 0.65), metalness: zahl(o.metall, 0.05), emissive: farbe(o.leuchten, 0x000000), emissiveIntensity: o.leuchten ? zahl(o.leuchtkraft, 2) : 1 });
  const bau = geo => (o = {}) => { const m = new THREE.Mesh(geo(o), matAus(o)); m.position.copy(v3(o.pos)); if (o.drehung) m.rotation.set(...o.drehung); m.castShadow = o.schatten !== false; m.receiveShadow = true; m.name = o.name || ""; szene.add(m);
    if (o.physik) s.koerper(m, typeof o.physik === "string" ? { art: o.physik } : o.physik === true ? {} : o.physik); return m; };
  s.kiste = bau(o => new THREE.BoxGeometry(...(Array.isArray(o.groesse) ? o.groesse : [zahl(o.groesse, 1), zahl(o.groesse, 1), zahl(o.groesse, 1)])));
  s.kugel = bau(o => new THREE.SphereGeometry(zahl(o.radius, 0.5), 28, 18));
  s.zylinder = bau(o => new THREE.CylinderGeometry(zahl(o.radius, 0.5), zahl(o.unten, zahl(o.radius, 0.5)), zahl(o.hoehe, 1), 24));
  s.boden = (o = {}) => { const g = zahl(o.groesse, 200), m = s.kiste({ rau: 0.95, farbe: 0x4d6b4a, ...o, groesse: [g, 1, g], pos: [0, zahl(o.hoehe, 0) - 0.5, 0], schatten: false }); if (welt) s.fest(m, { name: "boden" }); return m; };
  s.gelaende = ({ groesse = 300, hoehe = 18, saat = 7, fein = 0, farben = [0x6b5f45, 0x4c7a3d, 0x7d8a86, 0xf2f6fa], flachBei = 14, form = null } = {}) => {
    const n = fein || (stufe === "niedrig" ? 96 : 160), geo = new THREE.PlaneGeometry(groesse, groesse, n, n).rotateX(-Math.PI / 2), r = rauschen(saat), po = geo.attributes.position;
    const h = (x, z) => { if (form) return zahl(form(x, z), 0); let a = 0, st = 1, f = 3 / groesse; for (let i = 0; i < 5; i++) { a += r(x * f + 40, z * f + 40) * st; st *= 0.48; f *= 2.05; } return (a * 0.5 + 0.12) * hoehe * THREE.MathUtils.smoothstep(Math.hypot(x, z), flachBei * 0.6, flachBei * 2.4); };
    const cs = farben.map(f => farbe(f)), col = new Float32Array(po.count * 3), c = new THREE.Color(), H = new Float32Array((n + 1) * (n + 1));
    for (let i = 0; i < po.count; i++) { const y = h(po.getX(i), po.getZ(i)); po.setY(i, y); H[(i % (n + 1)) * (n + 1) + Math.floor(i / (n + 1))] = y; }
    geo.computeVertexNormals(); const no = geo.attributes.normal;
    for (let i = 0; i < po.count; i++) { const t = klemme((po.getY(i) / Math.max(1, hoehe) + 0.25) * (cs.length - 1) * 0.85, 0, cs.length - 1.001), j = Math.floor(t); c.copy(cs[j]).lerp(cs[Math.min(j + 1, cs.length - 1)], t - j); if (no.getY(i) < 0.8) c.lerp(farbe(0x6d675e), 0.6); c.toArray(col, i * 3); }
    geo.setAttribute("color", new THREE.BufferAttribute(col, 3));
    const m = new THREE.Mesh(geo, new THREE.MeshStandardMaterial({ vertexColors: true, roughness: 0.96 })); m.receiveShadow = true; m.name = "gelaende"; szene.add(m);
    if (welt) { const b = welt.createRigidBody(R.RigidBodyDesc.fixed()), k = welt.createCollider(R.ColliderDesc.heightfield(n, n, H, { x: groesse, y: 1, z: groesse }).setFriction(1).setActiveEvents(R.ActiveEvents.COLLISION_EVENTS), b); proHandle.set(k.handle, { mesh: m, body: b, collider: k, art: "fest", name: "gelaende", pos: m.position }); }
    return { mesh: m, hoeheAn: h };
  };
  // Meer mit echten Wellen. hoeheAn(x, z) liefert die Wellenhöhe (Boote, Schwimmen)
  s.wasser = ({ hoehe = 0, wellen = 1, farbe: fb = 0x0c4a52, groesse = 9000 } = {}) => {
    const W = [[1, 0.25, 62, 1.15], [0.6, 0.8, 34, 0.62], [-0.5, 0.85, 19, 0.32], [0.95, -0.4, 10.5, 0.16], [0.2, -1, 6, 0.08]].map(([x, z, l, a]) => { const n = Math.hypot(x, z), k = 2 * Math.PI / l; return [x / n * k, z / n * k, a * wellen, Math.sqrt(9.81 * k)]; });
    const n = stufe === "niedrig" ? 120 : stufe === "mittel" ? 200 : 300, geo = new THREE.PlaneGeometry(2, 2, n, n).rotateX(-Math.PI / 2), po = geo.attributes.position;
    for (let i = 0; i < po.count; i++) for (const e of [0, 2]) { const v = po.array[i * 3 + e]; po.array[i * 3 + e] = Math.sign(v) * Math.pow(Math.abs(v), 3) * groesse / 2 + v * 40; }
    const mat = new THREE.MeshPhysicalMaterial({ color: farbe(fb), roughness: 0.14, metalness: 0.0, envMapIntensity: 1.1, specularIntensity: 1, ior: 1.33 }), u = { wz: { value: 0 }, ww: { value: W.map(w => new THREE.Vector4(...w)) } };
    mat.onBeforeCompile = sh => { Object.assign(sh.uniforms, u);
      sh.vertexShader = "uniform float wz;uniform vec4 ww[5];varying vec3 vW;\n" + sh.vertexShader.replace("#include <beginnormal_vertex>", "vec3 objectNormal=vec3(0.,1.,0.);")
        .replace("#include <begin_vertex>", "vec3 transformed=position;vec2 wp=(modelMatrix*vec4(position,1.)).xz;for(int i=0;i<5;i++)transformed.y+=ww[i].z*sin(dot(ww[i].xy,wp)+ww[i].w*wz);vW=vec3(wp.x,transformed.y,wp.y);");
      sh.fragmentShader = `uniform float wz;uniform vec4 ww[5];varying vec3 vW;
        float jh(vec2 p){return fract(sin(dot(p,vec2(127.1,311.7)))*43758.5);}float jn(vec2 p){vec2 i=floor(p),f=fract(p);f=f*f*(3.-2.*f);return mix(mix(jh(i),jh(i+vec2(1,0)),f.x),mix(jh(i+vec2(0,1)),jh(i+vec2(1,1)),f.x),f.y);}\n` + sh.fragmentShader
        .replace("#include <normal_fragment_maps>", `vec2 g=vec2(0.);for(int i=0;i<5;i++)g+=ww[i].xy*ww[i].z*cos(dot(ww[i].xy,vW.xz)+ww[i].w*wz);float wd=length(vViewPosition),ab=1./(1.+wd*.018);g*=1./(1.+wd*.0045);
          vec2 q=vW.xz*.9;float e=.25;float n0=jn(q+wz*.7)+.5*jn(q*2.3-wz*.9);g+=ab*.55*vec2(jn(q+vec2(e,0)+wz*.7)+.5*jn((q+vec2(e,0))*2.3-wz*.9)-n0,jn(q+vec2(0,e)+wz*.7)+.5*jn((q+vec2(0,e))*2.3-wz*.9)-n0)/e*.35;
          normal=normalize((viewMatrix*vec4(normalize(vec3(-g.x,1.,-g.y)),0.)).xyz);`)
        .replace("#include <color_fragment>", `#include <color_fragment>\nfloat sch=smoothstep(.55,1.25,vW.y/max(.2,${(1.6 * Math.max(0.15, wellen)).toFixed(2)}))*smoothstep(.45,.8,jn(vW.xz*.8+wz*.4)*.6+jn(vW.xz*3.1-wz*.5)*.4);diffuseColor.rgb=mix(diffuseColor.rgb,vec3(.82,.9,.92),sch*.8);`); };
    const m = new THREE.Mesh(geo, mat); m.position.y = hoehe; m.receiveShadow = false; m.frustumCulled = false; m.name = "wasser"; szene.add(m);
    jeBild.push(() => { u.wz.value = s.zeit; m.position.x = Math.round(kamera.position.x / 4) * 4; m.position.z = Math.round(kamera.position.z / 4) * 4; });
    return { mesh: m, hoeheAn: (x, z) => hoehe + W.reduce((y, w) => y + w[2] * Math.sin(w[0] * x + w[1] * z + w[3] * s.zeit), 0) };
  };
  // Modelle (GLB), die Jarvis zu diesem Spiel gelegt hat. Fehlt eins, kommt ein Platzhalter statt eines Absturzes.
  const modelle = new Map();
  s.modell = (name, { groesse = 0, pos = [0, 0, 0] } = {}) => {
    if (!modelle.has(name)) modelle.set(name, (async () => { const { GLTFLoader } = await import("three/addons/loaders/GLTFLoader.js");
      const roh = await new Promise((ok, nein) => { const id = Math.random(), z = setTimeout(() => nein(new Error("Modell „" + name + "“ kam nicht an")), 30000);
        addEventListener("message", function h(e) { if (e.source === parent && e.data?.art === "modell" && e.data.id === id) { removeEventListener("message", h); clearTimeout(z); e.data.daten ? ok(e.data.daten) : nein(new Error("Modell „" + name + "“ gibt es nicht")); } }); melden("modell", { id, name }); });
      return new GLTFLoader().parseAsync(roh, ""); })());
    return modelle.get(name).then(async g => { const { clone } = await import("three/addons/utils/SkeletonUtils.js"); const o = clone(g.scene); o.traverse(m => { if (m.isMesh) m.castShadow = m.receiveShadow = true; });
      const wr = new THREE.Group(); if (groesse) { const b = new THREE.Box3().setFromObject(o), d = b.getSize(new V3()); const f = groesse / Math.max(d.x, d.y, d.z, 1e-6); o.scale.multiplyScalar(f); const c = b.getCenter(new V3()).multiplyScalar(f); o.position.sub(c); }
      wr.add(o); wr.position.copy(v3(pos)); wr.name = name; szene.add(wr);
      if (g.animations?.length) { const mx = new THREE.AnimationMixer(o); mx.clipAction(g.animations[0]).play(); jeBild.push(dt => mx.update(dt)); wr.userData.animation = mx; } return wr; })
      .catch(e => { console.warn(e.message); melden("hinweis", { text: e.message }); return s.kiste({ groesse: groesse || 1, pos, farbe: 0xb06cff, name }); });
  };

  // ---------------- Effekte: three.quarks ----------------
  let Q = null, stapel = null; const texturen = {};
  const punktTex = art => { if (texturen[art]) return texturen[art]; const c = document.createElement("canvas"); c.width = c.height = 128; const x = c.getContext("2d");
    if (art === "wolke") { const r = zufall(5); for (let i = 0; i < 26; i++) { const a = r() * 6.28, d = r() * 30, g = x.createRadialGradient(64 + Math.cos(a) * d, 64 + Math.sin(a) * d, 0, 64 + Math.cos(a) * d, 64 + Math.sin(a) * d, 16 + r() * 18); g.addColorStop(0, "rgba(255,255,255,.2)"); g.addColorStop(1, "rgba(255,255,255,0)"); x.fillStyle = g; x.fillRect(0, 0, 128, 128); } }
    else if (art === "blatt") { x.fillStyle = "#fff"; x.fillRect(24, 40, 80, 48); }
    else if (art === "blitz") { const g = x.createRadialGradient(64, 64, 0, 64, 64, 62); for (let i = 0; i <= 10; i++) g.addColorStop(i / 10, `rgba(255,255,255,${Math.pow(1 - i / 10, 3)})`); x.fillStyle = g; x.fillRect(0, 0, 128, 128); }
    else { const g = x.createRadialGradient(64, 64, 0, 64, 64, 62); g.addColorStop(0, "#fff"); g.addColorStop(0.25, "rgba(255,255,255,.75)"); g.addColorStop(1, "rgba(255,255,255,0)"); x.fillStyle = g; x.fillRect(0, 0, 128, 128); }
    return texturen[art] = Object.assign(new THREE.CanvasTexture(c), { colorSpace: THREE.SRGBColorSpace }); };
  const quarks = () => Q || (Q = import("three.quarks").then(q => { stapel = new q.BatchedRenderer(); szene.add(stapel); return q; }));
  const teil = (q, o) => {
    const I = (a, b) => new q.IntervalValue(a, b), hell = o.hell ?? 1;
    const mat = new THREE.MeshBasicMaterial({ map: punktTex(o.bild || "punkt"), transparent: true, depthWrite: false, side: THREE.DoubleSide, blending: o.addiert === false ? THREE.NormalBlending : THREE.AdditiveBlending });
    const f = o.farben.map(([c, t]) => { const k = farbe(c); return [new q.Vector3(k.r * hell, k.g * hell, k.b * hell), t]; });
    const ps = new q.ParticleSystem({ duration: o.dauer || 0.1, looping: !!o.immer, autoDestroy: !o.immer, worldSpace: true, startLife: I(...o.leben), startSpeed: I(...o.tempo), startSize: I(...o.groesse), startRotation: I(0, 6.28), startColor: new q.ConstantColor(new q.Vector4(1, 1, 1, 1)),
      emissionOverTime: new q.ConstantValue(o.strom || 0), emissionBursts: o.stoss ? [{ time: 0, count: new q.ConstantValue(Math.round(o.stoss * (stufe === "niedrig" ? 0.5 : 1))), cycle: 1, interval: 0.01, probability: 1 }] : [],
      shape: o.kegel ? new q.ConeEmitter({ radius: o.radius || 0.1, angle: o.kegel, thickness: 1, arc: 6.283 }) : new q.SphereEmitter({ radius: o.radius || 0.2, thickness: 1, arc: 6.283 }), material: mat, renderMode: o.strich ? q.RenderMode.StretchedBillBoard : q.RenderMode.BillBoard, rendererEmitterSettings: o.strich ? { speedFactor: 0.06, lengthFactor: 1 } : undefined, renderOrder: o.addiert === false ? 1 : 2 });
    ps.addBehavior(new q.ColorOverLife(new q.Gradient(f, o.deckung || [[1, 0], [1, 0.5], [0, 1]])));
    ps.addBehavior(new q.SizeOverLife(new q.PiecewiseBezier([[new q.Bezier(...(o.wachsen || [1, 0.9, 0.5, 0.1])), 0]])));
    if (o.schwer) ps.addBehavior(new q.ApplyForce(new q.Vector3(0, -1, 0), new q.ConstantValue(o.schwer)));
    if (o.bremsen) ps.addBehavior(new q.LimitSpeedOverLife(new q.PiecewiseBezier([[new q.Bezier(o.bremsen, o.bremsen * 0.6, o.bremsen * 0.3, 0), 0]]), 0.12));
    return ps;
  };
  const FEUER = [[0xfff3c4, 0], [0xffa733, 0.35], [0xd23a10, 0.75], [0x2a0c06, 1]], RAUCH = [[0x55504c, 0], [0x2b2a2a, 1]];
  const REZEPTE = {
    explosion: (g, f) => [{ stoss: 26, leben: [0.35, 0.8], tempo: [3 * g, 9 * g], groesse: [1.2 * g, 2.8 * g], farben: f || FEUER, hell: 3, bremsen: 5 * g, bild: "wolke", wachsen: [0.4, 1, 1.2, 0.7] }, { stoss: 60, leben: [0.4, 1.3], tempo: [10 * g, 26 * g], groesse: [0.07 * g, 0.2 * g], farben: f || FEUER, hell: 6, schwer: 14, strich: true },
      { stoss: 16, leben: [1.2, 2.6], tempo: [1 * g, 4 * g], groesse: [2 * g, 4 * g], farben: RAUCH, addiert: false, bild: "wolke", bremsen: 3 * g, schwer: -1.2, wachsen: [0.4, 1, 1.5, 1.8], deckung: [[0, 0], [0.6, 0.2], [0, 1]] }, { stoss: 1, leben: [0.1, 0.16], tempo: [0, 0], groesse: [6 * g, 7 * g], farben: [[0xfff2d0, 0], [0xff9a3c, 1]], hell: 2, bild: "blitz" }],
    funken: (g, f) => [{ stoss: 34, leben: [0.25, 0.8], tempo: [4 * g, 13 * g], groesse: [0.04 * g, 0.12 * g], farben: f || [[0xfff6d8, 0], [0xffb347, 0.5], [0xff5a1f, 1]], hell: 6, schwer: 12, strich: true }],
    staub: (g, f) => [{ stoss: 14, leben: [0.5, 1.2], tempo: [0.6 * g, 2.4 * g], groesse: [0.6 * g, 1.5 * g], farben: f || [[0xb9a584, 0], [0x8d7c62, 1]], addiert: false, bild: "wolke", bremsen: 1.5 * g, wachsen: [0.4, 1, 1.3, 1.5], deckung: [[0, 0], [0.5, 0.15], [0, 1]] }],
    platsch: (g, f) => [{ stoss: 44, leben: [0.5, 1.1], tempo: [4 * g, 10 * g], groesse: [0.12 * g, 0.4 * g], farben: f || [[0xffffff, 0], [0xbfe6ee, 1]], addiert: false, kegel: 0.5, radius: 0.5 * g, schwer: 13, auf: true }],
    sammeln: (g, f) => [{ stoss: 22, leben: [0.35, 0.7], tempo: [2 * g, 5 * g], groesse: [0.12 * g, 0.3 * g], farben: f || [[0xfff7b0, 0], [0xffd23c, 1]], hell: 3, bremsen: 3 * g }],
    konfetti: (g, f) => [0xff4d6d, 0xffd23c, 0x39c5f0, 0x5be37d].map(c => ({ stoss: 22, leben: [1.4, 2.8], tempo: [6 * g, 14 * g], groesse: [0.14 * g, 0.28 * g], farben: f || [[c, 0], [c, 1]], addiert: false, bild: "blatt", kegel: 0.7, schwer: 8, auf: true, wachsen: [1, 1, 1, 0.8] })),
    feuer: (g, f) => [{ immer: true, dauer: 1, strom: 34, leben: [0.4, 0.95], tempo: [1.6 * g, 3.4 * g], groesse: [0.6 * g, 1.3 * g], farben: f || FEUER, hell: 2.4, kegel: 0.25, radius: 0.3 * g, bild: "wolke", auf: true, wachsen: [0.6, 1, 0.7, 0.1] }],
    rauch: (g, f) => [{ immer: true, dauer: 1, strom: 12, leben: [1.6, 3.2], tempo: [0.9 * g, 2 * g], groesse: [0.9 * g, 1.8 * g], farben: f || RAUCH, addiert: false, kegel: 0.22, radius: 0.3 * g, bild: "wolke", auf: true, wachsen: [0.4, 1, 1.5, 2], deckung: [[0, 0], [0.55, 0.2], [0, 1]] }],
    spur: (g, f) => [{ immer: true, dauer: 1, strom: 60, leben: [0.25, 0.6], tempo: [0, 0.4 * g], groesse: [0.3 * g, 0.6 * g], farben: f || [[0xa8ecff, 0], [0x2a7bff, 1]], hell: 2.5, radius: 0.08 * g }],
  };
  // Einmalig: explosion, funken, staub, platsch, sammeln, konfetti. Dauerhaft (an ein Objekt gehängt): feuer, rauch, spur
  s.effekt = (name, wo = [0, 0, 0], { groesse = 1, farbe: fb = null, laut = true } = {}) => {
    const rez = REZEPTE[name] || REZEPTE.funken, an = wo?.isObject3D ? wo : wo?.mesh || null, griff = { teile: [], aus() { griff.zu = true; griff.teile.forEach(p => { p.emissionOverTime = { type: "value", genValue: () => 0, startGen() {} }; setTimeout(() => { p.emitter.parent?.remove(p.emitter); p.dispose?.(); }, 4000); }); } };
    const ort = an ? null : v3(wo);
    quarks().then(q => { if (griff.zu) return; for (const o of rez(klemme(zahl(groesse, 1), 0.05, 40), fb ? [[0xffffff, 0], [fb, 0.4], [fb, 1]] : null)) { const p = teil(q, o); if (o.auf) p.emitter.rotation.x = -Math.PI / 2; an ? an.add(p.emitter) : (p.emitter.position.copy(ort), szene.add(p.emitter)); stapel.addSystem(p); griff.teile.push(p); } });
    const klang = { explosion: "explosion", platsch: "platsch", sammeln: "sammeln" }[name]; if (klang && laut) s.ton(klang, { pos: an ? an.getWorldPosition(new V3()) : ort });
    if (name === "explosion") s.wackeln(Math.min(1, 0.35 * groesse), an ? an.getWorldPosition(new V3()) : ort);
    return griff;
  };
  let wack = 0; s.wackeln = (st = 0.4, ort = null) => { wack = Math.max(wack, st * (ort ? klemme(1 - v3(ort).distanceTo(kamera.position) / 120, 0, 1) : 1)); };

  // ---------------- Himmel: three-geospatial (hoch) oder Himmel aus three.js ----------------
  const pmrem = new THREE.PMREMGenerator(renderer); let umg = null, luft = null, himmelObj = null, uhr = 14, himmelOpt = {};
  const lichtNachUhr = () => { sonnenDir.copy(sonnenRichtung(uhr)); const h = sonnenDir.y, tag = THREE.MathUtils.smoothstep(h, -0.1, 0.3);
    if (h < -0.05) sonnenDir.set(-sonnenDir.x, Math.max(0.35, -h), sonnenDir.z).normalize();       // nachts leuchtet der Mond
    sonne.color.set(0xffffff).lerp(farbe(0xff8a3c), 1 - THREE.MathUtils.smoothstep(h, 0.02, 0.4)); if (h < -0.05) sonne.color.set(0x9db8ff);
    sonne.intensity = h < -0.05 ? 2 : 0.4 + 2.5 * THREE.MathUtils.smoothstep(h, -0.05, 0.3); himmelLicht.intensity = 1.9 - 1.48 * tag; himmelLicht.color.copy(NACHT).lerp(farbe(0xbfdcff), tag); };
  s.himmel = async ({ uhrzeit = 14, wolken = 0.4, nebel = 0.3, sterne = true } = {}) => {
    uhr = klemme(zahl(uhrzeit, 14), 0, 24); himmelOpt = { wolken: klemme(zahl(wolken, 0.4), 0, 1), nebel: klemme(zahl(nebel, 0.3), 0, 1) }; lichtNachUhr();
    const { Sky } = await import("three/addons/objects/Sky.js"), nacht = sonnenRichtung(uhr).y < -0.05;
    if (himmelObj) szene.remove(himmelObj);
    const sky = new Sky(); sky.scale.setScalar(kamera.far * 0.95); const u = sky.material.uniforms; const echt = sonnenRichtung(uhr); u.sunPosition.value.copy(echt); u.turbidity.value = 4; u.rayleigh.value = nacht ? 0.35 : 1.6 + (1 - Math.max(0, echt.y)) * 1.2; u.mieCoefficient.value = 0.004; u.mieDirectionalG.value = 0.8;
    if (u.cloudCoverage) { u.cloudCoverage.value = himmelOpt.wolken; u.cloudDensity.value = 0.45; }
    himmelObj = new THREE.Group(); himmelObj.add(sky); himmelObj.userData.sky = sky;
    if (sterne && echt.y < 0.08) { const r = zufall(3), p = []; for (let i = 0; i < 1800; i++) { const v = new V3(r() * 2 - 1, r() * 0.95 + 0.02, r() * 2 - 1).normalize().multiplyScalar(kamera.far * 0.9); p.push(v.x, v.y, v.z); }
      const g = new THREE.BufferGeometry().setAttribute("position", new THREE.Float32BufferAttribute(p, 3)); himmelObj.add(new THREE.Points(g, new THREE.PointsMaterial({ color: 0xdfe9ff, size: 1.7, sizeAttenuation: false, transparent: true, opacity: klemme(0.4 - echt.y * 4, 0, 0.95), fog: false, depthWrite: false }))); }
    himmelObj.traverse(o => { o.frustumCulled = false; }); szene.add(himmelObj);
    const alt = renderer.toneMapping; renderer.toneMapping = THREE.NoToneMapping; const nur = new THREE.Scene(), kopie = new Sky(); kopie.scale.setScalar(100); for (const k in u) if (kopie.material.uniforms[k]) kopie.material.uniforms[k].value = u[k].value; if (kopie.material.uniforms.showSunDisc) kopie.material.uniforms.showSunDisc.value = 0; nur.add(kopie);
    umg?.dispose(); umg = pmrem.fromScene(nur, 0, 0.1, 200); szene.environment = umg.texture; szene.environmentIntensity = nacht ? 1 : 0.28; renderer.toneMapping = alt;
    const hf = farbe(0x070d1e).lerp(farbe(0xa9c4dc), THREE.MathUtils.smoothstep(echt.y, -0.08, 0.35)); if (echt.y > -0.08 && echt.y < 0.3) hf.lerp(farbe(0xd99a6c), 0.45 * (1 - Math.abs(echt.y - 0.08) / 0.24));
    szene.fog = himmelOpt.nebel > 0 && !luft ? new THREE.FogExp2(hf, himmelOpt.nebel * 0.0022) : null; szene.background = nacht ? farbe(0x070d1e) : null; sky.visible = !nacht;
    if (stufe === "hoch" && !nacht && !luft) { try { await geospatial(); } catch (e) { console.warn("three-geospatial: " + e.message); melden("hinweis", { text: "Einfacher Himmel statt echter Wolken: " + e.message }); luft = null; } kinoBauen(); }
    if (luft) { luft.setzen(); sky.visible = false; szene.fog = null; }
  };
  s.uhrzeit = z => { uhr = klemme(zahl(z, 14), 0, 24); return s.himmel({ ...himmelOpt, uhrzeit: uhr }); };
  async function geospatial() {
    const [A, C, G] = await Promise.all([import("@takram/three-atmosphere"), import("@takram/three-clouds"), import("@takram/three-geospatial")]);
    if (!renderer.capabilities.isWebGL2) throw new Error("WebGL 2 fehlt");
    const tx = await new A.PrecomputedTexturesLoader().setType(renderer).loadAsync(LIB + "luft");
    const ecef = new G.Geodetic(THREE.MathUtils.degToRad(10), THREE.MathUtils.degToRad(48), 120).toECEF(new V3()), M = new THREE.Matrix4(); G.Ellipsoid.WGS84.getNorthUpEastFrame(ecef, M);
    const drehen = new THREE.Matrix4().makeRotationY(-Math.PI / 2); M.multiply(drehen);
    const ape = new A.AerialPerspectiveEffect(kamera, { sky: true, sun: true, moon: false, ground: true, correctGeometricError: false }); Object.assign(ape, tx); ape.worldToECEFMatrix.copy(M);
    const cl = new C.CloudsEffect(kamera); Object.assign(cl, tx); cl.worldToECEFMatrix.copy(M); cl.qualityPreset = "low"; cl.localWeatherVelocity.set(0.001, 0);
    const T3 = (datei, n) => new G.DataTextureLoader(THREE.Data3DTexture, G.parseUint8Array, { width: n, height: n, depth: n, format: THREE.RedFormat, minFilter: THREE.LinearFilter, magFilter: THREE.LinearFilter, wrapS: THREE.RepeatWrapping, wrapT: THREE.RepeatWrapping, wrapR: THREE.RepeatWrapping, colorSpace: THREE.NoColorSpace }).loadAsync(LIB + "wolken/" + datei);
    const T2 = datei => new THREE.TextureLoader().loadAsync(LIB + "wolken/" + datei).then(t => Object.assign(t, { minFilter: THREE.LinearMipMapLinearFilter, magFilter: THREE.LinearFilter, wrapS: THREE.RepeatWrapping, wrapT: THREE.RepeatWrapping, colorSpace: THREE.NoColorSpace, needsUpdate: true }));
    const stbn = await new G.STBNLoader().loadAsync(LIB + "wolken/stbn.bin").catch(() => { const d = new Uint8Array(128 * 128 * 64); for (let i = 0; i < d.length; i++) d[i] = Math.random() * 256; return Object.assign(new THREE.Data3DTexture(d, 128, 128, 64), { format: THREE.RedFormat, wrapS: THREE.RepeatWrapping, wrapT: THREE.RepeatWrapping, wrapR: THREE.RepeatWrapping, needsUpdate: true }); });
    [cl.localWeatherTexture, cl.turbulenceTexture, cl.shapeTexture, cl.shapeDetailTexture] = await Promise.all([T2("local_weather.png"), T2("turbulence.png"), T3("shape.bin", 128), T3("shape_detail.bin", 32)]);
    cl.stbnTexture = ape.stbnTexture = stbn;
    const richt = new V3(), nur3 = new THREE.Matrix3().setFromMatrix4(M);
    luft = { ape, cl, mit: true, setzen() { richt.copy(sonnenRichtung(uhr)).applyMatrix3(nur3).normalize(); ape.sunDirection.copy(richt); cl.sunDirection.copy(richt); cl.coverage = 0.12 + himmelOpt.wolken * 0.42; luft.mit = himmelOpt.wolken > 0.02; },
      bild() { ape.overlay = luft.mit ? cl.atmosphereOverlay : null; ape.shadow = luft.mit ? cl.atmosphereShadow : null; ape.shadowLength = luft.mit ? cl.atmosphereShadowLength : null; } };
    luft.setzen();
  }

  // ---------------- Kino-Look: postprocessing ----------------
  let komp = null, P = null, kinoOpt = null, bauNr = 0;
  s.kino = (o = {}) => { kinoOpt = o === false ? false : { glanz: 0.6, vignette: 0.35, koernung: 0, strahlen: 0, tiefe: 0, saettigung: 0.05, ...o }; return kinoBauen(); };
  async function kinoBauen() {
    const nr = ++bauNr; if (stufe === "niedrig" || (!kinoOpt && !luft)) { komp?.dispose(); komp = null; return; }
    P ||= await import("postprocessing"); if (nr !== bauNr) return; const k = kinoOpt || {}, c = new P.EffectComposer(renderer, { frameBufferType: THREE.HalfFloatType, multisampling: 0 });
    c.addPass(new P.RenderPass(szene, kamera));
    if (luft) { // Die Atmosphäre rechnet in echter Leuchtdichte: das Bild davor verkleinern, danach wieder anheben. So bleiben alle Farben im Spiel normal.
      const mal = f => new P.Effect("Helligkeit" + (f > 1 ? "Auf" : "Ab"), `void mainImage(const in vec4 i,const in vec2 uv,out vec4 o){o=vec4(i.rgb*${f.toFixed(5)},i.a);}`, { blendFunction: P.BlendFunction.SRC });
      if (luft.mit) c.addPass(new P.EffectPass(kamera, luft.cl)); for (const x of [mal(1 / HELL), luft.ape]) c.addPass(new P.EffectPass(kamera, x));   // einzeln: EffectPass sortiert Effekte um
      c.addPass(new P.EffectPass(kamera, mal(HELL))); }
    const e = [];
    if (k.strahlen > 0) { const sb = new THREE.Mesh(new THREE.SphereGeometry(kamera.far * 0.018, 16, 12), new THREE.MeshBasicMaterial({ color: 0xfff0d0, fog: false, depthWrite: false, transparent: true })); sb.frustumCulled = false; s._sonnenball?.parent?.remove(s._sonnenball); s._sonnenball = sb; szene.add(sb);
      e.push(new P.GodRaysEffect(kamera, sb, { samples: 40, density: 0.95, decay: 0.93, weight: 0.35 * k.strahlen, exposure: 0.5, resolutionScale: 0.5, blur: true })); }
    if (k.tiefe > 0) e.push(new P.DepthOfFieldEffect(kamera, { worldFocusDistance: zahl(k.schaerfeBei, 12), worldFocusRange: 14, bokehScale: 3 * k.tiefe, resolutionScale: 0.5 }));
    if (k.glanz > 0) e.push(new P.BloomEffect({ mipmapBlur: true, intensity: k.glanz, luminanceThreshold: 1, luminanceSmoothing: 0.25, radius: 0.75 }));
    for (const x of e) c.addPass(new P.EffectPass(kamera, x));
    const b = [new P.ToneMappingEffect({ mode: P.ToneMappingMode.NEUTRAL })]; if (k.saettigung) b.push(new P.HueSaturationEffect({ saturation: klemme(k.saettigung, -1, 1) })); if (k.vignette > 0) b.push(new P.VignetteEffect({ offset: 0.25, darkness: k.vignette }));
    if (k.koernung > 0) { const n = new P.NoiseEffect({ premultiply: true }); n.blendMode.opacity.value = k.koernung; b.push(n); }
    c.addPass(new P.EffectPass(kamera, ...b)); c.addPass(new P.EffectPass(kamera, new P.SMAAEffect({ preset: stufe === "hoch" ? P.SMAAPreset.HIGH : P.SMAAPreset.LOW }))); c.setSize(innerWidth, innerHeight); komp?.dispose(); komp = c;
  }

  // ---------------- Kamera ----------------
  let gieren = 0, nicken = 0.35, folge = null;
  // Kamera folgt einem Objekt. art: "hinten" (dreht mit), "frei" (mit Maus/Finger drehen), "oben", "seite"
  s.folgen = (ziel, { abstand = 9, hoehe = 3.5, art = "hinten", weich = 5, blick = 1.2 } = {}) => { folge = ziel ? { ziel: ziel.mesh || ziel, abstand, hoehe, art, weich, blick, neu: true } : null; verfolgt = folge?.ziel || null; };
  s.schattenBei = o => { verfolgt = o?.mesh || o; };
  const kameraSchritt = dt => {
    if (!folge) return; const z = folge.ziel.getWorldPosition(new V3()), w = new V3();
    if (folge.art === "oben") w.set(z.x, z.y + folge.abstand + folge.hoehe, z.z + folge.abstand * 0.35);
    else if (folge.art === "seite") w.set(z.x, z.y + folge.hoehe, z.z + folge.abstand);
    else if (folge.art === "frei") { gieren -= zeiger.dx * 0.005; nicken = klemme(nicken + zeiger.dy * 0.004, -0.25, 1.35); const r = folge.abstand; w.set(z.x + Math.sin(gieren) * Math.cos(nicken) * r, z.y + folge.blick + Math.sin(nicken) * r, z.z + Math.cos(gieren) * Math.cos(nicken) * r); }
    else { const v = new V3(0, 0, 1).applyQuaternion(folge.ziel.getWorldQuaternion(new THREE.Quaternion())).setY(0); if (v.lengthSq() < 1e-4) v.set(0, 0, 1); w.copy(z).addScaledVector(v.normalize(), folge.abstand); w.y += folge.hoehe; }
    if (folge.neu || folge.art === "frei") kamera.position.copy(w); else kamera.position.lerp(w, 1 - Math.exp(-folge.weich * dt)); folge.neu = false; kamera.lookAt(z.x, z.y + folge.blick, z.z);
  };

  // ---------------- Ablauf ----------------
  s.jedesBild = fn => { jeBild.push(fn); return () => { const i = jeBild.indexOf(fn); if (i >= 0) jeBild.splice(i, 1); }; };
  s.nach = (sek, fn) => { const t = s.zeit + sek, ab = s.jedesBild(() => { if (s.zeit >= t) { ab(); fn(); } }); return ab; };
  s.alle = (sek, fn) => { let t = s.zeit + sek; return s.jedesBild(() => { if (s.zeit >= t) { t = s.zeit + sek; fn(); } }); };
  const physik = dt => {
    rest = Math.min(rest + dt, 0.1); const h = 1 / 60; welt.timestep = h;
    while (rest >= h) { rest -= h; for (const f of figuren) f.schritt(h); for (const a of autos) if (!a.weg) a.schritt(h);
      for (const k of koerper) if (k.art === "kinematisch" && !k.weg) { k.body.setNextKinematicTranslation(k.mesh.position); k.body.setNextKinematicRotation(k.mesh.quaternion); }
      welt.step(schlange); schlange.drainCollisionEvents((x, y, an) => { if (!an) return; const a = proHandle.get(x), b = proHandle.get(y); if (a && b && !a.weg && !b.weg) for (const f of beiTreffer) { f(a, b); if (a.weg || b.weg) break; } }); wegRaeumen(); }
    for (const k of koerper) if (k.art === "dynamisch" || k.art === "auto") { k.mesh.position.copy(k.body.translation()); k.mesh.quaternion.copy(k.body.rotation()); }
    for (const f of figuren) f.mesh.position.copy(f.body.translation());
  };
  const wegRaeumen = () => { for (const k of wegListe.splice(0)) { proHandle.delete(k.collider.handle); const i = koerper.indexOf(k); if (i >= 0) koerper.splice(i, 1); const j = figuren.indexOf(k); if (j >= 0) figuren.splice(j, 1); welt.removeRigidBody(k.body); } };
  const padLesen = () => { const g = navigator.getGamepads?.()?.find?.(x => x); if (!g) { pad = null; return; } const t = v => (Math.abs(v) < 0.15 ? 0 : v); pad = { x: t(g.axes[0]), y: -t(g.axes[1]) }; zeiger.dx += t(g.axes[2] || 0) * 9; zeiger.dy += t(g.axes[3] || 0) * 9;
    [["Space", 0], ["KeyE", 2], ["ShiftLeft", 5], ["KeyF", 7]].forEach(([c, i]) => { const an = g.buttons[i]?.pressed; if (an && !padAlt[c]) runter(c); else if (!an && padAlt[c]) tasten.delete(c); padAlt[c] = an; }); }, padAlt = {};
  let letzte = performance.now(), bilder = 0, langsam = 0, fehler = 0, messAb = performance.now(), messN = 0;
  function bild(jetzt) {
    requestAnimationFrame(bild); const roh = (jetzt - letzte) / 1000; letzte = jetzt; const dt = klemme(roh, 0.0001, 0.05);
    try {
      try { padLesen(); } catch { /* Gamepads im Rahmen gesperrt */ }
      if (s.laeuft) { s.zeit += dt; if (welt) physik(dt); for (const f of [...jeBild]) f(dt, s.zeit); kameraSchritt(dt); if (stapel) stapel.update(dt); }
      const u = himmelObj?.userData.sky.material.uniforms; if (u?.time) u.time.value = s.zeit; if (himmelObj) himmelObj.position.copy(kamera.position);
      const m = verfolgt?.getWorldPosition(new V3()) || kamera.position; sonne.target.position.copy(m); sonne.position.copy(m).addScaledVector(sonnenDir, 250);
      if (s._sonnenball) { s._sonnenball.position.copy(kamera.position).addScaledVector(sonnenRichtung(uhr), kamera.far * 0.85); s._sonnenball.updateMatrixWorld(); }
      if (meldAb && jetzt > meldAb) { elM.style.opacity = 0; meldAb = 0; }
      const kp = kamera.position.clone(); if (wack > 0.003) { kamera.position.x += (Math.random() - 0.5) * wack; kamera.position.y += (Math.random() - 0.5) * wack; wack *= Math.exp(-5 * dt); }
      if (komp) { luft?.bild(); komp.render(dt); } else renderer.render(szene, kamera);
      kamera.position.copy(kp); bilder++; fehler = 0;
    } catch (e) { if (++fehler < 4) melden("fehler", { text: String(e?.stack || e).slice(0, 1500) }); if (fehler === 60) { s.laeuft = false; tafelZeigen("Fehler im Spiel", String(e?.message || e), "Nochmal", () => melden("neustart")); } }
    neu.clear(); zeiger.dx = zeiger.dy = 0; zeiger.klick = false;
    messN++; if (jetzt - messAb > 1500) { const fps = messN * 1000 / (jetzt - messAb); messAb = jetzt; messN = 0; s.fps = Math.round(fps); if (bilder < 5000) melden("stand", { fps: s.fps, bilder, stufe }); if (s.laeuft && !document.hidden) langsam = fps < 34 ? langsam + 1 : Math.max(0, langsam - 1); if (langsam >= 3 && !window.__SPIEL_STUFE) { langsam = 0; sparen(); } }
  }
  let sparNr = 0;   // zu langsam: erst weniger Bildpunkte, dann einfacherer Himmel, zuletzt ohne Nachbearbeitung
  const sparen = () => { sparNr++; if (sparNr === 1) renderer.setPixelRatio(Math.min(1, devicePixelRatio)); else if (luft) { luft = null; stufe = s.stufe = "mittel"; himmelObj.userData.sky.visible = true; s.himmel({ ...himmelOpt, uhrzeit: uhr }); kinoBauen(); } else if (sparNr < 5) renderer.setPixelRatio(0.75); else if (sparNr === 5) { stufe = s.stufe = "niedrig"; renderer.shadowMap.enabled = false; kinoBauen(); } groesse(); };
  const groesse = () => { const w = Math.max(1, innerWidth), h = Math.max(1, innerHeight); renderer.setSize(w, h); komp?.setSize(w, h); kamera.aspect = w / h; kamera.updateProjectionMatrix(); };
  addEventListener("resize", groesse);
  addEventListener("message", e => { if (e.source !== parent) return; const d = e.data || {}; if (d.art === "stumm") { stumm = !!d.an; hl?.Howler.mute(stumm); } else if (d.art === "pause") s.pause(); });

  // Am Ende aufrufen: zeigt den Startbildschirm und legt los
  s.los = async () => { groesse(); melden("bereit", { stufe }); requestAnimationFrame(bild); const an = () => { s.laeuft = true; };
    if (PROBE) { an(); probe(); } else tafelZeigen(opt.titel || "Spiel", [opt.text, STEUER].filter(Boolean).join("\n\n"), "Los", an); };
  function probe() { const plan = [["KeyW"], ["KeyW", "KeyD"], ["KeyS"], ["Space"], ["KeyS", "KeyA"], ["KeyE", "KeyF"], ["Enter"], ["KeyW", "Space"], ["KeyS"]]; let i = 0; setInterval(() => { tasten.clear(); if (!s.laeuft) return; for (const c of plan[i++ % plan.length]) runter(c); if (i % 3 === 0) { zeiger.klick = zeiger.unten = true; zeiger.dx = 25; } else zeiger.unten = false; }, 450); }
  return s;
}
