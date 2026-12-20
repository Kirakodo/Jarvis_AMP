"""Gehirn ohne Schein-Einträge + Rubriken (Sven 20.12.: im Gehirn standen "Eingelesen (Bild)", "23.12.2019 16:36, Canon EOS 250D",
"Trebbin, Deutschland, Gerät Samsung …", "Aufgabe „einlesen“ am …", Bildbeschreibungen als Themen).
Nachgebautes Ollama, kein Netz nötig. Aufruf: python tests/gehirn_saubern_test.py
"""
import asyncio
import json
import os
import shutil
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

ROOT = Path(__file__).resolve().parent.parent
tmp = Path(tempfile.mkdtemp(prefix="hud-gehirn-"))
shutil.copy2(ROOT / "server" / "hud" / "hud_server.py", tmp / "hud_server.py")
(tmp / "autoupdate.flag").write_text("0", encoding="ascii")
for k in [k for k in os.environ if k.startswith(("JARVIS_", "OPENJARVIS_"))]:
    os.environ.pop(k)
os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["JARVIS_HUD_PASSWORD"] = "geheimes-passwort-123"
os.environ["JARVIS_NEMOTRON_AUTO"] = "0"
STD = "qwen3.5:4b"
seen_sys: list = []
RUB = {"Lena (Tochter)": "person", "Bello": "tier", "Wittbrietzen": "ort", "Marienprozession Italien": "ereignis",
       "Pantoprazol": "gesundheit", "AOK": "firma", "Kaffee": "thema", "Spielverbeugung": "kein", "Auto": "ding", "Shiba Inu": "tier",
       "Pferde": "tier"}


class FakeOllama(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, code, obj):
        b = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):
        if urlparse(self.path).path == "/api/tags":
            return self._send(200, {"models": [{"name": STD}]})
        self._send(404, {})

    def do_POST(self):
        n = int(self.headers.get("Content-Length") or 0)
        body = json.loads(self.rfile.read(n) or b"{}") if n else {}
        if urlparse(self.path).path != "/api/chat":
            return self._send(404, {})
        sysm = str((body.get("messages") or [{}])[0].get("content", ""))
        seen_sys.append(sysm)
        if "in Rubriken" in sysm:
            items = []
            for line in str(body["messages"][-1]["content"]).splitlines():
                num, _, name = line.partition(": ")
                items.append({"n": int(num), "rubrik": RUB.get(name.strip(), "thema")})
            out = json.dumps({"items": items})
        elif "Du ordnest das Gedächtnis" in sysm:
            out = json.dumps({"items": []})
        else:
            out = json.dumps({"facts": []})
        self._send(200, {"message": {"role": "assistant", "content": out}})


srv = ThreadingHTTPServer(("127.0.0.1", 0), FakeOllama)
threading.Thread(target=srv.serve_forever, daemon=True).start()
os.environ["JARVIS_OLLAMA"] = f"http://127.0.0.1:{srv.server_address[1]}"
os.environ["JARVIS_MODEL"] = STD
os.environ["JARVIS_MEM_LEARN"] = "lokal"

sys.path.insert(0, str(tmp))
import hud_server as h  # noqa: E402

fehler = []


def check(ok, text):
    print(("OK   " if ok else "FEHL ") + text)
    if not ok:
        fehler.append(text)


# Säubern einzelner Namen (aus Svens Bildern)
CASES = {
    "Eingelesen (Bild)": "", "Eingelesen": "", "23.12.2019 16:36, Canon EOS 250D": "", "Canon PowerShot SX430 IS, 02.04.2021": "",
    "27.07.2019, 16:05 Uhr, Canon PowerShot SX430 IS": "", "Aufgenommen 24.12.2019 10:32 mit Samsung Galaxy S21": "",
    "Trebbin, Deutschland, Gerät Samsung SM-G991B": "Trebbin", "Marienprozession Italien, 25.07.2019": "Marienprozession Italien",
    "Nachtbild aus Wittbrietzen": "Wittbrietzen", "Nachtaufnahme": "", "Shiba Inu in Spielverbeugung im Hof": "Shiba Inu",
    "14.11.2018 15:46, zwei Pferde auf der Koppel": "Pferde", "Foto „20250116_110814.jpg“": "",
    "Dr. Meier (Hausarzt)": "Dr. Meier (Hausarzt)", "Lena (Tochter)": "Lena (Tochter)", "Pantoprazol": "Pantoprazol", "Wohnung": "Wohnung",
    "iPhone": "iPhone", "Jarvis AMP": "Jarvis AMP", "Apple Watch": "Apple Watch", "Honorar": "Honorar", "AOK": "AOK",
}
for k, want in CASES.items():
    got = h._brain_clean_label(k)
    check(got == want, f"säubern „{k}“ -> „{got}“ (soll „{want}“)")
check(h._brain_task_trivial("einlesen") and h._brain_task_trivial("Lies die Datei IMG_1234.jpg ein")
      and h._brain_task_trivial(h._TASK_DEFAULT), "Lese-Aufgaben sind keine Erinnerung")
check(not h._brain_task_trivial("Suche mir günstige Flüge nach Rom im Mai und vergleiche die Preise"), "echte Aufgabe bleibt")


async def main(client):
    now = time.time()
    img = h._q("INSERT INTO files(ts, name, mime, size, sha, path, status, origin, learned, meta) "
               "VALUES(?, 'IMG_20191223_163600.jpg', 'image/jpeg', 1, 'i1', '/x/a.jpg', 'fertig', 'onedrive', 1, ?)",
               (now, json.dumps({"place": "Trebbin, Deutschland"})))
    add = h.fact_add
    ids = {}
    # Schein-Themen wie in Svens Bildern
    for i, (text, topic, ref) in enumerate([
        ("Das Bild wurde am 23.12.2019 mit einer Canon EOS 250D aufgenommen.", "23.12.2019 16:36, Canon EOS 250D", f"file:{img}#f1"),
        ("Auf dem Bild ist ein Shiba Inu in Spielverbeugung im Hof zu sehen.", "Shiba Inu in Spielverbeugung im Hof", f"file:{img}#f2"),
        ("Das Bild wurde eingelesen.", "Eingelesen (Bild)", f"file:{img}#f3"),
        ("Die Marienprozession in Italien fand am 25.07.2019 statt.", "Marienprozession Italien, 25.07.2019", ""),
        ("Das Foto entstand in Wittbrietzen bei Nacht.", "Nachtbild aus Wittbrietzen", ""),
    ]):
        ids[i] = add(text, "fakt", "Test", ref, "ok", now - i)
        h._q("UPDATE facts SET topic=?, detail='x' WHERE id=?", (topic, ids[i]))
    # Echte Angaben
    for text, topic, kind in (("Lena ist die Tochter des Nutzers.", "Lena (Tochter)", "person"), ("Der Hund heißt Bello.", "Bello", "fakt"),
                              ("Der Nutzer nimmt Pantoprazol um 18 Uhr.", "Pantoprazol", "fakt"), ("Der Nutzer ist bei der AOK versichert.", "AOK", "fakt"),
                              ("Der Nutzer trinkt morgens Espresso.", "Kaffee", "vorliebe"), ("Das Auto ist ein VW Golf.", "Auto", "fakt")):
        fid = add(text, kind, "Gespräch", "", "ok", now - 100)
        h._q("UPDATE facts SET topic=?, detail='y' WHERE id=?", (topic, fid))
    meta = add(f"Bild „IMG_20191223_163600.jpg“: Aufgenommen am 23.12.2019 16:36 · Ort: Trebbin, Deutschland · Gerät: Samsung SM-G991B",
               "foto", "IMG_20191223_163600.jpg", f"file:{img}#m", "ok", now)
    task = add("Aufgabe „einlesen“ am 20.12.2026 erledigt. Ergebnis: Datei wurde eingelesen und zusammengefasst, alles gut.",
               "notiz", "Aufgaben", "task:7", "ok", now)
    loose = add("Eingelesen (Bild)", "fakt", "Test", "", "ok", now)
    h._q("UPDATE facts SET topic='' WHERE id IN (?, ?)", (task, loose))

    o = await asyncio.to_thread(h.mem_brain_clean)
    t = {r["id"]: r for r in h._q("SELECT id, topic, ref, text FROM facts")}
    check(t[ids[0]]["topic"] == "", f"Kamera/Datum ist kein Thema mehr: {t[ids[0]]['topic']!r}")
    check(t[ids[2]]["topic"] == "", "„Eingelesen (Bild)“ ist kein Thema mehr")
    check(t[ids[1]]["topic"] == "Shiba Inu", f"Bildbeschreibung -> Name: {t[ids[1]]['topic']!r}")
    check(t[ids[3]]["topic"] == "Marienprozession Italien", f"Datum aus Thema entfernt: {t[ids[3]]['topic']!r}")
    check(t[meta]["topic"] == "", "Bild-Metadaten werden nie zum Thema")
    check(len(t) == len(h._q("SELECT id FROM facts")) and all(i in t for i in ids.values()), "nichts gelöscht (Jarvis vergisst nie)")
    check(o["ohne_thema"] >= 2 and o["gesaeubert"] >= 2, f"Zähler: {o}")

    r = await h.mem_brain_rubriken(batches=3)
    rub = h._brain_rub_map()
    check(rub.get("lena tochter") == "person" and rub.get("bello") == "tier" and rub.get("wittbrietzen") == "ort", f"Rubriken: {rub}")
    check(rub.get("pantoprazol") == "gesundheit" and rub.get("aok") == "firma" and rub.get("marienprozession italien") == "ereignis",
          "Gesundheit/Firma/Ereignis eingeordnet")
    check(any("in Rubriken" in s for s in seen_sys), "KI wurde nach Rubriken gefragt")
    check(r["eingeordnet"] >= 8, f"eingeordnet: {r}")

    h._graph_cache["t"] = 0.0
    g = client.get("/graph").json()
    labels = {n["label"]: n for n in g["nodes"]}
    bad = [lab for lab in labels if any(x in lab for x in ("Eingelesen", "Canon", "Aufgabe „einlesen", "Gerät Samsung", "23.12.2019"))]
    check(not bad, f"keine Schein-Einträge im Gehirn: {bad}")
    types = {n["type"] for n in g["nodes"]}
    check({"person", "tier", "ort", "gesundheit", "firma", "ereignis"} <= types, f"neue Rubriken als Kugeln: {sorted(types)}")
    check(labels.get("Pantoprazol", {}).get("zone") == "insula" and labels.get("Marienprozession Italien", {}).get("zone") == "cingulum",
          "Gesundheit/Ereignisse haben eigene Hirnbereiche")
    check(any(n["type"] == "bild" for n in g["nodes"]), "Bilder als eigene Rubrik")
    n_e = len(g["nodes"])
    check(all(0 <= a < n_e and 0 <= b < n_e for a, b, _w in g["edges"]), "Verbindungen zeigen auf gültige Kugeln")
    me = [n for n in g["nodes"] if n["id"] == "me"]
    check(me and me[0]["zone"] == "thalamus", "Du bleibt in der Mitte")

    # Sprache: "Säubere das Gehirn"
    res = await h.TOOLS["gedaechtnis_pflege"]["fn"]({"aktion": "säubern"}, {"dev": "x"})
    check(res.get("ok") and "gesäubert" in res.get("text", ""), f"per Sprache: {res}")
    j = client.post("/j/mem/clean").json()
    check(j.get("ok") and "msg" in j, "Knopf/Adresse /j/mem/clean")
    j = client.get("/j/mem/rubriken").json()
    check(j["anzahl"].get("person", 0) >= 1, f"/j/mem/rubriken: {j['anzahl']}")
    check("Ein THEMA ist immer etwas Echtes" in h._ORG_SYS and "Ein THEMA ist immer etwas Echtes" in h._DOC_FACTS_SYS,
          "KI baut beim Ordnen keine Schein-Themen mehr")


from fastapi.testclient import TestClient  # noqa: E402

auth = {"Authorization": "Basic " + __import__("base64").b64encode(b"jarvis:geheimes-passwort-123").decode()}
with TestClient(h.app, headers=auth) as c:
    asyncio.new_event_loop().run_until_complete(main(c))
srv.shutdown()
print()
print("FEHLER:" if fehler else "Alles OK", *fehler, sep="\n  ")
sys.exit(1 if fehler else 0)
