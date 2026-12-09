"""Jarvis HUD - kleiner lokaler Server fuer die eigene Jarvis-Ansicht.

* liefert index.html aus
* /stats      -> CPU, RAM, Festplatte, Laufzeit, Akku (psutil)
* /graph      -> Wissens-Netz aus Jarvis' Gedaechtnis (nur lesend)
* /api/...    -> leitet an den OpenJarvis-Server (127.0.0.1:8000) weiter,
                 inkl. Streaming; dadurch braucht die Seite kein CORS.

Lauscht standardmaessig nur auf 127.0.0.1.

Server-Betrieb (AMP): alles ueber Umgebungsvariablen.
* JARVIS_HUD_HOST      Bind-Adresse (Standard 127.0.0.1)
* JARVIS_HUD_PASSWORD  wenn gesetzt: Login per HTTP-Basic (Benutzer egal), Sperre nach 10 Fehlversuchen
* JARVIS_HUD_CERT/KEY  wenn gesetzt: HTTPS direkt im HUD (Modus "direct")
* OPENJARVIS_API_KEY   wird serverseitig an den Jarvis-Server gehaengt
* JARVIS_OLLAMA        Ollama-Adresse fuer /models

PC-Betrieb (Sprache wird am PC erkannt, nur Text geht zum Server):
* JARVIS_BACKEND           Server-Adresse aus der AMP-Konsole + /api
* JARVIS_BACKEND_PASSWORD  HUD-Passwort des Servers
* JARVIS_BACKEND_CERT      Pfad zum Server-Zertifikat (eigenes Zertifikat, wird festgepinnt)
* JARVIS_BACKEND_FINGERPRINT  SHA-256 aus der AMP-Konsole; holt und pinnt das Zertifikat beim ersten Start
"""

from __future__ import annotations

import base64
import hmac
import io
import os
import re as _re_mod
import time
from pathlib import Path

import httpx
import psutil
import uvicorn
from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response, StreamingResponse

HERE = Path(__file__).resolve().parent
BACKEND = os.environ.get("JARVIS_BACKEND", "http://127.0.0.1:8000")
PORT = int(os.environ.get("JARVIS_HUD_PORT", "8765"))
HOST = os.environ.get("JARVIS_HUD_HOST", "127.0.0.1")
PASSWORD = os.environ.get("JARVIS_HUD_PASSWORD", "")
API_KEY = os.environ.get("OPENJARVIS_API_KEY", "")
OLLAMA = os.environ.get("JARVIS_OLLAMA", "http://127.0.0.1:11434")
# PC-Betrieb: Passwort des Server-HUDs, wenn JARVIS_BACKEND auf den Server zeigt
BACKEND_PASSWORD = os.environ.get("JARVIS_BACKEND_PASSWORD", "")

app = FastAPI(title="Jarvis HUD", docs_url=None, redoc_url=None)
def _backend_verify():
    """PC-Betrieb: eigenes Server-Zertifikat festpinnen (JARVIS_BACKEND_CERT = Pfad zur PEM-Datei)."""
    pem = os.environ.get("JARVIS_BACKEND_CERT", "")
    if not pem:
        return True
    import hashlib
    import ssl
    from urllib.parse import urlsplit
    fp = os.environ.get("JARVIS_BACKEND_FINGERPRINT", "").replace(":", "").strip().lower()
    if fp and not Path(pem).exists():
        # Erster Start: Zertifikat holen und nur speichern, wenn der Fingerabdruck aus der AMP-Konsole passt
        u = urlsplit(BACKEND)
        try:
            got = ssl.get_server_certificate((u.hostname, u.port or 443), timeout=10)
        except OSError as exc:
            print(f"Server nicht erreichbar, Zertifikat noch nicht geholt: {exc}", flush=True)
            return True  # Standardpruefung: eigenes Zertifikat wird abgelehnt, nichts unsicher
        if hashlib.sha256(ssl.PEM_cert_to_DER_cert(got)).hexdigest() != fp:
            raise SystemExit("Server-Zertifikat passt nicht zum Fingerabdruck aus remote.json - Abbruch.")
        Path(pem).write_text(got, encoding="ascii")
    if not Path(pem).exists():
        return True
    ctx = ssl.create_default_context(cafile=pem)
    ctx.check_hostname = False  # Zertifikat ist festgepinnt, Name egal
    return ctx


client = httpx.AsyncClient(base_url=BACKEND, timeout=httpx.Timeout(300.0, connect=5.0), verify=_backend_verify())
psutil.cpu_percent(None)  # erster Aufruf liefert sonst 0


def _password_ok(header: str) -> bool:
    if not header.lower().startswith("basic "):
        return False
    try:
        _, _, pw = base64.b64decode(header[6:]).decode("utf-8").partition(":")
    except Exception:
        return False
    return hmac.compare_digest(pw.encode(), PASSWORD.encode())


# ---------------- Ereignisse fuer die AMP-Konsole ----------------
# Zeilen landen in JARVIS_EVENT_LOG; start.sh zeigt sie live in der Konsole.
# Format "[Jarvis] Geraet verbunden: <id> (<ip>)" ist fuer AMPs Spielerliste gedacht.
EVENT_LOG = os.environ.get("JARVIS_EVENT_LOG", "")
PRESENCE_TIMEOUT = 120  # Sekunden ohne Anfrage -> getrennt
_online: dict[str, dict] = {}   # geraet -> {"ip", "seen", "since", "requests"}
_stats = {"requests": 0, "logins_failed": 0, "day": time.strftime("%Y-%m-%d")}


def event(msg: str) -> None:
    line = f"[Jarvis] {msg}"
    if EVENT_LOG:
        try:
            with open(EVENT_LOG, "a", encoding="utf-8") as fh:
                fh.write(line + "\n")
        except OSError:
            pass
    else:
        print(line, flush=True)


def _seen(device: str, ip: str) -> None:
    now = time.time()
    d = _online.get(device)
    if d is None:
        _online[device] = {"ip": ip, "seen": now, "since": now, "requests": 0}
        event(f"Gerät verbunden: {device} ({ip})")
    else:
        if d["ip"] != ip:
            event(f"Gerät {device} hat neue Adresse: {ip}")
            d["ip"] = ip
        d["seen"] = now


CONSOLE_CMDS = os.environ.get("JARVIS_CONSOLE_CMDS", "")
CONSOLE_HELP = ("Befehle: geraete | kick <id> | ban <id> | unban <id> | gesperrt | hilfe "
                "(<id> z. B. handy-ab12cd34, siehe 'geraete')")


def console_command(line: str) -> str:
    """Ein Befehl aus der AMP-Konsole oder einem AMP-Knopf (Spielerliste)."""
    parts = line.strip().split()
    if not parts:
        return ""
    cmd, arg = parts[0].lower().lstrip("/"), (parts[1] if len(parts) > 1 else "")
    if cmd in ("kick", "ban", "unban") and not arg:
        return f"Bitte Geraete-ID angeben: {cmd} <id>. " + CONSOLE_HELP
    if cmd == "kick":
        return device_kick(arg, by="AMP")
    if cmd == "ban":
        return device_kick(arg, ban=True, by="AMP")
    if cmd in ("unban", "entsperren"):
        return device_unban(arg)
    if cmd in ("gesperrt", "bans", "banlist"):
        b = _mod()["banned"]
        return ("Gesperrt: " + ", ".join(b)) if b else "Kein Geraet gesperrt."
    if cmd in ("geraete", "geräte", "devices", "list", "players"):
        if not _online:
            return "Kein Geraet online."
        names = _kv_get("device_names", {}) or {}
        return "Online: " + "; ".join(f"{k} ({names.get(k) or '-'}, {v['ip']})" for k, v in _online.items())
    if cmd in ("hilfe", "help", "?"):
        return CONSOLE_HELP
    return f"Unbekannter Befehl: {cmd}. " + CONSOLE_HELP


def _console_poll() -> None:
    if not CONSOLE_CMDS:
        return
    f = Path(CONSOLE_CMDS)
    try:
        if not f.exists() or f.stat().st_size == 0:
            return
        work = f.with_suffix(".work")
        f.replace(work)  # atomar uebernehmen, neue Zeilen landen wieder in der alten Datei
        lines = work.read_text(encoding="utf-8", errors="replace").splitlines()
        work.unlink()
    except OSError:
        return
    for line in lines[:50]:
        try:
            out = console_command(line)
        except Exception as e:  # noqa: BLE001
            out = f"Fehler: {e}"
        if out:
            event(out)


async def _presence_loop() -> None:
    last_status = 0.0
    tick = 0
    while True:
        await asyncio.sleep(1)
        _console_poll()
        tick += 1
        if tick % 15:
            continue
        now = time.time()
        for dev, d in list(_online.items()):
            if now - d["seen"] > PRESENCE_TIMEOUT:
                mins = int((d["seen"] - d["since"]) / 60)
                event(f"Gerät getrennt: {dev} ({d['ip']}) nach {mins} Min, {d['requests']} Anfragen")
                del _online[dev]
        if time.strftime("%Y-%m-%d") != _stats["day"]:
            _stats.update(requests=0, logins_failed=0, day=time.strftime("%Y-%m-%d"))
        if now - last_status >= 600:
            last_status = now
            vm = psutil.virtual_memory()
            event(f"Status: {len(_online)} Gerät(e) online, {_stats['requests']} Anfragen heute, "
                  f"{_stats['logins_failed']} Fehl-Logins heute, CPU {psutil.cpu_percent(None):.0f} %, RAM {vm.percent:.0f} %")


@app.on_event("startup")
async def _start_presence() -> None:
    if PASSWORD:  # nur auf dem Server (dort ist das Passwort gesetzt)
        asyncio.create_task(_presence_loop())


_fails: dict[str, list[float]] = {}
MAX_FAILS = int(os.environ.get("JARVIS_MAX_FAILS", "10") or 10)
FAIL_WINDOW = 60 * int(os.environ.get("JARVIS_LOCK_MINUTES", "15") or 15)


def _DEVICE_OK(dev: str) -> bool:
    return 0 < len(dev) <= 64 and all(c.isalnum() or c in "-_" for c in dev)


def _client_ip(request: Request) -> str:
    peer = request.client.host if request.client else "?"
    fwd = request.headers.get("x-forwarded-for", "")
    # Nur dem lokalen Tailscale-Proxy glauben; direkt von aussen zaehlt die echte Adresse
    return fwd.split(",")[0].strip() if fwd and peer == "127.0.0.1" else peer


# ---------------- Anmeldung per Cookie (Handy-App bleibt angemeldet) ----------------
# Basic-Auth bleibt fuer PC-Client und alte Lesezeichen. Zusaetzlich: Anmeldeseite + langlebiges Cookie,
# damit die App auf dem Startbildschirm (Android/iPhone) nicht bei jedem Start nach dem Passwort fragt.
SESSION_COOKIE = "jarvis_session"
SESSION_DAYS = int(os.environ.get("JARVIS_SESSION_DAYS", "180") or 180)
# Ohne Anmeldung erreichbar: nur App-Symbole, Manifest, Schriften und die Anmeldeseite selbst (nichts Privates)
PUBLIC_PATHS = {"/manifest.webmanifest", "/apple-touch-icon.png", "/apple-touch-icon-precomposed.png", "/favicon.ico",
                "/login", "/logout", "/assets/favicon.svg", "/assets/logo.svg", "/assets/icon-192.png",
                "/assets/icon-512.png", "/assets/icon-maskable-512.png", "/assets/apple-touch-icon.png"}
_session_key: list[bytes] = []


def _session_token() -> str:
    """Geheimes Token = HMAC(zufaelliger Server-Schluessel, Passwort). Neues Passwort -> alle Cookies ungueltig."""
    if not _session_key:
        import secrets as _secrets
        f = Path(os.environ.get("JARVIS_DATA_DIR", HERE / "data")) / "session.key"
        try:
            key = f.read_bytes()
        except OSError:
            key = b""
        if len(key) < 32:
            key = _secrets.token_bytes(32)
            try:
                f.parent.mkdir(parents=True, exist_ok=True)
                f.write_bytes(key)
                os.chmod(f, 0o600)
            except OSError:
                pass  # dann gilt das Cookie nur bis zum Neustart
        _session_key.append(key)
    return hmac.new(_session_key[0], PASSWORD.encode(), "sha256").hexdigest()


def _cookie_parse(c: str) -> tuple[bool, float, str]:
    """Cookie pruefen. Neu (v2): "2.<zeit>.<zufall>.<hmac>", einzeln widerrufbar (Kick/Ban je Geraet).
    Alt: nur das gemeinsame Token (bleibt gueltig, wird beim naechsten Aufruf still auf v2 umgestellt).
    Liefert (gueltig, ausgestellt_um, kennung)."""
    if not c:
        return False, 0.0, ""
    if c.startswith("2."):
        parts = c.split(".")
        if len(parts) != 5:
            return False, 0.0, ""
        ts_s, nonce, sig = parts[1], parts[2] + "." + parts[3], parts[4]
        want = hmac.new(_session_token().encode(), f"{ts_s}.{nonce}".encode(), "sha256").hexdigest()
        if not hmac.compare_digest(sig.encode(), want.encode()) or nonce in _revoked():
            return False, 0.0, ""
        try:
            return True, float(ts_s), nonce
        except ValueError:
            return False, 0.0, ""
    return hmac.compare_digest(c.encode(), _session_token().encode()), 0.0, ""


def _cookie_ok(request: Request) -> bool:
    return _cookie_parse(request.cookies.get(SESSION_COOKIE, ""))[0]


def _set_session(resp: Response, request: Request) -> Response:
    import secrets as _secrets
    ts, nonce = str(int(time.time())), f"{_secrets.token_hex(8)}.{_secrets.token_hex(4)}"
    sig = hmac.new(_session_token().encode(), f"{ts}.{nonce}".encode(), "sha256").hexdigest()
    resp.set_cookie(SESSION_COOKIE, f"2.{ts}.{nonce}.{sig}", max_age=SESSION_DAYS * 86400, httponly=True,
                    samesite="lax", secure=request.url.scheme == "https", path="/")
    return resp


# ---------------- Kick / Ban je Geraet (AMP-Konsole, AMP-Spielerliste, Geraete-Fenster im HUD) ----------------
# kick  = abmelden: Cookie des Geraets wird ungueltig, es muss das Passwort neu eingeben.
#         Geraete mit fest hinterlegtem Passwort (PC-Programm) sind 10 Minuten ausgesperrt.
# ban   = sperren, bis "unban": jede Anfrage mit dieser Geraete-ID wird abgewiesen, Cookie ungueltig.
_mod_cache: dict = {}


def _mod_file() -> Path:
    return Path(os.environ.get("JARVIS_DATA_DIR", HERE / "data")) / "devices_mod.json"


def _mod() -> dict:
    """{"revoked": {nonce: ts}, "kicked": {dev: ts}, "banned": {dev: {"ts", "by"}}} (klein, im Speicher gepuffert)."""
    if not _mod_cache:
        try:
            d = _json.loads(_mod_file().read_text(encoding="utf-8"))
        except Exception:
            d = {}
        _mod_cache.update({"revoked": d.get("revoked") or {}, "kicked": d.get("kicked") or {}, "banned": d.get("banned") or {}})
    return _mod_cache


def _mod_save() -> None:
    m = _mod()
    cut = time.time() - SESSION_DAYS * 86400  # abgelaufene Cookies muss man nicht mehr merken
    m["revoked"] = {k: v for k, v in m["revoked"].items() if v > cut}
    try:
        f = _mod_file(); f.parent.mkdir(parents=True, exist_ok=True)
        tmp = f.with_suffix(".tmp"); tmp.write_text(_json.dumps(m), encoding="utf-8"); tmp.replace(f)
    except OSError:
        pass


def _revoked() -> dict:
    return _mod()["revoked"]


def device_kick(dev: str, ban: bool = False, by: str = "") -> str:
    """Geraet abmelden (und optional sperren). Gibt eine kurze Meldung fuer Konsole/HUD zurueck."""
    if not _DEVICE_OK(dev):
        return f"Unbekannte Geraete-ID: {dev}"
    m, now = _mod(), time.time()
    d = _online.get(dev) or {}
    for nonce in d.get("cookies", set()):
        m["revoked"][nonce] = now
    m["kicked"][dev] = now
    if ban:
        m["banned"][dev] = {"ts": now, "by": by, "ip": d.get("ip", "")}
    _mod_save()
    if dev in _online:
        x = _online.pop(dev)
        event(f"Gerät getrennt: {dev} ({x['ip']}) {'gesperrt' if ban else 'rausgeworfen'}{' von ' + by if by else ''}")
    try:
        _devices.pop(dev, None)
    except NameError:
        pass
    return f"{dev} {'gesperrt' if ban else 'abgemeldet'}."


def device_unban(dev: str) -> str:
    m = _mod()
    was = m["banned"].pop(dev, None)
    m["kicked"].pop(dev, None)
    _mod_save()
    return f"{dev} entsperrt." if was else f"{dev} war nicht gesperrt."


def _mod_block(request: Request, dev: str, basic: bool, cookie_ts: float, nonce: str) -> Response | None:
    """Gesperrte oder rausgeworfene Geraete abweisen."""
    m = _mod()
    if dev and dev in m["banned"]:
        if nonce:
            m["revoked"].setdefault(nonce, time.time()); _mod_save()
        return JSONResponse({"detail": "Geraet gesperrt", "banned": True}, status_code=403)
    t = m["kicked"].get(dev) if dev else None
    if t:
        if basic:
            if time.time() - t < 600:
                return JSONResponse({"detail": "Geraet abgemeldet, in 10 Minuten wieder moeglich", "kicked": True}, status_code=403)
        elif cookie_ts < t:  # Cookie stammt von vor dem Kick (oder altes Cookie)
            if nonce:
                m["revoked"].setdefault(nonce, time.time()); _mod_save()
            r = Response("Abgemeldet", status_code=401)
            r.delete_cookie(SESSION_COOKIE, path="/")
            return r
    return None


def _login_page(error: str = "", status: int = 401) -> Response:
    msg = f'<p class="err">{error}</p>' if error else ""
    html = LOGIN_HTML.replace("<!--ERR-->", msg)
    return Response(html, status_code=status, media_type="text/html; charset=utf-8", headers={"Cache-Control": "no-store"})


def _count_fail(ip: str, recent: list[float], now: float) -> None:
    recent.append(now)
    _stats["logins_failed"] += 1
    if len(recent) >= MAX_FAILS:
        event(f"Adresse gesperrt für {FAIL_WINDOW // 60} Min: {ip} ({len(recent)} Fehlversuche)")
    else:
        event(f"Login fehlgeschlagen von {ip} ({len(recent)}/{MAX_FAILS})")
    _fails[ip] = recent


@app.middleware("http")
async def require_password(request: Request, call_next):
    """Passwortschutz mit Sperre gegen Raten, nur aktiv wenn JARVIS_HUD_PASSWORD gesetzt ist."""
    if not PASSWORD:
        return await call_next(request)
    ip, now = _client_ip(request), time.time()
    recent = [t for t in _fails.get(ip, []) if now - t < FAIL_WINDOW]
    path = request.url.path
    if len(recent) >= MAX_FAILS:
        if request.method == "GET" and "text/html" in request.headers.get("accept", ""):
            return _login_page(f"Zu viele Fehlversuche. Bitte in {FAIL_WINDOW // 60} Minuten erneut versuchen.", 429)
        return Response("Zu viele Fehlversuche, bitte spaeter erneut", status_code=429)
    if path == "/login" and request.method == "POST":
        from urllib.parse import parse_qs
        form = parse_qs((await request.body()).decode("utf-8", "replace"))
        pw = (form.get("password") or [""])[0]
        if pw and hmac.compare_digest(pw.encode(), PASSWORD.encode()):
            _fails.pop(ip, None)
            event(f"Angemeldet per Anmeldeseite: {ip}")
            return _set_session(Response(status_code=303, headers={"Location": "/"}), request)
        _count_fail(ip, recent, now)
        if len(recent) >= MAX_FAILS:
            return _login_page(f"Zu viele Fehlversuche. Bitte in {FAIL_WINDOW // 60} Minuten erneut versuchen.", 429)
        return _login_page(f"Falsches Passwort ({len(recent)}/{MAX_FAILS}).")
    if path in PUBLIC_PATHS or path.startswith("/assets/fonts/"):
        return await call_next(request)
    basic = _password_ok(request.headers.get("authorization", ""))
    c_ok, c_ts, c_nonce = _cookie_parse(request.cookies.get(SESSION_COOKIE, ""))
    if not basic and not c_ok:
        if request.headers.get("authorization"):
            _count_fail(ip, recent, now)
        else:
            _fails[ip] = recent
        if request.method == "GET" and "text/html" in request.headers.get("accept", "") and not request.headers.get("authorization"):
            return _login_page()  # Browser/Handy: eigene Anmeldeseite statt grauem Passwort-Fenster
        return Response("Login noetig", status_code=401, headers={"WWW-Authenticate": 'Basic realm="Jarvis"'})
    _fails.pop(ip, None)
    dev = request.headers.get("x-jarvis-device", "")
    m = path.startswith("/prefs/") and path[7:]
    dev = dev or (m if m else "")
    if dev and _DEVICE_OK(dev):
        blocked = _mod_block(request, dev, basic, c_ts, c_nonce)
        if blocked is not None:
            return blocked
        _seen(dev, ip)
        if c_nonce:
            _online[dev].setdefault("cookies", set()).add(c_nonce)
    resp = await call_next(request)
    if (basic and path == "/" and not c_ok) or (c_ok and not c_nonce and not basic):
        _set_session(resp, request)  # Passwort-Fenster oder altes Cookie -> eigenes, widerrufbares Cookie
    return resp


@app.get("/login")
async def login_form(request: Request) -> Response:
    if not PASSWORD or _cookie_ok(request):
        return Response(status_code=303, headers={"Location": "/"})
    return _login_page(status=200)


@app.get("/logout")
async def logout() -> Response:
    resp = Response(status_code=303, headers={"Location": "/", "Cache-Control": "no-store"})
    resp.delete_cookie(SESSION_COOKIE, path="/")
    return resp


@app.get("/manifest.webmanifest")
async def manifest() -> JSONResponse:
    """Macht das HUD auf dem Handy installierbar (Startbildschirm, eigenes Fenster ohne Adresszeile)."""
    return JSONResponse({
        "id": "/", "name": "J.A.R.V.I.S", "short_name": "Jarvis", "lang": "de",
        "description": "Dein Jarvis: Sprechen, Chat, Gedächtnis und Kacheln, von überall.",
        "start_url": "/?app=1", "scope": "/", "display": "standalone", "orientation": "portrait",
        "background_color": "#050B14", "theme_color": "#050B14",
        "icons": [
            {"src": "/assets/icon-192.png", "sizes": "192x192", "type": "image/png", "purpose": "any"},
            {"src": "/assets/icon-512.png", "sizes": "512x512", "type": "image/png", "purpose": "any"},
            {"src": "/assets/icon-maskable-512.png", "sizes": "512x512", "type": "image/png", "purpose": "maskable"},
        ],
        # Lange aufs App-Symbol drücken (Ersatz für den Mini-Modus am PC)
        "shortcuts": [
            {"name": "Sprechen", "short_name": "Sprechen", "url": "/?act=mic", "icons": [{"src": "/assets/icon-192.png", "sizes": "192x192"}]},
            {"name": "Kacheln", "short_name": "Kacheln", "url": "/?tab=tiles", "icons": [{"src": "/assets/icon-192.png", "sizes": "192x192"}]},
            {"name": "Dokument öffnen", "short_name": "Dokument", "url": "/?act=doc", "icons": [{"src": "/assets/icon-192.png", "sizes": "192x192"}]},
        ],
        # "Teilen → Jarvis" aus jeder App (Android, installierte App): Ersatz für Drag & Drop
        "share_target": {
            "action": "/share", "method": "POST", "enctype": "multipart/form-data",
            "params": {"title": "title", "text": "text", "url": "url", "files": [{"name": "file", "accept": ["*/*"]}]},
        },
    }, media_type="application/manifest+json", headers={"Cache-Control": "max-age=3600"})


@app.post("/share")
async def share_target(request: Request) -> Response:
    """Ziel von "Teilen → Jarvis" am Handy: Dateien ins Dokument-Fenster, Text/Link ins Eingabefeld."""
    from urllib.parse import urlencode
    try:
        form = await request.form()
    except Exception:  # noqa: BLE001
        return Response(status_code=303, headers={"Location": "/?shared=0"})
    q: dict[str, str] = {"tab": "chat"}
    text = " ".join(x for x in (str(form.get("title") or "").strip(), str(form.get("text") or "").strip(),
                                str(form.get("url") or "").strip()) if x)
    if text:
        q["text"] = text[:4000]
    ids: list[str] = []
    for f in form.getlist("file"):
        if not getattr(f, "filename", None):
            continue
        try:
            r = await files_add(file=f, note="", origin="geteilt", learn="0")
            j = _json.loads(r.body)
            if j.get("ok"):
                if str(j["id"]) not in ids:
                    ids.append(str(j["id"]))
                q["doc"] = ",".join(ids)  # mehrere geteilte Dateien: alle im Dokument-Fenster
            else:
                q["shared"] = "0"
        except Exception as exc:  # noqa: BLE001
            print(f"[share] {exc}", flush=True)
            q["shared"] = "0"
    return Response(status_code=303, headers={"Location": "/?" + urlencode(q)})


@app.get("/apple-touch-icon.png")
@app.get("/apple-touch-icon-precomposed.png")
async def apple_icon() -> Response:
    return FileResponse(HERE / "assets" / "apple-touch-icon.png", media_type="image/png", headers={"Cache-Control": "max-age=86400"})


LOGIN_HTML = """<!DOCTYPE html>
<html lang="de"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<title>Jarvis · Anmelden</title>
<link rel="icon" type="image/svg+xml" href="/assets/favicon.svg">
<link rel="manifest" href="/manifest.webmanifest">
<link rel="apple-touch-icon" href="/assets/apple-touch-icon.png">
<meta name="theme-color" content="#050B14">
<meta name="mobile-web-app-capable" content="yes">
<meta name="apple-mobile-web-app-capable" content="yes">
<meta name="apple-mobile-web-app-status-bar-style" content="black-translucent">
<meta name="apple-mobile-web-app-title" content="Jarvis">
<style>
@font-face{font-family:Orbitron;src:url(/assets/fonts/orbitron.woff2) format("woff2");font-weight:400 900}
@font-face{font-family:Rajdhani;src:url(/assets/fonts/rajdhani-500.woff2) format("woff2");font-weight:500}
*{box-sizing:border-box}html,body{height:100%;margin:0}
body{background:radial-gradient(900px 600px at 50% 40%,rgba(40,110,150,.2),transparent 60%),linear-gradient(180deg,#08182a,#050b14);
color:#cfeff7;font:500 17px/1.4 Rajdhani,system-ui,sans-serif;display:flex;align-items:center;justify-content:center;padding:24px}
form{width:100%;max-width:360px;display:flex;flex-direction:column;align-items:center;gap:14px}
img{width:132px;height:132px;filter:drop-shadow(0 0 14px rgba(34,211,238,.55))}
h1{margin:0 0 6px;font:700 22px Orbitron,monospace;letter-spacing:.32em;color:#e6fdff;text-shadow:0 0 14px rgba(34,211,238,.55)}
input{width:100%;padding:14px 16px;border-radius:12px;border:1px solid rgba(34,211,238,.4);background:rgba(13,24,38,.85);color:#e6fdff;font:inherit;font-size:18px}
input:focus{outline:none;border-color:#22d3ee;box-shadow:0 0 0 3px rgba(34,211,238,.18)}
button{width:100%;padding:14px;border-radius:12px;border:1px solid #22d3ee;background:rgba(34,211,238,.16);color:#e6fdff;font:600 18px Rajdhani,sans-serif;letter-spacing:.08em}
.err{margin:0;color:#ff6b6b;text-align:center}.hint{margin:0;color:#7fa9b8;font-size:14px;text-align:center}
</style></head><body>
<form method="post" action="/login">
<img src="/assets/logo.svg" alt="">
<h1>J.A.R.V.I.S</h1>
<!--ERR-->
<input type="text" name="username" value="jarvis" autocomplete="username" hidden>
<input type="password" name="password" placeholder="HUD-Passwort" autocomplete="current-password" autofocus required>
<button type="submit">Anmelden</button>
<p class="hint">Dieses Gerät bleibt angemeldet, bis du dich abmeldest.</p>
</form></body></html>"""


@app.get("/")
async def index() -> FileResponse:
    return FileResponse(HERE / "index.html", headers={"Cache-Control": "no-store"})


_ALREADY_OPEN_PAGE = """<!DOCTYPE html><html lang="de"><head><meta charset="utf-8"><title>J.A.R.V.I.S</title>
<meta name="viewport" content="width=device-width,initial-scale=1"><link rel="icon" type="image/svg+xml" href="/assets/favicon.svg">
<style>@font-face{font-family:Orbitron;src:url(/assets/fonts/orbitron.woff2) format("woff2")}
body{margin:0;min-height:100vh;display:grid;place-items:center;background:#030b14;color:#cfefff;font:17px system-ui,sans-serif;text-align:center}
h1{font:600 22px Orbitron,sans-serif;letter-spacing:.12em;color:#22d3ee;margin:14px 0}p{max-width:30em;line-height:1.5;margin:0 auto 22px;opacity:.85}
button{font:inherit;padding:10px 18px;margin:4px;border-radius:8px;border:1px solid #22d3ee;background:#06192a;color:#cfefff;cursor:pointer}
button:hover{background:#0c2c44}</style></head><body><div>
<img src="/assets/logo.svg" alt="" width="90"><h1>JARVIS IST SCHON OFFEN</h1>
<p>Jarvis l\u00e4uft bereits in einem anderen Fenster. Damit er nicht doppelt zuh\u00f6rt, bleibt dieses Fenster leer.</p>
<button id="here">Hier weitermachen</button><button id="close">Fenster schlie\u00dfen</button></div>
<script>
document.getElementById("here").onclick = () => { sessionStorage.setItem("jarvis.takeover", "1"); location.replace("/"); };
document.getElementById("close").onclick = () => { window.close(); };
</script></body></html>"""


@app.get("/schon-offen")
async def already_open() -> HTMLResponse:
    """Hinweis fuer ein zweites HUD-Fenster im selben Browser (am PC darf nur eins laufen)."""
    return HTMLResponse(_ALREADY_OPEN_PAGE, headers={"Cache-Control": "no-store"})


_ui_ver: dict = {"key": None, "v": ""}


@app.get("/ui/version")
async def ui_version() -> JSONResponse:
    """Kennung der ausgelieferten Oberflaeche. Aendert sie sich, laden offene HUDs (Handy, Tablet, PC) neu."""
    import hashlib
    p = HERE / "index.html"
    try:
        st = p.stat()
        key = (st.st_mtime_ns, st.st_size)
        if _ui_ver["key"] != key:
            _ui_ver.update(key=key, v=hashlib.sha256(p.read_bytes()).hexdigest()[:16])
    except OSError:
        pass
    return JSONResponse({"ui": _ui_ver["v"]}, headers={"Cache-Control": "no-store"})


ASSETS = (HERE / "assets").resolve()
ASSET_TYPES = {".svg": "image/svg+xml", ".png": "image/png", ".woff2": "font/woff2", ".txt": "text/plain; charset=utf-8"}


@app.get("/assets/{name:path}")
async def assets(name: str) -> Response:
    """Logo, Favicon und Schriften des HUD (nur Dateien aus server/hud/assets)."""
    path = (ASSETS / name).resolve()
    if not path.is_relative_to(ASSETS) or not path.is_file() or path.suffix not in ASSET_TYPES:
        return Response("Nicht gefunden", status_code=404)
    return FileResponse(path, media_type=ASSET_TYPES[path.suffix], headers={"Cache-Control": "max-age=86400"})


_HOST_INFO: dict = {}


def _host_info() -> dict:
    """Feste Geraete-Infos (Name, System, Prozessor) + aktuelle lokale IPs."""
    if not _HOST_INFO:
        import platform
        import socket
        cpu = platform.processor() or platform.machine()
        try:
            if os.name != "nt":
                for line in open("/proc/cpuinfo", encoding="utf-8", errors="ignore"):
                    if line.lower().startswith(("model name", "hardware")):
                        cpu = line.split(":", 1)[1].strip(); break
            else:
                import winreg
                k = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DESCRIPTION\System\CentralProcessor\0")
                cpu = winreg.QueryValueEx(k, "ProcessorNameString")[0].strip()
        except Exception:
            pass
        _HOST_INFO.update(host=socket.gethostname(), os=f"{platform.system()} {platform.release()}",
                          arch=platform.machine(), cpu_name=cpu[:100])
    ips = []
    try:
        for nic, addrs in psutil.net_if_addrs().items():
            for a in addrs:
                if a.family.name == "AF_INET" and not a.address.startswith(("127.", "169.254.")):
                    ips.append(a.address)
    except Exception:
        pass
    return {**_HOST_INFO, "local_ips": ips[:6]}


@app.get("/stats")
async def stats() -> JSONResponse:
    vm = psutil.virtual_memory()
    disk = psutil.disk_usage(os.environ.get("SystemDrive", "C:") + "\\" if os.name == "nt" else "/")
    data = {
        "cpu": psutil.cpu_percent(None),
        "cpu_count": psutil.cpu_count(),
        "ram_percent": vm.percent,
        "ram_used_gb": round(vm.used / 1024**3, 1),
        "ram_total_gb": round(vm.total / 1024**3, 1),
        "disk_percent": disk.percent,
        "disk_used_gb": round(disk.used / 1024**3),
        "disk_total_gb": round(disk.total / 1024**3),
        "uptime_s": int(time.time() - psutil.boot_time()),
        "battery": None,
        **_host_info(),
    }
    try:
        b = psutil.sensors_battery()
        if b is not None:
            data["battery"] = {"percent": round(b.percent), "plugged": bool(b.power_plugged)}
    except Exception:
        pass
    return JSONResponse(data)


@app.get("/models")
async def models() -> Response:
    """Ollama-Modelle. PC-Betrieb: Ollama laeuft auf dem Server, also dort fragen."""
    if PREFS_UPSTREAM:
        headers = {}
        if BACKEND_PASSWORD:
            headers["Authorization"] = "Basic " + base64.b64encode(f"jarvis:{BACKEND_PASSWORD}".encode()).decode()
        try:
            async with httpx.AsyncClient(timeout=10.0, verify=_backend_verify()) as c:
                r = await c.get(f"{PREFS_UPSTREAM}/models", headers=headers)
            return Response(r.content, status_code=r.status_code, media_type="application/json")
        except httpx.HTTPError:
            return JSONResponse({"models": []})
    try:
        async with httpx.AsyncClient(timeout=5.0) as c:
            r = await c.get(OLLAMA + "/api/tags")
            names = [m["name"] for m in r.json().get("models", []) if _is_chat_model(m)]
    except Exception:
        names = []
    main = os.environ.get("JARVIS_MODEL", "")
    names.sort(key=lambda n: (n.split(":")[0] != main.split(":")[0], n))  # Hauptmodell zuerst
    return JSONResponse({"models": names})


_NO_CHAT_RE = _re_mod.compile(r"(embed|bge-|minilm|e5-|gte-|arctic-embed|rerank|whisper)", _re_mod.I)


def _is_chat_model(m: dict) -> bool:
    """Embedding-Modelle (z. B. nomic-embed-text) koennen nicht chatten und duerfen nie gewaehlt werden."""
    fams = [str(f).lower() for f in ((m.get("details") or {}).get("families") or [(m.get("details") or {}).get("family", "")])]
    return not _NO_CHAT_RE.search(m.get("name", "")) and not any("bert" in f for f in fams)


# ---------------- Einstellungen je Geraet ----------------
# Layout, Einstellungen und Verlauf jedes Geraets liegen auf dem Server
# (data/devices/<geraet>.json). Am PC leitet das lokale HUD an den Server weiter.
import json as _json
import re as _re

DATA_DIR = Path(os.environ.get("JARVIS_DATA_DIR", HERE / "data"))
_DEVICE_RE = _re.compile(r"^[A-Za-z0-9_-]{1,64}$")
PREFS_UPSTREAM = BACKEND[:-4] if BACKEND.endswith("/api") and BACKEND.startswith("https://") else ""


def _remember_kiosk(raw: bytes) -> None:
    """PC-Betrieb: Einstellung "Immer im Vollbild" lokal merken, damit der Starter Edge im Kiosk-Modus oeffnet."""
    try:
        on = bool(_json.loads(raw or b"{}").get("settings", {}).get("kiosk"))
    except Exception:
        return
    try:
        (HERE / "kiosk.flag").write_text("1" if on else "0", encoding="ascii")
    except OSError:
        pass


@app.api_route("/prefs/{device}", methods=["GET", "PUT"])
async def prefs(device: str, request: Request):
    if not _DEVICE_RE.match(device):
        return JSONResponse({"detail": "Ungueltige Geraete-ID"}, status_code=400)
    body = await request.body()
    if len(body) > 1_000_000:
        return JSONResponse({"detail": "Zu gross"}, status_code=413)
    if PREFS_UPSTREAM:  # PC-Betrieb: auf dem Server speichern
        headers = {"Content-Type": "application/json"}
        if BACKEND_PASSWORD:
            headers["Authorization"] = "Basic " + base64.b64encode(f"jarvis:{BACKEND_PASSWORD}".encode()).decode()
        try:
            async with httpx.AsyncClient(timeout=15.0, verify=_backend_verify()) as c:
                r = await c.request(request.method, f"{PREFS_UPSTREAM}/prefs/{device}", content=body, headers=headers)
            _remember_kiosk(body if request.method == "PUT" else (r.content if r.status_code == 200 else b""))
            return Response(r.content, status_code=r.status_code, media_type="application/json")
        except httpx.HTTPError:
            return JSONResponse({"detail": "Server nicht erreichbar"}, status_code=502)
    f = DATA_DIR / "devices" / f"{device}.json"
    if request.method == "GET":
        if not f.exists():
            return JSONResponse({}, status_code=404)
        return Response(f.read_bytes(), media_type="application/json")
    try:
        data = _json.loads(body or b"{}")
        assert isinstance(data, dict)
    except Exception:
        return JSONResponse({"detail": "Kein gueltiges JSON"}, status_code=400)
    if os.environ.get("JARVIS_SYNC_HISTORY", "1") == "0":
        data.pop("history", None)
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_suffix(".tmp")
    tmp.write_text(_json.dumps(data, ensure_ascii=False), encoding="utf-8")
    tmp.replace(f)
    return JSONResponse({"ok": True})


TTS = os.environ.get("JARVIS_TTS", "http://127.0.0.1:8766")


@app.api_route("/tts/{path:path}", methods=["GET", "POST"])
async def tts_proxy(path: str, request: Request):
    """Weiterleitung an den lokalen Piper-Sprachdienst."""
    try:
        async with httpx.AsyncClient(base_url=TTS, timeout=60.0) as c:
            r = await c.request(request.method, "/" + path, content=await request.body(),
                                headers={"Content-Type": request.headers.get("content-type", "application/json")})
        return Response(content=r.content, status_code=r.status_code, media_type=r.headers.get("content-type"))
    except httpx.HTTPError:
        return JSONResponse({"detail": "Sprachdienst nicht erreichbar"}, status_code=502)


# ---------------- Stimmen-Auswahl (Piper) ----------------
# Feste Liste passender Stimmen. Fehlende werden auf Wunsch von Hugging Face (rhasspy/piper-voices)
# in den Stimmen-Ordner geladen; der Sprachdienst sieht sie danach sofort.
VOICE_DIR = Path(os.environ.get("JARVIS_VOICE_DIR") or (HERE.parent / "tts" / "voices"))
VOICE_CATALOG = [
    {"id": "de_DE-thorsten-high", "name": "Thorsten", "info": "männlich, klar – Standard", "mb": 109},
    {"id": "de_DE-thorsten-medium", "name": "Thorsten schnell", "info": "männlich, antwortet schneller", "mb": 61},
    {"id": "de_DE-thorsten_emotional-medium", "name": "Thorsten mit Gefühl", "info": "männlich, 8 Stimmungen", "mb": 74,
     "speakers": {"neutral": "Neutral", "amused": "Amüsiert", "whisper": "Flüstern", "sleepy": "Müde",
                  "angry": "Wütend", "surprised": "Überrascht", "disgusted": "Angewidert", "drunk": "Beschwipst"}},
    {"id": "de_DE-karlsson-low", "name": "Karlsson", "info": "männlich, tief", "mb": 61},
    {"id": "de_DE-pavoque-low", "name": "Pavoque", "info": "männlich, sachlich", "mb": 61},
    {"id": "de_DE-kerstin-low", "name": "Kerstin", "info": "weiblich, warm", "mb": 61},
    {"id": "de_DE-ramona-low", "name": "Ramona", "info": "weiblich, ruhig", "mb": 61},
    {"id": "de_DE-eva_k-x_low", "name": "Eva", "info": "weiblich, sehr klein und flink", "mb": 20},
    {"id": "en_GB-alan-medium", "name": "Alan (britisch)", "info": "Englisch – deutscher Text klingt nach britischem Butler", "mb": 61},
]
_VOICE_IDS = {v["id"] for v in VOICE_CATALOG}
_voice_jobs: dict[str, str] = {}   # id -> "laedt" | "Fehler: ..."


def _voice_url(vid: str, suffix: str) -> str:
    loc, speaker, quality = vid.split("-", 2)
    return (f"https://huggingface.co/rhasspy/piper-voices/resolve/main/"
            f"{loc.split('_')[0]}/{loc}/{speaker}/{quality}/{vid}{suffix}?download=true")


def _voice_download(vid: str) -> None:
    try:
        VOICE_DIR.mkdir(parents=True, exist_ok=True)
        for suffix in (".onnx.json", ".onnx"):   # .onnx zuletzt: erst dann gilt die Stimme als vorhanden
            part = VOICE_DIR / f"{vid}{suffix}.part"
            with httpx.stream("GET", _voice_url(vid, suffix), timeout=300.0, follow_redirects=True) as r:
                r.raise_for_status()
                with open(part, "wb") as f:
                    for chunk in r.iter_bytes():
                        f.write(chunk)
            part.replace(VOICE_DIR / f"{vid}{suffix}")
        _voice_jobs.pop(vid, None)
        event(f"Stimme geladen: {vid}")
    except Exception as e:  # noqa: BLE001
        _voice_jobs[vid] = f"Fehler: {e}"


@app.get("/voice/catalog")
async def voice_catalog():
    installed = {p.name[: -len(".onnx")] for p in VOICE_DIR.glob("*.onnx")} if VOICE_DIR.is_dir() else set()
    tts_ok, tts_v = False, 0
    try:
        async with httpx.AsyncClient(base_url=TTS, timeout=3.0) as c:
            j = (await c.get("/voices")).json()
        tts_ok, tts_v = True, int(j.get("version") or 1)
        installed |= set(j.get("voices") or [])
    except (httpx.HTTPError, ValueError):
        pass
    out = [dict(v, installed=v["id"] in installed, status=_voice_jobs.get(v["id"], "")) for v in VOICE_CATALOG]
    return JSONResponse({"voices": out, "tts": tts_ok, "speakers_ok": tts_v >= 2}, headers={"Cache-Control": "no-store"})


@app.post("/voice/install")
async def voice_install(request: Request):
    if not request.headers.get("x-jarvis-device"):
        return JSONResponse({"detail": "Nicht erlaubt"}, status_code=403)
    try:
        vid = str((await request.json()).get("id") or "")
    except ValueError:
        vid = ""
    if vid not in _VOICE_IDS:
        return JSONResponse({"detail": "Unbekannte Stimme"}, status_code=400)
    if (VOICE_DIR / f"{vid}.onnx").exists():
        return JSONResponse({"ok": True, "installed": True})
    if _voice_jobs.get(vid) != "laedt":
        import threading as _th
        _voice_jobs[vid] = "laedt"
        _th.Thread(target=_voice_download, args=(vid,), daemon=True).start()
    return JSONResponse({"ok": True, "installed": False})


HOP_HEADERS = {"host", "content-length", "connection", "accept-encoding", "origin", "referer", "authorization"}


@app.api_route("/api/{path:path}", methods=["GET", "POST", "PUT", "DELETE", "PATCH"])
async def proxy(path: str, request: Request):
    if WB_URL and path.split("/", 1)[0] not in _WB_OJ:  # Weltblick-Daten (/api/... ausser v1 und health)
        return await _wb_forward(request, "/api/" + path)
    headers = {k: v for k, v in request.headers.items() if k.lower() not in HOP_HEADERS}
    if API_KEY:  # Schluessel bleibt auf dem Server, nie im Browser
        headers["Authorization"] = f"Bearer {API_KEY}"
    elif BACKEND_PASSWORD:
        headers["Authorization"] = "Basic " + base64.b64encode(f"jarvis:{BACKEND_PASSWORD}".encode()).decode()
    body = await request.body()
    if PASSWORD and path.endswith("chat/completions") and request.method == "POST":
        _stats["requests"] += 1
        dev = request.headers.get("x-jarvis-device", "?")
        if dev in _online:
            _online[dev]["requests"] += 1
        try:
            msgs = _json.loads(body or b"{}").get("messages") or []
            text = next((m.get("content", "") for m in reversed(msgs) if m.get("role") == "user"), "")
            text = str(text).replace("\n", " ")
        except Exception:
            text = ""
        event(f"Anfrage von {dev}: {text[:80]}{'...' if len(text) > 80 else ''}")
    try:
        req = client.build_request(
            request.method, "/" + path, params=request.query_params, headers=headers, content=body
        )
        upstream = await client.send(req, stream=True)
    except httpx.HTTPError as exc:
        return JSONResponse({"detail": f"Jarvis-Server nicht erreichbar: {exc}"}, status_code=502)

    ctype = upstream.headers.get("content-type", "")
    if "text/event-stream" in ctype:
        async def gen():
            try:
                async for chunk in upstream.aiter_raw():
                    yield chunk
            finally:
                await upstream.aclose()

        return StreamingResponse(gen(), status_code=upstream.status_code, media_type="text/event-stream")

    content = await upstream.aread()
    await upstream.aclose()
    return Response(content=content, status_code=upstream.status_code, media_type=ctype or None)


# ---------------- Spracherkennung fuer das HUD ----------------
# Eigene Erkennung (faster-whisper), weil die OpenJarvis-Schnittstelle keinen
# Wort-Hinweis erlaubt: ohne Hinweis versteht das kleine Modell "Jarvis" falsch.
import asyncio
import threading

import numpy as np
from fastapi import UploadFile, Form

_stt_model = None
_stt_lock = threading.Lock()
STT_PROMPT = "Jarvis, wie spät ist es? Jarvis, öffne bitte den Kalender. Hallo Jarvis."


def _stt_get():
    global _stt_model
    if _stt_model is None:
        from faster_whisper import WhisperModel
        _stt_model = WhisperModel(os.environ.get("JARVIS_STT_MODEL", "base"), device="cpu", compute_type="int8")
    return _stt_model


def _stt_run(raw: bytes, hotword: str = "Jarvis") -> dict:
    from faster_whisper import decode_audio
    x = decode_audio(io.BytesIO(raw), sampling_rate=16000).astype(np.float32)
    if x.size == 0:
        return {"text": "", "peak": 0.0}
    # Brummen unter ~100 Hz entfernen
    spec = np.fft.rfft(x)
    freqs = np.fft.rfftfreq(x.size, 1 / 16000)
    spec[freqs < 100] = 0
    x = np.fft.irfft(spec, n=x.size).astype(np.float32)
    # Lautstaerke angleichen
    peak = float(np.max(np.abs(x))) or 1.0
    x = x * (0.9 / peak)
    with _stt_lock:
        segs, _ = _stt_get().transcribe(
            x, language="de", beam_size=5, vad_filter=True,
            initial_prompt=STT_PROMPT.replace("Jarvis", hotword), hotwords=hotword, condition_on_previous_text=False,
        )
        segs = list(segs)
        text = " ".join(s.text.strip() for s in segs).strip()
    conf = float(np.mean([s.avg_logprob for s in segs])) if segs else -5.0
    return {"text": text, "peak": round(peak, 3), "conf": round(conf, 3)}


@app.post("/stt")
async def stt(file: UploadFile, language: str = Form("de"), hotword: str = Form("Jarvis")):
    raw = await file.read()
    hotword = "".join(c for c in hotword if c.isalnum() or c in " -.")[:30].strip() or "Jarvis"
    try:
        result = await asyncio.to_thread(_stt_run, raw, hotword)
    except Exception as exc:  # noqa: BLE001
        return JSONResponse({"detail": f"Spracherkennung fehlgeschlagen: {exc}"}, status_code=500)
    return JSONResponse(result)


# Modell beim Start im Hintergrund laden
threading.Thread(target=_stt_get, daemon=True).start()




# ---------------- Wissens-Netz ----------------
# Liest Jarvis' Gedaechtnis (nur lesend) und baut daraus ein Netz fuer das HUD:
# * knowledge_graph.db  Entitaeten + Beziehungen (Personen, Themen, Dinge)
# * knowledge.db        importierte Dokumente: Quellen, Autoren, Beteiligte
# * memory.db           gespeicherte Erinnerungen; Themen = haeufige Begriffe darin
# Groesse eines Knotens = Wichtigkeit (Summe seiner Verbindungen).
import sqlite3
from collections import Counter

GRAPH_MAX_NODES = int(os.environ.get("JARVIS_GRAPH_MAX", "350"))
_graph_cache: dict = {"t": 0.0, "data": None}
_STOP = set("""
aber alle allem allen aller alles also auch auf aus bei beim bin bis bist dann das dass dein deine dem den denn der
des dessen die dies diese diesem diesen dieser dieses doch dort durch ein eine einem einen einer eines etwas euch euer
fuer für hab habe haben hat hatte hier hin ihm ihn ihr ihre im immer in ist jetzt kann kein keine man mein meine mich
mir mit muss nach nicht noch nun nur ob oder ohne schon sehr sein seine sich sie sind so soll ueber über um und uns
unser unter viel vom von vor war waren was weil wenn wer wie wieder wir wird wo zu zum zur heute morgen gestern
bitte danke gerne sir jarvis user assistant nutzer the and for that this with from have you your are was were will
""".split())


def _oj_dir() -> Path:
    home = os.environ.get("OPENJARVIS_HOME")
    return Path(home) if home else Path.home() / ".openjarvis"


def _ro(path: Path):
    if not path.is_file():
        return None
    try:
        con = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=2)
        con.row_factory = sqlite3.Row
        return con
    except sqlite3.Error:
        return None


def _rows(con, sql: str, args=()):
    try:
        return con.execute(sql, args).fetchall()
    except sqlite3.Error:
        return []


def _short(text: str, n: int = 48) -> str:
    text = " ".join(str(text or "").split())
    return text if len(text) <= n else text[: n - 1] + "…"


def _kind(entity_type: str) -> str:
    t = (entity_type or "").lower()
    if t in ("person", "people", "contact", "user", "human", "personen"):
        return "person"
    if t in ("topic", "concept", "subject", "theme", "thema", "category", "interest", "skill", "idea"):
        return "thema"
    if t in ("document", "doc", "memory", "note", "fact", "erinnerung"):
        return "erinnerung"
    return "ding"


def _build_graph() -> dict:
    nodes: dict[str, dict] = {}
    edges: Counter = Counter()
    found = {}

    by_name: dict[str, str] = {}  # gleicher Name aus mehreren Quellen = ein Knoten

    def node(nid, label, kind, info=""):
        key = _short(label, 60).lower()
        if nid not in nodes and kind != "erinnerung" and key in by_name:
            nid = by_name[key]
        n = nodes.get(nid)
        if n is None:
            n = nodes[nid] = {"id": nid, "label": _short(label, 60) or nid, "type": kind, "info": _short(info, 400), "imp": 0.0}
            if kind != "erinnerung":
                by_name.setdefault(key, nid)
        elif info and not n["info"]:
            n["info"] = _short(info, 400)
        return nid

    def link(a, b, w=1.0):
        if a != b and a in nodes and b in nodes:
            edges[(a, b)] += w

    base = _oj_dir()

    # 1) Wissensgraph: Entitaeten und Beziehungen
    con = _ro(base / "knowledge_graph.db")
    if con:
        ents = _rows(con, "SELECT entity_id, entity_type, name, properties FROM entities ORDER BY created_at DESC LIMIT 2000")
        found["knowledge_graph"] = len(ents)
        ids: dict[str, str] = {}
        for r in ents:
            info = ""
            try:
                info = (_json.loads(r["properties"] or "{}") or {}).get("content", "")
            except Exception:
                pass
            ids[r["entity_id"]] = node("e:" + r["entity_id"], r["name"], _kind(r["entity_type"]), info)
        for r in _rows(con, "SELECT source_id, target_id, weight FROM relations LIMIT 8000"):
            if r["source_id"] in ids and r["target_id"] in ids:
                link(ids[r["source_id"]], ids[r["target_id"]], float(r["weight"] or 1))
        con.close()

    # 2) Importierte Dokumente: Quelle -> Dokument -> Personen
    con = _ro(base / "knowledge.db")
    if con:
        docs = _rows(con, """SELECT doc_id, MAX(title) AS title, MAX(source) AS source, MAX(author) AS author,
                                    MAX(participants) AS participants, MAX(timestamp) AS ts, MIN(content) AS content
                             FROM knowledge_chunks WHERE deleted_at IS NULL
                             GROUP BY doc_id ORDER BY ts DESC LIMIT 400""")
        found["knowledge"] = len(docs)
        for r in docs:
            did = node("d:" + r["doc_id"], r["title"] or r["content"], "ding", r["content"])
            if r["source"]:
                link(node("q:" + r["source"].lower(), r["source"], "quelle"), did)
            people = [r["author"]] if r["author"] else []
            try:
                people += [p if isinstance(p, str) else (p.get("name") or p.get("email") or "") for p in _json.loads(r["participants"] or "[]")]
            except Exception:
                pass
            for p in {p.strip() for p in people if p and p.strip()}:
                link(did, node("p:" + p.lower(), p, "person"))
        con.close()

    # 3) Erinnerungen: verknuepft mit bekannten Namen und haeufigen Begriffen
    con = _ro(base / "memory.db")
    if con:
        mems = _rows(con, "SELECT id, content, source FROM documents ORDER BY created_at DESC LIMIT 400")
        found["memory"] = len(mems)
        names = {n["label"].lower(): nid for nid, n in nodes.items() if n["type"] in ("person", "thema", "ding") and len(n["label"]) >= 3}
        name_parts = {part for name in names for part in _re.split(r"[\s-]+", name)}
        words: dict[str, set] = {}
        for r in mems:
            text = str(r["content"] or "")
            mid = node("m:" + str(r["id"]), text, "erinnerung", text)
            if r["source"]:
                link(node("q:" + r["source"].lower(), r["source"], "quelle"), mid)
            low = text.lower()
            for name, nid in names.items():
                if name in low:
                    link(mid, nid)
            for w in _re.findall(r"\b[A-ZÄÖÜ][\wäöüß-]{3,}\b", text):
                if w.lower() not in _STOP and w.lower() not in name_parts:
                    words.setdefault(w, set()).add(mid)
        for w, ms in sorted(words.items(), key=lambda kv: -len(kv[1]))[:60]:
            if len(ms) < 2:
                break
            tid = node("t:" + w.lower(), w, "thema")
            for mid in ms:
                link(mid, tid)
        con.close()

    # Wichtigkeit = Summe der Verbindungen; die wichtigsten Knoten behalten
    for (a, b), w in edges.items():
        nodes[a]["imp"] += w
        nodes[b]["imp"] += w
    ranked = sorted(nodes.values(), key=lambda n: -n["imp"])[:GRAPH_MAX_NODES]
    index = {n["id"]: i for i, n in enumerate(ranked)}
    out_nodes = [{**n, "imp": round(n["imp"] + 1, 1)} for n in ranked]
    out_edges = [[index[a], index[b], round(w, 2)] for (a, b), w in edges.items() if a in index and b in index]
    return {"nodes": out_nodes, "edges": out_edges, "sources": found, "total": len(nodes)}


@app.get("/graph")
async def graph():
    """Wissens-Netz fuer das HUD (30 s zwischengespeichert)."""
    if PREFS_UPSTREAM:  # PC-Betrieb: Gedaechtnis liegt auf dem Server
        headers = {}
        if BACKEND_PASSWORD:
            headers["Authorization"] = "Basic " + base64.b64encode(f"jarvis:{BACKEND_PASSWORD}".encode()).decode()
        try:
            async with httpx.AsyncClient(timeout=30.0, verify=_backend_verify()) as c:
                r = await c.get(f"{PREFS_UPSTREAM}/graph", headers=headers)
            return Response(r.content, status_code=r.status_code, media_type="application/json")
        except httpx.HTTPError:
            return JSONResponse({"detail": "Server nicht erreichbar"}, status_code=502)
    now = time.time()
    if _graph_cache["data"] is None or now - _graph_cache["t"] > 30:
        _graph_cache["data"] = await asyncio.to_thread(_build_graph)
        _graph_cache["t"] = now
    return JSONResponse(_graph_cache["data"], headers={"Cache-Control": "no-store"})


# ---------------- Updates und Autostart ----------------
import sys as _sys
import tarfile as _tarfile
import subprocess as _subprocess

REPO = os.environ.get("JARVIS_REPO", "Kirakodo/Jarvis_AMP")
REPO_BRANCH = os.environ.get("JARVIS_REPO_BRANCH", "") or "main"
VERSION_FILE = Path(os.environ.get("JARVIS_VERSION_FILE", HERE / "VERSION"))
IS_PC = bool(PREFS_UPSTREAM)
_latest = {"sha": "", "t": 0.0}


def _current_version() -> str:
    try:
        return VERSION_FILE.read_text(encoding="ascii").strip()
    except OSError:
        return ""


async def _latest_version(force: bool = False) -> str:
    # force ("Nach Updates suchen"): GitHub sofort fragen, hoechstens alle 15 s
    if time.time() - _latest["t"] > (15 if force else 1800) or not _latest["sha"]:
        try:
            async with httpx.AsyncClient(timeout=10.0) as c:
                r = await c.get(f"https://api.github.com/repos/{REPO}/commits/{REPO_BRANCH}",
                                headers={"Accept": "application/vnd.github.sha", "User-Agent": "jarvis-hud"})
            if r.status_code == 200 and _re.fullmatch(r"[0-9a-f]{40}", r.text.strip()):
                _latest.update(sha=r.text.strip(), t=time.time())
        except httpx.HTTPError:
            pass
    return _latest["sha"]


def _local_only(request: Request) -> JSONResponse | None:
    """Nur am PC (lokales HUD) und nur aus dem HUD selbst (eigener Header, blockt fremde Webseiten)."""
    if not IS_PC:
        return JSONResponse({"detail": "Nur am PC verfuegbar"}, status_code=403)
    if not request.headers.get("x-jarvis-device") or (request.client and request.client.host != "127.0.0.1"):
        return JSONResponse({"detail": "Nicht erlaubt"}, status_code=403)
    return None


@app.get("/update/status")
async def update_status(force: int = 0):
    cur, latest = _current_version(), await _latest_version(bool(force))
    out = {"mode": "pc" if IS_PC else "server", "current": cur[:7], "latest": latest[:7],
           "available": bool(latest) and cur != latest}
    if IS_PC:  # Stand des Servers mit abfragen
        headers = {}
        if BACKEND_PASSWORD:
            headers["Authorization"] = "Basic " + base64.b64encode(f"jarvis:{BACKEND_PASSWORD}".encode()).decode()
        try:
            async with httpx.AsyncClient(timeout=10.0, verify=_backend_verify()) as c:
                r = await c.get(f"{PREFS_UPSTREAM}/update/status", headers=headers, params={"force": force})
            if r.status_code == 200:
                out["server"] = r.json()
        except (httpx.HTTPError, ValueError):
            pass
    return JSONResponse(out, headers={"Cache-Control": "no-store"})


# Welche Repo-Dateien am PC wohin gehoeren (relativ zu ~/.openjarvis/hud)
_PC_FILES = {"server/hud/index.html": "index.html", "server/hud/hud_server.py": "hud_server.py",
             "client/start-jarvis-remote.ps1": "../launcher/start-jarvis-remote.ps1", "client/jarvis.ico": "../launcher/jarvis.ico",
             "server/tts/tts_server.py": "../tts/tts_server.py"}


def _install_update(sha: str) -> int:
    import tempfile
    url = f"https://codeload.github.com/{REPO}/tar.gz/{sha}"
    with tempfile.TemporaryDirectory() as tmp:
        tgz = Path(tmp) / "app.tgz"
        with httpx.stream("GET", url, timeout=120.0, follow_redirects=True) as r:
            r.raise_for_status()
            with open(tgz, "wb") as f:
                for chunk in r.iter_bytes():
                    f.write(chunk)
        n = 0
        with _tarfile.open(tgz, "r:gz") as tar:
            for m in tar.getmembers():
                if not m.isfile():
                    continue
                rel = m.name.split("/", 1)[1] if "/" in m.name else ""
                if rel in _PC_FILES:
                    dest = (HERE / _PC_FILES[rel]).resolve()
                elif rel.startswith("server/hud/assets/") and ".." not in rel:
                    dest = (HERE / rel[len("server/hud/"):]).resolve()
                else:
                    continue
                if not (str(dest).startswith(str(HERE.resolve())) or str(dest).startswith(str((HERE.parent / "launcher").resolve()))
                        or (rel == "server/tts/tts_server.py" and dest.parent.is_dir())):
                    continue
                dest.parent.mkdir(parents=True, exist_ok=True)
                part = dest.with_name(dest.name + ".neu")
                part.write_bytes(tar.extractfile(m).read())
                part.replace(dest)
                n += 1
    VERSION_FILE.write_text(sha, encoding="ascii")
    return n


def _restart_self() -> None:
    """Neue Version des HUD-Servers starten, dieser Prozess beendet sich danach."""
    env = dict(os.environ, JARVIS_HUD_START_DELAY="3")
    flags = 0x08000000 if os.name == "nt" else 0  # CREATE_NO_WINDOW
    out = open(HERE / "hud-out.log", "ab")
    _subprocess.Popen([_sys.executable, "-I", str(HERE / "hud_server.py")], env=env, cwd=str(HERE),
                      stdout=out, stderr=_subprocess.STDOUT, stdin=_subprocess.DEVNULL, creationflags=flags)
    threading.Timer(0.5, lambda: os._exit(0)).start()


@app.post("/update/install")
async def update_install(request: Request):
    if (err := _local_only(request)):
        return err
    sha = await _latest_version()
    if not sha:
        return JSONResponse({"detail": "GitHub nicht erreichbar"}, status_code=502)
    try:
        n = await asyncio.to_thread(_install_update, sha)
    except Exception as e:  # noqa: BLE001
        return JSONResponse({"detail": f"Update fehlgeschlagen: {e}"}, status_code=500)
    _restart_self()
    return JSONResponse({"ok": True, "files": n, "version": sha[:7]})


# ---------------- Automatische Updates am PC ----------------
# Standard: an. Aus = Datei hud/autoupdate.flag mit Inhalt "0" (Schalter im HUD).
AUTOUPDATE_FLAG = HERE / "autoupdate.flag"
AUTOUPDATE_EVERY = 60 * int(os.environ.get("JARVIS_AUTOUPDATE_MINUTES", "30") or 30)
AUTOUPDATE_IDLE = 300  # erst installieren, wenn 5 Min keine Eingabe (POST/PUT) kam
_last_activity = {"t": time.time()}


def _autoupdate_on() -> bool:
    try:
        return AUTOUPDATE_FLAG.read_text(encoding="ascii").strip() != "0"
    except OSError:
        return True


@app.middleware("http")
async def _track_activity(request: Request, call_next):
    if request.method in ("POST", "PUT", "DELETE") and not request.url.path.startswith("/local/"):
        _last_activity["t"] = time.time()
    return await call_next(request)


async def _autoupdate_loop() -> None:
    await asyncio.sleep(120)
    while True:
        try:
            if _autoupdate_on() and time.time() - _last_activity["t"] > AUTOUPDATE_IDLE:
                sha = await _latest_version()
                if sha and sha != _current_version():
                    n = await asyncio.to_thread(_install_update, sha)
                    print(f"[update] automatisch installiert: {sha[:7]} ({n} Dateien), starte neu", flush=True)
                    _restart_self()
                    return
        except Exception as exc:  # noqa: BLE001
            print(f"[update] automatisches Update fehlgeschlagen: {exc}", flush=True)
        await asyncio.sleep(AUTOUPDATE_EVERY)


@app.on_event("startup")
async def _start_autoupdate() -> None:
    if IS_PC:
        asyncio.create_task(_autoupdate_loop())


@app.api_route("/local/autoupdate", methods=["GET", "POST"])
async def autoupdate(request: Request):
    if not IS_PC:
        return JSONResponse({"supported": False, "on": False})
    if request.method == "POST":
        if (err := _local_only(request)):
            return err
        try:
            on = bool((await request.json()).get("on"))
        except Exception:
            return JSONResponse({"detail": "Kein gueltiges JSON"}, status_code=400)
        AUTOUPDATE_FLAG.write_text("1" if on else "0", encoding="ascii")
    return JSONResponse({"supported": True, "on": _autoupdate_on()}, headers={"Cache-Control": "no-store"})


# ---------------- Mini-Modus am PC ----------------
# HUD-Fenster verstecken, Jarvis als kleiner Kreis unten rechts (assets/jarvis-mini.ps1, Windows Forms).
# Der Kreis fragt hier den Zustand ab (an/aus, Kern-Zustand, letzte Antwort fuer die Sprechblase).
MINI_FLAG = HERE / "mini.flag"
MINI_SCRIPT = HERE / "assets" / "jarvis-mini.ps1"
_mini = {"core": "", "text": "", "seq": 0, "color": ""}


def _mini_supported() -> bool:
    return IS_PC and os.name == "nt" and MINI_SCRIPT.is_file()


def _mini_on() -> bool:
    try:
        return MINI_FLAG.read_text(encoding="ascii").strip() == "1"
    except OSError:
        return False


def _start_mini() -> None:
    out = open(HERE / "mini.log", "ab")
    _subprocess.Popen(["powershell.exe", "-NoProfile", "-STA", "-ExecutionPolicy", "Bypass", "-File", str(MINI_SCRIPT)],
                      cwd=str(HERE), stdout=out, stderr=_subprocess.STDOUT, stdin=_subprocess.DEVNULL,
                      creationflags=0x08000000)  # CREATE_NO_WINDOW (nur die Konsole, der Kreis ist sichtbar)


@app.api_route("/local/mini", methods=["GET", "POST"])
async def mini_mode(request: Request):
    if (err := _local_only(request)):
        return err
    if request.method == "POST":
        try:
            data = await request.json()
            assert isinstance(data, dict)
        except Exception:
            return JSONResponse({"detail": "Kein gueltiges JSON"}, status_code=400)
        if "core" in data:
            _mini["core"] = str(data.get("core") or "")[:20]
        if isinstance(data.get("color"), str) and _re.fullmatch(r"#[0-9a-fA-F]{6}", data["color"]):
            _mini["color"] = data["color"].lower()
        if data.get("text"):
            _mini["text"] = str(data["text"])[:600]
            _mini["seq"] += 1
        if "on" in data:
            on = bool(data["on"])
            if on and not _mini_supported():
                return JSONResponse({"detail": "Mini-Modus gibt es nur am Windows-PC"}, status_code=400)
            MINI_FLAG.write_text("1" if on else "0", encoding="ascii")
            if on:
                try:
                    _start_mini()
                except OSError as exc:
                    MINI_FLAG.write_text("0", encoding="ascii")
                    return JSONResponse({"detail": f"Mini-Modus nicht gestartet: {exc}"}, status_code=500)
    return JSONResponse({"supported": _mini_supported(), "on": _mini_on(), **_mini}, headers={"Cache-Control": "no-store"})


def _startup_file() -> Path | None:
    appdata = os.environ.get("APPDATA")
    if os.name != "nt" or not appdata:
        return None
    return Path(appdata) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup" / "Jarvis HUD.cmd"


@app.api_route("/local/autostart", methods=["GET", "POST"])
async def autostart(request: Request):
    f = _startup_file()
    if not IS_PC or f is None:
        return JSONResponse({"supported": False, "on": False})
    if request.method == "POST":
        if (err := _local_only(request)):
            return err
        try:
            on = bool((await request.json()).get("on"))
        except Exception:
            return JSONResponse({"detail": "Kein gueltiges JSON"}, status_code=400)
        launcher = (HERE.parent / "launcher" / "start-jarvis-remote.ps1").resolve()
        if on:
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text(f'@start "" powershell.exe -NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File "{launcher}"\r\n', encoding="utf-8")
        else:
            f.unlink(missing_ok=True)
    return JSONResponse({"supported": True, "on": f.exists()})


# =====================================================================
# Phase 1: Jarvis-Dienste unter /j/...
# Zugangsdaten, externe KI, gemeinsamer Verlauf, Timer und Erinnerungen,
# Kalender (iCal), Alarm-Stufen, WhatsApp-Push, Wachwort-Abstimmung.
# Alles liegt auf dem Server (DATA_DIR). Am PC leitet das lokale HUD /j/* weiter.
# =====================================================================
import random as _random
import secrets as _secrets
import datetime as _dt
from urllib.parse import quote as _quote

try:
    from zoneinfo import ZoneInfo as _ZoneInfo
except Exception:  # pragma: no cover
    _ZoneInfo = None

def _env(name: str, default: str) -> str:
    v = os.environ.get(name, "")
    return default if not v or v.startswith("{{") else v


TIMEZONE = _env("JARVIS_TIMEZONE", "Europe/Berlin")
USER_TITLE = _env("JARVIS_USER_TITLE", "Sir")
LOCAL_MODEL = _env("JARVIS_MODEL", "qwen3.5:2b")


def _tz(name: str = ""):
    if _ZoneInfo:
        for n in (name, TIMEZONE, "UTC"):
            if not n:
                continue
            try:
                return _ZoneInfo(n)
            except Exception:
                continue
    return _dt.timezone.utc


def _auth_headers() -> dict:
    if BACKEND_PASSWORD:
        return {"Authorization": "Basic " + base64.b64encode(f"jarvis:{BACKEND_PASSWORD}".encode()).decode()}
    return {}


# ---------------- PC-Betrieb: /j/* an den Server weiterleiten ----------------
@app.middleware("http")
async def _forward_services(request: Request, call_next):
    if not (PREFS_UPSTREAM and request.url.path.startswith("/j/")):
        return await call_next(request)
    headers = {**_auth_headers(), "Content-Type": request.headers.get("content-type", "application/json")}
    if request.headers.get("x-jarvis-device"):
        headers["X-Jarvis-Device"] = request.headers["x-jarvis-device"]
    if request.headers.get("user-agent"):
        headers["User-Agent"] = request.headers["user-agent"]  # fuer die Geraete-Details auf dem Server
    if request.url.path == "/j/chat/stream":  # Gespraech Stueck fuer Stueck durchreichen (nicht erst sammeln)
        c = httpx.AsyncClient(timeout=httpx.Timeout(30.0, read=180.0), verify=_backend_verify())
        try:
            up = await c.send(c.build_request("POST", PREFS_UPSTREAM + request.url.path, content=await request.body(), headers=headers),
                              stream=True)
        except httpx.HTTPError:
            await c.aclose()
            return JSONResponse({"detail": "Server nicht erreichbar"}, status_code=502)

        async def relay():
            try:
                async for chunk in up.aiter_raw():
                    yield chunk
            finally:
                await up.aclose()
                await c.aclose()
        return StreamingResponse(relay(), status_code=up.status_code, media_type=up.headers.get("content-type"),
                                 headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})
    try:
        async with httpx.AsyncClient(timeout=90.0, verify=_backend_verify()) as c:
            r = await c.request(request.method, PREFS_UPSTREAM + request.url.path, params=request.query_params,
                                content=await request.body(), headers=headers)
        return Response(r.content, status_code=r.status_code, media_type=r.headers.get("content-type"))
    except httpx.HTTPError:
        return JSONResponse({"detail": "Server nicht erreichbar"}, status_code=502)


@app.get("/local/info")
async def local_info():
    """Laeuft dieses HUD am PC (leitet an den Server weiter) oder direkt auf dem Server?"""
    return JSONResponse({"mode": "pc" if PREFS_UPSTREAM else "server"})


# ---------------- Zugangsdaten (nur auf dem Server, nie im Browser) ----------------
SECRETS_FILE = DATA_DIR / "secrets.json"
AI_PRESETS = {  # Reihenfolge = Standard-Reihenfolge (Gemini zuerst)
    "gemini": {"name": "Google Gemini", "url": "https://generativelanguage.googleapis.com/v1beta/openai", "model": ""},
    "openrouter": {"name": "OpenRouter", "url": "https://openrouter.ai/api/v1", "model": "openrouter/auto"},
    "anthropic": {"name": "Anthropic Claude", "url": "https://api.anthropic.com/v1", "model": ""},
    "openai": {"name": "OpenAI", "url": "https://api.openai.com/v1", "model": ""},
    "custom": {"name": "Eigene Adresse (OpenAI-kompatibel)", "url": "", "model": ""},
}
SECRET_FIELDS = {f"ai_{p}_key" for p in AI_PRESETS} | {"whatsapp_key", "ical_urls", "whatsapp_phone"}
PLAIN_FIELDS = {f"ai_{p}_model" for p in AI_PRESETS} | {"ai_custom_url", "ai_order", "push_timers"}


def _secrets_load() -> dict:
    try:
        d = _json.loads(SECRETS_FILE.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def _secrets_save(d: dict) -> None:
    SECRETS_FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = SECRETS_FILE.with_suffix(".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.write(_json.dumps(d, ensure_ascii=False, indent=1))
    tmp.replace(SECRETS_FILE)
    try:
        os.chmod(SECRETS_FILE, 0o600)
    except OSError:
        pass


def _mask(v: str) -> str:
    v = str(v or "")
    if not v:
        return ""
    if "\n" in v.strip():
        return f"{len([x for x in v.splitlines() if x.strip()])} Einträge gespeichert"
    return "••••••" + v[-4:] if len(v) > 8 else "••••"


@app.get("/j/secrets")
async def secrets_get():
    s = _secrets_load()
    out = {k: s.get(k, "") for k in PLAIN_FIELDS}
    out.update({k: _mask(s.get(k, "")) for k in SECRET_FIELDS})
    out["set"] = {k: bool(s.get(k)) for k in SECRET_FIELDS}
    out["presets"] = AI_PRESETS
    out["ai_order"] = ",".join(_ai_order(s))
    return JSONResponse(out, headers={"Cache-Control": "no-store"})


_SECRETS_HOOKS: list = []


@app.put("/j/secrets")
async def secrets_put(request: Request):
    try:
        data = await request.json()
        assert isinstance(data, dict)
    except Exception:
        return JSONResponse({"detail": "Kein gueltiges JSON"}, status_code=400)
    s = _secrets_load()
    for k, v in data.items():
        if k not in SECRET_FIELDS | PLAIN_FIELDS or not isinstance(v, (str, bool)):
            continue
        if isinstance(v, str):
            v = v.strip()
            if len(v) > 8000:
                continue
            if k in SECRET_FIELDS and v.startswith("••"):
                continue  # maskierter Wert unveraendert
        s[k] = v
    _secrets_save(s)
    _ical_cache["t"] = 0.0
    for hook in _SECRETS_HOOKS:
        hook()
    return await secrets_get()


# ---------------- Externe KI (OpenAI-kompatibel), lokales Modell als Ersatz ----------------
def _ai_order(s: dict) -> list[str]:
    order = [p for p in str(s.get("ai_order") or "").split(",") if p in AI_PRESETS]
    return order + [p for p in AI_PRESETS if p not in order]


def _ai_one(s: dict, prov: str) -> dict | None:
    key = s.get(f"ai_{prov}_key", "")
    url = (s.get("ai_custom_url") if prov == "custom" else AI_PRESETS[prov]["url"]) or ""
    if not key or not url:
        return None
    return {"provider": prov, "url": url.rstrip("/"), "key": key,
            "model": s.get(f"ai_{prov}_model") or AI_PRESETS[prov]["model"]}


def _ai_confs() -> list[dict]:
    """Alle eingerichteten Anbieter in der gewaehlten Reihenfolge."""
    s = _secrets_load()
    return [c for c in (_ai_one(s, p) for p in _ai_order(s)) if c]


def _ai_conf() -> dict | None:
    confs = [c for c in _ai_confs() if c["model"]]
    return confs[0] if confs else None


def _ai_headers(conf: dict) -> dict:
    h = {"Authorization": f"Bearer {conf['key']}", "Content-Type": "application/json"}
    if conf["provider"] == "anthropic":
        h.update({"x-api-key": conf["key"], "anthropic-version": "2023-06-01"})
    if conf["provider"] == "openrouter":
        h.update({"X-Title": "Jarvis HUD"})
    return h


def _strip_think(t: str) -> str:
    return _re.sub(r"<think>[\s\S]*?(</think>|$)", "", t or "").strip()


async def ai_chat(messages: list, max_tokens: int = 300, temperature: float = 0.8, external: bool = True,
                  timeout: float = 45.0, json_mode: bool = False) -> dict:
    """Antwort von der externen KI (Anbieter der Reihe nach), sonst vom lokalen Modell. Gibt {"text", "source"} zurueck."""
    for conf in (_ai_confs() if external else []):
        if not conf["model"]:
            continue
        r = await _ai_call(conf, messages, max_tokens, temperature, timeout)
        if r is not None:
            return {"text": r, "source": "extern", "provider": conf["provider"], "model": conf["model"]}
    body = {"model": LOCAL_MODEL, "messages": messages, "stream": False,
            "options": {"temperature": temperature, "num_predict": max_tokens}, "think": False}
    if json_mode:
        body["format"] = "json"
    try:
        async with httpx.AsyncClient(timeout=120.0) as c:
            r = await c.post(OLLAMA + "/api/chat", json=body)
        r.raise_for_status()
        return {"text": _strip_think(r.json().get("message", {}).get("content", "")), "source": "lokal"}
    except (httpx.HTTPError, ValueError) as exc:
        return {"text": "", "source": "", "error": str(exc)}


_ai_last_error: dict[str, str] = {}


async def _ai_call(conf: dict, messages: list, max_tokens: int, temperature: float, timeout: float) -> str | None:
    body = {"model": conf["model"], "messages": messages, "max_tokens": max_tokens, "temperature": temperature}
    _ai_last_error[conf["provider"]] = ""
    try:
        async with httpx.AsyncClient(timeout=timeout) as c:
            r = await c.post(conf["url"] + "/chat/completions", json=body, headers=_ai_headers(conf))
        if r.status_code == 200:
            txt = r.json()["choices"][0]["message"]["content"] or ""
            if isinstance(txt, list):
                txt = "".join(p.get("text", "") for p in txt if isinstance(p, dict))
            return _strip_think(txt)
        detail = r.text[:300]
        try:
            e = r.json()
            e = e[0] if isinstance(e, list) and e else e
            detail = str((e.get("error") or {}).get("message") or detail)[:300]
        except Exception:  # noqa: BLE001
            pass
        _ai_last_error[conf["provider"]] = f"HTTP {r.status_code}: {detail}"
        print(f"Externe KI {conf['provider']} ({conf['model']}): HTTP {r.status_code} {r.text[:200]}", flush=True)
    except (httpx.HTTPError, KeyError, IndexError, ValueError, TypeError) as exc:
        _ai_last_error[conf["provider"]] = str(exc)[:300] or type(exc).__name__
        print(f"Externe KI {conf['provider']} nicht erreichbar: {exc}", flush=True)
    return None


_WEEKDAYS = ["Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag"]
_PROV_NAMES = {"anthropic": "Claude", "gemini": "Gemini", "openai": "ChatGPT", "openrouter": "OpenRouter", "custom": "Externe KI"}


def chat_system_prompt() -> str:
    """Jarvis-Persoenlichkeit fuer das normale Gespraech (gilt fuer externe KI und lokales Modell)."""
    now = _dt.datetime.now(_tz())
    return (f"Du bist J.A.R.V.I.S., der persönliche KI-Assistent des Nutzers. Sprich immer Deutsch, im Ton eines ruhigen, "
            f"höflichen, leicht trockenen britischen Butlers, und sprich den Nutzer mit {USER_TITLE} an. "
            "Antworte direkt auf das, was der Nutzer gerade gesagt hat, knapp und natürlich, meist in ein bis drei Sätzen, "
            "weil deine Antworten oft vorgelesen werden. Auf Smalltalk antwortest du kurz und freundlich. "
            "Erfinde keine Ereignisse, Nachrichten, Reisen oder Tätigkeiten, von denen du nichts weißt. "
            "Wenn du etwas nicht weißt, sag es. "
            f"Heute ist {_WEEKDAYS[now.weekday()]}, der {now:%d.%m.%Y}, es ist {now:%H:%M} Uhr.")


CHAT_DOC_CHARS = 24000


async def _chat_docs(hist: list[dict], q: str) -> str:
    """Links aus dem Gespraech, die Jarvis schon eingelesen hat: deren Inhalt fuer Rueckfragen mitgeben
    (sonst behauptet die KI, sie koenne den Link nicht oeffnen)."""
    urls: list[str] = []
    for m in reversed(hist):
        if m["role"] == "user":
            for u in _URL_RE.findall(m["content"]):
                u = u.rstrip(").,;:!?\"'>")
                if u not in urls:
                    urls.append(u)
    out, left = [], CHAT_DOC_CHARS
    for u in urls[:3]:
        f = _q("SELECT * FROM files WHERE url=? AND status IN ('fertig', 'kein Text') ORDER BY ts DESC LIMIT 1", (u,), one=True)
        if not f:
            continue
        text = (await _file_text(f)).strip()
        if not text:
            continue
        part = _doc_pick(text, q, 8)[:left]
        out.append(f"### {f['name']} (Link: {u})\n{part}")
        left -= len(part)
        if left < 2000:
            break
    if not out:
        return ""
    return ("Diese Links aus dem Gespräch hast du bereits geöffnet und gelesen. Ihr Inhalt steht hier; "
            "beantworte Fragen dazu aus diesem Inhalt und sag nicht, du könntest Links nicht öffnen:\n\n" + "\n\n".join(out))


_HA_LIKELY = _re.compile(
    r"\b(home ?assistant|automation\w*|szene\w*|skript\w*|sensor\w*|steckdose\w*|thermostat\w*|heizung\w*|heizk\w*|rollladen|rolladen|"
    r"rollos?|jalousie\w*|luftfeuchtigkeit|helligkeit|dimm\w*|staubsauger\w*|saugroboter\w*|integration\w*)\b|"
    r"\b(\w*(?<!pf)licht\w*|\w*lampe\w*|\w*leuchte\w*|\w*ventilator\w*|fernseher|tv|radio|garage\w*|klima\w*)\b.*\b(an|aus|ein|auf|zu|heller|dunkler|lauter|leiser|"
    r"prozent|%|schalt\w*|status|brennt|läuft|laeuft)\b|"
    r"\b(schalt\w*|mach\w*|dreh\w*|stell\w*)\b.*\b(\w*(?<!pf)licht\w*|\w*lampe\w*|\w*leuchte\w*|\w*ventilator\w*|fernseher|tv|radio|garage\w*|klima\w*)\b|"
    r"\bwie (warm|kalt|feucht) ist es (im|in der|drinnen|draußen|draussen)\b|\b(raum)?temperatur im\b", _re.I)


@app.post("/j/chat")
async def j_chat(request: Request):
    """Normales Gespraech: externe KI in der gewaehlten Reihenfolge. Klappt keine, sagt die Antwort {"local": true}
    und das HUD fragt wie bisher das lokale Modell (mit demselben System-Prompt)."""
    try:
        body = await request.json()
        hist = [m for m in (body.get("messages") or []) if isinstance(m, dict) and m.get("role") in ("user", "assistant")]
    except Exception:
        return JSONResponse({"detail": "Kein gueltiges JSON"}, status_code=400)
    hist = [{"role": m["role"], "content": str(m.get("content", ""))[:6000]} for m in hist if m.get("content")][-20:]
    while hist and hist[0]["role"] != "user":  # Claude verlangt: erste Nachricht vom Nutzer
        hist.pop(0)
    text = next((m["content"] for m in reversed(hist) if m["role"] == "user"), "")
    if PASSWORD and text:
        _stats["requests"] += 1
        dev = request.headers.get("x-jarvis-device", "?")
        if dev in _online:
            _online[dev]["requests"] += 1
        t = text.replace("\n", " ")
        event(f"Anfrage von {dev}: {t[:80]}{'...' if len(t) > 80 else ''}")
    system = chat_system_prompt()
    try:
        prof = mem_profile() if _flag(_secrets_load(), "mem_context", True) else ""
    except Exception:  # noqa: BLE001
        prof = ""
    if prof:
        system += "\n\n" + prof
    try:
        ctx = (await mem_context_hits(text))[0]
    except Exception:  # noqa: BLE001
        ctx = ""
    if ctx:
        system += "\n\n" + ctx
    try:
        docs = await _chat_docs(hist, text)
    except Exception as exc:  # noqa: BLE001
        print(f"Chat-Dokumente: {exc}", flush=True)
        docs = ""
    if docs:
        system += "\n\n" + docs
    ha_on = _ha_ready()
    if ha_on and text and _HA_LIKELY.search(text) and _agent_ok():
        # Eindeutig Home Assistant: direkt der Agent (vorher erst ein Umweg ueber das Gespraech, das manchmal selbst
        # "Erledigt" behauptete, ohne etwas zu schalten)
        conf = next(c for c in _ai_confs() if c["model"])
        a = await ha_agent(text, hist, _device_id(request))
        return JSONResponse({"text": a["say"], "display": a.get("display"), "confirm": a.get("confirm"),
                             "provider": conf["provider"], "model": conf["model"],
                             "via": _PROV_NAMES.get(conf["provider"], conf["provider"]) + " · Home Assistant"})
    msgs = [{"role": "system", "content": system + (HA_CHAT_HINT if ha_on else "")}] + hist
    errors = {}
    if hist and _flag(_secrets_load(), "chat_external", True):
        for conf in _ai_confs():
            if not conf["model"]:
                continue
            r = await _ai_call(conf, msgs, 700, 0.6, 40.0)
            if r:
                if ha_on and "[[HA]]" in r:  # Home Assistant: Jarvis fuehrt es selbst aus (Agent mit Werkzeugen)
                    a = await ha_agent(text, hist, _device_id(request))
                    return JSONResponse({"text": a["say"], "display": a.get("display"), "confirm": a.get("confirm"),
                                         "provider": conf["provider"], "model": conf["model"],
                                         "via": _PROV_NAMES.get(conf["provider"], conf["provider"]) + " · Home Assistant"})
                return JSONResponse({"text": r, "provider": conf["provider"], "model": conf["model"],
                                     "via": _PROV_NAMES.get(conf["provider"], conf["provider"])})
            errors[conf["provider"]] = _ai_last_error.get(conf["provider"], "")
    return JSONResponse({"local": True, "system": system, "errors": errors, "via": "lokal"})


async def _ai_models(conf: dict) -> list[str]:
    async with httpx.AsyncClient(timeout=12.0) as c:
        r = await c.get(conf["url"] + "/models", headers=_ai_headers(conf))
    r.raise_for_status()
    data = r.json().get("data") or r.json().get("models") or []
    ids = [m.get("id") or m.get("name", "") for m in data if isinstance(m, dict)]
    return sorted({i.removeprefix("models/") for i in ids if i})


_MODEL_PREF = [r"claude-sonnet", r"anthropic/claude-sonnet", r"gpt-5(?!.*(nano|audio|realtime))", r"gpt-4\.1",
               r"gemini-[\d.]+-flash$", r"gemini-.*flash", r"openrouter/auto"]
# Spezial-, Test- und Vorschau-Modelle koennen oft kein normales Chatten (oder verschwinden wieder)
_MODEL_AVOID = r"(preview|exp|omni|live|image|tts|audio|lite|embed|native|robotics|computer|thinking|vision|aqa|learnlm|gemma|realtime|search|transcribe|nano)"


def _model_version(m: str) -> tuple:
    return tuple(int(x) for x in _re.findall(r"\d+", m)[:3])


def _model_candidates(models: list[str], limit: int = 6) -> list[str]:
    """Modelle in sinnvoller Reihenfolge: stabile Standardmodelle zuerst, neueste Version zuerst."""
    out: list[str] = []
    for avoid in (True, False):
        for p in _MODEL_PREF:
            hits = [m for m in models if _re.search(p, m) and (not avoid or not _re.search(_MODEL_AVOID, m))]
            for m in sorted(hits, key=lambda m: (_model_version(m), -len(m)), reverse=True):
                if m not in out:
                    out.append(m)
    return out[:limit] or models[:1]


@app.post("/j/secrets/test")
async def secrets_test(request: Request):
    try:
        body = await request.json()
        what, prov = body.get("what", ""), body.get("provider", "")
    except Exception:
        what, prov = "", ""
    s = _secrets_load()
    if what == "ai":
        if prov not in AI_PRESETS:
            return JSONResponse({"ok": False, "msg": "Unbekannter Anbieter."}, status_code=400)
        conf = _ai_one(s, prov)
        if not conf:
            return JSONResponse({"ok": False, "msg": "Kein Schlüssel eingetragen."})
        models: list[str] = []
        try:
            models = await _ai_models(conf)
        except Exception as exc:  # noqa: BLE001
            if not conf["model"]:
                return JSONResponse({"ok": False, "msg": f"Anbieter antwortet nicht: {exc}"})
        ask = [{"role": "user", "content": "Antworte nur mit: Verbindung steht."}]
        order = _model_candidates(models) if models else []
        if conf["model"]:
            # Eigene Wahl zuerst, ausser es ist ein Vorschau-/Spezialmodell (dann zuletzt)
            order = [m for m in order if m != conf["model"]]
            order = order + [conf["model"]] if _re.search(_MODEL_AVOID, conf["model"]) else [conf["model"]] + order
        tried: list[str] = []
        errs: dict[str, str] = {}
        txt, deadline = None, time.monotonic() + 50
        for cand in order[:5]:
            if time.monotonic() > deadline:
                break
            tried.append(cand)
            txt = await _ai_call(dict(conf, model=cand), ask, 30, 0, 20)
            if txt is not None:
                if cand != s.get(f"ai_{prov}_model"):
                    s[f"ai_{prov}_model"] = cand
                    _secrets_save(s)
                conf["model"] = cand
                break
            errs[cand] = _ai_last_error.get(prov, "") or "keine Antwort"
            if errs[cand].startswith("HTTP 429") and sum(e.startswith("HTTP 429") for e in errs.values()) >= 2:
                break  # Kontingent/Limit: weiteres Probieren macht es nur schlimmer
        if txt is not None:
            return JSONResponse({"ok": True, "model": conf["model"], "models": models[:400],
                                 "msg": f"Verbunden mit {conf['model']}: {txt[:60]}"})
        if not order:
            return JSONResponse({"ok": False, "models": models[:400], "msg": "Keine Modell-Liste vom Anbieter. Schlüssel prüfen."})
        if any(e.startswith("HTTP 429") for e in errs.values()):
            msg = ("Google meldet: Kontingent erschöpft (HTTP 429). Kurz warten und erneut testen. "
                   "Bleibt es, im Google AI Studio unter „Usage“ bzw. „Billing“ prüfen. Probiert: " + ", ".join(tried))
        else:
            first = next(iter(errs.items()))
            msg = f"Keine Antwort ({', '.join(tried)}). Fehler bei {first[0]}: {first[1][:200]}"
        return JSONResponse({"ok": False, "model": conf["model"], "models": models[:400], "msg": msg})
    if what == "meshy":
        if not s.get("meshy_key"):
            return JSONResponse({"ok": False, "msg": "Kein Schlüssel eingetragen."})
        try:
            b = await _meshy("GET", "/openapi/v1/balance", s["meshy_key"])
            return JSONResponse({"ok": True, "msg": f"Verbunden. Guthaben: {b.get('balance', '?')} Credits"})
        except Exception as exc:  # noqa: BLE001
            return JSONResponse({"ok": False, "msg": str(exc)[:200]})
    if what == "whatsapp":
        ok, msg = await push_whatsapp("Jarvis: Test erfolgreich. WhatsApp-Benachrichtigungen sind eingerichtet.", force=True)
        return JSONResponse({"ok": ok, "msg": msg})
    if what == "ical":
        _ical_cache["t"] = 0.0
        evs, errs = await calendar_events(14)
        n = len([u for u in (s.get("ical_urls") or "").split() if u.startswith("http")])
        return JSONResponse({"ok": not errs and n > 0, "msg": f"{n} Kalender, {len(evs)} Termine in 14 Tagen" + (f". Fehler: {'; '.join(errs)}" if errs else "")})
    if what == "push":
        ok, msg = await push("Test erfolgreich. Benachrichtigungen kommen an.", "Jarvis", force=True)
        return JSONResponse({"ok": ok, "msg": msg})
    if what == "ha":
        try:
            cfg = await ha_req("GET", "config")
            n = len(await ha_states(force=True))
            cals = await ha_calendars(force=True)
            return JSONResponse({"ok": True, "msg": f"Verbunden mit „{cfg.get('location_name', 'Home Assistant')}“ (Version {cfg.get('version', '?')}), {n} Geräte und Sensoren, "
                                                    f"{len(cals)} Kalender ({sum(1 for c in cals if c['write'])} beschreibbar)."})
        except Exception as exc:  # noqa: BLE001
            return JSONResponse({"ok": False, "msg": f"Keine Verbindung: {exc}"})
    if what == "gmail":
        try:
            c = await mail_list(force=True)
            if c["error"]:
                raise RuntimeError(c["error"])
            return JSONResponse({"ok": True, "msg": f"Postfach verbunden, {c['unread']} ungelesen."})
        except Exception as exc:  # noqa: BLE001
            msg = str(exc)
            if "AUTHENTICATIONFAILED" in msg or "Invalid credentials" in msg:
                msg = "Anmeldung abgelehnt. App-Passwort und Adresse prüfen."
            return JSONResponse({"ok": False, "msg": msg})
    if what == "github":
        try:
            await github_refresh()
            return JSONResponse({"ok": True, "msg": f"Verbunden, {len(_gh['repos'])} Repositories."})
        except Exception as exc:  # noqa: BLE001
            return JSONResponse({"ok": False, "msg": str(exc)})
    if what == "news":
        items = await news_items(force=True)
        return JSONResponse({"ok": bool(items), "msg": f"{len(items)} Meldungen" + (f". Fehler: {'; '.join(_news['errors'])}" if _news["errors"] else "")})
    if what == "sites":
        _sites_wake.set()
        await asyncio.sleep(4)
        bad = [u for u, st in _sites_state.items() if not st.get("ok", True)]
        return JSONResponse({"ok": not bad, "msg": f"{len(_sites_state)} geprüft" + (f", nicht erreichbar: {', '.join(bad)}" if bad else ", alle erreichbar.")})
    return JSONResponse({"ok": False, "msg": "Unbekannter Test"}, status_code=400)


# ---------------- WhatsApp (CallMeBot, nur an die eigene Nummer) ----------------
_push_times: list[float] = []


async def push_whatsapp(text: str, force: bool = False) -> tuple[bool, str]:
    s = _secrets_load()
    phone, key = (s.get("whatsapp_phone") or "").replace(" ", ""), s.get("whatsapp_key") or ""
    if not phone or not key:
        return False, "WhatsApp ist nicht eingerichtet."
    now = time.time()
    _push_times[:] = [t for t in _push_times if now - t < 3600]
    if len(_push_times) >= 20 and not force:
        return False, "Zu viele Nachrichten in der letzten Stunde."
    try:
        async with httpx.AsyncClient(timeout=20.0) as c:
            r = await c.get("https://api.callmebot.com/whatsapp.php",
                            params={"phone": phone, "text": text[:900], "apikey": key})
        _push_times.append(now)
        body = r.text.lower()
        ok = r.status_code == 200 and "error" not in body[:400]
        return ok, "Nachricht gesendet." if ok else f"CallMeBot meldet: {_re.sub('<[^>]+>', ' ', r.text)[:160].strip()}"
    except httpx.HTTPError as exc:
        return False, f"CallMeBot nicht erreichbar: {exc}"


# ---------------- Speicher (SQLite) ----------------
DB_FILE = DATA_DIR / "jarvis.db"
_db_lock = threading.Lock()


def _db():
    DB_FILE.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(DB_FILE, timeout=10, check_same_thread=False)
    con.row_factory = sqlite3.Row
    return con


def _db_init() -> None:
    with _db_lock, _db() as con:
        con.executescript("""
        CREATE TABLE IF NOT EXISTS messages (id INTEGER PRIMARY KEY, ts REAL, device TEXT, role TEXT, content TEXT);
        CREATE INDEX IF NOT EXISTS messages_ts ON messages(ts);
        CREATE TABLE IF NOT EXISTS items (id INTEGER PRIMARY KEY, kind TEXT, due REAL, text TEXT, created REAL,
            device TEXT, state TEXT DEFAULT 'active', fired REAL);
        CREATE TABLE IF NOT EXISTS events (id INTEGER PRIMARY KEY, ts REAL, type TEXT, data TEXT);
        CREATE TABLE IF NOT EXISTS alarms (id INTEGER PRIMARY KEY, ts REAL, level TEXT, source TEXT, key TEXT UNIQUE,
            text TEXT, active INTEGER DEFAULT 1, acked INTEGER DEFAULT 0, ended REAL);
        CREATE TABLE IF NOT EXISTS kv (k TEXT PRIMARY KEY, v TEXT);
        """)


def _q(sql: str, args=(), one=False):
    with _db_lock, _db() as con:
        cur = con.execute(sql, args)
        rows = cur.fetchall()
        if sql.lstrip().upper().startswith("INSERT"):
            return cur.lastrowid
    rows = [dict(r) for r in rows]
    return (rows[0] if rows else None) if one else rows


def _kv_get(k: str, default=None):
    r = _q("SELECT v FROM kv WHERE k=?", (k,), one=True)
    if not r:
        return default
    try:
        return _json.loads(r["v"])
    except Exception:
        return default


def _kv_set(k: str, v) -> None:
    _q("INSERT INTO kv(k, v) VALUES(?, ?) ON CONFLICT(k) DO UPDATE SET v=excluded.v", (k, _json.dumps(v, ensure_ascii=False)))


def emit(etype: str, data: dict) -> None:
    _q("INSERT INTO events(ts, type, data) VALUES(?, ?, ?)", (time.time(), etype, _json.dumps(data, ensure_ascii=False)))


# Geraete, die das HUD offen haben (aus /j/poll): Name, Wachwort an?, zuletzt gesehen
_devices: dict[str, dict] = {}


def _device_id(request: Request) -> str:
    d = request.headers.get("x-jarvis-device", "")
    return d if _DEVICE_RE.match(d or "") else "?"


def _devices_list() -> list[dict]:
    now = time.time()
    names = _kv_get("device_names", {}) or {}
    return [{"id": k, "name": names.get(k) or v.get("name") or k, "wake": v.get("wake", False), "mode": v.get("mode", ""),
             "ago": int(now - v["seen"])} for k, v in sorted(_devices.items()) if now - v["seen"] < 30]


# Bekannte Geraete dauerhaft merken (auch offline): IP, erstes/letztes Mal gesehen, letzte Werte (RAM, CPU ...)
def _known_touch(dev: str, force: bool = False, **extra) -> None:
    if dev == "?":
        return
    known = _kv_get("devices_known", {}) or {}
    k = known.get(dev) or {"first": time.time()}
    live = _devices.get(dev) or {}
    if not force and k.get("seen", 0) > time.time() - 60 and k.get("ip") == live.get("ip"):
        return  # hoechstens einmal pro Minute schreiben
    k.update({"seen": time.time(), "ip": live.get("ip", k.get("ip", "")), "ua": live.get("ua", k.get("ua", "")),
              "name": live.get("name") or k.get("name", ""), "mode": live.get("mode") or k.get("mode", "")}, **extra)
    known[dev] = k
    _kv_set("devices_known", known)


@app.get("/j/poll")
async def poll(request: Request, since: int = 0, wake: int = 0, name: str = "", mode: str = ""):
    dev = _device_id(request)
    old = _devices.get(dev) or {}
    _devices[dev] = {**old, "seen": time.time(), "wake": bool(wake), "name": name[:40], "mode": mode[:10],
                     "ip": _client_ip(request), "ua": request.headers.get("user-agent", "")[:200],
                     "since": old.get("since") or time.time()}
    _known_touch(dev)
    if since <= 0:
        r = _q("SELECT MAX(id) AS m FROM events", one=True)
        last, evs = (r["m"] or 0) if r else 0, []
    else:
        evs = _q("SELECT id, ts, type, data FROM events WHERE id>? ORDER BY id LIMIT 100", (since,))
        last = evs[-1]["id"] if evs else since
        for e in evs:
            e["data"] = _json.loads(e["data"])
    return JSONResponse({
        "last": last, "events": evs, "now": time.time(),
        "items": _q("SELECT * FROM items WHERE state IN ('active','fired') ORDER BY due"),
        "alarms": _q("SELECT * FROM alarms WHERE active=1 ORDER BY ts DESC"),
        "devices": _devices_list(),
        "quiet": _in_quiet(),
    }, headers={"Cache-Control": "no-store"})


@app.get("/j/status")
async def status():
    s = _secrets_load()
    confs = [c for c in _ai_confs() if c["model"]]
    return JSONResponse({
        "ai": {"configured": bool(confs), "providers": [c["provider"] for c in confs],
               "provider": confs[0]["provider"] if confs else "", "model": confs[0]["model"] if confs else ""},
        "whatsapp": bool(s.get("whatsapp_phone") and s.get("whatsapp_key")),
        "calendars": len([u for u in (s.get("ical_urls") or "").split() if u.startswith("http")]) + len(_hacal_selected(await ha_calendars())),
        "location": bool(_kv_get("location")),
        "version": _current_version()[:7],
        "title": USER_TITLE,
        "ha": _ha_ready(s), "gmail": bool(s.get("gmail_user") and s.get("gmail_password")),
        "gcal": bool(s.get("gcal_refresh_token")), "github": bool(s.get("github_token")),
        "sites": len(_lines(s.get("sites"))), "systems": len([x for x in (s.get("systems") or []) if isinstance(x, dict) and not x.get("off")]), "push": s.get("push_channel") or "auto",
    })


@app.get("/j/server-stats")
async def server_stats():
    return await stats()


# ---------------- Handy-Widgets: alles Noetige in einer kleinen Antwort ----------------
_WMO = {0: ("Klar", "☀"), 1: ("Überwiegend klar", "🌤"), 2: ("Teilweise bewölkt", "⛅"), 3: ("Bedeckt", "☁"), 45: ("Nebel", "🌫"),
        48: ("Reifnebel", "🌫"), 51: ("Leichter Niesel", "🌦"), 53: ("Niesel", "🌦"), 55: ("Starker Niesel", "🌧"),
        61: ("Leichter Regen", "🌦"), 63: ("Regen", "🌧"), 65: ("Starker Regen", "🌧"), 66: ("Gefrierender Regen", "🌧"),
        67: ("Gefrierender Regen", "🌧"), 71: ("Leichter Schnee", "🌨"), 73: ("Schnee", "🌨"), 75: ("Starker Schnee", "❄"),
        77: ("Schneegriesel", "🌨"), 80: ("Regenschauer", "🌦"), 81: ("Regenschauer", "🌧"), 82: ("Heftige Schauer", "⛈"),
        85: ("Schneeschauer", "🌨"), 86: ("Schneeschauer", "❄"), 95: ("Gewitter", "⛈"), 96: ("Gewitter mit Hagel", "⛈"),
        99: ("Gewitter mit Hagel", "⛈")}
_widget_wx: dict = {"t": 0.0, "data": None, "key": None}


async def _widget_weather():
    loc = _kv_get("location") or {}
    if not loc.get("lat"):
        return None
    key = (loc["lat"], loc["lon"])
    if _widget_wx["key"] == key and time.time() - _widget_wx["t"] < 600:
        return _widget_wx["data"]
    try:
        async with httpx.AsyncClient(timeout=10.0) as c:
            r = await c.get("https://api.open-meteo.com/v1/forecast", params={
                "latitude": loc["lat"], "longitude": loc["lon"], "timezone": "auto", "wind_speed_unit": "kmh",
                "current": "temperature_2m,apparent_temperature,weather_code,wind_speed_10m,relative_humidity_2m",
                "daily": "temperature_2m_max,temperature_2m_min,precipitation_probability_max", "forecast_days": 1})
        r.raise_for_status()
        j = r.json()
        cur, day = j.get("current") or {}, j.get("daily") or {}
        desc, icon = _WMO.get(int(cur.get("weather_code", -1)), ("–", "·"))
        first = lambda k: (day.get(k) or [None])[0]  # noqa: E731
        data = {"temp": round(cur.get("temperature_2m", 0)), "feel": round(cur.get("apparent_temperature", 0)),
                "desc": desc, "icon": icon, "wind": round(cur.get("wind_speed_10m", 0)), "hum": cur.get("relative_humidity_2m"),
                "max": None if first("temperature_2m_max") is None else round(first("temperature_2m_max")),
                "min": None if first("temperature_2m_min") is None else round(first("temperature_2m_min")),
                "rain": first("precipitation_probability_max"), "place": str(loc.get("label") or "").split(",")[0]}
    except Exception as exc:  # noqa: BLE001
        print(f"Widget-Wetter: {exc}", flush=True)
        return _widget_wx["data"]
    _widget_wx.update(t=time.time(), data=data, key=key)
    return data


@app.get("/j/widget")
async def widget_data(events: int = 5, tasks: int = 5):
    """Fuer die Startbildschirm-Widgets der Android-App: Wetter, naechste Termine, offene Aufgaben, Serverwerte,
    letzte Antwort. Alles optional: was fehlt, ist null bzw. leer."""
    out: dict = {"t": int(time.time())}
    try:
        out["weather"] = await _widget_weather()
    except Exception:  # noqa: BLE001
        out["weather"] = None
    try:
        now = _dt.datetime.now(_tz())
        evs, _errs = await calendar_events(7)
        up = []
        for e in evs:
            try:
                end = _dt.datetime.fromisoformat(e["end"])
            except Exception:  # noqa: BLE001
                continue
            if end > now:
                up.append({"title": e.get("title", ""), "start": e.get("start", ""), "allday": bool(e.get("allday")),
                           "location": e.get("location", "")})
        up.sort(key=lambda e: e["start"])
        out["events"] = up[:max(1, min(events, 10))]
    except Exception:  # noqa: BLE001
        out["events"] = []
    try:
        rows = _q("SELECT id, text, due FROM notes WHERE kind='task' AND done=0 "
                  "ORDER BY CASE WHEN due IS NULL THEN 1 ELSE 0 END, due, ts DESC LIMIT ?", (max(1, min(tasks, 10)),))
        out["tasks"] = [{"id": r["id"], "text": r["text"], "due": r["due"]} for r in rows]
        out["tasks_open"] = (_q("SELECT COUNT(*) AS n FROM notes WHERE kind='task' AND done=0", one=True) or {}).get("n", 0)
    except Exception:  # noqa: BLE001
        out["tasks"], out["tasks_open"] = [], 0
    try:
        vm = psutil.virtual_memory()
        disk = psutil.disk_usage(os.environ.get("SystemDrive", "C:") + "\\" if os.name == "nt" else "/")
        out["server"] = {"cpu": round(psutil.cpu_percent(None)), "ram": round(vm.percent), "disk": round(disk.percent),
                         "uptime_s": int(time.time() - psutil.boot_time())}
    except Exception:  # noqa: BLE001
        out["server"] = None
    try:
        a = _q("SELECT content, ts FROM messages WHERE role='assistant' ORDER BY ts DESC LIMIT 1", one=True)
        q = _q("SELECT content FROM messages WHERE role='user' AND ts<=? ORDER BY ts DESC LIMIT 1", (a["ts"],), one=True) if a else None
        out["last"] = {"answer": a["content"][:600], "question": (q or {}).get("content", "")[:200], "ts": a["ts"]} if a else None
    except Exception:  # noqa: BLE001
        out["last"] = None
    return JSONResponse(out, headers={"Cache-Control": "no-store"})


# ---------------- Gemeinsamer Verlauf (alle Geraete) ----------------
@app.post("/j/history")
async def history_add(request: Request):
    try:
        d = await request.json()
        items = d.get("items") if isinstance(d.get("items"), list) else [d]
    except Exception:
        return JSONResponse({"detail": "Kein gueltiges JSON"}, status_code=400)
    dev, n = _device_id(request), 0
    for m in items[:2000]:
        role, content = str(m.get("role", "")), str(m.get("content", ""))[:20000]
        if role not in ("user", "assistant") or not content.strip():
            continue
        ts = float(m.get("ts") or time.time())
        if m.get("ts") and _q("SELECT 1 FROM messages WHERE device=? AND ts=? AND role=?", (dev, ts, role), one=True):
            continue  # schon importiert
        _q("INSERT INTO messages(ts, device, role, content) VALUES(?, ?, ?, ?)", (ts, dev, role, content))
        n += 1
    return JSONResponse({"ok": True, "added": n})


def _dev_name(dev: str) -> str:
    names = _kv_get("device_names", {}) or {}
    return names.get(dev) or (_devices.get(dev) or {}).get("name") or dev


@app.get("/j/history/search")
async def history_search(q: str = "", limit: int = 60, device: str = ""):
    limit = max(1, min(limit, 200))
    words = [w for w in q.lower().split() if w][:8]
    sql, args = "SELECT * FROM messages", []
    conds = ["LOWER(content) LIKE ?" for _ in words]
    args += [f"%{w}%" for w in words]
    if device:
        conds.append("device=?")
        args.append(device)
    if conds:
        sql += " WHERE " + " AND ".join(conds)
    rows = _q(sql + " ORDER BY ts DESC LIMIT ?", (*args, limit))
    total = _q("SELECT COUNT(*) AS n FROM messages", one=True)["n"]
    for r in rows:
        r["device_name"] = _dev_name(r["device"])
    return JSONResponse({"results": rows, "total": total})


@app.get("/j/history/around")
async def history_around(id: int, n: int = 6):
    n = max(1, min(n, 30))
    rows = _q("SELECT * FROM (SELECT * FROM messages WHERE id<=? ORDER BY id DESC LIMIT ?) UNION "
              "SELECT * FROM (SELECT * FROM messages WHERE id>? ORDER BY id LIMIT ?) ORDER BY id", (id, n + 1, id, n))
    for r in rows:
        r["device_name"] = _dev_name(r["device"])
    return JSONResponse({"results": rows})


@app.put("/j/device-name")
async def device_name(request: Request):
    try:
        d = await request.json()
        name = str(d.get("name", ""))[:40].strip()
    except Exception:
        return JSONResponse({"detail": "Kein gueltiges JSON"}, status_code=400)
    names = _kv_get("device_names", {}) or {}
    dev = str(d.get("device") or "") or _device_id(request)  # auch andere Geraete umbenennen (Klick in "Geraete online")
    if not _DEVICE_RE.match(dev):
        return JSONResponse({"detail": "Ungueltige Geraete-ID"}, status_code=400)
    if name:
        names[dev] = name
    else:
        names.pop(dev, None)
    _kv_set("device_names", names)
    return JSONResponse({"ok": True})


def _clean_stats(v, depth: int = 0):
    """Nur einfache Werte annehmen (Zahlen, kurze Texte, kleine Listen/Objekte)."""
    if isinstance(v, bool) or v is None or isinstance(v, (int, float)):
        return v
    if isinstance(v, str):
        return v[:200]
    if depth < 2 and isinstance(v, list):
        return [_clean_stats(x, depth + 1) for x in v[:12]]
    if depth < 2 and isinstance(v, dict):
        return {str(k)[:40]: _clean_stats(x, depth + 1) for k, x in list(v.items())[:40]}
    return None


@app.post("/j/device-stats")
async def device_stats_put(request: Request):
    """Jedes Geraet meldet regelmaessig seine Werte (PC: CPU/RAM/Disk/Akku, Handy: Akku, Speicher, Netz ...)."""
    dev = _device_id(request)
    body = await request.body()
    if dev == "?" or len(body) > 8000:
        return JSONResponse({"detail": "Ungueltig"}, status_code=400)
    try:
        st = _clean_stats(_json.loads(body or b"{}"))
        assert isinstance(st, dict)
    except Exception:
        return JSONResponse({"detail": "Kein gueltiges JSON"}, status_code=400)
    live = _devices.setdefault(dev, {"seen": time.time(), "since": time.time()})
    live["stats"], live["stats_ts"] = st, time.time()
    known = (_kv_get("devices_known", {}) or {}).get(dev) or {}
    if known.get("stats_ts", 0) < time.time() - 300:  # letzte Werte fuer "offline" alle 5 min sichern
        _known_touch(dev, force=True, stats=st, stats_ts=time.time())
    return JSONResponse({"ok": True})


@app.get("/j/devices")
async def devices_all():
    """Alle bekannten Geraete mit Details (fuer das Geraete-Fenster im HUD)."""
    now = time.time()
    names = _kv_get("device_names", {}) or {}
    known = _kv_get("devices_known", {}) or {}
    out = []
    for dev in set(known) | set(_devices) | set(_mod()["banned"]):
        k, live = known.get(dev) or {}, _devices.get(dev) or {}
        seen = max(k.get("seen", 0), live.get("seen", 0))
        online = now - live.get("seen", 0) < 30
        st, st_ts = (live.get("stats"), live.get("stats_ts")) if live.get("stats") else (k.get("stats"), k.get("stats_ts"))
        out.append({"id": dev, "name": names.get(dev) or live.get("name") or k.get("name") or dev,
                    "custom_name": names.get(dev, ""), "own_name": live.get("name") or k.get("name", ""),
                    "online": online, "seen": seen, "ago": int(now - seen) if seen else None,
                    "first": k.get("first"), "since": live.get("since") if online else None,
                    "ip": live.get("ip") or k.get("ip", ""), "ua": live.get("ua") or k.get("ua", ""),
                    "mode": live.get("mode") or k.get("mode", ""), "wake": bool(live.get("wake")) and online,
                    "stats": st or {}, "stats_ago": int(now - st_ts) if st_ts else None,
                    "banned": dev in _mod()["banned"]})
    out.sort(key=lambda d: (not d["online"], -(d["seen"] or 0)))
    return JSONResponse({"devices": out}, headers={"Cache-Control": "no-store"})


@app.post("/j/devices/{dev}/{action}")
async def devices_mod(dev: str, action: str, request: Request):
    """Knoepfe im Geraete-Fenster: kick (abmelden), ban (sperren), unban (entsperren)."""
    if not _DEVICE_RE.match(dev):
        return JSONResponse({"detail": "Ungueltige Geraete-ID"}, status_code=400)
    if action in ("kick", "ban") and dev == _device_id(request):
        return JSONResponse({"detail": "Das eigene Geraet kann man nicht rauswerfen"}, status_code=400)
    by = _dev_name(_device_id(request))
    if action == "kick":
        msg = device_kick(dev, by=by)
    elif action == "ban":
        msg = device_kick(dev, ban=True, by=by)
    elif action == "unban":
        msg = device_unban(dev)
    else:
        return JSONResponse({"detail": "Unbekannt"}, status_code=400)
    event(msg)
    return JSONResponse({"ok": True, "message": msg})


@app.delete("/j/devices/{dev}")
async def devices_forget(dev: str):
    """Offline-Geraet aus der Liste entfernen (meldet es sich wieder, taucht es neu auf)."""
    known = _kv_get("devices_known", {}) or {}
    names = _kv_get("device_names", {}) or {}
    known.pop(dev, None); names.pop(dev, None)
    _kv_set("devices_known", known); _kv_set("device_names", names)
    _devices.pop(dev, None)
    return JSONResponse({"ok": True})


# ---------------- Timer, Wecker, Erinnerungen ----------------
_NUM = {"null": 0, "ein": 1, "eine": 1, "einen": 1, "einer": 1, "eins": 1, "zwei": 2, "drei": 3, "vier": 4, "fünf": 5,
        "fuenf": 5, "sechs": 6, "sieben": 7, "acht": 8, "neun": 9, "zehn": 10, "elf": 11, "zwölf": 12, "zwoelf": 12,
        "dreizehn": 13, "vierzehn": 14, "fünfzehn": 15, "sechzehn": 16, "siebzehn": 17, "achtzehn": 18,
        "neunzehn": 19, "zwanzig": 20, "dreißig": 30, "dreissig": 30, "vierzig": 40, "fünfundvierzig": 45,
        "fünfzig": 50, "sechzig": 60, "neunzig": 90, "hundert": 100, "halbe": 0.5, "halben": 0.5, "anderthalb": 1.5,
        "eineinhalb": 1.5, "zweieinhalb": 2.5}
_WD = {"montag": 0, "dienstag": 1, "mittwoch": 2, "donnerstag": 3, "freitag": 4, "samstag": 5, "sonntag": 6}
_UNIT = r"(sekunden?|sek|minuten?|min|stunden?|std|tage?n?)"
_NUMW = r"(\d+(?:[.,]\d+)?|" + "|".join(sorted(_NUM, key=len, reverse=True)) + r")"


def _num(s: str) -> float:
    s = s.lower().replace(",", ".")
    return float(s) if _re.fullmatch(r"\d+(\.\d+)?", s) else _NUM.get(s, 0)


def _unit_sec(u: str) -> int:
    u = u.lower()
    return 1 if u.startswith("sek") else 60 if u.startswith("min") else 3600 if u.startswith("st") else 86400


def _parse_duration(t: str) -> int:
    total = 0.0
    for n, u in _re.findall(_NUMW + r"\s*" + _UNIT + r"\b", t, _re.I):
        total += _num(n) * _unit_sec(u)
    m = _re.search(r"(eine[nr]?\s+)?(halbe[n]?)\s+stunde", t, _re.I)
    if m and not total:
        total = 1800
    if _re.search(r"\bviertelstunde\b", t, _re.I):
        total += 900
    return int(total)


def _parse_when(t: str, now: _dt.datetime) -> _dt.datetime | None:
    """Deutsche Zeitangaben: in 10 Minuten, morgen um 7, am Montag um 9:30, halb acht, heute Abend um 8, am 24.12."""
    low = t.lower()
    m = _re.search(r"\bin\s+" + _NUMW + r"\s*" + _UNIT + r"\b", low)
    if m:
        dur = _parse_duration(low[m.start():])
        if dur:
            return now + _dt.timedelta(seconds=dur)
    day, explicit_day = now.date(), False
    if "übermorgen" in low or "uebermorgen" in low:
        day, explicit_day = day + _dt.timedelta(days=2), True
    elif _re.search(r"\bmorgen\b(?!s)", low) and not _re.search(r"\b(heute|morgen)\s+morgen\b", low) or _re.search(r"\bmorgen\s+(früh|frueh|morgen|abend|mittag|nachmittag|vormittag|um)\b", low):
        day, explicit_day = day + _dt.timedelta(days=1), True
    elif "heute" in low:
        explicit_day = True
    m = _re.search(r"\b(?:am\s+)?(nächsten?\s+|naechsten?\s+)?(" + "|".join(_WD) + r")\b", low)
    if m and not explicit_day:
        delta = (_WD[m.group(2)] - now.weekday()) % 7 or 7
        day, explicit_day = now.date() + _dt.timedelta(days=delta), True
    m = _re.search(r"\bam\s+(\d{1,2})\.\s*(\d{1,2})\.?(\d{2,4})?", low)
    if m:
        y = int(m.group(3)) if m.group(3) else now.year
        y = y + 2000 if y < 100 else y
        try:
            day = _dt.date(y, int(m.group(2)), int(m.group(1)))
            if not m.group(3) and day < now.date():
                day = day.replace(year=y + 1)
            explicit_day = True
        except ValueError:
            pass
    hour = minute = None
    m = _re.search(r"\bhalb\s+" + _NUMW + r"\b", low)
    if m:
        hour, minute = int(_num(m.group(1))) - 1, 30
    m2 = _re.search(r"\bviertel\s+(nach|vor)\s+" + _NUMW + r"\b", low)
    if m2:
        h = int(_num(m2.group(2)))
        hour, minute = (h, 15) if m2.group(1) == "nach" else (h - 1, 45)
    m3 = _re.search(r"\bum\s+" + _NUMW + r"(?:\s*[:.]\s*(\d{2}))?(?:\s*uhr)?(?:\s*(\d{1,2})\b(?!\s*" + _UNIT + r"))?", low)
    if hour is None and m3:
        hour = int(_num(m3.group(1)))
        minute = int(m3.group(2) or m3.group(3) or 0)
    m4 = _re.search(r"\b(\d{1,2})\s*uhr(?:\s*(\d{1,2}))?\b", low)
    if hour is None and m4:
        hour, minute = int(m4.group(1)), int(m4.group(2) or 0)
    if hour is None:
        if explicit_day:
            hour, minute = (9, 0) if not _re.search(r"abend|nacht", low) else (19, 0)
        else:
            return None
    if _re.search(r"abends|am abend|heute abend|morgen abend|nachmittags|nachmittag|\bnachts\b", low) and hour < 12:
        hour += 12
    if hour == 24:
        hour = 0
    if not (0 <= hour < 24 and 0 <= (minute or 0) < 60):
        return None
    when = _dt.datetime.combine(day, _dt.time(hour, minute or 0), tzinfo=now.tzinfo)
    if when <= now and not explicit_day:
        when += _dt.timedelta(days=1)
    return when


def _fmt_when(when: _dt.datetime, now: _dt.datetime) -> str:
    d = (when.date() - now.date()).days
    day = "heute" if d == 0 else "morgen" if d == 1 else "übermorgen" if d == 2 else \
        ["Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag"][when.weekday()] if d < 7 else when.strftime("%d.%m.")
    return f"{day} um {when.strftime('%H:%M')} Uhr"


def _fmt_dur(sec: int) -> str:
    h, m, s = sec // 3600, sec % 3600 // 60, sec % 60
    parts = []
    if h:
        parts.append(f"{h} Stunde" + ("n" if h != 1 else ""))
    if m:
        parts.append(f"{m} Minute" + ("n" if m != 1 else ""))
    if s and not h:
        parts.append(f"{s} Sekunde" + ("n" if s != 1 else ""))
    return " und ".join(parts) or "0 Sekunden"


def _reminder_text(t: str) -> str:
    m = _re.search(r"erinner\w*\s+mich\s+(.*)", t, _re.I)
    rest = m.group(1) if m else t
    m = _re.search(r"\b(?:an|daran,?\s*(?:dass)?|dass|zu|ans|ans?)\s+(.+)$", rest, _re.I)
    txt = m.group(1) if m else rest
    txt = _re.sub(r"\b(in\s+" + _NUMW + r"\s*" + _UNIT + r"|heute|übermorgen|morgen(\s+(früh|abend|mittag|nachmittag|vormittag))?|"
                  r"am\s+\d{1,2}\.\s*\d{1,2}\.?\d*|(am\s+)?(nächsten?\s+)?(" + "|".join(_WD) + r")|um\s+\S+(\s*uhr)?(\s*\d{1,2}\b)?|"
                  r"halb\s+\S+|viertel\s+(nach|vor)\s+\S+|abends|morgens|bitte)\b", " ", txt, flags=_re.I)
    txt = _re.sub(r"\s+", " ", txt).strip(" ,.!?")
    return txt[:1].upper() + txt[1:] if txt else "Erinnerung"


def _item_new(kind: str, due: float, text: str, dev: str) -> dict:
    iid = _q("INSERT INTO items(kind, due, text, created, device) VALUES(?, ?, ?, ?, ?)", (kind, due, text, time.time(), dev))
    it = _q("SELECT * FROM items WHERE id=?", (iid,), one=True)
    emit("item-new", it)
    return it


async def _ai_parse_intent(text: str, now: _dt.datetime) -> dict | None:
    prompt = ("Du wandelst deutsche Sprachbefehle fuer Timer, Wecker und Erinnerungen in JSON um. Jetzt ist "
              f"{now.strftime('%A, %Y-%m-%d %H:%M')} (Zeitzone {now.tzname()}). Antworte NUR mit JSON: "
              '{"kind": "timer|alarm|reminder|none", "seconds": <Dauer fuer Timer oder null>, '
              '"at": "YYYY-MM-DDTHH:MM" oder null, "text": "kurzer Erinnerungstext oder Timer-Name"}')
    res = await ai_chat([{"role": "system", "content": prompt}, {"role": "user", "content": text}], max_tokens=120,
                        temperature=0, json_mode=True, timeout=20)
    m = _re.search(r"\{[\s\S]*\}", res.get("text", ""))
    try:
        return _json.loads(m.group(0)) if m else None
    except ValueError:
        return None


@app.post("/j/intent")
async def intent(request: Request):
    """Sprachbefehle fuer Timer, Wecker und Erinnerungen. handled=false -> normal ans Modell."""
    try:
        d = await request.json()
    except Exception:
        return JSONResponse({"handled": False})
    text, dev = str(d.get("text", ""))[:500], _device_id(request)
    low = text.lower()
    if dev != "?":
        _kv_set("last_active_device", dev)
    if isinstance(d.get("hud"), list) and not PREFS_UPSTREAM:
        _hud_cat_store(dev, d.get("hud"))  # Einstellungen/Leiste dieses Geräts für feste Sprachbefehle ohne Fenster
    if d.get("vp") is not None and not PREFS_UPSTREAM:
        try:
            _person_from_request(dev, d.get("vp"))  # Stimmprofil: wer spricht (siehe Assistent)
        except Exception:  # noqa: BLE001
            pass
    now = _dt.datetime.now(_tz(str(d.get("tz", ""))))
    is_timer = _re.search(r"\btimer\b|\bstoppuhr\b|\bcountdown\b", low)
    is_alarm = _re.search(r"\bweck\w*\b", low)
    is_rem = _re.search(r"\berinner\w*\s+mich\b|\berinnerung\b", low)
    listening = not PREFS_UPSTREAM and _listen_active(dev) is not None  # Zuhör-Modus: alles nur mitschreiben
    if listening or not (is_timer or is_alarm or is_rem) or (dev in _pending and _re.match(r"^\s*(jarvis[\s,]*)?(ja|nein)\b", low)):
        try:
            r = await phase2_intent(text, dev)
        except Exception as exc:  # noqa: BLE001
            print(f"Sprachbefehl: {exc}", flush=True)
            r = None
        return JSONResponse(r or {"handled": False})
    active = _q("SELECT * FROM items WHERE state IN ('active','fired') ORDER BY due")
    # Abbrechen / Liste
    if _re.search(r"\b(stopp\w*|stop|abbrechen|lösch\w*|loesch\w*|beend\w*|aus(schalten)?|cancel)\b", low) and not _re.search(r"\bum\b|\bin\s+\d", low):
        kind = "timer" if is_timer else "alarm" if is_alarm else "reminder"
        hit = [i for i in active if i["kind"] == kind]
        if not hit:
            return JSONResponse({"handled": True, "say": f"Es läuft gerade kein {'Timer' if kind == 'timer' else 'Wecker' if kind == 'alarm' else 'Erinnerung'}, {USER_TITLE}."})
        if not _re.search(r"\balle\b", low):
            hit = [i for i in hit if i["state"] == "fired"] or hit[:1]
        for i in hit:
            _q("UPDATE items SET state='cancelled' WHERE id=?", (i["id"],))
            emit("item-done", {"id": i["id"]})
        return JSONResponse({"handled": True, "say": f"Erledigt, {USER_TITLE}. {len(hit)} {'Eintrag' if len(hit) == 1 else 'Einträge'} gestoppt."})
    if _re.search(r"\b(welche|was für|wie viele|wieviele|liste|zeig)\b|wie lange\s+(läuft|noch)|\bnoch\b.*\btimer\b", low) and not _re.search(r"\b(stell|setz|starte?)\b|\d", low):
        if not active:
            return JSONResponse({"handled": True, "say": f"Es ist nichts geplant, {USER_TITLE}."})
        parts = []
        for i in active[:6]:
            left = int(i["due"] - time.time())
            if i["kind"] == "timer":
                parts.append(f"Timer {i['text'] + ' ' if i['text'] else ''}noch {_fmt_dur(max(0, left))}")
            else:
                w = _dt.datetime.fromtimestamp(i["due"], now.tzinfo)
                parts.append(f"{'Wecker' if i['kind'] == 'alarm' else 'Erinnerung ' + i['text']} {_fmt_when(w, now)}")
        return JSONResponse({"handled": True, "say": "; ".join(parts) + "."})
    # Neu anlegen
    if is_timer and not is_rem:
        sec = _parse_duration(low)
        if sec:
            label = ""
            m = _re.search(r"\b(?:für|fuer)\s+(?:die|den|das)?\s*(?P<lab>[a-zäöüß][\wäöüß-]{2,})", low)
            if m and not _re.match(_UNIT + "$", m.group("lab")) and m.group("lab") not in _NUM:
                label = m.group("lab").capitalize()
            it = _item_new("timer", time.time() + sec, label, dev)
            return JSONResponse({"handled": True, "item": it, "say": f"Timer {('für ' + label + ' ') if label else ''}über {_fmt_dur(sec)} läuft, {USER_TITLE}."})
    if is_alarm and not is_rem:
        when = _parse_when(low, now)
        if when:
            it = _item_new("alarm", when.timestamp(), "", dev)
            return JSONResponse({"handled": True, "item": it, "say": f"Wecker gestellt für {_fmt_when(when, now)}, {USER_TITLE}."})
    if is_rem:
        when = _parse_when(low, now)
        if when:
            txt = _reminder_text(text)
            it = _item_new("reminder", when.timestamp(), txt, dev)
            return JSONResponse({"handled": True, "item": it, "say": f"Ich erinnere Sie {_fmt_when(when, now)}: {txt}."})
    # Regeln haben nicht gereicht: KI fragen
    p = await _ai_parse_intent(text, now)
    if p and p.get("kind") in ("timer", "alarm", "reminder"):
        due = None
        if p.get("seconds"):
            try:
                due = time.time() + float(p["seconds"])
            except (TypeError, ValueError):
                due = None
        if due is None and p.get("at"):
            try:
                due = _dt.datetime.fromisoformat(str(p["at"])).replace(tzinfo=now.tzinfo).timestamp()
            except ValueError:
                due = None
        if due and due > time.time():
            it = _item_new(p["kind"], due, str(p.get("text") or "")[:200], dev)
            w = _dt.datetime.fromtimestamp(due, now.tzinfo)
            what = {"timer": "Timer", "alarm": "Wecker", "reminder": "Erinnerung"}[p["kind"]]
            return JSONResponse({"handled": True, "item": it, "say": f"{what} gestellt für {_fmt_when(w, now)}, {USER_TITLE}."})
    return JSONResponse({"handled": True, "say": f"Verzeihung, {USER_TITLE}, die Zeit habe ich nicht verstanden. Zum Beispiel: Timer zehn Minuten, oder: Erinnere mich morgen um neun an den Arzt."})


@app.post("/j/items")
async def items_add(request: Request):
    try:
        d = await request.json()
        kind, due = str(d["kind"]), float(d["due"])
        assert kind in ("timer", "alarm", "reminder") and due > time.time() - 5
    except Exception:
        return JSONResponse({"detail": "kind (timer|alarm|reminder) und due noetig"}, status_code=400)
    return JSONResponse(_item_new(kind, due, str(d.get("text", ""))[:200], _device_id(request)))


@app.post("/j/items/{iid}/{action}")
async def items_action(iid: int, action: str, request: Request):
    it = _q("SELECT * FROM items WHERE id=?", (iid,), one=True)
    if not it:
        return JSONResponse({"detail": "Nicht gefunden"}, status_code=404)
    if action == "snooze":
        try:
            mins = float((await request.json()).get("minutes", 5))
        except Exception:
            mins = 5
        _q("UPDATE items SET state='active', due=?, fired=NULL WHERE id=?", (time.time() + mins * 60, iid))
        emit("item-done", {"id": iid, "snoozed": True})
    elif action in ("stop", "cancel"):
        _q("UPDATE items SET state=? WHERE id=?", ("done" if action == "stop" else "cancelled", iid))
        emit("item-done", {"id": iid})
    else:
        return JSONResponse({"detail": "Unbekannt"}, status_code=400)
    return JSONResponse({"ok": True})


async def _items_loop() -> None:
    while True:
        await asyncio.sleep(1)
        try:
            now = time.time()
            for it in _q("SELECT * FROM items WHERE state='active' AND due<=?", (now,)):
                _q("UPDATE items SET state='fired', fired=? WHERE id=?", (now, it["id"]))
                it["state"] = "fired"
                emit("ring", it)
                label = {"timer": "Timer", "alarm": "Wecker", "reminder": "Erinnerung"}[it["kind"]]
                online = [d for d in _devices_list() if d["ago"] < 15]
                push_timers = bool(_secrets_load().get("push_timers"))
                if it["kind"] == "reminder" or not online or push_timers:
                    asyncio.create_task(push(it['text'] or label + ' abgelaufen', f"Jarvis {label}"))
            # klingelnde Eintraege nach 10 Minuten automatisch beenden
            for it in _q("SELECT id FROM items WHERE state='fired' AND fired<?", (now - 600,)):
                _q("UPDATE items SET state='done' WHERE id=?", (it["id"],))
                emit("item-done", {"id": it["id"]})
            _q("DELETE FROM events WHERE ts<?", (now - 86400,))
        except Exception as exc:  # noqa: BLE001
            print(f"Timer-Schleife: {exc}", flush=True)


# ---------------- Alarm-Stufen ----------------
LEVELS = {"gelb": 1, "orange": 2, "rot": 3}


def alarm_raise(key: str, level: str, source: str, text: str) -> None:
    cur = _q("SELECT * FROM alarms WHERE key=?", (key,), one=True)
    if cur and cur["active"] and cur["level"] == level and cur["text"] == text:
        return
    if cur:
        _q("UPDATE alarms SET ts=?, level=?, source=?, text=?, active=1, acked=CASE WHEN level=? THEN acked ELSE 0 END, ended=NULL WHERE key=?",
           (time.time(), level, source, text, level, key))
    else:
        _q("INSERT INTO alarms(ts, level, source, key, text) VALUES(?, ?, ?, ?, ?)", (time.time(), level, source, key, text))
    a = _q("SELECT * FROM alarms WHERE key=?", (key,), one=True)
    emit("alarm", a)
    event(f"Alarm {level}: {text}")
    asyncio.create_task(_alarm_side_effects(level, text))


def alarm_clear(key: str) -> None:
    cur = _q("SELECT * FROM alarms WHERE key=? AND active=1", (key,), one=True)
    if cur:
        _q("UPDATE alarms SET active=0, ended=? WHERE key=?", (time.time(), key))
        emit("alarm-end", {"id": cur["id"]})


@app.post("/j/alarms/{aid}/ack")
async def alarm_ack(aid: int):
    _q("UPDATE alarms SET acked=1 WHERE id=?", (aid,))
    emit("alarm-ack", {"id": aid})
    return JSONResponse({"ok": True})


@app.get("/j/alarms")
async def alarms_list(limit: int = 50):
    return JSONResponse({"alarms": _q("SELECT * FROM alarms ORDER BY ts DESC LIMIT ?", (max(1, min(limit, 200)),))})


@app.post("/j/alarms/test")
async def alarm_test(request: Request):
    try:
        level = (await request.json()).get("level", "gelb")
    except Exception:
        level = "gelb"
    if level not in LEVELS:
        return JSONResponse({"detail": "gelb, orange oder rot"}, status_code=400)
    alarm_raise("test", level, "Test", f"Probealarm Stufe {level}")
    return JSONResponse({"ok": True})


@app.post("/j/alarms/test/clear")
async def alarm_test_clear():
    alarm_clear("test")
    return JSONResponse({"ok": True})


_mon = {"cpu_high": 0.0}


async def _monitor_loop() -> None:
    """Server-Werte pruefen: CPU dauerhaft hoch, RAM oder Festplatte voll."""
    while True:
        await asyncio.sleep(30)
        try:
            cpu = psutil.cpu_percent(None)
            ram = psutil.virtual_memory().percent
            disk = psutil.disk_usage("/").percent
            now = time.time()
            lim = _mon_limits()  # Grenzwerte aus den Einstellungen (Standard 90 Prozent)
            if cpu > lim["cpu"]:
                _mon["cpu_high"] = _mon["cpu_high"] or now
                if now - _mon["cpu_high"] >= 300:
                    alarm_raise("cpu", "orange", "Server", f"Prozessor seit {int((now - _mon['cpu_high']) / 60)} Minuten über {lim['cpu']} Prozent")
            else:
                _mon["cpu_high"] = 0.0
                if cpu < lim["cpu"] - 20:
                    alarm_clear("cpu")
            for key, val, name in (("ram", ram, "Arbeitsspeicher"), ("disk", disk, "Festplatte")):
                if val >= max(97, lim[key] + 5):
                    alarm_raise(key, "rot", "Server", f"{name} fast voll: {val:.0f} Prozent")
                elif val >= lim[key]:
                    alarm_raise(key, "orange", "Server", f"{name} zu {val:.0f} Prozent belegt")
                elif val < lim[key] - 5:
                    alarm_clear(key)
        except Exception as exc:  # noqa: BLE001
            print(f"Ueberwachung: {exc}", flush=True)


# ---------------- Wetter: Standort und amtliche Warnungen (DWD ueber Bright Sky) ----------------
_wx = {"alerts": [], "t": 0.0, "error": ""}
_SEV = {"minor": "gelb", "moderate": "orange", "severe": "rot", "extreme": "rot"}


@app.post("/j/location")
async def location(request: Request):
    try:
        d = await request.json()
        lat, lon = round(float(d["lat"]), 3), round(float(d["lon"]), 3)
        assert -90 <= lat <= 90 and -180 <= lon <= 180
    except Exception:
        return JSONResponse({"detail": "lat/lon noetig"}, status_code=400)
    old = _kv_get("location") or {}
    _kv_set("location", {"lat": lat, "lon": lon, "label": str(d.get("label", ""))[:80]})
    if (old.get("lat"), old.get("lon")) != (lat, lon):
        _wx["t"] = 0.0
        asyncio.create_task(_weather_check())
    return JSONResponse({"ok": True})


async def _weather_check() -> None:
    loc = _kv_get("location")
    if not loc:
        return
    try:
        async with httpx.AsyncClient(timeout=20.0) as c:
            r = await c.get("https://api.brightsky.dev/alerts", params={"lat": loc["lat"], "lon": loc["lon"], "tz": TIMEZONE})
        r.raise_for_status()
        alerts = r.json().get("alerts") or []
        _wx.update(alerts=alerts, t=time.time(), error="")
    except (httpx.HTTPError, ValueError) as exc:
        _wx.update(t=time.time(), error=str(exc))
        return
    seen = set()
    for a in alerts:
        level = _SEV.get(str(a.get("severity", "")).lower())
        if not level:
            continue
        key = f"wx:{a.get('id') or a.get('alert_id') or a.get('headline_de')}"
        seen.add(key)
        alarm_raise(key, level, "Wetter", a.get("headline_de") or a.get("event_de") or "Wetterwarnung")
    for a in _q("SELECT key FROM alarms WHERE active=1 AND source='Wetter'"):
        if a["key"] not in seen:
            alarm_clear(a["key"])


async def _weather_loop() -> None:
    while True:
        await asyncio.sleep(60)
        if time.time() - _wx["t"] >= 900:
            await _weather_check()


@app.get("/j/weather-alerts")
async def weather_alerts():
    if time.time() - _wx["t"] > 900:
        await _weather_check()
    out = [{"level": _SEV.get(str(a.get("severity", "")).lower(), "gelb"), "headline": a.get("headline_de") or a.get("event_de") or "",
            "event": a.get("event_de") or "", "description": a.get("description_de") or "", "instruction": a.get("instruction_de") or "",
            "onset": a.get("onset") or a.get("effective"), "expires": a.get("expires")} for a in _wx["alerts"]]
    return JSONResponse({"alerts": out, "error": _wx["error"], "location": _kv_get("location")})


# ---------------- Kalender (private iCal-Links) ----------------
_ical_cache: dict = {"t": 0.0, "raw": [], "errs": []}


def _ical_unfold(text: str) -> list[str]:
    out: list[str] = []
    for line in text.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        if line[:1] in (" ", "\t") and out:
            out[-1] += line[1:]
        elif line:
            out.append(line)
    return out


def _ical_unescape(v: str) -> str:
    return v.replace("\\n", "\n").replace("\\N", "\n").replace("\\,", ",").replace("\\;", ";").replace("\\\\", "\\")


def _ical_dt(value: str, params: dict, deftz):
    value = value.strip()
    if params.get("VALUE") == "DATE" or _re.fullmatch(r"\d{8}", value):
        return _dt.date(int(value[:4]), int(value[4:6]), int(value[6:8])), True
    m = _re.fullmatch(r"(\d{8})T(\d{6})(Z?)", value)
    if not m:
        return None, False
    d = _dt.datetime.strptime(m.group(1) + m.group(2), "%Y%m%d%H%M%S")
    if m.group(3):
        return d.replace(tzinfo=_dt.timezone.utc), False
    tz = _tz(params.get("TZID", "")) if params.get("TZID") else deftz
    return d.replace(tzinfo=tz), False


def _ical_parse(text: str, cal: str) -> list[dict]:
    deftz = _tz()
    events, cur = [], None
    for line in _ical_unfold(text):
        if line == "BEGIN:VEVENT":
            cur = {"cal": cal, "exdates": []}
            continue
        if line == "END:VEVENT":
            if cur and cur.get("start"):
                events.append(cur)
            cur = None
            continue
        if cur is None or ":" not in line:
            continue
        head, _, value = line.partition(":")
        name, *ps = head.split(";")
        params = {p.split("=", 1)[0].upper(): p.split("=", 1)[1].strip('"') for p in ps if "=" in p}
        name = name.upper()
        if name == "SUMMARY":
            cur["title"] = _ical_unescape(value)
        elif name == "LOCATION":
            cur["location"] = _ical_unescape(value)
        elif name == "DTSTART":
            cur["start"], cur["allday"] = _ical_dt(value, params, deftz)
        elif name == "DTEND":
            cur["end"], _ = _ical_dt(value, params, deftz)
        elif name == "DURATION":
            m = _re.fullmatch(r"P(?:(\d+)W)?(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?)?", value.strip())
            if m:
                w, d, h, mi, s = (int(x or 0) for x in m.groups())
                cur["duration"] = _dt.timedelta(weeks=w, days=d, hours=h, minutes=mi, seconds=s)
        elif name == "RRULE":
            cur["rrule"] = dict(p.split("=", 1) for p in value.split(";") if "=" in p)
        elif name == "EXDATE":
            for v in value.split(","):
                d, _ = _ical_dt(v, params, deftz)
                if d is not None:
                    cur["exdates"].append(d)
        elif name == "RECURRENCE-ID":
            cur["recurrence_id"], _ = _ical_dt(value, params, deftz)
        elif name == "UID":
            cur["uid"] = value
        elif name == "STATUS" and value.upper() == "CANCELLED":
            cur["cancelled"] = True
    return events


_BYDAY = {"MO": 0, "TU": 1, "WE": 2, "TH": 3, "FR": 4, "SA": 5, "SU": 6}


def _add_months(d, n: int):
    y, m = divmod(d.month - 1 + n, 12)
    try:
        return d.replace(year=d.year + y, month=m + 1)
    except ValueError:
        return None


def _expand(ev: dict, w_start: _dt.datetime, w_end: _dt.datetime) -> list:
    """Wiederholungen im Zeitfenster (DAILY, WEEKLY mit BYDAY, MONTHLY, YEARLY; INTERVAL, COUNT, UNTIL, EXDATE)."""
    start = ev["start"]
    rule = ev.get("rrule")
    as_dt = (lambda d: _dt.datetime.combine(d, _dt.time(), tzinfo=_tz())) if ev.get("allday") else (lambda d: d)
    if not rule:
        return [start]
    freq = rule.get("FREQ", "")
    interval = max(1, int(rule.get("INTERVAL", "1") or 1))
    count = int(rule["COUNT"]) if rule.get("COUNT", "").isdigit() else None
    until = None
    if rule.get("UNTIL"):
        u, _ = _ical_dt(rule["UNTIL"], {}, _tz())
        until = as_dt(u) if isinstance(u, _dt.date) and not isinstance(u, _dt.datetime) else u
    bydays = [_BYDAY[x[-2:]] for x in rule.get("BYDAY", "").split(",") if x[-2:] in _BYDAY]
    out, n, i = [], 0, 0
    if not count:  # ohne COUNT direkt nahe an den Anfang des Fensters springen
        sd = as_dt(start)
        days = (w_start - sd).days if isinstance(sd, _dt.datetime) else 0
        if days > 0:
            if freq == "DAILY":
                i = max(0, days // interval - 1)
            elif freq == "WEEKLY":
                i = max(0, days // (7 * interval) - 1)
            elif freq == "MONTHLY":
                i = max(0, (days // 31) // interval - 1)
            elif freq == "YEARLY":
                i = max(0, (days // 366) // interval - 1)
    excl = {as_dt(x) if not isinstance(x, _dt.datetime) else x for x in ev.get("exdates", [])}
    while i < 3000:
        if freq == "DAILY":
            cands = [start + _dt.timedelta(days=i * interval)]
        elif freq == "WEEKLY":
            base = start + _dt.timedelta(weeks=i * interval)
            if bydays:
                monday = base - _dt.timedelta(days=base.weekday())
                cands = sorted(monday + _dt.timedelta(days=d) for d in bydays)
                cands = [c for c in cands if as_dt(c) >= as_dt(start)]
            else:
                cands = [base]
        elif freq == "MONTHLY":
            c = _add_months(start, i * interval)
            cands = [c] if c else []
            if bydays and rule.get("BYDAY", "")[:-2].lstrip("+-").isdigit():
                nth = int(rule["BYDAY"][:-2])
                first = (start if c is None else c).replace(day=1)
                days = [first + _dt.timedelta(days=k) for k in range(31) if (first + _dt.timedelta(days=k)).month == first.month
                        and (first + _dt.timedelta(days=k)).weekday() == bydays[0]]
                cands = [days[nth - 1 if nth > 0 else nth]] if days and abs(nth) <= len(days) else []
        elif freq == "YEARLY":
            c = _add_months(start, 12 * i * interval)
            cands = [c] if c else []
        else:
            return [start]
        stop = False
        for c in cands:
            cd = as_dt(c)
            if until and cd > until or cd > w_end:
                stop = True
                break
            n += 1
            if count and n > count:
                stop = True
                break
            if cd not in excl:
                out.append(c)
        if stop:
            break
        i += 1
    return out


async def calendar_events(days: int = 7) -> tuple[list[dict], list[str]]:
    now = _dt.datetime.now(_tz())
    return await calendar_range(now.replace(hour=0, minute=0, second=0, microsecond=0), now + _dt.timedelta(days=days))


async def calendar_range(w_start: _dt.datetime, w_end: _dt.datetime, limit: int = 200) -> tuple[list[dict], list[str]]:
    """Alle Kalender zusammen: iCal-Links, Google Kalender und die Kalender aus Home Assistant."""
    s = _secrets_load()
    urls = [u for u in (s.get("ical_urls") or "").split() if u.startswith("http")]
    if time.time() - _ical_cache["t"] > 600:
        raw, errs = [], []
        async with httpx.AsyncClient(timeout=20.0, follow_redirects=True) as c:
            for n, u in enumerate(urls, 1):
                try:
                    r = await c.get(u.replace("webcal://", "https://"))
                    r.raise_for_status()
                    raw.append((f"Kalender {n}", r.text))
                except httpx.HTTPError as exc:
                    errs.append(f"Kalender {n}: {type(exc).__name__}")
        _ical_cache.update(t=time.time(), raw=raw, errs=errs)
    tz = _tz()
    out = []
    for cal, text in _ical_cache["raw"]:
        evs = _ical_parse(text, cal)
        overrides = {(e.get("uid"), e["recurrence_id"]) for e in evs if e.get("recurrence_id")}
        for ev in evs:
            if ev.get("cancelled"):
                continue
            allday = ev.get("allday")
            dur = (ev["end"] - ev["start"]) if ev.get("end") else ev.get("duration") or (_dt.timedelta(days=1) if allday else _dt.timedelta(hours=1))
            for st in _expand(ev, w_start, w_end) if not ev.get("recurrence_id") else [ev["start"]]:
                if ev.get("rrule") and (ev.get("uid"), st) in overrides:
                    continue
                sd = _dt.datetime.combine(st, _dt.time(), tzinfo=tz) if allday else st.astimezone(tz)
                ed = sd + dur
                if ed <= w_start or sd >= w_end:
                    continue
                out.append({"title": ev.get("title") or "(ohne Titel)", "location": ev.get("location", ""), "allday": bool(allday),
                            "start": sd.isoformat(), "end": ed.isoformat(), "cal": cal})
    g_evs, g_errs = await gcal_events(w_start, w_end)
    h_evs, h_errs = await ha_cal_events(w_start, w_end)
    for extra in (g_evs, h_evs):  # gleicher Termin aus mehreren Quellen nur einmal
        have = {(e["title"].lower(), e["start"][:16]) for e in out}
        out += [e for e in extra if (e["title"].lower(), e["start"][:16]) not in have]
    out.sort(key=lambda e: e["start"])
    return out[:limit], list(_ical_cache["errs"]) + g_errs + h_errs


@app.get("/j/calendar")
async def calendar(days: int = 7):
    evs, errs = await calendar_events(max(1, min(days, 60)))
    s = _secrets_load()
    return JSONResponse({"events": evs, "errors": errs, "configured": bool(s.get("ical_urls") or s.get("gcal_refresh_token") or _hacal_cache.get("cals"))}, headers={"Cache-Control": "no-store"})


# ---------------- Begruessung (Punkt 1) ----------------
_GREET_FALLBACK = [
    "{gruss}, {t}. Es ist {zeit}, {wetter}. Alle Systeme stehen zu Ihrer Verfügung.",
    "{gruss}, {t}. {wetter_satz} Ich habe mir erlaubt, schon einmal alles vorzubereiten.",
    "Willkommen zurück, {t}. {wetter_satz} Womit darf ich heute dienen?",
    "{gruss}, {t}. Wir haben {wochentag}, {zeit}. Ich bin bereit, wann immer Sie es sind.",
    "Ah, {t}. {gruss}. {wetter_satz} Die Systeme laufen, wie Sie es von mir erwarten dürfen.",
]


@app.post("/j/greeting")
async def greeting(request: Request):
    try:
        d = await request.json()
    except Exception:
        d = {}
    now = _dt.datetime.now(_tz(str(d.get("tz", ""))))
    hour = now.hour
    gruss = "Guten Morgen" if 4 <= hour < 11 else "Guten Tag" if hour < 17 else "Guten Abend" if hour < 23 else "Noch wach"
    wd = ["Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag"][now.weekday()]
    months = ["Januar", "Februar", "März", "April", "Mai", "Juni", "Juli", "August", "September", "Oktober", "November", "Dezember"]
    datum = f"{wd}, {now.day}. {months[now.month - 1]}"
    w = d.get("weather") or {}
    wtxt = f"{w.get('temp')}, {w.get('desc')} in {w.get('place')}" if w.get("temp") else ""
    events = [str(e)[:80] for e in (d.get("events") or [])][:4]
    last = _kv_get("greetings", []) or []
    styles = ["mit einer feinen ironischen Bemerkung", "besonders formvollendet", "knapp und trocken",
              "mit einem höflichen Hinweis auf das Wetter", "mit einer leisen Anspielung auf die Uhrzeit",
              "fürsorglich, aber zurückhaltend", "mit britischem Understatement"]
    sysmsg = (f"Du bist J.A.R.V.I.S., ein höflicher, trocken-humorvoller britischer KI-Butler. Du sprichst Deutsch und "
              f"siezt deinen Herrn, Anrede '{USER_TITLE}'. Schreibe EINE Begrüßung zum Öffnen des Systems: höchstens zwei "
              f"Sätze, höchstens 35 Wörter, ohne Emojis, ohne Anführungszeichen. Verwende eigene Formulierungen, keine "
              f"Zitate aus Filmen. Erwähne Tageszeit, Datum und Wetter natürlich, Termine nur wenn vorhanden.")
    user = (f"Jetzt: {datum}, {now.strftime('%H:%M')} Uhr. Wetter: {wtxt or 'unbekannt'}. "
            f"Termine heute: {'; '.join(events) if events else 'keine'}. Stil: {_random.choice(styles)}. "
            f"Nicht wiederholen: {' | '.join(last[-5:]) or '-'}")
    res = await ai_chat([{"role": "system", "content": sysmsg}, {"role": "user", "content": user}], max_tokens=120,
                        temperature=1.0, timeout=12, external=True)
    text = " ".join((res.get("text") or "").split()).strip('"„“ ')
    if not text or len(text) > 400:
        wsatz = f"Draußen sind es {w.get('temp')}, {str(w.get('desc', '')).lower()}." if w.get("temp") else ""
        text = _random.choice(_GREET_FALLBACK).format(gruss=gruss, t=USER_TITLE, zeit=now.strftime("%H:%M Uhr"),
                                                       wetter=wtxt or "das Wetter kenne ich noch nicht", wetter_satz=wsatz,
                                                       wochentag=wd).replace("  ", " ")
        res["source"] = "vorlage"
    _kv_set("greetings", (last + [text])[-20:])
    return JSONResponse({"text": text, "source": res.get("source", "")})


# ---------------- Wachwort: nur das Geraet mit der besten Erkennung antwortet ----------------
_wake_round: dict = {"start": 0.0, "claims": {}, "done": None}
WAKE_WINDOW = 0.7


@app.post("/j/wake/claim")
async def wake_claim(request: Request):
    try:
        score = float((await request.json()).get("score", 0))
    except Exception:
        score = 0.0
    dev, now = _device_id(request), time.time()
    others = [d for d in _devices_list() if d["id"] != dev and d["wake"] and d["ago"] < 15]
    if not others:
        return JSONResponse({"win": True, "alone": True})
    rnd = _wake_round
    if now - rnd["start"] > 3.0:  # neue Runde
        rnd.update(start=now, claims={}, done=None)
    if rnd["done"]:  # Runde schon entschieden: spaeter Kommende verlieren
        return JSONResponse({"win": rnd["done"] == dev, "winner": rnd["done"]})
    rnd["claims"][dev] = score
    await asyncio.sleep(max(0.0, rnd["start"] + WAKE_WINDOW - time.time()))
    if not rnd["done"]:
        rnd["done"] = max(rnd["claims"].items(), key=lambda kv: kv[1])[0]
    return JSONResponse({"win": rnd["done"] == dev, "winner": rnd["done"], "claims": len(rnd["claims"])})


@app.on_event("startup")
async def _start_services() -> None:
    if PREFS_UPSTREAM:
        return  # PC-Betrieb: Dienste laufen auf dem Server
    _db_init()
    asyncio.create_task(_items_loop())
    asyncio.create_task(_monitor_loop())
    asyncio.create_task(_weather_loop())


# =====================================================================
# Phase 2: Home Assistant, Push, Ruhezeiten, Notizen und Aufgaben,
# Nachrichten, Websites, GitHub, Websuche, Gmail, Google Kalender,
# Morgen-Briefing, Rueckfragen vor Aktionen
# =====================================================================
import difflib as _difflib
import email as _email
import hashlib as _hashlib
import imaplib as _imaplib
import smtplib as _smtplib
import socket as _socket
import ssl as _ssl
import xml.etree.ElementTree as _ET
from email.header import decode_header as _decode_header, make_header as _make_header
from email.message import EmailMessage as _EmailMessage
from email.utils import parseaddr as _parseaddr, parsedate_to_datetime as _parsedate, make_msgid as _make_msgid
from urllib.parse import urlencode as _urlencode, urlparse as _urlparse, parse_qs as _parse_qs

SECRET_FIELDS |= {"ha_token", "gmail_password", "gcal_client_secret", "gcal_refresh_token", "github_token"}
PLAIN_FIELDS |= {"ha_url", "ha_entities", "ha_notify", "ha_alarm_light", "push_channel", "quiet_from", "quiet_to",
                 "gmail_user", "gcal_client_id", "gcal_calendars", "gcal_target", "github_repos", "sites",
                 "news_feeds", "news_topics", "news_only_topics", "briefing_auto", "search_auto"}


def _on_secrets_changed() -> None:
    for c in (_news, _gh, _ha_cache, _mail_cache, _gcal_cache):
        c["t"] = 0.0
    _gtok.clear()
    _sites_wake.set()


_SECRETS_HOOKS.append(_on_secrets_changed)


def _lines(v) -> list[str]:
    return [x.strip() for x in _re.split(r"[\n,;]+", str(v or "")) if x.strip()]


def _hm(v: str):
    m = _re.fullmatch(r"\s*(\d{1,2})(?::(\d{2}))?\s*", v or "")
    return (int(m.group(1)) % 24) * 60 + int(m.group(2) or 0) if m else None


def _in_quiet(now: _dt.datetime | None = None) -> bool:
    """Ruhezeit (Server-Einstellung, z. B. 23:00 bis 07:00): Alarme nur als Push, kein Ton, kein Licht."""
    s = _secrets_load()
    a, b = _hm(s.get("quiet_from", "")), _hm(s.get("quiet_to", ""))
    if a is None or b is None or a == b:
        return False
    now = now or _dt.datetime.now(_tz())
    m = now.hour * 60 + now.minute
    return a <= m < b if a < b else (m >= a or m < b)


# ---------------- Ansagen (nur ein Geraet spricht) ----------------
def _speaker_device() -> str:
    online = {d["id"] for d in _devices_list() if d["ago"] < 15}
    last = _kv_get("last_active_device", "")
    if last in online:
        return last
    return sorted(online)[0] if online else ""


def announce(text: str, level: str = "info", push_too: bool = False, source: str = "") -> None:
    emit("announce", {"text": text, "level": level, "source": source, "speaker": _speaker_device(), "quiet": _in_quiet()})
    event(f"Ansage: {text}")
    if push_too:
        asyncio.create_task(push(text, "Jarvis" + (f" {source}" if source else "")))


# ---------------- Push: WhatsApp und/oder Home-Assistant-App ----------------
def _ha_ready(s: dict | None = None) -> bool:
    s = s or _secrets_load()
    return bool(s.get("ha_url") and s.get("ha_token"))


async def push_ha(text: str, title: str = "Jarvis", level: str = "info") -> tuple[bool, str]:
    s = _secrets_load()
    targets = [t.removeprefix("notify.") for t in _lines(s.get("ha_notify"))]
    if not _ha_ready(s) or not targets:
        return False, "Home-Assistant-App ist nicht eingerichtet."
    data = {"message": text[:900], "title": title}
    if level == "rot":
        data["data"] = {"priority": "high", "ttl": 0, "push": {"interruption-level": "time-sensitive"}}
    ok_all, msgs = True, []
    for t in targets:
        try:
            await ha_req("POST", f"services/notify/{t}", data)
            msgs.append(f"{t}: gesendet")
        except Exception as exc:  # noqa: BLE001
            ok_all = False
            msgs.append(f"{t}: {exc}")
    return ok_all, "; ".join(msgs)


async def push(text: str, title: str = "Jarvis", level: str = "info", force: bool = False) -> tuple[bool, str]:
    s = _secrets_load()
    ch = s.get("push_channel") or "auto"
    ha_ok = _ha_ready(s) and bool(_lines(s.get("ha_notify")))
    use_ha = ch in ("ha", "beide") or (ch == "auto" and ha_ok)
    use_wa = ch in ("whatsapp", "beide") or (ch == "auto" and not ha_ok)
    res = []
    if use_ha:
        res.append(await push_ha(text, title, level))
    if use_wa:
        res.append(await push_whatsapp(f"{title}: {text}", force))
    if not res:
        return False, "Kein Push-Kanal eingerichtet."
    return any(r[0] for r in res), " | ".join(r[1] for r in res)


async def _alarm_side_effects(level: str, text: str) -> None:
    quiet = _in_quiet()
    if level == "rot" or (quiet and level == "orange"):
        await push(text, "Jarvis ALARM" if level == "rot" else "Jarvis Warnung", level)
    s = _secrets_load()
    lights = _lines(s.get("ha_alarm_light"))
    if level in ("orange", "rot") and not quiet and lights and _ha_ready(s):
        for ent in lights:
            body = {"entity_id": ent, "flash": "long", "color_name": "red" if level == "rot" else "orange"}
            try:
                await ha_req("POST", "services/light/turn_on", body)
            except Exception:  # noqa: BLE001
                try:
                    body.pop("color_name")
                    await ha_req("POST", "services/light/turn_on", body)
                except Exception as exc:  # noqa: BLE001
                    print(f"Alarm-Licht {ent}: {exc}", flush=True)


# ---------------- Rueckfragen: Aktionen erst nach OK ----------------
_pending: dict[str, dict] = {}
_YW = r"(ja|jawohl|jep|ok|okay|genau|mach das|mach es|bitte|einverstanden|richtig|senden|sende|abschicken|eintragen|bestätigt|bestaetigt|tu es|los|gerne|danke|sir|jarvis)"
_NW = r"(nein|nö|noe|nee|abbrechen|stopp|stop|lieber nicht|doch nicht|vergiss es|cancel|danke|sir|jarvis)"
_YES = _re.compile(r"^\s*(jarvis[\s,]*)?(ja|jawohl|jep|ok|okay|genau|mach das|mach es|einverstanden|richtig|senden|sende|abschicken|eintragen|bestätigt|bestaetigt|tu es|los)([\s,.!]+" + _YW + r")*[\s,.!]*$", _re.I)
_NO = _re.compile(r"^\s*(jarvis[\s,]*)?(nein|nö|noe|nee|abbrechen|stopp|stop|lieber nicht|doch nicht|vergiss es|cancel)([\s,.!]+" + _NW + r")*[\s,.!]*$", _re.I)


def _ask(dev: str, kind: str, data: dict, question: str, display: str = "") -> dict:
    pid = _secrets.token_hex(6)
    _pending[dev] = {"id": pid, "kind": kind, "data": data, "ts": time.time(), "question": question}
    return {"handled": True, "say": question, "display": display or question,
            "confirm": {"id": pid, "text": question}}


async def _run_pending(p: dict) -> str:
    k, d = p["kind"], p["data"]
    if k == "ha":
        await ha_req("POST", f"services/{d['domain']}/{d['service']}", {"entity_id": d["entity_id"], **d.get("extra", {})})
        _ha_cache["t"] = 0.0
        return f"Erledigt, {USER_TITLE}."
    if k == "gcal_add":
        name = await cal_insert(d)
        return f"Eingetragen in „{name}“, {USER_TITLE}."
    if k == "mail_send":
        await asyncio.to_thread(_mail_send_sync, d["to"], d["subject"], d["body"], d.get("in_reply_to", ""), d.get("references", ""))
        _mail_cache["t"] = 0.0
        return f"Die Nachricht ist unterwegs, {USER_TITLE}."
    return "Erledigt."


@app.post("/j/confirm")
async def confirm(request: Request):
    try:
        d = await request.json()
        pid, yes = str(d.get("id", "")), bool(d.get("yes"))
    except Exception:
        return JSONResponse({"detail": "Kein gueltiges JSON"}, status_code=400)
    dev = next((k for k, v in _pending.items() if v["id"] == pid), None)
    if not dev:
        return JSONResponse({"ok": False, "say": "Diese Rückfrage ist abgelaufen."})
    p = _pending.pop(dev)
    if not yes:
        return JSONResponse({"ok": True, "say": f"Verstanden, {USER_TITLE}. Ich lasse es."})
    try:
        r = await _run_pending(p)
        return JSONResponse({"ok": True, **(r if isinstance(r, dict) else {"say": r})})
    except Exception as exc:  # noqa: BLE001
        return JSONResponse({"ok": False, "say": f"Das hat nicht geklappt: {exc}"})


# ---------------- Home Assistant ----------------
_ha_cache: dict = {"t": 0.0, "states": [], "error": ""}
HA_TOGGLE = {"light", "switch", "fan", "input_boolean", "automation", "siren", "humidifier", "media_player"}
HA_CRITICAL = {"lock", "alarm_control_panel", "cover", "climate", "valve", "garage_door"}


async def ha_req(method: str, path: str, body=None, timeout: float = 15.0):
    s = _secrets_load()
    if not _ha_ready(s):
        raise RuntimeError("Home Assistant ist nicht eingerichtet")
    url = s["ha_url"].rstrip("/")
    if url.endswith("/api"):
        url = url[:-4]
    async with httpx.AsyncClient(timeout=timeout) as c:
        r = await c.request(method, f"{url}/api/{path}", json=body, headers={"Authorization": f"Bearer {s['ha_token']}"})
    if r.status_code == 401:
        raise RuntimeError("Token ungültig (401)")
    r.raise_for_status()
    return r.json() if r.content else None


async def ha_states(force: bool = False) -> list[dict]:
    if force or time.time() - _ha_cache["t"] > 8:
        try:
            _ha_cache.update(states=await ha_req("GET", "states") or [], error="", t=time.time())
        except Exception as exc:  # noqa: BLE001
            _ha_cache.update(error=str(exc), t=time.time())
    return _ha_cache["states"]


def _ha_name(st: dict) -> str:
    return (st.get("attributes") or {}).get("friendly_name") or st.get("entity_id", "")


def _ha_view(st: dict) -> dict:
    a = st.get("attributes") or {}
    dom = st["entity_id"].split(".")[0]
    return {"id": st["entity_id"], "name": _ha_name(st), "state": st.get("state"), "domain": dom,
            "unit": a.get("unit_of_measurement", ""), "toggle": dom in HA_TOGGLE or dom in ("scene", "script", "button", "cover", "lock"),
            "critical": dom in HA_CRITICAL, "icon": a.get("icon", "")}


@app.get("/j/ha")
async def ha_panel(all: int = 0):
    s = _secrets_load()
    if not _ha_ready(s):
        return JSONResponse({"configured": False})
    states = await ha_states()
    if all:
        return JSONResponse({"configured": True, "error": _ha_cache["error"],
                             "entities": sorted((_ha_view(x) for x in states), key=lambda e: e["id"])})
    want = _lines(s.get("ha_entities"))
    by_id = {x["entity_id"]: x for x in states}
    return JSONResponse({"configured": True, "error": _ha_cache["error"],
                         "entities": [_ha_view(by_id[e]) for e in want if e in by_id], "missing": [e for e in want if e not in by_id]})


def _ha_service(dom: str, action: str) -> tuple[str, str]:
    if dom in ("scene", "script", "button"):
        return dom, "press" if dom == "button" else "turn_on"
    if dom == "cover":
        return dom, {"on": "open_cover", "off": "close_cover"}.get(action, "toggle")
    if dom == "lock":
        return dom, "unlock" if action == "on" else "lock"
    return ("homeassistant" if dom not in HA_TOGGLE else dom), {"on": "turn_on", "off": "turn_off"}.get(action, "toggle")


@app.post("/j/ha/act")
async def ha_act(request: Request):
    """Schalten per Klick. Kritische Geraete (Schloss, Tor, Heizung) nur mit confirmed=true (Rueckfrage im HUD)."""
    try:
        d = await request.json()
        ent, action = str(d["entity_id"]), str(d.get("action", "toggle"))
    except Exception:
        return JSONResponse({"detail": "entity_id noetig"}, status_code=400)
    dom = ent.split(".")[0]
    if dom in HA_CRITICAL and not d.get("confirmed"):
        return JSONResponse({"ok": False, "need_confirm": True})
    if dom == "lock" and action == "toggle":
        st = next((x for x in await ha_states() if x["entity_id"] == ent), {})
        action = "on" if st.get("state") == "locked" else "off"
    dsvc, svc = _ha_service(dom, action)
    try:
        await ha_req("POST", f"services/{dsvc}/{svc}", {"entity_id": ent})
    except Exception as exc:  # noqa: BLE001
        return JSONResponse({"ok": False, "msg": str(exc)})
    _ha_cache["t"] = 0.0
    return JSONResponse({"ok": True})


_HA_STOP = {"die", "der", "das", "den", "dem", "im", "in", "am", "an", "aus", "ein", "bitte", "mal", "jarvis", "schalte",
            "schalt", "mach", "mache", "stell", "stelle", "von", "vom", "zum", "zur", "mir", "auf", "ab", "zu", "und", "alle"}


def _norm_de(s: str) -> str:
    return s.lower().replace("ä", "ae").replace("ö", "oe").replace("ü", "ue").replace("ß", "ss").replace("_", " ").replace(".", " ")


def _ha_match(phrase: str, states: list[dict], domains: set[str] | None = None) -> tuple[dict | None, float]:
    words = [w for w in _re.findall(r"[a-z0-9]+", _norm_de(phrase)) if w not in _HA_STOP]
    if not words:
        return None, 0.0
    best, score = None, 0.0
    for st in states:
        dom = st["entity_id"].split(".")[0]
        if domains and dom not in domains:
            continue
        hay = _norm_de(_ha_name(st) + " " + st["entity_id"].split(".", 1)[1])
        toks = set(_re.findall(r"[a-z0-9]+", hay))
        sc = 0.0
        for w in words:
            if w in toks:
                sc += 1
            elif any(t.startswith(w[:5]) or w.startswith(t[:5]) for t in toks if len(t) >= 4 and len(w) >= 4):
                sc += 0.7
            else:
                sc += max((_difflib.SequenceMatcher(None, w, t).ratio() for t in toks), default=0) * 0.5 if len(w) > 3 else 0
        sc = sc / len(words) + (0.05 if dom in ("light", "switch") else 0)
        if sc > score:
            best, score = st, sc
    return best, score


_HA_DEVWORDS = r"licht|lampe|leuchte|steckdose|schalter|ventilator|heizung|rollladen|rolladen|jalousie|rollo|garage|\btor\b|schloss|tür\b|tuer\b|fernseher|\btv\b|radio|musik|szene|thermostat|klima"


HA_SURE = 0.85  # feste Befehle nur bei eindeutigem Treffer, sonst entscheidet der Agent mit allen Geraeten


def _agent_ok() -> bool:
    """Externe KI fuer den Home-Assistant-Agenten vorhanden (das lokale Kleinmodell kann keine Werkzeuge bedienen)."""
    try:
        return _flag(_secrets_load(), "chat_external", True) and any(c["model"] for c in _ai_confs())
    except Exception:  # noqa: BLE001
        return False


async def _ha_intent(text: str, low: str, dev: str) -> dict | None:
    s = _secrets_load()
    if not _ha_ready(s):
        return None
    m = _re.search(r"\b(schalt\w*|mach\w*|dreh\w*)\b\s+(.+?)\s+\b(an|ein|aus|ab)\b\s*[.!?]*$", low)
    act = None
    if m:
        phrase, act = m.group(2), "on" if m.group(3) in ("an", "ein") else "off"
    else:
        m = _re.search(r"\b(öffne|oeffne|schließe|schliesse|schließ|mach)\b\s+(.+?)\s*(auf|zu|ab)?\s*[.!?]*$", low)
        if m and _re.search(_HA_DEVWORDS, low) and (m.group(1) != "mach" or m.group(3)):
            phrase = m.group(2)
            act = "on" if m.group(1).startswith(("öff", "oeff")) or m.group(3) == "auf" else "off"
        m2 = _re.search(r"\b(aktiviere|starte)\b\s+(?:die\s+)?(szene|skript|script)\s+(.+?)\s*[.!?]*$", low)
        if m2:
            phrase, act = m2.group(3), "on"
    if act is None:
        q = _re.search(r"\b(wie (warm|kalt|feucht|hell)|welche temperatur|wieviel grad|wie viel grad|ist (die|das|der)\s+.+\s+(an|aus|offen|zu|geschlossen|abgeschlossen))\b", low)
        if not q:
            return None
        states = await ha_states()
        doms = {"sensor", "climate", "weather"} if _re.search(r"warm|kalt|grad|temperatur", low) else \
            {"sensor"} if _re.search(r"feucht|hell", low) else None
        st, sc = _ha_match(_re.sub(r"\b(wie|warm|kalt|feucht|hell|ist|es|welche|temperatur|grad|viel|wieviel|offen|geschlossen|abgeschlossen)\b", " ", low), states, doms)
        if not st or sc < (HA_SURE if _agent_ok() else 0.55):
            return None  # unsicher: der Home-Assistant-Agent sucht selbst (statt irgendeinen Sensor vorzulesen)
        a = st.get("attributes") or {}
        val = a.get("current_temperature", st["state"]) if st["entity_id"].startswith("climate.") else st["state"]
        unit = a.get("unit_of_measurement", "°C" if st["entity_id"].startswith("climate.") else "")
        word = {"on": "an", "off": "aus", "open": "offen", "closed": "geschlossen", "locked": "abgeschlossen", "unlocked": "offen"}.get(str(val), str(val))
        return {"handled": True, "say": f"{_ha_name(st)}: {word}{(' ' + unit) if unit and unit not in word else ''}, {USER_TITLE}."}
    states = await ha_states()
    if not states:
        return {"handled": True, "say": f"Home Assistant antwortet gerade nicht, {USER_TITLE}."}
    doms = HA_TOGGLE | {"cover", "lock", "scene", "script", "climate"}
    st, sc = _ha_match(phrase, states, doms)
    if _agent_ok() and (not st or sc < HA_SURE):
        return None  # unsicher: nicht raten (falsches Geraet) und nicht aufgeben, sondern den Agenten suchen lassen
    if not st or sc < 0.6:
        if _re.search(_HA_DEVWORDS, low):
            return {"handled": True, "say": f"Verzeihung, {USER_TITLE}, ein Gerät namens „{phrase.strip()}“ finde ich in Home Assistant nicht."}
        return None
    dom = st["entity_id"].split(".")[0]
    dsvc, svc = _ha_service(dom, act)
    name = _ha_name(st)
    if dom in HA_CRITICAL:
        verb = {"open_cover": "öffnen", "close_cover": "schließen", "unlock": "aufschließen", "lock": "abschließen",
                "turn_on": "einschalten", "turn_off": "ausschalten"}.get(svc, "schalten")
        return _ask(dev, "ha", {"domain": dsvc, "service": svc, "entity_id": st["entity_id"]}, f"Soll ich {name} wirklich {verb}, {USER_TITLE}?")
    try:
        await ha_req("POST", f"services/{dsvc}/{svc}", {"entity_id": st["entity_id"]})
    except Exception as exc:  # noqa: BLE001
        return {"handled": True, "say": f"Home Assistant meldet einen Fehler: {exc}"}
    _ha_cache["t"] = 0.0
    return {"handled": True, "say": f"{name} ist {'an' if act == 'on' else 'aus'}, {USER_TITLE}." if dom in HA_TOGGLE else f"Erledigt: {name}."}


# ---------------- Notizen und Aufgaben ----------------
def _notes_init() -> None:
    with _db_lock, _db() as con:
        con.executescript("""
        CREATE TABLE IF NOT EXISTS notes (id INTEGER PRIMARY KEY, ts REAL, kind TEXT, text TEXT, due REAL,
            done INTEGER DEFAULT 0, item_id INTEGER, updated REAL);
        CREATE TABLE IF NOT EXISTS knowledge (id INTEGER PRIMARY KEY, ts REAL, source TEXT, query TEXT, text TEXT, sources TEXT);
        CREATE TABLE IF NOT EXISTS site_checks (id INTEGER PRIMARY KEY, ts REAL, url TEXT, ok INTEGER, ms INTEGER, code INTEGER, err TEXT);
        CREATE INDEX IF NOT EXISTS site_checks_url_ts ON site_checks(url, ts);
        """)


def _note_sync_item(nid: int) -> None:
    n = _q("SELECT * FROM notes WHERE id=?", (nid,), one=True)
    if not n:
        return
    if n["item_id"]:
        _q("UPDATE items SET state='cancelled' WHERE id=? AND state='active'", (n["item_id"],))
        emit("item-done", {"id": n["item_id"]})
        _q("UPDATE notes SET item_id=NULL WHERE id=?", (nid,))
    if n["kind"] == "task" and n["due"] and not n["done"] and n["due"] > time.time():
        it = _item_new("reminder", n["due"], f"Aufgabe: {n['text']}", "server")
        _q("UPDATE notes SET item_id=? WHERE id=?", (it["id"], nid))


def note_add(kind: str, text: str, due: float | None = None) -> dict:
    nid = _q("INSERT INTO notes(ts, kind, text, due, updated) VALUES(?, ?, ?, ?, ?)", (time.time(), kind, text[:2000], due, time.time()))
    _note_sync_item(nid)
    emit("notes", {"id": nid})
    return _q("SELECT * FROM notes WHERE id=?", (nid,), one=True)


@app.get("/j/notes")
async def notes_list(kind: str = "", done: int = 0, q: str = ""):
    sql, args = "SELECT * FROM notes WHERE 1=1", []
    if kind in ("note", "task"):
        sql += " AND kind=?"
        args.append(kind)
    if not done:
        sql += " AND done=0"
    for w in q.lower().split()[:6]:
        sql += " AND LOWER(text) LIKE ?"
        args.append(f"%{w}%")
    rows = _q(sql + " ORDER BY done, CASE WHEN due IS NULL THEN 1 ELSE 0 END, due, ts DESC LIMIT 300", args)
    return JSONResponse({"notes": rows}, headers={"Cache-Control": "no-store"})


@app.post("/j/notes")
async def notes_add(request: Request):
    try:
        d = await request.json()
        kind, text = str(d.get("kind", "note")), str(d["text"]).strip()
        assert kind in ("note", "task") and text
    except Exception:
        return JSONResponse({"detail": "kind (note|task) und text noetig"}, status_code=400)
    due = d.get("due")
    if isinstance(due, str) and due:
        w = _parse_when(due, _dt.datetime.now(_tz()))
        due = w.timestamp() if w else None
    return JSONResponse(note_add(kind, text, float(due) if due else None))


@app.put("/j/notes/{nid}")
async def notes_edit(nid: int, request: Request):
    try:
        d = await request.json()
    except Exception:
        return JSONResponse({"detail": "Kein gueltiges JSON"}, status_code=400)
    n = _q("SELECT * FROM notes WHERE id=?", (nid,), one=True)
    if not n:
        return JSONResponse({"detail": "Nicht gefunden"}, status_code=404)
    text = str(d.get("text", n["text"]))[:2000]
    due = d["due"] if "due" in d else n["due"]
    if isinstance(due, str):
        w = _parse_when(due, _dt.datetime.now(_tz())) if due else None
        due = w.timestamp() if w else None
    done = int(bool(d.get("done", n["done"])))
    kind = d.get("kind", n["kind"]) if d.get("kind") in ("note", "task") else n["kind"]
    _q("UPDATE notes SET text=?, due=?, done=?, kind=?, updated=? WHERE id=?", (text, due, done, kind, time.time(), nid))
    _note_sync_item(nid)
    emit("notes", {"id": nid})
    return JSONResponse(_q("SELECT * FROM notes WHERE id=?", (nid,), one=True))


@app.delete("/j/notes/{nid}")
async def notes_del(nid: int):
    _q("UPDATE notes SET done=1 WHERE id=?", (nid,))
    _note_sync_item(nid)
    _q("DELETE FROM notes WHERE id=?", (nid,))
    emit("notes", {"id": nid})
    return JSONResponse({"ok": True})


def _strip_when(t: str) -> str:
    t = _re.sub(r"\b(bis|für|fuer|am|zum)?\s*(heute|morgen|übermorgen|uebermorgen|nächste woche|naechste woche|(nächsten?\s+)?(" + "|".join(_WD) +
                r"))\b(\s+(früh|abend|mittag|nachmittag|vormittag))?|\b(am\s+)?\d{1,2}\.\s*\d{1,2}\.?\d*|\bum\s+\d{1,2}([:.]\d{2})?(\s*uhr)?|\bin\s+\S+\s+(minuten?|stunden?|tage?n?)\b", " ", t, flags=_re.I)
    return _re.sub(r"\s+", " ", t).strip(" ,.:;!?-")


async def _notes_intent(text: str, low: str) -> dict | None:
    now = _dt.datetime.now(_tz())
    m = _re.match(r"^\s*(?:jarvis[\s,]*)?(?:bitte\s+)?(notiere|notier|notiz|schreib\w*\s+(?:dir\s+)?auf|merk\s+dir|halte\s+fest)\b[\s:,]*(?:dass\s+)?(.+)$", text, _re.I)
    if m and not _re.search(r"\b(aufgabe|to-?do)\b", low):
        note = m.group(2).strip(" .")
        note_add("note", note[:1].upper() + note[1:])
        return {"handled": True, "say": f"Notiert, {USER_TITLE}."}
    m = _re.search(r"(?:neue aufgabe|aufgabe hinzufügen|aufgabe anlegen|auf (?:die|meine) (?:to-?do-?liste|aufgabenliste)|zu meinen aufgaben|zur aufgabenliste|ich muss noch)[\s:,]*(.*)$", text, _re.I)
    if m:
        rest = m.group(1) or ""
        rest = _re.sub(r"^(setzen|setze|hinzufügen|:)\s*", "", rest, flags=_re.I)
        when = _parse_when(rest, now) if _re.search(r"\b(heute|morgen|übermorgen|bis|am|um|montag|dienstag|mittwoch|donnerstag|freitag|samstag|sonntag|in\s+\d)", rest, _re.I) else None
        task = _strip_when(rest) or rest.strip()
        if not task:
            return {"handled": True, "say": f"Welche Aufgabe soll ich notieren, {USER_TITLE}?"}
        note_add("task", task[:1].upper() + task[1:], when.timestamp() if when else None)
        return {"handled": True, "say": f"Aufgabe notiert{', fällig ' + _fmt_when(when, now) if when else ''}, {USER_TITLE}."}
    if _re.search(r"\b(welche|meine|offene\w*|was steht auf meiner)\s+(aufgaben|to-?dos?|aufgabenliste|to-?do-?liste)\b|\baufgaben\b.*\b(heute|offen)\b", low):
        rows = _q("SELECT * FROM notes WHERE kind='task' AND done=0 ORDER BY CASE WHEN due IS NULL THEN 1 ELSE 0 END, due LIMIT 8")
        if not rows:
            return {"handled": True, "say": f"Ihre Aufgabenliste ist leer, {USER_TITLE}."}
        parts = [r["text"] + (f" ({_fmt_when(_dt.datetime.fromtimestamp(r['due'], now.tzinfo), now)})" if r["due"] else "") for r in rows]
        return {"handled": True, "say": f"{len(rows)} offene Aufgabe{'' if len(rows) == 1 else 'n'}: " + "; ".join(parts) + "."}
    if _re.search(r"\b(welche|meine|lies\w*\s+(mir\s+)?(meine\s+)?)\s*notizen\b", low):
        rows = _q("SELECT * FROM notes WHERE kind='note' AND done=0 ORDER BY ts DESC LIMIT 5")
        return {"handled": True, "say": ("Ihre letzten Notizen: " + "; ".join(r["text"] for r in rows) + ".") if rows else f"Keine Notizen vorhanden, {USER_TITLE}."}
    m = _re.search(r"(?:aufgabe\s+)?(.+?)\s+(?:ist\s+)?(?:erledigt|abhaken|abgehakt|fertig)\b|(?:hake|hak)\s+(.+?)\s+ab\b", low)
    if m and _re.search(r"\b(erledigt|abhaken|abgehakt|hake|hak)\b", low):
        phrase = (m.group(1) or m.group(2) or "").replace("aufgabe", "").strip()
        rows = _q("SELECT * FROM notes WHERE kind='task' AND done=0")
        best = max(rows, key=lambda r: _difflib.SequenceMatcher(None, phrase, r["text"].lower()).ratio() + (0.5 if phrase and phrase in r["text"].lower() else 0), default=None)
        if not best:
            return {"handled": True, "say": f"Es gibt keine offenen Aufgaben, {USER_TITLE}."}
        _q("UPDATE notes SET done=1, updated=? WHERE id=?", (time.time(), best["id"]))
        _note_sync_item(best["id"])
        emit("notes", {"id": best["id"]})
        return {"handled": True, "say": f"Abgehakt: {best['text']}."}
    return None


# ---------------- Nachrichten (RSS) ----------------
DEFAULT_FEEDS = ["https://www.tagesschau.de/index~rss2.xml", "https://www.heise.de/rss/heise-top-atom.xml"]
_news: dict = {"t": 0.0, "items": [], "errors": [], "summary": "", "sum_t": 0.0}


def _xml_safe(text: str) -> str:
    return _re.sub(r"<!DOCTYPE[^>\[]*(\[[\s\S]*?\])?\s*>", "", text, flags=_re.I)


def _strip_html(s: str) -> str:
    import html as _html
    return " ".join(_html.unescape(_re.sub(r"<[^>]+>", " ", s or "")).split())


def _feed_parse(text: str, src: str) -> list[dict]:
    root = _ET.fromstring(_xml_safe(text).encode("utf-8", "ignore"))
    out = []
    title = src
    for el in root.iter():
        tag = el.tag.split("}")[-1]
        if tag == "title" and title == src and el.text:
            title = el.text.strip()
        if tag not in ("item", "entry"):
            continue
        d = {"source": title}
        for ch in el:
            t = ch.tag.split("}")[-1]
            if t == "title":
                d["title"] = _strip_html(ch.text or "")
            elif t == "link":
                d["link"] = ch.get("href") or (ch.text or "").strip() if not d.get("link") or ch.get("rel") in (None, "alternate") else d["link"]
            elif t in ("description", "summary", "content") and not d.get("summary"):
                d["summary"] = _strip_html(ch.text or "")[:400]
            elif t in ("pubDate", "published", "updated", "date") and not d.get("ts"):
                v = (ch.text or "").strip()
                try:
                    d["ts"] = _parsedate(v).timestamp()
                except Exception:  # noqa: BLE001
                    try:
                        d["ts"] = _dt.datetime.fromisoformat(v.replace("Z", "+00:00")).timestamp()
                    except ValueError:
                        pass
        if d.get("title"):
            d.setdefault("ts", time.time())
            out.append(d)
    return out


def _news_topics(s: dict) -> list[tuple[str, list[str]]]:
    """Zeilen 'Thema: wort, wort' oder nur 'wort'."""
    out = []
    for line in str(s.get("news_topics") or "").splitlines():
        if not line.strip():
            continue
        name, _, words = line.partition(":")
        ws = [w.strip().lower() for w in (words or name).split(",") if w.strip()]
        out.append((name.strip(), ws))
    return out


async def news_items(force: bool = False) -> list[dict]:
    s = _secrets_load()
    if force or time.time() - _news["t"] > 900:
        feeds = [u for u in _lines(s.get("news_feeds")) if u.startswith("http")] or DEFAULT_FEEDS
        items, errs = [], []
        async with httpx.AsyncClient(timeout=15.0, follow_redirects=True, headers={"User-Agent": "JarvisHUD/1.0"}) as c:
            for u in feeds[:15]:
                try:
                    r = await c.get(u)
                    r.raise_for_status()
                    items += _feed_parse(r.text, _urlparse(u).netloc)[:40]
                except Exception as exc:  # noqa: BLE001
                    errs.append(f"{_urlparse(u).netloc}: {type(exc).__name__}")
        seen, uniq = set(), []
        for it in sorted(items, key=lambda x: -x["ts"]):
            k = it["title"].lower()[:80]
            if k not in seen:
                seen.add(k)
                uniq.append(it)
        _news.update(t=time.time(), items=uniq[:150], errors=errs)
    topics = _news_topics(s)
    for it in _news["items"]:
        hay = (it["title"] + " " + it.get("summary", "")).lower()
        it["topics"] = [n for n, ws in topics if any(_re.search(r"\b" + _re.escape(w), hay) for w in ws)]
    return _news["items"]


@app.get("/j/news")
async def news(topic: str = "", limit: int = 40):
    s = _secrets_load()
    items = await news_items()
    if topic:
        items = [i for i in items if topic in i.get("topics", [])]
    elif s.get("news_only_topics") and _news_topics(s):
        items = [i for i in items if i.get("topics")]
    return JSONResponse({"items": items[:max(1, min(limit, 150))], "errors": _news["errors"],
                         "topics": [n for n, _ in _news_topics(s)]}, headers={"Cache-Control": "no-store"})


async def news_summary(force: bool = False) -> str:
    if not force and _news["summary"] and time.time() - _news["sum_t"] < 1800:
        return _news["summary"]
    s = _secrets_load()
    items = await news_items()
    if s.get("news_only_topics") and _news_topics(s):
        items = [i for i in items if i.get("topics")] or items
    if not items:
        return ""
    lines = "\n".join(f"- [{', '.join(i.get('topics') or ['Allgemein'])}] {i['title']}: {i.get('summary', '')[:160]}" for i in items[:30])
    res = await ai_chat([
        {"role": "system", "content": f"Du bist J.A.R.V.I.S., ein höflicher britischer KI-Butler, Deutsch, Anrede '{USER_TITLE}'. "
                                      "Fasse die Nachrichten zum Vorlesen zusammen: nach Themen gruppiert, höchstens 8 Sätze, "
                                      "keine Listen, kein Markdown, nur das Wichtigste, sachlich mit einem Hauch trockenem Humor."},
        {"role": "user", "content": lines}], max_tokens=450, temperature=0.5, timeout=40)
    txt = " ".join((res.get("text") or "").split())
    if txt:
        _news.update(summary=txt, sum_t=time.time())
    return txt or "Die Schlagzeilen: " + "; ".join(i["title"] for i in items[:5]) + "."


@app.get("/j/news/summary")
async def news_summary_ep(force: int = 0):
    return JSONResponse({"text": await news_summary(bool(force))})


# ---------------- Eigene Websites ----------------
_sites_state: dict[str, dict] = {}
_sites_wake = asyncio.Event()


def _ssl_days(host: str, port: int) -> float | None:
    ctx = _ssl.create_default_context()
    with _socket.create_connection((host, port), timeout=10) as sock, ctx.wrap_socket(sock, server_hostname=host) as ss:
        cert = ss.getpeercert()
    return (_ssl.cert_time_to_seconds(cert["notAfter"]) - time.time()) / 86400 if cert and cert.get("notAfter") else None


async def _site_check(c: httpx.AsyncClient, url: str) -> dict:
    st = _sites_state.setdefault(url, {"fails": 0})
    t0 = time.perf_counter()
    try:
        r = await c.get(url)
        ms = int((time.perf_counter() - t0) * 1000)
        ok, code, err = r.status_code < 400, r.status_code, "" if r.status_code < 400 else f"HTTP {r.status_code}"
    except httpx.HTTPError as exc:
        ms, ok, code, err = int((time.perf_counter() - t0) * 1000), False, 0, type(exc).__name__.replace("Error", "-Fehler")
    st.update(ok=ok, ms=ms, code=code, err=err, ts=time.time())
    st["fails"] = 0 if ok else st["fails"] + 1
    u = _urlparse(url)
    if u.scheme == "https" and (time.time() - st.get("ssl_t", 0) > 6 * 3600):
        try:
            st["ssl_days"] = await asyncio.to_thread(_ssl_days, u.hostname, u.port or 443)
            st["ssl_err"] = ""
        except Exception as exc:  # noqa: BLE001
            st["ssl_err"] = str(exc)[:120]
        st["ssl_t"] = time.time()
    _q("INSERT INTO site_checks(ts, url, ok, ms, code, err) VALUES(?, ?, ?, ?, ?, ?)", (time.time(), url, int(ok), ms, code, err))
    host = u.hostname or url
    key = f"site:{url}"
    if st["fails"] >= 2:
        alarm_raise(key, "rot", "Website", f"{host} ist nicht erreichbar ({err})")
        st["down_since"] = st.get("down_since") or time.time()
    elif ok and st.get("down_since"):
        mins = int((time.time() - st.pop("down_since")) / 60)
        alarm_clear(key)
        announce(f"{host} ist wieder erreichbar, nach etwa {mins} Minuten.", "info", push_too=True, source="Website")
    elif ok:
        alarm_clear(key)
    days = st.get("ssl_days")
    if days is not None:
        if days <= 3:
            alarm_raise(f"ssl:{url}", "orange", "Website", f"Zertifikat von {host} läuft in {max(0, int(days))} Tagen ab")
        elif days <= 14:
            alarm_raise(f"ssl:{url}", "gelb", "Website", f"Zertifikat von {host} läuft in {int(days)} Tagen ab")
        else:
            alarm_clear(f"ssl:{url}")
    return st


async def _sites_loop() -> None:
    while True:
        try:
            urls = [u if u.startswith("http") else "https://" + u for u in _lines(_secrets_load().get("sites"))][:30]
            for u in list(_sites_state):
                if u not in urls:
                    _sites_state.pop(u, None)
                    alarm_clear(f"site:{u}")
                    alarm_clear(f"ssl:{u}")
            if urls:
                async with httpx.AsyncClient(timeout=15.0, follow_redirects=True, headers={"User-Agent": "JarvisHUD-Monitor/1.0"}) as c:
                    await asyncio.gather(*(_site_check(c, u) for u in urls))
            _q("DELETE FROM site_checks WHERE ts<?", (time.time() - 30 * 86400,))
        except Exception as exc:  # noqa: BLE001
            print(f"Website-Pruefung: {exc}", flush=True)
        _sites_wake.clear()
        try:
            await asyncio.wait_for(_sites_wake.wait(), timeout=300)
        except asyncio.TimeoutError:
            pass


@app.get("/j/sites")
async def sites():
    urls = [u if u.startswith("http") else "https://" + u for u in _lines(_secrets_load().get("sites"))][:30]
    out, since = [], time.time() - 86400
    for u in urls:
        st = dict(_sites_state.get(u) or {})
        rows = _q("SELECT ts, ok, ms FROM site_checks WHERE url=? AND ts>? ORDER BY ts", (u, since))
        st.update(url=u, host=_urlparse(u).hostname or u, uptime=round(100 * sum(r["ok"] for r in rows) / len(rows), 1) if rows else None,
                  history=[[int(r["ts"]), r["ms"] if r["ok"] else -1] for r in rows][-288:])
        out.append(st)
    return JSONResponse({"sites": out}, headers={"Cache-Control": "no-store"})


@app.post("/j/sites/check")
async def sites_check_now():
    _sites_wake.set()
    await asyncio.sleep(3)
    return await sites()


# ---------------- GitHub ----------------
_gh: dict = {"t": 0.0, "repos": [], "error": "", "seeded": False}


async def gh_req(c: httpx.AsyncClient, path: str, **params):
    r = await c.get("https://api.github.com/" + path.lstrip("/"), params=params or None)
    if r.status_code in (401, 403):
        raise RuntimeError(f"GitHub verweigert den Zugriff ({r.status_code}). Token prüfen.")
    r.raise_for_status()
    return r.json()


def _checks_state(runs: list[dict]) -> str:
    if not runs:
        return "none"
    if any(x.get("conclusion") in ("failure", "timed_out", "action_required", "startup_failure") for x in runs):
        return "failure"
    if any(x.get("status") != "completed" for x in runs):
        return "pending"
    return "success"


async def github_refresh() -> None:
    s = _secrets_load()
    tok = s.get("github_token")
    if not tok:
        _gh.update(repos=[], error="", t=time.time())
        return
    seen = _kv_get("gh_seen", {}) or {}
    first = not seen
    news_: list[str] = []
    out = []
    hdr = {"Authorization": f"Bearer {tok}", "Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28",
           "User-Agent": "JarvisHUD"}
    async with httpx.AsyncClient(timeout=20.0, headers=hdr) as c:
        names = _lines(s.get("github_repos"))
        if not names:
            names = [r["full_name"] for r in await gh_req(c, "user/repos", sort="pushed", per_page=5)]
        for full in names[:10]:
            try:
                repo = await gh_req(c, f"repos/{full}")
                br = repo.get("default_branch", "main")
                commits = await gh_req(c, f"repos/{full}/commits", sha=br, per_page=5)
                head = commits[0]["sha"] if commits else ""
                runs = (await gh_req(c, f"repos/{full}/commits/{head}/check-runs", per_page=50)).get("check_runs", []) if head else []
                main_state = _checks_state(runs)
                prs = []
                for pr in (await gh_req(c, f"repos/{full}/pulls", state="open", per_page=20))[:8]:
                    sha = pr["head"]["sha"]
                    pr_runs = (await gh_req(c, f"repos/{full}/commits/{sha}/check-runs", per_page=50)).get("check_runs", [])
                    revs = await gh_req(c, f"repos/{full}/pulls/{pr['number']}/reviews", per_page=50)
                    p = {"number": pr["number"], "title": pr["title"], "user": pr["user"]["login"], "url": pr["html_url"],
                         "draft": pr.get("draft", False), "checks": _checks_state(pr_runs), "sha": sha[:7],
                         "reviews": [{"user": r["user"]["login"], "state": r["state"]} for r in revs if r.get("user")][-5:]}
                    prs.append(p)
                    k = f"{full}#{p['number']}"
                    if k not in seen.get("prs", []):
                        news_.append(f"Neuer Pull Request in {repo['name']}: {p['title']}, von {p['user']}.")
                    for r in revs:
                        rk = f"{full}#r{r['id']}"
                        if rk not in seen.get("reviews", []) and r.get("state") in ("APPROVED", "CHANGES_REQUESTED", "COMMENTED"):
                            word = {"APPROVED": "freigegeben", "CHANGES_REQUESTED": "Änderungen verlangt", "COMMENTED": "kommentiert"}[r["state"]]
                            news_.append(f"Review in {repo['name']}, Pull Request {p['number']}: {r['user']['login']} hat {word}.")
                        seen.setdefault("reviews", []).append(rk)
                    ck = f"{full}@{sha}"
                    if p["checks"] == "failure" and ck not in seen.get("failed", []):
                        news_.append(f"Prüfung fehlgeschlagen in {repo['name']}, Pull Request {p['number']}.")
                        seen.setdefault("failed", []).append(ck)
                if main_state == "failure" and f"{full}@{head}" not in seen.get("failed", []):
                    news_.append(f"Prüfung auf {br} in {repo['name']} ist rot.")
                    seen.setdefault("failed", []).append(f"{full}@{head}")
                seen["prs"] = [x for x in seen.get("prs", []) if not x.startswith(full + "#")] + [f"{full}#{p['number']}" for p in prs]
                out.append({"name": full, "url": repo["html_url"], "branch": br, "checks": main_state, "prs": prs,
                            "commits": [{"sha": x["sha"][:7], "msg": (x["commit"]["message"] or "").splitlines()[0][:100],
                                         "author": (x.get("author") or {}).get("login") or x["commit"]["author"]["name"],
                                         "date": x["commit"]["author"]["date"], "url": x["html_url"]} for x in commits]})
            except Exception as exc:  # noqa: BLE001
                out.append({"name": full, "error": str(exc)[:160], "prs": [], "commits": []})
    for k in ("reviews", "failed"):
        seen[k] = seen.get(k, [])[-500:]
    _kv_set("gh_seen", seen)
    _gh.update(repos=out, error="", t=time.time())
    if not first:
        for n in news_[:6]:
            announce(n, "info", push_too=True, source="GitHub")


async def _github_loop() -> None:
    while True:
        try:
            await github_refresh()
        except Exception as exc:  # noqa: BLE001
            _gh.update(error=str(exc)[:200], t=time.time())
        for _ in range(60):
            await asyncio.sleep(5)
            if _gh["t"] == 0.0:
                break


@app.get("/j/github")
async def github(refresh: int = 0):
    if refresh:
        try:
            await github_refresh()
        except Exception as exc:  # noqa: BLE001
            _gh["error"] = str(exc)[:200]
    return JSONResponse({"configured": bool(_secrets_load().get("github_token")), "repos": _gh["repos"], "error": _gh["error"],
                         "updated": _gh["t"]}, headers={"Cache-Control": "no-store"})


# ---------------- Websuche (externes Modell mit eingebauter Suche) ----------------
async def web_search(query: str, fmt: str = "") -> dict | None:
    """fmt: eigene Vorgabe fuer die Form der Antwort (z. B. JSON-Liste fuers Anzeige-Fenster), sonst kurz in Saetzen."""
    s = _secrets_load()
    now = _dt.datetime.now(_tz())
    prompt = (f"Heute ist {now.strftime('%d.%m.%Y %H:%M')}. Suche im Internet und beantworte auf Deutsch, sachlich und knapp "
              f"(höchstens 4 Sätze, kein Markdown, keine Links im Text): {query}") if not fmt else \
             (f"Heute ist {now.strftime('%d.%m.%Y %H:%M')}. Suche im Internet: {query}\n\n{fmt}")
    for prov in _ai_order(s):
        conf = _ai_one(s, prov)
        if not conf:
            continue
        try:
            async with httpx.AsyncClient(timeout=60.0) as c:
                if prov == "gemini":
                    model = conf["model"] or "gemini-flash-latest"
                    r = await c.post(f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
                                     headers={"x-goog-api-key": conf["key"]},
                                     json={"contents": [{"role": "user", "parts": [{"text": prompt}]}], "tools": [{"google_search": {}}]})
                    r.raise_for_status()
                    cand = (r.json().get("candidates") or [{}])[0]
                    text = "".join(p.get("text", "") for p in (cand.get("content") or {}).get("parts", []))
                    src = [{"title": (g.get("web") or {}).get("title", ""), "url": (g.get("web") or {}).get("uri", "")}
                           for g in (cand.get("groundingMetadata") or {}).get("groundingChunks", []) if g.get("web")]
                elif prov == "openrouter":
                    r = await c.post(conf["url"] + "/chat/completions", headers=_ai_headers(conf),
                                     json={"model": conf["model"] or "openrouter/auto", "plugins": [{"id": "web", "max_results": 5}],
                                           "messages": [{"role": "user", "content": prompt}], "max_tokens": 1800 if fmt else 600})
                    r.raise_for_status()
                    msg = r.json()["choices"][0]["message"]
                    text = msg.get("content") or ""
                    src = [{"title": a["url_citation"].get("title", ""), "url": a["url_citation"].get("url", "")}
                           for a in msg.get("annotations") or [] if a.get("type") == "url_citation"]
                elif prov == "anthropic" and conf["model"]:
                    body = {"model": conf["model"], "max_tokens": 1500, "messages": [{"role": "user", "content": prompt}],
                            "tools": [{"type": "web_search_20260318", "name": "web_search", "max_uses": 3}]}
                    hdr = {"x-api-key": conf["key"], "anthropic-version": "2023-06-01", "content-type": "application/json"}
                    r = await c.post("https://api.anthropic.com/v1/messages", headers=hdr, json=body)
                    if r.status_code == 400:  # aeltere Modelle kennen nur die einfache Suche
                        body["tools"][0]["type"] = "web_search_20250305"
                        r = await c.post("https://api.anthropic.com/v1/messages", headers=hdr, json=body)
                    r.raise_for_status()
                    blocks = r.json().get("content", [])
                    text = "".join(b.get("text", "") for b in blocks if b.get("type") == "text")
                    src = []
                    for b in blocks:
                        for ci in b.get("citations") or []:
                            if ci.get("url"):
                                src.append({"title": ci.get("title", ""), "url": ci["url"]})
                        if b.get("type") == "web_search_tool_result" and isinstance(b.get("content"), list):
                            src += [{"title": x.get("title", ""), "url": x.get("url", "")} for x in b["content"] if x.get("url")]
                elif prov == "openai" and conf["model"]:
                    r = await c.post(conf["url"] + "/responses", headers=_ai_headers(conf),
                                     json={"model": conf["model"], "tools": [{"type": "web_search"}], "input": prompt})
                    r.raise_for_status()
                    text, src = "", []
                    for o in r.json().get("output", []):
                        for part in o.get("content") or []:
                            text += part.get("text", "")
                            src += [{"title": a.get("title", ""), "url": a.get("url", "")} for a in part.get("annotations") or [] if a.get("url")]
                else:
                    continue
            text = _strip_think(text)
            if text.strip():
                uniq, seen = [], set()
                for x in src:
                    if x["url"] and x["url"] not in seen:
                        seen.add(x["url"])
                        uniq.append(x)
                res = {"text": text.strip() if fmt else " ".join(text.split()), "sources": uniq[:12 if fmt else 6], "provider": prov}
                _q("INSERT INTO knowledge(ts, source, query, text, sources) VALUES(?, ?, ?, ?, ?)",
                   (time.time(), "websuche:" + prov, query[:500], res["text"][:4000], _json.dumps(res["sources"], ensure_ascii=False)))
                return res
        except Exception as exc:  # noqa: BLE001
            print(f"Websuche {prov}: {exc}", flush=True)
    return None


_SEARCH_EXPLICIT = _re.compile(r"\b(such\w*|google\w*|recherchier\w*|schau)\b.*\b(im internet|online|im netz|im web|nach)\b|^\s*(jarvis[\s,]*)?(google|recherchiere|suche im internet)\b", _re.I)
_SEARCH_AUTO = _re.compile(r"\b(aktuell\w*|heute|gestern|neueste\w*|neuigkeiten|news|derzeit|momentan|gerade|dieses jahr|diese woche|kurs|preis|kostet|"
                           r"gewonnen|ergebnis|spielstand|tabelle|wann (spielt|kommt|startet|erscheint|beginnt)|öffnungszeit\w*|oeffnungszeit\w*|"
                           r"wie steht|wer ist der (neue|aktuelle)|wahl|umfrage|stau|streik)\b", _re.I)


def _is_question(low: str) -> bool:
    return low.rstrip().endswith("?") or bool(_re.match(r"^\s*(jarvis[\s,]*)?(wer|was|wann|wo|wie|welche\w*|wieviel|gibt es|ist|sind|hat|kann)\b", low))


async def _search_intent(text: str, low: str) -> dict | None:
    s = _secrets_load()
    explicit = bool(_SEARCH_EXPLICIT.search(low))
    auto = s.get("search_auto", True) is not False and _is_question(low) and bool(_SEARCH_AUTO.search(low))
    if not (explicit or auto) or not _ai_confs():
        return None
    q = _re.sub(r"^\s*(jarvis[\s,]*)?(bitte\s+)?(such\w*|google\w*|recherchier\w*|schau)\s+(mal\s+)?(im internet|online|im netz|im web)?\s*(nach)?\s*", "", text, flags=_re.I).strip() or text
    res = await web_search(q)
    if not res:
        return {"handled": True, "say": f"Die Suche hat leider nichts ergeben, {USER_TITLE}."} if explicit else None
    disp = res["text"]
    if res["sources"]:
        disp += "\n\nQuellen: " + " · ".join(f"[{(x['title'] or _urlparse(x['url']).netloc)[:60]}]({x['url']})" for x in res["sources"][:5])
    return {"handled": True, "say": res["text"], "display": disp}


@app.post("/j/search")
async def search_ep(request: Request):
    try:
        q = str((await request.json()).get("q", "")).strip()
    except Exception:
        q = ""
    if not q:
        return JSONResponse({"detail": "q noetig"}, status_code=400)
    res = await web_search(q)
    return JSONResponse(res or {"text": "", "sources": [], "error": "Kein Anbieter mit Websuche erreichbar."})


@app.get("/j/knowledge")
async def knowledge(limit: int = 50):
    rows = _q("SELECT * FROM knowledge ORDER BY ts DESC LIMIT ?", (max(1, min(limit, 500)),))
    for r in rows:
        r["sources"] = _json.loads(r["sources"] or "[]")
    return JSONResponse({"items": rows})


# ---------------- Gmail (IMAP/SMTP mit App-Passwort) ----------------
_mail_cache: dict = {"t": 0.0, "list": [], "error": "", "unread": 0}


def _hdr(v) -> str:
    try:
        return str(_make_header(_decode_header(v or "")))
    except Exception:  # noqa: BLE001
        return str(v or "")


def _imap():
    s = _secrets_load()
    user, pw = s.get("gmail_user", ""), (s.get("gmail_password") or "").replace(" ", "")
    if not user or not pw:
        raise RuntimeError("Gmail ist nicht eingerichtet")
    m = _imaplib.IMAP4_SSL("imap.gmail.com", 993, timeout=25)
    m.login(user, pw)
    return m


def _mail_list_sync(limit: int = 20) -> dict:
    m = _imap()
    try:
        m.select("INBOX", readonly=True)
        _, d = m.uid("search", None, "UNSEEN")
        unread = set(d[0].split()) if d and d[0] else set()
        _, d = m.uid("search", None, "ALL")
        uids = (d[0].split() if d and d[0] else [])[-limit:]
        out = []
        if uids:
            _, data = m.uid("fetch", b",".join(uids), "(UID BODY.PEEK[HEADER.FIELDS (FROM SUBJECT DATE)])")
            for part in data:
                if not isinstance(part, tuple):
                    continue
                uid = _re.search(rb"UID (\d+)", part[0]).group(1)
                msg = _email.message_from_bytes(part[1])
                name, addr = _parseaddr(_hdr(msg.get("From")))
                try:
                    ts = _parsedate(msg.get("Date")).timestamp()
                except Exception:  # noqa: BLE001
                    ts = 0
                out.append({"uid": uid.decode(), "from": name or addr, "addr": addr, "subject": _hdr(msg.get("Subject")) or "(ohne Betreff)",
                            "ts": ts, "unread": uid in unread})
        out.sort(key=lambda x: -x["ts"])
        return {"list": out, "unread": len(unread)}
    finally:
        try:
            m.logout()
        except Exception:  # noqa: BLE001
            pass


def _mail_text(msg) -> str:
    plain, html = "", ""
    for part in msg.walk() if msg.is_multipart() else [msg]:
        ct = part.get_content_type()
        if part.get_content_disposition() == "attachment":
            continue
        try:
            payload = part.get_payload(decode=True) or b""
            txt = payload.decode(part.get_content_charset() or "utf-8", "replace")
        except Exception:  # noqa: BLE001
            continue
        if ct == "text/plain" and not plain:
            plain = txt
        elif ct == "text/html" and not html:
            html = _strip_html(_re.sub(r"(?is)<(script|style)[^>]*>.*?</\1>", " ", txt))
    return (plain or html).strip()[:12000]


def _mail_get_sync(uid: str) -> dict:
    m = _imap()
    try:
        m.select("INBOX", readonly=True)
        _, data = m.uid("fetch", uid.encode(), "(BODY.PEEK[])")
        raw = next((p[1] for p in data if isinstance(p, tuple)), None)
        if not raw:
            raise RuntimeError("Mail nicht gefunden")
        msg = _email.message_from_bytes(raw)
        name, addr = _parseaddr(_hdr(msg.get("Reply-To") or msg.get("From")))
        fname, faddr = _parseaddr(_hdr(msg.get("From")))
        return {"uid": uid, "from": fname or faddr, "addr": faddr, "reply_to": addr, "subject": _hdr(msg.get("Subject")),
                "date": msg.get("Date", ""), "message_id": msg.get("Message-ID", ""), "references": msg.get("References", ""),
                "text": _mail_text(msg)}
    finally:
        try:
            m.logout()
        except Exception:  # noqa: BLE001
            pass


def _mail_send_sync(to: str, subject: str, body: str, in_reply_to: str = "", references: str = "") -> None:
    s = _secrets_load()
    user, pw = s.get("gmail_user", ""), (s.get("gmail_password") or "").replace(" ", "")
    if not user or not pw:
        raise RuntimeError("Gmail ist nicht eingerichtet")
    msg = _EmailMessage()
    msg["From"], msg["To"], msg["Subject"] = user, to, subject
    msg["Message-ID"] = _make_msgid(domain=user.split("@")[-1])
    if in_reply_to:
        msg["In-Reply-To"] = in_reply_to
        msg["References"] = (references + " " + in_reply_to).strip()
    msg.set_content(body)
    with _smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=30, context=_ssl.create_default_context()) as smtp:
        smtp.login(user, pw)
        smtp.send_message(msg)


async def mail_list(force: bool = False) -> dict:
    if force or time.time() - _mail_cache["t"] > 90:
        try:
            r = await asyncio.to_thread(_mail_list_sync, 25)
            _mail_cache.update(list=r["list"], unread=r["unread"], error="", t=time.time())
        except Exception as exc:  # noqa: BLE001
            _mail_cache.update(error=str(exc)[:200], t=time.time())
    return _mail_cache


def _gmail_ready() -> bool:
    s = _secrets_load()
    return bool(s.get("gmail_user") and s.get("gmail_password"))


@app.get("/j/mail")
async def mail(refresh: int = 0):
    if not _gmail_ready():
        return JSONResponse({"configured": False})
    c = await mail_list(bool(refresh))
    return JSONResponse({"configured": True, "list": c["list"], "unread": c["unread"], "error": c["error"]}, headers={"Cache-Control": "no-store"})


@app.get("/j/mail/{uid}")
async def mail_get(uid: str, summary: int = 0):
    if not _re.fullmatch(r"\d{1,12}", uid):
        return JSONResponse({"detail": "uid"}, status_code=400)
    try:
        m = await asyncio.to_thread(_mail_get_sync, uid)
    except Exception as exc:  # noqa: BLE001
        return JSONResponse({"detail": str(exc)}, status_code=502)
    if summary:
        res = await ai_chat([{"role": "system", "content": "Fasse diese E-Mail auf Deutsch in 2 bis 3 Sätzen zusammen. Nenne, ob eine Antwort oder Handlung nötig ist. Kein Markdown."},
                             {"role": "user", "content": f"Von: {m['from']}\nBetreff: {m['subject']}\n\n{m['text'][:6000]}"}], max_tokens=200, temperature=0.3)
        m["summary"] = res.get("text", "")
    return JSONResponse(m)


async def _mail_draft(m: dict, instruction: str) -> str:
    res = await ai_chat([
        {"role": "system", "content": "Du schreibst E-Mail-Antworten im Namen des Nutzers (Ich-Form), auf Deutsch, passend zum Ton der Mail "
                                      "(Du oder Sie wie in der Mail). Nur den Text der Antwort mit Anrede und Gruß, ohne Betreffzeile, ohne Markdown. "
                                      "Erfinde keine Fakten, die nicht in der Anweisung stehen."},
        {"role": "user", "content": f"Ursprüngliche Mail von {m['from']}, Betreff „{m['subject']}“:\n{m['text'][:5000]}\n\n"
                                    f"Inhalt meiner Antwort: {instruction}"}], max_tokens=600, temperature=0.4, timeout=60)
    return (res.get("text") or "").strip()


@app.post("/j/mail/draft")
async def mail_draft(request: Request):
    try:
        d = await request.json()
        uid, instr = str(d["uid"]), str(d.get("instruction", ""))
    except Exception:
        return JSONResponse({"detail": "uid noetig"}, status_code=400)
    m = await asyncio.to_thread(_mail_get_sync, uid)
    subj = m["subject"] if m["subject"].lower().startswith(("re:", "aw:")) else "Re: " + m["subject"]
    return JSONResponse({"to": m["reply_to"] or m["addr"], "subject": subj, "body": await _mail_draft(m, instr),
                         "in_reply_to": m["message_id"], "references": m["references"]})


@app.post("/j/mail/send")
async def mail_send(request: Request):
    """Senden nur durch ausdruecklichen Klick auf „Senden“ im HUD (das ist das OK)."""
    try:
        d = await request.json()
        to, subject, body = str(d["to"]).strip(), str(d.get("subject", "")), str(d["body"])
        assert "@" in to and body.strip()
    except Exception:
        return JSONResponse({"detail": "to und body noetig"}, status_code=400)
    try:
        await asyncio.to_thread(_mail_send_sync, to, subject, body, str(d.get("in_reply_to", "")), str(d.get("references", "")))
    except Exception as exc:  # noqa: BLE001
        return JSONResponse({"ok": False, "msg": str(exc)})
    return JSONResponse({"ok": True})


async def mail_overview(limit: int = 10) -> str:
    c = await mail_list()
    if c["error"]:
        return f"Ich erreiche das Postfach gerade nicht: {c['error']}"
    unread = [x for x in c["list"] if x["unread"]][:limit]
    if not unread:
        return f"Keine ungelesenen Nachrichten, {USER_TITLE}."
    lines = "\n".join(f"- {x['from']}: {x['subject']}" for x in unread)
    res = await ai_chat([
        {"role": "system", "content": f"Du bist J.A.R.V.I.S., höflicher Butler, Deutsch, Anrede '{USER_TITLE}'. Fasse die ungelesenen Mails "
                                      "zum Vorlesen zusammen: zuerst die wichtigen (persönliche Absender, Rechnungen, Termine, Fristen), Werbung nur als Zahl. "
                                      "Höchstens 5 Sätze, kein Markdown."},
        {"role": "user", "content": f"{c['unread']} ungelesen. Die neuesten:\n{lines}"}], max_tokens=300, temperature=0.4)
    return " ".join((res.get("text") or "").split()) or f"{c['unread']} ungelesene Nachrichten, zuletzt von {unread[0]['from']}: {unread[0]['subject']}."


async def _mail_intent(text: str, low: str, dev: str) -> dict | None:
    if not _re.search(r"\b(e-?mails?|mails?|posteingang|nachrichten im postfach|postfach)\b", low):
        return None
    if not _gmail_ready():
        return {"handled": True, "say": f"Das Postfach ist noch nicht verbunden, {USER_TITLE}. Einstellungen, Verbindungen, Gmail."}
    m = _re.search(r"\bantworte\w*\s+(?:auf\s+)?(?:die\s+)?(?:e-?mail|mail|nachricht)?\s*(?:von\s+)?(.+?)\s*[:,]\s*(.+)$", text, _re.I) or \
        _re.search(r"\bantworte\w*\s+(.+?)\s*[:,]\s*(.+)$", text, _re.I)
    if m:
        who, instr = m.group(1).strip().lower(), m.group(2).strip()
        lst = (await mail_list())["list"]
        cand = max(lst, key=lambda x: max(_difflib.SequenceMatcher(None, who, x["from"].lower()).ratio(),
                                          1.0 if who and (who in x["from"].lower() or who in x["addr"].lower()) else 0), default=None)
        if not cand:
            return {"handled": True, "say": f"Ich finde keine Mail von {who}, {USER_TITLE}."}
        full = await asyncio.to_thread(_mail_get_sync, cand["uid"])
        body = await _mail_draft(full, instr)
        if not body:
            return {"handled": True, "say": "Den Entwurf konnte ich nicht formulieren."}
        subj = full["subject"] if full["subject"].lower().startswith(("re:", "aw:")) else "Re: " + full["subject"]
        to = full["reply_to"] or full["addr"]
        return _ask(dev, "mail_send", {"to": to, "subject": subj, "body": body, "in_reply_to": full["message_id"], "references": full["references"]},
                    f"Hier ist mein Entwurf an {full['from']}. Soll ich ihn senden, {USER_TITLE}?",
                    f"**Entwurf an {full['from']}** ({to})\n**Betreff:** {subj}\n\n{body}\n\n_Senden? Sagen Sie „ja“ oder „nein“._")
    if _re.search(r"\b(lies|vorlesen|neue|ungelesen\w*|habe ich|hab ich|zusammen|was gibt|check|prüf\w*|pruef\w*|zeig)\b", low):
        return {"handled": True, "say": await mail_overview()}
    return None


# ---------------- Google Kalender (OAuth, lesen und eintragen) ----------------
GOOGLE_AUTH = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN = "https://oauth2.googleapis.com/token"
GOOGLE_SCOPE = "https://www.googleapis.com/auth/calendar.events https://www.googleapis.com/auth/calendar.readonly"
GOOGLE_REDIRECT = "http://127.0.0.1:53682/"
_gtok: dict = {}
_gcal_cache: dict = {"t": 0.0, "events": [], "errors": [], "cals": []}
_oauth_state: dict = {}


@app.post("/j/google/auth-url")
async def google_auth_url():
    s = _secrets_load()
    if not s.get("gcal_client_id") or not s.get("gcal_client_secret"):
        return JSONResponse({"ok": False, "msg": "Zuerst Client-ID und Client-Schlüssel eintragen und speichern."})
    verifier = _secrets.token_urlsafe(48)
    state = _secrets.token_urlsafe(12)
    challenge = base64.urlsafe_b64encode(_hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    _oauth_state.clear()
    _oauth_state.update(state=state, verifier=verifier, t=time.time())
    q = {"client_id": s["gcal_client_id"], "redirect_uri": GOOGLE_REDIRECT, "response_type": "code", "scope": GOOGLE_SCOPE,
         "access_type": "offline", "prompt": "consent", "state": state, "code_challenge": challenge, "code_challenge_method": "S256"}
    return JSONResponse({"ok": True, "url": GOOGLE_AUTH + "?" + _urlencode(q)})


@app.post("/j/google/code")
async def google_code(request: Request):
    try:
        raw = str((await request.json()).get("url", "")).strip()
    except Exception:
        raw = ""
    qs = _parse_qs(_urlparse(raw).query) if "code=" in raw else {"code": [raw]}
    code = (qs.get("code") or [""])[0]
    if qs.get("error"):
        return JSONResponse({"ok": False, "msg": f"Google meldet: {qs['error'][0]}"})
    if not code or not _oauth_state or time.time() - _oauth_state.get("t", 0) > 1800:
        return JSONResponse({"ok": False, "msg": "Kein Code gefunden oder Anmeldung abgelaufen. Bitte neu starten."})
    if qs.get("state") and qs["state"][0] != _oauth_state.get("state"):
        return JSONResponse({"ok": False, "msg": "Die Adresse gehört nicht zu dieser Anmeldung. Bitte neu starten."})
    s = _secrets_load()
    async with httpx.AsyncClient(timeout=20.0) as c:
        r = await c.post(GOOGLE_TOKEN, data={"code": code, "client_id": s.get("gcal_client_id"), "client_secret": s.get("gcal_client_secret"),
                                             "redirect_uri": GOOGLE_REDIRECT, "grant_type": "authorization_code",
                                             "code_verifier": _oauth_state.get("verifier", "")})
    j = r.json() if r.content else {}
    if r.status_code != 200 or not j.get("refresh_token"):
        return JSONResponse({"ok": False, "msg": f"Anmeldung fehlgeschlagen: {j.get('error_description') or j.get('error') or r.status_code}"})
    s["gcal_refresh_token"] = j["refresh_token"]
    _secrets_save(s)
    _gtok.update(token=j.get("access_token", ""), exp=time.time() + int(j.get("expires_in", 3000)) - 60)
    _oauth_state.clear()
    _gcal_cache["t"] = 0.0
    return JSONResponse({"ok": True, "msg": "Google Kalender ist verbunden."})


async def _google_token() -> str:
    if _gtok.get("token") and _gtok.get("exp", 0) > time.time():
        return _gtok["token"]
    s = _secrets_load()
    if not s.get("gcal_refresh_token"):
        raise RuntimeError("Google Kalender ist nicht verbunden")
    async with httpx.AsyncClient(timeout=20.0) as c:
        r = await c.post(GOOGLE_TOKEN, data={"client_id": s.get("gcal_client_id"), "client_secret": s.get("gcal_client_secret"),
                                             "refresh_token": s["gcal_refresh_token"], "grant_type": "refresh_token"})
    j = r.json() if r.content else {}
    if r.status_code != 200:
        raise RuntimeError("Google-Anmeldung abgelaufen, bitte neu verbinden" if j.get("error") == "invalid_grant" else f"Google: {j.get('error', r.status_code)}")
    _gtok.update(token=j["access_token"], exp=time.time() + int(j.get("expires_in", 3000)) - 60)
    return _gtok["token"]


async def _gcal(method: str, path: str, **kw):
    tok = await _google_token()
    async with httpx.AsyncClient(timeout=20.0) as c:
        r = await c.request(method, "https://www.googleapis.com/calendar/v3/" + path, headers={"Authorization": f"Bearer {tok}"}, **kw)
    r.raise_for_status()
    return r.json() if r.content else {}


async def gcal_events(w_start: _dt.datetime, w_end: _dt.datetime) -> tuple[list[dict], list[str]]:
    s = _secrets_load()
    if not s.get("gcal_refresh_token"):
        return [], []
    key = (w_start.date().isoformat(), w_end.date().isoformat())
    if not _gcal_cache["t"]:
        _gcal_cache["by"] = {}
    hit = _gcal_cache.setdefault("by", {}).get(key)
    if hit and time.time() - hit[0] < 300:
        return hit[1], hit[2]
    tz = _tz()
    out, errs = [], []
    try:
        cals = (await _gcal("GET", "users/me/calendarList", params={"minAccessRole": "reader"})).get("items", [])
        want = set(_lines(s.get("gcal_calendars")))
        cals = [c for c in cals if (c["id"] in want or c.get("summary") in want) or (not want and c.get("selected"))]
        _gcal_cache["write"] = {c["id"] for c in cals if c.get("accessRole") in ("owner", "writer")}
        _gcal_cache["cals"] = [{"id": c["id"], "name": c.get("summaryOverride") or c.get("summary", c["id"])} for c in cals]
        for cal in cals[:12]:
            try:
                items = (await _gcal("GET", f"calendars/{_quote(cal['id'], safe='')}/events", params={
                    "timeMin": w_start.isoformat(), "timeMax": w_end.isoformat(), "singleEvents": "true", "orderBy": "startTime",
                    "maxResults": "250"})).get("items", [])
            except Exception as exc:  # noqa: BLE001
                errs.append(f"Google {cal.get('summary', '')}: {exc}")
                continue
            for ev in items:
                if ev.get("status") == "cancelled":
                    continue
                st, en = ev.get("start", {}), ev.get("end", {})
                allday = "date" in st
                if allday:
                    sd = _dt.datetime.combine(_dt.date.fromisoformat(st["date"]), _dt.time(), tzinfo=tz)
                    ed = _dt.datetime.combine(_dt.date.fromisoformat(en.get("date", st["date"])), _dt.time(), tzinfo=tz)
                else:
                    sd = _dt.datetime.fromisoformat(st["dateTime"].replace("Z", "+00:00")).astimezone(tz)
                    ed = _dt.datetime.fromisoformat(en.get("dateTime", st["dateTime"]).replace("Z", "+00:00")).astimezone(tz)
                out.append({"title": ev.get("summary") or "(ohne Titel)", "location": ev.get("location", ""), "allday": allday,
                            "start": sd.isoformat(), "end": ed.isoformat(), "cal": cal.get("summaryOverride") or cal.get("summary", "Google"),
                            "src": "google", "cal_id": cal["id"], "id": ev.get("id", ""), "uid": ev.get("iCalUID", ""),
                            "write": cal.get("accessRole") in ("owner", "writer")})
    except Exception as exc:  # noqa: BLE001
        errs.append(f"Google Kalender: {exc}")
    _gcal_cache.update(t=time.time(), events=out, errors=errs, key=key)
    _gcal_cache["by"][key] = (time.time(), out, errs)
    return out, errs


async def gcal_insert(d: dict) -> dict | None:
    s = _secrets_load()
    cal = s.get("gcal_target") or "primary"
    body = {"summary": d["title"]}
    if d.get("location"):
        body["location"] = d["location"]
    if d.get("allday"):
        body["start"] = {"date": d["start"][:10]}
        body["end"] = {"date": (_dt.date.fromisoformat(d["start"][:10]) + _dt.timedelta(days=1)).isoformat()}
    else:
        body["start"] = {"dateTime": d["start"], "timeZone": TIMEZONE}
        body["end"] = {"dateTime": d["end"], "timeZone": TIMEZONE}
    return await _gcal("POST", f"calendars/{_quote(cal, safe='')}/events", json=body)


@app.get("/j/google/status")
async def google_status():
    s = _secrets_load()
    if not s.get("gcal_refresh_token"):
        return JSONResponse({"connected": False})
    try:
        await _google_token()
        cals = (await _gcal("GET", "users/me/calendarList", params={"minAccessRole": "reader"})).get("items", [])
        return JSONResponse({"connected": True, "calendars": [{"id": c["id"], "name": c.get("summaryOverride") or c.get("summary"),
                                                               "selected": bool(c.get("selected")), "write": c.get("accessRole") in ("owner", "writer")} for c in cals]})
    except Exception as exc:  # noqa: BLE001
        return JSONResponse({"connected": False, "error": str(exc)})


_WDN = ["Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag"]


def _say_dt(sd: _dt.datetime, now: _dt.datetime, allday: bool) -> str:
    d = (sd.date() - now.date()).days
    day = "heute" if d == 0 else "morgen" if d == 1 else "übermorgen" if d == 2 else f"{_WDN[sd.weekday()]}, {sd.day}.{sd.month}."
    return day + ("" if allday else f" um {sd.strftime('%H:%M')} Uhr")


async def _calendar_intent(text: str, low: str, dev: str) -> dict | None:
    now = _dt.datetime.now(_tz())
    add = _re.search(r"\btrag\w*\b.+\bein\s*[.!]*$|\b(trag\w*|eintragen|notier\w*|leg\w*|erstell\w*|plane?)\b.*\b(termin|kalender)\b|\bneuer termin\b|\bin (den|meinen) kalender\b|\btermin\b.*\b(eintragen|anlegen|erstellen)\b", low)
    if add:
        target = await cal_target_for(text)
        if not target:
            return {"handled": True, "say": f"Zum Eintragen brauche ich einen beschreibbaren Kalender, {USER_TITLE}: Google Kalender verbinden "
                                            "oder in Home Assistant einen Kalender anlegen. Sagen Sie: Leg dir einen eigenen Kalender an."}
        prompt = (f"Jetzt ist {now.strftime('%A, %Y-%m-%d %H:%M')} (Zeitzone {TIMEZONE}). Wandle den Satz in einen Kalendertermin um. "
                  'Antworte NUR mit JSON: {"title": "kurzer Titel", "start": "YYYY-MM-DDTHH:MM" oder "YYYY-MM-DD" bei ganztags, '
                  '"minutes": Dauer in Minuten (Standard 60), "allday": true|false, "location": "" }. Ein genannter Kalendername gehört nicht in den Titel.')
        res = await ai_chat([{"role": "system", "content": prompt}, {"role": "user", "content": text}], max_tokens=150, temperature=0, json_mode=True, timeout=25)
        p = None
        mm = _re.search(r"\{[\s\S]*\}", res.get("text", ""))
        try:
            p = _json.loads(mm.group(0)) if mm else None
        except ValueError:
            p = None
        title, sd, allday, mins, loc = "", None, False, 60, ""
        if p and p.get("start"):
            try:
                allday = bool(p.get("allday")) or len(str(p["start"])) == 10
                sd = _dt.datetime.fromisoformat(str(p["start"])[:16] if not allday else str(p["start"])[:10] + "T00:00").replace(tzinfo=now.tzinfo)
                title, mins, loc = str(p.get("title") or "")[:120], int(p.get("minutes") or 60), str(p.get("location") or "")[:120]
            except (ValueError, TypeError):
                sd = None
        if not sd:
            w = _parse_when(low, now)
            if w:
                sd = w
                title = _strip_when(_re.sub(r"\b(trag\w*|bitte|einen?|termin|in (den|dem|meinen) (?:[\wäöüß-]+ )?kalender\w*|ein|eintragen|neuer|anlegen|erstellen|jarvis)\b", " ", text, flags=_re.I))[:120]
        if not sd:
            return {"handled": True, "say": f"Wann soll der Termin stattfinden, {USER_TITLE}? Zum Beispiel: Trag Zahnarzt am Dienstag um zehn ein."}
        title = title or "Termin"
        ed = sd + _dt.timedelta(minutes=max(5, min(mins, 24 * 60)))
        data = {"title": title, "start": sd.isoformat(), "end": ed.isoformat(), "allday": allday, "location": loc, "target": target["id"]}
        return _ask(dev, "gcal_add", data, f"Soll ich „{title}“ {_say_dt(sd, now, allday)} in den Kalender „{target['name']}“ eintragen, {USER_TITLE}?")
    q = _re.search(r"\b(welche termine|was steht\b.*\ban|was habe ich\b.*\b(heute|morgen|vor|termine)|meine termine|termine (heute|morgen|diese woche)|wann ist mein nächster termin|nächster termin)\b", low)
    if not q:
        return None
    days = 7 if "woche" in low else 2
    evs, _ = await calendar_events(days)
    target = now.date() + _dt.timedelta(days=1) if "morgen" in low and "übermorgen" not in low else now.date() if "heute" in low or "steht an" in low else None
    if "nächste" in low or "naechste" in low:
        up = [e for e in evs if _dt.datetime.fromisoformat(e["start"]) >= now]
        if not up:
            return {"handled": True, "say": f"In den nächsten Tagen steht nichts im Kalender, {USER_TITLE}."}
        e = up[0]
        return {"handled": True, "say": f"Ihr nächster Termin: {e['title']}, {_say_dt(_dt.datetime.fromisoformat(e['start']), now, e['allday'])}."}
    sel = [e for e in evs if target is None or _dt.datetime.fromisoformat(e["start"]).date() == target]
    if not sel:
        return {"handled": True, "say": f"{'Heute' if target == now.date() else 'Morgen' if target else 'Diese Woche'} stehen keine Termine an, {USER_TITLE}."}
    parts = [f"{'ganztags' if e['allday'] else _dt.datetime.fromisoformat(e['start']).strftime('%H:%M')} {e['title']}" + ("" if target else f" ({_WDN[_dt.datetime.fromisoformat(e['start']).weekday()]})") for e in sel[:8]]
    return {"handled": True, "say": f"{len(sel)} Termine: " + "; ".join(parts) + "."}


# ---------------- Morgen-Briefing ----------------
async def _wx_brief() -> str:
    loc = _kv_get("location")
    if not loc:
        return ""
    try:
        async with httpx.AsyncClient(timeout=15.0) as c:
            r = await c.get("https://api.open-meteo.com/v1/forecast", params={
                "latitude": loc["lat"], "longitude": loc["lon"], "current": "temperature_2m,weather_code",
                "daily": "temperature_2m_max,temperature_2m_min,precipitation_probability_max,weather_code", "timezone": "auto", "forecast_days": 1})
        j = r.json()
        d = j["daily"]
        return (f"jetzt {round(j['current']['temperature_2m'])} Grad, heute {round(d['temperature_2m_min'][0])} bis "
                f"{round(d['temperature_2m_max'][0])} Grad, Regenrisiko {d['precipitation_probability_max'][0]} Prozent, Wettercode {d['weather_code'][0]}")
    except Exception:  # noqa: BLE001
        return ""


async def briefing_data(weather: str = "") -> dict:
    now = _dt.datetime.now(_tz())
    out: dict = {"datum": f"{_WDN[now.weekday()]}, {now.strftime('%d.%m.%Y %H:%M')}"}
    out["wetter"] = weather or await _wx_brief()
    for w in _wx["alerts"][:3]:
        out.setdefault("unwetter", []).append(w.get("headline") or w.get("event", ""))
    evs, _ = await calendar_events(1)
    out["termine_heute"] = [("ganztags " if e["allday"] else _dt.datetime.fromisoformat(e["start"]).strftime("%H:%M ")) + e["title"]
                            for e in evs if _dt.datetime.fromisoformat(e["start"]).date() == now.date()]
    end_today = now.replace(hour=23, minute=59).timestamp()
    out["aufgaben"] = [r["text"] + (" (überfällig)" if r["due"] and r["due"] < time.time() else "")
                       for r in _q("SELECT * FROM notes WHERE kind='task' AND done=0 AND (due IS NULL OR due<=?) ORDER BY due LIMIT 8", (end_today,))]
    out["erinnerungen"] = [r["text"] or r["kind"] for r in _q("SELECT * FROM items WHERE state='active' AND due<=?", (end_today,))]
    if _gmail_ready():
        c = await mail_list()
        if not c["error"]:
            out["mails"] = {"ungelesen": c["unread"], "neueste": [f"{x['from']}: {x['subject']}" for x in c["list"] if x["unread"]][:8]}
    try:
        items = await news_items()
        s = _secrets_load()
        if s.get("news_only_topics") and _news_topics(s):
            items = [i for i in items if i.get("topics")] or items
        out["nachrichten"] = [f"[{', '.join(i.get('topics') or ['Allgemein'])}] {i['title']}" for i in items[:12]]
    except Exception:  # noqa: BLE001
        pass
    if _sites_state:
        out["websites"] = {"gestört": [_urlparse(u).hostname for u, st in _sites_state.items() if not st.get("ok", True)],
                           "geprüft": len(_sites_state)}
    if _gh["repos"]:
        out["github"] = {"offene_prs": sum(len(r["prs"]) for r in _gh["repos"]),
                         "rote_prüfungen": [r["name"] for r in _gh["repos"] if r.get("checks") == "failure"] +
                                           [f"{r['name']}#{p['number']}" for r in _gh["repos"] for p in r["prs"] if p["checks"] == "failure"]}
    act = _q("SELECT level, text FROM alarms WHERE active=1")
    if act:
        out["alarme"] = [f"{a['level']}: {a['text']}" for a in act]
    return out


@app.post("/j/briefing")
async def briefing(request: Request):
    try:
        d = await request.json()
    except Exception:
        d = {}
    w = d.get("weather") or {}
    wtxt = f"{w.get('temp')}, {w.get('desc')} in {w.get('place')}" if isinstance(w, dict) and w.get("temp") else ""
    data = await briefing_data(wtxt)
    sysmsg = (f"Du bist J.A.R.V.I.S., ein höflicher, trocken-humorvoller britischer KI-Butler. Deutsch, siezen, Anrede '{USER_TITLE}'. "
              "Sprich das Morgen-Briefing, das vorgelesen wird: 120 bis 200 Wörter, fließender Text ohne Listen und ohne Markdown. "
              "Reihenfolge: kurze Begrüßung, Wetter (und Unwetter), Termine, Aufgaben und Erinnerungen, wichtige Mails (Werbung nur als Zahl), "
              "Nachrichten nach Themen in je einem Satz, zuletzt Websites, App-Systeme und GitHub nur wenn etwas auffällig ist, Alarme zuerst falls vorhanden. "
              "Lass Bereiche ohne Daten weg. Eigene Formulierungen, keine Filmzitate.")
    res = await ai_chat([{"role": "system", "content": sysmsg}, {"role": "user", "content": _json.dumps(data, ensure_ascii=False)}],
                        max_tokens=700, temperature=0.7, timeout=60)
    text = " ".join((res.get("text") or "").split())
    if not text:
        h = _dt.datetime.now(_tz()).hour
        parts = [f"{'Guten Morgen' if 4 <= h < 11 else 'Guten Tag' if h < 17 else 'Guten Abend'}, {USER_TITLE}. Heute ist {data['datum'][:-6]}."]
        if data.get("wetter"):
            parts.append(f"Wetter: {data['wetter']}.")
        parts.append(f"Termine: {'; '.join(data['termine_heute'])}." if data["termine_heute"] else "Keine Termine heute.")
        if data["aufgaben"]:
            parts.append(f"Aufgaben: {'; '.join(data['aufgaben'][:5])}.")
        if data.get("mails"):
            parts.append(f"{data['mails']['ungelesen']} ungelesene Mails.")
        if data.get("nachrichten"):
            parts.append("Schlagzeilen: " + "; ".join(n.split("] ", 1)[-1] for n in data["nachrichten"][:3]) + ".")
        text = " ".join(parts)
    _kv_set("briefing_day", _dt.datetime.now(_tz()).date().isoformat())
    return JSONResponse({"text": text, "source": res.get("source", "vorlage") if res.get("text") else "vorlage"})


@app.get("/j/briefing/due")
async def briefing_due():
    s = _secrets_load()
    now = _dt.datetime.now(_tz())
    mode = s.get("briefing_auto") or "morgens"
    due = mode == "morgens" and 4 <= now.hour < 12 and _kv_get("briefing_day", "") != now.date().isoformat()
    return JSONResponse({"due": due, "mode": mode})


# ---------------- Sprachbefehle der Phase 2 (vor dem Sprachmodell) ----------------
async def phase2_intent(text: str, dev: str) -> dict | None:
    low = text.lower().strip()
    p = _pending.get(dev)
    if p and time.time() - p["ts"] < 180:
        if _YES.search(low):
            _pending.pop(dev, None)
            try:
                r = await _run_pending(p)
                return {"handled": True, **(r if isinstance(r, dict) else {"say": r})}
            except Exception as exc:  # noqa: BLE001
                return {"handled": True, "say": f"Das hat nicht geklappt: {exc}"}
        if _NO.search(low):
            _pending.pop(dev, None)
            return {"handled": True, "say": f"Verstanden, {USER_TITLE}. Ich lasse es."}
    if _re.search(r"\b(briefing|lagebericht|morgenbericht|was steht heute an|was liegt heute an|wie sieht mein tag aus)\b", low):
        return {"handled": True, "briefing": True, "say": ""}
    if _re.search(r"\b(nachrichten|schlagzeilen|news|was gibt es neues|was gibt's neues|was ist los in der welt)\b", low) and not _re.search(r"\b(mail|e-mail|whatsapp|postfach)\b", low):
        if not _SEARCH_EXPLICIT.search(low) and not _re.search(r"\büber\b|\bzu\b", low):
            return {"handled": True, "say": await news_summary()}
    for fn in (_mail_intent, _calendar_intent, _ha_intent):
        r = await fn(text, low, dev)
        if r:
            return r
    r = await _notes_intent(text, low)
    if r:
        return r
    return await _search_intent(text, low)


@app.on_event("startup")
async def _start_phase2() -> None:
    if PREFS_UPSTREAM:
        return
    _notes_init()
    asyncio.create_task(_sites_loop())
    asyncio.create_task(_github_loop())


# =====================================================================
# Phase 3: Gedaechtnis (Suche nach Bedeutung, Pruefen, Fragen mit Quellen),
# Lernen aus Gespraechen, Verlaufsfragen, Tagebuch, Dateien und Fotos,
# Ordner-Abgleich (PC), HA-Aufgabenliste, Mail-Waechter, Vorschlaege,
# HA-Automationen, GitHub-Aktionen, Server-Verlauf
# =====================================================================
import html as _html
import mimetypes as _mimetypes
import shutil as _shutil
import zipfile as _zipfile
from urllib.parse import quote as _urlquote

PLAIN_FIELDS |= {"mem_learn", "mem_auto_accept", "mem_embed", "mem_embed_model", "vision_model", "diary",
                 "ha_todo", "ha_suggest", "mail_watch", "mon_cpu", "mon_ram", "mon_disk", "mem_context"}
FILES_DIR = DATA_DIR / "files"
MAX_FILE_MB = max(1, int(os.environ.get("JARVIS_MAX_FILE_MB", "100") or 100))
MAX_FILE = MAX_FILE_MB * 1024 * 1024
# Was gerade mit einer Datei passiert (z. B. "Seite 4 von 31 wird erkannt"), fuer die Fortschrittsanzeige im HUD
import contextvars as _contextvars
_file_steps: dict[int, str] = {}
_cur_file = _contextvars.ContextVar("jarvis_cur_file", default=0)


def _file_step(text: str) -> None:
    fid = _cur_file.get()
    if fid:
        _file_steps[fid] = text
EMB_DIM = 768


def _flag(s: dict, k: str, default: bool = True) -> bool:
    v = s.get(k)
    if v is None or v == "":
        return default
    if isinstance(v, str):
        return v.strip().lower() not in ("0", "aus", "off", "false", "nein")
    return bool(v)


def _p3_init() -> None:
    _notes_init()
    with _db_lock, _db() as con:
        con.executescript("""
        CREATE TABLE IF NOT EXISTS facts (id INTEGER PRIMARY KEY, ts REAL, kind TEXT, text TEXT, source TEXT, ref TEXT,
            status TEXT DEFAULT 'ok', emb BLOB, emb_model TEXT, updated REAL);
        CREATE INDEX IF NOT EXISTS facts_ts ON facts(ts);
        CREATE INDEX IF NOT EXISTS facts_ref ON facts(ref);
        CREATE TABLE IF NOT EXISTS suggestions (id INTEGER PRIMARY KEY, ts REAL, kind TEXT, title TEXT, text TEXT, data TEXT,
            status TEXT DEFAULT 'neu', key TEXT UNIQUE, result TEXT);
        CREATE TABLE IF NOT EXISTS stats_hist (ts INTEGER PRIMARY KEY, cpu REAL, ram REAL, disk REAL, load REAL);
        CREATE TABLE IF NOT EXISTS files (id INTEGER PRIMARY KEY, ts REAL, name TEXT, mime TEXT, size INTEGER, sha TEXT UNIQUE,
            path TEXT, status TEXT, how TEXT, summary TEXT, chars INTEGER DEFAULT 0, origin TEXT);
        CREATE TABLE IF NOT EXISTS mail_rules (id INTEGER PRIMARY KEY, addr TEXT, action TEXT, label TEXT, n INTEGER DEFAULT 0,
            active INTEGER DEFAULT 0, UNIQUE(addr, action, label));
        """)
        top = con.execute("SELECT emb_model, COUNT(*) AS n FROM facts WHERE emb_model IS NOT NULL GROUP BY emb_model ORDER BY n DESC LIMIT 1").fetchone()
        if top and not _emb["model"]:
            _emb["model"] = top[0]
        cols = {r[1] for r in con.execute("PRAGMA table_info(notes)").fetchall()}
        if "ha_uid" not in cols:
            con.execute("ALTER TABLE notes ADD COLUMN ha_uid TEXT")
        cols = {r[1] for r in con.execute("PRAGMA table_info(files)").fetchall()}
        if "learned" not in cols:  # 1 = Inhalt steht im Gedaechtnis (bisher immer)
            con.execute("ALTER TABLE files ADD COLUMN learned INTEGER DEFAULT 1")
        if "url" not in cols:  # Quelle bei Links (Webseite, Datei-Link, Video)
            con.execute("ALTER TABLE files ADD COLUMN url TEXT")


def _local_ts(day: str, end: bool = False) -> float | None:
    """'2026-12-05' -> Zeitstempel (Tagesbeginn bzw. Tagesende) in der eingestellten Zeitzone."""
    try:
        d = _dt.date.fromisoformat(str(day)[:10])
    except ValueError:
        return None
    if end:
        d += _dt.timedelta(days=1)
    return _dt.datetime(d.year, d.month, d.day, tzinfo=_tz()).timestamp()


def _ai_json(text: str) -> dict | None:
    m = _re.search(r"\{[\s\S]*\}", text or "")
    if not m:
        return None
    try:
        d = _json.loads(m.group(0))
        return d if isinstance(d, dict) else None
    except ValueError:
        return None


# ---------------- Einbettungen (Suche nach Bedeutung) ----------------
_emb: dict = {"model": "", "error": "", "cool": {}}
_emb_wake = asyncio.Event()


def _emb_chain(s: dict) -> list[str]:
    pref = (s.get("mem_embed") or "auto").lower()
    if pref == "aus":
        return []
    out = []
    if pref in ("auto", "gemini") and s.get("ai_gemini_key"):
        out.append("gemini")
    if pref in ("auto", "openai") and s.get("ai_openai_key"):
        out.append("openai")
    if pref in ("auto", "lokal"):
        out.append("lokal")
    return out


async def _embed_with(prov: str, texts: list[str], s: dict, query: bool) -> tuple[list, str]:
    async with httpx.AsyncClient(timeout=60.0) as c:
        if prov == "gemini":
            task = "RETRIEVAL_QUERY" if query else "RETRIEVAL_DOCUMENT"
            body = {"requests": [{"model": "models/gemini-embedding-001", "content": {"parts": [{"text": t[:6000]}]},
                                  "outputDimensionality": EMB_DIM, "taskType": task} for t in texts]}
            r = await c.post("https://generativelanguage.googleapis.com/v1beta/models/gemini-embedding-001:batchEmbedContents",
                             json=body, headers={"x-goog-api-key": s["ai_gemini_key"]})
            r.raise_for_status()
            return [e["values"] for e in r.json()["embeddings"]], "gemini-embedding-001"
        if prov == "openai":
            r = await c.post("https://api.openai.com/v1/embeddings", headers={"Authorization": f"Bearer {s['ai_openai_key']}"},
                             json={"model": "text-embedding-3-small", "input": [t[:6000] for t in texts], "dimensions": EMB_DIM})
            r.raise_for_status()
            return [d["embedding"] for d in sorted(r.json()["data"], key=lambda d: d["index"])], "text-embedding-3-small"
        model = s.get("mem_embed_model") or "nomic-embed-text"
        r = await c.post(OLLAMA + "/api/embed", json={"model": model, "input": [t[:4000] for t in texts]}, timeout=180.0)
        r.raise_for_status()
        return r.json()["embeddings"], "ollama:" + model


async def embed(texts: list[str], query: bool = False):
    """Vektoren (normiert, float32) und Modellname. Anbieter der Reihe nach, bei Fehler 10 Minuten Pause je Anbieter."""
    s = _secrets_load()
    chain = _emb_chain(s)
    for prov in chain:
        if time.time() < _emb["cool"].get(prov, 0):
            continue
        try:
            vecs, model = await _embed_with(prov, texts, s, query)
            m = np.asarray(vecs, dtype=np.float32)
            if m.ndim != 2 or m.shape[0] != len(texts):
                raise ValueError("unerwartete Antwort")
            m /= np.maximum(np.linalg.norm(m, axis=1, keepdims=True), 1e-9)
            _emb["error"] = ""
            return m, model, prov == chain[0]
        except Exception as exc:  # noqa: BLE001
            _emb["cool"][prov] = time.time() + 600
            _emb["error"] = f"{prov}: {str(exc)[:160]}"
    return None, "", False


_qvec_cache: dict[tuple, np.ndarray] = {}


async def _embed_query(q: str, model: str):
    """Frage mit genau dem Modell einbetten, mit dem Eintraege gespeichert sind (Vektoren nur desselben Modells sind vergleichbar)."""
    key = (model, q)
    if key in _qvec_cache:
        return _qvec_cache[key]
    s = _secrets_load()
    prov = "gemini" if model.startswith("gemini") else "openai" if model.startswith("text-embedding") else "lokal" if model.startswith("ollama:") else ""
    if not prov or time.time() < _emb["cool"].get(prov, 0):
        return None
    if prov == "gemini" and not s.get("ai_gemini_key") or prov == "openai" and not s.get("ai_openai_key"):
        return None
    if prov == "lokal":
        s = {**s, "mem_embed_model": model.removeprefix("ollama:")}
    try:
        vecs, got = await _embed_with(prov, [q], s, True)
        v = np.asarray(vecs[0], dtype=np.float32)
        v /= max(float(np.linalg.norm(v)), 1e-9)
    except Exception as exc:  # noqa: BLE001
        _emb["cool"][prov] = time.time() + 600
        _emb["error"] = f"{prov}: {str(exc)[:160]}"
        return None
    if len(_qvec_cache) > 200:
        _qvec_cache.clear()
    _qvec_cache[key] = v
    return v


async def _emb_loop() -> None:
    """Neue oder geaenderte Eintraege einbetten; beim Wechsel zum bevorzugten Anbieter alles neu einbetten."""
    while True:
        try:
            rows = _q("SELECT id, text FROM facts WHERE emb IS NULL LIMIT 50")
            redo = False
            if not rows and _emb["model"]:
                rows = _q("SELECT id, text FROM facts WHERE emb_model IS NOT ? LIMIT 50", (_emb["model"],))
                redo = True
            if rows:
                m, model, primary = await embed([r["text"] for r in rows])
                # Neu einbetten nur mit dem bevorzugten Anbieter. Vorher: Gemini gesperrt (429) -> dieselben 50 Eintraege
                # immer wieder lokal eingebettet, ohne Pause, und der Rest nie.
                if m is not None and (primary or not redo):
                    if primary:
                        _emb["model"] = model
                    for r, v in zip(rows, m):
                        _q("UPDATE facts SET emb=?, emb_model=? WHERE id=?", (v.tobytes(), model, r["id"]))
                    continue
        except Exception as exc:  # noqa: BLE001
            print(f"Einbettung: {exc}", flush=True)
        _emb_wake.clear()
        try:
            await asyncio.wait_for(_emb_wake.wait(), 120)
        except asyncio.TimeoutError:
            pass


# ---------------- Gedaechtnis: Eintraege ----------------
FACT_KINDS = {"fakt": "Fakt", "vorliebe": "Vorliebe", "person": "Person", "projekt": "Projekt", "plan": "Plan",
              "notiz": "Notiz", "websuche": "Websuche", "mail": "Mail", "tagebuch": "Tagebuch", "datei": "Datei", "foto": "Foto"}
_DE_STOP = {"der", "die", "das", "den", "dem", "des", "ein", "eine", "einen", "einem", "und", "oder", "aber", "ist", "sind", "war",
            "was", "wer", "wie", "wo", "wann", "warum", "weißt", "weisst", "du", "über", "ueber", "von", "zu", "mit", "mir", "mich",
            "ich", "mein", "meine", "meinen", "hast", "habe", "hat", "für", "fuer", "auf", "aus", "bei", "noch", "schon", "alles",
            "jarvis", "bitte", "kannst", "sag", "sage", "nicht", "auch", "dass", "sich", "sie", "ihr", "wir", "uns", "dir", "dich"}


def _terms(q: str) -> list[str]:
    return [w for w in _re.findall(r"[\wäöüß]{3,}", q.lower()) if w not in _DE_STOP][:12]


def _kw(text: str, terms: list[str]) -> float:
    if not terms:
        return 0.0
    low = text.lower()
    return sum(1 for t in terms if t in low) / len(terms)


def fact_add(text: str, kind: str = "fakt", source: str = "", ref: str = "", status: str = "ok", ts: float | None = None,
             unique_ref: bool = False) -> int | None:
    text = _re.sub(r"\s+", " ", str(text or "")).strip()[:4000]
    if not text:
        return None
    kind = kind if kind in FACT_KINDS else "fakt"
    if unique_ref and ref:
        old = _q("SELECT id, text FROM facts WHERE ref=?", (ref,), one=True)
        if old:
            if old["text"] != text:
                _q("UPDATE facts SET text=?, emb=NULL, updated=? WHERE id=?", (text, time.time(), old["id"]))
                _emb_wake.set()
            return old["id"]
    dup = _q("SELECT id FROM facts WHERE lower(text)=lower(?)", (text,), one=True)
    if dup:
        return dup["id"]
    fid = _q("INSERT INTO facts(ts, kind, text, source, ref, status, updated) VALUES(?, ?, ?, ?, ?, ?, ?)",
             (ts or time.time(), kind, text, source[:200], ref[:200], status, time.time()))
    _emb_wake.set()
    _graph_cache["t"] = 0.0
    if status == "neu":
        emit("mem", {"id": fid, "status": status})
    return fid


def _fact_view(r: dict, score: float | None = None) -> dict:
    out = {k: r.get(k) for k in ("id", "ts", "kind", "text", "source", "ref", "status")}
    out["embedded"] = bool(r.get("emb"))
    if score is not None:
        out["score"] = round(float(score), 3)
    return out


async def mem_search(q: str, k: int = 8, kinds: list[str] | None = None, since: float | None = None, until: float | None = None,
                     statuses: tuple = ("ok", "neu")) -> list[dict]:
    where, args = [f"status IN ({','.join('?' * len(statuses))})"], list(statuses)
    if kinds:
        where.append(f"kind IN ({','.join('?' * len(kinds))})")
        args += kinds
    if since:
        where.append("ts>=?")
        args.append(since)
    if until:
        where.append("ts<?")
        args.append(until)
    rows = _q(f"SELECT * FROM facts WHERE {' AND '.join(where)} ORDER BY ts DESC LIMIT 20000", tuple(args))
    if not rows:
        return []
    terms = _terms(q)
    score = np.array([0.6 * _kw(r["text"], terms) for r in rows], dtype=np.float32)
    if q.strip():
        # Vorher: Frage nur mit dem gerade erreichbaren Anbieter eingebettet -> Eintraege eines anderen Modells
        # (z. B. Gemini gesperrt, lokal statt Gemini) waren fuer die Suche unsichtbar. Jetzt je Modell einbetten.
        groups: dict[str, list[int]] = {}
        for i, r in enumerate(rows):
            if r["emb"] and r["emb_model"]:
                groups.setdefault(r["emb_model"], []).append(i)
        for model, idx in sorted(groups.items(), key=lambda kv: -len(kv[1]))[:3]:
            vec = await _embed_query(q, model)
            if vec is None:
                continue
            idx = [i for i in idx if len(rows[i]["emb"]) == vec.shape[0] * 4]
            if not idx:
                continue
            mat = np.frombuffer(b"".join(rows[i]["emb"] for i in idx), dtype=np.float32).reshape(len(idx), -1)
            cos = mat @ vec
            for j, i in enumerate(idx):
                score[i] = 0.75 * float(cos[j]) + 0.25 * _kw(rows[i]["text"], terms)
    order = np.argsort(-score)[:k]
    return [_fact_view(rows[i], score[i]) for i in order if score[i] > 0]


async def _is_dup(text: str) -> bool:
    hits = await mem_search(text, k=3, statuses=("ok", "neu", "abgelehnt"))
    for h in hits:
        if h["score"] >= 0.82 or _difflib.SequenceMatcher(None, text.lower(), h["text"].lower()).ratio() > 0.85:
            return True
    return False


_SRC_LIMIT = 8


async def mem_answer(q: str, probe: str = "", hits: list | None = None) -> dict:
    if hits is None:
        hits = await mem_search(probe or q, k=_SRC_LIMIT)
    if not hits:
        return {"text": f"Darüber habe ich noch nichts gespeichert, {USER_TITLE}.", "sources": []}
    lines = "\n".join(f"[{i + 1}] ({FACT_KINDS.get(h['kind'], h['kind'])}, {_dt.datetime.fromtimestamp(h['ts'], _tz()).strftime('%d.%m.%Y')}) {h['text'][:700]}"
                      for i, h in enumerate(hits))
    sysmsg = (f"Du bist Jarvis, ein höflicher Butler. Beantworte die Frage nur mit den nummerierten Einträgen aus deinem Gedächtnis. "
              f"Sprich den Nutzer mit „{USER_TITLE}“ an, antworte kurz auf Deutsch, ohne Aufzählungszeichen. Hänge die Nummern der genutzten "
              "Einträge in eckigen Klammern an, z. B. [1][3]. Passt kein Eintrag, sag ehrlich, dass du dazu nichts gespeichert hast.")
    r = await ai_chat([{"role": "system", "content": sysmsg}, {"role": "user", "content": f"Einträge:\n{lines}\n\nFrage: {q}"}],
                      max_tokens=350, temperature=0.3)
    txt = r.get("text") or ""
    used = sorted({int(n) for n in _re.findall(r"\[(\d{1,2})\]", txt) if 0 < int(n) <= len(hits)})
    if not txt:
        txt = "Das habe ich gespeichert: " + "; ".join(h["text"][:160] for h in hits[:3])
        used = [1, 2, 3][:len(hits)]
    clean = _re.sub(r"\s*\[\d{1,2}\]", "", txt).strip()
    return {"text": clean, "sources": [hits[n - 1] for n in used]}


@app.get("/j/mem")
async def mem_list(q: str = "", kind: str = "", status: str = "ok", since: str = "", until: str = "", limit: int = 100, offset: int = 0):
    statuses = ("ok", "neu", "abgelehnt") if status == "alle" else tuple(x for x in status.split(",") if x in ("ok", "neu", "abgelehnt")) or ("ok",)
    kinds = [x for x in kind.split(",") if x in FACT_KINDS] or None
    t0, t1 = (_local_ts(since) if since else None), (_local_ts(until, end=True) if until else None)
    limit = max(1, min(500, limit))
    if q.strip():
        facts = await mem_search(q, k=limit, kinds=kinds, since=t0, until=t1, statuses=statuses)
    else:
        where, args = [f"status IN ({','.join('?' * len(statuses))})"], list(statuses)
        if kinds:
            where.append(f"kind IN ({','.join('?' * len(kinds))})")
            args += kinds
        if t0:
            where.append("ts>=?")
            args.append(t0)
        if t1:
            where.append("ts<?")
            args.append(t1)
        facts = [_fact_view(r) for r in _q(f"SELECT * FROM facts WHERE {' AND '.join(where)} ORDER BY ts DESC LIMIT ? OFFSET ?",
                                            (*args, limit, max(0, offset)))]
    counts = {r["status"]: r["n"] for r in _q("SELECT status, COUNT(*) AS n FROM facts GROUP BY status")}
    kinds_n = {r["kind"]: r["n"] for r in _q("SELECT kind, COUNT(*) AS n FROM facts WHERE status!='abgelehnt' GROUP BY kind")}
    pending = (_q("SELECT COUNT(*) AS n FROM facts WHERE emb IS NULL", one=True) or {}).get("n", 0)
    return JSONResponse({"facts": facts, "counts": counts, "kinds": kinds_n, "names": FACT_KINDS,
                         "embed": {"model": _emb["model"], "pending": pending, "error": _emb["error"],
                                   "chain": _emb_chain(_secrets_load())}}, headers={"Cache-Control": "no-store"})


@app.post("/j/mem")
async def mem_add(request: Request):
    try:
        d = await request.json()
    except Exception:
        return JSONResponse({"detail": "Kein gueltiges JSON"}, status_code=400)
    fid = fact_add(str(d.get("text", "")), str(d.get("kind") or "fakt"), source="Von Hand")
    return JSONResponse({"ok": bool(fid), "id": fid})


@app.put("/j/mem/{fid}")
async def mem_edit(fid: int, request: Request):
    try:
        d = await request.json()
    except Exception:
        return JSONResponse({"detail": "Kein gueltiges JSON"}, status_code=400)
    r = _q("SELECT * FROM facts WHERE id=?", (fid,), one=True)
    if not r:
        return JSONResponse({"detail": "Nicht gefunden"}, status_code=404)
    text = _re.sub(r"\s+", " ", str(d.get("text", r["text"]))).strip()[:4000] or r["text"]
    kind = d.get("kind") if d.get("kind") in FACT_KINDS else r["kind"]
    status = d.get("status") if d.get("status") in ("ok", "neu", "abgelehnt") else r["status"]
    _q("UPDATE facts SET text=?, kind=?, status=?, updated=?" + (", emb=NULL" if text != r["text"] else "") + " WHERE id=?",
       (text, kind, status, time.time(), fid))
    _emb_wake.set()
    _graph_cache["t"] = 0.0
    return JSONResponse({"ok": True})


@app.delete("/j/mem/{fid}")
async def mem_del(fid: int):
    _q("DELETE FROM facts WHERE id=?", (fid,))
    _graph_cache["t"] = 0.0
    return JSONResponse({"ok": True})


@app.post("/j/mem/bulk")
async def mem_bulk(request: Request):
    try:
        d = await request.json()
        ids = [int(x) for x in d.get("ids", [])][:500]
        action = str(d.get("action", ""))
    except Exception:
        return JSONResponse({"detail": "Kein gueltiges JSON"}, status_code=400)
    if d.get("all_new"):
        ids = [r["id"] for r in _q("SELECT id FROM facts WHERE status='neu'")]
    if not ids:
        return JSONResponse({"ok": True, "n": 0})
    ph = ",".join("?" * len(ids))
    if action in ("ok", "abgelehnt", "neu"):
        _q(f"UPDATE facts SET status=?, updated=? WHERE id IN ({ph})", (action, time.time(), *ids))
    elif action == "delete":
        _q(f"DELETE FROM facts WHERE id IN ({ph})", tuple(ids))
    else:
        return JSONResponse({"detail": "Unbekannte Aktion"}, status_code=400)
    _graph_cache["t"] = 0.0
    return JSONResponse({"ok": True, "n": len(ids)})


@app.post("/j/mem/merge")
async def mem_merge(request: Request):
    try:
        ids = [int(x) for x in (await request.json()).get("ids", [])][:20]
    except Exception:
        return JSONResponse({"detail": "Kein gueltiges JSON"}, status_code=400)
    rows = [_q("SELECT * FROM facts WHERE id=?", (i,), one=True) for i in ids]
    rows = [r for r in rows if r]
    if len(rows) < 2:
        return JSONResponse({"ok": False, "msg": "Mindestens zwei Einträge wählen."})
    joined = "\n".join(f"- {r['text']}" for r in rows)
    r = await ai_chat([{"role": "system", "content": "Fasse die Einträge zu einem einzigen, vollständigen Eintrag zusammen. "
                                                     "Keine Information weglassen, nichts erfinden. Antworte nur mit dem neuen Text."},
                       {"role": "user", "content": joined}], max_tokens=500, temperature=0.2)
    text = (r.get("text") or "").strip() or "; ".join(x["text"] for x in rows)
    keep = rows[0]
    _q("UPDATE facts SET text=?, status='ok', emb=NULL, updated=? WHERE id=?", (text[:4000], time.time(), keep["id"]))
    _q(f"DELETE FROM facts WHERE id IN ({','.join('?' * (len(rows) - 1))})", tuple(x["id"] for x in rows[1:]))
    _emb_wake.set()
    _graph_cache["t"] = 0.0
    return JSONResponse({"ok": True, "id": keep["id"], "text": text})


@app.post("/j/mem/ask")
async def mem_ask(request: Request):
    try:
        q = str((await request.json()).get("q", ""))[:500]
    except Exception:
        return JSONResponse({"detail": "Kein gueltiges JSON"}, status_code=400)
    return JSONResponse(await mem_answer(q))


@app.post("/j/mem/context")
async def mem_context(request: Request):
    """Passende Eintraege fuer ein normales Gespraech mit dem Sprachmodell (kurzer Zusatz im System-Prompt)."""
    try:
        q = str((await request.json()).get("text", ""))[:1000]
    except Exception:
        return JSONResponse({"context": ""})
    ctx, hits = await mem_context_hits(q)
    return JSONResponse({"context": ctx, "facts": hits})


# Begruessung/Smalltalk braucht kein Gedaechtnis: sonst landen zufaellige Eintraege im Prompt
_SMALLTALK_RE = _re.compile(r"^\W*(hey|hi|hallo|moin|servus|na|yo|guten (morgen|tag|abend)|gute nacht|danke|ok(ay)?|super|cool|"
                            r"wie geht'?s|wie gehts|wie geht es dir|alles (gut|klar)|tsch(ü|ue)ss|bis (dann|später))\b", _re.I)


async def mem_context_hits(q: str) -> tuple[str, list]:
    """Nur wirklich passende Gedaechtnis-Eintraege (vorher kamen bei 'hey wie gehts' zufaellige Fakten dazu)."""
    q = (q or "").strip()
    words = _re.findall(r"\w+", q)
    if not _flag(_secrets_load(), "mem_context", True) or len(q) < 4 or len(words) < 3:
        return "", []
    if _SMALLTALK_RE.match(q) and len(words) <= 6:
        return "", []
    # Vorher: nur Treffer ab 0.6 und hoechstens 3. Ohne passende Einbettung (Gemini 429) kam die Punktzahl kaum ueber 0.6,
    # also fast nie Gedaechtnis im Gespraech. Jetzt: die besten Treffer relativ zum besten, die KI entscheidet, was passt.
    hits = await mem_search(q, k=10)
    if not hits:
        return "", []
    top = hits[0]["score"]
    hits = [h for h in hits if h["score"] >= MEM_CTX_MIN and h["score"] >= top - 0.25][:MEM_CTX_K]
    if not hits:
        return "", []
    ctx = ("Aus deinem Gedächtnis (gespeicherte Einträge mit Datum; nutze sie, wenn sie zur Frage passen, sonst ignoriere sie. "
           "Ist ein Eintrag veraltet oder widersprüchlich, gilt der neuere):\n" +
           "\n".join(f"- ({_dt.datetime.fromtimestamp(h['ts'], _tz()).strftime('%d.%m.%Y')}, {h.get('source') or FACT_KINDS.get(h['kind'], '')}) {h['text'][:500]}"
                      for h in hits))
    return ctx, hits


MEM_CTX_MIN = float(os.environ.get("JARVIS_MEM_CTX_MIN", "0.3"))
MEM_CTX_K = 6
_PROFILE_KINDS = ("vorliebe", "person", "projekt", "plan", "fakt")


def mem_profile(limit: int = 30) -> str:
    """Was Jarvis dauerhaft ueber den Nutzer weiss (aus Gespraechen und von Hand), immer im Gespraech dabei.
    Ohne das kannte Jarvis den Nutzer nur, wenn eine Frage zufaellig zu einem Eintrag passte."""
    rows = _q("SELECT text, kind, ts FROM facts WHERE status IN ('ok','neu') AND kind IN (?,?,?,?,?) "
              "AND (ref IS NULL OR (ref NOT LIKE 'file:%' AND ref NOT LIKE 'cal:%' AND ref NOT LIKE 'ha:%')) "
              "ORDER BY CASE status WHEN 'ok' THEN 0 ELSE 1 END, ts DESC LIMIT ?", (*_PROFILE_KINDS, limit))
    if not rows:
        return ""
    return ("Was du dauerhaft über den Nutzer weißt (dein Gedächtnis, nutze es von selbst, wo es passt, ohne es aufzuzählen):\n" +
            "\n".join(f"- {r['text'][:300]}" for r in rows))


# Wissens-Netz: Eintraege aus dem eigenen Gedaechtnis dazunehmen
_build_graph_p1 = _build_graph


GRAPH_MAX_FACTS = int(os.environ.get("JARVIS_GRAPH_FACTS", "700"))
_FILE_PART_RE = _re.compile(r"^file:(\d+)#(\d+|s)$")


def _build_graph() -> dict:
    """Vorher: nur die 400 neuesten Eintraege -> ab 400 wuchs das Netz nicht mehr (jeder Dokument-Abschnitt war ein
    eigener Eintrag). Jetzt: ein Knoten je Dokument statt je Abschnitt, mehr Platz fuer echte Fakten, echte Gesamtzahl."""
    g = _build_graph_p1()
    try:
        total = int((_q("SELECT COUNT(*) AS n FROM facts WHERE status!='abgelehnt'", one=True) or {}).get("n") or 0)
        rows = _q("SELECT id, ts, kind, text, source, ref FROM facts WHERE status!='abgelehnt' ORDER BY ts DESC LIMIT 20000")
    except Exception:  # noqa: BLE001
        return g
    if not rows:
        return g
    nodes, edges = g["nodes"], g["edges"]
    index = {n["id"]: i for i, n in enumerate(nodes)}
    names = {n["label"].lower(): i for i, n in enumerate(nodes) if n["type"] in ("person", "thema", "ding") and len(n["label"]) >= 3}

    def add(nid, label, kind, info=""):
        if nid in index:
            return index[nid]
        nodes.append({"id": nid, "label": _short(label, 60), "type": kind, "info": _short(info, 400), "imp": 1.0})
        index[nid] = len(nodes) - 1
        return index[nid]

    # Dokument-Abschnitte zu einem Knoten je Datei zusammenfassen
    files: dict[str, dict] = {}
    facts = []
    for r in rows:
        m = _FILE_PART_RE.match(r["ref"] or "")
        if m:
            fe = files.setdefault(m.group(1), {"name": r["source"] or "Datei", "kind": r["kind"], "ts": r["ts"], "info": "", "parts": 0})
            fe["parts"] += 1
            if m.group(2) == "s":
                fe["info"] = r["text"]
        else:
            facts.append(r)
    words: dict[str, set] = {}
    shown = 0
    for fid, fe in sorted(files.items(), key=lambda kv: -kv[1]["ts"])[:150]:
        fi = add("file:" + fid, fe["name"], "ding", fe["info"] or f"Dokument · {fe['parts']} Abschnitte im Gedächtnis")
        edges.append([fi, add("q:dokumente", "Dokumente", "quelle"), 1.0])
        shown += 1
    for r in facts[:GRAPH_MAX_FACTS]:
        typ = {"person": "person", "datei": "ding", "foto": "ding", "projekt": "thema"}.get(r["kind"], "erinnerung")
        fi = add("f:" + str(r["id"]), r["text"], typ, f"{FACT_KINDS.get(r['kind'], r['kind'])} · {r['text']}")
        shown += 1
        fm = _re.match(r"^file:(\d+)#f", r["ref"] or "")
        if fm and "file:" + fm.group(1) in index:
            edges.append([fi, index["file:" + fm.group(1)], 1.5])
        elif r["source"]:
            edges.append([fi, add("q:" + r["source"].lower(), r["source"], "quelle"), 1.0])
        low = r["text"].lower()
        for name, ni in list(names.items())[:3000]:
            if name in low:
                edges.append([fi, ni, 1.0])
        for w in _re.findall(r"\b[A-ZÄÖÜ][\wäöüß-]{3,}\b", r["text"]):
            if w.lower() not in _STOP and w.lower() not in _DE_STOP:
                words.setdefault(w, set()).add(fi)
    for w, fs in sorted(words.items(), key=lambda kv: -len(kv[1]))[:60]:
        if len(fs) < 2:
            break
        ti = add("t:" + w.lower(), w, "thema")
        for fi in fs:
            edges.append([fi, ti, 1.0])
    for a, b, w in edges:
        if a < len(nodes) and b < len(nodes):
            nodes[a]["imp"] = round(nodes[a]["imp"] + w * 0.1, 1)
    g["sources"] = {**g.get("sources", {}), "jarvis": total}
    g["facts"] = total
    g["shown"] = shown
    g["total"] = g.get("total", 0) + total
    return g


# ---------------- Lernen: Gespraeche, Notizen, Websuche ----------------
_LEARN_SYS = ("Du pflegst das Langzeitgedächtnis eines persönlichen Assistenten. Lies das Gespräch und gib nur dauerhafte, "
              "nützliche Fakten über den Nutzer zurück: Vorlieben, Gewohnheiten, Personen in seinem Umfeld, Projekte, Pläne, "
              "Termine in der Zukunft, wichtige Entscheidungen. Nichts Flüchtiges (Uhrzeit, Wetter, Timer, Smalltalk), "
              "nichts, was nur Jarvis gesagt hat, ohne dass der Nutzer es bestätigt. Jeder Fakt ist ein kurzer, eigenständiger "
              "Satz auf Deutsch in der dritten Person („Der Nutzer …“). Antworte nur als JSON: "
              '{"facts":[{"text":"…","kind":"fakt|vorliebe|person|projekt|plan"}]}. Ohne Dauerhaftes: {"facts":[]}')


async def learn_once() -> dict:
    s = _secrets_load()
    mode = (s.get("mem_learn") or "extern").lower()
    status = "ok" if _flag(s, "mem_auto_accept", False) else "neu"
    out = {"notes": 0, "search": 0, "facts": 0}
    # Notizen (ohne Aufgaben) und Websuche-Ergebnisse direkt uebernehmen
    for n in _q("SELECT id, ts, text FROM notes WHERE kind='note'"):
        if fact_add("Notiz: " + n["text"], "notiz", "Notizen", f"note:{n['id']}", "ok", n["ts"], unique_ref=True):
            out["notes"] += 1
    live = {f"note:{n['id']}" for n in _q("SELECT id FROM notes WHERE kind='note'")}
    for f in _q("SELECT id, ref FROM facts WHERE ref LIKE 'note:%'"):
        if f["ref"] not in live:
            _q("DELETE FROM facts WHERE id=?", (f["id"],))
    last_k = int(_kv_get("learn_knowledge", 0) or 0)
    for k in _q("SELECT id, ts, query, text FROM knowledge WHERE id>? ORDER BY id LIMIT 100", (last_k,)):
        fact_add(f"Websuche „{k['query']}“: {k['text'][:1500]}", "websuche", "Websuche", f"knowledge:{k['id']}", "ok", k["ts"], unique_ref=True)
        last_k = k["id"]
        out["search"] += 1
    _kv_set("learn_knowledge", last_k)
    # Schon gelernte Dokumente: einzelne Fakten nachtragen (je Durchlauf hoechstens 2)
    if mode != "aus":
        out["docs"] = 0
        done = _docfacts_done()
        for f in _q("SELECT * FROM files WHERE learned=1 ORDER BY ts DESC LIMIT 500"):
            if f["id"] in done:
                continue
            n = await _file_facts(f)
            if n is None:
                break  # keine KI erreichbar: naechstes Mal
            out["docs"] += 1
            out["facts"] += n
            if out["docs"] >= 2:
                break
    # Frueher unlesbare Dateien (z. B. gescannte PDFs von vor der Scan-Erkennung) erneut versuchen: je Lauf 1, je Datei hoechstens 3x
    tries = {str(k): v for k, v in (_kv_get("unread_retry", {}) or {}).items()}
    for f in _q("SELECT * FROM files WHERE status IN ('kein Text', 'Fehler') ORDER BY ts DESC LIMIT 50"):
        n, last = (tries.get(str(f["id"])) or [0, 0])[:2]
        if n >= 3 or time.time() - last < 6 * 3600:
            continue
        tries[str(f["id"])] = [n + 1, time.time()]
        _kv_set("unread_retry", tries)
        if await _file_text(f):
            out["reread"] = out.get("reread", 0) + 1
        break
    # Gespraeche: in Paketen, sobald eine Unterhaltung 5 Minuten ruht
    last_m = int(_kv_get("learn_msg", 0) or 0)
    msgs = _q("SELECT id, ts, role, content FROM messages WHERE id>? ORDER BY id LIMIT 60", (last_m,))
    if not msgs:
        return out
    if mode == "aus":
        _kv_set("learn_msg", msgs[-1]["id"])
        return out
    if len(msgs) < 60 and time.time() - msgs[-1]["ts"] < 300:
        return out
    if sum(1 for m in msgs if m["role"] == "user") == 0:
        _kv_set("learn_msg", msgs[-1]["id"])
        return out
    convo = "\n".join(f"{'Nutzer' if m['role'] == 'user' else 'Jarvis'}: {m['content'][:600]}" for m in msgs)
    r = await ai_chat([{"role": "system", "content": _LEARN_SYS}, {"role": "user", "content": convo[-12000:]}],
                      max_tokens=600, temperature=0.1, external=(mode != "lokal"), json_mode=True, timeout=90)
    if r.get("error") and not r.get("text"):
        _kv_set("learn_fail", int(_kv_get("learn_fail", 0) or 0) + 1)
        if int(_kv_get("learn_fail", 0)) < 3:
            return out
    _kv_set("learn_fail", 0)
    d = _ai_json(r.get("text", "")) or {}
    for f in (d.get("facts") or [])[:12]:
        if not isinstance(f, dict):
            continue
        txt = str(f.get("text", "")).strip()
        if len(txt) < 8 or await _is_dup(txt):
            continue
        if fact_add(txt, str(f.get("kind", "fakt")), "Gespräch", f"msg:{msgs[0]['id']}-{msgs[-1]['id']}", status, msgs[-1]["ts"]):
            out["facts"] += 1
    _kv_set("learn_msg", msgs[-1]["id"])
    if out["facts"] and status == "neu":
        emit("mem", {"review": out["facts"]})
    return out


async def _learn_loop() -> None:
    await asyncio.sleep(45)
    while True:
        try:
            await learn_once()
        except Exception as exc:  # noqa: BLE001
            print(f"Lernen: {exc}", flush=True)
        await asyncio.sleep(300)


@app.post("/j/mem/learn")
async def mem_learn_now():
    _kv_set("learn_fail", 0)
    return JSONResponse(await learn_once())


# ---------------- Verlauf: Zeitraeume, Fragen, Tagebuch, Loeschen, Export ----------------
_MONTHS = {"januar": 1, "februar": 2, "märz": 3, "maerz": 3, "april": 4, "mai": 5, "juni": 6, "juli": 7, "august": 8,
           "september": 9, "oktober": 10, "november": 11, "dezember": 12}


def _parse_range(low: str, now: _dt.datetime):
    """Zeitraum aus einer Frage: (Beginn, Ende, Bezeichnung) oder None."""
    day0 = now.replace(hour=0, minute=0, second=0, microsecond=0)
    D = _dt.timedelta

    def day(d):
        return d, d + D(days=1)
    if _re.search(r"\bvorgestern\b", low):
        a, b = day(day0 - D(days=2))
        return a, b, "vorgestern"
    if _re.search(r"\bgestern\b", low):
        a, b = day(day0 - D(days=1))
        return a, b, "gestern"
    if _re.search(r"\bheute\b", low):
        return day0, now, "heute"
    m = _re.search(r"\bin den (letzten|vergangenen) " + _NUMW + r" (tag|tagen|wochen?)\b", low)
    if m:
        n = int(_num(m.group(2)))
        days = n * (7 if m.group(3).startswith("woche") else 1)
        return now - D(days=days), now, f"in den letzten {n} {'Wochen' if days > n else 'Tagen'}"
    m = _re.search(r"\bvor " + _NUMW + r" (tag|tagen|woche|wochen|monat|monaten)\b", low)
    if m:
        n = int(_num(m.group(1)))
        if m.group(2).startswith("tag"):
            a, b = day(day0 - D(days=n))
        elif m.group(2).startswith("woche"):
            a = day0 - D(days=day0.weekday() + 7 * n)
            b = a + D(days=7)
        else:
            y, mo = now.year, now.month - n
            while mo < 1:
                mo, y = mo + 12, y - 1
            a = day0.replace(year=y, month=mo, day=1)
            b = _add_months(a, 1)
        return a, b, f"vor {n} {m.group(2)}"
    if _re.search(r"\b(letzte|letzten|vergangene|vergangenen|vorige|vorigen)\s+woche\b", low):
        a = day0 - D(days=day0.weekday() + 7)
        return a, a + D(days=7), "letzte Woche"
    if _re.search(r"\b(diese|dieser)\s+woche\b", low):
        return day0 - D(days=day0.weekday()), now, "diese Woche"
    if _re.search(r"\b(letzten|vergangenen|vorigen)\s+monat\b", low):
        a = _add_months(day0.replace(day=1), -1)
        return a, day0.replace(day=1), "letzten Monat"
    if _re.search(r"\b(diesen|diesem)\s+monat\b", low):
        return day0.replace(day=1), now, "diesen Monat"
    m = _re.search(r"\b(?:am|letzten|vergangenen)\s+(" + "|".join(_WD) + r")\b", low)
    if m:
        back = (day0.weekday() - _WD[m.group(1)]) % 7 or 7
        a, b = day(day0 - D(days=back))
        return a, b, m.group(1).capitalize()
    m = _re.search(r"\b(?:am\s+)?(\d{1,2})\.\s*(\d{1,2})\.(\d{2,4})?", low) or None
    if m:
        y = int(m.group(3)) if m.group(3) else now.year
        y = y + 2000 if y < 100 else y
        try:
            a = day0.replace(year=y, month=int(m.group(2)), day=int(m.group(1)))
        except ValueError:
            return None
        if a > now and not m.group(3):
            a = a.replace(year=a.year - 1)
        return a, a + D(days=1), a.strftime("%d.%m.%Y")
    m = _re.search(r"\b(?:im\s+)(" + "|".join(_MONTHS) + r")\b", low)
    if m:
        mo = _MONTHS[m.group(1)]
        y = now.year if mo <= now.month else now.year - 1
        a = day0.replace(year=y, month=mo, day=1)
        return a, _add_months(a, 1), m.group(1).capitalize()
    return None


_HIST_Q = _re.compile(r"\b(worüber|wovon|was)\b.*\b(gesprochen|geredet|unterhalten|besprochen|gefragt|gesagt|erzählt|erzaehlt|"
                      r"gemacht|getan|erledigt|gelernt|notiert|gesucht)\b|\b(tagebuch|rückblick|rueckblick|tagesrückblick)\b", _re.I)


async def history_answer(question: str, a: _dt.datetime, b: _dt.datetime, label: str) -> str:
    t0, t1 = a.timestamp(), b.timestamp()
    msgs = _q("SELECT ts, role, content FROM messages WHERE ts>=? AND ts<? ORDER BY ts", (t0, t1))
    diary = _q("SELECT ts, text FROM facts WHERE kind='tagebuch' AND ts>=? AND ts<? ORDER BY ts", (t0, t1))
    notes = _q("SELECT ts, kind, text, done FROM notes WHERE ts>=? AND ts<? ORDER BY ts", (t0, t1))
    if not msgs and not diary and not notes:
        return f"Für {label} finde ich nichts im Verlauf, {USER_TITLE}."
    parts = []
    if diary:
        parts.append("Tagebuch:\n" + "\n".join(f"{_dt.datetime.fromtimestamp(d['ts'], _tz()).strftime('%d.%m.')}: {d['text']}" for d in diary))
    if notes:
        parts.append("Notizen und Aufgaben:\n" + "\n".join(f"- {n['text']}{' (erledigt)' if n['done'] else ''}" for n in notes[:60]))
    if msgs:
        step = max(1, len(msgs) // 160)
        lines = [f"{_dt.datetime.fromtimestamp(m['ts'], _tz()).strftime('%d.%m. %H:%M')} {'Nutzer' if m['role'] == 'user' else 'Jarvis'}: {m['content'][:300]}"
                 for m in msgs[::step]]
        parts.append("Gespräche:\n" + "\n".join(lines))
    ctx = "\n\n".join(parts)[-14000:]
    r = await ai_chat([{"role": "system", "content": f"Du bist Jarvis, ein höflicher Butler. Beantworte die Frage zum Zeitraum „{label}“ "
                                                     f"nur anhand des Verlaufs. Kurz, gesprochenes Deutsch, Anrede „{USER_TITLE}“, keine Listen."},
                       {"role": "user", "content": f"{ctx}\n\nFrage: {question}"}], max_tokens=350, temperature=0.4)
    return r.get("text") or f"Für {label} habe ich {len(msgs)} Nachrichten, kann sie aber gerade nicht zusammenfassen."


async def diary_make(day: _dt.date) -> str | None:
    a = _dt.datetime(day.year, day.month, day.day, tzinfo=_tz())
    t0, t1 = a.timestamp(), (a + _dt.timedelta(days=1)).timestamp()
    msgs = _q("SELECT ts, role, content FROM messages WHERE ts>=? AND ts<? ORDER BY ts", (t0, t1))
    notes = _q("SELECT text, kind, done FROM notes WHERE (ts>=? AND ts<?) OR (updated>=? AND updated<? AND done=1)", (t0, t1, t0, t1))
    alarms = _q("SELECT level, text FROM alarms WHERE ts>=? AND ts<?", (t0, t1))
    facts = _q("SELECT kind, text FROM facts WHERE ts>=? AND ts<? AND kind IN ('mail','datei','foto','websuche') AND status!='abgelehnt'", (t0, t1))
    if not msgs and not notes and not alarms and not facts:
        return None
    ctx = []
    if msgs:
        step = max(1, len(msgs) // 120)
        ctx.append("Gespräche:\n" + "\n".join(f"{'Nutzer' if m['role'] == 'user' else 'Jarvis'}: {m['content'][:250]}" for m in msgs[::step]))
    if notes:
        ctx.append("Notizen/Aufgaben:\n" + "\n".join(f"- {n['text']}{' (erledigt)' if n['done'] else ''}" for n in notes[:40]))
    if alarms:
        ctx.append("Alarme:\n" + "\n".join(f"- {x['level']}: {x['text']}" for x in alarms[:20]))
    if facts:
        ctx.append("Neu im Gedächtnis:\n" + "\n".join(f"- {f['text'][:200]}" for f in facts[:30]))
    r = await ai_chat([{"role": "system", "content": "Schreibe einen kurzen Tagebucheintrag (3 bis 6 Sätze, sachlich, dritte Person, Deutsch) "
                                                     "über den Tag des Nutzers: Was war Thema, was wurde erledigt, was ist offen. Nur der Text."},
                       {"role": "user", "content": f"Tag: {day.strftime('%d.%m.%Y')}\n\n" + "\n\n".join(ctx)[-12000:]}],
                      max_tokens=400, temperature=0.4, timeout=90)
    text = (r.get("text") or "").strip()
    if not text:
        return None
    fact_add(f"Tagebuch {day.strftime('%d.%m.%Y')}: {text}", "tagebuch", "Tagebuch", f"diary:{day.isoformat()}", "ok",
             t1 - 60, unique_ref=True)
    return text


async def _diary_loop() -> None:
    await asyncio.sleep(30)
    while True:
        try:
            s = _secrets_load()
            now = _dt.datetime.now(_tz())
            target = now.date() if (now.hour, now.minute) >= (23, 50) else now.date() - _dt.timedelta(days=1)
            last = _kv_get("diary_last")
            if last is None:
                _kv_set("diary_last", (now.date() - _dt.timedelta(days=1)).isoformat())
            elif last < target.isoformat() and _flag(s, "diary", True):
                await diary_make(target)
                _kv_set("diary_last", target.isoformat())
        except Exception as exc:  # noqa: BLE001
            print(f"Tagebuch: {exc}", flush=True)
        await asyncio.sleep(120)


@app.post("/j/diary")
async def diary_now(request: Request):
    try:
        d = await request.json()
        day = _dt.date.fromisoformat(str(d.get("day"))[:10]) if d.get("day") else _dt.datetime.now(_tz()).date()
    except Exception:
        day = _dt.datetime.now(_tz()).date()
    text = await diary_make(day)
    return JSONResponse({"ok": bool(text), "text": text or "Für diesen Tag gibt es nichts zu berichten."})


def _hist_where(since: str, until: str, device: str) -> tuple[str, list]:
    where, args = ["1=1"], []
    if since:
        where.append("ts>=?")
        args.append(_local_ts(since) or 0)
    if until:
        where.append("ts<?")
        args.append(_local_ts(until, end=True) or 9e12)
    if device:
        where.append("device=?")
        args.append(device)
    return " AND ".join(where), args


@app.delete("/j/history")
async def history_delete(since: str = "", until: str = "", device: str = "", all: int = 0):
    if not (since or until or device or all):
        return JSONResponse({"detail": "Zeitraum oder all=1 angeben"}, status_code=400)
    where, args = _hist_where(since, until, device)
    n = (_q(f"SELECT COUNT(*) AS n FROM messages WHERE {where}", tuple(args), one=True) or {}).get("n", 0)
    _q(f"DELETE FROM messages WHERE {where}", tuple(args))
    event(f"Verlauf gelöscht: {n} Nachrichten")
    return JSONResponse({"ok": True, "deleted": n})


@app.get("/j/history/export")
async def history_export(fmt: str = "md", since: str = "", until: str = "", device: str = ""):
    where, args = _hist_where(since, until, device)
    rows = _q(f"SELECT id, ts, device, role, content FROM messages WHERE {where} ORDER BY ts", tuple(args))
    stamp = _dt.datetime.now(_tz()).strftime("%Y-%m-%d")
    if fmt == "json":
        body = _json.dumps([{**r, "device_name": _dev_name(r["device"]),
                             "time": _dt.datetime.fromtimestamp(r["ts"], _tz()).isoformat(timespec="seconds")} for r in rows],
                           ensure_ascii=False, indent=1)
        return Response(body, media_type="application/json",
                        headers={"Content-Disposition": f'attachment; filename="jarvis-verlauf-{stamp}.json"'})
    out, day = [f"# Jarvis – Gesprächsverlauf (Stand {stamp})", ""], ""
    for r in rows:
        t = _dt.datetime.fromtimestamp(r["ts"], _tz())
        if t.strftime("%Y-%m-%d") != day:
            day = t.strftime("%Y-%m-%d")
            out += ["", f"## {t.strftime('%d.%m.%Y')}", ""]
        who = "Du" if r["role"] == "user" else "Jarvis"
        out.append(f"**{t.strftime('%H:%M')} {who}** ({_dev_name(r['device'])}): {r['content']}")
        out.append("")
    return Response("\n".join(out), media_type="text/markdown; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="jarvis-verlauf-{stamp}.md"'})


# ---------------- Dateien und Fotos ----------------
TEXT_EXT = {".txt", ".md", ".markdown", ".csv", ".json", ".log", ".xml", ".html", ".htm", ".xhtml", ".ini", ".yaml", ".yml", ".tsv",
            ".toml", ".cfg", ".conf", ".env", ".properties", ".rst", ".tex", ".srt", ".vtt", ".vcf", ".ics", ".sql", ".svg",
            ".py", ".js", ".ts", ".jsx", ".tsx", ".css", ".scss", ".java", ".kt", ".c", ".h", ".cpp", ".hpp", ".cs", ".go", ".rs",
            ".php", ".rb", ".swift", ".sh", ".bash", ".ps1", ".psm1", ".bat", ".cmd", ".lua", ".r", ".m", ".vb", ".kvp", ".gradle"}
IMG_EXT = {".png", ".jpg", ".jpeg", ".jfif", ".webp", ".gif", ".bmp", ".tif", ".tiff", ".heic", ".heif", ".avif", ".ico"}
OFFICE_EXT = {".docx", ".docm", ".dotx", ".odt", ".ott", ".xlsx", ".xlsm", ".xltx", ".ods", ".pptx", ".pptm", ".ppsx", ".odp",
              ".epub", ".rtf", ".eml", ".msg", ".doc", ".xls", ".ppt", ".pages", ".numbers", ".key"}
MEDIA_EXT = {".mp3", ".wav", ".m4a", ".ogg", ".oga", ".opus", ".flac", ".aac", ".webm", ".mp4", ".mov", ".m4v", ".mkv", ".avi", ".3gp"}
DOC_EXT = TEXT_EXT | IMG_EXT | OFFICE_EXT | MEDIA_EXT | {".pdf"}
_WEB_IMG = {"image/jpeg", "image/png", "image/webp", "image/gif"}
BLOCK_EXT = {".exe", ".dll", ".msi", ".sys", ".com", ".scr", ".lnk", ".iso", ".img", ".dmg", ".apk"}
_VISION_PROMPT = ("Beschreibe dieses Bild auf Deutsch für ein persönliches Gedächtnis: Was ist zu sehen (Personen, Orte, "
                  "Gegenstände, Situation)? Höchstens 150 Wörter. Ist Text zu sehen (Brief, Rechnung, Schild, Bildschirm), "
                  "gib ihn danach unter „Text:“ vollständig und wörtlich wieder, auch wenn er lang ist.")
# Gescannte Dokumente (PDF ohne Textebene, Foto eines Briefs): nur den Text abschreiben
_SCAN_PROMPT = ("Das ist eine gescannte Dokumentseite. Schreib den gesamten Text wörtlich und vollständig ab, in der Reihenfolge "
                "der Seite. Behalte Überschriften, Aufzählungen und Tabellen bei (Tabellen als Zeilen mit „ | “ zwischen den Spalten, "
                "Preislisten als „Posten | Betrag“). Nichts zusammenfassen, nichts weglassen, nichts erfinden. Unleserliches als [unleserlich]. "
                "Nur der Text, ohne Einleitung.")


def _xml_text(xml: str, para: str) -> str:
    xml = _re.sub(para, "\n", xml)
    xml = _re.sub(r"<w:tab/>|<text:tab/>", "\t", xml)
    return _html.unescape(_re.sub(r"<[^>]+>", "", xml))


def _pdf_text_local(path: Path) -> str:
    try:
        import pypdf  # optional
        return "\n".join((p.extract_text() or "") for p in pypdf.PdfReader(str(path)).pages[:300])
    except Exception:  # noqa: BLE001
        pass
    if _shutil.which("pdftotext"):
        try:
            return _subprocess.run(["pdftotext", "-layout", str(path), "-"], capture_output=True, timeout=120).stdout.decode("utf-8", "replace")
        except Exception:  # noqa: BLE001
            pass
    return ""


def _ocr(path: Path) -> str:
    if not _shutil.which("tesseract"):
        return ""
    try:
        r = _subprocess.run(["tesseract", str(path), "stdout", "-l", "deu+eng"], capture_output=True, timeout=120)
        if r.returncode != 0:
            r = _subprocess.run(["tesseract", str(path), "stdout"], capture_output=True, timeout=120)
        return r.stdout.decode("utf-8", "replace").strip()
    except Exception:  # noqa: BLE001
        return ""


async def _gemini_file_text(raw: bytes, mime: str, prompt: str) -> str:
    sec = _secrets_load()
    key = sec.get("ai_gemini_key")
    if not key or len(raw) > 18 * 1024 * 1024:
        return ""
    model = sec.get("ai_gemini_model") or "gemini-flash-latest"
    body = {"contents": [{"parts": [{"inline_data": {"mime_type": mime, "data": base64.b64encode(raw).decode()}}, {"text": prompt}]}]}
    try:
        async with httpx.AsyncClient(timeout=180.0) as c:
            r = await c.post(f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent", json=body,
                             headers={"x-goog-api-key": key})
        r.raise_for_status()
        return "".join(p.get("text", "") for p in r.json()["candidates"][0]["content"]["parts"]).strip()
    except Exception as exc:  # noqa: BLE001
        print(f"Gemini-Datei: {exc}", flush=True)
        return ""


async def vision_describe(raw: bytes, mime: str, prompt: str = "", max_tokens: int = 2500) -> tuple[str, str]:
    """Bild beschreiben: zuerst lokales Bild-Modell (falls eingetragen), sonst externes Modell."""
    s = _secrets_load()
    b64 = base64.b64encode(raw).decode()
    if s.get("vision_model"):
        try:
            async with httpx.AsyncClient(timeout=240.0) as c:
                r = await c.post(OLLAMA + "/api/chat", json={"model": s["vision_model"], "stream": False, "think": False,
                                                             "messages": [{"role": "user", "content": prompt or _VISION_PROMPT, "images": [b64]}]})
            r.raise_for_status()
            txt = _strip_think(r.json().get("message", {}).get("content", ""))
            if len(txt) > 20:
                return txt, "lokal:" + s["vision_model"]
        except Exception as exc:  # noqa: BLE001
            print(f"Lokales Bild-Modell: {exc}", flush=True)
    for conf in _ai_confs():
        if not conf["model"]:
            continue
        body = {"model": conf["model"], "max_tokens": max_tokens, "messages": [{"role": "user", "content": [
            {"type": "text", "text": prompt or _VISION_PROMPT}, {"type": "image_url", "image_url": {"url": f"data:{mime};base64,{b64}"}}]}]}
        try:
            async with httpx.AsyncClient(timeout=120.0) as c:
                r = await c.post(conf["url"] + "/chat/completions", json=body, headers=_ai_headers(conf))
            if r.status_code == 200:
                txt = r.json()["choices"][0]["message"]["content"] or ""
                if isinstance(txt, list):
                    txt = "".join(p.get("text", "") for p in txt if isinstance(p, dict))
                if txt.strip():
                    return _strip_think(txt), conf["provider"]
            print(f"Bild extern {conf['provider']}: HTTP {r.status_code} {r.text[:160]}", flush=True)
        except Exception as exc:  # noqa: BLE001
            print(f"Bild extern {conf['provider']}: {exc}", flush=True)
    return "", ""


SCAN_MAX_PAGES = int(os.environ.get("JARVIS_SCAN_PAGES", "300"))
SCAN_PARALLEL = max(1, int(os.environ.get("JARVIS_SCAN_PARALLEL", "3") or 3))


def _pdf_page_count(path: Path) -> int:
    try:
        import pypdf  # optional
        return len(pypdf.PdfReader(str(path)).pages)
    except Exception:  # noqa: BLE001
        pass
    if _shutil.which("pdfinfo"):
        try:
            out = _subprocess.run(["pdfinfo", str(path)], capture_output=True, timeout=60).stdout.decode("utf-8", "replace")
            m = _re.search(r"^Pages:\s+(\d+)", out, _re.M)
            if m:
                return int(m.group(1))
        except Exception:  # noqa: BLE001
            pass
    return 0


def _pdf_page_image(path: Path, page: int) -> tuple[bytes, str] | None:
    """Eine Seite (ab 1) eines gescannten PDFs als Bild: mit pdftoppm gerendert, sonst das groesste eingebettete Bild."""
    if _shutil.which("pdftoppm"):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            try:
                _subprocess.run(["pdftoppm", "-r", "200", "-jpeg", "-f", str(page), "-l", str(page), str(path), str(Path(tmp) / "p")],
                                capture_output=True, timeout=180)
                got = sorted(Path(tmp).glob("p*.jpg"))
                if got:
                    return got[0].read_bytes(), "image/jpeg"
            except Exception:  # noqa: BLE001
                pass
    try:
        import pypdf  # optional
        best = None
        for im in pypdf.PdfReader(str(path)).pages[page - 1].images:
            if best is None or len(im.data) > len(best.data):
                best = im
        if best is not None:
            ext = Path(best.name).suffix.lower()
            mime = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".jp2": "image/jp2",
                    ".tif": "image/tiff", ".tiff": "image/tiff"}.get(ext, "image/png")
            return best.data, mime
    except Exception as exc:  # noqa: BLE001
        print(f"PDF-Seitenbild {page}: {exc}", flush=True)
    return None


def _pdf_page_images(path: Path) -> list[tuple[bytes, str]]:
    """Alle Seiten als Bilder (fuer kleine PDFs; grosse Scans laufen seitenweise ueber _pdf_scan_text)."""
    n = min(_pdf_page_count(path), SCAN_MAX_PAGES)
    return [im for im in (_pdf_page_image(path, i) for i in range(1, n + 1)) if im]


def _ocr_bytes(raw: bytes, suffix: str) -> str:
    import tempfile
    with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as t:
        t.write(raw)
    try:
        return _ocr(Path(t.name))
    finally:
        Path(t.name).unlink(missing_ok=True)


async def _scan_page(img: bytes, mime: str) -> tuple[str, str]:
    if mime not in _WEB_IMG or len(img) > 4_500_000:  # Bild-KIs nehmen nur JPEG/PNG/WEBP/GIF bis ~5 MB
        conv = await asyncio.to_thread(_img_to_jpeg, img)
        if conv:
            img, mime = conv, "image/jpeg"
    txt, how = ("", "")
    if mime in _WEB_IMG:
        txt, how = await vision_describe(img, mime, _SCAN_PROMPT, 4000)
    if not txt:
        txt = await asyncio.to_thread(_ocr_bytes, img, ".jpg" if mime == "image/jpeg" else ".png")
        how = "Texterkennung" if txt else ""
    return txt, how


async def _pdf_scan_text(path: Path) -> tuple[str, str]:
    """Gescanntes PDF Seite fuer Seite lesen (wenige Seiten gleichzeitig), mit Fortschritt je Seite."""
    total = await asyncio.to_thread(_pdf_page_count, path)
    if total <= 0:
        return "", ""
    n = min(total, SCAN_MAX_PAGES)
    texts: list[str] = [""] * n
    hows: set[str] = set()
    done = 0
    sem = asyncio.Semaphore(SCAN_PARALLEL)
    _file_step(f"Gescannt: {n} Seite{'n' if n > 1 else ''} gefunden, Texterkennung startet")

    async def one(i: int) -> None:
        nonlocal done
        async with sem:
            im = await asyncio.to_thread(_pdf_page_image, path, i + 1)
            txt, how = await _scan_page(*im) if im else ("", "")
        if how:
            hows.add(_PROV_NAMES.get(how, how))
        texts[i] = (f"--- Seite {i + 1} ---\n" if n > 1 else "") + (txt or "[Seite nicht lesbar]")
        done += 1
        _file_step(f"Seite {done} von {n} erkannt")

    await asyncio.gather(*(one(i) for i in range(n)))
    if not hows:
        return "", ""
    more = f", nur die ersten {n} von {total} Seiten" if total > n else ""
    return "\n\n".join(texts).strip(), f"gescanntes PDF, {n} Seite{'n' if n > 1 else ''}{more} ({', '.join(sorted(hows))})"


def _chunks(text: str, size: int = 1200, overlap: int = 150) -> list[str]:
    text = _re.sub(r"[ \t]+", " ", text)
    text = _re.sub(r"\n{3,}", "\n\n", text).strip()
    out, i = [], 0
    while i < len(text) and len(out) < 400:
        j = min(len(text), i + size)
        if j < len(text):
            k = max(text.rfind("\n", i + size // 2, j), text.rfind(". ", i + size // 2, j))
            j = k + 1 if k > 0 else j
        out.append(text[i:j].strip())
        i = max(j - overlap, i + 1) if j < len(text) else j
    return [c for c in out if c]


def _decode(raw: bytes) -> str:
    if raw[:3] == b"\xef\xbb\xbf":
        raw = raw[3:]
    if raw[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return raw.decode("utf-16", "replace")
    for enc in ("utf-8", "cp1252"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("latin-1", "replace")


def _looks_text(raw: bytes) -> bool:
    head = raw[:8192]
    if not head:
        return False
    if head[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return True
    if b"\x00" in head:
        return False
    bad = sum(1 for c in head if c < 9 or 13 < c < 32)
    return bad < len(head) * 0.02


def _col_idx(ref: str) -> int:
    n = 0
    for ch in _re.match(r"[A-Z]*", ref or "").group(0):
        n = n * 26 + ord(ch) - 64
    return max(0, n - 1)


def _xlsx_text(z: "_zipfile.ZipFile") -> str:
    """Excel: jedes Blatt als Zeilen mit Tabs (gemeinsame Texte aufgeloest)."""
    shared = []
    if "xl/sharedStrings.xml" in z.namelist():
        x = z.read("xl/sharedStrings.xml").decode("utf-8", "replace")
        shared = [_html.unescape(_re.sub(r"<[^>]+>", "", si)) for si in _re.findall(r"(?s)<si>(.*?)</si>", x)]
    names = []
    if "xl/workbook.xml" in z.namelist():
        names = [_html.unescape(n) for n in _re.findall(r'<sheet [^>]*name="([^"]*)"', z.read("xl/workbook.xml").decode("utf-8", "replace"))]
    sheets = sorted((n for n in z.namelist() if _re.match(r"xl/worksheets/sheet\d+\.xml$", n)), key=lambda n: int(_re.findall(r"\d+", n)[-1]))
    out = []
    for i, sh in enumerate(sheets):
        out.append(f"## Blatt {names[i] if i < len(names) else i + 1}")
        x = z.read(sh).decode("utf-8", "replace")
        for row in _re.findall(r"(?s)<row[^>]*>(.*?)</row>", x)[:5000]:
            cells = {}
            for attrs, body in _re.findall(r"(?s)<c\b([^>]*?)(?:/>|>(.*?)</c>)", row):
                ref = (_re.search(r'r="([A-Z]+)', attrs) or [None, ""])[1]
                t = (_re.search(r't="(\w+)"', attrs) or [None, ""])[1]
                v = _re.search(r"(?s)<v>(.*?)</v>", body or "")
                if t == "s" and v:
                    try:
                        val = shared[int(v.group(1))]
                    except (ValueError, IndexError):
                        val = ""
                elif t == "inlineStr":
                    val = _html.unescape(_re.sub(r"<[^>]+>", "", body or ""))
                else:
                    val = _html.unescape(v.group(1)) if v else ""
                if val != "":
                    cells[_col_idx(ref)] = val.strip()
            if cells:
                out.append("\t".join(cells.get(k, "") for k in range(max(cells) + 1)))
    return "\n".join(out)


def _ods_text(xml: str) -> str:
    out = []
    for name, body in _re.findall(r'(?s)<table:table [^>]*table:name="([^"]*)"[^>]*>(.*?)</table:table>', xml):
        out.append(f"## Blatt {_html.unescape(name)}")
        for row in _re.findall(r"(?s)<table:table-row[^>]*>(.*?)</table:table-row>", body)[:5000]:
            cells = [_html.unescape(_re.sub(r"<[^>]+>", " ", c)).strip() for c in
                     _re.findall(r"(?s)<table:table-cell[^>]*?(?:/>|>(.*?)</table:table-cell>)", row)]
            while cells and not cells[-1]:
                cells.pop()
            if cells:
                out.append("\t".join(cells))
    return "\n".join(out)


def _pptx_text(z: "_zipfile.ZipFile") -> str:
    out = []
    key = lambda n: int(_re.findall(r"\d+", n)[-1])  # noqa: E731
    for sl in sorted((n for n in z.namelist() if _re.match(r"ppt/slides/slide\d+\.xml$", n)), key=key):
        x = z.read(sl).decode("utf-8", "replace")
        paras = [" ".join(_html.unescape(t) for t in _re.findall(r"(?s)<a:t>(.*?)</a:t>", p)) for p in _re.findall(r"(?s)<a:p>(.*?)</a:p>", x)]
        out.append(f"## Folie {key(sl)}\n" + "\n".join(p for p in paras if p.strip()))
        note = f"ppt/notesSlides/notesSlide{key(sl)}.xml"
        if note in z.namelist():
            nt = " ".join(_html.unescape(t) for t in _re.findall(r"(?s)<a:t>(.*?)</a:t>", z.read(note).decode("utf-8", "replace")))
            if nt.strip():
                out.append(f"Notizen: {nt.strip()}")
    return "\n\n".join(out)


def _epub_text(z: "_zipfile.ZipFile") -> str:
    parts = []
    for n in sorted(z.namelist()):
        if n.lower().endswith((".xhtml", ".html", ".htm")):
            x = z.read(n).decode("utf-8", "replace")
            parts.append(_strip_html(_re.sub(r"(?is)<(script|style)[^>]*>.*?</\1>", " ", _re.sub(r"(?i)</(p|div|h\d|li|br)>", "\n", x))))
    return "\n\n".join(p.strip() for p in parts if p.strip())


def _rtf_text(rtf: str) -> str:
    """Einfacher RTF-Leser: Steuerwoerter raus, Sonderzeichen (\\'xx, \\uN) umwandeln."""
    out, stack, skip, i, n = [], [], False, 0, len(rtf)
    dest = {"fonttbl", "colortbl", "stylesheet", "info", "pict", "header", "footer", "generator", "themedata", "datastore", "latentstyles", "xmlnstbl", "listtable", "listoverridetable", "rsidtbl"}
    uc = 1
    while i < n:
        c = rtf[i]
        if c == "{":
            stack.append(skip); i += 1
        elif c == "}":
            skip = stack.pop() if stack else False; i += 1
        elif c == "\\":
            m = _re.match(r"\\([a-zA-Z]+)(-?\d+)? ?|\\'([0-9a-fA-F]{2})|\\(.)", rtf[i:])
            if not m:
                i += 1; continue
            i += m.end()
            if m.group(3):
                if not skip:
                    out.append(bytes([int(m.group(3), 16)]).decode("cp1252", "replace"))
            elif m.group(4):
                if m.group(4) == "*":
                    skip = True
                elif not skip and m.group(4) in "\\{}":
                    out.append(m.group(4))
            else:
                w, arg = m.group(1), m.group(2)
                if w in dest:
                    skip = True
                elif skip:
                    pass
                elif w in ("par", "line", "row", "sect", "page"):
                    out.append("\n")
                elif w in ("tab", "cell"):
                    out.append("\t")
                elif w == "uc" and arg:
                    uc = int(arg)
                elif w == "u" and arg:
                    v = int(arg)
                    out.append(chr(v + 65536 if v < 0 else v))
                    for _ in range(uc):  # Ersatzzeichen ueberspringen
                        i += 4 if rtf[i:i + 2] == "\\'" else 1
        elif c in "\r\n":
            i += 1
        else:
            if not skip:
                out.append(c)
            i += 1
    return "".join(out)


def _eml_text(raw: bytes) -> str:
    from email import policy as _policy
    msg = _email.message_from_bytes(raw, policy=_policy.default)
    head = "\n".join(f"{k}: {msg.get(k)}" for k in ("From", "To", "Cc", "Date", "Subject") if msg.get(k))
    body, files = "", []
    for part in msg.walk():
        fn = part.get_filename()
        if fn:
            files.append(fn)
            continue
        ct = part.get_content_type()
        if ct in ("text/plain", "text/html") and not body:
            try:
                t = part.get_content()
            except Exception:  # noqa: BLE001
                t = (part.get_payload(decode=True) or b"").decode("utf-8", "replace")
            body = _strip_html(t) if ct == "text/html" else t
    return head + "\n\n" + body + (f"\n\nAnhänge: {', '.join(files)}" if files else "")


def _strings(raw: bytes) -> str:
    """Notloesung fuer alte Binaerformate (.doc/.xls/.ppt/.msg): lesbare Textstuecke (Unicode und 8 Bit)."""
    found = []
    for m in _re.finditer(rb"(?:[\x20-\x7e\xc0-\xff\n\r\t][\x00]){5,}", raw):
        found.append(m.group(0).decode("utf-16-le", "ignore"))
    for m in _re.finditer(rb"[\x20-\x7e\xc4\xd6\xdc\xe4\xf6\xfc\xdf\n\r\t]{8,}", raw):
        found.append(m.group(0).decode("cp1252", "ignore"))
    keep, seen = [], set()
    for t in found:
        t = t.strip()
        if len(_re.findall(r"[A-Za-zÄÖÜäöüß]{2,}", t)) >= 3 and t not in seen:
            seen.add(t)
            keep.append(t)
    return "\n".join(keep)


def _office_convert(path: Path) -> str:
    """Alte Office-Formate mit LibreOffice/antiword/catdoc, falls auf dem Server vorhanden."""
    ext = path.suffix.lower()
    tools = []
    if ext == ".doc":
        tools += [["antiword", str(path)], ["catdoc", "-w", str(path)]]
    if ext == ".xls":
        tools += [["xls2csv", str(path)]]
    if ext == ".ppt":
        tools += [["catppt", str(path)]]
    for t in tools:
        if _shutil.which(t[0]):
            try:
                r = _subprocess.run(t, capture_output=True, timeout=120)
                txt = r.stdout.decode("utf-8", "replace").strip()
                if len(txt) > 40:
                    return txt
            except Exception:  # noqa: BLE001
                pass
    office = _shutil.which("soffice") or _shutil.which("libreoffice")
    if office:
        import tempfile
        target = {".xls": "csv", ".ods": "csv", ".numbers": "csv"}.get(ext, "txt:Text")
        with tempfile.TemporaryDirectory() as tmp:
            try:
                _subprocess.run([office, "--headless", "--convert-to", target, "--outdir", tmp, str(path)], capture_output=True, timeout=180)
                for f in Path(tmp).iterdir():
                    return _decode(f.read_bytes())
            except Exception:  # noqa: BLE001
                pass
    return ""


def _img_to_jpeg(raw: bytes) -> bytes | None:
    """Bilder, die KI-Dienste nicht direkt nehmen (BMP, TIFF, HEIC, ICO ...), nach JPEG wandeln, wenn Pillow da ist."""
    try:
        from PIL import Image  # optional
        try:
            import pillow_heif  # optional, fuer HEIC
            pillow_heif.register_heif_opener()
        except Exception:  # noqa: BLE001
            pass
        im = Image.open(io.BytesIO(raw))
        im.seek(0)
        im = im.convert("RGB")
        im.thumbnail((2000, 2000))
        buf = io.BytesIO()
        im.save(buf, "JPEG", quality=88)
        return buf.getvalue()
    except Exception:  # noqa: BLE001
        return None


_MEDIA_MIME = {".mp3": "audio/mp3", ".wav": "audio/wav", ".m4a": "audio/aac", ".aac": "audio/aac", ".ogg": "audio/ogg", ".oga": "audio/ogg",
               ".opus": "audio/ogg", ".flac": "audio/flac", ".webm": "video/webm", ".mp4": "video/mp4", ".m4v": "video/mp4",
               ".mov": "video/mov", ".mkv": "video/x-matroska", ".avi": "video/avi", ".3gp": "video/3gpp"}


async def _file_extract(path: Path, name: str, mime: str) -> tuple[str, str]:
    ext = path.suffix.lower()
    raw = path.read_bytes()
    if ext in TEXT_EXT:
        txt = _decode(raw)
        if ext in (".html", ".htm", ".xhtml", ".svg"):
            txt = _strip_html(_re.sub(r"(?is)<(script|style)[^>]*>.*?</\1>", " ", txt))
        return txt, "text"
    try:
        if ext in (".docx", ".docm", ".dotx", ".odt", ".ott", ".xlsx", ".xlsm", ".xltx", ".ods", ".pptx", ".pptm", ".ppsx", ".odp", ".epub"):
            with _zipfile.ZipFile(io.BytesIO(raw)) as z:
                if ext in (".docx", ".docm", ".dotx"):
                    return _xml_text(z.read("word/document.xml").decode("utf-8", "replace"), r"</w:p>"), "Word"
                if ext in (".xlsx", ".xlsm", ".xltx"):
                    return _xlsx_text(z), "Excel"
                if ext in (".pptx", ".pptm", ".ppsx"):
                    return _pptx_text(z), "PowerPoint"
                if ext == ".epub":
                    return _epub_text(z), "E-Book"
                xml = z.read("content.xml").decode("utf-8", "replace")
                if ext == ".ods":
                    return _ods_text(xml), "Tabelle (ODS)"
                return _xml_text(xml, r"</text:p>|</text:h>"), "OpenDocument"
        if ext == ".rtf":
            return _rtf_text(_decode(raw)), "RTF"
        if ext == ".eml":
            return _eml_text(raw), "E-Mail"
    except Exception as exc:  # noqa: BLE001
        return "", f"Fehler: {exc}"
    if ext in (".doc", ".xls", ".ppt", ".msg", ".pages", ".numbers", ".key"):
        if ext == ".msg":
            try:
                import extract_msg  # optional
                m = extract_msg.Message(str(path))
                return f"Von: {m.sender}\nAn: {m.to}\nDatum: {m.date}\nBetreff: {m.subject}\n\n{m.body}", "Outlook-Mail"
            except Exception:  # noqa: BLE001
                pass
        txt = await asyncio.to_thread(_office_convert, path)
        if txt:
            return txt, "Office (umgewandelt)"
        txt = _strings(raw)
        return txt, "Textstücke (altes Format)" if txt else "altes Format ohne lesbaren Text"
    if ext == ".pdf":
        _file_step("PDF: Text wird gesucht")
        txt = await asyncio.to_thread(_pdf_text_local, path)
        if len(txt.strip()) >= 80:
            return txt, "pdf lokal"
        _file_step("PDF ist gescannt: Seiten werden erkannt")
        txt = await _gemini_file_text(raw, "application/pdf", "Gib den vollständigen Text dieses Dokuments wieder. "
                                                              "Bilder kurz in eckigen Klammern beschreiben. Nur der Text.")
        if txt:
            return txt, "pdf extern (Gemini)"
        # Gescannt (nur Bilder) und Gemini nicht verfuegbar: Seiten als Bilder an Texterkennung bzw. Bild-KI (z. B. Claude)
        txt, how = await _pdf_scan_text(path)
        return (txt, how) if txt else ("", "gescanntes PDF: keine Bild-KI erreichbar (externe KI oder Bild-Modell einrichten)")
    if ext in IMG_EXT:
        mime = mime if mime.startswith("image/") else (_mimetypes.guess_type(name)[0] or "image/jpeg")
        ocr = await asyncio.to_thread(_ocr, path)
        img, img_mime = raw, mime
        if mime not in _WEB_IMG:
            conv = await asyncio.to_thread(_img_to_jpeg, raw)
            if conv:
                img, img_mime = conv, "image/jpeg"
        if img_mime in _WEB_IMG:
            desc, how = await vision_describe(img, img_mime)
        else:  # z. B. HEIC ohne Pillow: Gemini kann es direkt
            desc = await _gemini_file_text(raw, "image/heic" if ext in (".heic", ".heif") else mime, _VISION_PROMPT)
            how = "Gemini" if desc else ""
        txt = (desc + (f"\n\nErkannter Text: {ocr}" if ocr and ocr not in desc else "")).strip()
        return txt, " + ".join(x for x in (f"Bild ({how})" if how else "", "Texterkennung" if ocr else "") if x) or "Bild ohne Beschreibung"
    if ext in MEDIA_EXT:
        kind = "Video" if _MEDIA_MIME.get(ext, "").startswith("video") else "Audio"
        txt = await _gemini_file_text(raw, _MEDIA_MIME.get(ext, mime), (
            f"Dies ist eine {kind}-Datei. Schreib zuerst eine kurze Beschreibung (worum geht es, wer spricht, was ist zu sehen), "
            "dann unter „Abschrift:“ alles Gesprochene wörtlich auf Deutsch bzw. in der Originalsprache."))
        return txt, f"{kind} (Gemini)" if txt else f"{kind}: braucht einen Gemini-Schlüssel (Einstellungen → Verbindungen), höchstens 18 MB"
    if _looks_text(raw):
        return _decode(raw), "text (erkannt)"
    if mime in ("application/pdf",) or mime.startswith(("image/", "audio/", "video/")):
        txt = await _gemini_file_text(raw, mime, "Beschreibe diese Datei auf Deutsch und gib enthaltenen Text wörtlich wieder.")
        if txt:
            return txt, "extern (Gemini)"
    txt = _strings(raw)
    return (txt, "Textstücke (unbekanntes Format)") if len(txt) > 200 else ("", "Format nicht unterstützt")


def _file_text_path(f: dict) -> Path:
    """Ausgelesener Text liegt neben der Datei (fuer Fragen zum Dokument und spaeteres Lernen)."""
    return Path(f["path"] + ".txt")


def _file_details_path(f: dict) -> Path:
    return Path(f["path"] + ".details.txt")


async def _file_text(f: dict) -> str:
    """Text einer Datei: gespeichert, sonst (aeltere Dateien) neu auslesen und speichern."""
    tp = _file_text_path(f)
    try:
        text = tp.read_text(encoding="utf-8")
        how = "nachträglich gelesen" if f.get("status") in ("kein Text", "Fehler") else (f.get("how") or "")
    except OSError:
        path = Path(f["path"])
        if not path.is_file():
            return ""
        text, how = await _file_extract(path, f["name"], f["mime"])
        text = (text or "").strip()
        if text:
            try:
                tp.write_text(text, encoding="utf-8")
            except OSError:
                pass
    if text:
        if f.get("status") in ("kein Text", "Fehler"):
            # Frueher nicht lesbar (z. B. gescanntes PDF vor der Scan-Erkennung): jetzt Status, Zusammenfassung, Gedaechtnis nachziehen
            _q("UPDATE files SET status=?, how=?, chars=? WHERE id=?", ("fertig", how, len(text), f["id"]))
            asyncio.create_task(_file_finish(f, text, how))
    return text


def _file_learn(f: dict, text: str, summary: str) -> int:
    """Dokument ins Gedaechtnis: Zusammenfassung + Abschnitte als Eintraege (so 'lernt' Jarvis den Inhalt)."""
    fid, kind = f["id"], ("foto" if Path(f["path"]).suffix.lower() in IMG_EXT else "datei")
    n = 0
    if summary:
        n += bool(fact_add(f"{'Foto' if kind == 'foto' else 'Datei'} „{f['name']}“: {summary}", kind, f["name"], f"file:{fid}#s", "ok", f["ts"], unique_ref=True))
    if kind == "datei" and len(text) > 300:
        for i, ch in enumerate(_chunks(text)):
            n += bool(fact_add(f"„{f['name']}“, Teil {i + 1}: {ch}", kind, f["name"], f"file:{fid}#{i}", "ok", f["ts"], unique_ref=True))
    elif text and len(text) > 300:
        n += bool(fact_add(f"Foto „{f['name']}“: {text}", kind, f["name"], f"file:{fid}#0", "ok", f["ts"], unique_ref=True))
    _q("UPDATE files SET learned=1 WHERE id=?", (fid,))
    _graph_cache["t"] = 0.0
    return n


_DOC_FACTS_SYS = ("Du pflegst das Langzeitgedächtnis eines persönlichen Assistenten. Lies das Dokument des Nutzers und gib die "
                  "dauerhaft nützlichen Fakten über den Nutzer und sein Leben als einzelne, eigenständige Sätze auf Deutsch zurück, "
                  "z. B. Adresse, Wohnung (Größe, Miete, Nebenkosten, Vermieter), Verträge, Kundennummern, Beträge mit Zeitraum, "
                  "Fristen, Personen und Firmen mit ihrer Rolle, Fahrzeuge, Arbeitgeber, Gesundheit (jedes Medikament einzeln mit Wirkstoff, "
                  "Dosis, wann und wie oft es genommen wird und wofür; Ärzte, Diagnosen, Klinikaufenthalte, Termine). Jeder Satz nennt, worauf er sich bezieht "
                  "(z. B. „Laut Nebenkostenabrechnung 2025 betragen die Heizkosten 612,40 €.“). Keine Passwörter, PINs, TANs, "
                  "IBAN oder Kartennummern. Erfinde nichts. Antworte nur als JSON: "
                  '{"facts":[{"text":"…","kind":"fakt|person|projekt|plan|vorliebe"}]}. Ohne Brauchbares: {"facts":[]}')
_SECRET_RE = _re.compile(r"\b(passwort|kennwort|pin|tan|iban|kartennummer)\b|\b[A-Z]{2}\d{2}(?:\s?\w{4}){3,}", _re.I)


def _docfacts_done() -> set:
    return {int(x) for x in (_kv_get("docfacts_done", []) or []) if str(x).isdigit()}


def _docfacts_mark(fid: int, done: bool = True) -> None:
    d = _docfacts_done()
    d = d | {fid} if done else d - {fid}
    _kv_set("docfacts_done", sorted(d)[-5000:])


async def _file_facts(f: dict, text: str = "") -> int | None:
    """Einzelne Fakten aus einem Dokument lernen (Adresse, Kosten, Vertraege ...). None = keine KI erreichbar."""
    text = text or await _file_text(f)
    if not text or len(text.strip()) < 40:
        _docfacts_mark(f["id"])
        return 0
    r = await ai_chat([{"role": "system", "content": _DOC_FACTS_SYS},
                       {"role": "user", "content": f"Datei: {f['name']}\n\n{text[:20000]}"}],
                      max_tokens=4000, temperature=0.1, json_mode=True, timeout=150,
                      external=(_secrets_load().get("mem_learn") or "extern").lower() != "lokal")
    if not r.get("text"):
        return None
    d = _ai_json(r.get("text", "")) or {}
    n = 0
    for i, x in enumerate((d.get("facts") or [])[:60]):
        if not isinstance(x, dict):
            continue
        txt = str(x.get("text", "")).strip()
        if len(txt) < 8 or _SECRET_RE.search(txt):
            continue
        if fact_add(txt, str(x.get("kind", "fakt")), f["name"], f"file:{f['id']}#f{i}", "ok", f["ts"], unique_ref=True):
            n += 1
    _docfacts_mark(f["id"])
    _graph_cache["t"] = 0.0
    return n


def _file_forget(fid: int) -> None:
    _q("DELETE FROM facts WHERE ref LIKE ? AND ref NOT LIKE ?", (f"file:{fid}#%", f"file:{fid}#n"))
    _q("UPDATE files SET learned=0 WHERE id=?", (fid,))
    _docfacts_mark(fid, False)
    _graph_cache["t"] = 0.0


async def _file_finish(f: dict, text: str, how: str) -> None:
    """Nach dem Auslesen: Kurz-Zusammenfassung, Gedaechtnis (falls an), Status speichern."""
    fid = f["id"]
    kind = "foto" if Path(f["path"]).suffix.lower() in IMG_EXT else "datei"
    summary = ""
    if text and kind == "datei" and len(text) > 600:
        _file_step("Zusammenfassung wird geschrieben")
        r = await ai_chat([{"role": "system", "content": "Fasse in ein bis zwei Sätzen auf Deutsch zusammen, worum es in diesem Dokument geht. Nur die Zusammenfassung."},
                           {"role": "user", "content": f"Datei: {f['name']}\n\n{text[:8000]}"}], max_tokens=160, temperature=0.2, timeout=90)
        summary = (r.get("text") or "").strip()
    elif text:
        summary = text[:300]
    if f.get("learned", 1):
        _file_step("Jarvis lernt den Inhalt")
        _file_learn(f, text, summary)
        if text:
            await _file_facts(f, text)
    st = "fertig" if text else "kein Text"
    _q("UPDATE files SET status=?, how=?, summary=?, chars=? WHERE id=?", (st, how, summary[:1000], len(text), fid))
    emit("files", {"id": fid, "name": f["name"], "status": st, "summary": summary[:200]})


def _os_replace(src: Path, dst: Path) -> None:
    os.replace(src, dst)


async def _file_process(fid: int) -> None:
    f = _q("SELECT * FROM files WHERE id=?", (fid,), one=True)
    if not f:
        return
    _cur_file.set(fid)
    _file_step("Datei wird gelesen")
    try:
        path = Path(f["path"])
        text, how = await _file_extract(path, f["name"], f["mime"])
        text = (text or "").strip()
        if text:
            try:
                _file_text_path(f).write_text(text, encoding="utf-8")
            except OSError:
                pass
        await _file_finish(f, text, how)
    except Exception as exc:  # noqa: BLE001
        _q("UPDATE files SET status=?, how=? WHERE id=?", ("Fehler", str(exc)[:200], fid))
        emit("files", {"id": fid, "name": f["name"], "status": "Fehler"})
    finally:
        _file_steps.pop(fid, None)


@app.post("/j/files")
async def files_add(file: UploadFile, note: str = Form(""), origin: str = Form(""), learn: str = Form("1")):
    name = Path(file.filename or "datei").name[:200] or "datei"
    ext = Path(name).suffix.lower()
    if ext in BLOCK_EXT:
        return JSONResponse({"ok": False, "msg": f"Programme ({ext}) nimmt Jarvis nicht an."}, status_code=415)
    # In Stuecken auf die Platte schreiben (grosse Scans nicht ganz in den Speicher laden)
    FILES_DIR.mkdir(parents=True, exist_ok=True)
    tmp = FILES_DIR / f".upload-{_secrets.token_hex(8)}"
    h, size = _hashlib.sha256(), 0
    try:
        with open(tmp, "wb") as out:
            while True:
                chunk = await file.read(1024 * 1024)
                if not chunk:
                    break
                size += len(chunk)
                if size > MAX_FILE:
                    break
                h.update(chunk)
                out.write(chunk)
        if size > MAX_FILE:
            tmp.unlink(missing_ok=True)
            return JSONResponse({"ok": False, "msg": f"„{name}“ ist zu groß. Jarvis nimmt Dateien bis {MAX_FILE_MB} MB an.",
                                 "max_mb": MAX_FILE_MB}, status_code=413)
        sha = h.hexdigest()
        old = _q("SELECT id, name, status FROM files WHERE sha=?", (sha,), one=True)
        if old:
            tmp.unlink(missing_ok=True)
            return JSONResponse({"ok": True, "id": old["id"], "name": old["name"], "status": old["status"], "known": True})
        path = FILES_DIR / sha[:2] / (sha + ext)
        path.parent.mkdir(parents=True, exist_ok=True)
        _os_replace(tmp, path)
    except OSError as exc:
        tmp.unlink(missing_ok=True)
        return JSONResponse({"ok": False, "msg": f"Speichern fehlgeschlagen: {exc}"}, status_code=500)
    learned = 0 if str(learn).strip().lower() in ("0", "false", "nein", "no") else 1
    mime = file.content_type if file.content_type and file.content_type != "application/octet-stream" else ""
    mime = mime or _mimetypes.guess_type(name)[0] or "application/octet-stream"
    fid = _q("INSERT INTO files(ts, name, mime, size, sha, path, status, origin, learned) VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?)",
             (time.time(), name, mime, size, sha, str(path), "verarbeite", (origin or "upload")[:40], learned))
    _file_steps[fid] = "wartet auf Verarbeitung"
    if note.strip():
        fact_add(f"Zu „{name}“: {note.strip()}", "notiz", name, f"file:{fid}#n", "ok", unique_ref=True)
    asyncio.create_task(_file_process(fid))
    return JSONResponse({"ok": True, "id": fid, "name": name, "status": "verarbeite"})


@app.get("/j/files")
async def files_list(limit: int = 200):
    rows = _q("SELECT id, ts, name, mime, size, status, how, summary, chars, origin, learned, url FROM files ORDER BY ts DESC LIMIT ?", (max(1, min(1000, limit)),))
    for r in rows:
        if r["id"] in _file_steps:
            r["step"] = _file_steps[r["id"]]
    return JSONResponse({"files": rows, "max_mb": MAX_FILE_MB, "ocr": bool(_shutil.which("tesseract")),
                         "vision": _secrets_load().get("vision_model") or "", "external": bool(_ai_confs())},
                        headers={"Cache-Control": "no-store"})


@app.get("/j/files/{fid}/raw")
async def files_raw(fid: int):
    f = _q("SELECT * FROM files WHERE id=?", (fid,), one=True)
    if not f:
        return JSONResponse({"detail": "Nicht gefunden"}, status_code=404)
    path = Path(f["path"]).resolve()
    if FILES_DIR.resolve() not in path.parents or not path.exists():
        return JSONResponse({"detail": "Nicht gefunden"}, status_code=404)
    return FileResponse(path, media_type=f["mime"], filename=f["name"])


@app.delete("/j/files/{fid}")
async def files_del(fid: int):
    f = _q("SELECT * FROM files WHERE id=?", (fid,), one=True)
    if not f:
        return JSONResponse({"ok": True})
    _q("DELETE FROM facts WHERE ref LIKE ?", (f"file:{fid}#%",))
    _q("DELETE FROM files WHERE id=?", (fid,))
    try:
        p = Path(f["path"]).resolve()
        if FILES_DIR.resolve() in p.parents:
            for q in (p, Path(str(p) + ".txt"), Path(str(p) + ".details.txt")):
                q.unlink(missing_ok=True)
    except OSError:
        pass
    _graph_cache["t"] = 0.0
    return JSONResponse({"ok": True})



# ---------------- Links: Webseite, Datei-Link oder Video wie ein Dokument behandeln ----------------
_URL_RE = _re.compile(r"https?://[^\s<>\"']+", _re.I)
_YT_RE = _re.compile(r"^https?://(www\.|m\.)?(youtube\.com/(watch|shorts|live)|youtu\.be/)", _re.I)
_BROWSER_UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"


def _url_public(url: str) -> bool:
    """Nur oeffentliche Adressen abrufen (nicht den Server selbst oder das Heimnetz)."""
    import ipaddress
    from urllib.parse import urlsplit
    try:
        host = urlsplit(url).hostname or ""
        if not host or host.lower() in ("localhost",) or host.lower().endswith((".local", ".internal", ".lan")):
            return False
        try:
            infos = _socket.getaddrinfo(host, None)
        except _socket.gaierror:
            return True  # Name nicht aufloesbar: der Abruf scheitert dann selbst mit klarer Meldung
        for info in infos:
            ip = ipaddress.ip_address(info[4][0].split("%")[0])
            if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast or ip.is_unspecified:
                return False
        return True
    except Exception:  # noqa: BLE001
        return False


def _page_text(html: str, url: str) -> tuple[str, str]:
    """Lesbarer Text einer Webseite: Titel + Hauptinhalt (article/main bevorzugt), ohne Menues und Skripte."""
    title = ""
    for pat in (r'<meta[^>]+property=["\']og:title["\'][^>]+content=["\']([^"\']+)', r"(?is)<title[^>]*>(.*?)</title>"):
        m = _re.search(pat, html)
        if m and m.group(1).strip():
            title = _html.unescape(_re.sub(r"\s+", " ", m.group(1))).strip()
            break
    desc = _re.search(r'<meta[^>]+name=["\']description["\'][^>]+content=["\']([^"\']+)', html, _re.I)
    body = _re.sub(r"(?is)<(script|style|noscript|svg|nav|footer|header|aside|form|iframe|template)\b[^>]*>.*?</\1>", " ", html)
    body = _re.sub(r"(?s)<!--.*?-->", " ", body)
    for tag in ("article", "main"):
        m = _re.findall(rf"(?is)<{tag}\b[^>]*>(.*?)</{tag}>", body)
        if m and sum(len(x) for x in m) > 1500:
            body = "\n".join(m)
            break
    body = _re.sub(r"(?i)<br\s*/?>|</(p|div|h[1-6]|li|tr|section|article|blockquote|pre|table)>", "\n", body)
    body = _re.sub(r"(?i)<li\b[^>]*>", "\n- ", body)
    body = _re.sub(r"(?i)<h([1-6])\b[^>]*>", lambda mm: "\n" + "#" * int(mm.group(1)) + " ", body)
    text = _html.unescape(_re.sub(r"<[^>]+>", " ", body))
    lines = [_re.sub(r"[ \t ]+", " ", ln).strip() for ln in text.splitlines()]
    text = _re.sub(r"\n{3,}", "\n\n", "\n".join(ln for ln in lines if ln and ln not in ("-", "#")))
    head = f"Quelle: {url}\nTitel: {title}\n" + (f"Beschreibung: {_html.unescape(desc.group(1)).strip()}\n" if desc else "")
    return title, head + "\n" + text.strip()


async def _youtube_text(url: str) -> str:
    """Video-Link: Gemini schaut das Video direkt (Beschreibung + Abschrift)."""
    sec = _secrets_load()
    key = sec.get("ai_gemini_key")
    if not key:
        return ""
    body = {"contents": [{"parts": [{"file_data": {"file_uri": url}}, {"text": (
        "Beschreibe dieses Video auf Deutsch: Titel, worum es geht, wichtigste Aussagen als Stichpunkte. "
        "Danach unter „Abschrift:“ das Gesprochene möglichst wörtlich.")}]}]}
    try:
        async with httpx.AsyncClient(timeout=240.0) as c:
            r = await c.post(f"https://generativelanguage.googleapis.com/v1beta/models/{sec.get('ai_gemini_model') or 'gemini-flash-latest'}:generateContent",
                             json=body, headers={"x-goog-api-key": key})
        r.raise_for_status()
        return "".join(p.get("text", "") for p in r.json()["candidates"][0]["content"]["parts"]).strip()
    except Exception as exc:  # noqa: BLE001
        print(f"YouTube über Gemini: {exc}", flush=True)
        return ""


def _store_file(raw: bytes, name: str, mime: str, origin: str, learned: int, url: str = "", ext: str = "") -> dict:
    """Wie ein Upload speichern und einlesen (gleicher Inhalt = vorhandener Eintrag)."""
    sha = _hashlib.sha256(raw).hexdigest()
    old = _q("SELECT id, name, status, url FROM files WHERE sha=?", (sha,), one=True)
    if old:
        if url and not old.get("url"):  # dieselbe Datei kam schon als Upload: Link merken (fuer Rueckfragen im Chat)
            _q("UPDATE files SET url=? WHERE id=?", (url[:2000], old["id"]))
        return {"ok": True, "id": old["id"], "name": old["name"], "status": old["status"], "known": True}
    ext = ext or Path(name).suffix.lower()
    path = FILES_DIR / sha[:2] / (sha + ext)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(raw)
    fid = _q("INSERT INTO files(ts, name, mime, size, sha, path, status, origin, learned, url) VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
             (time.time(), name[:200], mime, len(raw), sha, str(path), "verarbeite", origin[:40], learned, url[:2000] or None))
    asyncio.create_task(_file_process(fid))
    return {"ok": True, "id": fid, "name": name[:200], "status": "verarbeite"}


# ---- Cloud-Freigabelinks (OneDrive, SharePoint, Google Drive, Dropbox) in direkte Datei-Links umwandeln ----
_ONEDRIVE_HOSTS = ("1drv.ms", "onedrive.live.com", "onedrive.com")
_BADGER = {"token": "", "exp": 0.0}


def _share_id(link: str) -> str:
    return "u!" + base64.urlsafe_b64encode(link.encode("utf-8")).decode().rstrip("=")


async def _badger_token(c: httpx.AsyncClient) -> str:
    """Anonymes Token, mit dem auch die OneDrive-Webansicht oeffentliche Freigaben liest (gilt ca. 1 Woche)."""
    if _BADGER["token"] and _BADGER["exp"] > time.time():
        return _BADGER["token"]
    r = await c.post("https://api-badgerp.svc.ms/v1.0/token", json={"appId": "5cbed6ac-a083-4e14-b191-b4ba07653de2"},
                     headers={"AppId": "1141147648"})
    r.raise_for_status()
    tok = r.json().get("token") or ""
    _BADGER.update(token=tok, exp=time.time() + 5 * 86400)
    return tok


async def _onedrive_item(c: httpx.AsyncClient, url: str) -> tuple[str, str]:
    """OneDrive-Freigabe -> (Download-Adresse, Dateiname). Probiert alle bekannten Wege ohne Anmeldung."""
    from urllib.parse import urlsplit, parse_qs, quote
    final = url
    host = (urlsplit(url).hostname or "").lower()
    if host == "1drv.ms":
        try:
            async with c.stream("GET", url) as r:  # nur Weiterleitung aufloesen, Seite selbst nicht laden
                final = str(r.url)
        except httpx.HTTPError:
            pass
    qs = {k: v[0] for k, v in parse_qs(urlsplit(final).query).items()}
    redeem = qs.get("redeem", "")
    resid = qs.get("resid") or (qs.get("id") if "!" in qs.get("id", "") else "")
    cid = qs.get("cid") or (resid.split("!")[0] if "!" in resid else "")
    tries: list[tuple[str, dict]] = []
    try:
        tok = await _badger_token(c)
    except Exception as exc:  # noqa: BLE001
        print(f"OneDrive-Token: {exc}", flush=True)
        tok = ""
    if tok:
        bh = {"Authorization": f"Badger {tok}", "Prefer": "autoredeem"}
        base = "https://my.microsoftpersonalcontent.com/_api/v2.0/shares/"
        if redeem:
            tries.append((base + "u!" + quote(redeem.removeprefix("u!"), safe="") + "/driveitem", bh))
        for link in dict.fromkeys((url, final)):
            tries.append((base + _share_id(link) + "/driveitem", bh))
    if cid and resid:
        a = f"?authkey={quote(qs['authkey'])}" if qs.get("authkey") else ""
        tries.append((f"https://api.onedrive.com/v1.0/drives/{quote(cid)}/items/{quote(resid)}{a}", {}))
    for link in dict.fromkeys((url, final)):
        tries.append((f"https://api.onedrive.com/v1.0/shares/{_share_id(link)}/root", {}))
    last = ""
    for api, hdr in tries:
        try:
            r = await c.get(api, headers=hdr)
            if r.status_code == 200:
                j = r.json()
                if j.get("folder"):
                    raise ValueError("ordner")
                dl = j.get("@content.downloadUrl") or j.get("@microsoft.graph.downloadUrl") or ""
                if dl:
                    return dl, j.get("name") or ""
            last = f"{r.status_code}"
        except ValueError:
            raise
        except Exception as exc:  # noqa: BLE001
            last = type(exc).__name__
    print(f"OneDrive-Link nicht lesbar ({last}): {url}", flush=True)
    return "", ""


async def _cloud_direct(c: httpx.AsyncClient, url: str) -> tuple[str, str, str]:
    """(Abruf-Adresse, Dateiname-Hinweis, Fehlertext). Normale Links kommen unveraendert zurueck."""
    from urllib.parse import urlsplit, urlunsplit, parse_qs, urlencode
    sp = urlsplit(url)
    host = (sp.hostname or "").lower().removeprefix("www.")
    if host in _ONEDRIVE_HOSTS or host.endswith(".onedrive.live.com"):
        try:
            dl, name = await _onedrive_item(c, url)
        except ValueError:
            return "", "", "Das ist ein OneDrive-Ordner. Schick mir bitte den Link zu einer einzelnen Datei."
        if not dl:
            return "", "", ("Den OneDrive-Link kann ich nicht öffnen. Bitte in OneDrive bei „Teilen“ "
                            "„Jeder mit dem Link kann anzeigen“ wählen und den Link neu kopieren.")
        return dl, name, ""
    if host.endswith("sharepoint.com") and "download=1" not in sp.query:
        return urlunsplit(sp._replace(query=(sp.query + "&" if sp.query else "") + "download=1")), "", ""
    if host == "drive.google.com":
        m = _re.search(r"/file/d/([\w-]+)", sp.path) or _re.search(r"[?&]id=([\w-]+)", "?" + sp.query)
        if m:
            return f"https://drive.usercontent.google.com/download?id={m.group(1)}&export=download&confirm=t", "", ""
    if host in ("dropbox.com", "dl.dropbox.com") and "/s" in sp.path:
        q = {k: v[0] for k, v in parse_qs(sp.query).items()}
        q["dl"] = "1"
        return urlunsplit(sp._replace(query=urlencode(q))), "", ""
    return url, "", ""


async def link_add(url: str, learn: int = 0, origin: str = "link") -> dict:
    url = (url or "").strip().rstrip(").,;:!?\"'>")
    if not _URL_RE.fullmatch(url):
        return {"ok": False, "msg": "Das ist kein gültiger Link (muss mit http:// oder https:// beginnen)."}
    if not await asyncio.to_thread(_url_public, url):
        return {"ok": False, "msg": "Diese Adresse ist nicht öffentlich erreichbar (Heimnetz oder Server selbst)."}
    from urllib.parse import urlsplit, unquote
    host = (urlsplit(url).hostname or "").removeprefix("www.")
    recent = _q("SELECT id, name, status FROM files WHERE url=? AND ts>? ORDER BY ts DESC LIMIT 1", (url, time.time() - 600), one=True)
    if recent:
        return {"ok": True, "id": recent["id"], "name": recent["name"], "status": recent["status"], "known": True}
    if _YT_RE.match(url):
        txt = await _youtube_text(url)
        if not txt:
            return {"ok": False, "msg": "Videos kann ich nur mit einem Gemini-Schlüssel ansehen (Einstellungen → Verbindungen)."}
        title = (_re.search(r"(?im)^\W*titel\W*:?\s*(.+)$", txt) or [None, ""])[1].strip(" *#") or "Video"
        return _store_file(f"Quelle: {url}\n\n{txt}".encode("utf-8"), f"{title[:150]} · {host}", "text/plain", origin, learn, url, ".txt")
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(30.0, read=60.0), follow_redirects=True, max_redirects=6,
                                     headers={"User-Agent": _BROWSER_UA, "Accept-Language": "de-DE,de;q=0.9,en;q=0.7"}) as c:
            fetch, hint, err = await _cloud_direct(c, url)
            if err:
                return {"ok": False, "msg": err}
            async with c.stream("GET", fetch) as r:
                if not await asyncio.to_thread(_url_public, str(r.url)):
                    return {"ok": False, "msg": "Der Link leitet auf eine nicht öffentliche Adresse weiter."}
                if r.status_code >= 400:
                    return {"ok": False, "msg": f"Die Seite antwortet mit Fehler {r.status_code}" + (" (Anmeldung nötig?)" if r.status_code in (401, 403) else "") + "."}
                raw = b""
                async for chunk in r.aiter_bytes():
                    raw += chunk
                    if len(raw) > MAX_FILE:
                        return {"ok": False, "msg": f"Die Datei hinter dem Link ist zu groß (höchstens {MAX_FILE_MB} MB)."}
                ctype = r.headers.get("content-type", "").split(";")[0].strip().lower()
                cdisp = r.headers.get("content-disposition", "")
                final = str(r.url)
    except httpx.HTTPError as exc:
        return {"ok": False, "msg": f"Seite nicht erreichbar: {type(exc).__name__}"}
    if ctype in ("text/html", "application/xhtml+xml") or (not ctype and raw.lstrip()[:15].lower().startswith((b"<!doctype", b"<html"))):
        title, text = _page_text(_decode(raw), final)
        if len(text) < 300:
            return {"ok": False, "msg": "Auf der Seite steht kaum Text (vielleicht nur mit Anmeldung oder JavaScript lesbar)."}
        return _store_file(text.encode("utf-8"), f"{(title or host)[:150]} · {host}", "text/plain", origin, learn, url, ".txt")
    # Datei-Link (PDF, Word, Bild, Audio ...): Dateiname aus der Antwort oder der Adresse
    m = _re.search(r"filename\*?=(?:UTF-8'')?\"?([^\";]+)", cdisp, _re.I)
    name = unquote(m.group(1)) if m else (hint or unquote(Path(urlsplit(final).path).name or ""))
    ext = Path(name).suffix.lower() or (_mimetypes.guess_extension(ctype) or "")
    if ext in BLOCK_EXT:
        return {"ok": False, "msg": f"Programme ({ext}) nimmt Jarvis nicht an."}
    name = Path(name).name or f"{host}{ext}"
    if not Path(name).suffix and ext:
        name += ext
    return _store_file(raw, name, ctype or _mimetypes.guess_type(name)[0] or "application/octet-stream", origin, learn, url, ext)


@app.post("/j/files/url")
async def files_url(request: Request):
    """Link wie ein Dokument einlesen: Webseite (Haupttext), Datei-Link (PDF, Word, Bild ...) oder Video (mit Gemini)."""
    try:
        data = await request.json()
        url = str(data.get("url", ""))[:2000]
        learn = 1 if str(data.get("learn", "0")).lower() in ("1", "true", "ja") else 0
    except Exception:
        return JSONResponse({"detail": "Kein gueltiges JSON"}, status_code=400)
    r = await link_add(url, learn, str(data.get("origin") or "link"))
    if r.get("ok"):
        event(f"Link eingelesen: {r.get('name')}")
    return JSONResponse(r, status_code=200 if r.get("ok") else 422)


# ---------------- Dokument-Fenster: Beschreibung, Fragen, Gedaechtnis an/aus ----------------
_DOC_DETAILS_PROMPT = (
    "Du bist Jarvis. Beschreibe dieses Dokument auf Deutsch für deinen Besitzer, klar und knapp, in genau diesen Abschnitten:\n"
    "## Was ist das?\n(Art des Dokuments, von wem, an wen, Datum – soweit erkennbar, 1–2 Sätze)\n"
    "## Zusammenfassung\n(3–6 Sätze, worum es geht)\n"
    "## Wichtigste Punkte\n(Stichpunkte mit „- “)\n"
    "## Daten, Fristen, Beträge\n(Stichpunkte; „Keine“ wenn nichts drinsteht)\n"
    "## Was ist zu tun?\n(konkrete Aufgaben für den Besitzer oder „Nichts“)\n"
    "Erfinde nichts, was nicht im Dokument steht.")
DOC_FULL_CHARS = 60000


def _doc_pick(text: str, q: str, n: int = 10) -> str:
    """Lange Dokumente: Anfang + die Abschnitte mit den meisten Worttreffern zur Frage."""
    if len(text) <= DOC_FULL_CHARS:
        return text
    ch = _chunks(text)
    words = {w for w in _re.findall(r"\w{3,}", q.lower())}
    scored = sorted(range(1, len(ch)), key=lambda i: -sum(ch[i].lower().count(w) for w in words))[:n - 1]
    return "\n[…]\n".join(ch[i] for i in sorted([0, *scored]))


def _doc_view(f: dict) -> dict:
    out = {k: f.get(k) for k in ("id", "ts", "name", "mime", "size", "status", "how", "summary", "chars", "origin", "learned", "url")}
    if f.get("id") in _file_steps:
        out["step"] = _file_steps[f["id"]]
    return out


@app.get("/j/files/{fid}")
async def files_one(fid: int):
    f = _q("SELECT * FROM files WHERE id=?", (fid,), one=True)
    if not f:
        return JSONResponse({"detail": "Nicht gefunden"}, status_code=404)
    try:
        details = _file_details_path(f).read_text(encoding="utf-8")
    except OSError:
        details = ""
    facts = (_q("SELECT COUNT(*) AS n FROM facts WHERE ref LIKE ?", (f"file:{fid}#%",), one=True) or {}).get("n", 0)
    return JSONResponse({**_doc_view(f), "details": details, "facts": facts,
                         "image": Path(f["path"]).suffix.lower() in IMG_EXT}, headers={"Cache-Control": "no-store"})


@app.post("/j/files/{fid}/details")
async def files_details(fid: int, request: Request):
    """Ausfuehrliche Beschreibung des Dokuments (einmal erzeugt, danach gespeichert)."""
    f = _q("SELECT * FROM files WHERE id=?", (fid,), one=True)
    if not f:
        return JSONResponse({"detail": "Nicht gefunden"}, status_code=404)
    try:
        fresh = bool((await request.json()).get("fresh"))
    except Exception:
        fresh = False
    dp = _file_details_path(f)
    if not fresh:
        try:
            return JSONResponse({"ok": True, "text": dp.read_text(encoding="utf-8"), "cached": True})
        except OSError:
            pass
    text = await _file_text(f)
    if not text:
        return JSONResponse({"ok": False, "text": "", "msg": "Aus dieser Datei konnte ich keinen Text lesen."})
    r = await ai_chat([{"role": "system", "content": _DOC_DETAILS_PROMPT},
                       {"role": "user", "content": f"Datei: {f['name']}\n\n{_doc_pick(text, '', 12)[:DOC_FULL_CHARS]}"}],
                      max_tokens=900, temperature=0.2, timeout=80)
    out = (r.get("text") or "").strip()
    if not out:
        return JSONResponse({"ok": False, "text": "", "msg": "Keine KI erreichbar. Bitte später nochmal versuchen."})
    try:
        dp.write_text(out, encoding="utf-8")
    except OSError:
        pass
    return JSONResponse({"ok": True, "text": out, "source": _PROV_NAMES.get(r.get("provider", ""), "lokal")})


@app.post("/j/files/{fid}/ask")
async def files_ask(fid: int, request: Request):
    """Frage zum Dokument; Antwort nur aus dem Dokument (plus kurzem Gespraechsverlauf)."""
    f = _q("SELECT * FROM files WHERE id=?", (fid,), one=True)
    if not f:
        return JSONResponse({"detail": "Nicht gefunden"}, status_code=404)
    try:
        data = await request.json()
        q = str(data.get("q", "")).strip()[:1500]
        hist = [h for h in (data.get("history") or [])[-8:] if isinstance(h, dict)]
    except Exception:
        return JSONResponse({"detail": "Kein gueltiges JSON"}, status_code=400)
    if not q:
        return JSONResponse({"ok": False, "text": "Bitte eine Frage eingeben."})
    text = await _file_text(f)
    if not text:
        return JSONResponse({"ok": False, "text": "Aus dieser Datei konnte ich keinen Text lesen."})
    msgs = [{"role": "system", "content": (
        "Du bist Jarvis. Beantworte Fragen zu dem folgenden Dokument auf Deutsch, knapp und genau. Stütze dich nur auf das Dokument; "
        "steht etwas nicht drin, sag das ehrlich. Zitiere wichtige Stellen wörtlich in Anführungszeichen.\n\n"
        f"Dokument „{f['name']}“:\n{_doc_pick(text, q)}")}]
    for h in hist:
        role = "assistant" if h.get("role") == "assistant" else "user"
        msgs.append({"role": role, "content": str(h.get("content", ""))[:2000]})
    msgs.append({"role": "user", "content": q})
    r = await ai_chat(msgs, max_tokens=700, temperature=0.2, timeout=80)
    out = (r.get("text") or "").strip()
    return JSONResponse({"ok": bool(out), "text": out or "Keine KI erreichbar. Bitte später nochmal versuchen.",
                         "source": _PROV_NAMES.get(r.get("provider", ""), "lokal") if out else ""})


@app.post("/j/files/{fid}/learn")
async def files_learn(fid: int, request: Request):
    """Dokument ins Gedaechtnis aufnehmen (on) oder wieder herausnehmen (off). Die Datei selbst bleibt."""
    f = _q("SELECT * FROM files WHERE id=?", (fid,), one=True)
    if not f:
        return JSONResponse({"detail": "Nicht gefunden"}, status_code=404)
    try:
        on = bool((await request.json()).get("on", True))
    except Exception:
        on = True
    if not on:
        _file_forget(fid)
        event(f"Dokument aus dem Gedächtnis genommen: {f['name']}")
        return JSONResponse({"ok": True, "learned": 0, "facts": 0})
    text = await _file_text(f)
    if not text:
        return JSONResponse({"ok": False, "msg": "Aus dieser Datei konnte ich keinen Text lesen."})
    n = _file_learn(f, text, f.get("summary") or text[:300])
    n += await _file_facts(f, text) or 0
    event(f"Dokument gelernt: {f['name']} ({n} Einträge)")
    return JSONResponse({"ok": True, "learned": 1, "facts": n})


@app.get("/doc")
async def doc_page() -> FileResponse:
    """Dokument-Fenster (eigene schlanke Seite: im HUD als Einblendung, vom Mini-Kreis als eigenes Fenster)."""
    return FileResponse(ASSETS / "doc.html", headers={"Cache-Control": "no-store"})


# ---------------- Ordner-Abgleich (nur am PC: neue Dateien eines Ordners an den Server) ----------------
SYNC_FILE = DATA_DIR / "sync.json"
_sync_state: dict = {"last": 0.0, "sent": 0, "error": "", "running": False}
_sync_wake = asyncio.Event()


def _sync_cfg() -> dict:
    try:
        d = _json.loads(SYNC_FILE.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except Exception:  # noqa: BLE001
        return {}


def _sync_scan(folder: Path) -> list[tuple[str, Path, int, float]]:
    out = []
    base = len(folder.parts)
    for root, dirs, files in os.walk(folder):
        dirs[:] = [d for d in dirs if not d.startswith(".") and len(Path(root).parts) - base < 5]
        for fn in files:
            p = Path(root) / fn
            if fn.startswith(".") or fn.startswith("~$") or p.suffix.lower() not in DOC_EXT or p.suffix.lower() in MEDIA_EXT:
                continue
            try:
                st = p.stat()
            except OSError:
                continue
            if 0 < st.st_size <= MAX_FILE:
                out.append((str(p.relative_to(folder)), p, st.st_size, st.st_mtime))
        if len(out) > 20000:
            break
    return out


async def sync_once() -> dict:
    cfg = _sync_cfg()
    folder = Path(cfg.get("folder") or "")
    if not cfg.get("on") or not cfg.get("folder") or not folder.is_dir():
        _sync_state["error"] = "" if not cfg.get("on") else "Ordner nicht gefunden"
        return _sync_state
    seen_file = DATA_DIR / "sync_seen.json"
    try:
        seen = _json.loads(seen_file.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        seen = {}
    files = await asyncio.to_thread(_sync_scan, folder)
    key = str(folder)
    if seen.get("_folder") != key:  # neuer Ordner: vorhandene Dateien nur einlesen, wenn gewuenscht
        seen = {"_folder": key}
        if not cfg.get("existing"):
            for rel, _p, size, mt in files:
                seen[rel] = [size, mt]
            seen_file.write_text(_json.dumps(seen), encoding="utf-8")
            _sync_state.update(last=time.time(), error="")
            return _sync_state
    todo = [(rel, p, size, mt) for rel, p, size, mt in files if seen.get(rel) != [size, mt]][:20]
    _sync_state.update(running=True, error="")
    try:
        async with httpx.AsyncClient(timeout=120.0, verify=_backend_verify()) as c:
            for rel, p, size, mt in todo:
                raw = await asyncio.to_thread(p.read_bytes)
                r = await c.post(PREFS_UPSTREAM + "/j/files", headers=_auth_headers(),
                                 files={"file": (p.name, raw, _mimetypes.guess_type(p.name)[0] or "application/octet-stream")},
                                 data={"note": "", "origin": "ordner"})
                if r.status_code in (200, 413, 415):
                    seen[rel] = [size, mt]
                    _sync_state["sent"] += 1 if r.status_code == 200 else 0
                else:
                    _sync_state["error"] = f"Server antwortet {r.status_code}"
                    break
    except httpx.HTTPError as exc:
        _sync_state["error"] = f"Server nicht erreichbar: {exc}"
    finally:
        _sync_state["running"] = False
        seen_file.write_text(_json.dumps(seen), encoding="utf-8")
        _sync_state["last"] = time.time()
    return _sync_state


async def _sync_loop() -> None:
    await asyncio.sleep(20)
    while True:
        try:
            await sync_once()
        except Exception as exc:  # noqa: BLE001
            _sync_state["error"] = str(exc)[:200]
        _sync_wake.clear()
        try:
            await asyncio.wait_for(_sync_wake.wait(), 300)
        except asyncio.TimeoutError:
            pass


@app.api_route("/local/sync", methods=["GET", "POST"])
async def local_sync(request: Request):
    bad = _local_only(request)
    if bad:
        return bad
    if request.method == "POST":
        try:
            d = await request.json()
        except Exception:
            return JSONResponse({"detail": "Kein gueltiges JSON"}, status_code=400)
        cfg = {"folder": str(d.get("folder", "")).strip()[:500], "on": bool(d.get("on")), "existing": bool(d.get("existing"))}
        if cfg["on"] and not Path(cfg["folder"]).is_dir():
            return JSONResponse({"ok": False, "msg": "Ordner nicht gefunden."})
        SYNC_FILE.parent.mkdir(parents=True, exist_ok=True)
        SYNC_FILE.write_text(_json.dumps(cfg, ensure_ascii=False), encoding="utf-8")
        _sync_wake.set()
    home = Path.home()
    hints = [str(p) for p in (home / "OneDrive", home / "Google Drive", home / "My Drive", Path("G:/Meine Ablage"), home / "Documents", home / "Pictures")
             if p.is_dir()]
    return JSONResponse({"ok": True, **_sync_cfg(), "state": _sync_state, "hints": hints})


# ---------------- Vorschlaege (alles, was Jarvis von sich aus anbietet; ausgefuehrt erst nach OK) ----------------
def _suggest(kind: str, key: str, title: str, text: str, data: dict) -> int | None:
    if _q("SELECT id FROM suggestions WHERE key=?", (key,), one=True):
        return None
    sid = _q("INSERT INTO suggestions(ts, kind, title, text, data, key) VALUES(?, ?, ?, ?, ?, ?)",
             (time.time(), kind, title[:300], text[:2000], _json.dumps(data, ensure_ascii=False), key[:300]))
    emit("suggestions", {"id": sid, "title": title})
    return sid


async def _suggest_run(sg: dict) -> str:
    d = _json.loads(sg["data"] or "{}")
    k = sg["kind"]
    if k == "termin":
        if await cal_target_for(d.get("title", "")):
            name = await cal_insert(d)
            return f"Termin eingetragen in „{name}“: {d['title']}."
        try:
            due = _dt.datetime.fromisoformat(d["start"]).replace(tzinfo=_tz()).timestamp()
        except (KeyError, ValueError):
            due = None
        note_add("task", d.get("title", "Termin"), due)
        return f"Kein beschreibbarer Kalender verbunden, daher als Aufgabe notiert: {d.get('title')}."
    if k == "mail_move":
        await asyncio.to_thread(_mail_move_sync, d["uid"], d.get("msgid", ""), d["action"], d.get("label", ""))
        _mail_cache["t"] = 0.0
        _mail_rule_count(d["addr"], d["action"], d.get("label", ""))
        return "Mail " + ("archiviert." if d["action"] == "archive" else f"nach „{d.get('label')}“ verschoben.")
    if k == "mail_rule":
        _q("UPDATE mail_rules SET active=1 WHERE addr=? AND action=? AND label=?", (d["addr"], d["action"], d.get("label", "")))
        return f"Regel aktiv: Mails von {d['addr']} erledige ich künftig selbst."
    if k == "ha_auto":
        await ha_auto_create(d["config"])
        return f"Automation „{d['config'].get('alias')}“ ist in Home Assistant angelegt."
    return "Erledigt."


@app.get("/j/suggestions")
async def suggestions(status: str = "neu", limit: int = 50):
    rows = _q("SELECT id, ts, kind, title, text, status, result FROM suggestions WHERE status=? ORDER BY ts DESC LIMIT ?",
              (status, max(1, min(200, limit))))
    n = (_q("SELECT COUNT(*) AS n FROM suggestions WHERE status='neu'", one=True) or {}).get("n", 0)
    return JSONResponse({"suggestions": rows, "open": n}, headers={"Cache-Control": "no-store"})


@app.post("/j/suggestions/{sid}")
async def suggestion_answer(sid: int, request: Request):
    try:
        accept = bool((await request.json()).get("accept"))
    except Exception:
        return JSONResponse({"detail": "Kein gueltiges JSON"}, status_code=400)
    sg = _q("SELECT * FROM suggestions WHERE id=?", (sid,), one=True)
    if not sg or sg["status"] != "neu":
        return JSONResponse({"ok": False, "say": "Dieser Vorschlag ist schon erledigt."})
    if not accept:
        _q("UPDATE suggestions SET status='abgelehnt' WHERE id=?", (sid,))
        if sg["kind"] == "mail_move":
            d = _json.loads(sg["data"] or "{}")
            _q("UPDATE mail_rules SET n=0 WHERE addr=? AND action=?", (d.get("addr", ""), d.get("action", "")))
        return JSONResponse({"ok": True, "say": f"Verstanden, {USER_TITLE}."})
    try:
        say = await _suggest_run(sg)
        _q("UPDATE suggestions SET status='angenommen', result=? WHERE id=?", (say, sid))
        return JSONResponse({"ok": True, "say": say})
    except Exception as exc:  # noqa: BLE001
        _q("UPDATE suggestions SET result=? WHERE id=?", (str(exc)[:300], sid))
        return JSONResponse({"ok": False, "say": f"Das hat nicht geklappt: {exc}"})


# ---------------- Mail-Waechter ----------------
_mw: dict = {"t": 0.0, "error": "", "checked": 0}


def _mail_parse(raw: bytes, uid: str) -> dict:
    msg = _email.message_from_bytes(raw)
    fname, faddr = _parseaddr(_hdr(msg.get("From")))
    try:
        ts = _parsedate(msg.get("Date")).timestamp()
    except Exception:  # noqa: BLE001
        ts = time.time()
    return {"uid": uid, "from": fname or faddr, "addr": (faddr or "").lower(), "subject": _hdr(msg.get("Subject")) or "(ohne Betreff)",
            "ts": ts, "message_id": msg.get("Message-ID", ""), "list": bool(msg.get("List-Unsubscribe") or msg.get("List-Id")),
            "text": _mail_text(msg)}


def _mail_new_sync(after: int | None, limit: int = 10) -> tuple[list[dict], int]:
    m = _imap()
    try:
        m.select("INBOX", readonly=True)
        _, d = m.uid("search", None, "ALL" if after is None else f"UID {after + 1}:*")
        uids = sorted(int(x) for x in (d[0].split() if d and d[0] else []))
        if after is None:  # erster Lauf: nur merken, wo wir stehen
            return [], (uids[-1] if uids else 0)
        uids = [u for u in uids if u > after]
        out = []
        for u in uids[:limit]:
            _, data = m.uid("fetch", str(u).encode(), "(BODY.PEEK[])")
            raw = next((p[1] for p in data if isinstance(p, tuple)), None)
            if raw:
                out.append(_mail_parse(raw, str(u)))
        return out, (uids[min(limit, len(uids)) - 1] if uids else after)
    finally:
        try:
            m.logout()
        except Exception:  # noqa: BLE001
            pass


def _imap_q(s: str) -> str:
    return '"' + s.replace("\\", "").replace('"', "") + '"'


def _mail_move_sync(uid: str, msgid: str, action: str, label: str = "") -> None:
    m = _imap()
    try:
        m.select("INBOX")
        if msgid:
            _, d = m.uid("search", None, "HEADER", "Message-ID", _imap_q(msgid))
            found = d[0].split() if d and d[0] else []
            if found:
                uid = found[0].decode()
            else:
                raise RuntimeError("Die Mail liegt nicht mehr im Posteingang.")
        if action == "label" and label:
            try:
                m.create(_imap_q(label))
            except Exception:  # noqa: BLE001
                pass
            typ, _ = m.uid("COPY", uid, _imap_q(label))
            if typ != "OK":
                raise RuntimeError(f"Label „{label}“ ließ sich nicht setzen.")
        typ, _ = m.uid("STORE", uid, "-X-GM-LABELS", "(\\Inbox)")
        if typ != "OK":
            raise RuntimeError("Mail ließ sich nicht aus dem Posteingang nehmen.")
    finally:
        try:
            m.logout()
        except Exception:  # noqa: BLE001
            pass


def _mail_rule_count(addr: str, action: str, label: str) -> None:
    _q("INSERT INTO mail_rules(addr, action, label, n) VALUES(?, ?, ?, 1) ON CONFLICT(addr, action, label) DO UPDATE SET n=n+1",
       (addr, action, label))
    r = _q("SELECT * FROM mail_rules WHERE addr=? AND action=? AND label=?", (addr, action, label), one=True)
    if r and r["n"] >= 3 and not r["active"]:
        verb = "archivieren" if action == "archive" else f"nach „{label}“ verschieben"
        _suggest("mail_rule", f"rule:{addr}:{action}:{label}", f"Regel: Mails von {addr} künftig automatisch {verb}?",
                 f"Du hast {r['n']} Mails dieses Absenders so einsortiert. Die Regel führt Jarvis selbst aus (Mail-Wächter).",
                 {"addr": addr, "action": action, "label": label})


_MW_SYS = ("Du sortierst die Mails eines Nutzers. Heute ist {today}. Antworte nur als JSON: "
           '{{"wichtig":true|false,"kurz":"ein Satz, worum es geht","termin":null|{{"titel":"…","start":"JJJJ-MM-TTTHH:MM",'
           '"ende":"JJJJ-MM-TTTHH:MM","ganztag":false,"ort":""}},"aktion":"behalten|archivieren|label","label":""}}. '
           "Wichtig sind: persönliche Mails echter Menschen, die eine Antwort oder Handlung brauchen, Rechnungen und Fristen, "
           "Sicherheitswarnungen, Ausfälle. Nicht wichtig: Werbung, Newsletter, automatische Benachrichtigungen. "
           "Termin nur, wenn die Mail einen konkreten Termin nennt oder bestätigt. aktion=archivieren für erledigte Info-Mails, "
           "Werbung und Newsletter; aktion=label (mit kurzem Label wie Rechnungen, Bestellungen, Reisen) für Mails, die aufbewahrt "
           "werden sollten; sonst behalten.")


async def _mail_classify(m: dict) -> dict:
    today = _dt.datetime.now(_tz()).strftime("%A, %d.%m.%Y %H:%M")
    body = f"Von: {m['from']} <{m['addr']}>\nBetreff: {m['subject']}\nVerteiler: {'ja' if m['list'] else 'nein'}\n\n{m['text'][:3500]}"
    r = await ai_chat([{"role": "system", "content": _MW_SYS.format(today=today)}, {"role": "user", "content": body}],
                      max_tokens=300, temperature=0.1, json_mode=True, timeout=60)
    return _ai_json(r.get("text", "")) or {}


async def mail_watch_once() -> int:
    s = _secrets_load()
    if not _gmail_ready() or not _flag(s, "mail_watch", True):
        return 0
    last = _kv_get("mw_uid")
    mails, mx = await asyncio.to_thread(_mail_new_sync, last, 10)
    auto_ok = _flag(s, "mem_auto_accept", False)
    for m in mails:
        rule = _q("SELECT * FROM mail_rules WHERE addr=? AND active=1", (m["addr"],), one=True)
        if rule:
            try:
                await asyncio.to_thread(_mail_move_sync, m["uid"], m["message_id"], rule["action"], rule["label"])
                event(f"Mail-Regel: {m['addr']} -> {rule['action']} {rule['label']}")
            except Exception as exc:  # noqa: BLE001
                print(f"Mail-Regel: {exc}", flush=True)
            continue
        c = await _mail_classify(m)
        who = m["from"] or m["addr"]
        if c.get("wichtig"):
            announce(f"Wichtige Mail von {who}: {c.get('kurz') or m['subject']}", "info", push_too=True, source="Mail")
            fact_add(f"Mail von {who} ({_dt.datetime.fromtimestamp(m['ts'], _tz()).strftime('%d.%m.%Y')}), Betreff „{m['subject']}“: {c.get('kurz', '')}",
                     "mail", "Gmail", f"mail:{m['message_id'] or m['uid']}", "ok" if auto_ok else "neu", m["ts"], unique_ref=True)
        t = c.get("termin")
        if isinstance(t, dict) and t.get("start") and _re.match(r"\d{4}-\d{2}-\d{2}", str(t["start"])):
            start = str(t["start"])[:16]
            end = str(t.get("ende") or "")[:16]
            if not _re.match(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}", end):
                try:
                    end = (_dt.datetime.fromisoformat(start) + _dt.timedelta(hours=1)).isoformat(timespec="minutes")
                except ValueError:
                    end = start
            title = str(t.get("titel") or m["subject"])[:150]
            try:
                when = _dt.datetime.fromisoformat(start).strftime("%d.%m.%Y" + ("" if t.get("ganztag") else " %H:%M"))
            except ValueError:
                when = start
            _suggest("termin", f"termin:{m['message_id'] or m['uid']}", f"Termin eintragen: {title}, {when}",
                     f"Aus der Mail von {who}, Betreff „{m['subject']}“.",
                     {"title": title, "start": start + ":00" if len(start) == 16 else start, "end": end + ":00" if len(end) == 16 else end,
                      "allday": bool(t.get("ganztag")), "location": str(t.get("ort") or "")[:200]})
        act = c.get("aktion")
        if act in ("archivieren", "label") and not c.get("wichtig"):
            label = _re.sub(r"[^\wäöüÄÖÜß /&-]", "", str(c.get("label") or ""))[:40].strip()
            action = "label" if act == "label" and label else "archive"
            verb = "archivieren" if action == "archive" else f"nach „{label}“ verschieben"
            _suggest("mail_move", f"move:{m['message_id'] or m['uid']}", f"Mail von {who} {verb}?",
                     f"Betreff „{m['subject']}“. {c.get('kurz', '')}",
                     {"uid": m["uid"], "msgid": m["message_id"], "addr": m["addr"], "action": action, "label": label})
    _kv_set("mw_uid", mx)
    _mw.update(t=time.time(), error="", checked=_mw["checked"] + len(mails))
    if mails:
        _mail_cache["t"] = 0.0
    return len(mails)


async def _mail_watch_loop() -> None:
    await asyncio.sleep(60)
    while True:
        try:
            await mail_watch_once()
        except Exception as exc:  # noqa: BLE001
            _mw.update(t=time.time(), error=str(exc)[:200])
        await asyncio.sleep(300)


# ---------------- Home Assistant: Aufgabenliste abgleichen ----------------
_todo: dict = {"t": 0.0, "error": "", "n": 0}


async def _todo_items(ent: str) -> list[dict]:
    r = await ha_req("POST", "services/todo/get_items?return_response", {"entity_id": ent})
    resp = (r or {}).get("service_response") or {}
    return [i for i in (resp.get(ent) or {}).get("items", []) if i.get("uid")]


def _todo_due(it: dict) -> float | None:
    v = it.get("due")
    if not v:
        return None
    try:
        if len(v) == 10:
            return _dt.datetime.fromisoformat(v + "T09:00").replace(tzinfo=_tz()).timestamp()
        d = _dt.datetime.fromisoformat(v)
        return (d if d.tzinfo else d.replace(tzinfo=_tz())).timestamp()
    except ValueError:
        return None


async def ha_todo_sync() -> dict:
    s = _secrets_load()
    ent = (s.get("ha_todo") or "").strip()
    if not ent or not _ha_ready(s):
        return _todo
    t0 = time.time()
    last = float(_kv_get("ha_todo_t", 0) or 0)
    snap = _kv_get("ha_todo_snap", {}) or {}
    if _kv_get("ha_todo_ent") != ent:
        snap, last = {}, 0.0
        _q("UPDATE notes SET ha_uid=NULL")
    items = await _todo_items(ent)
    ha = {i["uid"]: i for i in items}
    notes = _q("SELECT * FROM notes WHERE kind='task'")
    by_uid = {n["ha_uid"]: n for n in notes if n.get("ha_uid") and n["ha_uid"] != "-"}
    changed = False
    svc = "services/todo/"
    for uid, it in ha.items():
        n = by_uid.get(uid)
        done = it.get("status") == "completed"
        if not n:
            if uid in snap:  # in Jarvis geloescht -> auch in HA loeschen
                await ha_req("POST", svc + "remove_item", {"entity_id": ent, "item": [uid]})
                continue
            if done:
                continue
            nid = _q("INSERT INTO notes(ts, kind, text, due, done, updated, ha_uid) VALUES(?, 'task', ?, ?, 0, ?, ?)",
                     (t0, it.get("summary", "")[:2000], _todo_due(it), t0, uid))
            _note_sync_item(nid)
            changed = True
            continue
        prev = snap.get(uid)
        ha_changed = prev is None or prev.get("s") != it.get("summary") or prev.get("st") != it.get("status")
        j_changed = (n.get("updated") or 0) > last
        if j_changed:
            body = {"entity_id": ent, "item": uid, "status": "completed" if n["done"] else "needs_action"}
            if n["text"] != it.get("summary"):
                body["rename"] = n["text"][:250]
            await ha_req("POST", svc + "update_item", body)
        elif ha_changed:
            _q("UPDATE notes SET text=?, done=?, due=COALESCE(?, due), updated=? WHERE id=?",
               (it.get("summary", n["text"])[:2000], int(done), _todo_due(it), t0, n["id"]))
            _note_sync_item(n["id"])
            changed = True
    for uid, n in by_uid.items():
        if uid not in ha and uid in snap:  # in HA geloescht
            _q("UPDATE notes SET done=1 WHERE id=?", (n["id"],))
            _note_sync_item(n["id"])
            _q("DELETE FROM notes WHERE id=?", (n["id"],))
            changed = True
    new = [n for n in notes if not n.get("ha_uid") and not n["done"]]
    for n in new[:30]:
        body = {"entity_id": ent, "item": n["text"][:250]}
        if n["due"]:
            body["due_datetime"] = _dt.datetime.fromtimestamp(n["due"], _tz()).strftime("%Y-%m-%d %H:%M:%S")
        try:
            await ha_req("POST", svc + "add_item", body)
        except Exception:  # noqa: BLE001
            body.pop("due_datetime", None)
            await ha_req("POST", svc + "add_item", body)
    if new:
        items = await _todo_items(ent)
        known = {n["ha_uid"] for n in _q("SELECT ha_uid FROM notes WHERE ha_uid IS NOT NULL")}
        for n in new[:30]:
            it = next((i for i in items if i["uid"] not in known and i.get("summary") == n["text"][:250]), None)
            _q("UPDATE notes SET ha_uid=? WHERE id=?", (it["uid"] if it else "-", n["id"]))
            if it:
                known.add(it["uid"])
    mapped = {n["ha_uid"] for n in _q("SELECT ha_uid FROM notes WHERE ha_uid IS NOT NULL AND ha_uid!='-'")}
    snap = {i["uid"]: {"s": i.get("summary"), "st": i.get("status")} for i in items if i["uid"] in mapped}  # nur verknuepfte
    _kv_set("ha_todo_snap", snap)
    _kv_set("ha_todo_t", t0)
    _kv_set("ha_todo_ent", ent)
    if changed:
        emit("notes", {"sync": True})
    _todo.update(t=time.time(), error="", n=len(items))
    return _todo


async def _todo_loop() -> None:
    await asyncio.sleep(25)
    while True:
        try:
            await ha_todo_sync()
        except Exception as exc:  # noqa: BLE001
            _todo.update(t=time.time(), error=str(exc)[:200])
        await asyncio.sleep(60)


# ---------------- Home Assistant: Automationen vorschlagen und anlegen ----------------
_HA_AUTO_DOMAINS = {"light", "switch", "cover", "fan", "climate", "media_player", "input_boolean"}
_SVC = {("cover", "open"): "open_cover", ("cover", "closed"): "close_cover", ("climate", "off"): "turn_off",
        ("media_player", "off"): "turn_off", ("media_player", "on"): "turn_on"}


async def ha_auto_create(cfg: dict) -> None:
    aid = str(cfg.get("id") or "jarvis_" + _secrets.token_hex(5))
    aid = _re.sub(r"[^a-zA-Z0-9_]", "_", aid)[:60]
    cfg = {**cfg, "id": aid}
    await ha_req("POST", f"config/automation/config/{aid}", cfg)


def _auto_config(ent: str, name: str, state: str, minute: int, daytype: str) -> dict:
    dom = ent.split(".")[0]
    service = _SVC.get((dom, state)) or ("turn_on" if state == "on" else "turn_off")
    hhmm = f"{minute // 60:02d}:{minute % 60:02d}"
    word = {"on": "an", "off": "aus", "open": "öffnen", "closed": "schließen"}[state]
    cond = []
    if daytype == "werktags":
        cond = [{"condition": "time", "weekday": ["mon", "tue", "wed", "thu", "fri"]}]
    elif daytype == "wochenende":
        cond = [{"condition": "time", "weekday": ["sat", "sun"]}]
    return {"id": "jarvis_" + _secrets.token_hex(5), "alias": f"Jarvis: {name} {word} um {hhmm}" + ("" if daytype == "täglich" else f" ({daytype})"),
            "description": "Von Jarvis vorgeschlagen (wiederkehrendes Muster im Logbuch).", "mode": "single",
            "trigger": [{"platform": "time", "at": hhmm + ":00"}], "condition": cond,
            "action": [{"service": f"{dom}.{service}", "target": {"entity_id": ent}}]}


def _auto_patterns(entries: list[dict], days: int, now: _dt.datetime) -> list[dict]:
    groups: dict[tuple, list] = {}
    for e in entries:
        ent, st = e.get("entity_id") or "", e.get("state")
        if ent.split(".")[0] not in _HA_AUTO_DOMAINS or st not in ("on", "off", "open", "closed"):
            continue
        if (e.get("context_domain") == "automation" or str(e.get("context_entity_id", "")).startswith(("automation.", "script."))
                or e.get("context_event_type") == "automation_triggered"):
            continue
        try:
            t = _dt.datetime.fromisoformat(str(e["when"]).replace("Z", "+00:00")).astimezone(_tz())
        except (KeyError, ValueError):
            continue
        groups.setdefault((ent, st, e.get("name") or ent), []).append(t)
    out = []
    for (ent, st, name), ts in groups.items():
        for daytype, pick, need in (("täglich", lambda d: True, max(5, int(days * 0.6))),
                                    ("werktags", lambda d: d.weekday() < 5, max(4, int(days * 5 / 7 * 0.6))),
                                    ("wochenende", lambda d: d.weekday() >= 5, max(3, int(days * 2 / 7 * 0.7)))):
            sel = [t for t in ts if pick(t)]
            best = None
            for t in sel:
                c = t.hour * 60 + t.minute
                near = [x for x in sel if abs((x.hour * 60 + x.minute) - c) <= 25]
                n_days = len({x.date() for x in near})
                if n_days >= need and (best is None or n_days > best[0]):
                    mins = sorted(x.hour * 60 + x.minute for x in near)
                    best = (n_days, mins[len(mins) // 2])
            if best:
                m5 = int(round(best[1] / 5) * 5) % 1440
                out.append({"entity": ent, "name": name, "state": st, "daytype": daytype, "minute": m5, "days": best[0]})
                break
    return sorted(out, key=lambda x: -x["days"])


async def ha_auto_analyze(days: int = 14) -> int:
    s = _secrets_load()
    if not _ha_ready(s) or not _flag(s, "ha_suggest", True):
        return 0
    end = _dt.datetime.now(_dt.timezone.utc)
    start = end - _dt.timedelta(days=days)
    entries = await ha_req("GET", f"logbook/{_urlquote(start.isoformat(timespec='seconds'))}?end_time={_urlquote(end.isoformat(timespec='seconds'))}", timeout=90)
    n = 0
    for p in _auto_patterns(entries or [], days, _dt.datetime.now(_tz())):
        hhmm = f"{p['minute'] // 60:02d}:{p['minute'] % 60:02d}"
        key = f"auto:{p['entity']}:{p['state']}:{p['daytype']}:{p['minute'] // 30}"
        cfg = _auto_config(p["entity"], p["name"], p["state"], p["minute"], p["daytype"])
        word = {"on": "eingeschaltet", "off": "ausgeschaltet", "open": "geöffnet", "closed": "geschlossen"}[p["state"]]
        if _suggest("ha_auto", key, f"Automation anlegen: {p['name']} {p['daytype']} um {hhmm} {word}?",
                    f"„{p['name']}“ wurde an {p['days']} Tagen der letzten {days} Tage gegen {hhmm} von Hand {word}. "
                    f"Jarvis kann das als Automation in Home Assistant anlegen.", {"config": cfg}):
            n += 1
        if n >= 3:
            break
    _kv_set("ha_auto_last", _dt.datetime.now(_tz()).date().isoformat())
    return n


async def _ha_auto_loop() -> None:
    await asyncio.sleep(120)
    while True:
        try:
            now = _dt.datetime.now(_tz())
            if now.hour >= 4 and _kv_get("ha_auto_last") != now.date().isoformat():
                await ha_auto_analyze()
        except Exception as exc:  # noqa: BLE001
            print(f"HA-Automationen: {exc}", flush=True)
            _kv_set("ha_auto_last", _dt.datetime.now(_tz()).date().isoformat())
        await asyncio.sleep(1800)


@app.post("/j/ha/todo-sync")
async def ha_todo_now():
    if not (_secrets_load().get("ha_todo") or "").strip():
        return JSONResponse({"ok": False, "msg": "Keine Aufgabenliste eingetragen (todo.…)."})
    try:
        r = await ha_todo_sync()
        return JSONResponse({"ok": True, "msg": f"Abgeglichen, {r['n']} Einträge in der Liste."})
    except Exception as exc:  # noqa: BLE001
        _todo.update(t=time.time(), error=str(exc)[:200])
        return JSONResponse({"ok": False, "msg": f"Abgleich fehlgeschlagen: {exc}"})


@app.post("/j/mail/watch")
async def mail_watch_now():
    if not _gmail_ready():
        return JSONResponse({"ok": False, "msg": "Gmail ist nicht eingerichtet."})
    try:
        n = await mail_watch_once()
        return JSONResponse({"ok": True, "msg": f"{n} neue Mails geprüft." if n else "Keine neuen Mails seit der letzten Prüfung."})
    except Exception as exc:  # noqa: BLE001
        return JSONResponse({"ok": False, "msg": str(exc)[:200]})


@app.post("/j/ha/analyze")
async def ha_analyze_now():
    try:
        n = await ha_auto_analyze()
        return JSONResponse({"ok": True, "msg": f"{n} neue Vorschläge." if n else "Keine neuen Muster gefunden."})
    except Exception as exc:  # noqa: BLE001
        return JSONResponse({"ok": False, "msg": str(exc)[:200]})


_AUTO_SYS = ("Du erstellst Home-Assistant-Automationen als JSON. Nutze nur diese Geräte (entity_id: Name):\n{ents}\n\n"
             "Antworte nur als JSON: {{\"ok\":true,\"alias\":\"kurzer Name\",\"beschreibung\":\"ein Satz, was passiert\","
             "\"config\":{{\"trigger\":[…],\"condition\":[…],\"action\":[…],\"mode\":\"single\"}}}} im klassischen Format "
             "(trigger mit platform, action mit service und target). Ist die Bitte unklar oder fehlt ein Gerät: "
             "{{\"ok\":false,\"frage\":\"Rückfrage auf Deutsch\"}}.")


async def _auto_intent(text: str, low: str, dev: str) -> dict | None:
    if not _re.search(r"\bautomation\b|\bautomatisierung\b", low) or not _re.search(r"\b(erstell\w*|leg\w*|anlegen|mach\w*|bau\w*|richte?\w*|neue)\b", low):
        return None
    if _re.search(r"\b(vorschl\w*|analysier\w*|muster)\b", low):
        n = await ha_auto_analyze()
        return {"handled": True, "say": f"{n} neue Vorschläge liegen in der Kachel „Vorschläge“, {USER_TITLE}." if n else
                f"Ich habe keine neuen wiederkehrenden Muster gefunden, {USER_TITLE}."}
    states = await ha_states()
    if not states:
        return {"handled": True, "say": "Home Assistant ist nicht verbunden."}
    ents = "\n".join(f"{st['entity_id']}: {_ha_name(st)}" for st in states
                     if st["entity_id"].split(".")[0] in HA_TOGGLE | HA_CRITICAL | {"sensor", "binary_sensor", "person", "sun", "scene", "script", "cover", "climate"})[:9000]
    r = await ai_chat([{"role": "system", "content": _AUTO_SYS.format(ents=ents)}, {"role": "user", "content": text}],
                      max_tokens=700, temperature=0.1, json_mode=True, timeout=90)
    d = _ai_json(r.get("text", "")) or {}
    if not d.get("ok"):
        return {"handled": True, "say": d.get("frage") or f"Das konnte ich nicht als Automation umsetzen, {USER_TITLE}."}
    cfg = d.get("config") or {}
    if not isinstance(cfg, dict) or not (cfg.get("trigger") or cfg.get("triggers")) or not (cfg.get("action") or cfg.get("actions")):
        return {"handled": True, "say": "Die Automation war unvollständig. Bitte genauer beschreiben."}
    cfg = {"alias": "Jarvis: " + str(d.get("alias") or "Automation")[:80], "description": str(d.get("beschreibung") or "")[:300], **cfg}
    q = f"Soll ich die Automation „{cfg['alias']}“ anlegen? {cfg['description']}"
    return _ask(dev, "ha_auto", {"config": cfg}, q, q + "\n\n```json\n" + _json.dumps(cfg, ensure_ascii=False, indent=1)[:2500] + "\n```")


# ---------------- GitHub: Merge und Branch aktualisieren (nach OK) ----------------
async def gh_write(method: str, path: str, body: dict | None = None) -> dict:
    tok = _secrets_load().get("github_token")
    if not tok:
        raise RuntimeError("Kein GitHub-Token eingetragen")
    hdr = {"Authorization": f"Bearer {tok}", "Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28", "User-Agent": "JarvisHUD"}
    async with httpx.AsyncClient(timeout=30.0, headers=hdr) as c:
        r = await c.request(method, "https://api.github.com/" + path.lstrip("/"), json=body)
    if r.status_code in (401, 403):
        raise RuntimeError("GitHub verweigert die Aktion. Das Token braucht Schreibrechte (Contents und Pull requests: Read and write).")
    if r.status_code >= 400:
        try:
            msg = r.json().get("message", "")
        except ValueError:
            msg = r.text[:120]
        raise RuntimeError(f"GitHub: {msg or r.status_code}")
    return r.json() if r.content else {}


def _gh_find(n: int, low: str) -> list[tuple[dict, dict]]:
    c = [(r, p) for r in _gh.get("repos", []) for p in r.get("prs", []) if p["number"] == n]
    if len(c) > 1:
        named = [(r, p) for r, p in c if r["name"].split("/")[-1].lower() in low]
        c = named or c
    return c


def gh_ask(dev: str, repo: str, n: int, action: str) -> dict:
    c = [(r, p) for r, p in _gh_find(n, repo.lower()) if r["name"] == repo] or _gh_find(n, "")
    if not c:
        return {"handled": True, "say": f"Ich finde keinen offenen Pull Request {n}, {USER_TITLE}."}
    r, p = c[0]
    short = r["name"].split("/")[-1]
    if action == "merge":
        warn = {"failure": " Achtung: Die Prüfungen sind rot.", "pending": " Die Prüfungen laufen noch."}.get(p.get("checks"), "")
        if p.get("draft"):
            warn += " Er ist noch ein Entwurf."
        return _ask(dev, "gh_merge", {"repo": r["name"], "n": n, "title": p["title"]},
                    f"Pull Request {n} „{p['title']}“ in {short} zusammenführen (Squash)?{warn}")
    return _ask(dev, "gh_update", {"repo": r["name"], "n": n, "title": p["title"]},
                f"Branch von Pull Request {n} „{p['title']}“ in {short} auf den neuesten Stand bringen?")


async def _gh_intent(text: str, low: str, dev: str) -> dict | None:
    m = _re.search(r"\b(?:pull[\s-]?request|pr)\s*(?:nummer\s*|nr\.?\s*|#)?" + _NUMW + r"\b", low)
    if not m:
        return None
    merge = _re.search(r"\b(merge\w*|merg\w*|zusammenführ\w*|zusammenfuehr\w*|führ\w*.*zusammen|fuehr\w*.*zusammen|einspielen)\b", low)
    update = _re.search(r"\b(aktualisier\w*|update\w*|neuesten stand)\b", low)
    if not (merge or update):
        return None
    if not _secrets_load().get("github_token"):
        return {"handled": True, "say": "GitHub ist nicht verbunden."}
    n = int(_num(m.group(1)))
    if not _gh.get("repos"):
        await github_refresh()
    c = _gh_find(n, low)
    if len(c) > 1:
        return {"handled": True, "say": f"Pull Request {n} gibt es in {' und '.join(r['name'].split('/')[-1] for r, _ in c)}. Welches Repository meinen Sie?"}
    return gh_ask(dev, c[0][0]["name"] if c else "", n, "merge" if merge else "update")


@app.post("/j/github/action")
async def github_action(request: Request):
    try:
        d = await request.json()
        repo, n, action = str(d.get("repo", "")), int(d.get("n")), str(d.get("action", ""))
    except Exception:
        return JSONResponse({"detail": "Kein gueltiges JSON"}, status_code=400)
    if action not in ("merge", "update"):
        return JSONResponse({"detail": "Unbekannte Aktion"}, status_code=400)
    return JSONResponse(gh_ask(_device_id(request), repo, n, action))


# Rueckfragen der Phase 3 ausfuehren
_run_pending_p2 = _run_pending


async def _run_pending(p: dict) -> str:
    k, d = p["kind"], p["data"]
    if k == "gh_merge":
        r = await gh_write("PUT", f"repos/{d['repo']}/pulls/{d['n']}/merge", {"merge_method": "squash"})
        _gh["t"] = 0.0
        return f"Zusammengeführt, {USER_TITLE}." if r.get("merged") else f"Nicht zusammengeführt: {r.get('message', '')}"
    if k == "gh_update":
        await gh_write("PUT", f"repos/{d['repo']}/pulls/{d['n']}/update-branch")
        _gh["t"] = 0.0
        return f"Der Branch wird aktualisiert, {USER_TITLE}."
    if k == "ha_auto":
        await ha_auto_create(d["config"])
        return f"Die Automation ist angelegt, {USER_TITLE}."
    if k == "mem_del":
        _q(f"DELETE FROM facts WHERE id IN ({','.join('?' * len(d['ids']))})", tuple(d["ids"]))
        _graph_cache["t"] = 0.0
        return f"Vergessen, {USER_TITLE}."
    return await _run_pending_p2(p)


# ---------------- Server-Verlauf (24 h, 7 Tage gespeichert) und Grenzwerte ----------------
def _mon_limits() -> dict:
    s = _secrets_load()
    out = {}
    for k, d in (("cpu", 90), ("ram", 90), ("disk", 90)):
        try:
            out[k] = max(50, min(99, int(float(s.get(f"mon_{k}") or d))))
        except ValueError:
            out[k] = d
    return out


async def _stats_hist_loop() -> None:
    prev = psutil.cpu_times()
    n = 0
    while True:
        await asyncio.sleep(60)
        try:
            cur = psutil.cpu_times()
            tot = sum(cur) - sum(prev)
            idle = (cur.idle + getattr(cur, "iowait", 0)) - (prev.idle + getattr(prev, "iowait", 0))
            prev = cur
            cpu = max(0.0, min(100.0, 100.0 * (1 - idle / tot))) if tot > 0 else 0.0
            try:
                load = os.getloadavg()[0]
            except (OSError, AttributeError):
                load = 0.0
            _q("INSERT OR REPLACE INTO stats_hist(ts, cpu, ram, disk, load) VALUES(?, ?, ?, ?, ?)",
               (int(time.time()), round(cpu, 1), psutil.virtual_memory().percent, psutil.disk_usage("/").percent, round(load, 2)))
            n += 1
            if n % 60 == 1:
                _q("DELETE FROM stats_hist WHERE ts<?", (int(time.time()) - 7 * 86400,))
        except Exception as exc:  # noqa: BLE001
            print(f"Server-Verlauf: {exc}", flush=True)


@app.get("/j/stats/history")
async def stats_history(hours: float = 24, points: int = 288):
    hours = max(1.0, min(168.0, hours))
    rows = _q("SELECT ts, cpu, ram, disk, load FROM stats_hist WHERE ts>=? ORDER BY ts", (int(time.time() - hours * 3600),))
    points = max(24, min(1000, points))
    if len(rows) > points:
        step = len(rows) / points
        out = []
        for i in range(points):
            chunk = rows[int(i * step):int((i + 1) * step)] or rows[int(i * step):int(i * step) + 1]
            out.append({"ts": chunk[-1]["ts"], "cpu": round(max(r["cpu"] for r in chunk), 1), "ram": round(max(r["ram"] for r in chunk), 1),
                        "disk": chunk[-1]["disk"], "load": chunk[-1]["load"]})
        rows = out
    return JSONResponse({"points": rows, "limits": _mon_limits()}, headers={"Cache-Control": "no-store"})


# ---------------- Sprachbefehle der Phase 3 ----------------
_MEM_ASK = _re.compile(r"^\s*(?:jarvis[\s,]*)?(?:was\s+weißt\s+du|was\s+weisst\s+du|was\s+hast\s+du\s+(?:dir\s+)?|was\s+ist\s+dir|"
                       r"erinnerst\s+du\s+dich|was\s+steht\s+in\s+(?:der|dem|meiner|meinem)\s+(?=\S*(?:datei|dokument|pdf|foto|bild|vertrag|brief|rechnung)))\s*(?:alles\s+)?(?:über|ueber|von|zu|an|bekannt\s+über|gespeichert\s+über|"
                       r"(?:der|dem|meiner|meinem)\s+)?\s*(.{2,}?)[\s?.!]*$", _re.I)
_MEM_FORGET = _re.compile(r"^\s*(?:jarvis[\s,]*)?(?:vergiss|lösche?\s+aus\s+(?:dem|deinem)\s+gedächtnis|loesche?\s+aus\s+(?:dem|deinem)\s+gedaechtnis)"
                          r"[\s,]+(?:bitte\s+)?(?:dass|das\s+mit|alles\s+über|was\s+du\s+über)?\s*(.{4,}?)[\s.!]*$", _re.I)
_SUG_Q = _re.compile(r"\b(welche|zeig\w*|lies|hast du)\b.*\bvorschläge?\b|\bvorschläge?\b.*\b(offen|neu)\b", _re.I)
_SUG_ACT = _re.compile(r"\bvorschlag\s+(?:nummer\s+)?" + _NUMW + r"\s+(annehmen|ablehnen|an|ab)\b|\b(nimm|lehne?)\s+vorschlag\s+(?:nummer\s+)?" + _NUMW, _re.I)


async def _mem_intent(text: str, low: str, dev: str) -> dict | None:
    m = _MEM_FORGET.match(text)
    if m and not _re.search(r"\b(timer|wecker|erinnerung)\b", low):
        hits = [h for h in await mem_search(m.group(1), k=5) if h["score"] >= 0.5]
        if not hits:
            return {"handled": True, "say": f"Dazu habe ich nichts gespeichert, {USER_TITLE}."}
        top = [h for h in hits if h["score"] >= hits[0]["score"] - 0.05][:3]
        q = f"Soll ich {'diesen Eintrag' if len(top) == 1 else f'diese {len(top)} Einträge'} vergessen? " + " | ".join(h["text"][:140] for h in top)
        return _ask(dev, "mem_del", {"ids": [h["id"] for h in top]}, q)
    m = _MEM_ASK.match(text)
    if m:
        topic = m.group(1).strip()
        if _re.match(r"^(mich|mir|uns)$", topic, _re.I):
            # Vorher: nur die 8 neuesten Eintraege (oft Dokument-Fakten). Jetzt: Eintraege ueber den Nutzer, ohne Dokumente/HA
            hits = [_fact_view(x) for x in _q("SELECT * FROM facts WHERE status IN ('ok','neu') AND kind IN ('fakt','vorliebe','person','projekt','plan') "
                                                "AND (ref IS NULL OR (ref NOT LIKE 'file:%' AND ref NOT LIKE 'cal:%' AND ref NOT LIKE 'ha:%')) "
                                                "ORDER BY ts DESC LIMIT 25")]
            if not hits:
                return {"handled": True, "say": f"Über Sie habe ich noch nichts gespeichert, {USER_TITLE}. Das ändert sich mit jedem Gespräch."}
            r = await mem_answer(text, hits=hits)
        else:
            hits = await mem_search(topic, k=_SRC_LIMIT)
            if not [h for h in hits if h["score"] >= 0.35]:
                if _re.search(r"\b(datei|dokument|pdf|foto|bild)\b", low):
                    return {"handled": True, "say": f"Dazu habe ich noch nichts gespeichert, {USER_TITLE}."}
                return None  # nichts im Gedaechtnis: normal beantworten (Modell oder Websuche)
            r = await mem_answer(text, hits=hits)
            if not r["sources"] and not _re.search(r"\b(datei|dokument|pdf|foto|bild)\b", low):
                return None  # Treffer passten nicht: normales Gespraech (mit Gedaechtnis-Zusatz) statt "nichts gespeichert"
        src = "".join(f"\n- {s['text'][:160]} ({s.get('source') or FACT_KINDS.get(s['kind'], '')}, {_dt.datetime.fromtimestamp(s['ts'], _tz()).strftime('%d.%m.%Y')})"
                      for s in r["sources"])
        return {"handled": True, "say": r["text"], "display": r["text"] + (f"\n\n**Quellen:**{src}" if src else ""), "sources": r["sources"]}
    if _HIST_Q.search(low):
        rng = _parse_range(low, _dt.datetime.now(_tz()))
        if rng:
            return {"handled": True, "say": await history_answer(text, *rng)}
    return None


async def _sug_intent(text: str, low: str, dev: str) -> dict | None:
    m = _SUG_ACT.search(low)
    if m:
        num = m.group(1) or m.group(4)
        accept = (m.group(2) in ("annehmen", "an")) if m.group(1) else m.group(3) == "nimm"
        rows = _q("SELECT * FROM suggestions WHERE status='neu' ORDER BY ts DESC LIMIT 20")
        i = int(_num(num)) - 1
        if not 0 <= i < len(rows):
            return {"handled": True, "say": f"Einen Vorschlag {i + 1} gibt es nicht, {USER_TITLE}."}
        sg = rows[i]
        if not accept:
            _q("UPDATE suggestions SET status='abgelehnt' WHERE id=?", (sg["id"],))
            return {"handled": True, "say": f"Abgelehnt, {USER_TITLE}."}
        try:
            say = await _suggest_run(sg)
            _q("UPDATE suggestions SET status='angenommen', result=? WHERE id=?", (say, sg["id"]))
        except Exception as exc:  # noqa: BLE001
            say = f"Das hat nicht geklappt: {exc}"
        return {"handled": True, "say": say}
    if _SUG_Q.search(low):
        rows = _q("SELECT title FROM suggestions WHERE status='neu' ORDER BY ts DESC LIMIT 5")
        if not rows:
            return {"handled": True, "say": f"Keine offenen Vorschläge, {USER_TITLE}."}
        return {"handled": True, "say": f"{len(rows)} Vorschläge: " + "; ".join(f"{i + 1}: {r['title']}" for i, r in enumerate(rows)) +
                ". Sagen Sie zum Beispiel: Vorschlag 1 annehmen."}
    return None


_phase2_intent = phase2_intent


async def phase2_intent(text: str, dev: str) -> dict | None:
    low = text.lower().strip()
    p = _pending.get(dev)
    if p and time.time() - p["ts"] < 180 and (_YES.search(low) or _NO.search(low)):
        return await _phase2_intent(text, dev)
    for fn in (_sug_intent, _gh_intent, _auto_intent, _mem_intent):
        try:
            r = await fn(text, low, dev)
        except Exception as exc:  # noqa: BLE001
            print(f"Sprachbefehl (Phase 3): {exc}", flush=True)
            r = None
        if r:
            return r
    return await _phase2_intent(text, dev)


@app.get("/j/brain/status")
async def brain_status():
    s = _secrets_load()
    return JSONResponse({
        "mail_watch": {"on": _gmail_ready() and _flag(s, "mail_watch", True), **_mw},
        "todo": {"entity": s.get("ha_todo", ""), **_todo},
        "embed": {"model": _emb["model"], "error": _emb["error"], "chain": _emb_chain(s)},
        "diary_last": _kv_get("diary_last"), "ha_auto_last": _kv_get("ha_auto_last"),
        "ocr": bool(_shutil.which("tesseract")), "pdftotext": bool(_shutil.which("pdftotext")),
    }, headers={"Cache-Control": "no-store"})


@app.on_event("startup")
async def _start_phase3() -> None:
    if PREFS_UPSTREAM:
        asyncio.create_task(_sync_loop())
        return
    _p3_init()
    for loop in (_emb_loop, _learn_loop, _diary_loop, _mail_watch_loop, _todo_loop, _ha_auto_loop, _stats_hist_loop):
        asyncio.create_task(loop())


# =====================================================================
# Home Assistant: Kalender (lesen, eintragen, loeschen, eigener Jarvis-Kalender)
# und Lernen aus verbundenen Diensten (Kalender, Raeume, neue Faehigkeiten)
# =====================================================================
import collections as _collections

PLAIN_FIELDS |= {"ha_calendars", "cal_target", "learn_sources"}
_hacal_cache: dict = {"t": 0.0, "by": {}, "cals": [], "cals_t": 0.0, "error": ""}
_ha_area_of: dict[str, str] = {}   # entity_id -> Raumname (fuer "Licht im Wohnzimmer")
_src: dict = {"t": 0.0, "error": "", "last": {}}


def _hacal_reset() -> None:
    _hacal_cache.update(t=0.0, cals_t=0.0)


_SECRETS_HOOKS.append(_hacal_reset)


async def ha_calendars(force: bool = False) -> list[dict]:
    """Kalender in Home Assistant: [{id, name, write}]. write = Termine anlegen/loeschen moeglich."""
    if not _ha_ready():
        _hacal_cache["cals"] = []
        return []
    if force or time.time() - _hacal_cache["cals_t"] > 600:
        try:
            lst = await ha_req("GET", "calendars") or []
            feat = {st["entity_id"]: int((st.get("attributes") or {}).get("supported_features") or 0)
                    for st in await ha_states(force) if st["entity_id"].startswith("calendar.")}
            _hacal_cache["cals"] = [{"id": c["entity_id"], "name": c.get("name") or c["entity_id"],
                                     "write": bool(feat.get(c["entity_id"], 0) & 1), "delete": bool(feat.get(c["entity_id"], 0) & 2)}
                                    for c in lst if str(c.get("entity_id", "")).startswith("calendar.")]
            _hacal_cache["error"] = ""
        except Exception as exc:  # noqa: BLE001
            _hacal_cache["error"] = str(exc)[:200]
        _hacal_cache["cals_t"] = time.time()
    return _hacal_cache["cals"]


def _hacal_selected(cals: list[dict]) -> list[dict]:
    want = set(_lines(_secrets_load().get("ha_calendars")))
    return [c for c in cals if not want or c["id"] in want or c["name"] in want]


def _ha_ev_time(v: dict, tz) -> tuple[_dt.datetime, bool]:
    if "date" in v and "dateTime" not in v:
        return _dt.datetime.combine(_dt.date.fromisoformat(v["date"]), _dt.time(), tzinfo=tz), True
    d = _dt.datetime.fromisoformat(str(v.get("dateTime")).replace("Z", "+00:00"))
    return (d if d.tzinfo else d.replace(tzinfo=tz)).astimezone(tz), False


async def ha_cal_events(w_start: _dt.datetime, w_end: _dt.datetime) -> tuple[list[dict], list[str]]:
    cals = _hacal_selected(await ha_calendars())
    if not cals:
        return [], []
    key = (w_start.isoformat()[:13], w_end.isoformat()[:13])
    if not _hacal_cache["t"]:
        _hacal_cache["by"] = {}
    hit = _hacal_cache["by"].get(key)
    if hit and time.time() - hit[0] < 300:
        return hit[1], hit[2]
    tz = _tz()
    out, errs = [], []
    for cal in cals[:20]:
        try:
            items = await ha_req("GET", f"calendars/{cal['id']}?start={_urlquote(w_start.isoformat())}&end={_urlquote(w_end.isoformat())}", timeout=30) or []
        except Exception as exc:  # noqa: BLE001
            errs.append(f"HA {cal['name']}: {exc}")
            continue
        for ev in items:
            try:
                sd, allday = _ha_ev_time(ev.get("start") or {}, tz)
                ed, _ = _ha_ev_time(ev.get("end") or ev.get("start") or {}, tz)
            except (ValueError, TypeError):
                continue
            out.append({"title": ev.get("summary") or "(ohne Titel)", "location": ev.get("location") or "", "allday": allday,
                        "start": sd.isoformat(), "end": ed.isoformat(), "cal": cal["name"], "src": "ha", "cal_id": cal["id"],
                        "uid": ev.get("uid") or "", "rid": ev.get("recurrence_id") or "", "write": cal["delete"],
                        "desc": (ev.get("description") or "")[:500]})
    _hacal_cache["t"] = time.time()
    _hacal_cache["by"][key] = (time.time(), out, errs)
    return out, errs


async def cal_targets() -> list[dict]:
    """Alle Kalender, in die Jarvis eintragen kann: Google (Ziel aus gcal_target) und beschreibbare HA-Kalender."""
    s = _secrets_load()
    out = []
    if s.get("gcal_refresh_token"):
        out.append({"id": "google", "name": "Google Kalender" + (f" ({s['gcal_target']})" if s.get("gcal_target") else ""), "src": "google"})
    for c in await ha_calendars():
        if c["write"]:
            out.append({"id": c["id"], "name": c["name"], "src": "ha"})
    return out


async def cal_target_for(text: str = "") -> dict | None:
    """Ziel-Kalender: im Satz genannter Kalender > Einstellung cal_target > Jarvis-Kalender in HA > Google > erster beschreibbarer."""
    ts = await cal_targets()
    if not ts:
        return None
    low = _norm_de(text or "")
    for t in ts:
        nm = _norm_de(t["name"]).strip()
        if t["src"] == "ha" and len(nm) >= 3 and _re.search(r"\b" + _re.escape(nm) + r"\b", low):
            return t
    want = (_secrets_load().get("cal_target") or "").strip()
    for t in ts:
        if want and (t["id"] == want or t["name"] == want):
            return t
    for t in ts:
        if t["src"] == "ha" and "jarvis" in _norm_de(t["name"] + " " + t["id"]):
            return t
    return next((t for t in ts if t["src"] == "google"), ts[0])


def _cal_flush() -> None:
    _ical_cache["t"] = 0.0
    _gcal_cache["t"] = 0.0
    _hacal_cache["t"] = 0.0


async def cal_insert(d: dict) -> str:
    """Termin eintragen. d: title, start, end (ISO), allday, location, optional target (google | calendar.x). Gibt den Kalendernamen zurueck."""
    t = None
    if d.get("target"):
        t = next((x for x in await cal_targets() if x["id"] == d["target"]), None)
    t = t or await cal_target_for(d.get("title", ""))
    if not t:
        raise RuntimeError("kein beschreibbarer Kalender verbunden")
    if t["src"] == "google":
        await gcal_insert(d)
    else:
        body = {"entity_id": t["id"], "summary": d["title"][:250]}
        if d.get("location"):
            body["location"] = d["location"][:250]
        if d.get("description"):
            body["description"] = d["description"][:2000]
        if d.get("allday"):
            day = _dt.date.fromisoformat(d["start"][:10])
            body["start_date"], body["end_date"] = day.isoformat(), (day + _dt.timedelta(days=1)).isoformat()
        else:
            st = _dt.datetime.fromisoformat(d["start"])
            en = _dt.datetime.fromisoformat(d.get("end") or "") if d.get("end") else st + _dt.timedelta(hours=1)
            st, en = (x if x.tzinfo else x.replace(tzinfo=_tz()) for x in (st, en))
            body["start_date_time"], body["end_date_time"] = st.isoformat(timespec="seconds"), en.isoformat(timespec="seconds")
        await ha_req("POST", "services/calendar/create_event", body)
    _cal_flush()
    event(f"Termin eingetragen: {d['title'][:60]} ({t['name']})")
    return t["name"]


# ----- Home Assistant WebSocket (nur fuer Termine loeschen; REST kann das nicht) -----
async def ha_ws(msg: dict, timeout: float = 20.0):
    s = _secrets_load()
    if not _ha_ready(s):
        raise RuntimeError("Home Assistant ist nicht eingerichtet")
    base = s["ha_url"].rstrip("/")
    base = base[:-4] if base.endswith("/api") else base
    u = _urlparse(base)
    secure = u.scheme == "https"
    port = u.port or (443 if secure else 80)
    ctx = _ssl.create_default_context() if secure else None
    reader, writer = await asyncio.wait_for(asyncio.open_connection(u.hostname, port, ssl=ctx, server_hostname=u.hostname if secure else None), timeout)

    async def send(obj: dict) -> None:
        data = _json.dumps(obj).encode()
        n, mask = len(data), os.urandom(4)
        hdr = bytes([0x81]) + (bytes([0x80 | n]) if n < 126 else bytes([0x80 | 126]) + n.to_bytes(2, "big") if n < 65536 else bytes([0x80 | 127]) + n.to_bytes(8, "big"))
        writer.write(hdr + mask + bytes(b ^ mask[i % 4] for i, b in enumerate(data)))
        await writer.drain()

    async def recv() -> dict:
        buf = b""
        while True:
            h = await reader.readexactly(2)
            op, n = h[0] & 0x0F, h[1] & 0x7F
            if n == 126:
                n = int.from_bytes(await reader.readexactly(2), "big")
            elif n == 127:
                n = int.from_bytes(await reader.readexactly(8), "big")
            mk = await reader.readexactly(4) if h[1] & 0x80 else b""
            pl = await reader.readexactly(n)
            if mk:
                pl = bytes(b ^ mk[i % 4] for i, b in enumerate(pl))
            if op == 8:
                raise RuntimeError("Home Assistant hat die Verbindung beendet")
            if op == 9:
                writer.write(bytes([0x8A, 0x80 | len(pl)]) + b"\0\0\0\0" + pl)
                continue
            if op in (0, 1, 2):
                buf += pl
                if h[0] & 0x80:
                    return _json.loads(buf.decode("utf-8"))

    try:
        path = (u.path or "") + "/api/websocket"
        key = base64.b64encode(os.urandom(16)).decode()
        writer.write((f"GET {path} HTTP/1.1\r\nHost: {u.netloc}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                      f"Sec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n").encode())
        head = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), timeout)
        if b" 101" not in head.split(b"\r\n", 1)[0]:
            raise RuntimeError("WebSocket abgelehnt: " + head.split(b"\r\n", 1)[0].decode("latin-1"))
        await asyncio.wait_for(recv(), timeout)  # auth_required
        await send({"type": "auth", "access_token": s["ha_token"]})
        a = await asyncio.wait_for(recv(), timeout)
        if a.get("type") != "auth_ok":
            raise RuntimeError("Token ungültig")
        await send({"id": 1, **msg})
        while True:
            r = await asyncio.wait_for(recv(), timeout)
            if r.get("id") == 1 and r.get("type") == "result":
                if not r.get("success"):
                    raise RuntimeError((r.get("error") or {}).get("message") or "Fehler")
                return r.get("result")
    finally:
        writer.close()


async def cal_delete(ev: dict) -> None:
    if ev.get("src") == "google":
        await _gcal("DELETE", f"calendars/{_quote(ev['cal_id'], safe='')}/events/{_quote(ev['id'], safe='')}")
    elif ev.get("src") == "ha":
        msg = {"type": "calendar/event/delete", "entity_id": ev["cal_id"], "uid": ev["uid"]}
        if ev.get("rid"):
            msg["recurrence_id"] = ev["rid"]
        await ha_ws(msg)
    else:
        raise RuntimeError("Dieser Kalender ist nur lesbar")
    _cal_flush()
    event(f"Termin gelöscht: {ev.get('title', '')[:60]}")


# ----- eigener Jarvis-Kalender in Home Assistant (Integration "Lokaler Kalender") -----
async def ha_cal_create(name: str = "Jarvis") -> dict:
    for c in await ha_calendars(force=True):
        if _norm_de(c["name"]) == _norm_de(name):
            return {"ok": True, "id": c["id"], "msg": f"Den Kalender „{c['name']}“ gibt es schon."}
    f = await ha_req("POST", "config/config_entries/flow", {"handler": "local_calendar", "show_advanced_options": False})
    if not f or f.get("type") != "form":
        raise RuntimeError(f"Home Assistant: {(f or {}).get('reason') or 'Lokaler Kalender nicht verfügbar'}")
    body = {"calendar_name": name}
    for fld in f.get("data_schema") or []:  # neuere Versionen fragen: leer anlegen oder .ics importieren
        if fld.get("name") == "import":
            body["import"] = "create_empty"
    r = await ha_req("POST", f"config/config_entries/flow/{f['flow_id']}", body)
    if not r or r.get("type") != "create_entry":
        raise RuntimeError(f"Home Assistant: {(r or {}).get('errors') or (r or {}).get('reason') or 'Anlegen fehlgeschlagen'}")
    await asyncio.sleep(2)
    cals = await ha_calendars(force=True)
    c = next((x for x in cals if _norm_de(x["name"]) == _norm_de(name)), None)
    s = _secrets_load()
    if c and not s.get("cal_target"):
        s["cal_target"] = c["id"]
        _secrets_save(s)
    event(f"Eigener Kalender in Home Assistant angelegt: {name}")
    return {"ok": True, "id": c["id"] if c else "", "msg": f"Kalender „{name}“ ist in Home Assistant angelegt" + (", Termine landen ab jetzt dort." if c else ".")}


@app.get("/j/calendars")
async def calendars_list():
    s = _secrets_load()
    ha = await ha_calendars(force=True) if _ha_ready(s) else []
    t = await cal_target_for()
    sel = {c["id"] for c in _hacal_selected(ha)}
    return JSONResponse({"ha": [{**c, "read": c["id"] in sel} for c in ha], "error": _hacal_cache["error"],
                         "google": bool(s.get("gcal_refresh_token")), "ical": len([u for u in _lines(s.get("ical_urls")) if u.startswith("http")]),
                         "targets": await cal_targets(), "target": t}, headers={"Cache-Control": "no-store"})


@app.post("/j/ha/calendar-create")
async def ha_calendar_create(request: Request):
    try:
        name = str((await request.json()).get("name") or "Jarvis").strip()[:40] or "Jarvis"
    except Exception:
        name = "Jarvis"
    try:
        return JSONResponse(await ha_cal_create(name))
    except Exception as exc:  # noqa: BLE001
        return JSONResponse({"ok": False, "msg": f"{exc}. Das Token braucht Administrator-Rechte."})


# ----- Lernen aus verbundenen Diensten -----
def _fmt_ev(e: dict) -> str:
    sd = _dt.datetime.fromisoformat(e["start"])
    when = f"{_WDN[sd.weekday()]}, {sd.strftime('%d.%m.%Y')}" + ("" if e["allday"] else f" um {sd.strftime('%H:%M')} Uhr")
    return f"Termin „{e['title']}“ am {when}" + (f" in {e['location']}" if e.get("location") else "") + f" (Kalender {e['cal']})."


async def _learn_calendar() -> dict:
    tz = _tz()
    now = _dt.datetime.now(tz)
    out = {"termine": 0, "gewohnheiten": 0, "abgesagt": 0}
    evs, errs = await calendar_range(now - _dt.timedelta(days=42), now + _dt.timedelta(days=30), limit=600)
    if errs and not evs:
        return out
    known = _kv_get("cal_fact_refs", {}) or {}
    seen = set()
    for e in [x for x in evs if x["end"] >= now.isoformat()][:200]:
        ref = f"cal:{e.get('uid') or e['title'].lower()[:60]}:{e['start'][:16]}"
        seen.add(ref)
        if ref not in known:
            out["termine"] += 1
        fact_add(_fmt_ev(e), "plan", "Kalender", ref, "ok", time.time(), unique_ref=True)
        known[ref] = _dt.datetime.fromisoformat(e["start"]).timestamp()
    for ref, st in list(known.items()):  # kuenftige Termine, die verschwunden sind -> abgesagt/verschoben
        if ref not in seen and st > now.timestamp():
            _q("DELETE FROM facts WHERE ref=?", (ref,))
            known.pop(ref)
            out["abgesagt"] += 1
        elif st < now.timestamp() - 90 * 86400:
            known.pop(ref)
    _kv_set("cal_fact_refs", known)
    # wiederkehrende Termine -> Gewohnheit
    groups: dict[str, list] = {}
    for e in evs:
        groups.setdefault(_norm_de(e["title"]).strip(), []).append(e)
    for key, lst in groups.items():
        days = sorted({x["start"][:10] for x in lst})
        if len(days) < 4 or not key or key == "(ohne titel)":
            continue
        wd = _collections.Counter(_dt.datetime.fromisoformat(x["start"]).weekday() for x in lst).most_common(1)[0]
        hm = _collections.Counter(_dt.datetime.fromisoformat(x["start"]).strftime("%H:%M") for x in lst if not x["allday"]).most_common(1)
        often = f"meist {_WDN[wd[0]].lower()}s" if wd[1] >= len(lst) * 0.6 else f"{len(days)}-mal in 10 Wochen"
        txt = f"Regelmäßiger Termin: „{lst[0]['title']}“, {often}" + (f" um {hm[0][0]} Uhr" if hm and hm[0][1] >= len(lst) * 0.6 else "") + f" (Kalender {lst[0]['cal']})."
        if not _q("SELECT id FROM facts WHERE ref=?", (f"calhabit:{key[:80]}",), one=True):
            out["gewohnheiten"] += 1
        fact_add(txt, "vorliebe", "Kalender", f"calhabit:{key[:80]}", "ok", time.time(), unique_ref=True)
    return out


_AREA_TPL = ("{% for a in areas() %}{{ a }}\t{{ area_name(a) }}\t{% for e in area_entities(a) %}{{ e }}|{{ state_attr(e, 'friendly_name') or e }};"
             "{% endfor %}\n{% endfor %}")
_LEARN_AREA_DOMS = {"light", "switch", "cover", "climate", "fan", "media_player", "lock", "sensor", "binary_sensor", "vacuum", "camera"}


async def _learn_ha_home() -> dict:
    out = {"raeume": 0}
    txt = await ha_req("POST", "template", {"template": _AREA_TPL}, timeout=30)
    rows = str(txt or "").strip().splitlines()
    areas = []
    _ha_area_of.clear()
    for row in rows:
        parts = row.split("\t")
        if len(parts) < 3:
            continue
        aid, aname, ents = parts[0], parts[1], [x.split("|", 1) for x in parts[2].split(";") if "|" in x]
        for eid, _nm in ents:
            _ha_area_of[eid] = aname
        names = [nm for eid, nm in ents if eid.split(".")[0] in _LEARN_AREA_DOMS and eid.split(".")[0] != "sensor"][:25]
        sens = [nm for eid, nm in ents if eid.split(".")[0] == "sensor"][:10]
        if not names and not sens:
            continue
        t = f"Im Raum „{aname}“ gibt es in Home Assistant: " + ", ".join(names or ["keine schaltbaren Geräte"]) + (f". Sensoren: {', '.join(sens)}" if sens else "") + "."
        if not _q("SELECT id FROM facts WHERE ref=?", (f"ha:area:{aid}",), one=True):
            out["raeume"] += 1
        fact_add(t, "fakt", "Home Assistant", f"ha:area:{aid}", "ok", time.time(), unique_ref=True)
        areas.append(aid)
    for f in _q("SELECT id, ref FROM facts WHERE ref LIKE 'ha:area:%'"):
        if rows and f["ref"][8:] not in areas:
            _q("DELETE FROM facts WHERE id=?", (f["id"],))
    persons = [_ha_name(st) for st in await ha_states() if st["entity_id"].startswith("person.")]
    if persons:
        fact_add("Personen im Haushalt laut Home Assistant: " + ", ".join(persons[:12]) + ".", "person", "Home Assistant", "ha:persons", "ok", time.time(), unique_ref=True)
    return out


async def _discover_ha() -> dict:
    """Neue Faehigkeiten in HA finden (Kalender, Aufgabenlisten) und Jarvis damit erweitern."""
    s = _secrets_load()
    out = {"neu": []}
    cals = await ha_calendars(force=True)
    todos = [st["entity_id"] for st in await ha_states(force=True) if st["entity_id"].startswith("todo.")]
    caps = {"cal": sorted(c["id"] for c in cals), "todo": sorted(todos)}
    old = _kv_get("ha_caps")
    if old is not None:
        for c in cals:
            if c["id"] not in old.get("cal", []):
                out["neu"].append(f"Kalender „{c['name']}“")
        for t in todos:
            if t not in old.get("todo", []):
                out["neu"].append(f"Aufgabenliste {t}")
    _kv_set("ha_caps", caps)
    w = [c["name"] for c in cals if c["write"]]
    r = [c["name"] for c in cals if not c["write"]]
    fact_add("Jarvis ist mit Home Assistant verbunden und nutzt dort " +
             (f"{len(cals)} Kalender ({', '.join(c['name'] for c in cals[:10])}), davon beschreibbar: {', '.join(w) or 'keiner'}" if cals else "keine Kalender") +
             (f"; Aufgabenlisten: {', '.join(todos[:10])}" if todos else "") + ".", "fakt", "Jarvis", "ha:caps", "ok", time.time(), unique_ref=True)
    if out["neu"]:
        event("Neu in Home Assistant entdeckt: " + ", ".join(out["neu"]))
        emit("discover", {"neu": out["neu"]})
    if cals and not w and not s.get("gcal_refresh_token"):
        _suggest("ha_cal_create", "ha_cal_create", "Eigenen Jarvis-Kalender in Home Assistant anlegen?",
                 f"Home Assistant hat {len(cals)} Kalender ({', '.join(r[:5])}), aber keiner ist beschreibbar. "
                 "Mit einem eigenen Kalender „Jarvis“ (Integration „Lokaler Kalender“) kann Jarvis Termine selbst eintragen und löschen.", {"name": "Jarvis"})
    elif not cals and not s.get("gcal_refresh_token"):
        _suggest("ha_cal_create", "ha_cal_create", "Eigenen Jarvis-Kalender in Home Assistant anlegen?",
                 "Jarvis hat noch keinen Kalender zum Eintragen. Er kann in Home Assistant einen eigenen Kalender „Jarvis“ anlegen.", {"name": "Jarvis"})
    if todos and not (s.get("ha_todo") or "").strip():
        for t in todos[:3]:
            nm = next((_ha_name(st) for st in _ha_cache["states"] if st["entity_id"] == t), t)
            _suggest("ha_todo_set", f"ha_todo_set:{t}", f"Aufgabenliste „{nm}“ mit Jarvis abgleichen?",
                     f"In Home Assistant gibt es die Liste {t}. Jarvis kann seine Aufgaben jede Minute mit ihr abgleichen.", {"entity": t})
    return out


async def learn_sources(force: bool = False) -> dict:
    s = _secrets_load()
    if not _flag(s, "learn_sources", True):
        return {}
    if not force and time.time() - _src["t"] < 3600:
        return _src["last"]
    _src["t"] = time.time()
    out: dict = {}
    errs = []
    try:
        out["kalender"] = await _learn_calendar()
    except Exception as exc:  # noqa: BLE001
        errs.append(f"Kalender: {exc}")
    if _ha_ready(s):
        for name, fn in (("home", _learn_ha_home), ("entdeckt", _discover_ha)):
            if name == "home" and not force and time.time() - float(_kv_get("src_home_t", 0) or 0) < 6 * 3600 and _ha_area_of:
                continue
            try:
                out[name] = await fn()
                if name == "home":
                    _kv_set("src_home_t", time.time())
            except Exception as exc:  # noqa: BLE001
                errs.append(f"Home Assistant: {exc}")
    _src.update(t=time.time(), error="; ".join(errs)[:300], last=out)
    return out


_learn_once_p3 = learn_once


async def learn_once() -> dict:
    out = await _learn_once_p3()
    try:
        r = await learn_sources()
        k = r.get("kalender") or {}
        out["sources"] = (k.get("termine", 0) + k.get("gewohnheiten", 0) + (r.get("home") or {}).get("raeume", 0)) if r else 0
    except Exception as exc:  # noqa: BLE001
        print(f"Lernen aus Diensten: {exc}", flush=True)
    return out


@app.post("/j/learn/sources")
async def learn_sources_now():
    try:
        r = await learn_sources(force=True)
    except Exception as exc:  # noqa: BLE001
        return JSONResponse({"ok": False, "msg": str(exc)[:200]})
    if not r:
        return JSONResponse({"ok": False, "msg": "Lernen aus Diensten ist ausgeschaltet."})
    k = r.get("kalender") or {}
    parts = [f"{k.get('termine', 0)} neue Termine", f"{k.get('gewohnheiten', 0)} regelmäßige Termine"]
    if "home" in r:
        parts.append(f"{r['home'].get('raeume', 0)} neue Räume")
    if (r.get("entdeckt") or {}).get("neu"):
        parts.append("neu entdeckt: " + ", ".join(r["entdeckt"]["neu"]))
    return JSONResponse({"ok": not _src["error"], "msg": "Gelernt: " + ", ".join(parts) + "." + (f" Fehler: {_src['error']}" if _src["error"] else "")})


# Raumnamen helfen beim Erkennen ("Licht im Wohnzimmer")
_ha_match_p3 = _ha_match


def _ha_match(phrase: str, states: list[dict], domains: set[str] | None = None) -> tuple[dict | None, float]:
    if not _ha_area_of:
        return _ha_match_p3(phrase, states, domains)
    st2 = []
    for st in states:
        ar = _ha_area_of.get(st["entity_id"])
        if ar and _norm_de(ar) not in _norm_de(_ha_name(st)):
            st = {**st, "attributes": {**(st.get("attributes") or {}), "friendly_name": f"{_ha_name(st)} {ar}"}, "_orig": st}
        st2.append(st)
    best, sc = _ha_match_p3(phrase, st2, domains)
    return (best.get("_orig", best) if best else None), sc


# ----- Sprachbefehle: Termin loeschen, eigenen Kalender anlegen, Kalender auflisten -----
_CAL_DEL = _re.compile(r"\b(lösch\w*|loesch\w*|streich\w*|entfern\w*|absagen|sag\w*)\b.*\btermin\b|\btermin\b.*\b(lösch\w*|loesch\w*|streichen|entfernen|absagen|ab)\b\s*[.!]*$", _re.I)
_CAL_NEW = _re.compile(r"\b(leg\w*|erstell\w*|mach\w*|richt\w*)\b.*\b(eigenen?|neuen?)\b.*\bkalender\b", _re.I)
_CAL_LIST = _re.compile(r"\bwelche kalender\b|\bkalender (kennst|hast|siehst) du\b", _re.I)


async def _cal_intent(text: str, low: str, dev: str) -> dict | None:
    if _CAL_LIST.search(low):
        ts = await cal_targets()
        cals = await ha_calendars()
        ro = [c["name"] for c in cals if not c["write"]]
        if not ts and not cals:
            return {"handled": True, "say": f"Ich sehe noch keinen Kalender, {USER_TITLE}."}
        t = await cal_target_for()
        return {"handled": True, "say": (f"Eintragen kann ich in: {', '.join(x['name'] for x in ts)}. " if ts else "") +
                (f"Nur lesen: {', '.join(ro)}. " if ro else "") + (f"Neue Termine landen in „{t['name']}“." if t else "")}
    if _CAL_NEW.search(low) and "termin" not in low:
        if not _ha_ready():
            return {"handled": True, "say": f"Dafür muss Home Assistant verbunden sein, {USER_TITLE}."}
        m = _re.search(r"\b(?:namens|namen|heißt|heisst|genannt)\s+[„\"]?([\wäöüÄÖÜß \-]{2,30}?)[“\"]?\s*[.!]*$", text, _re.I)
        name = (m.group(1).strip() if m else "Jarvis")
        return _ask(dev, "ha_cal_create", {"name": name}, f"Soll ich in Home Assistant einen eigenen Kalender „{name}“ anlegen, {USER_TITLE}?")
    if not _CAL_DEL.search(low) or _re.search(r"\b(timer|wecker|erinnerung|notiz|aufgabe)\b", low):
        return None
    now = _dt.datetime.now(_tz())
    evs, _ = await calendar_range(now - _dt.timedelta(hours=2), now + _dt.timedelta(days=60), limit=400)
    evs = [e for e in evs if e.get("write") and (e.get("src") == "ha" and e.get("uid") or e.get("src") == "google" and e.get("id"))]
    phrase = _re.sub(r"\b(lösch\w*|loesch\w*|streich\w*|entfern\w*|absagen|sag\w*|ab|bitte|den|die|das|termin|jarvis|meinen?|aus|dem|kalender|von|am|um|mit)\b", " ", low)
    when = _parse_when(low, now)
    words = [w for w in _re.findall(r"[a-zäöüß0-9]+", phrase) if len(w) > 2]
    best, score = None, 0.0
    for e in evs:
        toks = _re.findall(r"[a-zäöüß0-9]+", e["title"].lower())
        sc = sum(max((_difflib.SequenceMatcher(None, w, t).ratio() for t in toks), default=0) for w in words) / max(1, len(words)) if words else 0
        if when and _dt.datetime.fromisoformat(e["start"]).date() == when.date():
            sc += 0.4
        if sc > score:
            best, score = e, sc
    if not best or score < 0.6:
        return {"handled": True, "say": f"Welchen Termin soll ich löschen, {USER_TITLE}? Nennen Sie bitte den Titel, zum Beispiel: Lösch den Termin Zahnarzt."}
    sd = _dt.datetime.fromisoformat(best["start"])
    return _ask(dev, "cal_del", best, f"Soll ich „{best['title']}“ {_say_dt(sd, now, best['allday'])} aus „{best['cal']}“ löschen, {USER_TITLE}?")


_run_pending_cal = _run_pending


async def _run_pending(p: dict) -> str:
    k, d = p["kind"], p["data"]
    if k == "cal_del":
        await cal_delete(d)
        return f"Gelöscht, {USER_TITLE}."
    if k == "ha_cal_create":
        return (await ha_cal_create(d.get("name") or "Jarvis"))["msg"]
    return await _run_pending_cal(p)


_suggest_run_cal = _suggest_run


async def _suggest_run(sg: dict) -> str:
    d = _json.loads(sg["data"] or "{}")
    if sg["kind"] == "ha_cal_create":
        return (await ha_cal_create(d.get("name") or "Jarvis"))["msg"]
    if sg["kind"] == "ha_todo_set":
        s = _secrets_load()
        s["ha_todo"] = d["entity"]
        _secrets_save(s)
        try:
            await ha_todo_sync()
        except Exception:  # noqa: BLE001
            pass
        return f"Die Aufgabenliste {d['entity']} wird ab jetzt abgeglichen."
    return await _suggest_run_cal(sg)


_phase2_intent_cal = phase2_intent


async def phase2_intent(text: str, dev: str) -> dict | None:
    low = text.lower().strip()
    p = _pending.get(dev)
    if not (p and time.time() - p["ts"] < 180 and (_YES.search(low) or _NO.search(low))):
        try:
            r = await _cal_intent(text, low, dev)
        except Exception as exc:  # noqa: BLE001
            print(f"Sprachbefehl (Kalender): {exc}", flush=True)
            r = None
        if r:
            return r
    return await _phase2_intent_cal(text, dev)


@app.get("/j/learn/status")
async def learn_sources_status():
    return JSONResponse({**_src, "areas": len(set(_ha_area_of.values())), "calendars": _hacal_cache["cals"],
                         "caps": _kv_get("ha_caps")}, headers={"Cache-Control": "no-store"})


# ----- Home Assistant im Gespraech: Jarvis fuehrt Wuensche selbst aus (Agent mit Werkzeugen) -----
HA_CHAT_HINT = ("\n\nDu bist mit dem Home Assistant des Nutzers verbunden und hast Administrator-Zugriff: Geräte schalten, Zustände "
                "und Sensoren lesen, Dienste aufrufen, Automationen, Skripte, Szenen und Kalender anlegen, Integrationen einrichten. "
                "Behaupte nie, keinen Zugriff auf Home Assistant zu haben. Will der Nutzer etwas in oder aus Home Assistant "
                "(abfragen, schalten, einrichten, anlegen, ändern, Integrationen, Kalender, Automationen, Sensoren, Geräte, Gesundheit "
                "oder andere Daten aus HA), antworte NUR mit [[HA]] und nichts sonst. Dann erledigt das Jarvis selbst.")

_AGENT_SYS = """Du bist Jarvis und steuerst den Home Assistant des Nutzers über Werkzeuge. Jetzt: {now} ({tz}).
Bekannt: {info}
Antworte in JEDEM Schritt nur mit genau einem JSON-Objekt:
{{"tool":"NAME","args":{{...}}}}  oder am Ende  {{"answer":"kurze Antwort auf Deutsch, Butler-Ton, Anrede {title}"}}
Werkzeuge (lesen, ohne Rückfrage):
- find {{"q":"Suchwörter","domain":"optional, z. B. sensor"}}: Entitäten suchen (id, Name, Zustand, Raum)
- state {{"entity_id":"…"}}: Zustand mit allen Attributen
- services {{"domain":"…"}}: Dienste einer Domain mit Feldern
- template {{"template":"Jinja2"}}: Vorlage rendern (z. B. Räume, Summen, Verlauf von Zuständen)
- integrations {{}}: eingerichtete Integrationen (domain, Titel, Status)
- calendar {{"days":7}}: Termine aller Kalender
- history {{"entity_id":"…","hours":24}}: Verlauf eines Sensors
Werkzeuge (verändern):
- call {{"domain":"…","service":"…","data":{{...}}}}: Dienst aufrufen (z. B. light.turn_on, notify.*, calendar.create_event, script.*, todo.add_item)
- automation {{"config":{{"alias":"Jarvis: …","description":"…","trigger":[…],"condition":[…],"action":[…],"mode":"single"}}}}: Automation anlegen oder ersetzen (id optional)
- script {{"id":"name","config":{{"alias":"…","sequence":[…]}}}}: Skript anlegen
- integration_add {{"domain":"…"}}: Einrichtung einer Integration starten (Config-Flow); danach flow_step
- flow_step {{"flow_id":"…","data":{{...}}}}: nächsten Schritt einer Einrichtung abschicken
Geräte im Haus (entity_id | Name | Raum | Zustand), Ausschnitt:
{entities}
{memory}
Regeln: Steht das passende Gerät oben, handle sofort (call), sonst erst find/services. Erfinde keine entity_id.
Gerät nach Name UND Raum wählen; passen mehrere gleich gut, frag in "answer" kurz nach. "Alle Lichter im Raum X" = alle passenden entity_id als Liste.
Behaupte nie, etwas getan zu haben, ohne das Werkzeug dafür benutzt zu haben, und prüfe bei Zweifel danach mit state. Fehlen Angaben (z. B. Zugangsdaten für eine Integration), frag in "answer" nach.
Zeig dem Nutzer nie JSON in "answer". Höchstens {steps} Schritte."""

_AGENT_READ = {"find", "state", "services", "template", "integrations", "calendar", "history"}
_AGENT_SAFE_CALL = {"light", "switch", "fan", "scene", "media_player", "input_boolean", "input_number", "input_select", "input_text",
                    "input_button", "button", "notify", "todo", "calendar", "persistent_notification", "tts", "humidifier", "vacuum",
                    "homeassistant", "counter", "timer", "remote", "number", "select"}
_AGENT_SAFE_SVC_BLOCK = {"homeassistant": {"restart", "stop", "reload_all", "reload_core_config", "set_location"}}


def _agent_brief(st: dict) -> dict:
    a = st.get("attributes") or {}
    out = {"id": st["entity_id"], "name": _ha_name(st), "state": st.get("state")}
    if a.get("unit_of_measurement"):
        out["unit"] = a["unit_of_measurement"]
    if _ha_area_of.get(st["entity_id"]):
        out["raum"] = _ha_area_of[st["entity_id"]]
    return out


async def _agent_tool(tool: str, args: dict):
    if tool == "find":
        states = await ha_states(force=True)
        q = [w for w in _re.findall(r"[a-z0-9]+", _norm_de(str(args.get("q") or ""))) if len(w) > 1]
        dom = str(args.get("domain") or "").strip()
        hits = []
        for st in states:
            if dom and not st["entity_id"].startswith(dom + "."):
                continue
            hay = _norm_de(f"{st['entity_id']} {_ha_name(st)} {_ha_area_of.get(st['entity_id'], '')}")
            sc = sum(1 for w in q if w in hay)
            if sc or not q:
                hits.append((sc, st))
        hits.sort(key=lambda x: -x[0])
        return {"treffer": len(hits), "entitaeten": [_agent_brief(st) for _, st in hits[:60]]}
    if tool == "state":
        st = next((x for x in await ha_states(force=True) if x["entity_id"] == args.get("entity_id")), None)
        return st or {"fehler": "Entität nicht gefunden"}
    if tool == "services":
        dom = str(args.get("domain") or "")
        for d in await ha_req("GET", "services") or []:
            if d.get("domain") == dom:
                return {k: {"beschreibung": (v.get("description") or "")[:150], "felder": list((v.get("fields") or {}).keys())[:20]}
                        for k, v in (d.get("services") or {}).items()}
        return {"fehler": f"Domain {dom} hat keine Dienste"}
    if tool == "template":
        return {"ergebnis": str(await ha_req("POST", "template", {"template": str(args.get("template") or "")}, timeout=30))[:6000]}
    if tool == "integrations":
        es = await ha_req("GET", "config/config_entries/entry") or []
        return [{"domain": e.get("domain"), "titel": e.get("title"), "status": e.get("state")} for e in es][:150]
    if tool == "calendar":
        now = _dt.datetime.now(_tz())
        evs, errs = await calendar_range(now.replace(hour=0, minute=0), now + _dt.timedelta(days=max(1, min(int(args.get("days") or 7), 60))))
        return {"termine": [{k: e.get(k) for k in ("title", "start", "end", "cal", "location")} for e in evs[:80]], "fehler": errs}
    if tool == "history":
        hrs = max(1, min(int(args.get("hours") or 24), 24 * 14))
        start = (_dt.datetime.now(_dt.timezone.utc) - _dt.timedelta(hours=hrs)).isoformat(timespec="seconds")
        r = await ha_req("GET", f"history/period/{_urlquote(start)}?filter_entity_id={_urlquote(str(args.get('entity_id') or ''))}&minimal_response&no_attributes", timeout=30) or []
        pts = r[0] if r else []
        step = max(1, len(pts) // 80)
        return [{"t": p.get("last_changed", "")[:16], "v": p.get("state")} for p in pts[::step]][:100]
    if tool == "call":
        dom, svc = str(args.get("domain") or ""), str(args.get("service") or "")
        if not _re.fullmatch(r"[a-z0-9_]+", dom) or not _re.fullmatch(r"[a-z0-9_]+", svc):
            return {"fehler": "ungültiger Dienst"}
        r = await ha_req("POST", f"services/{dom}/{svc}", args.get("data") or {}, timeout=30)
        _ha_cache["t"] = 0.0
        if dom == "calendar":
            _cal_flush()
        return {"ok": True, "geaendert": [x.get("entity_id") for x in (r or []) if isinstance(x, dict)][:20]}
    if tool == "automation":
        cfg = dict(args.get("config") or {})
        if not (cfg.get("trigger") or cfg.get("triggers")) or not (cfg.get("action") or cfg.get("actions")):
            return {"fehler": "Automation braucht trigger und action"}
        cfg.setdefault("alias", "Jarvis: Automation")
        await ha_auto_create(cfg)
        return {"ok": True, "alias": cfg["alias"]}
    if tool == "script":
        sid = _re.sub(r"[^a-z0-9_]", "_", str(args.get("id") or "jarvis_" + _secrets.token_hex(4)).lower())[:60]
        await ha_req("POST", f"config/script/config/{sid}", dict(args.get("config") or {}))
        return {"ok": True, "id": f"script.{sid}"}
    if tool == "integration_add":
        r = await ha_req("POST", "config/config_entries/flow", {"handler": str(args.get("domain") or ""), "show_advanced_options": False}, timeout=30)
        return r or {"fehler": "keine Antwort"}
    if tool == "flow_step":
        r = await ha_req("POST", f"config/config_entries/flow/{_urlquote(str(args.get('flow_id') or ''))}", dict(args.get("data") or {}), timeout=30)
        return r or {"fehler": "keine Antwort"}
    return {"fehler": f"Unbekanntes Werkzeug {tool}"}


def _agent_needs_ok(tool: str, args: dict) -> bool:
    if tool in _AGENT_READ:
        return False
    if tool == "call":
        dom, svc = str(args.get("domain") or ""), str(args.get("service") or "")
        return dom not in _AGENT_SAFE_CALL or svc in _AGENT_SAFE_SVC_BLOCK.get(dom, set())
    return True  # Automationen, Skripte, Integrationen: erst nach "Ja"


def _agent_say(tool: str, args: dict) -> str:
    if tool == "call":
        d = args.get("data") or {}
        tgt = d.get("entity_id") or (d.get("target") or {}).get("entity_id") or ""
        return f"Dienst {args.get('domain')}.{args.get('service')}" + (f" für {tgt}" if tgt else "") + " ausführen"
    if tool == "automation":
        return f"die Automation „{(args.get('config') or {}).get('alias', 'Jarvis')}“ anlegen"
    if tool == "script":
        return f"das Skript „{(args.get('config') or {}).get('alias') or args.get('id')}“ anlegen"
    if tool == "integration_add":
        return f"die Integration „{args.get('domain')}“ einrichten"
    if tool == "flow_step":
        return "den nächsten Einrichtungsschritt abschicken"
    return tool


_AGENT_DOMS = ["light", "switch", "cover", "climate", "fan", "media_player", "lock", "scene", "script", "vacuum", "humidifier",
               "input_boolean", "automation", "valve", "water_heater", "alarm_control_panel", "button", "select", "number", "todo", "calendar"]
_AGENT_CLAIM = _re.compile(r"\b(eingeschaltet|ausgeschaltet|angeschaltet|erledigt|angelegt|gestartet|geöffnet|geschlossen|eingestellt|"
                           r"aktiviert|deaktiviert|gedimmt|ist (jetzt )?(an|aus))\b", _re.I)


def _agent_entities(states: list[dict], limit: int = 9000) -> str:
    """Ueberblick fuer den Agenten: vorher kannte er kein einziges Geraet und musste raten/suchen."""
    rank = {d: i for i, d in enumerate(_AGENT_DOMS)}
    rows = []
    for st in states:
        eid = st["entity_id"]
        dom = eid.split(".")[0]
        if st.get("state") in ("unavailable",) and dom not in rank:
            continue
        if dom in rank:
            pri = rank[dom]
        elif dom in ("sensor", "binary_sensor") and (_ha_area_of.get(eid) or (st.get("attributes") or {}).get("device_class")
                                                    in ("temperature", "humidity", "power", "energy", "battery", "door", "window", "motion")):
            pri = 50
        else:
            continue
        a = st.get("attributes") or {}
        unit = a.get("unit_of_measurement") or ""
        rows.append((pri, f"{eid} | {_ha_name(st)} | {_ha_area_of.get(eid, '-')} | {st.get('state')}{(' ' + unit) if unit else ''}"))
    rows.sort(key=lambda x: (x[0], x[1]))
    out, n = [], 0
    for _, line in rows:
        if n + len(line) > limit:
            out.append(f"… und {len(rows) - len(out)} weitere (mit find suchen)")
            break
        out.append(line)
        n += len(line) + 1
    return "\n".join(out) or "(keine geladen, mit find suchen)"


def _agent_json(raw: str) -> dict:
    """Erstes JSON-Objekt mit tool/answer. Vorher griff die Suche vom ersten { bis zum letzten } -> bei zwei Objekten
    oder Text drumherum kam nichts heraus, und Jarvis sagte "Erledigt", ohne etwas getan zu haben."""
    dec = _json.JSONDecoder()
    first = None
    for m in _re.finditer(r"\{", raw or ""):
        try:
            d, _ = dec.raw_decode(raw, m.start())
        except ValueError:
            continue
        if isinstance(d, dict):
            if d.get("tool") or d.get("answer"):
                return d
            first = first or d
    return first or {}


async def ha_agent(text: str, hist: list[dict], dev: str, steps: int = 10, resume: list | None = None) -> dict:
    """Mehrere Schritte mit Werkzeugen. Lesen und einfache Schaltungen sofort, Kritisches/Einrichtung nach Rueckfrage."""
    if not _ha_area_of:
        try:
            await _learn_ha_home()
        except Exception:  # noqa: BLE001
            pass
    now = _dt.datetime.now(_tz())
    try:
        cfg = await ha_req("GET", "config")
        info = f"Home Assistant „{cfg.get('location_name', '')}“, Version {cfg.get('version', '?')}. Räume: {', '.join(sorted(set(_ha_area_of.values()))[:40]) or 'unbekannt'}."
    except Exception as exc:  # noqa: BLE001
        return {"say": f"Home Assistant antwortet gerade nicht, {USER_TITLE}: {exc}"}
    try:
        ents = _agent_entities(await ha_states(force=True))
    except Exception:  # noqa: BLE001
        ents = "(keine geladen, mit find suchen)"
    try:
        mem = (await mem_context_hits(text))[0] if not resume else ""
    except Exception:  # noqa: BLE001
        mem = ""
    sys_p = _AGENT_SYS.format(now=now.strftime("%A, %Y-%m-%d %H:%M"), tz=TIMEZONE, info=info, title=USER_TITLE, steps=steps,
                              entities=ents, memory=mem)
    convo = [{"role": "system", "content": sys_p}]
    if resume:
        convo += resume
    else:
        for m in hist[-6:-1]:
            convo.append({"role": m["role"], "content": m["content"][:1500]})
        convo.append({"role": "user", "content": text})
    log, nudged = [], False
    for _ in range(steps):
        r = await ai_chat(convo, max_tokens=1200, temperature=0.1, json_mode=True, timeout=60)
        raw = r.get("text", "")
        if not raw:
            return {"say": f"Ich erreiche gerade keine KI für Home Assistant, {USER_TITLE}."}
        d = _agent_json(raw)
        if d.get("answer") or not d.get("tool"):
            ans = str(d.get("answer") or "").strip() or (raw.strip() if "{" not in raw else "")
            if not log and not resume and not nudged and (not ans or _AGENT_CLAIM.search(ans)):
                # Behauptet Erfolg ohne ein einziges Werkzeug: einmal zurueckschicken
                nudged = True
                convo.append({"role": "assistant", "content": raw[:1500]})
                convo.append({"role": "user", "content": "Du hast noch kein Werkzeug benutzt, es ist also nichts passiert. "
                                                         "Führe es jetzt mit einem Werkzeug aus (nur JSON), oder sag ehrlich, was fehlt."})
                continue
            ans = ans or f"Das konnte ich nicht ausführen, {USER_TITLE}."
            if log:
                event("Home Assistant (Jarvis): " + ", ".join(log)[:200])
            return {"say": ans}
        tool, args = str(d["tool"]), d.get("args") if isinstance(d.get("args"), dict) else {}
        convo.append({"role": "assistant", "content": _json.dumps({"tool": tool, "args": args}, ensure_ascii=False)})
        if _agent_needs_ok(tool, args):
            q = f"Soll ich {_agent_say(tool, args)}, {USER_TITLE}?"
            return _ask(dev, "ha_agent", {"dev": dev, "text": text, "convo": convo[1:], "tool": tool, "args": args}, q,
                        q + "\n\n```json\n" + _json.dumps(args, ensure_ascii=False, indent=1)[:2500] + "\n```")
        try:
            res = await _agent_tool(tool, args)
            log.append(tool)
        except Exception as exc:  # noqa: BLE001
            res = {"fehler": str(exc)[:300]}
        convo.append({"role": "user", "content": "Ergebnis: " + _json.dumps(res, ensure_ascii=False, default=str)[:8000]})
    if log:
        event("Home Assistant (Jarvis): " + ", ".join(log)[:200])
    return {"say": f"Das war mehr, als ich in einem Zug erledigen kann, {USER_TITLE}. Bitte etwas genauer."}


_run_pending_agent = _run_pending


async def _run_pending(p: dict) -> str:
    if p["kind"] != "ha_agent":
        return await _run_pending_agent(p)
    d = p["data"]
    try:
        res = await _agent_tool(d["tool"], d["args"])
    except Exception as exc:  # noqa: BLE001
        res = {"fehler": str(exc)[:300]}
    resume = d["convo"] + [{"role": "user", "content": "Vom Nutzer bestätigt und ausgeführt. Ergebnis: " + _json.dumps(res, ensure_ascii=False, default=str)[:8000]}]
    a = await ha_agent(d["text"], [], d.get("dev") or "?", steps=5, resume=resume)
    return a["say"]  # braucht ein weiterer Schritt wieder ein "Ja", ist das die Frage


# =====================================================================
# Apps und Systeme ueberwachen (z. B. eine eigene App mit Website,
# Pruefseite, AMP-Server, HiDrive). Arten: http, json, tcp, amp, webdav.
# Gespeichert in secrets.json unter "systems" (Passwoerter nur dort).
# =====================================================================
SYS_TYPES = {"http": "Website", "json": "Prüfseite (JSON)", "tcp": "Port", "amp": "AMP-Panel", "webdav": "WebDAV / HiDrive"}
SYS_MAX = 40
_sys_state: dict[str, dict] = {}
_sys_wake = asyncio.Event()


def _sys_init() -> None:
    with _db_lock, _db() as con:
        con.executescript("""
        CREATE TABLE IF NOT EXISTS system_checks (id INTEGER PRIMARY KEY, ts REAL, sid TEXT, ok INTEGER, ms INTEGER, err TEXT);
        CREATE INDEX IF NOT EXISTS system_checks_sid_ts ON system_checks(sid, ts);
        """)


def _sys_list(s: dict | None = None) -> list[dict]:
    raw = (s if s is not None else _secrets_load()).get("systems") or []
    out = []
    for x in raw if isinstance(raw, list) else []:
        if isinstance(x, dict) and x.get("id") and x.get("type") in SYS_TYPES and str(x.get("url") or "").strip():
            out.append(x)
    return out[:SYS_MAX]


def _sys_clean(x: dict, old: dict | None) -> dict | None:
    if not isinstance(x, dict):
        return None
    t = str(x.get("type") or "")
    if t not in SYS_TYPES:
        return None
    sid = str(x.get("id") or "")
    if not _re.fullmatch(r"[a-z0-9]{4,16}", sid):
        sid = _secrets.token_hex(4)
    pw = str(x.get("password") or "")
    if (not pw or pw.startswith("••")) and old and old.get("id") == sid:
        pw = old.get("password", "") if not x.get("clear_password") else ""
    if pw.startswith("••"):
        pw = ""
    return {"id": sid, "type": t, "name": str(x.get("name") or "").strip()[:60], "group": str(x.get("group") or "").strip()[:40],
            "url": str(x.get("url") or "").strip()[:300], "user": str(x.get("user") or "").strip()[:120], "password": pw[:300],
            "expect": str(x.get("expect") or "").strip()[:200], "insecure": bool(x.get("insecure")), "off": bool(x.get("off"))}


def _sys_public(x: dict) -> dict:
    d = {k: v for k, v in x.items() if k != "password"}
    d["password"] = _mask(x.get("password", ""))
    d["has_password"] = bool(x.get("password"))
    return d


def _sys_label(x: dict) -> str:
    n = x.get("name") or _urlparse(x["url"] if "://" in x["url"] else "//" + x["url"]).hostname or x["url"]
    return f"{x['group']}: {n}" if x.get("group") else n


def _sys_http_url(u: str) -> str:
    return u if _re.match(r"^https?://", u, _re.I) else "https://" + u


def _sys_client(x: dict, timeout: float = 15.0) -> httpx.AsyncClient:
    return httpx.AsyncClient(timeout=timeout, follow_redirects=True, verify=not x.get("insecure"),
                             headers={"User-Agent": "JarvisHUD-Monitor/1.0"})


def _err_name(exc: Exception) -> str:
    if isinstance(exc, httpx.ConnectTimeout) or isinstance(exc, asyncio.TimeoutError):
        return "Zeitüberschreitung"
    if isinstance(exc, httpx.ConnectError):
        m = str(exc)
        if "CERTIFICATE" in m.upper():
            return "Zertifikat ungültig"
        if "Name or service" in m or "getaddrinfo" in m or "nodename" in m:
            return "Adresse unbekannt (DNS)"
        return "keine Verbindung"
    if isinstance(exc, ConnectionRefusedError):
        return "Verbindung abgelehnt"
    if isinstance(exc, _socket.gaierror):
        return "Adresse unbekannt (DNS)"
    if isinstance(exc, OSError) and not isinstance(exc, httpx.HTTPError):
        return "keine Verbindung"
    if isinstance(exc, httpx.HTTPError):
        return type(exc).__name__.replace("Error", "-Fehler")
    return str(exc)[:120] or type(exc).__name__


async def _chk_http(x: dict) -> dict:
    url = _sys_http_url(x["url"])
    async with _sys_client(x) as c:
        r = await c.get(url)
    if r.status_code >= 400:
        return {"ok": False, "err": f"HTTP {r.status_code}"}
    if x.get("expect") and x["expect"].lower() not in r.text.lower():
        return {"ok": False, "err": f"Text „{x['expect'][:40]}“ fehlt"}
    return {"ok": True, "detail": f"HTTP {r.status_code}"}


async def _chk_json(x: dict) -> dict:
    """Pruefseite der App: {"ok": true, "checks": {"datenbank": {"ok": true, "msg": "…"}, …}}"""
    url = _sys_http_url(x["url"])
    h = {"Accept": "application/json"}
    if x.get("password"):
        h.update({"X-Jarvis-Token": x["password"], "Authorization": f"Bearer {x['password']}"})
    async with _sys_client(x) as c:
        r = await c.get(url, headers=h)
    if r.status_code in (401, 403):
        return {"ok": False, "err": "Schlüssel abgelehnt"}
    try:
        j = r.json()
    except Exception:
        return {"ok": False, "err": f"HTTP {r.status_code}, keine JSON-Antwort"}
    if not isinstance(j, dict):
        return {"ok": False, "err": "unerwartete Antwort"}
    raw = j.get("checks") or {}
    subs = []
    items = raw.items() if isinstance(raw, dict) else ((str(i.get("name", "?")), i) for i in raw if isinstance(i, dict)) if isinstance(raw, list) else []
    for name, v in items:
        if isinstance(v, dict):
            subs.append({"name": str(name)[:40], "ok": bool(v.get("ok")), "msg": str(v.get("msg") or v.get("error") or "")[:120]})
        else:
            subs.append({"name": str(name)[:40], "ok": bool(v), "msg": ""})
    subs = subs[:20]
    if isinstance(j.get("ok"), bool):
        ok = j["ok"]
    elif "status" in j:
        ok = str(j.get("status", "")).lower() in ("ok", "up", "online", "healthy")
    else:
        ok = bool(subs)
    bad = [s["name"] for s in subs if not s["ok"]]
    if r.status_code >= 400 and not subs:
        return {"ok": False, "err": f"HTTP {r.status_code}"}
    return {"ok": bool(ok) and not bad, "sub": subs, "err": ("gestört: " + ", ".join(bad)) if bad else ("" if ok else str(j.get("msg") or "meldet Fehler")[:120]),
            "detail": f"{len(subs) - len(bad)}/{len(subs)} Teile ok" if subs else "meldet ok"}


async def _chk_tcp(x: dict) -> dict:
    u = x["url"].strip()
    p = _urlparse(u if "://" in u else "//" + u)
    host, port = p.hostname, p.port
    if not host or not port:
        return {"ok": False, "err": "Adresse als host:port angeben"}
    _, w = await asyncio.wait_for(asyncio.open_connection(host, port), timeout=8)
    w.close()
    try:
        await w.wait_closed()
    except Exception:  # noqa: BLE001
        pass
    return {"ok": True, "detail": f"Port {port} offen"}


def _amp_pct(m: dict, key: str) -> str:
    v = (m or {}).get(key) or {}
    return f"{v.get('Percent')} %" if isinstance(v, dict) and v.get("Percent") is not None else ""


async def _chk_amp(x: dict) -> dict:
    base = _sys_http_url(x["url"]).rstrip("/")
    async with _sys_client(x) as c:
        if not x.get("user"):
            r = await c.get(base)
            return {"ok": r.status_code < 400, "err": "" if r.status_code < 400 else f"HTTP {r.status_code}", "detail": "Panel erreichbar (ohne Anmeldung)"}
        h = {"Accept": "application/json", "Content-Type": "application/json"}
        r = await c.post(f"{base}/API/Core/Login", json={"username": x["user"], "password": x.get("password", ""), "token": "", "rememberMe": False}, headers=h)
        if r.status_code >= 400:
            return {"ok": False, "err": f"Anmeldung: HTTP {r.status_code}"}
        lj = r.json() if r.content else {}
        sid = lj.get("sessionID") if isinstance(lj, dict) else None
        if not lj.get("success") or not sid:
            return {"ok": False, "err": "Anmeldung abgelehnt (" + str(lj.get("resultReason") or "Benutzer/Passwort prüfen")[:60] + ")"}
        h2 = {**h, "Authorization": f"Bearer {sid}"}
        try:
            r = await c.post(f"{base}/API/Core/GetStatus", json={"SESSIONID": sid}, headers=h2)
            stj = r.json() if r.status_code < 400 and r.content else {}
            subs, detail = [], []
            met = stj.get("Metrics") if isinstance(stj, dict) else None
            for k, lab in (("CPU Usage", "CPU"), ("Memory Usage", "RAM")):
                p = _amp_pct(met, k)
                if p:
                    detail.append(f"{lab} {p}")
            found: set[str] = set()
            want = [w.strip().lower() for w in _re.split(r"[,;\n]+", x.get("expect", "")) if w.strip()]
            try:
                r = await c.post(f"{base}/API/ADSModule/GetInstances", json={"SESSIONID": sid}, headers=h2)
                tj = r.json() if r.status_code < 400 and r.content else None
                inst = []
                targets = tj if isinstance(tj, list) else (tj.get("result") if isinstance(tj, dict) else None) or []
                for t in targets if isinstance(targets, list) else []:
                    for i in (t.get("AvailableInstances") or []) if isinstance(t, dict) else []:
                        if isinstance(i, dict) and i.get("Module") != "ADS":
                            inst.append({"name": str(i.get("FriendlyName") or i.get("InstanceName") or "?"), "iname": str(i.get("InstanceName") or ""),
                                         "running": bool(i.get("Running")), "app": (i.get("AppState") if isinstance(i.get("AppState"), int) else None)})
                for i in inst:
                    if want and i["name"].lower() not in want and i["iname"].lower() not in want:
                        continue
                    found.update({i["name"].lower(), i["iname"].lower()})
                    subs.append({"name": i["name"][:40], "ok": i["running"], "msg": "läuft" if i["running"] else "gestoppt"})
                if inst:
                    detail.insert(0, f"{sum(i['running'] for i in inst)}/{len(inst)} Instanzen an")
            except Exception:  # noqa: BLE001
                pass
            for w in (w for w in want if w not in found):
                subs.append({"name": w[:40], "ok": False, "msg": "nicht gefunden"})
            bad = [s["name"] for s in subs if not s["ok"]]
            return {"ok": not bad, "sub": subs, "detail": ", ".join(detail) or "angemeldet", "err": ("gestoppt: " + ", ".join(bad)) if bad else ""}
        finally:
            try:
                await c.post(f"{base}/API/Core/Logout", json={"SESSIONID": sid}, headers=h2)
            except Exception:  # noqa: BLE001
                pass


_DAV_BODY = ('<?xml version="1.0" encoding="utf-8"?><d:propfind xmlns:d="DAV:"><d:prop>'
             '<d:quota-available-bytes/><d:quota-used-bytes/></d:prop></d:propfind>')


async def _chk_webdav(x: dict) -> dict:
    url = _sys_http_url(x["url"])
    if not url.endswith("/"):
        url += "/"
    auth = (x["user"], x.get("password", "")) if x.get("user") else None
    async with _sys_client(x) as c:
        r = await c.request("PROPFIND", url, auth=auth, content=_DAV_BODY, headers={"Depth": "0", "Content-Type": "application/xml"})
    if r.status_code == 401:
        return {"ok": False, "err": "Anmeldung abgelehnt (Benutzer/Passwort, WebDAV freigeschaltet?)"}
    if r.status_code not in (200, 207):
        return {"ok": False, "err": f"HTTP {r.status_code}"}
    detail = "erreichbar, angemeldet" if auth else "erreichbar"
    try:
        root = _ET.fromstring(r.content)
        free = root.find(".//{DAV:}quota-available-bytes")
        if free is not None and (free.text or "").strip().isdigit():
            gb = int(free.text) / 1e9
            detail += f", {gb:.0f} GB frei" if gb >= 10 else f", {gb:.1f} GB frei"
            lim = x.get("expect", "")
            if _re.fullmatch(r"\d+(\.\d+)?", lim) and gb < float(lim):
                return {"ok": False, "err": f"nur noch {gb:.1f} GB frei"}
    except Exception:  # noqa: BLE001
        pass
    return {"ok": True, "detail": detail}


_SYS_CHECKS = {"http": _chk_http, "json": _chk_json, "tcp": _chk_tcp, "amp": _chk_amp, "webdav": _chk_webdav}


async def _sys_run(x: dict) -> dict:
    t0 = time.perf_counter()
    try:
        res = await asyncio.wait_for(_SYS_CHECKS[x["type"]](x), timeout=40)
    except Exception as exc:  # noqa: BLE001
        res = {"ok": False, "err": _err_name(exc)}
    res["ms"] = int((time.perf_counter() - t0) * 1000)
    res.setdefault("err", "")
    res.setdefault("detail", "")
    res.setdefault("sub", [])
    return res


async def _sys_check(x: dict) -> dict:
    sid = x["id"]
    st = _sys_state.setdefault(sid, {"fails": 0})
    res = await _sys_run(x)
    st.update(res, ts=time.time())
    st["fails"] = 0 if res["ok"] else st["fails"] + 1
    if x["type"] in ("http", "json", "amp", "webdav") and not x.get("insecure"):
        u = _urlparse(_sys_http_url(x["url"]))
        if u.scheme == "https" and u.hostname and time.time() - st.get("ssl_t", 0) > 6 * 3600:
            try:
                st["ssl_days"] = await asyncio.to_thread(_ssl_days, u.hostname, u.port or 443)
            except Exception:  # noqa: BLE001
                st["ssl_days"] = None
            st["ssl_t"] = time.time()
    _q("INSERT INTO system_checks(ts, sid, ok, ms, err) VALUES(?, ?, ?, ?, ?)", (time.time(), sid, int(res["ok"]), res["ms"], res["err"]))
    label, key = _sys_label(x), f"sys:{sid}"
    if st["fails"] >= 2:
        alarm_raise(key, "rot", "System", f"{label} gestört ({res['err']})")
        st["down_since"] = st.get("down_since") or time.time()
    elif res["ok"] and st.get("down_since"):
        mins = int((time.time() - st.pop("down_since")) / 60)
        alarm_clear(key)
        announce(f"{label} funktioniert wieder" + (f", nach etwa {mins} Minuten." if mins >= 2 else "."), "info", push_too=True, source="System")
    elif res["ok"]:
        alarm_clear(key)
    days = st.get("ssl_days")
    if days is not None and days <= 14:
        alarm_raise(f"sysssl:{sid}", "orange" if days <= 3 else "gelb", "System", f"Zertifikat von {label} läuft in {max(0, int(days))} Tagen ab")
    else:
        alarm_clear(f"sysssl:{sid}")
    return st


async def _sys_loop() -> None:
    while True:
        try:
            items = [x for x in _sys_list() if not x.get("off")]
            ids = {x["id"] for x in items}
            for sid in list(_sys_state):
                if sid not in ids:
                    _sys_state.pop(sid, None)
                    alarm_clear(f"sys:{sid}")
                    alarm_clear(f"sysssl:{sid}")
            if items:
                await asyncio.gather(*(_sys_check(x) for x in items))
                emit("systems", {"bad": sum(1 for x in items if not _sys_state.get(x["id"], {}).get("ok", True))})
            _q("DELETE FROM system_checks WHERE ts<?", (time.time() - 30 * 86400,))
        except Exception as exc:  # noqa: BLE001
            print(f"System-Pruefung: {exc}", flush=True)
        _sys_wake.clear()
        try:
            await asyncio.wait_for(_sys_wake.wait(), timeout=300)
        except asyncio.TimeoutError:
            pass


_SECRETS_HOOKS.append(lambda: _sys_wake.set())


def _sys_overview() -> dict:
    since = time.time() - 86400
    groups: dict[str, dict] = {}
    for x in _sys_list():
        st = dict(_sys_state.get(x["id"]) or {})
        rows = _q("SELECT ts, ok, ms FROM system_checks WHERE sid=? AND ts>? ORDER BY ts", (x["id"], since))
        item = {"id": x["id"], "name": x.get("name") or x["url"], "type": x["type"], "type_name": SYS_TYPES[x["type"]],
                "url": x["url"] if x["type"] != "tcp" else "", "off": x.get("off", False),
                "ok": st.get("ok"), "ms": st.get("ms"), "err": st.get("err", ""), "detail": st.get("detail", ""), "sub": st.get("sub", []),
                "ts": st.get("ts"), "ssl_days": st.get("ssl_days"),
                "uptime": round(100 * sum(r["ok"] for r in rows) / len(rows), 1) if rows else None,
                "history": [[int(r["ts"]), r["ms"] if r["ok"] else -1] for r in rows][-288:]}
        g = groups.setdefault(x.get("group") or "Weitere Systeme", {"name": x.get("group") or "Weitere Systeme", "items": []})
        g["items"].append(item)
    out = []
    for g in groups.values():
        act = [i for i in g["items"] if not i["off"]]
        g["total"], g["ok"] = len(act), sum(1 for i in act if i["ok"])
        g["bad"] = [i["name"] for i in act if i["ok"] is False]
        out.append(g)
    return {"groups": out, "types": SYS_TYPES}


@app.get("/j/systems")
async def systems_get():
    return JSONResponse(_sys_overview(), headers={"Cache-Control": "no-store"})


@app.post("/j/systems/check")
async def systems_check_now():
    _sys_wake.set()
    await asyncio.sleep(4)
    return JSONResponse(_sys_overview(), headers={"Cache-Control": "no-store"})


@app.get("/j/systems/config")
async def systems_config_get():
    return JSONResponse({"systems": [_sys_public(x) for x in (_secrets_load().get("systems") or []) if isinstance(x, dict)],
                         "types": SYS_TYPES}, headers={"Cache-Control": "no-store"})


@app.put("/j/systems/config")
async def systems_config_put(request: Request):
    try:
        d = await request.json()
        items = d.get("systems")
        assert isinstance(items, list)
    except Exception:
        return JSONResponse({"detail": "Kein gueltiges JSON"}, status_code=400)
    s = _secrets_load()
    old = {x.get("id"): x for x in (s.get("systems") or []) if isinstance(x, dict)}
    new = [c for c in (_sys_clean(x, old.get(x.get("id")) if isinstance(x, dict) else None) for x in items[:SYS_MAX]) if c]
    s["systems"] = new
    _secrets_save(s)
    _sys_wake.set()
    return await systems_config_get()


@app.post("/j/systems/test")
async def systems_test(request: Request):
    try:
        x = (await request.json()).get("system")
    except Exception:
        x = None
    old = {o.get("id"): o for o in (_secrets_load().get("systems") or []) if isinstance(o, dict)}
    c = _sys_clean(x, old.get(x.get("id")) if isinstance(x, dict) else None)
    if not c or not c["url"]:
        return JSONResponse({"ok": False, "msg": "Art und Adresse fehlen."})
    r = await _sys_run(c)
    msg = (r["detail"] or "in Ordnung") if r["ok"] else r["err"]
    if r["sub"]:
        msg += " · " + ", ".join(f"{s['name']} {'✓' if s['ok'] else '✗'}" for s in r["sub"][:8])
    return JSONResponse({"ok": r["ok"], "msg": f"{msg} ({r['ms']} ms)"})


# Briefing: gestoerte Systeme mitnehmen
_briefing_data_p2 = briefing_data


async def briefing_data(weather: str = "") -> dict:  # noqa: F811
    out = await _briefing_data_p2(weather)
    if _sys_state:
        ov = _sys_overview()["groups"]
        out["app_systeme"] = {g["name"]: ({"gestört": g["bad"]} if g["bad"] else "alles in Ordnung") for g in ov if g["total"]}
    return out


# Sprachbefehl: "Läuft ChallengeMe?", "Status von HiDrive", "Sind alle Systeme online?"
_STATUS_WORDS = _re.compile(r"\b(status|zustand|online|offline|erreichbar|läuft|laufen|funktionier\w*|in ordnung|ok|gestört|down|alles gut)\b")


def _sys_say(g: dict) -> str:
    if not g["total"]:
        return f"Für {g['name']} ist nichts aktiv."
    if not g["bad"]:
        return f"{g['name']}: alle {g['total']} Systeme laufen." if g["total"] > 1 else f"{g['name']} läuft."
    det = []
    for i in g["items"]:
        if i["ok"] is False:
            det.append(f"{i['name']} ({i['err']})" if i["err"] else i["name"])
    return f"{g['name']}: {len(det)} von {g['total']} gestört, nämlich {', '.join(det)}."


async def _sys_intent(text: str, low: str, dev: str) -> dict | None:
    if not _STATUS_WORDS.search(low):
        return None
    items = _sys_list()
    if not items:
        return None
    ov = _sys_overview()["groups"]
    hit = [g for g in ov if g["name"].lower() != "weitere systeme" and _re.search(r"\b" + _re.escape(g["name"].lower()) + r"\b", low)]
    if not hit:
        names = [(g, i) for g in ov for i in g["items"] if len(i["name"]) >= 3 and _re.search(r"\b" + _re.escape(i["name"].lower()) + r"\b", low)]
        if names:
            g, i = names[0]
            if i["ok"] is None:
                return {"handled": True, "say": f"{i['name']} wurde noch nicht geprüft, {USER_TITLE}."}
            return {"handled": True, "say": f"{i['name']} " + (f"läuft, {i['detail']}." if i["ok"] else f"ist gestört: {i['err']}.")}
        if not _re.search(r"\b(alle|meine)\s+(app-?)?(systeme|dienste|apps)\b", low):
            return None
        hit = ov
    return {"handled": True, "say": " ".join(_sys_say(g) for g in hit)}


_phase3_intent = phase2_intent


async def phase2_intent(text: str, dev: str) -> dict | None:  # noqa: F811
    low = text.lower().strip()
    p = _pending.get(dev)
    if not (p and time.time() - p["ts"] < 180):
        try:
            r = await _sys_intent(text, low, dev)
        except Exception as exc:  # noqa: BLE001
            print(f"Sprachbefehl (Systeme): {exc}", flush=True)
            r = None
        if r:
            return r
    return await _phase3_intent(text, dev)


@app.on_event("startup")
async def _start_systems() -> None:
    if PREFS_UPSTREAM:
        return
    _sys_init()
    asyncio.create_task(_sys_loop())


# =====================================================================
# Gehirn ordnen: jeder Eintrag bekommt ein Thema und ein kurzes Detail.
# Im Netz entsteht ein Pfad: Nutzer -> Dokument/Quelle -> Thema -> Detail,
# Themen sind untereinander verlinkt (statt 1000 Einzeleintraege "Pantoprazol ...").
# Doppelte Angaben (gleiches Thema + gleiches Detail) werden zusammengelegt.
# Dazu: Gedaechtnis neu ordnen oder ganz zuruecksetzen.
# =====================================================================
PLAIN_FIELDS |= {"user_name"}
_ORG_SKIP_KINDS = ("tagebuch", "websuche", "mail")


def _brain_init() -> None:
    with _db_lock, _db() as con:
        cols = {r[1] for r in con.execute("PRAGMA table_info(facts)").fetchall()}
        for c in ("topic", "detail", "about"):
            if c not in cols:
                con.execute(f"ALTER TABLE facts ADD COLUMN {c} TEXT")
        con.execute("CREATE INDEX IF NOT EXISTS facts_topic ON facts(topic)")
        cols = {r[1] for r in con.execute("PRAGMA table_info(files)").fetchall()}
        if "label" not in cols:  # Art + Datum des Dokuments, z. B. "Medikamentenplan 01.03.2025"
            con.execute("ALTER TABLE files ADD COLUMN label TEXT")


def _tkey(t: str) -> str:
    return _re.sub(r"\s+", " ", _re.sub(r"[„“\"'.,:;!?()]", " ", str(t or "").lower())).strip()


def _topics_known(limit: int = 250) -> list[str]:
    return [r["topic"] for r in _q("SELECT topic, COUNT(*) AS n FROM facts WHERE topic IS NOT NULL AND topic!='' "
                                   "GROUP BY lower(topic) ORDER BY n DESC LIMIT ?", (limit,))]


def _topic_canon(topic: str, known: dict[str, str]) -> str:
    """Gleiches Ding = gleicher Knoten: Schreibweise eines schon bekannten Themas uebernehmen."""
    t = _re.sub(r"\s+", " ", str(topic or "")).strip(" -–:;,.")[:60]
    k = _tkey(t)
    if not k:
        return ""
    if k in known:
        return known[k]
    for kk, name in known.items():  # "Pantoprazol 40 mg" -> "Pantoprazol"
        if len(kk) >= 5 and (k.startswith(kk + " ") or kk.startswith(k + " ") and len(k) >= 5):
            return name if len(kk) <= len(k) else t
    known[k] = t
    return t


def _set_topic(fid: int, topic: str, detail: str, about: str, known: dict[str, str]) -> bool:
    """Thema/Detail speichern. Gibt es dieselbe Angabe zum selben Thema schon, wird dieser Eintrag geloescht (False)."""
    topic = _topic_canon(topic, known)
    detail = _re.sub(r"\s+", " ", str(detail or "")).strip()[:90]
    about = _topic_canon(about, known) if about and _tkey(about) != _tkey(topic) else ""
    if topic and detail:
        dup = _q("SELECT id FROM facts WHERE id!=? AND lower(topic)=lower(?) AND lower(detail)=lower(?) AND status!='abgelehnt' "
                 "ORDER BY ts LIMIT 1", (fid, topic, detail), one=True)
        if dup:
            if about:
                _q("UPDATE facts SET about=COALESCE(NULLIF(about,''), ?) WHERE id=?", (about, dup["id"]))
            _q("DELETE FROM facts WHERE id=?", (fid,))
            return False
    _q("UPDATE facts SET topic=?, detail=?, about=? WHERE id=?", (topic, detail, about, fid))
    return True


_known_map_cache: dict[str, str] = {}


def _known_map() -> dict[str, str]:
    return {_tkey(t): t for t in _topics_known(2000)}


_DOC_FACTS_SYS = (
    "Du pflegst das Langzeitgedächtnis eines persönlichen Assistenten. Lies das Dokument des Nutzers und gib die dauerhaft "
    "nützlichen Angaben über den Nutzer und sein Leben zurück: Adresse, Wohnung (Größe, Miete, Nebenkosten, Vermieter), Verträge, "
    "Kundennummern, Beträge mit Zeitraum, Fristen, Personen und Firmen mit ihrer Rolle, Fahrzeuge, Arbeitgeber, Gesundheit "
    "(Medikamente mit Dosis, Einnahmezeit, wofür; Ärzte, Diagnosen, Klinikaufenthalte, Termine). Keine Passwörter, PINs, TANs, "
    "IBAN oder Kartennummern. Erfinde nichts.\n"
    "Ordne jede Angabe einem THEMA zu: das Ding, um das es geht, kurz und immer gleich geschrieben (z. B. „Pantoprazol“ ohne Dosis, "
    "„Dr. Meier (Hausarzt)“, „Wohnung“, „Auto“, „Refluxkrankheit“). DETAIL ist die Angabe selbst, kurz, ohne den Themen-Namen "
    "(z. B. „Einnahme 18 Uhr“, „40 mg“, „verordnet von Dr. Meier“). Jede Angabe nur einmal, nichts doppelt. Hängt ein Thema mit einem "
    "anderen zusammen (Medikament wegen Krankheit, Arzt behandelt Krankheit), nenne das andere Thema in „about“.\n"
    "Antworte nur als JSON: {\"doc\":{\"title\":\"Art des Dokuments, z. B. Medikamentenplan, Arztbrief, Mietvertrag\",\"date\":\"TT.MM.JJJJ oder leer\"},"
    "\"facts\":[{\"text\":\"eigenständiger Satz mit Bezug, z. B. Laut Medikamentenplan nimmt der Nutzer Pantoprazol um 18 Uhr.\","
    "\"kind\":\"fakt|person|projekt|plan|vorliebe\",\"topic\":\"…\",\"detail\":\"…\",\"about\":\"…\"}]}. Ohne Brauchbares: {\"facts\":[]}")


async def _file_facts(f: dict, text: str = "") -> int | None:  # noqa: F811
    """Wie vorher, aber mit Thema/Detail/Dokument-Art. Neu lernen ersetzt die alten Fakten dieser Datei."""
    text = text or await _file_text(f)
    if not text or len(text.strip()) < 40:
        _docfacts_mark(f["id"])
        return 0
    known_list = _topics_known(200)
    hint = ("\n\nSchon bekannte Themen (genau so schreiben, wenn dasselbe gemeint ist): " + ", ".join(known_list)) if known_list else ""
    r = await ai_chat([{"role": "system", "content": _DOC_FACTS_SYS + hint},
                       {"role": "user", "content": f"Datei: {f['name']}\n\n{text[:20000]}"}],
                      max_tokens=5000, temperature=0.1, json_mode=True, timeout=180,
                      external=(_secrets_load().get("mem_learn") or "extern").lower() != "lokal")
    if not r.get("text"):
        return None
    d = _ai_json(r.get("text", "")) or {}
    doc = d.get("doc") if isinstance(d.get("doc"), dict) else {}
    label = " ".join(x for x in (str(doc.get("title") or "").strip()[:50], str(doc.get("date") or "").strip()[:12]) if x)
    if label:
        _q("UPDATE files SET label=? WHERE id=?", (label, f["id"]))
    _q("DELETE FROM facts WHERE ref LIKE ?", (f"file:{f['id']}#f%",))
    known = _known_map()
    n = 0
    for i, x in enumerate((d.get("facts") or [])[:80]):
        if not isinstance(x, dict):
            continue
        txt = str(x.get("text", "")).strip()
        if len(txt) < 8 or _SECRET_RE.search(txt):
            continue
        fid = fact_add(txt, str(x.get("kind", "fakt")), label or f["name"], f"file:{f['id']}#f{i}", "ok", f["ts"], unique_ref=True)
        if fid and _set_topic(fid, str(x.get("topic") or ""), str(x.get("detail") or ""), str(x.get("about") or ""), known):
            n += 1
    _docfacts_mark(f["id"])
    _graph_cache["t"] = 0.0
    return n


_ORG_SYS = ("Du ordnest das Gedächtnis eines persönlichen Assistenten. Ordne jedem Eintrag ein THEMA zu (das Ding, um das es geht, "
            "kurz und immer gleich geschrieben, z. B. „Pantoprazol“ ohne Dosis, „Lena (Tochter)“, „Wohnung“, „Kaffee“) und ein "
            "kurzes DETAIL (die Angabe selbst ohne den Themen-Namen, höchstens 8 Wörter, z. B. „Einnahme 18 Uhr“, „trinkt morgens Espresso“). "
            "Hängt das Thema mit einem anderen zusammen (Medikament wegen Krankheit, Person arbeitet bei Firma), nenne es in „about“. "
            "Nimm ein schon bekanntes Thema, wenn dasselbe gemeint ist. Antworte nur als JSON: "
            '{"items":[{"id":1,"topic":"…","detail":"…","about":""}]}')
_FILE_CHUNK_RE = _re.compile(r"^file:\d+#(\d+|s|n)$")


async def mem_organize(batches: int = 3, size: int = 40) -> dict:
    """Eintraege ohne Thema nachtraeglich ordnen (je Lauf ein paar Pakete) und Doppelte zusammenlegen."""
    out = {"geordnet": 0, "doppelt": 0, "offen": 0}
    mode = (_secrets_load().get("mem_learn") or "extern").lower()
    if mode == "aus":
        return out
    ph = ",".join("?" * len(_ORG_SKIP_KINDS))
    for _ in range(batches):
        rows = [r for r in _q(f"SELECT id, text, ref FROM facts WHERE topic IS NULL AND status!='abgelehnt' AND kind NOT IN ({ph}) "
                              "AND (ref IS NULL OR ref NOT LIKE 'cal:%') ORDER BY ts DESC LIMIT 400", _ORG_SKIP_KINDS)
                if not _FILE_CHUNK_RE.match(r["ref"] or "")][:size]
        if not rows:
            break
        known_list = _topics_known(200)
        lines = "\n".join(f"{r['id']}: {r['text'][:400]}" for r in rows)
        r = await ai_chat([{"role": "system", "content": _ORG_SYS + (("\nBekannte Themen: " + ", ".join(known_list)) if known_list else "")},
                           {"role": "user", "content": lines}], max_tokens=3500, temperature=0.1, json_mode=True,
                          external=(mode != "lokal"), timeout=150)
        d = _ai_json(r.get("text", "")) or {}
        items = {int(x["id"]): x for x in (d.get("items") or []) if isinstance(x, dict) and str(x.get("id", "")).isdigit()}
        if not items:
            break  # keine KI erreichbar: naechstes Mal
        known = _known_map()
        for row in rows:
            x = items.get(row["id"])
            if not x or not str(x.get("topic") or "").strip():
                _q("UPDATE facts SET topic='' WHERE id=?", (row["id"],))  # nichts Passendes: nicht nochmal fragen
                continue
            if _set_topic(row["id"], str(x["topic"]), str(x.get("detail") or ""), str(x.get("about") or ""), known):
                out["geordnet"] += 1
            else:
                out["doppelt"] += 1
    # Eintraege ohne Thema aus derselben Datei mit gleichem Text: zusammenlegen
    for r in _q("SELECT lower(text) AS t, COUNT(*) AS n, MIN(id) AS keep FROM facts GROUP BY lower(text) HAVING n > 1 LIMIT 500"):
        _q("DELETE FROM facts WHERE lower(text)=? AND id!=?", (r["t"], r["keep"]))
        out["doppelt"] += r["n"] - 1
    out["offen"] = len([r for r in _q(f"SELECT ref FROM facts WHERE topic IS NULL AND status!='abgelehnt' AND kind NOT IN ({ph}) "
                                      "AND (ref IS NULL OR ref NOT LIKE 'cal:%')",
                                      _ORG_SKIP_KINDS) if not _FILE_CHUNK_RE.match(r["ref"] or "")])
    if out["geordnet"] or out["doppelt"]:
        _graph_cache["t"] = 0.0
    return out


_learn_once_org = learn_once


async def learn_once() -> dict:  # noqa: F811
    out = await _learn_once_org()
    try:
        o = await mem_organize()
        out["geordnet"], out["doppelt"] = o["geordnet"], o["doppelt"]
    except Exception as exc:  # noqa: BLE001
        print(f"Gedächtnis ordnen: {exc}", flush=True)
    return out


@app.post("/j/mem/organize")
async def mem_organize_now():
    o = await mem_organize(batches=10)
    return JSONResponse({"ok": True, **o, "msg": f"{o['geordnet']} Einträge geordnet, {o['doppelt']} doppelte zusammengelegt"
                                                  + (f", {o['offen']} noch offen (läuft im Hintergrund weiter)." if o["offen"] else ".")})


@app.post("/j/mem/reset")
async def mem_reset(request: Request):
    """scope=ordnen: alles neu sortieren (nichts geht verloren, Dokumente werden neu gelesen).
    scope=alles: Gedaechtnis leeren (Dateien, Notizen und Verlauf bleiben, werden aber nicht neu gelernt)."""
    try:
        scope = str((await request.json()).get("scope", ""))
    except Exception:
        scope = ""
    if scope == "ordnen":
        _q("DELETE FROM facts WHERE ref LIKE 'file:%#f%'")
        _q("UPDATE facts SET topic=NULL, detail=NULL, about=NULL")
        _kv_set("docfacts_done", [])
        _graph_cache["t"] = 0.0
        n = (_q("SELECT COUNT(*) AS n FROM files WHERE learned=1", one=True) or {}).get("n", 0)
        return JSONResponse({"ok": True, "msg": f"Wird neu geordnet. {n} Dokumente werden neu gelesen (je Lernlauf 2, alle 5 Minuten)."})
    if scope == "alles":
        n = (_q("SELECT COUNT(*) AS n FROM facts", one=True) or {}).get("n", 0)
        _q("DELETE FROM facts")
        _q("UPDATE files SET learned=0")
        _kv_set("docfacts_done", [])
        _kv_set("unread_retry", {})
        _kv_set("learn_msg", (_q("SELECT MAX(id) AS m FROM messages", one=True) or {}).get("m") or 0)
        _kv_set("learn_knowledge", (_q("SELECT MAX(id) AS m FROM knowledge", one=True) or {}).get("m") or 0)
        _qvec_cache.clear()
        _graph_cache["t"] = 0.0
        emit("mem", {"reset": True})
        return JSONResponse({"ok": True, "msg": f"Gedächtnis geleert ({n} Einträge). Jarvis lernt ab jetzt neu."})
    return JSONResponse({"ok": False, "msg": "Unbekannte Auswahl."}, status_code=400)


# ----- Im Gespraech: zu jedem Treffer alles zum selben Thema mitgeben (verlinkt statt verstreut) -----
def _topic_lines(ids: list[int], limit: int = 14) -> str:
    if not ids:
        return ""
    ph = ",".join("?" * len(ids))
    tops = {r["topic"] for r in _q(f"SELECT topic FROM facts WHERE id IN ({ph}) AND topic IS NOT NULL AND topic!=''", tuple(ids))}
    if not tops:
        return ""
    abouts = {r["about"] for r in _q(f"SELECT about FROM facts WHERE lower(topic) IN ({','.join('?' * len(tops))}) AND about!=''",
                                     tuple(t.lower() for t in tops)) if r["about"]}
    allt = list(tops | abouts)[:8]
    out = []
    for t in allt:
        rows = _q("SELECT id, detail, text, about FROM facts WHERE lower(topic)=lower(?) AND status!='abgelehnt' AND detail!='' "
                  "ORDER BY ts DESC LIMIT 300", (t,))
        if rows:
            abouts = {r["about"] for r in rows if r["about"]}
            parts = []
            for _, label, _info in _collapse_details([(r["id"], r["detail"], r["text"]) for r in rows]):
                if label not in parts:
                    parts.append(label)
            out.append(f"- {t}: " + "; ".join(parts[:limit]) + (f" (zu {', '.join(sorted(abouts))})" if abouts else ""))
    return ("Zusammenhänge im Gedächtnis (alles zum selben Thema):\n" + "\n".join(out)) if out else ""


_mem_context_hits_org = mem_context_hits


async def mem_context_hits(q: str) -> tuple[str, list]:  # noqa: F811
    ctx, hits = await _mem_context_hits_org(q)
    if hits:
        try:
            more = _topic_lines([h["id"] for h in hits])
        except Exception:  # noqa: BLE001
            more = ""
        if more:
            ctx += "\n\n" + more
    return ctx, hits


_mem_answer_org = mem_answer


async def mem_answer(q: str, probe: str = "", hits: list | None = None) -> dict:  # noqa: F811
    if hits is None:
        hits = await mem_search(probe or q, k=_SRC_LIMIT)
    try:  # Eintraege zum selben Thema dazunehmen (Pantoprazol -> Einnahmezeiten, Dosis, wofuer)
        ids = {h["id"] for h in hits}
        tops = {r["topic"] for r in _q(f"SELECT topic FROM facts WHERE id IN ({','.join('?' * len(ids))}) AND topic!=''", tuple(ids))
                if r["topic"]} if ids else set()
        for t in list(tops)[:4]:
            for r in _q("SELECT * FROM facts WHERE lower(topic)=lower(?) AND status!='abgelehnt' ORDER BY ts DESC LIMIT 10", (t,)):
                if r["id"] not in ids and len(hits) < 30:
                    hits.append(_fact_view(r, 0.0))
                    ids.add(r["id"])
    except Exception as exc:  # noqa: BLE001
        print(f"Gedächtnis-Antwort: {exc}", flush=True)
    return await _mem_answer_org(q, probe, hits)



# ----- Wiederkehrende Angaben zusammenfassen (z. B. "Einnahme Fr 11.12.2026 20:00 Uhr" x 40 -> ein Knoten) -----
_DATE_RE = _re.compile(r"\b(\d{1,2})\.(\d{1,2})\.(\d{2,4})\b")
_TIME_RE = _re.compile(r"\b(\d{1,2})(?:[:.](\d{2})\b(?:\s*uhr)?|\s*uhr\b)", _re.I)


def _times(text: str) -> list[str]:
    text = _DATE_RE.sub(" ", text or "")
    return [f"{int(m.group(1)):02d}:{m.group(2) or '00'}" for m in _TIME_RE.finditer(text) if int(m.group(1)) < 24]
_WD_RE = _re.compile(r"\b(mo|di|mi|do|fr|sa|so|montag|dienstag|mittwoch|donnerstag|freitag|samstag|sonntag)\b\.?,?", _re.I)
_MONTHS_DE = ["Januar", "Februar", "März", "April", "Mai", "Juni", "Juli", "August", "September", "Oktober", "November", "Dezember"]


def _date_of(text: str):
    m = _DATE_RE.search(text or "")
    if not m:
        return None
    d, mo, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
    try:
        return _dt.date(y + 2000 if y < 100 else y, mo, d)
    except ValueError:
        return None


def _repeat_base(text: str) -> str:
    t = _re.sub(r"\([^)]*\)", " ", _DATE_RE.sub(" ", text or ""))
    t = _TIME_RE.sub(" ", t)
    t = _WD_RE.sub(" ", t)
    t = _re.sub(r"\b(am|um|uhr|termin|den|ab)\b", " ", t, flags=_re.I)
    return _re.sub(r"[\s,.:;·–-]+", " ", t).strip()


def _collapse_details(items: list[tuple], min_n: int = 3) -> list[tuple]:
    """items: (key, detail, full_text). Gibt (keys, label, info) zurueck. Angaben mit Datum und gleichem Rest
    (z. B. "Einnahme") werden ab min_n zu einer Zeile: "Einnahme täglich 08:00 + 20:00 Uhr (11.12.–31.12.2026)"."""
    groups: dict[str, list] = {}
    single = []
    for key, det, full in items:
        d = _date_of(det) or _date_of(full)
        if d:
            groups.setdefault(_repeat_base(det).lower() or "termin", []).append((key, det, full, d))
        else:
            single.append(([key], det, full))
    # Ohne Datum: gleiche Angabe zu verschiedenen Uhrzeiten ("Einnahme 18 Uhr", "Einnahme 22 Uhr") -> eine Zeile,
    # fast gleiche Saetze -> eine Zeile (die anderen stehen in den Details)
    out: list[tuple] = []
    tgroups: dict[str, list] = {}
    rest = []
    for keys, det, full in single:
        if _TIME_RE.search(det) and _repeat_base(det):
            tgroups.setdefault(_repeat_base(det).lower(), []).append((keys, det, full))
        else:
            rest.append((keys, det, full))
    for base, lst in tgroups.items():
        if len(lst) < 2:
            rest += lst
            continue
        times = sorted({t for x in lst for t in _times(x[1])})
        out.append(([k for x in lst for k in x[0]], f"{_repeat_base(lst[0][1])} {' + '.join(times)} Uhr", "\n".join(x[2] for x in lst)))
    for keys, det, full in rest:
        low = det.lower()
        toks = set(_re.findall(r"\w+", low))
        hit = None
        for i, o in enumerate(out):
            ot = set(_re.findall(r"\w+", o[1].lower()))
            if _difflib.SequenceMatcher(None, low, o[1].lower()).ratio() > 0.85 or (toks and ot and (toks <= ot or ot <= toks) and min(len(toks), len(ot)) >= 2):
                hit = i
                break
        if hit is not None:
            o = out[hit]
            out[hit] = (o[0] + list(keys), o[1] if len(o[1]) >= len(det) else det, o[2] + "\n" + full)
            continue
        out.append((list(keys), det, full))
    for base, lst in groups.items():
        if len(lst) < min_n:
            out += [([k], det, full) for k, det, full, _ in lst]
            continue
        days = sorted({x[3] for x in lst})
        times = sorted({t for x in lst for t in (_times(x[1]) or _times(x[2]))[:1]})
        name = _repeat_base(lst[0][1]) or "Termine"
        span = (days[-1] - days[0]).days + 1
        how = "täglich" if span == len(days) and len(days) >= 3 else f"an {len(days)} Tagen"
        rng = f"{days[0]:%d.%m.}–{days[-1]:%d.%m.%Y}" if days[0] != days[-1] else f"{days[0]:%d.%m.%Y}"
        label = f"{name} {how}" + (f" {' + '.join(times)} Uhr" if times else "") + f" ({rng})"
        by_month: dict[tuple, list] = {}
        for d in days:
            by_month.setdefault((d.year, d.month), []).append(d.day)
        info = "\n".join(f"{_MONTHS_DE[m - 1]} {y}: " + ", ".join(f"{x}." for x in ds) for (y, m), ds in sorted(by_month.items()))
        if times:
            info += f"\nUhrzeiten: {', '.join(times)}"
        out.append(([x[0] for x in lst], label, info))
    return out


# ----- Wissens-Netz als Pfad: Nutzer -> Dokument/Quelle -> Thema -> Detail -----
def _build_graph() -> dict:  # noqa: F811
    g = _build_graph_p1()
    try:
        total = int((_q("SELECT COUNT(*) AS n FROM facts WHERE status!='abgelehnt'", one=True) or {}).get("n") or 0)
        rows = _q("SELECT id, ts, kind, text, source, ref, topic, detail, about FROM facts WHERE status!='abgelehnt' ORDER BY ts DESC LIMIT 20000")
        files = {str(r["id"]): r for r in _q("SELECT id, name, label, ts, summary FROM files")}
    except Exception:  # noqa: BLE001
        return g
    nodes, edges = g["nodes"], g["edges"]
    index = {n["id"]: i for i, n in enumerate(nodes)}
    by_label = {n["label"].lower(): i for i, n in enumerate(nodes) if n["type"] in ("person", "thema", "ding")}
    seen: set = set()

    def add(nid, label, kind, info=""):
        if nid in index:
            return index[nid]
        nodes.append({"id": nid, "label": _short(label, 60), "type": kind, "info": _short(info, 400), "imp": 1.0})
        index[nid] = len(nodes) - 1
        return index[nid]

    def link(a, b, w=1.0):
        if a != b and (a, b) not in seen and (b, a) not in seen:
            seen.add((a, b))
            edges.append([a, b, w])

    if not rows:
        return g
    me = add("me", _secrets_load().get("user_name") or "Ich", "person", "Du: alles, was Jarvis über dich weiß, hängt hier dran.")

    def doc(fid: str):
        f = files.get(fid)
        if not f:
            return None
        lab = f["label"] or f["name"]
        di = add("file:" + fid, lab, "ding", (f["name"] + " · " if f["label"] else "") + (f["summary"] or "Dokument"))
        link(me, di, 1.5)
        return di

    def src(name: str):
        si = add("q:" + name.lower(), name, "quelle")
        link(me, si, 1.0)
        return si

    topics: dict[str, int] = {}

    def topic(name: str, kind: str):
        k = _tkey(name)
        if k in topics:
            return topics[k]
        ti = by_label.get(name.lower())
        if ti is None:
            ti = add("t:" + k, name, "person" if kind == "person" else "thema")
        topics[k] = ti
        return ti

    shown = 0
    later = []
    tdet: dict[int, list] = {}  # Thema -> Details (werden unten zusammengefasst)
    global _known_map_cache
    _known_map_cache = _known_map()
    known_keys = sorted((k for k in _known_map_cache if len(k) >= 4), key=len, reverse=True)
    for r in rows:
        ref = r["ref"] or ""
        m = _FILE_CHUNK_RE.match(ref)
        if m:  # Dokument-Abschnitte: nur der Dokument-Knoten
            doc(ref.split(":")[1].split("#")[0])
            continue
        fm = _re.match(r"^file:(\d+)#f", ref)
        parent = doc(fm.group(1)) if fm else None
        if parent is None:
            parent = src(r["source"] or FACT_KINDS.get(r["kind"], "Gedächtnis"))
        tname, tdetail = r["topic"], r["detail"]
        if not tname and ref.startswith("cal:"):  # Kalender-Termin: Thema aus dem Titel (bekanntes Thema bevorzugt)
            m2 = _re.search(r"„([^“]+)“", r["text"])
            title = (m2.group(1) if m2 else "").strip()
            low = title.lower()
            tname = next((topics_name for k in known_keys if k in low for topics_name in [_known_map_cache.get(k, title)]), title)
            tdetail = ("Termin " + _re.sub(r"\s*\(Kalender[^)]*\)", "", r["text"].split("“", 1)[-1]).strip(" .")) if m2 else r["text"]
        if tname:
            ti = topic(tname, r["kind"])
            link(parent, ti, 1.2)
            if r["about"]:
                link(ti, topic(r["about"], "fakt"), 1.2)
            tdet.setdefault(ti, []).append((r["id"], tdetail or r["text"], r["text"], r["kind"]))
        elif shown < GRAPH_MAX_FACTS:
            typ = {"person": "person", "datei": "ding", "foto": "ding", "projekt": "thema"}.get(r["kind"], "erinnerung")
            fi = add("f:" + str(r["id"]), r["text"], typ, f"{FACT_KINDS.get(r['kind'], r['kind'])} · {r['text']}")
            link(parent, fi, 1.0)
            later.append((fi, r["text"], None))
            shown += 1
    for ti, items in tdet.items():
        kinds = {x[0]: x[3] for x in items}
        texts = {x[0]: x[2] for x in items}
        for keys, label, info in _collapse_details([(x[0], x[1], x[2]) for x in items]):
            if shown >= GRAPH_MAX_FACTS:
                break
            if len(keys) > 1:
                di = add("fg:" + str(keys[0]), label, "erinnerung", f"{len(keys)} Einträge zusammengefasst\n{info}")
            else:
                di = add("f:" + str(keys[0]), label, "erinnerung", f"{FACT_KINDS.get(kinds[keys[0]], kinds[keys[0]])} · {texts[keys[0]]}")
                later.append((di, texts[keys[0]], ti))
            link(ti, di, 1.0)
            shown += 1
    # Automatisch verlinken: nennt ein Eintrag ein anderes Thema, haengt er auch dort dran
    names = [(k, i) for k, i in topics.items() if len(k) >= 4][:1500]
    for fi, text, own in later:
        low = text.lower()
        for k, ti in names:
            if ti != own and k in low:
                link(fi, ti, 0.8)
    for a, b, w in edges:
        if a < len(nodes) and b < len(nodes):
            nodes[a]["imp"] = round(nodes[a]["imp"] + w * 0.1, 1)
            nodes[b]["imp"] = round(nodes[b]["imp"] + w * 0.1, 1)
    g["sources"] = {**g.get("sources", {}), "jarvis": total}
    g["facts"] = total
    g["shown"] = shown
    g["topics"] = len(topics)
    g["total"] = g.get("total", 0) + total
    return g


@app.on_event("startup")
async def _start_brain() -> None:
    if PREFS_UPSTREAM:
        return
    _brain_init()


# =====================================================================
# Gedanken: Jarvis teilt eine Aufgabe in einzelne Gedanken auf und arbeitet sie parallel ab.
# Mit Dateien: je Datei ein Gedanke "lesen" und ein Gedanke "verarbeiten" (wartet auf das Lesen),
# am Ende fuehrt ein Gedanke alles zur Antwort zusammen. Ohne Dateien plant die KI die Teilschritte
# (nur wenn es sich lohnt, sonst normales Gespraech).
# =====================================================================
PLAIN_FIELDS |= {"thoughts_mode", "thoughts_parallel"}
THOUGHTS_MAX_FILES = 20
_task_jobs: dict[int, asyncio.Task] = {}
_TASK_DEFAULT = "Lies die Dateien und fasse jede kurz zusammen. Nenne das Wichtigste."

_PLAN_SYS = ("Du bist der Planer von Jarvis, einem persönlichen Assistenten. Zerlege die Aufgabe des Nutzers in Teilschritte "
             "(„Gedanken“), die möglichst gleichzeitig bearbeitet werden können. Lohnt sich das nicht (einfache Frage, Smalltalk, "
             "ein Befehl, eine kurze Antwort genügt), antworte {\"steps\":[]}. Höchstens 8 Schritte. Jeder Schritt hat: "
             "title (kurz, höchstens 6 Wörter), prompt (genaue, eigenständig verständliche Anweisung), "
             "web (true, wenn er aktuelle Infos aus dem Internet braucht), after (Nummern ab 1 der Schritte, deren Ergebnis er "
             "braucht, sonst []). Plane keinen Schritt zum Zusammenfassen, der kommt automatisch. Antworte nur als JSON: "
             "{\"steps\":[{\"title\":\"…\",\"prompt\":\"…\",\"web\":false,\"after\":[]}]}")


def _thoughts_init() -> None:
    with _db_lock, _db() as con:
        con.executescript("""
        CREATE TABLE IF NOT EXISTS tasks (id INTEGER PRIMARY KEY, ts REAL, device TEXT, text TEXT, files TEXT,
            status TEXT, result TEXT, ended REAL);
        CREATE TABLE IF NOT EXISTS thoughts (id INTEGER PRIMARY KEY, task INTEGER, n INTEGER, kind TEXT, title TEXT,
            prompt TEXT, deps TEXT, file INTEGER, web INTEGER DEFAULT 0, status TEXT DEFAULT 'wartet', output TEXT,
            via TEXT, started REAL, ended REAL);
        CREATE INDEX IF NOT EXISTS thoughts_task ON thoughts(task);
        """)
        # Nach einem Neustart laufen alte Aufgaben nicht weiter
        con.execute("UPDATE thoughts SET status='abgebrochen' WHERE status IN ('wartet', 'denkt')")
        con.execute("UPDATE tasks SET status='abgebrochen', ended=? WHERE status='denkt'", (time.time(),))


@app.on_event("startup")
async def _start_thoughts() -> None:
    if PREFS_UPSTREAM:
        return
    _thoughts_init()


def _thoughts_parallel() -> int:
    try:
        return max(1, min(8, int(_secrets_load().get("thoughts_parallel") or 4)))
    except (TypeError, ValueError):
        return 4


def _task_view(tid: int, full: bool = True) -> dict | None:
    t = _q("SELECT * FROM tasks WHERE id=?", (tid,), one=True)
    if not t:
        return None
    th = _q("SELECT id, n, kind, title, deps, file, web, status, output, via, started, ended FROM thoughts WHERE task=? ORDER BY n", (tid,))
    for x in th:
        x["deps"] = _json.loads(x["deps"] or "[]")
        if not full and x["output"]:
            x["output"] = x["output"][:600]
    t["files"] = _json.loads(t["files"] or "[]")
    t["thoughts"] = th
    t["count"] = {s: sum(1 for x in th if x["status"] == s) for s in ("wartet", "denkt", "fertig", "Fehler", "abgebrochen")}
    t["paused"] = t["status"] == "denkt" and tid in _task_paused and not _task_paused[tid].is_set()
    return t


# Pausieren: laufende Schritte duerfen fertig werden, neue starten erst nach "Fortsetzen"
_task_paused: dict[int, asyncio.Event] = {}


async def task_gate(tid: int) -> None:
    ev = _task_paused.get(tid)
    if ev is not None:
        await ev.wait()


def task_pause(tid: int, on: bool) -> bool:
    if tid not in _task_jobs:
        return False
    ev = _task_paused.setdefault(tid, asyncio.Event())
    ev.clear() if on else ev.set()
    emit("task", {"id": tid, "status": "denkt", "paused": on})
    event(f"Gedanke {tid} {'pausiert' if on else 'fortgesetzt'}")
    return True


def _thought_set(thid: int, **kw) -> None:
    keys = list(kw)
    _q(f"UPDATE thoughts SET {', '.join(k + '=?' for k in keys)} WHERE id=?", (*[kw[k] for k in keys], thid))


async def _task_plan(text: str, hist: list[dict]) -> list[dict]:
    ctx = "\n".join(f"{'Nutzer' if m['role'] == 'user' else 'Jarvis'}: {m['content'][:500]}" for m in hist[-6:-1])
    r = await ai_chat([{"role": "system", "content": _PLAN_SYS},
                       {"role": "user", "content": (f"Bisheriges Gespräch:\n{ctx}\n\n" if ctx else "") + f"Aufgabe: {text}"}],
                      max_tokens=1200, temperature=0.2, json_mode=True, timeout=40,
                      external=_flag(_secrets_load(), "chat_external", True))
    d = _ai_json(r.get("text", "")) or {}
    steps = []
    for x in (d.get("steps") or [])[:8]:
        if isinstance(x, dict) and str(x.get("prompt", "")).strip():
            steps.append({"title": str(x.get("title") or x["prompt"])[:60].strip(), "prompt": str(x["prompt"])[:2000].strip(),
                          "web": bool(x.get("web")), "after": [int(a) for a in (x.get("after") or []) if str(a).isdigit()]})
    return steps


def _task_create(text: str, files: list[dict], steps: list[dict], device: str) -> int:
    tid = _q("INSERT INTO tasks(ts, device, text, files, status) VALUES(?, ?, ?, ?, ?)",
             (time.time(), device, text, _json.dumps([{"id": f["id"], "name": f["name"]} for f in files], ensure_ascii=False), "denkt"))
    n, work = 0, []

    def add(kind, title, prompt="", deps=(), file=None, web=False) -> int:
        nonlocal n
        n += 1
        return _q("INSERT INTO thoughts(task, n, kind, title, prompt, deps, file, web) VALUES(?, ?, ?, ?, ?, ?, ?, ?)",
                  (tid, n, kind, title, prompt, _json.dumps(list(deps)), file, int(web)))
    if files:
        reads = [add("lesen", f"„{f['name']}“ lesen", file=f["id"]) for f in files]
        work = [add("verarbeiten", f"„{f['name']}“ verarbeiten", text, [r], f["id"]) for f, r in zip(files, reads)]
    else:
        ids: list[int] = []
        for i, s in enumerate(steps):
            deps = [ids[a - 1] for a in s["after"] if 1 <= a <= i]
            ids.append(add("schritt", s["title"], s["prompt"], deps, web=s["web"]))
        work = ids
    if len(work) > 1 or not files:
        add("zusammenführen", "Alles zusammenführen", text, work)
    return tid


async def _thought_file(fid: int) -> tuple[dict, str]:
    f = None
    for _ in range(150):  # Datei wird evtl. noch eingelesen (hochgeladen kurz vor der Aufgabe)
        f = _q("SELECT * FROM files WHERE id=?", (fid,), one=True)
        if not f or f["status"] != "verarbeite":
            break
        await asyncio.sleep(2)
    if not f:
        raise RuntimeError("Datei nicht gefunden")
    text = (await _file_text(f)).strip()
    if not text:
        raise RuntimeError(f"Aus „{f['name']}“ konnte ich keinen Text lesen")
    return f, text


async def _thought_do(t: dict, task: dict, mem: dict[int, str], names: dict[int, str]) -> tuple[str, str]:
    """Einen Gedanken ausfuehren. Gibt (Ergebnis, ueber welche KI) zurueck."""
    ext = _flag(_secrets_load(), "chat_external", True)
    via = lambda r: _PROV_NAMES.get(r.get("provider", ""), "lokal")  # noqa: E731
    deps = _json.loads(t["deps"] or "[]")
    if t["kind"] == "lesen":
        f, text = await _thought_file(t["file"])
        mem[t["id"]] = text
        n = f"{len(text):,}".replace(",", ".")
        return f"{n} Zeichen gelesen ({f.get('how') or 'Text'}).\n\n{text[:400]}{'…' if len(text) > 400 else ''}", ""
    if t["kind"] == "verarbeiten":
        text, name = mem.get(deps[0], ""), names.get(t["file"], "Datei")
        if not text:
            raise RuntimeError("Nichts zu verarbeiten, das Lesen hat nicht geklappt")
        r = await ai_chat([{"role": "system", "content": (
            "Du bist ein einzelner Gedanke von Jarvis. Jarvis hat eine Aufgabe in Gedanken aufgeteilt; du bearbeitest nur EINE Datei. "
            f"Gesamtaufgabe des Nutzers: „{task['text']}“. Liefere alles aus dieser Datei, was für die Aufgabe wichtig ist, "
            "auf Deutsch, sachlich und vollständig (Zahlen, Daten, Namen genau übernehmen), ohne Einleitung. "
            "Steht nichts Passendes drin, sag das in einem Satz.")},
            {"role": "user", "content": f"Datei „{name}“:\n\n{_doc_pick(text, task['text'])[:DOC_FULL_CHARS]}"}],
            max_tokens=1500, temperature=0.3, timeout=150, external=ext)
        out = (r.get("text") or "").strip()
        if not out:
            raise RuntimeError("Keine KI erreichbar")
        return out, via(r)
    prev = "\n\n".join(f"### Ergebnis: {names.get(-d, d)}\n{mem[d]}" for d in deps if mem.get(d))
    if t["kind"] == "schritt":
        if t["web"]:
            r = await web_search(t["prompt"] + (f"\n\nBisherige Ergebnisse:\n{prev[:4000]}" if prev else ""))
            if r and r.get("text"):
                src = "\n".join(f"- {s['title'] or s['url']}: {s['url']}" for s in (r.get("sources") or [])[:4])
                return r["text"] + (f"\n\nQuellen:\n{src}" if src else ""), _PROV_NAMES.get(r.get("provider", ""), "") + " · Web"
        r = await ai_chat([{"role": "system", "content": (
            "Du bist ein einzelner Gedanke von Jarvis. Jarvis hat eine Aufgabe in Gedanken aufgeteilt; du erledigst nur deinen Teil. "
            f"Gesamtaufgabe des Nutzers: „{task['text']}“. Antworte auf Deutsch, sachlich und vollständig, ohne Einleitung. "
            "Erfinde nichts; was du nicht weißt, kennzeichnest du.")},
            {"role": "user", "content": (prev + "\n\n" if prev else "") + f"Dein Teil: {t['prompt']}"}],
            max_tokens=1500, temperature=0.4, timeout=150, external=ext)
        out = (r.get("text") or "").strip()
        if not out:
            raise RuntimeError("Keine KI erreichbar")
        return out, via(r)
    # zusammenfuehren
    failed = [names.get(-d, str(d)) for d in deps if not mem.get(d)]
    system = chat_system_prompt().replace("meist in ein bis drei Sätzen", "so ausführlich wie nötig") + (
        "\n\nDu hast die Aufgabe des Nutzers in einzelne Gedanken aufgeteilt, die sie parallel bearbeitet haben. "
        "Führe ihre Ergebnisse jetzt zu EINER Antwort auf die Aufgabe zusammen: geordnet, ohne Wiederholungen, mit Markdown "
        "(Überschriften, Listen) wenn es hilft. Beginne mit ein bis zwei Sätzen, die das Ergebnis direkt sagen (die werden vorgelesen). "
        "Erwähne die Gedanken selbst nicht.")
    try:
        prof = mem_profile() if _flag(_secrets_load(), "mem_context", True) else ""
    except Exception:  # noqa: BLE001
        prof = ""
    if prof:
        system += "\n\n" + prof
    user = (f"Aufgabe: {task['text']}\n\n{prev[:60000]}"
            + (f"\n\nDiese Gedanken sind gescheitert: {', '.join(failed)}. Sag kurz, was fehlt." if failed else ""))
    r = await ai_chat([{"role": "system", "content": system}, {"role": "user", "content": user}],
                      max_tokens=2500, temperature=0.4, timeout=180, external=ext)
    out = (r.get("text") or "").strip()
    if not out:
        raise RuntimeError("Keine KI erreichbar")
    return out, via(r)


async def _task_run(tid: int) -> None:
    task = _q("SELECT * FROM tasks WHERE id=?", (tid,), one=True)
    ths = _q("SELECT * FROM thoughts WHERE task=? ORDER BY n", (tid,))
    sem = asyncio.Semaphore(_thoughts_parallel())
    done = {t["id"]: asyncio.Event() for t in ths}
    mem: dict[int, str] = {}
    names: dict = {f["id"]: f["name"] for f in _json.loads(task["files"] or "[]")}
    names.update({-t["id"]: t["title"] for t in ths})

    async def one(t: dict) -> None:
        try:
            for d in _json.loads(t["deps"] or "[]"):
                if d in done:
                    await done[d].wait()
            if t["kind"] == "verarbeiten" and not any(mem.get(d) for d in _json.loads(t["deps"] or "[]")):
                _thought_set(t["id"], status="Fehler", output="Übersprungen: die Datei konnte nicht gelesen werden.", ended=time.time())
                return
            await task_gate(tid)
            async with sem:
                await task_gate(tid)
                _thought_set(t["id"], status="denkt", started=time.time())
                emit("thought", {"task": tid, "id": t["id"], "status": "denkt"})
                try:
                    out, via = await _thought_do(t, task, mem, names)
                    if t["kind"] != "lesen":
                        mem[t["id"]] = out
                    _thought_set(t["id"], status="fertig", output=out[:20000], via=via, ended=time.time())
                except asyncio.CancelledError:
                    raise
                except Exception as exc:  # noqa: BLE001
                    _thought_set(t["id"], status="Fehler", output=str(exc)[:500], ended=time.time())
                emit("thought", {"task": tid, "id": t["id"], "status": "fertig"})
        finally:
            done[t["id"]].set()

    try:
        await asyncio.gather(*(one(t) for t in ths))
        last = _q("SELECT * FROM thoughts WHERE task=? ORDER BY n DESC LIMIT 1", (tid,), one=True)
        ok = last and last["status"] == "fertig"
        result = last["output"] if ok else "Das hat leider nicht geklappt: " + ((last or {}).get("output") or "keine KI erreichbar") + "."
        if ok and last["kind"] == "verarbeiten":  # nur eine Datei: Ergebnis direkt
            result = last["output"]
        _q("UPDATE tasks SET status=?, result=?, ended=? WHERE id=?", ("fertig" if ok else "Fehler", result, time.time(), tid))
        n = len(ths)
        event(f"Aufgabe in {n} Gedanken erledigt: {task['text'][:60]}")
    except asyncio.CancelledError:
        _q("UPDATE thoughts SET status='abgebrochen', ended=? WHERE task=? AND status IN ('wartet', 'denkt')", (time.time(), tid))
        _q("UPDATE tasks SET status='abgebrochen', ended=? WHERE id=?", (time.time(), tid))
    finally:
        _task_jobs.pop(tid, None)
        _task_paused.pop(tid, None)
        emit("task", {"id": tid, "status": (_q("SELECT status FROM tasks WHERE id=?", (tid,), one=True) or {}).get("status", "")})


@app.post("/j/tasks")
async def tasks_add(request: Request):
    """Aufgabe in Gedanken aufteilen und starten. {"text", "files": [ids], "messages": [...]}.
    Ohne Dateien plant die KI; lohnt sich das nicht, kommt {"simple": true} zurueck (normales Gespraech)."""
    try:
        data = await request.json()
    except Exception:
        return JSONResponse({"detail": "Kein gueltiges JSON"}, status_code=400)
    text = str(data.get("text") or "").strip()[:4000]
    ids = [int(x) for x in (data.get("files") or []) if str(x).isdigit()][:THOUGHTS_MAX_FILES]
    files = [f for f in (_q("SELECT id, name FROM files WHERE id=?", (i,), one=True) for i in dict.fromkeys(ids)) if f]
    if not files and not text:
        return JSONResponse({"ok": False, "msg": "Keine Aufgabe"}, status_code=400)
    if not files and (_secrets_load().get("thoughts_mode") or "auto") == "dateien":
        return JSONResponse({"ok": True, "simple": True})
    if not files and text and _WK_LIKELY.search(text.lower()):  # "Bau dir …" -> Werkstatt-Gedanke
        jid = _wk_start(_re.sub(r"^\s*(jarvis[\s,]*)?(neue\s+funktion\s*:\s*)?", "", text, flags=_re.I).strip(), _device_id(request))
        tid = (_q("SELECT task FROM selfbuild WHERE id=?", (jid,), one=True) or {}).get("task")
        return JSONResponse({"ok": True, **(_task_view(tid) or {})})
    text = text or _TASK_DEFAULT
    steps: list[dict] = []
    if not files:
        hist = [{"role": m.get("role"), "content": str(m.get("content", ""))} for m in (data.get("messages") or [])
                if isinstance(m, dict) and m.get("role") in ("user", "assistant")]
        try:
            steps = await _task_plan(text, hist)
        except Exception as exc:  # noqa: BLE001
            print(f"Gedanken-Plan: {exc}", flush=True)
        if len(steps) < 2:
            return JSONResponse({"ok": True, "simple": True})
    tid = _task_create(text, files, steps, _device_id(request))
    _task_jobs[tid] = asyncio.create_task(_task_run(tid))
    return JSONResponse({"ok": True, **(_task_view(tid) or {})})


@app.get("/j/tasks")
async def tasks_list(limit: int = 30):
    """Menue "Gedanken": alle Aufgaben (neueste zuerst) mit Zaehlern, dazu Dateien, die gerade eingelesen werden."""
    rows = _q("SELECT id, ts, device, text, files, status, ended, substr(result, 1, 300) AS preview FROM tasks ORDER BY id DESC LIMIT ?",
              (max(1, min(200, limit)),))
    for r in rows:
        cnt = {x["status"]: x["n"] for x in _q("SELECT status, COUNT(*) AS n FROM thoughts WHERE task=? GROUP BY status", (r["id"],))}
        r["count"], r["n"] = cnt, sum(cnt.values())
        r["files"] = _json.loads(r["files"] or "[]")
        r["paused"] = r["status"] == "denkt" and r["id"] in _task_paused and not _task_paused[r["id"]].is_set()
    reading = _q("SELECT id, ts, name FROM files WHERE status='verarbeite' ORDER BY ts DESC LIMIT 20")
    reading = [f for f in reading if f["id"] not in globals().get("_bg_files", ())]  # die stehen schon als Gedanke da
    running = (_q("SELECT COUNT(*) AS n FROM tasks WHERE status='denkt'", one=True) or {}).get("n", 0)
    return JSONResponse({"tasks": rows, "reading": reading, "running": running}, headers={"Cache-Control": "no-store"})


@app.delete("/j/tasks/{tid}")
async def tasks_del(tid: int):
    if tid in _task_jobs:
        return JSONResponse({"ok": False, "msg": "Läuft noch, erst stoppen."}, status_code=409)
    _q("DELETE FROM thoughts WHERE task=?", (tid,))
    _q("DELETE FROM tasks WHERE id=?", (tid,))
    return JSONResponse({"ok": True})


@app.post("/j/tasks/clear")
async def tasks_clear():
    """Alle fertigen, abgebrochenen und fehlgeschlagenen Aufgaben aus der Liste entfernen."""
    ids = [r["id"] for r in _q("SELECT id FROM tasks WHERE status!='denkt'") if r["id"] not in _task_jobs]
    for i in ids:
        _q("DELETE FROM thoughts WHERE task=?", (i,))
        _q("DELETE FROM tasks WHERE id=?", (i,))
    return JSONResponse({"ok": True, "n": len(ids)})


@app.get("/j/tasks/live")
async def tasks_live():
    """Fuer das Gehirn: laufende Aufgaben und die der letzten 2 Minuten, mit ihren Gedanken (ohne lange Ergebnisse)."""
    rows = _q("SELECT id FROM tasks WHERE status='denkt' OR ended>? ORDER BY id DESC LIMIT 4", (time.time() - 120,))
    out = []
    for r in rows:
        t = _task_view(r["id"], False)
        if t:
            t.pop("result", None)
            for x in t["thoughts"]:
                x.pop("output", None)
            out.append(t)
    return JSONResponse({"tasks": out, "now": time.time()}, headers={"Cache-Control": "no-store"})


@app.get("/j/tasks/{tid}")
async def tasks_one(tid: int, full: int = 0):
    t = _task_view(tid, bool(full))
    if not t:
        return JSONResponse({"detail": "Nicht gefunden"}, status_code=404)
    return JSONResponse(t, headers={"Cache-Control": "no-store"})


@app.post("/j/tasks/{tid}/stop")
async def tasks_stop(tid: int):
    job = _task_jobs.get(tid)
    if job:
        ev = _task_paused.get(tid)
        if ev:
            ev.set()
        job.cancel()
    return JSONResponse({"ok": True})


@app.post("/j/tasks/{tid}/pause")
async def tasks_pause(tid: int):
    return JSONResponse({"ok": task_pause(tid, True)})


@app.post("/j/tasks/{tid}/resume")
async def tasks_resume(tid: int):
    return JSONResponse({"ok": task_pause(tid, False)})


# "Jarvis, pausiere den Gedanken" / "mach weiter" / "beende die Gedanken"
_TH_PAUSE = _re.compile(r"\b(pausier\w*|halte?\s+.*\ban)\b.*\b(gedanken?|aufgaben?)\b|\b(gedanken?|aufgaben?)\b.*\bpausier\w*", _re.I)
_TH_RESUME = _re.compile(r"\b(setz\w*|mach\w*|führ\w*|fuehr\w*)\b.*\b(gedanken?|aufgaben?)\b.*\b(fort|weiter)\b"
                         r"|\b(fortsetzen|weitermachen)\b.*\b(gedanken?|aufgaben?)\b|\b(gedanken?|aufgaben?)\b.*\b(fortsetzen|weitermachen)\b", _re.I)
_TH_STOP = _re.compile(r"\b(beend\w*|stopp\w*|stop|brich\w*|abbrechen)\b.*\b(gedanken?|aufgaben?)\b|\b(gedanken?|aufgaben?)\b.*\b(beenden|stoppen|abbrechen)\b", _re.I)


async def _th_talk(low: str) -> dict | None:
    kind = "stop" if _TH_STOP.search(low) else "pause" if _TH_PAUSE.search(low) else "resume" if _TH_RESUME.search(low) else ""
    if not kind:
        return None
    ids = sorted(_task_jobs, reverse=True)
    if kind == "resume":
        ids = [i for i in ids if i in _task_paused and not _task_paused[i].is_set()]
    elif kind == "pause":
        ids = [i for i in ids if not (i in _task_paused and not _task_paused[i].is_set())]
    if not ids:
        return {"handled": True, "say": {"stop": "Es läuft gerade kein Gedanke", "pause": "Es läuft gerade kein Gedanke",
                                         "resume": "Es ist kein Gedanke pausiert"}[kind] + f", {USER_TITLE}."}
    if not _re.search(r"\balle\b", low):
        ids = ids[:1]
    for i in ids:
        if kind == "stop":
            await tasks_stop(i)
        else:
            task_pause(i, kind == "pause")
    what = (_q("SELECT text FROM tasks WHERE id=?", (ids[0],), one=True) or {}).get("text", "")[:60] if len(ids) == 1 else f"{len(ids)} Gedanken"
    verb = {"stop": "beendet", "pause": "pausiert", "resume": "läuft weiter"}[kind]
    return {"handled": True, "say": f"Erledigt, {USER_TITLE}. „{what}“ {'ist ' if kind != 'resume' else ''}{verb}."}



# =====================================================================
# Kamera-Erkennung: Objekte mit Rahmen und Namen, neue Objekte anlernen.
# Die Erkennung laeuft im Browser (TensorFlow.js, COCO-SSD + MobileNet). Bibliothek und
# Modelle laedt das HUD beim ersten Mal aus dem Netz (npm + Google-Speicher) und legt sie
# unter DATA_DIR/vision ab; danach kommt alles vom eigenen Server.
# Angelernte Objekte (Merkmals-Vektoren + Vorschaubild) liegen auf dem Server (kv vision_learned),
# damit PC und Handy dasselbe kennen. Am PC geht /j/vision/* an den Server.
# =====================================================================
VISION_DIR = DATA_DIR / "vision"
VISION_LIBS = {
    "tf.min.js": ("@tensorflow/tfjs", "4.22.0", "package/dist/tf.min.js"),
    "coco-ssd.min.js": ("@tensorflow-models/coco-ssd", "2.2.3", "package/dist/coco-ssd.min.js"),
    "posenet.min.js": ("@tensorflow-models/posenet", "2.2.2", "package/dist/posenet.min.js"),  # Haltung: Hände, Kopf, Hüfte, Knie
}
VISION_MODELS = ("savedmodel/ssdlite_mobilenet_v2/", "tfjs/mobilenet_v1_0.50_224/", "savedmodel/posenet/mobilenet/float/050/")
_vision_locks: dict[str, asyncio.Lock] = {}


async def _vision_cached(rel: str, fetch) -> Path | None:
    """Liefert die Datei aus dem Cache, laedt sie sonst einmal mit fetch() (-> bytes) nach."""
    path = VISION_DIR / rel
    if path.is_file():
        return path
    lock = _vision_locks.setdefault(rel, asyncio.Lock())
    async with lock:
        if path.is_file():
            return path
        try:
            data = await fetch()
        except Exception as e:  # noqa: BLE001
            event(f"Kamera-Erkennung: Laden von {rel} fehlgeschlagen ({e})")
            return None
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(path.name + ".part")
        tmp.write_bytes(data)
        tmp.replace(path)
        return path


@app.get("/vision/lib/{name}")
async def vision_lib(name: str) -> Response:
    if name not in VISION_LIBS:
        return Response("Nicht gefunden", status_code=404)
    pkg, ver, member = VISION_LIBS[name]

    async def fetch() -> bytes:
        url = f"https://registry.npmjs.org/{pkg}/-/{pkg.split('/')[-1]}-{ver}.tgz"
        async with httpx.AsyncClient(timeout=180.0, follow_redirects=True) as c:
            r = await c.get(url)
            r.raise_for_status()
        with _tarfile.open(fileobj=io.BytesIO(r.content), mode="r:gz") as t:
            f = t.extractfile(member)
            if f is None:
                raise RuntimeError("Datei fehlt im Paket")
            return f.read()

    path = await _vision_cached(f"lib/{ver}/{name}", fetch)
    if not path:
        return Response("Bibliothek konnte nicht geladen werden", status_code=502)
    return FileResponse(path, media_type="text/javascript", headers={"Cache-Control": "max-age=604800"})


@app.get("/vision/m/{rel:path}")
async def vision_model(rel: str) -> Response:
    if ".." in rel or not rel.startswith(VISION_MODELS) or not _re.fullmatch(r"[\w./-]+", rel):
        return Response("Nicht gefunden", status_code=404)
    name = rel.rsplit("/", 1)[-1]
    if not (name == "model.json" or _re.fullmatch(r"model-stride(8|16)\.json", name) or _re.fullmatch(r"group\d+-shard\d+of\d+(\.bin)?", name)):
        return Response("Nicht gefunden", status_code=404)

    async def fetch() -> bytes:
        async with httpx.AsyncClient(timeout=120.0, follow_redirects=True) as c:
            r = await c.get("https://storage.googleapis.com/tfjs-models/" + rel)
            r.raise_for_status()
            return r.content

    path = await _vision_cached("m/" + rel, fetch)
    if not path:
        return Response("Modell konnte nicht geladen werden", status_code=502)
    mt = "application/json" if name.endswith(".json") else "application/octet-stream"
    return FileResponse(path, media_type=mt, headers={"Cache-Control": "max-age=604800"})


# ---------------- Externe Kameras (RTSP, Bild-/MJPEG-Adresse, Home Assistant) ----------------
# Liste liegt auf dem Server (kv cams). Bilder holt das HUD, das die Kamera erreicht:
# RTSP/HTTP-Kameras im Heimnetz holt das PC-HUD selbst (/cams/{id}/snap), Home-Assistant-Kameras der Server (/j/cams/{id}/snap).
# RTSP braucht ffmpeg (System oder Python-Paket imageio-ffmpeg). Eine laufende Verbindung je Kamera, endet nach 20 s ohne Abruf.
_cams_cache: dict = {"t": 0.0, "list": []}
_rtsp: dict[str, dict] = {}
RTSP_PATHS = ["", "/live", "/stream1", "/stream0", "/h264", "/onvif1", "/11", "/12", "/live/ch0", "/live/ch00_0", "/ch0_0.h264",
              "/cam/realmonitor?channel=1&subtype=0", "/Streaming/Channels/101", "/h264Preview_01_main", "/av0_0", "/videoMain",
              "/livestream/11", "/media/video1", "/user=admin_password=_channel=1_stream=0.sdp"]


def _cam_public(c: dict) -> dict:
    url = str(c.get("url") or "")
    m = _re.match(r"^(\w+://)([^@/]*@)?(.*)$", url)
    shown = (m.group(1) + ("***@" if m.group(2) else "") + m.group(3)) if m else url
    return {"id": c["id"], "name": c.get("name", ""), "kind": c.get("kind", "http"), "url": shown, "entity": c.get("entity", "")}


async def _cams_all(fresh: bool = False) -> list[dict]:
    if not PREFS_UPSTREAM:
        v = _kv_get("cams", [])
        return v if isinstance(v, list) else []
    if fresh or time.time() - _cams_cache["t"] > 30:
        try:
            async with httpx.AsyncClient(timeout=10.0, verify=_backend_verify()) as c:
                r = await c.get(PREFS_UPSTREAM + "/j/cams", params={"raw": 1}, headers=_auth_headers())
            _cams_cache.update(t=time.time(), list=r.json().get("cams", []))
        except Exception:  # noqa: BLE001
            pass
    return _cams_cache["list"]


@app.get("/j/cams")
async def cams_list(request: Request, raw: int = 0):
    cams = await _cams_all()
    if raw and request.headers.get("authorization"):  # nur das PC-HUD (Server-Passwort) bekommt die Zugangsdaten
        return JSONResponse({"cams": cams})
    return JSONResponse({"cams": [_cam_public(c) for c in cams]}, headers={"Cache-Control": "no-store"})


@app.post("/j/cams")
async def cams_save(request: Request):
    b = await request.json()
    cams = _kv_get("cams", []) or []
    kind = b.get("kind") if b.get("kind") in ("rtsp", "http", "ha") else "http"
    name = " ".join(str(b.get("name") or "").split())[:40] or "Kamera"
    url, entity = str(b.get("url") or "").strip()[:500], str(b.get("entity") or "").strip()[:120]
    if kind == "ha" and not entity.startswith("camera."):
        return JSONResponse({"detail": "Home-Assistant-Kamera wählen"}, status_code=400)
    if kind == "rtsp" and not url.lower().startswith(("rtsp://", "rtsps://")):
        return JSONResponse({"detail": "Adresse muss mit rtsp:// beginnen"}, status_code=400)
    if kind == "http" and not url.lower().startswith(("http://", "https://")):
        return JSONResponse({"detail": "Adresse muss mit http:// beginnen"}, status_code=400)
    old = next((c for c in cams if c.get("id") == b.get("id")), None)
    if old and "***@" in url:  # Passwort nicht geändert
        url = old.get("url", "")
    item = {"id": old["id"] if old else _secrets.token_hex(4), "name": name, "kind": kind, "url": url, "entity": entity}
    cams = [item if c is old else c for c in cams] if old else [*cams, item][:20]
    _kv_set("cams", cams)
    return JSONResponse({"ok": True, "cam": _cam_public(item)})


@app.post("/j/cams/delete")
async def cams_delete(request: Request):
    cid = (await request.json()).get("id")
    _kv_set("cams", [c for c in (_kv_get("cams", []) or []) if c.get("id") != cid])
    return JSONResponse({"ok": True})


@app.get("/j/cams/ha")
async def cams_ha_list():
    try:
        sts = await ha_states(True)
    except Exception as exc:  # noqa: BLE001
        return JSONResponse({"detail": str(exc)}, status_code=400)
    return JSONResponse({"cams": [{"entity": s["entity_id"], "name": _ha_name(s)} for s in sts if s.get("entity_id", "").startswith("camera.")]})


def _ffmpeg() -> str:
    p = _shutil.which("ffmpeg")
    if p:
        return p
    try:
        import imageio_ffmpeg  # type: ignore
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:  # noqa: BLE001
        return ""


def _jpeg_frames(buf: bytearray) -> tuple[bytes | None, bytearray]:
    """Letztes vollständiges JPEG aus dem Puffer, Rest bleibt."""
    last = None
    while True:
        s = buf.find(b"\xff\xd8")
        if s < 0:
            return last, bytearray()
        e = buf.find(b"\xff\xd9", s + 2)
        if e < 0:
            return last, buf[s:]
        last, buf = bytes(buf[s:e + 2]), buf[e + 2:]


async def _rtsp_run(cid: str, url: str, fps: int = 5, width: int = 1280) -> None:
    st = _rtsp[cid]
    exe = _ffmpeg()
    if not exe:
        st["error"] = "ffmpeg fehlt (am PC: ffmpeg installieren, z. B. winget install ffmpeg)"
        return
    args = [exe, "-loglevel", "error", "-rtsp_transport", "tcp", "-i", url, "-an", "-vf", f"fps={fps},scale='min({width},iw)':-2",
            "-f", "image2pipe", "-vcodec", "mjpeg", "-q:v", "6", "pipe:1"]
    if url.lower().startswith(("http://", "https://")):
        args[3:5] = []
    try:
        proc = await asyncio.create_subprocess_exec(*args, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
    except Exception as exc:  # noqa: BLE001
        st["error"] = f"ffmpeg startet nicht: {exc}"
        return
    st["proc"], buf = proc, bytearray()
    try:
        while time.time() - st["used"] < 20:
            chunk = await asyncio.wait_for(proc.stdout.read(65536), timeout=15)
            if not chunk:
                break
            buf += chunk
            frame, buf = _jpeg_frames(buf)
            if frame:
                st.update(frame=frame, t=time.time(), error="")
            if len(buf) > 8_000_000:
                buf = bytearray()
    except asyncio.TimeoutError:
        st["error"] = "Kamera liefert kein Bild"
    finally:
        if proc.returncode is None:
            proc.kill()
        err = (await proc.stderr.read()).decode("utf-8", "replace").strip()[-300:] if proc.stderr else ""
        if err and not st.get("frame"):
            st["error"] = "Kamera: " + err
        st["proc"] = None


async def _rtsp_frame(cid: str, url: str, wait: float = 12.0, fps: int = 5, width: int = 1280) -> tuple[bytes | None, str]:
    # Je Kamera und Einstellung (Bildrate, Breite) eine eigene ffmpeg-Verbindung: zwei Fenster mit
    # unterschiedlicher Einstellung stören sich nicht. Unbenutzte enden nach 20 s von selbst.
    cid = f"{cid}|{fps}|{width}"
    st = _rtsp.get(cid)
    if not st or st.get("url") != url:
        st = _rtsp[cid] = {"url": url, "frame": None, "t": 0.0, "error": "", "proc": None, "task": None, "used": time.time()}
    st["used"] = time.time()
    if not st.get("task") or st["task"].done():
        if st.get("error") and time.time() - st.get("err_t", 0) < 5:
            return None, st["error"]
        st["error"], st["frame"] = "", None
        st["task"] = asyncio.create_task(_rtsp_run(cid, url, fps, width))
    end = time.time() + wait
    while time.time() < end and not st.get("frame") and not (st["task"].done() and st.get("error")):
        await asyncio.sleep(0.1)
    if st.get("error"):
        st["err_t"] = time.time()
    return st.get("frame"), st.get("error") or ("" if st.get("frame") else "Kamera liefert kein Bild")


async def _http_frame(url: str) -> tuple[bytes | None, str]:
    """Einzelbild (JPEG/PNG) oder erstes Bild eines MJPEG-Streams."""
    try:
        async with httpx.AsyncClient(timeout=10.0, follow_redirects=True, verify=False) as c:
            async with c.stream("GET", url) as r:
                if r.status_code == 401:
                    return None, "Kamera will Benutzer/Passwort (in die Adresse: http://user:pass@…)"
                r.raise_for_status()
                if "multipart" not in r.headers.get("content-type", ""):
                    return await r.aread(), ""
                buf = bytearray()
                async for chunk in r.aiter_bytes():
                    buf += chunk
                    frame, _rest = _jpeg_frames(buf)
                    if frame:
                        return frame, ""
                    if len(buf) > 5_000_000:
                        break
    except Exception as exc:  # noqa: BLE001
        return None, f"Kamera nicht erreichbar ({exc.__class__.__name__})"
    return None, "Kein Bild erhalten"


def _snap_opts(fps, w) -> tuple[int, int]:
    """Stream-Einstellung aus der Anfrage: Bildrate 1-15, Breite 0 (= Original, höchstens 1920) oder 160-1920."""
    try:
        f = max(1, min(15, int(fps or 5)))
    except (TypeError, ValueError):
        f = 5
    try:
        wd = int(w or 0)
    except (TypeError, ValueError):
        wd = 0
    wd = 1920 if wd <= 0 else max(160, min(1920, wd))
    return f, wd


def _shrink_jpeg(raw: bytes, width: int, mime: str = "image/jpeg") -> tuple[bytes, str]:
    """Einzelbilder (HTTP, Home Assistant) auf die gewünschte Breite verkleinern, wenn Pillow da ist."""
    if width >= 1920:
        return raw, mime
    try:
        from PIL import Image  # optional
        im = Image.open(io.BytesIO(raw))
        if im.width <= width:
            return raw, mime
        im = im.convert("RGB")
        im.thumbnail((width, width * 4))
        out = io.BytesIO()
        im.save(out, "JPEG", quality=80)
        return out.getvalue(), "image/jpeg"
    except Exception:  # noqa: BLE001
        return raw, mime


async def _cam_snap(cid: str, fps=None, w=None) -> Response:
    fps, width = _snap_opts(fps, w)
    cam = next((c for c in await _cams_all() if c.get("id") == cid), None)
    if not cam:
        cam = next((c for c in await _cams_all(True) if c.get("id") == cid), None)
    if not cam:
        return JSONResponse({"detail": "Kamera unbekannt"}, status_code=404)
    if cam["kind"] == "ha":
        try:
            s = _secrets_load()
            base = s["ha_url"].rstrip("/").removesuffix("/api")
            async with httpx.AsyncClient(timeout=15.0) as c:
                r = await c.get(f"{base}/api/camera_proxy/{cam['entity']}", headers={"Authorization": f"Bearer {s['ha_token']}"})
            r.raise_for_status()
            img, mt = _shrink_jpeg(r.content, width, r.headers.get("content-type", "image/jpeg"))
            return Response(img, media_type=mt, headers={"Cache-Control": "no-store"})
        except Exception as exc:  # noqa: BLE001
            return JSONResponse({"detail": f"Home Assistant: {exc}"}, status_code=502)
    if cam["kind"] == "rtsp":
        frame, err = await _rtsp_frame(cid, cam["url"], fps=fps, width=width)
    else:
        frame, err = await _http_frame(cam["url"])
        if frame:
            frame, _mt = _shrink_jpeg(frame, width)
    if not frame:
        return JSONResponse({"detail": err}, status_code=502)
    return Response(frame, media_type="image/jpeg", headers={"Cache-Control": "no-store"})


@app.get("/j/cams/{cid}/snap")
async def cams_snap_server(cid: str, fps: int = 5, w: int = 0):
    return await _cam_snap(cid, fps, w)


@app.get("/cams/{cid}/snap")
async def cams_snap_local(cid: str, fps: int = 5, w: int = 0):
    """Kameras im Heimnetz: das HUD holt das Bild selbst (am PC das PC-HUD).
    fps/w = Stream-Einstellung des Fensters (Bildrate, Breite in Pixeln, 0 = Original)."""
    return await _cam_snap(cid, fps, w)


@app.post("/cams/probe")
async def cams_probe(request: Request):
    """Probiert eine Kamera-Adresse (bei RTSP auch übliche Pfade) und sagt, was geht."""
    b = await request.json()
    url = str(b.get("url") or "").strip()
    if "***@" in url:  # gespeichertes Passwort verwenden
        old = next((c for c in await _cams_all(True) if c.get("id") == b.get("id")), None)
        url = old.get("url", url) if old else url
    if url.lower().startswith(("http://", "https://")):
        frame, err = await _http_frame(url)
        return JSONResponse({"ok": bool(frame), "url": url, "detail": err})
    if not url.lower().startswith("rtsp://"):
        return JSONResponse({"ok": False, "detail": "Adresse muss mit rtsp:// oder http:// beginnen"})
    exe = _ffmpeg()
    if not exe:
        return JSONResponse({"ok": False, "detail": "ffmpeg fehlt (am PC: winget install ffmpeg)"})
    m = _re.match(r"^(rtsp://[^/?]+)(.*)$", url)
    base, path = m.group(1), m.group(2)
    tries = [path] if path not in ("", "/") else RTSP_PATHS

    async def one(p: str) -> bool:
        try:
            proc = await asyncio.create_subprocess_exec(exe, "-loglevel", "error", "-rtsp_transport", "tcp", "-i", base + p,
                                                        "-frames:v", "1", "-f", "null", "-", stdout=asyncio.subprocess.DEVNULL,
                                                        stderr=asyncio.subprocess.PIPE)
            try:
                _o, err = await asyncio.wait_for(proc.communicate(), timeout=8)
            except asyncio.TimeoutError:
                proc.kill()
                return False
            one.last = err.decode("utf-8", "replace").strip()[-200:]
            return proc.returncode == 0
        except Exception:  # noqa: BLE001
            return False
    one.last = ""
    for p in tries:
        if await one(p):
            return JSONResponse({"ok": True, "url": base + p})
        if "401" in one.last or "Unauthorized" in one.last:
            return JSONResponse({"ok": False, "detail": "Kamera will Benutzer/Passwort: rtsp://benutzer:passwort@…"})
        if "Connection refused" in one.last or "timed out" in one.last.lower():
            break
    return JSONResponse({"ok": False, "detail": "Kein Bild über RTSP. " + (one.last or "Keine Antwort.")})


@app.post("/cams/scan")
async def cams_scan():
    """Sucht im eigenen Netz nach Kameras: ONVIF-Suche + offene Kamera-Ports (RTSP 554/8554, Web 80/8080/8000, Tuya 6668, XMeye 34567)."""
    import socket
    ips = set()
    for addrs in psutil.net_if_addrs().values():
        for a in addrs:
            if a.family == socket.AF_INET and not a.address.startswith(("127.", "169.254.")) and a.netmask in ("255.255.255.0", "255.255.254.0", "255.255.252.0"):
                ips.add(a.address)
    nets = sorted({ip.rsplit(".", 1)[0] for ip in ips})[:3]
    ports = {554: "RTSP", 8554: "RTSP", 80: "Web", 8080: "Web", 8000: "Web/ONVIF", 6668: "Tuya", 34567: "XMeye"}
    sem = asyncio.Semaphore(200)
    found: dict[str, dict] = {}

    async def probe(ip: str, port: int):
        async with sem:
            try:
                _r, w = await asyncio.wait_for(asyncio.open_connection(ip, port), timeout=0.8)
                w.close()
                found.setdefault(ip, {"ip": ip, "ports": [], "onvif": False})["ports"].append(f"{port} {ports[port]}")
            except Exception:  # noqa: BLE001
                pass

    async def onvif():
        msg = ('<?xml version="1.0" encoding="UTF-8"?><e:Envelope xmlns:e="http://www.w3.org/2003/05/soap-envelope" '
               'xmlns:w="http://schemas.xmlsoap.org/ws/2004/08/addressing" xmlns:d="http://schemas.xmlsoap.org/ws/2005/04/discovery" '
               'xmlns:dn="http://www.onvif.org/ver10/network/wsdl"><e:Header><w:MessageID>uuid:' + _secrets.token_hex(16) +
               '</w:MessageID><w:To>urn:schemas-xmlsoap-org:ws:2005:04:discovery</w:To><w:Action>'
               'http://schemas.xmlsoap.org/ws/2005/04/discovery/Probe</w:Action></e:Header><e:Body><d:Probe><d:Types>dn:NetworkVideoTransmitter'
               '</d:Types></d:Probe></e:Body></e:Envelope>').encode()
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.setblocking(False)
        try:
            s.sendto(msg, ("239.255.255.250", 3702))
            end = time.time() + 3
            while time.time() < end:
                try:
                    data, addr = s.recvfrom(65535)
                    xa = _re.search(rb"XAddrs>([^<]+)<", data)
                    f = found.setdefault(addr[0], {"ip": addr[0], "ports": [], "onvif": False})
                    f["onvif"], f["xaddr"] = True, (xa.group(1).decode(errors="ignore") if xa else "")
                except BlockingIOError:
                    await asyncio.sleep(0.1)
        except OSError:
            pass
        finally:
            s.close()

    tasks = [probe(f"{n}.{i}", p) for n in nets for i in range(1, 255) for p in ports]
    await asyncio.gather(onvif(), *tasks)
    own = ips
    res = sorted((f for f in found.values() if f["ip"] not in own), key=lambda f: tuple(int(x) for x in f["ip"].split(".")))
    return JSONResponse({"nets": [n + ".0/24" for n in nets], "found": res, "where": "pc" if IS_PC else "server"})


VISION_MAX_OBJECTS = 80
VISION_MAX_EXAMPLES = 48


def _vision_objects() -> list[dict]:
    v = _kv_get("vision_learned", [])
    return v if isinstance(v, list) else []


def _vision_vecs(raw) -> list[list[float]]:
    out = []
    for v in (raw or [])[:8]:
        if isinstance(v, list) and 64 <= len(v) <= 2048 and all(isinstance(x, (int, float)) for x in v):
            out.append([round(float(x), 4) for x in v])
    return out


@app.get("/j/vision/learned")
async def vision_learned():
    return JSONResponse({"objects": _vision_objects()}, headers={"Cache-Control": "no-store"})


@app.post("/j/vision/learn")
async def vision_learn(request: Request):
    """Neues Beispiel fuer ein Objekt: {name, vecs:[[...]], thumb:'data:image/jpeg;base64,...'}"""
    body = await request.json()
    name = " ".join(str(body.get("name") or "").split())[:40]
    vecs = _vision_vecs(body.get("vecs"))
    if not name or not vecs:
        return JSONResponse({"detail": "Name und Bild fehlen"}, status_code=400)
    thumb = str(body.get("thumb") or "")
    if not thumb.startswith("data:image/") or len(thumb) > 60000:
        thumb = ""
    objs = _vision_objects()
    obj = next((o for o in objs if o.get("name", "").lower() == name.lower()), None)
    if not obj:
        if len(objs) >= VISION_MAX_OBJECTS:
            return JSONResponse({"detail": f"Höchstens {VISION_MAX_OBJECTS} Objekte"}, status_code=400)
        obj = {"name": name, "vecs": [], "thumb": thumb, "created": time.time()}
        objs.append(obj)
    if obj["vecs"] and len(obj["vecs"][0]) != len(vecs[0]):
        obj["vecs"] = []  # anderes Modell als vorher: neu anfangen
    obj["vecs"] = (obj["vecs"] + vecs)[-VISION_MAX_EXAMPLES:]
    obj["thumb"] = thumb or obj.get("thumb", "")
    obj["updated"] = time.time()
    obj["shots"] = int(obj.get("shots", 0)) + 1
    _kv_set("vision_learned", objs)
    event(f"Kamera: Objekt gelernt: {name} ({obj['shots']}x)")
    return JSONResponse({"ok": True, "name": obj["name"], "shots": obj["shots"]})


@app.post("/j/vision/forget")
async def vision_forget(request: Request):
    body = await request.json()
    name = str(body.get("name") or "").lower()
    objs = [o for o in _vision_objects() if o.get("name", "").lower() != name]
    _kv_set("vision_learned", objs)
    return JSONResponse({"ok": True})


@app.post("/j/vision/rename")
async def vision_rename(request: Request):
    body = await request.json()
    old = str(body.get("name") or "").lower()
    new = " ".join(str(body.get("new") or "").split())[:40]
    if not new:
        return JSONResponse({"detail": "Neuer Name fehlt"}, status_code=400)
    objs = _vision_objects()
    if any(o.get("name", "").lower() == new.lower() for o in objs) and new.lower() != old:
        return JSONResponse({"detail": "Den Namen gibt es schon"}, status_code=400)
    for o in objs:
        if o.get("name", "").lower() == old:
            o["name"] = new
    _kv_set("vision_learned", objs)
    return JSONResponse({"ok": True})


# ---------------- Tätigkeiten: Regeln, Bereiche, Protokoll, KI-Prüfung ----------------
# Die Erkennung (Personen, Gegenstände, Haltung) läuft im Browser. Hier liegen nur die Regeln
# ("Person + Controller in der Hand = Spielt, rot"), die eingezeichneten Bereiche je Kamera
# ("Arbeitsplatz"), das Protokoll erkannter Tätigkeiten und die genaue Prüfung mit dem Bild-Modell.
ACT_COLORS = ("rot", "gruen", "gelb", "orange", "blau", "lila", "weiss")
ACT_RELS = ("hand", "gesicht", "nah", "bild", "ohne")
ACT_POSES = ("", "sitzt", "steht", "liegt", "arme_hoch")
ACT_ALERTS = ("aus", "hud", "push")
ACT_MAX_RULES = 40
ACT_MAX_EVENTS = 300
ACT_DEFAULT_RULES = [
    {"name": "Spielt", "color": "rot", "when": [{"objs": ["Controller"], "rel": "hand"}]},
    {"name": "Telefoniert", "color": "orange", "when": [{"objs": ["Handy"], "rel": "gesicht"}]},
    {"name": "Am Handy", "color": "orange", "when": [{"objs": ["Handy"], "rel": "hand"}]},
    {"name": "Trinkt", "color": "blau", "when": [{"objs": ["Tasse", "Flasche", "Weinglas"], "rel": "gesicht"}]},
    {"name": "Isst", "color": "blau", "when": [{"objs": ["Gabel", "Löffel", "Sandwich", "Pizza", "Banane", "Apfel", "Donut", "Kuchen", "Hotdog"], "rel": "gesicht"}]},
    {"name": "Liest", "color": "gruen", "when": [{"objs": ["Buch"], "rel": "hand"}]},
    {"name": "Arbeitet am Computer", "color": "gruen", "when": [{"objs": ["Laptop", "Tastatur", "Maus"], "rel": "nah"}]},
    {"name": "Am Arbeitsplatz", "color": "gruen", "zone": "Arbeitsplatz", "when": []},
    {"name": "Schaut fern", "color": "blau", "pose": "sitzt", "when": [{"objs": ["Fernseher"], "rel": "bild"}]},
    {"name": "Liegt", "color": "gelb", "pose": "liegt", "when": []},
]
_act_last_push: dict[str, float] = {}


def _clean_name(v, n: int = 40) -> str:
    return " ".join(str(v or "").split())[:n]


def _act_rule_clean(r: dict) -> dict | None:
    if not isinstance(r, dict):
        return None
    name = _clean_name(r.get("name"))
    if not name:
        return None
    when = []
    for c in (r.get("when") or [])[:4]:
        if not isinstance(c, dict):
            continue
        objs = [o for o in (_clean_name(x) for x in (c.get("objs") or [])[:12]) if o]
        rel = c.get("rel") if c.get("rel") in ACT_RELS else "nah"
        if objs:
            when.append({"objs": objs, "rel": rel})
    zone = _clean_name(r.get("zone"))
    pose = r.get("pose") if r.get("pose") in ACT_POSES else ""
    if not when and not zone and not pose:
        return None  # Regel ohne Bedingung würde jede Person treffen
    try:
        min_s = max(0, min(3600, int(r.get("min_s") or 0)))
    except (TypeError, ValueError):
        min_s = 0
    try:
        cool = max(1, min(1440, int(r.get("cooldown") or 10)))
    except (TypeError, ValueError):
        cool = 10
    cams = [_clean_name(c, 64) for c in (r.get("cams") or [])[:32] if _clean_name(c, 64)]
    rid = str(r.get("id") or "")
    if not _re.fullmatch(r"[a-z0-9]{4,16}", rid):
        rid = _secrets.token_hex(4)
    return {"id": rid, "name": name, "color": r.get("color") if r.get("color") in ACT_COLORS else "rot", "on": r.get("on") is not False,
            "when": when, "zone": zone, "pose": pose, "cams": cams, "min_s": min_s,
            "alert": r.get("alert") if r.get("alert") in ACT_ALERTS else "aus", "cooldown": cool}


def _act_rules() -> list[dict]:
    v = _kv_get("vision_rules", None)
    if not isinstance(v, list):
        v = [x for x in (_act_rule_clean(r) for r in ACT_DEFAULT_RULES) if x]
        _kv_set("vision_rules", v)
    return v


@app.get("/j/vision/rules")
async def vision_rules_get():
    return JSONResponse({"rules": _act_rules(), "colors": ACT_COLORS, "rels": ACT_RELS, "poses": ACT_POSES},
                        headers={"Cache-Control": "no-store"})


@app.post("/j/vision/rules")
async def vision_rules_set(request: Request):
    """Ganze Regelliste speichern (Reihenfolge = Vorrang). {rules:[...]} oder {reset:true} für die Vorgaben."""
    body = await request.json()
    if body.get("reset"):
        _kv_set("vision_rules", None)
        return JSONResponse({"ok": True, "rules": _act_rules()})
    raw = body.get("rules")
    if not isinstance(raw, list):
        return JSONResponse({"detail": "Regeln fehlen"}, status_code=400)
    rules, seen = [], set()
    for r in raw[:ACT_MAX_RULES]:
        c = _act_rule_clean(r)
        if c and c["id"] not in seen:
            seen.add(c["id"])
            rules.append(c)
    _kv_set("vision_rules", rules)
    return JSONResponse({"ok": True, "rules": rules})


def _act_zones() -> dict:
    v = _kv_get("vision_zones", {})
    return v if isinstance(v, dict) else {}


@app.get("/j/vision/zones")
async def vision_zones_get():
    return JSONResponse({"zones": _act_zones()}, headers={"Cache-Control": "no-store"})


@app.post("/j/vision/zones")
async def vision_zones_set(request: Request):
    """Bereiche einer Kamera setzen: {cam, zones:[{name, box:[x,y,w,h] in 0..1]}}."""
    body = await request.json()
    cam = _clean_name(body.get("cam"), 64)
    if not cam:
        return JSONResponse({"detail": "Kamera fehlt"}, status_code=400)
    out = []
    for z in (body.get("zones") or [])[:12]:
        try:
            name = _clean_name(z.get("name"))
            x, y, w, h = (max(0.0, min(1.0, float(v))) for v in z.get("box"))
        except Exception:  # noqa: BLE001
            continue
        if name and w > 0.01 and h > 0.01:
            out.append({"name": name, "box": [round(x, 4), round(y, 4), round(min(w, 1 - x), 4), round(min(h, 1 - y), 4)]})
    zones = _act_zones()
    if out:
        zones[cam] = out
    else:
        zones.pop(cam, None)
    _kv_set("vision_zones", zones)
    return JSONResponse({"ok": True, "zones": out})


@app.get("/j/vision/events")
async def vision_events_get(limit: int = 100):
    ev = _kv_get("vision_events", [])
    ev = ev if isinstance(ev, list) else []
    return JSONResponse({"events": ev[-max(1, min(limit, ACT_MAX_EVENTS)):][::-1]}, headers={"Cache-Control": "no-store"})


@app.post("/j/vision/events/clear")
async def vision_events_clear():
    _kv_set("vision_events", [])
    return JSONResponse({"ok": True})


@app.post("/j/vision/event")
async def vision_event(request: Request):
    """Eine Tätigkeit hat begonnen: {rule, name, color, cam, cam_name, person, thumb, alert}. Speichert ins Protokoll,
    bei alert=push zusätzlich aufs Handy (höchstens einmal je Regel und Kamera innerhalb der Sperrzeit der Regel)."""
    b = await request.json()
    name = _clean_name(b.get("name"))
    if not name:
        return JSONResponse({"detail": "Name fehlt"}, status_code=400)
    thumb = str(b.get("thumb") or "")
    if not thumb.startswith("data:image/") or len(thumb) > 120000:
        thumb = ""
    rule = next((r for r in _act_rules() if r["id"] == b.get("rule")), None)
    e = {"t": time.time(), "name": name, "rule": str(b.get("rule") or "")[:16], "color": b.get("color") if b.get("color") in ACT_COLORS else "rot",
         "cam": _clean_name(b.get("cam"), 64), "cam_name": _clean_name(b.get("cam_name")) or "Kamera", "objs": [_clean_name(o) for o in (b.get("objs") or [])[:6]],
         "thumb": thumb}
    ev = _kv_get("vision_events", [])
    ev = (ev if isinstance(ev, list) else []) + [e]
    # Bilder nur bei den letzten 60 Einträgen behalten, damit die Datenbank klein bleibt
    for old in ev[:-60]:
        old.pop("thumb", None)
    _kv_set("vision_events", ev[-ACT_MAX_EVENTS:])
    event(f"Kamera: {e['cam_name']}: {name}")
    pushed, why = False, ""
    if rule and rule.get("alert") == "push":
        key = rule["id"] + "|" + e["cam"]
        if time.time() - _act_last_push.get(key, 0) >= rule.get("cooldown", 10) * 60:
            _act_last_push[key] = time.time()
            pushed, why = await push(f"{e['cam_name']}: {name}" + (f" ({', '.join(e['objs'])})" if e["objs"] else ""), "Jarvis Kamera",
                                     "rot" if e["color"] == "rot" else "info")
        else:
            why = "Sperrzeit läuft noch"
    return JSONResponse({"ok": True, "pushed": pushed, "detail": why})


_ACT_ASK_PROMPT = (
    "Du prüfst ein Kamerabild. Personen sind mit nummerierten Rahmen markiert (P1, P2 …). Es sind {n} markierte Personen. "
    "Beschreibe für JEDE markierte Person ganz genau, was sie gerade tut (kurz, 1 bis 4 Wörter, Deutsch, z. B. \"spielt Videospiel\", "
    "\"arbeitet an der Maschine\", \"telefoniert\"), welche Gegenstände sie benutzt und ob das nach Arbeit, Pause oder Freizeit aussieht. "
    "Beschreibe auch, was auf Bildschirmen zu sehen ist, falls welche im Bild sind. Erfinde nichts; wenn etwas nicht sicher zu erkennen ist, sag \"unklar\". "
    "Antworte NUR mit JSON in genau dieser Form: "
    "{{\"personen\":[{{\"nr\":1,\"taetigkeit\":\"…\",\"gegenstaende\":[\"…\"],\"art\":\"arbeit|pause|freizeit|unklar\",\"sicher\":0.0}}],"
    "\"bildschirme\":[\"…\"],\"szene\":\"ein Satz\"}}"
)


@app.post("/j/vision/ask")
async def vision_ask(request: Request):
    """Genaue Prüfung mit dem Bild-Modell (lokal oder extern): {image:'data:image/jpeg;base64,…', persons:n}."""
    b = await request.json()
    img = str(b.get("image") or "")
    m = _re.match(r"^data:(image/(?:jpeg|png|webp));base64,(.+)$", img, _re.S)
    if not m or len(img) > 6_000_000:
        return JSONResponse({"detail": "Bild fehlt"}, status_code=400)
    try:
        n = max(0, min(20, int(b.get("persons") or 0)))
    except (TypeError, ValueError):
        n = 0
    raw = base64.b64decode(m.group(2))
    txt, how = await vision_describe(raw, m.group(1), _ACT_ASK_PROMPT.format(n=n), max_tokens=900)
    if not txt:
        return JSONResponse({"detail": "Kein Bild-Modell erreichbar (Einstellungen: lokales Bild-Modell oder externe KI)"}, status_code=502)
    data = None
    j = _re.search(r"\{.*\}", txt, _re.S)
    if j:
        try:
            data = _json.loads(j.group(0))
        except Exception:  # noqa: BLE001
            data = None
    if not isinstance(data, dict):
        return JSONResponse({"ok": True, "how": how, "personen": [], "bildschirme": [], "szene": _strip_think(txt)[:400]})
    pers = []
    for p in (data.get("personen") or [])[:20]:
        if not isinstance(p, dict):
            continue
        try:
            nr = int(p.get("nr"))
        except (TypeError, ValueError):
            continue
        try:
            sure = max(0.0, min(1.0, float(p.get("sicher") or 0)))
        except (TypeError, ValueError):
            sure = 0.0
        pers.append({"nr": nr, "taetigkeit": _clean_name(p.get("taetigkeit"), 60) or "unklar",
                     "gegenstaende": [_clean_name(g) for g in (p.get("gegenstaende") or [])[:6] if _clean_name(g)],
                     "art": p.get("art") if p.get("art") in ("arbeit", "pause", "freizeit", "unklar") else "unklar", "sicher": sure})
    return JSONResponse({"ok": True, "how": how, "personen": pers,
                         "bildschirme": [_clean_name(x, 80) for x in (data.get("bildschirme") or [])[:6] if _clean_name(x, 80)],
                         "szene": _clean_name(data.get("szene"), 300)})


# =====================================================================
# Weltblick: God's Eye View (Open Source, MIT, github.com/bilawalsidhu/gods-eye-view)
# als Seite im HUD. Auf dem Server laeuft es lokal (JARVIS_WELTBLICK_URL, siehe start.sh)
# unter /weltblick/; das HUD leitet weiter, damit alles ueber einen Port und das HUD-Passwort geht.
# PC-Betrieb: /weltblick/ geht an den Server (wie /j/*).
# Jarvis beantwortet Fragen dazu mit den Werkzeugen des Weltblicks (/mcp) und dreht den Globus hin.
# =====================================================================
WB_URL = os.environ.get("JARVIS_WELTBLICK_URL", "").rstrip("/")
WB_REMOTE = "" if WB_URL else PREFS_UPSTREAM
_WB_OJ = {"v1", "health"}  # /api/... dieser Pfade gehoert OpenJarvis, der Rest dem Weltblick
_WB_DROP = {"host", "content-length", "connection", "accept-encoding", "origin", "referer", "authorization", "cookie",
            "x-forwarded-for", "x-forwarded-proto", "x-forwarded-host", "x-real-ip", "forwarded", "via", "upgrade",
            "keep-alive", "transfer-encoding", "te", "trailer", "proxy-authorization"}
_WB_BACK = ("content-type", "cache-control", "etag", "last-modified", "location", "expires", "vary", "content-disposition",
            "content-language", "accept-ranges", "content-range")
_wb_client: httpx.AsyncClient | None = None


def _wb_target() -> tuple[str, dict, object]:
    if WB_URL:
        host = WB_URL.split("://", 1)[1]
        return WB_URL, {"Host": host}, True
    if WB_REMOTE:
        return WB_REMOTE, _auth_headers(), _backend_verify()
    return "", {}, True


async def _wb_forward(request: Request, path: str, fallback_base: bool = False) -> Response:
    """Leitet eine Anfrage an den Weltblick weiter (gestreamt). fallback_base: bei 404 nochmal unter /weltblick/."""
    global _wb_client
    base, extra, verify = _wb_target()
    if not base:
        return JSONResponse({"detail": "Weltblick ist nicht eingerichtet"}, status_code=404)
    if _wb_client is None:
        _wb_client = httpx.AsyncClient(timeout=httpx.Timeout(120.0, connect=5.0), verify=verify, follow_redirects=False)
    headers = {k: v for k, v in request.headers.items() if k.lower() not in _WB_DROP}
    headers.update(extra)
    headers["Accept-Encoding"] = "identity"
    if WB_URL and request.headers.get("origin"):
        headers["Origin"] = WB_URL  # GEV vergleicht Origin mit Host: fuer ihn kommt alles von 127.0.0.1
    body = await request.body()
    for attempt in (path, "/weltblick" + path) if fallback_base else (path,):
        try:
            qs = request.url.query  # unveraendert lassen: Vite unterscheidet "?a&b" von "?a=&b="
            req = _wb_client.build_request(request.method, base + attempt + ("?" + qs if qs else ""), headers=headers,
                                           content=body)
            up = await _wb_client.send(req, stream=True)
        except httpx.HTTPError as exc:
            return JSONResponse({"detail": f"Weltblick nicht erreichbar: {exc}"}, status_code=502)
        if up.status_code == 404 and attempt is path and fallback_base:
            await up.aclose()
            continue
        break
    out = {k: v for k, v in up.headers.items() if k.lower() in _WB_BACK}
    loc = out.get("location")
    if loc and base and loc.startswith(base):
        out["location"] = loc[len(base):] or "/"

    async def gen():
        try:
            async for chunk in up.aiter_raw():
                yield chunk
        finally:
            await up.aclose()
    if request.method == "HEAD" or up.status_code in (204, 304):
        await up.aclose()
        return Response(status_code=up.status_code, headers=out)
    return StreamingResponse(gen(), status_code=up.status_code, headers=out)


@app.get("/weltblick")
async def weltblick_root() -> Response:
    return Response(status_code=307, headers={"Location": "/weltblick/"})


@app.api_route("/weltblick/{path:path}", methods=["GET", "POST", "PUT", "DELETE", "PATCH", "HEAD"])
async def weltblick_proxy(path: str, request: Request):
    return await _wb_forward(request, "/weltblick/" + path)


@app.api_route("/mcp", methods=["GET", "POST", "DELETE"])
async def weltblick_mcp(request: Request):
    return await _wb_forward(request, "/mcp")


_wb_status = {"t": 0.0, "ok": False}


@app.get("/j/weltblick/status")
async def weltblick_status():
    if not WB_URL:
        return JSONResponse({"on": False, "ok": False})
    if time.time() - _wb_status["t"] > 15:
        try:
            async with httpx.AsyncClient(timeout=4.0) as c:
                r = await c.get(WB_URL + "/weltblick/", headers={"Host": WB_URL.split("://", 1)[1]})
            _wb_status["ok"] = r.status_code < 500
        except httpx.HTTPError:
            _wb_status["ok"] = False
        _wb_status["t"] = time.time()
    return JSONResponse({"on": True, "ok": _wb_status["ok"]})


# ---------------- Jarvis fragt den Weltblick ----------------
_WB_LIKELY = _re.compile(
    r"\b(weltblick|globus|weltkarte|gods? ?eye|flug\w*|flieg\w*|flugzeug\w*|jet\w*|helikopter\w*|hubschrauber\w*|satellit\w*|starlink|"
    r"iss|raumstation|erdbeben\w*|beben|tsunami|schiff\w*|frachter|tanker|containerschiff\w*|reederei|waldbr\w*|feuer\w*|"
    r"wirbelst\w*|hurrikan\w*|taifun\w*|zyklon\w*|tropensturm\w*|raketenstart\w*|rakete\w*|webcam\w*|verkehrskamera\w*|livecam\w*|"
    r"unterseekabel\w*|seekabel\w*|rechenzentr\w*|staudamm\w*|staudämme\w*|militär\w*|luftraum|sperrgebiet\w*|drohne\w*|"
    r"regenradar|blitz\w*|gewitter\w*|satellitenbild\w*|luftqualität|feinstaub|stau\w*|verkehrslage|radiosender\w*|tiersichtung\w*)\b|"
    r"\bbrennt es\b|\b(auf|in) (der|die|dem|den) (karte|globus|weltkarte)\b|\bvon oben\b|\baus dem all\b", _re.I)
_WB_LAYERS = [  # Stichwort -> Ebene (ohne KI und als Hinweis)
    (r"flug|flieg|flugzeug|jet|helikopter|hubschrauber", "flights"), (r"milit", "military"), (r"satellit|starlink|iss|raumstation", "satellites"),
    (r"beben|tsunami", "earthquakes"), (r"schiff|frachter|tanker|reederei", "ais-live-vessels"), (r"waldbr|feuer|brennt", "local-firms"),
    (r"wirbelst|hurrikan|taifun|zyklon|tropensturm", "weather-cyclones"), (r"rakete", "rocket-launches"),
    (r"webcam|kamera|livecam", "cctv"), (r"kabel", "telegeography-submarine-cables"), (r"rechenzentr", "local-datacenters"),
    (r"staudamm|staudämm", "local-dams"), (r"luftraum|sperrgebiet|drohne", "drone-airspace"), (r"regenradar|regen", "weather-radar"),
    (r"blitz|gewitter", "weather-lightning"), (r"satellitenbild|wolken", "weather-satellite"), (r"luftqualit|feinstaub", "air-quality"),
    (r"stau|verkehr", "traffic"), (r"radio", "radio"), (r"tier", "wildlife-sightings"), (r"nachricht|news", "news")]
_WB_SKIP_TOOLS = {"panel_request", "get_bhote_koshi_flood"}
_wb_tools_cache = {"t": 0.0, "tools": []}

_WB_SYS = """Du bist Jarvis und steuerst den Weltblick: einen 3D-Globus mit öffentlichen Live-Daten (Flüge, Schiffe, Satelliten,
Erdbeben, Brände, Wetter, öffentliche Kameras, Nachrichten u. a.). Jetzt: {now} ({tz}). {home}

Werkzeuge (Argumente als JSON nach dem Schema, Ortsangaben als area {{"place": "..."}} oder {{"lat":..,"lon":..,"radius_km":..}}):
{tools}

Antworte NUR mit JSON, eins von beiden:
1) Werkzeug benutzen: {{"tool": "name", "args": {{...}}}}
2) Fertig: {{"answer": "kurze Antwort auf Deutsch, 1-3 Sätze, sprich den Nutzer mit {title} an",
   "show": {{Argumente für show_in_gods_eye_view: area oder camera, layers, style, follow, annotations}}}}
Regeln: Hol echte Daten mit einem Werkzeug, bevor du Zahlen nennst. Erfinde nichts. Höchstens {steps} Schritte.
"Über mir", "bei mir", "hier" = der Standort oben. "show" immer angeben, damit der Globus die Antwort zeigt.
Nur öffentliche Daten, keine Ortung von Personen."""


async def _wb_rpc(method: str, params: dict | None = None, timeout: float = 60.0) -> dict:
    body = {"jsonrpc": "2.0", "id": int(time.time() * 1000) % 1000000, "method": method, "params": params or {}}
    async with httpx.AsyncClient(timeout=timeout) as c:
        r = await c.post(WB_URL + "/mcp", json=body, headers={"Host": WB_URL.split("://", 1)[1],
                                                               "Accept": "application/json, text/event-stream"})
    txt = r.text
    if txt.lstrip().startswith("event:") or "\ndata:" in txt:  # Streamable HTTP als SSE
        txt = next((ln[5:].strip() for ln in txt.splitlines() if ln.startswith("data:")), "{}")
    d = _json.loads(txt or "{}")
    if d.get("error"):
        raise RuntimeError(str(d["error"].get("message", d["error"]))[:300])
    return d.get("result") or {}


async def _wb_tools() -> list[dict]:
    if time.time() - _wb_tools_cache["t"] > 600 or not _wb_tools_cache["tools"]:
        res = await _wb_rpc("tools/list", timeout=15.0)
        _wb_tools_cache["tools"] = [t for t in res.get("tools", []) if t.get("name") not in _WB_SKIP_TOOLS]
        _wb_tools_cache["t"] = time.time()
    return _wb_tools_cache["tools"]


def _wb_tool_line(t: dict) -> str:
    props = (t.get("inputSchema") or {}).get("properties") or {}
    desc = str(t.get("description", "")).split(". ")[0][:220]
    return f"- {t['name']}({', '.join(props)}): {desc}"


async def _wb_call(name: str, args: dict) -> dict:
    res = await _wb_rpc("tools/call", {"name": name, "arguments": args}, timeout=90.0)
    data = res.get("structuredContent")
    text = " ".join(c.get("text", "") for c in res.get("content", []) if c.get("type") == "text")
    return {"error": bool(res.get("isError")), "data": data, "text": text}


def _wb_hash(url: str) -> str:
    return "#" + url.split("#", 1)[1] if "#" in str(url) else ""


def _wb_home() -> dict | None:
    loc = _kv_get("location")
    try:
        return {"lat": float(loc["lat"]), "lon": float(loc["lon"])} if loc else None
    except (KeyError, TypeError, ValueError):
        return None


def _wb_simple_view(text: str) -> dict:
    low = text.lower()
    layers = []
    for rx, layer in _WB_LAYERS:
        if _re.search(rx, low) and layer not in layers:
            layers.append(layer)
    home = _wb_home()
    v: dict = {"layers": layers[:6]}
    m = _re.search(r"\b(?:über|in|im|bei|vor|um|nach|auf|an)\s+(?:der |dem |den |die )?([A-ZÄÖÜ][\wäöüß.-]+(?:\s+[A-ZÄÖÜ][\wäöüß.-]+)?)", text)
    if home and _re.search(r"über mir|bei mir|\bhier\b|in meiner nähe|um mich", low):
        v["area"] = {"lat": home["lat"], "lon": home["lon"], "radius_km": 150}
    elif m and m.group(1).lower() not in ("mir", "der", "dem", "den", "die"):
        v["area"] = {"place": m.group(1)}
    elif home:
        v["area"] = {"lat": home["lat"], "lon": home["lon"], "radius_km": 800}
    else:
        v["camera"] = {"lat": 35.0, "lon": 10.0, "altitude_m": 18000000}
    return v


async def weltblick_agent(text: str, hist: list[dict], steps: int = 5) -> dict:
    """Frage zum Weltblick: Daten ueber die Werkzeuge holen, kurz antworten, Globus-Ansicht als Link-Hash."""
    try:
        tools = await _wb_tools()
    except Exception as exc:  # noqa: BLE001
        return {"say": f"Der Weltblick antwortet gerade nicht, {USER_TITLE}. Er startet nach einem Update ein paar Minuten lang. ({str(exc)[:80]})"}
    names = {t["name"] for t in tools}
    home = _wb_home()
    home_s = (f"Standort des Nutzers: lat {home['lat']:.3f}, lon {home['lon']:.3f}." if home else
              "Standort des Nutzers unbekannt (dann nach dem Ort fragen oder Deutschland zeigen).")
    now = _dt.datetime.now(_tz())
    sys_p = _WB_SYS.format(now=now.strftime("%A, %Y-%m-%d %H:%M"), tz=TIMEZONE, home=home_s, title=USER_TITLE, steps=steps,
                           tools="\n".join(_wb_tool_line(t) for t in tools if t["name"] != "show_in_gods_eye_view"))
    convo = [{"role": "system", "content": sys_p}]
    for m in hist[-4:-1]:
        convo.append({"role": m["role"], "content": m["content"][:800]})
    convo.append({"role": "user", "content": text})
    last_view, used, answer, show = None, [], "", None
    for _ in range(steps):
        r = await ai_chat(convo, max_tokens=900, temperature=0.1, json_mode=True, timeout=60)
        raw = r.get("text", "")
        if not raw:
            break
        d = _agent_json(raw)
        if d.get("answer") or not d.get("tool"):
            answer = str(d.get("answer") or "").strip()
            show = d.get("show") if isinstance(d.get("show"), dict) else None
            break
        tool, args = str(d["tool"]), d.get("args") if isinstance(d.get("args"), dict) else {}
        convo.append({"role": "assistant", "content": _json.dumps({"tool": tool, "args": args}, ensure_ascii=False)})
        if tool not in names:
            convo.append({"role": "user", "content": f"Werkzeug {tool} gibt es nicht. Nimm eins aus der Liste."})
            continue
        if tool == "show_in_gods_eye_view":
            show = args
            convo.append({"role": "user", "content": "Ansicht gemerkt. Jetzt die Antwort als JSON mit answer."})
            continue
        try:
            res = await _wb_call(tool, args)
            used.append(tool)
            if isinstance(res.get("data"), dict) and isinstance(res["data"].get("view"), dict):
                last_view = res["data"]["view"]
            out = res["text"] if res["error"] else _json.dumps(res["data"], ensure_ascii=False, default=str)
        except Exception as exc:  # noqa: BLE001
            out = _json.dumps({"fehler": str(exc)[:300]}, ensure_ascii=False)
        convo.append({"role": "user", "content": "Ergebnis: " + out[:7000]})
    if not show:
        show = {"view": last_view} if last_view else _wb_simple_view(text)
    if last_view and "view" not in show and not show.get("area") and not show.get("camera"):
        show["view"] = last_view
    show = {k: v for k, v in show.items() if v not in (None, [], {})}
    wb_hash = ""
    try:
        if not (show.get("view") or show.get("area") or show.get("camera")):
            show = {**_wb_simple_view(text), **show}
        simple = _wb_simple_view(text)
        world = {k: v for k, v in simple.items() if k != "area"}
        home = _wb_home()
        world["camera" if not home else "area"] = ({"lat": home["lat"], "lon": home["lon"], "radius_km": 800} if home
                                                   else {"lat": 35.0, "lon": 10.0, "altitude_m": 18000000})
        for cand in (show, simple, world):  # Ortsname nicht gefunden -> ohne Ort
            res = await _wb_call("show_in_gods_eye_view", cand)
            if not res["error"] and isinstance(res.get("data"), dict):
                wb_hash = _wb_hash(res["data"].get("url", ""))
                break
            print(f"Weltblick-Ansicht {cand}: {res['text'][:120]}", flush=True)
    except Exception as exc:  # noqa: BLE001
        print(f"Weltblick-Ansicht: {exc}", flush=True)
    if used:
        event("Weltblick (Jarvis): " + ", ".join(used)[:200])
    if not answer:
        answer = f"Ich zeige es dir im Weltblick, {USER_TITLE}." if wb_hash else f"Das konnte ich im Weltblick nicht finden, {USER_TITLE}."
    return {"say": answer, "weltblick": wb_hash or "#"}


_wb_prev_phase2 = phase2_intent
_WB_SHOW = _re.compile(r"\b(zeig\w*|anzeig\w*|öffne\w*|oeffne\w*|show)\b|\bauf (der|die) (karte|weltkarte|globus)\b", _re.I)


async def phase2_intent(text: str, dev: str):  # noqa: F811 - erweitert die Sprachbefehle um den Weltblick
    if WB_URL and _WB_LIKELY.search(text) and not _HA_LIKELY.search(text):
        a = await weltblick_agent(text, [])
        if not _WB_SHOW.search(text):  # nur antworten; die Karte geht erst bei "zeig …" auf (Sven, 09.12.)
            say = a["say"]
            if say.startswith("Ich zeige es dir im Weltblick"):
                say = f"Dazu habe ich keine klare Antwort, {USER_TITLE}. Sag „zeig“, dann öffne ich die Karte."
            return {"handled": True, "say": say, "display": say}
        return {"handled": True, "say": a["say"], "display": a["say"], "weltblick": a.get("weltblick", "")}
    return await _wb_prev_phase2(text, dev)


@app.post("/j/weltblick/ask")
async def weltblick_ask(request: Request):
    """Direkt aus dem Weltblick-Fenster gefragt (auch ohne Stichwort)."""
    try:
        text = str((await request.json()).get("text", ""))[:500]
    except Exception:  # noqa: BLE001
        return JSONResponse({"detail": "Kein gueltiges JSON"}, status_code=400)
    if not WB_URL:
        return JSONResponse({"say": "Der Weltblick ist auf dem Server nicht eingerichtet.", "weltblick": ""})
    return JSONResponse(await weltblick_agent(text, []))


# ---------------- 3D-Scan: Fotos eines Objekts -> 3D-Modell (STL/3MF/GLB) fuer Slicer und 3D-Drucker ----------------
# Zwei Wege: "lokal" (Standard, Svens Wahl): TripoSR auf der Server-CPU, ein Foto, kostenlos, ohne Cloud.
# "meshy": 1-4 Fotos an Meshy (Cloud-KI, eigener API-Schluessel in Einstellungen > Verbindungen).
# Beide liefern ein GLB. Der Server macht daraus druckfertige Dateien: Z nach oben, auf die Druckplatte gestellt,
# mittig, auf die gewuenschte Groesse in mm skaliert. Alles liegt in data/scans/<id>/.
import zipfile as _zipfile

SCAN_DIR = DATA_DIR / "scans"
MESHY_API = os.environ.get("JARVIS_MESHY_API", "https://api.meshy.ai").rstrip("/")
SCAN_MAX_IMAGES = 4
SCAN_FORMATS = {"stl": "model/stl", "3mf": "model/3mf", "glb": "model/gltf-binary", "png": "image/png"}
SECRET_FIELDS |= {"meshy_key"}
_scan_tasks: dict[str, asyncio.Task] = {}
# Lokal (TripoSR auf der CPU, ohne Cloud): install.sh legt jarvis/scan3d an
SCAN_LOCAL_DIR = Path(os.environ.get("JARVIS_SCAN3D_DIR", DATA_DIR.parent / "scan3d"))
SCAN_LOCAL_PY = SCAN_LOCAL_DIR / ".venv" / "bin" / "python"
SCAN_LOCAL_RUN = HERE.parent / "scan3d" / "run_local.py"
_scan_local_lock = asyncio.Lock()


def _scan_local_ok() -> bool:
    return os.environ.get("JARVIS_SCAN3D_LOCAL", "1") != "0" and SCAN_LOCAL_PY.exists() and SCAN_LOCAL_RUN.exists() \
        and (SCAN_LOCAL_DIR / "ready").exists()


async def _scan_local(job: dict, upd) -> None:
    """Ein Foto -> model.glb mit TripoSR als eigener Prozess (blockiert das HUD nicht). Immer nur ein Scan gleichzeitig."""
    p = SCAN_DIR / job["id"]
    foto = sorted(p.glob("foto-*"))[0]
    if _scan_local_lock.locked():
        upd(progress=1, msg="Wartet, ein anderer Scan läuft gerade …")
    async with _scan_local_lock:
        res = "320" if job.get("quality") == "high" else str(os.environ.get("JARVIS_SCAN3D_RES") or "256")
        args = [str(SCAN_LOCAL_PY), "-I", str(SCAN_LOCAL_RUN), "--image", str(foto), "--out", str(p / "model.glb"),
                "--res", res if res.isdigit() else "256", "--models", str(SCAN_LOCAL_DIR / "models")]
        thr = str(os.environ.get("JARVIS_SCAN3D_THREADS") or "")
        if thr.isdigit():
            args += ["--threads", thr]
        upd(progress=2, msg="Startet die lokale 3D-KI …")
        proc = await asyncio.create_subprocess_exec(*args, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT,
                                                    cwd=str(SCAN_LOCAL_RUN.parent), start_new_session=True)
        err, tail = "", []
        try:
            assert proc.stdout is not None
            async for raw in proc.stdout:
                line = raw.decode("utf-8", "replace").strip()
                if not line:
                    continue
                tail = (tail + [line])[-5:]
                if line.startswith("PROGRESS "):
                    parts = line.split(" ", 2)
                    try:
                        upd(progress=max(2, min(int(parts[1]), 95)), msg=parts[2] if len(parts) > 2 else "")
                    except ValueError:
                        pass
                elif line.startswith("ERROR "):
                    err = line[6:]
            rc = await asyncio.wait_for(proc.wait(), 60)
        except asyncio.CancelledError:
            proc.kill()
            raise
        if rc != 0 or not (p / "model.glb").exists():
            if not err and rc in (-9, 137):
                err = "Der Server hat den Scan beendet (zu wenig Arbeitsspeicher?). In settings.env JARVIS_SCAN3D_RES=128 setzen."
            raise RuntimeError(err or f"Lokaler Scan fehlgeschlagen: {' | '.join(tail)[-250:]}")
        # Vorschaubild: das freigestellte Foto
        fr = p / "freigestellt.png"
        if fr.exists():
            fr.replace(p / "model.png")


# Photogrammetrie (viele Fotos, COLMAP + OpenMVS auf der CPU): install.sh legt jarvis/scan3d/pgm an
SCAN_PHOTO_BIN = Path(os.environ.get("JARVIS_SCAN3D_PGM", SCAN_LOCAL_DIR / "pgm")) / "bin"
SCAN_PHOTO_RUN = HERE.parent / "scan3d" / "run_photo.py"
SCAN_PHOTO_MAX, SCAN_PHOTO_MIN = 60, 12


def _scan_photo_ok() -> bool:
    return os.environ.get("JARVIS_SCAN3D_PHOTO", "1") != "0" and SCAN_PHOTO_RUN.exists() \
        and (SCAN_PHOTO_BIN / "colmap").exists() and (SCAN_PHOTO_BIN / "DensifyPointCloud").exists() \
        and (SCAN_PHOTO_BIN.parent / "ready").exists()


def _scan_photo_why() -> str:
    """Warum „Viele Fotos“ nicht geht (leer = geht). Für die Seite und als Hinweis am Modell."""
    if os.environ.get("JARVIS_SCAN3D_PHOTO", "1") == "0":
        return "In settings.env ausgeschaltet (JARVIS_SCAN3D_PHOTO=0)."
    if _scan_photo_ok():
        return ""
    err = SCAN_LOCAL_DIR / "pgm-error.txt"
    if err.exists():
        try:
            lines = [x.strip() for x in err.read_text("utf-8", "replace").splitlines() if x.strip()]
            return "Installation beim letzten Update fehlgeschlagen (" + lines[0] + "): " + " | ".join(lines[1:])[-300:]
        except OSError:
            pass
    return "Noch nicht installiert. In AMP: Stop, Update (lädt beim ersten Mal 1 bis 2 GB), Start."


def _scan_photo_prep(job: dict) -> Path:
    """Fotos als JPEG (max. 2000 px, richtig gedreht) in einen eigenen Ordner, so wie COLMAP sie lesen kann."""
    from PIL import Image, ImageOps  # noqa: PLC0415
    try:
        import pillow_heif  # noqa: PLC0415
        pillow_heif.register_heif_opener()
    except Exception:  # noqa: BLE001
        pass
    p = SCAN_DIR / job["id"]
    out = p / "pgm-fotos"
    if out.exists():
        _shutil.rmtree(out)
    out.mkdir()
    for i, f in enumerate(sorted(p.glob("foto-*"), key=lambda x: int(_re.sub(r"\D", "", x.stem) or 0))):
        try:
            im = ImageOps.exif_transpose(Image.open(f)).convert("RGB")
        except Exception:  # noqa: BLE001
            continue
        im.thumbnail((2000, 2000))
        im.save(out / f"{i + 1:03d}.jpg", "JPEG", quality=92)
        if i == 0:
            th = im.copy()
            th.thumbnail((512, 512))
            th.save(p / "model.png", "PNG")
    return out


def _scan_photo_clean(mesh, cams: list[dict]):
    """Aus dem Netz der ganzen Szene (Boden, Wände, Möbel) nur das Objekt in der Mitte herausschneiden.
    Objekt-Mitte = Punkt, auf den die Kamera am meisten gezielt hat. Oben = mittlere Oberkante der Fotos.
    Boden = größte waagrechte Fläche unter dem Objekt (RANSAC). Ergebnis: Z oben, Boden bei z = 0."""
    import trimesh  # noqa: PLC0415
    C = np.array([c["c"] for c in cams], dtype=float)
    F = np.array([c["f"] for c in cams], dtype=float)
    U = np.array([c["u"] for c in cams], dtype=float)
    F /= np.linalg.norm(F, axis=1, keepdims=True)
    # Punkt mit dem kleinsten Abstand zu allen Blick-Geraden
    A = np.zeros((3, 3))
    b = np.zeros(3)
    for c, f in zip(C, F):
        m = np.eye(3) - np.outer(f, f)
        A += m
        b += m @ c
    P = np.linalg.lstsq(A, b, rcond=None)[0]
    up = U.mean(axis=0)
    up /= np.linalg.norm(up) or 1

    def rot_to_z(v):
        v = v / np.linalg.norm(v)
        z = np.array([0.0, 0.0, 1.0])
        ax = np.cross(v, z)
        s, c = np.linalg.norm(ax), float(v @ z)
        if s < 1e-9:
            return np.eye(3) if c > 0 else np.diag([1.0, -1.0, -1.0])
        k = ax / s
        K = np.array([[0, -k[2], k[1]], [k[2], 0, -k[0]], [-k[1], k[0], 0]])
        return np.eye(3) + s * K + (1 - c) * K @ K

    R = rot_to_z(up)
    V = (np.asarray(mesh.vertices, dtype=float) - P) @ R.T
    Cr = (C - P) @ R.T
    D = float(np.median(np.hypot(Cr[:, 0], Cr[:, 1]))) or float(np.ptp(V, axis=0).max()) or 1.0
    rad = 0.7 * D   # das Objekt steht innerhalb des Kamera-Kreises
    near = np.hypot(V[:, 0], V[:, 1]) < rad
    # Boden suchen: Ebene unter der Mitte, fast waagrecht
    cand = V[near & (V[:, 2] < 0)]
    rng = np.random.default_rng(7)
    best, thr = None, 0.012 * D
    if len(cand) >= 50:
        for _ in range(300):
            a, b2, c2 = cand[rng.choice(len(cand), 3, replace=False)]
            nrm = np.cross(b2 - a, c2 - a)
            ln = np.linalg.norm(nrm)
            if ln < 1e-12:
                continue
            nrm /= ln
            if nrm[2] < 0:
                nrm = -nrm
            if nrm[2] < 0.9:   # mehr als ~25° schief: keine Bodenfläche
                continue
            cnt = int((np.abs((cand - a) @ nrm) < thr).sum())
            if best is None or cnt > best[0]:
                best = (cnt, nrm, a)
    if best is not None and best[0] > 0.05 * len(cand):
        R2 = rot_to_z(best[1])
        V = V @ R2.T
        floor = float((best[2] @ R2.T)[2])
    else:
        floor = float(V[near, 2].min()) if near.any() else float(V[:, 2].min())
    V[:, 2] -= floor
    near = np.hypot(V[:, 0], V[:, 1]) < rad
    slab = V[near & (np.abs(V[:, 2]) < 0.04 * D), 2]
    if len(slab) > 50:  # Boden hat etwas Dicke/Rauschen: an seine Oberkante setzen
        V[:, 2] -= float(np.percentile(slab, 90))
    keep_v = near & (V[:, 2] > 0.01 * D)
    faces = np.asarray(mesh.faces)
    fk = keep_v[faces].all(axis=1)
    if fk.sum() < 20:   # nichts über dem Boden in der Mitte: großzügiger schneiden statt aufgeben
        keep_v = np.hypot(V[:, 0], V[:, 1]) < 1.2 * D
        fk = keep_v[faces].all(axis=1)
    if fk.sum() < 20:
        raise RuntimeError("Kein Objekt in der Mitte gefunden. Das Objekt beim Herumgehen immer in der Bildmitte halten.")
    m2 = trimesh.Trimesh(V, faces[fk], process=False)
    m2.remove_unreferenced_vertices()
    parts = m2.split(only_watertight=False)
    if len(parts) > 1:  # Krümel und Reste von Nachbarmöbeln weg: Teile, die nah an der Mitte sind und groß genug
        def score(q):
            cxy = np.hypot(*q.centroid[:2])
            return q.area * (1.0 if cxy < 0.35 * D else 0.1)
        sc = [score(q) for q in parts]
        top = max(sc)
        m2 = trimesh.util.concatenate([q for q, s_ in zip(parts, sc) if s_ >= 0.08 * top])
    m2.apply_translation([0, 0, -m2.bounds[0][2]])
    return m2


async def _scan_photo(job: dict, upd) -> None:
    """Viele Fotos -> model.glb über COLMAP + OpenMVS (eigener Prozess). Teilt sich die Sperre mit dem lokalen Scan."""
    import trimesh  # noqa: PLC0415
    p = SCAN_DIR / job["id"]
    if _scan_local_lock.locked():
        upd(progress=1, msg="Wartet, ein anderer Scan läuft gerade …")
    async with _scan_local_lock:
        upd(progress=2, msg="Bereitet die Fotos vor …")
        imgs = await asyncio.to_thread(_scan_photo_prep, job)
        q = str(job.get("quality") or os.environ.get("JARVIS_SCAN3D_PHOTO_QUALITY") or "medium")
        args = [_sys.executable, "-I", str(SCAN_PHOTO_RUN), "--images", str(imgs), "--work", str(p / "pgm"),
                "--bin", str(SCAN_PHOTO_BIN), "--out", str(p / "pgm-mesh.ply"), "--cams", str(p / "pgm-cams.json"),
                "--quality", q if q in ("low", "medium", "high") else "medium"]
        thr = str(os.environ.get("JARVIS_SCAN3D_THREADS") or "")
        if thr.isdigit():
            args += ["--threads", thr]
        proc = await asyncio.create_subprocess_exec(*args, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT,
                                                    start_new_session=True)
        err, tail = "", []
        try:
            assert proc.stdout is not None
            async for raw in proc.stdout:
                line = raw.decode("utf-8", "replace").strip()
                if not line:
                    continue
                tail = (tail + [line])[-5:]
                if line.startswith("PROGRESS "):
                    parts = line.split(" ", 2)
                    try:
                        upd(progress=max(2, min(int(parts[1]), 96)), msg=parts[2] if len(parts) > 2 else "")
                    except ValueError:
                        pass
                elif line.startswith("ERROR "):
                    err = line[6:]
            rc = await asyncio.wait_for(proc.wait(), 60)
        except asyncio.CancelledError:
            try:
                os.killpg(proc.pid, 9)
            except Exception:  # noqa: BLE001
                proc.kill()
            raise
        if rc != 0 or not (p / "pgm-mesh.ply").exists():
            if not err and rc in (-9, 137):
                err = "Der Server hat die Photogrammetrie beendet (zu wenig Arbeitsspeicher?). In settings.env JARVIS_SCAN3D_PHOTO_QUALITY=low setzen."
            raise RuntimeError(err or f"Photogrammetrie fehlgeschlagen: {' | '.join(tail)[-250:]}")
    upd(progress=97, msg="Schneidet das Objekt aus der Umgebung …")

    def _clean():
        cams = _json.loads((p / "pgm-cams.json").read_text(encoding="utf-8"))
        mesh = trimesh.load(str(p / "pgm-mesh.ply"), force="mesh")
        obj = _scan_photo_clean(mesh, cams["cams"])
        obj.apply_transform(trimesh.transformations.rotation_matrix(-np.pi / 2, [1, 0, 0]))  # Z oben -> glTF Y oben
        (p / "model.glb").write_bytes(obj.export(file_type="glb"))
        job["images_used"] = len(cams["cams"])
        _shutil.rmtree(p / "pgm", ignore_errors=True)   # Zwischendateien (groß) weg, Netz + Kameras bleiben
        _shutil.rmtree(p / "pgm-fotos", ignore_errors=True)
    await asyncio.to_thread(_clean)


def _scan_path(sid: str) -> Path | None:
    if not _re.fullmatch(r"[a-f0-9]{12}", sid or ""):
        return None
    return SCAN_DIR / sid


def _scan_load(sid: str) -> dict | None:
    p = _scan_path(sid)
    try:
        return _json.loads((p / "scan.json").read_text(encoding="utf-8")) if p else None
    except Exception:  # noqa: BLE001
        return None


def _scan_save(job: dict) -> None:
    p = SCAN_DIR / job["id"]
    p.mkdir(parents=True, exist_ok=True)
    tmp = p / "scan.tmp"
    tmp.write_text(_json.dumps(job, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(p / "scan.json")


def _scan_public(job: dict) -> dict:
    keys = ("id", "name", "status", "progress", "msg", "created", "done", "size_mm", "dims_mm", "files",
            "images", "texture", "watertight", "triangles", "engine", "symmetric", "round_off", "images_used", "auto", "note", "smooth", "clean", "th_task", "quality", "edited", "slice")
    return {k: job.get(k) for k in keys}


def _scan_image_data_uri(raw: bytes) -> str:
    """Foto verkleinern (max. 1600 px, JPEG) und als data-URI an Meshy geben. Ohne Pillow: Original."""
    try:
        from PIL import Image, ImageOps  # noqa: PLC0415
        try:
            import pillow_heif  # noqa: PLC0415
            pillow_heif.register_heif_opener()
        except Exception:  # noqa: BLE001
            pass
        im = ImageOps.exif_transpose(Image.open(io.BytesIO(raw))).convert("RGB")
        im.thumbnail((1600, 1600))
        buf = io.BytesIO()
        im.save(buf, "JPEG", quality=88)
        raw, mime = buf.getvalue(), "image/jpeg"
    except Exception:  # noqa: BLE001
        mime = "image/png" if raw[:8] == b"\x89PNG\r\n\x1a\n" else "image/jpeg"
    return f"data:{mime};base64," + base64.b64encode(raw).decode()


def _write_3mf(vertices, faces, name: str) -> bytes:
    """Minimale 3MF-Datei (Einheit mm), ohne Zusatzpakete. Wird von PrusaSlicer, OrcaSlicer, Bambu, Cura gelesen."""
    from xml.sax.saxutils import quoteattr  # noqa: PLC0415
    vs = "".join(f'<vertex x="{x:.4f}" y="{y:.4f}" z="{z:.4f}"/>' for x, y, z in vertices)
    ts = "".join(f'<triangle v1="{a}" v2="{b}" v3="{c}"/>' for a, b, c in faces)
    model = ('<?xml version="1.0" encoding="UTF-8"?>\n'
             '<model unit="millimeter" xml:lang="de-DE" xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02">'
             f'<metadata name="Title">{_html_escape(name)}</metadata><metadata name="Application">Jarvis</metadata>'
             f'<resources><object id="1" type="model" name={quoteattr(name)}><mesh><vertices>{vs}</vertices>'
             f'<triangles>{ts}</triangles></mesh></object></resources><build><item objectid="1"/></build></model>')
    ctypes = ('<?xml version="1.0" encoding="UTF-8"?>\n<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
              '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
              '<Default Extension="model" ContentType="application/vnd.ms-package.3dmanufacturing-3dmodel+xml"/></Types>')
    rels = ('<?xml version="1.0" encoding="UTF-8"?>\n<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Target="/3D/3dmodel.model" Id="rel0" '
            'Type="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"/></Relationships>')
    buf = io.BytesIO()
    with _zipfile.ZipFile(buf, "w", _zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", ctypes)
        z.writestr("_rels/.rels", rels)
        z.writestr("3D/3dmodel.model", model)
    return buf.getvalue()


def _html_escape(s: str) -> str:
    return str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _scan_round(mesh, hint: bool = False):
    """Ist das Objekt rundherum gleich (Mülleimer, Vase, Becher)? Dann als perfekt runden Drehkörper neu bauen:
    die Seiten, die auf den Fotos fehlten oder die KI nur geraten hat, ergänzt Jarvis so selbst.
    Prüfung: in 30 Höhen-Scheiben den größten Abstand zur Mittelachse in 16 Richtungen messen; schwanken die kaum,
    ist es rund. hint = der Live-Scan hat schon gleiche Seiten gesehen (dann etwas großzügiger). Gibt None zurück, wenn nicht rund."""
    import trimesh  # noqa: PLC0415
    lo, hi = np.asarray(mesh.bounds[0], dtype=float), np.asarray(mesh.bounds[1], dtype=float)
    ext = hi - lo
    if ext[2] <= 0 or min(ext[0], ext[1]) <= 0:
        return None
    try:   # gleichmäßig verteilte Punkte auf der Oberfläche (grobe Netze haben sonst zu wenig Eckpunkte)
        v = np.asarray(trimesh.sample.sample_surface(mesh, 30000)[0], dtype=float)
    except Exception:  # noqa: BLE001
        v = np.asarray(mesh.vertices, dtype=float)
    if min(ext[0], ext[1]) / max(ext[0], ext[1]) < (0.8 if hint else 0.86):
        return None   # Grundfläche nicht rund genug (z. B. Kiste, Stuhl)
    cx, cy = (lo[0] + hi[0]) / 2, (lo[1] + hi[1]) / 2
    r = np.hypot(v[:, 0] - cx, v[:, 1] - cy)
    sec = ((np.arctan2(v[:, 1] - cy, v[:, 0] - cx) + np.pi) / (2 * np.pi) * 16).astype(int) % 16
    edges = np.linspace(lo[2] + ext[2] * 0.02, hi[2] - ext[2] * 0.02, 31)
    cvs, prof = [], []
    for z0, z1 in zip(edges[:-1], edges[1:]):
        m = (v[:, 2] >= z0) & (v[:, 2] < z1)
        if m.sum() < 32:
            continue
        mx = np.zeros(16)
        np.maximum.at(mx, sec[m], r[m])
        if (mx <= 0).any():
            continue
        cvs.append(float(mx.std() / mx.mean()))
        prof.append(((z0 + z1) / 2, float(np.median(mx))))
    if len(cvs) < 18 or float(np.median(cvs)) > (0.13 if hint else 0.09) or float(np.percentile(cvs, 85)) > (0.25 if hint else 0.18):
        return None
    zs = np.array([p_[0] for p_ in prof])
    rs = np.array([p_[1] for p_ in prof])
    rs = np.convolve(np.pad(rs, 1, mode="edge"), np.ones(3) / 3, mode="valid")  # leicht glätten
    line = [[0.0, lo[2]], [rs[0], lo[2]]] + [[float(a_), float(b_)] for a_, b_ in zip(rs, zs)] + [[rs[-1], hi[2]], [0.0, hi[2]]]
    try:
        out = trimesh.creation.revolve(np.array(line), sections=96)
    except Exception:  # noqa: BLE001
        return None
    out.apply_translation([cx, cy, 0])
    return out


def _scan_done_msg(job: dict) -> str:
    d = job.get("dims_mm") or [0, 0, 0]
    msg = f"Fertig: {d[0]:g} × {d[1]:g} × {d[2]:g} mm"
    if job.get("note") and job.get("engine") == "lokal":
        msg += " · aus dem besten Foto gebaut. " + str(job["note"])
    if job.get("symmetric"):
        msg += " · rundum gleich erkannt, Seiten ergänzt"
    elif not job.get("watertight"):
        msg += " (nicht ganz geschlossen, der Slicer repariert das meist)"
    return msg


def _scan_export(job: dict) -> None:
    """GLB -> druckfertig (Z oben, auf der Platte, mittig, Groesse in mm) -> STL + 3MF. Laeuft im Thread."""
    import trimesh  # noqa: PLC0415
    p = SCAN_DIR / job["id"]
    mesh = trimesh.load(str(p / "model.glb"), file_type="glb", force="mesh")
    if not isinstance(mesh, trimesh.Trimesh) or len(mesh.faces) == 0:
        raise ValueError("Das Modell enthält keine Flächen.")
    mesh.apply_transform(trimesh.transformations.rotation_matrix(np.pi / 2, [1, 0, 0]))  # glTF: Y oben -> Druck: Z oben
    mesh.merge_vertices()
    mesh.update_faces(mesh.nondegenerate_faces())
    mesh.remove_unreferenced_vertices()
    try:
        trimesh.repair.fix_normals(mesh)
        trimesh.repair.fill_holes(mesh)
    except Exception:  # noqa: BLE001
        pass
    # Nachbessern (in der 3D-Ansicht einstellbar): Krümel weg, Löcher zu, glätten
    if job.get("clean"):
        parts = mesh.split(only_watertight=False)
        if len(parts) > 1:
            big = max(q.area for q in parts)
            mesh = trimesh.util.concatenate([q for q in parts if q.area >= 0.05 * big])
        try:
            trimesh.repair.fill_holes(mesh)
        except Exception:  # noqa: BLE001
            pass
    lvl = int(job.get("smooth") or 0)
    if lvl > 0:
        try:
            trimesh.smoothing.filter_taubin(mesh, lamb=0.5, nu=-0.53, iterations=6 * lvl)
        except Exception:  # noqa: BLE001
            pass
    job["symmetric"] = False
    if not job.get("round_off"):
        rund = _scan_round(mesh, bool(job.get("sym_hint")))
        if rund is not None:
            mesh, job["symmetric"] = rund, True
    ext = mesh.extents
    longest = float(max(ext)) or 1.0
    mesh.apply_scale(float(job.get("size_mm") or 100) / longest)
    lo, hi = mesh.bounds
    mesh.apply_translation([-(lo[0] + hi[0]) / 2, -(lo[1] + hi[1]) / 2, -lo[2]])
    (p / "model.stl").write_bytes(mesh.export(file_type="stl"))
    (p / "model.3mf").write_bytes(_write_3mf(mesh.vertices, mesh.faces, job.get("name") or "Scan"))
    job["dims_mm"] = [round(float(v), 1) for v in mesh.extents]
    job["watertight"] = bool(mesh.is_watertight)
    job["triangles"] = int(len(mesh.faces))
    job["files"] = [f for f in ("stl", "3mf", "glb", "png") if (p / f"model.{f}").exists()]
    (p / "model.gcode").unlink(missing_ok=True)   # G-Code passt nicht mehr zum Modell
    job["slice"] = None


async def _meshy(method: str, path: str, key: str, body: dict | None = None) -> dict:
    async with httpx.AsyncClient(timeout=httpx.Timeout(120.0, connect=15.0)) as c:
        r = await c.request(method, MESHY_API + path, json=body, headers={"Authorization": f"Bearer {key}"})
    if r.status_code >= 400:
        try:
            det = r.json().get("message") or r.text
        except Exception:  # noqa: BLE001
            det = r.text
        hint = {401: "Schlüssel ungültig", 402: "Guthaben bei Meshy aufgebraucht", 429: "zu viele Anfragen, kurz warten"}.get(r.status_code, "")
        raise RuntimeError(f"Meshy HTTP {r.status_code}{' (' + hint + ')' if hint else ''}: {str(det)[:200]}")
    return r.json()


# Jeder Modell-Bau läuft als Gedanke (Menü „Gedanken“, Gehirn): Schritte je Weg, mit Prozent-Grenze bis wann er läuft
SCAN_STEPS = {
    "foto": [("Fotos vorbereiten", 3), ("Kamera-Positionen finden (COLMAP)", 40), ("Dichte Punktwolke rechnen (OpenMVS)", 82),
             ("3D-Netz bauen", 96), ("Objekt aus der Umgebung schneiden", 98), ("Druckfertig machen (STL, 3MF)", 101)],
    "lokal": [("3D-KI laden", 15), ("Objekt freistellen", 25), ("Form aus dem Foto bauen", 97), ("Druckfertig machen (STL, 3MF)", 101)],
    "meshy": [("Fotos an Meshy senden", 3), ("Meshy baut das Modell", 96), ("Modell laden", 98), ("Druckfertig machen (STL, 3MF)", 101)],
}


def _scan_th_start(job: dict) -> None:
    """Gedanke für diesen Bau anlegen (neu bei jedem Start/Neu-Bauen)."""
    if PREFS_UPSTREAM:
        return
    try:
        tid = _q("INSERT INTO tasks(ts, device, text, files, status) VALUES(?, ?, ?, '[]', 'denkt')",
                 (time.time(), "3D-Scan", f"3D-Modell bauen: {job.get('name') or 'Scan'} ({job.get('images') or '?'} Fotos)"))
    except Exception:  # noqa: BLE001 - Gedanken-Tabelle fehlt: dann eben ohne
        return
    job["th_task"], job["th_eng"] = tid, None
    _scan_th_steps(job)
    emit("task", {"id": tid, "status": "denkt"})


def _scan_th_steps(job: dict) -> None:
    tid, eng = job.get("th_task"), job.get("engine") or "lokal"
    if not tid or job.get("th_eng") == eng:
        return
    now = time.time()
    if job.get("th_eng"):  # Weg gewechselt (z. B. Fotos passten nicht zusammen): alte offene Schritte abbrechen
        _q("UPDATE thoughts SET status='abgebrochen', output=?, ended=? WHERE task=? AND status IN ('wartet', 'denkt')",
           (job.get("note") or "Weg gewechselt", now, tid))
    base = int((_q("SELECT MAX(n) AS m FROM thoughts WHERE task=?", (tid,), one=True) or {}).get("m") or 0)
    for i, (title, _) in enumerate(SCAN_STEPS.get(eng, SCAN_STEPS["lokal"]), 1):
        _q("INSERT INTO thoughts(task, n, kind, title, prompt, deps, web) VALUES(?, ?, 'schritt', ?, '', '[]', 0)", (tid, base + i, title))
    job["th_eng"], job["th_base"] = eng, base


def _scan_th_sync(job: dict) -> None:
    """Fortschritt des Baus auf die Gedanken-Schritte spiegeln."""
    tid = job.get("th_task")
    if not tid or PREFS_UPSTREAM:
        return
    try:
        _scan_th_steps(job)
        base, now, st = int(job.get("th_base") or 0), time.time(), job.get("status")
        steps = SCAN_STEPS.get(job.get("th_eng") or "lokal", SCAN_STEPS["lokal"])
        prog = int(job.get("progress") or 0)
        cur = next((i for i, (_, b) in enumerate(steps, 1) if prog < b), len(steps))
        for t in _q("SELECT * FROM thoughts WHERE task=? AND n>? ORDER BY n", (tid, base)):
            k = t["n"] - base
            if st == "fertig" or k < cur:
                want = "fertig"
            elif k == cur:
                want = "Fehler" if st == "fehler" else "abgebrochen" if st == "gestoppt" else "denkt"
            else:
                want = "abgebrochen" if st in ("fehler", "gestoppt") else "wartet"
            kw = {}
            if t["status"] != want:
                kw["status"] = want
                if want in ("denkt", "fertig", "Fehler") and not t["started"]:
                    kw["started"] = now
                if want in ("fertig", "Fehler", "abgebrochen"):
                    kw["ended"] = now
            if k == cur and job.get("msg"):
                kw["output"] = str(job["msg"])[:2000]
            if kw:
                _thought_set(t["id"], **kw)
                emit("thought", {"task": tid, "id": t["id"], "status": kw.get("status", t["status"])})
        if st in ("fertig", "fehler", "gestoppt"):
            res = str(job.get("msg") or "")
            if st == "fertig":
                res = f"{res}\nDateien: STL und 3MF unter 3D-Scan → Meine Modelle."
            _q("UPDATE tasks SET status=?, result=?, ended=? WHERE id=?",
               ({"fertig": "fertig", "fehler": "Fehler", "gestoppt": "abgebrochen"}[st], res, now, tid))
            _task_jobs.pop(tid, None)
            emit("task", {"id": tid, "status": st})
    except Exception:  # noqa: BLE001 - Gedanken sind nur Anzeige, der Bau läuft weiter
        pass


async def _scan_run(sid: str) -> None:
    job = _scan_load(sid)
    if not job:
        return
    p = SCAN_DIR / sid

    def upd(**kw) -> None:
        job.update(kw)
        _scan_save(job)
        _scan_th_sync(job)
        emit("scan3d", _scan_public(job))

    if not job.get("th_task") or (_q("SELECT status FROM tasks WHERE id=?", (job["th_task"],), one=True) or {}).get("status") != "denkt":
        _scan_th_start(job)
        _scan_save(job)
    me = asyncio.current_task()
    if job.get("th_task") and me:
        _task_jobs[job["th_task"]] = me   # „Stoppen“ im Menü Gedanken stoppt den Bau

    try:
        if job.get("engine") in ("lokal", "foto"):
            if job.get("engine") == "foto":
                if not _scan_photo_ok():
                    raise RuntimeError("Die Photogrammetrie ist noch nicht installiert. In AMP: Stop, Update (dauert beim ersten Mal länger), Start.")
                if not (p / "model.glb").exists():
                    try:
                        await _scan_photo(job, upd)
                    except RuntimeError as e:
                        if not job.get("auto") or not _scan_local_ok():
                            raise
                        # Automatisch: Fotos passten nicht zusammen -> mit dem besten Einzelfoto weitermachen
                        upd(engine="lokal", progress=2, note=f"Die Fotos passten nicht zusammen ({str(e)[:160]}).",
                            msg="Fotos passten nicht zusammen, baue aus dem besten Foto …")
                        await _scan_local(job, upd)
            elif not _scan_local_ok():
                raise RuntimeError("Der lokale 3D-Scan ist noch nicht installiert. In AMP: Stop, Update (dauert beim ersten Mal länger), Start.")
            elif not (p / "model.glb").exists():
                await _scan_local(job, upd)
            upd(progress=98, msg="Mache es druckfertig (STL, 3MF) …")
            await asyncio.to_thread(_scan_export, job)
            d = job.get("dims_mm") or [0, 0, 0]
            upd(status="fertig", progress=100, done=time.time(),
                msg=_scan_done_msg(job))
            announce(f"Dein 3D-Modell „{job.get('name')}“ ist fertig, {USER_TITLE}.", source="3D-Scan")
            return
        key = _secrets_load().get("meshy_key", "")
        if not key:
            raise RuntimeError("Kein Meshy-Schlüssel. Einstellungen → Verbindungen → 3D-Scan.")
        if not job.get("task"):
            imgs = sorted(p.glob("foto-*"), key=lambda x: int(_re.sub(r"\D", "", x.stem) or 0))
            if len(imgs) > SCAN_MAX_IMAGES:  # Meshy nimmt höchstens 4: gleichmäßig rundum verteilt
                imgs = [imgs[int(i * len(imgs) / SCAN_MAX_IMAGES)] for i in range(SCAN_MAX_IMAGES)]
            uris = [await asyncio.to_thread(_scan_image_data_uri, f.read_bytes()) for f in imgs]
            opts = {"should_remesh": True, "topology": "triangle", "target_polycount": 100000,
                    "should_texture": bool(job.get("texture")), "enable_pbr": False}
            if len(uris) == 1:
                kind, body = "image-to-3d", {"image_url": uris[0], **opts}
            else:
                kind, body = "multi-image-to-3d", {"image_urls": uris, **opts}
            upd(status="läuft", progress=2, msg="Fotos an Meshy gesendet …")
            res = await _meshy("POST", f"/openapi/v1/{kind}", key, body)
            tid = res.get("result") or res.get("id")
            if not tid:
                raise RuntimeError("Meshy hat keine Auftragsnummer geliefert.")
            upd(task=tid, kind=kind)
        deadline = time.time() + 30 * 60
        while True:
            t = await _meshy("GET", f"/openapi/v1/{job['kind']}/{job['task']}", key)
            st = str(t.get("status", "")).upper()
            if st == "SUCCEEDED":
                break
            if st in ("FAILED", "CANCELED", "EXPIRED"):
                err = (t.get("task_error") or {}).get("message") or st
                raise RuntimeError(f"Meshy konnte kein Modell bauen: {err}")
            prog = int(t.get("progress") or 0)
            upd(progress=max(3, min(prog, 95)), msg=("Wartet bei Meshy …" if st == "PENDING" else f"Meshy baut das Modell … {prog} %"))
            if time.time() > deadline:
                raise RuntimeError("Meshy braucht über 30 Minuten. Später „Nochmal“ drücken.")
            await asyncio.sleep(5)
        urls = t.get("model_urls") or {}
        if not urls.get("glb"):
            raise RuntimeError("Meshy hat kein GLB-Modell geliefert.")
        upd(progress=96, msg="Lade Modell herunter …")
        async with httpx.AsyncClient(timeout=httpx.Timeout(300.0, connect=15.0), follow_redirects=True) as c:
            r = await c.get(urls["glb"])
            r.raise_for_status()
            (p / "model.glb").write_bytes(r.content)
            if t.get("thumbnail_url"):
                try:
                    th = await c.get(t["thumbnail_url"])
                    if th.status_code == 200:
                        (p / "model.png").write_bytes(th.content)
                except httpx.HTTPError:
                    pass
        upd(progress=98, msg="Mache es druckfertig (STL, 3MF) …")
        await asyncio.to_thread(_scan_export, job)
        d = job.get("dims_mm") or [0, 0, 0]
        upd(status="fertig", progress=100, done=time.time(),
            msg=_scan_done_msg(job))
        announce(f"Dein 3D-Modell „{job.get('name')}“ ist fertig, {USER_TITLE}.", source="3D-Scan")
    except ImportError as e:
        mod = (getattr(e, "name", None) or "trimesh/scipy/networkx").split(".")[0]
        upd(status="fehler", msg=f"Auf dem Server fehlt das Paket „{mod}“. In AMP: Stop, Update, Start, dann „Nochmal“.")
    except asyncio.CancelledError:
        if p.exists():  # gestoppt (nicht gelöscht)
            upd(status="fehler", msg="Gestoppt. Mit „Nochmal“ neu starten.")
            _scan_th_sync({**job, "status": "gestoppt"})
        elif job.get("th_task"):
            _scan_th_sync({**job, "status": "gestoppt", "msg": "Scan gelöscht"})
        raise
    except Exception as exc:  # noqa: BLE001
        upd(status="fehler", msg=str(exc)[:300])
    finally:
        _scan_tasks.pop(sid, None)


def _scan_start(sid: str) -> None:
    if sid not in _scan_tasks:
        _scan_tasks[sid] = asyncio.get_running_loop().create_task(_scan_run(sid))


@app.on_event("startup")
async def _scan_resume():
    """Nach einem Neustart laufende Scans weiter abfragen (die Arbeit liegt ja bei Meshy)."""
    if not SCAN_DIR.is_dir():
        return
    for f in SCAN_DIR.glob("*/scan.json"):
        job = _scan_load(f.parent.name)
        if job and job.get("status") == "läuft":
            _scan_start(job["id"])


@app.get("/j/scan3d")
async def scan3d_list():
    jobs = []
    if SCAN_DIR.is_dir():
        for f in SCAN_DIR.glob("*/scan.json"):
            j = _scan_load(f.parent.name)
            if j:
                jobs.append(_scan_public(j))
    jobs.sort(key=lambda j: j.get("created") or 0, reverse=True)
    return JSONResponse({"configured": bool(_secrets_load().get("meshy_key")), "local": _scan_local_ok(),
                         "photo": _scan_photo_ok(), "photo_why": _scan_photo_why(), "photo_max": SCAN_PHOTO_MAX, "photo_min": SCAN_PHOTO_MIN,
                         "max_images": SCAN_MAX_IMAGES, "slicer": bool(_d3_slicer()), "scans": jobs},
                        headers={"Cache-Control": "no-store"})


@app.post("/j/scan3d")
async def scan3d_create(request: Request):
    try:
        form = await request.form()
    except Exception:  # noqa: BLE001
        return JSONResponse({"detail": "Fotos fehlen"}, status_code=400)
    files = [f for f in form.getlist("fotos") if hasattr(f, "read")]
    if not files:
        return JSONResponse({"detail": "Bitte mindestens ein Foto aufnehmen."}, status_code=400)
    engine = str(form.get("engine") or "auto")
    engine = engine if engine in ("lokal", "meshy", "foto", "auto") else "auto"
    auto = engine == "auto"
    auto_note = ""
    if auto:  # Jarvis entscheidet: viele Fotos rundum -> Photogrammetrie, sonst ein Foto (TripoSR), zur Not Meshy
        hand = str(form.get("motion") or "") == "hand"   # in der Hand gedreht: Hintergrund steht still, Photogrammetrie klappt nicht
        auto_note = ""
        if not hand and len(files) >= SCAN_PHOTO_MIN and _scan_photo_ok():
            engine = "foto"
        elif _scan_local_ok():
            engine = "lokal"
            if hand:
                auto_note = "In der Hand gedreht: dafür nimmt Jarvis das beste Foto."
            elif len(files) < SCAN_PHOTO_MIN:
                auto_note = f"Nur {len(files)} Fotos, für „alle Fotos“ braucht es mindestens {SCAN_PHOTO_MIN}."
            else:
                auto_note = "„Viele Fotos“ geht auf dem Server noch nicht: " + _scan_photo_why()
        elif _secrets_load().get("meshy_key"):
            engine = "meshy"
        elif len(files) >= SCAN_PHOTO_MIN and _scan_photo_ok():
            engine = "foto"
        else:
            return JSONResponse({"detail": "Der 3D-Scan ist noch nicht installiert. In AMP: Stop, Update, Start."}, status_code=400)
    cap = SCAN_PHOTO_MAX if engine == "foto" or auto else SCAN_MAX_IMAGES   # automatisch: alle behalten (für „Neu bauen“)
    if len(files) > cap:  # gleichmaessig verteilt auswaehlen
        step = len(files) / cap
        files = [files[int(i * step)] for i in range(cap)]
    if engine == "foto" and len(files) < SCAN_PHOTO_MIN:
        return JSONResponse({"detail": f"Für „Viele Fotos“ mindestens {SCAN_PHOTO_MIN} Fotos rundum, besser 25 bis 40."}, status_code=400)
    try:
        size = float(str(form.get("size_mm") or "100").replace(",", "."))
    except ValueError:
        size = 100.0
    size = max(1.0, min(size, 2000.0))
    name = _re.sub(r"[\x00-\x1f]", "", str(form.get("name") or "").strip())[:60] or "Scan " + time.strftime("%d.%m. %H:%M")
    if engine == "lokal" and not auto:
        files = files[:1]  # TripoSR nutzt ein Foto (das vordere)
    sid = _secrets.token_hex(6)
    p = SCAN_DIR / sid
    p.mkdir(parents=True, exist_ok=True)
    for i, f in enumerate(files):
        raw = await f.read()
        if len(raw) > 25 * 1024 * 1024:
            return JSONResponse({"detail": "Ein Foto ist größer als 25 MB."}, status_code=400)
        (p / f"foto-{i + 1}.img").write_bytes(raw)
    job = {"id": sid, "name": name, "size_mm": size, "engine": engine, "auto": auto, "note": auto_note if auto else "", "sym_hint": str(form.get("symmetric") or "") == "1", "texture": str(form.get("texture") or "") in ("1", "true", "on"),
           "status": "läuft", "progress": 0, "msg": "Startet …", "created": time.time(), "images": len(files), "files": []}
    _scan_save(job)
    _scan_start(sid)
    return JSONResponse(_scan_public(job))


@app.get("/j/scan3d/{sid}/file/{fmt}")
async def scan3d_file(sid: str, fmt: str):
    p, job = _scan_path(sid), _scan_load(sid)
    if not p or not job or fmt not in SCAN_FORMATS or not (p / f"model.{fmt}").is_file():
        return JSONResponse({"detail": "Nicht gefunden"}, status_code=404)
    safe = _re.sub(r"[^\w\-. ]", "_", job.get("name") or "scan").strip() or "scan"
    return FileResponse(p / f"model.{fmt}", media_type=SCAN_FORMATS[fmt], filename=f"{safe}.{fmt}")


SCAN_PROFILE = SCAN_DIR / "profile.json"
_SCAN_PROFILE_KEYS = {"n": (int, float), "motionMax": (int, float), "sharpMin": (int, float), "changeMin": (int, float),
                      "manualRate": (int, float), "modePc": str, "modePhone": str, "secs": (int, float)}


@app.get("/j/scan3d/profile")
async def scan3d_profile_get():
    """Was Jarvis aus Svens bisherigen Live-Scans gelernt hat (Schwellen, bevorzugter Modus)."""
    try:
        d = _json.loads(SCAN_PROFILE.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        d = {}
    return JSONResponse(d if isinstance(d, dict) else {}, headers={"Cache-Control": "no-store"})


@app.put("/j/scan3d/profile")
async def scan3d_profile_put(request: Request):
    try:
        d = await request.json()
        assert isinstance(d, dict)
    except Exception:  # noqa: BLE001
        return JSONResponse({"detail": "Kein gueltiges JSON"}, status_code=400)
    out = {k: v for k, v in d.items() if k in _SCAN_PROFILE_KEYS and isinstance(v, _SCAN_PROFILE_KEYS[k]) and not isinstance(v, bool)}
    for k in ("modePc", "modePhone"):
        if k in out and out[k] not in ("sensor", "walk", "hand"):
            out.pop(k)
    SCAN_DIR.mkdir(parents=True, exist_ok=True)
    SCAN_PROFILE.write_text(_json.dumps(out), encoding="utf-8")
    return JSONResponse(out)


@app.post("/j/scan3d/{sid}/size")
async def scan3d_resize(sid: str, request: Request):
    job = _scan_load(sid)
    if not job or job.get("status") != "fertig":
        return JSONResponse({"detail": "Scan nicht fertig"}, status_code=400)
    try:
        size = float(str((await request.json()).get("size_mm")).replace(",", "."))
        assert 1 <= size <= 2000
    except Exception:  # noqa: BLE001
        return JSONResponse({"detail": "Größe 1 bis 2000 mm"}, status_code=400)
    job["size_mm"] = size
    try:
        await asyncio.to_thread(_scan_export, job)
    except Exception as exc:  # noqa: BLE001
        return JSONResponse({"detail": str(exc)[:200]}, status_code=500)
    d = job["dims_mm"]
    job["msg"] = _scan_done_msg(job)
    _scan_save(job)
    return JSONResponse(_scan_public(job))


@app.post("/j/scan3d/{sid}/round")
async def scan3d_round(sid: str, request: Request):
    """Rund-Ergänzung für einen fertigen Scan an/aus (z. B. wenn ein Objekt doch nicht rundherum gleich ist)."""
    job = _scan_load(sid)
    if not job or job.get("status") != "fertig":
        return JSONResponse({"detail": "Scan nicht fertig"}, status_code=400)
    try:
        on = bool((await request.json()).get("on", True))
    except Exception:  # noqa: BLE001
        on = True
    job["round_off"] = not on
    if on:
        job["sym_hint"] = True  # selbst gewünscht: großzügiger prüfen
    try:
        await asyncio.to_thread(_scan_export, job)
    except Exception as exc:  # noqa: BLE001
        return JSONResponse({"detail": str(exc)[:200]}, status_code=500)
    job["msg"] = _scan_done_msg(job)
    if on and not job.get("symmetric"):
        job["msg"] += " · nicht rund genug zum Ergänzen"
    _scan_save(job)
    return JSONResponse(_scan_public(job))


@app.post("/j/scan3d/{sid}/fix")
async def scan3d_fix(sid: str, request: Request):
    """Fertiges Modell nachbessern: smooth 0-3 (Ränder glätten), clean (Krümel weg, Löcher schließen). Ohne neu zu rechnen."""
    job = _scan_load(sid)
    if not job or job.get("status") != "fertig":
        return JSONResponse({"detail": "Scan nicht fertig"}, status_code=400)
    try:
        d = await request.json()
    except Exception:  # noqa: BLE001
        d = {}
    if "smooth" in d:
        try:
            job["smooth"] = max(0, min(3, int(d["smooth"])))
        except (TypeError, ValueError):
            pass
    if "clean" in d:
        job["clean"] = bool(d["clean"])
    try:
        await asyncio.to_thread(_scan_export, job)
    except Exception as exc:  # noqa: BLE001
        return JSONResponse({"detail": str(exc)[:200]}, status_code=500)
    job["msg"] = _scan_done_msg(job)
    _scan_save(job)
    emit("scan3d", _scan_public(job))
    return JSONResponse(_scan_public(job))


@app.post("/j/scan3d/{sid}/rebuild")
async def scan3d_rebuild(sid: str, request: Request):
    """Modell neu bauen: engine = "auto" (wie beim ersten Mal), "foto" (alle Fotos), "lokal" (bestes Foto) oder "meshy"."""
    job, p = _scan_load(sid), _scan_path(sid)
    if not job or not p or job.get("status") == "läuft":
        return JSONResponse({"detail": "Scan läuft noch oder fehlt"}, status_code=400)
    try:
        body = await request.json()
    except Exception:  # noqa: BLE001
        body = {}
    eng = str(body.get("engine") or "auto")
    if body.get("quality") in ("high", "medium"):
        job["quality"] = body["quality"]
    n = len(list(p.glob("foto-*")))
    if eng == "auto":
        eng = job.get("first_engine") or job.get("engine") or "lokal"
    if eng == "best":   # beste verfügbare Art für diese Fotos
        eng = "foto" if n >= SCAN_PHOTO_MIN and _scan_photo_ok() else "lokal" if _scan_local_ok() else "meshy"
    if eng == "foto" and n < SCAN_PHOTO_MIN:
        return JSONResponse({"detail": f"Für „alle Fotos“ braucht es mindestens {SCAN_PHOTO_MIN} Fotos, dieser Scan hat {n}."}, status_code=400)
    if eng == "foto" and not _scan_photo_ok():
        return JSONResponse({"detail": "„Viele Fotos“ geht auf dem Server noch nicht: " + _scan_photo_why()}, status_code=400)
    if eng == "lokal" and not _scan_local_ok():
        return JSONResponse({"detail": "Der lokale 3D-Scan ist nicht installiert."}, status_code=400)
    if eng == "meshy" and not _secrets_load().get("meshy_key"):
        return JSONResponse({"detail": "Kein Meshy-Schlüssel eingetragen."}, status_code=400)
    if eng not in ("foto", "lokal", "meshy"):
        return JSONResponse({"detail": "Unbekannter Weg"}, status_code=400)
    job.setdefault("first_engine", job.get("engine"))
    for f in list(p.glob("model.*")) + list(p.glob("pgm-*")):
        if f.is_file() and f.name != "model.png":
            f.unlink(missing_ok=True)
    for k in ("task", "kind", "note", "dims_mm", "triangles", "images_used", "hist", "redo", "edited", "slice"):
        job.pop(k, None)
    import shutil  # noqa: PLC0415 - Designer-Stände gehören zum alten Modell
    shutil.rmtree(p / "edit", ignore_errors=True)
    (p / "orig.stl").unlink(missing_ok=True)
    job.update(engine=eng, status="läuft", progress=1, msg="Baut neu …", files=[], auto=False)
    _scan_save(job)
    _scan_start(sid)
    return JSONResponse(_scan_public(job))


@app.post("/j/scan3d/{sid}/retry")
async def scan3d_retry(sid: str):
    job = _scan_load(sid)
    if not job or job.get("status") != "fehler":
        return JSONResponse({"detail": "Nichts zu wiederholen"}, status_code=400)
    if job.get("task") and not (SCAN_DIR / sid / "model.glb").exists() and "konnte kein Modell" in (job.get("msg") or ""):
        job.pop("task", None)  # Meshy-Auftrag fehlgeschlagen: neu senden
    job.update(status="läuft", msg="Nochmal …", progress=1)
    _scan_save(job)
    _scan_start(sid)
    return JSONResponse(_scan_public(job))


@app.delete("/j/scan3d/{sid}")
async def scan3d_delete(sid: str):
    p = _scan_path(sid)
    if not p or not p.is_dir():
        return JSONResponse({"detail": "Nicht gefunden"}, status_code=404)
    t = _scan_tasks.pop(sid, None)
    if t:
        t.cancel()
    import shutil  # noqa: PLC0415
    shutil.rmtree(p, ignore_errors=True)
    return JSONResponse({"ok": True})


# ---------------- 3D-Designer: fertiges Modell bearbeiten, optimieren und für den Drucker slicen ----------------
# Jede Änderung arbeitet auf dem druckfertigen Modell (model.stl, Z oben, mm, mittig auf der Platte) und schreibt
# STL, 3MF und GLB neu (das GLB, damit "Größe" und "Glätten" der 3D-Ansicht weiter auf dem bearbeiteten Stand rechnen).
# Vorher kommt der alte Stand in edit/<n>.stl (Rückgängig, max. D3_HIST_MAX Schritte), der Stand vor der ersten Bearbeitung als orig.stl.
# Drucken: PrusaSlicer (install.sh legt jarvis/slicer an) macht G-Code für Svens Drucker. Sven hat einen Creality Ender 3
# ohne Netzwerk: die .gcode-Datei kommt auf die SD-Karte. Booleans (Schneiden mit Deckel, Formen abziehen, Sockel) mit manifold3d.
import shutil as _shutil

SCAN_FORMATS.update({"obj": "model/obj", "gcode": "text/x-gcode"})
SLICER_DIR = Path(os.environ.get("JARVIS_SLICER_DIR", DATA_DIR.parent / "slicer"))
D3_HIST_MAX = 30
_d3_locks: dict[str, asyncio.Lock] = {}

# Drucker (Druckbett x, y, Höhe in mm). Alle Creality Ender 3 drucken von SD-Karte/USB-Stick.
D3_PRINTERS = {
    "ender3": {"name": "Ender-3 / Ender-3 Pro", "bed": [220, 220, 250], "direct": False, "speed": 50, "flavor": "marlin2"},
    "ender3v2": {"name": "Ender-3 V2 / V2 Neo", "bed": [220, 220, 250], "direct": False, "speed": 60, "flavor": "marlin2"},
    "ender3s1": {"name": "Ender-3 S1 / S1 Pro / S1 Plus", "bed": [220, 220, 270], "direct": True, "speed": 60, "flavor": "marlin2"},
    "ender3v3se": {"name": "Ender-3 V3 SE", "bed": [220, 220, 250], "direct": True, "speed": 120, "flavor": "marlin2"},
    "ender3v3ke": {"name": "Ender-3 V3 KE", "bed": [220, 220, 240], "direct": True, "speed": 150, "flavor": "klipper"},
    "ender3v3": {"name": "Ender-3 V3 (CoreXZ)", "bed": [220, 220, 250], "direct": True, "speed": 150, "flavor": "klipper"},
    "ender3max": {"name": "Ender-3 Max / Max Neo", "bed": [300, 300, 340], "direct": False, "speed": 50, "flavor": "marlin2"},
}
# Material: Düse, Düse 1. Schicht, Bett, Dichte g/cm³, Lüfter %, Preis €/kg (für die Kosten-Schätzung)
D3_MATERIALS = {
    "PLA": {"t": 205, "t1": 210, "bed": 60, "rho": 1.24, "fan": 100, "eur": 20},
    "PETG": {"t": 235, "t1": 240, "bed": 75, "rho": 1.27, "fan": 40, "eur": 22},
    "ABS": {"t": 240, "t1": 245, "bed": 100, "rho": 1.04, "fan": 0, "eur": 22},
    "TPU": {"t": 225, "t1": 225, "bed": 50, "rho": 1.21, "fan": 60, "eur": 30},
}
D3_QUALITY = {"fein": (0.12, 0.2), "normal": (0.2, 0.2), "schnell": (0.28, 0.28)}
D3_DEFAULT = {"drucker": "ender3", "material": "PLA", "qualitaet": "normal", "fuellung": 15, "stuetzen": "aus",
              "haftrand": False, "kopien": 1}


def _d3_settings() -> dict:
    s = dict(D3_DEFAULT)
    saved = _kv_get("drucker3d", {}) or {}
    if isinstance(saved, dict):
        s.update({k: v for k, v in saved.items() if k in D3_DEFAULT})
    if s["drucker"] not in D3_PRINTERS:
        s["drucker"] = "ender3"
    if s["material"] not in D3_MATERIALS:
        s["material"] = "PLA"
    if s["qualitaet"] not in D3_QUALITY:
        s["qualitaet"] = "normal"
    if s["stuetzen"] not in ("aus", "auto", "bett"):
        s["stuetzen"] = "aus"
    try:
        s["fuellung"] = max(0, min(100, int(s["fuellung"])))
        s["kopien"] = max(1, min(20, int(s["kopien"])))
    except (TypeError, ValueError):
        s["fuellung"], s["kopien"] = 15, 1
    s["haftrand"] = bool(s["haftrand"])
    return s


def _d3_slicer() -> str:
    env = os.environ.get("JARVIS_SLICER_BIN", "")
    if env and Path(env).exists():
        return env
    w = SLICER_DIR / "prusa-slicer"
    if (SLICER_DIR / "ready").exists() and w.exists():
        return str(w)
    return _shutil.which("prusa-slicer") or ""


def _d3_mf():
    try:
        import manifold3d  # noqa: PLC0415
        return manifold3d
    except Exception:  # noqa: BLE001
        return None


def _d3_to_mf(mesh, close: bool = False):
    mf = _d3_mf()
    if mf is not None and close and not mesh.is_watertight:   # offene Scans: Löcher erst zumachen
        try:
            mesh = _d3_fill_loops(mesh.copy())
        except Exception:  # noqa: BLE001
            pass
    if mf is None or not mesh.is_watertight:
        return None
    try:
        m = mf.Manifold(mf.Mesh(vert_properties=np.asarray(mesh.vertices, dtype=np.float32),
                                tri_verts=np.asarray(mesh.faces, dtype=np.uint32)))
        return None if m.is_empty() else m
    except Exception:  # noqa: BLE001
        return None


def _d3_from_mf(m):
    import trimesh  # noqa: PLC0415
    o = m.to_mesh()
    return trimesh.Trimesh(np.asarray(o.vert_properties)[:, :3], np.asarray(o.tri_verts), process=True)


def _d3_place(mesh):
    """Mittig auf die Druckplatte stellen (x, y mittig um 0, unterste Stelle z = 0)."""
    lo, hi = mesh.bounds
    mesh.apply_translation([-(lo[0] + hi[0]) / 2, -(lo[1] + hi[1]) / 2, -lo[2]])
    return mesh


def _d3_load(job: dict):
    import trimesh  # noqa: PLC0415
    m = trimesh.load(str(SCAN_DIR / job["id"] / "model.stl"), file_type="stl", force="mesh")
    if not isinstance(m, trimesh.Trimesh) or len(m.faces) == 0:
        raise ValueError("Das Modell enthält keine Flächen.")
    return m


def _d3_write(job: dict, mesh) -> None:
    """Bearbeiteten Stand speichern: STL, 3MF, GLB (glTF Y oben), Werte im Auftrag."""
    import trimesh  # noqa: PLC0415
    p = SCAN_DIR / job["id"]
    if len(mesh.faces) == 0:
        raise ValueError("Danach wäre vom Modell nichts mehr übrig.")
    _d3_place(mesh)
    (p / "model.stl").write_bytes(mesh.export(file_type="stl"))
    (p / "model.3mf").write_bytes(_write_3mf(mesh.vertices, mesh.faces, job.get("name") or "Modell"))
    g = mesh.copy()
    g.apply_transform(trimesh.transformations.rotation_matrix(-np.pi / 2, [1, 0, 0]))
    (p / "model.glb").write_bytes(g.export(file_type="glb"))
    for f in ("model.obj", "model.gcode"):
        (p / f).unlink(missing_ok=True)
    ext = mesh.extents
    job.update(dims_mm=[round(float(v), 1) for v in ext], size_mm=round(float(max(ext)), 2), watertight=bool(mesh.is_watertight),
               triangles=int(len(mesh.faces)), smooth=0, clean=False, round_off=True, symmetric=False, edited=True, slice=None,
               files=[f for f in ("stl", "3mf", "glb", "png") if (p / f"model.{f}").exists()])
    d = job["dims_mm"]
    job["msg"] = f"Bearbeitet: {d[0]:g} × {d[1]:g} × {d[2]:g} mm" + ("" if job["watertight"] else " (nicht ganz geschlossen)")


def _d3_commit(job: dict, mesh, label: str) -> None:
    """Alten Stand für Rückgängig sichern, dann neuen Stand schreiben."""
    p = SCAN_DIR / job["id"]
    h = p / "edit"
    h.mkdir(exist_ok=True)
    if not (p / "orig.stl").exists():   # Stand vor der ersten Bearbeitung (für "Original")
        _shutil.copy2(p / "model.stl", p / "orig.stl")
    hist, redo = job.get("hist") or [], job.get("redo") or []
    n = max([e["n"] for e in hist + redo] + [0]) + 1
    _shutil.copy2(p / "model.stl", h / f"{n}.stl")
    hist.append({"n": n, "label": label})
    while len(hist) > D3_HIST_MAX:
        (h / f"{hist.pop(0)['n']}.stl").unlink(missing_ok=True)
    for e in redo:
        (h / f"{e['n']}.stl").unlink(missing_ok=True)
    job["hist"], job["redo"] = hist, []
    _d3_write(job, mesh)


def _d3_step(job: dict, back: bool) -> str:
    """Rückgängig (back) oder Wiederholen: Stand tauschen."""
    import trimesh  # noqa: PLC0415
    p = SCAN_DIR / job["id"]
    src, dst = ("hist", "redo") if back else ("redo", "hist")
    st = job.get(src) or []
    if not st:
        raise ValueError("Nichts mehr " + ("rückgängig zu machen." if back else "zu wiederholen."))
    e = st.pop()
    n = max([x["n"] for x in (job.get("hist") or []) + (job.get("redo") or []) + [e]] + [0]) + 1
    _shutil.copy2(p / "model.stl", p / "edit" / f"{n}.stl")
    (job.setdefault(dst, [])).append({"n": n, "label": e["label"]})
    m = trimesh.load(str(p / "edit" / f"{e['n']}.stl"), file_type="stl", force="mesh")
    (p / "edit" / f"{e['n']}.stl").unlink(missing_ok=True)
    job[src] = st
    _d3_write(job, m)
    return e["label"]


def _d3_num(d: dict, k: str, lo: float, hi: float, default: float | None = None) -> float:
    try:
        v = float(str(d.get(k)).replace(",", "."))
    except (TypeError, ValueError):
        if default is None:
            raise ValueError(f"Wert „{k}“ fehlt.") from None
        return default
    if not lo <= v <= hi:
        raise ValueError(f"„{k}“ muss zwischen {lo:g} und {hi:g} liegen.")
    return v


_D3_AX = {"x": 0, "y": 1, "z": 2}


def _d3_axis(d: dict) -> int:
    a = str(d.get("achse") or "z").lower()
    if a not in _D3_AX:
        raise ValueError("Achse x, y oder z")
    return _D3_AX[a]


def _d3_cleanup(mesh):
    mesh.merge_vertices()
    mesh.update_faces(mesh.nondegenerate_faces())
    mesh.update_faces(mesh.unique_faces())
    mesh.remove_unreferenced_vertices()
    return mesh


def _d3_fill_loops(mesh):
    """Größere Löcher schließen (fill_holes kann nur ganz kleine): jeden offenen Rand mit einem Fächer zur Mitte zumachen."""
    import trimesh  # noqa: PLC0415
    rows = trimesh.grouping.group_rows(mesh.edges_sorted, require_count=1)
    if not len(rows):
        return mesh
    nxt = {int(v): int(u) for u, v in mesh.edges[rows]}   # Rand rückwärts laufen = passende Drehrichtung
    seen, verts, faces, vi = set(), [np.asarray(mesh.vertices)], [np.asarray(mesh.faces)], len(mesh.vertices)
    for start in list(nxt):
        if start in seen:
            continue
        loop, cur = [], start
        while cur not in seen and cur in nxt and len(loop) < 100000:
            seen.add(cur)
            loop.append(cur)
            cur = nxt[cur]
        if len(loop) < 3 or cur != start:
            continue
        verts.append(np.asarray(mesh.vertices)[loop].mean(axis=0, keepdims=True))
        faces.append(np.array([[a, b, vi] for a, b in zip(loop, loop[1:] + loop[:1])]))
        vi += 1
    out = trimesh.Trimesh(np.vstack(verts), np.vstack(faces), process=True)
    trimesh.repair.fix_normals(out)
    return out


def _d3_arrange(parts: list, gap: float = 8.0):
    """Teile nebeneinander auf die Platte legen (eine Reihe in x)."""
    import trimesh  # noqa: PLC0415
    x, out = 0.0, []
    for q in parts:
        lo, hi = q.bounds
        q.apply_translation([x - lo[0], -(lo[1] + hi[1]) / 2, -lo[2]])
        x += (hi[0] - lo[0]) + gap
        out.append(q)
    return trimesh.util.concatenate(out)


def _d3_boolean(a, b, how: str):
    """a + b (add) oder a - b (sub). Mit manifold3d echt verschmolzen; ohne nur zusammengelegt (der Slicer vereint überlappende Teile)."""
    import trimesh  # noqa: PLC0415
    ma, mb = _d3_to_mf(a), _d3_to_mf(b)
    if ma is not None and mb is not None:
        r = ma + mb if how == "add" else ma - mb
        return _d3_from_mf(r)
    if how == "add":
        return trimesh.util.concatenate([a, b])
    raise ValueError("Abziehen geht nur bei geschlossenen Modellen. Erst „Reparieren“ (Reiter Optimieren).")


# --- 3D-Designer, Erweiterungen: Text, Seiten, Zapfen, beste Lage, Vorlagen ---
_D3_FONTS = ("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
             "/usr/share/fonts/truetype/freefont/FreeSansBold.ttf", "C:/Windows/Fonts/arialbd.ttf")


def _d3_font(px: int):
    from PIL import ImageFont  # noqa: PLC0415
    for f in _D3_FONTS:
        if Path(f).exists():
            try:
                return ImageFont.truetype(f, px)
            except Exception:  # noqa: BLE001
                pass
    try:
        return ImageFont.load_default(size=px)   # Pillow >= 10.1 bringt eine Schrift mit
    except Exception as exc:  # noqa: BLE001
        raise ValueError("Für Text fehlt eine Schrift (Pillow mit FreeType).") from exc


def _d3_text_mesh(text: str, height: float, depth: float):
    """Text als 3D-Körper: Schrift als Bild malen, Pixel zu Flächen vereinen (shapely), hochziehen.
    Liegt in der XY-Ebene, mittig um 0, unten bei z = 0, Buchstaben-Höhe (Großbuchstaben) = height mm."""
    import trimesh  # noqa: PLC0415
    from PIL import Image, ImageDraw  # noqa: PLC0415
    from shapely.geometry import box as _sbox  # noqa: PLC0415
    from shapely.ops import unary_union  # noqa: PLC0415
    text = " ".join(str(text or "").split())[:60]
    if not text:
        raise ValueError("Welcher Text?")
    px = 160
    font = _d3_font(px)
    l, t, r, b = font.getbbox(text)
    im = Image.new("L", (r - l + 20, b - t + 20), 0)
    ImageDraw.Draw(im).text((10 - l, 10 - t), text, font=font, fill=255)
    a = np.asarray(im) > 127
    rows = []
    for y in range(a.shape[0]):
        row = a[y]
        if not row.any():
            continue
        d = np.diff(np.concatenate([[0], row.astype(np.int8), [0]]))
        for x0, x1 in zip(np.where(d == 1)[0], np.where(d == -1)[0]):
            rows.append(_sbox(x0, -y - 1, x1, -y))
    if not rows:
        raise ValueError("Der Text ist leer.")
    poly = unary_union(rows).simplify(0.7)
    cap = font.getbbox("H")
    k = height / max(1, cap[3] - cap[1])   # mm pro Pixel
    geoms = list(poly.geoms) if hasattr(poly, "geoms") else [poly]
    parts = [trimesh.creation.extrude_polygon(g, depth) for g in geoms if g.area > 4]
    m = trimesh.util.concatenate(parts)
    m.apply_scale([k, k, 1])
    lo, hi = m.bounds
    m.apply_translation([-(lo[0] + hi[0]) / 2, -(lo[1] + hi[1]) / 2, -lo[2]])
    return m


# Seite des Modells nach oben drehen (Text vorne usw.): Drehung, bei der die Seite oben liegt und die Schrift lesbar bleibt
def _d3_side_rot(side: str):
    import trimesh  # noqa: PLC0415
    R = trimesh.transformations.rotation_matrix
    rx = R(-np.pi / 2, [1, 0, 0])
    return {"oben": np.eye(4), "vorne": rx, "hinten": rx @ R(np.pi, [0, 0, 1]),
            "links": rx @ R(np.pi / 2, [0, 0, 1]), "rechts": rx @ R(-np.pi / 2, [0, 0, 1]),
            "unten": R(np.pi, [1, 0, 0])}.get(side, np.eye(4))


def _d3_on_top(m, part, px: float, py: float, how: str, depth: float):
    """part (unten bei z = 0) auf die Oberseite des Modells an x/y setzen: erhaben (add) oder vertieft (sub)."""
    import trimesh  # noqa: PLC0415
    lo, hi = m.bounds
    cx, cy = (lo[0] + hi[0]) / 2 + px, (lo[1] + hi[1]) / 2 + py
    plo, phi = part.bounds
    w2, h2 = (phi[0] - plo[0]) / 2, (phi[1] - plo[1]) / 2
    v = m.vertices
    inside = (v[:, 0] > cx - w2) & (v[:, 0] < cx + w2) & (v[:, 1] > cy - h2) & (v[:, 1] < cy + h2)
    if inside.sum() < 3:   # zu wenig Punkte unter dem Text: Oberflächenhöhe per Strahl von oben messen
        try:
            pts = np.array([[cx + dx * w2, cy + dy * h2, hi[2] + 10] for dx in (-0.9, 0, 0.9) for dy in (-0.9, 0, 0.9)])
            loc, _, _ = m.ray.intersects_location(pts, np.tile([0, 0, -1.0], (len(pts), 1)))
            zs = loc[:, 2] if len(loc) else np.array([hi[2]])
        except Exception:  # noqa: BLE001
            zs = np.array([hi[2]])
    else:
        zs = v[inside, 2]
    ztop, zlow = float(zs.max()), float(np.percentile(zs, 5))
    p = part.copy()
    pz = p.extents[2]
    if how == "add":   # vom tiefsten Punkt unter dem Text bis depth über den höchsten: steht auf jeder Oberfläche
        p.apply_scale([1, 1, (ztop - zlow + depth + 0.3) / pz])
        p.apply_translation([cx, cy, zlow - 0.3])
    else:
        p.apply_scale([1, 1, (depth + 20) / pz])
        p.apply_translation([cx, cy, ztop - depth])
    return _d3_boolean(m, p, how)


def _d3_side_apply(m, side: str, fn):
    """fn(m_gedreht) auf der gewählten Seite ausführen und zurückdrehen."""
    T = _d3_side_rot(side)
    m.apply_transform(T)
    out = fn(m)
    out.apply_transform(np.linalg.inv(T))
    return out


def _d3_pin_spots(sec_polys, d: float, n: int = 2):
    """Stellen für Zapfen im Schnitt: möglichst weit vom Rand, untereinander weit auseinander."""
    from shapely.geometry import Point, Polygon  # noqa: PLC0415
    from shapely.ops import unary_union  # noqa: PLC0415
    polys = []
    for ring in sec_polys:
        if len(ring) >= 3:
            polys.append(Polygon(ring))
    if not polys:
        return []
    try:
        area = unary_union([p.buffer(0) for p in polys])
    except Exception:  # noqa: BLE001
        return []
    x0, y0, x1, y1 = area.bounds
    step = max(d / 2, min(x1 - x0, y1 - y0) / 30)
    cand = []
    for x in np.arange(x0, x1, step):
        for y in np.arange(y0, y1, step):
            pt = Point(x, y)
            if area.contains(pt):
                cl = area.boundary.distance(pt)
                if cl > d * 0.9:
                    cand.append((x, y, cl))
    if not cand:
        return []
    cand.sort(key=lambda c: -c[2])
    spots = [cand[0]]
    while len(spots) < n:
        best = max(cand, key=lambda c: min(np.hypot(c[0] - s[0], c[1] - s[1]) for s in spots))
        if min(np.hypot(best[0] - s[0], best[1] - s[1]) for s in spots) < d * 2.5:
            break
        spots.append(best)
    return [(float(x), float(y)) for x, y, _ in spots]


def _d3_overhang(nrm: np.ndarray, area: np.ndarray, z: np.ndarray) -> float:
    return float(area[(nrm[:, 2] < -0.7072) & (z > 0.6)].sum())


def _d3_best_pose(m):
    """Beste Lage für den Druck: wenig Überhang (= wenig Stützen), große Auflage, nicht zu hoch."""
    import trimesh  # noqa: PLC0415
    cands = [np.eye(4)]
    for ax, ang in (([1, 0, 0], 90), ([1, 0, 0], -90), ([0, 1, 0], 90), ([0, 1, 0], -90), ([1, 0, 0], 180)):
        cands.append(trimesh.transformations.rotation_matrix(np.radians(ang), ax))
    try:
        hull = m.convex_hull
        order = np.argsort(-hull.facets_area)[:8]
        for i in order:
            cands.append(trimesh.geometry.align_vectors(hull.facets_normal[i], [0, 0, -1]))
    except Exception:  # noqa: BLE001
        pass
    tot = float(m.area) or 1
    best, score_b = cands[0], None
    for T in cands:
        R = T[:3, :3]
        n = m.face_normals @ R.T
        c = m.triangles_center @ R.T
        c[:, 2] -= c[:, 2].min()
        ov = _d3_overhang(n, m.area_faces, c[:, 2]) / tot
        foot = float(m.area_faces[(n[:, 2] < -0.98) & (c[:, 2] < 0.6)].sum()) / tot
        v = m.vertices @ R.T
        h = float(v[:, 2].max() - v[:, 2].min()) / (float(max(m.extents)) or 1)
        score = ov * 3 - foot * 1.5 + h * 0.15
        if score_b is None or score < score_b - 1e-6:
            best, score_b = T, score
    return best


def _d3_shape(kind: str, size, pos, wall: float = 2.0):
    import trimesh  # noqa: PLC0415
    sx, sy, sz = size
    if kind == "zylinder":
        s = trimesh.creation.cylinder(radius=0.5, height=1.0, sections=72)
    elif kind == "kugel":
        s = trimesh.creation.icosphere(subdivisions=4, radius=0.5)
    elif kind == "kegel":
        s = trimesh.creation.cone(radius=0.5, height=1.0, sections=72)
        s.apply_translation([0, 0, -0.5])
    elif kind == "pyramide":
        s = trimesh.creation.cone(radius=0.7071, height=1.0, sections=4)
        s.apply_transform(trimesh.transformations.rotation_matrix(np.pi / 4, [0, 0, 1]))
        s.apply_translation([0, 0, -0.5])
    elif kind == "sechseck":
        s = trimesh.creation.cylinder(radius=0.5, height=1.0, sections=6)
    elif kind == "prisma":
        s = trimesh.creation.cylinder(radius=0.5, height=1.0, sections=3)
    elif kind in ("ring", "rohr"):   # Ring (Öse) liegt flach; Rohr = Zylinder mit Wand
        if kind == "ring":   # Röhren-Dicke = Höhe (höchstens ein Drittel der Breite)
            tt = max(0.03, min(sz, sx / 3) / sx)
            s = trimesh.creation.torus(major_radius=0.5 - tt / 2, minor_radius=tt / 2, major_sections=64, minor_sections=24)
            s.apply_scale([1, 1, 1 / tt])
        else:
            w = max(0.2, min(wall, min(sx, sy) / 2 - 0.2))
            outer = trimesh.creation.cylinder(radius=sx / 2, height=sz, sections=72)
            inner = trimesh.creation.cylinder(radius=sx / 2 - w, height=sz + 2, sections=72)
            s = _d3_boolean(outer, inner, "sub")
            s.apply_scale([1, sy / sx, 1])
            s.apply_translation([pos[0], pos[1], pos[2] + sz / 2])
            return s
    else:
        s = trimesh.creation.box(extents=[1.0, 1.0, 1.0])
    s.apply_scale([sx, sy, sz])
    s.apply_translation([pos[0], pos[1], pos[2] + sz / 2])
    return s


def _d3_apply(job: dict, d: dict) -> str:
    """Eine Bearbeitung ausführen. Gibt die Beschreibung für Rückgängig zurück."""
    import trimesh  # noqa: PLC0415
    op = str(d.get("op") or "")
    if op in ("undo", "redo"):
        lab = _d3_step(job, op == "undo")
        return ("Rückgängig: " if op == "undo" else "Wiederholt: ") + lab
    if op == "original":
        p = SCAN_DIR / job["id"]
        src = p / "orig.stl"
        if not src.exists():
            raise ValueError("Das Modell ist noch unverändert.")
        m = trimesh.load(str(src), file_type="stl", force="mesh")
        _d3_commit(job, _d3_cleanup(m), "Original wiederhergestellt")
        return "Original wiederhergestellt"
    m = _d3_load(job)
    lo, hi = m.bounds
    c = (lo + hi) / 2
    if op == "rotate":
        ax, deg = _d3_axis(d), _d3_num(d, "grad", -360, 360)
        m.apply_transform(trimesh.transformations.rotation_matrix(np.radians(deg), np.eye(3)[ax], c))
        lab = f"Gedreht {deg:g}° um {'XYZ'[ax]}"
    elif op == "mirror":
        ax = _d3_axis(d)
        s = np.eye(4)
        s[ax, ax] = -1
        m.apply_transform(s)
        lab = f"Gespiegelt an {'XYZ'[ax]}"
    elif op == "scale":
        if d.get("prozent") not in (None, ""):
            f = _d3_num(d, "prozent", 1, 10000) / 100
            fac = [f, f, f]
            lab = f"Größe {f * 100:g} %"
        else:
            ext = m.extents
            want = [d.get(k) for k in ("x", "y", "z")]
            fac = [1.0, 1.0, 1.0]
            for i, w in enumerate(want):
                if w not in (None, ""):
                    fac[i] = _d3_num({"v": w}, "v", 0.1, 3000) / float(ext[i] or 1)
            if d.get("gleich", True):   # gleichmäßig: die geänderte Achse bestimmt alle
                k = next((fac[i] for i in range(3) if want[i] not in (None, "") and abs(fac[i] - 1) > 1e-9), 1.0)
                fac = [k, k, k]
            lab = "Größe " + " × ".join(f"{float(e) * f:.1f}" for e, f in zip(ext, fac)) + " mm"
        m.apply_scale(fac) if len(set(fac)) == 1 else m.apply_transform(np.diag(fac + [1.0]))
    elif op == "fit":
        bed = D3_PRINTERS[_d3_settings()["drucker"]]["bed"]
        rand = _d3_num(d, "rand", 0, 50, 5)
        k = min((bed[0] - 2 * rand) / m.extents[0], (bed[1] - 2 * rand) / m.extents[1], (bed[2] - 1) / m.extents[2])
        if k >= 1 and not d.get("auch_groesser"):
            raise ValueError("Passt schon aufs Druckbett.")
        m.apply_scale(k)
        lab = f"Aufs Druckbett eingepasst ({k * 100:.0f} %)"
    elif op == "layflat":
        n = d.get("normal")
        if isinstance(n, list) and len(n) == 3:
            nv = np.asarray(n, dtype=float)
            nv /= np.linalg.norm(nv) or 1
            lab = "Auf gewählte Fläche gelegt"
        else:   # automatisch: größte Fläche der Hülle nach unten
            hull = m.convex_hull
            nv = hull.facets_normal[int(np.argmax(hull.facets_area))] if len(hull.facets) else hull.face_normals[int(np.argmax(hull.area_faces))]
            lab = "Flach hingelegt (größte Fläche unten)"
        m.apply_transform(trimesh.geometry.align_vectors(nv, [0, 0, -1]))
    elif op == "cut":
        ax = _d3_axis(d)
        at = _d3_num(d, "bei", 0.01, 5000)   # mm ab der Unterseite / linken Seite
        keep = str(d.get("behalten") or "beide")
        pos = lo[ax] + at
        if not lo[ax] < pos < hi[ax]:
            raise ValueError("Der Schnitt liegt außerhalb des Modells.")
        nrm = np.eye(3)[ax]
        mm = _d3_to_mf(m, close=True)
        pins = bool(d.get("zapfen")) and keep == "beide"
        if pins:   # Steckverbindung: Zapfen am unteren Teil, passende Löcher (+0,3 mm Spiel) im oberen
            if mm is None:
                raise ValueError("Zapfen gehen nur bei geschlossenen Modellen. Erst „Reparieren“ oder ohne Zapfen schneiden.")
            R = trimesh.transformations.rotation_matrix
            T = {0: R(-np.pi / 2, [0, 1, 0]), 1: R(np.pi / 2, [1, 0, 0]), 2: np.eye(4)}[ax]
            mr = m.copy()
            mr.apply_transform(T)
            mmr = _d3_to_mf(mr, close=True)
            a, b = mmr.split_by_plane([0, 0, 1], float(pos))
            dp = _d3_num(d, "zapfen_d", 2, 20, 5)
            L = max(4.0, dp * 1.2)
            spots = _d3_pin_spots(mmr.slice(float(pos)).to_polygons(), dp, int(_d3_num(d, "zapfen_n", 1, 4, 2)))
            if not spots:
                raise ValueError("Die Schnittfläche ist zu klein für Zapfen. Kleinere Zapfen nehmen oder ohne Zapfen schneiden.")
            mf = _d3_mf()
            for x, y in spots:
                b = b + mf.Manifold.cylinder(2 * L, dp / 2, dp / 2, 48).translate([x, y, float(pos) - L])
                a = a - mf.Manifold.cylinder(L + 0.6, dp / 2 + 0.15, dp / 2 + 0.15, 48).translate([x, y, float(pos) - 0.1])
            top, bot = _d3_from_mf(a), _d3_from_mf(b)
            Ti = np.linalg.inv(T)
            top.apply_transform(Ti)
            bot.apply_transform(Ti)
        elif mm is not None:
            a, b = mm.split_by_plane(nrm.tolist(), float(pos))
            top, bot = _d3_from_mf(a), _d3_from_mf(b)
        else:   # offenes Modell: mit Deckel, wenn möglich (braucht shapely), sonst offen
            try:
                top, bot = m.slice_plane(nrm * pos, nrm, cap=True), m.slice_plane(nrm * pos, -nrm, cap=True)
            except Exception:  # noqa: BLE001
                top, bot = m.slice_plane(nrm * pos, nrm), m.slice_plane(nrm * pos, -nrm)
        if keep == "oben":
            m = top
        elif keep == "unten":
            m = bot
        else:
            parts = [q for q in (bot, top) if q is not None and len(q.faces)]
            if ax == 2 and len(parts) == 2:   # oberes Teil umdrehen: Schnittfläche liegt dann flach auf der Platte
                parts[1].apply_transform(trimesh.transformations.rotation_matrix(np.pi, [1, 0, 0]))
            m = _d3_arrange(parts)
        lab = f"Geschnitten bei {at:g} mm ({'XYZ'[ax]}, {keep}{', mit Zapfen' if pins else ''})"
    elif op == "repair":
        before = (bool(m.is_watertight), int(m.body_count))
        _d3_cleanup(m)
        trimesh.repair.fix_winding(m)
        trimesh.repair.fix_inversion(m)
        trimesh.repair.fix_normals(m)
        trimesh.repair.fill_holes(m)
        parts = m.split(only_watertight=False)
        if len(parts) > 1:
            big = max(q.area for q in parts)
            m = trimesh.util.concatenate([q for q in parts if q.area >= 0.01 * big])
        if not m.is_watertight:
            try:
                m = _d3_fill_loops(m)
            except Exception:  # noqa: BLE001
                pass
        mm = _d3_to_mf(m)
        if mm is not None:   # sauber neu aufbauen (entfernt Selbstüberschneidungen)
            try:
                m = _d3_from_mf(mm)
            except Exception:  # noqa: BLE001
                pass
        lab = "Repariert" + ("" if m.is_watertight else " (noch Löcher: der Slicer schließt den Rest meist)")
        if before[0] and m.is_watertight and before[1] == m.body_count:
            lab = "Repariert (war schon in Ordnung)"
    elif op == "largest":
        parts = m.split(only_watertight=False)
        if len(parts) < 2:
            raise ValueError("Das Modell besteht nur aus einem Teil.")
        m = max(parts, key=lambda q: q.area)
        lab = f"Nur größtes Teil behalten ({len(parts) - 1} entfernt)"
    elif op == "separate":
        parts = [q for q in m.split(only_watertight=False) if len(q.faces) >= 4]
        if len(parts) < 2:
            raise ValueError("Das Modell besteht nur aus einem Teil.")
        if len(parts) > 40:
            raise ValueError(f"{len(parts)} Teile sind zu viele. Erst „Kleine Teile weg“.")
        m = _d3_arrange(sorted(parts, key=lambda q: -q.area))
        lab = f"{len(parts)} Teile nebeneinander gelegt"
    elif op == "simplify":
        pct = _d3_num(d, "prozent", 5, 95)   # so viel Prozent der Dreiecke bleiben
        target = max(200, int(len(m.faces) * pct / 100))
        if target >= len(m.faces):
            raise ValueError("Das Modell hat schon so wenige Dreiecke.")
        try:
            m = m.simplify_quadric_decimation(face_count=target)
        except Exception as exc:  # noqa: BLE001
            raise ValueError("Vereinfachen geht nicht (Paket fast-simplification fehlt? In AMP: Update).") from exc
        lab = f"Vereinfacht auf {len(m.faces):,} Dreiecke".replace(",", ".")
    elif op == "smooth":
        lvl = int(_d3_num(d, "stufe", 1, 5, 1))
        trimesh.smoothing.filter_taubin(m, lamb=0.5, nu=-0.53, iterations=6 * lvl)
        lab = f"Geglättet (Stufe {lvl})"
    elif op == "subdivide":
        if len(m.faces) * 4 > 2_000_000:
            raise ValueError("Das Modell ist schon sehr fein.")
        m = m.subdivide()
        lab = f"Feiner gemacht ({len(m.faces):,} Dreiecke)".replace(",", ".")
    elif op == "hollow":
        wall = _d3_num(d, "wand", 0.8, 20)
        if not m.is_watertight:
            raise ValueError("Aushöhlen geht nur bei geschlossenen Modellen. Erst „Reparieren“.")
        if min(m.extents) < wall * 3:
            raise ValueError("Das Modell ist zu dünn für diese Wandstärke.")
        inner = m.copy()
        inner.vertices = inner.vertices - inner.vertex_normals * wall
        inner.invert()
        m = trimesh.util.concatenate([m, inner])
        lab = f"Ausgehöhlt ({wall:g} mm Wand)"
    elif op == "base":
        h = _d3_num(d, "hoehe", 0.4, 50, 3)
        rand = _d3_num(d, "rand", 0, 50, 3)
        form = str(d.get("form") or "rund")
        m.apply_translation([0, 0, h - min(0.3, h / 2)])   # leicht überlappen, damit es verschmilzt
        lo, hi = m.bounds
        foot = m.vertices[m.vertices[:, 2] < lo[2] + max(1.0, (hi[2] - lo[2]) * 0.1)]
        if form == "eckig":
            fl, fh = foot[:, :2].min(0), foot[:, :2].max(0)
            b = trimesh.creation.box(extents=[fh[0] - fl[0] + 2 * rand, fh[1] - fl[1] + 2 * rand, h])
            b.apply_translation([(fl[0] + fh[0]) / 2, (fl[1] + fh[1]) / 2, h / 2])
        else:
            cxy = (foot[:, :2].min(0) + foot[:, :2].max(0)) / 2
            r = float(np.max(np.hypot(foot[:, 0] - cxy[0], foot[:, 1] - cxy[1]))) + rand
            b = trimesh.creation.cylinder(radius=r, height=h, sections=96)
            b.apply_translation([cxy[0], cxy[1], h / 2])
        m = _d3_boolean(m, b, "add")
        lab = f"Sockel ({form}, {h:g} mm)"
    elif op == "shape":
        kind = str(d.get("form") or "wuerfel")
        how = "sub" if d.get("art") == "sub" else "add"
        size = [_d3_num(d, k, 0.2, 2000) for k in ("sx", "sy", "sz")]
        pos = [_d3_num(d, k, -2000, 2000, 0) for k in ("px", "py", "pz")]
        m = _d3_boolean(m, _d3_shape(kind, size, pos, _d3_num(d, "wand", 0.2, 50, 2)), how)
        names = {"wuerfel": "Würfel", "zylinder": "Zylinder", "kugel": "Kugel", "kegel": "Kegel", "pyramide": "Pyramide",
                 "sechseck": "Sechseck", "prisma": "Prisma", "ring": "Ring", "rohr": "Rohr"}
        lab = f"{names.get(kind, 'Form')} {'abgezogen (Loch)' if how == 'sub' else 'hinzugefügt'}"
    elif op == "flatbottom":   # Unterseite gerade abschneiden (wackelt nicht, haftet besser)
        at = _d3_num(d, "bei", 0.05, 50, 0.5)
        mm = _d3_to_mf(m, close=True)
        if mm is not None:
            m = _d3_from_mf(mm.split_by_plane([0, 0, 1], float(lo[2] + at))[0])
        else:
            try:
                m = m.slice_plane([0, 0, lo[2] + at], [0, 0, 1], cap=True)
            except Exception:  # noqa: BLE001
                m = _d3_fill_loops(m.slice_plane([0, 0, lo[2] + at], [0, 0, 1]))
        lab = f"Boden {at:g} mm gerade geschnitten"
    elif op == "text":
        txt = str(d.get("text") or "").strip()
        h = _d3_num(d, "hoehe", 2, 300, 8)
        depth = _d3_num(d, "tiefe", 0.2, 30, 1)
        how = "sub" if d.get("art") == "sub" else "add"
        side = str(d.get("seite") or "oben")
        if side not in ("oben", "vorne", "hinten", "links", "rechts", "unten"):
            raise ValueError("Seite: oben, vorne, hinten, links, rechts oder unten")
        tm = _d3_text_mesh(txt, h, depth)
        px, py = _d3_num(d, "px", -2000, 2000, 0), _d3_num(d, "py", -2000, 2000, 0)
        m = _d3_side_apply(m, side, lambda q: _d3_on_top(q, tm, px, py, how, depth))
        lab = f"Text „{txt[:20]}“ {'graviert' if how == 'sub' else 'erhaben'} ({side})"
    elif op == "drill":   # Loch an angetippter Stelle (oder mittig von oben durch)
        dia = _d3_num(d, "durchmesser", 0.5, 200, 5)
        depth = _d3_num(d, "tiefe", 0, 2000, 0)   # 0 = ganz durch
        pt, nv = d.get("punkt"), d.get("normal")
        if isinstance(pt, list) and len(pt) == 3 and isinstance(nv, list) and len(nv) == 3:
            p0, n0 = np.asarray(pt, dtype=float), np.asarray(nv, dtype=float)
        elif str(d.get("seite") or "oben") in ("vorne", "hinten", "links", "rechts", "unten"):   # mittig in eine Seite
            n0 = (_d3_side_rot(str(d["seite"]))[:3, :3] @ np.array([0, 0, 1.0]))
            n0 = np.round(n0, 6)
            ax = int(np.argmax(np.abs(n0)))
            p0 = (lo + hi) / 2
            p0[ax] = hi[ax] if n0[ax] > 0 else lo[ax]
        else:
            p0, n0 = np.array([c[0] + _d3_num(d, "px", -2000, 2000, 0), c[1] + _d3_num(d, "py", -2000, 2000, 0), hi[2]]), np.array([0, 0, 1.0])
        n0 /= np.linalg.norm(n0) or 1
        L = depth or float(np.linalg.norm(m.extents)) * 2 + 2
        cyl = trimesh.creation.cylinder(radius=dia / 2, height=L + 1, sections=48)
        cyl.apply_translation([0, 0, -(L + 1) / 2 + 1])   # von 1 mm außen bis L nach innen
        cyl.apply_transform(trimesh.geometry.align_vectors([0, 0, 1], n0))
        cyl.apply_translation(p0)
        m = _d3_boolean(m, cyl, "sub")
        lab = f"Loch {dia:g} mm" + (f", {depth:g} mm tief" if depth else ", durch")
    elif op == "offset":   # dicker / dünner (Wände verstärken)
        mm_ = _d3_num(d, "mm", -10, 10)
        if abs(mm_) < 0.01:
            raise ValueError("0 mm ändert nichts.")
        m.vertices = m.vertices + m.vertex_normals * mm_
        lab = f"{abs(mm_):g} mm {'dicker' if mm_ > 0 else 'dünner'}"
    elif op == "orient":
        m.apply_transform(_d3_best_pose(m))
        lab = "Beste Lage für den Druck"
    elif op == "combine":
        other = _scan_load(str(d.get("andere") or ""))
        if not other or not (SCAN_DIR / other["id"] / "model.stl").exists():
            raise ValueError("Das andere Modell gibt es nicht (oder es ist nicht fertig).")
        o = _d3_load(other)
        olo, ohi = o.bounds
        if d.get("px") in (None, "") and d.get("py") in (None, ""):   # rechts daneben
            o.apply_translation([hi[0] + 5 - olo[0], c[1] - (olo[1] + ohi[1]) / 2, lo[2] - olo[2]])
        else:
            o.apply_translation([c[0] + _d3_num(d, "px", -2000, 2000, 0) - (olo[0] + ohi[0]) / 2,
                                 c[1] + _d3_num(d, "py", -2000, 2000, 0) - (olo[1] + ohi[1]) / 2,
                                 lo[2] + _d3_num(d, "pz", -2000, 2000, 0) - olo[2]])
        m = _d3_boolean(m, o, "add")
        lab = f"„{other.get('name') or 'Modell'}“ dazu"
    elif op == "mirrorcopy":
        ax = _d3_axis(d)
        cp = m.copy()
        s = np.eye(4)
        s[ax, ax] = -1
        cp.apply_transform(s)
        sh = [0.0, 0.0, 0.0]
        sh[ax] = (hi[ax] - lo[ax]) + 5
        cp.apply_translation(sh)
        cp.apply_translation([0, 0, lo[2] - cp.bounds[0][2]])
        m = trimesh.util.concatenate([m, cp])
        lab = f"Gespiegelte Kopie daneben ({'XYZ'[ax]})"
    else:
        raise ValueError("Unbekannte Bearbeitung")
    _d3_commit(job, _d3_cleanup(m) if op not in ("hollow",) else m, lab)
    return lab


def _d3_check(job: dict) -> dict:
    """Druck-Prüfung: Maße, Volumen, geschlossen?, offene Kanten, Teile, Überhänge, passt aufs Bett."""
    import trimesh  # noqa: PLC0415
    m = _d3_load(job)
    s = _d3_settings()
    bed = D3_PRINTERS[s["drucker"]]["bed"]
    ext = [float(v) for v in m.extents]
    open_edges = int(len(trimesh.grouping.group_rows(m.edges_sorted, require_count=1)))
    try:
        bodies = int(m.body_count)
    except Exception:  # noqa: BLE001
        bodies = 1
    fn, fa = m.face_normals, m.area_faces
    zc = m.triangles_center[:, 2]
    over = (fn[:, 2] < -0.7072) & (zc > 0.6)   # steiler als 45° nach unten, nicht auf der Platte
    vol = abs(float(m.volume)) / 1000 if m.is_watertight else None
    mat = D3_MATERIALS[s["material"]]
    return {
        "dims": [round(v, 1) for v in ext], "triangles": int(len(m.faces)), "watertight": bool(m.is_watertight),
        "open_edges": open_edges, "bodies": bodies, "area_cm2": round(float(m.area) / 100, 1),
        "volume_cm3": round(vol, 1) if vol is not None else None,
        "weight_full_g": round(vol * mat["rho"], 1) if vol is not None else None,
        "overhang_pct": round(float(fa[over].sum() / (fa.sum() or 1) * 100), 1),
        "bed": bed, "printer": D3_PRINTERS[s["drucker"]]["name"],
        "fits": ext[0] <= bed[0] and ext[1] <= bed[1] and ext[2] <= bed[2],
        "fits_rotated": ext[1] <= bed[0] and ext[0] <= bed[1] and ext[2] <= bed[2],
        "undo": ((job.get("hist") or [{}])[-1]).get("label"), "redo": ((job.get("redo") or [{}])[-1]).get("label"),
        "edited": bool(job.get("edited")), "has_orig": (SCAN_DIR / job["id"] / "orig.stl").exists(),
        "manifold": _d3_mf() is not None,
    }


_D3_START = ("M140 S[first_layer_bed_temperature]\nM104 S[first_layer_temperature]\nG28 ; Home\n"
             "M190 S[first_layer_bed_temperature]\nM109 S[first_layer_temperature]\nG92 E0\nG1 Z2.0 F3000\n"
             "G1 X0.1 Y20 Z0.3 F5000.0\nG1 X0.1 Y200.0 Z0.3 F1500.0 E15 ; Reinigungslinie\n"
             "G1 X0.4 Y200.0 Z0.3 F5000.0\nG1 X0.4 Y20 Z0.3 F1500.0 E30\nG92 E0\nG1 Z2.0 F3000")
_D3_END = ("G91\nG1 E-2 F2700\nG1 E-2 Z0.2 F2400\nG1 X5 Y5 F3000\nG1 Z10\nG90\nG1 X0 Y{bedy} F3000 ; Bett nach vorne\n"
           "M106 S0\nM104 S0\nM140 S0\nM84 X Y E")


def _d3_ini(s: dict) -> str:
    pr, mat = D3_PRINTERS[s["drucker"]], D3_MATERIALS[s["material"]]
    lh, flh = D3_QUALITY[s["qualitaet"]]
    bx, by, bz = pr["bed"]
    sp = pr["speed"] * (0.5 if s["material"] == "TPU" else 1)
    cfg = {
        "bed_shape": f"0x0,{bx}x0,{bx}x{by},0x{by}", "max_print_height": bz, "nozzle_diameter": 0.4, "filament_diameter": 1.75,
        "gcode_flavor": pr["flavor"], "use_relative_e_distances": 0, "silent_mode": 0,
        "layer_height": lh, "first_layer_height": flh, "perimeters": 3 if s["qualitaet"] == "fein" else 2,
        "top_solid_layers": max(4, round(0.8 / lh)), "bottom_solid_layers": max(3, round(0.6 / lh)),
        "fill_density": f"{s['fuellung']}%", "fill_pattern": "grid" if s["fuellung"] < 30 else "gyroid",
        "temperature": mat["t"], "first_layer_temperature": mat["t1"], "bed_temperature": mat["bed"],
        "first_layer_bed_temperature": mat["bed"], "filament_density": mat["rho"], "filament_cost": mat["eur"],
        "fan_always_on": 1 if mat["fan"] else 0, "min_fan_speed": mat["fan"], "max_fan_speed": max(mat["fan"], 30) if mat["fan"] else 0,
        "bridge_fan_speed": 100 if mat["fan"] else 0, "disable_fan_first_layers": 1, "cooling": 1 if mat["fan"] else 0,
        "retract_length": 0.8 if pr["direct"] else 5, "retract_speed": 40 if pr["direct"] else 45, "retract_lift": 0.2,
        "retract_before_travel": 1.5, "wipe": 0,
        "perimeter_speed": sp, "external_perimeter_speed": sp * 0.6, "infill_speed": sp * 1.3, "solid_infill_speed": sp,
        "top_solid_infill_speed": sp * 0.7, "support_material_speed": sp, "bridge_speed": sp * 0.6, "gap_fill_speed": sp * 0.6,
        "travel_speed": 150 if pr["speed"] < 100 else 250, "first_layer_speed": 20,
        "skirts": 1, "skirt_distance": 4, "skirt_height": 1, "brim_width": 5 if s["haftrand"] else 0,
        "support_material": 1 if s["stuetzen"] != "aus" else 0, "support_material_auto": 1,
        "support_material_buildplate_only": 1 if s["stuetzen"] == "bett" else 0, "support_material_threshold": 45,
        "support_material_contact_distance": 0.2, "support_material_spacing": 2.5,
        "start_gcode": _D3_START.replace("\n", "\\n"), "end_gcode": _D3_END.replace("{bedy}", str(by)).replace("\n", "\\n"),
        "complete_objects": 0, "duplicate_distance": 8,
    }
    return "".join(f"{k} = {v}\n" for k, v in cfg.items())


def _d3_parse_gcode(path: Path) -> dict:
    out: dict = {}
    try:
        with open(path, "rb") as f:
            f.seek(max(0, path.stat().st_size - 60000))
            tail = f.read().decode("utf-8", "replace")
    except OSError:
        return out
    for line in tail.splitlines():
        if not line.startswith(";") or "=" not in line:
            continue
        k, _, v = line[1:].partition("=")
        k, v = k.strip(), v.strip()
        if k == "estimated printing time (normal mode)":
            out["time"] = v
        elif k == "filament used [mm]":
            out["filament_m"] = round(float(v.split(",")[0]) / 1000, 2)
        elif k in ("total filament used [g]", "filament used [g]") and float(v.split(",")[0] or 0) > 0:
            out["gramm"] = round(float(v.split(",")[0]), 1)
        elif k in ("total filament cost", "filament cost") and float(v.split(",")[0] or 0) > 0:
            out["kosten_eur"] = round(float(v.split(",")[0]), 2)
        elif k == "layer_height":
            out["schicht"] = v
    return out


async def _d3_slice(job: dict, s: dict) -> dict:
    exe = _d3_slicer()
    if not exe:
        raise ValueError("Der Slicer (PrusaSlicer) ist auf dem Server noch nicht installiert. In AMP: Stop, Update, Start.")
    p = SCAN_DIR / job["id"]
    ini = p / "slice.ini"
    ini.write_text(_d3_ini(s), encoding="utf-8")
    bx, by, _ = D3_PRINTERS[s["drucker"]]["bed"]
    out = p / "model.gcode.part"
    cmd = [exe, "--export-gcode", "--load", str(ini), "--output", str(out)]
    if s["kopien"] > 1:
        cmd += ["--duplicate", str(s["kopien"])]
    else:
        cmd += ["--center", f"{bx / 2:g},{by / 2:g}"]
    cmd.append(str(p / "model.stl"))
    pr = await asyncio.create_subprocess_exec(*cmd, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT,
                                              cwd=str(p), env={**os.environ, "HOME": str(p)})
    try:
        txt, _ = await asyncio.wait_for(pr.communicate(), 900)
    except asyncio.TimeoutError:
        pr.kill()
        raise ValueError("Der Slicer brauchte zu lange (über 15 Minuten).") from None
    txt = (txt or b"").decode("utf-8", "replace")
    if pr.returncode != 0 or not out.exists() or out.stat().st_size < 100:
        why = next((ln.strip() for ln in reversed(txt.splitlines()) if ln.strip() and "=>" not in ln), "")
        if "outside" in txt.lower() or "print volume" in txt.lower() or "außerhalb" in txt.lower():
            why = "Das Modell passt nicht aufs Druckbett. Erst „Aufs Bett einpassen“."
        raise ValueError(f"Slicen fehlgeschlagen: {why[:240] or 'Fehler ' + str(pr.returncode)}")
    out.replace(p / "model.gcode")
    info = _d3_parse_gcode(p / "model.gcode")
    if "gramm" not in info and info.get("filament_m"):   # Gewicht aus Länge (1,75 mm Draht)
        info["gramm"] = round(info["filament_m"] * 1000 * np.pi * (1.75 / 2) ** 2 / 1000 * D3_MATERIALS[s["material"]]["rho"], 1)
    if "kosten_eur" not in info and info.get("gramm"):
        info["kosten_eur"] = round(info["gramm"] / 1000 * D3_MATERIALS[s["material"]]["eur"], 2)
    info.update(drucker=D3_PRINTERS[s["drucker"]]["name"], material=s["material"], qualitaet=s["qualitaet"],
                fuellung=s["fuellung"], stuetzen=s["stuetzen"], kopien=s["kopien"], ts=time.time(),
                kb=round((p / "model.gcode").stat().st_size / 1024))
    return info


def _d3_job(sid: str) -> dict:
    job = _scan_load(sid)
    if not job or job.get("status") != "fertig" or not (SCAN_DIR / sid / "model.stl").exists():
        raise ValueError("Modell nicht fertig oder nicht gefunden.")
    return job


def _d3_public(job: dict) -> dict:
    out = _scan_public(job)
    out.update(edited=bool(job.get("edited")), slice=job.get("slice"),
               undo=((job.get("hist") or [{}])[-1]).get("label"), redo=((job.get("redo") or [{}])[-1]).get("label"))
    return out


@app.get("/j/scan3d/drucker")
async def d3_printer_get():
    return JSONResponse({"settings": _d3_settings(), "slicer": bool(_d3_slicer()),
                         "printers": {k: {"name": v["name"], "bed": v["bed"]} for k, v in D3_PRINTERS.items()},
                         "materials": list(D3_MATERIALS), "manifold": _d3_mf() is not None},
                        headers={"Cache-Control": "no-store"})


@app.put("/j/scan3d/drucker")
async def d3_printer_put(request: Request):
    try:
        d = await request.json()
    except Exception:  # noqa: BLE001
        d = {}
    cur = _d3_settings()
    cur.update({k: v for k, v in (d if isinstance(d, dict) else {}).items() if k in D3_DEFAULT})
    _kv_set("drucker3d", cur)
    return JSONResponse({"settings": _d3_settings()})


@app.get("/j/scan3d/{sid}/check")
async def d3_check(sid: str):
    try:
        job = _d3_job(sid)
        return JSONResponse(await asyncio.to_thread(_d3_check, job), headers={"Cache-Control": "no-store"})
    except Exception as exc:  # noqa: BLE001
        return JSONResponse({"detail": str(exc)[:300]}, status_code=400)


@app.post("/j/scan3d/{sid}/edit")
async def d3_edit(sid: str, request: Request):
    """Modell bearbeiten: op = rotate, mirror, scale, fit, layflat, cut, flatbottom, repair, largest, separate,
    simplify, smooth, subdivide, hollow, base, shape, undo, redo, original."""
    try:
        d = await request.json()
    except Exception:  # noqa: BLE001
        d = {}
    lock = _d3_locks.setdefault(sid, asyncio.Lock())
    async with lock:
        try:
            job = _d3_job(sid)
            lab = await asyncio.to_thread(_d3_apply, job, d if isinstance(d, dict) else {})
        except ValueError as exc:
            return JSONResponse({"detail": str(exc)[:300]}, status_code=400)
        except Exception as exc:  # noqa: BLE001
            return JSONResponse({"detail": f"Ging nicht: {str(exc)[:240]}"}, status_code=500)
        _scan_save(job)
    emit("scan3d", _scan_public(job))
    return JSONResponse({**_d3_public(job), "done": lab})


@app.post("/j/scan3d/{sid}/slice")
async def d3_slice(sid: str, request: Request):
    """G-Code für den Drucker erstellen (Einstellungen werden gemerkt). Danach /file/gcode laden und auf die SD-Karte."""
    try:
        d = await request.json()
    except Exception:  # noqa: BLE001
        d = {}
    if isinstance(d, dict) and d:
        cur = _d3_settings()
        cur.update({k: v for k, v in d.items() if k in D3_DEFAULT})
        _kv_set("drucker3d", cur)
    s = _d3_settings()
    lock = _d3_locks.setdefault(sid, asyncio.Lock())
    async with lock:
        try:
            job = _d3_job(sid)
            info = await _d3_slice(job, s)
        except ValueError as exc:
            return JSONResponse({"detail": str(exc)[:400]}, status_code=400)
        except Exception as exc:  # noqa: BLE001
            return JSONResponse({"detail": f"Slicen ging nicht: {str(exc)[:240]}"}, status_code=500)
        job["slice"] = info
        _scan_save(job)
    return JSONResponse(_d3_public(job))


@app.get("/j/scan3d/{sid}/obj")
async def d3_obj(sid: str):
    try:
        job = _d3_job(sid)
        m = await asyncio.to_thread(_d3_load, job)
    except Exception as exc:  # noqa: BLE001
        return JSONResponse({"detail": str(exc)[:200]}, status_code=404)
    safe = _re.sub(r"[^\w\-. ]", "_", job.get("name") or "modell").strip() or "modell"
    return Response(m.export(file_type="obj"), media_type="model/obj",
                    headers={"Content-Disposition": f'attachment; filename="{safe}.obj"'})


def _d3_new_job(m, name: str, engine: str = "datei", msg: str = "Geöffnet") -> dict:
    """Neues Modell (eigene Datei, Vorlage oder Teil) anlegen."""
    sid = _secrets.token_hex(6)
    p = SCAN_DIR / sid
    p.mkdir(parents=True, exist_ok=True)
    job = {"id": sid, "name": name[:60] or "Modell", "engine": engine, "auto": False, "note": "", "status": "fertig", "progress": 100,
           "created": time.time(), "done": time.time(), "images": 0, "files": []}
    try:
        _d3_write(job, m)
        _shutil.copy2(p / "model.stl", p / "orig.stl")
    except Exception:
        _shutil.rmtree(p, ignore_errors=True)
        raise
    job["edited"] = False
    d = job["dims_mm"]
    job["msg"] = f"{msg}: {d[0]:g} × {d[1]:g} × {d[2]:g} mm"
    _scan_save(job)
    return job


D3_TEMPLATES = {   # Vorlage -> (Name, Standardmaße x, y, z)
    "wuerfel": ("Würfel", 20, 20, 20), "zylinder": ("Zylinder", 20, 20, 20), "kugel": ("Kugel", 20, 20, 20),
    "kegel": ("Kegel", 20, 20, 20), "pyramide": ("Pyramide", 20, 20, 20), "sechseck": ("Sechseck", 20, 20, 10),
    "ring": ("Ring", 30, 30, 5), "rohr": ("Rohr", 20, 20, 30), "prisma": ("Prisma", 20, 20, 20),
    "schild": ("Schild", 80, 30, 3), "anhaenger": ("Schlüsselanhänger", 50, 20, 3), "box": ("Kiste", 60, 40, 30),
    "untersetzer": ("Untersetzer", 90, 90, 4),
}


def _d3_template(kind: str, d: dict):
    import trimesh  # noqa: PLC0415
    if kind not in D3_TEMPLATES:
        raise ValueError("Vorlagen: " + ", ".join(v[0] for v in D3_TEMPLATES.values()))
    name, dx, dy, dz = D3_TEMPLATES[kind]
    sx, sy, sz = (_d3_num(d, k, 0.5, 1000, v) for k, v in (("sx", dx), ("sy", dy), ("sz", dz)))
    if kind in ("wuerfel", "zylinder", "kugel", "kegel", "pyramide", "sechseck", "ring", "rohr", "prisma"):
        return name, _d3_shape(kind, [sx, sy, sz], [0, 0, 0], _d3_num(d, "wand", 0.4, 50, 2))
    text = str(d.get("text") or "").strip()
    if kind == "box":
        w = _d3_num(d, "wand", 0.8, 20, 2)
        outer = trimesh.creation.box(extents=[sx, sy, sz])
        inner = trimesh.creation.box(extents=[sx - 2 * w, sy - 2 * w, sz])
        inner.apply_translation([0, 0, w])
        m = _d3_boolean(outer, inner, "sub")
    elif kind == "untersetzer":
        m = trimesh.creation.cylinder(radius=sx / 2, height=sz, sections=128)
    else:   # Schild / Anhänger: Platte mit runden Ecken
        r = min(sx, sy) * 0.2
        try:
            from shapely.geometry import box as _sbox  # noqa: PLC0415
            m = trimesh.creation.extrude_polygon(_sbox(-sx / 2 + r, -sy / 2 + r, sx / 2 - r, sy / 2 - r).buffer(r, 16), sz)
        except Exception:  # noqa: BLE001
            m = trimesh.creation.box(extents=[sx, sy, sz])
        if kind == "anhaenger":
            hole = trimesh.creation.cylinder(radius=min(2.5, sy / 5), height=sz * 3, sections=48)
            hole.apply_translation([-sx / 2 + sy / 2.5, 0, 0])
            m = _d3_boolean(m, hole, "sub")
    _d3_place(m)

    def fit(tm, room_x, room_y):   # Text darf höchstens 85 % der Fläche füllen
        k = min(1.0, room_x * 0.85 / max(1e-6, tm.extents[0]), room_y * 0.8 / max(1e-6, tm.extents[1]))
        tm.apply_scale([k, k, 1])
        return tm
    if text:
        if kind == "anhaenger":   # Text rechts neben dem Loch
            room = sx - sy * 0.9
            tm = fit(_d3_text_mesh(text, min(sy * 0.45, room / max(1, len(text)) * 1.35), 1), room, sy)
            m = _d3_on_top(m, tm, sy * 0.45 - 0.5, 0, "add", 1.0)
        else:
            tm = fit(_d3_text_mesh(text, min(sy * 0.45, sx * 0.9 / max(1, len(text)) * 1.35), 1 if kind != "box" else 0.8),
                     sx, sy if kind != "box" else sz)
            m = _d3_on_top(m, tm, 0, 0, "add", 1.0) if kind != "box" else _d3_side_apply(m, "vorne", lambda q: _d3_on_top(q, tm, 0, 0, "sub", 0.8))
        name = f"{name} {text}"
    return name, m


def _d3_split_bed(job: dict) -> list[dict]:
    """Zu großes Modell in Teile schneiden, die aufs Druckbett passen. Jedes Teil wird ein eigenes Modell."""
    m = _d3_load(job)
    bed = D3_PRINTERS[_d3_settings()["drucker"]]["bed"]
    lim = [bed[0] - 10, bed[1] - 10, bed[2] - 2]
    ext = m.extents
    n = [max(1, int(np.ceil(ext[i] / lim[i]))) for i in range(3)]
    if n == [1, 1, 1]:
        raise ValueError("Das Modell passt schon aufs Druckbett.")
    if n[0] * n[1] * n[2] > 27:
        raise ValueError(f"Das wären {n[0] * n[1] * n[2]} Teile. Lieber erst kleiner machen.")
    mm = _d3_to_mf(m, close=True)
    if mm is None:
        raise ValueError("Zerlegen geht nur bei geschlossenen Modellen. Erst „Reparieren“.")
    lo = m.bounds[0]
    pieces = [mm]
    for ax in range(3):
        for k in range(1, n[ax]):
            pos = float(lo[ax] + ext[ax] * k / n[ax])
            nv = [0.0, 0.0, 0.0]
            nv[ax] = 1.0
            nxt = []
            for q in pieces:
                a, b = q.split_by_plane(nv, pos)
                nxt += [x for x in (a, b) if not x.is_empty()]
            pieces = nxt
    out = []
    for i, q in enumerate(pieces, 1):
        part = _d3_cleanup(_d3_from_mf(q))
        if len(part.faces) < 4:
            continue
        out.append(_d3_new_job(part, f"{job.get('name') or 'Modell'} – Teil {i}", "datei", f"Teil {i} von {len(pieces)}"))
    return out


# ---- welches Modell ist im Designer offen (für Sprachbefehle) ----
_d3_active: dict = {"id": None, "open": False, "ts": 0.0}


@app.post("/j/scan3d/aktiv")
async def d3_active_set(request: Request):
    try:
        d = await request.json()
    except Exception:  # noqa: BLE001
        d = {}
    sid = str(d.get("id") or "")
    if sid and _scan_load(sid):
        _d3_active.update(id=sid, open=bool(d.get("open", True)), ts=time.time())
    else:
        _d3_active.update(open=False, ts=time.time())
    return JSONResponse({"ok": True})


@app.post("/j/scan3d/neu")
async def d3_new(request: Request):
    """Neues Modell aus einer Vorlage (Würfel, Zylinder, Schild mit Text, Schlüsselanhänger, Kiste, ...)."""
    try:
        d = await request.json()
    except Exception:  # noqa: BLE001
        d = {}
    try:
        name, m = await asyncio.to_thread(_d3_template, str(d.get("vorlage") or "wuerfel"), d)
        job = await asyncio.to_thread(_d3_new_job, m, str(d.get("name") or name), "neu", "Neu")
    except ValueError as exc:
        return JSONResponse({"detail": str(exc)[:300]}, status_code=400)
    except Exception as exc:  # noqa: BLE001
        return JSONResponse({"detail": f"Ging nicht: {str(exc)[:240]}"}, status_code=500)
    emit("scan3d", _scan_public(job))
    return JSONResponse(_d3_public(job))


@app.post("/j/scan3d/{sid}/zerlegen")
async def d3_split(sid: str):
    try:
        job = _d3_job(sid)
        parts = await asyncio.to_thread(_d3_split_bed, job)
    except ValueError as exc:
        return JSONResponse({"detail": str(exc)[:300]}, status_code=400)
    except Exception as exc:  # noqa: BLE001
        return JSONResponse({"detail": f"Ging nicht: {str(exc)[:240]}"}, status_code=500)
    for j in parts:
        emit("scan3d", _scan_public(j))
    return JSONResponse({"parts": [_d3_public(j) for j in parts]})


@app.get("/j/scan3d/vorlagen")
async def d3_templates():
    return JSONResponse({k: {"name": v[0], "masse": list(v[1:])} for k, v in D3_TEMPLATES.items()})


_D3_IMPORT = ("stl", "obj", "3mf", "ply", "off", "glb", "gltf")


def _d3_import(raw: bytes, ext: str, name: str) -> dict:
    import trimesh  # noqa: PLC0415
    m = trimesh.load(io.BytesIO(raw), file_type=ext, force="mesh")
    if not isinstance(m, trimesh.Trimesh) or len(m.faces) == 0:
        raise ValueError("In der Datei ist kein 3D-Modell mit Flächen.")
    if ext in ("glb", "gltf"):   # glTF: Y oben, Meter
        m.apply_transform(trimesh.transformations.rotation_matrix(np.pi / 2, [1, 0, 0]))
        if max(m.extents) < 10:
            m.apply_scale(1000)
    elif max(m.extents) < 3:   # sehr wahrscheinlich in cm/Zoll/Meter gespeichert: auf 50 mm bringen
        m.apply_scale(50 / max(m.extents))
    _d3_cleanup(m)
    return _d3_new_job(m, name, "datei", "Geöffnet")


@app.post("/j/scan3d/import")
async def d3_import(request: Request):
    """Eigenes Modell öffnen (STL, OBJ, 3MF, PLY, OFF, GLB) und im Designer bearbeiten."""
    try:
        form = await request.form()
        f = form.get("datei")
        raw = await f.read()
        fname = str(getattr(f, "filename", "") or "modell.stl")
    except Exception:  # noqa: BLE001
        return JSONResponse({"detail": "Datei fehlt"}, status_code=400)
    if len(raw) > 200 * 1024 * 1024:
        return JSONResponse({"detail": "Datei größer als 200 MB"}, status_code=400)
    ext = fname.rsplit(".", 1)[-1].lower() if "." in fname else ""
    if ext not in _D3_IMPORT:
        return JSONResponse({"detail": "Unterstützt: STL, OBJ, 3MF, PLY, OFF, GLB"}, status_code=400)
    name = _re.sub(r"[\x00-\x1f]", "", str(form.get("name") or fname.rsplit(".", 1)[0]).strip())[:60] or "Modell"
    try:
        job = await asyncio.to_thread(_d3_import, raw, ext, name)
    except Exception as exc:  # noqa: BLE001
        return JSONResponse({"detail": f"Datei nicht lesbar: {str(exc)[:200]}"}, status_code=400)
    emit("scan3d", _scan_public(job))
    return JSONResponse(_d3_public(job))


_SCAN_LIKELY = _re.compile(r"\b(3\s?d[- ]?(scan|modell|model)\w*|scann?\w*\b.*\b(objekt|gegenstand|ding|teil)\w*|"
                           r"(objekt|gegenstand|ding)\w*\b.*\bscann?\w*)", _re.I)
_scan_prev_phase2 = phase2_intent


async def phase2_intent(text: str, dev: str):  # noqa: F811 - "Scanne ein Objekt" oeffnet den 3D-Scan
    if _SCAN_LIKELY.search(text or ""):
        say = (f"Ich öffne den 3D-Scan, {USER_TITLE}. Mach ein Foto von vorne, leicht von oben, dann baue ich dir das Modell."
               if _scan_local_ok() else
               f"Ich öffne den 3D-Scan, {USER_TITLE}. Mach bis zu vier Fotos rundum, dann baue ich dir das Modell."
               if _secrets_load().get("meshy_key") else
               f"Ich öffne den 3D-Scan, {USER_TITLE}. Der lokale Scan ist noch nicht installiert: in AMP Stop, Update, Start.")
        return {"handled": True, "say": say, "display": say, "scan3d": True}
    return await _scan_prev_phase2(text, dev)


# ---------------- 3D-Designer per Sprache ----------------
# Wenn der Designer offen ist (oder der Satz "Modell", "3D", "Designer" enthält), versteht Jarvis Befehle wie
# "Dreh es um 90 Grad", "Mach es 5 Zentimeter hoch", "Schneide es in der Mitte mit Zapfen", "Schreib Sven drauf",
# "Bohr ein 5 mm Loch", "Neuer Schlüsselanhänger mit Text Sven", "Erstelle den G-Code mit PETG und Stützen".
_D3_NUMW = {"null": 0, "ein": 1, "eins": 1, "eine": 1, "einen": 1, "einem": 1, "zwei": 2, "drei": 3, "vier": 4, "fünf": 5,
            "sechs": 6, "sieben": 7, "acht": 8, "neun": 9, "zehn": 10, "elf": 11, "zwölf": 12, "fünfzehn": 15, "zwanzig": 20,
            "dreißig": 30, "vierzig": 40, "fünfundvierzig": 45, "fünfzig": 50, "sechzig": 60, "siebzig": 70, "achtzig": 80,
            "neunzig": 90, "hundert": 100, "einhundert": 100, "hundertzwanzig": 120, "hundertfünfzig": 150,
            "hundertachtzig": 180, "zweihundert": 200, "dreihundert": 300}
_D3_SHAPEW = {"würfel": "wuerfel", "quader": "wuerfel", "zylinder": "zylinder", "kugel": "kugel", "kegel": "kegel",
              "pyramide": "pyramide", "sechseck": "sechseck", "ring": "ring", "öse": "ring", "rohr": "rohr", "prisma": "prisma"}
_D3_TPLW = dict(_D3_SHAPEW, **{"schild": "schild", "namensschild": "schild", "schlüsselanhänger": "anhaenger",
                               "anhänger": "anhaenger", "kiste": "box", "box": "box", "kästchen": "box", "untersetzer": "untersetzer"})
_D3_WORDS = _re.compile(r"\b(modell\w*|3\s?d|designer|druck\w*|g[- ]?code|gcode|slice\w*|slicen)\b", _re.I)
_D3_CMD = _re.compile(r"\b(dreh|spiegel|leg|skalier|größer|kleiner|groß|hoch|breit|schneid|halbier|reparier|flick|vereinfach|"
                      r"glätt|glatt|feiner|unterteil|aushöhl|hohl|dicker|dünner|verstärk|sockel|standfuß|schreib|graviere|"
                      r"präg|text|bohr|loch|füg|zerleg|teile|kopie|überhäng|prüf|druckbar|passt|rückgängig|wiederhol|"
                      r"original|neu|erstell|bau|lage|einpass|bett|zoll|würfel|zylinder|kugel|ring|öse|boden|krümel|kopf|stell|höhl|"
                      r"druck|mach|kiste|box|schild|anhänger|untersetzer|kegel|pyramide|rohr|zapfen|spiegel|mal\b)", _re.I)


def _d3_nums(t: str) -> str:
    t = _re.sub(r"(\d),(\d)", r"\1.\2", t)
    t = _re.sub(r"\b(ein|zwei|drei|vier|fünf|sechs|zehn)mal\b", lambda m: f"{_D3_NUMW[m.group(1)]} mal", t)
    return _re.sub(r"\b(" + "|".join(sorted(_D3_NUMW, key=len, reverse=True)) + r")\b", lambda m: str(_D3_NUMW[m.group(1)]), t)


def _d3_mm(t: str, after: str = "") -> float | None:
    """Erste Längenangabe (mm oder cm) im Text, optional nur nach einem Wort."""
    m = _re.search((f"(?:{after}).*?" if after else "") + r"(\d+(?:\.\d+)?)\s*(mm|millimeter|cm|zentimeter|m\b|meter)", t)
    if not m:
        return None
    num, unit = m.groups()[-2:]
    v = float(num)
    return v * 10 if unit in ("cm", "zentimeter") else v * 1000 if unit in ("m", "meter") else v


def _d3_voice_target() -> dict | None:
    sid = _d3_active.get("id")
    if sid:
        j = _scan_load(sid)
        if j and j.get("status") == "fertig":
            return j
    best = None
    if SCAN_DIR.is_dir():
        for f in SCAN_DIR.glob("*/scan.json"):
            j = _scan_load(f.parent.name)
            if j and j.get("status") == "fertig" and (best is None or (j.get("created") or 0) > (best.get("created") or 0)):
                best = j
    return best


# Ohne offenen Designer: eindeutige 3D-Befehle immer, kurze ("Dreh es …") nach einem 3D-Befehl in den letzten 20 Minuten
_D3_STRONG = _re.compile(r"\bbohr\w*|\bgraviere?\w*|\beingravier|\bzapfen\b|\baushöhl|\bhöhl\w* .*\baus\b|\bzerleg\w* (es|ihn)\b|"
                         r"\bin druckbare teile\b|\büberh[aä]ng|g[- ]?code|\bgcode\b|\bslice|\bslicen\b|\bschlüsselanhänger|"
                         r"\bnamensschild|\bfilament\b|\bdruckbett\b|\bdrucklage\b|\bstl\b|\b3mf\b|\bbeste lage\b|\bdruckbar\b|"
                         r"\b(petg|pla|abs|tpu)\b|\bfüllung\b")
_D3_NEWTPL = _re.compile(r"\b(neu\w*|erstell\w*|bau\w*|mach\w* mir|druck\w* mir)\b.*?\b(" + "|".join(_D3_TPLW) + r")\b")
_D3_UNDO = _re.compile(r"\brückgängig\b|\bwiederhol\w*|\bzum original\b|\bzurücknehmen\b")
_D3_PRON = _re.compile(r"\b(es|das|dieses|ihn|ihm|teil|objekt|ding|den|die)\b")
_D3_FOREIGN = _re.compile(r"\b(licht\w*|lampe\w*|heizung|thermostat|musik|lied|song|playlist|lauter|leiser|lautstärke|timer|wecker|"
                          r"erinner\w*|termin\w*|kalender|rollo\w*|rolll?aden|jalousie\w*|fernseher|tv|radio|spotify|nachricht\w*|"
                          r"e?-?mail\w*|whatsapp|wetter|staubsauger|steckdose|ventilator|klima\w*|tür|einkauf\w*|notiz\w*|aufgabe\w*)\b")
_D3_NAME_STOP = {"modell", "modelle", "neues", "neuer", "neue", "datei", "bitte", "einen", "eine", "einem", "mache", "machen",
                 "drucken", "drucker", "zeige", "dieses", "dieser", "jetzt", "danach", "nochmal", "millimeter", "zentimeter",
                 "prozent", "oben", "unten", "vorne", "hinten", "links", "rechts", "mitte", "loch", "text", "größer", "kleiner"}


def _d3_jobs() -> list[dict]:
    out = []
    if SCAN_DIR.is_dir():
        for f in SCAN_DIR.glob("*/scan.json"):
            j = _scan_load(f.parent.name)
            if j and j.get("status") == "fertig":
                out.append(j)
    return sorted(out, key=lambda j: -(j.get("created") or 0))


def _d3_named(t: str) -> list[dict]:
    """Modelle, deren Name im Satz vorkommt ("bohr ein Loch in den Anhänger"), in Reihenfolge im Satz."""
    words = [(m.start(), m.group(0)) for m in _re.finditer(r"[a-zäöüß0-9]{4,}", t)]
    hits: dict[str, tuple[int, dict]] = {}
    for j in _d3_jobs():
        name = str(j.get("name") or "").lower()
        if not name:
            continue
        for pos, w in words:
            if w in _D3_NAME_STOP or (len(w) < 5 and not _re.search(rf"\b{_re.escape(w)}\b", name)):
                continue
            if w in name and j["id"] not in hits:
                hits[j["id"]] = (pos, j)
                break
    return [j for _, j in sorted(hits.values(), key=lambda x: x[0])]


def _d3_voice_parse(raw: str, job: dict | None) -> tuple[str, dict]:
    """Satz -> (Art, Daten). Art: op (Bearbeitung), neu, zerlegen, slice, check, open, ov, drucker oder ''."""
    t0 = " ".join(str(raw or "").split())
    t0 = _re.sub(r"^(hey\s+)?jarvis[,:]?\s*", "", t0, flags=_re.I)
    t = _d3_nums(t0.lower())
    has = lambda p: _re.search(p, t) is not None  # noqa: E731
    ax_of = lambda: "x" if has(r"\bx\b|x-achse|nach vorne|nach hinten|vorwärts|rückwärts|kipp") else "y" if has(r"\by\b|y-achse|zur seite|seitlich") else "z"  # noqa: E731

    if has(r"\b(öffne|zeig|starte|geh)\w*\b.*\b(3\s?d[- ]?)?designer\b") and not _D3_CMD.search(_re.sub(r".*designer", "", t)):
        return "open", {}
    if has(r"\b(mein|der) drucker ist\b|\bich habe (einen|1) ender\b"):
        for k, v in sorted(D3_PRINTERS.items(), key=lambda kv: -len(kv[0])):
            key = k.replace("ender3", "ender 3 ").strip()
            if key.replace(" ", "") in t.replace("-", "").replace(" ", ""):
                return "drucker", {"drucker": k}
        return "drucker", {"drucker": "ender3"}
    if has(r"\bwelche (3d[- ]?)?modelle\b|\bmeine (3d[- ]?)?modelle\b|\bliste\w* .*\bmodelle\b|\balle (3d[- ]?)?modelle\b"):
        return "list", {}
    if has(r"\bwelches modell\b|\b(aktuelle|ausgewählte) modell\b|\bworan arbeite"):
        return "which", {}
    mr = _re.search(r"\b(?:nenn|benenn|tauf)\w*\s+(?:es|das modell|das|ihn)\s+(?:um\s+)?(?:in\s+)?[\"„“']?(.+?)[\"“”']?\s*(?:um)?\s*[.!]?$", t0, _re.I)
    if mr:
        return "rename", {"name": mr.group(1).strip(" .!\"„“")[:60]}
    if has(r"\b(lad|speicher|hol|schick|kopier)\w*\b.*\b(g[- ]?code|gcode|druckdatei)\b.*\b(runter|herunter|handy|pc|sd|karte|mir)\b"
           r"|\b(lad|speicher)\w* (es|ihn|das modell) .*\b(herunter|runter)\b|\bschick\w* (es|ihn|das modell) (an|zum) (den )?drucker\b"):
        return "dl", {"fmt": "stl" if has(r"\bstl\b") else "3mf" if has(r"\b3mf\b") else "gcode"}
    if has(r"\b(lad|speicher|exportier)\w*\b.*\b(stl|3mf)\b"):
        return "dl", {"fmt": "stl" if has(r"\bstl\b") else "3mf"}
    if not has(r"g[- ]?code|gcode|slice|slicen|\bdruck\w*\b") and has(r"\b(stell|setz|nimm|nehm\w*|immer|standard\w*|ab jetzt|material|füllung)\b"):
        d: dict = {}
        for mat in D3_MATERIALS:
            if has(rf"\b{mat.lower()}\b"):
                d["material"] = mat
        f = _re.search(r"(\d+)\s*prozent\s*füll|füllung\s*(?:auf\s*|von\s*)?(\d+)", t)
        if f:
            d["fuellung"] = int(f.group(1) or f.group(2))
        if d:
            return "set", d
    if has(r"\b(nimm|nehm\w*|wähl\w*|arbeite\w* mit|wechsel\w* zu|geh\w* zu)\b") and not _D3_CMD.search(_re.sub(r"\b(nimm|nehm\w*|wähl\w*|" + "|".join(_D3_TPLW) + r")\b", "", t)):
        return "select", {"neuestes": has(r"\b(letzte|neueste|jüngste)")}
    if has(r"\bzeig\w*\b.*\b(modell|es mir|ihn mir)\b") and not has(r"überh[aä]ng|modelle\b"):
        return "open", {}
    if has(r"\brückgängig\b|\bmach das (wieder )?weg\b|\bzurücknehmen\b"):
        return "op", {"op": "undo"}
    if has(r"\bwiederhol"):
        return "op", {"op": "redo"}
    if has(r"\b(zurück )?zum original\b|\boriginal (wieder|zurück)|\balles zurück"):
        return "op", {"op": "original"}
    # Neues Modell aus Vorlage
    mt = _re.search(r"\b(neu\w*|erstell\w*|mach\w*|bau\w*|druck\w* mir)\b.*?\b(" + "|".join(_D3_TPLW) + r")\b", t)
    if mt and not has(r"\b(hinzu|dazu|drauf|darauf|anfügen|an das modell|ans modell)\b") and not has(
            r"\b(den|die|das|dem|der|des)\s+(" + "|".join(_D3_TPLW) + r")\b"):   # "Mach den Anhänger dicker" = bearbeiten
        d = {"vorlage": _D3_TPLW[mt.group(2)]}
        tx = _re.search(r"\b(?:mit (?:dem )?(?:text|namen|aufschrift)|text|aufschrift)\s+[\"„“']?(.+?)[\"“”']?$", t0, _re.I)
        if tx:
            d["text"] = tx.group(1).strip(" .!")
        dims = [float(x) * (10 if u in ("cm", "zentimeter") else 1) for x, u in _re.findall(r"(\d+(?:\.\d+)?)\s*(mm|millimeter|cm|zentimeter)", t)]
        mx = _re.search(r"(\d+(?:\.\d+)?)\s*(?:mm|cm)?\s*(?:mal|x|×)\s*(\d+(?:\.\d+)?)\s*(?:mm|cm)?(?:\s*(?:mal|x|×)\s*(\d+(?:\.\d+)?))?"
                        r"\s*(mm|millimeter|cm|zentimeter)?", t)
        if mx:
            k = 10 if mx.group(4) in ("cm", "zentimeter") else 1
            dims = [float(v) * k for v in mx.groups()[:3] if v]
        if dims:
            name, dx, dy, dz = D3_TEMPLATES[d["vorlage"]]
            if len(dims) >= 3:
                d.update(sx=dims[0], sy=dims[1], sz=dims[2])
            elif len(dims) == 2:
                d.update(sx=dims[0], sy=dims[1])
            else:
                k = dims[0] / max(dx, dy, dz)
                d.update(sx=dx * k, sy=dy * k, sz=dz * k)
        return "neu", d
    if has(r"\bzerleg|\bin (druckbare |mehrere )?teile\b|\bpasst nicht aufs\b"):
        return "zerlegen", {}
    if has(r"überh[aä]ng\w*.*\b(zeig|anzeig|rot|markier)|\b(zeig|markier)\w*.*überh[aä]ng"):
        return "ov", {"on": not has(r"\b(aus|weg|nicht mehr)\b")}
    # Text drauf
    mt = _re.search(r"\b(?:schreib\w*|graviere?\w*|präg\w*|ritz\w*)\s+(?:den text\s+|das wort\s+)?[\"„“']?(.+?)[\"“”']?"
                    r"(?:\s+(?:drauf|darauf|oben|oben drauf|vorne|vorne drauf|hinten|links|rechts|unten|rein|hinein|ein|auf das modell|aufs modell|in das modell|ins modell))*\s*[.!]?$", t0, _re.I)
    if mt or has(r"\btext\b.*\b(drauf|darauf|vorne|oben)\b"):
        txt = mt.group(1) if mt else _re.sub(r".*\btext\b\s*", "", t0, flags=_re.I)
        txt = _re.sub(r"\s+(drauf|darauf|oben|vorne|hinten|links|rechts|unten|rein|hinein)\b.*$", "", txt, flags=_re.I)
        txt = _re.sub(r"\s+(mit\s+)?(\d+(?:[.,]\d+)?|" + "|".join(_D3_NUMW) + r")\s*(mm|millimeter|cm|zentimeter)\b.*$", "", txt, flags=_re.I)
        txt = txt.strip(" .!\"„“")
        side = next((s for s in ("vorne", "hinten", "links", "rechts", "unten") if has(rf"\b{s}\b")), "oben")
        d = {"op": "text", "text": txt, "seite": side, "art": "sub" if has(r"\bgravier|\bein(ritz|gravier)|\brein\b|\bhinein\b|vertieft") else "add"}
        h = _d3_mm(t, r"(groß|hoch|höhe|schrift)") or _d3_mm(t)
        if h:
            d["hoehe"] = h
        return "op", d
    if has(r"\bbohr\w*|\bloch\b|\blöcher\b") and not has(r"löcher (zu|schließen|stopfen|füllen)"):
        d = {"op": "drill", "durchmesser": _d3_mm(t) or 5}
        side = next((s_ for s_ in ("vorne", "hinten", "links", "rechts", "unten") if has(rf"\b{s_}\b|von {s_}")), "")
        if side:
            d["seite"] = side
        tf = _re.search(r"(\d+(?:\.\d+)?)\s*(mm|millimeter|cm|zentimeter)\s+tief", t)
        if tf:
            d["tiefe"] = float(tf.group(1)) * (10 if tf.group(2) in ("cm", "zentimeter") else 1)
            d["durchmesser"] = _d3_mm(t.replace(tf.group(0), "")) or 5
        return "op", d
    ms = _re.search(r"\b(" + "|".join(_D3_SHAPEW) + r")\b", t)
    if ms and has(r"\b(hinzu|dazu|drauf|darauf|anfügen|setz|pack|füg)"):
        kind = _D3_SHAPEW[ms.group(1)]
        s = _d3_mm(t) or (12 if ms.group(1) == "öse" else 10)
        d = {"op": "shape", "form": kind, "art": "add", "sx": s, "sy": s, "sz": s / 4 if kind == "ring" else s}
        if job and job.get("dims_mm"):
            dz = job["dims_mm"][2]
            d.update(px=0, py=0, pz=dz - 0.5)   # oben drauf, mittig
            if ms.group(1) == "öse":   # Öse am Rand, flach auf der Platte
                d.update(px=job["dims_mm"][0] / 2 + s / 2 - 2, pz=0, sz=min(3, dz))
        return "op", d
    if has(r"\bprüf\w*|\bdruckbar\b|\bwie (groß|schwer|hoch|breit)\b|\bpasst (es|das)\b|\bwie viel\w* (material|filament)"):
        return "check", {}
    if has(r"\bdreh\w*|\bauf den kopf\b|\bkopfüber\b|\bumdrehen\b"):
        if has(r"auf den kopf|kopfüber|umdrehen"):
            return "op", {"op": "rotate", "achse": "x", "grad": 180}
        g = _re.search(r"(-?\d+(?:\.\d+)?)\s*grad", t)
        deg = float(g.group(1)) if g else 90.0
        if has(r"\brechts\b|im uhrzeigersinn"):
            deg = -abs(deg)
        return "op", {"op": "rotate", "achse": ax_of(), "grad": deg}
    if has(r"gespiegelte kopie|spiegelkopie|\bpaar\b.*\b(links|rechts)"):
        return "op", {"op": "mirrorcopy", "achse": "x"}
    if has(r"\bspiegel\w*"):
        return "op", {"op": "mirror", "achse": "z" if has(r"\bz\b|oben nach unten") else "y" if has(r"\by\b|vorne nach hinten") else "x"}
    if has(r"beste lage|optimal\w* (hin)?leg|richtig hinleg|wenig\w* stützen|ohne stützen druckbar"):
        return "op", {"op": "orient"}
    if has(r"\bflach\b|\bhinleg|\bleg\w* (es |das modell )?hin\b"):
        return "op", {"op": "layflat"}
    if has(r"\bboden\b.*\b(gerade|flach|eben)|\b(gerade|flach|eben)\w* boden"):
        return "op", {"op": "flatbottom", "bei": _d3_mm(t) or 0.5}
    if has(r"\bschneid\w*|\bhalbier\w*|\bdurchschneid|\bteil\w* (es|das modell) in der mitte"):
        dims = (job or {}).get("dims_mm") or [0, 0, 0]
        ax = "x" if has(r"senkrecht|längs|von oben nach unten") else "y" if has(r"\bquer\b|von vorne nach hinten") else ax_of()
        i = {"x": 0, "y": 1, "z": 2}[ax]
        at = _d3_mm(t, r"\b(bei|auf|in)\b") or _d3_mm(t)
        if at is None:
            pc = _re.search(r"(\d+)\s*prozent", t)
            at = dims[i] * (float(pc.group(1)) / 100 if pc else 0.5)
        keep = "unten" if has(r"\boben weg|nur (den |das )?unte|unte\w* (teil )?behalt") else "oben" if has(r"\bunten weg|nur (den |das )?obe|obe\w* (teil )?behalt") else "beide"
        return "op", {"op": "cut", "achse": ax, "bei": round(at, 2), "behalten": keep,
                      "zapfen": has(r"zapfen|stecker|steck\w*|dübel|verbind")}
    if has(r"\breparier\w*|\bflick\w*|löcher (zu|schließen|stopfen|füllen)|\bmach\w* .*\bdicht\b"):
        return "op", {"op": "repair"}
    if has(r"krümel|kleine teile|nur (das )?größte teil|lose teile"):
        return "op", {"op": "largest"}
    if has(r"\bvereinfach\w*|weniger dreiecke"):
        pc = _re.search(r"(\d+)\s*prozent", t)
        return "op", {"op": "simplify", "prozent": float(pc.group(1)) if pc else 50}
    if has(r"\bglätt\w*|\bglatt\w*"):
        return "op", {"op": "smooth", "stufe": 4 if has(r"stark|sehr|viel") else 1 if has(r"leicht|bisschen|wenig") else 2}
    if has(r"\bfeiner\b|\bunterteil"):
        return "op", {"op": "subdivide"}
    if has(r"\baushöhl\w*|\bhohl\b|\bhöhl\w* .*\baus\b"):
        return "op", {"op": "hollow", "wand": _d3_mm(t) or 2}
    if has(r"\bdicker\b|\bdünner\b|\bverstärk\w*"):
        v = _d3_mm(t) or 1
        return "op", {"op": "offset", "mm": -v if has(r"\bdünner\b") else v}
    if has(r"\bsockel\b|\bstandfuß\b|\bfuß\b"):
        return "op", {"op": "base", "form": "eckig" if has(r"eckig|quadrat|rechteck") else "rund", "hoehe": _d3_mm(t) or 3, "rand": 3}
    if has(r"aufs? (das )?(druck)?bett|einpass|passend (für|auf) den drucker|so groß wie (möglich|es geht)"):
        return "op", {"op": "fit", "auch_groesser": 1}
    if has(r"\bzoll\b|\binch\b"):
        return "op", {"op": "scale", "prozent": 2540}
    if has(r"doppelt so groß|verdoppel"):
        return "op", {"op": "scale", "prozent": 200}
    if has(r"halb so groß|halbe größe"):
        return "op", {"op": "scale", "prozent": 50}
    pc = _re.search(r"(\d+(?:\.\d+)?)\s*prozent", t)
    if pc and has(r"größ|klein|skalier|groß"):
        p = float(pc.group(1))
        return "op", {"op": "scale", "prozent": p if not has(r"größer|kleiner") else 100 + p if has(r"größer") else 100 - p}
    v = _d3_mm(t)
    if v and has(r"\b(hoch|höhe|breit|breite|lang|länge|tief|tiefe|groß|größe)\b"):
        dims = (job or {}).get("dims_mm") or [1, 1, 1]
        key = "z" if has(r"\bhoch|höhe") else "y" if has(r"\btief") else "x" if has(r"\bbreit|lang|länge") else "xyz"[int(np.argmax(dims))]
        return "op", {"op": "scale", key: v, "gleich": not has(r"nur (die )?(höhe|breite|länge|tiefe)|\bnur\b")}
    if has(r"\bgrößer\b"):
        return "op", {"op": "scale", "prozent": 120}
    if has(r"\bkleiner\b"):
        return "op", {"op": "scale", "prozent": 80}
    if has(r"\b(g[- ]?code|gcode|slice\w*|slicen|zum drucken|druck\w*)\b") and not has(r"\bprüf"):
        d: dict = {}
        for mat in D3_MATERIALS:
            if has(rf"\b{mat.lower()}\b"):
                d["material"] = mat
        if has(r"\bfein\w*|genau\w*|hohe qualität"):
            d["qualitaet"] = "fein"
        elif has(r"\bschnell\w*|grob\w*|entwurf"):
            d["qualitaet"] = "schnell"
        f = _re.search(r"(\d+)\s*prozent\s*füll|füllung\s*(?:von\s*)?(\d+)", t)
        if f:
            d["fuellung"] = int(f.group(1) or f.group(2))
        if has(r"ohne stütz|keine stütz|stützen aus"):
            d["stuetzen"] = "aus"
        elif has(r"stütz\w* (nur )?vom (druck)?bett"):
            d["stuetzen"] = "bett"
        elif has(r"\bmit stütz|stützen an|\bstützen\b"):
            d["stuetzen"] = "auto"
        if has(r"ohne (haftrand|brim)"):
            d["haftrand"] = False
        elif has(r"haftrand|brim"):
            d["haftrand"] = True
        k = _re.search(r"(\d+)\s*(mal|stück|kopien|exemplare)", t)
        if k:
            d["kopien"] = int(k.group(1))
        return "slice", d
    if has(r"\bprüf\w*|\bdruckbar\b|\bwie (groß|schwer|hoch|breit)\b|\bpasst (es|das)\b|\bwie viel\w* (material|filament)"):
        return "check", {}
    return "", {}


async def _d3_voice(text: str, dev: str) -> dict | None:
    t = (text or "").lower()
    now = time.time()
    designer_open = bool(_d3_active.get("open")) and now - float(_d3_active.get("ts") or 0) < 6 * 3600
    recent = now - float(_d3_active.get("vts") or 0) < 20 * 60   # gerade eben schon übers Modell gesprochen
    words3d = bool(_re.search(r"modell|3\s?d|designer|g[- ]?code|gcode|slice", t))
    strong = bool(_D3_STRONG.search(t) or _D3_NEWTPL.search(t))
    foreign = bool(_D3_FOREIGN.search(t)) and not words3d
    if foreign and not designer_open:
        return None
    named = _d3_named(t) if (designer_open or recent or words3d or strong or _D3_CMD.search(t)) else []
    ctx = recent and bool(_D3_PRON.search(t) or _D3_UNDO.search(t))
    if not (designer_open or _D3_WORDS.search(t) or strong or named or ctx):
        return None
    if not _D3_CMD.search(t) and not named and not _re.search(r"designer|g[- ]?code|gcode|slice|modell|stl|3mf|filament|petg|pla|abs|tpu|füllung", t):
        return None
    job = named[-1] if len(named) == 1 else (named[-1] if named and _re.search(r"\b(zu[mr]?|an)\b", t) else named[0]) if named else _d3_voice_target()
    kind, d = _d3_voice_parse(text, job)
    if len(named) >= 2 and _re.search(r"\b(füg|kombinier|vereinig|verbind|kleb)\w*|\bsetz\w* .*\bzusammen|\bpack\w* .*\b(dazu|drauf|an)\b", t):
        other = next(j for j in named if j["id"] != job["id"])
        kind, d = "op", {"op": "combine", "andere": other["id"]}
    if not kind:
        return None
    # Ohne offenen Designer nur bei klar gemeinten Modell-Befehlen (sonst bleibt "Druck" usw. bei anderen Funktionen)
    if (not designer_open and kind not in ("open", "neu", "drucker", "list", "which", "set") and not words3d and not strong
            and not named and not ctx):
        return None
    if kind == "select" and not named and not d.get("neuestes"):
        return None
    _d3_active["vts"] = now
    # Designer nur öffnen, wenn er schon offen ist oder ausdrücklich gewünscht ("Zeig es mir", "Öffne den Designer")
    show_it = designer_open or kind in ("open", "ov")

    def out(say, **cl):
        if cl.get("id"):
            _d3_active["id"] = cl["id"]
        if not show_it:
            cl["open"] = False
            cl.pop("tab", None)
        return {"handled": True, "say": say, "display": say, "d3": cl}

    if kind == "list":
        js = _d3_jobs()
        if not js:
            return out(f"Du hast noch keine 3D-Modelle, {USER_TITLE}. Sag zum Beispiel „Neuer Schlüsselanhänger mit Text Sven“.")
        cur = (_d3_voice_target() or {}).get("id")
        names = [f"{j.get('name') or 'Modell'}" + (" (ausgewählt)" if j["id"] == cur else "") for j in js[:12]]
        return out(f"Du hast {len(js)} Modell{'e' if len(js) != 1 else ''}: " + ", ".join(names) + ".")
    if kind == "set":
        cur = _d3_settings()
        cur.update(d)
        _kv_set("drucker3d", cur)
        parts = ([d["material"]] if d.get("material") else []) + ([f"{d['fuellung']} Prozent Füllung"] if d.get("fuellung") else [])
        return out("Gemerkt: " + " und ".join(parts) + ". Das gilt ab jetzt für den G-Code.")
    if kind == "drucker":
        cur = _d3_settings()
        cur.update(d)
        _kv_set("drucker3d", cur)
        return out(f"Alles klar, {USER_TITLE}: Drucker ist jetzt {D3_PRINTERS[d['drucker']]['name']}.", id=job and job["id"], tab="print")
    if kind == "neu":
        try:
            name, m = await asyncio.to_thread(_d3_template, d["vorlage"], d)
            nj = await asyncio.to_thread(_d3_new_job, m, name, "neu", "Neu")
        except ValueError as exc:
            return out(f"Das ging nicht: {exc}")
        emit("scan3d", _scan_public(nj))
        dd = nj["dims_mm"]
        return out(f"{name} ist fertig, {dd[0]:g} mal {dd[1]:g} mal {dd[2]:g} Millimeter."
                   + (" Ich öffne das Modell im Designer." if show_it else " Sag einfach, was ich daran ändern soll, oder „Mach den G-Code“."),
                   id=nj["id"], open=True, reload=True)
    if not job:
        return out(f"Es gibt noch kein fertiges 3D-Modell, {USER_TITLE}. Sag zum Beispiel „Neuer Würfel 20 Millimeter“.")
    sid = job["id"]
    if kind == "open":
        return out(f"Ich öffne „{job.get('name') or 'das Modell'}“ im 3D-Designer.", id=sid, open=True)
    if kind in ("select", "which"):
        if d.get("neuestes"):
            job = _d3_jobs()[0]
            sid = job["id"]
        dm = job.get("dims_mm") or [0, 0, 0]
        pre = "Ich nehme jetzt" if kind == "select" else "Ausgewählt ist"
        return out(f"{pre} „{job.get('name') or 'Modell'}“, {dm[0]:g} mal {dm[1]:g} mal {dm[2]:g} Millimeter.", id=sid)
    if kind == "rename":
        if not d.get("name"):
            return out("Wie soll das Modell heißen?", id=sid)
        job = _d3_job(sid)
        job["name"] = d["name"]
        _scan_save(job)
        emit("scan3d", _scan_public(job))
        return out(f"Das Modell heißt jetzt „{d['name']}“.", id=sid, reload=True)
    if kind == "dl":
        fmt = d.get("fmt") or "gcode"
        if fmt == "gcode" and not (job.get("slice") and (SCAN_DIR / sid / "model.gcode").exists()):
            async with _d3_locks.setdefault(sid, asyncio.Lock()):
                try:
                    info = await _d3_slice(job, _d3_settings())
                except ValueError as exc:
                    return out(str(exc), id=sid)
                job["slice"] = info
                _scan_save(job)
        nm = _re.sub(r"[^\w\-. äöüÄÖÜß]", "_", job.get("name") or "modell")
        url = f"/j/scan3d/{sid}/file/{fmt}?v={int(time.time())}"
        say = (f"Ich lade die {fmt.upper()}-Datei von „{job.get('name') or 'Modell'}“ herunter."
               + (" Kopier sie auf die SD-Karte und steck die Karte in den Drucker." if fmt == "gcode" else ""))
        return out(say, id=sid, dl={"url": url, "name": f"{nm}.{fmt}"})
    if kind == "ov":
        return out("Überhänge sind rot markiert." if d["on"] else "Überhänge ausgeblendet.", id=sid, open=True, ov=d["on"], tab="opt")
    if kind == "zerlegen":
        try:
            parts = await asyncio.to_thread(_d3_split_bed, job)
        except ValueError as exc:
            return out(str(exc), id=sid)
        for j in parts:
            emit("scan3d", _scan_public(j))
        return out(f"In {len(parts)} Teile zerlegt. Jedes Teil ist ein eigenes Modell unter „Meine Modelle“"
                   + (", das erste öffne ich." if show_it else f". Ich nehme jetzt das erste. Für den G-Code sag „Mach den G-Code“."),
                   id=parts[0]["id"] if parts else sid, open=True, reload=True)
    if kind == "check":
        c = await asyncio.to_thread(_d3_check, job)
        dm = c["dims"]
        say = (f"„{job.get('name') or 'Modell'}“ ist {dm[0]:g} mal {dm[1]:g} mal {dm[2]:g} Millimeter"
               + (f", voll gedruckt etwa {c['weight_full_g']:g} Gramm" if c.get("weight_full_g") else "")
               + (". Es ist geschlossen und druckbar" if c["watertight"] else ". Es hat noch Löcher, sag „Reparieren“")
               + (". Es passt aufs Druckbett." if c["fits"] else ". Es ist zu groß fürs Druckbett, sag „Aufs Bett einpassen“ oder „Zerlegen“.")
               + (f" {c['overhang_pct']:g} Prozent hängen über, dafür Stützen anschalten oder „beste Lage“." if c["overhang_pct"] > 5 else ""))
        return out(say, id=sid, open=True, tab="opt")
    lock = _d3_locks.setdefault(sid, asyncio.Lock())
    if kind == "slice":
        if d:
            cur = _d3_settings()
            cur.update(d)
            _kv_set("drucker3d", cur)
        async with lock:
            try:
                info = await _d3_slice(job, _d3_settings())
            except ValueError as exc:
                return out(str(exc), id=sid, open=True, tab="print")
            job["slice"] = info
            _scan_save(job)
        return out(f"Der G-Code ist fertig: Druckzeit {info.get('time', 'unbekannt')}, etwa {info.get('gramm', 0):g} Gramm "
                   f"{info.get('material', '')}. " + ("Tipp auf „Auf SD-Karte speichern“." if show_it else "Sag „Lade den G-Code herunter“, dann kommt die Datei aufs Gerät."), id=sid, open=True, reload=True, tab="print")
    async with lock:
        try:
            job = _d3_job(sid)
            lab = await asyncio.to_thread(_d3_apply, job, d)
        except ValueError as exc:
            return out(f"Das ging nicht: {exc}", id=sid, open=True)
        except Exception as exc:  # noqa: BLE001
            return out(f"Das ging nicht: {str(exc)[:160]}", id=sid, open=True)
        _scan_save(job)
    emit("scan3d", _scan_public(job))
    dm = job.get("dims_mm") or [0, 0, 0]
    tab = {"cut": "cut", "flatbottom": "cut", "repair": "opt", "largest": "opt", "simplify": "opt", "smooth": "opt", "subdivide": "opt",
           "text": "add", "drill": "add", "shape": "add", "base": "add", "hollow": "add", "offset": "add", "mirrorcopy": "form"}.get(d.get("op"), "form")
    return out(f"Erledigt: {lab}. Jetzt {dm[0]:g} mal {dm[1]:g} mal {dm[2]:g} Millimeter.", id=sid, open=True, reload=True, tab=tab)


_d3_prev_phase2 = phase2_intent


async def phase2_intent(text: str, dev: str):  # noqa: F811 - 3D-Designer per Sprache (vor dem 3D-Scan prüfen)
    try:
        r = await _d3_voice(text, dev)
    except Exception as exc:  # noqa: BLE001
        r = {"handled": True, "say": f"Beim 3D-Designer ging etwas schief: {str(exc)[:160]}", "display": f"3D-Designer: {exc}"}
    return r if r else await _d3_prev_phase2(text, dev)

# =====================================================================
# Werkstatt: Jarvis baut sich selbst neue Funktionen
# Wunsch ("Jarvis, bau dir eine Funktion, die ...") -> externe KI schreibt ein Erweiterungs-Modul ->
# Pruefung (Syntax, verbotene Aufrufe, Probe-Import in eigenem Prozess) -> sofort aktiv ->
# auf GitHub: Branch, Pull Request, direkt mergen (damit das naechste AMP-Update es mitbringt).
# Erweiterungen liegen in data/plugins (bleibt bei Updates) und im Repo unter server/hud/plugins.
# =====================================================================
import ast as _ast
import importlib.util as _ilu
import inspect as _insp_wk
from fastapi import APIRouter as _APIRouter

PLUGIN_DIRS = [HERE / "plugins", DATA_DIR / "plugins"]  # Repo-Stand zuerst, eigener (neuerer) Stand gewinnt
PLUGIN_REPO_PATH = "server/hud/plugins"
_SLUG_RE = _re.compile(r"^[a-z][a-z0-9_]{1,39}$")
_plugins: dict[str, dict] = {}       # slug -> {"mod", "meta", "routes", "file", "error"}
_wk_tasks: dict[int, asyncio.Task] = {}
_WK_FORBIDDEN_MODS = {"subprocess", "ctypes", "multiprocessing", "pty", "pickle", "marshal", "shelve", "importlib",
                      "builtins", "code", "codeop", "sys", "signal", "resource", "gc", "inspect"}
_WK_FORBIDDEN_CALLS = {"eval", "exec", "compile", "__import__", "globals", "locals", "vars", "getattr", "setattr",
                       "delattr", "breakpoint", "input", "exit", "quit"}
_WK_FORBIDDEN_ATTRS = {"system", "popen", "spawnl", "spawnv", "execv", "execl", "execve", "fork", "kill", "rmtree",
                       "unlink", "rmdir", "removedirs", "chmod", "chown", "putenv",
                       "environ", "__subclasses__", "__globals__", "__builtins__", "__code__"}
_WK_FORBIDDEN_TEXT = ("secrets.json", "jarvis.db", "session.key", "settings.env", "/etc/", "hud_server")


def _wk_init() -> None:
    _q("""CREATE TABLE IF NOT EXISTS selfbuild (id INTEGER PRIMARY KEY, ts REAL, wish TEXT, device TEXT,
          status TEXT, step TEXT, slug TEXT, name TEXT, log TEXT DEFAULT '', pr TEXT DEFAULT '', error TEXT DEFAULT '',
          done REAL)""")
    try:
        _q("ALTER TABLE selfbuild ADD COLUMN task INTEGER")
    except Exception:  # noqa: BLE001 - Spalte gibt es schon
        pass


WK_STEPS = ["Code schreiben", "Code prüfen", "Funktion einschalten", "Auf GitHub speichern und mergen"]


def _wk_phase(jid: int, phase: int, status: str = "denkt", output: str = "") -> None:
    """Spiegelt den Bauauftrag als Gedanken (Menue "Gedanken"): Schritte vor `phase` fertig, `phase` laeuft/endet."""
    row = _q("SELECT task FROM selfbuild WHERE id=?", (jid,), one=True)
    tid = (row or {}).get("task")
    if not tid:
        return
    now = time.time()
    for t in _q("SELECT * FROM thoughts WHERE task=? ORDER BY n", (tid,)):
        if t["n"] < phase and t["status"] in ("wartet", "denkt"):
            _thought_set(t["id"], status="fertig", ended=now, started=t["started"] or now)
        elif t["n"] == phase:
            kw = {"status": status}
            if status == "denkt" and not t["started"]:
                kw["started"] = now
            if status != "denkt":
                kw["ended"] = now
            if output:
                kw["output"] = output[:20000]
            _thought_set(t["id"], **kw)
        emit("thought", {"task": tid, "id": t["id"], "status": status})


def _wk_task_end(jid: int, status: str, result: str) -> None:
    row = _q("SELECT task FROM selfbuild WHERE id=?", (jid,), one=True)
    tid = (row or {}).get("task")
    if not tid:
        return
    _q("UPDATE thoughts SET status='abgebrochen', ended=? WHERE task=? AND status IN ('wartet', 'denkt')", (time.time(), tid))
    _q("UPDATE tasks SET status=?, result=?, ended=? WHERE id=?", (status, result, time.time(), tid))
    _task_jobs.pop(tid, None)
    _task_paused.pop(tid, None)
    emit("task", {"id": tid, "status": status})


def _wk_set(jid: int, **kw) -> None:
    if "log_add" in kw:
        line = time.strftime("%H:%M:%S ") + kw.pop("log_add")
        _q("UPDATE selfbuild SET log = log || ? WHERE id=?", (line + "\n", jid))
    if kw:
        cols = ", ".join(f"{k}=?" for k in kw)
        _q(f"UPDATE selfbuild SET {cols} WHERE id=?", (*kw.values(), jid))
    row = _q("SELECT * FROM selfbuild WHERE id=?", (jid,), one=True)
    if row:
        emit("selfbuild", _wk_view(row))


def _wk_view(r: dict) -> dict:
    return {k: r.get(k) for k in ("id", "ts", "wish", "status", "step", "slug", "name", "log", "pr", "error", "done")}


# ---------------- Was eine Erweiterung von Jarvis benutzen darf ----------------
class JarvisAPI:
    """Wird jeder Erweiterung als `jarvis` uebergeben. Nur diese Funktionen sind fuer Erweiterungen gedacht."""

    def __init__(self, slug: str):
        self.slug = slug
        self.data_dir = DATA_DIR / "plugin-data" / slug
        self.user_title = USER_TITLE

    async def ai(self, prompt: str, system: str = "", max_tokens: int = 600) -> str:
        msgs = ([{"role": "system", "content": system}] if system else []) + [{"role": "user", "content": str(prompt)}]
        return (await ai_chat(msgs, max_tokens=max_tokens, temperature=0.5, timeout=60.0)).get("text", "")

    def announce(self, text: str, push_too: bool = False) -> None:
        announce(str(text)[:500], push_too=push_too, source=self.slug)

    async def push(self, text: str) -> bool:
        return (await push(str(text)[:500], "Jarvis"))[0]

    def get(self, key: str, default=None):
        return _kv_get(f"plugin:{self.slug}:{key}", default)

    def set(self, key: str, value) -> None:
        _kv_set(f"plugin:{self.slug}:{key}", value)

    def path(self, name: str) -> Path:
        """Datei im eigenen Ordner der Erweiterung (data/plugin-data/<name>)."""
        self.data_dir.mkdir(parents=True, exist_ok=True)
        p = (self.data_dir / str(name)).resolve()
        if self.data_dir.resolve() not in p.parents:
            raise ValueError("Nur Dateien im eigenen Ordner")
        return p

    def http(self, timeout: float = 20.0) -> httpx.AsyncClient:
        return httpx.AsyncClient(timeout=timeout, follow_redirects=True)

    async def ha(self, method: str, path: str, body=None):
        return await ha_req(method, path, body)

    async def search(self, query: str) -> str:
        r = await web_search(str(query))
        return (r or {}).get("text", "") if isinstance(r, dict) else ""

    def note(self, text: str, kind: str = "notiz") -> dict:
        return note_add(kind, str(text)[:1000])

    def now(self) -> _dt.datetime:
        return _dt.datetime.now(_tz())


# ---------------- Laden / Entladen ----------------
def _wk_fallback_index() -> int:
    for i, r in enumerate(app.router.routes):
        if getattr(r, "path", "") == "/{path:path}":
            return i
    return len(app.router.routes)


def _plugin_unload(slug: str) -> None:
    p = _plugins.pop(slug, None)
    if not p:
        return
    for r in p.get("routes", []):
        try:
            app.router.routes.remove(r)
        except ValueError:
            pass
    t = p.get("tick_task")
    if t:
        t.cancel()


def _plugin_file(slug: str) -> Path | None:
    for d in reversed(PLUGIN_DIRS):
        f = d / f"{slug}.py"
        if f.is_file():
            return f
    return None


def _plugin_disabled() -> list[str]:
    return list(_kv_get("plugins_off", []) or [])


async def _plugin_tick(slug: str, fn, api: JarvisAPI) -> None:
    while True:
        await asyncio.sleep(60)
        try:
            await fn(api)
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # noqa: BLE001
            print(f"[werkstatt] {slug}.tick: {exc}", flush=True)


def _plugin_load(slug: str, f: Path | None = None) -> str:
    """Laedt (oder ersetzt) eine Erweiterung. Gibt "" zurueck oder den Fehlertext."""
    f = f or _plugin_file(slug)
    if not f:
        return "Datei fehlt"
    _plugin_unload(slug)
    try:
        spec = _ilu.spec_from_file_location(f"jarvis_plugin_{slug}", f)
        mod = _ilu.module_from_spec(spec)
        spec.loader.exec_module(mod)
    except Exception as exc:  # noqa: BLE001
        _plugins[slug] = {"meta": {"name": slug}, "routes": [], "file": str(f), "error": f"{type(exc).__name__}: {exc}"[:400]}
        return _plugins[slug]["error"]
    meta = getattr(mod, "META", {}) if isinstance(getattr(mod, "META", None), dict) else {}
    api = JarvisAPI(slug)
    entry = {"mod": mod, "meta": meta, "routes": [], "file": str(f), "error": "", "api": api}
    before = len(app.router.routes)
    router = getattr(mod, "router", None)
    if isinstance(router, _APIRouter):
        app.include_router(router, prefix=f"/j/x/{slug}")
    if callable(getattr(mod, "page", None)):
        def _mk(m):
            async def _page():
                html = m.page()
                html = await html if _insp_wk.isawaitable(html) else html
                return HTMLResponse(str(html), headers={"Cache-Control": "no-store"})
            return _page
        app.add_api_route(f"/j/x/{slug}/", _mk(mod), methods=["GET"])
    new = app.router.routes[before:]
    del app.router.routes[before:]
    i = _wk_fallback_index()
    app.router.routes[i:i] = new  # vor die Weltblick-Weiterleitung, sonst waeren die Seiten nicht erreichbar
    entry["routes"] = new
    if _insp_wk.iscoroutinefunction(getattr(mod, "tick", None)):
        entry["tick_task"] = asyncio.get_event_loop().create_task(_plugin_tick(slug, mod.tick, api))
    _plugins[slug] = entry
    return ""


def _plugins_load_all() -> None:
    off = set(_plugin_disabled())
    slugs = sorted({f.stem for d in PLUGIN_DIRS if d.is_dir() for f in d.glob("*.py") if _SLUG_RE.match(f.stem)})
    for slug in slugs:
        if slug in off:
            continue
        err = _plugin_load(slug)
        print(f"[werkstatt] Erweiterung {slug}: {'geladen' if not err else 'FEHLER ' + err}", flush=True)


def _plugin_public(slug: str) -> dict:
    p = _plugins.get(slug) or {}
    f = _plugin_file(slug)
    meta = p.get("meta") or {}
    if not p.get("mod") and f:  # ausgeschaltet: Name und Beschreibung aus der Datei lesen, ohne sie auszufuehren
        try:
            for n in _ast.parse(f.read_text(encoding="utf-8")).body:
                if isinstance(n, _ast.Assign) and any(getattr(t, "id", "") == "META" for t in n.targets):
                    meta = _ast.literal_eval(n.value)
        except Exception:  # noqa: BLE001
            pass
    mod = p.get("mod")
    return {"slug": slug, "name": meta.get("name") or slug, "beschreibung": meta.get("beschreibung", ""),
            "befehle": [str(b) for b in (meta.get("befehle") or [])][:12], "on": slug in _plugins and not p.get("error"),
            "off": slug in _plugin_disabled(), "error": p.get("error", ""), "page": bool(mod and callable(getattr(mod, "page", None))),
            "ts": f.stat().st_mtime if f else 0, "lokal": bool(f and f.parent == DATA_DIR / "plugins")}


# ---------------- Pruefen ----------------
def _wk_static_check(code: str) -> str:
    try:
        tree = _ast.parse(code)
    except SyntaxError as exc:
        return f"Syntaxfehler Zeile {exc.lineno}: {exc.msg}"
    for n in _ast.walk(tree):
        if isinstance(n, _ast.Import):
            for a in n.names:
                if a.name.split(".")[0] in _WK_FORBIDDEN_MODS:
                    return f"Import nicht erlaubt: {a.name}"
        elif isinstance(n, _ast.ImportFrom):
            if (n.module or "").split(".")[0] in _WK_FORBIDDEN_MODS:
                return f"Import nicht erlaubt: {n.module}"
        elif isinstance(n, _ast.Name) and n.id in _WK_FORBIDDEN_CALLS:
            return f"Nicht erlaubt: {n.id}"
        elif isinstance(n, _ast.Attribute) and n.attr in _WK_FORBIDDEN_ATTRS:
            return f"Nicht erlaubt: .{n.attr}"
        elif isinstance(n, _ast.Constant) and isinstance(n.value, str) and any(t in n.value for t in _WK_FORBIDDEN_TEXT):
            return "Zugriff auf Jarvis' eigene Dateien ist nicht erlaubt"
    names = {getattr(n, "name", None) for n in tree.body} | {t.id for n in tree.body if isinstance(n, _ast.Assign) for t in n.targets if isinstance(t, _ast.Name)}
    if "META" not in names:
        return "META fehlt"
    if not names & {"handle", "router", "page", "tick"}:
        return "Weder handle, router, page noch tick vorhanden"
    return ""


_WK_PROBE = r"""
import importlib.util, inspect, sys, asyncio
spec = importlib.util.spec_from_file_location("probe", sys.argv[1])
m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
assert isinstance(m.META, dict) and m.META.get("name"), "META braucht mindestens name"
if hasattr(m, "handle"): assert inspect.iscoroutinefunction(m.handle), "handle muss async def sein"
if hasattr(m, "tick"): assert inspect.iscoroutinefunction(m.tick), "tick muss async def sein"
if hasattr(m, "router"):
    from fastapi import APIRouter; assert isinstance(m.router, APIRouter), "router muss ein APIRouter sein"
if hasattr(m, "page"):
    h = m.page(); h = asyncio.run(h) if inspect.isawaitable(h) else h
    assert isinstance(h, str) and len(h) > 20, "page() muss HTML als Text liefern"
print("OK")
"""


def _wk_probe(path: Path) -> str:
    try:
        r = _subprocess.run([_sys.executable, "-I", "-c", _WK_PROBE, str(path)], capture_output=True, text=True, timeout=30,
                            cwd=str(path.parent))
    except _subprocess.TimeoutExpired:
        return "Probe-Start dauert zu lange (Endlosschleife beim Laden?)"
    if r.returncode != 0 or "OK" not in r.stdout:
        return (r.stderr.strip().splitlines() or ["unbekannter Fehler"])[-1][:400]
    return ""


# ---------------- Die KI schreibt die Erweiterung ----------------
WK_GUIDE = '''Du bist Jarvis' Werkstatt. Du schreibst eine Erweiterung (ein einzelnes Python-Modul) fuer den Jarvis-Server
(FastAPI, Python 3.11+, Linux). Nur Standardbibliothek plus httpx und fastapi. Keine neuen Pakete.

Aufbau des Moduls (alles ausser META ist optional, mindestens eins von handle/router/page/tick):

META = {"name": "Kurzer Name", "beschreibung": "Ein Satz, was es kann",
        "befehle": ["stichwort", "noch ein stichwort"]}   # kleingeschrieben; enthaelt die Nutzer-Nachricht eins davon, wird handle gefragt

async def handle(text: str, jarvis):   # Chat/Sprachbefehl. Rueckgabe: Antwort-Text (wird gesprochen), oder None = nicht zustaendig
    ...

from fastapi import APIRouter
router = APIRouter()                   # wird unter /j/x/<slug> eingehaengt, z. B. @router.get("/daten")

def page() -> str:                     # eigenes Fenster im HUD (HTML, inline CSS/JS, dunkles Design, Akzent #3ad6ff,
    return "<!DOCTYPE html>..."         # Schrift system-ui). Aus dem Fenster per fetch("daten") auf den eigenen router zugreifen.

async def tick(jarvis):                # wird jede Minute aufgerufen (z. B. fuer Erinnerungen/Ueberwachung). Schnell bleiben.
    ...

Das Objekt `jarvis` (nur dies benutzen; beim router: jarvis-Objekt gibt es dort nicht, nutze Modul-Variablen
oder speichere es in handle/tick zwischen):
  await jarvis.ai(prompt, system="", max_tokens=600) -> str     KI fragen
  jarvis.announce(text, push_too=False)                          Jarvis sagt etwas im HUD (und optional aufs Handy)
  await jarvis.push(text) -> bool                                Nachricht aufs Handy
  jarvis.get(key, default) / jarvis.set(key, value)              dauerhaft speichern (JSON-faehig)
  jarvis.path("datei.json") -> Path                              Datei im eigenen Ordner
  jarvis.http(timeout=20) -> httpx.AsyncClient                   fuer Web-APIs:  async with jarvis.http() as c: ...
  await jarvis.ha(method, path, body=None)                       Home-Assistant-REST (z. B. "GET", "states")
  await jarvis.search(frage) -> str                              Websuche, Antwort als Text
  jarvis.note(text, kind="notiz")                                Notiz anlegen
  jarvis.now() -> datetime                                       jetzt (Zeitzone des Nutzers)
  jarvis.user_title                                              Anrede, z. B. "Sir"

Regeln:
- Antworten an den Nutzer auf Deutsch, kurz, im Stil eines Butlers, mit Anrede jarvis.user_title.
- Verboten: subprocess, os.system, eval/exec, Dateien loeschen, sys, importlib, Zugriff auf Jarvis' eigene Dateien.
  Dateien nur ueber jarvis.path(). Beim Laden des Moduls nichts Langsames tun (kein Netz).
- Fehler abfangen und freundlich melden statt abstuerzen.
- Bei handle: pruefe selbst, ob die Nachricht wirklich gemeint ist, sonst None.

Antworte GENAU in diesem Format, ohne weiteren Text:
SLUG: kleinbuchstaben_und_unterstrich (2-40 Zeichen, beginnt mit Buchstabe)
NAME: Name fuer den Nutzer
BESCHREIBUNG: ein Satz
```python
<der komplette Code>
```'''


def _wk_parse(text: str) -> dict | None:
    m = _re.search(r"```(?:python|py)?\s*\n([\s\S]*?)```", text or "")
    if not m:
        return None
    head = text[:m.start()]
    g = lambda k: (_re.search(rf"^\s*{k}\s*:\s*(.+)$", head, _re.M | _re.I) or [None, ""])[1].strip()  # noqa: E731
    slug = _re.sub(r"[^a-z0-9_]", "_", g("SLUG").lower()).strip("_")[:40]
    if slug and not slug[0].isalpha():
        slug = "f_" + slug
    return {"slug": slug, "name": g("NAME")[:60], "beschreibung": g("BESCHREIBUNG")[:200], "code": m.group(1).strip() + "\n"}


def _wk_existing_hint(wish: str) -> str:
    low = wish.lower()
    out, lines = [], []
    for slug in sorted(set(_plugins) | {f.stem for d in PLUGIN_DIRS if d.is_dir() for f in d.glob("*.py")}):
        pub = _plugin_public(slug)
        lines.append(f"- {slug}: {pub['name']} ({pub['beschreibung']})")
        if slug in low or pub["name"].lower() in low:
            f = _plugin_file(slug)
            if f:
                out.append(f"Aktueller Code von {slug} (zum Aendern denselben SLUG verwenden):\n```python\n{f.read_text(encoding='utf-8')[:20000]}\n```")
    head = ("Vorhandene Erweiterungen (neue Funktion = neuer SLUG; Aenderung an einer davon = derselbe SLUG):\n" + "\n".join(lines)) if lines else ""
    return "\n\n".join(x for x in [head, *out] if x)


async def _wk_ai(messages: list) -> tuple[str, str]:
    errs = []
    for conf in _ai_confs():
        if not conf["model"]:
            continue
        r = await _ai_call(conf, messages, 8000, 0.2, 240.0)
        if r:
            return r, _PROV_NAMES.get(conf["provider"], conf["provider"])
        errs.append(f"{conf['provider']}: {_ai_last_error.get(conf['provider'], '')}")
    raise RuntimeError("Keine externe KI erreichbar. " + "; ".join(errs) if errs else
                       "Für die Werkstatt brauche ich eine externe KI (Einstellungen → Verbindungen → KI).")


# ---------------- GitHub: Branch, PR, direkt mergen ----------------
async def _wk_github(slug: str, content: str | None, title: str, body: str) -> str:
    """content=None loescht die Datei. Gibt die PR-Adresse zurueck."""
    tok = _secrets_load().get("github_token")
    if not tok:
        raise RuntimeError("kein GitHub-Token eingetragen (Einstellungen → Verbindungen → GitHub)")
    path = f"{PLUGIN_REPO_PATH}/{slug}.py"
    branch = f"jarvis/{slug}-{int(time.time())}"
    h = {"Authorization": f"Bearer {tok}", "Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"}
    api = f"https://api.github.com/repos/{REPO}"

    def chk(r: httpx.Response, what: str) -> dict:
        if r.status_code >= 300:
            msg = ""
            try:
                msg = r.json().get("message", "")
            except Exception:  # noqa: BLE001
                pass
            hint = " Der Token braucht Schreibrechte: Contents und Pull requests (Read and write)." if r.status_code in (401, 403, 404) else ""
            raise RuntimeError(f"GitHub {what}: HTTP {r.status_code} {msg}".strip() + hint)
        return r.json() if r.content else {}

    async with httpx.AsyncClient(timeout=30.0, headers=h) as c:
        base = chk(await c.get(f"{api}/git/ref/heads/{REPO_BRANCH}"), "Stand lesen")["object"]["sha"]
        chk(await c.post(f"{api}/git/refs", json={"ref": f"refs/heads/{branch}", "sha": base}), "Branch anlegen")
        try:
            cur = await c.get(f"{api}/contents/{path}", params={"ref": branch})
            sha = cur.json().get("sha") if cur.status_code == 200 else None
            if content is None:
                if not sha:
                    return ""
                chk(await c.request("DELETE", f"{api}/contents/{path}", json={"message": title, "sha": sha, "branch": branch}), "Datei löschen")
            else:
                d = {"message": title, "branch": branch, "content": base64.b64encode(content.encode()).decode()}
                if sha:
                    d["sha"] = sha
                chk(await c.put(f"{api}/contents/{path}", json=d), "Datei speichern")
            pr = chk(await c.post(f"{api}/pulls", json={"title": title, "head": branch, "base": REPO_BRANCH, "body": body}), "Pull Request")
            for _ in range(5):  # GitHub braucht manchmal einen Moment, bis der PR mergebar ist
                r = await c.put(f"{api}/pulls/{pr['number']}/merge", json={"merge_method": "squash", "commit_title": f"{title} (#{pr['number']})"})
                if r.status_code < 300:
                    break
                if r.status_code not in (405, 409):
                    chk(r, "Mergen")
                await asyncio.sleep(3)
            else:
                chk(r, "Mergen")
            return pr.get("html_url", "")
        finally:
            await c.delete(f"{api}/git/refs/heads/{branch}")


def _wk_github_on() -> bool:
    return _flag(_secrets_load(), "selfbuild_github", True)


# ---------------- Ablauf eines Bauauftrags ----------------
async def _wk_run(jid: int) -> None:
    job = _q("SELECT * FROM selfbuild WHERE id=?", (jid,), one=True)
    wish = job["wish"]
    try:
        _wk_set(jid, status="baut", step="Plane und schreibe den Code", log_add=f"Wunsch: {wish}")
        _wk_phase(jid, 1)
        msgs = [{"role": "system", "content": WK_GUIDE},
                {"role": "user", "content": (_wk_existing_hint(wish) + "\n\n" if _plugins or any(d.is_dir() for d in PLUGIN_DIRS) else "")
                 + f"Wunsch des Nutzers: {wish}"}]
        res, err, via = None, "", ""
        tid = (_q("SELECT task FROM selfbuild WHERE id=?", (jid,), one=True) or {}).get("task") or 0
        for attempt in range(1, 4):
            await task_gate(tid)
            text, via = await _wk_ai(msgs)
            res = _wk_parse(text)
            if not res or not _SLUG_RE.match(res["slug"] or ""):
                err = "Antwort hatte nicht das verlangte Format (SLUG/NAME/BESCHREIBUNG + ```python```)"
            else:
                _wk_set(jid, slug=res["slug"], name=res["name"] or res["slug"], step=f"Prüfe den Code (Versuch {attempt})",
                        log_add=f"{via} hat „{res['name']}“ geschrieben ({len(res['code'].splitlines())} Zeilen), prüfe …")
                _wk_phase(jid, 2)
                err = _wk_static_check(res["code"])
                if not err:
                    tmp = DATA_DIR / "plugins" / ".probe" / f"{res['slug']}.py"
                    tmp.parent.mkdir(parents=True, exist_ok=True)
                    tmp.write_text(res["code"], encoding="utf-8")
                    err = await asyncio.to_thread(_wk_probe, tmp)
                    tmp.unlink(missing_ok=True)
            if not err:
                break
            _wk_set(jid, log_add=f"Versuch {attempt} abgelehnt: {err}")
            _wk_phase(jid, 1, output=f"Versuch {attempt} abgelehnt: {err}")
            msgs += [{"role": "assistant", "content": text},
                     {"role": "user", "content": f"Das wurde abgelehnt: {err}\nBitte korrigieren und wieder GENAU im Format antworten."}]
        if err:
            raise RuntimeError(f"Nach 3 Versuchen kein gültiger Code: {err}")
        slug = res["slug"]
        await task_gate(tid)
        # Speichern + sofort aktiv; klappt das Laden nicht, alten Stand zurueck
        f = DATA_DIR / "plugins" / f"{slug}.py"
        f.parent.mkdir(parents=True, exist_ok=True)
        old = f.read_text(encoding="utf-8") if f.is_file() else None
        was = _plugin_file(slug)
        f.write_text(res["code"], encoding="utf-8")
        off = _plugin_disabled()
        if slug in off:
            _kv_set("plugins_off", [s for s in off if s != slug])
        _wk_set(jid, step="Schalte die Funktion ein")
        _wk_phase(jid, 3)
        lerr = _plugin_load(slug, f)
        if lerr:
            if old is not None:
                f.write_text(old, encoding="utf-8")
            else:
                f.unlink(missing_ok=True)
            if was:
                _plugin_load(slug)
            raise RuntimeError(f"Laden fehlgeschlagen, alter Stand bleibt: {lerr}")
        _wk_set(jid, log_add="Funktion ist aktiv.")
        _wk_phase(jid, 3, "fertig", f"„{res['name'] or slug}“ ist aktiv.")
        pr = ""
        await task_gate(tid)
        if _wk_github_on():
            _wk_set(jid, step="Speichere auf GitHub (Pull Request + Merge)")
            _wk_phase(jid, 4)
            try:
                title = f"Jarvis {'ändert' if was else 'baut'}: {res['name'] or slug}"
                body = (f"Von Jarvis selbst gebaut (Werkstatt).\n\n**Wunsch:** {wish}\n\n**Was es kann:** {res['beschreibung']}\n\n"
                        f"Geprüft: Syntax, verbotene Aufrufe, Probe-Import. Geschrieben von {via}.")
                pr = await _wk_github(slug, res["code"], title, body)
                _wk_set(jid, pr=pr, log_add=f"Gemergt: {pr}")
                _wk_phase(jid, 4, "fertig", f"Pull Request gemergt: {pr}")
            except Exception as exc:  # noqa: BLE001
                _wk_set(jid, log_add=f"GitHub: {exc}")
                _wk_phase(jid, 4, "Fehler", f"Nur auf dem Server gespeichert. GitHub: {exc}")
                _wk_set(jid, error=f"Nur lokal gespeichert. GitHub: {exc}"[:400])
        else:
            _wk_phase(jid, 4, "fertig", "Übersprungen (GitHub aus)")
        meta = (_plugins.get(slug) or {}).get("meta") or {}
        bef = ", ".join(f"„{b}“" for b in (meta.get("befehle") or [])[:3])
        say = f"{USER_TITLE}, die neue Funktion „{res['name'] or slug}“ ist fertig und aktiv." + (f" Sag zum Beispiel {bef}." if bef else "")
        _wk_set(jid, status="fertig", step="", done=time.time())
        _wk_phase(jid, 5)
        _wk_task_end(jid, "fertig", say + (f"\n\nPull Request: {pr}" if pr else ""))
        announce(say, source="Werkstatt")
    except asyncio.CancelledError:
        _wk_set(jid, status="abgebrochen", step="", done=time.time())
        _wk_task_end(jid, "abgebrochen", "Abgebrochen.")
        raise
    except Exception as exc:  # noqa: BLE001
        _wk_set(jid, status="Fehler", step="", error=str(exc)[:400], done=time.time(), log_add=f"Fehler: {exc}")
        cur = _q("SELECT t.n FROM thoughts t JOIN selfbuild s ON s.task=t.task WHERE s.id=? AND t.status='denkt' ORDER BY t.n LIMIT 1", (jid,), one=True)
        if cur:
            _wk_phase(jid, cur["n"], "Fehler", str(exc)[:500])
        _wk_task_end(jid, "Fehler", f"Die neue Funktion konnte ich nicht bauen: {exc}")
        announce(f"{USER_TITLE}, die neue Funktion konnte ich nicht bauen: {str(exc)[:160]}", source="Werkstatt")
    finally:
        _wk_tasks.pop(jid, None)


def _wk_start(wish: str, dev: str) -> int:
    # Als Gedanke anlegen (sichtbar im Menue "Gedanken" und im Gehirn, dort auch stoppbar)
    tid = _q("INSERT INTO tasks(ts, device, text, files, status) VALUES(?, ?, ?, '[]', 'denkt')",
             (time.time(), dev, f"Neue Funktion bauen: {wish[:300]}"))
    for i, title in enumerate(WK_STEPS, 1):
        _q("INSERT INTO thoughts(task, n, kind, title, prompt, deps, web) VALUES(?, ?, 'schritt', ?, ?, ?, 0)",
           (tid, i, title, wish[:2000], "[]"))
    jid = _q("INSERT INTO selfbuild(ts, wish, device, status, step, task) VALUES(?, ?, ?, 'baut', 'Wartet', ?)",
             (time.time(), wish[:2000], dev, tid))
    job = asyncio.create_task(_wk_run(jid))
    _wk_tasks[jid] = job
    _task_jobs[tid] = job
    emit("task", {"id": tid, "status": "denkt"})
    return jid


# ---------------- Endpunkte ----------------
@app.get("/j/selfbuild")
async def wk_list():
    jobs = [_wk_view(r) for r in _q("SELECT * FROM selfbuild ORDER BY id DESC LIMIT 40")]
    slugs = sorted(set(_plugins) | {f.stem for d in PLUGIN_DIRS if d.is_dir() for f in d.glob("*.py") if _SLUG_RE.match(f.stem)})
    s = _secrets_load()
    return JSONResponse({"jobs": jobs, "plugins": [_plugin_public(x) for x in slugs], "running": len(_wk_tasks),
                         "github": _wk_github_on(), "github_token": bool(s.get("github_token")),
                         "ai": any(c["model"] for c in _ai_confs())}, headers={"Cache-Control": "no-store"})


@app.post("/j/selfbuild")
async def wk_new(request: Request):
    try:
        wish = str((await request.json()).get("wish", "")).strip()
    except Exception:  # noqa: BLE001
        wish = ""
    if len(wish) < 8:
        return JSONResponse({"detail": "Beschreib die Funktion in einem Satz"}, status_code=400)
    if len(_wk_tasks) >= 2:
        return JSONResponse({"detail": "Ich baue gerade schon zwei Funktionen. Kurz warten."}, status_code=429)
    return JSONResponse({"id": _wk_start(wish, _device_id(request))})


@app.post("/j/selfbuild/settings")
async def wk_settings(request: Request):
    d = await request.json()
    s = _secrets_load()
    if "github" in d:
        s["selfbuild_github"] = bool(d["github"])
    _secrets_save(s)
    return await wk_list()


@app.post("/j/selfbuild/{jid}/stop")
async def wk_stop(jid: int):
    t = _wk_tasks.get(jid)
    if t:
        t.cancel()
    return JSONResponse({"ok": bool(t)})


@app.delete("/j/selfbuild/{jid}")
async def wk_job_del(jid: int):
    if jid in _wk_tasks:
        return JSONResponse({"detail": "Läuft noch"}, status_code=400)
    _q("DELETE FROM selfbuild WHERE id=?", (jid,))
    return JSONResponse({"ok": True})


@app.post("/j/selfbuild/plugins/{slug}/{action}")
async def wk_plugin_act(slug: str, action: str):
    if not _SLUG_RE.match(slug) or not _plugin_file(slug):
        return JSONResponse({"detail": "Nicht gefunden"}, status_code=404)
    off = _plugin_disabled()
    if action == "aus":
        _plugin_unload(slug)
        _kv_set("plugins_off", sorted(set(off) | {slug}))
    elif action == "an":
        _kv_set("plugins_off", [s for s in off if s != slug])
        err = _plugin_load(slug)
        if err:
            return JSONResponse({"detail": err}, status_code=500)
    else:
        return JSONResponse({"detail": "an oder aus"}, status_code=400)
    return JSONResponse(_plugin_public(slug))


@app.get("/j/selfbuild/plugins/{slug}/code")
async def wk_plugin_code(slug: str):
    f = _plugin_file(slug) if _SLUG_RE.match(slug) else None
    if not f:
        return JSONResponse({"detail": "Nicht gefunden"}, status_code=404)
    return Response(f.read_text(encoding="utf-8"), media_type="text/plain; charset=utf-8")


@app.delete("/j/selfbuild/plugins/{slug}")
async def wk_plugin_del(slug: str):
    if not _SLUG_RE.match(slug) or not _plugin_file(slug):
        return JSONResponse({"detail": "Nicht gefunden"}, status_code=404)
    _plugin_unload(slug)
    for d in PLUGIN_DIRS:
        (d / f"{slug}.py").unlink(missing_ok=True)
    gh_err, pr = "", ""
    if _wk_github_on() and _secrets_load().get("github_token"):
        try:
            pr = await _wk_github(slug, None, f"Jarvis entfernt: {slug}", "Von Jarvis entfernt (Werkstatt).")
        except Exception as exc:  # noqa: BLE001
            gh_err = str(exc)[:300]
    if gh_err:
        # Im Repo noch vorhanden: nach dem naechsten Update nicht wieder einschalten
        _kv_set("plugins_off", sorted(set(_plugin_disabled()) | {slug}))
    return JSONResponse({"ok": True, "pr": pr, "github_error": gh_err})


# ---------------- Gespraech: "Bau ...", eigene Funktionen auflisten, loeschen, ein/aus, oeffnen ----------------
# Nur im Gespraech, kein eigenes Fenster. Jarvis schreibt ausschliesslich in sein eigenes Repo (REPO), nie in andere,
# auch wenn der GitHub-Token mehr darf.
_WK_LIKELY = _re.compile(
    r"^\s*(jarvis[\s,]*)?(bitte\s+)?(bau|baue|programmier\w*|entwickle|implementier\w*)\s+(dir|mir|uns|eine?n?|ein|das|folgendes)\b"
    r"|^\s*(jarvis[\s,]*)?(bitte\s+)?(erstell\w*|schreib\w*|mach\w*)\s+dir\b.*\b(funktion|fähigkeit|faehigkeit|erweiterung|feature|modul|befehl|tool|werkzeug)"
    r"|\bkannst du\b.*\b(bauen|programmieren|entwickeln|implementieren)\b"
    r"|\b(bring|bringe)\s+dir\s+bei\b"
    r"|\b(erweitere|verbessere|ändere|aendere)\s+(dich|deine\s+(eigene\s+)?(funktion|erweiterung)\w*)\b"
    r"|^\s*(jarvis[\s,]*)?neue\s+funktion\s*:", _re.I)
_WK_LIST = _re.compile(r"\b(welche|was für|zeig\w*|liste?)\b.*\b(eigenen?|gebauten?|neuen?|selbst gebaut\w*)\s+(funktionen|erweiterungen|fähigkeiten)"
                       r"|\b(funktionen|erweiterungen)\b.*\b(hast du (dir )?(selbst )?gebaut)", _re.I)
_WK_ACT = _re.compile(r"\b(?P<v>lösch\w*|loesch\w*|entfern\w*|öffne|oeffne|zeig)\s+(mir\s+)?(die\s+|deine\s+)?(eigene\s+)?(funktion|erweiterung)\s+(?P<n>.+?)[\s.!?]*$"
                      r"|\bschalte?\s+(die\s+|deine\s+)?(funktion|erweiterung)\s+(?P<n2>.+?)\s+(?P<v2>aus|ab|ein|an)\b", _re.I)
_wk_prev_phase2 = phase2_intent


def _wk_find(name: str) -> str | None:
    name = _re.sub(r"[„“\"']", "", name).strip().lower()
    slugs = sorted({f.stem for d in PLUGIN_DIRS if d.is_dir() for f in d.glob("*.py") if _SLUG_RE.match(f.stem)})
    best, score = None, 0.0
    for sl in slugs:
        nm = str(_plugin_public(sl)["name"]).lower()
        sc = max(_difflib.SequenceMatcher(None, name, nm).ratio(), _difflib.SequenceMatcher(None, name.replace(" ", "_"), sl).ratio(),
                 1.0 if nm in name or sl in name else 0.0)
        if sc > score:
            best, score = sl, sc
    return best if score >= 0.6 else None


async def _wk_talk(text: str, low: str, dev: str) -> dict | None:
    if _WK_LIST.search(low):
        pubs = [_plugin_public(sl) for sl in sorted({f.stem for d in PLUGIN_DIRS if d.is_dir() for f in d.glob("*.py") if _SLUG_RE.match(f.stem)})]
        run = _q("SELECT wish FROM selfbuild WHERE status='baut'")
        if not pubs and not run:
            return {"handled": True, "say": f"Ich habe mir noch keine eigenen Funktionen gebaut, {USER_TITLE}. Sag einfach: Bau dir …"}
        say = (f"Ich habe mir {len(pubs)} Funktion{'en' if len(pubs) != 1 else ''} gebaut: "
               + ", ".join(p["name"] + (" (aus)" if p["off"] else "") for p in pubs) + "." if pubs else "")
        if run:
            say += f" Gerade baue ich: {run[0]['wish'][:80]}."
        disp = "\n".join(f"- **{p['name']}**{' (aus)' if p['off'] else ''}: {p['beschreibung']}"
                         + (f" Befehle: {', '.join(p['befehle'][:4])}" if p["befehle"] else "") for p in pubs)
        return {"handled": True, "say": say.strip(), "display": (say.strip() + ("\n\n" + disp if disp else ""))}
    m = _WK_ACT.search(text or "")
    if m:
        verb = (m.group("v") or m.group("v2") or "").lower()
        slug = _wk_find(m.group("n") or m.group("n2") or "")
        if not slug:
            return None  # keine eigene Funktion gemeint
        name = _plugin_public(slug)["name"]
        if verb.startswith(("lösch", "loesch", "entfern")):
            r = _json.loads((await wk_plugin_del(slug)).body)
            return {"handled": True, "say": f"„{name}“ ist gelöscht, {USER_TITLE}." + (" Auf GitHub ging es nicht, sie bleibt dort ausgeschaltet." if r.get("github_error") else "")}
        if verb in ("aus", "ab"):
            await wk_plugin_act(slug, "aus")
            return {"handled": True, "say": f"„{name}“ ist ausgeschaltet, {USER_TITLE}."}
        if verb in ("ein", "an"):
            r = await wk_plugin_act(slug, "an")
            return {"handled": True, "say": f"„{name}“ ist wieder an, {USER_TITLE}." if r.status_code < 300 else f"„{name}“ startet nicht: {_json.loads(r.body).get('detail', '')[:120]}"}
        if _plugin_public(slug)["page"]:
            return {"handled": True, "say": f"Bitte sehr, {USER_TITLE}.", "plugin_page": slug, "plugin_name": name}
        return {"handled": True, "say": f"„{name}“ hat kein eigenes Fenster, {USER_TITLE}. Sie reagiert auf: {', '.join(_plugin_public(slug)['befehle'][:4]) or 'nichts Bestimmtes'}."}
    if _WK_LIKELY.search(low) and not _D3_NEWTPL.search(_d3_nums(low)):   # "Bau mir einen Ring" = 3D-Modell, keine Funktion
        wish = _re.sub(r"^\s*(jarvis[\s,]*)?(neue\s+funktion\s*:\s*)?", "", text, flags=_re.I).strip()
        if len(_wk_tasks) >= 2:
            return {"handled": True, "say": f"Ich baue gerade schon zwei Funktionen, {USER_TITLE}. Einen Moment."}
        _wk_start(wish, dev)
        say = f"Verstanden, {USER_TITLE}. Ich habe einen Gedanken dafür gestartet und sage Bescheid, wenn es läuft."
        return {"handled": True, "say": say, "display": say + " (Fortschritt unter „Gedanken“)"}
    return None


async def phase2_intent(text: str, dev: str):  # noqa: F811
    low = (text or "").lower()
    if not PREFS_UPSTREAM:
        r = await _th_talk(low) or await _wk_talk(text, low, dev)
        if r:
            return r
    for slug, p in list(_plugins.items()):
        mod = p.get("mod")
        if not mod or p.get("error") or not _insp_wk.iscoroutinefunction(getattr(mod, "handle", None)):
            continue
        words = [str(w).lower() for w in (p["meta"].get("befehle") or []) if str(w).strip()]
        if not any(w in low for w in words):
            continue
        try:
            r = await asyncio.wait_for(mod.handle(text, p["api"]), 60)
        except Exception as exc:  # noqa: BLE001
            print(f"[werkstatt] {slug}.handle: {exc}", flush=True)
            return {"handled": True, "say": f"Meine Funktion „{p['meta'].get('name', slug)}“ hatte einen Fehler, {USER_TITLE}: {str(exc)[:120]}"}
        if isinstance(r, dict) and (r.get("say") or r.get("display")):
            return {"handled": True, **r}
        if isinstance(r, str) and r.strip():
            return {"handled": True, "say": r.strip()}
    return await _wk_prev_phase2(text, dev)


@app.on_event("startup")
async def _start_werkstatt() -> None:
    if PREFS_UPSTREAM:
        return
    _wk_init()
    _q("UPDATE selfbuild SET status='abgebrochen', step='' WHERE status='baut'")  # beim Neustart unterbrochen
    _plugins_load_all()


# ---------------- Zuhör-Modus: Jarvis hört nur zu, beim Beenden gibt es Notizen oder Aufgaben ----------------
# Start per Sprache/Text ("Hör nur zu", "Schreib mit", "Zuhör-Modus") oder Knopf. Danach wird alles Gesagte bzw.
# Getippte nur mitgeschrieben (keine Antworten). "Zuhören beenden" / Knopf -> die KI wertet das Gespräch aus und
# legt je nach Inhalt Notizen und/oder Aufgaben (mit Fälligkeit) an. "Zuhören verwerfen" bricht ohne Speichern ab.
_LISTEN_START = _re.compile(
    r"\b(hör|hoer|höre|hoere)\s+(mir\s+)?(jetzt\s+)?(nur|einfach|bloß|bloss|erstmal|erst\s+mal)\s+(mal\s+)?zu\b"
    r"|\bzuhör-?\s?modus\b|\bzuhoer-?\s?modus\b"
    r"|\b(schreib|schreibe)\s+(einfach\s+|jetzt\s+|bitte\s+)?(alles\s+|das\s+gespräch\s+|das\s+gespraech\s+)?mit\b"
    r"|\b(starte|start)\s+(das\s+|den\s+)?(zuhören|zuhoeren|mitschreiben|mitschrift)\b", _re.I)
_LISTEN_STOP_CORE = (
    r"(zuhören|zuhoeren|zuhör-?\s?modus|zuhoer-?\s?modus|mitschrift|mitschreiben)\s+(beenden|beende|stoppen|stopp|stop|aus|fertig|ende)"
    r"|(beende|beenden|stopp|stop|stoppe)\s+(das\s+|den\s+|die\s+)?(zuhören|zuhoeren|zuhör-?\s?modus|zuhoer-?\s?modus|mitschrift|mitschreiben)"
    r"|(hör|höre|hoer|hoere)\s+auf\s+(zuzuhören|zuzuhoeren|mitzuschreiben)|du\s+kannst\s+aufhören(\s+zuzuhören)?"
    r"|ende\s+(der\s+)?(mitschrift|aufnahme)|(mitschrift|aufnahme)\s+ende|fertig\s+mit\s+zuhören")
_LISTEN_STOP = _re.compile(r"^\s*(hey\s+|ok(ay)?\s+)?(jarvis[\s,.!]*)?(bitte\s+)?(" + _LISTEN_STOP_CORE
                           + r")[\s.!]*(bitte|danke|jarvis)?[\s.!]*$", _re.I)
# Am Ende eines längeren Satzes nur mit Wachwort davor ("... und das war's. Jarvis, Zuhören beenden")
_LISTEN_STOP_TAIL = _re.compile(r"\bjarvis[\s,.!]*(bitte\s+)?(" + _LISTEN_STOP_CORE + r")[\s.!]*(bitte|danke)?[\s.!]*$", _re.I)


def _listen_is_stop(text: str) -> tuple[bool, str]:
    """(Ende erkannt?, Text davor, der noch in die Mitschrift gehört)"""
    t = text or ""
    if _LISTEN_STOP.search(t):
        return True, ""
    m = _LISTEN_STOP_TAIL.search(t)
    return (True, t[:m.start()].strip()) if m else (False, t)


_LISTEN_DROP = _re.compile(
    r"^\s*(jarvis[\s,.!]*)?(zuhören|zuhoeren|mitschrift|zuhör-?\s?modus)\s+(verwerfen|abbrechen|löschen|loeschen)"
    r"|^\s*(jarvis[\s,.!]*)?(verwirf|lösche|loesche|brich)\s+(das\s+|die\s+)?(zuhören|mitschrift|gespräch|gespraech)(\s+ab)?[\s.!]*$", _re.I)


def _listen_init() -> None:
    _q("""CREATE TABLE IF NOT EXISTS listen (id INTEGER PRIMARY KEY, ts REAL, device TEXT, ended REAL,
        parts TEXT DEFAULT '[]', status TEXT DEFAULT 'läuft', result TEXT)""")


def _listen_active(dev: str) -> dict | None:
    return _q("SELECT * FROM listen WHERE device=? AND status='läuft' ORDER BY id DESC LIMIT 1", (dev,), one=True)


def _listen_parts(row: dict | None) -> list[dict]:
    try:
        return _json.loads((row or {}).get("parts") or "[]")
    except ValueError:
        return []


def _listen_view(row: dict | None, full: bool = False) -> dict:
    if not row:
        return {"active": False}
    parts = _listen_parts(row)
    out = {"active": row["status"] == "läuft", "id": row["id"], "ts": row["ts"], "ended": row["ended"], "status": row["status"],
           "count": len(parts), "words": sum(len(str(p.get("text", "")).split()) for p in parts)}
    out["parts"] = parts if full else parts[-6:]
    if row.get("result"):
        try:
            out["result"] = _json.loads(row["result"])
        except ValueError:
            pass
    return out


def _listen_start(dev: str) -> dict:
    row = _listen_active(dev)
    if row:
        return row
    lid = _q("INSERT INTO listen(ts, device, parts, status) VALUES(?, ?, '[]', 'läuft')", (time.time(), dev))
    emit("listen", {"id": lid, "device": dev, "state": "start"})
    return _q("SELECT * FROM listen WHERE id=?", (lid,), one=True)


def _listen_add(dev: str, text: str, src: str = "") -> dict | None:
    text = (text or "").strip()
    row = _listen_active(dev)
    if not row or not text:
        return row
    parts = _listen_parts(row)
    parts.append({"t": time.time(), "text": text[:4000], "src": src if src in ("voice", "typed") else ""})
    _q("UPDATE listen SET parts=? WHERE id=?", (_json.dumps(parts[-2000:], ensure_ascii=False), row["id"]))
    return _q("SELECT * FROM listen WHERE id=?", (row["id"],), one=True)


_LISTEN_PROMPT = (
    "Du bekommst die Mitschrift eines Gesprächs oder Diktats, das Jarvis im Zuhör-Modus aufgenommen hat "
    "(Spracherkennung, kann Fehler enthalten). Werte es aus. Entscheide selbst, was es ist: "
    "\"aufgaben\" (es geht um Dinge, die zu tun sind), \"notizen\" (Infos, Ideen, Besprochenes) oder \"gemischt\". "
    "Antworte NUR mit JSON: {\"art\": \"notizen|aufgaben|gemischt\", \"titel\": \"kurzer Titel, max 60 Zeichen\", "
    "\"zusammenfassung\": \"2-4 Sätze\", \"notizen\": [\"kurze, eigenständige Notiz\", ...], "
    "\"aufgaben\": [{\"text\": \"konkrete Aufgabe im Imperativ\", \"wer\": \"Person oder leer\", "
    "\"faellig\": \"YYYY-MM-DDTHH:MM oder null\"}]}. "
    "Regeln: Nur was wirklich gesagt wurde, nichts erfinden. Aufgaben nur, wenn etwas zu erledigen ist; "
    "Fälligkeit nur, wenn ein Zeitpunkt genannt wurde (relativ zu JETZT umrechnen). Keine Doppelten. "
    "Deutsch. Höchstens 15 Notizen und 15 Aufgaben.")


async def _listen_analyse(parts: list[dict], now: _dt.datetime) -> dict | None:
    lines = []
    for p in parts:
        t = _dt.datetime.fromtimestamp(p.get("t") or time.time(), now.tzinfo).strftime("%H:%M")
        lines.append(f"[{t}] {p.get('text', '')}")
    transcript = "\n".join(lines)[-24000:]
    msgs = [{"role": "system", "content": _LISTEN_PROMPT + f" JETZT: {now.strftime('%A, %Y-%m-%d %H:%M')}."},
            {"role": "user", "content": transcript}]
    res = await ai_chat(msgs, max_tokens=1800, temperature=0.2, json_mode=True, timeout=60)
    m = _re.search(r"\{[\s\S]*\}", res.get("text", "") or "")
    if not m:
        return None
    try:
        d = _json.loads(m.group(0))
    except ValueError:
        return None
    return d if isinstance(d, dict) else None


async def _listen_stop(dev: str, tz: str = "", drop: bool = False) -> dict:
    row = _listen_active(dev)
    if not row:
        return {"handled": True, "say": f"Ich höre gerade nicht im Zuhör-Modus zu, {USER_TITLE}.", "listen": "stop"}
    parts = _listen_parts(row)
    if drop:
        _q("UPDATE listen SET status='verworfen', ended=?, parts='[]' WHERE id=?", (time.time(), row["id"]))
        emit("listen", {"id": row["id"], "device": dev, "state": "drop"})
        return {"handled": True, "say": f"Verworfen, {USER_TITLE}. Ich habe nichts gespeichert.", "listen": "stop"}
    _q("UPDATE listen SET status='wertet aus', ended=? WHERE id=?", (time.time(), row["id"]))
    if not parts:
        _q("UPDATE listen SET status='leer' WHERE id=?", (row["id"],))
        emit("listen", {"id": row["id"], "device": dev, "state": "stop"})
        return {"handled": True, "say": f"Zuhör-Modus beendet, {USER_TITLE}. Ich habe nichts gehört.", "listen": "stop"}
    now = _dt.datetime.now(_tz(tz))
    try:
        d = await _listen_analyse(parts, now)
    except Exception as exc:  # noqa: BLE001
        print(f"[zuhören] Auswertung: {exc}", flush=True)
        d = None
    full = " ".join(str(p.get("text", "")) for p in parts).strip()
    saved_notes, saved_tasks = [], []
    if not d:  # keine KI erreichbar: die ganze Mitschrift als eine Notiz sichern
        title = "Mitschrift " + now.strftime("%d.%m. %H:%M")
        n = note_add("note", f"{title}: {full}"[:2000])
        saved_notes.append(n["id"])
        result = {"art": "notizen", "titel": title, "zusammenfassung": "", "notizen": [full[:2000]], "aufgaben": [], "ohne_ki": True}
    else:
        title = str(d.get("titel") or ("Gespräch " + now.strftime("%d.%m. %H:%M"))).strip()[:80]
        summary = str(d.get("zusammenfassung") or "").strip()
        notes = [str(x).strip() for x in (d.get("notizen") or []) if str(x).strip()][:15]
        tasks = [t for t in (d.get("aufgaben") or []) if isinstance(t, dict) and str(t.get("text", "")).strip()][:15]
        art = str(d.get("art") or "").lower()
        if notes or summary:
            body = title + (": " + summary if summary else "") + ("".join("\n• " + x for x in notes) if notes else "")
            saved_notes.append(note_add("note", body[:2000])["id"])
        clean_tasks = []
        for t in tasks:
            txt = str(t["text"]).strip()
            who = str(t.get("wer") or "").strip()
            if who and who.lower() not in ("ich", "sven", "mir", USER_TITLE.lower()) and who.lower() not in txt.lower():
                txt += f" ({who})"
            due = None
            if t.get("faellig"):
                try:
                    dt = _dt.datetime.fromisoformat(str(t["faellig"])[:16])
                    due = (dt if dt.tzinfo else dt.replace(tzinfo=now.tzinfo)).timestamp()
                except ValueError:
                    due = None
            saved_tasks.append(note_add("task", txt[:1].upper() + txt[1:], due)["id"])
            clean_tasks.append({"text": txt, "due": due})
        result = {"art": art if art in ("notizen", "aufgaben", "gemischt") else ("aufgaben" if clean_tasks and not notes else "notizen"),
                  "titel": title, "zusammenfassung": summary, "notizen": notes, "aufgaben": clean_tasks}
    result.update({"note_ids": saved_notes, "task_ids": saved_tasks, "minuten": round(((row["ended"] or time.time()) - row["ts"]) / 60, 1)})
    _q("UPDATE listen SET status='fertig', result=? WHERE id=?", (_json.dumps(result, ensure_ascii=False), row["id"]))
    emit("listen", {"id": row["id"], "device": dev, "state": "stop"})
    # Anzeige
    md = [f"**{result['titel']}**"]
    if result.get("zusammenfassung"):
        md.append(result["zusammenfassung"])
    if result["notizen"] and not result.get("ohne_ki"):
        md.append("**Notizen**\n" + "\n".join("- " + x for x in result["notizen"]))
    if result["aufgaben"]:
        md.append("**Aufgaben**\n" + "\n".join(
            "- ☐ " + t["text"] + (f" ({_fmt_when(_dt.datetime.fromtimestamp(t['due'], now.tzinfo), now)})" if t.get("due") else "")
            for t in result["aufgaben"]))
    if result.get("ohne_ki"):
        md.append("Keine KI erreichbar, daher habe ich die ganze Mitschrift als Notiz gespeichert.")
    nt, npts = len(saved_tasks), len(result["notizen"]) if not result.get("ohne_ki") else 0
    bits = []
    if nt:
        bits.append(f"{nt} Aufgabe{'' if nt == 1 else 'n'}")
    if saved_notes:
        bits.append("eine Notiz" + (f" mit {npts} Punkt{'' if npts == 1 else 'en'}" if npts else ""))
    say = f"Zuhör-Modus beendet, {USER_TITLE}. Ich habe {' und '.join(bits) or 'nichts'} gespeichert."
    md.append(say.replace(f", {USER_TITLE}.", "."))
    return {"handled": True, "say": say, "display": "\n\n".join(md), "listen": "stop", "listen_id": row["id"], "result": result}


@app.get("/j/listen")
async def listen_state(request: Request):
    return JSONResponse(_listen_view(_listen_active(_device_id(request))))


@app.get("/j/listen/history")
async def listen_history(limit: int = 20):
    rows = _q("SELECT * FROM listen WHERE status IN ('fertig','leer') ORDER BY id DESC LIMIT ?", (max(1, min(100, limit)),))
    return JSONResponse({"items": [_listen_view(r) for r in rows]})


@app.get("/j/listen/{lid}")
async def listen_get(lid: int):
    row = _q("SELECT * FROM listen WHERE id=?", (lid,), one=True)
    if not row:
        return JSONResponse({"detail": "Nicht gefunden"}, status_code=404)
    return JSONResponse(_listen_view(row, full=True))


@app.post("/j/listen/start")
async def listen_start(request: Request):
    dev = _device_id(request)
    return JSONResponse(_listen_view(_listen_start(dev)))


@app.post("/j/listen/add")
async def listen_add(request: Request):
    try:
        d = await request.json()
    except Exception:  # noqa: BLE001
        d = {}
    dev = _device_id(request)
    text = str(d.get("text", ""))[:4000]
    if _LISTEN_DROP.search(text):
        return JSONResponse(await _listen_stop(dev, str(d.get("tz", "")), drop=True))
    stop, rest = _listen_is_stop(text)
    if stop:  # "Zuhören beenden" (auch am Ende eines Satzes) -> Rest noch mitschreiben, dann auswerten
        if rest:
            _listen_add(dev, rest, str(d.get("src", "")))
        return JSONResponse(await _listen_stop(dev, str(d.get("tz", ""))))
    row = _listen_add(dev, text, str(d.get("src", "")))
    if not row:
        return JSONResponse({"active": False, "detail": "Zuhör-Modus ist nicht aktiv"}, status_code=409)
    return JSONResponse(_listen_view(row))


@app.post("/j/listen/stop")
async def listen_stop(request: Request):
    try:
        d = await request.json()
    except Exception:  # noqa: BLE001
        d = {}
    return JSONResponse(await _listen_stop(_device_id(request), str(d.get("tz", "")), drop=bool(d.get("drop"))))


_listen_prev_phase2 = phase2_intent


async def phase2_intent(text: str, dev: str):  # noqa: F811 - Zuhör-Modus geht allen anderen Befehlen vor
    if not PREFS_UPSTREAM:
        if _listen_active(dev):
            if _LISTEN_DROP.search(text or ""):
                return await _listen_stop(dev, drop=True)
            stop, rest = _listen_is_stop(text or "")
            if stop:
                if rest:
                    _listen_add(dev, rest, "typed")
                return await _listen_stop(dev)
            _listen_add(dev, text, "typed")
            return {"handled": True, "say": "", "listen": "add", "silent": True}
        if _LISTEN_START.search(text or ""):
            _listen_start(dev)
            say = (f"Ich höre jetzt nur zu, {USER_TITLE}, und schreibe mit. "
                   "Sagen Sie „Zuhören beenden“, wenn Sie fertig sind.")
            return {"handled": True, "say": say, "listen": "start"}
    return await _listen_prev_phase2(text, dev)


@app.on_event("startup")
async def _start_listen() -> None:
    if PREFS_UPSTREAM:
        return
    _listen_init()

# ---------------- HUD-Designer: Vorlagen fuer alle Geraete ----------------
_HUD_PRESET_KEY = "hud_presets"


@app.get("/j/hud/presets")
async def hud_presets_list():
    lst = _kv_get(_HUD_PRESET_KEY, []) or []
    return JSONResponse({"presets": lst if isinstance(lst, list) else []})


@app.put("/j/hud/presets")
async def hud_presets_put(request: Request):
    try:
        b = await request.json()
    except Exception:  # noqa: BLE001
        return JSONResponse({"detail": "Ungueltige Daten"}, status_code=400)
    name = str((b or {}).get("name") or "").strip()[:60]
    lay = (b or {}).get("layout")
    bar = (b or {}).get("bar")
    if not name or not isinstance(lay, dict):
        return JSONResponse({"detail": "Name und Layout noetig"}, status_code=400)
    if len(_json.dumps(lay, ensure_ascii=False)) > 300_000:
        return JSONResponse({"detail": "Vorlage zu gross"}, status_code=413)
    lst = [p for p in (_kv_get(_HUD_PRESET_KEY, []) or []) if isinstance(p, dict) and p.get("name") != name]
    lst.insert(0, {"name": name, "ts": time.time(), "device": request.headers.get("x-jarvis-device", "")[:60],
                   "layout": lay, "bar": [str(x)[:20] for x in bar][:20] if isinstance(bar, list) else None,
                   "mFav": [str(x)[:20] for x in b["mFav"]][:20] if isinstance(b.get("mFav"), list) else None})
    _kv_set(_HUD_PRESET_KEY, lst[:30])
    return JSONResponse({"ok": True})


@app.delete("/j/hud/presets/{name}")
async def hud_presets_del(name: str):
    lst = [p for p in (_kv_get(_HUD_PRESET_KEY, []) or []) if isinstance(p, dict) and p.get("name") != name]
    _kv_set(_HUD_PRESET_KEY, lst)
    return JSONResponse({"ok": True})


# =====================================================================
# Assistent: Werkzeug-Agent mit Ausfuehrungsdienst (prueft und protokolliert
# jeden Werkzeugaufruf, Freigabe je Werkzeug), Absichtserkennung, mehrstufige
# Aufgaben, MCP-Server als Werkzeuge, PC-Steuerung (Programme, Dateien, Medien,
# Skripte, Bildschirm), Routinen ("Guten Morgen"), Streaming der externen KI,
# Tonfall je Lage, Zusammenfassung langer Gespraeche, Personen (Stimmprofil,
# Vorlieben).
# =====================================================================
import collections as _collections

AS_DEFAULTS = {"agent": True, "tone": "auto", "steps": 6, "music": "spotify", "fx_quality": "beste", "voice_id": True, "summary": True}
MUSIC_SERVICES = [["spotify", "Spotify"], ["youtube", "YouTube (Browser)"], ["fxchain", "YouTube im FXChainPlayer"]]
FX_QUALITIES = [["beste", "Beste"], ["gut", "Gut (bis 160 kbit/s)"], ["spar", "Sparsam (kleinste Datei)"]]
_FX_WORDS = ("fxchain", "fx chain", "fxchainplayer", "fxchain player", "fx chain player", "dem player", "den player", "player")


def _music_args(a: dict) -> dict:
    """Musik-Wunsch fuer den PC: YouTube laeuft im FXChainPlayer, wenn das eingestellt ist (Spotify bleibt Spotify)."""
    s = _as_settings()
    svc = _pc_norm(str(a.get("dienst") or "")) or s["music"]
    if svc in _FX_WORDS or "fxchain" in svc.replace(" ", ""):
        svc = "fxchain"
    elif svc.startswith("youtube"):
        svc = "fxchain" if s["music"] == "fxchain" else "youtube"
    elif svc not in ("spotify", "youtube", "fxchain"):
        svc = s["music"]
    return {**a, "dienst": svc, "qualitaet": s.get("fx_quality", "beste")}


def _as_settings() -> dict:
    s = _kv_get("assist_settings", {}) or {}
    return {**AS_DEFAULTS, **{k: v for k, v in s.items() if k in AS_DEFAULTS}}


def _as_init() -> None:
    _q("""CREATE TABLE IF NOT EXISTS tool_log (id INTEGER PRIMARY KEY, ts REAL, device TEXT, person TEXT, tool TEXT,
          args TEXT, risk TEXT, decision TEXT, result TEXT, ms INTEGER, origin TEXT)""")
    _q("CREATE INDEX IF NOT EXISTS tool_log_ts ON tool_log(ts)")


# ---------------- Werkzeuge: Verzeichnis ----------------
# risk: lesen (liest nur), normal (aendert Kleinigkeiten), kritisch (Daten, Geraete, Programme schliessen ...)
# where: server oder pc (laeuft im HUD am PC, der Server schickt den Auftrag dorthin)
TOOLS: dict[str, dict] = {}
RISK_DEFAULT = {"lesen": "sofort", "normal": "sofort", "kritisch": "fragen"}
RISK_NAMES = {"lesen": "Nur lesen", "normal": "Unkritisch", "kritisch": "Kritisch"}
_SECRET_ARG = _re.compile(r"pass|token|secret|key|pin|kennwort", _re.I)


def _tool(name: str, desc: str, params: dict | None = None, risk: str = "normal", where: str = "server", group: str = "Jarvis"):
    """params: {"name": ("text"|"zahl"|"ganz"|"liste"|"objekt", pflicht, "Beschreibung")}"""
    def deco(fn):
        TOOLS[name] = {"name": name, "desc": desc, "params": params or {}, "risk": risk, "where": where, "fn": fn, "group": group}
        return fn
    return deco


def _tool_policy(name: str, risk: str) -> str:
    pol = (_kv_get("tool_policy", {}) or {}).get(name)
    return pol if pol in ("sofort", "fragen", "aus") else RISK_DEFAULT.get(risk, "fragen")


def _tool_check(t: dict, args) -> tuple[dict | None, str]:
    """Argumente pruefen und in die richtigen Typen bringen. Unbekannte Argumente fallen weg."""
    if not isinstance(args, dict):
        return None, "args muss ein Objekt sein"
    if t.get("schema") is not None:  # MCP: Pflichtfelder aus dem Schema
        miss = [k for k in (t["schema"].get("required") or []) if k not in args]
        return (None, "fehlt: " + ", ".join(miss)) if miss else (args, "")
    out = {}
    for k, (typ, req, _d) in t["params"].items():
        v = args.get(k)
        if v is None or v == "":
            if req:
                return None, f"Argument „{k}“ fehlt"
            continue
        try:
            if typ == "text":
                v = str(v)[:4000]
            elif typ == "zahl":
                v = float(v)
            elif typ == "ganz":
                v = int(float(v))
            elif typ == "liste":
                v = [str(x)[:500] for x in (v if isinstance(v, list) else [v])][:30]
            elif typ == "objekt" and not isinstance(v, dict):
                raise ValueError
        except (TypeError, ValueError):
            return None, f"Argument „{k}“ hat den falschen Typ ({typ} erwartet)"
        out[k] = v
    return out, ""


def _tool_safe_args(args: dict) -> str:
    try:
        clean = {k: ("***" if _SECRET_ARG.search(str(k)) else v) for k, v in (args or {}).items()}
        return _json.dumps(clean, ensure_ascii=False, default=str)[:1500]
    except Exception:  # noqa: BLE001
        return "{}"


def _tool_log(ctx: dict, name: str, args: dict, risk: str, decision: str, result="", ms: int = 0) -> None:
    try:
        res = result if isinstance(result, str) else _json.dumps(
            {k: v for k, v in (result or {}).items() if not str(k).startswith("_")}, ensure_ascii=False, default=str)
        _q("INSERT INTO tool_log(ts, device, person, tool, args, risk, decision, result, ms, origin) VALUES(?,?,?,?,?,?,?,?,?,?)",
           (time.time(), ctx.get("dev", "?"), ctx.get("person", ""), name, _tool_safe_args(args), risk, decision, res[:1500], ms,
            ctx.get("origin", "agent")))
        _q("DELETE FROM tool_log WHERE ts<?", (time.time() - 30 * 86400,))
    except Exception as exc:  # noqa: BLE001
        print(f"Werkzeug-Protokoll: {exc}", flush=True)


_tool_rate: dict[str, _collections.deque] = {}


async def _tool_lookup(name: str) -> dict | None:
    if name in TOOLS:
        return TOOLS[name]
    if name.startswith("mcp__"):
        return (await _mcp_tools()).get(name)
    return None


async def tool_run(name: str, args, ctx: dict, confirmed: bool = False) -> dict:
    """Ausfuehrungsdienst: JEDER Werkzeugaufruf (Agent, Routine, Sprachbefehl, MCP) geht hier durch.
    Prueft: Werkzeug bekannt, Argumente gueltig, Freigabe (sofort/fragen/aus), Tempo-Grenze, PC erreichbar.
    Protokolliert jeden Aufruf mit Entscheidung, Ergebnis und Dauer."""
    t = await _tool_lookup(str(name))
    if not t:
        _tool_log(ctx, str(name), args if isinstance(args, dict) else {}, "?", "unbekannt")
        return {"fehler": f"Unbekanntes Werkzeug „{name}“"}
    args, err = _tool_check(t, args)
    if err:
        _tool_log(ctx, t["name"], {}, t["risk"], "abgewiesen", err)
        return {"fehler": err}
    dev = ctx.get("dev", "?")
    q = _tool_rate.setdefault(dev, _collections.deque(maxlen=60))
    now = time.time()
    while q and now - q[0] > 60:
        q.popleft()
    if len(q) >= 40:
        _tool_log(ctx, t["name"], args, t["risk"], "abgewiesen", "zu viele Aufrufe")
        return {"fehler": "Zu viele Werkzeugaufrufe in einer Minute, bitte kurz warten."}
    q.append(now)
    pol = _tool_policy(t["name"], t["risk"])
    if pol == "aus":
        _tool_log(ctx, t["name"], args, t["risk"], "gesperrt")
        return {"fehler": f"Das Werkzeug „{t['name']}“ ist in den Einstellungen gesperrt."}
    if pol == "fragen" and not confirmed:
        _tool_log(ctx, t["name"], args, t["risk"], "gefragt")
        return {"_needs_ok": True}
    if t["where"] == "pc" and not _pc_target(dev):
        _tool_log(ctx, t["name"], args, t["risk"], "fehler", "kein PC online")
        return {"fehler": "Am PC läuft gerade kein Jarvis-HUD. Bitte Jarvis am PC öffnen."}
    t0 = time.time()
    try:
        res = await asyncio.wait_for(t["fn"](args, ctx), timeout=150)
        if not isinstance(res, dict):
            res = {"ergebnis": res}
    except asyncio.TimeoutError:
        res = {"fehler": "Zeitüberschreitung"}
    except Exception as exc:  # noqa: BLE001
        res = {"fehler": str(exc)[:400] or type(exc).__name__}
    ms = int((time.time() - t0) * 1000)
    _tool_log(ctx, t["name"], args, t["risk"], "bestätigt" if confirmed else ("fehler" if res.get("fehler") else "ok"), res, ms)
    return res


def _tool_ask_text(t: dict, args: dict) -> str:
    say = t.get("ask")
    if callable(say):
        try:
            return say(args)
        except Exception:  # noqa: BLE001
            pass
    shown = ", ".join(f"{k}: {str(v)[:60]}" for k, v in args.items() if not _SECRET_ARG.search(k))
    return f"„{t['name']}“ ausführen" + (f" ({shown})" if shown else "")


def _tool_lines(pc_on: bool) -> str:
    rows = []
    for t in TOOLS.values():
        if t["where"] == "pc" and not pc_on:
            continue
        if _tool_policy(t["name"], t["risk"]) == "aus":
            continue
        ps = ", ".join(f"{k}{'' if req else '?'}: {typ}" for k, (typ, req, _d) in t["params"].items())
        rows.append(f"- {t['name']}({ps}): {t['desc']}")
    return "\n".join(rows)


# ---------------- MCP-Server als Werkzeuge ----------------
_mcp_cache: dict = {"t": 0.0, "tools": {}, "errors": {}, "sessions": {}}


def _mcp_servers() -> list[dict]:
    lst = _kv_get("mcp_servers", []) or []
    return [x for x in lst if isinstance(x, dict) and x.get("url")]


def _mcp_slug(s: str) -> str:
    return _re.sub(r"[^a-z0-9_]+", "_", _norm_de(str(s)).lower()).strip("_")[:30] or "server"


async def _mcp_rpc(srv: dict, method: str, params: dict | None = None, timeout: float = 30.0, notify: bool = False):
    url = srv["url"]
    h = {"Accept": "application/json, text/event-stream", "Content-Type": "application/json"}
    if srv.get("token"):
        h["Authorization"] = "Bearer " + srv["token"]
    sid = _mcp_cache["sessions"].get(url)
    if sid:
        h["Mcp-Session-Id"] = sid
    body = {"jsonrpc": "2.0", "method": method, "params": params or {}}
    if not notify:
        body["id"] = int(time.time() * 1000) % 100000000
    async with httpx.AsyncClient(timeout=timeout, follow_redirects=True) as c:
        r = await c.post(url, json=body, headers=h)
    if r.headers.get("mcp-session-id"):
        _mcp_cache["sessions"][url] = r.headers["mcp-session-id"]
    if notify:
        return {}
    if r.status_code >= 400:
        raise RuntimeError(f"HTTP {r.status_code}: {r.text[:200]}")
    txt = r.text
    if "text/event-stream" in r.headers.get("content-type", "") or txt.lstrip().startswith("event:"):
        datas = [ln[5:].strip() for ln in txt.splitlines() if ln.startswith("data:")]
        txt = next((d for d in reversed(datas) if '"result"' in d or '"error"' in d), datas[-1] if datas else "{}")
    d = _json.loads(txt or "{}")
    if d.get("error"):
        raise RuntimeError(str(d["error"].get("message", d["error"]))[:300])
    return d.get("result") or {}


async def _mcp_connect(srv: dict) -> list[dict]:
    _mcp_cache["sessions"].pop(srv["url"], None)
    await _mcp_rpc(srv, "initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                                       "clientInfo": {"name": "jarvis", "version": "1"}}, timeout=20)
    try:
        await _mcp_rpc(srv, "notifications/initialized", notify=True)
    except Exception:  # noqa: BLE001
        pass
    res = await _mcp_rpc(srv, "tools/list", timeout=20)
    return res.get("tools") or []


async def _mcp_tools(force: bool = False) -> dict:
    if not force and time.time() - _mcp_cache["t"] < 600:
        return _mcp_cache["tools"]
    out, errs = {}, {}
    for srv in _mcp_servers():
        if srv.get("off"):
            continue
        slug = _mcp_slug(srv.get("name") or srv["url"])
        try:
            for mt in (await _mcp_connect(srv))[:60]:
                ann = mt.get("annotations") or {}
                risk = "lesen" if ann.get("readOnlyHint") else "kritisch" if ann.get("destructiveHint") else "normal"
                schema = mt.get("inputSchema") or {}
                tname = f"mcp__{slug}__{_mcp_slug(mt.get('name', ''))}"

                async def run(args, ctx, _srv=srv, _n=mt.get("name")):
                    res = await _mcp_rpc(_srv, "tools/call", {"name": _n, "arguments": args}, timeout=90)
                    text = " ".join(c.get("text", "") for c in res.get("content", []) if c.get("type") == "text")
                    return {"fehler": text[:2000] or "Fehler"} if res.get("isError") else \
                        {"ergebnis": text[:8000], "daten": res.get("structuredContent")}
                out[tname] = {"name": tname, "desc": f"[{srv.get('name') or slug}] " + str(mt.get("description", ""))[:240],
                              "params": {k: ("objekt" if (v or {}).get("type") == "object" else "text", k in (schema.get("required") or []), "")
                                         for k, v in (schema.get("properties") or {}).items()},
                              "schema": schema, "risk": risk, "where": "server", "fn": run, "group": "MCP: " + (srv.get("name") or slug)}
            errs.pop(srv["url"], None)
        except Exception as exc:  # noqa: BLE001
            errs[srv["url"]] = str(exc)[:200]
    _mcp_cache.update({"t": time.time(), "tools": out, "errors": errs})
    return out


def _mcp_lines() -> str:
    rows = []
    for t in _mcp_cache["tools"].values():
        if _tool_policy(t["name"], t["risk"]) == "aus":
            continue
        ps = ", ".join(f"{k}{'' if req else '?'}" for k, (_typ, req, _d) in t["params"].items())
        rows.append(f"- {t['name']}({ps}): {t['desc']}")
    return "\n".join(rows[:80])


# ---------------- PC-Bruecke: Auftrag an das HUD am PC, Ergebnis zurueck ----------------
_pc_waiters: dict[str, asyncio.Future] = {}
_pc_claimed: dict[str, float] = {}


def _pc_target(dev: str) -> str:
    """Ein PC mit offenem Jarvis-HUD: am liebsten das fragende Geraet, sonst der zuletzt aktive PC."""
    now = time.time()
    pcs = [(k, v) for k, v in _devices.items() if v.get("mode") == "pc" and now - v.get("seen", 0) < 20]
    if not pcs:
        return ""
    for k, _v in pcs:
        if k == dev:
            return k
    last = _kv_get("last_active_device", "")
    for k, _v in pcs:
        if k == last:
            return k
    return max(pcs, key=lambda kv: kv[1].get("seen", 0))[0]


async def pc_call(dev: str, action: str, args: dict, timeout: float = 25.0) -> dict:
    target = _pc_target(dev)
    if not target:
        raise RuntimeError("Am PC läuft gerade kein Jarvis-HUD")
    cid = _secrets.token_hex(8)
    fut = asyncio.get_running_loop().create_future()
    _pc_waiters[cid] = fut
    emit("pc-call", {"id": cid, "target": target, "action": action, "args": args})
    try:
        return await asyncio.wait_for(fut, timeout)
    except asyncio.TimeoutError:
        raise RuntimeError("Der PC hat nicht rechtzeitig geantwortet") from None
    finally:
        _pc_waiters.pop(cid, None)


@app.post("/j/pc/claim")
async def pc_claim(request: Request):
    """Mehrere HUD-Fenster am selben PC: nur das erste fuehrt den Auftrag aus."""
    try:
        cid = str((await request.json()).get("id", ""))
    except Exception:  # noqa: BLE001
        cid = ""
    now = time.time()
    for k in [k for k, v in _pc_claimed.items() if now - v > 300]:
        _pc_claimed.pop(k, None)
    if not cid or cid not in _pc_waiters or cid in _pc_claimed:
        return JSONResponse({"ok": False})
    _pc_claimed[cid] = now
    return JSONResponse({"ok": True})


@app.post("/j/pc/result")
async def pc_result(request: Request):
    body = await request.body()
    if len(body) > 12_000_000:
        return JSONResponse({"detail": "zu gross"}, status_code=413)
    try:
        d = _json.loads(body or b"{}")
    except ValueError:
        return JSONResponse({"detail": "Kein gueltiges JSON"}, status_code=400)
    fut = _pc_waiters.get(str(d.get("id", "")))
    if fut and not fut.done():
        fut.set_result(d.get("result") if isinstance(d.get("result"), dict) else {"fehler": "leere Antwort"})
    return JSONResponse({"ok": True})


# ---------------- PC: die Aktionen selbst (laufen im HUD-Server am PC) ----------------
PC_APP_ALIASES = {
    "rechner": "calc", "taschenrechner": "calc", "editor": "notepad", "notepad": "notepad", "notizblock": "notepad",
    "explorer": "explorer", "datei explorer": "explorer", "dateien": "explorer", "einstellungen": "ms-settings:",
    "windows einstellungen": "ms-settings:", "task manager": "taskmgr", "taskmanager": "taskmgr", "paint": "mspaint",
    "terminal": "wt", "eingabeaufforderung": "cmd", "powershell": "powershell", "edge": "msedge", "chrome": "chrome",
    "google chrome": "chrome", "firefox": "firefox", "spotify": "spotify:", "word": "winword", "excel": "excel",
    "powerpoint": "powerpnt", "outlook": "outlook", "teams": "ms-teams:", "discord": "discord:", "steam": "steam:",
    "vs code": "code", "visual studio code": "code", "kalender": "outlookcal:", "mail": "outlookmail:", "fotos": "ms-photos:",
    "uhr": "ms-clock:", "wecker": "ms-clock:", "kamera": "microsoft.windows.camera:", "store": "ms-windows-store:",
}
PC_PROC_ALIASES = {"rechner": "calculatorapp", "taschenrechner": "calculatorapp", "editor": "notepad", "word": "winword",
                   "powerpoint": "powerpnt", "vs code": "code", "visual studio code": "code", "google chrome": "chrome",
                   "teams": "ms-teams", "task manager": "taskmgr", "einstellungen": "systemsettings", "paint": "mspaint"}
PC_NO_CLOSE = {"msedge", "explorer", "csrss", "winlogon", "lsass", "svchost", "services", "system", "dwm", "python", "pythonw",
               "powershell", "smss", "wininit", "fontdrvhost", "conhost"}
PC_SCRIPT_DIR = Path.home() / ".openjarvis" / "skripte"
PC_SCRIPT_EXT = {".ps1", ".bat", ".cmd", ".py", ".sh"}
VK_MEDIA = {"play": 0xB3, "pause": 0xB3, "playpause": 0xB3, "weiter": 0xB3, "next": 0xB0, "naechstes": 0xB0, "prev": 0xB1,
            "vorheriges": 0xB1, "stop": 0xB2, "mute": 0xAD, "stumm": 0xAD, "lauter": 0xAF, "leiser": 0xAE}


def _pc_norm(s: str) -> str:
    return " ".join(_re.findall(r"[a-z0-9]+", _norm_de(str(s or "")).lower()))


def _pc_open(target: str) -> None:
    if os.name == "nt":
        os.startfile(target)  # noqa: S606 - startet nur, was der Nutzer verlangt (Programm, Datei, Ordner, Link)
    else:
        _subprocess.Popen(["open" if _sys.platform == "darwin" else "xdg-open", target], stdout=_subprocess.DEVNULL,
                          stderr=_subprocess.DEVNULL)


def _pc_shortcuts() -> list[Path]:
    roots = []
    if os.name == "nt":
        for env in ("ProgramData", "APPDATA"):
            if os.environ.get(env):
                roots.append(Path(os.environ[env]) / "Microsoft" / "Windows" / "Start Menu" / "Programs")
        roots.append(Path.home() / "Desktop")
        roots.append(Path(os.environ.get("PUBLIC", "C:\\Users\\Public")) / "Desktop")
    else:
        roots += [Path("/usr/share/applications"), Path.home() / ".local" / "share" / "applications", Path("/Applications")]
    out = []
    for r in roots:
        try:
            for p in r.rglob("*"):
                if p.suffix.lower() in (".lnk", ".url", ".appref-ms", ".desktop", ".app"):
                    out.append(p)
                if len(out) > 3000:
                    break
        except OSError:
            continue
    return out


def _pc_best(q: str, names: list[tuple[str, object]]) -> object | None:
    qn = _pc_norm(q)
    if not qn:
        return None
    best, score = None, 0.0
    for n, obj in names:
        nn = _pc_norm(n)
        if not nn:
            continue
        if nn == qn:
            sc = 1.0
        elif qn in nn.split() or nn.startswith(qn):
            sc = 0.9 - min(0.3, (len(nn) - len(qn)) / 100)
        elif qn in nn:
            sc = 0.75
        else:
            sc = _difflib.SequenceMatcher(None, qn, nn).ratio() * 0.8
        if sc > score:
            best, score = obj, sc
    return best if score >= 0.6 else None


def _pc_custom_apps() -> dict:
    try:
        d = _json.loads((Path.home() / ".openjarvis" / "pc-apps.json").read_text(encoding="utf-8"))
        return {str(k): str(v) for k, v in d.items()} if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _pc_start(name: str) -> dict:
    custom = _pc_custom_apps()
    hit = _pc_best(name, list(custom.items())) if custom else None
    if hit:
        _pc_open(str(hit))
        return {"ok": True, "gestartet": name}
    lnk = _pc_best(name, [(p.stem, p) for p in _pc_shortcuts()])
    if lnk:
        _pc_open(str(lnk))
        return {"ok": True, "gestartet": lnk.stem}
    alias = PC_APP_ALIASES.get(_pc_norm(name))
    if alias:
        _pc_open(alias)
        return {"ok": True, "gestartet": name}
    return {"fehler": f"Kein Programm „{name}“ gefunden. Eigene Programme in ~/.openjarvis/pc-apps.json eintragen (Name: Pfad)."}


def _pc_procs() -> list[tuple[str, int]]:
    out = []
    for p in psutil.process_iter(["name", "pid", "username"]):
        try:
            n = (p.info.get("name") or "").rsplit(".", 1)[0]
            if n and p.info.get("username"):  # nur Programme des Nutzers, keine Systemdienste
                out.append((n, p.info["pid"]))
        except (psutil.Error, AttributeError):
            continue
    return out


def _pc_close(name: str) -> dict:
    qn = PC_PROC_ALIASES.get(_pc_norm(name)) or PC_APP_ALIASES.get(_pc_norm(name), name).rstrip(":")
    procs = _pc_procs()
    stem = _pc_best(qn, [(n, n) for n, _pid in procs])
    if not stem:
        return {"fehler": f"„{name}“ läuft gerade nicht."}
    if _pc_norm(str(stem)) in PC_NO_CLOSE:
        return {"fehler": f"„{stem}“ schließe ich nicht, das braucht Windows oder Jarvis selbst."}
    if os.name == "nt":
        r = _subprocess.run(["taskkill", "/IM", f"{stem}.exe"], capture_output=True, timeout=20, creationflags=0x08000000)
        if r.returncode != 0:  # manche Programme reagieren nicht auf "bitte schliessen"
            return {"fehler": f"„{stem}“ wollte sich nicht schließen (ungespeicherte Änderungen?)."}
    else:
        for n, pid in procs:
            if n == stem:
                try:
                    psutil.Process(pid).terminate()
                except psutil.Error:
                    pass
    return {"ok": True, "geschlossen": stem}


def _pc_list_apps() -> dict:
    if os.name == "nt":
        r = _subprocess.run(["tasklist", "/v", "/fo", "csv", "/nh"], capture_output=True, timeout=20, creationflags=0x08000000)
        rows = []
        for ln in r.stdout.decode("utf-8", "replace").splitlines():
            parts = [x.strip('"') for x in ln.split('","')]
            if len(parts) >= 9 and parts[-1] not in ("N/A", "Nicht zutreffend", "OleMainThreadWndName", ""):
                rows.append(f"{parts[0].rsplit('.', 1)[0]}: {parts[-1][:80]}")
        return {"fenster": sorted(set(rows))[:60]}
    return {"programme": sorted({n for n, _ in _pc_procs()})[:80]}


def _pc_roots() -> dict:
    h = Path.home()
    roots = {"desktop": h / "Desktop", "schreibtisch": h / "Desktop", "dokumente": h / "Documents", "downloads": h / "Downloads",
             "bilder": h / "Pictures", "fotos": h / "Pictures", "musik": h / "Music", "videos": h / "Videos", "home": h}
    for p in h.glob("OneDrive*"):
        roots.setdefault("onedrive", p)
        for sub, key in (("Desktop", "desktop"), ("Dokumente", "dokumente"), ("Documents", "dokumente"), ("Bilder", "bilder"),
                         ("Pictures", "bilder")):
            if (p / sub).is_dir():
                roots[key] = p / sub
    return roots


def _pc_find(name: str) -> Path | None:
    p = Path(os.path.expandvars(os.path.expanduser(name.strip().strip('"'))))
    if p.is_absolute() and p.exists():
        return p
    roots = _pc_roots()
    key = _pc_norm(name).replace("ordner ", "").replace("meine ", "").replace("mein ", "").strip()
    if key in roots and roots[key].exists():
        return roots[key]
    cands, seen = [], 0
    for r in dict.fromkeys(roots.values()):
        if not r.is_dir():
            continue
        base_depth = len(r.parts)
        for dirpath, dirnames, filenames in os.walk(r):
            dirnames[:] = [d for d in dirnames if not d.startswith((".", "$")) and d not in ("node_modules", "AppData", "__pycache__")]
            if len(Path(dirpath).parts) - base_depth >= 4:
                dirnames[:] = []
            for n in dirnames + filenames:
                cands.append((n.rsplit(".", 1)[0] if n in filenames else n, Path(dirpath) / n))
            seen += len(filenames) + len(dirnames)
            if seen > 40000:
                break
    return _pc_best(name, cands)


def _pc_media(action: str, steps: int = 0) -> dict:
    a = _pc_norm(action).replace(" ", "")
    vk = VK_MEDIA.get(a)
    if not vk:
        return {"fehler": f"Unbekannte Medien-Aktion „{action}“ (play, pause, next, prev, stop, mute, lauter, leiser)"}
    if os.name != "nt":
        return {"fehler": "Medientasten gehen nur unter Windows"}
    import ctypes  # noqa: PLC0415
    n = max(1, min(int(steps or (5 if a in ("lauter", "leiser") else 1)), 50))
    for _ in range(n):
        ctypes.windll.user32.keybd_event(vk, 0, 0, 0)
        ctypes.windll.user32.keybd_event(vk, 0, 2, 0)
    return {"ok": True}


def _pc_volume(percent: float) -> dict:
    if os.name != "nt":
        return {"fehler": "Lautstärke geht nur unter Windows"}
    import ctypes  # noqa: PLC0415
    pct = max(0, min(100, int(percent)))
    for _ in range(50):  # ganz leise, dann in 2-%-Schritten hoch
        ctypes.windll.user32.keybd_event(0xAE, 0, 0, 0)
        ctypes.windll.user32.keybd_event(0xAE, 0, 2, 0)
    for _ in range(pct // 2):
        ctypes.windll.user32.keybd_event(0xAF, 0, 0, 0)
        ctypes.windll.user32.keybd_event(0xAF, 0, 2, 0)
    return {"ok": True, "lautstaerke": pct}


# ---------------- PC: Musik im FXChainPlayer ----------------
# FXChainPlayer (github.com/akustikrausch/FXChainPlayer-Releases) spielt nur eigene Dateien/Streams durch seine
# Effektkette (EQ, VST3, Lautheit …). Darum: Lied auf YouTube suchen, nur den Ton mit yt-dlp holen (Zwischenspeicher
# ~/.openjarvis/musik-cache) und die Datei im FXChainPlayer öffnen. Spotify geht nicht (Kopierschutz, kein Eingang).
FX_CACHE = Path.home() / ".openjarvis" / "musik-cache"
FX_FORMATS = {"beste": "bestaudio[ext=m4a]/bestaudio",
              "gut": "bestaudio[ext=m4a][abr<=160]/bestaudio[abr<=160]/bestaudio[ext=m4a]/bestaudio",
              "spar": "worstaudio[ext=m4a]/worstaudio"}


def _fx_exe() -> str | None:
    """FXChainPlayer.exe finden: pc-apps.json, übliche Installationsordner, Startmenü-Verknüpfung."""
    for n, path in _pc_custom_apps().items():
        if "fxchain" in _pc_norm(n).replace(" ", "") and Path(path).exists():
            return path
    if os.name != "nt":
        app = Path("/Applications/FXChainPlayer.app/Contents/MacOS/FXChainPlayer")
        return str(app) if app.exists() else None
    for env in ("ProgramFiles", "ProgramW6432", "ProgramFiles(x86)", "LOCALAPPDATA"):
        base = os.environ.get(env)
        if not base:
            continue
        for sub in ("", "Programs"):
            for p in (Path(base) / sub).glob("FXChain*/FXChainPlayer*.exe"):
                if "unins" not in p.name.lower():
                    return str(p)
    for lnk in _pc_shortcuts():
        if lnk.suffix.lower() == ".lnk" and "fxchain" in lnk.stem.lower().replace(" ", ""):
            try:
                r = _subprocess.run(["powershell", "-NoProfile", "-Command",
                                     "(New-Object -ComObject WScript.Shell).CreateShortcut($args[0]).TargetPath", str(lnk)],
                                    capture_output=True, timeout=15, creationflags=0x08000000)
                t = r.stdout.decode("utf-8", "replace").strip()
                if t and Path(t).exists():
                    return t
            except (OSError, _subprocess.SubprocessError):
                pass
    return None


def _fx_ytdlp():
    try:
        import yt_dlp  # noqa: PLC0415
        return yt_dlp
    except ImportError:
        pass
    r = _subprocess.run([_sys.executable, "-m", "pip", "install", "--quiet", "--upgrade", "yt-dlp"], capture_output=True, timeout=120,
                        creationflags=0x08000000 if os.name == "nt" else 0)
    if r.returncode != 0:
        raise RuntimeError("yt-dlp ließ sich nicht installieren: " + r.stderr.decode("utf-8", "replace")[-200:])
    import importlib  # noqa: PLC0415
    importlib.invalidate_caches()
    import yt_dlp  # noqa: PLC0415
    return yt_dlp


def _fx_cache_trim(keep: int = 40, max_mb: int = 800) -> None:
    try:
        files = sorted((p for p in FX_CACHE.iterdir() if p.is_file()), key=lambda p: p.stat().st_mtime, reverse=True)
    except OSError:
        return
    total = 0
    for i, p in enumerate(files):
        total += p.stat().st_size
        if i >= keep or total > max_mb * 1024 * 1024:
            try:
                p.unlink()
            except OSError:
                pass


def _fx_fetch(query: str, quality: str) -> tuple[Path, str]:
    """Ton des ersten YouTube-Treffers holen (Link oder Suche). Gibt Datei und Titel zurück."""
    yt_dlp = _fx_ytdlp()
    FX_CACHE.mkdir(parents=True, exist_ok=True)
    src = query if _re.match(r"^https?://", query) else "ytsearch1:" + query
    opts = {"format": FX_FORMATS.get(quality, FX_FORMATS["beste"]), "outtmpl": str(FX_CACHE / f"%(id)s-{quality}.%(ext)s"),
            "noplaylist": True, "quiet": True, "no_warnings": True, "noprogress": True, "overwrites": False, "socket_timeout": 20}
    with yt_dlp.YoutubeDL(opts) as ydl:
        info = ydl.extract_info(src, download=True)
        if info and info.get("entries"):
            info = info["entries"][0] if info["entries"] else None
        if not info:
            raise RuntimeError(f"Auf YouTube nichts zu „{query}“ gefunden")
        f = Path(ydl.prepare_filename(info))
    if not f.exists():
        hits = sorted(FX_CACHE.glob(f"{info.get('id')}-{quality}.*"), key=lambda p: p.stat().st_mtime, reverse=True)
        if not hits:
            raise RuntimeError("Der Download hat keine Datei ergeben")
        f = hits[0]
    os.utime(f)
    _fx_cache_trim()
    return f, str(info.get("title") or query)


def _pc_fxchain(query: str, quality: str) -> dict:
    exe = _fx_exe()
    if not exe:
        raise RuntimeError("FXChainPlayer ist am PC nicht installiert oder nicht gefunden. Pfad in ~/.openjarvis/pc-apps.json "
                           "eintragen: {\"FXChainPlayer\": \"C:\\…\\FXChainPlayer.exe\"}")
    if not query:  # nur „Musik an“: Player starten bzw. weiterspielen
        _subprocess.Popen([exe], stdout=_subprocess.DEVNULL, stderr=_subprocess.DEVNULL)
        return {"ok": True, "dienst": "FXChainPlayer"}
    f, title = _fx_fetch(query, quality)
    _subprocess.Popen([exe, str(f)], stdout=_subprocess.DEVNULL, stderr=_subprocess.DEVNULL)
    return {"ok": True, "dienst": "FXChainPlayer", "titel": title, "qualitaet": quality, "datei": f.name}


def _pc_music(query: str, service: str, quality: str = "beste") -> dict:
    q = (query or "").strip()
    if service == "fxchain":
        try:
            return _pc_fxchain(q, quality)
        except Exception as exc:  # noqa: BLE001 - lieber im Browser abspielen als gar nicht
            if not q:
                return {"fehler": str(exc)[:300]}
            res = _pc_music(q, "youtube")
            return {**res, "hinweis": f"FXChainPlayer ging nicht ({str(exc)[:200]}), läuft stattdessen im Browser."}
    if not q:
        return _pc_media("play")
    if service == "youtube":
        try:
            r = httpx.get("https://www.youtube.com/results", params={"search_query": q}, timeout=10,
                          headers={"Accept-Language": "de-DE", "User-Agent": "Mozilla/5.0"})
            vid = _re.search(r'"videoId":"([\w-]{11})"', r.text)
        except httpx.HTTPError:
            vid = None
        _pc_open(f"https://www.youtube.com/watch?v={vid.group(1)}" if vid else
                 "https://www.youtube.com/results?search_query=" + _urlquote(q))
        return {"ok": True, "dienst": "YouTube", "direkt": bool(vid)}
    _pc_open("spotify:search:" + _urlquote(q))
    return {"ok": True, "dienst": "Spotify", "hinweis": "Spotify zeigt die Suche, ein Tipp auf den Treffer spielt ab"}


def _pc_scripts() -> list[Path]:
    try:
        PC_SCRIPT_DIR.mkdir(parents=True, exist_ok=True)
        return sorted(p for p in PC_SCRIPT_DIR.iterdir() if p.is_file() and p.suffix.lower() in PC_SCRIPT_EXT)
    except OSError:
        return []


def _pc_script(name: str) -> dict:
    p = _pc_best(name, [(x.stem, x) for x in _pc_scripts()])
    if not p:
        return {"fehler": f"Kein Skript „{name}“ in {PC_SCRIPT_DIR}"}
    ext = p.suffix.lower()
    cmd = {".ps1": ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(p)], ".bat": ["cmd.exe", "/c", str(p)],
           ".cmd": ["cmd.exe", "/c", str(p)], ".py": [_sys.executable, str(p)], ".sh": ["bash", str(p)]}[ext]
    try:
        r = _subprocess.run(cmd, capture_output=True, timeout=120, cwd=str(PC_SCRIPT_DIR),
                            creationflags=0x08000000 if os.name == "nt" else 0)
    except _subprocess.TimeoutExpired:
        return {"fehler": "Das Skript lief länger als 2 Minuten und wurde abgebrochen."}
    out = (r.stdout + r.stderr).decode("utf-8", "replace").strip()
    return {"ok": r.returncode == 0, "code": r.returncode, "ausgabe": out[-1500:], "skript": p.name}


def _pc_screen() -> dict:
    raw = b""
    try:
        from PIL import Image, ImageGrab  # noqa: PLC0415
        img = ImageGrab.grab(all_screens=True)
        img.thumbnail((1920, 1920), Image.LANCZOS)
        buf = io.BytesIO()
        img.convert("RGB").save(buf, "JPEG", quality=72)
        raw = buf.getvalue()
    except Exception:  # noqa: BLE001
        if os.name == "nt":
            tmp = Path(os.environ.get("TEMP", str(Path.home()))) / "jarvis-screen.jpg"
            ps = ("Add-Type -AssemblyName System.Windows.Forms,System.Drawing;"
                  "$b=[System.Windows.Forms.SystemInformation]::VirtualScreen;"
                  "$i=New-Object System.Drawing.Bitmap $b.Width,$b.Height;$g=[System.Drawing.Graphics]::FromImage($i);"
                  "$g.CopyFromScreen($b.Left,$b.Top,0,0,$i.Size);"
                  f"$i.Save('{tmp}',[System.Drawing.Imaging.ImageFormat]::Jpeg)")
            _subprocess.run(["powershell.exe", "-NoProfile", "-Command", ps], capture_output=True, timeout=30, creationflags=0x08000000)
            try:
                raw = tmp.read_bytes()
                tmp.unlink()
            except OSError:
                raw = b""
    if not raw:
        return {"fehler": "Bildschirmfoto ging nicht (Pillow fehlt?)"}
    return {"ok": True, "bild": base64.b64encode(raw).decode(), "mime": "image/jpeg"}


def _pc_show(ziel: str) -> dict:
    p = _pc_find(ziel)
    if not p:
        return {"fehler": f"„{ziel}“ habe ich in Desktop, Dokumente, Downloads, Bilder, Musik, Videos und OneDrive nicht gefunden."}
    if p.is_dir():
        rows = []
        try:
            for e in sorted(p.iterdir(), key=lambda e: (not e.is_dir(), e.name.lower()))[:300]:
                if e.name.startswith((".", "$")) or e.name.lower() in ("desktop.ini", "thumbs.db"):
                    continue
                try:
                    rows.append({"name": e.name, "dir": e.is_dir(), "size": 0 if e.is_dir() else e.stat().st_size, "pfad": str(e)})
                except OSError:
                    pass
        except OSError as exc:
            return {"fehler": f"Ordner nicht lesbar: {exc}"}
        return {"ordner": str(p), "eintraege": rows}
    size = p.stat().st_size
    if size > 8 * 1024 * 1024:
        return {"fehler": f"„{p.name}“ ist {size / 1024**2:.0f} MB groß, zum Anzeigen höchstens 8 MB. Sag „öffne {p.stem}“, dann öffne ich sie am PC."}
    if p.suffix.lower() in BLOCK_EXT:
        return {"fehler": f"„{p.name}“ ist ein Programm, das zeige ich nicht an."}
    import mimetypes  # noqa: PLC0415
    return {"name": p.name, "pfad": str(p), "mime": mimetypes.guess_type(p.name)[0] or "", "daten": base64.b64encode(p.read_bytes()).decode()}


def _pc_lock() -> dict:
    if os.name != "nt":
        return {"fehler": "Sperren geht nur unter Windows"}
    import ctypes  # noqa: PLC0415
    ctypes.windll.user32.LockWorkStation()
    return {"ok": True}


def _pc_do(action: str, a: dict) -> dict:
    if action == "start":
        return _pc_start(str(a.get("name", "")))
    if action == "close":
        return _pc_close(str(a.get("name", "")))
    if action == "apps":
        return _pc_list_apps()
    if action == "open":
        p = _pc_find(str(a.get("ziel", "")))
        if not p:
            return {"fehler": f"„{a.get('ziel')}“ habe ich in Desktop, Dokumente, Downloads, Bilder, Musik, Videos und OneDrive nicht gefunden."}
        _pc_open(str(p))
        return {"ok": True, "geoeffnet": str(p)}
    if action == "show":  # Anzeige-Fenster: Datei als Daten zurück, Ordner als Liste (nichts wird geöffnet)
        return _pc_show(str(a.get("ziel", "")))
    if action == "url":
        u = str(a.get("url", ""))
        if not _re.match(r"^https?://", u):
            return {"fehler": "Nur http(s)-Links"}
        _pc_open(u)
        return {"ok": True}
    if action == "media":
        return _pc_media(str(a.get("aktion", "")), int(a.get("schritte") or 0))
    if action == "volume":
        return _pc_volume(float(a.get("prozent", 30)))
    if action == "music":
        return _pc_music(str(a.get("suche", "")), str(a.get("dienst", "spotify")), str(a.get("qualitaet", "beste")))
    if action == "scripts":
        return {"skripte": [p.name for p in _pc_scripts()], "ordner": str(PC_SCRIPT_DIR)}
    if action == "script":
        return _pc_script(str(a.get("name", "")))
    if action == "screen":
        return _pc_screen()
    if action == "lock":
        return _pc_lock()
    if action == "status":
        vm = psutil.virtual_memory()
        top = sorted(((p.info["name"], p.info["memory_info"].rss) for p in psutil.process_iter(["name", "memory_info"])
                      if p.info.get("memory_info")), key=lambda x: -x[1])[:5]
        bat = psutil.sensors_battery() if hasattr(psutil, "sensors_battery") else None
        return {"cpu": psutil.cpu_percent(0.3), "ram": vm.percent, "ram_frei_gb": round(vm.available / 1024**3, 1),
                "akku": round(bat.percent) if bat else None, "groesste": [f"{n} {round(m / 1024**2)} MB" for n, m in top]}
    if action == "restart":
        threading.Timer(1.0, _restart_self).start()
        return {"ok": True}
    return {"fehler": f"Unbekannte PC-Aktion {action}"}


@app.post("/local/pc")
async def local_pc(request: Request):
    if (err := _local_only(request)):
        return err
    try:
        d = await request.json()
    except Exception:  # noqa: BLE001
        return JSONResponse({"fehler": "Kein gueltiges JSON"}, status_code=400)
    try:
        res = await asyncio.to_thread(_pc_do, str(d.get("action", "")), d.get("args") if isinstance(d.get("args"), dict) else {})
    except Exception as exc:  # noqa: BLE001
        res = {"fehler": str(exc)[:300]}
    return JSONResponse(res)


# ---------------- Werkzeuge: Jarvis ----------------
_CLIENT_KEYS = ("weltblick", "scan3d", "plugin_page", "plugin_name", "listen", "voice_enroll", "briefing", "show", "d3")


@_tool("befehl", "Einen Jarvis-Befehl so ausführen, als hätte der Nutzer ihn gesagt (Text): Notizen und Aufgaben, Mails lesen oder "
                 "beantworten, Termine eintragen oder löschen, Nachrichten, Systeme prüfen, Weltblick, Vorschläge, GitHub, "
                 "selbst gebaute Funktionen, 'Merke dir …', 'Was weißt du über …'. Kritisches fragt Jarvis selbst nach.",
       {"text": ("text", True, "der Befehl, z. B. 'Neue Aufgabe: Steuer bis Freitag'")}, "normal")
async def _t_befehl(a, ctx):
    r = await phase2_intent(a["text"], ctx.get("dev", "?"))
    if not r or not r.get("handled"):
        return {"fehler": "Dafür gibt es keinen festen Befehl. Nimm ein anderes Werkzeug oder antworte selbst."}
    if r.get("confirm"):
        return {"_confirm": r}
    if r.get("briefing"):
        return {"ergebnis": await _briefing_text()}
    out = {"ergebnis": r.get("say") or r.get("display") or "erledigt"}
    cl = {k: r[k] for k in _CLIENT_KEYS if k in r}
    if cl:
        out["_client"] = cl
    return out


@_tool("designer3d", "3D-Designer: 3D-Modelle bearbeiten oder drucken, auch ohne geöffneten Designer (letztes/ausgewähltes Modell "
                     "oder per Name). aktion ist ein deutscher Befehl wie 'welche modelle habe ich', 'nimm den anhänger', "
                     "'lade den g-code herunter', 'nimm petg', 'nenn es Halter', "
                     "'dreh es um 90 grad', 'mach es 50 mm hoch', 'schneide es in der mitte mit zapfen', 'schreib Sven drauf', "
                     "'bohr ein 5 mm loch', 'reparieren', 'vereinfachen', 'sockel', 'beste lage', 'zerlegen', 'prüfen', "
                     "'neuer schlüsselanhänger mit text Sven', 'erstelle den g-code mit petg und stützen', 'rückgängig'.",
       {"aktion": ("text", True, "der Befehl auf Deutsch")}, "normal")
async def _t_designer3d(a, ctx):
    txt = str(a.get("aktion") or "")
    if not _D3_WORDS.search(txt.lower()):
        txt = "Modell: " + txt   # Werkzeug ist immer fürs Modell gemeint
    r = await _d3_voice(txt, ctx.get("dev", "?"))
    if not r:
        return {"fehler": "Diesen Designer-Befehl verstehe ich nicht. Beispiele: drehen, skalieren, schneiden, Text, Loch, reparieren, G-Code."}
    return {"ergebnis": r.get("say"), "_client": {"d3": r.get("d3")}}


def _iso_ts(s: str) -> float | None:
    try:
        d = _dt.datetime.fromisoformat(str(s).strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    if d.tzinfo is None:
        d = d.replace(tzinfo=_tz())
    return d.timestamp()


@_tool("timer", "Timer stellen", {"sekunden": ("zahl", True, ""), "name": ("text", False, "")}, "normal")
async def _t_timer(a, ctx):
    if not 1 <= a["sekunden"] <= 7 * 86400:
        return {"fehler": "Dauer zwischen 1 Sekunde und 7 Tagen"}
    it = _item_new("timer", time.time() + a["sekunden"], a.get("name", "")[:60], ctx.get("dev", "?"))
    return {"ok": True, "id": it["id"], "laeuft_bis": _dt.datetime.fromtimestamp(it["due"], _tz()).strftime("%H:%M:%S")}


@_tool("wecker", "Wecker stellen", {"zeit": ("text", True, "ISO, z. B. 2026-12-09T06:30")}, "normal")
async def _t_wecker(a, ctx):
    ts = _iso_ts(a["zeit"])
    if not ts or ts < time.time():
        return {"fehler": "Zeit ungültig oder vorbei"}
    it = _item_new("alarm", ts, "", ctx.get("dev", "?"))
    return {"ok": True, "id": it["id"]}


@_tool("erinnerung", "Erinnerung stellen (kommt auch als Push aufs Handy)", {"zeit": ("text", True, "ISO"), "text": ("text", True, "")}, "normal")
async def _t_erinnerung(a, ctx):
    ts = _iso_ts(a["zeit"])
    if not ts or ts < time.time():
        return {"fehler": "Zeit ungültig oder vorbei"}
    it = _item_new("reminder", ts, a["text"][:200], ctx.get("dev", "?"))
    return {"ok": True, "id": it["id"]}


@_tool("termine", "Termine aus allen Kalendern lesen", {"tage": ("ganz", False, "wie viele Tage ab heute, Standard 7"),
                                                       "ab": ("text", False, "Startdatum ISO, Standard heute")}, "lesen")
async def _t_termine(a, ctx):
    start = _dt.datetime.now(_tz()).replace(hour=0, minute=0, second=0, microsecond=0)
    if a.get("ab"):
        ts = _iso_ts(a["ab"])
        if ts:
            start = _dt.datetime.fromtimestamp(ts, _tz())
    evs, errs = await calendar_range(start, start + _dt.timedelta(days=max(1, min(int(a.get("tage") or 7), 90))))
    return {"termine": [{k: e.get(k) for k in ("title", "start", "end", "cal", "location", "allday")} for e in evs[:60]], "fehler": errs}


@_tool("gedaechtnis", "Im Gedächtnis suchen (eigene Daten: Gespräche, Notizen, Dokumente, Mails), mit Quellen", {"frage": ("text", True, "")}, "lesen")
async def _t_gedaechtnis(a, ctx):
    text, hits = await mem_context_hits(a["frage"])
    return {"wissen": text[:6000] or "nichts Passendes gefunden", "treffer": len(hits or [])}


@_tool("merken", "Etwas dauerhaft ins Gedächtnis schreiben (Fakt, Vorliebe, Entscheidung, Plan)",
       {"text": ("text", True, "ganzer Satz"), "art": ("text", False, "fakt|vorliebe|person|projekt|plan")}, "normal")
async def _t_merken(a, ctx):
    art = a.get("art") if a.get("art") in FACT_KINDS else "fakt"
    fid = fact_add(a["text"], kind=art, source="gespräch", status="ok")
    if art == "vorliebe" and ctx.get("person"):
        prefs = _kv_get("person_prefs", {}) or {}
        prefs[ctx["person"]] = ([x for x in (prefs.get(ctx["person"]) or []) if x != a["text"]] + [a["text"]])[-40:]
        _kv_set("person_prefs", prefs)
    return {"ok": bool(fid), "id": fid}


@_tool("websuche", "Im Internet suchen und zusammenfassen (mit Quellen)", {"frage": ("text", True, "")}, "lesen")
async def _t_websuche(a, ctx):
    r = await web_search(a["frage"])
    return r or {"fehler": "Websuche nicht möglich (keine KI mit Suche erreichbar)"}


@_tool("home_assistant", "Smart Home: Licht, Heizung, Rollläden, Schlösser, Steckdosen, Szenen, Sensoren, Automationen. "
                         "Den Auftrag als ganzen Satz übergeben; Schlösser und Heizung fragt Jarvis selbst nach.",
       {"auftrag": ("text", True, "")}, "normal", group="Smart Home")
async def _t_ha(a, ctx):
    if not _ha_ready():
        return {"fehler": "Home Assistant ist nicht eingerichtet"}
    r = await ha_agent(a["auftrag"], [], ctx.get("dev", "?"))
    if r.get("confirm"):
        return {"_confirm": {"handled": True, **r}}
    return {"ergebnis": r.get("say", "")}


@_tool("routine", "Eine Routine ausführen (mehrere Aktionen nacheinander)", {"name": ("text", True, "")}, "normal")
async def _t_routine(a, ctx):
    rt = _routine_find(a["name"])
    if not rt:
        return {"fehler": f"Keine Routine „{a['name']}“. Vorhanden: {', '.join(r['name'] for r in _routines()) or 'keine'}"}
    r = await routine_run(rt, ctx)
    return {"ergebnis": r.get("say", ""), **({"_confirm": r} if r.get("confirm") else {})}


@_tool("systemstatus", "Zustand von Server, PC, überwachten Websites und App-Systemen", {}, "lesen")
async def _t_status(a, ctx):
    out = {}
    try:
        out["server"] = _json.loads((await stats()).body)
    except Exception:  # noqa: BLE001
        pass
    for dev, v in _devices.items():
        if v.get("mode") == "pc" and v.get("stats") and time.time() - v.get("stats_ts", 0) < 600:
            out.setdefault("pcs", {})[_dev_name(dev)] = v["stats"]
    try:
        out["systeme"] = [{"name": g["name"], "gestoert": g["bad"], "gesamt": g["total"]} for g in _sys_overview()["groups"] if g["total"]]
    except Exception:  # noqa: BLE001
        pass
    if _sites_state:
        out["websites_gestoert"] = [u for u, st in _sites_state.items() if not st.get("ok", True)]
    return out


@_tool("dienst_neustarten", "Einen Jarvis-Dienst neu starten: jarvis (Server-HUD), weltblick, pc (Jarvis am PC)",
       {"name": ("text", True, "jarvis|weltblick|pc")}, "kritisch")
async def _t_restart(a, ctx):
    n = _pc_norm(a["name"])
    if n.startswith("pc"):
        return await pc_call(ctx.get("dev", "?"), "restart", {})
    if n.startswith("welt"):
        killed = 0
        for p in psutil.process_iter(["cmdline"]):
            try:
                if any("vite.js" in str(x) for x in (p.info.get("cmdline") or [])):
                    p.terminate()
                    killed += 1
            except psutil.Error:
                continue
        return {"ok": bool(killed), "hinweis": "startet in etwa 10 Sekunden neu" if killed else "Weltblick lief nicht"}
    if n in ("jarvis", "hud", "server"):
        if PREFS_UPSTREAM:
            return {"fehler": "Nur auf dem Server"}
        threading.Timer(2.0, lambda: os._exit(0)).start()  # start.sh startet das HUD selbst neu
        return {"ok": True, "hinweis": "Jarvis ist in etwa 5 Sekunden wieder da"}
    return {"fehler": "Unbekannter Dienst. Möglich: jarvis, weltblick, pc"}


@_tool("gespraech_zusammenfassen", "Das Gespräch der letzten Stunden zusammenfassen", {"stunden": ("zahl", False, "Standard 6")}, "lesen")
async def _t_conv_sum(a, ctx):
    return {"zusammenfassung": await _conv_summary_text(ctx.get("dev", "?"), float(a.get("stunden") or 6))}


# ---------------- Werkzeuge: PC ----------------
def _pc_tool(name, desc, params, risk, action, ask=None):
    async def fn(a, ctx, _act=action):
        if _act == "music":
            a = _music_args(a)
            return await pc_call(ctx.get("dev", "?"), _act, a, timeout=150 if a["dienst"] == "fxchain" else 25)
        return await pc_call(ctx.get("dev", "?"), _act, a, timeout=40 if _act in ("script", "screen") else 25)
    _tool(name, desc, params, risk, "pc", group="PC")(fn)
    if ask:
        TOOLS[name]["ask"] = ask


_pc_tool("pc_starten", "Programm am PC starten (Name wie im Startmenü, z. B. Spotify, Word, Rechner)", {"name": ("text", True, "")}, "normal", "start")
_pc_tool("pc_schliessen", "Programm am PC schließen", {"name": ("text", True, "")}, "kritisch", "close",
         ask=lambda a: f"das Programm „{a.get('name')}“ am PC schließen")
_pc_tool("pc_programme", "Offene Programme und Fenster am PC auflisten", {}, "lesen", "apps")
_pc_tool("pc_oeffnen", "Datei oder Ordner am PC öffnen (Name oder Pfad, z. B. 'Downloads', 'Steuer 2025.pdf')", {"ziel": ("text", True, "")}, "normal", "open")
_pc_tool("pc_link", "Webseite am PC im Browser öffnen", {"url": ("text", True, "")}, "normal", "url")
_pc_tool("pc_medien", "Medien am PC steuern: play, pause, next, prev, stop, mute, lauter, leiser", {"aktion": ("text", True, ""),
         "schritte": ("ganz", False, "bei lauter/leiser, je 2 %")}, "normal", "media")
_pc_tool("pc_lautstaerke", "Lautstärke am PC auf Prozent setzen", {"prozent": ("zahl", True, "")}, "normal", "volume")
_pc_tool("pc_musik", "Musik am PC abspielen (Suche nach Lied, Künstler, Playlist). dienst: spotify, youtube oder fxchain (YouTube-Lied im FXChainPlayer); leer = Einstellung",
         {"suche": ("text", False, ""), "dienst": ("text", False, "")}, "normal", "music")
_pc_tool("pc_skripte", "Eigene Skripte am PC auflisten", {}, "lesen", "scripts")
_pc_tool("pc_skript", "Eigenes Skript am PC ausführen (aus dem Ordner .openjarvis/skripte)", {"name": ("text", True, "")}, "kritisch", "script",
         ask=lambda a: f"das Skript „{a.get('name')}“ am PC ausführen")
_pc_tool("pc_status", "CPU, RAM, Akku und größte Programme am PC", {}, "lesen", "status")
_pc_tool("pc_sperren", "PC sperren (Anmeldebildschirm)", {}, "normal", "lock")


@_tool("pc_bildschirm", "Bildschirm am PC erfassen und beschreiben oder zusammenfassen; frage = worauf achten",
       {"frage": ("text", False, "")}, "normal", "pc", group="PC")
async def _t_screen(a, ctx):
    r = await pc_call(ctx.get("dev", "?"), "screen", {}, timeout=40)
    if r.get("fehler") or not r.get("bild"):
        return {"fehler": r.get("fehler") or "kein Bild"}
    prompt = ("Das ist ein Bildschirmfoto vom PC des Nutzers. Beschreibe auf Deutsch knapp, was zu sehen ist "
              "(Programme, Fenster, wichtige Inhalte) und fasse Text darauf zusammen. ")
    if a.get("frage"):
        prompt += "Achte besonders auf: " + a["frage"]
    text, how = await vision_describe(base64.b64decode(r["bild"]), r.get("mime", "image/jpeg"), prompt, max_tokens=900)
    return {"bildschirm": text or "Das Bild konnte keine KI lesen.", "von": how}


# ---------------- Einstellungen per Sprache ----------------
# Das HUD schickt bei jeder Anfrage seine Einstellungen mit (Name, Art, Wert, Auswahl). Jarvis findet die passende
# Einstellung, prueft den Wert und schickt den Auftrag zurueck an genau dieses Geraet (client "set").
# Werkzeug-Einstellungen (Tonfall, Musik …) liegen auf dem Server und werden hier direkt gespeichert.
_hud_cat: dict[str, list] = {}
_COLOR_NAMES = {
    "rot": "#ff4d4d", "hellrot": "#f87171", "dunkelrot": "#b91c1c", "orange": "#fb923c", "gelb": "#facc15", "gold": "#fbbf24",
    "gruen": "#4ade80", "hellgruen": "#86efac", "dunkelgruen": "#16a34a", "tuerkis": "#2dd4bf", "cyan": "#22d3ee",
    "blau": "#3b82f6", "hellblau": "#7dd3fc", "dunkelblau": "#1e40af", "violett": "#a78bfa", "lila": "#a855f7",
    "pink": "#f472b6", "magenta": "#e879f9", "rosa": "#f9a8d4", "weiss": "#e2e8f0", "grau": "#94a3b8", "silber": "#cbd5e1",
    "schwarz": "#0f172a", "braun": "#a16207", "mint": "#6ee7b7", "eisblau": "#a5f3fc",
}
_SET_STOP = {"die", "der", "das", "den", "dem", "des", "ein", "eine", "fuer", "von", "vom", "im", "in", "am", "an", "auf", "zu", "bei",
             "mit", "und", "wenn", "farbe", "einstellung", "jarvis", "hud", "bitte", "mal", "kreis", "status"}
def _as_cat() -> list:
    return [("as:agent", "Werkzeuge: Werkzeuge im Gespräch benutzen", "bool", None),
            ("as:tone", "Werkzeuge: Tonfall", "sel", [["auto", "Automatisch"]] + [[k, k.capitalize()] for k in TONES]),
            ("as:steps", "Werkzeuge: Höchstens Werkzeuge je Anfrage", "num", (1, 12)),
            ("as:music", "Werkzeuge: Musik am PC über", "sel", MUSIC_SERVICES),
            ("as:fx_quality", "Werkzeuge: Qualität im FXChainPlayer", "sel", FX_QUALITIES),
            ("as:voice_id", "Werkzeuge: Sprecher an der Stimme erkennen", "bool", None),
            ("as:summary", "Werkzeuge: Lange Gespräche zusammenfassen", "bool", None)]


def _client_merge(client: dict, add: dict) -> None:
    """Auftraege ans Geraet sammeln; mehrere Einstellungen in einer Antwort gehen nicht verloren."""
    for k, v in add.items():
        if k == "set" and isinstance(v, list):
            client["set"] = (client.get("set") or []) + v
        else:
            client[k] = v


def _hud_cat_store(dev: str, cat) -> None:
    if not isinstance(cat, list):
        return
    out = []
    for it in cat[:400]:
        if isinstance(it, dict) and isinstance(it.get("k"), str) and isinstance(it.get("n"), str) and it.get("t") in ("bool", "num", "sel", "color", "text"):
            o = it.get("o") if isinstance(it.get("o"), list) else None
            out.append({"k": it["k"][:80], "n": it["n"][:120], "t": it["t"], "v": it.get("v"),
                        "o": [[str(x[0])[:60], str(x[1])[:80]] for x in (o or [])[:60] if isinstance(x, list) and len(x) == 2] or None,
                        "min": it.get("min"), "max": it.get("max")})
    _hud_cat[dev] = out


def _set_catalog(dev: str) -> list[dict]:
    s = _as_settings()
    srv = [{"k": k, "n": n, "t": t, "v": s.get(k[3:]), "o": o if t == "sel" else None,
            "min": o[0] if t == "num" else None, "max": o[1] if t == "num" else None} for k, n, t, o in _as_cat()]
    return list(_hud_cat.get(dev) or []) + srv


def _set_words(s: str) -> list[str]:
    return [w for w in _pc_norm(s).split() if w not in _SET_STOP]


def _set_find(name: str, cat: list[dict]) -> tuple[dict | None, list[dict]]:
    """Beste Einstellung zum Namen; bei Gleichstand oder schwachem Treffer None + Kandidaten."""
    qn = _pc_norm(name)
    for it in cat:
        if _pc_norm(it["n"]) == qn or it["k"] == name:
            return it, []
    qw = _set_words(name)
    raw = not qw  # nur Fuellwoerter wie "Farbe": dann mit allen Woertern vergleichen
    qw = qw or qn.split()
    if not qw:
        return None, []
    scored = []
    for it in cat:
        nn = it["n"].replace("„", " ").replace("“", " ")
        nw = _pc_norm(nn).split() if raw else _set_words(nn)
        hit = 0.0
        for w in qw:
            if w in nw:
                hit += 1
            elif any(len(w) >= 4 and (x.startswith(w[:max(4, len(w) - 2)]) or w.startswith(x[:max(4, len(x) - 2)])) for x in nw if len(x) >= 4):
                hit += 0.8
        if hit:
            scored.append((hit / len(qw) - 0.01 * max(0, len(nw) - len(qw)), it))
    scored.sort(key=lambda x: -x[0])
    if not scored:
        return None, []
    best = scored[0]
    if best[0] >= 0.6 and (len(scored) == 1 or best[0] - scored[1][0] >= 0.15):
        return best[1], []
    return None, [x[1] for x in scored[:8]]


def _set_value(it: dict, wert: str):
    """Gesprochenen Wert in den passenden Typ bringen. Gibt (wert, fehler) zurueck."""
    w = _pc_norm(wert)
    t = it["t"]
    if t == "bool":
        if w in ("umschalten", "wechseln", "toggle"):
            return not bool(it.get("v")), ""
        if _re.search(r"\b(aus|ausschalten|nein|false|0|deaktivier\w*|abschalten|ab|stopp|ausblenden|verstecken|weg|entfernen)\b", w):
            return False, ""
        if _re.search(r"\b(an|ein|einschalten|ja|true|1|aktivier\w*|anschalten|einblenden|zeigen|anzeigen|sichtbar)\b", w):
            return True, ""
        return None, "Bitte an oder aus."
    if t == "num":
        m = _re.search(r"-?\d+(?:[.,]\d+)?", str(wert))
        if not m:
            return None, "Bitte eine Zahl."
        v = float(m.group(0).replace(",", "."))
        lo, hi = it.get("min"), it.get("max")
        if isinstance(hi, (int, float)) and hi <= 2 and v > hi and ("prozent" in w or "%" in str(wert) or v > 2):
            v = v / 100
        if isinstance(lo, (int, float)):
            v = max(float(lo), v)
        if isinstance(hi, (int, float)):
            v = min(float(hi), v)
        return (int(v) if v == int(v) else round(v, 3)), ""
    if t == "sel":
        opts = it.get("o") or []
        for val, lab in opts:
            if w in (_pc_norm(val), _pc_norm(lab)):
                return val, ""
        b = _pc_best(wert, [(lab, val) for val, lab in opts] + [(val, val) for val, _l in opts])
        if b is not None:
            return b, ""
        return None, "Möglich: " + ", ".join(lab for _v, lab in opts[:20])
    if t == "color":
        if w in ("standard", "normal", "zuruecksetzen", "zurueck", "default", "original"):
            return "", ""
        m = _re.search(r"#?([0-9a-fA-F]{6})\b", str(wert))
        if m:
            return "#" + m.group(1).lower(), ""
        for k in sorted(_COLOR_NAMES, key=len, reverse=True):
            if k in w.replace(" ", ""):
                return _COLOR_NAMES[k], ""
        return None, "Farbe unbekannt. Möglich: " + ", ".join(_COLOR_NAMES) + " oder #RRGGBB."
    return str(wert).strip()[:120], ""


def _set_show(it: dict, v) -> str:
    if it["t"] == "bool":
        return "an" if v else "aus"
    if it["t"] == "sel":
        return next((lab for val, lab in it.get("o") or [] if val == v), str(v))
    if it["t"] == "color" and v == "":
        return "Standard"
    return str(v)


@_tool("einstellungen", "Alle Einstellungen dieses Geräts und von Jarvis auflisten (Name, aktueller Wert, Auswahl). "
       "Nutzen, wenn unklar ist, wie eine Einstellung heißt.", {"suche": ("text", False, "Stichwort, z. B. Farbe, Wachwort, Kachel")}, "lesen")
async def _t_einstellungen(a, ctx):
    cat = _set_catalog(ctx.get("dev", "?"))
    if a.get("suche"):
        q = _set_words(a["suche"]) or _pc_norm(a["suche"]).split()
        cat = [it for it in cat if any(w[:5] in _pc_norm(it["n"]) for w in q)] or cat
    rows = []
    for it in cat[:150]:
        extra = (" (" + "/".join(lab for _v, lab in (it.get("o") or [])[:12]) + ")") if it["t"] == "sel" else \
                (f" ({it.get('min')}–{it.get('max')})" if it["t"] == "num" and it.get("max") is not None else "")
        rows.append(f"{it['n']} = {_set_show(it, it.get('v'))}{extra}")
    if not _hud_cat.get(ctx.get("dev", "?")):
        rows.append("(Die Geräte-Einstellungen fehlen: Das HUD auf diesem Gerät ist zu alt oder hat sie nicht geschickt.)")
    return {"einstellungen": rows}


@_tool("einstellung", "Eine Einstellung ändern: Farben (auch Status-Farben des Jarvis-Kreises, z. B. 'Keine Verbindung' = rot), "
       "Aussehen, Kacheln ein/aus, Stimme, Wachwort, Töne, Wetter, Anzeige, Werkzeuge, Tonfall … "
       "name = wie die Einstellung heißt (ungefähr reicht), wert = neuer Wert (an/aus, Zahl, Farbe wie 'rot' oder '#ff0000', "
       "Auswahl, 'standard' setzt Farben zurück). Mehrere Änderungen = mehrere Aufrufe.",
       {"name": ("text", True, "z. B. 'Status-Farbe Keine Verbindung', 'Akzentfarbe', 'Soundeffekte'"), "wert": ("text", True, "")}, "normal")
async def _t_einstellung(a, ctx):
    dev = ctx.get("dev", "?")
    cat = _set_catalog(dev)
    it, cands = _set_find(a["name"], cat)
    if not it:
        if cands:
            return {"fehler": "Nicht eindeutig. Meintest du: " + "; ".join(c["n"] for c in cands) + "? Nimm den genauen Namen."}
        return {"fehler": "Diese Einstellung gibt es nicht. Ruf 'einstellungen' auf, um die Namen zu sehen."}
    v, err = _set_value(it, a["wert"])
    if err:
        return {"fehler": f"„{it['n']}“: {err}"}
    if it["k"].startswith("as:"):
        s = _as_settings()
        s[it["k"][3:]] = v
        _kv_set("assist_settings", s)
        return {"ok": True, "einstellung": it["n"], "neu": _set_show(it, v)}
    it["v"] = v
    return {"ok": True, "einstellung": it["n"], "neu": _set_show(it, v), "_client": {"set": [{"k": it["k"], "v": v}]}}


# ---------------- Routinen ----------------
ROUTINE_DEFAULTS = [
    {"name": "Guten Morgen", "phrases": ["guten morgen"], "steps": ["Briefing"], "on": True},
    {"name": "Gute Nacht", "phrases": ["gute nacht"], "steps": ["Welche Termine habe ich morgen?"], "on": True},
]


def _routines() -> list[dict]:
    lst = _kv_get("routines")
    if lst is None:
        lst = ROUTINE_DEFAULTS
    return [r for r in lst if isinstance(r, dict) and r.get("name")]


def _routine_find(name: str) -> dict | None:
    return _pc_best(name, [(r["name"], r) for r in _routines()])


def _routine_match(text: str) -> dict | None:
    t = _pc_norm(_re.sub(r"^\s*jarvis[\s,]*", "", text, flags=_re.I)).strip()
    t = _re.sub(r"\s*(jarvis|sir)$", "", t).strip()
    for r in _routines():
        if not r.get("on", True):
            continue
        for p in r.get("phrases") or []:
            if _pc_norm(p) and t == _pc_norm(p):
                return r
    return None


def _routine_split(s: str) -> list[str]:
    parts = _re.split(r"\s*(?:;|,|\n|\bund dann\b|\bdanach\b|\banschließend\b|\bdann\b)\s*", s)
    return [p.strip(" .") for p in parts if p.strip(" .")][:15]


async def _briefing_text(weather: str = "") -> str:
    data = await briefing_data(weather)
    res = await ai_chat([{"role": "system", "content": f"Du bist J.A.R.V.I.S. Deutsch, siezen, Anrede '{USER_TITLE}'. Sprich ein kurzes "
                          "Briefing zum Vorlesen, 80 bis 160 Wörter, fließender Text ohne Listen und Markdown. Bereiche ohne Daten weglassen."},
                         {"role": "user", "content": _json.dumps(data, ensure_ascii=False)}], max_tokens=600, temperature=0.6, timeout=60)
    text = " ".join((res.get("text") or "").split())
    if text:
        _kv_set("briefing_day", _dt.datetime.now(_tz()).date().isoformat())
        return text
    parts = [f"Heute ist {data['datum'][:-6]}."]
    if data.get("wetter"):
        parts.append(f"Wetter: {data['wetter']}.")
    parts.append(f"Termine: {'; '.join(data['termine_heute'])}." if data.get("termine_heute") else "Keine Termine heute.")
    if data.get("aufgaben"):
        parts.append(f"Aufgaben: {'; '.join(data['aufgaben'][:5])}.")
    return " ".join(parts)


async def routine_run(rt: dict, ctx: dict) -> dict:
    """Schritte nacheinander: erst als fester Jarvis-Befehl, sonst ueber den Werkzeug-Agenten (z. B. PC, Musik)."""
    dev = ctx.get("dev", "?")
    says, client, confirm = [], {}, None
    for step in (rt.get("steps") or [])[:15]:
        low = _pc_norm(step)
        try:
            if low in ("briefing", "morgen briefing", "lagebericht"):
                says.append(await _briefing_text())
                continue
            if low in ("wetter", "wie ist das wetter"):
                says.append(await _wx_brief() or "Kein Wetter verfügbar.")
                continue
            r = await phase2_intent(step, dev)
            if r and r.get("handled"):
                if r.get("confirm") and not confirm:
                    confirm = r
                    continue
                if r.get("briefing"):
                    says.append(await _briefing_text())
                    continue
                if r.get("say"):
                    says.append(r["say"])
                client.update({k: r[k] for k in _CLIENT_KEYS if k in r and k != "listen"})
                continue
            a = await agent_collect([{"role": "user", "content": step}], {**ctx, "origin": "routine"})
            if a.get("confirm") and not confirm:
                confirm = {"handled": True, **a}
            elif a.get("text"):
                says.append(a["text"])
            _client_merge(client, a.get("client") or {})
        except Exception as exc:  # noqa: BLE001
            says.append(f"„{step}“ ging nicht: {str(exc)[:100]}")
    _tool_log({**ctx, "origin": "routine"}, "routine:" + rt["name"], {"schritte": len(rt.get("steps") or [])}, "normal", "ok", " | ".join(says)[:1500])
    say = " ".join(s for s in says if s).strip() or f"Routine „{rt['name']}“ erledigt, {USER_TITLE}."
    if confirm:
        return {**confirm, "say": (say + " " + confirm.get("say", "")).strip(), "display": (say + "\n\n" + (confirm.get("display") or confirm.get("say", ""))).strip(), **client}
    return {"handled": True, "say": say, "display": say, **client}


# ---------------- Personen: wer spricht, Vorlieben ----------------
_dev_person: dict[str, dict] = {}
VOICE_MIN_SAMPLES = 4


def _people() -> dict:
    p = _kv_get("people", {}) or {}
    return p if isinstance(p, dict) else {}


def _person_of(dev: str) -> str:
    p = _dev_person.get(dev)
    if p and time.time() - p["ts"] < 1800:
        return p["name"]
    return ""


def _person_set(dev: str, name: str, how: str) -> None:
    _dev_person[dev] = {"name": name, "ts": time.time(), "how": how}


def _voiceprint_arr(x: np.ndarray, sr: int = 16000) -> list | None:
    """Einfaches Stimmprofil: MFCC-Mittelwerte und -Streuung ueber die stimmhaften Abschnitte (nur numpy)."""
    if x.size < sr * 0.6:
        return None
    x = np.append(x[0], x[1:] - 0.97 * x[:-1]).astype(np.float32)
    n, hop, nfft = 400, 160, 512
    nfr = 1 + (x.size - n) // hop
    if nfr < 40:
        return None
    idx = np.arange(n)[None, :] + hop * np.arange(nfr)[:, None]
    frames = x[idx] * np.hamming(n).astype(np.float32)
    pw = (np.abs(np.fft.rfft(frames, nfft)) ** 2) / nfft
    energy = 10 * np.log10(pw.sum(1) + 1e-10)
    keep = energy > (np.percentile(energy, 95) - 30)
    if keep.sum() < 30:
        return None
    pw = pw[keep]
    mel = lambda f: 2595 * np.log10(1 + f / 700)  # noqa: E731
    imel = lambda m: 700 * (10 ** (m / 2595) - 1)  # noqa: E731
    pts = imel(np.linspace(mel(80), mel(7600), 42))
    bins = np.floor((nfft + 1) * pts / sr).astype(int)
    fb = np.zeros((40, nfft // 2 + 1), dtype=np.float32)
    for i in range(1, 41):
        a, b, c = bins[i - 1], bins[i], bins[i + 1]
        if b > a:
            fb[i - 1, a:b] = (np.arange(a, b) - a) / (b - a)
        if c > b:
            fb[i - 1, b:c] = (c - np.arange(b, c)) / (c - b)
    logmel = np.log(pw @ fb.T + 1e-8)
    k = np.arange(40)
    dct = np.cos(np.pi / 40 * (k[None, :] + 0.5) * np.arange(1, 20)[:, None])
    mf = logmel @ dct.T
    vec = np.concatenate([mf.mean(0), mf.std(0)])
    return [round(float(v), 3) for v in vec]


_stt_run_prev = _stt_run


def _stt_run(raw: bytes, hotword: str = "Jarvis") -> dict:  # noqa: F811 - Stimmprofil mitliefern
    r = _stt_run_prev(raw, hotword)
    if r.get("text"):
        try:
            from faster_whisper import decode_audio  # noqa: PLC0415
            vp = _voiceprint_arr(decode_audio(io.BytesIO(raw), sampling_rate=16000).astype(np.float32))
            if vp:
                r["vp"] = vp
        except Exception as exc:  # noqa: BLE001
            print(f"Stimmprofil: {exc}", flush=True)
    return r


def _vp_ok(vp) -> np.ndarray | None:
    try:
        a = np.asarray(vp, dtype=np.float32)
        return a if a.shape == (38,) and np.all(np.isfinite(a)) else None
    except (TypeError, ValueError):
        return None


def _voice_identify(vp) -> tuple[str, float]:
    """Naechste Person nach Abstand (je Merkmal auf die Streuung aller Profile normiert). Kein Sicherheitsmerkmal."""
    v = _vp_ok(vp)
    people = {n: np.asarray(p.get("vps") or [], dtype=np.float32) for n, p in _people().items()}
    people = {n: m for n, m in people.items() if m.ndim == 2 and m.shape[1] == 38 and len(m) >= VOICE_MIN_SAMPLES}
    if v is None or not people:
        return "", 0.0
    allv = np.concatenate(list(people.values()))
    sd = np.maximum(allv.std(0), 0.15)
    scores = {}
    for n, m in people.items():
        mu = m.mean(0)
        # Streuung der eigenen Saetze, jeweils gegen den Mittelwert der anderen (sonst zu optimistisch)
        loo = [float(np.linalg.norm((m[i] - np.delete(m, i, 0).mean(0)) / sd)) for i in range(len(m))]
        scores[n] = (float(np.linalg.norm((v - mu) / sd)), float(np.mean(loo)) or 1.0)
    best = min(scores, key=lambda n: scores[n][0])
    d, intra = scores[best]
    others = [s[0] for n, s in scores.items() if n != best]
    if d > intra * 1.5 or (others and d > 0.85 * min(others)):
        return "", 0.0
    return best, round(max(0.0, 1 - d / (intra * 1.5)), 2)


def _person_from_request(dev: str, vp) -> str:
    if vp is not None and _as_settings()["voice_id"]:
        name, _conf = _voice_identify(vp)
        if name:
            _person_set(dev, name, "stimme")
            return name
    return _person_of(dev)


def _prefs_of(name: str) -> list[str]:
    p = _kv_get("person_prefs", {}) or {}
    return [str(x) for x in (p.get(name) or [])][-30:]


def _person_prompt(dev: str) -> str:
    name = _person_of(dev)
    if not name:
        return ""
    prefs = _prefs_of(name)
    return (f"Gerade spricht {name}. Sprich {name} passend an." +
            ("\nVorlieben von " + name + ":\n" + "\n".join(f"- {x}" for x in prefs) if prefs else ""))


@app.post("/j/speaker/enroll")
async def speaker_enroll(request: Request):
    try:
        d = await request.json()
        name = str(d.get("name", "")).strip()[:40]
        vps = [v for v in (d.get("vps") or []) if _vp_ok(v) is not None][:20]
    except Exception:  # noqa: BLE001
        return JSONResponse({"detail": "Kein gueltiges JSON"}, status_code=400)
    if not name or len(vps) < VOICE_MIN_SAMPLES:
        return JSONResponse({"detail": f"Name und mindestens {VOICE_MIN_SAMPLES} Sätze nötig"}, status_code=400)
    people = _people()
    old = (people.get(name) or {}).get("vps") or []
    people[name] = {"vps": (old + vps)[-24:], "ts": time.time()}
    _kv_set("people", people)
    _person_set(_device_id(request), name, "stimme")
    return JSONResponse({"ok": True, "say": f"Danke, {name}. Ich erkenne Ihre Stimme jetzt.", "samples": len(people[name]["vps"])})


@app.get("/j/people")
async def people_list():
    prefs = _kv_get("person_prefs", {}) or {}
    names = sorted(set(_people()) | set(prefs))
    return JSONResponse({"people": [{"name": n, "voice": len((_people().get(n) or {}).get("vps") or []), "prefs": _prefs_of(n)} for n in names],
                         "active": {d: v["name"] for d, v in _dev_person.items() if time.time() - v["ts"] < 1800}})


@app.delete("/j/people/{name}")
async def people_del(name: str, what: str = "alles"):
    people = _people()
    people.pop(name, None)
    _kv_set("people", people)
    if what == "alles":
        prefs = _kv_get("person_prefs", {}) or {}
        prefs.pop(name, None)
        _kv_set("person_prefs", prefs)
    return JSONResponse({"ok": True})


@app.post("/j/people/{name}/prefs")
async def people_prefs(name: str, request: Request):
    try:
        lst = [str(x).strip()[:300] for x in ((await request.json()).get("prefs") or []) if str(x).strip()][:40]
    except Exception:  # noqa: BLE001
        return JSONResponse({"detail": "Kein gueltiges JSON"}, status_code=400)
    prefs = _kv_get("person_prefs", {}) or {}
    prefs[name[:40]] = lst
    _kv_set("person_prefs", prefs)
    return JSONResponse({"ok": True})


# ---------------- Tonfall ----------------
TONES = {
    "butler": "Bleib beim ruhigen, höflichen, leicht trockenen Butler-Ton.",
    "sachlich": "Sprich sachlich und professionell, ohne Witz, präzise.",
    "locker": "Sprich locker und freundlich, ruhig mit etwas Humor, weiterhin höflich.",
    "ruhig": "Sprich ruhig, warm und einfühlsam, langsam und klar.",
}
_TONE_WORK = _re.compile(r"\b(code|fehler|bug|server|programm|rechnung|steuer|vertrag|projekt|meeting|kunde|angebot|bericht|python|"
                         r"excel|tabelle|analyse|github|deploy|api)\b", _re.I)
_TONE_SOFT = _re.compile(r"\b(traurig|angst|sorge|krank|schmerz|müde|stress|gestresst|überfordert|schlecht geschlafen|arzt|"
                         r"krankenhaus|tod|gestorben|allein|einsam|weinen)\b", _re.I)
_TONE_FUN = _re.compile(r"\b(witz|lustig|haha|lol|spaß|langweilig|erzähl mal|wie geht'?s|na du|hey|moin|servus)\b", _re.I)


def _tone_prompt(text: str) -> str:
    t = _as_settings()["tone"]
    if t in TONES:
        return "Tonfall: " + TONES[t]
    h = _dt.datetime.now(_tz()).hour
    if _TONE_SOFT.search(text or ""):
        pick = "ruhig"
    elif _TONE_WORK.search(text or ""):
        pick = "sachlich"
    elif _TONE_FUN.search(text or ""):
        pick = "locker"
    elif h >= 22 or h < 6:
        pick = "ruhig"
    else:
        pick = "butler"
    return ("Tonfall: Passe deinen Ton der Lage an (Arbeit und Technik sachlich, Smalltalk locker, Sorgen ruhig und einfühlsam, "
            f"spät abends leise und knapp). Jetzt passt: {TONES[pick]}")


# ---------------- Lange Gespraeche zusammenfassen ----------------
_conv_busy: set[str] = set()


async def _conv_update(dev: str, older: list[dict]) -> None:
    """Rollende Zusammenfassung je Geraet: aeltere Nachrichten, die nicht mehr woertlich mitgehen."""
    if dev in _conv_busy:
        return
    _conv_busy.add(dev)
    try:
        cur = _kv_get("convsum:" + dev, {}) or {}
        upto = float(cur.get("upto") or 0)
        new = [m for m in older if float(m.get("ts") or 0) > upto]
        if not new:
            return
        if new and float(new[0].get("ts") or 0) - upto > 6 * 3600:  # neue Unterhaltung
            cur = {}
        convo = "\n".join(f"{'Nutzer' if m['role'] == 'user' else 'Jarvis'}: {m['content'][:1200]}" for m in new)
        res = await ai_chat([{"role": "system", "content": "Fasse ein laufendes Gespräch zwischen Nutzer und Jarvis knapp auf Deutsch zusammen "
                              "(höchstens 150 Wörter, Stichpunkte erlaubt): Themen, Entscheidungen, offene Fragen, Zusagen. Nichts erfinden."},
                             {"role": "user", "content": ("Bisherige Zusammenfassung:\n" + cur["text"] + "\n\n" if cur.get("text") else "") +
                              "Neue Nachrichten:\n" + convo}], max_tokens=400, temperature=0.2, timeout=60)
        if res.get("text"):
            _kv_set("convsum:" + dev, {"upto": max(float(m.get("ts") or 0) for m in new), "text": res["text"].strip()[:2500],
                                       "ts": time.time()})
    except Exception as exc:  # noqa: BLE001
        print(f"Gesprächs-Zusammenfassung: {exc}", flush=True)
    finally:
        _conv_busy.discard(dev)


async def _conv_summary_text(dev: str, hours: float = 6) -> str:
    rows = _q("SELECT role, content, ts FROM messages WHERE ts>=? AND (device=? OR ?='') ORDER BY ts",
              (time.time() - hours * 3600, dev if dev != "?" else "", dev if dev != "?" else ""))
    if not rows:
        return "In der Zeit haben wir nichts besprochen."
    convo = "\n".join(f"{'Nutzer' if r['role'] == 'user' else 'Jarvis'}: {r['content'][:800]}" for r in rows[-150:])
    res = await ai_chat([{"role": "system", "content": f"Fasse dieses Gespräch auf Deutsch zusammen, zum Vorlesen, 60 bis 150 Wörter, "
                          f"fließender Text: worüber gesprochen wurde, was entschieden wurde, was offen ist. Anrede '{USER_TITLE}'."},
                         {"role": "user", "content": convo[-24000:]}], max_tokens=500, temperature=0.3, timeout=60)
    return " ".join((res.get("text") or "").split()) or "Die Zusammenfassung ging gerade nicht."


# ---------------- Der Agent ----------------
_AGENT2_SYS = """Du hast Werkzeuge. Erkenne zuerst die Absicht: frage (Wissen, Smalltalk), befehl (etwas tun), recherche (aktuelles aus dem Netz),
planung (mehrere Schritte), geraet (Smart Home oder PC).
Werkzeuge:
{tools}
{mcp}
So antwortest du:
- Brauchst du kein Werkzeug (Smalltalk, Allgemeinwissen, Erklären, Code schreiben/erklären/debuggen), antworte direkt als normaler Text.
- Brauchst du ein Werkzeug, antworte NUR mit einem JSON-Objekt, ohne Text davor: {{"absicht": "...", "tool": "name", "args": {{...}}}}
- Danach bekommst du das Ergebnis. Prüfe es: Bei "fehler" versuch einen anderen Weg oder sag ehrlich, was nicht ging. Dann das nächste
  Werkzeug (JSON) oder die fertige Antwort als normaler Text (1-3 Sätze, zum Vorlesen, kein JSON, keine Werkzeugnamen).
- Behaupte nie, etwas getan zu haben, ohne das Werkzeug dafür benutzt zu haben. Erfinde keine Ergebnisse. Höchstens {steps} Werkzeuge.
- Fragen zu eigenen Daten (Termine, Mails, Notizen, Dokumente, früher Besprochenes): erst gedaechtnis oder termine, nenne die Quelle kurz.
- Aktuelles (Nachrichten, Preise, Ergebnisse): websuche. Smart Home: home_assistant. {pc}
- Was wichtig ist und bleiben soll (Entscheidungen, Vorlieben, Pläne), speicherst du mit merken.
- Der Nutzer will kein Fenster öffnen müssen: Erledige alles selbst mit den Werkzeugen (Kameras, Tätigkeiten, Gedanken, Gedächtnis, Verlauf,
  Dokumente, Einstellungen, Geräte, Alarme …) und sag das Ergebnis. Schick ihn nie in ein Fenster, wenn ein Werkzeug es kann.
  Ein Fenster nur, wenn etwas zu sehen sein muss (anzeigen).
Jetzt: {now} ({tz})."""

_agent2_ok = _re.compile(r"^\s*(```(json)?\s*)?\{", _re.I)


def _agent2_system(base: str, dev: str) -> str:
    pc = _pc_target(dev)
    pc_txt = ("PC-Sachen (Programme, Dateien, Musik, Lautstärke, Bildschirm, Skripte): pc_… Werkzeuge, der PC ist online."
              if pc else "Kein PC online: PC-Werkzeuge gibt es gerade nicht.")
    mcp = _mcp_lines()
    now = _dt.datetime.now(_tz())
    return base + "\n\n" + _AGENT2_SYS.format(tools=_tool_lines(bool(pc)), mcp=("Weitere Werkzeuge (MCP):\n" + mcp) if mcp else "",
                                              steps=int(_as_settings()["steps"]), pc=pc_txt, now=now.strftime("%A, %Y-%m-%d %H:%M"),
                                              tz=TIMEZONE)


async def _ai_stream(conf: dict, messages: list, max_tokens: int, temperature: float, timeout: float):
    """Antwort der externen KI Stueck fuer Stueck (OpenAI-kompatibles Streaming, gilt fuer alle Anbieter hier)."""
    body = {"model": conf["model"], "messages": messages, "max_tokens": max_tokens, "temperature": temperature, "stream": True}
    async with httpx.AsyncClient(timeout=httpx.Timeout(timeout, read=timeout)) as c:
        async with c.stream("POST", conf["url"] + "/chat/completions", json=body, headers=_ai_headers(conf)) as r:
            if r.status_code != 200:
                txt = (await r.aread()).decode("utf-8", "replace")[:300]
                _ai_last_error[conf["provider"]] = f"HTTP {r.status_code}: {txt}"
                raise RuntimeError(f"HTTP {r.status_code}")
            think = False
            async for line in r.aiter_lines():
                if not line.startswith("data:"):
                    continue
                data = line[5:].strip()
                if data == "[DONE]":
                    break
                try:
                    d = _json.loads(data)
                    delta = (d.get("choices") or [{}])[0].get("delta") or {}
                    piece = delta.get("content") or ""
                    if isinstance(piece, list):
                        piece = "".join(p.get("text", "") for p in piece if isinstance(p, dict))
                except (ValueError, AttributeError, IndexError):
                    continue
                if not piece:
                    continue
                if "<think>" in piece:
                    think = True
                if think:
                    if "</think>" in piece:
                        think = False
                        piece = piece.split("</think>", 1)[1]
                    else:
                        continue
                yield piece


def _agent2_parse(raw: str) -> dict:
    d = _agent_json(raw)
    if d.get("tool"):
        return d
    return {}


async def agent_events(convo: list, ctx: dict, stream: bool = True):
    """Werkzeug-Schleife. Liefert Ereignisse: delta (Text), status, tool, done (text, client, confirm), local (keine KI)."""
    steps = max(1, min(int(_as_settings()["steps"]), 12))
    confs = [c for c in _ai_confs() if c["model"]]
    if not confs:
        yield {"t": "local"}
        return
    conf_idx, text_out, client, used = 0, "", {}, []
    for step in range(steps + 1):
        raw, mode, started = "", "", False
        while conf_idx < len(confs):
            conf = confs[conf_idx]
            try:
                if stream:
                    gen = _ai_stream(conf, convo, 1500, 0.5, 60.0)
                    async for piece in gen:
                        started = True
                        raw += piece
                        if not mode:
                            s = raw.lstrip()
                            if not s:
                                continue
                            mode = "tool" if s[0] in "{`" else "text"
                            if mode == "text":
                                yield {"t": "delta", "text": raw}
                                text_out += raw
                            continue
                        if mode == "text":
                            yield {"t": "delta", "text": piece}
                            text_out += piece
                else:
                    r = await _ai_call(conf, convo, 1500, 0.5, 60.0)
                    if r is None:
                        raise RuntimeError(_ai_last_error.get(conf["provider"], "keine Antwort"))
                    raw = r
                    started = True
                break
            except Exception as exc:  # noqa: BLE001
                print(f"Agent {conf['provider']}: {exc}", flush=True)
                if started:  # mitten im Text abgebrochen: so lassen
                    break
                conf_idx += 1
                raw, mode = "", ""
        if conf_idx >= len(confs):
            if step == 0:
                yield {"t": "local"}
                return
            yield {"t": "done", "text": text_out or f"Die KI ist gerade ausgefallen, {USER_TITLE}.", "client": client, "via": "", "tools": used}
            return
        via = _PROV_NAMES.get(confs[conf_idx]["provider"], confs[conf_idx]["provider"])
        d = _agent2_parse(raw) if mode != "text" or _agent2_ok.match(raw) else {}
        if not d:
            if mode != "text":  # sah aus wie JSON, war aber keins: als Text zeigen
                ans = raw.strip()
                try:
                    j = _agent_json(raw)
                    ans = str(j.get("answer") or ans)
                except Exception:  # noqa: BLE001
                    pass
                if not stream or mode == "tool":
                    yield {"t": "delta", "text": ans}
                text_out += ans
            elif not stream:
                yield {"t": "delta", "text": raw}
                text_out += raw
            yield {"t": "done", "text": text_out.strip(), "client": client, "via": via + (" · Werkzeuge" if used else ""), "tools": used}
            return
        if step >= steps:
            break
        tool, args = str(d["tool"]), d.get("args") if isinstance(d.get("args"), dict) else {}
        t = await _tool_lookup(tool)
        yield {"t": "status", "text": _tool_status(tool, args), "absicht": str(d.get("absicht") or "")}
        convo.append({"role": "assistant", "content": _json.dumps({"tool": tool, "args": args}, ensure_ascii=False)})
        res = await tool_run(tool, args, ctx)
        used.append(tool)
        if res.get("_needs_ok"):
            q = f"Soll ich {_tool_ask_text(t, args) if t else tool}, {USER_TITLE}?"
            ask = _ask(ctx.get("dev", "?"), "agent2", {"convo": convo, "tool": tool, "args": args, "ctx": ctx}, q)
            yield {"t": "done", "text": q, "confirm": ask["confirm"], "client": client, "via": via + " · Werkzeuge", "tools": used}
            return
        if res.get("_confirm"):
            c = res["_confirm"]
            yield {"t": "done", "text": c.get("display") or c.get("say", ""), "say": c.get("say", ""), "confirm": c.get("confirm"),
                   "client": client, "via": via + " · Werkzeuge", "tools": used}
            return
        _client_merge(client, res.pop("_client", {}) or {})
        yield {"t": "tool", "name": tool, "ok": not res.get("fehler")}
        convo.append({"role": "user", "content": "Ergebnis: " + _json.dumps(res, ensure_ascii=False, default=str)[:9000]})
    yield {"t": "done", "text": text_out or f"Das waren mehr Schritte, als ich in einem Zug schaffe, {USER_TITLE}. Bitte genauer.",
           "client": client, "via": "Werkzeuge", "tools": used}


def _tool_status(tool: str, args: dict) -> str:
    names = {"termine": "Schaut in den Kalender", "gedaechtnis": "Durchsucht das Gedächtnis", "websuche": "Sucht im Internet",
             "home_assistant": "Spricht mit Home Assistant", "befehl": "Führt aus", "pc_bildschirm": "Schaut auf den Bildschirm",
             "pc_starten": "Startet am PC", "pc_oeffnen": "Öffnet am PC", "pc_musik": "Startet Musik", "routine": "Führt die Routine aus",
             "merken": "Merkt sich das", "systemstatus": "Prüft die Systeme"}
    return names.get(tool, "Werkzeug: " + tool) + "…"


async def agent_collect(convo_tail: list, ctx: dict, system: str = "") -> dict:
    """Agent ohne Streaming (Routinen, nach einem "Ja")."""
    convo = convo_tail if convo_tail and convo_tail[0].get("role") == "system" else \
        [{"role": "system", "content": _agent2_system(system or chat_system_prompt(), ctx.get("dev", "?"))}] + convo_tail
    text, out = "", {}
    async for ev in agent_events(convo, ctx, stream=False):
        if ev["t"] == "delta":
            text += ev["text"]
        elif ev["t"] in ("done", "local"):
            out = ev
    if out.get("t") == "local":
        return {"text": "", "local": True}
    return {"text": (out.get("text") or text).strip(), "confirm": out.get("confirm"), "client": out.get("client") or {},
            "say": out.get("say")}


_run_pending_as = _run_pending


async def _run_pending(p: dict):  # noqa: F811 - Werkzeug-Agent: nach "Ja" ausfuehren und weitermachen
    if p["kind"] == "tool":
        d = p["data"]
        res = await tool_run(d["tool"], d["args"], d["ctx"], confirmed=True)
        if res.get("fehler"):
            return f"Das ging nicht, {USER_TITLE}: {res['fehler']}"
        return d.get("done") or f"Erledigt, {USER_TITLE}."
    if p["kind"] == "agent2":
        d = p["data"]
        res = await tool_run(d["tool"], d["args"], d["ctx"], confirmed=True)
        if res.get("_confirm"):
            return {**res["_confirm"]}
        client = res.pop("_client", {}) or {}
        convo = d["convo"] + [{"role": "user", "content": "Vom Nutzer bestätigt und ausgeführt. Ergebnis: " +
                               _json.dumps(res, ensure_ascii=False, default=str)[:9000]}]
        a = await agent_collect(convo, d["ctx"])
        txt = a.get("text") or (f"Erledigt, {USER_TITLE}." if not res.get("fehler") else f"Das ging nicht: {res['fehler']}")
        out = {"say": a.get("say") or txt, "display": txt, **client, **(a.get("client") or {})}
        if a.get("confirm"):
            out["confirm"] = a["confirm"]
        return out
    return await _run_pending_as(p)


def _ask_tool(dev: str, name: str, args: dict, ctx: dict, done: str = "") -> dict:
    t = TOOLS.get(name) or {"name": name}
    q = f"Soll ich {_tool_ask_text(t, args)}, {USER_TITLE}?"
    return _ask(dev, "tool", {"tool": name, "args": args, "ctx": ctx, "done": done}, q)


async def _tool_say(dev: str, name: str, args: dict, ok: str, ctx: dict | None = None) -> dict:
    """Fester Sprachbefehl -> Werkzeug (geht auch durch den Ausfuehrungsdienst)."""
    ctx = ctx or {"dev": dev, "person": _person_of(dev), "origin": "sprachbefehl"}
    res = await tool_run(name, args, ctx)
    if res.get("_needs_ok"):
        return _ask_tool(dev, name, args, ctx, ok)
    if res.get("fehler"):
        return {"handled": True, "say": f"{res['fehler']}"}
    return {"handled": True, "say": ok.format(**{k: v for k, v in res.items() if isinstance(v, (str, int, float))}) if "{" in ok else ok}


# ---------------- Feste Sprachbefehle (gehen auch ohne externe KI) ----------------
_R_IAM = _re.compile(r"^\s*(?i:jarvis[\s,]*)?(?i:hier (?:ist|spricht)|mein name ist|ich hei(?:ß|ss)e)\s+([A-ZÄÖÜ][\wäöüß-]{1,30})\b")
_R_IAM2 = _re.compile(r"^\s*(?i:jarvis[\s,]*)?(?i:ich bin)(?: (?:es|'?s),?)?\s+([A-ZÄÖÜa-zäöü][\wäöüß-]{1,30})[\s.!]*$")
_R_WHO = _re.compile(r"\b(wer bin ich|wer spricht( gerade)?|erkennst du mich|wei(ß|ss)t du,? wer ich bin)\b", _re.I)
_R_ENROLL = _re.compile(r"\b(lern\w*|merk dir|erkenne?)\b.*\b(meine stimme|stimmprofil)\b|\bstimme (an)?lernen\b", _re.I)
_R_PREF = _re.compile(r"^\s*(?:jarvis[\s,]*)?(?:merk(?:e)? dir|notier(?:e)? dir|meine vorliebe)[,:]?\s*(?:dass\s*)?(ich (?:mag|liebe|bevorzuge|hasse|trinke (?:gern|am liebsten)|"
                      r"esse (?:gern|am liebsten|kein\w*)|höre (?:gern|am liebsten)|will immer|möchte immer|mag kein\w*)\b.+)$", _re.I)
_R_PREF_Q = _re.compile(r"\b(was mag ich|meine vorlieben|was wei(ß|ss)t du über meine vorlieben)\b", _re.I)
_R_SUM = _re.compile(r"\b(fass\w*|zusammenfassung)\b.*\b(gespräch|unterhaltung|besprochen|chat)\b", _re.I)
_R_RT_NEW = _re.compile(r"^\s*(?:jarvis[\s,]*)?(?:erstelle|leg|lege|mach|neue)\s+(?:mir\s+)?(?:eine\s+)?(?:neue\s+)?routine\s+(?:an\s+)?[„\"']?(.+?)[“\"']?\s*:\s*(.+)$", _re.I)
_R_RT_ADD = _re.compile(r"^\s*(?:jarvis[\s,]*)?füge?\s+(?:zu[rm]?|in die)\s+routine\s+[„\"']?(.+?)[“\"']?\s+(?:hinzu)?\s*:\s*(.+)$", _re.I)
_R_RT_RUN = _re.compile(r"^\s*(?:jarvis[\s,]*)?(?:starte|führe|mach)\s+(?:die\s+)?routine\s+[„\"']?(.+?)[“\"']?(?:\s+aus)?[\s.!]*$", _re.I)
_R_RT_LIST = _re.compile(r"\b(welche routinen|meine routinen|routinen auflisten)\b", _re.I)
_R_RT_DEL = _re.compile(r"^\s*(?:jarvis[\s,]*)?lösch\w*\s+(?:die\s+)?routine\s+[„\"']?(.+?)[“\"']?[\s.!]*$", _re.I)
_R_MEDIA = _re.compile(r"^\s*(?:jarvis[\s,]*)?(?:mach\s+(?:die\s+)?)?(pause|pausier\w*|musik pausieren|stopp? die musik|musik (?:stopp?|aus|weiter|fortsetzen)|"
                       r"weiterspielen|musik weiterspielen|nächste[sr]? (?:lied|titel|song)|überspringen|vorherige[sr]? (?:lied|titel|song)|"
                       r"lauter|leiser|stumm|ton aus|ton an)[\s.!]*$", _re.I)
_R_VOL = _re.compile(r"\blautstärke\b.*?\b(\d{1,3})\s*(?:%|prozent)", _re.I)
_R_PLAY = _re.compile(r"^\s*(?:jarvis[\s,]*)?spiel\w*\s+(?:mir\s+)?(.+?)(?:\s+(?:auf|bei|über|im|in)\s+(spotify|youtube(?: music)?|fx ?chain(?: ?player)?|de[mn] player))?(?:\s+(?:am|auf dem) pc)?[\s.!]*$", _re.I)
_R_SCREEN = _re.compile(r"\b(screenshot|bildschirmfoto|was (ist|steht|siehst du) auf (meinem |dem )?bildschirm|"
                        r"(fass\w*|beschreib\w*|lies)\b.*\bbildschirm)\b", _re.I)
_R_START = _re.compile(r"^\s*(?:jarvis[\s,]*)?(?:starte|öffne)\s+(?:mir\s+)?(?:das\s+programm\s+|die\s+app\s+|den\s+|die\s+|das\s+)?(.+?)(?:\s+auf)?(?:\s+am pc)?[\s.!]*$", _re.I)
_R_CLOSE = _re.compile(r"^\s*(?:jarvis[\s,]*)?(?:schließ\w*|beende|mach)\s+(?:das\s+programm\s+|die\s+app\s+|den\s+|die\s+|das\s+)?(.+?)(?:\s+zu)?(?:\s+am pc)?[\s.!]*$", _re.I)
_R_SCRIPT = _re.compile(r"\b(?:führe|starte)\s+(?:das\s+)?skript\s+[„\"']?(.+?)[“\"']?(?:\s+aus)?[\s.!]*$", _re.I)
_R_RESTART = _re.compile(r"\bstarte\s+(?:den\s+|die\s+)?(jarvis|weltblick|server|hud|pc)(?:\s+am pc)?\s+neu\b", _re.I)
_R_LOCK = _re.compile(r"\b(sperr\w*\s+(den\s+)?pc|pc\s+sperren)\b", _re.I)
_R_STATUS = _re.compile(r"\b(systemstatus|wie geht es dem (server|pc)|wie ausgelastet|auslastung (vom|des) (server|pc))\b", _re.I)
_NOT_APP = _re.compile(r"\b(weltblick|gehirn|gedächtnis|gedanken|verlauf|3d|scan|kalender ein|zuhör|mail|einstellungen im hud|designer|funktion)\b", _re.I)


async def _as_intent(text: str, low: str, dev: str) -> dict | None:
    """Vor allen anderen Befehlen: Personen, Vorlieben, Routinen, Gespraechs-Zusammenfassung."""
    ctx = {"dev": dev, "person": _person_of(dev), "origin": "sprachbefehl"}
    m = _R_IAM.match(text) or (_R_IAM2.match(text) if _people() or (_kv_get("person_prefs", {}) or {}) else None)
    if m:
        name = m.group(1)
        known = {n.lower(): n for n in list(_people()) + list((_kv_get("person_prefs", {}) or {}))}
        if _R_IAM.match(text) or name.lower() in known:
            name = known.get(name.lower(), name[:1].upper() + name[1:])
            _person_set(dev, name, "gesagt")
            people = _people()
            if name not in people:  # ab jetzt reicht "Ich bin <Name>"
                people[name] = {"vps": [], "ts": time.time()}
                _kv_set("people", people)
            return {"handled": True, "say": f"Hallo {name}. Ich weiß jetzt, dass Sie es sind."}
    if _R_ENROLL.search(low):
        nm = _re.search(r"\b(?:ich bin|ich hei(?:ß|ss)e|für|von)\s+([A-ZÄÖÜa-zäöü][\wäöüß-]{1,30})", text)
        name = (nm.group(1) if nm else "") or _person_of(dev) or str(_secrets_load().get("user_name") or "").strip()
        if not name:
            return {"handled": True, "say": "Gern. Sagen Sie dazu Ihren Namen, zum Beispiel: Lerne meine Stimme, ich bin Anna."}
        name = name[:1].upper() + name[1:]
        return {"handled": True, "voice_enroll": name,
                "say": f"Gut, {name}. Sagen Sie jetzt nacheinander fünf kurze Sätze, ganz normal, ohne Jarvis davor. Zum Beispiel, was Sie heute vorhaben."}
    if _R_WHO.search(low):
        n = _person_of(dev)
        how = (_dev_person.get(dev) or {}).get("how")
        return {"handled": True, "say": (f"Sie sind {n}" + (", ich erkenne Ihre Stimme." if how == "stimme" else ".")) if n else
                "Das weiß ich gerade nicht. Sagen Sie „Ich bin“ und Ihren Namen, oder „Lerne meine Stimme“."}
    m = _R_PREF.match(text)
    if m and len(m.group(1)) < 200:
        name = _person_of(dev) or str(_secrets_load().get("user_name") or "").strip() or "Nutzer"
        pref = m.group(1).strip().rstrip(".!")
        prefs = _kv_get("person_prefs", {}) or {}
        lst = [x for x in (prefs.get(name) or []) if x.lower() != pref.lower()] + [pref]
        prefs[name] = lst[-40:]
        _kv_set("person_prefs", prefs)
        fact_add(f"{name}: {pref}", kind="vorliebe", source="gespräch", status="ok")
        return {"handled": True, "say": f"Gemerkt{', ' + name if name != 'Nutzer' else ''}."}
    if _R_PREF_Q.search(low):
        name = _person_of(dev) or str(_secrets_load().get("user_name") or "").strip() or "Nutzer"
        lst = _prefs_of(name)
        return {"handled": True, "say": ("Sie haben mir gesagt: " + "; ".join(lst[-8:]) + ".") if lst else "Dazu habe ich mir noch nichts gemerkt."}
    if _R_SUM.search(low) and not _re.search(r"\b(mail|dokument|datei|link|bildschirm)\b", low):
        return {"handled": True, "say": await _conv_summary_text(dev, 12 if "heute" in low else 6)}
    rt = _routine_match(text)
    if rt:
        return await routine_run(rt, ctx)
    m = _R_RT_NEW.match(text)
    if m:
        name, steps = m.group(1).strip()[:40], _routine_split(m.group(2))
        lst = [r for r in _routines() if _pc_norm(r["name"]) != _pc_norm(name)]
        lst.append({"name": name[:1].upper() + name[1:], "phrases": [name.lower()], "steps": steps, "on": True})
        _kv_set("routines", lst)
        return {"handled": True, "say": f"Routine „{name}“ angelegt mit {len(steps)} Schritten. Sagen Sie einfach „{name}“."}
    m = _R_RT_ADD.match(text)
    if m:
        rt = _routine_find(m.group(1))
        if not rt:
            return {"handled": True, "say": f"Die Routine „{m.group(1)}“ kenne ich nicht."}
        lst = _routines()
        for r in lst:
            if r["name"] == rt["name"]:
                r["steps"] = (r.get("steps") or []) + _routine_split(m.group(2))
        _kv_set("routines", lst)
        return {"handled": True, "say": f"Hinzugefügt. „{rt['name']}“ hat jetzt {len(next(r for r in lst if r['name'] == rt['name'])['steps'])} Schritte."}
    m = _R_RT_RUN.match(text)
    if m:
        rt = _routine_find(m.group(1))
        return await routine_run(rt, ctx) if rt else {"handled": True, "say": f"Die Routine „{m.group(1)}“ kenne ich nicht."}
    if _R_RT_LIST.search(low):
        lst = _routines()
        return {"handled": True, "say": ("Routinen: " + "; ".join(f"{r['name']} ({len(r.get('steps') or [])} {'Schritt' if len(r.get('steps') or []) == 1 else 'Schritte'})" for r in lst) + ".")
                if lst else "Es gibt noch keine Routinen."}
    m = _R_RT_DEL.match(text)
    if m:
        rt = _routine_find(m.group(1))
        if not rt:
            return {"handled": True, "say": f"Die Routine „{m.group(1)}“ kenne ich nicht."}
        _kv_set("routines", [r for r in _routines() if r["name"] != rt["name"]])
        return {"handled": True, "say": f"Routine „{rt['name']}“ gelöscht."}
    return None


async def _pc_intent(text: str, low: str, dev: str) -> dict | None:
    """Nach allen anderen Befehlen: PC-Steuerung (nur wenn ein PC mit Jarvis online ist)."""
    if not _pc_target(dev):
        if _R_SCREEN.search(low) or _re.search(r"\bam pc\b", low):
            return {"handled": True, "say": "Am PC ist Jarvis gerade nicht offen. Dafür muss das HUD am PC laufen."}
        return None
    m = _R_MEDIA.match(text)
    if m:
        w = _pc_norm(m.group(1))
        act = ("pause" if w.startswith(("pause", "pausier", "stopp", "musik pausier", "musik stop", "musik aus")) else "next" if w.startswith(("nachste", "uberspring"))
               else "prev" if w.startswith("vorherige") else "mute" if w in ("stumm", "ton aus", "ton an") else
               w if w in ("lauter", "leiser") else "play")
        if act == "play" and not _re.search(r"weiter|fortsetzen", w):
            act = "pause"
        return await _tool_say(dev, "pc_medien", {"aktion": act}, "Erledigt.")
    m = _R_VOL.search(text)
    if m:
        return await _tool_say(dev, "pc_lautstaerke", {"prozent": float(m.group(1))}, f"Lautstärke {m.group(1)} Prozent.")
    if _R_LOCK.search(low):
        return await _tool_say(dev, "pc_sperren", {}, "Der PC ist gesperrt.")
    m = _R_RESTART.search(text)
    if m:
        n = m.group(1).lower()
        n = "jarvis" if n in ("server", "hud") else n
        return await _tool_say(dev, "dienst_neustarten", {"name": n}, "Wird neu gestartet.")
    if _R_STATUS.search(low):
        if "pc" in low:
            r = await tool_run("pc_status", {}, {"dev": dev, "origin": "sprachbefehl"})
            if not r.get("fehler"):
                return {"handled": True, "say": f"Der PC: CPU {r.get('cpu')} Prozent, Arbeitsspeicher {r.get('ram')} Prozent belegt"
                                                + (f", Akku {r['akku']} Prozent." if r.get("akku") is not None else ".")}
        return None
    if _R_SCREEN.search(low):
        res = await tool_run("pc_bildschirm", {"frage": text}, {"dev": dev, "origin": "sprachbefehl"})
        if res.get("_needs_ok"):
            return _ask_tool(dev, "pc_bildschirm", {"frage": text}, {"dev": dev, "origin": "sprachbefehl"})
        return {"handled": True, "say": res.get("bildschirm") or res.get("fehler", "Das ging nicht.")}
    m = _R_SCRIPT.search(text)
    if m:
        return await _tool_say(dev, "pc_skript", {"name": m.group(1)}, "Das Skript ist gelaufen.")
    m = _R_PLAY.match(text)
    if m and not _re.search(r"\b(ein spiel|spielplan|spielstand)\b", low):
        q = m.group(1).strip()
        if _pc_norm(q) in ("musik", "was", "etwas", "ein lied", "irgendwas"):
            q = ""
        svc = _music_args({"dienst": m.group(2) or ""})["dienst"]
        name = {"fxchain": " im FXChainPlayer", "youtube": " auf YouTube", "spotify": " auf Spotify"}.get(svc, "")
        return await _tool_say(dev, "pc_musik", {"suche": q, "dienst": svc}, f"Läuft{name if q else ''}.")
    m = _R_CLOSE.match(text)
    if m and not _NOT_APP.search(low) and (low.startswith(("schließ", "beende", "jarvis, schließ", "jarvis schließ")) or low.rstrip(".! ").endswith(" zu")):
        return await _tool_say(dev, "pc_schliessen", {"name": m.group(1)}, "Geschlossen.")
    m = _R_START.match(text)
    if m and not _NOT_APP.search(low) and len(m.group(1)) < 60:
        target = m.group(1)
        if _re.search(r"\b(ordner|datei|dokument|downloads|desktop|schreibtisch|dokumente|bilder|musik|videos|onedrive)\b|\.\w{2,4}$", target, _re.I):
            return await _tool_say(dev, "pc_oeffnen", {"ziel": _re.sub(r"^(den |die |das |meine?n? )?(ordner|datei) ", "", target)}, "Geöffnet.")
        res = await tool_run("pc_starten", {"name": target}, {"dev": dev, "origin": "sprachbefehl"})
        if res.get("_needs_ok"):
            return _ask_tool(dev, "pc_starten", {"name": target}, {"dev": dev, "origin": "sprachbefehl"})
        if not res.get("fehler"):
            return {"handled": True, "say": f"{res.get('gestartet', target)} startet."}
        return None  # weiter an das normale Gespraech (der Agent sucht sich ein Werkzeug)
    return None


_as_prev_phase2 = phase2_intent


async def phase2_intent(text: str, dev: str):  # noqa: F811 - Personen, Routinen, PC-Steuerung
    low = (text or "").lower().strip()
    if not PREFS_UPSTREAM and not _listen_active(dev):
        p = _pending.get(dev)
        if p and p["kind"] in ("tool", "agent2") and time.time() - p["ts"] < 180 and (_YES.search(low) or _NO.search(low)):
            _pending.pop(dev, None)
            if _NO.search(low):
                _tool_log(p["data"].get("ctx") or {"dev": dev}, p["data"]["tool"], p["data"]["args"], "?", "abgelehnt")
                return {"handled": True, "say": f"Verstanden, {USER_TITLE}. Ich lasse es."}
            try:
                r = await _run_pending(p)
            except Exception as exc:  # noqa: BLE001
                return {"handled": True, "say": f"Das hat nicht geklappt: {exc}"}
            return {"handled": True, **(r if isinstance(r, dict) else {"say": r})}
        try:
            r = await _as_intent(text, low, dev)
        except Exception as exc:  # noqa: BLE001
            print(f"Sprachbefehl (Assistent): {exc}", flush=True)
            r = None
        if r:
            return r
    r = await _as_prev_phase2(text, dev)
    if r or PREFS_UPSTREAM or _listen_active(dev):
        return r
    try:
        return await _pc_intent(text, low, dev)
    except Exception as exc:  # noqa: BLE001
        print(f"Sprachbefehl (PC): {exc}", flush=True)
        return None


# ---------------- Gespraech mit Streaming und Werkzeugen ----------------
async def _chat_context(hist: list[dict], text: str, dev: str) -> str:
    system = chat_system_prompt() + "\n" + _tone_prompt(text)
    pp = _person_prompt(dev)
    if pp:
        system += "\n\n" + pp
    try:
        prof = mem_profile() if _flag(_secrets_load(), "mem_context", True) else ""
    except Exception:  # noqa: BLE001
        prof = ""
    if prof:
        system += "\n\n" + prof
    try:
        ctx = (await mem_context_hits(text))[0]
    except Exception:  # noqa: BLE001
        ctx = ""
    if ctx:
        system += "\n\n" + ctx
    try:
        docs = await _chat_docs(hist, text)
    except Exception:  # noqa: BLE001
        docs = ""
    if docs:
        system += "\n\n" + docs
    return system


@app.post("/j/chat/stream")
async def j_chat_stream(request: Request):
    """Gespraech: externe KI gestreamt (Text kommt Satz fuer Satz), mit Werkzeugen. Ohne erreichbare KI {"local": true}."""
    try:
        body = await request.json()
        raw_hist = [m for m in (body.get("messages") or []) if isinstance(m, dict) and m.get("role") in ("user", "assistant")]
    except Exception:  # noqa: BLE001
        return JSONResponse({"detail": "Kein gueltiges JSON"}, status_code=400)
    dev = _device_id(request)
    hist = [{"role": m["role"], "content": str(m.get("content", ""))[:6000], "ts": float(m.get("ts") or 0)} for m in raw_hist if m.get("content")][-40:]
    while hist and hist[0]["role"] != "user":
        hist.pop(0)
    text = next((m["content"] for m in reversed(hist) if m["role"] == "user"), "")
    if not text:
        return JSONResponse({"detail": "Keine Nachricht"}, status_code=400)
    if dev != "?":
        _kv_set("last_active_device", dev)
    person = _person_from_request(dev, body.get("vp"))
    _hud_cat_store(dev, body.get("hud"))
    if PASSWORD:
        _stats["requests"] += 1
        if dev in _online:
            _online[dev]["requests"] += 1
        event(f"Anfrage von {dev}: {text.replace(chr(10), ' ')[:80]}")
    st = _as_settings()
    keep = 16
    older, recent = hist[:-keep], hist[-keep:]
    while recent and recent[0]["role"] != "user":
        older.append(recent.pop(0))
    system = await _chat_context(recent, text, dev)
    summ = (_kv_get("convsum:" + dev, {}) or {}) if st["summary"] else {}
    if older and st["summary"]:
        asyncio.create_task(_conv_update(dev, older))
        if summ.get("text") and float(summ.get("upto") or 0) >= float(older[-1].get("ts") or 0) - 1:
            system += "\n\nZusammenfassung des bisherigen Gesprächs:\n" + summ["text"]
        else:
            recent = older[-10:] + recent
            while recent and recent[0]["role"] != "user":
                recent.pop(0)
            if summ.get("text"):
                system += "\n\nZusammenfassung des Gesprächs davor:\n" + summ["text"]
    msgs = [{"role": m["role"], "content": m["content"]} for m in recent]
    ctx = {"dev": dev, "person": person, "origin": "gespräch", "text": text}
    if not _flag(_secrets_load(), "chat_external", True) or not [c for c in _ai_confs() if c["model"]]:
        return JSONResponse({"local": True, "system": system, "via": "lokal"})
    if _mcp_servers():
        try:
            await asyncio.wait_for(_mcp_tools(), 8)
        except Exception:  # noqa: BLE001
            pass
    agent_on = st["agent"]
    convo = [{"role": "system", "content": _agent2_system(system, dev) if agent_on else system + (HA_CHAT_HINT if _ha_ready() else "")}] + msgs

    async def gen():
        def sse(d: dict) -> bytes:
            return ("data: " + _json.dumps(d, ensure_ascii=False) + "\n\n").encode()
        yield sse({"t": "start", "person": person})
        try:
            if _ha_ready() and _HA_LIKELY.search(text) and _agent_ok():
                yield sse({"t": "status", "text": "Spricht mit Home Assistant…"})
                res = await tool_run("home_assistant", {"auftrag": text}, ctx)
                c = res.get("_confirm") or {}
                if res.get("_needs_ok"):
                    c = _ask_tool(dev, "home_assistant", {"auftrag": text}, ctx)
                out = c.get("display") or c.get("say") or res.get("ergebnis") or res.get("fehler") or "Erledigt."
                yield sse({"t": "done", "text": out, "say": c.get("say") or out, "confirm": c.get("confirm"), "via": "Home Assistant"})
                return
            if not agent_on:
                conf = next(c for c in _ai_confs() if c["model"])
                full = ""
                async for piece in _ai_stream(conf, convo, 900, 0.6, 45.0):
                    full += piece
                    yield sse({"t": "delta", "text": piece})
                if _ha_ready() and "[[HA]]" in full:
                    a = await ha_agent(text, msgs, dev)
                    yield sse({"t": "done", "text": a.get("display") or a["say"], "say": a["say"], "confirm": a.get("confirm"), "replace": True,
                               "via": "Home Assistant"})
                    return
                yield sse({"t": "done", "text": full, "via": _PROV_NAMES.get(conf["provider"], conf["provider"])})
                return
            async for ev in agent_events(convo, ctx, stream=True):
                if ev["t"] == "local":
                    yield sse({"t": "local", "system": system})
                    return
                yield sse(ev)
        except Exception as exc:  # noqa: BLE001
            print(f"Chat-Stream: {exc}", flush=True)
            yield sse({"t": "error", "text": str(exc)[:200]})

    return StreamingResponse(gen(), media_type="text/event-stream", headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})


# ---------------- Einstellungen, Werkzeugliste, Protokoll, MCP, Routinen ----------------
@app.get("/j/assist")
async def assist_info(request: Request):
    pol = _kv_get("tool_policy", {}) or {}
    tools = []
    for t in list(TOOLS.values()) + list(_mcp_cache["tools"].values()):
        tools.append({"name": t["name"], "desc": t["desc"], "risk": t["risk"], "risk_name": RISK_NAMES.get(t["risk"], t["risk"]),
                      "where": t["where"], "group": t.get("group", ""), "policy": _tool_policy(t["name"], t["risk"]),
                      "custom": t["name"] in pol})
    return JSONResponse({"settings": _as_settings(), "tools": tools, "routines": _routines(), "pc": bool(_pc_target(_device_id(request))),
                         "mcp": [{"name": s.get("name", ""), "url": s["url"], "token": bool(s.get("token")), "off": bool(s.get("off")),
                                  "error": _mcp_cache["errors"].get(s["url"], ""),
                                  "tools": len([1 for t in _mcp_cache["tools"].values() if t["group"] == "MCP: " + (s.get("name") or _mcp_slug(s["url"]))])}
                                 for s in _mcp_servers()],
                         "script_dir": str(PC_SCRIPT_DIR)})


@app.put("/j/assist/settings")
async def assist_settings_put(request: Request):
    try:
        d = await request.json()
    except Exception:  # noqa: BLE001
        return JSONResponse({"detail": "Kein gueltiges JSON"}, status_code=400)
    s = _as_settings()
    for k, v in (d or {}).items():
        if k in ("agent", "voice_id", "summary"):
            s[k] = bool(v)
        elif k == "tone" and v in ("auto", *TONES):
            s[k] = v
        elif k == "music" and v in ("spotify", "youtube", "fxchain"):
            s[k] = v
        elif k == "fx_quality" and v in ("beste", "gut", "spar"):
            s[k] = v
        elif k == "steps":
            try:
                s[k] = max(1, min(12, int(v)))
            except (TypeError, ValueError):
                pass
    _kv_set("assist_settings", s)
    return JSONResponse({"ok": True, "settings": s})


@app.put("/j/assist/policy")
async def assist_policy(request: Request):
    try:
        d = await request.json()
        name, pol = str(d.get("tool", "")), str(d.get("policy", ""))
    except Exception:  # noqa: BLE001
        return JSONResponse({"detail": "Kein gueltiges JSON"}, status_code=400)
    p = _kv_get("tool_policy", {}) or {}
    if pol == "standard":
        p.pop(name, None)
    elif pol in ("sofort", "fragen", "aus"):
        p[name] = pol
    else:
        return JSONResponse({"detail": "sofort, fragen, aus oder standard"}, status_code=400)
    _kv_set("tool_policy", p)
    return JSONResponse({"ok": True})


@app.get("/j/assist/log")
async def assist_log(limit: int = 100, tool: str = ""):
    limit = max(1, min(limit, 500))
    rows = _q("SELECT * FROM tool_log WHERE (?='' OR tool=?) ORDER BY id DESC LIMIT ?", (tool, tool, limit))
    return JSONResponse({"log": rows})


@app.put("/j/assist/routines")
async def assist_routines(request: Request):
    try:
        lst = (await request.json()).get("routines")
        assert isinstance(lst, list)
    except Exception:  # noqa: BLE001
        return JSONResponse({"detail": "routines (Liste) nötig"}, status_code=400)
    out = []
    for r in lst[:40]:
        if not isinstance(r, dict) or not str(r.get("name", "")).strip():
            continue
        out.append({"name": str(r["name"]).strip()[:40],
                    "phrases": [str(p).strip()[:60] for p in (r.get("phrases") or []) if str(p).strip()][:6],
                    "steps": [str(s).strip()[:300] for s in (r.get("steps") or []) if str(s).strip()][:15],
                    "on": bool(r.get("on", True))})
    _kv_set("routines", out)
    return JSONResponse({"ok": True})


@app.post("/j/assist/routines/run")
async def assist_routine_run(request: Request):
    try:
        name = str((await request.json()).get("name", ""))
    except Exception:  # noqa: BLE001
        name = ""
    rt = _routine_find(name)
    if not rt:
        return JSONResponse({"detail": "Unbekannte Routine"}, status_code=404)
    dev = _device_id(request)
    return JSONResponse(await routine_run(rt, {"dev": dev, "person": _person_of(dev), "origin": "routine"}))


@app.put("/j/assist/mcp")
async def assist_mcp(request: Request):
    try:
        lst = (await request.json()).get("servers")
        assert isinstance(lst, list)
    except Exception:  # noqa: BLE001
        return JSONResponse({"detail": "servers (Liste) nötig"}, status_code=400)
    old = {s["url"]: s for s in _mcp_servers()}
    out = []
    for s in lst[:15]:
        url = str((s or {}).get("url", "")).strip()
        if not _re.match(r"^https?://", url):
            continue
        tok = str(s.get("token") or "")
        if tok == "***":
            tok = (old.get(url) or {}).get("token", "")
        out.append({"name": str(s.get("name") or "").strip()[:30] or _urlparse(url).hostname or "mcp", "url": url, "token": tok,
                    "off": bool(s.get("off"))})
    _kv_set("mcp_servers", out)
    await _mcp_tools(force=True)
    return JSONResponse({"ok": True, "errors": _mcp_cache["errors"], "tools": len(_mcp_cache["tools"])})


@app.on_event("startup")
async def _start_assist() -> None:
    if PREFS_UPSTREAM:
        return
    _as_init()


# ---------------- Home Assistant: Jarvis als Sprachassistent (Assist) ----------------
# Die Integration custom_components/jarvis in Home Assistant schickt jeden Satz hierher. Jarvis antwortet genau wie im
# HUD: erst die festen Befehle (Timer, Wecker, "Ja"/"Nein" auf Rueckfragen ...), dann das Gespraech mit Werkzeugen.
HA_ASSIST_DEV = "homeassistant"
_ha_conv: dict[str, dict] = {}  # Gespraechsverlauf je HA-Gespraech (conversation_id), nur im Speicher
HA_CONV_TTL = 15 * 60


def _ha_conv_get(cid: str) -> list[dict]:
    now = time.time()
    for k in [k for k, v in _ha_conv.items() if now - v["t"] > HA_CONV_TTL]:
        _ha_conv.pop(k, None)
    c = _ha_conv.setdefault(cid, {"t": now, "msgs": []})
    c["t"] = now
    return c["msgs"]


def _speech_text(t: str) -> str:
    """Antwort fuer die Sprachausgabe: ohne Markdown, Links und Emojis."""
    t = _re.sub(r"```[\s\S]*?```", "", t or "")
    t = _re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", t)
    t = _re.sub(r"https?://\S+", "", t)
    t = _re.sub(r"[*_`#>|]+", "", t)
    t = _re.sub(r"[\U0001F000-\U0001FAFF☀-➿️]", "", t)
    t = _re.sub(r"^\s*[-•]\s+", "", t, flags=_re.M)
    return _re.sub(r"[ \t]+", " ", _re.sub(r"\n{2,}", "\n", t)).strip()


async def _ha_assist_run(text: str, hist: list[dict]) -> dict:
    """Ein Satz aus Home Assistant -> Antwort. Geht intern ueber /j/intent und /j/chat/stream (wie das HUD)."""
    headers = {"X-Jarvis-Device": HA_ASSIST_DEV, "User-Agent": "Home Assistant (Jarvis-Integration)"}
    if PASSWORD:
        headers["Authorization"] = "Basic " + base64.b64encode(f"jarvis:{PASSWORD}".encode()).decode()
    tr = httpx.ASGITransport(app=app, client=("127.0.0.1", 0))
    async with httpx.AsyncClient(transport=tr, base_url="http://jarvis.intern", headers=headers, timeout=180.0) as c:
        r = await c.post("/j/intent", json={"text": text})
        d = r.json() if r.status_code == 200 else {}
        if d.get("handled"):
            return {"text": d.get("display") or d.get("say") or "Erledigt.", "say": d.get("say") or "",
                    "confirm": d.get("confirm"), "via": "Jarvis"}
        r = await c.post("/j/chat/stream", json={"messages": hist})
        if r.status_code != 200:
            return {"text": f"Das ging nicht, {USER_TITLE}: {r.text[:200]}", "error": True}
        if r.headers.get("content-type", "").startswith("application/json"):
            evs = [r.json()]
        else:
            evs = []
            for line in r.text.splitlines():
                if line.startswith("data: "):
                    try:
                        evs.append(_json.loads(line[6:]))
                    except ValueError:
                        pass
    full, done = "", {}
    for ev in evs:
        if ev.get("t") == "delta":
            full += ev.get("text", "")
        elif ev.get("t") in ("done", "error") or ev.get("local"):
            done = ev
        elif ev.get("t") == "local":
            done = {"local": True, "system": ev.get("system", "")}
    if done.get("local"):  # keine externe KI erreichbar: lokales Modell auf dem Server
        msgs = [{"role": "system", "content": done.get("system") or chat_system_prompt()}] + \
               [{"role": m["role"], "content": m["content"]} for m in hist[-12:]]
        a = await ai_chat(msgs, 600, 0.6, external=False, timeout=90.0)
        if not a.get("text"):
            return {"text": f"Ich erreiche gerade kein KI-Modell, {USER_TITLE}.", "error": True}
        return {"text": a["text"], "via": "lokal"}
    if done.get("t") == "error":
        return {"text": f"Da ist etwas schiefgegangen, {USER_TITLE}: {done.get('text', '')}", "error": True}
    out = done.get("text") or full
    return {"text": out.strip() or "Erledigt.", "say": done.get("say") or "", "confirm": done.get("confirm"),
            "via": done.get("via", "")}


@app.get("/j/ha/assist")
async def ha_assist_info():
    """Verbindungstest der Home-Assistant-Integration."""
    return JSONResponse({"ok": True, "name": "Jarvis", "version": _current_version()[:12],
                         "ha": _ha_ready(), "ki": bool([c for c in _ai_confs() if c["model"]])})


@app.post("/j/ha/assist")
async def ha_assist(request: Request):
    """Home Assistant (Assist) -> Jarvis. Rein: {"text", "conversation_id", "language"}.
    Raus: {"speech", "text", "conversation_id", "continue": true wenn Jarvis auf "Ja"/"Nein" wartet}."""
    try:
        d = await request.json()
    except Exception:  # noqa: BLE001
        return JSONResponse({"detail": "Kein gueltiges JSON"}, status_code=400)
    text = str(d.get("text") or "").strip()[:2000]
    cid = str(d.get("conversation_id") or "").strip()[:80] or _secrets.token_hex(8)
    if not text:
        return JSONResponse({"detail": "Kein Text"}, status_code=400)
    hist = _ha_conv_get(cid)
    hist.append({"role": "user", "content": text, "ts": time.time()})
    del hist[:-30]
    try:
        res = await _ha_assist_run(text, list(hist))
    except Exception as exc:  # noqa: BLE001
        print(f"HA-Assist: {exc}", flush=True)
        res = {"text": f"Da ist etwas schiefgegangen, {USER_TITLE}.", "error": True}
    shown = res.get("text") or ""
    if not res.get("error"):
        hist.append({"role": "assistant", "content": shown, "ts": time.time()})
    speech = _speech_text(res.get("say") or shown) or "Erledigt."
    return JSONResponse({"speech": speech, "text": shown, "conversation_id": cid, "continue": bool(res.get("confirm")),
                         "via": res.get("via", ""), "error": bool(res.get("error"))})


@app.api_route("/{path:path}", methods=["GET", "HEAD"])
async def weltblick_fallback(path: str, request: Request):
    """Alles, was das HUD nicht kennt, gehoert zum Weltblick (er nutzt ein paar Pfade ohne /weltblick/)."""
    if not (WB_URL or WB_REMOTE) or path.startswith(("j/", "local/")):
        return JSONResponse({"detail": "Not Found"}, status_code=404)
    return await _wb_forward(request, "/" + path, fallback_base=True)


# =====================================================================
# Alles, was Jarvis von selbst im Hintergrund tut, als Gedanke zeigen (Menue "Gedanken", Gehirn).
# Lernlaeufe, Dokumente einlesen, 3D-Modell bauen, Werkzeuge, Routinen, Zuhoer-Auswertung, Mails pruefen ...
# Jede Arbeit laeuft in einer eigenen asyncio-Aufgabe: "Beenden" bricht sie ab, "Pausieren" haelt sie vor
# dem naechsten KI-Aufruf bzw. Teilschritt an und friert gestartete Programme (z. B. Photogrammetrie) ein.
# Kurze Routine-Laeufe ohne Ergebnis (z. B. Lernlauf ohne Neues) verschwinden wieder aus der Liste.
# Die Funktionen werden hier am Ende umhuellt, ihr Code selbst bleibt unveraendert.
# =====================================================================
_bg_cur: _contextvars.ContextVar = _contextvars.ContextVar("jarvis_bg_job", default=None)
_bg_jobs: dict[int, "_BgJob"] = {}
_bg_files: set[int] = set()
BG_DEVICE = "jarvis"
BG_SHOW_AFTER = 3.0   # Routine-Laeufe erst zeigen, wenn sie laenger dauern
BG_KEEP = 150         # so viele selbst gestartete Gedanken bleiben in der Liste


class _BgStop:
    """Steht in _task_jobs: "Beenden" ruft cancel() und merkt sich, dass der Nutzer es war."""

    def __init__(self, job: "_BgJob"):
        self.job = job

    def cancel(self, *a) -> bool:
        self.job.user_stop = True
        self.job.resume_pids()
        return self.job.task.cancel() if self.job.task else False

    def done(self) -> bool:
        return bool(self.job.task and self.job.task.done())


class _BgJob:
    def __init__(self, title: str, steps: list[str] | None = None):
        self.title, self.steps = title[:300], list(steps or [])
        self.tid: int | None = None
        self.task: asyncio.Task | None = None
        self.user_stop = False
        self.alive = True
        self.pids: set[int] = set()
        self.cur = 0           # laufender Gedanke (thoughts.id)
        self.pending = ""      # Notiz, bevor der Gedanke sichtbar ist
        self.t0 = time.time()

    # --- sichtbar machen ---
    def show(self) -> int | None:
        if self.tid or not self.alive:
            return self.tid
        try:
            self.tid = _q("INSERT INTO tasks(ts, device, text, files, status) VALUES(?, ?, ?, '[]', 'denkt')",
                          (self.t0, BG_DEVICE, self.title))
            for i, s in enumerate(self.steps or ["Arbeitet"], 1):
                _q("INSERT INTO thoughts(task, n, kind, title, prompt, deps, web) VALUES(?, ?, 'schritt', ?, '', '[]', 0)",
                   (self.tid, i, s[:60]))
        except Exception as exc:  # noqa: BLE001 - Tabellen fehlen (z. B. am PC): einfach unsichtbar weiterarbeiten
            print(f"Gedanke anlegen: {exc}", flush=True)
            self.tid = None
            return None
        _bg_jobs[self.tid] = self
        _task_jobs[self.tid] = _BgStop(self)  # type: ignore[assignment]
        self.step(1)
        if self.pending:
            self.note(self.pending)
        emit("task", {"id": self.tid, "status": "denkt"})
        return self.tid

    def step(self, n: int) -> None:
        """Teilschritt n laeuft, alle davor sind fertig."""
        if not self.tid:
            return
        now = time.time()
        for t in _q("SELECT id, n, status, started FROM thoughts WHERE task=? AND kind='schritt' ORDER BY n", (self.tid,)):
            if t["n"] < n and t["status"] in ("wartet", "denkt"):
                _thought_set(t["id"], status="fertig", started=t["started"] or now, ended=now)
            elif t["n"] == n and t["status"] == "wartet":
                _thought_set(t["id"], status="denkt", started=now)
                self.cur = t["id"]
        emit("thought", {"task": self.tid, "id": self.cur, "status": "denkt"})

    def note(self, text: str) -> None:
        text = str(text or "").strip()
        if not text:
            return
        if not self.tid or not self.cur:
            self.pending = text
            return
        _thought_set(self.cur, output=text[:2000])

    async def nested(self, title: str, factory, summary=None):
        """Teil einer laufenden Arbeit (z. B. Werkzeug in einer Routine): eigener Gedanke in derselben Aufgabe."""
        await self.gate()
        self.show()
        thid = None
        if self.tid:
            n = ((_q("SELECT MAX(n) AS n FROM thoughts WHERE task=?", (self.tid,), one=True) or {}).get("n") or 0) + 1
            thid = _q("INSERT INTO thoughts(task, n, kind, title, prompt, deps, web, status, started) "
                      "VALUES(?, ?, 'teil', ?, '', '[]', 0, 'denkt', ?)", (self.tid, n, title[:60], time.time()))
            emit("thought", {"task": self.tid, "id": thid, "status": "denkt"})
        try:
            res = await factory()
        except asyncio.CancelledError:
            if thid:
                _thought_set(thid, status="abgebrochen", ended=time.time())
            raise
        except Exception as exc:  # noqa: BLE001
            if thid:
                _thought_set(thid, status="Fehler", output=str(exc)[:500], ended=time.time())
            raise
        if thid:
            st, txt = _bg_summary(summary, res)
            _thought_set(thid, status=st, output=txt[:2000], ended=time.time())
            emit("thought", {"task": self.tid, "id": thid, "status": st})
        return res

    async def gate(self) -> None:
        if self.tid:
            await task_gate(self.tid)

    # --- Programme einfrieren / weiterlaufen lassen ---
    def _procs(self) -> list:
        out = []
        for pid in list(self.pids):
            try:
                p = psutil.Process(pid)
                out += [p] + p.children(recursive=True)
            except psutil.Error:
                self.pids.discard(pid)
        return out

    def suspend_pids(self) -> None:
        for p in self._procs():
            try:
                p.suspend()
            except psutil.Error:
                pass

    def resume_pids(self) -> None:
        for p in self._procs():
            try:
                p.resume()
            except psutil.Error:
                pass

    # --- Ende ---
    def finish(self, status: str, result: str) -> None:
        self.alive = False
        if not self.tid:
            return
        now = time.time()
        if status == "fertig":
            _q("UPDATE thoughts SET status='fertig', ended=?, started=COALESCE(started, ?) WHERE task=? AND status IN ('wartet', 'denkt')",
               (now, now, self.tid))
        else:
            if self.cur and status == "Fehler":
                _thought_set(self.cur, status="Fehler", output=result[:500], ended=now)
            _q("UPDATE thoughts SET status='abgebrochen', ended=? WHERE task=? AND status IN ('wartet', 'denkt')", (now, self.tid))
        _q("UPDATE tasks SET status=?, result=?, ended=? WHERE id=?", (status, result[:20000], now, self.tid))
        self._forget()
        emit("task", {"id": self.tid, "status": status})
        _bg_prune()

    def drop(self) -> None:
        """Nichts Nennenswertes passiert: wieder aus der Liste nehmen."""
        self.alive = False
        if not self.tid:
            return
        _q("DELETE FROM thoughts WHERE task=?", (self.tid,))
        _q("DELETE FROM tasks WHERE id=?", (self.tid,))
        self._forget()
        emit("task", {"id": self.tid, "status": "gelöscht"})

    def _forget(self) -> None:
        _bg_jobs.pop(self.tid, None)
        _task_jobs.pop(self.tid, None)
        _task_paused.pop(self.tid, None)


def _bg_prune() -> None:
    try:
        old = _q("SELECT id FROM tasks WHERE device=? AND status!='denkt' ORDER BY id DESC LIMIT -1 OFFSET ?", (BG_DEVICE, BG_KEEP))
        for r in old:
            _q("DELETE FROM thoughts WHERE task=?", (r["id"],))
            _q("DELETE FROM tasks WHERE id=?", (r["id"],))
    except Exception:  # noqa: BLE001
        pass


def _bg_summary(summary, res) -> tuple[str, str]:
    """(Status, Ergebnistext) aus dem Rueckgabewert. summary darf ("Fehler", "…") oder nur Text liefern."""
    try:
        out = summary(res) if summary else ""
    except Exception:  # noqa: BLE001
        out = ""
    if isinstance(out, tuple):
        return out[0], str(out[1] or "")
    if not out and res not in (None, "", {}, []):
        out = res if isinstance(res, str) else _json.dumps(res, ensure_ascii=False, default=str)[:1500]
    return "fertig", str(out or "Erledigt.")


async def bg_run(title, factory, *, steps=None, keep=True, nest=False, quiet=None, summary=None, on_cancel=None, watch=None):
    """Arbeit als Gedanke ausfuehren.
    keep=True: immer zeigen. keep="auto": erst nach BG_SHOW_AFTER s zeigen und wieder entfernen, wenn quiet(Ergebnis) wahr ist.
    nest=True: innerhalb einer anderen Hintergrund-Arbeit nur ein Teil-Gedanke. on_cancel: Rueckgabe nach "Beenden".
    watch(job): laeuft nebenher (z. B. Fortschritt abfragen)."""
    if PREFS_UPSTREAM:
        return await factory()
    parent = _bg_cur.get()
    if parent is not None and parent.alive and nest:
        return await parent.nested(title, factory, summary)
    job = _BgJob(title, steps)

    async def body():
        _bg_cur.set(job)
        return await factory()
    job.task = asyncio.create_task(body())
    if keep is True:
        job.show()
    w = asyncio.create_task(watch(job)) if watch else None
    try:
        if not job.tid:
            done, _ = await asyncio.wait({job.task}, timeout=BG_SHOW_AFTER)
            if not done:
                job.show()
        res = await job.task
    except asyncio.CancelledError:
        if not job.user_stop:  # Server faehrt herunter o. ae.: Arbeit mit abbrechen
            job.task.cancel()
            job.finish("abgebrochen", "Abgebrochen.")
            raise
        job.finish("abgebrochen", "Beendet.")
        event(f"Gedanke beendet: {title[:80]}")
        return on_cancel() if callable(on_cancel) else on_cancel
    except Exception as exc:  # noqa: BLE001
        job.show()
        job.finish("Fehler", f"Hat nicht geklappt: {exc}"[:500])
        raise
    else:
        try:
            q = bool(quiet(res)) if quiet else False
        except Exception:  # noqa: BLE001
            q = False
        st, txt = _bg_summary(summary, res)
        if keep == "auto" and q and st == "fertig":
            job.drop()
        else:
            job.show()
            job.finish(st, txt)
        return res
    finally:
        if w:
            w.cancel()
        job.resume_pids()


def bg_note(text: str) -> None:
    """Aus einer laufenden Arbeit heraus kurz sagen, was gerade passiert."""
    j = _bg_cur.get()
    if j is not None:
        j.note(text)


async def bg_gate() -> None:
    """Haelt an, solange die laufende Hintergrund-Arbeit pausiert ist."""
    j = _bg_cur.get()
    if j is not None:
        await j.gate()


# Pausieren friert auch Programme ein, die die Arbeit gestartet hat
_task_pause_bg_org = task_pause


def task_pause(tid: int, on: bool) -> bool:  # noqa: F811
    ok = _task_pause_bg_org(tid, on)
    j = _bg_jobs.get(tid)
    if ok and j:
        j.suspend_pids() if on else j.resume_pids()
    return ok


class _BgPopen(_subprocess.Popen):
    """Merkt sich gestartete Programme bei der laufenden Hintergrund-Arbeit (auch asyncio-Subprozesse)."""

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        j = _bg_cur.get()
        if j is not None and getattr(self, "pid", None):
            j.pids.add(self.pid)


if not PREFS_UPSTREAM:
    _subprocess.Popen = _BgPopen  # type: ignore[misc]


def _bg_wrap(name: str, title, **opts):
    """Globale Funktion `name` umhuellen. title(*args, **kw) -> Titel; Optionen wie bg_run, Funktionen bekommen die Argumente."""
    org = globals()[name]

    async def wrapper(*a, **kw):
        o = {}
        for k, v in opts.items():
            o[k] = (lambda f: (lambda *x: f(a, kw, *x)))(v) if callable(v) and k in ("summary", "quiet", "watch", "on_cancel") else v
        if callable(o.get("on_cancel")):
            oc = o["on_cancel"]
            o["on_cancel"] = lambda: oc()
        try:
            t = title(*a, **kw)
        except Exception:  # noqa: BLE001
            t = name
        return await bg_run(t, lambda: org(*a, **kw), **o)
    wrapper.__wrapped__ = org  # type: ignore[attr-defined]
    globals()[name] = wrapper


# Pausieren greift vor jedem KI-Aufruf, jeder Websuche und jeder Bildbeschreibung
def _bg_gated(name: str) -> None:
    org = globals()[name]

    async def gated(*a, **kw):
        await bg_gate()
        return await org(*a, **kw)
    gated.__wrapped__ = org  # type: ignore[attr-defined]
    globals()[name] = gated


for _n in ("ai_chat", "web_search", "vision_describe"):
    _bg_gated(_n)


_LEARN_KEYS = ("notes", "search", "docs", "facts", "reread", "geordnet", "doppelt", "sources",
               "termine", "gewohnheiten", "raeume", "neu", "entdeckt")


def _num_sum(d) -> float:
    """Wie viel ist passiert? Zaehlt nur echte Arbeit (nicht "offen" oder Zeitstempel)."""
    if isinstance(d, (int, float)) and not isinstance(d, bool):
        return d
    if isinstance(d, dict):
        return sum(_num_sum(v) for k, v in d.items() if k in _LEARN_KEYS or isinstance(v, dict))
    if isinstance(d, list):
        return len(d)
    return 0


def _kv_text(d: dict, names: dict) -> str:
    parts = [f"{names.get(k, k)}: {v}" for k, v in (d or {}).items()
             if k in _LEARN_KEYS and isinstance(v, (int, float)) and not isinstance(v, bool) and v]
    return ", ".join(parts) or "Nichts Neues."


# ---------------- 3D-Modell bauen ----------------
def _bg_scan_title(sid: str) -> str:
    j = _scan_load(sid) or {}
    return f"3D-Modell bauen: {j.get('name') or sid}"


async def _bg_scan_watch(a, kw, job: _BgJob) -> None:
    sid = a[0] if a else kw.get("sid")
    last = None
    while True:
        await asyncio.sleep(2)
        j = _scan_load(sid) or {}
        pr, msg = int(j.get("progress") or 0), str(j.get("msg") or "")
        if (pr, msg) != last:
            last = (pr, msg)
            job.step(1 if pr < 5 else 2 if pr < 98 else 3)
            job.note(f"{pr} % · {msg}" if msg else f"{pr} %")


def _bg_scan_done(a, kw, _res):
    j = _scan_load(a[0] if a else kw.get("sid")) or {}
    if j.get("status") == "fertig":
        d = j.get("dims_mm") or []
        return "fertig", str(j.get("msg") or "Fertig.") + (f"\n\nGröße: {' × '.join(str(round(x)) for x in d)} mm" if d else "")
    return "Fehler", str(j.get("msg") or "Hat nicht geklappt.")


def _bg_scan_cancel(a, kw):
    j = _scan_load(a[0] if a else kw.get("sid"))
    if j and j.get("status") == "läuft":
        j.update(status="fehler", msg="Von dir beendet.")
        _scan_save(j)
        emit("scan3d", _scan_public(j))


_bg_wrap("_scan_run", _bg_scan_title, steps=["Fotos vorbereiten", "3D-Modell bauen", "Druckfertig machen"],
         watch=_bg_scan_watch, summary=_bg_scan_done, on_cancel=_bg_scan_cancel)


# ---------------- Dokumente einlesen ----------------
def _bg_file_title(fid: int) -> str:
    f = _q("SELECT name FROM files WHERE id=?", (fid,), one=True) or {}
    return f"„{f.get('name') or 'Datei'}“ einlesen"


async def _bg_file_watch(a, kw, job: _BgJob) -> None:
    fid = a[0] if a else kw.get("fid")
    _bg_files.add(fid)
    try:
        last = ""
        while True:
            await asyncio.sleep(1)
            s = _file_steps.get(fid, "")
            if s and s != last:
                last = s
                job.note(s)
    finally:
        _bg_files.discard(fid)


def _bg_file_done(a, kw, _res):
    f = _q("SELECT status, how, name FROM files WHERE id=?", (a[0] if a else kw.get("fid"),), one=True) or {}
    if f.get("status") == "Fehler":
        return "Fehler", f"Konnte „{f.get('name')}“ nicht lesen: {f.get('how') or ''}"
    return "fertig", f"„{f.get('name')}“ ist eingelesen" + (f" ({f['how']})." if f.get("how") else ".")


def _bg_file_cancel(a, kw):
    fid = a[0] if a else kw.get("fid")
    _q("UPDATE files SET status='Fehler', how='Abgebrochen' WHERE id=? AND status='verarbeite'", (fid,))
    emit("files", {"id": fid, "status": "Fehler"})


_bg_wrap("_file_process", _bg_file_title, watch=_bg_file_watch, summary=_bg_file_done, on_cancel=_bg_file_cancel)
_bg_wrap("link_add", lambda url, *a, **kw: f"Link einlesen: {str(url)[:120]}", nest=True,
         summary=lambda a, kw, r: ("Fehler", str(r.get("msg") or r.get("detail") or "")) if isinstance(r, dict) and r.get("ok") is False
         else str((r or {}).get("msg") or "Link übernommen.") if isinstance(r, dict) else "Erledigt.",
         on_cancel=lambda a, kw: {"ok": False, "msg": "Abgebrochen."})


# ---------------- Lernen und Gedaechtnis ----------------
_LEARN_NAMES = {"notes": "Notizen", "search": "Websuchen", "docs": "Dokumente", "facts": "neue Fakten", "reread": "neu gelesen",
                "neu": "neue Einträge", "geordnet": "geordnet", "doppelt": "doppelte zusammengelegt",
                "sources": "aus Diensten", "termine": "Termine", "gewohnheiten": "Gewohnheiten", "raeume": "Räume"}
_bg_wrap("learn_once", lambda *a, **kw: "Lernlauf: aus Gesprächen und Diensten lernen", keep="auto",
         quiet=lambda a, kw, r: _num_sum(r) <= 0, summary=lambda a, kw, r: _kv_text(r, _LEARN_NAMES),
         on_cancel=lambda a, kw: {})
_bg_wrap("mem_organize", lambda *a, **kw: "Gedächtnis ordnen", keep="auto", nest=True,
         quiet=lambda a, kw, r: not (r or {}).get("geordnet") and not (r or {}).get("doppelt"),
         summary=lambda a, kw, r: _kv_text(r, _LEARN_NAMES),
         on_cancel=lambda a, kw: {"geordnet": 0, "doppelt": 0, "offen": 0})
_bg_wrap("learn_sources", lambda *a, **kw: "Aus Diensten lernen (Kalender, Home Assistant)", keep="auto", nest=True,
         quiet=lambda a, kw, r: _num_sum(r) <= 0, summary=lambda a, kw, r: _kv_text({k: _num_sum(v) for k, v in (r or {}).items()}, _LEARN_NAMES),
         on_cancel=lambda a, kw: {})
_bg_wrap("diary_make", lambda day, *a, **kw: f"Tagebuch schreiben: {day.strftime('%d.%m.%Y') if hasattr(day, 'strftime') else day}",
         keep="auto", quiet=lambda a, kw, r: not r, summary=lambda a, kw, r: str(r or "")[:1500])
_bg_wrap("ha_auto_analyze", lambda *a, **kw: "Home Assistant: Gewohnheiten auswerten", keep="auto",
         quiet=lambda a, kw, r: not r, summary=lambda a, kw, r: f"{r} Automationen vorgeschlagen." if r else "Nichts Neues.", on_cancel=lambda a, kw: 0)
_bg_wrap("mail_watch_once", lambda *a, **kw: "Neue Mails prüfen", keep="auto",
         quiet=lambda a, kw, r: not r, summary=lambda a, kw, r: f"{r} neue Mails angesehen." if r else "Keine neuen Mails.", on_cancel=lambda a, kw: 0)
_bg_wrap("ha_todo_sync", lambda *a, **kw: "Aufgabenliste mit Home Assistant abgleichen", keep="auto",
         quiet=lambda a, kw, r: True, on_cancel=lambda a, kw: _todo)
_bg_wrap("_conv_update", lambda *a, **kw: "Gespräch zusammenfassen", keep="auto", quiet=lambda a, kw, r: True)


# ---------------- Vorschlaege, Zuhoer-Modus, Routinen, Werkzeuge ----------------
_bg_wrap("_suggest_run", lambda sg, *a, **kw: f"Vorschlag ausführen: {str((sg or {}).get('title') or '')[:100]}",
         summary=lambda a, kw, r: str(r or "Erledigt."), on_cancel=lambda a, kw: "Abgebrochen.")
_bg_wrap("_listen_stop", lambda dev, *a, **kw: "Zuhör-Modus auswerten (Notizen, Aufgaben)",
         keep="auto", quiet=lambda a, kw, r: bool(kw.get("drop") or (len(a) > 2 and a[2]))
         or "höre gerade nicht" in str((r or {}).get("say") or ""),
         summary=lambda a, kw, r: str((r or {}).get("say") or "Ausgewertet."),
         on_cancel=lambda a, kw: {"handled": True, "say": "Auswertung abgebrochen.", "listen": "stop"})


_bg_wrap("routine_run", lambda rt, *a, **kw: f"Routine „{str((rt or {}).get('name') or '')[:60]}“", nest=True,
         summary=lambda a, kw, r: str((r or {}).get("say") or "Ausgeführt.")[:1500],
         on_cancel=lambda a, kw: {"handled": True, "say": "Routine abgebrochen."})


def _bg_tool_sum(a, kw, r):
    if isinstance(r, dict) and r.get("fehler"):
        return "Fehler", str(r["fehler"])
    return _json.dumps(r, ensure_ascii=False, default=str)[:1500] if not isinstance(r, str) else r[:1500]


_bg_wrap("tool_run", lambda name, *a, **kw: f"Werkzeug: {name}", nest=True, keep="auto",
         quiet=lambda a, kw, r: isinstance(r, dict) and bool(r.get("_needs_ok")),  # wartet auf "Ja": erst die Ausfuehrung zaehlt
         summary=_bg_tool_sum, on_cancel=lambda a, kw: {"fehler": "Von dir beendet."})


# ---------------- Anzeige-Fenster: alles, was Jarvis zeigt ("Zeig mir …") ----------------
# Jede Bitte mit "zeig"/"anzeigen" (oder "öffne die Datei …") landet in einem Anzeige-Fenster im HUD:
# Bilder aus dem Netz, eigene Dateien (Jarvis-Dokumente oder Dateien am PC), Listen (z. B. Kameras), Text, Webseiten.
# Antwort ans HUD: "show": {"type": "images|file|list|text|web", "title": "...", ...}. Das HUD öffnet dafür ein Fenster
# (mehrfach, verschiebbar, andockbar, durchsichtig). Kein Fenster nötig (Timer, Licht …) -> wie bisher.
import mimetypes as _mimetypes

SHOW_DIR = DATA_DIR / "show"
SHOW_PC_MAX_MB = 8
SHOW_UA = {"User-Agent": "Jarvis-HUD/1.0 (persoenlicher Assistent)"}
_SHOW_VERB = _re.compile(r"\b(zeig\w*|anzeig\w*|show me)\b|\b(öffne|oeffne)\b.*\b(datei|dokument|pdf|bild|foto|ordner)\b", _re.I)
_SHOW_FILE = _re.compile(r"\b(datei|dokument|pdf|ordner)\b|\w\.(png|jpe?g|gif|webp|svg|pdf|txt|md|docx?|xlsx?|pptx?|csv|mp4|mp3)\b", _re.I)
_SHOW_FILE_NAME = _re.compile(r"\b(?:datei|dokument|pdf|ordner|bild|foto)\w*\s+(?:namens\s+|mit dem namen\s+|von\s+)?[„\"'“]?(.+?)[“\"'”]?[\s.!?]*$", _re.I)
_SHOW_CAMS = _re.compile(r"\b(kameras?|cameras?|cams|webcams?|livecams?|verkehrskameras?|stadtkameras?)\b", _re.I)
_SHOW_LIST = _re.compile(r"\b(liste\w*|übersicht|tabelle|alle|welche)\b", _re.I)
_SHOW_IMG = _re.compile(r"\b(bild|bilder|foto|fotos|photo|photos)\b|\bzeig\w*\s+(?:mir\s+|uns\s+)?(?:mal\s+)?(?:ein|eine|einen|einem)\s+(?!liste|übersicht|tabelle)", _re.I)
_SHOW_OWN = _re.compile(r"\b(mein\w*|unser\w*|von mir|hochgeladen\w*)\b", _re.I)
# Diese Wünsche haben eigene Fenster oder Kacheln (Globus, Timer, Mails …): erst die bisherigen Befehle fragen
_SHOW_KNOWN = _re.compile(r"\b(timer|wecker|erinnerung\w*|notiz\w*|aufgabe\w*|termin\w*|kalender|mails?|e-mails?|nachrichten|news|"
                          r"vorschl\w*|funktion\w*|erweiterung\w*|einstellung\w*|routine\w*|gedanken|gedächtnis|verlauf|weltblick|globus)\b", _re.I)


def _show_clean_query(text: str) -> str:
    q = _re.sub(r"^\s*(hey\s+)?(jarvis[\s,]*)?(kannst du\s+|könntest du\s+|bitte\s+)?", "", text, flags=_re.I)
    q = _re.sub(r"\b(zeig\w*|anzeig\w*|show me|öffne|oeffne)\b\s*(mir|uns|mal|bitte|doch|kurz|\s)*", "", q, flags=_re.I)
    return q.strip(" ,.!?").strip() or text.strip()


def _show_blob_save(raw: bytes, name: str) -> str:
    SHOW_DIR.mkdir(parents=True, exist_ok=True)
    now = time.time()
    for p in SHOW_DIR.glob("*"):  # alte Anzeigen nach einem Tag weg
        try:
            if now - p.stat().st_mtime > 86400:
                p.unlink()
        except OSError:
            pass
    ext = Path(name).suffix.lower()[:10] if _re.match(r"^\.[a-z0-9]{1,9}$", Path(name).suffix.lower()) else ""
    tok = _secrets.token_urlsafe(12) + ext
    (SHOW_DIR / tok).write_bytes(raw)
    return tok


@app.get("/j/show/blob/{tok}")
async def show_blob(tok: str):
    if not _re.match(r"^[A-Za-z0-9_-]{10,40}(\.[a-z0-9]{1,9})?$", tok):
        return JSONResponse({"detail": "Nicht gefunden"}, status_code=404)
    p = SHOW_DIR / tok
    if not p.is_file():
        return JSONResponse({"detail": "Nicht mehr vorhanden"}, status_code=404)
    mime = _mimetypes.guess_type(p.name)[0] or "application/octet-stream"
    return FileResponse(p, media_type=mime, headers={"Cache-Control": "private, max-age=86400"})


async def _show_images(q: str, q_en: str = "", n: int = 24) -> list[dict]:
    """Freie Bilder ohne Schlüssel: Openverse (CC-Lizenzen) und Wikimedia Commons."""
    out: list[dict] = []
    async with httpx.AsyncClient(timeout=15.0, headers=SHOW_UA, follow_redirects=True) as c:
        async def openverse():
            r = await c.get("https://api.openverse.org/v1/images/", params={"q": q_en or q, "page_size": n, "mature": "false"})
            r.raise_for_status()
            return [{"src": x.get("url"), "thumb": x.get("thumbnail") or x.get("url"), "title": x.get("title") or "",
                     "credit": " · ".join(v for v in (x.get("creator"), (x.get("license") or "").upper() and "CC " + (x.get("license") or "").upper()) if v),
                     "link": x.get("foreign_landing_url") or x.get("url")} for x in r.json().get("results", []) if x.get("url")]

        async def commons(term):
            r = await c.get("https://commons.wikimedia.org/w/api.php", params={
                "action": "query", "format": "json", "generator": "search", "gsrnamespace": 6, "gsrlimit": n,
                "gsrsearch": f"{term} filetype:bitmap", "prop": "imageinfo", "iiprop": "url|extmetadata",
                "iiextmetadatafilter": "Artist|LicenseShortName", "iiurlwidth": 480})
            r.raise_for_status()
            pages = sorted((r.json().get("query") or {}).get("pages", {}).values(), key=lambda p: p.get("index", 0))
            res = []
            for p in pages:
                ii = (p.get("imageinfo") or [{}])[0]
                if not ii.get("url"):
                    continue
                meta = ii.get("extmetadata") or {}
                artist = _re.sub(r"<[^>]+>", "", (meta.get("Artist") or {}).get("value", ""))[:60]
                lic = (meta.get("LicenseShortName") or {}).get("value", "")
                res.append({"src": ii["url"], "thumb": ii.get("thumburl") or ii["url"],
                            "title": _re.sub(r"^File:|\.\w+$", "", p.get("title", "")), "credit": " · ".join(v for v in (artist, lic) if v),
                            "link": ii.get("descriptionurl") or ii["url"]})
            return res

        jobs = [openverse(), commons(q_en or q)] + ([commons(q)] if q_en and q_en.lower() != q.lower() else [])
        for res in await asyncio.gather(*jobs, return_exceptions=True):
            if isinstance(res, Exception):
                print(f"Bildersuche: {res}", flush=True)
                continue
            out += res
    seen, uniq = set(), []
    for x in out:
        if x["src"] not in seen:
            seen.add(x["src"])
            uniq.append(x)
    return uniq[:n * 2]


async def _show_plan(text: str) -> dict:
    """KI: was soll gezeigt werden? Liefert art, suche (deutsch), suche_en, titel."""
    prompt = ("Der Nutzer will, dass Jarvis ihm etwas in einem Anzeige-Fenster zeigt. Bestimme, was. Antworte NUR mit JSON: "
              '{"art": "bilder|datei|liste|text|webseite", "suche": "Suchbegriff deutsch", "suche_en": "search term english", '
              '"titel": "kurzer Fenstertitel", "url": "nur bei webseite, sonst leer"}. '
              "bilder = Fotos/Bilder von etwas (Tiere, Orte, Dinge, Personen des öffentlichen Lebens). datei = eine Datei oder ein "
              "Ordner des Nutzers. liste = mehrere Einträge (z. B. Kameras, Restaurants, Termine von Veranstaltungen). "
              "text = Erklärung, Rezept, Anleitung, Fakten. webseite = eine bestimmte Website.")
    res = await ai_chat([{"role": "system", "content": prompt}, {"role": "user", "content": text}], max_tokens=160,
                        temperature=0, json_mode=True, timeout=25)
    m = _re.search(r"\{[\s\S]*\}", res.get("text", ""))
    try:
        d = _json.loads(m.group(0)) if m else {}
    except ValueError:
        d = {}
    return d if isinstance(d, dict) else {}


def _show_json(text: str):
    m = _re.search(r"\{[\s\S]*\}", text or "")
    try:
        return _json.loads(m.group(0)) if m else None
    except ValueError:
        return None


def _show_items(raw) -> list[dict]:
    items = []
    for x in raw if isinstance(raw, list) else []:
        if not isinstance(x, dict):
            continue
        it = {"title": str(x.get("titel") or x.get("title") or x.get("name") or "")[:200],
              "info": str(x.get("info") or x.get("beschreibung") or x.get("description") or "")[:400]}
        for k_src, k_dst in (("link", "link"), ("url", "link"), ("bild", "image"), ("image", "image"), ("snapshot", "image"),
                             ("stream", "stream")):
            v = x.get(k_src)
            if isinstance(v, str) and _re.match(r"^https?://", v) and k_dst not in it:
                it[k_dst] = v[:800]
        for k in ("lat", "lon"):
            try:
                it[k] = round(float(x[k]), 5)
            except (KeyError, TypeError, ValueError):
                pass
        if it["title"] or it.get("link"):
            items.append(it)
    return items[:60]


_SHOW_LIST_FMT = ('Antworte NUR mit JSON: {"titel": "kurzer Titel", "antwort": "1 Satz auf Deutsch", "eintraege": '
                  '[{"titel": "...", "info": "kurz: Ort, Art, Zeiten …", "link": "https://… (Seite des Eintrags)", '
                  '"bild": "https://… direktes Bild oder Vorschaubild, wenn bekannt, sonst leer"}]}. '
                  "Bis zu 25 Einträge, nur echte, gefundene Einträge mit funktionierendem Link. Nichts erfinden.")


async def _show_list_web(query: str, title: str) -> dict:
    r = await web_search(query, _SHOW_LIST_FMT)
    if not r:
        return {}
    d = _show_json(r.get("text", "")) or {}
    items = _show_items(d.get("eintraege") or d.get("items"))
    if not items and r.get("sources"):  # keine Liste bekommen: Text und Quellen zeigen
        return {"type": "text", "title": title, "text": r.get("text", "")[:6000],
                "links": [{"title": s.get("title") or s["url"], "link": s["url"]} for s in r["sources"]]}
    return {"type": "list", "title": str(d.get("titel") or title)[:120], "items": items, "say": str(d.get("antwort") or ""),
            "links": [{"title": s.get("title") or s["url"], "link": s["url"]} for s in r.get("sources", [])[:8]]}


async def _show_list_wb(query: str, title: str) -> dict:
    """Listen aus dem Weltblick (z. B. öffentliche Kameras mit Vorschaubild) statt aus der Websuche."""
    if not WB_URL:
        return {}
    try:
        tools = await _wb_tools()
    except Exception as exc:  # noqa: BLE001
        print(f"Anzeige (Weltblick): {exc}", flush=True)
        return {}
    home = _wb_home()
    sys = ("Du holst für Jarvis eine Liste aus dem Weltblick (öffentliche Live-Daten). Werkzeuge:\n"
           + "\n".join(_wb_tool_line(t) for t in tools)
           + ("\nStandort des Nutzers: lat %.4f, lon %.4f." % (home["lat"], home["lon"]) if home else "")
           + '\nAntworte NUR mit JSON: entweder {"tool": "name", "args": {...}} oder am Ende ' + _SHOW_LIST_FMT
           + " Übernimm Bild-/Stream-Adressen, Koordinaten (lat, lon) und Namen genau aus den Werkzeug-Daten. Höchstens 4 Schritte.")
    convo = [{"role": "system", "content": sys}, {"role": "user", "content": query}]
    for _ in range(5):
        res = await ai_chat(convo, max_tokens=2500, temperature=0, json_mode=True, timeout=60)
        d = _show_json(res.get("text", "")) or {}
        if d.get("tool"):
            convo.append({"role": "assistant", "content": _json.dumps(d, ensure_ascii=False)})
            try:
                r = await _wb_call(str(d["tool"]), d.get("args") if isinstance(d.get("args"), dict) else {})
                out = r["text"] if r["error"] else _json.dumps(r["data"], ensure_ascii=False, default=str)
            except Exception as exc:  # noqa: BLE001
                out = _json.dumps({"fehler": str(exc)[:300]}, ensure_ascii=False)
            convo.append({"role": "user", "content": "Ergebnis: " + out[:12000]})
            continue
        items = _show_items(d.get("eintraege") or d.get("items"))
        if items:
            return {"type": "list", "title": str(d.get("titel") or title)[:120], "items": items, "say": str(d.get("antwort") or ""),
                    "live": True}
        break
    return {}


async def _show_file(name: str, dev: str, want_own_only: bool = False) -> dict:
    """Datei: erst unter Jarvis' Dokumenten, dann am PC (Desktop, Dokumente, Downloads, Bilder … wie "öffne")."""
    name = name.strip(" „“\"'.,!?")
    if not name:
        return {}
    rows = _q("SELECT id, name, mime, path, summary FROM files ORDER BY ts DESC LIMIT 2000")
    hit = _pc_best(name, [(r["name"], r) for r in rows] + [(r["name"].rsplit(".", 1)[0], r) for r in rows])
    if hit:
        f = hit
        out = {"type": "file", "title": f["name"], "name": f["name"], "mime": f["mime"] or "", "src": f"/j/files/{f['id']}/raw",
               "where": "Jarvis-Dokumente"}
        ext = Path(f["name"]).suffix.lower()
        if ext in OFFICE_EXT or not (f["mime"] or "").startswith(("image/", "video/", "audio/", "text/", "application/pdf")):
            try:
                out["text"] = _file_text_path(f).read_text(encoding="utf-8")[:80000]
            except OSError:
                out["text"] = f.get("summary") or ""
        return out
    if want_own_only or not _pc_target(dev):
        return {}
    try:
        r = await pc_call(dev, "show", {"ziel": name}, timeout=60)
    except RuntimeError as exc:
        return {"type": "text", "title": name, "text": str(exc)}
    if r.get("fehler"):
        return {"type": "text", "title": name, "text": r["fehler"]}
    if r.get("ordner"):
        return {"type": "list", "title": Path(r["ordner"]).name or r["ordner"], "where": r["ordner"],
                "items": [{"title": e["name"], "info": ("Ordner" if e.get("dir") else _fmt_size(e.get("size", 0))), "pc": e.get("pfad", "")}
                          for e in r.get("eintraege", [])][:300]}
    try:
        raw = base64.b64decode(r.get("daten", ""))
    except ValueError:
        return {"type": "text", "title": name, "text": "Die Datei kam vom PC nicht lesbar an."}
    fname = r.get("name") or name
    tok = _show_blob_save(raw, fname)
    mime = r.get("mime") or _mimetypes.guess_type(fname)[0] or "application/octet-stream"
    out = {"type": "file", "title": fname, "name": fname, "mime": mime, "src": f"/j/show/blob/{tok}", "where": r.get("pfad", "PC"),
           "pc": r.get("pfad", "")}
    if Path(fname).suffix.lower() in OFFICE_EXT:
        try:
            text, _how = await asyncio.wait_for(_file_extract(SHOW_DIR / tok, fname, mime), timeout=90)
            out["text"] = (text or "")[:80000]
        except Exception as exc:  # noqa: BLE001
            out["text"] = f"Den Inhalt konnte ich nicht auslesen ({str(exc)[:80]})."
    return out


def _fmt_size(n) -> str:
    try:
        n = float(n)
    except (TypeError, ValueError):
        return ""
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}".replace(".", ",")
        n /= 1024
    return ""


async def show_make(text: str, dev: str, prev: dict | None = None) -> dict | None:
    """Baut den Inhalt fürs Anzeige-Fenster. None = nichts gefunden."""
    low = text.lower()
    q = _show_clean_query(text)
    # 1. Dateien und Ordner (eigene Dokumente, PC)
    if _SHOW_FILE.search(text):
        m = _SHOW_FILE_NAME.search(q) or _SHOW_FILE_NAME.search(text)
        name = (m.group(1) if m else q)
        name = _re.sub(r"^(die|das|den|der|meine?n?|eine?n?)\s+", "", name.strip(), flags=_re.I)
        r = await _show_file(name, dev)
        if r:
            return r
    # 2. Öffentliche Kameras: Liste mit Vorschaubild (Weltblick-Daten, sonst Websuche)
    if _SHOW_CAMS.search(low) and not _re.search(r"\b(garten|haus|einfahrt|tür|tuer|klingel|wohnzimmer|garage)\b", low):
        title = q[:1].upper() + q[1:80]
        r = await _show_list_wb(text, title) or await _show_list_web(
            text + " (öffentlich erreichbare Webcams/Live-Kameras mit Link zur Live-Ansicht)", title)
        if r:
            return r
    # 3. Eigene Fotos ("zeig mir meine Fotos vom Urlaub")
    if _SHOW_OWN.search(low) and _SHOW_IMG.search(low):
        words = [w for w in _re.findall(r"[a-zäöüß0-9]{3,}", low) if w not in ("zeig", "zeige", "mir", "meine", "mein", "fotos", "foto",
                                                                              "bilder", "bild", "von", "vom", "den", "die", "das", "der")]
        rows = _q("SELECT id, name, summary FROM files WHERE mime LIKE 'image/%' ORDER BY ts DESC LIMIT 2000")
        hits = [r for r in rows if not words or any(w in ((r["name"] or "") + " " + (r["summary"] or "")).lower() for w in words)]
        if hits:
            return {"type": "images", "title": q[:80], "items": [{"src": f"/j/files/{r['id']}/raw", "thumb": f"/j/files/{r['id']}/raw",
                                                                  "title": r["name"], "credit": "eigenes Foto"} for r in hits[:60]]}
    # 4. Was genau? KI entscheidet (Bilder, Liste, Text, Webseite)
    plan = await _show_plan(text)
    art = str(plan.get("art") or ("bilder" if _SHOW_IMG.search(text) else "liste" if _SHOW_LIST.search(text) else "text")).lower()
    title = str(plan.get("titel") or q)[:80]
    if art == "datei":
        r = await _show_file(str(plan.get("suche") or q), dev)
        if r:
            return r
        return {"type": "text", "title": title, "text": f"„{plan.get('suche') or q}“ habe ich weder in deinen Jarvis-Dokumenten "
                                                        "noch am PC gefunden." + ("" if _pc_target(dev) else " Am PC läuft gerade kein Jarvis.")}
    if art == "webseite" and _re.match(r"^https?://", str(plan.get("url") or "")):
        return {"type": "web", "title": title, "url": str(plan["url"])[:800]}
    if art == "bilder":
        imgs = await _show_images(str(plan.get("suche") or q), str(plan.get("suche_en") or ""))
        if imgs:
            return {"type": "images", "title": title, "items": imgs}
    if art == "liste":
        r = await _show_list_web(text, title)
        if r:
            return r
    # Text: Websuche oder Wissen der KI, ausführlicher als im Gespräch
    r = await web_search(text, "Antworte auf Deutsch, gut gegliedert (Absätze, Aufzählungen mit '- '), ohne Links im Text.")
    if r and r.get("text"):
        return {"type": "text", "title": title, "text": r["text"][:12000],
                "links": [{"title": s.get("title") or s["url"], "link": s["url"]} for s in r.get("sources", [])[:8]]}
    res = await ai_chat([{"role": "system", "content": "Du bist Jarvis. Antworte auf Deutsch, gut gegliedert, für ein Anzeige-Fenster."},
                         {"role": "user", "content": text}], max_tokens=900, temperature=0.4, timeout=60)
    if res.get("text"):
        return {"type": "text", "title": title, "text": res["text"][:12000]}
    return None


def _show_say(show: dict) -> str:
    t, title = show.get("type"), show.get("title") or ""
    if show.get("say"):
        return show["say"]
    if t == "images":
        return f"Hier sind Bilder: {title}, {USER_TITLE}."
    if t == "file":
        return f"Hier ist {show.get('name') or title}, {USER_TITLE}."
    if t == "list":
        n = len(show.get("items") or [])
        return f"Ich habe {n} {'Eintrag' if n == 1 else 'Einträge'} gefunden, {USER_TITLE}." if n else f"Ich habe nichts gefunden, {USER_TITLE}."
    if t == "web":
        return f"Ich öffne {title}, {USER_TITLE}."
    return f"Hier ist es, {USER_TITLE}."


_show_prev_phase2 = phase2_intent


async def phase2_intent(text: str, dev: str):  # noqa: F811 - "Zeig mir …" -> Anzeige-Fenster
    low = (text or "").lower()
    if PREFS_UPSTREAM or not _SHOW_VERB.search(low) or _listen_active(dev):
        return await _show_prev_phase2(text, dev)
    p = _pending.get(dev)
    if p and time.time() - p["ts"] < 180 and (_YES.search(low) or _NO.search(low)):
        return await _show_prev_phase2(text, dev)
    direct = (_SHOW_FILE.search(text) or _SHOW_CAMS.search(low) or _SHOW_IMG.search(text)) and not _SHOW_KNOWN.search(low)
    r = None
    if not direct:
        r = await _show_prev_phase2(text, dev)
        if r and r.get("handled"):
            if any(k in r for k in ("weltblick", "scan3d", "plugin_page", "confirm", "listen", "show", "briefing", "d3")):
                return r
            body = r.get("display") or r.get("say") or ""
            if body and len(body) > 60:  # längere Antwort eines festen Befehls (Notizen, Mails …) zusätzlich im Fenster
                r["show"] = {"type": "text", "title": _show_clean_query(text)[:80], "text": body}
            return r
    try:
        show = await show_make(text, dev)
    except Exception as exc:  # noqa: BLE001
        print(f"Anzeige: {exc}", flush=True)
        show = None
    if not show:
        return r if r else await _show_prev_phase2(text, dev) if direct else None
    say = _show_say(show)
    show.pop("say", None)
    event(f"Anzeige: {show.get('type')} – {str(show.get('title'))[:80]}")
    return {"handled": True, "say": say, "display": say, "show": show}


@app.post("/j/show")
async def show_api(request: Request):
    """Direkt aus einem Anzeige-Fenster gefragt ("Neue Anzeige")."""
    try:
        text = str((await request.json()).get("text", ""))[:500].strip()
    except Exception:  # noqa: BLE001
        return JSONResponse({"detail": "Kein gueltiges JSON"}, status_code=400)
    if not text:
        return JSONResponse({"detail": "Was soll ich zeigen?"}, status_code=400)
    show = await show_make(text if _SHOW_VERB.search(text) else "Zeig mir " + text, _device_id(request))
    if not show:
        return JSONResponse({"say": f"Dazu habe ich nichts gefunden, {USER_TITLE}."})
    say = _show_say(show)
    show.pop("say", None)
    return JSONResponse({"say": say, "show": show})


@_tool("anzeigen", "Etwas im Anzeige-Fenster des Nutzers zeigen (Bilder, Datei, Liste, Text, Webseite). Immer benutzen, wenn der "
                   "Nutzer etwas sehen will ('zeig mir …'). anfrage = was gezeigt werden soll, z. B. 'Bilder von Hundewelpen', "
                   "'Datei Steuer 2025.pdf', 'Liste öffentlicher Kameras in Potsdam'.", {"anfrage": ("text", True, "")}, "lesen")
async def _t_anzeigen(a, ctx):
    q = a["anfrage"]
    show = await show_make(q if _SHOW_VERB.search(q) else "Zeig mir " + q, ctx.get("dev", "?"))
    if not show:
        return {"fehler": "Nichts gefunden"}
    say = _show_say(show)
    show.pop("say", None)
    return {"ergebnis": say + " (wird im Anzeige-Fenster gezeigt)", "_client": {"show": show}}


# =====================================================================
# OneDrive: Jarvis liest dein OneDrive direkt (Microsoft Graph) und lernt daraus.
# Anmeldung per Geraete-Code (Code auf microsoft.com/devicelogin eingeben, geht auch am Handy).
# Neue und geaenderte Dateien kommen wie ein Upload ins Gedaechtnis (Herkunft "onedrive").
# =====================================================================
SECRET_FIELDS |= {"od_refresh_token"}
PLAIN_FIELDS |= {"od_client_id", "od_tenant", "od_folders", "od_skip", "od_learn", "od_existing", "od_photos",
                 "od_per_run", "od_interval"}
OD_GRAPH = "https://graph.microsoft.com/v1.0"
OD_SCOPE = "Files.Read User.Read offline_access"
_odtok: dict = {}
_od_state: dict = {"running": False, "last": 0.0, "error": "", "sent": 0, "login": {}}
_od_wake = asyncio.Event()


def _od_init() -> None:
    _q("""CREATE TABLE IF NOT EXISTS od_items (id TEXT PRIMARY KEY, parent TEXT, name TEXT, folder INTEGER DEFAULT 0,
          root INTEGER DEFAULT 0, size INTEGER DEFAULT 0, ctag TEXT, mtime TEXT, url TEXT, file_id INTEGER,
          state TEXT DEFAULT '', tries INTEGER DEFAULT 0)""")
    _q("CREATE INDEX IF NOT EXISTS od_items_state ON od_items(state)")


def _od_login_base(s: dict) -> str:
    t = (s.get("od_tenant") or "consumers").strip() or "consumers"
    return f"https://login.microsoftonline.com/{_quote(t, safe='')}/oauth2/v2.0"


def _od_ready(s: dict | None = None) -> bool:
    s = s or _secrets_load()
    return bool(s.get("od_client_id") and s.get("od_refresh_token"))


def _od_on_secrets() -> None:
    _odtok.clear()
    _od_wake.set()


_SECRETS_HOOKS.append(_od_on_secrets)


def _od_err(j: dict, code: int) -> str:
    e = j.get("error") or code
    d = str(j.get("error_description") or "").split("\r\n")[0].split(" Trace ID")[0]
    hints = {
        "invalid_client": "Die Anwendungs-ID stimmt nicht oder „Öffentliche Clientflows zulassen“ ist nicht eingeschaltet.",
        "unauthorized_client": "Die App erlaubt diese Kontoart nicht. Bei „Unterstützte Kontotypen“ persönliche Microsoft-Konten erlauben.",
        "invalid_grant": "Die Anmeldung ist abgelaufen. Bitte neu mit Microsoft verbinden.",
    }
    return hints.get(str(e)) or (f"{e}: {d}" if d else str(e))


@app.post("/j/onedrive/connect")
async def onedrive_connect():
    """Anmeldung starten: Microsoft gibt einen kurzen Code, den gibt man auf microsoft.com/devicelogin ein."""
    s = _secrets_load()
    if not s.get("od_client_id"):
        return JSONResponse({"ok": False, "msg": "Zuerst die Anwendungs-ID (Client-ID) eintragen und speichern."})
    async with httpx.AsyncClient(timeout=20.0) as c:
        r = await c.post(_od_login_base(s) + "/devicecode", data={"client_id": s["od_client_id"].strip(), "scope": OD_SCOPE})
    j = r.json() if r.content else {}
    if r.status_code != 200 or not j.get("device_code"):
        return JSONResponse({"ok": False, "msg": "Microsoft lehnt ab: " + _od_err(j, r.status_code)})
    login = {"code": j["user_code"], "url": j.get("verification_uri") or "https://microsoft.com/devicelogin",
             "until": time.time() + int(j.get("expires_in", 900)), "status": "warte", "msg": ""}
    _od_state["login"] = login
    asyncio.create_task(_od_poll_login(j["device_code"], int(j.get("interval", 5)), login))
    return JSONResponse({"ok": True, "code": login["code"], "url": login["url"],
                         "msg": f"Öffne {login['url']} und gib den Code {login['code']} ein."})


async def _od_poll_login(device_code: str, interval: int, login: dict) -> None:
    s = _secrets_load()
    base = _od_login_base(s)
    async with httpx.AsyncClient(timeout=20.0) as c:
        while time.time() < login["until"] and _od_state.get("login") is login:
            await asyncio.sleep(max(2, interval))
            try:
                r = await c.post(base + "/token", data={"grant_type": "urn:ietf:params:oauth:grant-type:device_code",
                                                        "client_id": s["od_client_id"].strip(), "device_code": device_code})
            except httpx.HTTPError:
                continue
            j = r.json() if r.content else {}
            err = j.get("error")
            if err == "authorization_pending":
                continue
            if err == "slow_down":
                interval += 5
                continue
            if r.status_code != 200 or not j.get("refresh_token"):
                login.update(status="fehler", msg="Anmeldung abgebrochen." if err == "authorization_declined" else
                             ("Der Code ist abgelaufen. Bitte neu starten." if err == "expired_token" else _od_err(j, r.status_code)))
                return
            s = _secrets_load()
            s["od_refresh_token"] = j["refresh_token"]
            _secrets_save(s)
            _odtok.update(token=j.get("access_token", ""), exp=time.time() + int(j.get("expires_in", 3000)) - 60)
            try:
                me = await _od_get("/me")
                _kv_set("od_account", me.get("userPrincipalName") or me.get("mail") or me.get("displayName") or "")
            except Exception:  # noqa: BLE001
                pass
            login.update(status="ok", msg="OneDrive ist verbunden. Jarvis liest jetzt deine Dateien ein.")
            event("OneDrive verbunden")
            _od_wake.set()
            return
    if login.get("status") == "warte":
        login.update(status="fehler", msg="Der Code ist abgelaufen. Bitte neu starten.")


async def _od_token() -> str:
    if _odtok.get("token") and _odtok.get("exp", 0) > time.time():
        return _odtok["token"]
    s = _secrets_load()
    if not _od_ready(s):
        raise RuntimeError("OneDrive ist nicht verbunden")
    async with httpx.AsyncClient(timeout=20.0) as c:
        r = await c.post(_od_login_base(s) + "/token", data={"client_id": s["od_client_id"].strip(), "grant_type": "refresh_token",
                                                             "refresh_token": s["od_refresh_token"], "scope": OD_SCOPE})
    j = r.json() if r.content else {}
    if r.status_code != 200:
        raise RuntimeError(_od_err(j, r.status_code))
    if j.get("refresh_token") and j["refresh_token"] != s["od_refresh_token"]:
        s["od_refresh_token"] = j["refresh_token"]  # Microsoft tauscht das Token ab und zu aus
        _secrets_save(s)
        _odtok.clear()
    _odtok.update(token=j["access_token"], exp=time.time() + int(j.get("expires_in", 3000)) - 60)
    return _odtok["token"]


async def _od_get(path: str, params: dict | None = None) -> dict:
    tok = await _od_token()
    url = path if path.startswith("https://") else OD_GRAPH + path
    async with httpx.AsyncClient(timeout=60.0) as c:
        for attempt in range(4):
            r = await c.get(url, params=params, headers={"Authorization": f"Bearer {tok}"})
            if r.status_code in (429, 503) and attempt < 3:
                await asyncio.sleep(min(60, int(r.headers.get("Retry-After", "5") or 5)))
                continue
            break
    if r.status_code == 410:  # Abgleich-Stand zu alt: von vorne
        raise LookupError("resync")
    if r.status_code >= 400:
        try:
            msg = r.json().get("error", {}).get("message", "")
        except Exception:  # noqa: BLE001
            msg = ""
        raise RuntimeError(f"OneDrive antwortet {r.status_code}{': ' + msg if msg else ''}")
    return r.json() if r.content else {}


async def _od_download(item_id: str) -> bytes:
    tok = await _od_token()
    async with httpx.AsyncClient(timeout=300.0, follow_redirects=True) as c:
        # httpx laesst die Anmeldung bei der Weiterleitung auf den Download-Server weg
        r = await c.get(f"{OD_GRAPH}/me/drive/items/{_quote(item_id, safe='!')}/content", headers={"Authorization": f"Bearer {tok}"})
    if r.status_code >= 400:
        raise RuntimeError(f"Download {r.status_code}")
    return r.content


def _od_path(item_id: str) -> str:
    """Pfad aus den gemerkten Ordnern zusammensetzen (z. B. „Dokumente/Steuer“)."""
    parts, cur, n = [], item_id, 0
    while cur and n < 40:
        row = _q("SELECT parent, name, root FROM od_items WHERE id=?", (cur,), one=True)
        if not row or row["root"]:
            break
        parts.append(row["name"])
        cur, n = row["parent"], n + 1
    return "/".join(reversed(parts))


def _od_eligible(name: str, size: int, s: dict) -> bool:
    ext = Path(name).suffix.lower()
    if name.startswith(("~$", ".")) or ext in BLOCK_EXT or ext in MEDIA_EXT or size <= 0 or size > MAX_FILE:
        return False
    if ext in IMG_EXT:
        return _flag(s, "od_photos", False)
    return ext in DOC_EXT


def _od_skipped(item_id: str, s: dict) -> bool:
    skip = {x.lower().strip("/ ") for x in _lines(s.get("od_skip"))}
    if not skip:
        return False
    path = _od_path(item_id).lower()
    segs = path.split("/")[:-1]
    return any(x in segs or path.startswith(x + "/") for x in skip)


def _od_folders(s: dict) -> list[str]:
    return [x.strip().strip("/") for x in _lines(s.get("od_folders")) if x.strip().strip("/")] or [""]


async def _od_delta(folder: str, s: dict) -> dict:
    """Aenderungen seit dem letzten Mal holen (beim ersten Mal: alle Dateien des Ordners)."""
    key = f"od_delta:{folder}"
    first = not _kv_get(key)
    url = _kv_get(key) or (f"{OD_GRAPH}/me/drive/root/delta" if not folder else
                           f"{OD_GRAPH}/me/drive/root:/{_quote(folder, safe='/')}:/delta")
    seen_new = changed = gone = 0
    take_old = _flag(s, "od_existing", True)
    pages = 0
    while url and pages < 400:
        try:
            j = await _od_get(url)
        except LookupError:
            _kv_set(key, "")
            url, first = (f"{OD_GRAPH}/me/drive/root/delta" if not folder else f"{OD_GRAPH}/me/drive/root:/{_quote(folder, safe='/')}:/delta"), False
            continue
        pages += 1
        for it in j.get("value") or []:
            iid = it.get("id")
            if not iid:
                continue
            if "deleted" in it:
                row = _q("SELECT file_id FROM od_items WHERE id=?", (iid,), one=True)
                if row and row.get("file_id"):
                    await _od_forget_file(row["file_id"])
                    gone += 1
                _q("DELETE FROM od_items WHERE id=?", (iid,))
                continue
            par = (it.get("parentReference") or {}).get("id", "")
            is_folder = 1 if ("folder" in it or "package" in it) else 0
            is_root = 1 if "root" in it else 0
            ctag = it.get("cTag") or it.get("eTag") or ""
            old = _q("SELECT ctag, state, file_id FROM od_items WHERE id=?", (iid,), one=True)
            _q("""INSERT INTO od_items(id, parent, name, folder, root, size, ctag, mtime, url) VALUES(?,?,?,?,?,?,?,?,?)
                  ON CONFLICT(id) DO UPDATE SET parent=excluded.parent, name=excluded.name, folder=excluded.folder, root=excluded.root,
                  size=excluded.size, mtime=excluded.mtime, url=excluded.url""",
               (iid, par, it.get("name", ""), is_folder, is_root, int(it.get("size") or 0), old["ctag"] if old else "",
                it.get("lastModifiedDateTime", ""), it.get("webUrl", "")))
            if is_folder or "file" not in it:
                continue
            if old and old.get("ctag") == ctag:
                continue
            if not _od_eligible(it.get("name", ""), int(it.get("size") or 0), s) or _od_skipped(iid, s):
                _q("UPDATE od_items SET ctag=?, state='übersprungen' WHERE id=?", (ctag, iid))
                continue
            if first and not old and not take_old:
                _q("UPDATE od_items SET ctag=?, state='alt' WHERE id=?", (ctag, iid))
                continue
            _q("UPDATE od_items SET ctag=?, state='neu', tries=0 WHERE id=?", (ctag, iid))
            if old:
                changed += 1
            else:
                seen_new += 1
        url = j.get("@odata.nextLink")
        if j.get("@odata.deltaLink"):
            _kv_set(key, j["@odata.deltaLink"])
            break
        if not url:
            break
    return {"neu": seen_new, "geaendert": changed, "geloescht": gone}


async def _od_forget_file(fid: int) -> None:
    f = _q("SELECT origin FROM files WHERE id=?", (fid,), one=True)
    if f and f.get("origin") == "onedrive":  # nur, was aus OneDrive kam (eigene Uploads bleiben)
        await files_del(fid)


async def _od_wait_file(fid: int, limit: float = 600.0) -> None:
    """Eine Datei nach der anderen: warten, bis Jarvis sie gelesen hat (schont KI-Kontingent)."""
    t0 = time.time()
    while time.time() - t0 < limit:
        f = _q("SELECT status FROM files WHERE id=?", (fid,), one=True)
        if not f or f["status"] != "verarbeite":
            return
        await asyncio.sleep(3)


async def od_sync(force: bool = False) -> dict:
    s = _secrets_load()
    if not _od_ready(s):
        return {}
    if not force and not _flag(s, "od_learn", True):
        return {}
    if _od_state["running"]:
        return {"läuft": 1}
    _od_state.update(running=True, error="")
    out = {"neu": 0, "geaendert": 0, "geloescht": 0, "gelernt": 0}
    try:
        cfg = "|".join(_od_folders(s))
        if _kv_get("od_cfg") != cfg:  # andere Ordner gewaehlt: Abgleich neu aufsetzen (Gelerntes bleibt)
            for k in _q("SELECT k FROM kv WHERE k LIKE 'od_delta:%'"):
                _q("DELETE FROM kv WHERE k=?", (k["k"],))
            _kv_set("od_cfg", cfg)
        for folder in _od_folders(s):
            try:
                d = await _od_delta(folder, s)
            except RuntimeError as exc:
                if "404" in str(exc):
                    raise RuntimeError(f"Ordner „{folder}“ gibt es in OneDrive nicht") from exc
                raise
            for k, v in d.items():
                out[k] += v
        per_run = max(1, min(200, int(float(s.get("od_per_run") or 20))))
        todo = [r for r in _q("SELECT * FROM od_items WHERE state='neu' AND folder=0 ORDER BY mtime DESC LIMIT ?", (per_run * 3,))]
        for row in todo:
            if out["gelernt"] >= per_run:
                break
            if _od_skipped(row["id"], s):
                _q("UPDATE od_items SET state='übersprungen' WHERE id=?", (row["id"],))
                continue
            try:
                raw = await _od_download(row["id"])
            except Exception as exc:  # noqa: BLE001
                _q("UPDATE od_items SET tries=tries+1, state=CASE WHEN tries>=2 THEN 'fehler' ELSE 'neu' END WHERE id=?", (row["id"],))
                _od_state["error"] = f"{row['name']}: {exc}"[:200]
                continue
            name = row["name"]
            mime = _mimetypes.guess_type(name)[0] or "application/octet-stream"
            r = _store_file(raw, name, mime, "onedrive", 1, row.get("url") or "")
            fid = r.get("id")
            if row.get("file_id") and row["file_id"] != fid:  # alte Fassung der Datei vergessen
                await _od_forget_file(row["file_id"])
            _q("UPDATE od_items SET state='ok', file_id=? WHERE id=?", (fid, row["id"]))
            path = _od_path(row["id"])
            if fid and not r.get("known"):
                fact_add(f"„{name}“ liegt in OneDrive unter {path or name}.", "notiz", name, f"file:{fid}#n", "ok", unique_ref=True)
                out["gelernt"] += 1
                _od_state["sent"] += 1
                await _od_wait_file(fid)
    except Exception as exc:  # noqa: BLE001
        _od_state["error"] = str(exc)[:300]
        print(f"OneDrive: {exc}", flush=True)
    finally:
        _od_state.update(running=False, last=time.time())
        _kv_set("od_last", {"t": time.time(), **out, "error": _od_state["error"]})
    return out


async def _od_loop() -> None:
    await asyncio.sleep(90)
    while True:
        s = _secrets_load()
        try:
            if _od_ready(s) and _flag(s, "od_learn", True):
                await od_sync()
        except Exception as exc:  # noqa: BLE001
            _od_state["error"] = str(exc)[:300]
        interval = max(10, min(24 * 60, int(float(s.get("od_interval") or 60)))) * 60
        if _q("SELECT 1 FROM od_items WHERE state='neu' LIMIT 1", one=True):
            interval = min(interval, 10 * 60)
        _od_wake.clear()
        try:
            await asyncio.wait_for(_od_wake.wait(), interval)
        except asyncio.TimeoutError:
            pass


@app.get("/j/onedrive")
async def onedrive_status():
    s = _secrets_load()
    counts = {r["state"] or "–": r["n"] for r in _q("SELECT state, COUNT(*) AS n FROM od_items WHERE folder=0 GROUP BY state")}
    return JSONResponse({"connected": _od_ready(s), "account": _kv_get("od_account", ""), "running": _od_state["running"],
                         "error": _od_state["error"], "last": _kv_get("od_last", {}), "counts": counts,
                         "login": _od_state.get("login") or {}, "folders": _od_folders(s)}, headers={"Cache-Control": "no-store"})


@app.post("/j/onedrive/sync")
async def onedrive_sync_now():
    if not _od_ready():
        return JSONResponse({"ok": False, "msg": "OneDrive ist noch nicht verbunden."})
    if _od_state["running"]:
        return JSONResponse({"ok": True, "msg": "Läuft schon."})
    asyncio.create_task(od_sync(force=True))
    return JSONResponse({"ok": True, "msg": "Abgleich gestartet. Neue Dateien erscheinen nach und nach unter „Dateien“."})


@app.post("/j/onedrive/disconnect")
async def onedrive_disconnect():
    s = _secrets_load()
    s.pop("od_refresh_token", None)
    _secrets_save(s)
    _odtok.clear()
    _od_state["login"] = {}
    _kv_set("od_account", "")
    return JSONResponse({"ok": True, "msg": "OneDrive getrennt. Gelerntes bleibt im Gedächtnis."})


@_tool("onedrive_suchen", "In OneDrive nach Dateien suchen (Name und Inhalt), mit Pfad, Datum und Link",
       {"suche": ("text", True, "Suchbegriff")}, "lesen")
async def _t_onedrive_suchen(a, ctx):
    if not _od_ready():
        return {"fehler": "OneDrive ist nicht verbunden (Einstellungen > Verbindungen > OneDrive)."}
    q = a["suche"].replace("'", "''")
    j = await _od_get(f"/me/drive/root/search(q='{_quote(q, safe='')}')", {"$top": "25"})
    out = []
    for it in j.get("value") or []:
        known = _q("SELECT file_id FROM od_items WHERE id=?", (it.get("id"),), one=True)
        out.append({"id": it.get("id"), "name": it.get("name"), "ordner": "folder" in it,
                    "pfad": _od_path(it["id"]) if known else (it.get("parentReference") or {}).get("path", "").replace("/drive/root:", ""),
                    "geaendert": it.get("lastModifiedDateTime", "")[:10], "groesse_kb": int(it.get("size") or 0) // 1024,
                    "link": it.get("webUrl", ""), "im_gedaechtnis": bool(known and known.get("file_id"))})
    return {"treffer": out}


@_tool("onedrive_lernen", "Eine Datei aus OneDrive jetzt einlesen und ins Gedächtnis aufnehmen (id aus onedrive_suchen)",
       {"id": ("text", True, "OneDrive-Datei-ID")}, "normal")
async def _t_onedrive_lernen(a, ctx):
    if not _od_ready():
        return {"fehler": "OneDrive ist nicht verbunden."}
    it = await _od_get(f"/me/drive/items/{_quote(a['id'], safe='!')}")
    if "file" not in it:
        return {"fehler": "Das ist ein Ordner. Bitte eine einzelne Datei nennen."}
    size = int(it.get("size") or 0)
    if size > MAX_FILE:
        return {"fehler": f"Die Datei ist größer als {MAX_FILE_MB} MB."}
    raw = await _od_download(it["id"])
    r = _store_file(raw, it.get("name", "datei"), _mimetypes.guess_type(it.get("name", ""))[0] or "application/octet-stream",
                    "onedrive", 1, it.get("webUrl", ""))
    _q("""INSERT INTO od_items(id, parent, name, size, ctag, mtime, url, file_id, state) VALUES(?,?,?,?,?,?,?,?, 'ok')
          ON CONFLICT(id) DO UPDATE SET file_id=excluded.file_id, ctag=excluded.ctag, state='ok'""",
       (it["id"], (it.get("parentReference") or {}).get("id", ""), it.get("name", ""), size, it.get("cTag") or it.get("eTag") or "",
        it.get("lastModifiedDateTime", ""), it.get("webUrl", ""), r.get("id")))
    return {"ergebnis": f"„{it.get('name')}“ wird eingelesen und kommt ins Gedächtnis.", "datei_id": r.get("id")}


@app.on_event("startup")
async def _start_onedrive() -> None:
    if PREFS_UPSTREAM:
        return
    _od_init()
    asyncio.create_task(_od_loop())


# Die Seiten oben stehen hinter der Weltblick-Auffangseite ("/{path:path}"): davor einsortieren, sonst antwortet GET mit 404
for _r in [r for r in app.router.routes if getattr(r, "path", "").startswith("/j/onedrive")]:
    app.router.routes.remove(_r)
    app.router.routes.insert(_wk_fallback_index(), _r)


_bg_wrap("od_sync", lambda *a, **kw: "OneDrive abgleichen und lernen", keep="auto",
         quiet=lambda a, kw, r: not (r or {}).get("gelernt") and not (r or {}).get("geloescht"),
         summary=lambda a, kw, r: f"{(r or {}).get('gelernt', 0)} Dateien gelernt, {(r or {}).get('geaendert', 0)} geändert, "
                                  f"{(r or {}).get('geloescht', 0)} gelöscht.",
         on_cancel=lambda a, kw: {})


# =====================================================================
# Alles ohne Fenster: Was bisher nur in einem geöffneten Fenster ging, geht jetzt auch per Sprache, im Chat und als
# Werkzeug für den Agenten. Kameras (ansehen, Tätigkeiten, Regeln, Objekte), Gedanken, Gedächtnis pflegen, Verlauf,
# Dokumente, Werkzeug-Freigaben und Protokoll, Geräte, Alarme, OneDrive, Designer-Vorlagen und Leiste.
# Ein Fenster geht nur noch auf, wenn wirklich etwas angezeigt werden muss.
# =====================================================================
_nf_loop: asyncio.AbstractEventLoop | None = None


@app.on_event("startup")
async def _nf_start() -> None:
    global _nf_loop
    _nf_loop = asyncio.get_running_loop()


def _nf_ago(ts: float) -> str:
    d = _dt.datetime.fromtimestamp(ts, _tz())
    today = _dt.datetime.now(_tz()).date()
    if d.date() == today:
        return d.strftime("%H:%M")
    if d.date() == today - _dt.timedelta(days=1):
        return "gestern " + d.strftime("%H:%M")
    return d.strftime("%d.%m. %H:%M")


def _nf_pick(q: str, items: list, key=lambda x: x.get("name", "")):
    """Bester Treffer zu einem gesprochenen Namen (ungefähr reicht)."""
    if not q:
        return None
    return _pc_best(q, [(key(x), x) for x in items])


# ---------------- Kameras ----------------
_NF_CAM_PROMPT = ("Du siehst ein aktuelles Bild der Kamera „{name}“. Beschreibe auf Deutsch in 1 bis 3 kurzen Sätzen zum Vorlesen, "
                  "was gerade zu sehen ist: Personen (was sie tun), Tiere, Fahrzeuge, offene Türen/Tore, Auffälliges. "
                  "Erfinde nichts; was nicht sicher zu erkennen ist, nennst du nicht.{frage}")


async def _nf_cam_find(name: str) -> dict | None:
    cams = await _cams_all()
    if not cams:
        cams = await _cams_all(True)
    n = _pc_norm(name)
    for c in cams:
        if _pc_norm(c.get("name", "")) == n:
            return c
    return _nf_pick(name, cams)


async def _nf_cam_image(cam: dict, dev: str) -> tuple[bytes, str, str]:
    """Aktuelles Bild: erst vom Server (Home Assistant, erreichbare Kameras), sonst über das HUD am PC (Kameras im Heimnetz)."""
    err = ""
    try:
        r = await _cam_snap(cam["id"], 1, 960)
        if r.status_code == 200 and r.body:
            return bytes(r.body), r.media_type or "image/jpeg", ""
        try:
            err = _json.loads(r.body).get("detail", "")
        except Exception:  # noqa: BLE001
            err = "kein Bild"
    except Exception as exc:  # noqa: BLE001
        err = str(exc)[:200]
    if cam.get("kind") != "ha" and _pc_target(dev):
        try:
            res = await pc_call(dev, "camsnap", {"id": cam["id"]}, timeout=35)
            if res.get("bild"):
                return base64.b64decode(res["bild"]), res.get("mime") or "image/jpeg", ""
            err = res.get("fehler") or err
        except Exception as exc:  # noqa: BLE001
            err = str(exc)[:200]
    return b"", "", err or "Die Kamera liefert gerade kein Bild."


_nf_prev_pc_do = _pc_do


def _pc_do(action: str, a: dict):  # noqa: F811 - am PC: Kamerabild für "Was siehst du auf Kamera …"
    if action == "camsnap":
        if _nf_loop is None:
            return {"fehler": "Jarvis am PC startet noch"}
        r = asyncio.run_coroutine_threadsafe(_cam_snap(str(a.get("id", "")), 1, 960), _nf_loop).result(30)
        if r.status_code != 200:
            try:
                return {"fehler": _json.loads(r.body).get("detail", "kein Bild")}
            except Exception:  # noqa: BLE001
                return {"fehler": "kein Bild"}
        return {"bild": base64.b64encode(bytes(r.body)).decode(), "mime": r.media_type or "image/jpeg"}
    return _nf_prev_pc_do(action, a)


async def nf_cam_look(name: str, frage: str, dev: str) -> dict:
    cam = await _nf_cam_find(name)
    if not cam:
        cams = await _cams_all()
        return {"fehler": f"Eine Kamera „{name}“ kenne ich nicht." + (" Vorhanden: " + ", ".join(c.get("name", "") for c in cams) if cams else
                                                                         " Es ist noch keine Kamera eingerichtet.")}
    raw, mime, err = await _nf_cam_image(cam, dev)
    if not raw:
        return {"fehler": f"Kamera „{cam.get('name')}“: {err}"}
    txt, how = await vision_describe(raw, mime, _NF_CAM_PROMPT.format(name=cam.get("name", ""), frage=f" Achte besonders auf: {frage}" if frage else ""),
                                     max_tokens=400)
    if not txt:
        return {"fehler": "Kein Bild-Modell erreichbar (Einstellungen: lokales Bild-Modell oder externe KI)."}
    return {"kamera": cam.get("name"), "beschreibung": _strip_think(txt).strip()[:800], "modell": how}


def _nf_events(hours: float = 24, cam: str = "", name: str = "") -> list[dict]:
    ev = _kv_get("vision_events", [])
    ev = ev if isinstance(ev, list) else []
    since = time.time() - hours * 3600
    out = [e for e in ev if e.get("t", 0) >= since]
    if cam:
        cn = _pc_norm(cam)
        out = [e for e in out if cn in _pc_norm(e.get("cam_name", ""))]
    if name:
        nn = _pc_norm(name)
        out = [e for e in out if nn in _pc_norm(e.get("name", "")) or _pc_norm(e.get("name", "")) in nn]
    return out


def nf_events_say(hours: float = 24, cam: str = "", name: str = "") -> str:
    ev = _nf_events(hours, cam, name)
    span = f"in den letzten {int(hours)} Stunden" if hours < 24 else "heute" if hours == 24 else f"in den letzten {round(hours / 24)} Tagen"
    if not ev:
        return f"Die Kameras haben {span} keine Tätigkeiten erkannt, {USER_TITLE}." + ("" if _kv_get("vision_events", []) else
                                                                                       " Die Erkennung läuft, solange eine Kamera im HUD offen ist.")
    cnt = _collections.Counter(f"{e.get('name')} ({e.get('cam_name')})" for e in ev)
    last = ev[-1]
    top = "; ".join(f"{k} {v}-mal" if v > 1 else k for k, v in cnt.most_common(6))
    return f"{len(ev)} {'Tätigkeit' if len(ev) == 1 else 'Tätigkeiten'} {span}: {top}. Zuletzt um {_nf_ago(last['t'])}: {last.get('name')} bei {last.get('cam_name')}."


def _nf_rule_say(r: dict) -> str:
    cond = []
    for c in r.get("when") or []:
        rel = {"hand": "in der Hand", "gesicht": "am Gesicht", "nah": "in der Nähe", "bild": "im Bild", "ohne": "nicht im Bild"}.get(c.get("rel"), "")
        cond.append("/".join(c.get("objs") or []) + " " + rel)
    if r.get("zone"):
        cond.append("im Bereich " + r["zone"])
    if r.get("pose"):
        cond.append("Person " + r["pose"].replace("_", " "))
    return (f"{r['name']} ({'an' if r.get('on', True) else 'aus'}, {r.get('color')}"
            + (", meldet aufs Handy" if r.get("alert") == "push" else ", meldet im HUD" if r.get("alert") == "hud" else "") + "): " + ", ".join(cond))


def nf_rule(aktion: str, name: str = "", a: dict | None = None) -> dict:
    a = a or {}
    rules = _act_rules()
    akt = _pc_norm(aktion)
    if akt in ("liste", "zeigen", "welche", "alle"):
        return {"regeln": [_nf_rule_say(r) for r in rules]}
    if akt in ("neu", "anlegen", "hinzufugen", "erstellen", "aendern", "andern"):
        if not name:
            return {"fehler": "Die Regel braucht einen Namen, z. B. „Am Handy“."}
        old = next((r for r in rules if _pc_norm(r["name"]) == _pc_norm(name)), None)
        objs = a.get("gegenstaende") or []
        if isinstance(objs, str):
            objs = [x.strip() for x in _re.split(r",|\bund\b|\boder\b", objs) if x.strip()]
        rel = _pc_norm(a.get("bezug") or "")
        rel = next((x for x in ACT_RELS if rel.startswith(x[:3])), "nah") if rel else "nah"
        pose = _pc_norm(a.get("haltung") or "").replace(" ", "_")
        pose = next((p for p in ACT_POSES if p and pose.startswith(p[:4])), "")
        color = _pc_norm(a.get("farbe") or "").replace("grun", "gruen").replace("weis", "weiss")
        alert = _pc_norm(a.get("melden") or "")
        alert = "push" if alert.startswith(("handy", "push", "ja", "an")) else "hud" if alert.startswith("hud") else "aus" if alert else ""
        new = dict(old or {}, name=name[:40])
        if objs:
            new["when"] = [{"objs": objs[:12], "rel": rel}]
        if a.get("bereich"):
            new["zone"] = a["bereich"]
        if pose:
            new["pose"] = pose
        if color in ACT_COLORS:
            new["color"] = color
        if alert:
            new["alert"] = alert
        if a.get("kameras"):
            new["cams"] = a["kameras"] if isinstance(a["kameras"], list) else [str(a["kameras"])]
        if a.get("dauer_s"):
            new["min_s"] = a["dauer_s"]
        c = _act_rule_clean(new)
        if not c:
            return {"fehler": "Die Regel braucht mindestens einen Gegenstand, einen Bereich oder eine Haltung."}
        rules = [c if r is old else r for r in rules] if old else rules + [c]
        _kv_set("vision_rules", rules[:ACT_MAX_RULES])
        emit("vision-rules", {})
        return {"ok": True, "regel": _nf_rule_say(c), "neu": not old}
    r = _nf_pick(name, rules) if name else None
    if not r:
        return {"fehler": f"Eine Regel „{name}“ gibt es nicht. Vorhanden: " + ", ".join(x["name"] for x in rules)}
    if akt in ("loeschen", "losch", "entfernen", "weg"):
        rules = [x for x in rules if x["id"] != r["id"]]
    elif akt in ("an", "ein", "einschalten", "aktivieren", "aus", "ausschalten", "deaktivieren"):
        r["on"] = akt in ("an", "ein", "einschalten", "aktivieren")
    elif akt in ("melden", "handy", "push"):
        r["alert"] = "push"
    elif akt in ("hud", "anzeigen"):
        r["alert"] = "hud"
    elif akt in ("nicht melden", "stumm", "ruhig"):
        r["alert"] = "aus"
    else:
        return {"fehler": "aktion: liste, neu, loeschen, an, aus, melden, hud, nicht melden"}
    _kv_set("vision_rules", rules)
    emit("vision-rules", {})
    return {"ok": True, "regel": r["name"], "aktion": aktion}


def nf_objects(aktion: str, name: str = "", neu: str = "") -> dict:
    objs = _vision_objects()
    akt = _pc_norm(aktion)
    if akt in ("liste", "welche", "alle", ""):
        return {"objekte": [f"{o.get('name')} ({o.get('shots', 1)} Bilder)" for o in objs],
                "hinweis": "Neue Objekte anlernen geht nur mit Kamera im Bild: „Lerne dieses Objekt“ bei offener Kamera."}
    o = _nf_pick(name, objs)
    if not o:
        return {"fehler": f"Ein Objekt „{name}“ habe ich nicht gelernt." + (" Gelernt: " + ", ".join(x.get("name", "") for x in objs) if objs else "")}
    if akt in ("vergessen", "loeschen", "entfernen"):
        _kv_set("vision_learned", [x for x in objs if x is not o])
    elif akt in ("umbenennen", "nennen"):
        neu = " ".join(str(neu or "").split())[:40]
        if not neu:
            return {"fehler": "Neuer Name fehlt."}
        o["name"] = neu
        _kv_set("vision_learned", objs)
    else:
        return {"fehler": "aktion: liste, vergessen, umbenennen"}
    emit("vision-learned", {})
    return {"ok": True, "objekt": o.get("name")}


@_tool("kameras", "Eigene Kameras auflisten, dazu angelernte Objekte und Tätigkeits-Regeln (ohne Fenster)", {}, "lesen", group="Kamera")
async def _t_kameras(a, ctx):
    cams = await _cams_all()
    kinds = {"ha": "Home Assistant", "rtsp": "RTSP"}
    return {"kameras": [f"{c.get('name')} ({kinds.get(c.get('kind'), 'Bild-Adresse')})" for c in cams],
            "objekte": [o.get("name") for o in _vision_objects()], "regeln": [r["name"] for r in _act_rules() if r.get("on", True)]}


@_tool("kamera_ansehen", "Jetzt in eine eigene Kamera schauen und beschreiben, was zu sehen ist (ohne Fenster). "
       "Für 'Was ist in der Garage los?', 'Ist jemand an der Haustür?'", {"kamera": ("text", True, "Name der Kamera"),
                                                                           "frage": ("text", False, "worauf achten")}, "lesen", group="Kamera")
async def _t_kamera_ansehen(a, ctx):
    return await nf_cam_look(a["kamera"], a.get("frage", ""), ctx.get("dev", "?"))


@_tool("taetigkeiten", "Was die Kameras an Tätigkeiten erkannt haben (Protokoll): wer hat wann gespielt, telefoniert, gearbeitet …",
       {"stunden": ("zahl", False, "Zeitraum in Stunden, Standard 24"), "kamera": ("text", False, ""), "name": ("text", False, "Tätigkeit")},
       "lesen", group="Kamera")
async def _t_taetigkeiten(a, ctx):
    ev = _nf_events(float(a.get("stunden") or 24), a.get("kamera", ""), a.get("name", ""))
    return {"anzahl": len(ev), "zusammenfassung": nf_events_say(float(a.get("stunden") or 24), a.get("kamera", ""), a.get("name", "")),
            "eintraege": [f"{_nf_ago(e['t'])} {e.get('cam_name')}: {e.get('name')}" for e in ev[-25:]]}


@_tool("taetigkeit_regel", "Tätigkeits-Regeln der Kameras verwalten (ohne Fenster). aktion: liste, neu (auch ändern), loeschen, an, aus, "
       "melden (aufs Handy), hud, nicht melden. Für neu: gegenstaende (z. B. ['Handy']), bezug (hand, gesicht, nah, bild, ohne), "
       "farbe (rot, gruen, gelb, orange, blau, lila, weiss), haltung (sitzt, steht, liegt, arme_hoch), bereich (eingezeichneter Bereich), melden (handy, hud, aus)",
       {"aktion": ("text", True, ""), "name": ("text", False, "Name der Regel, z. B. 'Am Handy'"), "gegenstaende": ("liste", False, ""),
        "bezug": ("text", False, ""), "farbe": ("text", False, ""), "haltung": ("text", False, ""), "bereich": ("text", False, ""),
        "melden": ("text", False, ""), "kameras": ("liste", False, ""), "dauer_s": ("ganz", False, "erst nach so vielen Sekunden")},
       "normal", group="Kamera")
async def _t_taetigkeit_regel(a, ctx):
    return nf_rule(a["aktion"], a.get("name", ""), a)


@_tool("taetigkeiten_leeren", "Das Protokoll der erkannten Tätigkeiten löschen", {}, "kritisch", group="Kamera")
async def _t_taetigkeiten_leeren(a, ctx):
    _kv_set("vision_events", [])
    return {"ok": True}


TOOLS["taetigkeiten_leeren"]["ask"] = lambda a: "das Protokoll der erkannten Tätigkeiten löschen"


@_tool("kamera_objekte", "Angelernte Objekte der Kamera-Erkennung: aktion liste, vergessen, umbenennen (name, neu)",
       {"aktion": ("text", True, ""), "name": ("text", False, ""), "neu": ("text", False, "")}, "normal", group="Kamera")
async def _t_kamera_objekte(a, ctx):
    return nf_objects(a["aktion"], a.get("name", ""), a.get("neu", ""))


# ---------------- Gedanken (laufende Arbeiten) ----------------
def _nf_tasks(running_only: bool = True) -> list[dict]:
    sql = "SELECT id, ts, text, status FROM tasks " + ("WHERE status='denkt' " if running_only else "") + "ORDER BY id DESC LIMIT 20"
    return _q(sql)


def nf_thoughts(aktion: str, wer: str = "") -> dict:
    akt = _pc_norm(aktion)
    run = _nf_tasks(True)
    if akt in ("liste", "welche", ""):
        paused = {t["id"] for t in run if t["id"] in _task_paused and not _task_paused[t["id"]].is_set()}
        last = [t for t in _nf_tasks(False) if t["status"] != "denkt"][:3]
        return {"laufend": [f"{i + 1}: {t['text'][:90]}" + (" (pausiert)" if t["id"] in paused else "") for i, t in enumerate(run)],
                "zuletzt_fertig": [f"{t['text'][:80]} ({t['status']})" for t in last]}
    if akt in ("aufraeumen", "leeren"):
        ids = [r["id"] for r in _q("SELECT id FROM tasks WHERE status!='denkt'") if r["id"] not in _task_jobs]
        for i in ids:
            _q("DELETE FROM thoughts WHERE task=?", (i,))
            _q("DELETE FROM tasks WHERE id=?", (i,))
        return {"ok": True, "entfernt": len(ids)}
    if not run:
        return {"fehler": "Gerade läuft kein Gedanke."}
    w = _pc_norm(wer)
    if not w or w in ("alle", "alles"):
        sel = run
    elif w.isdigit() or _re.fullmatch(_NUMW, w):
        i = int(_num(w)) - 1
        sel = [run[i]] if 0 <= i < len(run) else []
    elif w in ("letzte", "letzten", "neueste", "aktuelle"):
        sel = run[:1]
    else:
        t = _nf_pick(wer, run, key=lambda x: x["text"])
        sel = [t] if t else []
    if not sel:
        return {"fehler": "Diesen Gedanken finde ich nicht. Laufend: " + "; ".join(f"{i + 1}: {t['text'][:60]}" for i, t in enumerate(run))}
    n = 0
    for t in sel:
        tid = t["id"]
        if akt in ("stoppen", "stopp", "beenden", "abbrechen"):
            job = _task_jobs.get(tid)
            if job:
                ev = _task_paused.get(tid)
                if ev:
                    ev.set()
                job.cancel()
                n += 1
        elif akt in ("pausieren", "pause", "anhalten"):
            n += bool(task_pause(tid, True))
        elif akt in ("fortsetzen", "weiter", "weitermachen"):
            n += bool(task_pause(tid, False))
        else:
            return {"fehler": "aktion: liste, stoppen, pausieren, fortsetzen, aufraeumen"}
    return {"ok": bool(n), "anzahl": n, "gedanken": [t["text"][:80] for t in sel]}


@_tool("gedanken", "Laufende Gedanken (Arbeiten im Hintergrund) ohne Fenster steuern: aktion liste, stoppen, pausieren, fortsetzen, aufraeumen. "
       "wer = Nummer aus der Liste, Stichwort oder 'alle'", {"aktion": ("text", True, ""), "wer": ("text", False, "")}, "normal")
async def _t_gedanken(a, ctx):
    return nf_thoughts(a["aktion"], a.get("wer", ""))


# ---------------- Gedächtnis pflegen ----------------
async def nf_memory(aktion: str) -> dict:
    akt = _pc_norm(aktion)
    if akt in ("aufraeumen", "ordnen", "sortieren"):
        o = await mem_organize(batches=10)
        return {"ok": True, "text": f"{o['geordnet']} Einträge geordnet, {o['doppelt']} doppelte zusammengelegt"
                                    + (f", {o['offen']} noch offen, das läuft im Hintergrund weiter." if o.get("offen") else ".")}
    if akt in ("lernen", "lerne", "jetzt lernen"):
        _kv_set("learn_fail", 0)
        o = await learn_once()
        return {"ok": True, "text": f"Gelernt: {o.get('facts', 0)} neue Fakten, {o.get('notes', 0)} aus Notizen, {o.get('search', 0)} aus Suchen."}
    if akt in ("stand", "status", "wie viel", "groesse"):
        rows = {r["status"]: r["n"] for r in _q("SELECT status, COUNT(*) AS n FROM facts GROUP BY status")}
        files = (_q("SELECT COUNT(*) AS n FROM files", one=True) or {}).get("n", 0)
        return {"ok": True, "text": f"Im Gedächtnis sind {rows.get('ok', 0)} Einträge" + (f", {rows['neu']} warten auf Bestätigung" if rows.get("neu") else "")
                                    + f", dazu {files} Dokumente."}
    if akt in ("neue bestaetigen", "alle bestaetigen", "bestaetigen"):
        n = (_q("SELECT COUNT(*) AS n FROM facts WHERE status='neu'", one=True) or {}).get("n", 0)
        _q("UPDATE facts SET status='ok' WHERE status='neu'")
        return {"ok": True, "text": f"{n} neue Einträge bestätigt."}
    return {"fehler": "aktion: aufraeumen, lernen, stand, bestaetigen"}


@_tool("gedaechtnis_pflege", "Gedächtnis ohne Fenster pflegen: aktion aufraeumen (ordnen, Doppeltes zusammenlegen), lernen (jetzt aus Gesprächen, "
       "Notizen, Mails lernen), stand (wie viel gespeichert ist), bestaetigen (neue Einträge übernehmen)", {"aktion": ("text", True, "")}, "normal")
async def _t_gedaechtnis_pflege(a, ctx):
    return await nf_memory(a["aktion"])


# ---------------- Verlauf ----------------
def nf_history(q: str, limit: int = 8) -> list[dict]:
    words = [w for w in _re.findall(r"[\wäöüß-]{3,}", q.lower()) if w not in ("über", "ueber", "haben", "wir", "habe", "ich", "dem", "der", "die", "das")][:6]
    if not words:
        return []
    rows = _q("SELECT ts, device, role, content FROM messages WHERE " + " AND ".join("LOWER(content) LIKE ?" for _ in words)
              + " ORDER BY ts DESC LIMIT ?", (*[f"%{w}%" for w in words], max(1, min(limit, 30))))
    return rows


@_tool("verlauf_suchen", "Im Gesprächsverlauf aller Geräte suchen (wann wurde worüber gesprochen), ohne Fenster",
       {"suche": ("text", True, ""), "anzahl": ("ganz", False, "")}, "lesen")
async def _t_verlauf_suchen(a, ctx):
    rows = nf_history(a["suche"], int(a.get("anzahl") or 8))
    return {"treffer": [f"{_nf_ago(r['ts'])} {'Du' if r['role'] == 'user' else 'Jarvis'} ({_dev_name(r['device'])}): {r['content'][:200]}" for r in rows]}


# ---------------- Dokumente ----------------
def _nf_file(name: str) -> dict | None:
    rows = _q("SELECT id, ts, name, summary, status, learned FROM files ORDER BY ts DESC LIMIT 400")
    return _nf_pick(name, rows)


@_tool("dokumente", "Eigene Dokumente und Dateien auflisten (neueste zuerst), optional nach Stichwort", {"suche": ("text", False, "")}, "lesen")
async def _t_dokumente(a, ctx):
    rows = _q("SELECT id, ts, name, summary FROM files ORDER BY ts DESC LIMIT 400")
    if a.get("suche"):
        q = _pc_norm(a["suche"])
        rows = [r for r in rows if q in _pc_norm(r["name"]) or q in _pc_norm(r.get("summary") or "")]
    return {"anzahl": len(rows), "dokumente": [f"{r['name']} ({_nf_ago(r['ts'])})" + (f": {r['summary'][:120]}" if r.get("summary") else "") for r in rows[:20]]}


@_tool("dokument_fragen", "Eine Frage zu einem bestimmten Dokument beantworten, nur aus dem Dokument (ohne Dokument-Fenster)",
       {"dokument": ("text", True, "Name der Datei, ungefähr reicht"), "frage": ("text", True, "")}, "lesen")
async def _t_dokument_fragen(a, ctx):
    f = _nf_file(a["dokument"])
    if not f:
        return {"fehler": f"Ein Dokument „{a['dokument']}“ finde ich nicht."}
    f = _q("SELECT * FROM files WHERE id=?", (f["id"],), one=True)
    text = await _file_text(f)
    if not text:
        return {"fehler": f"Aus „{f['name']}“ konnte ich keinen Text lesen."}
    r = await ai_chat([{"role": "system", "content": "Du bist Jarvis. Beantworte die Frage zum folgenden Dokument auf Deutsch, knapp, zum Vorlesen. "
                                                     "Nur aus dem Dokument; steht es nicht drin, sag das.\n\n"
                                                     f"Dokument „{f['name']}“:\n{_doc_pick(text, a['frage'])}"},
                       {"role": "user", "content": a["frage"]}], max_tokens=500, temperature=0.2, timeout=80)
    out = (r.get("text") or "").strip()
    return {"dokument": f["name"], "antwort": _strip_think(out)} if out else {"fehler": "Keine KI erreichbar."}


# ---------------- Werkzeuge: Freigabe und Protokoll ----------------
_NF_POL = {"sofort": "sofort", "immer": "sofort", "ohne fragen": "sofort", "fragen": "fragen", "nachfragen": "fragen", "vorher fragen": "fragen",
           "aus": "aus", "sperren": "aus", "gesperrt": "aus", "standard": "standard", "zuruecksetzen": "standard"}


@_tool("werkzeug_freigabe", "Freigabe eines Werkzeugs ändern: stufe sofort (ohne Nachfrage), fragen (vorher fragen), aus (gesperrt), standard",
       {"werkzeug": ("text", True, "Name des Werkzeugs, z. B. pc_schliessen"), "stufe": ("text", True, "")}, "kritisch")
async def _t_werkzeug_freigabe(a, ctx):
    t = TOOLS.get(a["werkzeug"]) or _nf_pick(a["werkzeug"], list(TOOLS.values()))
    if not t:
        return {"fehler": f"Ein Werkzeug „{a['werkzeug']}“ gibt es nicht."}
    pol = _NF_POL.get(_pc_norm(a["stufe"]))
    if not pol:
        return {"fehler": "stufe: sofort, fragen, aus oder standard"}
    if t["name"] == "werkzeug_freigabe" and pol in ("sofort", "aus"):
        return {"fehler": "Diese Freigabe bleibt immer mit Nachfrage."}
    p = _kv_get("tool_policy", {}) or {}
    if pol == "standard":
        p.pop(t["name"], None)
    else:
        p[t["name"]] = pol
    _kv_set("tool_policy", p)
    return {"ok": True, "werkzeug": t["name"], "freigabe": _tool_policy(t["name"], t["risk"])}


TOOLS["werkzeug_freigabe"]["ask"] = lambda a: f"die Freigabe von „{a.get('werkzeug')}“ auf „{a.get('stufe')}“ stellen"


@_tool("werkzeug_protokoll", "Was Jarvis zuletzt ausgeführt hat (Werkzeug-Protokoll mit Ergebnis)",
       {"anzahl": ("ganz", False, "Standard 10"), "werkzeug": ("text", False, "")}, "lesen")
async def _t_werkzeug_protokoll(a, ctx):
    n = max(1, min(int(a.get("anzahl") or 10), 40))
    rows = _q("SELECT ts, tool, decision, origin FROM tool_log WHERE (?='' OR tool=?) AND tool NOT IN ('werkzeug_protokoll') ORDER BY id DESC LIMIT ?",
              (a.get("werkzeug", ""), a.get("werkzeug", ""), n))
    return {"protokoll": [f"{_nf_ago(r['ts'])} {r['tool']}: {r['decision']}" + (f" ({r['origin']})" if r.get("origin") else "") for r in rows]}


# ---------------- Geräte ----------------
def nf_devices() -> list[dict]:
    now = time.time()
    names = _kv_get("device_names", {}) or {}
    known = _kv_get("devices_known", {}) or {}
    out = []
    for dev in set(known) | set(_devices):
        live, k = _devices.get(dev) or {}, known.get(dev) or {}
        seen = max(k.get("seen", 0), live.get("seen", 0))
        out.append({"id": dev, "name": names.get(dev) or live.get("name") or k.get("name") or dev, "online": now - live.get("seen", 0) < 30,
                    "seen": seen, "mode": live.get("mode") or k.get("mode", "")})
    out.sort(key=lambda d: (not d["online"], -(d["seen"] or 0)))
    return out


@_tool("geraete", "Welche Geräte mit Jarvis verbunden sind (online, zuletzt gesehen)", {}, "lesen")
async def _t_geraete(a, ctx):
    ds = nf_devices()
    return {"online": [d["name"] + (" (PC)" if d["mode"] == "pc" else "") for d in ds if d["online"]],
            "offline": [f"{d['name']} (zuletzt {_nf_ago(d['seen'])})" for d in ds if not d["online"] and d["seen"]][:10]}


@_tool("geraet_umbenennen", "Ein Gerät umbenennen; ohne geraet = dieses Gerät", {"name": ("text", True, "neuer Name"), "geraet": ("text", False, "bisheriger Name")}, "normal")
async def _t_geraet_umbenennen(a, ctx):
    dev = ctx.get("dev", "?")
    if a.get("geraet"):
        d = _nf_pick(a["geraet"], nf_devices())
        if not d:
            return {"fehler": f"Ein Gerät „{a['geraet']}“ kenne ich nicht."}
        dev = d["id"]
    if not _DEVICE_RE.match(dev):
        return {"fehler": "Dieses Gerät kann ich nicht umbenennen."}
    names = _kv_get("device_names", {}) or {}
    names[dev] = a["name"].strip()[:40]
    _kv_set("device_names", names)
    return {"ok": True, "name": names[dev]}


# ---------------- Alarme ----------------
def nf_alarms(aktion: str) -> dict:
    akt = _pc_norm(aktion)
    if akt in ("quittieren", "bestaetigen", "ok"):
        rows = _q("SELECT id FROM alarms WHERE active=1 AND acked=0")
        for r in rows:
            _q("UPDATE alarms SET acked=1 WHERE id=?", (r["id"],))
            emit("alarm-ack", {"id": r["id"]})
        return {"ok": True, "text": f"{len(rows)} {'Alarm' if len(rows) == 1 else 'Alarme'} quittiert." if rows else "Es gibt keinen offenen Alarm."}
    if akt.startswith("test") or akt.startswith("probe"):
        lvl = next((l for l in LEVELS if l in akt), "gelb")
        alarm_raise("test", lvl, "Test", f"Probealarm Stufe {lvl}")
        return {"ok": True, "text": f"Probealarm Stufe {lvl} ausgelöst."}
    rows = _q("SELECT * FROM alarms WHERE active=1 ORDER BY ts DESC LIMIT 10")
    if not rows:
        return {"ok": True, "text": "Kein Alarm aktiv, alles ruhig."}
    return {"ok": True, "text": f"{len(rows)} aktiv: " + "; ".join(f"{r['level']}: {r['text']}" + (" (quittiert)" if r["acked"] else "") for r in rows)}


@_tool("alarme", "Alarme ohne Fenster: aktion liste (aktive Alarme), quittieren, test (Probealarm, optional Stufe gelb/orange/rot im Text)",
       {"aktion": ("text", True, "")}, "normal")
async def _t_alarme(a, ctx):
    return nf_alarms(a["aktion"])


# ---------------- OneDrive ----------------
async def nf_onedrive(aktion: str) -> dict:
    if not _od_ready():
        return {"ok": False, "text": "OneDrive ist noch nicht verbunden. Das Verbinden geht einmalig in den Einstellungen unter Dienste."}
    if _pc_norm(aktion).startswith(("abgleich", "sync", "synchron", "jetzt")):
        if _od_state["running"]:
            return {"ok": True, "text": "Der OneDrive-Abgleich läuft schon."}
        asyncio.create_task(od_sync(force=True))
        return {"ok": True, "text": "OneDrive-Abgleich gestartet. Neue Dateien lerne ich nach und nach."}
    last = _od_state.get("last") or 0
    return {"ok": True, "text": "OneDrive ist verbunden" + (f", zuletzt abgeglichen {_nf_ago(last)}" if last else "")
                                + (f". Fehler: {_od_state['error']}" if _od_state.get("error") else ".")}


@_tool("onedrive", "OneDrive ohne Fenster: aktion stand oder abgleich (neue Dateien jetzt holen und lernen)", {"aktion": ("text", True, "")}, "normal")
async def _t_onedrive(a, ctx):
    return await nf_onedrive(a["aktion"])


# ---------------- Designer: Vorlagen und Leiste ----------------
def _nf_presets() -> list[dict]:
    v = _kv_get("hud_presets", [])
    return v if isinstance(v, list) else []


@_tool("hud_vorlage", "HUD-Vorlagen aus dem Designer: aktion liste oder laden (name). Laden stellt dieses Gerät auf die Vorlage um.",
       {"aktion": ("text", True, ""), "name": ("text", False, "")}, "normal")
async def _t_hud_vorlage(a, ctx):
    ps = _nf_presets()
    if _pc_norm(a["aktion"]) in ("liste", "welche", ""):
        return {"vorlagen": [p.get("name") for p in ps]}
    p = _nf_pick(a.get("name", ""), ps)
    if not p:
        return {"fehler": "Diese Vorlage gibt es nicht." + (" Vorhanden: " + ", ".join(x.get("name", "") for x in ps) if ps else " Es sind noch keine gespeichert.")}
    return {"ok": True, "vorlage": p["name"], "_client": {"hud_preset": p["name"]}}


def _nf_bar_item(dev: str, name: str) -> dict | None:
    items = [it for it in (_hud_cat.get(dev) or []) if it["k"].startswith("bar:")]
    return _nf_pick(name, items, key=lambda it: it["n"].split(": ", 1)[-1])


# ---------------- Feste Sprachbefehle (gehen auch ohne externe KI) ----------------
_NF_CAM_ASK = _re.compile(r"\b(was siehst du|was ist|was passiert|was tut sich|was läuft|wer ist|ist (da )?jemand|ist was|schau\w*|guck\w*|wie sieht es)\b", _re.I)
_NF_CAM_WORD = _re.compile(r"\bkamera\s+[„\"']?(.+?)[“\"']?(?:\s+(?:los|zu sehen|gerade|jetzt|an|aus))*[\s?.!]*$", _re.I)
_NF_EV = _re.compile(r"\b(welche|was für|zeig\w* mir keine)?\s*tätigkeiten\b|\bwas (ist|war|wurde)\b.*\bauf den kameras\b|\bwas haben die kameras\b|"
                     r"\bwas (ist|war) (heute |gestern )?(bei|auf) (den )?kameras\b", _re.I)
_NF_RULE_SET = _re.compile(r"^\s*(?:jarvis[\s,]*)?(?:die\s+)?(?:tätigkeits-?)?regel\s+[„\"']?(.+?)[“\"']?\s+(an|aus|einschalten|ausschalten|aktivieren|deaktivieren|"
                           r"löschen|entfernen|aufs handy melden|melden|nicht mehr melden|nicht melden)[\s.!]*$", _re.I)
_NF_RULE_LIST = _re.compile(r"\b(welche|meine|zeig\w*|liste)\b.*\b(tätigkeits-?)?regeln\b|\bregeln der kameras?\b", _re.I)
_NF_OBJ_LIST = _re.compile(r"\bwelche objekte\b|\b(angelernte|gelernte) objekte\b", _re.I)
_NF_OBJ_FORGET = _re.compile(r"^\s*(?:jarvis[\s,]*)?vergiss\s+das\s+objekt\s+[„\"']?(.+?)[“\"']?[\s.!]*$", _re.I)
_NF_OBJ_RENAME = _re.compile(r"^\s*(?:jarvis[\s,]*)?benenne\s+das\s+objekt\s+[„\"']?(.+?)[“\"']?\s+(?:in|zu)\s+[„\"']?(.+?)[“\"']?\s+um[\s.!]*$", _re.I)
_NF_CAM_LIST = _re.compile(r"\b(welche kameras|meine kameras|kameras auflisten)\b", _re.I)
_NF_TH_LIST = _re.compile(r"\b(was denkst du gerade|woran (denkst|arbeitest) du|welche gedanken|was läuft (gerade )?im hintergrund|laufende gedanken)\b", _re.I)
_NF_TH_ACT = _re.compile(r"\b(stopp?e?|beende|brich|halte?|pausier\w*|setze?|mach)\b\s+(?:den\s+|die\s+|alle\s+)?(?:gedanken?|arbeit\w*)\s*"
                         r"(?:nummer\s+)?(.*?)\s*(ab|an|fort|weiter)?[\s.!]*$", _re.I)
_NF_TH_CLEAR = _re.compile(r"\b(räum|räume)\b.*\bgedanken\b.*\bauf\b|\bgedanken (aufräumen|leeren)\b", _re.I)
_NF_MEM_ORG = _re.compile(r"\b(räum|räume|ordne|sortier\w*)\b.*\b(dein|das|mein)\s+gedächtnis\b|\bgedächtnis (aufräumen|ordnen)\b", _re.I)
_NF_MEM_LEARN = _re.compile(r"^\s*(?:jarvis[\s,]*)?(lern\w* jetzt|jetzt lernen|lern\w* (aus )?(meinen|den) (daten|gesprächen|notizen|mails) jetzt)[\s.!]*$", _re.I)
_NF_MEM_STAT = _re.compile(r"\b(wie viel(e)? (weißt du|hast du gespeichert|einträge)|wie groß ist dein gedächtnis|stand (des|vom) gedächtnis)\b", _re.I)
_NF_HIST = _re.compile(r"^\s*(?:jarvis[\s,]*)?(?:wann haben wir|wann hab(?:e)? ich|wann hatten wir)\s+(?:das letzte mal\s+|zuletzt\s+)?(?:über|ueber|von)\s+(.+?)\s+"
                       r"(?:gesprochen|geredet|geschrieben|gesprochen haben)[\s?.!]*$|^\s*(?:jarvis[\s,]*)?such\w*\s+im\s+verlauf\s+nach\s+(.+?)[\s?.!]*$", _re.I)
_NF_DOCS = _re.compile(r"\bwelche (dokumente|dateien) (hast du|habe ich|kennst du)\b|\bmeine (neuesten |letzten )?(dokumente|dateien)\b", _re.I)
_NF_LOG = _re.compile(r"\bwas hast du (heute |zuletzt |eben )?(ausgeführt|gemacht|erledigt)\b|\bwerkzeug-?protokoll\b", _re.I)
_NF_DEV = _re.compile(r"\bwelche geräte\b|\bgeräte (online|verbunden)\b", _re.I)
_NF_DEV_NAME = _re.compile(r"^\s*(?:jarvis[\s,]*)?(?:nenne|benenne)\s+(?:dieses|das)\s+gerät\s+(?:in\s+)?[„\"']?(.+?)[“\"']?(?:\s+um)?[\s.!]*$", _re.I)
_NF_ALARM = _re.compile(r"\b(welche alarme|gibt es (einen )?alarm|alarme? (quittieren|bestätigen|ausschalten|aus)|quittier\w* (den |die |alle )?alarme?|probealarm)\b", _re.I)
_NF_OD = _re.compile(r"\bonedrive\b.*\b(abgleichen|synchronisieren|abgleich|sync|aktualisieren|verbunden|stand)\b|\b(gleich\w*|synchronisier\w*)\b.*\bonedrive\b", _re.I)
_NF_PRESET = _re.compile(r"^\s*(?:jarvis[\s,]*)?(?:lade|nimm|wechsle zu)\s+(?:die\s+)?(?:designer-?|hud-?)?vorlage\s+[„\"']?(.+?)[“\"']?[\s.!]*$|\bwelche (designer-?|hud-?)?vorlagen\b", _re.I)
_NF_BAR = _re.compile(r"^\s*(?:jarvis[\s,]*)?(?:nimm|leg|setz|pack|füge?)\s+(?:das\s+|die\s+|den\s+)?(.+?)\s+(in|zu|aus|von)\s+(?:die|der|den|meine[nr]?)\s+"
                      r"(leiste|favoriten|menüleiste)(?:\s+(?:hinzu|raus|weg))?[\s.!]*$", _re.I)


async def _nf_intent(text: str, low: str, dev: str) -> dict | None:
    say = lambda s: {"handled": True, "say": s, "display": s}  # noqa: E731
    # Kamera ansehen: "Was siehst du auf der Kamera Garage?", "Ist jemand an der Kamera Haustür?"
    if "kamera" in low and _NF_CAM_ASK.search(low) and not _re.search(r"\b(zeig|öffne|bildschirm|monitorwand|alle kameras)\b", low):
        m = _NF_CAM_WORD.search(text)
        if m:
            r = await nf_cam_look(m.group(1), text, dev)
            return say(r.get("beschreibung") or r.get("fehler", "Das ging nicht."))
    if "kamera" not in low and _NF_CAM_ASK.search(low) and _re.search(r"\b(los|zu sehen|jemand)\b", low) and not _re.search(r"\b(welt|heute|morgen|bildschirm)\b", low):
        cams = await _cams_all()
        cam = next((c for c in sorted(cams, key=lambda c: -len(c.get("name", ""))) if len(c.get("name", "")) >= 4 and c["name"].lower() in low), None)
        if cam:
            r = await nf_cam_look(cam["name"], text, dev)
            return say(r.get("beschreibung") or r.get("fehler", "Das ging nicht."))
    if _NF_CAM_LIST.search(low):
        cams = await _cams_all()
        return say(("Kameras: " + ", ".join(c.get("name", "") for c in cams) + ".") if cams else "Es ist noch keine Kamera eingerichtet.")
    m = _NF_RULE_SET.match(text)
    if m:
        w = _pc_norm(m.group(2))
        akt = ("loeschen" if w.startswith(("losch", "entfern")) else "nicht melden" if "nicht" in w else "melden" if "melden" in w
               else "an" if w in ("an", "einschalten", "aktivieren") else "aus")
        r = nf_rule(akt, m.group(1))
        return say(r.get("fehler") or f"Regel „{r['regel']}“: " + {"loeschen": "gelöscht", "nicht melden": "meldet nicht mehr", "melden": "meldet jetzt aufs Handy",
                                                                    "an": "ist an", "aus": "ist aus"}[akt] + ".")
    if _NF_RULE_LIST.search(low):
        r = nf_rule("liste")
        return say(("Regeln: " + "; ".join(r["regeln"]) + ".") if r["regeln"] else "Es gibt keine Tätigkeits-Regeln.")
    if _NF_EV.search(low) and not _re.search(r"\b(regel|einstell|öffne|zeig mir die)\b", low):
        hours = 24 * 7 if "woche" in low else 48 if "gestern" in low else 24
        nm = _re.search(r"\b(?:wie oft|wann)\b.*?\b(gespielt|telefoniert|gearbeitet|gelesen|getrunken|gegessen|ferngesehen|gelegen)\b", low)
        name = {"gespielt": "Spielt", "telefoniert": "Telefoniert", "gearbeitet": "Arbeit", "gelesen": "Liest", "getrunken": "Trinkt",
                "gegessen": "Isst", "ferngesehen": "Schaut fern", "gelegen": "Liegt"}.get(nm.group(1), "") if nm else ""
        return say(nf_events_say(hours, "", name))
    if _NF_OBJ_LIST.search(low):
        r = nf_objects("liste")
        return say(("Gelernte Objekte: " + ", ".join(r["objekte"]) + ".") if r["objekte"] else "Ich habe noch keine eigenen Objekte gelernt.")
    m = _NF_OBJ_FORGET.match(text)
    if m:
        r = nf_objects("vergessen", m.group(1))
        return say(r.get("fehler") or f"„{r['objekt']}“ vergessen.")
    m = _NF_OBJ_RENAME.match(text)
    if m:
        r = nf_objects("umbenennen", m.group(1), m.group(2))
        return say(r.get("fehler") or f"Heißt jetzt „{r['objekt']}“.")
    # Gedanken
    if _NF_TH_CLEAR.search(low):
        r = nf_thoughts("aufraeumen")
        return say(f"{r['entfernt']} fertige Gedanken entfernt.")
    if _NF_TH_LIST.search(low):
        r = nf_thoughts("liste")
        if not r["laufend"]:
            return say("Gerade läuft nichts im Hintergrund." + (" Zuletzt: " + "; ".join(r["zuletzt_fertig"][:2]) + "." if r["zuletzt_fertig"] else ""))
        return say(f"{len(r['laufend'])} {'Gedanke läuft' if len(r['laufend']) == 1 else 'Gedanken laufen'}: " + "; ".join(r["laufend"]) + ".")
    m = _NF_TH_ACT.search(low)
    if m and _re.search(r"\bgedanke", low):
        v = m.group(1)
        akt = "pausieren" if v.startswith(("pausier", "halt")) and m.group(3) not in ("fort", "weiter") else "fortsetzen" if (m.group(3) in ("fort", "weiter") or v.startswith("setz")) else "stoppen"
        wer = "alle" if "alle" in low else (m.group(2) or "").strip()
        r = nf_thoughts(akt, wer)
        if r.get("fehler"):
            return say(r["fehler"])
        verb = {"stoppen": "gestoppt", "pausieren": "pausiert", "fortsetzen": "läuft weiter"}[akt]
        return say(f"{r['anzahl']} {'Gedanke' if r['anzahl'] == 1 else 'Gedanken'} {verb}." if r["anzahl"] else "Da war nichts zu tun.")
    # Gedächtnis
    if _NF_MEM_ORG.search(low):
        return say((await nf_memory("aufraeumen"))["text"])
    if _NF_MEM_LEARN.match(text):
        return say((await nf_memory("lernen"))["text"])
    if _NF_MEM_STAT.search(low):
        return say((await nf_memory("stand"))["text"])
    m = _NF_HIST.match(text)
    if m:
        q = (m.group(1) or m.group(2) or "").strip()
        rows = nf_history(q, 5)
        if not rows:
            return say(f"Über „{q}“ finde ich nichts im Verlauf, {USER_TITLE}.")
        first = rows[-1]
        return say(f"Zuletzt am {_nf_ago(rows[0]['ts'])}: „{rows[0]['content'][:140]}“." + (f" Insgesamt {len(rows)} Stellen, die älteste {_nf_ago(first['ts'])}." if len(rows) > 1 else ""))
    if _NF_DOCS.search(low):
        rows = _q("SELECT name, ts FROM files ORDER BY ts DESC LIMIT 8")
        return say(("Die neuesten: " + ", ".join(f"{r['name']} ({_nf_ago(r['ts'])})" for r in rows) + ".") if rows else "Ich habe noch keine Dokumente.")
    if _NF_LOG.search(low):
        rows = _q("SELECT ts, tool, decision FROM tool_log ORDER BY id DESC LIMIT 6")
        return say(("Zuletzt: " + "; ".join(f"{_nf_ago(r['ts'])} {r['tool']} ({r['decision']})" for r in rows) + ".") if rows else "Ich habe noch nichts ausgeführt.")
    if _NF_DEV.search(low):
        ds = nf_devices()
        on = [d["name"] for d in ds if d["online"]]
        return say(("Online: " + ", ".join(on) + ".") if on else "Gerade ist kein Gerät online.")
    m = _NF_DEV_NAME.match(text)
    if m:
        r = await _t_geraet_umbenennen({"name": m.group(1)}, {"dev": dev})
        return say(r.get("fehler") or f"Dieses Gerät heißt jetzt „{r['name']}“.")
    if _NF_ALARM.search(low):
        akt = "test" + (" " + next((l for l in LEVELS if l in low), "")) if "probe" in low else \
              "quittieren" if _re.search(r"quittier|bestätig|ausschalten|\baus\b", low) else "liste"
        return say(nf_alarms(akt)["text"])
    if _NF_OD.search(low):
        return say((await nf_onedrive("abgleich" if _re.search(r"gleich|synchron|sync|aktualis", low) else "stand"))["text"])
    m = _NF_PRESET.search(text)
    if m:
        if not m.group(1):
            ps = _nf_presets()
            return say(("Vorlagen: " + ", ".join(p.get("name", "") for p in ps) + ".") if ps else "Es sind noch keine Vorlagen gespeichert.")
        r = await _t_hud_vorlage({"aktion": "laden", "name": m.group(1)}, {"dev": dev})
        if r.get("fehler"):
            return say(r["fehler"])
        return {**say(f"Ich lade die Vorlage „{r['vorlage']}“."), **r["_client"]}
    m = _NF_BAR.match(text)
    if m:
        it = _nf_bar_item(dev, m.group(1))
        if it:
            on = m.group(2).lower() in ("in", "zu")
            where = "Favoriten" if "favorit" in it["n"].lower() else "Leiste"
            return {**say(f"{it['n'].split(': ', 1)[-1]} ist {'jetzt in' if on else 'nicht mehr in'} der {where}."), "set": [{"k": it["k"], "v": on}]}
    return None


_nf_prev_phase2 = phase2_intent


async def phase2_intent(text: str, dev: str):  # noqa: F811 - alles ohne Fenster (Kameras, Gedanken, Gedächtnis, Geräte …)
    low = (text or "").lower().strip()
    if PREFS_UPSTREAM or _listen_active(dev):
        return await _nf_prev_phase2(text, dev)
    p = _pending.get(dev)
    if p and time.time() - p["ts"] < 180 and (_YES.search(low) or _NO.search(low)):
        return await _nf_prev_phase2(text, dev)
    try:
        r = await _nf_intent(text, low, dev)
    except Exception as exc:  # noqa: BLE001
        print(f"Sprachbefehl (ohne Fenster): {exc}", flush=True)
        r = None
    return r or await _nf_prev_phase2(text, dev)


_CLIENT_KEYS = (*_CLIENT_KEYS, "hud_preset", "set")



# =====================================================================
# Spotify (Web API): verbinden, suchen, abspielen, steuern
# Anmeldung wie beim Google Kalender: eigene Spotify-App (nur Client-ID, PKCE), Umleitung auf
# http://127.0.0.1:53682/callback, die Adresse aus der Adresszeile wird ins HUD kopiert.
# Abspielen und Steuern verlangt bei Spotify ein Premium-Konto. Spielt auf jedem Spotify-Gerät
# (PC, Handy, Lautsprecher); ist keins aktiv, startet Jarvis Spotify am PC.
# =====================================================================
SPOTIFY_AUTH = "https://accounts.spotify.com/authorize"
SPOTIFY_TOKEN = "https://accounts.spotify.com/api/token"
SPOTIFY_API = "https://api.spotify.com/v1"
SPOTIFY_REDIRECT = "http://127.0.0.1:53682/callback"
SPOTIFY_SCOPE = ("user-read-playback-state user-modify-playback-state user-read-currently-playing "
                 "playlist-read-private playlist-read-collaborative user-library-read user-read-private")
SECRET_FIELDS |= {"spotify_refresh_token"}
PLAIN_FIELDS |= {"spotify_client_id", "spotify_device"}
_sptok: dict = {}
_sp_oauth: dict = {}
_sp_last: dict = {"t": 0.0}  # wann Jarvis zuletzt über Spotify abgespielt hat (Pause/Weiter gehen dann an Spotify)
_SECRETS_HOOKS.append(_sptok.clear)


def _sp_ready() -> bool:
    s = _secrets_load()
    return bool(s.get("spotify_client_id") and s.get("spotify_refresh_token"))


@app.post("/j/spotify/auth-url")
async def spotify_auth_url():
    s = _secrets_load()
    if not s.get("spotify_client_id"):
        return JSONResponse({"ok": False, "msg": "Zuerst die Client-ID eintragen und speichern."})
    verifier = _secrets.token_urlsafe(48)
    state = _secrets.token_urlsafe(12)
    challenge = base64.urlsafe_b64encode(_hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    _sp_oauth.clear()
    _sp_oauth.update(state=state, verifier=verifier, t=time.time())
    q = {"client_id": s["spotify_client_id"].strip(), "response_type": "code", "redirect_uri": SPOTIFY_REDIRECT, "scope": SPOTIFY_SCOPE,
         "state": state, "code_challenge_method": "S256", "code_challenge": challenge, "show_dialog": "true"}
    return JSONResponse({"ok": True, "url": SPOTIFY_AUTH + "?" + _urlencode(q)})


@app.post("/j/spotify/code")
async def spotify_code(request: Request):
    try:
        raw = str((await request.json()).get("url", "")).strip()
    except Exception:  # noqa: BLE001
        raw = ""
    qs = _parse_qs(_urlparse(raw).query) if ("code=" in raw or "error=" in raw) else {"code": [raw]}
    if qs.get("error"):
        return JSONResponse({"ok": False, "msg": f"Spotify meldet: {qs['error'][0]}"})
    code = (qs.get("code") or [""])[0]
    if not code or not _sp_oauth or time.time() - _sp_oauth.get("t", 0) > 1800:
        return JSONResponse({"ok": False, "msg": "Kein Code gefunden oder Anmeldung abgelaufen. Bitte neu starten."})
    if qs.get("state") and qs["state"][0] != _sp_oauth.get("state"):
        return JSONResponse({"ok": False, "msg": "Die Adresse gehört nicht zu dieser Anmeldung. Bitte neu starten."})
    s = _secrets_load()
    async with httpx.AsyncClient(timeout=20.0) as c:
        r = await c.post(SPOTIFY_TOKEN, data={"grant_type": "authorization_code", "code": code, "redirect_uri": SPOTIFY_REDIRECT,
                                              "client_id": s.get("spotify_client_id", "").strip(), "code_verifier": _sp_oauth.get("verifier", "")})
    j = r.json() if r.content else {}
    if r.status_code != 200 or not j.get("refresh_token"):
        return JSONResponse({"ok": False, "msg": f"Anmeldung fehlgeschlagen: {j.get('error_description') or j.get('error') or r.status_code}"})
    s["spotify_refresh_token"] = j["refresh_token"]
    _secrets_save(s)
    _sptok.update(token=j.get("access_token", ""), exp=time.time() + int(j.get("expires_in", 3600)) - 60)
    _sp_oauth.clear()
    try:
        me = await _sp("GET", "/me")
        who = me.get("display_name") or me.get("id") or ""
        prem = me.get("product") == "premium"
    except Exception:  # noqa: BLE001
        who, prem = "", True
    msg = f"Spotify ist verbunden{(' als ' + who) if who else ''}."
    if not prem:
        msg += " Achtung: Abspielen über Jarvis verlangt Spotify Premium."
    return JSONResponse({"ok": True, "msg": msg})


async def _sp_token() -> str:
    if _sptok.get("token") and _sptok.get("exp", 0) > time.time():
        return _sptok["token"]
    s = _secrets_load()
    if not s.get("spotify_refresh_token"):
        raise RuntimeError("Spotify ist nicht verbunden. Einstellungen → Verbindungen → Spotify")
    async with httpx.AsyncClient(timeout=20.0) as c:
        r = await c.post(SPOTIFY_TOKEN, data={"grant_type": "refresh_token", "refresh_token": s["spotify_refresh_token"],
                                              "client_id": s.get("spotify_client_id", "").strip()})
    j = r.json() if r.content else {}
    if r.status_code != 200:
        raise RuntimeError("Spotify-Anmeldung abgelaufen, bitte neu verbinden" if j.get("error") == "invalid_grant"
                           else f"Spotify: {j.get('error_description') or j.get('error') or r.status_code}")
    if j.get("refresh_token") and j["refresh_token"] != s["spotify_refresh_token"]:
        s["spotify_refresh_token"] = j["refresh_token"]  # Spotify tauscht den Schlüssel manchmal aus
        _secrets_save(s)
    _sptok.update(token=j["access_token"], exp=time.time() + int(j.get("expires_in", 3600)) - 60)
    return _sptok["token"]


class SpotifyError(RuntimeError):
    def __init__(self, msg: str, reason: str = "", status: int = 0):
        super().__init__(msg)
        self.reason, self.status = reason, status


_SP_REASONS = {"PREMIUM_REQUIRED": "Abspielen über Jarvis geht nur mit Spotify Premium.",
               "NO_ACTIVE_DEVICE": "Gerade ist kein Spotify-Gerät aktiv.",
               "UNKNOWN": "Spotify hat den Befehl abgelehnt."}


async def _sp(method: str, path: str, params: dict | None = None, body: dict | None = None):
    for attempt in (0, 1):
        tok = await _sp_token()
        async with httpx.AsyncClient(timeout=20.0) as c:
            r = await c.request(method, SPOTIFY_API + path, params=params, json=body, headers={"Authorization": f"Bearer {tok}"})
        if r.status_code == 401 and attempt == 0:
            _sptok.clear()
            continue
        if r.status_code == 429 and attempt == 0:
            await asyncio.sleep(min(5.0, float(r.headers.get("Retry-After", "2") or 2)))
            continue
        break
    if r.status_code in (200, 201, 202, 204):
        try:
            return r.json() if r.content else {}
        except ValueError:
            return {}
    try:
        err = (r.json() or {}).get("error") or {}
    except ValueError:
        err = {}
    reason = str(err.get("reason") or "") if isinstance(err, dict) else ""
    msg = err.get("message") if isinstance(err, dict) else str(err)
    if r.status_code == 404 and not reason and "device" in str(msg).lower():
        reason = "NO_ACTIVE_DEVICE"
    raise SpotifyError(_SP_REASONS.get(reason) or f"Spotify: {msg or r.status_code}", reason, r.status_code)


async def sp_devices() -> list[dict]:
    return [d for d in ((await _sp("GET", "/me/player/devices")) or {}).get("devices", []) if not d.get("is_restricted")]


async def _sp_pick_device(dev: str, want: str = "") -> dict | None:
    """Wunschgerät > aktives Gerät > Standardgerät aus den Einstellungen > Computer > erstes. Sonst Spotify am PC starten."""
    devs = await sp_devices()
    pref = want or _secrets_load().get("spotify_device", "")
    if want:
        hit = _sp_match_dev(want, devs)
        if hit:
            return hit
    act = next((d for d in devs if d.get("is_active")), None)
    if act and not want:
        return act
    if pref:
        hit = _pc_best(pref, [(d.get("name", ""), d) for d in devs])
        if hit:
            return hit
    comp = next((d for d in devs if d.get("type") == "Computer"), None)
    if comp or devs:
        return comp or devs[0]
    if not _pc_target(dev):
        return None
    try:  # Spotify am PC öffnen und warten, bis es sich bei Spotify meldet
        await pc_call(dev, "start", {"name": "spotify"}, timeout=20)
    except Exception:  # noqa: BLE001
        return None
    for _ in range(12):
        await asyncio.sleep(1.5)
        devs = await sp_devices()
        if devs:
            return next((d for d in devs if d.get("type") == "Computer"), devs[0])
    return None


def _sp_artists(it: dict) -> str:
    return ", ".join(a.get("name", "") for a in (it.get("artists") or [])[:2] if a.get("name"))


_SP_KIND = _re.compile(r"^(?:die\s+|das\s+|den\s+|meine?n?\s+)?(playlist|wiedergabeliste|album|künstler|kuenstler|interpret|band|podcast)\s+", _re.I)
_SP_LIKED = _re.compile(r"^(?:meine\s+)?(lieblings(?:songs|lieder|musik)|gespeicherten?\s+(?:songs|lieder)|likes|geliketen?\s+songs)$", _re.I)
_SP_BY = _re.compile(r"^(?:musik|lieder|songs|etwas|was)\s+(?:von|vom)\s+(.+)$", _re.I)


async def sp_play(query: str, dev: str = "", device: str = "") -> dict:
    """Suche -> abspielen. Ohne Suche: weiterspielen."""
    q = (query or "").strip().strip(".!?")
    d = await _sp_pick_device(dev, device)
    if not d:
        return {"fehler": "Ich finde kein Spotify-Gerät. Öffne Spotify am PC oder Handy, dann klappt es."}
    params = {"device_id": d["id"]}
    if not q:
        await _sp("PUT", "/me/player/play", params=params)
        _sp_last["t"] = time.time()
        return {"ok": True, "titel": "", "geraet": d.get("name", "")}
    body, title = None, q
    if _SP_LIKED.match(q):
        items = ((await _sp("GET", "/me/tracks", params={"limit": 50})) or {}).get("items", [])
        uris = [x["track"]["uri"] for x in items if (x.get("track") or {}).get("uri")]
        if not uris:
            return {"fehler": "In deinen Lieblingssongs ist noch nichts."}
        await _sp("PUT", "/me/player/shuffle", params={**params, "state": "true"})
        body, title = {"uris": uris}, "deine Lieblingssongs"
    else:
        kind, m = "", _SP_KIND.match(q)
        if m:
            kind = {"wiedergabeliste": "playlist", "kuenstler": "artist", "künstler": "artist", "interpret": "artist", "band": "artist",
                    "podcast": "show"}.get(m.group(1).lower(), m.group(1).lower())
            q = q[m.end():].strip()
        mb = _SP_BY.match(q)
        if mb and not kind:
            kind, q = "artist", mb.group(1).strip()
        if kind == "playlist":  # erst die eigenen Playlists
            own = ((await _sp("GET", "/me/playlists", params={"limit": 50})) or {}).get("items", [])
            hit = _pc_best(q, [(p.get("name", ""), p) for p in own if p])
            if hit:
                body, title = {"context_uri": hit["uri"]}, f"deine Playlist {hit.get('name')}"
        if not body:
            types = kind or "track,playlist,artist"
            res = await _sp("GET", "/search", params={"q": q, "type": types, "limit": 5, "market": "from_token"})
            tr = [t for t in ((res.get("tracks") or {}).get("items") or []) if t]
            pl = [p for p in ((res.get("playlists") or {}).get("items") or []) if p]
            ar = [a for a in ((res.get("artists") or {}).get("items") or []) if a]
            al = [a for a in ((res.get("albums") or {}).get("items") or []) if a]
            sh = [a for a in ((res.get("shows") or {}).get("items") or []) if a]
            best_ar = _pc_best(q, [(a.get("name", ""), a) for a in ar]) if ar else None
            if kind == "artist" or (not kind and best_ar and _pc_norm(best_ar.get("name", "")) == _pc_norm(q)):
                a = best_ar or (ar[0] if ar else None)
                if a:
                    body, title = {"context_uri": a["uri"]}, f"Musik von {a.get('name')}"
            elif kind == "album" and al:
                body, title = {"context_uri": al[0]["uri"]}, f"das Album {al[0].get('name')} von {_sp_artists(al[0])}"
            elif kind == "show" and sh:
                body, title = {"context_uri": sh[0]["uri"]}, f"den Podcast {sh[0].get('name')}"
            elif kind == "playlist" and pl:
                body, title = {"context_uri": pl[0]["uri"]}, f"die Playlist {pl[0].get('name')}"
            elif tr:
                t = tr[0]
                alb = (t.get("album") or {}).get("uri")
                body = {"context_uri": alb, "offset": {"uri": t["uri"]}} if alb else {"uris": [t["uri"]]}
                title = f"{t.get('name')} von {_sp_artists(t)}"
            elif pl:
                body, title = {"context_uri": pl[0]["uri"]}, f"die Playlist {pl[0].get('name')}"
        if not body:
            return {"fehler": f"Auf Spotify habe ich nichts zu „{query}“ gefunden."}
    await _sp("PUT", "/me/player/play", params=params, body=body)
    _sp_last["t"] = time.time()
    event(f"Spotify: {title} auf {d.get('name')}")
    return {"ok": True, "titel": title, "geraet": d.get("name", "")}


async def sp_now() -> dict:
    st = await _sp("GET", "/me/player", params={"additional_types": "episode"})
    if not st:
        return {"laeuft": False}
    it = st.get("item") or {}
    return {"laeuft": bool(st.get("is_playing")), "titel": it.get("name", ""), "kuenstler": _sp_artists(it) or (it.get("show") or {}).get("name", ""),
            "geraet": (st.get("device") or {}).get("name", ""), "lautstaerke": (st.get("device") or {}).get("volume_percent"),
            "zufall": st.get("shuffle_state"), "wiederholen": st.get("repeat_state")}


async def sp_control(action: str, value: float | None = None) -> dict:
    a = _pc_norm(action).replace(" ", "")
    if a in ("pause", "stop", "stopp", "anhalten"):
        await _sp("PUT", "/me/player/pause")
    elif a in ("play", "weiter", "fortsetzen", "resume"):
        await _sp("PUT", "/me/player/play")
        _sp_last["t"] = time.time()
    elif a in ("next", "naechstes", "nachstes", "skip", "ueberspringen"):
        await _sp("POST", "/me/player/next")
    elif a in ("prev", "vorheriges", "zurueck", "previous"):
        await _sp("POST", "/me/player/previous")
    elif a in ("lauter", "leiser", "lautstaerke", "volume"):
        if value is None or a in ("lauter", "leiser"):
            cur = (await sp_now()).get("lautstaerke")
            cur = 50 if cur is None else cur
            step = value if value is not None else 15
            value = cur + step if a == "lauter" else cur - step if a == "leiser" else cur
        await _sp("PUT", "/me/player/volume", params={"volume_percent": max(0, min(100, int(value)))})
        return {"ok": True, "lautstaerke": max(0, min(100, int(value)))}
    elif a in ("zufall", "shuffle", "zufallan"):
        await _sp("PUT", "/me/player/shuffle", params={"state": "false" if value == 0 else "true"})
    elif a in ("zufallaus",):
        await _sp("PUT", "/me/player/shuffle", params={"state": "false"})
    elif a in ("wiederholen", "repeat"):
        await _sp("PUT", "/me/player/repeat", params={"state": "off" if value == 0 else "context"})
    else:
        return {"fehler": f"Unbekannte Spotify-Aktion „{action}“ (pause, weiter, next, prev, lauter, leiser, lautstaerke, zufall, wiederholen)"}
    return {"ok": True}


async def _sp_call(coro_fn, *a, **kw) -> dict:
    try:
        return await coro_fn(*a, **kw)
    except SpotifyError as exc:
        return {"fehler": str(exc)}
    except (RuntimeError, httpx.HTTPError) as exc:
        return {"fehler": str(exc)[:300]}


@app.get("/j/spotify")
async def spotify_status():
    s = _secrets_load()
    out = {"configured": bool(s.get("spotify_client_id")), "connected": bool(s.get("spotify_refresh_token")), "redirect": SPOTIFY_REDIRECT}
    if out["connected"]:
        try:
            me = await _sp("GET", "/me")
            out.update(user=me.get("display_name") or me.get("id"), premium=me.get("product") == "premium")
            out["devices"] = [{"name": d.get("name"), "type": d.get("type"), "active": d.get("is_active")} for d in await sp_devices()]
            out["now"] = await sp_now()
        except Exception as exc:  # noqa: BLE001
            out["error"] = str(exc)[:300]
    return JSONResponse(out, headers={"Cache-Control": "no-store"})


# ---------------- Spotify: Werkzeuge ----------------
@_tool("spotify_abspielen", "Auf Spotify abspielen (Lied, Künstler, Album, Playlist, 'meine Lieblingssongs'). suche leer = weiterspielen. "
       "geraet: Name des Spotify-Geräts (leer = aktives/Standard)", {"suche": ("text", False, ""), "geraet": ("text", False, "")}, "normal", group="Spotify")
async def _t_sp_play(a, ctx):
    return await _sp_call(sp_play, str(a.get("suche") or ""), ctx.get("dev", "?"), str(a.get("geraet") or ""))


@_tool("spotify_steuern", "Spotify steuern: pause, weiter, next, prev, lauter, leiser, lautstaerke (wert 0-100), zufall, wiederholen (wert 0 = aus)",
       {"aktion": ("text", True, ""), "wert": ("zahl", False, "")}, "normal", group="Spotify")
async def _t_sp_ctl(a, ctx):
    v = a.get("wert")
    return await _sp_call(sp_control, str(a.get("aktion", "")), float(v) if v not in (None, "") else None)


@_tool("spotify_laeuft", "Was läuft gerade auf Spotify (Titel, Künstler, Gerät, Lautstärke)", {}, "lesen", group="Spotify")
async def _t_sp_now(a, ctx):
    return await _sp_call(sp_now)


@_tool("spotify_geraete", "Spotify-Geräte auflisten (PC, Handy, Lautsprecher)", {}, "lesen", group="Spotify")
async def _t_sp_devs(a, ctx):
    async def _f():
        return {"geraete": [f"{d.get('name')} ({d.get('type')}{', aktiv' if d.get('is_active') else ''})" for d in await sp_devices()]}
    return await _sp_call(_f)


_sp_prev_pc_tool_music = TOOLS["pc_musik"]["fn"]


async def _sp_pc_music(a, ctx):  # "pc_musik" mit Spotify: über die Spotify-Verbindung statt nur die Suche öffnen
    args = _music_args(a)
    if args["dienst"] == "spotify" and _sp_ready():
        return await _sp_call(sp_play, str(args.get("suche") or ""), ctx.get("dev", "?"))
    return await _sp_prev_pc_tool_music(a, ctx)


TOOLS["pc_musik"]["fn"] = _sp_pc_music
TOOLS["pc_musik"]["where"] = "server"


# ---------------- Spotify: Sprachbefehle ----------------
_SP_NOW = _re.compile(r"\b(was (?:läuft|laeuft|spielt) (?:da|gerade|grad|jetzt)?|welche[sr]? (?:lied|song|titel) (?:ist|läuft|laeuft) (?:das|gerade)?|wie hei(?:ß|ss)t (?:das|dieses) (?:lied|song))\b", _re.I)
_SP_DEV_TAIL = _re.compile(r"^(.*\S)\s+(?:auf|im|in)\s+(?:dem\s+|der\s+|die\s+|meinem\s+|meiner\s+)?([\wäöüß][\wäöüß .'-]{1,40})$", _re.I)
_SP_TYPES = {"handy": "Smartphone", "telefon": "Smartphone", "smartphone": "Smartphone", "pc": "Computer", "computer": "Computer",
             "laptop": "Computer", "rechner": "Computer", "lautsprecher": "Speaker", "box": "Speaker", "fernseher": "TV", "tv": "TV",
             "tablet": "Tablet", "auto": "Automobile", "uhr": "Smartwatch", "konsole": "GameConsole"}


def _sp_match_dev(want: str, devs: list[dict]) -> dict | None:
    typ = _SP_TYPES.get(_pc_norm(want))
    if typ:
        return next((d for d in devs if d.get("type") == typ and d.get("is_active")), None) or next((d for d in devs if d.get("type") == typ), None)
    return _pc_best(want, [(d.get("name", ""), d) for d in devs])
_sp_prev_phase2 = phase2_intent


async def _sp_recent() -> bool:
    if time.time() - _sp_last["t"] < 6 * 3600:
        return True
    try:
        return bool((await sp_now()).get("laeuft"))
    except Exception:  # noqa: BLE001
        return False


async def phase2_intent(text: str, dev: str):  # noqa: F811 - Spotify-Verbindung: abspielen/steuern ohne PC
    if PREFS_UPSTREAM or _listen_active(dev) or not _sp_ready():
        return await _sp_prev_phase2(text, dev)
    low = (text or "").lower()
    m = _R_PLAY.match(text or "")
    if m and not _re.search(r"\b(ein spiel|spielplan|spielstand)\b", low):
        svc = _music_args({"dienst": m.group(2) or ""})["dienst"]
        if svc == "spotify":
            q = m.group(1).strip()
            if _pc_norm(q) in ("musik", "was", "etwas", "ein lied", "irgendwas"):
                q = ""
            want = ""
            t = _SP_DEV_TAIL.search(q)
            if t:
                try:
                    devs = await sp_devices()
                except Exception:  # noqa: BLE001
                    devs = []
                if _sp_match_dev(t.group(2), devs):
                    want, q = t.group(2), _re.sub(r"\s+(?:auf|über|bei|mit)\s+spotify$", "", t.group(1), flags=_re.I).strip()
            res = await _sp_call(sp_play, q, dev, want)
            if res.get("fehler"):
                return {"handled": True, "say": res["fehler"]}
            say = f"Läuft: {res['titel']}" if res.get("titel") else "Läuft weiter"
            return {"handled": True, "say": say + (f" auf {res['geraet']}." if res.get("geraet") else ".")}
    if _SP_NOW.search(low):
        r = await _sp_call(sp_now)
        if r.get("titel"):
            return {"handled": True, "say": f"{'Gerade läuft' if r.get('laeuft') else 'Pausiert ist'} {r['titel']}"
                                            + (f" von {r['kuenstler']}" if r.get("kuenstler") else "") + (f" auf {r['geraet']}." if r.get("geraet") else ".")}
    mm = _R_MEDIA.match(text or "")
    if mm and await _sp_recent():
        w = _pc_norm(mm.group(1))
        act = ("pause" if w.startswith(("pause", "pausier", "stopp", "musik pausier", "musik stop", "musik aus")) else "next" if w.startswith(("nachste", "uberspring"))
               else "prev" if w.startswith("vorherige") else w if w in ("lauter", "leiser") else "mute" if w in ("stumm", "ton aus", "ton an") else "play")
        if act == "play" and not _re.search(r"weiter|fortsetzen", w):
            act = "pause"
        if act != "mute":
            r = await _sp_call(sp_control, act)
            if not r.get("fehler"):
                return {"handled": True, "say": "Erledigt."}
    return await _sp_prev_phase2(text, dev)


if __name__ == "__main__":
    time.sleep(float(os.environ.pop("JARVIS_HUD_START_DELAY", "0") or 0))  # nach Selbst-Update: alten Prozess erst enden lassen
    tls_kw = {}
    if os.environ.get("JARVIS_HUD_CERT"):
        tls_kw = {"ssl_certfile": os.environ["JARVIS_HUD_CERT"], "ssl_keyfile": os.environ["JARVIS_HUD_KEY"]}
    import inspect as _inspect
    if "timeout_graceful_shutdown" in _inspect.signature(uvicorn.Config).parameters:
        tls_kw["timeout_graceful_shutdown"] = 3  # offene Handy-/Live-Verbindungen nicht ewig abwarten
    config = uvicorn.Config(app, host=HOST, port=PORT, log_level=os.environ.get("JARVIS_LOG_LEVEL", "warning"),
                            forwarded_allow_ips="127.0.0.1", **tls_kw)
    config.load()
    # Zwei Zertifikate auf einem Port: Wer den Namen des echten Zertifikats aufruft (Handy-App), bekommt es.
    # Alles andere (z. B. alte PC-Verbindung per IP mit gepinntem Fingerabdruck) bekommt das eigene Zertifikat.
    fb_cert, fb_key = os.environ.get("JARVIS_HUD_FALLBACK_CERT", ""), os.environ.get("JARVIS_HUD_FALLBACK_KEY", "")
    names = {n.strip().lower() for n in os.environ.get("JARVIS_HUD_CERT_NAMES", "").split(",") if n.strip()}
    if config.ssl is not None and fb_cert and fb_key and names and Path(fb_cert).is_file() and Path(fb_key).is_file():
        import ssl as _ssl
        fb_ctx = _ssl.SSLContext(_ssl.PROTOCOL_TLS_SERVER)
        fb_ctx.load_cert_chain(fb_cert, fb_key)

        def _pick_cert(sock, server_name, _ctx):
            if not server_name or server_name.lower() not in names:
                sock.context = fb_ctx
        config.ssl.sni_callback = _pick_cert
        print(f"[tls] echtes Zertifikat fuer {', '.join(sorted(names))}, sonst eigenes (alte Verbindungen)", flush=True)
    uvicorn.Server(config).run()
