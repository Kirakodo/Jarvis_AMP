"""Daten-Labor: Einlesen (CSV deutsch, Excel, JSON), Pandas-Bausteine, Diagramme, Netz (Gephi), Export, Sammler,
Sprache ohne Fenster, Fragen an die Daten mit einer Test-KI. Kein Netz nötig. Aufruf: python tests/daten_test.py
Braucht: pandas, networkx, openpyxl (pyarrow, tableauhyperapi optional).
"""
import asyncio
import io
import json
import os
import shutil
import sys
import tempfile
import threading
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

ROOT = Path(__file__).resolve().parent.parent
tmp = Path(tempfile.mkdtemp(prefix="hud-daten-"))
shutil.copy2(ROOT / "server" / "hud" / "hud_server.py", tmp / "hud_server.py")
(tmp / "autoupdate.flag").write_text("0", encoding="ascii")
for k in [k for k in os.environ if k.startswith(("JARVIS_", "OPENJARVIS_"))]:
    os.environ.pop(k)
os.environ["HF_HUB_OFFLINE"] = "1"
os.chdir(tmp)
sys.path.insert(0, str(tmp))
import hud_server as h  # noqa: E402
import httpx  # noqa: E402
import pandas as pd  # noqa: E402

CSV_DE = """Datum;Kategorie;Betrag;Laden
01.03.2026;Essen;12,50;Rewe
02.03.2026;Essen;8,20;Aldi
05.03.2026;Tanken;61,00;Aral
10.03.2026;Essen;23,10;Rewe
02.04.2026;Freizeit;1.234,00;Reisebüro
03.04.2026;Essen;15,00;Aldi
20.04.2026;Tanken;58,40;Shell
"""
ZAEHLER = {"n": 0}


class Fake(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        ZAEHLER["n"] += 1
        b = json.dumps({"data": {"temperatur": 20 + ZAEHLER["n"], "ort": "Test"}}).encode() if self.path == "/wetter" else CSV_DE.encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json" if self.path == "/wetter" else "text/csv")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)


srv = ThreadingHTTPServer(("127.0.0.1", 0), Fake)
threading.Thread(target=srv.serve_forever, daemon=True).start()
URL = f"http://127.0.0.1:{srv.server_address[1]}"
fehler = []


def check(ok, msg):
    print(("OK   " if ok else "FEHL ") + str(msg)[:300])
    if not ok:
        fehler.append(str(msg)[:300])


async def fake_ai(messages, max_tokens=300, temperature=0.8, external=True, timeout=45.0, json_mode=False):
    if json_mode:
        return {"text": json.dumps({"ops": [{"op": "gruppiere", "nach": ["Kategorie"], "werte": [{"spalte": "Betrag", "fn": "summe"}]},
                                            {"op": "sortiere", "spalte": "Betrag (Summe)", "absteigend": True}],
                                    "diagramm": {"typ": "balken", "x": "Kategorie", "y": "Betrag (Summe)", "fn": "summe"}, "titel": "Ausgaben je Kategorie"}),
                "source": "test"}
    return {"text": "Am meisten geht für Freizeit drauf, Sir: 1234 Euro.", "source": "test"}


async def main():
    h._db_init()
    h._p3_init()
    h._notes_init()
    h._listen_init()
    h._meet_init()
    h._as_init()
    h._thoughts_init()
    h.ai_chat = fake_ai
    dev = "testgeraet"
    tr = httpx.ASGITransport(app=h.app)
    c = httpx.AsyncClient(transport=tr, base_url="http://test")

    # Einlesen: deutsches CSV mit ; und Komma, Datum tt.mm.jjjj, Tausenderpunkt
    r = (await c.post("/j/daten/upload", files={"file": ("ausgaben.csv", CSV_DE.encode("utf-8"), "text/csv")}, data={"name": "Ausgaben"})).json()
    check(r.get("ok"), f"Upload: {r.get('meldung') or r}")
    m = r["datensatz"]
    did = m["id"]
    check(m["arten"] == {"Datum": "datum", "Kategorie": "text", "Betrag": "zahl", "Laden": "text"}, f"Spaltenarten erkannt: {m['arten']}")
    df = h.dx_load(did)
    check(abs(df["Betrag"].sum() - 1412.2) < 0.01, f"Summe mit deutschem Zahlenformat: {df['Betrag'].sum()}")
    check(df["Datum"].iloc[2].month == 3 and df["Datum"].iloc[2].day == 5, "Datum tt.mm.jjjj richtig (Tag zuerst)")
    facts = h._q("SELECT text FROM facts WHERE ref=?", (f"dx:{did}",))
    check(bool(facts) and "Ausgaben" in facts[0]["text"], "Datensatz steht im Gehirn")

    # Pandas-Bausteine
    ops = [{"op": "filter", "spalte": "Kategorie", "vergleich": "=", "wert": "Essen"},
           {"op": "zeit", "spalte": "Datum", "intervall": "monat", "werte": [{"spalte": "Betrag", "fn": "summe"}]}]
    r = (await c.post("/j/daten", json={"aktion": "zeilen", "id": did, "ops": ops})).json()
    check(r.get("zeilen") == [["2026-03-01", 43.8], ["2026-04-01", 15]], f"Essen je Monat: {r.get('zeilen') or r}")
    r = (await c.post("/j/daten", json={"aktion": "zeilen", "id": did, "ops": [{"op": "pivot", "zeilen": "Laden", "spalten": "Kategorie", "wert": "Betrag", "fn": "summe"}]})).json()
    check("Essen" in r.get("spalten", []) and r["gesamt"] == 5, f"Pivot: {r.get('spalten')}")
    r = (await c.post("/j/daten", json={"aktion": "zeilen", "id": did, "ops": [{"op": "filter", "spalte": "Gibtsnicht", "wert": 1}]})).json()
    check("gibt es nicht" in r.get("fehler", ""), f"Falsche Spalte -> verständlicher Fehler: {r.get('fehler')}")
    code = "\n".join(h.dx_ops_code(ops))
    ns = {"pd": pd, "df": h.dx_load(did).copy()}
    exec(code, ns)  # Notebook-Code muss dasselbe rechnen
    check(round(float(ns["df"].iloc[0, 1]), 2) == 43.8, f"Notebook-Code rechnet gleich: {code}")

    # Steckbrief, Auffälligkeiten
    r = (await c.post("/j/daten", json={"aktion": "profil", "id": did})).json()
    b = next(p for p in r["profil"] if p["name"] == "Betrag")
    check(b["max"] == 1234 and b["ausreisser"] >= 1, f"Steckbrief Betrag: {b}")
    check(any("Essen" in a for a in r["auffaelligkeiten"]), f"Auffälligkeiten: {r['auffaelligkeiten']}")

    # Diagramme (wie Tableau)
    r = (await c.post("/j/daten", json={"aktion": "diagramm", "id": did, "spec": {"typ": "balken", "x": "Kategorie", "y": "Betrag", "fn": "summe"}})).json()["diagramm"]
    check(r["x"][0] == "Freizeit" and r["serien"][0]["werte"][0] == 1234, f"Balken sortiert: {r['x']}")
    r = (await c.post("/j/daten", json={"aktion": "diagramm", "id": did, "spec": {"typ": "linie", "x": "Datum", "y": "Betrag", "farbe": "Kategorie"}})).json()["diagramm"]
    check(len(r["serien"]) == 3 and r["xart"] == "datum", f"Linie mit Farbe: {[s['name'] for s in r['serien']]}, {r.get('intervall')}")
    r = (await c.post("/j/daten", json={"aktion": "diagramm", "id": did, "spec": {"typ": "heatmap", "x": "Kategorie", "farbe": "Laden"}})).json()["diagramm"]
    check(len(r["matrix"]) == 5, f"Heatmap: {r.get('zeilen')}")
    r = (await c.post("/j/daten", json={"aktion": "diagramm", "id": did, "spec": {"typ": "histogramm", "x": "Betrag"}})).json()["diagramm"]
    check(sum(r["serien"][0]["werte"]) == 7, "Histogramm zählt alle Zeilen")

    # Netz (wie Gephi)
    r = (await c.post("/j/daten", json={"aktion": "netz", "id": did, "spec": {"quelle": "Laden", "ziel": "Kategorie", "gewicht": "Betrag"}})).json()
    g = r.get("netz") or {}
    check(g.get("info", {}).get("knoten") == 8 and g["info"]["gruppen"] >= 2, f"Netz: {g.get('info') or r}")
    check(g["top"][0]["id"] in ("Essen", "Tanken", "Freizeit", "Reisebüro"), f"PageRank vorne: {g['top'][:3]}")
    check(h.dx_meta(did)["netz"]["quelle"] == "Laden", "Netz-Auswahl wird gemerkt (für Gephi-Export)")

    # Export
    for fmt, test in (("csv", lambda b: b.startswith(b"Datum,Kategorie")), ("csv_de", lambda b: b"12,5" in b),
                      ("json", lambda b: json.loads(b)[0]["Kategorie"] == "Essen"), ("xlsx", lambda b: b[:2] == b"PK"),
                      ("gexf", lambda b: b"<gexf" in b and b"viz:color" in b), ("graphml", lambda b: b"<graphml" in b),
                      ("gephi_csv", lambda b: set(zipfile.ZipFile(io.BytesIO(b)).namelist()) >= {"knoten.csv", "kanten.csv"}),
                      ("ipynb", lambda b: json.loads(b)["nbformat"] == 4), ("zip", lambda b: any(n.endswith(".ipynb") for n in zipfile.ZipFile(io.BytesIO(b)).namelist()))):
        rr = await c.get(f"/j/daten/{did}/export", params={"fmt": fmt})
        check(rr.status_code == 200 and test(rr.content), f"Export {fmt}: {rr.status_code} {rr.content[:80]!r}")
    xl = pd.read_excel(io.BytesIO((await c.get(f"/j/daten/{did}/export", params={"fmt": "xlsx"})).content), sheet_name=None)
    check(set(xl) >= {"Daten", "Steckbrief", "Auffälligkeiten"} and len(xl["Daten"]) == 7, f"Excel-Blätter: {list(xl)}")
    for opt, fmt in (("pyarrow", "parquet"), ("tableauhyperapi", "hyper")):
        rr = await c.get(f"/j/daten/{did}/export", params={"fmt": fmt})
        if h._dx_has(opt):
            check(rr.status_code == 200 and len(rr.content) > 100, f"Export {fmt}: {len(rr.content)} Bytes")
        else:
            check(rr.status_code == 400 and "Update" in rr.text, f"Export {fmt} ohne Paket -> Hinweis: {rr.text[:80]}")
    if h._dx_has("tableauhyperapi"):
        from tableauhyperapi import Connection, HyperProcess, Telemetry
        p = tmp / "t.hyper"
        p.write_bytes((await c.get(f"/j/daten/{did}/export", params={"fmt": "hyper"})).content)
        with HyperProcess(telemetry=Telemetry.DO_NOT_SEND_USAGE_DATA_TO_TABLEAU) as hp, Connection(hp.endpoint, str(p)) as con:
            n = con.execute_scalar_query('SELECT SUM("Betrag") FROM "Extract"."Extract"')
        check(abs(n - 1412.2) < 0.01, f"Tableau .hyper lesbar, Summe {n}")
    # Download-Link ohne Anmeldung (App), läuft ab
    h.PASSWORD = "geheim-geheim-123"
    r = (await c.post("/j/daten", json={"aktion": "link", "id": did, "fmt": "csv"}, auth=("jarvis", h.PASSWORD))).json()
    rr = await c.get(r["url"])
    check(rr.status_code == 200 and rr.content.startswith(b"Datum"), f"Link ohne Anmeldung: {rr.status_code}")
    check((await c.get(f"/j/daten/{did}/export")).status_code == 401, "normaler Export braucht Anmeldung")
    h._dx_links[r["url"].rsplit("/", 1)[1]]["t"] -= 1000
    check((await c.get(r["url"])).status_code == 410, "abgelaufener Link -> 410")
    h.PASSWORD = ""

    # Fragen an die Daten (Test-KI wählt Bausteine, Pandas rechnet)
    r = (await c.post("/j/daten", json={"aktion": "frage", "id": did, "frage": "Wofür gebe ich am meisten aus?"})).json()
    check("Freizeit" in r.get("antwort", "") and r["ergebnis"]["zeilen"][0][0] == "Freizeit", f"Frage: {r.get('antwort')}")
    check(r.get("diagramm") and r["diagramm"]["x"][0] == "Freizeit", "Frage liefert Diagramm")
    check(bool(h._q("SELECT id FROM facts WHERE ref LIKE ?", (f"dx:{did}:q:%",))), "Erkenntnis steht im Gehirn")

    # Weitere Quellen
    r = (await c.post("/j/daten", json={"aktion": "quelle", "art": "text", "text": "| Name | Punkte |\n|---|---|\n| Anna | 3 |\n| Ben | 5 |", "name": "Punkte"})).json()
    check(r.get("ok") and r["datensatz"]["zeilen"] == 2 and r["datensatz"]["arten"]["Punkte"] == "zahl", f"Markdown-Tabelle: {r}")
    r = (await c.post("/j/daten", json={"aktion": "quelle", "art": "url", "url": URL + "/ausgaben.csv"})).json()
    check(r.get("ok") and r["datensatz"]["zeilen"] == 7, f"CSV von Adresse: {r.get('meldung') or r}")
    r = (await c.post("/j/daten", json={"aktion": "quelle", "art": "jarvis", "was": "gedaechtnis"})).json()
    check(r.get("ok") and r["datensatz"]["zeilen"] >= 2, f"Jarvis-Gedächtnis als Daten: {r.get('meldung') or r}")
    buf = io.BytesIO()
    pd.DataFrame({"a": [1, 2], "b": ["x", "y"]}).to_excel(buf, index=False)
    r = (await c.post("/j/daten/upload", files={"file": ("t.xlsx", buf.getvalue())})).json()
    check(r.get("ok") and r["datensatz"]["arten"]["a"] == "zahl", f"Excel-Upload: {r.get('meldung') or r}")
    r = (await c.post("/j/daten/upload", files={"file": ("n.json", json.dumps({"items": [{"x": {"y": 1}}, {"x": {"y": 2}}]}).encode())})).json()
    check(r.get("ok") and "x.y" in r["datensatz"]["spalten"], f"verschachteltes JSON: {r.get('datensatz', {}).get('spalten')}")

    # Sammler: JSON-Adresse, hängt Zeilen an
    r = (await c.post("/j/daten", json={"aktion": "quelle", "art": "url", "url": URL + "/wetter", "name": "Wetter", "sammeln": True, "minuten": 1})).json()
    wid = r["datensatz"]["id"]
    check(r["datensatz"]["sammler"]["an"] and r["datensatz"]["sammler"]["minuten"] == 1, f"Sammler an: {r['datensatz']['sammler']}")
    r1 = await h.dx_collect(wid)
    r2 = await h.dx_collect(wid)
    d = h.dx_load(wid)
    check(r1["ok"] and r2["ok"] and len(d) == 3 and "zeit" in d.columns and d["temperatur"].is_monotonic_increasing, f"Sammeln: {len(d)} Zeilen, {list(d.columns)}")

    # Sprache ohne Fenster
    r = await h.phase2_intent("Trag 80,5 kg in den Datensatz Gewicht ein", dev)
    check(r and "eingetragen" in r["say"], f"Eintragen (neu) -> {r and r.get('say')}")
    r = await h.phase2_intent("Notiere 79,9 in Gewicht", dev)
    g = h.dx_load(h.dx_find("Gewicht")["id"])
    check(r and "eingetragen" in r["say"] and len(g) == 2 and g["wert"].tolist() == [80.5, 79.9], f"Eintragen (vorhanden) -> {g.to_dict('list')}")
    r = await h.phase2_intent("Analysiere Ausgaben: wofür gebe ich am meisten aus?", dev)
    check(r and "Freizeit" in r["say"] and r.get("daten", {}).get("tab") == "analyse", f"Analysiere per Sprache -> {r and r.get('say')}")
    r = await h.phase2_intent("Exportiere Ausgaben für Tableau", dev)
    check(r and ("/j/daten/dl/" in r.get("daten", {}).get("download", {}).get("url", "") or "tableauhyperapi" in r.get("say", "")), f"Export per Sprache -> {r and r.get('display')}")
    r = await h.phase2_intent("Exportiere Ausgaben für Gephi", dev)
    check(r and r.get("daten", {}).get("download", {}).get("fmt") == "gexf", f"Gephi per Sprache -> {r and r.get('say')}")
    r = await h.phase2_intent("Welche Datensätze habe ich?", dev)
    check(r and "Ausgaben" in r["say"], f"Liste -> {r and r.get('say')}")
    r = await h.phase2_intent("Öffne das Daten-Labor", dev)
    check(r and r.get("daten") == {"tab": ""}, f"Fenster -> {r}")
    r = await h.phase2_intent(f"Sammle jede Stunde {URL}/wetter in Wetter2", dev)
    check(r and "jede Stunde" in r["say"], f"Sammeln per Sprache -> {r and r.get('say')}")
    check(await h.dx_nl("Wie wird das Wetter morgen?", dev) is None, "Wetterfrage bleibt beim Wetter")
    check(await h.dx_nl("Trag Zahnarzt am Montag ein", dev) is None, "Termin bleibt beim Kalender")

    # Löschen
    r = (await c.post("/j/daten", json={"aktion": "loeschen", "id": wid})).json()
    check(r.get("ok") and not (h.DX_DIR / wid).exists(), "Löschen")
    await c.aclose()
    srv.shutdown()
    print()
    print("FEHLER:" if fehler else "Alles OK", *fehler, sep="\n  ")
    sys.exit(1 if fehler else 0)


asyncio.run(main())
