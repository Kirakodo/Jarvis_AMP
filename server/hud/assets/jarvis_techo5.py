"""Jarvis auf TECHO5 (Echo Spot ohne Android).

Am Echo läuft nur eine kleine Brücke (techo5-addon/, Go). Dieses Modul baut alles, was sie zeigt:
Uhr-Gesicht (Startbild statt der TECHO5-Uhr), Schnellmenü, Fenster (Wetter, Heute) und die
Kreis-Bilder für Sprach-Runden. Es gibt nur „Aufträge“ (ops der TECHO5-Add-on-API) zurück; das Holen
(/j/techo5/takt) und Melden (/j/techo5/ereignis) steht in hud_server.py.

Haken, die hud_server.py setzt:
  DATEN()            -> async dict wie /j/spot/face (wetter, termine, aufgaben, ha)
  ANSICHT()          -> dict der Spot-Einstellungen (SPOT_SCHEMA)
  HA_SCHALTEN(eid)   -> async, schaltet eine HA-Entität um
  LOG(text)          -> Protokoll
"""
from __future__ import annotations

import asyncio
import base64
import datetime as dt
import io
import math
import time

DATEN = None
ANSICHT = None
HA_SCHALTEN = None
LOG = print

TAKT_WARTE = 25.0          # so lange hält /j/techo5/takt offen, wenn nichts ansteht
SICHTEN = ("uhr", "menue", "wetter", "heute")
SICHT_NAMEN = {"uhr": "Uhr", "menue": "Menü", "wetter": "Wetter", "heute": "Heute"}
SICHT_ZEICHEN = {"uhr": "mdi:clock-outline", "menue": "mdi:tune-variant", "wetter": "mdi:weather-partly-cloudy", "heute": "mdi:calendar-today"}
TAGE = ("Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag")
MONATE = ("Januar", "Februar", "März", "April", "Mai", "Juni", "Juli", "August", "September", "Oktober", "November", "Dezember")
SCHALTBAR = ("light", "switch", "fan", "input_boolean", "automation", "script", "scene")
STD_FARBE = "#22d3ee"

# ---------------------------------------------------------------- Bilder (Pillow)


def _farbe(h: str | None) -> tuple[int, int, int]:
    h = (h or "").strip().lstrip("#")
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    try:
        return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    except Exception:  # noqa: BLE001
        return _farbe(STD_FARBE)


def kreis_bild(farbe: str, art: str = "ruhe", t: float = 0.0, laut: float = 0.0, groesse: int = 240) -> bytes:
    """Ein Bild des Jarvis-Kreises als PNG mit Durchsicht.

    art: ruhe | hoeren | denken | sprechen | fertig | fehler; t = Phase 0..1; laut = 0..1 (Stimme).
    """
    from PIL import Image, ImageDraw, ImageFilter  # noqa: PLC0415

    s = 3  # erst groß malen, dann verkleinern (glatte Ränder)
    n = groesse * s
    r, g, b = _farbe("#ef4444" if art == "fehler" else farbe)
    bild = Image.new("RGBA", (n, n), (0, 0, 0, 0))
    glanz = Image.new("RGBA", (n, n), (0, 0, 0, 0))
    d, gd = ImageDraw.Draw(bild), ImageDraw.Draw(glanz)
    m = n / 2

    def ring(dr, rad, breite, alpha, start=0.0, ende=360.0):
        box = (m - rad, m - rad, m + rad, m + rad)
        if ende - start >= 360:
            dr.ellipse(box, outline=(r, g, b, alpha), width=max(1, int(breite)))
        else:
            dr.arc(box, start, ende, fill=(r, g, b, alpha), width=max(1, int(breite)))

    puls = 0.5 + 0.5 * math.sin(t * 2 * math.pi)
    kern = n * (0.16 + (0.03 * puls if art in ("ruhe", "hoeren") else 0) + 0.06 * laut)
    # Leuchten hinter dem Kern
    gd.ellipse((m - kern * 1.7, m - kern * 1.7, m + kern * 1.7, m + kern * 1.7), fill=(r, g, b, 90 + int(60 * laut)))
    glanz = glanz.filter(ImageFilter.GaussianBlur(n * 0.06))
    bild.alpha_composite(glanz)
    d = ImageDraw.Draw(bild)
    d.ellipse((m - kern, m - kern, m + kern, m + kern), fill=(r, g, b, 235))
    d.ellipse((m - kern * 0.55, m - kern * 0.55, m + kern * 0.55, m + kern * 0.55), fill=(255, 255, 255, 120 + int(100 * puls)))
    # Ringe
    w = n * 0.012
    ring(d, n * 0.30, w, 160)
    ring(d, n * 0.37, w * 0.7, 90)
    if art == "denken":
        a = t * 360
        for i in range(3):
            ring(d, n * 0.44, w * 2.2, 230, a + i * 120, a + i * 120 + 70)
        b2 = -t * 540
        ring(d, n * 0.30, w * 2.4, 255, b2, b2 + 50)
    elif art in ("hoeren", "sprechen"):
        aus = n * (0.40 + 0.06 * (laut if art == "sprechen" else puls))
        ring(d, aus, w * (1.6 + 3 * laut), 120 + int(120 * max(laut, puls * 0.5)))
        for i in range(12):
            a = i * 30 + t * 30
            ring(d, n * 0.46, w * 1.5, 200 if (i + int(t * 12)) % 3 == 0 else 80, a, a + 12)
    elif art == "fertig":
        ring(d, n * 0.44, w * 2.5, 220)
    elif art == "fehler":
        ring(d, n * 0.44, w * 2.5, 230, 0, 360)
    else:  # ruhe
        for i in range(4):
            a = i * 90 + 20
            ring(d, n * 0.44, w * 1.4, 120, a, a + 50)
    bild = bild.resize((groesse, groesse), Image.LANCZOS)
    out = io.BytesIO()
    bild.save(out, "PNG", optimize=True)
    return out.getvalue()


def _b64(b: bytes) -> str:
    return base64.b64encode(b).decode()


def haut(farbe: str) -> dict:
    """skin.pack: TECHO5 im Jarvis-Look (dunkles Blau, Akzentfarbe aus der Spot-Ansicht)."""
    r, g, b = _farbe(farbe)
    return {"pack": {"skin": 1, "id": "jarvis", "name": "Jarvis", "font": "exo",
                     "colors": {"ground": "#05080f", "card": "#0b1624", "accent": f"#{r:02x}{g:02x}{b:02x}",
                                "on": f"#{r:02x}{g:02x}{b:02x}", "text": "#e6f6ff", "dim": "#7ea3b8", "rules": "#16324a"}}}


def kreis_paket(farbe: str) -> list[dict]:
    """turn.frame-Aufträge + turn.pack: der Jarvis-Kreis in jeder Phase einer Sprach-Runde."""
    ops: list[dict] = []
    teile: dict[str, list[str]] = {}

    def frame(name, *a, **k):
        ops.append({"op": "turn.frame", "args": {"name": name, "data": _b64(kreis_bild(farbe, *a, **k))}})
        return name

    teile["hoeren"] = [frame(f"hoeren_{i}", "hoeren", i / 6) for i in range(6)]
    teile["hoeren_laut"] = [frame(f"hoeren_laut_{i}", "hoeren", 0.25, laut=i / 3) for i in range(4)]
    teile["denken"] = [frame(f"denken_{i}", "denken", i / 8) for i in range(8)]
    teile["sprechen_laut"] = [frame(f"sprechen_laut_{i}", "sprechen", 0.0, laut=i / 3) for i in range(4)]
    teile["fertig"] = [frame("fertig_0", "fertig")]
    teile["fehler"] = [frame("fehler_0", "fehler")]
    ops.append({"op": "turn.pack", "args": {"place": "above", "phases": {
        "listening": {"frames": teile["hoeren"], "fps": 8, "loud": teile["hoeren_laut"]},
        "thinking": {"frames": teile["denken"], "fps": 12},
        "replying": {"frames": [teile["sprechen_laut"][0]], "fps": 1, "loud": teile["sprechen_laut"]},
        "done": {"frames": teile["fertig"], "fps": 1, "once": True},
        "failed": {"frames": teile["fehler"], "fps": 1}}}})
    return ops


# ---------------------------------------------------------------- Seiten


def _t(s, n=200) -> str:
    """Text für TECHO5: keine Steuerzeichen, Länge begrenzt."""
    import unicodedata  # noqa: PLC0415
    s = "".join(c for c in str(s or "") if c == "\n" or c in "\u200c\u200d"
                or unicodedata.category(c) not in ("Cc", "Cf", "Zl", "Zp", "Cs", "Co"))
    return s if len(s) <= n else s[: n - 1] + "…"


def _zeit(jetzt: dt.datetime, a: dict) -> str:
    if a.get("uhr_12h"):
        return jetzt.strftime("%I:%M").lstrip("0")
    return jetzt.strftime("%H:%M")


def _datum(jetzt: dt.datetime, a: dict) -> str:
    f = a.get("datum_format") or "lang"
    if f == "zahl":
        return jetzt.strftime("%d.%m.%Y")
    if f == "wochentag":
        return TAGE[jetzt.weekday()]
    if f == "kurz":
        return f"{TAGE[jetzt.weekday()][:2]}, {jetzt.day}. {MONATE[jetzt.month - 1][:3]}"
    return f"{TAGE[jetzt.weekday()]}, {jetzt.day}. {MONATE[jetzt.month - 1]}"


def _wetter_zeile(w: dict | None) -> str:
    if not w or w.get("temp") is None:
        return ""
    t = f"{round(float(w['temp']))}°"
    return f"{t} {w.get('desc') or ''}".strip()


def _termin_zeit(e: dict) -> str:
    if e.get("allday"):
        return "ganztags"
    try:
        s = dt.datetime.fromisoformat(str(e.get("start")))
        heute = dt.date.today()
        tag = "" if s.date() == heute else ("morgen " if s.date() == heute + dt.timedelta(days=1) else f"{s.day}.{s.month}. ")
        return f"{tag}{s:%H:%M}"
    except Exception:  # noqa: BLE001
        return ""


def _bar(sicht: str) -> list[dict]:
    # Am runden Spot ist oben wenig Platz: gewählte Ansicht mit Namen, die anderen nur als Zeichen
    return [{"type": "chip", "id": f"sicht_{k}", "icon": SICHT_ZEICHEN[k], "selected": k == sicht,
             **({"label": SICHT_NAMEN[k]} if k == sicht else {})} for k in SICHTEN]


def seite_uhr(d: dict, a: dict, jetzt: dt.datetime) -> dict:
    kinder: list[dict] = []
    if a.get("kreis", True):
        kinder.append({"type": "image", "id": "kreis", "name": "kreis"})
    kinder.append({"type": "text", "id": "zeit", "text": _zeit(jetzt, a), "size": "huge", "bold": True, "align": "center"})
    if a.get("datum", True):
        kinder.append({"type": "text", "id": "datum", "text": _t(_datum(jetzt, a), 60), "align": "center"})
    if a.get("wetter", True) and _wetter_zeile(d.get("wetter")):
        kinder.append({"type": "text", "id": "wetter", "text": _t(_wetter_zeile(d["wetter"]), 80), "size": "small", "align": "center"})
    if a.get("termine", True) and d.get("termine"):
        e = d["termine"][0]
        kinder.append({"type": "text", "id": "termin", "text": _t(f"{_termin_zeit(e)} {e.get('title', '')}".strip(), 80),
                       "size": "small", "align": "center", "max_lines": 1})
    kinder.append({"type": "row", "spacing": "small", "children": [
        {"type": "spacer", "weight": 1},
        {"type": "chip", "id": "sicht_menue", "label": "Menü", "icon": "mdi:menu"},
        {"type": "chip", "id": "sicht_heute", "label": "Heute", "icon": "mdi:calendar"},
        {"type": "spacer", "weight": 1}]})
    return {"type": "column", "spacing": "small", "children": kinder}


def seite_menue(d: dict, a: dict, zustand: dict) -> dict:
    vol = int(round(float(zustand.get("volume", 0.3) or 0) * 100 / 5) * 5)
    ton = [{"type": "stepper", "id": "lautstaerke", "label": "Lautstärke", "value": max(0, min(100, vol)),
            "min": 0, "max": 100, "step": 5, "unit": "%"},
           {"type": "toggle", "id": "ton_aus", "label": "Ton aus", "on": bool(zustand.get("speaker_muted"))}]
    jarvis = [{"type": "row", "id": "sag_ueberblick", "icon": "mdi:account-voice",
               "children": [{"type": "text", "text": "Tagesüberblick sagen"}]},
              {"type": "row", "id": "sag_wetter", "icon": "mdi:weather-partly-cloudy",
               "children": [{"type": "text", "text": "Wetter sagen"}]},
              {"type": "toggle", "id": "wach", "label": "Bildschirm anlassen (15 Min.)", "on": bool(zustand.get("wach"))}]
    sektionen = [{"heading": "Ton", "color": "sky", "items": ton},
                 {"heading": "Jarvis", "color": "accent", "items": jarvis}]
    heim = []
    for h in (d.get("ha") or [])[:20]:
        eid = str(h.get("id", ""))
        if eid.split(".")[0] in SCHALTBAR:
            heim.append({"type": "toggle", "id": _id("ha", eid), "label": _t(h.get("name") or eid, 40),
                         "on": str(h.get("wert", "")).split(" ")[0] in ("on", "open", "playing", "home")})
        else:
            heim.append({"type": "row", "children": [{"type": "text", "text": _t(h.get("name") or eid, 40), "weight": 2},
                                                      {"type": "text", "text": _t(h.get("wert"), 40), "align": "end", "weight": 1}]})
    if heim:
        sektionen.append({"heading": "Zuhause", "color": "green", "items": heim})
    status = [{"type": "text", "size": "small", "text": _t(
        f"Mikrofon {'aus' if zustand.get('muted') else 'an'} · WLAN {'da' if (zustand.get('wifi') or {}).get('connected', True) else 'weg'}"
        f" · Home Assistant {'verbunden' if zustand.get('home', True) else 'getrennt'}", 200)}]
    sektionen.append({"heading": "Gerät", "color": "dim", "items": status})
    return {"type": "list", "bar": _bar("menue"), "sections": sektionen}


def seite_wetter(d: dict, a: dict) -> dict:
    w = d.get("wetter") or {}
    if not w:
        return {"type": "column", "bar": _bar("wetter"), "children": [
            {"type": "text", "text": "Kein Wetter. In Jarvis unter Echo Spot › Ansicht „Wetter“ einschalten.", "align": "center"}]}
    zeilen = [("Gefühlt", w.get("feel"), "°"), ("Höchst", w.get("max"), "°"), ("Tiefst", w.get("min"), "°"),
              ("Regen", w.get("rain"), " %"), ("Wind", w.get("wind"), " km/h"), ("Luftfeuchte", w.get("hum"), " %")]
    kinder = [{"type": "text", "text": f"{round(float(w['temp']))}°" if w.get("temp") is not None else "–", "size": "huge", "align": "center"},
              {"type": "text", "text": _t(w.get("desc"), 80), "size": "title", "align": "center"}]
    if w.get("place"):
        kinder.append({"type": "text", "text": _t(w["place"], 60), "size": "small", "align": "center"})
    karte = [{"type": "row", "children": [{"type": "text", "text": n, "weight": 1},
                                          {"type": "text", "text": f"{round(float(v))}{e}", "align": "end", "weight": 1}]}
             for n, v, e in zeilen if isinstance(v, (int, float))]
    if karte:
        kinder.append({"type": "card", "spacing": "small", "children": karte})
    return {"type": "column", "bar": _bar("wetter"), "spacing": "small", "children": kinder}


def seite_heute(d: dict, a: dict) -> dict:
    sek = []
    ter = [{"type": "row", "children": [{"type": "text", "text": _termin_zeit(e), "size": "small", "weight": 1},
                                        {"type": "text", "text": _t(e.get("title"), 120), "weight": 3, "max_lines": 2}]}
           for e in (d.get("termine") or [])[:12]]
    sek.append({"heading": "Termine", "color": "sky", "items": ter or [{"type": "text", "text": "Keine Termine.", "size": "small"}]})
    auf = [{"type": "text", "text": "• " + _t(t, 200), "max_lines": 3} for t in (d.get("aufgaben") or [])[:15]]
    sek.append({"heading": "Aufgaben", "color": "amber", "items": auf or [{"type": "text", "text": "Nichts offen.", "size": "small"}]})
    if d.get("meldungen"):
        sek.append({"heading": "Meldungen", "color": "rose",
                    "items": [{"type": "text", "text": _t(m, 300), "max_lines": 4} for m in d["meldungen"][:10]]})
    return {"type": "list", "bar": _bar("heute"), "sections": sek}


def _id(vor: str, eid: str) -> str:
    """Block-ID aus einer HA-Entität (TECHO5: a-z, 0-9, _, höchstens 32)."""
    import hashlib  # noqa: PLC0415
    return f"{vor}_{hashlib.sha1(eid.encode()).hexdigest()[:12]}"


def ueberblick_text(d: dict, jetzt: dt.datetime) -> str:
    teile = [f"Es ist {jetzt:%H:%M} Uhr."]
    w = d.get("wetter") or {}
    if w.get("temp") is not None:
        teile.append(f"Draußen {round(float(w['temp']))} Grad{', ' + w['desc'] if w.get('desc') else ''}.")
    ter = d.get("termine") or []
    if ter:
        teile.append(f"{len(ter)} {'Termin' if len(ter) == 1 else 'Termine'}: "
                     + "; ".join(f"{_termin_zeit(e)} {e.get('title', '')}".strip() for e in ter[:3]) + ".")
    else:
        teile.append("Keine Termine.")
    auf = d.get("aufgaben") or []
    if auf:
        teile.append(f"{len(auf)} offene {'Aufgabe' if len(auf) == 1 else 'Aufgaben'}, zuerst: {auf[0]}.")
    return _t(" ".join(teile), 400)


def wetter_text(d: dict) -> str:
    w = d.get("wetter") or {}
    if w.get("temp") is None:
        return "Ich habe gerade kein Wetter."
    t = f"Draußen {round(float(w['temp']))} Grad"
    if w.get("desc"):
        t += f", {w['desc']}"
    if w.get("max") is not None and w.get("min") is not None:
        t += f". Heute zwischen {round(float(w['min']))} und {round(float(w['max']))} Grad"
    if w.get("rain") is not None:
        t += f", Regen {round(float(w['rain']))} Prozent"
    return _t(t + ".", 400)


# ---------------------------------------------------------------- ein Echo mit TECHO5


class Geraet:
    """Ein Echo mit dem Jarvis-Add-on: Warteschlange der Aufträge + Zustand der Anzeige."""

    def __init__(self, name: str):
        self.name = name
        self.n = 0
        self.ops: list[tuple[int, dict]] = []
        self.neu = asyncio.Event()
        self.sicht = "uhr"
        self.zustand: dict = {}
        self.gesehen = 0.0
        self.letzte_taste = 0.0
        self.wach_handle = ""
        self.fehler: list[str] = []
        self.gestartet = 0.0
        self.version = ""
        self.seite_json = ""

    def auftrag(self, op: str, args: dict | None = None):
        self.n += 1
        self.ops.append((self.n, {"op": op, "args": args or {}}))
        self.ops = self.ops[-400:]
        self.neu.set()

    async def takt(self, seit: int) -> dict:
        self.gesehen = time.time()
        if seit > self.n:  # Server neu gestartet: Brücke fängt von vorn an
            seit = 0
        if not any(n > seit for n, _ in self.ops):
            self.neu.clear()
            try:
                await asyncio.wait_for(self.neu.wait(), TAKT_WARTE)
            except asyncio.TimeoutError:
                pass
        bis, teil, groesse = seit, [], 0
        for n, o in self.ops:  # höchstens ~2 MB je Antwort, Rest beim nächsten Takt
            if n <= seit:
                continue
            if teil and groesse > 2_000_000:
                break
            groesse += len(str(o.get("args", {}).get("data", "")))
            teil.append(o)
            bis = n
        if not teil:
            bis = self.n
        return {"n": bis, "ops": teil}

    # -- Anzeige

    async def daten(self) -> dict:
        try:
            return await DATEN() if DATEN else {}
        except Exception as exc:  # noqa: BLE001
            LOG(f"TECHO5: Daten fehlen ({exc})")
            return {}

    def ansicht(self) -> dict:
        try:
            return ANSICHT() if ANSICHT else {}
        except Exception:  # noqa: BLE001
            return {}

    async def zeichnen(self, immer: bool = False):
        d, a = await self.daten(), self.ansicht()
        jetzt = dt.datetime.now()
        s = self.sicht
        seite = (seite_menue(d, a, self.zustand) if s == "menue" else seite_wetter(d, a) if s == "wetter"
                 else seite_heute(d, a) if s == "heute" else seite_uhr(d, a, jetzt))
        import json  # noqa: PLC0415
        j = json.dumps(seite, sort_keys=True)
        if immer or j != self.seite_json:
            self.seite_json = j
            self.auftrag("scene.set", {"on": "page", "scene": seite})

    async def start(self, version: str = ""):
        """Die Brücke hat sich (neu) verbunden: alles schicken, was der Daemon nur im RAM hält."""
        self.ops.clear()
        self.gestartet = time.time()
        self.version = version or self.version
        self.sicht = "uhr"
        self.seite_json = ""
        a = self.ansicht()
        farbe = a.get("kreis_farbe") or a.get("farbe") or STD_FARBE
        self.auftrag("image.put", {"name": "kreis", "data": _b64(kreis_bild(farbe, "ruhe", 0.0, groesse=150))})
        await self.zeichnen(immer=True)
        self.auftrag("device.status")
        self.auftrag("skin.pack", haut(farbe))
        for o in kreis_paket(farbe):
            self.auftrag(o["op"], o["args"])
        LOG(f"TECHO5: {self.name} verbunden (Add-on {self.version or '?'})")

    async def minute(self):
        """Jede Minute: Uhrzeit/Daten neu; nach zurueck_sek ohne Tippen zurück zur Uhr."""
        a = self.ansicht()
        z = int(a.get("zurueck_sek") or 30)
        if self.sicht != "uhr" and z and time.time() - self.letzte_taste > z:
            self.sicht = "uhr"
        await self.zeichnen()

    async def ereignis(self, ev: str, data: dict):
        self.gesehen = time.time()
        if ev == "addon.start":
            await self.start(str((data or {}).get("version") or ""))
        elif ev == "device.state":
            self.zustand.update(data or {})
            if self.sicht == "menue":
                await self.zeichnen()
        elif ev == "op.fehler":
            for f in (data or {}).get("fehler", [])[:5]:
                t = f"{f.get('op')}: {f.get('fehler')}"
                self.fehler = (self.fehler + [t])[-20:]
                LOG(f"TECHO5 {self.name}: {t}")
        elif ev == "touch":
            await self.tippen(str((data or {}).get("id") or ""))
        elif ev == "change":
            await self.aendern(str((data or {}).get("id") or ""), (data or {}).get("value"))
        elif ev == "swipe":
            i = SICHTEN.index(self.sicht)
            i = (i + (1 if (data or {}).get("direction") == "left" else -1)) % len(SICHTEN)
            self.letzte_taste = time.time()
            self.sicht = SICHTEN[i]
            await self.zeichnen()
        elif ev == "back":
            self.sicht = "uhr"
            await self.zeichnen()
        elif ev == "button":
            pass  # Tasten macht TECHO5 selbst (Lautstärke, Mikro)

    async def tippen(self, bid: str):
        self.letzte_taste = time.time()
        if bid.startswith("sicht_") and bid[6:] in SICHTEN:
            self.sicht = bid[6:]
            await self.zeichnen()
            return
        if bid in ("sag_ueberblick", "sag_wetter"):
            d = await self.daten()
            text = ueberblick_text(d, dt.datetime.now()) if bid == "sag_ueberblick" else wetter_text(d)
            self.auftrag("speak", {"text": text})

    async def aendern(self, bid: str, wert):
        self.letzte_taste = time.time()
        if bid == "lautstaerke" and isinstance(wert, (int, float)):
            self.zustand["volume"] = max(0, min(100, int(wert))) / 100
            self.auftrag("volume.set", {"level": max(0, min(100, int(wert)))})
        elif bid == "ton_aus":
            self.zustand["speaker_muted"] = bool(wert)
            self.auftrag("volume.set", {"muted": bool(wert)})
        elif bid == "wach":
            self.zustand["wach"] = bool(wert)
            if wert:
                self.auftrag("awake.hold", {"seconds": 900})
        elif bid.startswith("ha_") and HA_SCHALTEN:
            d = await self.daten()
            eid = next((str(h.get("id")) for h in d.get("ha") or [] if _id("ha", str(h.get("id"))) == bid), "")
            if eid:
                try:
                    await HA_SCHALTEN(eid)
                except Exception as exc:  # noqa: BLE001
                    LOG(f"TECHO5: {eid} nicht geschaltet ({exc})")
        await self.zeichnen()

    def bericht(self) -> dict:
        return {"name": self.name, "verbunden": time.time() - self.gesehen < 90, "gesehen": int(self.gesehen),
                "version": self.version, "sicht": self.sicht, "zustand": self.zustand, "fehler": self.fehler[-5:]}


GERAETE: dict[str, Geraet] = {}


def geraet(name: str) -> Geraet:
    name = (name or "techo5").strip()[:60] or "techo5"
    if name not in GERAETE:
        GERAETE[name] = Geraet(name)
    return GERAETE[name]


async def minute_alle():
    for g in list(GERAETE.values()):
        if time.time() - g.gesehen < 120:
            try:
                await g.minute()
            except Exception as exc:  # noqa: BLE001
                LOG(f"TECHO5: {g.name} nicht neu gezeichnet ({exc})")
