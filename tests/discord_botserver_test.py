"""Discord-Bots auf eigenem Botserver (Kirakodo/Devsven_DiscordBot_AMP): Verbinden, Umziehen (Tokens, Einstellungen,
devsven-Zugang, Spotify, KI ziehen mit), Fenster/Werkzeuge leiten weiter, Jarvis startet keine eigenen Bots mehr,
Brücke (Schlüssel, voller Jarvis, KI, Push/Gedächtnis nachgereicht, Spotify-Schlüssel), App-Alarme, Sprache, Zurückholen.
Der Botserver ist hier nachgebaut (kein Netz). Aufruf: python tests/discord_botserver_test.py
"""
import asyncio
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
tmp = Path(tempfile.mkdtemp(prefix="hud-dcs-"))
shutil.copy2(ROOT / "server" / "hud" / "hud_server.py", tmp / "hud_server.py")
(tmp / "autoupdate.flag").write_text("0", encoding="ascii")
for k in [k for k in os.environ if k.startswith(("JARVIS_", "OPENJARVIS_"))]:
    os.environ.pop(k)
os.environ["JARVIS_DISCORD_OFF"] = "1"
os.chdir(tmp)
sys.path.insert(0, str(tmp))
import hud_server as h  # noqa: E402
import httpx  # noqa: E402
from fastapi import FastAPI, Request  # noqa: E402

fehler = []


def check(ok, msg):
    print(("OK   " if ok else "FEHL ") + str(msg)[:300])
    if not ok:
        fehler.append(str(msg)[:300])


KEY = "dcb_" + "test" * 6
TOKEN = "MTIzNDU2Nzg5MDEyMzQ1Njc4" + "." + "GaBcDe" + "." + "abcdefghijklmnopqrstuvwxyz0123456789AB"  # Attrappe

# ---------- nachgebauter Botserver ----------
bs = FastAPI()
seen: list = []
B = {"umzug": None, "aus": False}


def _ok(r: Request) -> bool:
    return r.headers.get("x-bot-key") == KEY


@bs.middleware("http")
async def _auth(request: Request, call_next):
    from fastapi.responses import JSONResponse
    seen.append((request.method, request.url.path, dict(request.query_params)))
    if not _ok(request):
        return JSONResponse({"fehler": "Schlüssel"}, status_code=401)
    return await call_next(request)


@bs.get("/api/status")
async def _st():
    return {"ok": True, "version": "abc1234def", "bots": [{"id": "b1", "name": "DJ", "status": "online"}], "devsven": {"ok": True}}


@bs.post("/api/umzug")
async def _umzug(r: Request):
    B["umzug"] = await r.json()
    return {"ok": True, "bots": len(B["umzug"]["secrets"].get("discord_bots") or []), "eintraege": len(B["umzug"]["kv"]), "jarvis_url": "https://1.2.3.4:8765"}


@bs.get("/api/export")
async def _export():
    return {"secrets": {"discord_bots": [{"id": "b1", "name": "DJ vom Server", "token": TOKEN, "rolle": "beides", "autostart": False}]},
            "kv": {"discord_log": [{"frage": "vom Server"}], "dca_xp": {"b1:1:2": {"xp": 50}}, "fremd": 1}}


@bs.post("/api/bots/aus")
async def _aus():
    B["aus"] = True
    return {"ok": True}


@bs.get("/j/discord")
async def _get():
    return {"bots": [{"id": "b1", "name": "DJ", "status": "online"}], "pakete": {"bereit": True}}


@bs.post("/j/discord")
async def _post(r: Request):
    return {"ok": True, "meldung": "vom Botserver", "echo": await r.json()}


@bs.get("/j/discord/auto")
async def _aget(bot: str = ""):
    return {"auto": {"bot": bot}}


@bs.get("/j/discord/spotify")
async def _sp():
    return {"playlists": [{"id": "p", "name": "Chill"}]}


@bs.post("/api/werkzeug")
async def _wz(r: Request):
    d = await r.json()
    return {"ergebnis": {"meldung": f"Botserver führte {d['name']} aus", "args": d["args"]}}


@bs.post("/api/alarm")
async def _alarm(r: Request):
    B.setdefault("alarme", []).append(await r.json())
    return {"ok": True}


@bs.post("/api/spotify")
async def _spot(r: Request):
    B["spotify"] = await r.json()
    return {"ok": True}


_orig_req = h._dcs_req


async def fake_req(method, path, body=None, params=None, timeout=30.0, conf=None):
    c = conf or h._dcs_conf()
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=bs), base_url="http://bs") as hc:
        r = await hc.request(method, path, json=body, params=params, headers={"X-Bot-Key": str(c.get("key") or "")})
    h._dcs.update(online=r.status_code != 401, t=h.time.time(), fehler="")
    return r
h._dcs_req = fake_req


async def main():
    h._db_init()
    h._listen_init()
    c = httpx.AsyncClient(transport=httpx.ASGITransport(app=h.app), base_url="http://test")
    ctx = {"dev": "t", "origin": "test"}

    # Ausgangslage: ein Bot in Jarvis, devsven verbunden, Spotify, Verlauf
    s = h._secrets_load()
    s.update(discord_bots=[{"id": "b1", "name": "DJ", "token": TOKEN, "rolle": "beides", "autostart": True}],
             spotify_client_id="cid", spotify_refresh_token="rt1", github_token="ght",
             systems=[{"id": "d1", "type": "devsven", "url": "https://devsven.de/_scripts/php/interface/apps_jarvis.php", "password": "dsvkey"},
                      {"id": "x", "type": "website", "url": "https://example.org"}])
    h._secrets_save(s)
    h._kv_set("discord_besitzer", [{"id": "42", "name": "Sven"}])
    h._kv_set("dca_xp", {"b1:1:2": {"xp": 10}})
    h._kv_set("dcx_offen", [1])
    h._kv_set("user_name", "Sven")
    h._kv_set("anderes", "bleibt")

    check(not h._dc_extern(), "Ohne Botserver: Bots laufen in Jarvis")
    g = (await c.get("/j/discord")).json()
    check("bots" in g and g.get("botserver", {}).get("verbunden") is False, f"Fenster zeigt Botserver-Stand {g.get('botserver')}")

    # Verbinden
    r = await h.dcs_verbinden("1.2.3.4:8790", "zu-kurz")
    check(r.get("fehler") and "16" in r["fehler"], "Zu kurzer Schlüssel abgelehnt")
    r = await h.dcs_verbinden("1.2.3.4:8790", "falsch" * 4)
    check(r.get("fehler") and "Schlüssel" in r["fehler"], f"Falscher Schlüssel: {r.get('fehler')}")
    r = (await c.post("/j/discord/server", json={"aktion": "verbinden", "url": "1.2.3.4:8790", "schluessel": KEY})).json()
    check(r.get("ok") and r["botserver"]["verbunden"] and not r["botserver"]["extern"], f"Verbunden, noch nicht umgezogen: {r.get('meldung')}")
    check(h._dcs_conf()["url"] == "https://1.2.3.4:8790", "Adresse bekommt https://")

    # Umziehen (Werkzeug fragt vorher)
    r = await h.tool_run("discord_server", {"was": "umziehen"}, ctx)
    check(r.get("_needs_ok"), "Umziehen per Werkzeug fragt vorher")
    r = await h.tool_run("discord_server", {"was": "status"}, ctx)
    check(not r.get("_needs_ok") and "1 Bots online" in (r.get("meldung") or "").replace("1 von 1", "1"), f"Status ohne Rückfrage: {r.get('meldung')}")
    stopped = []

    async def fake_stop(bid):
        stopped.append(bid)
        h._dc_run.pop(bid, None)
        return {"ok": True}
    h.dc_stop = fake_stop
    h._dc_run["b1"] = {"status": "online"}
    r = await h.tool_run("discord_server", {"was": "umziehen"}, ctx, confirmed=True)
    u = B["umzug"] or {}
    check(r.get("ok") and h._dc_extern(), f"Umgezogen: {r.get('meldung')}")
    check(stopped == ["b1"], "Eigene Bots in Jarvis gestoppt (sonst laufen sie doppelt)")
    sec = u.get("secrets", {})
    check(sec.get("discord_bots", [{}])[0].get("token") == TOKEN and sec.get("spotify_refresh_token") == "rt1" and sec.get("github_token") == "ght",
          "Tokens, Spotify und GitHub ziehen mit")
    check([x["type"] for x in sec.get("systems", [])] == ["devsven"] and sec["systems"][0]["password"] == "dsvkey", "Nur der devsven-Zugang zieht mit")
    kv = u.get("kv", {})
    check({"discord_besitzer", "dca_xp", "dcx_offen", "user_name"} <= set(kv) and "anderes" not in kv, f"Einstellungen/Verläufe ziehen mit: {sorted(kv)}")
    check(u.get("jarvis", {}).get("port") == h.PORT, "Botserver erfährt Jarvis' Port (für die Brücke)")

    # Jarvis startet keine eigenen Bots mehr
    r = await h.dc_start("b1")
    check("Botserver" in (r.get("fehler") or ""), f"dc_start in Jarvis verweigert: {r}")

    # Fenster leitet weiter
    g = (await c.get("/j/discord")).json()
    check(g["bots"][0]["name"] == "DJ" and g["botserver"]["extern"], "GET /j/discord kommt vom Botserver + Botserver-Stand")
    r = (await c.post("/j/discord", json={"aktion": "play", "id": "b1", "suche": "Get Lucky"})).json()
    check(r.get("meldung") == "vom Botserver" and r["echo"]["suche"] == "Get Lucky", "POST /j/discord geht an den Botserver")
    r = (await c.get("/j/discord/auto", params={"bot": "b1"})).json()
    check(r.get("auto", {}).get("bot") == "b1", "Automatik-Reiter mit ?bot= weitergeleitet")
    r = (await c.get("/j/discord/spotify")).json()
    check(r.get("playlists", [{}])[0].get("name") == "Chill", "Spotify-Listen weitergeleitet")

    # Werkzeuge laufen dort (Rückfragen bleiben in Jarvis)
    r = await h.tool_run("discord_laeuft", {"bot": "DJ"}, ctx)
    check("Botserver führte discord_laeuft aus" in (r.get("meldung") or ""), f"Werkzeug weitergeleitet: {r}")
    r = await h.tool_run("discord_kick_ban", {"aktion": "kick", "nutzer": "Tom"}, ctx)
    check(r.get("_needs_ok"), "Kick fragt weiter in Jarvis nach")
    r = await h.tool_run("discord_kick_ban", {"aktion": "kick", "nutzer": "Tom"}, ctx, confirmed=True)
    check("discord_kick_ban" in (r.get("meldung") or ""), "Nach Ja läuft Kick auf dem Botserver")
    r = await h.tool_run("discord_zeigen", {"tab": "server"}, ctx)
    check(r.get("_client", {}).get("discord", {}).get("tab") == "server", "Fenster öffnen bleibt in Jarvis")

    # Botserver aus: verständliche Meldung
    async def down(*a, **k):
        raise httpx.ConnectError("weg")
    h._dcs_req = down
    r = await h.tool_run("discord_laeuft", {}, ctx)
    check("nicht erreichbar" in (r.get("fehler") or ""), f"Botserver aus: {r.get('fehler')}")
    g = (await c.get("/j/discord")).json()
    check(g.get("bots") == [] and g.get("fehler") and g["botserver"]["online"] is False, "Fenster zeigt: Botserver nicht erreichbar")
    h._dcs_req = fake_req

    # Brücke
    r = await c.post("/j/discord/bruecke", json={"art": "ping"}, headers={"X-Bot-Key": "falsch" * 4})
    check(r.status_code == 401, "Brücke mit falschem Schlüssel: 401")
    hb = {"X-Bot-Key": KEY}
    r = (await c.post("/j/discord/bruecke", json={"art": "ping", "status": {"version": "v9"}}, headers=hb)).json()
    check(r.get("ok") and r.get("extern") and h.dcs_info()["version"] == "v9", "Ping: Botserver meldet sich")

    async def fake_ai(msgs, mt=300, temp=0.8, **k):
        return {"text": "KI: " + msgs[-1]["content"], "source": "extern"}
    h.ai_chat = fake_ai
    r = (await c.post("/j/discord/bruecke", json={"art": "ki", "messages": [{"role": "user", "content": "Hallo"}]}, headers=hb)).json()
    check(r.get("antwort", {}).get("text") == "KI: Hallo", "KI über Jarvis (Svens KI-Reihenfolge)")

    async def fake_assist(text, hist, dev="", ua="", wer=""):
        return {"text": f"Jarvis: {text} ({dev})"}
    h._ha_assist_run = fake_assist
    r = (await c.post("/j/discord/bruecke", json={"art": "assist", "text": "Licht an", "hist": []}, headers=hb)).json()
    check(r.get("antwort", {}).get("text") == "Jarvis: Licht an (discord)", "Voller Jarvis für Besitzer")
    pushes, fakten = [], []
    h.push_app = lambda text, title="", *a, **k: pushes.append((text, title, k.get("kind"))) or (True, "")
    h.fact_add = lambda text, *a, **k: fakten.append((text, a, k)) or 1
    r = (await c.post("/j/discord/bruecke", json={"art": "paket", "eintraege": [
        {"art": "push", "text": "Neues Ticket", "title": "Discord · Support", "kind": "discord"},
        {"art": "fakt", "text": "Bot ist auf Server X", "kind": "fakt", "source": "Discord", "ref": "discord:b1:1", "unique_ref": True}]}, headers=hb)).json()
    check(r.get("ok") and pushes == [("Neues Ticket", "Discord · Support", "discord")], "Push vom Botserver kommt aufs Handy")
    check(fakten and fakten[0][0] == "Bot ist auf Server X" and fakten[0][2].get("unique_ref"), "Gelerntes kommt ins Gedächtnis")
    r = (await c.post("/j/discord/bruecke", json={"art": "spotify", "spotify_refresh_token": "rt2"}, headers=hb)).json()
    check(r.get("ok") and h._secrets_load()["spotify_refresh_token"] == "rt2", "Neuer Spotify-Schlüssel vom Botserver übernommen")

    # Spotify-Schlüssel, den Jarvis austauscht, geht an den Botserver
    s = h._secrets_load()
    s["spotify_refresh_token"] = "rt3"
    h._secrets_save(s)
    h._dcs["t"] = h.time.time()
    real_sleep = asyncio.sleep
    n = {"x": 0}

    async def quick_sleep(sec):
        n["x"] += 1
        if n["x"] > 2:
            raise asyncio.CancelledError
        await real_sleep(0)
    h.asyncio.sleep = quick_sleep
    try:
        await h._dcs_loop()
    except asyncio.CancelledError:
        pass
    h.asyncio.sleep = real_sleep
    check(B.get("spotify", {}).get("spotify_refresh_token") == "rt3" and h._kv_get("dcs_sp_gemeldet") == "rt3", "Spotify-Schlüssel an den Botserver")

    # App-Überwachung → Discord
    h.alarm_raise("site:shop", "rot", "Apps", "Shop ist nicht erreichbar")
    h.alarm_raise("site:shop", "rot", "Apps", "Shop ist nicht erreichbar")
    h.alarm_clear("site:shop")
    h.alarm_clear("site:anders")
    await asyncio.sleep(0.3)
    al = B.get("alarme") or []
    check([a["art"] for a in al] == ["raise", "clear"] and al[0]["key"] == "site:shop", f"App-Alarm einmal gemeldet + Entwarnung: {al}")

    # Sprache
    for satz, soll in (("Zieh die Discord-Bots auf den Botserver um", "umziehen"), ("Devsven Botserver Status", "status"), ("Discord-Bot-Server Status", "status"),
                       ("Hol die Discord-Bots zurück in Jarvis", "zurueckholen"), ("Lagere die Discord-Bots auf den Botserver aus", "umziehen")):
        r = h.dc_nl(satz)
        check(r and r["tool"][0] == "discord_server" and r["tool"][1]["was"] == soll, f"„{satz}“ -> {r}")
    r = h.dc_nl("Verbinde den Devsven Botserver https://5.6.7.8:8790 Schlüssel " + KEY)
    check(r and r["tool"][1] == {"was": "verbinden", "url": "https://5.6.7.8:8790", "schluessel": KEY}, f"Verbinden per Sprache: {r}")
    r = h.dc_nl("Spiel Get Lucky im Discord")
    check(r and r["tool"][0] == "discord_abspielen", "Musik-Sätze gehen weiter")

    # Trennen geht erst nach Zurückholen
    r = await h.dcs_trennen()
    check(r.get("fehler"), "Trennen während die Bots dort laufen: erst zurückholen")

    # Zurückholen
    started = []

    async def fake_start(bid):
        started.append(bid)
        return {"ok": True}
    h.dc_start = fake_start
    s = h._secrets_load()
    s["discord_bots"][0]["autostart"] = True
    h._secrets_save(s)
    r = await h.tool_run("discord_server", {"was": "zurueckholen"}, ctx, confirmed=True)
    check(r.get("ok") and not h._dc_extern() and B["aus"], f"Zurückgeholt, dort aus: {r.get('meldung')}")
    check(h._dc_bots()[0]["name"] == "DJ vom Server" and h._kv_get("discord_log")[0]["frage"] == "vom Server"
          and h._kv_get("dca_xp")["b1:1:2"]["xp"] == 50 and h._kv_get("fremd") is None, "Stand vom Botserver übernommen (nur Discord-Daten)")
    check(started == [], "Bots mit Autostart aus bleiben aus")
    g = (await c.get("/j/discord")).json()
    check(g["botserver"]["verbunden"] and not g["botserver"]["extern"] and g["bots"][0]["name"] == "DJ vom Server", "Fenster wieder aus Jarvis")
    r = await h.dcs_trennen()
    check(r.get("ok") and not h._dcs_conf(), "Getrennt")

    # Fenster-Code
    html = (ROOT / "server" / "hud" / "index.html").read_text(encoding="utf-8")
    check('["server", "Botserver"]' in html and "function rSrv" in html and "dcb-srv-move" in html and "/j/discord/server" in html,
          "Fenster hat den Reiter Botserver")
    check("confirm(" not in html[html.index("function rSrv"):html.index("function rSrv") + 6000], "Keine Browser-Dialoge (zweimal tippen)")

    await c.aclose()
    print()
    print("Alles OK" if not fehler else f"{len(fehler)} Fehler:\n- " + "\n- ".join(fehler))
    return 1 if fehler else 0


sys.exit(asyncio.run(main()))
