"""YouTube für die Discord-Musik-Bots, ausfallsicher (Sven 18.12.: „darf nie passieren, auch nach Neuaufsetzen,
auch wenn HA ausfällt“). Prüft ohne Netz:
- Cookies prüfen (cookies.txt / JSON-Export, nur angemeldete), speichern, für die eigenen Bots bereitlegen,
- Abgleich: der Bot-Server bekommt die Cookies beim Ping, solange sein Stand abweicht (auch neu aufgesetzt),
- Cookies aus Home Assistant holen (/config/youtube_cookies.txt), alte Integration -> klarer Hinweis,
- Heimweg: HA lädt den Ton zu /j/heim/daten/<tok>, der Bot liest einmal /j/heim/strom/<tok> (danach gesperrt),
- Reihenfolge: gesperrte Clients -> Home Assistant -> Spiegel; HA weg -> Spiegel,
- Integration (bruecke.py): yt_info probiert Clients, yt_cookies, Ton in Stücken hochladen,
- Sprache: „YouTube-Stand der Musik-Bots“, „Hol die YouTube-Cookies aus Home Assistant“.
Aufruf: python tests/youtube_zugang_test.py
"""
import asyncio
import importlib.util
import json
import os
import shutil
import sys
import tempfile
import types
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

ROOT = Path(__file__).resolve().parent.parent
tmp = Path(tempfile.mkdtemp(prefix="hud-yt-"))
shutil.copy2(ROOT / "server" / "hud" / "hud_server.py", tmp / "hud_server.py")
(tmp / "autoupdate.flag").write_text("0", encoding="ascii")
for k in [k for k in os.environ if k.startswith(("JARVIS_", "OPENJARVIS_"))]:
    os.environ.pop(k)
os.environ.update({"JARVIS_DATA_DIR": str(tmp / "data"), "JARVIS_DISCORD_OFF": "1", "JARVIS_DC_POT": "0", "HF_HUB_OFFLINE": "1"})
os.chdir(tmp)
sys.path.insert(0, str(tmp))
import hud_server as h  # noqa: E402
import httpx  # noqa: E402

h._db_init()
fehler = []


def check(ok, msg):
    print(("OK   " if ok else "FEHL ") + str(msg)[:300])
    if not ok:
        fehler.append(str(msg)[:300])


GUT = ("# Netscape HTTP Cookie File\n"
       ".youtube.com\tTRUE\t/\tTRUE\t1999999999\tSID\tabc\n"
       "#HttpOnly_.youtube.com\tTRUE\t/\tTRUE\t1999999999\t__Secure-3PSID\tdef\n"
       ".example.com\tTRUE\t/\tFALSE\t0\tfremd\tx\n")

# --- Cookies prüfen
t, err = h.ytc_pruefen(GUT)
check(not err and "\tSID\tabc" in t and "__Secure-3PSID" in t and "example.com" not in t and t.startswith("# Netscape HTTP Cookie File"),
      f"cookies.txt: YouTube-Zeilen bleiben, #HttpOnly_ übernommen, fremde weg ({err})")
js = json.dumps([{"domain": ".youtube.com", "name": "LOGIN_INFO", "value": "v", "path": "/", "secure": True, "expirationDate": 1999999999.5}])
t2, err = h.ytc_pruefen(js)
check(not err and ".youtube.com\tTRUE\t/\tTRUE\t1999999999\tLOGIN_INFO\tv" in t2, f"JSON-Export einer Erweiterung wird umgewandelt ({err})")
_, err = h.ytc_pruefen(".youtube.com\tTRUE\t/\tTRUE\t0\tPREF\tx\n")
check("nicht angemeldet" in err, f"ohne Anmelde-Cookies -> klarer Fehler ({err})")
_, err = h.ytc_pruefen("hallo welt")
check("Keine YouTube-Cookies" in err, f"Müll -> Fehler ({err})")

# --- Speichern
r = h.ytc_setzen(GUT, "Jarvis")
ck = h.DC_DIR / "cookies.txt"
check(r.get("ok") and r.get("neu") and ck.exists() and "\tSID\tabc" in ck.read_text(encoding="utf-8"), f"gespeichert + für eigene Bots bereitgelegt ({r})")
check(h.ytc_setzen(GUT, "Jarvis").get("neu") is False, "gleiche Cookies nochmal -> nichts Neues")
ck.unlink()
h.ytc_lokal_schreiben()
check(ck.exists(), "Datei weg (z. B. neu aufgesetzt) -> wird aus Jarvis neu geschrieben")
check("Discord-Bots → Bot-Server → YouTube" in h._dc_grund("Sign in to confirm you're not a bot"), "Sperr-Grund sagt, wo die Cookies hingehören")

# --- Abgleich mit dem Bot-Server
from fastapi.testclient import TestClient  # noqa: E402

s = h._secrets_load()
s["discord_server"] = {"url": "https://bot.example:8790", "key": "k" * 32, "an": True}
h._secrets_save(s)
c = TestClient(h.app)
hd = {"X-Bot-Key": "k" * 32}
j = c.post("/j/discord/bruecke", json={"art": "ping", "yt_hash": ""}, headers=hd).json()
check(j.get("yt_cookies") == h._ytc_text() and j.get("yt_hash") == h._ytc_hash(h._ytc_text()), "Bot-Server ohne Cookies bekommt sie beim Ping")
j = c.post("/j/discord/bruecke", json={"art": "ping", "yt_hash": h._ytc_hash(h._ytc_text()),
                                         "status": {"yt": {"token": True, "cookies": True}}}, headers=hd).json()
check("yt_cookies" not in j and h._dcs["status"]["yt"]["token"], "gleicher Stand -> keine Cookies, Status des Bot-Servers gemerkt")
check(c.post("/j/discord/bruecke", json={"art": "ping"}, headers={"X-Bot-Key": "falsch"}).status_code == 401, "falscher Schlüssel -> nichts")
info = c.get("/j/discord").json().get("botserver", {}).get("youtube") or h.ytc_info()
check(info.get("cookies") and info.get("quelle") == "Jarvis", f"Fenster zeigt den Cookie-Stand ({info.get('quelle')})")

# --- Cookies aus Home Assistant
HA = "homeassistant-abcd1234"
h._esp_ha_list = lambda: [HA]
ha_antwort = {}
pc_calls = []


async def fake_pc_call(dev, action, args, timeout=25.0, target=""):
    pc_calls.append((action, dict(args), target))
    if action == "yt_cookies":
        return dict(ha_antwort)
    if action == "yt_ton":
        return dict(ton_antwort)
    return {"fehler": "?"}


h.pc_call = fake_pc_call
NEU = GUT.replace("abc", "neu")
ha_antwort.update(da=True, hash="h1", text=NEU)
r = asyncio.run(h.ytc_von_ha())
check(r.get("neu") and "\tSID\tneu" in h._ytc_text() and h._kv_get("ytc_info", {}).get("quelle") == "Home Assistant",
      f"Cookies aus HA übernommen ({r.get('meldung') or r.get('fehler')})")
ha_antwort.clear()
ha_antwort.update(da=True, hash="h1")
r = asyncio.run(h.ytc_von_ha())
check(r.get("ok") and pc_calls[-1][1].get("hash") == "h1" and "schon" in r.get("meldung", ""), "HA unverändert -> nichts zu tun (Hash wird mitgeschickt)")
ha_antwort.clear()
ha_antwort.update(da=False)
check("youtube_cookies.txt" in asyncio.run(h.ytc_von_ha()).get("fehler", ""), "keine Datei in HA -> sagt, wo sie hin muss")
ha_antwort.clear()
ha_antwort.update(fehler="Home Assistant kennt den Auftrag yt_cookies nicht (Integration aktualisieren?).")
check("zu alt" in asyncio.run(h.ytc_von_ha()).get("fehler", ""), "alte Integration -> Hinweis aktualisieren")

# --- Heimweg
ton_antwort = {"titel": "Sweet Dreams", "dauer": 179, "url": "https://www.youtube.com/watch?v=abcdefghijk"}


async def heimweg():
    tr = httpx.ASGITransport(app=h.app)
    async with httpx.AsyncClient(transport=tr, base_url="http://jarvis") as ac:
        r = await h.heim_ton_job("ytsearch1:Sweet Dreams")
        tok = r["pfad"].rsplit("/", 1)[-1]
        check(r["titel"] == "Sweet Dreams" and pc_calls[-1][0] == "yt_ton" and pc_calls[-1][2] == HA and pc_calls[-1][1]["job"] == tok,
              "Auftrag an die HA-Brücke mit Auftragsnummer")
        check(r["pfad"] in h.PUBLIC_PATHS, "Strom-Adresse ist ohne Passwort lesbar (Bot-Server, ffmpeg)")
        check(f"/j/heim/daten/{tok}" not in h.PUBLIC_PATHS, "Hochladen nur mit Jarvis-Anmeldung (HA)")

        async def stuecke():
            for i in range(5):
                yield bytes([i]) * 1000

        up = await ac.post(f"/j/heim/daten/{tok}", content=stuecke())
        check(up.status_code == 200, "HA lädt den Ton hoch")
        got = await ac.get(r["pfad"])
        check(got.status_code == 200 and got.content == b"".join(bytes([i]) * 1000 for i in range(5)), f"Bot liest genau den Ton ({len(got.content)} Bytes)")
        check(r["pfad"] not in h.PUBLIC_PATHS, "danach ist die Adresse wieder zu")
        check((await ac.get(r["pfad"])).status_code in (401, 404), "zweites Lesen geht nicht")
        check((await ac.post("/j/heim/daten/unbekannt", content=b"x")).status_code == 404, "unbekannter Auftrag -> 404")
        j = (await ac.post("/j/discord/bruecke", json={"art": "heim_ton", "quelle": "ytsearch1:x"}, headers=hd)).json()
        check(j.get("ok") and j.get("pfad", "").startswith("/j/heim/strom/"), "Bot-Server fragt über die Brücke nach dem Heimweg")
        check(not h.ytc_info().get("heim_fehler") and h.ytc_info().get("heim_ok_t"), "Heimweg ok wird angezeigt")
        r2 = await h.heim_ton_job("ytsearch1:Kaputt")
        tok2 = r2["pfad"].rsplit("/", 1)[-1]
        f = await ac.post(f"/j/heim/fehler/{tok2}", content=b'{"fehler": "YouTube HTTP 403"}', headers=hd)
        check(f.status_code == 200 and "403" in h.ytc_info().get("heim_fehler", ""), f"HA meldet den Grund, Fenster zeigt ihn ({h.ytc_info().get('heim_fehler')})")
        got2 = await ac.get(r2["pfad"])
        check(got2.status_code == 200 and got2.content == b"", "Bot bekommt sofort Ende statt zu warten")


asyncio.run(heimweg())
ton_antwort = {"fehler": "Home Assistant kennt den Auftrag yt_ton nicht (Integration aktualisieren?)."}
try:
    asyncio.run(h.heim_ton_job("ytsearch1:x"))
    check(False, "alte Integration -> Fehler")
except RuntimeError as exc:
    check("zu alt" in str(exc) and not any(p.startswith("/j/heim/strom/") for p in h.PUBLIC_PATHS if p.endswith(pc_calls[-1][1]["job"])),
          f"alte Integration -> klarer Fehler, Adresse wieder zu ({exc})")
h._esp_ha_list = lambda: []
try:
    asyncio.run(h.heim_ton_job("ytsearch1:x"))
    check(False, "ohne HA -> Fehler")
except RuntimeError as exc:
    check("nicht mit Jarvis verbunden" in str(exc), "ohne HA -> Fehler")

# --- Reihenfolge der Stufen
SPERRE = "ERROR: [youtube] abc: Sign in to confirm you're not a bot."


def gesperrt(src, flat=False, fehler_ueberspringen=False, clients=None, netz=None):
    if src.startswith("scsearch"):
        return {"entries": [None]}
    raise RuntimeError(SPERRE)


spiegel = []
alt_get, alt_client = h.httpx.get, h.httpx.Client
h.httpx.get = lambda *a, **k: spiegel.append(a) or (_ for _ in ()).throw(httpx.ConnectError("aus"))
h.httpx.Client = lambda **kw: alt_client(transport=httpx.MockTransport(lambda r: spiegel.append(str(r.url)) or httpx.Response(503)), **kw)
h._dc_ytdlp_info = gesperrt
heim = []
h._dc_heim_fn = lambda q: heim.append(q) or {"stream": "https://jarvis/j/heim/strom/x", "titel": "Sweet Dreams", "dauer": 179}
try:
    r = h._dc_stream_sync({"suche": "Sweet Dreams"})
    check(r.get("ueber") == "Home Assistant" and r.get("heim") == "ytsearch1:Sweet Dreams" and heim and spiegel,
          f"alles auf dem Server gesperrt -> erst eigene Wege + Spiegel, Home Assistant nur als Notfall ({r.get('ueber')}, {len(spiegel)} Spiegel-Anfragen)")
    check(h._dc_yt_status().get("sperre_t") > 0, "Sperre wird gemerkt (Hinweis „Cookies abgelaufen?“)")
    gefragt = []
    h._dc_ytdlp_info = lambda src, **kw: gefragt.append(src) or gesperrt(src, **kw)
    heim.clear()
    r = h._dc_stream_sync({"suche": "Fart Beat"})
    check(r.get("ueber") == "Home Assistant" and gefragt and gefragt[0] == "ytsearch1:Fart Beat",
          f"Sven 18.12.: autark -> der Server versucht es auch bei Sperre erst selbst, HA zuletzt ({gefragt[:3]})")
    h._dc_ytdlp_info = gesperrt

    def ha_weg(q):
        raise RuntimeError("Home Assistant ist nicht mit Jarvis verbunden")

    h._dc_heim_fn = ha_weg
    try:
        h._dc_stream_sync({"suche": "Sweet Dreams"})
        check(False, "HA weg + alles gesperrt -> Fehler")
    except h._DcNichtAbspielbar as exc:
        check(spiegel and "Spiegel" in exc.grund, f"HA fällt aus -> Spiegel werden trotzdem probiert ({len(spiegel)} Anfragen)")
        check("nicht mit Jarvis verbunden" in h._dc_yt_status().get("heim_fehler", ""), "HA-Fehler steht im Status")
finally:
    h.httpx.get, h.httpx.Client = alt_get, alt_client

# --- Sprache
nl = h.dc_nl("Wie ist der YouTube-Zugang der Musik-Bots?")
check(nl and nl["tool"] == ("discord_server", {"was": "youtube"}), f"Sprache: YouTube-Stand ({nl})")
nl = h.dc_nl("Hol die YouTube-Cookies aus Home Assistant")
check(nl and nl["tool"] == ("discord_server", {"was": "cookies_von_ha"}), f"Sprache: Cookies aus HA holen ({nl})")
r = asyncio.run(h.ytc_status_text())
check("Token-Helfer" in r["meldung"] and "Cookies hinterlegt" in r["meldung"], r["meldung"])
check(h.TOOLS["discord_server"]["lesen_wenn"]({"was": "youtube"}), "YouTube-Stand ohne Rückfrage")

# --- Integration in Home Assistant (bruecke.py) ohne HA: Module als Attrappen
pkg = types.ModuleType("jarvis_ha")
pkg.__path__ = [str(ROOT / "custom_components" / "jarvis")]
sys.modules["jarvis_ha"] = pkg
ha = types.ModuleType("homeassistant")
ha.__path__ = []
sys.modules["homeassistant"] = ha
ha_core = types.ModuleType("homeassistant.core")
ha_core.HomeAssistant = object
sys.modules["homeassistant.core"] = ha_core
ha_const = types.ModuleType("homeassistant.const")
ha_const.__version__ = "2026.12.0"
sys.modules["homeassistant.const"] = ha_const


def lade(name):
    spec = importlib.util.spec_from_file_location(f"jarvis_ha.{name}", ROOT / "custom_components" / "jarvis" / f"{name}.py")
    m = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = m
    spec.loader.exec_module(m)
    return m


try:
    import aiohttp  # noqa: F401
except ImportError:
    h._pip_install("aiohttp")
lade("systemwerte")
br = lade("bruecke")

yt_calls = []


class FakeYDL:
    def __init__(self, opts):
        self.opts = opts

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def extract_info(self, q, download=False):
        cl = tuple(((self.opts.get("extractor_args") or {}).get("youtube") or {}).get("player_client") or ())
        yt_calls.append(cl)
        if cl != ("tv_simply",):
            raise RuntimeError("Requested format is not available")
        return {"entries": [{"url": "https://rr.googlevideo.com/a", "title": "Sweet Dreams", "duration": 179, "webpage_url": "https://www.youtube.com/watch?v=abcdefghijk"}]}


sys.modules["yt_dlp"] = types.SimpleNamespace(YoutubeDL=FakeYDL)
r = br.yt_info("ytsearch1:Sweet Dreams")
check(r["stream"] == "https://rr.googlevideo.com/a" and yt_calls == [("android_vr",), (), ("tv_simply",)],
      f"HA: Clients ohne JS nacheinander, bis einer Ton liefert ({yt_calls})")

cfg = tmp / "haconfig"
cfg.mkdir()


class FakeHass:
    class config:  # noqa: N801
        @staticmethod
        def path(n):
            return str(cfg / n)

    async def async_add_executor_job(self, fn, *a):
        return fn(*a)

    def async_create_background_task(self, coro, name):
        return asyncio.ensure_future(coro)


hochgeladen = {}


class FakeClient:
    async def post_stream(self, path, data, device=""):
        buf = b""
        if isinstance(data, (bytes, bytearray)):  # aiohttp nimmt auch fertige Bytes
            buf = bytes(data)
        else:
            async for c in data:
                buf += c
        hochgeladen[path] = buf
        return 200


bridge = br.JarvisBridge(FakeHass(), FakeClient(), "ha-1")
r = asyncio.run(bridge._a_yt_cookies({}))
check(r == {"da": False}, "HA ohne Datei -> da: False")
(cfg / "youtube_cookies.txt").write_text(GUT, encoding="utf-8")
r = asyncio.run(bridge._a_yt_cookies({}))
check(r.get("da") and r.get("text") == GUT and r.get("hash"), "HA liefert die Datei")
check("text" not in asyncio.run(bridge._a_yt_cookies({"hash": r["hash"]})), "gleicher Hash -> Text nicht nochmal")

# Ton in Stücken: kleiner Webserver mit Range wie googlevideo
from aiohttp import web  # noqa: E402

DATEN = bytes(range(256)) * 40000  # ~10 MB
br.YT_STUECK = 3 * 1024 * 1024


async def ton(request):
    rng = request.headers.get("Range", "")
    a, b = rng.split("=")[1].split("-")
    a, b = int(a), min(int(b), len(DATEN) - 1)
    return web.Response(status=206, body=DATEN[a:b + 1], headers={"Content-Range": f"bytes {a}-{b}/{len(DATEN)}"})


async def hochladen_test():
    app = web.Application()
    app.router.add_get("/a", ton)
    run = web.AppRunner(app)
    await run.setup()
    site = web.TCPSite(run, "127.0.0.1", 0)
    await site.start()
    port = site._server.sockets[0].getsockname()[1]
    await bridge._yt_hochladen("ab" * 16, f"http://127.0.0.1:{port}/a", {"User-Agent": "x", "Cookie": "geheim"})
    await run.cleanup()


asyncio.run(hochladen_test())
check(hochgeladen.get("/j/heim/daten/" + "ab" * 16) == DATEN, f"HA lädt den Ton in Stücken komplett hoch ({len(hochgeladen.get('/j/heim/daten/' + 'ab' * 16, b''))} Bytes)")


# Direkt geht nicht (YouTube 403 auf den Ton) -> HA lädt selbst mit yt-dlp und reicht die Datei weiter
class LadeYDL:
    def __init__(self, opts):
        self.opts = opts

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def download(self, urls):
        cl = tuple(((self.opts.get("extractor_args") or {}).get("youtube") or {}).get("player_client") or ())
        lade_calls.append((cl, urls))
        if cl != ("android_vr",):
            raise RuntimeError("HTTP Error 403")
        Path(self.opts["outtmpl"]).write_bytes(DATEN[:500000])


lade_calls = []
sys.modules["yt_dlp"] = types.SimpleNamespace(YoutubeDL=LadeYDL)


async def ersatz_test():
    app = web.Application()
    app.router.add_get("/a", lambda r: web.Response(status=403))
    run = web.AppRunner(app)
    await run.setup()
    site = web.TCPSite(run, "127.0.0.1", 0)
    await site.start()
    port = site._server.sockets[0].getsockname()[1]
    await bridge._yt_hochladen("cd" * 16, f"http://127.0.0.1:{port}/a", {}, seite="https://www.youtube.com/watch?v=abcdefghijk")
    await run.cleanup()


asyncio.run(ersatz_test())
check(hochgeladen.get("/j/heim/daten/" + "cd" * 16) == DATEN[:500000] and lade_calls and lade_calls[0][0] == ("android_vr",),
      f"YouTube direkt 403 -> HA lädt mit yt-dlp (android_vr) und reicht weiter ({len(hochgeladen.get('/j/heim/daten/' + 'cd' * 16, b''))} Bytes)")
check("/j/heim/fehler/" + "cd" * 16 not in hochgeladen, "kein Fehler gemeldet, wenn der Ersatzweg klappt")
lade_calls.clear()
LadeYDL.download = lambda self, urls: (_ for _ in ()).throw(RuntimeError("HTTP Error 403"))
asyncio.run(ersatz_test())
f = hochgeladen.get("/j/heim/fehler/" + "cd" * 16, b"")
check(b"403" in f, f"geht beides nicht -> HA meldet den Grund an Jarvis ({f[:120]!r})")
try:
    asyncio.run(bridge._a_yt_ton({"quelle": "https://evil.example/x", "job": "ab" * 16}))
    check(False, "fremde Quelle -> abgelehnt")
except br.BridgeError:
    check(True, "HA holt nur YouTube")
check("(lan|tk|ble|usb|yt)_[a-z_]+$" in Path(br.__file__).read_text(encoding="utf-8"), "HA nimmt yt_-Aufträge an")
man = json.loads((ROOT / "custom_components" / "jarvis" / "manifest.json").read_text(encoding="utf-8"))
check(man["version"] != "1.3.0", f"Integrations-Version erhöht ({man['version']}), damit HACS das Update anbietet")

# --- Anmeldung am PC: Jarvis öffnet die Seite, Sven meldet sich nur an
ck = [{"domain": ".youtube.com", "name": "LOGIN_INFO", "value": "x", "path": "/", "secure": True, "expires": 1999999999},
      {"domain": ".google.com", "name": "SID", "value": "s", "path": "/", "secure": True, "expires": 1999999999},
      {"domain": ".evil.com", "name": "a", "value": "b", "path": "/", "secure": False, "expires": -1}]
nt = h._ytl_netscape(ck)
check("LOGIN_INFO" in nt and "\tSID\ts" in nt and "evil" not in nt, "Browser-Cookies -> cookies.txt (nur YouTube/Google)")
for q in ["Melde YouTube für die Musik-Bots an", "melde dich bei youtube an für discord"]:
    check(h._dcs_nl(q) == {"tool": ("discord_server", {"was": "youtube_anmelden"})}, f"Sprache: {q}")
check(h._dcs_nl("Spiel Chill von YouTube auf dem Discord-Bot") is None, "Abspiel-Wunsch wird nicht zur Anmeldung")
gerufen, pushes = [], []


async def fake_pc_call(dev, action, args=None, timeout=30.0, target=None):
    gerufen.append((action, args, timeout))
    return {"ok": True, "text": nt}


h.pc_call = fake_pc_call
h.push_app = lambda *a, **k: pushes.append(a[0] if a else "")
h._pc_target = lambda dev="": "pc1"


async def anmelde_test():
    r = await h.ytc_anmelden_start("pc1")
    await h._ytl_lauf["task"]
    return r


r = asyncio.run(anmelde_test())
check(r.get("ok") and gerufen and gerufen[0][0] == "yt_login" and gerufen[0][2] >= 600, f"Anmeldung läuft im Hintergrund am PC ({r}, {gerufen})")
check(h.ytc_info().get("cookies") and h.ytc_info().get("quelle") == "Anmeldung am PC", f"Cookies nach Anmeldung gespeichert ({h.ytc_info()})")
check(pushes and "Angemeldet" in pushes[-1], f"Push nach Anmeldung ({pushes})")
h._pc_target = lambda dev="": None
r = asyncio.run(h.ytc_anmelden_start(""))
check(r.get("fehler") and "Handy" in r["fehler"], "Kein PC offen -> klare Meldung")

print("\n" + ("ALLES OK" if not fehler else f"{len(fehler)} FEHLER"))
sys.exit(1 if fehler else 0)
