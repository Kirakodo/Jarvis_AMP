"""Jarvis HUD - kleiner lokaler Server fuer die eigene Jarvis-Ansicht.

* liefert index.html aus
* /stats      -> CPU, RAM, Festplatte, Laufzeit, Akku (psutil)
* /api/...    -> leitet an den OpenJarvis-Server (127.0.0.1:8000) weiter,
                 inkl. Streaming; dadurch braucht die Seite kein CORS.

Lauscht nur auf 127.0.0.1.
"""

from __future__ import annotations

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

app = FastAPI(title="Jarvis HUD", docs_url=None, redoc_url=None)
client = httpx.AsyncClient(base_url=BACKEND, timeout=httpx.Timeout(300.0, connect=5.0))
psutil.cpu_percent(None)  # erster Aufruf liefert sonst 0


@app.get("/")
async def index() -> FileResponse:
    return FileResponse(HERE / "index.html", headers={"Cache-Control": "no-store"})


@app.get("/stats")
async def stats() -> JSONResponse:
    vm = psutil.virtual_memory()
    disk = psutil.disk_usage(os.environ.get("SystemDrive", "C:") + "\\")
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
async def models() -> JSONResponse:
    """Lokal installierte Ollama-Modelle."""
    try:
        async with httpx.AsyncClient(timeout=5.0) as c:
            r = await c.get("http://127.0.0.1:11434/api/tags")
            names = [m["name"] for m in r.json().get("models", [])]
    except Exception:
        names = []
    return JSONResponse({"models": names})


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


HOP_HEADERS = {"host", "content-length", "connection", "accept-encoding", "origin", "referer"}


@app.api_route("/api/{path:path}", methods=["GET", "POST", "PUT", "DELETE", "PATCH"])
async def proxy(path: str, request: Request):
    headers = {k: v for k, v in request.headers.items() if k.lower() not in HOP_HEADERS}
    body = await request.body()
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




if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=PORT, log_level="warning")
