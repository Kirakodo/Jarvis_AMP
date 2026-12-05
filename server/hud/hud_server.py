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


async def _ai_call(conf: dict, messages: list, max_tokens: int, temperature: float, timeout: float) -> str | None:
    body = {"model": conf["model"], "messages": messages, "max_tokens": max_tokens, "temperature": temperature}
    try:
        async with httpx.AsyncClient(timeout=timeout) as c:
            r = await c.post(conf["url"] + "/chat/completions", json=body, headers=_ai_headers(conf))
        if r.status_code == 200:
            txt = r.json()["choices"][0]["message"]["content"] or ""
            if isinstance(txt, list):
                txt = "".join(p.get("text", "") for p in txt if isinstance(p, dict))
            return _strip_think(txt)
        print(f"Externe KI {conf['provider']}: HTTP {r.status_code} {r.text[:200]}", flush=True)
    except (httpx.HTTPError, KeyError, IndexError, ValueError, TypeError) as exc:
        print(f"Externe KI {conf['provider']} nicht erreichbar: {exc}", flush=True)
    return None


async def _ai_models(conf: dict) -> list[str]:
    async with httpx.AsyncClient(timeout=20.0) as c:
        r = await c.get(conf["url"] + "/models", headers=_ai_headers(conf))
    r.raise_for_status()
    data = r.json().get("data") or r.json().get("models") or []
    ids = [m.get("id") or m.get("name", "") for m in data if isinstance(m, dict)]
    return sorted({i.removeprefix("models/") for i in ids if i})


_MODEL_PREF = [r"claude-sonnet", r"anthropic/claude-sonnet", r"gpt-5(?!.*(nano|audio|realtime))", r"gpt-4\.1",
               r"gemini-.*flash(?!.*(lite|image|tts|audio))", r"openrouter/auto"]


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
        if not conf["model"] and models:
            pick = next((m for p in _MODEL_PREF for m in sorted(models, reverse=True) if _re.search(p, m)), models[0])
            s[f"ai_{prov}_model"] = pick
            _secrets_save(s)
            conf["model"] = pick
        txt = await _ai_call(conf, [{"role": "user", "content": "Antworte nur mit: Verbindung steht."}], 30, 0, 30)
        ok = txt is not None
        return JSONResponse({"ok": ok, "model": conf["model"], "models": models[:400],
                             "msg": f"Verbunden mit {conf['model']}: {txt[:60]}" if ok else
                             "Schlüssel gespeichert, aber keine Antwort. Modellname prüfen (Details im HUD-Log)."})
    if what == "whatsapp":
        ok, msg = await push_whatsapp("Jarvis: Test erfolgreich. WhatsApp-Benachrichtigungen sind eingerichtet.", force=True)
        return JSONResponse({"ok": ok, "msg": msg})
    if what == "ical":
        _ical_cache["t"] = 0.0
        evs, errs = await calendar_events(14)
        n = len([u for u in (s.get("ical_urls") or "").split() if u.startswith("http")])
        return JSONResponse({"ok": not errs and n > 0, "msg": f"{n} Kalender, {len(evs)} Termine in 14 Tagen" + (f". Fehler: {'; '.join(errs)}" if errs else "")})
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
    return [{"id": k, "name": v.get("name") or k, "wake": v.get("wake", False), "mode": v.get("mode", ""),
             "ago": int(now - v["seen"])} for k, v in sorted(_devices.items()) if now - v["seen"] < 30]


@app.get("/j/poll")
async def poll(request: Request, since: int = 0, wake: int = 0, name: str = "", mode: str = ""):
    dev = _device_id(request)
    _devices[dev] = {"seen": time.time(), "wake": bool(wake), "name": name[:40], "mode": mode[:10]}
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
    }, headers={"Cache-Control": "no-store"})


@app.get("/j/status")
async def status():
    s = _secrets_load()
    confs = [c for c in _ai_confs() if c["model"]]
    return JSONResponse({
        "ai": {"configured": bool(confs), "providers": [c["provider"] for c in confs],
               "provider": confs[0]["provider"] if confs else "", "model": confs[0]["model"] if confs else ""},
        "whatsapp": bool(s.get("whatsapp_phone") and s.get("whatsapp_key")),
        "calendars": len([u for u in (s.get("ical_urls") or "").split() if u.startswith("http")]),
        "location": bool(_kv_get("location")),
        "version": _current_version()[:7],
        "title": USER_TITLE,
    })


@app.get("/j/server-stats")
async def server_stats():
    return await stats()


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
        name = str((await request.json()).get("name", ""))[:40].strip()
    except Exception:
        return JSONResponse({"detail": "Kein gueltiges JSON"}, status_code=400)
    names = _kv_get("device_names", {}) or {}
    dev = _device_id(request)
    if name:
        names[dev] = name
    else:
        names.pop(dev, None)
    _kv_set("device_names", names)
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
    now = _dt.datetime.now(_tz(str(d.get("tz", ""))))
    is_timer = _re.search(r"\btimer\b|\bstoppuhr\b|\bcountdown\b", low)
    is_alarm = _re.search(r"\bweck\w*\b", low)
    is_rem = _re.search(r"\berinner\w*\s+mich\b|\berinnerung\b", low)
    if not (is_timer or is_alarm or is_rem):
        return JSONResponse({"handled": False})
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
                    asyncio.create_task(push_whatsapp(f"Jarvis {label}: {it['text'] or label + ' abgelaufen'}"))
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
    if level == "rot":
        asyncio.create_task(push_whatsapp(f"Jarvis ALARM: {text}"))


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
            if cpu > 90:
                _mon["cpu_high"] = _mon["cpu_high"] or now
                if now - _mon["cpu_high"] >= 300:
                    alarm_raise("cpu", "orange", "Server", f"Prozessor seit {int((now - _mon['cpu_high']) / 60)} Minuten über 90 Prozent")
            else:
                _mon["cpu_high"] = 0.0
                if cpu < 70:
                    alarm_clear("cpu")
            for key, val, name in (("ram", ram, "Arbeitsspeicher"), ("disk", disk, "Festplatte")):
                if val >= 97:
                    alarm_raise(key, "rot", "Server", f"{name} fast voll: {val:.0f} Prozent")
                elif val >= 90:
                    alarm_raise(key, "orange", "Server", f"{name} zu {val:.0f} Prozent belegt")
                elif val < 85:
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
    now = _dt.datetime.now(tz)
    w_start, w_end = now.replace(hour=0, minute=0, second=0, microsecond=0), now + _dt.timedelta(days=days)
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
    out.sort(key=lambda e: e["start"])
    return out[:200], list(_ical_cache["errs"])


@app.get("/j/calendar")
async def calendar(days: int = 7):
    evs, errs = await calendar_events(max(1, min(days, 60)))
    s = _secrets_load()
    return JSONResponse({"events": evs, "errors": errs, "configured": bool(s.get("ical_urls"))}, headers={"Cache-Control": "no-store"})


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



if __name__ == "__main__":
    time.sleep(float(os.environ.pop("JARVIS_HUD_START_DELAY", "0") or 0))  # nach Selbst-Update: alten Prozess erst enden lassen
    ssl = {}
    if os.environ.get("JARVIS_HUD_CERT"):
        ssl = {"ssl_certfile": os.environ["JARVIS_HUD_CERT"], "ssl_keyfile": os.environ["JARVIS_HUD_KEY"]}
    uvicorn.run(app, host=HOST, port=PORT, log_level=os.environ.get("JARVIS_LOG_LEVEL", "warning"), forwarded_allow_ips="127.0.0.1", **ssl)
