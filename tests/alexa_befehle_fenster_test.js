/* Alexa-Befehle: das echte Fenster am Handy (360 px) gegen den echten Server, Home Assistant nachgebaut.
   Aufruf: node tests/alexa_befehle_fenster_test.js   (BILDER=ordner speichert Bilder, PYTHON=venv-Python) */
const { chromium } = require("playwright"), { spawn } = require("child_process"), path = require("path"), net = require("net");
const BILDER = process.env.BILDER, fehler = [];
const check = (ok, was) => { console.log((ok ? "OK   " : "FEHL ") + was); if (!ok) fehler.push(was); };
const freierPort = () => new Promise(r => { const s = net.createServer(); s.listen(0, "127.0.0.1", () => { const p = s.address().port; s.close(() => r(p)); }); });

(async () => {
  const port = await freierPort(), url = `http://127.0.0.1:${port}`;
  const srv = spawn(process.env.PYTHON || "python3", [path.join(__dirname, "alexa_befehle_test.py"), "--server", String(port)], { stdio: ["ignore", "ignore", "inherit"] });
  let b;
  try {
    for (let i = 0; ; i++) { try { if ((await fetch(url + "/j/alexa")).ok) break; } catch { } if (i > 240) throw new Error("Server startet nicht"); await new Promise(r => setTimeout(r, 500)); }
    b = await chromium.launch();
    const p = await b.newPage({ viewport: { width: 360, height: 740 }, deviceScaleFactor: 2, hasTouch: true, isMobile: true });
    const js = []; p.on("pageerror", e => js.push(String(e)));
    const bild = async n => { if (BILDER) await p.screenshot({ path: path.join(BILDER, n + ".png"), fullPage: true }); };
    const breit = async n => check(await p.evaluate(() => document.documentElement.scrollWidth <= innerWidth), `${n}: nichts ragt über den Rand`);
    await p.goto(url + "/j/alexa/fenster");
    await p.getByText("„Alexa, aktiviere Lockdown“").waitFor();
    await breit("Übersicht"); await bild("uebersicht");

    await p.getByRole("button", { name: "Eigenen Befehl erstellen" }).click();
    await p.locator("[data-p=name]").fill("Kinoabend");
    check(await p.getByText("„Alexa, aktiviere Kinoabend“").isVisible(), "Der Alexa-Satz steht sofort unter dem Namen");
    await p.locator("[data-plus=schritte]").selectOption("ha");
    await p.locator("[data-suche]").fill("küche");
    check(await p.locator(".wahl .ck").count() === 1, "Suche findet die Küche");
    await p.locator(".wahl .ck").first().click();
    await p.locator("[data-suche]").fill("");
    await p.getByText("Alle Lichter", { exact: false }).first().scrollIntoViewIfNeeded();
    await breit("Geräte-Auswahl"); await bild("geraete");
    await p.getByRole("button", { name: "Auswahl schließen" }).click();
    await p.locator("[data-p='schritte.0.hell']").fill("15");
    await p.locator("[data-plus=schritte]").selectOption("ansage");
    await p.locator("[data-p='schritte.1.text']").fill("Viel Spaß beim Film");
    await p.locator("[data-wo='schritte.1|notify.echo']").check();
    for (const a of ["ha", "push", "lichtshow", "pruefen", "pc", "fotos", "ghost", "lockdown", "kontakt", "jarvis", "warten"]) await p.locator("[data-plus=schritte]").selectOption(a);
    await breit("Editor mit allen Schritt-Arten"); await bild("editor-alle");
    for (let i = 0; i < 11; i++) await p.getByRole("button", { name: "Schritt entfernen" }).last().click();
    await p.getByRole("button", { name: "Nach unten" }).first().click();
    check(await p.locator("[data-p='schritte.1.hell']").inputValue() === "15", "Verschieben behält die Werte");
    await p.getByRole("button", { name: "Nach oben" }).last().click();
    await p.locator("summary", { hasText: "Nur erlauben" }).click();
    await p.locator("[data-tag='bedingung.tage|fr']").click();
    await p.locator("[data-tag='bedingung.tage|fr']").click();
    await p.getByRole("button", { name: "Trockenlauf" }).click();
    await p.getByText("Es wurde nichts geschaltet").waitFor();
    check(!(await (await fetch(url + "/test/rufe")).json()).length, "Trockenlauf schaltet nichts");
    await breit("Editor"); await bild("editor");
    await p.getByRole("button", { name: "Speichern" }).click();
    const karte = p.locator("section.card", { hasText: "„Alexa, aktiviere Kinoabend“" });
    await karte.waitFor();
    await karte.getByRole("button", { name: "Starten" }).click();
    await karte.getByRole("button", { name: "Ja, jetzt starten" }).click();
    await karte.getByRole("button", { name: "Beenden" }).waitFor();
    await new Promise(r => setTimeout(r, 300));
    const r = JSON.stringify(await (await fetch(url + "/test/rufe")).json());
    check(r.includes('"brightness_pct":15') && r.includes("notify/send_message") && r.includes("notify.echo"), "Starten schaltet das Licht und der Echo spricht: " + r);
    check(await karte.getByText("Küche einschalten (15 %)").isVisible(), "Die Karte nennt Geräte beim Namen");
    await bild("aktiv");
    await karte.getByRole("button", { name: "Beenden" }).click();
    await karte.getByRole("button", { name: "Ja, beenden" }).click();
    await karte.getByRole("button", { name: "Starten" }).waitFor();

    await p.getByRole("button", { name: "Vorlagen", exact: true }).click(); await breit("Vorlagen"); await bild("vorlagen");
    await p.locator("section", { hasText: "Ablieferung" }).getByRole("button", { name: "Übernehmen" }).first().click();
    await p.getByText("Befehl einstellen").waitFor();
    check(await p.locator("[data-p=name]").inputValue() === "Ablieferung", "Vorlage öffnet gleich den Editor");
    await p.locator("[data-p=name]").fill("Paketbote");
    await p.getByRole("button", { name: "Verlauf" }).click();
    check(await p.getByText("Nicht gespeichert").isVisible() && await p.locator("[data-p=name]").count() === 1, "Ungespeichertes geht nicht aus Versehen verloren");
    await p.getByRole("button", { name: "Verlauf" }).click();
    await p.getByText("Kinoabend").first().waitFor(); await breit("Verlauf"); await bild("verlauf");
    await p.getByRole("button", { name: "Mit Alexa verbinden" }).click(); await breit("Einrichten"); await bild("einrichten");
    check(!js.length, "Keine JavaScript-Fehler " + js.join(" | "));
  } catch (e) { check(false, String(e)); }
  finally { if (b) await b.close(); srv.kill("SIGKILL"); }
  console.log(fehler.length ? `\n${fehler.length} Fehler` : "\nAlles OK");
  process.exit(fehler.length ? 1 : 0);
})();
