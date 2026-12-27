"""Alter Server nach dem Umzug (data/helfer.json, siehe hud/assets/jarvis_umzug.py): läuft statt des HUD auf demselben Port.

1. Weiterleitung: Wer noch die alte Adresse benutzt (App, PC, Uhr, Home Assistant), landet beim neuen Jarvis. Die Verschlüsselung geht dabei
   durch, dieser Server liest nichts mit. Zertifikat und Fingerabdruck sind dieselben, darum muss niemand etwas umstellen.
2. Tunnel: Der neue Jarvis erreicht darüber Dienste, die nur hier lokal lauschen (AMP-Panel). Nur die Ziele aus helfer.json, nur mit Schlüssel.
3. Rechenhelfer: rechnet im Cluster mit wie ein PC, mit dem Ollama und den Modellen, die hier schon liegen.
Zurück zum normalen Jarvis auf diesem Server: in der Konsole "jarvis normal" eingeben.
Aufruf durch start.sh: python -I helfer.py <port> <jarvis-ordner>
"""
from __future__ import annotations

import asyncio
import contextlib
import hashlib
import hmac
import http.client
import importlib.util
import json
import os
import signal
import ssl
import sys
import threading
import time
import urllib.request
from pathlib import Path

PORT, R = int(sys.argv[1]), Path(sys.argv[2])
DATA = R / "data"
CONF = json.loads((DATA / "helfer.json").read_text(encoding="utf-8"))
NEU = (str(CONF["host"]), int(CONF["port"]))
KEY = str(CONF["schluessel"])
ZIELE = [str(z) for z in CONF.get("ziele") or []]
TUNNEL = b"tunnel.jarvis.internal"
CERT, CKEY = DATA / "tls" / "cert.pem", DATA / "tls" / "key.pem"
_stand = {"weiter": 0, "fehler": 0.0}


def log(t: str) -> None:
    print(f"[Alter Server] {t}", flush=True)


def sni(b: bytes) -> bytes | None:
    """Servername aus dem ersten TLS-Paket (ClientHello), b"" = keiner, None = noch nicht vollständig."""
    if len(b) < 5:
        return None
    if b[0] != 22:
        return b""
    n = int.from_bytes(b[3:5], "big")
    if len(b) < 5 + n:
        return None
    try:
        p = 5 + 4 + 2 + 32
        p += 1 + b[p]
        p += 2 + int.from_bytes(b[p:p + 2], "big")
        p += 1 + b[p]
        ende = p + 2 + int.from_bytes(b[p:p + 2], "big")
        p += 2
        while p + 4 <= ende:
            t, ln = int.from_bytes(b[p:p + 2], "big"), int.from_bytes(b[p + 2:p + 4], "big")
            if t == 0:
                return b[p + 9:p + 9 + int.from_bytes(b[p + 7:p + 9], "big")].lower()
            p += 4 + ln
    except IndexError:
        pass
    return b""


async def rohr(r: asyncio.StreamReader, w: asyncio.StreamWriter) -> None:
    try:
        while b := await r.read(65536):
            w.write(b)
            await w.drain()
        if w.can_write_eof():
            w.write_eof()
    except (OSError, ssl.SSLError):
        w.close()


async def verbinden(r, w, r2, w2) -> None:
    try:
        await asyncio.gather(rohr(r, w2), rohr(r2, w))
    finally:
        for x in (w, w2):
            with contextlib.suppress(Exception):
                x.close()


_wer: dict = {"c": None, "lk": threading.Lock()}


def _sag_wer(ip: str, port: int) -> None:
    """Dem neuen Server sagen, wer hinter der Verbindung mit diesem Port steckt (für seine Sperre nach falschen Passwörtern)."""
    with _wer["lk"]:
        for versuch in (0, 1):   # eine offen gehaltene Verbindung kann inzwischen zu sein
            if _wer["c"] is None:
                _wer["c"] = http.client.HTTPSConnection(*NEU, timeout=5, context=pruefung())
            try:
                _wer["c"].request("POST", "/j/umzug/wer", json.dumps({"port": port, "ip": ip}),
                                  {"content-type": "application/json", "x-jarvis-helfer": f"pc-0000000000.{KEY}"})
                _wer["c"].getresponse().read()
                return
            except (OSError, http.client.HTTPException):
                _wer["c"].close()
                _wer["c"] = None


async def kunde(r: asyncio.StreamReader, w: asyncio.StreamWriter) -> None:
    w2 = None
    try:
        b = b""
        while (name := sni(b)) is None and len(b) < 20000:
            neu = await asyncio.wait_for(r.read(16384), 20)
            if not neu:
                return
            b += neu
        ziel = ("127.0.0.1", _tport) if name == TUNNEL else NEU
        try:
            r2, w2 = await asyncio.wait_for(asyncio.open_connection(*ziel), 15)
        except (OSError, asyncio.TimeoutError) as exc:
            if time.time() - _stand["fehler"] > 300:
                _stand["fehler"] = time.time()
                log(f"Der neue Server ({NEU[0]}:{NEU[1]}) ist gerade nicht erreichbar: {type(exc).__name__}")
            return
        _stand["weiter"] += 1
        if ziel is NEU:
            await asyncio.to_thread(_sag_wer, w.get_extra_info("peername")[0], w2.get_extra_info("sockname")[1])
        w2.write(b)
        await verbinden(r, w, r2, w2)
    except (OSError, asyncio.TimeoutError):
        pass
    finally:
        for x in (w, w2):
            if x:
                with contextlib.suppress(Exception):
                    x.close()


async def tunnel(r: asyncio.StreamReader, w: asyncio.StreamWriter) -> None:
    """Erste Zeile: "<schlüssel> <ziel>". Danach geht alles unverändert durch."""
    try:
        z = (await asyncio.wait_for(r.readline(), 10)).decode("ascii", "replace").split()
        if len(z) != 2 or not hmac.compare_digest(hashlib.sha256(z[0].encode()).digest(), hashlib.sha256(KEY.encode()).digest()) or z[1] not in ZIELE:
            await asyncio.sleep(2)
            return
        host, _, port = z[1].rpartition(":")
        r2, w2 = await asyncio.wait_for(asyncio.open_connection(host.strip("[]"), int(port)), 10)
        w.write(b"ok\n")
        await verbinden(r, w, r2, w2)
    except (OSError, ssl.SSLError, asyncio.TimeoutError, ValueError):
        pass
    finally:
        with contextlib.suppress(Exception):
            w.close()


def pruefung() -> ssl.SSLContext:
    ctx = ssl.create_default_context(cafile=str(CERT))
    ctx.check_hostname = False   # gepinnt auf das gemeinsame eigene Zertifikat, Name egal
    return ctx


def rechenhelfer():
    spec = importlib.util.spec_from_file_location("jarvis_cluster", R / "app" / "server" / "hud" / "assets" / "jarvis_cluster.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    h = m.Helfer(f"https://{NEU[0]}:{NEU[1]}", lambda: {"x-jarvis-helfer": f"{h.id}.{KEY}"}, pruefung, DATA / "helfer", lambda t: log(t), art="pc", start_warten=5)
    h.host = "Alter Server"
    h.start()
    return h


async def konsole() -> None:
    """Befehle aus der AMP-Konsole (start.sh schreibt sie nach data/console.cmds)."""
    p = DATA / "console.cmds"
    p.unlink(missing_ok=True)
    while True:
        await asyncio.sleep(2)
        try:
            t = p.read_text(encoding="utf-8", errors="replace")
            p.unlink()
        except OSError:
            continue
        for z in t.splitlines():
            if z.strip().lower() == "jarvis normal":
                log("Dieser Server wird wieder ein eigenes, normales Jarvis (Stand vom Umzug). Achtung: Den neuen Jarvis vorher anhalten, sonst antworten beide.")
                os.replace(DATA / "helfer.json", DATA / "helfer.aus")
                (DATA / "neustart.req").touch()
                return
            log(f"Jarvis läuft jetzt auf https://{NEU[0]}:{NEU[1]}, Befehle bitte dort. Dieser Server leitet weiter ({_stand['weiter']} Verbindungen) "
                "und rechnet mit. Zurück: \"jarvis normal\".")


def _neuer_stand() -> str:
    zweig = "main"
    with contextlib.suppress(OSError):
        for z in (DATA / "settings.env").read_text(encoding="utf-8").splitlines():
            if z.startswith("JARVIS_REPO_BRANCH=") and z.split("=", 1)[1].strip():
                zweig = z.split("=", 1)[1].strip()
    q = urllib.request.Request(f"https://api.github.com/repos/{os.environ.get('JARVIS_REPO', 'Kirakodo/Jarvis_AMP')}/commits/{zweig}",
                               headers={"Accept": "application/vnd.github.sha", "User-Agent": "Jarvis"})
    with urllib.request.urlopen(q, timeout=20) as r:
        return r.read(100).decode().strip()


async def updates() -> None:
    """Einmal in der Woche (Sonntag 4 Uhr) auf den neuesten Stand, die Weiterleitung ist dabei kurz weg."""
    letzter = 0.0
    while True:
        await asyncio.sleep(600)
        t = time.localtime()
        if t.tm_wday != 6 or t.tm_hour != 4 or time.time() - letzter < 86400:
            continue
        letzter = time.time()
        try:
            sha = await asyncio.to_thread(_neuer_stand)
            ist = (R / "app" / "VERSION").read_text().strip()
        except Exception as exc:  # noqa: BLE001
            log(f"Update-Prüfung ging nicht: {type(exc).__name__}")
            continue
        if len(sha) == 40 and sha != ist:
            (DATA / "selfupdate.req").write_text(f"{sha}\nwöchentlich\n")


_tport = 0


async def main() -> None:
    global _tport
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain(CERT, CKEY)
    t = await asyncio.start_server(tunnel, "127.0.0.1", 0, ssl=ctx)
    _tport = t.sockets[0].getsockname()[1]
    s = await asyncio.start_server(kunde, "0.0.0.0", PORT, backlog=256)
    log(f"Alles, was hier ankommt, geht weiter an {NEU[0]}:{NEU[1]}.")
    h = None
    try:
        h = await asyncio.to_thread(rechenhelfer)
    except Exception as exc:  # noqa: BLE001 - Weiterleiten ist wichtiger als Mitrechnen
        log(f"Mitrechnen geht nicht: {type(exc).__name__}: {exc}")
    halt = asyncio.Event()
    for sig in (signal.SIGTERM, signal.SIGINT):
        asyncio.get_running_loop().add_signal_handler(sig, halt.set)
    neben = [asyncio.create_task(konsole()), asyncio.create_task(updates())]
    await halt.wait()
    for x in neben:
        x.cancel()
    s.close()
    if h:
        await asyncio.to_thread(h.ende)
    os._exit(0)   # offene Verbindungen nicht abwarten


asyncio.run(main())
