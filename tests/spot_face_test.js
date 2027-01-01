// Echo Spot: Zifferblatt (SPOTFACE.html) und Tasten (kurz/lang/doppelt -> Aktion) ohne Browser prüfen.
// Aufruf: node tests/spot_face_test.js
const fs = require("fs"), path = require("path");
const s = fs.readFileSync(path.join(__dirname, "..", "server", "hud", "index.html"), "utf8");
const fehler = [], ok = (c, m) => { if (!c) fehler.push(m); };
// --- kleine Attrappen für Browser und HUD ---
function escapeHtml(x) { return x.replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c])); }
const vol = [], said = [], listened = [];
const el = () => ({ hidden: true, innerHTML: "", addEventListener() {}, classList: { contains: () => false } });
const faceEl = el();
global.window = { jarvisListen: () => listened.push(1) };
global.JarvisApp = window.JarvisApp = { api: () => 18, keys() {}, volume: d => vol.push(d) };
global.document = { body: { classList: { contains: c => c === "rund" }, append() {} }, querySelector: () => null, createElement: t => t === "template" ? { set innerHTML(h) { this.h = h; }, content: { firstElementChild: null } } : (faceEl.created = true, faceEl), replaceChildren() {} };
global.$ = q => (q === "#spot-face" && faceEl.created ? faceEl : null);
faceEl.created = false;
global.localStorage = { getItem: () => null };
global.addEventListener = () => {};
global.onServerEvent = () => {};
global.send = t => said.push(t);
const STD = { start: "zifferblatt", tippen: "jarvis", karussell: false,
  reihenfolge: ["gruss", "uhr", "zone", "datum", "woche", "countdown", "wetter", "mond", "ha", "termine", "aufgaben", "text", "spruch", "jahr", "meldung", "kreis"], farbe: "", text_farbe: "",
  hintergrund: "verlauf", hintergrund_farbe: "#061018", schrift: "standard", schrift_groesse: 100, helligkeit: 100, animation: true, pixel_schutz: true,
  rand: "aus", rand_dicke: 4, uhr: "digital", uhr_stil: "duenn", uhr_groesse: 100, uhr_12h: false, sekunden: false, blinken: false, analog_stil: "striche",
  zeiger_farbe: "", datum: true, datum_format: "lang", kw: false, gruss: false, gruss_name: "", countdown_name: "", countdown_datum: "", text: "",
  wetter: true, wetter_details: "normal", wetter_ort: false, termine: true, termine_anzahl: 3, termine_tage: 3, termine_ort: false, termine_countdown: true,
  termine_ganztags: true, aufgaben: false, aufgaben_anzahl: 3, meldungen: true, meldung_min: 360, kreis: true, kreis_groesse: 100, kreis_puls: true,
  ha: [], ha_namen: true, nacht: true, nacht_von: "22:00", nacht_bis: "07:00", nacht_farbe: "rot", nacht_helligkeit: 40, nacht_nur_uhr: true, nacht_schwarz: false };
const cfg = { ansicht: { ...STD, termine_anzahl: 2, aufgaben: true, ha: ["sensor.t"], farbe: "#ff0000", termine_countdown: false },
  tasten: { laut_kurz: "lauter", laut_lang: "sprechen", laut_doppelt: "ansicht", leise_kurz: "leiser", leise_lang: "stumm", leise_doppelt: "nichts",
    mute_kurz: "stumm", mute_lang: "befehl:Mach das Licht aus", mute_doppelt: "nichts" } };
const face = { wetter: { temp: 7, desc: "bewölkt", icon: "☁", min: 2, max: 8 }, termine: [{ title: "Zahnarzt", start: "2026-12-19T09:30:00+01:00" }, { title: "B" }, { title: "C" }],
  aufgaben: ["Müll raus"], ha: [{ name: "Wohnzimmer", wert: "21.5 °C" }] };
const geholt = [];
global.gemessenerOrt = () => ({ latitude: 48.1, longitude: 11.5 });
global.fetch = async u => (geholt.push(u), { json: async () => (u.includes("ansicht") ? cfg : face) });
const a = s.indexOf("const SPOTFACE = (() => {"), b = s.indexOf("})();", a) + 5;
ok(a > 0, "Modul SPOTFACE gefunden");
global.setTimeout = global.setTimeout; // echte Zeitgeber
eval(s.slice(a, b).replace("const SPOTFACE", "global.SPOTFACE"));
const tag = new Date(2026, 11, 19, 14, 5, 9), nacht = new Date(2026, 11, 19, 23, 10);
const txt = x => x.replace(/<[^>]+>/g, " ").replace(/\s+/g, " ");
const h = SPOTFACE.html(cfg.ansicht, face, tag, true), t = txt(h);
ok(t.includes("14 : 05") && !t.includes(":09"), "Digitaluhr ohne Sekunden: " + t.slice(0, 120));
ok(t.includes("Samstag") && t.includes("Dezember"), "Datum deutsch");
ok(t.includes("7°") && t.includes("bewölkt") && t.includes("2–8°"), "Wetter");
ok(t.includes("Zahnarzt") && t.includes(" B ") && !t.includes(" C "), "Termine auf Anzahl 2 begrenzt: " + t);
ok(t.includes("Müll raus") && t.includes("21.5 °C") && t.includes("Wohnzimmer"), "Aufgaben + HA-Werte");
ok(h.includes("--sf-acc:#ff0000") && h.includes("sf-kreis") && !h.includes("sf-nacht"), "Farbe + Kreis, tagsüber kein Nachtmodus");
const hn = SPOTFACE.html(cfg.ansicht, face, nacht, true);
ok(hn.includes("sf-nacht sf-nacht-rot") && !hn.includes("Zahnarzt") && hn.includes("--sf-hell:0.4"), "Nacht 22–7 Uhr: rot, nur Uhr, gedimmt");
ok(SPOTFACE.html({ ...cfg.ansicht, nacht_nur_uhr: false }, face, nacht, true).includes("Zahnarzt"), "Nacht ohne „nur Uhr“ zeigt alles");
const r1 = SPOTFACE.html({ ...cfg.ansicht, rand: "minuten" }, face, tag, true, 0, true);
ok(r1.includes("sf-eckig") && r1.includes('viewBox="0 0 75 100"') && !r1.includes("<circle"), "Rabbit R1: eckiges Zifferblatt mit eckigem Rand");
ok(!SPOTFACE.html({ ...cfg.ansicht, rand: "minuten" }, face, tag, true).includes("sf-eckig"), "Echo Spot bleibt rund");
const an = SPOTFACE.html({ ...cfg.ansicht, uhr: "analog", sekunden: true, analog_stil: "roemisch" }, face, tag, true);
ok(an.includes("sf-analog") && an.includes("sf-s") && an.includes(">XII<"), "Analoguhr römisch mit Sekundenzeiger");
ok(txt(SPOTFACE.html({ ...STD, uhr: "wort" }, {}, new Date(2026, 11, 19, 14, 33), true)).includes("Es ist fünf nach halb drei"), "Wortuhr 14:33");
ok(txt(SPOTFACE.html({ ...STD, uhr: "wort" }, {}, new Date(2026, 11, 19, 0, 59), true)).includes("Es ist ein Uhr"), "Wortuhr 0:59 = ein Uhr");
ok(txt(SPOTFACE.html({ ...STD, uhr_12h: true }, {}, new Date(2026, 11, 19, 15, 7), true)).includes("3 : 07 PM"), "12-Stunden-Format");
ok(txt(SPOTFACE.html({ ...STD, datum_format: "zahl", kw: true }, {}, tag, true)).includes("19.12.2026 · KW 51"), "Datum als Zahl + KW");
ok(txt(SPOTFACE.html({ ...STD, gruss: true, gruss_name: "Sven" }, {}, new Date(2026, 11, 19, 8, 0), true)).includes("Guten Morgen, Sven"), "Begrüßung mit Name");
ok(txt(SPOTFACE.html({ ...STD, countdown_name: "Weihnachten", countdown_datum: "2026-12-24" }, {}, tag, true)).includes("Noch 5 Tage bis Weihnachten"), "Countdown");
ok(txt(SPOTFACE.html({ ...STD, text: "Müll Dienstag" }, {}, tag, true)).includes("Müll Dienstag"), "Eigener Text");
ok(txt(SPOTFACE.html({ ...STD, wetter_details: "voll", wetter_ort: true }, { wetter: { ...face.wetter, feel: 4, wind: 12, rain: 30, place: "Kiel" } }, tag, true)).includes("gefühlt 4° · Wind 12 km/h · Regen 30 %"), "Wetter voll");
ok(txt(SPOTFACE.html({ ...STD, termine_countdown: true }, { termine: [{ title: "Call", start: new Date(tag.getTime() + 20 * 60e3).toISOString() }] }, tag, true)).includes("in 20 Min Call"), "Termin-Countdown");
const ord = txt(SPOTFACE.html({ ...STD, reihenfolge: ["wetter", "uhr"] }, face, tag, true));
ok(ord.indexOf("bewölkt") < ord.indexOf("14 : 05"), "Reihenfolge: Wetter vor Uhr");
const k0 = SPOTFACE.html({ ...STD, karussell: true, aufgaben: true }, face, tag, true, 0), k1 = SPOTFACE.html({ ...STD, karussell: true }, face, tag, true, 1);
ok(k0.includes("sf-zeit") && !k0.includes("Zahnarzt") && k0.includes("sf-dots") && k1.includes("sf-mini") && !k1.includes("sf-zeit"), "Karussell: Seite 1 Uhr, Seite 2 Baustein mit kleiner Uhr");
ok(SPOTFACE.html({ ...STD, rand: "sekunden" }, {}, tag, true).includes("sf-ring-sekunden"), "Leuchtring");
const st = SPOTFACE.html({ ...STD, hintergrund: "sterne", schrift: "mono", uhr_stil: "segment", helligkeit: 60, animation: false }, {}, tag, true);
ok(["sf-bg-sterne", "sf-font-mono", "sf-st-segment", "sf-noanim", "--sf-hell:0.6"].every(c => st.includes(c)), "Hintergrund, Schrift, Stil, Helligkeit, Animation aus");
const leer = SPOTFACE.html({ ...STD, uhr: "aus", termine: false, datum: false, wetter: false, kreis: false }, face, tag, true);
ok(!leer.includes("sf-zeit") && !leer.includes("Zahnarzt") && !leer.includes("class=\"sf-kreis"), "ausgeschaltete Teile fehlen: " + leer);
ok(SPOTFACE.html({ ...STD }, { ha: [{ name: "<b>x</b>", wert: "1" }] }, tag, true).includes("&lt;b&gt;x"), "HA-Namen werden escaped");
// --- über 100 Einstellungen: Stichproben ---
const Z = x => txt(SPOTFACE.html({ ...STD, ...x }, face, tag, true));
ok(Z({ uhr_fuehrende_null: false }).includes("14 : 05") && txt(SPOTFACE.html({ ...STD, uhr_fuehrende_null: false }, {}, new Date(2026, 11, 19, 7, 5), true)).includes("7 : 05"), "ohne führende Null");
ok(/New York \d\d:\d\d/.test(Z({ zone: "America/New_York", zone_name: "New York" })), "2. Zeitzone: " + Z({ zone: "America/New_York", zone_name: "New York" }));
ok(SPOTFACE.html({ ...STD, woche: true }, {}, tag, true).includes('<span class="on">Sa</span>'), "Wochentage-Leiste, Samstag markiert");
ok(/Vollmond|zunehmend|abnehmend|Neumond|Viertel/.test(Z({ mond: true })), "Mondphase");
ok(Z({ jahr: true }).includes("Tag 353 von 365"), "Jahresfortschritt: " + Z({ jahr: true }));
ok(/„.+“/.test(Z({ spruch: true })), "Spruch des Tages");
ok(Z({ wetter_einheit: "f" }).includes("45°") && Z({ wetter_feuchte: true, wetter_details: "kurz" }) !== "", "Fahrenheit");
ok(Z({ termine_zeichen: 10, termine_anzahl: 1 }).includes("Zahnarzt") && txt(SPOTFACE.html({ ...STD, termine_zeichen: 10 }, { termine: [{ title: "Sehr langer Termin-Titel", start: tag.toISOString() }] }, tag, true)).includes("Sehr lang…"), "Titel kürzen");
const hb = SPOTFACE.html({ ...STD, datum_farbe: "#00ff00", datum_groesse: 150 }, {}, tag, true);
ok(hb.includes('class="sf-b sf-b-datum" style="color:#00ff00;--sf-acc:#00ff00;font-size:1.5em"'), "Farbe + Größe je Baustein");
ok(SPOTFACE.html({ ...STD, hintergrund: "bild", hintergrund_bild: "https://x.de/a.jpg", hintergrund_abdunkeln: 50 }, {}, tag, true).includes("url('https://x.de/a.jpg')") &&
   !SPOTFACE.html({ ...STD, hintergrund: "bild", hintergrund_bild: "https://x.de/a.jpg');x:url('" }, {}, tag, true).includes("url("), "Hintergrundbild nur sicherer Link");
const so = new Date(2026, 11, 20, 8, 0);  // Sonntag 8 Uhr: Nacht bis 9 am Wochenende
ok(SPOTFACE.html({ ...STD, nacht_bis: "07:00", nacht_wochenende_bis: "09:00" }, {}, so, true).includes("sf-nacht") &&
   !SPOTFACE.html({ ...STD, nacht_bis: "07:00", nacht_wochenende_bis: "09:00" }, {}, new Date(2026, 11, 21, 8, 0), true).includes("sf-nacht"), "Wochenende länger Nacht");
ok(SPOTFACE.html({ ...STD, nacht_uhr_groesse: 160 }, {}, nacht, true).includes("--sf-uhr:1.6"), "Uhr-Größe nachts");
ok(SPOTFACE.html({ ...STD, tageszeit_farbe: true, farbe: "#000000" }, {}, new Date(2026, 11, 19, 8, 0), true).includes("--sf-acc:#ffb347"), "Farbe nach Tageszeit");
const ka = SPOTFACE.html({ ...STD, kreis_stil: "welle", kreis_farbe: "#123456", kreis_leuchten: false }, {}, tag, true);
ok(ka.includes("sf-k-welle") && ka.includes("--sf-acc:#123456") && ka.includes("sf-nolicht"), "Kreis-Stil, Farbe, ohne Leuchten");
const an2 = SPOTFACE.html({ ...STD, uhr: "analog", analog_rahmen: true, analog_datum: true, zeiger_stil: "breit" }, {}, tag, true);
ok(an2.includes("sf-rahmen") && an2.includes(">19<") && an2.includes("stroke-width:5.78"), "Analog: Rahmen, Datum, breite Zeiger");
const kl = SPOTFACE.html({ ...STD, uhr_verlauf: true, uhr_schatten: true, kontrast: true, trennlinien: true, schrift_dicke: "fett", ha_spalten: 2 }, {}, tag, true);
ok(["sf-uverl", "sf-uschat", "sf-kontrast", "sf-linien", "sf-dicke-fett", "sf-hagrid", "--sf-hasp:2"].every(c => kl.includes(c)), "Feine Darstellung");
const sleep = ms => new Promise(r => setTimeout(r, ms));
(async () => {
  await SPOTFACE.init();
  ok(typeof window.jarvisKey === "function" && faceEl.hidden === false, "Spot erkannt: Zifferblatt an, Tasten-Hook da");
  const key = SPOTFACE.key;
  // Lauter/Leiser regeln sofort bei jedem Druck (Sven 20.12.: wie Alexa, kein Warten auf Doppeldruck)
  key("laut", true); key("laut", false); await sleep(20);
  ok(vol.join() === "1", "Lauter kurz sofort = lauter: " + vol);
  key("laut", true); key("laut", false); await sleep(80); key("laut", true); key("laut", false); await sleep(450);
  ok(vol.join() === "1,1,1", "Lauter zweimal schnell = zweimal lauter, keine Uhr: " + vol + " / " + faceEl.hidden);
  // lang = eigene Belegung (sprechen), nicht weiter lauter
  key("laut", true); await sleep(700); key("laut", false); await sleep(300);
  ok(listened.length === 1 && vol.join() === "1,1,1,1", "Lauter lang = sprechen: " + vol);
  key("leise", true); key("leise", false); await sleep(20);
  ok(vol.join() === "1,1,1,1,-1", "Leiser kurz sofort = leiser: " + vol);
  key("leise", true); await sleep(700); key("leise", false); await sleep(20);
  ok(vol.join() === "1,1,1,1,-1,-1,0", "Leiser lang = Ton aus: " + vol);
  // ohne Lang-Belegung: Halten regelt weiter
  cfg.tasten.leise_lang = "nichts"; await SPOTFACE.init();
  const v0 = vol.length; key("leise", true); await sleep(1100); key("leise", false); await sleep(300);
  ok(vol.length - v0 >= 3 && vol.slice(v0).every(x => x === -1), "Leiser halten ohne Lang-Belegung = weiter leiser: " + vol.slice(v0));
  cfg.tasten.leise_lang = "stumm"; await SPOTFACE.init();
  key("mute", true); await sleep(700); key("mute", false); await sleep(20);
  ok(said.includes("Mach das Licht aus"), "Mute lang = eigener Befehl: " + said);
  SPOTFACE.run("termine"); SPOTFACE.run("wetter");
  ok(said.some(t => /Kalender/.test(t)) && said.some(t => /Wetter/.test(t)), "Termine/Wetter fragen Jarvis");
  ok(window.jarvisAssistKey() === true && said.filter(t => t === "Mach das Licht aus").length === 2, "Assistent-Aufruf nimmt Mute lang");
  // Sven (27.12.): Ring darf im Sparmodus in Ruhe nicht drehen (SVG-Drehung = 60 Layouts/s am Echo)
  ok(/body\.echo:not\(\.echo-schoen\) #echo-ov\.ruhe \.er \* \{ animation: none !important; \}/.test(s), "Echo-Sparmodus: Ring steht in Ruhe still");
  ok(geholt.some(u => u.includes("/j/spot/face") && u.includes("&lat=48.1&lon=11.5")), "Selbst gemessener Ort geht mit: " + geholt.slice(0, 3));
  if (fehler.filter(Boolean).length) { console.log("FEHLER:\n" + fehler.filter(Boolean).join("\n")); process.exit(1); }
  console.log("Spot-Zifferblatt + Tasten OK");
  process.exit(0);
})();
