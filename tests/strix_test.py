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


async def docker_umschalter(c):
    """Docker „Beheben“ und ein echter Lauf über den Umschalter. Den Umschalter (root, Docker) spielt hier eine Attrappe."""
    import base64
    import io
    import tarfile

    async def kein_docker():
        return False
    h._sx_docker_direkt = kein_docker
    lage = await h._sx_docker_lage(True)
    check(not lage["ok"] and "Beheben" in lage["text"], f"Docker gesperrt: Grund + Beheben {lage}")
    w = (await c.get("/j/strix?frisch=1")).json()["werkzeug"]
    pkt = next(x for x in w["check"] if x["id"] == "docker")
    check(not pkt["ok"] and pkt["aktion"] == "docker" and w["modus"] == "demo", f"Prüfpunkt mit Aktion: {pkt}")

    # Beheben ohne Zugang -> einmal Passwort; mit Passwort -> Skript läuft auf dem Server
    ctl, gelaufen = h._sx_ctl(), {}

    async def ip():
        return "198.51.100.7"

    async def key(name, pw):
        gelaufen["pw"] = pw

    async def script(x, text, titel=""):
        gelaufen["text"] = text
        ctl.mkdir(parents=True, exist_ok=True)
        (ctl / "status").write_text("docker=29.1.0\nstrix=1.8.1\nbau=\nt=0\n", encoding="utf-8")
        return {"job": "j1", "server": "x"}

    async def job(jid=""):
        return {"fertig": True, "code": 0, "log": "Fertig."}
    h._rv_public_ip, h.rs_install_key, h.rs_script, h.rs_job = ip, key, script, job
    r = (await c.post("/j/strix", json={"aktion": "docker"})).json()
    check(r.get("brauche_zugang") and r.get("host") == "198.51.100.7", f"Beheben ohne Zugang fragt einmal nach: {r}")

    async def lauf(rid, ziel):
        code = {}
        if ziel == "upload":
            with tarfile.open(ctl / f"in-{rid}.tar") as tf:
                code["namen"] = sorted(tf.getnames())
        buf = io.BytesIO()
        with tarfile.open(fileobj=buf, mode="w:gz") as tf:
            d = json.dumps([{"title": "Lücke", "severity": "high"}]).encode()
            ti = tarfile.TarInfo("strix_runs/x/vulnerabilities.json")
            ti.size = len(d)
            tf.addfile(ti, io.BytesIO(d))
        (ctl / f"log-{rid}").write_text("\u2502 Strix läuft \u2502\n", encoding="utf-8")
        (ctl / f"out-{rid}.tgz").write_bytes(buf.getvalue())
        (ctl / f"ende-{rid}").write_text("2\n", encoding="utf-8")
        return code

    auftraege = []

    async def attrappe():
        while True:
            for f in sorted(ctl.glob("req-*")) if ctl.is_dir() else []:
                a = {k: base64.b64decode(v).decode() for k, v in (z.split("=", 1) for z in f.read_text().splitlines())}
                a["rechte"] = oct(f.stat().st_mode & 0o777)
                f.unlink()
                if a["action"] == "status":
                    (ctl / "status").write_text(f"docker=29.1.0\nstrix=1.8.1\nbau=\nt={int(__import__('time').time()) + 1}\n", encoding="utf-8")
                else:
                    auftraege.append(a)
                    if a["action"] == "start":
                        a.update(await lauf(a["id"], a["ziel"]))
            await asyncio.sleep(0.05)
    att = asyncio.create_task(attrappe())
    r = (await c.post("/j/strix", json={"aktion": "docker", "passwort": "pw123", "host": "198.51.100.7"})).json()
    check(r.get("ok") and gelaufen.get("pw") == "pw123" and "strix-setup.sh" in gelaufen.get("text", ""), f"Beheben mit Zugang: {r}")
    check(not any(x.get("password") for x in h._rs_list()), "Passwort nicht gespeichert")
    for _ in range(80):
        if h._sx_setup.get("status") != "läuft":
            break
        await asyncio.sleep(0.1)
    check(h._sx_setup.get("status") == "fertig", f"Einrichtung meldet fertig: {h._sx_setup}")

    h._secrets_load_alt = h._secrets_load
    h._secrets_load = lambda: {**h._secrets_load_alt(), "ai_anthropic_key": "sk-test", "github_token": "gh-geheim"}
    w = (await c.get("/j/strix?frisch=1")).json()["werkzeug"]
    check(w["docker"] and w["strix"] and w["weg"] == "umschalter" and w["modus"] == "echt", f"Danach echt bereit: {[(x['id'], x['ok']) for x in w['check']]}")
    code = tmp / "projekt"
    (code / "node_modules").mkdir(parents=True)
    (code / "app.py").write_text("x", encoding="utf-8")
    (code / "node_modules" / "gross.js").write_text("x", encoding="utf-8")
    os.symlink("/etc/passwd", code / "verweis")
    for ziel in (str(code), "github.com/Kirakodo/WeatherNow", "https://meine-app.de"):
        s = await h.sx_start(ziel, erlaubt=True)
        for _ in range(100):
            m = h._sx_load(s["lauf"])
            if m["status"] != "läuft":
                break
            await asyncio.sleep(0.1)
        check(m["status"] == "fertig" and len(m["funde"]) == 1 and not m.get("demo"), f"Echter Lauf {ziel}: {m['status']} {m.get('fehler')}")
    a, b, d = [x for x in auftraege if x["action"] == "start"]
    check(a["ziel"] == "upload" and "./app.py" in a["namen"] and not any("node_modules" in n or "verweis" in n for n in a["namen"]), f"Ordner wird ohne Verweise/Pakete übertragen: {a.get('namen')}")
    check(b["ziel"].startswith("https://github.com/") and b.get("github") == "gh-geheim" and "github" not in d, "GitHub-Zugang nur für GitHub-Ziele")
    check(a["rechte"] == "0o600" and not [p.name for p in ctl.iterdir() if p.name != "status"], f"Aufträge nur für Jarvis lesbar, alles aufgeräumt {[p.name for p in ctl.iterdir()]}")
    att.cancel()
    h._secrets_load = h._secrets_load_alt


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

    # Echtes Format von strix-agent 1.8.1: vulnerabilities.json ist eine reine Liste
    echt = h._sx_run_dir("echtformat")
    (echt / "strix_runs" / "x").mkdir(parents=True)
    (echt / "strix_runs" / "x" / "vulnerabilities.json").write_text(json.dumps([
        {"id": "vuln-0001", "title": "IDOR", "severity": "high", "cvss": 8.1, "endpoint": "/api/konto/7", "description": "Fremdes Konto lesbar.",
         "poc_script_code": "curl /api/konto/8", "remediation_steps": "Besitzer prüfen."}]), encoding="utf-8")
    ef = h._sx_parse_results(echt)["funde"]
    check(len(ef) == 1 and ef[0]["schwere"] == "hoch" and ef[0]["ort"] == "/api/konto/7" and ef[0]["poc"] == "curl /api/konto/8"
          and ef[0]["empfehlung"] == "Besitzer prüfen.", f"Parser: echte Strix-Liste {ef}")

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

    r = await h.sx_nl("Richte Docker für die Sicherheitstests ein")
    check(r and r["tool"][0] == "sicherheit_docker_einrichten", f"Sprache: Docker einrichten {r}")

    if os.name != "nt":
        await docker_umschalter(c)

    # ---------- Bereich + Gehirn ----------
    check(any(b[0] == "sicherheitstests" for b in h.TOOL_BEREICHE) and h._TB_NAME.get("sicherheitstests"), "Werkzeug-Bereich registriert")
    check("strix" in h._CLIENT_KEYS, "Fenster-Schlüssel strix registriert")

    await c.aclose()
    print("\nFEHLER:" if fehler else "\nAlles OK")
    for x in fehler:
        print(" -", x)
    return 1 if fehler else 0


sys.exit(asyncio.run(main()))
