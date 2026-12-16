"""Sicherheitstests-Labor (Strix): Schwere-Einstufung, Ziel-Erkennung und Erlaubnis (nur eigene Ziele),
Auswerten der Strix-Ergebnisse (JSON mit Funden -> Schwere, Ort, Proof-of-Concept; auch verschachtelt),
Behebungs-Prompt aus den Funden, ein vollständiger Demo-Lauf (Attrappe, ohne Docker), die HTTP-Endpunkte
(Liste, Ergebnis, Prompt-Download) und die Sprache ohne Fenster. Kein Netz, kein Docker nötig.
Aufruf: python tests/strix_test.py
"""
import asyncio
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

ROOT = Path(__file__).resolve().parent.parent
tmp = Path(tempfile.mkdtemp(prefix="hud-sx-"))
shutil.copy2(ROOT / "server" / "hud" / "hud_server.py", tmp / "hud_server.py")
(tmp / "autoupdate.flag").write_text("0", encoding="ascii")
for k in [k for k in os.environ if k.startswith(("JARVIS_", "OPENJARVIS_"))]:
    os.environ.pop(k)
os.chdir(tmp)
sys.path.insert(0, str(tmp))
import hud_server as h  # noqa: E402
import httpx  # noqa: E402

fehler = []


def check(ok, msg):
    print(("OK   " if ok else "FEHL ") + str(msg)[:300])
    if not ok:
        fehler.append(str(msg)[:300])


async def main():
    h._db_init()
    tr = httpx.ASGITransport(app=h.app)
    c = httpx.AsyncClient(transport=tr, base_url="http://test")

    # ---------- Schwere-Einstufung ----------
    check(h._sx_schwere("critical") == "kritisch" and h._sx_schwere("CRITICAL") == "kritisch", "Schwere: critical -> kritisch")
    check(h._sx_schwere(9.8) == "kritisch" and h._sx_schwere(7.0) == "hoch" and h._sx_schwere(5) == "mittel" and h._sx_schwere(2) == "niedrig", "Schwere: CVSS-Zahl")
    check(h._sx_schwere("low") == "niedrig" and h._sx_schwere("medium") == "mittel" and h._sx_schwere("blah") == "info", "Schwere: Textstufen")

    # ---------- Ziel-Erkennung ----------
    check(h._sx_ziel_art("https://github.com/Kirakodo/WeatherNow") == "repo", "Zielart: GitHub -> repo")
    check(h._sx_ziel_art("./meinprojekt") == "repo", "Zielart: Ordner -> repo")
    check(h._sx_ziel_art("https://meine-app.de") == "web", "Zielart: https -> web")
    check(h._sx_ziel_art("https://api.x.de/openapi.yaml") == "api", "Zielart: openapi -> api")
    check(h._sx_ziel_name("https://github.com/Kirakodo/WeatherNow.git") == "Kirakodo/WeatherNow", "Zielname aus GitHub")

    # ---------- Erlaubnis: nur eigene Ziele ----------
    r = await h.tool_run("sicherheitstest", {"ziel": "https://fremde-seite.de"}, {"dev": "t", "origin": "test"})
    check(r.get("fehler") and ("gehört" in r["fehler"].lower() or "mein" in r["fehler"].lower()), f"Erlaubnis-Rückfrage ohne „meins“: {r}")
    check(not any(j["status"] == "läuft" for j in h._sx_jobs.values()), "Kein Lauf ohne Erlaubnis gestartet")

    # ---------- Ergebnisse von Strix lesen (JSON -> Funde, auch verschachtelt) ----------
    rid = "testlauf1"
    run = h._sx_run_dir(rid)
    (run / "strix_runs" / "lauf").mkdir(parents=True, exist_ok=True)
    (run / "strix_runs" / "lauf" / "findings.json").write_text(json.dumps({
        "target": "https://meine-app.de",
        "vulnerabilities": [
            {"title": "SQL Injection", "severity": "critical", "cvss": 9.8, "location": "/api/login",
             "description": "Unsanitized input in query.", "proof_of_concept": "benutzer=' OR '1'='1", "remediation": "Prepared statements."},
            {"name": "Reflected XSS", "severity": "high", "url": "/suche?q=", "details": "q is reflected.", "poc": "<script>alert(1)</script>"},
        ]}, ensure_ascii=False), encoding="utf-8")
    (run / "strix_runs" / "lauf" / "nested.json").write_text(json.dumps({
        "result": {"findings": [{"type": "Missing HttpOnly", "risk": "medium", "where": "Set-Cookie", "impact": "Cookie theft via JS"}]}}), encoding="utf-8")
    (run / "strix_runs" / "lauf" / "report.md").write_text("# Strix-Bericht\nDrei Funde, Details oben.", encoding="utf-8")
    parsed = await asyncio.to_thread(h._sx_parse_results, run)
    f = parsed["funde"]
    check(len(f) == 3, f"Parser: 3 Funde erkannt ({len(f)})")
    check(f[0]["schwere"] == "kritisch" and f[0]["titel"] == "SQL Injection" and f[0]["poc"].startswith("benutzer="), f"Parser: kritisch zuerst, PoC übernommen: {f[0]}")
    check([x["schwere"] for x in f] == ["kritisch", "hoch", "mittel"], f"Parser: nach Schwere sortiert: {[x['schwere'] for x in f]}")
    check(any(x["titel"] == "Missing HttpOnly" and x["ort"] == "Set-Cookie" for x in f), "Parser: verschachtelte Funde gefunden")
    check("Strix-Bericht" in parsed["bericht"], "Parser: Bericht (Markdown) übernommen")

    # ---------- Behebungs-Prompt ----------
    m = {"id": rid, "name": "meine-app.de", "ziel": "https://meine-app.de", "art": "web", "funde": f}
    prompt = h._sx_fix_prompt(m)
    check("Behebe" in prompt and "meine-app.de" in prompt, "Prompt: Kopf vorhanden")
    check(prompt.count("Proof-of-Concept") >= 2 and "SQL Injection" in prompt and "Kritisch" in prompt, "Prompt: Funde mit PoC und Schwere")
    check(h._sx_fix_prompt({"name": "x", "ziel": "x", "art": "web", "funde": []}).lower().find("keine funde") >= 0, "Prompt: ohne Funde kein Fix nötig")

    # ---------- Voller Demo-Lauf (Attrappe, ohne Docker) ----------
    rid2 = "demolauf"
    meta = {"id": rid2, "ziel": "https://github.com/Kirakodo/WeatherNow", "name": "Kirakodo/WeatherNow", "art": "repo",
            "instruktion": "", "scan_mode": "schnell", "modus": "demo", "status": "läuft",
            "created": __import__("time").time(), "t0_e": __import__("time").time(), "funde": [], "bericht": "", "prompt": ""}
    h._sx_save(meta)
    await h._sx_lauf(rid2)
    done = h._sx_load(rid2)
    check(done["status"] == "fertig" and done.get("demo") is True, f"Demo: Lauf fertig, als Demo markiert ({done.get('status')})")
    check(len(done["funde"]) >= 4 and done["funde"][0]["schwere"] == "kritisch", f"Demo: Funde erzeugt, kritisch zuerst ({len(done['funde'])})")
    check(done.get("prompt") and "Behebe" in done["prompt"], "Demo: Behebungs-Prompt automatisch erstellt")

    # ---------- HTTP-Endpunkte ----------
    j = (await c.get("/j/strix")).json()
    check(any(x["id"] == rid2 for x in j["laeufe"]) and "werkzeug" in j and "schwere" in j, f"GET /j/strix: Läufe + Werkzeug + Schwere")
    check(set(["strix", "docker", "key", "modus"]) <= set(j["werkzeug"].keys()), f"GET /j/strix: Werkzeug-Status {j['werkzeug']}")
    one = (await c.get(f"/j/strix/{rid2}")).json()
    check(one.get("funde") and one.get("summen") and one["summen"].get("kritisch"), f"GET /j/strix/<id>: Funde + Summen")
    pr = await c.get(f"/j/strix/{rid2}/prompt")
    check(pr.status_code == 200 and "Behebe" in pr.text and "markdown" in pr.headers.get("content-type", ""), "GET Prompt-Download (.md)")

    # Ziel merken + erlauben über die API
    z = (await c.post("/j/strix", json={"aktion": "ziel_add", "ziel": "https://github.com/Kirakodo/Regalblick", "erlaubt": True})).json()
    check(z.get("ok") and z["ziel"]["erlaubt"] and z["ziel"]["art"] == "repo", f"POST ziel_add + erlaubt: {z.get('ziel')}")
    zid = z["ziel"]["id"]
    check(h._sx_ziel_find(zid)["erlaubt"], "Ziel ist als erlaubt gemerkt")

    # ---------- Werkzeuge (tool_run) ----------
    r = await h.tool_run("sicherheitsfunde", {}, {"dev": "t", "origin": "test"})
    check("WeatherNow" in r.get("meldung", "") and r.get("_client", {}).get("strix"), f"Werkzeug sicherheitsfunde (letzter Lauf): {r.get('meldung','')[:80]}")
    r = await h.tool_run("sicherheit_beheben", {"ziel": "WeatherNow"}, {"dev": "t", "origin": "test"})
    check("Behebe" in r.get("prompt", "") and r.get("_client", {}).get("strix", {}).get("tab") == "beheben", "Werkzeug sicherheit_beheben erzeugt Prompt")
    r = await h.tool_run("sicherheitstests_zeigen", {"tab": "neu"}, {"dev": "t", "origin": "test"})
    check(r.get("_client", {}).get("strix", {}).get("tab") == "neu", "Werkzeug sicherheitstests_zeigen öffnet Fenster")

    # ---------- Sprache ohne Fenster ----------
    r = await h.sx_nl("Teste github.com/Kirakodo/WeatherNow auf Sicherheitslücken, ist meins")
    check(r and r["tool"][0] == "sicherheitstest" and "WeatherNow" in r["tool"][1]["ziel"] and r["tool"][1].get("erlaubt") == "ja", f"Sprache: Test starten mit Erlaubnis {r}")
    r = await h.sx_nl("Welche Sicherheitslücken wurden gefunden?")
    check(r and r["tool"][0] == "sicherheitsfunde", f"Sprache: Funde zeigen {r}")
    r = await h.sx_nl("Mach mir einen Behebungs-Prompt daraus")
    check(r and r["tool"][0] == "sicherheit_beheben", f"Sprache: Behebungs-Prompt {r}")
    r = await h.sx_nl("Öffne die Sicherheitstests")
    check(r and "strix" in r, f"Sprache: Fenster öffnen {r}")
    r = await h.sx_nl("Wie wird das Wetter morgen?")
    check(r is None, f"Sprache: Fremdes wird nicht gefangen {r}")

    # ---------- Bereich + Gehirn ----------
    check(any(b[0] == "sicherheitstests" for b in h.TOOL_BEREICHE) and h._TB_NAME.get("sicherheitstests"), "Werkzeug-Bereich registriert")
    check("strix" in h._CLIENT_KEYS, "Fenster-Schlüssel strix registriert")

    await c.aclose()
    print("\nFEHLER:" if fehler else "\nAlles OK")
    for x in fehler:
        print(" -", x)
    return 1 if fehler else 0


sys.exit(asyncio.run(main()))
