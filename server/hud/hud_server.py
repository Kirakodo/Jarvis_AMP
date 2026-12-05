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
import time
from pathlib import Path

import httpx
import psutil
import uvicorn
from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse, Response, StreamingResponse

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


async def _presence_loop() -> None:
    last_status = 0.0
    while True:
        await asyncio.sleep(15)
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


@app.middleware("http")
async def require_password(request: Request, call_next):
    """Passwortschutz mit Sperre gegen Raten, nur aktiv wenn JARVIS_HUD_PASSWORD gesetzt ist."""
    if not PASSWORD:
        return await call_next(request)
    ip, now = _client_ip(request), time.time()
    recent = [t for t in _fails.get(ip, []) if now - t < FAIL_WINDOW]
    if len(recent) >= MAX_FAILS:
        return Response("Zu viele Fehlversuche, bitte spaeter erneut", status_code=429)
    if not _password_ok(request.headers.get("authorization", "")):
        if request.headers.get("authorization"):
            recent.append(now)
            _stats["logins_failed"] += 1
            if len(recent) >= MAX_FAILS:
                event(f"Adresse gesperrt für {FAIL_WINDOW // 60} Min: {ip} ({len(recent)} Fehlversuche)")
            else:
                event(f"Login fehlgeschlagen von {ip} ({len(recent)}/{MAX_FAILS})")
        _fails[ip] = recent
        return Response("Login noetig", status_code=401, headers={"WWW-Authenticate": 'Basic realm="Jarvis"'})
    _fails.pop(ip, None)
    dev = request.headers.get("x-jarvis-device", "")
    m = request.url.path.startswith("/prefs/") and request.url.path[7:]
    dev = dev or (m if m else "")
    if dev and _DEVICE_OK(dev):
        _seen(dev, ip)
    return await call_next(request)


@app.get("/")
async def index() -> FileResponse:
    return FileResponse(HERE / "index.html", headers={"Cache-Control": "no-store"})


ASSETS = (HERE / "assets").resolve()
ASSET_TYPES = {".svg": "image/svg+xml", ".png": "image/png", ".woff2": "font/woff2", ".txt": "text/plain; charset=utf-8"}


@app.get("/assets/{name:path}")
async def assets(name: str) -> Response:
    """Logo, Favicon und Schriften des HUD (nur Dateien aus server/hud/assets)."""
    path = (ASSETS / name).resolve()
    if not path.is_relative_to(ASSETS) or not path.is_file() or path.suffix not in ASSET_TYPES:
        return Response("Nicht gefunden", status_code=404)
    return FileResponse(path, media_type=ASSET_TYPES[path.suffix], headers={"Cache-Control": "max-age=86400"})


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
            names = [m["name"] for m in r.json().get("models", [])]
    except Exception:
        names = []
    return JSONResponse({"models": names})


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


HOP_HEADERS = {"host", "content-length", "connection", "accept-encoding", "origin", "referer", "authorization"}


@app.api_route("/api/{path:path}", methods=["GET", "POST", "PUT", "DELETE", "PATCH"])
async def proxy(path: str, request: Request):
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


def _stt_run(raw: bytes) -> dict:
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
            initial_prompt=STT_PROMPT, hotwords="Jarvis", condition_on_previous_text=False,
        )
        text = " ".join(s.text.strip() for s in segs).strip()
    return {"text": text, "peak": round(peak, 3)}


@app.post("/stt")
async def stt(file: UploadFile, language: str = Form("de")):
    raw = await file.read()
    try:
        result = await asyncio.to_thread(_stt_run, raw)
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


async def _latest_version() -> str:
    if time.time() - _latest["t"] > 1800 or not _latest["sha"]:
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
async def update_status():
    cur, latest = _current_version(), await _latest_version()
    out = {"mode": "pc" if IS_PC else "server", "current": cur[:7], "latest": latest[:7],
           "available": bool(latest) and cur != latest}
    if IS_PC:  # Stand des Servers mit abfragen
        headers = {}
        if BACKEND_PASSWORD:
            headers["Authorization"] = "Basic " + base64.b64encode(f"jarvis:{BACKEND_PASSWORD}".encode()).decode()
        try:
            async with httpx.AsyncClient(timeout=10.0, verify=_backend_verify()) as c:
                r = await c.get(f"{PREFS_UPSTREAM}/update/status", headers=headers)
            if r.status_code == 200:
                out["server"] = r.json()
        except (httpx.HTTPError, ValueError):
            pass
    return JSONResponse(out, headers={"Cache-Control": "no-store"})


# Welche Repo-Dateien am PC wohin gehoeren (relativ zu ~/.openjarvis/hud)
_PC_FILES = {"server/hud/index.html": "index.html", "server/hud/hud_server.py": "hud_server.py",
             "client/start-jarvis-remote.ps1": "../launcher/start-jarvis-remote.ps1", "client/jarvis.ico": "../launcher/jarvis.ico"}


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
                if not (str(dest).startswith(str(HERE.resolve())) or str(dest).startswith(str((HERE.parent / "launcher").resolve()))):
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


if __name__ == "__main__":
    time.sleep(float(os.environ.pop("JARVIS_HUD_START_DELAY", "0") or 0))  # nach Selbst-Update: alten Prozess erst enden lassen
    ssl = {}
    if os.environ.get("JARVIS_HUD_CERT"):
        ssl = {"ssl_certfile": os.environ["JARVIS_HUD_CERT"], "ssl_keyfile": os.environ["JARVIS_HUD_KEY"]}
    uvicorn.run(app, host=HOST, port=PORT, log_level=os.environ.get("JARVIS_LOG_LEVEL", "warning"), forwarded_allow_ips="127.0.0.1", **ssl)
