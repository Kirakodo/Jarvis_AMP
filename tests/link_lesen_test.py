"""Links immer selbst lesen (Svens Fall 26.12.): Ticket-Shop, dessen Text erst per JavaScript kommt, kam als „kaum Text“ zurück.
Prüft mit einer nachgebauten Seite und nachgebautem Ollama, ohne Internet:
* leeres Gerüst -> Seite im Browser öffnen, Preise stehen im Inhalt; Skripte der Seite kommen nicht ans Heimnetz
* jede Formulierung (auch ohne https://) -> die KI bekommt den Inhalt, kein fester Befehl geht dazwischen
* geht die Seite nicht auf -> Internetsuche als Ersatz, sonst ehrlicher Grund; Datei + Link zusammen
Aufruf: python tests/link_lesen_test.py
"""
import asyncio
import base64
import json
import os
import shutil
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

ROOT = Path(__file__).resolve().parent.parent
tmp = Path(tempfile.mkdtemp(prefix="hud-link-"))
shutil.copy2(ROOT / "server" / "hud" / "hud_server.py", tmp / "hud_server.py")
(tmp / "autoupdate.flag").write_text("0", encoding="ascii")
for k in [k for k in os.environ if k.startswith(("JARVIS_", "OPENJARVIS_"))]:
    if k != "JARVIS_BROWSER":
        os.environ.pop(k)
os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["NO_PROXY"] = os.environ["no_proxy"] = "*"  # alles bleibt auf diesem Rechner
os.environ["JARVIS_HUD_PASSWORD"] = "geheimes-passwort-123"
os.environ["JARVIS_NEMOTRON_AUTO"] = "0"
STD = "qwen3.5:4b"
gefragt: list = []
geheim: list = []


class Basis(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def senden(self, code, b, typ="application/json"):
        b = b if isinstance(b, bytes) else (b if isinstance(b, str) else json.dumps(b)).encode()
        self.send_response(code)
        self.send_header("Content-Type", typ)
        self.send_header("Content-Length", str(len(b)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        self.wfile.write(b)


class Ollama(Basis):
    def do_GET(self):
        self.senden(200, {"models": [{"name": STD}]} if self.path.startswith("/api/tags") else {})

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
        if self.path != "/api/chat":
            return self.senden(404, {})
        gefragt.append(body.get("messages") or [])
        self.senden(200, {"message": {"role": "assistant", "content": "Das FlexTicket kostet 19,95 Euro."}, "done": True})


class Heimnetz(Basis):
    def do_GET(self):
        geheim.append(self.path)
        self.senden(200, "GEHEIM", "text/plain")


heim = ThreadingHTTPServer(("127.0.0.2", 0), Heimnetz)
HEIM = heim.server_address[1]
SHOP = """<!DOCTYPE html><html><head><title>Lichterzauber</title></head><body><app-root></app-root><noscript>Bitte JavaScript einschalten</noscript><script>
setTimeout(async () => { const j = await (await fetch('/daten.json')).json();
  document.querySelector('app-root').innerHTML = '<main><h1>' + j.titel + '</h1>' + j.tickets.map(t => '<div><p>' + t[0] + '</p><p>€ ' + t[1] + '</p></div>').join('') + '</main>'; }, 600);
fetch('http://heimnetz.test:%d/router').then(r => r.text()).then(t => { document.title += t; }).catch(() => {});
</script></body></html>""" % HEIM
TICKETS = {"titel": "Lichterzauber, täglich 16 bis 21 Uhr, letzter Einlass 20 Uhr. Hunde sind im Park nicht gestattet, Tickets nicht umtauschbar.",
           "tickets": [["FlexTicket", "19,95"], ["Ermäßigt", "14,95"], ["Kinderticket", "11,95"], ["Familienticket", "69,95"], ["Parkplatz", "3,00"]]}


class Seite(Basis):
    def do_GET(self):
        if self.path == "/daten.json":
            return self.senden(200, TICKETS)
        if self.path.startswith("/shop"):
            return self.senden(200, SHOP, "text/html; charset=utf-8")
        if self.path.startswith("/formular"):
            return self.senden(200, "<html><title>F</title><body><form><p>" + "Der ganze Text steckt im Formular. " * 30 + "</p></form></body></html>", "text/html; charset=utf-8")
        if self.path.startswith("/robot"):
            return self.senden(403, "<html><title>Just a moment...</title><body>Verify you are human</body></html>", "text/html")
        self.senden(404, "weg", "text/html")


seite = ThreadingHTTPServer(("127.0.0.1", 0), Seite)
olla = ThreadingHTTPServer(("127.0.0.1", 0), Ollama)
for s in (heim, seite, olla):
    threading.Thread(target=s.serve_forever, daemon=True).start()
os.environ["JARVIS_OLLAMA"] = f"http://127.0.0.1:{olla.server_address[1]}"
os.environ["JARVIS_MODEL"] = STD
U = f"http://shop.test:{seite.server_address[1]}"

sys.path.insert(0, str(tmp))
import hud_server as h  # noqa: E402

fehler = []


def check(ok, text):
    print(("OK   " if ok else "FEHL ") + text, flush=True)
    if not ok:
        fehler.append(text)


# 1) Links erkennen, ohne Mail-Adressen, Dateinamen und Satzzeichen
for t, soll in (("Prüfe bitte den folgenden link \nhttps://shop.example.com/a-b", ["https://shop.example.com/a-b"]),
                ("(siehe https://de.wikipedia.org/wiki/Titanic_(Film)).", ["https://de.wikipedia.org/wiki/Titanic_(Film)"]),
                ("schau mal www.spiegel.de, danke", ["https://www.spiegel.de"]),
                ("was kostet das auf shop.paylogic.com/abc?", ["https://shop.paylogic.com/abc"]),
                ("schreib an sven@devsven.de/x oder lies main.py und config.php/2", []),
                ("Am 24.12. um 16.30 Uhr", [])):
    check(h.links_finden(t) == soll, f"Links in {t!r}: {h.links_finden(t)}")
check(h.ohne_links("Mach https://x.de/licht-an auf") == "Mach auf", "Adresse zählt nicht als Befehl")
for a, soll in (("127.0.0.1", 0), ("192.168.178.1", 0), ("::1", 0), ("::ffff:10.0.0.1", 0), ("169.254.1.1", 0), ("100.64.0.1", 0), ("8.8.8.8", 1)):
    check(h._ip_oeffentlich(a) == bool(soll), f"öffentlich {a}: {bool(soll)}")

# Befehle, die den Link selbst brauchen, bleiben fest; Fragen zum Inhalt nicht (im HUD gilt dieselbe Liste, siehe fragebogen_test.js)
for t, soll in (("Ist dieser Link Betrug: X", 1), ("Ist der Link sicher X", 1), ("Merk dir den Link X", 1), ("Notiere X", 1), ("Öffne X am PC", 1), ("Spiel X", 1),
                ("Verbinde den Discord-Bot-Server X", 1), ("Starte die Simulation X", 1), ("Teste X auf Sicherheitslücken", 1),
                ("Prüfe den Link X", 0), ("Merk dir was auf der Seite steht X", 0), ("Was steht da? X", 0), ("Übersetze X", 0), ("X", 0)):
    check(bool(h._LINK_BEFEHL.search(h.ohne_links(t.replace("X", "https://shop.example.com/a")))) == bool(soll), f"{'fester Befehl' if soll else 'an die KI'}: {t}")
echt_public = h._url_public
h._url_public = lambda u: u.startswith(U) or echt_public(u)
gesucht: list = []


async def keine_suche(q, fmt=""):
    gesucht.append(q)
    return None


h.web_search = keine_suche


def strom(c, text, vorher=()):
    gefragt.clear()
    r = c.post("/j/chat/stream", json={"messages": [*vorher, {"role": "user", "content": text}]})
    ev = [json.loads(z[6:]) for z in r.text.splitlines() if z.startswith("data: ")] if "event-stream" in r.headers["content-type"] else [r.json()]
    return ev, "\n".join(str(m.get("content")) for msgs in gefragt for m in msgs)


def run(c):
    # 2) Schutz: der Vermittler lässt den Browser nicht an eigene Adressen
    async def durch(ziel):
        port = await h._br_proxy_port()
        rd, wr = await asyncio.open_connection("127.0.0.1", port)
        wr.write(f"CONNECT {ziel} HTTP/1.1\r\nHost: x\r\n\r\n".encode())
        return (await rd.readline()).decode().split()[1]
    check(c.portal.call(durch, f"127.0.0.1:{HEIM}") == "403", "Vermittler sperrt eigene Adressen")
    r = c.post("/j/files/url", json={"url": "http://192.168.178.1/"}).json()
    check("nicht öffentlich" in str(r) or not r.get("ok"), "Heimnetz-Link bleibt gesperrt")

    # 3) Seite mit JavaScript
    browser = h._br_pfad()
    print("Browser:", browser or "keiner")
    if os.environ.get("CI") and sys.platform.startswith("linux"):
        check(bool(browser), "auf dem Linux-Runner gibt es einen Browser")
    # Für den Test gilt nur die nachgebaute Seite als öffentlich, das nachgebaute Heimnetz (anderer Name) nicht
    echt_auf = asyncio.base_events.BaseEventLoop.getaddrinfo

    async def aufloesen(self, host, port, **kw):
        host = host.decode() if isinstance(host, bytes) else host
        return await echt_auf(self, {"shop.test": "127.0.0.1", "heimnetz.test": "127.0.0.2"}.get(host, host), port, **kw)
    asyncio.base_events.BaseEventLoop.getaddrinfo = aufloesen
    h._ip_oeffentlich = lambda a: a == "127.0.0.1"
    link = U + "/shop/beelitzer-lichterzauber-taglich-16-bis-21-uhr-an"
    if browser:
        for i, satz in enumerate(("Prüfe bitte den folgenden link \n{}", "{}", "lohnt sich das? {}", "Mach mir mal klar was das hier kostet {}",
                                  "Ist die Kamera-Erkennung da erlaubt {}", "Erzähl was dazu: {} und sag was Kinder zahlen")):
            text = satz.format(link + f"?n={i}" if i < 2 else link)
            j = c.post("/j/intent", json={"text": text}).json()
            check(not j.get("handled"), f"kein fester Befehl bei {satz!r}")
            t0 = time.time()
            ev, prompt = strom(c, text)
            check("19,95" in prompt and "Kinderticket" in prompt and "letzter Einlass 20 Uhr" in prompt, f"KI kennt den Inhalt bei {satz!r} ({time.time() - t0:.1f} s)")
            start = next((e for e in ev if e.get("t") == "start"), {})
            check(bool(start.get("links")), "HUD erfährt, was gelesen wurde")
        check("GEHEIM" not in prompt and not geheim, f"Skript der Seite kommt nicht ans Heimnetz: {geheim}")
        # Rückfrage ohne Link
        _ev, prompt = strom(c, "Und was kostet das Parken?", [{"role": "user", "content": link}, {"role": "assistant", "content": "Ein Ticket-Shop."}])
        check("3,00" in prompt, "Rückfrage kennt die Seite noch")
        # Werkzeug
        r = c.portal.call(h.tool_run, "link_lesen", {"link": link}, {"dev": "t"})
        check("69,95" in str(r.get("inhalt")), "Werkzeug link_lesen")
        # Datei + Link zusammen
        fid = c.post("/j/files", files={"file": ("wir.txt", "Wir sind zwei Erwachsene und zwei Kinder.".encode(), "text/plain")}, data={"learn": "0"}).json()["id"]
        t = c.post("/j/tasks", json={"text": f"Was zahlen wir? {link}", "files": [fid], "messages": []}).json()
        check(len(t.get("files") or []) == 2, f"Datei und Link werden beide gelesen: {t.get('files')}")
    # 4) ohne Browser lesbar: Text im Formular
    r = c.post("/j/files/url", json={"url": U + "/formular"}).json()
    check(r.get("ok"), f"Text im Formular wird gelesen: {r}")

    # 5) nicht lesbar: Ersatzsuche, sonst Grund
    r = c.post("/j/files/url", json={"url": U + "/robot"}).json()
    check(not r.get("ok") and "403" in r.get("msg", ""), f"Roboter-Prüfung: ehrlicher Grund: {r}")
    ev, prompt = strom(c, f"Schau dir das an {U}/robot?token=geheim")
    check("Nicht lesbar. Grund:" in prompt and "403" in prompt, "KI kennt den Grund")
    check(bool(gesucht) and "geheim" not in gesucht[-1], f"Ersatzsuche ohne Zusätze der Adresse: {gesucht[-1:]}")

    async def suche(q, fmt=""):
        return {"text": "Laut Suche: Weihnachtsmarkt.", "sources": []}
    h.web_search = suche
    _ev, prompt = strom(c, f"Schau dir das an {U}/robot2")
    check("Laut Suche: Weihnachtsmarkt." in prompt, "Ersatzsuche kommt bei der KI an")

    # 6) ehrliche Aussage bleibt stehen
    if browser:
        s = "Ich habe den Link geöffnet, das ist ein Ticket-Shop."
        check(h.wahr_text(s, link) == s, f"„Link geöffnet“ bleibt stehen: {h.wahr_text(s, link)}")
    # 7) lokales Modell: Inhalt geht beim Kürzen nicht verloren
    lang = "A" * 9000 + "\n\n" + h._LINK_A + "\nPreis 19,95\n" + h._LINK_E + "\n\n" + "B" * 9000
    aus = h._agent2_system_local(lang, "t", "was kostet das")
    check("Preis 19,95" in aus, "Inhalt überlebt die Kürzung fürs lokale Modell")
    asyncio.base_events.BaseEventLoop.getaddrinfo = echt_auf


from fastapi.testclient import TestClient  # noqa: E402

auth = {"Authorization": "Basic " + base64.b64encode(b"jarvis:geheimes-passwort-123").decode()}
with TestClient(h.app, headers=auth) as c:
    run(c)
print("\nFEHLER:" if fehler else "\nAlles OK", *fehler, sep="\n  ")
sys.stdout.flush()
os._exit(1 if fehler else 0)
