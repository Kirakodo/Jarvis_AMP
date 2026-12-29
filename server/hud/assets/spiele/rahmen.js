// Baut die abgeschottete Seite (srcdoc) für ein Spiel. Der Rahmen hat keine eigene Herkunft: kein Zugriff auf
// Jarvis, Anmeldung oder Cookies, kein Internet, nur die Bibliotheken unter /j/spiele/lib/.
window.spielRahmen = function (code, o = {}) {
  const lib = (o.basis || location.origin) + "/j/spiele/lib/" + (o.stand ? "~" + o.stand + "/" : ""), n = Array.from(crypto.getRandomValues(new Uint8Array(12)), b => b.toString(16).padStart(2, "0")).join("");
  const sicher = t => JSON.stringify(t).replace(/</g, "\\u003c");
  const karte = { three: "three/build/three.module.js", "three/addons/": "three/examples/jsm/", "three/examples/jsm/": "three/examples/jsm/", "@dimforge/rapier3d-compat": "rapier/rapier.mjs",
    "@takram/three-atmosphere": "takram/three-atmosphere/index.js", "@takram/three-atmosphere/shaders/bruneton": "takram/three-atmosphere/shaders/bruneton.js", "@takram/three-clouds": "takram/three-clouds/index.js",
    "@takram/three-geospatial": "takram/three-geospatial/index.js", "@takram/three-geospatial/shaders": "takram/three-geospatial/shaders.js",
    "three.quarks": "quarks/three.quarks.esm.js", "quarks.core": "quarks/quarks.core.esm.js", postprocessing: "postprocessing/index.js", howler: "howler/howler.js",
    "astronomy-engine": "klein/astronomy.js", "tiny-invariant": "klein/tiny-invariant.js", "url-join": "klein/url-join.js", "@petamoriken/float16": "klein/float16/index.mjs", "jarvis-spiel": "jarvis-spiel.js" };
  for (const k in karte) karte[k] = lib + karte[k];
  const csp = `default-src 'none'; script-src 'nonce-${n}' 'wasm-unsafe-eval' ${lib} blob:; style-src 'unsafe-inline'; img-src ${lib} data: blob:; media-src blob: data:; connect-src ${lib} blob: data:; worker-src blob:; font-src data:; base-uri 'none'; form-action 'none'`;
  const vor = `window.__SPIEL_LIB=${sicher(lib)};window.__SPIEL_PROBE=${!!o.probe};window.__SPIEL_STUFE=${sicher(o.stufe || "")};window.__SPIEL_REKORD=${+o.rekord || 0};window.__SPIEL_STUMM=${!!o.stumm};
    (()=>{let n=0;const m=t=>{if(n++<12)parent.postMessage({spiel:1,art:"fehler",text:String(t).slice(0,1500)},"*")};
    addEventListener("error",e=>m(e.error?.stack||e.message||("Datei lädt nicht: "+(e.target?.src||""))),true);addEventListener("unhandledrejection",e=>m(e.reason?.stack||e.reason));
    addEventListener("securitypolicyviolation",e=>m("Gesperrt (kein Internet im Spiel): "+e.blockedURI));})()`;
  return `<!doctype html><html lang="de"><head><meta charset="utf-8"><meta http-equiv="Content-Security-Policy" content="${csp}"><meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover,user-scalable=no">
<script nonce="${n}">${vor}<\/script><script type="importmap" nonce="${n}">${sicher({ imports: karte })}<\/script></head><body><script type="module" nonce="${n}">${String(code).replace(/<\/(script)/gi, "<\\/$1").replace(/<!--/g, "<\\!--")}
<\/script></body></html>`;
};

// Das Spiel bittet um ein Modell: Datei holen (der Rahmen selbst darf das nicht) und hineinreichen.
window.spielModell = function (rahmen, d, basis) {
  const name = String(d.name || ""), geben = daten => rahmen.contentWindow?.postMessage({ art: "modell", id: d.id, daten }, "*", daten ? [daten] : []);
  if (!/^[a-z0-9_-]{1,40}$/.test(name)) return geben(null);
  fetch(basis + name).then(r => (r.ok ? r.arrayBuffer() : null)).then(geben, () => geben(null));
};
