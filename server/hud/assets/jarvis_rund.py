"""Jarvis auf dem runden AMOLED-Display (Waveshare ESP32-S3-Touch-AMOLED-1.75, Firmware in rund-firmware/).

Der Server malt jede Seite fertig als Bild (466 x 466), das Gerät zeigt sie nur an. So ändert sich das Aussehen
sofort, ohne neu zu flashen, und die Vorschau in Jarvis ist genau das Bild vom Gerät. Am Gerät selbst laufen nur
Lichtring, Sekundenzeiger, Rand-Lauf, Lautstärke und das Wachwort.

Haken, die hud_server.py setzt:
  DATEN()                    -> async dict: wetter, termine, aufgaben, ha, meldung
  ANSICHT()                  -> dict der Einstellungen (RUND_SCHEMA in hud_server.py)
  HA_SCHALTEN(eid)           -> async, schaltet eine HA-Entität um
  FRAGE(pcm, geraet)         -> async dict: frage, text, sag, weiter (Sprachrunde)
  STIMME(text)               -> async bytes: PCM 16 Bit, 16 kHz, mono
  LADEN() / SPEICHERN(d)     -> gemerkte Geräte
  FIRMWARE()                 -> async dict: version, sha, laenge (oder leer)
  SEITE_DATEN(seite, g, arg) -> async dict: Daten für eine geöffnete Seite (Musik, Licht, Kamera …)
  TUN(g, seite, tat, wert)   -> async, was ein Tippen auf so einer Seite auslöst (gibt evtl. einen Hinweis zurück)
  BEFEHL(text, geraet)       -> async dict wie FRAGE, aber mit fertigem Text (eigene Befehle auf Tasten und Gesten)
  BILD()                     -> eigenes Hintergrundbild (Pillow) oder None
  LOG(text), GEAENDERT()     -> Protokoll, Fenster in Jarvis auffrischen
  SPUR(g, text, stand, grund) -> was aus einer Meldung wurde: gezeigt, wartet oder liste (Seite Benachrichtigungen)

Die Seiten zum Öffnen (Timer, Musik, Licht …) stehen in jarvis_rund_apps.py, die selbst gestaltete Startseite in jarvis_rund_start.py.
"""
from __future__ import annotations

import asyncio
import datetime as dt
import hashlib
import importlib.util
import math
import re
import secrets
import time
import zlib
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from pathlib import Path

DATEN = ANSICHT = HA_SCHALTEN = FRAGE = STIMME = LADEN = SPEICHERN = FIRMWARE = SEITE_DATEN = TUN = BEFEHL = BILD = WLAN_ORT = None
LOG = print
SPUR = None


def GEAENDERT():  # noqa: N802
    pass


_TZ: list = [None]


def zeitzone(tz):
    """Zeitzone des Nutzers (der Server im Container läuft oft in UTC)."""
    _TZ[0] = tz


def jetzt() -> dt.datetime:
    return dt.datetime.now(_TZ[0]) if _TZ[0] else dt.datetime.now().astimezone()


N = 466
S = 2                      # doppelt so groß malen, dann verkleinern: glatte Ränder
TAKT_WARTE = 25.0
HIER = Path(__file__).resolve().parent
TAGE = ("Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag")
MONATE = ("Januar", "Februar", "März", "April", "Mai", "Juni", "Juli", "August", "September", "Oktober", "November", "Dezember")
STD_FARBE = "#22d3ee"
SCHALTBAR = ("light", "switch", "fan", "input_boolean", "automation", "script", "scene", "cover", "media_player")
_spec = importlib.util.spec_from_file_location("jarvis_rund_start", HIER / "jarvis_rund_start.py")
START = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(START)
_spec = importlib.util.spec_from_file_location("jarvis_rund_apps", HIER / "jarvis_rund_apps.py")
APPS = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(APPS)
GRUNDSEITEN = ("uhr", "wetter", "heute", "zuhause", "menue")
SEITEN_NAMEN = {"uhr": "Uhr", "wetter": "Wetter", "heute": "Heute", "zuhause": "Zuhause", "menue": "Schnellmenü", **APPS.SEITEN_NAMEN}
SEITEN = tuple(SEITEN_NAMEN)
WISCHBAR = ("wetter", "heute", "zuhause", *(s for s in APPS.SEITEN_NAMEN if s != "lampe"))  # kann als feste Seite neben der Uhr liegen
MELDUNG_SEK = 20  # so lange bleibt eine neue Meldung von selbst im Bild (Einstellung meldung_dauer)
MELDUNG_KURZ = 8  # … wenn schon die nächste wartet
MELDUNG_WARTET = 3600  # so lange wird eine Meldung nachgeholt (Display aus, ohne WLAN oder gerade bedient)
ANTWORT_SEK = 15  # so lange mindestens eine Antwort, dazu die Zeit fürs Vorlesen
# Was Tippen, Wischen, Tasten und Schütteln auslösen können: Name -> Befehl fürs Gerät (höchstens 15 Zeichen)
AKTIONEN = {"nichts": "", "sprechen": "sprechen", "jarvis": "sprechen", "menue": "seite:menue", "uhr": "seite:uhr", "mikro": "mikro", "dnd": "dnd",
            "lauter": "laut:+10", "leiser": "laut:-10", "stumm": "x:geraet:stumm", "heller": "hell:+15", "dunkler": "hell:-15",
            "wetter_sagen": "sag:wetter", "ueberblick_sagen": "sag:ueberblick", "zeit_sagen": "sag:zeit", "musik_pause": "x:musik:play", "musik_weiter": "x:musik:next",
            "licht_aus": "x:licht:aus", "schreiben": "tipp:frage", "wlan": "lokal:wlan", "naechste_vorlage": "x:design:v", "befehl_1": "befehl:1", "befehl_2": "befehl:2", "befehl_3": "befehl:3",
            **{s: "auf:" + s for s in ("wetter", "heute", "zuhause", *APPS.SEITEN_NAMEN)}}
ICONS = ("mic", "mute", "speaker", "sun", "bell", "cal", "home", "chat", "cloud", "bulb", "plug", "power", "clock", "gear",
         "cam", "play", "pause", "next", "prev", "stop", "timer", "apps", "globe", "brush", "note", "refresh", "plus", "news", "mail", "mond",
         "w_sonne", "w_heiter", "w_wolke", "w_nebel", "w_regen", "w_schnee", "w_gewitter", "w_wind", "stoppuhr", "wecker", "musik", "szene", "korb", "haken", "aufgabe",
         "wuerfel", "server", "minus", "zurueck", "vor", "sonnenlauf", "lampe", "fokus", "chip", "zaehler", "muell", "offen", "akku")  # Reihenfolge aus rund-firmware/tools/icons.js
NETZ = ((64, 24), (24, 96), (104, 91))  # Symbol „netz“ (Cluster), wie i-net im HUD
RING_STILE = ("jarvis", "alexa", "segmente", "welle", "punkte")
RAND = ("aus", "sekunden", "minuten", "stunden", "leuchten")

# ---------------------------------------------------------------- Farben, Schriften, Symbole


def rgb(h: str | None, std: str = STD_FARBE) -> tuple[int, int, int]:
    h = (h or std).strip().lstrip("#")
    try:
        return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    except ValueError:
        return rgb(std)


def _hex(c) -> str:
    return "#%02x%02x%02x" % tuple(int(x) for x in c[:3])


def _mix(a, b, t: float):
    return tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))


@lru_cache(maxsize=256)
def _font(art: str, px: int):
    """art: duenn|normal|fett|mono|segment|serif. Fehlt eine Schrift, nimmt Pillow seine eigene."""
    from PIL import ImageFont  # noqa: PLC0415
    datei, gewicht = {"duenn": ("rajdhani-400", 0), "normal": ("rajdhani-500", 0), "fett": ("rajdhani-600", 0), "mono": ("jetbrains-mono", 500),
                      "segment": ("orbitron", 500), "serif": ("serif", 0)}.get(art, ("rajdhani-500", 0))
    px = max(6, int(px))
    if datei == "serif":
        for p in ("DejaVuSerif.ttf", "LiberationSerif-Regular.ttf", "georgia.ttf", "times.ttf"):
            try:
                return ImageFont.truetype(p, px)
            except OSError:
                pass
        datei = "rajdhani-500"
    try:
        f = ImageFont.truetype(str(HIER / "fonts" / f"{datei}.woff2"), px)
        if gewicht:
            f.set_variation_by_axes([gewicht])
        return f
    except Exception:  # noqa: BLE001
        return ImageFont.load_default(px)


@lru_cache(maxsize=64)
def _icon_alpha(name: str, px: int):
    from PIL import Image, ImageDraw  # noqa: PLC0415
    if name == "netz":  # selbst gemalt: neue Symbole in icons.js würden eine neue Firmware auslösen
        m = Image.new("L", (512, 512))
        d = ImageDraw.Draw(m)
        for x, y in NETZ:
            d.line((x * 4, y * 4, 256, 256), 255, 34)
            d.ellipse((x * 4 - 66, y * 4 - 66, x * 4 + 66, y * 4 + 66), 0, 255, 34)
        d.ellipse((212, 212, 300, 300), 255)
        return m.resize((px, px), Image.LANCZOS)
    streifen = Image.open(HIER / "rund" / "icons.png").convert("RGBA").getchannel("A")
    i = ICONS.index(name)
    return streifen.crop((i * 128, 0, i * 128 + 128, 128)).resize((px, px), Image.LANCZOS)


def wetter_symbol(icon: str) -> str:
    """Wetterzeichen (Emoji aus Open-Meteo bzw. WeatherNow) auf unsere Symbole."""
    i = (icon or "").replace("\ufe0f", "")
    for z, n in (("⛈", "gewitter"), ("🌩", "gewitter"), ("🌨", "schnee"), ("❄", "schnee"), ("🌧", "regen"), ("🌦", "regen"), ("🌫", "nebel"), ("💨", "wind"),
                 ("🌬", "wind"), ("🌤", "heiter"), ("⛅", "heiter"), ("🌥", "heiter"), ("☁", "wolke"), ("🌙", "mond"), ("☀", "sonne")):
        if z in i:
            return "mond" if n == "mond" else "w_" + n
    return "w_wolke"


# ---------------------------------------------------------------- Leinwand


class Blatt:
    """Ein Bild in doppelter Größe. Alle Maße in Geräte-Pixeln (0..466)."""

    def __init__(self, a: dict, jetzt: dt.datetime, nacht: bool = False):
        from PIL import Image, ImageDraw  # noqa: PLC0415
        self.a, self.jetzt, self.nacht = a, jetzt, nacht
        self.b = Image.new("RGB", (N * S, N * S), (0, 0, 0))
        self.d = ImageDraw.Draw(self.b, "RGBA")
        self.flaechen: list[list] = []
        self.live: list | None = None  # [Art, von, bis, Höhe, Farbe]: laufende Zeit malt das Gerät selbst
        ak = tagesfarbe(jetzt) if a.get("tageszeit_farbe") else a.get("farbe") or STD_FARBE
        if nacht:
            n = {"rot": "#ff3b30", "gedimmt": "#9aa4ad", "blau": "#5b8cff", "bernstein": "#ffb000"}.get(a.get("nacht_farbe"), "#ff3b30")
            self.akzent = self.text = self.matt = rgb(n)
            self.matt = _mix(self.text, (0, 0, 0), 0.35)
        else:
            self.akzent = rgb(ak)
            self.text = rgb(a.get("text_farbe"), "#e8f6ff")
            self.matt = self.text if a.get("kontrast") else _mix(self.text, (40, 70, 90), 0.42)
        self.skala = (a.get("schrift_groesse") or 100) / 100

    def art(self, fett: bool = False) -> str:
        s = self.a.get("schrift")
        if s in ("mono", "serif"):
            return s
        return "fett" if fett or self.a.get("schrift_dicke") == "fett" else "duenn" if self.a.get("schrift_dicke") == "duenn" else "normal"

    def breite(self, t: str, px: float, art: str) -> float:
        return _font(art, px * S).getlength(t) / S

    def schreib(self, x: float, y: float, t: str, px: float, farbe=None, art: str | None = None, anker: str = "mm", alpha: int = 255):
        self.d.text((x * S, y * S), t, font=_font(art or self.art(), px * S), fill=(*(farbe or self.text)[:3], alpha), anchor=anker)

    def icon(self, name: str, x: float, y: float, px: float, farbe=None, alpha: int = 255):
        n = int(px * S)
        m = _icon_alpha(name, n)
        if alpha < 255:
            m = m.point(lambda v: v * alpha // 255)
        self.b.paste(tuple(farbe or self.text)[:3], (int(x * S - n / 2), int(y * S - n / 2)), m)

    def kreis(self, x, y, r, farbe, alpha=255, rand=None, dicke=0.0):
        k = ((x - r) * S, (y - r) * S, (x + r) * S, (y + r) * S)
        self.d.ellipse(k, fill=(*farbe[:3], alpha) if farbe else None, outline=(*rand[:3], 255) if rand else None, width=max(1, int(dicke * S)) if rand else 0)

    def kasten(self, x, y, w, h, r, farbe, alpha=255):
        self.d.rounded_rectangle((x * S, y * S, (x + w) * S, (y + h) * S), r * S, fill=(*farbe[:3], alpha))

    def linie(self, x0, y0, x1, y1, dicke, farbe, alpha=255):
        """Linie mit runden Enden."""
        self.d.line((x0 * S, y0 * S, x1 * S, y1 * S), fill=(*farbe[:3], alpha), width=max(1, round(dicke * S)))
        r = dicke * S / 2
        for x, y in ((x0, y0), (x1, y1)):
            self.d.ellipse((x * S - r, y * S - r, x * S + r, y * S + r), fill=(*farbe[:3], alpha))

    def karte(self, x, y, w, h, r, an=False, farbe=None):
        """Karte im eingestellten Stil (Glas, voll, Umriss, schlicht), Ecken einstellbar."""
        f, stil = farbe or self.akzent, self.a.get("karten") or "glas"
        r = min(w / 2, h / 2, r * (self.a.get("karten_ecken") if self.a.get("karten_ecken") is not None else 100) / 100)
        k = (x * S, y * S, (x + w) * S, (y + h) * S)
        if stil == "umriss":
            self.d.rounded_rectangle(k, r * S, fill=(*f, 70 if an else 0), outline=(*f, 255 if an else 120), width=3)
        elif stil == "voll":
            self.d.rounded_rectangle(k, r * S, fill=(*_mix((0, 0, 0), f, 0.55 if an else 0.2), 255))
        elif stil == "schlicht":
            if an:
                self.d.rounded_rectangle(k, r * S, fill=(*f, 60))
        else:
            self.d.rounded_rectangle(k, r * S, fill=(*f, 84 if an else 26))

    def rund(self, x, y, r, farbe, an=False):
        """Runder Knopf im Karten-Stil."""
        stil = self.a.get("karten") or "glas"
        if an:
            self.kreis(x, y, r, farbe, 230)
        elif stil == "umriss":
            self.kreis(x, y, r, None, rand=_mix((0, 0, 0), farbe, 0.6), dicke=1.6)
        elif stil == "voll":
            self.kreis(x, y, r, _mix((0, 0, 0), farbe, 0.28))
        elif stil != "schlicht":
            self.kreis(x, y, r, farbe, 36)

    def wand(self):
        """Hintergrund der Uhr."""
        art = self.a.get("hintergrund") or "verlauf"
        if art == "bild":
            b = BILD() if BILD else None
            if b is not None:
                self.foto(b, self.a.get("hintergrund_abdunkeln", 40))
        elif art != "schwarz":
            self.b.paste(_hintergrund(art, self.akzent, rgb(self.a.get("hintergrund_farbe"), "#061018")))

    def foto(self, bild, dunkel: float = 0):
        """Bild formatfüllend, dunkel = Prozent."""
        from PIL import Image, ImageOps  # noqa: PLC0415
        b = ImageOps.fit(bild.convert("RGB"), self.b.size, Image.BICUBIC)
        self.b.paste(Image.blend(b, Image.new("RGB", b.size, (0, 0, 0)), max(0, min(95, dunkel)) / 100))

    def mond(self, x, y, r, ph: float, farbe=None):
        """Mond mit beleuchtetem Teil, ph = 0..1 (0 = Neumond)."""
        f = farbe or self.text
        self.kreis(x, y, r, _mix((0, 0, 0), f, 0.25))
        for i in range(-int(r * S) + 1, int(r * S)):
            h = math.sqrt(max(0.0, r * r * S * S - i * i))
            k = math.cos(2 * math.pi * ph) * h
            x0, x1 = (k, h) if ph < 0.5 else (-h, -k)
            self.d.line((x * S + x0, y * S + i, x * S + x1, y * S + i), fill=f)

    def tipp(self, x, y, w, h, was: str):
        self.flaechen.append([int(x), int(y), int(w), int(h), was[:47]])

    def fertig(self):
        from PIL import Image  # noqa: PLC0415
        return self.b.resize((N, N), Image.LANCZOS)


def sehne(y: float, rand: float = 14) -> float:
    """So breit ist das runde Display auf Höhe y (mit etwas Abstand zum Rand)."""
    r, d = N / 2 - rand, abs(y - N / 2)
    return 2 * math.sqrt(max(0.0, r * r - d * d))


def kuerzen(b: Blatt, t: str, px: float, breite: float, art: str) -> str:
    t = " ".join(str(t or "").split())
    if b.breite(t, px, art) <= breite:
        return t
    # Halbieren statt Zeichen für Zeichen abschneiden: Eine lange Meldung brauchte sonst Hunderte Messungen, das Malen dauerte Sekunden
    da, zu = 0, len(t)
    while zu - da > 1:
        m = (da + zu) // 2
        if b.breite(t[:m] + "…", px, art) <= breite:
            da = m
        else:
            zu = m
    return t[:da].rstrip() + "…"


def umbruch(b: Blatt, t: str, px: float, breite, art: str, zeilen: int) -> list[str]:
    """Text in Zeilen. breite = Zahl oder Funktion(Zeilennummer)."""
    br = breite if callable(breite) else (lambda _i: breite)
    out, zeile, rest = [], "", str(t or "").split()
    while rest:
        w = rest.pop(0)
        neu = f"{zeile} {w}".strip()
        if b.breite(neu, px, art) <= br(len(out)):
            zeile = neu
            continue
        if not zeile:  # ein einzelnes Wort ist zu lang
            zeile = kuerzen(b, w, px, br(len(out)), art)
        else:
            rest.insert(0, w)
        out.append(zeile)
        zeile = ""
        if len(out) == zeilen:
            if rest:
                out[-1] = kuerzen(b, out[-1] + " …", px, br(zeilen - 1), art) if not out[-1].endswith("…") else out[-1]
            return out
    if zeile:
        out.append(zeile)
    return out


# ---------------------------------------------------------------- Zeit und Texte


def _min(hm: str) -> int:
    h, m = (str(hm or "0:0").split(":") + ["0"])[:2]
    return int(h) * 60 + int(m)


def ist_nacht(a: dict, t: dt.datetime) -> bool:
    if not a.get("nacht"):
        return False
    n, v = t.hour * 60 + t.minute, _min(a.get("nacht_von"))
    b = _min(a.get("nacht_wochenende_bis") if t.weekday() >= 5 and a.get("nacht_wochenende_bis") else a.get("nacht_bis"))
    return v <= n < b if v <= b else n >= v or n < b


def tagesfarbe(t: dt.datetime) -> str:
    h = t.hour
    return "#5b6cff" if h < 6 else "#ffb347" if h < 10 else "#22d3ee" if h < 17 else "#ff7e5f" if h < 21 else "#9b59ff"


def datum_text(a: dict, t: dt.datetime) -> str:
    f = a.get("datum_format") or "lang"
    s = {"zahl": f"{t:%d.%m.%Y}", "wochentag": TAGE[t.weekday()], "kurz": f"{TAGE[t.weekday()][:2]}, {t:%d.%m.}"}.get(
        f, f"{TAGE[t.weekday()]}, {t.day}. {MONATE[t.month - 1]}")
    return s + (f" · KW {t.isocalendar()[1]}" if a.get("kw") else "")


def gruss_text(a: dict, t: dt.datetime) -> str:
    h = t.hour
    g = "Gute Nacht" if h < 5 or h >= 22 else "Guten Morgen" if h < 11 else "Mahlzeit" if h < 14 else "Guten Tag" if h < 18 else "Guten Abend"
    return g + (f", {a['gruss_name']}" if a.get("gruss_name") else "")


def wort_uhr(t: dt.datetime) -> str:
    z = ("zwölf", "eins", "zwei", "drei", "vier", "fünf", "sechs", "sieben", "acht", "neun", "zehn", "elf")
    m, h = round(t.minute / 5) * 5, t.hour
    if m == 60:
        m, h = 0, h + 1
    if m >= 25:
        h += 1
    s = z[h % 12]
    return "Es ist " + {0: f"{'ein' if s == 'eins' else s} Uhr", 5: f"fünf nach {s}", 10: f"zehn nach {s}", 15: f"Viertel nach {s}", 20: f"zwanzig nach {s}",
                        25: f"fünf vor halb {s}", 30: f"halb {s}", 35: f"fünf nach halb {s}", 40: f"zwanzig vor {s}", 45: f"Viertel vor {s}",
                        50: f"zehn vor {s}", 55: f"fünf vor {s}"}[m]


def countdown_text(a: dict, t: dt.datetime) -> str:
    try:
        n = (dt.date.fromisoformat(a.get("countdown_datum") or "") - t.date()).days
    except ValueError:
        return ""
    w = a.get("countdown_name") or "zum Ziel"
    return f"Noch {n} Tage bis {w}" if n > 1 else f"Morgen: {w}" if n == 1 else f"Heute: {w}" if n == 0 else ""


def grad(v, a: dict) -> str:
    try:
        v = float(v)
    except (TypeError, ValueError):
        return "–"
    return f"{round(v * 9 / 5 + 32) if a.get('wetter_einheit') == 'f' else round(v)}°"


def _start(e: dict, t: dt.datetime):
    try:
        s = dt.datetime.fromisoformat(str(e.get("start")).replace("Z", "+00:00"))
        return s.astimezone(t.tzinfo) if s.tzinfo and t.tzinfo else s.replace(tzinfo=t.tzinfo)
    except ValueError:
        return None


def termin_zeit(e: dict, t: dt.datetime, a: dict) -> str:
    s = _start(e, t)
    if not s:
        return ""
    if e.get("allday"):
        return "heute" if s.date() <= t.date() else "morgen" if s.date() == t.date() + dt.timedelta(1) else f"{TAGE[s.weekday()][:2]}"
    m = (s - t).total_seconds() / 60
    if a.get("termine_countdown", True):
        if m < 0:
            return "läuft"
        if m < 120:
            return "jetzt" if m < 1 else f"in {round(m)} Min"
    return f"{s:%H:%M}" if s.date() == t.date() else f"{TAGE[s.weekday()][:2]} {s:%H:%M}"


def mond_phase(t: dt.datetime) -> tuple[float, str]:
    f = ((t.replace(tzinfo=None) - dt.datetime(2000, 1, 6, 18, 14)).total_seconds() / 86400 / 29.530588853) % 1
    return f, ("Neumond", "zunehmend", "erstes Viertel", "zunehmend", "Vollmond", "abnehmend", "letztes Viertel", "abnehmend")[round(f * 8) % 8]


# ---------------------------------------------------------------- Hintergrund


@lru_cache(maxsize=12)
def _hintergrund(art: str, akzent: tuple, eigen: tuple):
    from PIL import Image, ImageDraw, ImageFilter  # noqa: PLC0415
    k = N  # einfache Größe reicht, wird weich hochgezogen
    if art == "farbe":
        return Image.new("RGB", (N * S, N * S), eigen)
    b = Image.new("RGB", (k, k), (0, 0, 0))
    d = ImageDraw.Draw(b)
    if art == "verlauf":
        for r in range(k // 2, 0, -2):
            t = r / (k / 2)
            d.ellipse((k / 2 - r, k / 2 - r - 20, k / 2 + r, k / 2 + r - 20), fill=_mix(_mix((4, 10, 18), akzent, 0.16), (0, 0, 0), min(1, t * 1.05)))
    elif art in ("sonnenuntergang", "ozean"):
        st = (((20, 14, 50), 0), ((120, 34, 84), 0.45), ((226, 96, 60), 0.72), ((60, 20, 50), 1)) if art == "sonnenuntergang" else \
             (((2, 16, 34), 0), ((3, 52, 84), 0.5), ((6, 104, 126), 0.8), ((2, 30, 50), 1))
        for y in range(k):
            t = y / k
            for (c0, t0), (c1, t1) in zip(st, st[1:]):
                if t0 <= t <= t1:
                    d.line((0, y, k, y), fill=_mix((0, 0, 0), _mix(c0, c1, (t - t0) / (t1 - t0)), 0.62))
    elif art == "aurora":
        e = Image.new("RGB", (k, k), (0, 0, 0))
        ed = ImageDraw.Draw(e)
        for i, c in enumerate(((20, 150, 110), (30, 90, 170), (110, 50, 170))):
            pts = [(x, k * (0.24 + 0.13 * i) + 34 * math.sin(x / 62 + i * 1.8)) for x in range(-20, k + 21, 10)]
            ed.line(pts, fill=c, width=54, joint="curve")
        b = e.filter(ImageFilter.GaussianBlur(34))
    elif art == "sterne":
        import random  # noqa: PLC0415
        z = random.Random(7)
        for _ in range(190):
            x, y, h = z.random() * k, z.random() * k, z.randint(50, 210)
            r = 0.6 if h < 170 else 1.2
            d.ellipse((x - r, y - r, x + r, y + r), fill=(h, h, min(255, h + 25)))
    elif art == "ringe":
        for r in range(40, k // 2, 32):
            d.ellipse((k / 2 - r, k / 2 - r, k / 2 + r, k / 2 + r), outline=_mix((0, 0, 0), akzent, 0.2), width=1)
    elif art == "raster":
        for p in range(k // 2 % 30, k, 30):
            d.line((p, 0, p, k), fill=_mix((0, 0, 0), akzent, 0.17))
            d.line((0, p, k, p), fill=_mix((0, 0, 0), akzent, 0.17))
    elif art == "punkte":
        for y in range(k // 2 % 24, k, 24):
            for x in range(k // 2 % 24, k, 24):
                t = 1 - min(1, math.hypot(x - k / 2, y - k / 2) / (k / 2))
                d.ellipse((x - 1.6, y - 1.6, x + 1.6, y + 1.6), fill=_mix((0, 0, 0), akzent, 0.14 + 0.3 * t))
    elif art == "waben":
        r = 26
        for j in range(-1, int(k / (r * 1.5)) + 2):
            for i in range(-1, int(k / (r * 1.732)) + 2):
                x, y = (i + (j % 2) / 2) * r * 1.732, j * r * 1.5
                d.polygon([(x + r * 0.94 * math.sin(math.radians(60 * n)), y + r * 0.94 * math.cos(math.radians(60 * n))) for n in range(6)],
                          outline=_mix((0, 0, 0), akzent, 0.12 + 0.16 * (((i * 7 + j * 13) % 5) / 4)))
    elif art == "wellen":
        for i in range(9):
            pts = [(x, k * (0.52 + 0.055 * i) + 15 * math.sin(x / 46 + i * 0.7)) for x in range(-4, k + 5, 4)]
            d.line(pts, fill=_mix((0, 0, 0), akzent, 0.42 - 0.035 * i), width=2)
    elif art == "strahlen":
        for i in range(0, 360, 10):
            d.pieslice((-60, -60, k + 60, k + 60), i, i + 5, fill=_mix((0, 0, 0), akzent, 0.10))
        b = b.filter(ImageFilter.GaussianBlur(1.2))
    elif art == "nebel":
        import random  # noqa: PLC0415
        z = random.Random(11)
        for _ in range(26):
            x, y, r = z.random() * k, z.random() * k, z.randint(40, 110)
            d.ellipse((x - r, y - r, x + r, y + r), fill=_mix((0, 0, 0), _mix(akzent, (120, 60, 200), z.random()), z.uniform(0.08, 0.34)))
        b = b.filter(ImageFilter.GaussianBlur(38))
    elif art == "matrix":
        import random  # noqa: PLC0415
        z, f = random.Random(5), _font("mono", 15)
        for x in range(8, k, 19):
            y0, n = z.randint(-120, k - 60), z.randint(6, 16)
            for i in range(n):
                d.text((x, y0 + i * 18), z.choice("0123456789ABCDEF"), font=f, fill=_mix((0, 0, 0), akzent, 0.08 + 0.42 * i / n))
    elif art == "kreuz":
        for r, w in ((210, 1), (150, 1), (90, 1)):
            d.ellipse((k / 2 - r, k / 2 - r, k / 2 + r, k / 2 + r), outline=_mix((0, 0, 0), akzent, 0.24), width=w)
        for i in range(0, 360, 15):
            c, s_ = math.cos(math.radians(i)), math.sin(math.radians(i))
            d.line((k / 2 + c * 198, k / 2 + s_ * 198, k / 2 + c * 222, k / 2 + s_ * 222), fill=_mix((0, 0, 0), akzent, 0.4))
    return b.resize((N * S, N * S), Image.BICUBIC)


# ---------------------------------------------------------------- Seite Uhr


def _uhr_schrift(a: dict) -> str:
    st = a.get("uhr_stil") or "duenn"
    if st == "segment":
        return "segment"
    if a.get("schrift") in ("mono", "serif"):
        return a["schrift"]
    return "fett" if st in ("fett", "neon") else "duenn" if st == "duenn" else "normal"


def _bloecke(b: Blatt, d: dict) -> list[tuple[float, object]]:
    """Alle eingeschalteten Bausteine in Reihenfolge: (Höhe, Malfunktion(y Mitte, breite))."""
    a, t, out = b.a, b.jetzt, []
    sk = b.skala

    def farbe(k, std):
        return rgb(a[k]) if a.get(k) else std

    def gr(k):
        return sk * (a.get(k) or 100) / 100

    def zeile(txt, px, f, art=None):
        ar = art or b.art()
        out.append((px * 1.22, lambda y, br: b.schreib(N / 2, y, kuerzen(b, txt, px, br, ar), px, f, ar)))

    for was in a.get("reihenfolge") or ():
        if was == "gruss" and a.get("gruss"):
            zeile(gruss_text(a, t), 27 * gr("gruss_groesse"), farbe("gruss_farbe", b.akzent))
        elif was == "uhr" and a.get("uhr") == "digital":
            g = 128 * (a.get("uhr_groesse") or 100) / 100
            out.append((g * 0.80, lambda y, br, g=g: _digital(b, y, g, br)))
        elif was == "uhr" and a.get("uhr") == "wort":
            g = 40 * (a.get("uhr_groesse") or 100) / 100
            z = umbruch(b, wort_uhr(t), g, 340, b.art(True), 3)
            f = farbe("uhr_farbe", b.text)

            def wort(y, br, z=z, g=g, f=f):
                for i, s in enumerate(z):
                    b.schreib(N / 2, y + (i - (len(z) - 1) / 2) * g * 1.1, s, g, f, b.art(True))
            out.append((g * 1.1 * len(z), wort))
        elif was == "zone" and a.get("zone"):
            try:
                from zoneinfo import ZoneInfo  # noqa: PLC0415
                zt = (t if t.tzinfo else t.astimezone()).astimezone(ZoneInfo(a["zone"]))
                zeile(f"{a.get('zone_name') or a['zone'].split('/')[-1].replace('_', ' ')} {zt:%H:%M}", 24 * sk, farbe("zone_farbe", b.matt))
            except Exception:  # noqa: BLE001
                pass
        elif was == "datum" and a.get("datum"):
            zeile(datum_text(a, t), 28 * gr("datum_groesse"), farbe("datum_farbe", b.matt))
        elif was == "woche" and a.get("woche"):
            f = farbe("woche_farbe", b.akzent)

            def woche(y, br, f=f):
                for i, n in enumerate(("Mo", "Di", "Mi", "Do", "Fr", "Sa", "So")):
                    x = N / 2 + (i - 3) * 38
                    an = i == t.weekday()
                    if an:
                        b.kreis(x, y, 16, f, 70)
                    b.schreib(x, y, n, 20 * sk, f if an else b.matt, b.art(an))
            out.append((34, woche))
        elif was == "countdown" and countdown_text(a, t):
            zeile(countdown_text(a, t), 25 * gr("countdown_groesse"), farbe("countdown_farbe", b.akzent))
        elif was == "wetter" and a.get("wetter") and (d.get("wetter") or {}).get("temp") is not None:
            w, px, f = d["wetter"], 27 * gr("wetter_groesse"), farbe("wetter_farbe", b.text)
            txt = grad(w["temp"], a)
            if a.get("wetter_details") != "kurz" and w.get("desc"):
                txt += f"  {w['desc']}"
            sym = px * 1.35 * (a.get("wetter_symbol_groesse") or 100) / 100

            def wetter(y, br, px=px, f=f, txt=txt, sym=sym, w=w):
                s = kuerzen(b, txt, px, br - sym - 10, b.art())
                x = N / 2 - (b.breite(s, px, b.art()) + sym + 8) / 2
                b.icon(wetter_symbol(w.get("icon")), x + sym / 2, y, sym, b.akzent if not b.nacht else b.text)
                b.schreib(x + sym + 8, y, s, px, f, anker="lm")
            out.append((max(px * 1.2, sym * 0.95), wetter))
            zusatz = []
            if a.get("wetter_details") == "voll":
                zusatz = [f"{grad(w['min'], a)} bis {grad(w['max'], a)}" if w.get("max") is not None and w.get("min") is not None else "",
                          f"Regen {w['rain']} %" if w.get("rain") is not None else "", f"Wind {w['wind']} km/h" if w.get("wind") is not None else ""]
            if a.get("wetter_feuchte") and w.get("hum") is not None:
                zusatz.append(f"Feuchte {w['hum']} %")
            if a.get("wetter_ort") and w.get("place"):
                zusatz.append(str(w["place"]))
            if any(zusatz):
                zeile(" · ".join(x for x in zusatz if x), 20 * gr("wetter_groesse"), b.matt)
        elif was == "mond" and a.get("mond"):
            ph, name = mond_phase(t)
            f = farbe("mond_farbe", b.text)

            def mond(y, br, ph=ph, name=name, f=f):
                x = N / 2 - (b.breite(name, 22 * sk, b.art()) + 34) / 2 + 12
                b.mond(x, y, 12, ph, f)
                b.schreib(x + 22, y, name, 22 * sk, b.matt, anker="lm")
            out.append((30, mond))
        elif was == "ha" and a.get("ha") and d.get("ha"):
            px, f = 23 * gr("ha_groesse"), farbe("ha_farbe", b.text)
            for i in range(0, min(6, len(d["ha"])), 2):
                paar = d["ha"][i:i + 2]
                zeile("   ".join((f"{x['name']} " if a.get("ha_namen", True) else "") + str(x["wert"]) for x in paar), px, f)
        elif was == "termine" and a.get("termine"):
            px, f = 23 * gr("termine_groesse"), farbe("termine_farbe", b.text)
            for e in (d.get("termine") or [])[:a.get("termine_anzahl") or 3]:
                if e.get("allday") and not a.get("termine_ganztags", True):
                    continue

                def termin(y, br, e=e, px=px, f=f):
                    z, titel = termin_zeit(e, t, a), str(e.get("title") or "")[:a.get("termine_zeichen") or 40]
                    zb = b.breite(z + "  ", px, b.art(True))
                    ti = kuerzen(b, titel, px, br - zb, b.art())
                    x = N / 2 - (zb + b.breite(ti, px, b.art())) / 2
                    b.schreib(x, y, z, px, b.akzent, b.art(True), "lm")
                    b.schreib(x + zb, y, ti, px, f, anker="lm")
                out.append((px * 1.2, termin))
        elif was == "aufgaben" and a.get("aufgaben"):
            px, f = 23 * gr("aufgaben_groesse"), farbe("aufgaben_farbe", b.text)
            for s in (d.get("aufgaben") or [])[:a.get("aufgaben_anzahl") or 3]:
                zeile("·  " + str(s), px, f)
        elif was == "text" and a.get("text"):
            zeile(a["text"], 25 * gr("text_groesse"), farbe("text_baustein_farbe", b.text))
        elif was == "jahr" and a.get("jahr"):
            tag, ganz = t.timetuple().tm_yday, 366 if (t.year % 4 == 0 and t.year % 100) or t.year % 400 == 0 else 365
            f = farbe("jahr_farbe", b.akzent)

            def jahr(y, br, p=tag / ganz, f=f):
                b.schreib(N / 2, y - 8, f"Tag {tag} von {ganz}", 20 * sk, b.matt)
                b.kasten(N / 2 - 100, y + 9, 200, 5, 2.5, b.matt, 60)
                b.kasten(N / 2 - 100, y + 9, max(5, 200 * p), 5, 2.5, f)
            out.append((36, jahr))
        elif was == "meldung" and a.get("meldungen") and a.get("popups", True) and d.get("meldung"):
            px, f = 22 * sk, farbe("meldung_farbe", b.akzent)
            zz = umbruch(b, d["meldung"], px, 330, b.art(), a.get("meldung_zeilen") or 2)

            def popup(y, br, zz=zz, px=px, f=f):  # antippen = Meldung mit ihren Aktionen öffnen
                h = px * 1.3
                for i, s in enumerate(zz):
                    b.schreib(N / 2, y + (i - (len(zz) - 1) / 2) * h, s, px, f, b.art())
                b.tipp(N / 2 - 165, y - len(zz) * h / 2 - 5, 330, len(zz) * h + 10, "auf:meldungen" + (f":{d['meldung_id']}" if d.get("meldung_id") else ""))
            out.append((len(zz) * px * 1.3 + 4, popup))
        elif was == "kreis" and a.get("kreis"):
            g = 26 * (a.get("kreis_groesse") or 100) / 100
            out.append((g * 2 + 8, lambda y, br, g=g: _kreis(b, N / 2, y, g)))
    return out


def _kreis(b: Blatt, x: float, y: float, r: float):
    """Der Jarvis-Kreis. Antippen = sprechen."""
    f = rgb(b.a["kreis_farbe"]) if b.a.get("kreis_farbe") and not b.nacht else b.akzent
    stil = b.a.get("kreis_stil") or "punkt"
    if b.a.get("kreis_leuchten", True):
        for i in range(8):
            b.kreis(x, y, r * (1.0 - i * 0.05), f, 10)
    if stil == "ring":
        b.kreis(x, y, r * 0.8, None, rand=f, dicke=3)
    elif stil == "welle":
        for i, h in enumerate((0.35, 0.7, 1.0, 0.6, 0.9, 0.45)):
            xx = x + (i - 2.5) * r * 0.3
            b.linie(xx, y - r * 0.6 * h, xx, y + r * 0.6 * h, max(2, r * 0.13), f)
    else:
        kern = 0.62 if stil == "kern" else 0.36
        b.kreis(x, y, r * 0.82, None, rand=_mix((0, 0, 0), f, 0.55), dicke=1.6)
        b.kreis(x, y, r * kern, f)
        b.kreis(x, y, r * kern * 0.5, (255, 255, 255), 150)
    b.tipp(x - max(r, 34), y - max(r, 34), max(r, 34) * 2, max(r, 34) * 2, "sprechen")


def _digital(b: Blatt, y: float, g: float, br: float, xm: float | None = None) -> tuple[float, float]:
    """xm = Mitte, wenn die Uhr nicht in der Mitte des Displays steht. Gibt Breite und Ziffernhöhe zurück."""
    a, t = b.a, b.jetzt
    h = t.hour % 12 or 12 if a.get("uhr_12h") else t.hour
    txt = f"{h:02d}:{t.minute:02d}" if a.get("uhr_fuehrende_null", True) and not a.get("uhr_12h") else f"{h}:{t.minute:02d}"
    art, f = _uhr_schrift(a), rgb(a["uhr_farbe"]) if a.get("uhr_farbe") and not b.nacht else b.text
    if art == "segment":
        g *= 0.72
    elif art in ("mono", "serif"):
        g *= 0.8
    ab = (a.get("uhr_abstand") or 0) / 100 * g
    ziffer = max(b.breite(c, g, art) for c in "0123456789")  # gleich breite Ziffern: die Uhr springt nicht
    weit = [ziffer if c.isdigit() else b.breite(c, g, art) for c in txt]
    breit = sum(weit) + ab * (len(txt) - 1)
    platz = min(br + 24, sehne(y) + 10) if xm is None else br
    xm = N / 2 if xm is None else xm
    if breit > platz:
        k = platz / breit
        g, ab, weit, breit = g * k, ab * k, [w * k for w in weit], platz
    # Mitte der Ziffernhöhe auf y legen
    box = _font(art, g * S).getbbox("0", anchor="ls")
    grund = y - (box[1] + box[3]) / 2 / S
    neon, umriss = a.get("uhr_stil") == "neon" or a.get("uhr_schatten"), a.get("uhr_stil") == "umriss"
    if neon and not b.nacht:
        from PIL import Image, ImageDraw, ImageFilter  # noqa: PLC0415
        gl = Image.new("L", b.b.size, 0)
        gd, x = ImageDraw.Draw(gl), xm - breit / 2
        for c, w in zip(txt, weit):
            gd.text(((x + w / 2) * S, grund * S), c, font=_font(art, g * S), fill=210, anchor="ms")
            x += w + ab
        b.b.paste(b.akzent, (0, 0), gl.filter(ImageFilter.GaussianBlur(11 * S)))
    x = xm - breit / 2
    for i, (c, w) in enumerate(zip(txt, weit)):
        fc = _mix(f, b.akzent, i / (len(txt) - 1)) if a.get("uhr_verlauf") and not b.nacht else f
        if a.get("uhr_stil") == "zweifarbig" and not b.nacht and i > txt.index(":"):
            fc = b.akzent
        if umriss:
            b.d.text(((x + w / 2) * S, grund * S), c, font=_font(art, g * S), fill=(0, 0, 0, 0), anchor="ms", stroke_width=int(1.6 * S), stroke_fill=fc)
            b.d.text(((x + w / 2) * S, grund * S), c, font=_font(art, g * S), fill=(0, 0, 0, 255), anchor="ms")
        else:
            b.schreib(x + w / 2, grund, c, g, fc, art, "ms")
        x += w + ab
    return breit, g


def _analog(b: Blatt, d: dict):
    a, t, m = b.a, b.jetzt, N / 2
    zf = rgb(a["analog_ziffern_farbe"]) if a.get("analog_ziffern_farbe") and not b.nacht else b.text
    stil, r = a.get("analog_stil") or "striche", 214.0
    if a.get("analog_rahmen"):
        b.kreis(m, m, r + 5, None, rand=b.matt, dicke=1.5)

    def pol(w, rr):
        return m + math.sin(math.radians(w)) * rr, m - math.cos(math.radians(w)) * rr
    if stil == "striche":
        for i in range(60):
            gross = i % 5 == 0
            b.linie(*pol(i * 6, r - (22 if i % 15 == 0 else 15 if gross else 6)), *pol(i * 6, r - 2), 4 if gross else 1.6, zf if gross else b.matt)
    elif stil in ("zahlen", "roemisch"):
        rom = ("XII", "I", "II", "III", "IV", "V", "VI", "VII", "VIII", "IX", "X", "XI")
        for i in range(12):
            b.schreib(*pol(i * 30, r - 24), rom[i] if stil == "roemisch" else str(i or 12), 38 if stil == "zahlen" else 30, zf, b.art(True))
    elif stil == "punkte":
        for i in range(12):
            b.kreis(*pol(i * 30, r - 10), 7 if i % 3 == 0 else 4, zf)
    elif stil == "viertel":
        for i, n in ((0, "12"), (3, "3"), (6, "6"), (9, "9")):
            b.schreib(*pol(i * 30, r - 30), n, 54, zf, b.art())
        for i in range(12):
            if i % 3:
                b.linie(*pol(i * 30, r - 16), *pol(i * 30, r - 2), 3, b.matt)
    elif stil == "taucher":
        for i in range(60):
            if i % 5:
                b.linie(*pol(i * 6, r - 5), *pol(i * 6, r - 1), 1.6, b.matt)
        for i in range(12):
            if i == 0:
                b.linie(*pol(-3, r - 26), *pol(-3, r - 6), 7, b.akzent)
                b.linie(*pol(3, r - 26), *pol(3, r - 6), 7, b.akzent)
            elif i % 3 == 0:
                b.linie(*pol(i * 30, r - 28), *pol(i * 30, r - 6), 11, zf)
            else:
                b.kreis(*pol(i * 30, r - 16), 9, zf)
    elif stil == "bunt":
        import colorsys  # noqa: PLC0415
        for i in range(60):
            c = zf if b.nacht else tuple(int(v * 255) for v in colorsys.hsv_to_rgb(i / 60, 0.65, 1))
            b.linie(*pol(i * 6, r - (20 if i % 5 == 0 else 9)), *pol(i * 6, r - 2), 4.5 if i % 5 == 0 else 2.2, c)
    if not (b.nacht and a.get("nacht_nur_uhr")):  # Datum oben, Wetter unten im Zifferblatt
        if a.get("datum"):
            b.schreib(m, m - 82, datum_text({**a, "datum_format": "kurz" if (a.get("datum_format") or "lang") == "lang" else a["datum_format"]}, t), 24 * b.skala, b.matt)
        w = d.get("wetter") or {}
        if a.get("wetter") and w.get("temp") is not None:
            b.icon(wetter_symbol(w.get("icon")), m - 26, m + 84, 34, b.akzent)
            b.schreib(m + 16, m + 84, grad(w["temp"], a), 28 * b.skala, b.text)
        if a.get("kreis"):
            _kreis(b, m, m + 134, 17 * (a.get("kreis_groesse") or 100) / 100)
    if a.get("analog_datum"):
        b.kasten(m + 88, m - 18, 44, 36, 7, b.matt, 60)
        b.schreib(m + 110, m, str(t.day), 25, zf, b.art(True))
    f = rgb(a["zeiger_farbe"]) if a.get("zeiger_farbe") and not b.nacht else b.text
    k = {"schmal": 0.6, "breit": 1.7}.get(a.get("zeiger_stil"), 1.0)
    b.linie(*pol((t.hour % 12) * 30 + t.minute / 2 + 180, 14), *pol((t.hour % 12) * 30 + t.minute / 2, 112), 11 * k, f)
    b.linie(*pol(t.minute * 6 + 180, 16), *pol(t.minute * 6, 170), 7 * k, f)
    b.kreis(m, m, 10 * math.sqrt(k), f)
    b.kreis(m, m, 4, b.akzent)


def _klein(b: Blatt, d: dict, y_datum: float | None, y_wetter: float | None):
    """Datum und Wetter klein im Zifferblatt."""
    a, m = b.a, N / 2
    if b.nacht and a.get("nacht_nur_uhr"):
        return
    if a.get("datum") and y_datum is not None:
        b.schreib(m, y_datum, datum_text({**a, "datum_format": "kurz" if (a.get("datum_format") or "lang") == "lang" else a["datum_format"]}, b.jetzt), 25 * b.skala, b.matt)
    w = d.get("wetter") or {}
    if a.get("wetter") and w.get("temp") is not None and y_wetter is not None:
        b.icon(wetter_symbol(w.get("icon")), m - 24, y_wetter, 34, b.akzent)
        b.schreib(m + 18, y_wetter, grad(w["temp"], a), 28 * b.skala)


def _bogen(b: Blatt, r: float, dicke: float, von: float, bis: float, farbe, alpha=255):
    APPS.bogen(b, r, dicke, von, max(bis, von + 0.003), farbe, alpha)


def _uhr_farbe(b: Blatt):
    return rgb(b.a["uhr_farbe"]) if b.a.get("uhr_farbe") and not b.nacht else b.text


def uhr_boegen(b: Blatt, d: dict):
    """Drei Ringe: Tag, Stunde, Minute."""
    t, m = b.jetzt, N / 2
    zwei, drei = (b.akzent, b.akzent) if b.nacht else (_mix(b.akzent, (255, 80, 160), 0.55), _mix(b.akzent, (255, 200, 60), 0.6))
    for r, v, f in ((208, t.minute / 60, b.akzent), (180, (t.hour % 12 + t.minute / 60) / 12, zwei), (152, (t.hour * 60 + t.minute) / 1440, drei)):
        _bogen(b, r, 18, 0, 1, f, 38)
        _bogen(b, r, 18, 0, v, f)
        w = math.radians(v * 360)
        b.kreis(m + math.sin(w) * (r - 9), m - math.cos(w) * (r - 9), 9, f)
        b.kreis(m, m - r + 9, 9, f)
    _digital(b, m, 84 * (b.a.get("uhr_groesse") or 100) / 100, 210)
    _klein(b, d, m - 66, m + 66)


def uhr_orbit(b: Blatt, d: dict):
    """Stunde und Minute kreisen als Planeten."""
    t, m = b.jetzt, N / 2
    for r, v, px, txt, f in ((188, t.minute / 60, 27, f"{t.minute:02d}", b.akzent), (116, (t.hour % 12 + t.minute / 60) / 12, 34, str(t.hour), _uhr_farbe(b))):
        b.kreis(m, m, r, None, rand=_mix((0, 0, 0), f, 0.35), dicke=1.2)
        _bogen(b, r + 1.5, 3, max(0, v - 0.16), v, f, 190)
        w = math.radians(v * 360)
        x, y = m + math.sin(w) * r, m - math.cos(w) * r
        b.kreis(x, y, px + 7, f, 50)
        b.kreis(x, y, px, f)
        b.schreib(x, y - 1, txt, px * 1.25, (4, 12, 20), b.art(True))
    _kreis(b, m, m, 40)


def uhr_binaer(b: Blatt, d: dict):
    """Binäruhr: jede Spalte eine Ziffer, von oben 8, 4, 2, 1."""
    t, m = b.jetzt, N / 2
    for i, c in enumerate(f"{t.hour:02d}{t.minute:02d}"):
        x = m + (-126, -54, 54, 126)[i]
        for j, w in enumerate((8, 4, 2, 1)):
            if (i == 0 and w > 2) or (i == 2 and w > 4):
                continue
            y, an = m - 88 + j * 60, int(c) & w
            if an:
                b.kreis(x, y, 27, b.akzent, 60)
            b.kreis(x, y, 21, b.akzent if an else _mix((0, 0, 0), b.akzent, 0.2))
        b.schreib(x, m + 142, c, 28 * b.skala, b.matt)
    _klein(b, d, m - 150, m + 184)


def uhr_hud(b: Blatt, d: dict):
    """Wie der Reaktor im Jarvis-HUD: Segmente, Skala, Uhrzeit in der Mitte."""
    t, m, a = b.jetzt, N / 2, b.a
    ak, dunkel = b.akzent, _mix((0, 0, 0), b.akzent, 0.45)
    for i in range(120):
        an = i / 120 <= t.minute / 60
        w = math.radians(i * 3)
        r0 = 200 if i % 10 == 0 else 208
        b.linie(m + math.sin(w) * r0, m - math.cos(w) * r0, m + math.sin(w) * 218, m - math.cos(w) * 218, 2.2, ak if an else dunkel, 255 if an else 150)
    for i in range(12):
        an = i < (t.hour % 12 or 12)
        _bogen(b, 190, 14 if an else 5, i / 12 + 0.008, (i + 1) / 12 - 0.008, ak, 235 if an else 90)
    for von in (0.04, 0.54):
        _bogen(b, 166, 2.5, von, von + 0.42, dunkel)
    for von in (0.13, 0.46, 0.79):
        _bogen(b, 156, 6, von, von + 0.08, ak, 170)
    _digital(b, m - 4, 112 * (a.get("uhr_groesse") or 100) / 100, 262)
    b.schreib(m, m - 86, "J.A.R.V.I.S.", 21 * b.skala, ak, b.art(True))
    _klein(b, d, m + 62, m + 100)


def uhr_stapel(b: Blatt, d: dict):
    """Stunden groß über Minuten."""
    t, m, a = b.jetzt, N / 2, b.a
    g = 205 * (a.get("uhr_groesse") or 100) / 100
    g, art = min(g, 250), _uhr_schrift(a)
    if art in ("segment", "mono", "serif"):
        g *= 0.76
    box = _font(art, g * S).getbbox("0", anchor="ls")
    h = (box[3] - box[1]) / S
    std = t.hour % 12 or 12 if a.get("uhr_12h") else t.hour
    for y, z, f in ((m - h / 2 - 9, f"{std:02d}", _uhr_farbe(b)), (m + h / 2 + 9, f"{t.minute:02d}", b.akzent)):
        b.schreib(m, y - (box[1] + box[3]) / 2 / S, z, g, f, art, "ms")
    if a.get("datum") and not (b.nacht and a.get("nacht_nur_uhr")):
        b.schreib(m, 40, datum_text({**a, "datum_format": "kurz"}, t), 22 * b.skala, b.matt)
        w = d.get("wetter") or {}
        if a.get("wetter") and w.get("temp") is not None:
            b.schreib(m, 426, grad(w["temp"], a), 25 * b.skala, b.matt)


UHREN = {"boegen": uhr_boegen, "orbit": uhr_orbit, "binaer": uhr_binaer, "hud": uhr_hud, "stapel": uhr_stapel}


def seite_uhr(a: dict, d: dict, t: dt.datetime, x: dict | None = None, seiten=("uhr",)) -> Blatt:
    nacht = ist_nacht(a, t)
    if a.get("eigen_an"):  # selbst gestaltet, mit eigenem Aussehen
        a = {**a, **(a.get("eigen_look") or {})}
        b = Blatt(a, t, nacht)
        if not (nacht and a.get("nacht_schwarz")):
            if not nacht:
                b.wand()
            START.malen(b, d, x, seiten, bool((x or {}).get("probe")))
        return b
    if nacht:
        a = {**a, "uhr_groesse": a.get("nacht_uhr_groesse") or a.get("uhr_groesse")}
    b = Blatt(a, t, nacht)
    if nacht and a.get("nacht_schwarz"):
        return b
    if not nacht:
        b.wand()
    if a.get("uhr") in UHREN:
        UHREN[a["uhr"]](b, d)
        return b
    if a.get("uhr") == "analog":
        _analog(b, d)
        return b
    if nacht and a.get("nacht_nur_uhr"):
        b.a = a = {**a, "reihenfolge": ["uhr"], "uhr": "digital" if a.get("uhr") == "aus" else a.get("uhr")}
    bl = _bloecke(b, d)
    luft = 9 * (a.get("abstand") if a.get("abstand") is not None else 100) / 100
    while len(bl) > 1 and sum(h for h, _ in bl) + luft * (len(bl) - 1) > 408:
        if luft > 3:
            luft = 3
        else:
            bl.pop(-2 if a.get("kreis") and len(bl) > 2 else -1)  # was nicht passt, fällt unten weg (der Kreis bleibt)
    hoehe = sum(h for h, _ in bl) + luft * (len(bl) - 1)
    y = N / 2 - hoehe / 2
    for h, malen in bl:
        mitte = y + h / 2
        br = min(sehne(y, 20), sehne(y + h, 20)) * (a.get("breite") or 76) / 80
        malen(mitte, max(90, br))
        y += h + luft
    return b


# ---------------------------------------------------------------- die anderen Seiten


def _kopf(b: Blatt, titel: str, seite: str, seiten: list[str]):
    APPS.grund(b)
    b.schreib(N / 2, 40, titel, 26, b.akzent, b.art(True))
    n = len(seiten)
    for i, s in enumerate(seiten):  # Punkte unten: wo bin ich
        b.kreis(N / 2 + (i - (n - 1) / 2) * 15, 447, 4 if s == seite else 2.6, b.akzent if s == seite else b.matt)


def seite_wetter(a: dict, d: dict, t: dt.datetime, seiten: list[str]) -> Blatt:
    b, w, m = Blatt(a, t), d.get("wetter") or {}, N / 2
    _kopf(b, w.get("place") or "Wetter", "wetter", seiten)
    if w.get("temp") is None:
        b.schreib(m, m - 14, "Kein Wetter da.", 30)
        b.schreib(m, m + 24, "Ort in Jarvis einstellen", 24, b.matt)
        return b
    b.icon(wetter_symbol(w.get("icon")), m - 82, 146, 116, b.akzent)
    b.schreib(m + 62, 144, grad(w["temp"], a), 112, art="normal")
    b.schreib(m, 228, kuerzen(b, w.get("desc") or "", 32, 380, b.art(True)), 32, art=b.art(True))
    felder = [("Gefühlt", grad(w.get("feel"), a) if w.get("feel") is not None else ""),
              ("Heute", f"{grad(w['min'], a)} / {grad(w['max'], a)}" if w.get("max") is not None and w.get("min") is not None else ""),
              ("Regen", f"{w['rain']} %" if w.get("rain") is not None else ""), ("Wind", f"{w['wind']} km/h" if w.get("wind") is not None else ""),
              ("Feuchte", f"{w['hum']} %" if w.get("hum") is not None else "")]
    felder = [f for f in felder if f[1]][:4]
    for i, (n, v) in enumerate(felder):
        x, y = m + (-88 if i % 2 == 0 else 88), 296 + (i // 2) * 72
        if i == len(felder) - 1 and i % 2 == 0:
            x = m
        b.karte(x - 80, y - 31, 160, 62, 16)
        b.schreib(x, y - 13, n, 19, b.matt)
        b.schreib(x, y + 11, v, 27, art=b.art(True))
    b.tipp(60, 80, 346, 340, "sag:wetter")
    return b


def seite_heute(a: dict, d: dict, t: dt.datetime, seiten: list[str]) -> Blatt:
    b, m = Blatt(a, t), N / 2
    _kopf(b, f"{TAGE[t.weekday()]}, {t.day}. {MONATE[t.month - 1]}", "heute", seiten)
    y = 88.0
    ter, auf = (d.get("termine") or [])[:5], (d.get("aufgaben") or [])
    platz_auf = min(3, len(auf))
    ter = ter[:5 if not platz_auf else max(2, 6 - platz_auf - 1)]

    def ueber(s):
        nonlocal y
        b.schreib(m, y, s, 20, b.matt, b.art(True))
        y += 30
    ueber("TERMINE")
    if not ter:
        b.schreib(m, y, "Nichts geplant", 26, b.text)
        y += 36
    for e in ter:
        br = sehne(y + 14, 26)
        x = m - min(br, 384) / 2
        z = termin_zeit(e, t, a)
        b.schreib(x, y, z, 24, b.akzent, b.art(True), "lm")
        zb = max(88.0, b.breite(z, 24, b.art(True)) + 14)
        b.schreib(x + zb, y, kuerzen(b, e.get("title") or "", 25, min(br, 384) - zb, b.art()), 25, anker="lm")
        y += 37
    if auf:
        y += 8
        ueber(f"AUFGABEN ({len(auf)})")
        for s in auf[:platz_auf]:
            if y > 415:
                break
            br = min(sehne(y + 14, 26), 384)
            x = m - br / 2
            b.kreis(x + 8, y, 5.5, None, rand=b.akzent, dicke=1.8)
            b.schreib(x + 24, y, kuerzen(b, s, 25, br - 24, b.art()), 25, anker="lm")
            y += 37
    b.tipp(50, 70, 366, 350, "sag:ueberblick")
    return b


def ha_an(x: dict) -> bool:
    return str(x.get("roh") or x.get("wert") or "").split(" ")[0] in ("on", "open", "playing", "home", "opening")


def seite_zuhause(a: dict, d: dict, t: dt.datetime, seiten: list[str]) -> Blatt:
    b, m = Blatt(a, t), N / 2
    _kopf(b, "Zuhause", "zuhause", seiten)
    werte = (d.get("ha") or [])[:6]
    if not werte:
        for i, s in enumerate(umbruch(b, "In Jarvis unter Geräte, Rundes Display, Aussehen die HA-Werte wählen", 25, 330, b.art(), 4)):
            b.schreib(m, 190 + i * 32, s, 25, b.matt)
        return b
    reihen = [werte[i:i + 2] for i in range(0, len(werte), 2)]
    y0 = m + 10 - (len(reihen) - 1) * 56
    for r, reihe in enumerate(reihen):
        y = y0 + r * 112
        w = min(172, (min(sehne(y - 50, 12), sehne(y + 50, 12)) - 12) / 2)
        for i, x in enumerate(reihe):
            cx = m if len(reihe) == 1 else m + (i * 2 - 1) * (w / 2 + 6)
            dom, an = str(x.get("id")).split(".")[0], ha_an(x)
            schalt = dom in SCHALTBAR
            b.karte(cx - w / 2, y - 50, w, 100, 22, schalt and an)
            ic = {"light": "bulb", "switch": "plug", "media_player": "speaker"}.get(dom, "power" if schalt else "gear")
            if schalt:
                b.icon(ic, cx, y - 24, 32, b.text if an else b.matt)
                b.schreib(cx, y + 8, kuerzen(b, x.get("name"), 21, w - 16, b.art()), 21)
                b.schreib(cx, y + 32, "An" if an else "Aus" if str(x.get("roh") or x.get("wert")) in ("off", "closed", "idle", "paused") else str(x.get("wert")), 19,
                          b.akzent if an else b.matt, b.art(True))
                b.tipp(cx - w / 2, y - 50, w, 100, "ha:" + str(x["id"]))
            else:
                b.schreib(cx, y - 14, kuerzen(b, x.get("wert"), 32, w - 12, b.art(True)), 32, art=b.art(True))
                b.schreib(cx, y + 22, kuerzen(b, x.get("name"), 20, w - 16, b.art()), 20, b.matt)
    return b


MENUE_KNOEPFE = ("mikro", "sprechen", "schreiben", "dnd", "stumm", "wlan", "wetter", "heute", "zuhause", *APPS.SEITEN_NAMEN)


def seite_menue(a: dict, d: dict, t: dt.datetime, z: dict, wisch=("uhr", "wetter", "heute")) -> Blatt:
    b, m = Blatt(a, t), N / 2
    APPS.grund(b)
    rot = rgb("#ff5a4f")
    knoepfe = [k for k in a.get("menue_knoepfe") or ("mikro", "sprechen", "dnd", "timer", "apps", "musik") if k in MENUE_KNOEPFE][:6]
    reihen = [knoepfe[:3], knoepfe[3:]] if len(knoepfe) > 3 else [knoepfe]
    for r, reihe in enumerate(reihen):
        for i, k in enumerate(reihe):
            dx = (i - (len(reihe) - 1) / 2) * 104
            x, y = m + dx, (72 if r == 0 else 200) + (14 if abs(dx) > 60 else 0) + (50 if len(reihen) == 1 else 0)
            ic, name, was, an = APPS.SYMBOL.get(k, "gear"), APPS.KURZ.get(k, SEITEN_NAMEN.get(k, k)), "seite:" + k if k in wisch else "auf:" + k, False
            if k == "mikro":
                ic, name, was, an = "mic", "Mikro aus" if z.get("mikro_aus") else "Mikro an", "mikro", bool(z.get("mikro_aus"))
            elif k == "sprechen":
                ic, name, was = "chat", "Sprechen", "sprechen"
            elif k in ("schreiben", "wlan"):
                ic, name, was = ("note", "Schreiben", AKTIONEN[k]) if k == "schreiben" else ("globe", "WLANs", AKTIONEN[k])
            elif k == "dnd":
                ic, name, was, an = "mond", "Nicht stören", "dnd", bool(z.get("dnd"))
            elif k == "stumm":
                ic, name, was, an = "mute", "Stumm", "x:geraet:stumm", not z.get("laut", 50)
            b.rund(x, y, 41, rot if k in ("mikro", "stumm") else b.akzent, an)
            b.icon(ic, x, y, 40, (4, 12, 20) if an else b.text)
            b.schreib(x, y + 55, name, 19, b.matt)
            b.tipp(x - 48, y - 45, 96, 112, was)
            if k == "mikro" and an:
                b.linie(x - 15, y - 15, x + 15, y + 15, 3.5, (4, 12, 20))

    def regler(y, w, ic, wert, was, schritt):
        x = m - w / 2
        b.kasten(x, y - 27, w, 54, 27, b.text, 26)
        b.kasten(x, y - 27, max(54, w * wert / 100), 54, 27, b.akzent, 90)
        b.schreib(x + 27, y - 2, "–", 38, art="fett")
        b.schreib(x + w - 27, y - 2, "+", 36, art="fett")
        b.icon(ic, m - 26, y, 30)
        b.schreib(m + 20, y, f"{wert}", 26, art=b.art(True))
        b.tipp(x - 14, y - 32, w / 2 + 14, 64, f"{was}:-{schritt}")
        b.tipp(m, y - 32, w / 2 + 14, 64, f"{was}:+{schritt}")
    regler(326, 340, "speaker", int(z.get("laut", 50)), "laut", 10)
    regler(394, 250, "sun", int(z.get("hell", 80)), "hell", 10)
    return b


def seite_antwort(a: dict, t: dt.datetime, frage: str, text: str) -> Blatt:
    b, m = Blatt(a, t), N / 2
    b.b.paste(_hintergrund("verlauf", b.akzent, (0, 0, 0)))
    if frage:
        b.schreib(m, 62, kuerzen(b, "„" + frage + "“", 22, 270, b.art()), 22, b.matt)
    for px in (38, 34, 30, 27, 24, 21):  # so groß wie möglich
        lh = px * 1.18
        maxz = int(320 / lh)
        for n in range(1, maxz + 1):
            y0 = m + 14 - (n - 1) * lh / 2
            z = umbruch(b, text, px, lambda i, y0=y0, lh=lh: min(sehne(y0 + i * lh - lh / 2, 30), sehne(y0 + i * lh + lh / 2, 30)), b.art(), n)
            if z and not z[-1].endswith("…"):
                break
        else:
            continue
        break
    for i, s in enumerate(z):
        b.schreib(m, y0 + i * lh, s, px)
    return b


def blatt(seite: str, a: dict, d: dict, t: dt.datetime, z: dict | None = None, extra: dict | None = None, seiten: list[str] | None = None) -> Blatt:
    """Eine Seite malen. extra = Daten der Seite (Antwort, Timer, Musik …), seiten = was am Gerät nebeneinander liegt."""
    z, seiten, x = z or {}, seiten or seiten_liste(a), extra or {}
    if seite in APPS.MALEN:
        return APPS.blatt(seite, a, t, {**APPS.beispiel(t, a), "wisch": seiten, "apps": apps_liste(a), "z": {**STD_ZUSTAND, **z}, **x})
    return (seite_wetter(a, d, t, seiten) if seite == "wetter" else seite_heute(a, d, t, seiten) if seite == "heute" else seite_zuhause(a, d, t, seiten)
            if seite == "zuhause" else seite_menue(a, d, t, z, seiten) if seite == "menue" else seite_antwort(a, t, x.get("frage", ""), x.get("text", ""))
            if seite.startswith("antwort") else seite_uhr(a, d, t, x, seiten))


def malen(seite: str, a: dict, d: dict, t: dt.datetime, z: dict | None = None, extra: dict | None = None) -> tuple[object, list]:
    """Eine Seite als Bild (466 x 466) + Tippflächen."""
    b = blatt(seite, a, d, t, z, extra)
    return b.fertig(), b.flaechen


def seiten_liste(a: dict, hoechstens: int = 8) -> list[str]:
    """Die Seiten, zwischen denen man wischt: Uhr und dann die gewählten (Zuhause nur mit HA-Werten)."""
    s = a.get("seiten") if a.get("seiten") is not None else ["wetter", "heute", "zuhause"]
    return ["uhr"] + [k for k in s if k in WISCHBAR and (k != "zuhause" or a.get("ha"))][:hoechstens]


def apps_liste(a: dict) -> list[str]:
    return [s for s in a.get("apps") or ("timer", "wecker", "musik", "licht", "wetter", "heute") if s in APPS.SYMBOL and s != "apps"]


# ---------------------------------------------------------------- Bilder für das Gerät: RGB565, gepackt
BILDER: "OrderedDict[str, bytes]" = OrderedDict()


def schieben(bild, t: dt.datetime):
    """Das Bild alle 10 Minuten um ein paar Punkte versetzen."""
    from PIL import Image  # noqa: PLC0415
    aus = Image.new(bild.mode, bild.size)
    aus.paste(bild, ((0, 0), (3, 2), (4, -2), (0, -4), (-4, -2), (-3, 3))[t.minute // 10])
    return aus


def packen(bild, drehung: int = 0) -> str:
    """Bild ins Geräte-Format bringen und ablegen. Gibt den Namen (Prüfsumme) zurück."""
    if drehung:
        bild = bild.rotate(-drehung)
    roh = rgb565(bild)
    v = hashlib.sha1(roh).hexdigest()[:14]
    if v not in BILDER:
        BILDER[v] = zlib.compress(roh, 5)
        while len(BILDER) > 80:
            BILDER.popitem(last=False)
    BILDER.move_to_end(v)
    return v


def rgb565(bild) -> bytes:
    try:
        import numpy as np  # noqa: PLC0415
        p = np.asarray(bild.convert("RGB"), dtype=np.uint16)
        return (((p[..., 0] >> 3) << 11) | ((p[..., 1] >> 2) << 5) | (p[..., 2] >> 3)).astype("<u2").tobytes()
    except ImportError:
        r = bild.convert("RGB").tobytes()
        aus = bytearray(len(r) // 3 * 2)
        for i in range(0, len(r), 3):
            w = ((r[i] >> 3) << 11) | ((r[i + 1] >> 2) << 5) | (r[i + 2] >> 3)
            aus[i // 3 * 2], aus[i // 3 * 2 + 1] = w & 255, w >> 8
        return bytes(aus)


# ---------------------------------------------------------------- Geräte
STD_ZUSTAND = {"laut": 60, "hell": 80, "mikro_aus": False, "dnd": False, "wachwort": True, "drehung": 0}
GERAETE: dict[str, "Geraet"] = {}
_geladen = [False]
MALER = ThreadPoolExecutor(2, thread_name_prefix="rund-maler")  # eigene Fäden: Die allgemeinen sind oft mit wartenden Netz-Anfragen belegt
_daten_cache: dict = {"t": 0.0, "d": {}, "ab": 0.0}  # t = von wann, ab = was davor geholt wurde, gilt nicht mehr
_daten_schloss = asyncio.Lock()


async def daten(frisch: bool = False, warten: bool = True) -> dict:
    """Wetter, Termine, HA … Holen kann Sekunden dauern. warten=False: sofort nehmen, was da ist (fürs Tippen und für Antworten)."""
    if not warten and _daten_cache["d"]:
        return _daten_cache["d"]
    seit = time.time()
    if frisch or seit - _daten_cache["t"] > 40:
        async with _daten_schloss:
            if _daten_cache["t"] < seit and (frisch or seit - _daten_cache["t"] > 40):  # sonst hat es gerade jemand anders geholt
                beginn = time.time()
                try:
                    d = await DATEN() if DATEN else {}
                    _daten_cache.update(d=d, t=beginn if beginn >= _daten_cache["ab"] else 0.0)
                except Exception as exc:  # noqa: BLE001
                    LOG(f"Rundes Display: Daten fehlen ({exc})")
                    _daten_cache["t"] = time.time() - 30
    return _daten_cache["d"]


def meldung_merken(text: str, kennung: str) -> None:
    """Neueste Meldung für die Uhr merken, ohne die übrigen Daten neu zu holen."""
    _daten_cache["d"] = {**(_daten_cache["d"] or {}), "meldung": text, "meldung_id": kennung}


def vergessen():
    """Beim nächsten Malen die Daten frisch holen."""
    _daten_cache.update(t=0.0, ab=time.time())


SATZ_ENDE = re.compile(r"(?<=[a-zäöüß0-9)\"“][.!?…])(?<!\d\.)\s+(?=[A-ZÄÖÜ0-9„\"])")


def saetze(text: str) -> list[str]:
    """Text in Stücke zum Sprechen: das erste kurz, damit es schnell losgeht, danach etwas längere."""
    aus: list[str] = []
    for s in SATZ_ENDE.split(text.strip()):
        if aus and (len(aus[-1]) < 25 or (len(aus) > 1 and len(aus[-1]) + len(s) < 160)):
            aus[-1] += " " + s
        elif s:
            aus.append(s)
    return aus


def ansicht() -> dict:
    return ANSICHT() if ANSICHT else {}


class Geraet:
    def __init__(self, gid: str, gemerkt: dict):
        self.id = gid
        self.g = gemerkt                     # name, token (Prüfsumme), seit, zustand
        self.z = {**STD_ZUSTAND, **(gemerkt.get("zustand") or {})}
        self.n = int(time.time()) % 1_000_000 * 100  # nach Server-Neustart höher als vorher
        self.nr = self.n
        self.neu = asyncio.Event()
        self.seiten: list[dict] = []
        self.auftraege: list[dict] = []
        self.gesehen = 0.0
        self.info: dict = {}
        self.jobs: "OrderedDict[str, dict]" = OrderedDict()
        self.toene: "OrderedDict[str, object]" = OrderedDict()
        self.antwort: dict | None = None
        self.verlauf: list = []
        self.gemalt = 0.0
        self.gemalt_dreh = int(self.z.get("drehung") or 0)  # Drehung, mit der self.seiten gemalt ist
        self.schloss = asyncio.Lock()
        self.update_ab = 0.0
        self.offen: dict | None = None       # geöffnete Seite: id, arg, t (zuletzt benutzt), gemalt
        self.fest: dict | None = None        # feste Seite neben der Uhr, auf der gerade geblättert wurde: id, arg, t
        self.gesten: dict[str, dict] = {}    # Seite -> wohin Wischen dort blättert (v vor, r rück, z zurück)
        self.beruehrt = 0.0
        self.klingelt: dict | None = None    # Timer oder Wecker, der gerade klingelt
        self.meldung: dict | None = None     # Meldung, die gerade von selbst im Bild ist: id, bis, vor (Seite davor), da (seit wann das Gerät sie hat)
        self.wartet: list[dict] = []         # Meldungen, die noch kommen: finden, text, t
        self.kurz: dict | None = None        # Antwort oder Fokus-Ende, gerade von selbst im Bild: seite, bis, vor
        self.vorher = ("uhr", "")            # letzte Seite, die der Nutzer offen hatte (id, arg)
        self.horcht = 0                      # so viele Takt-Anfragen warten gerade
        self.gemeldet: dict[str, float] = {} # Text -> wann gemeldet (dieselbe Meldung nicht zweimal)
        self.daten_nr = 0                    # zählt jedes Holen von Seiten-Daten: Langsames, Altes überschreibt nie Neueres
        self.gemalt_nr: dict[str, int] = {}
        self.reihe: dict[str, asyncio.Task] = {}  # laufende Ereignisse, je Seite eins nach dem anderen
        self.malt: asyncio.Task | None = None
        self.nochmal = False
        APPS.zustand(self)

    @property
    def name(self) -> str:
        return self.g.get("name") or "Rundes Display"

    def online(self) -> bool:
        return time.time() - self.gesehen < 75

    def merken(self):
        self.g["zustand"] = {k: self.z[k] for k in STD_ZUSTAND}
        sichern()

    def wecken(self):
        self.n += 1
        self.neu.set()

    # -- Sven (30.12.): „entferne das selbständige Seitenwechseln überall“. Die Seite wechselt nur, wenn er wischt, tippt oder es sagt.
    # Meldung, Antwort, Klingeln und Fokus-Ende kommen kurz groß, danach steht wieder die Seite von vorher da.

    def gerade(self) -> tuple[str, str]:
        """Die Seite, zu der es nach etwas Kurzem zurückgeht."""
        for x in (self.klingelt, self.meldung, self.kurz):
            if x:
                return x["vor"]
        s = self.info.get("seite") or "uhr"
        if s in SEITEN:
            self.vorher = (s, self.arg_von(s))
        return self.vorher

    def kurz_zeigen(self, seite: str, sek: float) -> None:
        self.kurz = {"seite": seite, "bis": time.time() + sek, "vor": self.gerade()}

    def nachfragen(self, x: dict | None) -> None:
        """Kurz bevor es zurückgeht: Hat inzwischen jemand weggewischt? Dann bleibt das Display, wo es ist (siehe takt)."""
        if x and x["bis"] and time.time() >= x["bis"] - 2 and not x.get("gefragt"):
            x["gefragt"] = True
            self.wecken()

    async def seite_fragen(self) -> None:
        """Gewischt wird nur am Gerät, der Server erfährt es erst mit dem nächsten Takt. Vor etwas Kurzem kurz nachfragen, wo es steht."""
        if self.horcht:
            self.frisch = asyncio.Event()
            self.wecken()
            try:
                await asyncio.wait_for(self.frisch.wait(), 1.5)
            except asyncio.TimeoutError:
                pass

    def auftrag(self, was: str, **k):
        if was == "zeige":
            self.info["seite"] = k["seite"]
        self.nr += 1
        self.auftraege = [x for x in self.auftraege if time.time() - x["t"] < 60][-10:] + [{"nr": self.nr, "was": was, "t": time.time(), **k}]
        self.wecken()

    def stufe(self) -> int:
        """Was die Firmware kann: 1 = nur Bilder, 2 = malt laufende Zeiten selbst, Gesten und Tasten frei belegbar, 3 = Tastatur und WLAN-Liste,
        4 = alles selbst Gemalte dreht sich mit."""
        return int(self.info.get("k") or 1)

    def live(self) -> bool:
        """Malt das Gerät laufende Zeiten selbst? Bei gedrehtem Bild erst ab Stufe 4, vorher stünden sie quer."""
        return self.stufe() >= (4 if self.z.get("drehung") else 2)

    def wisch(self, a: dict) -> list[str]:
        """Das Gerät hat nur eine feste Zahl Bild-Plätze (alte Firmware 9): Uhr doppelt, Menü, geöffnete Seite, Antwort und einer in Reserve."""
        return seiten_liste(a, 3 if self.stufe() < 2 else max(3, min(8, int(self.info.get("pl") or 9) - 6)))

    async def seite_daten(self, seite: str, arg: str = "") -> dict:
        neu = {}
        if SEITE_DATEN:
            try:
                neu = await asyncio.wait_for(SEITE_DATEN(seite, self, arg), 12) or {}
            except Exception as exc:  # noqa: BLE001
                LOG(f"Rundes Display: Seite {seite} ohne Daten ({type(exc).__name__} {exc})")
        x = {**APPS.zustand(self), "arg": arg, "live": self.live(), "timer": [], "stufe": self.stufe() if self.online() else 3}
        if self.klingelt:
            x["klingel"] = self.klingelt
        return {**x, **neu}

    def _zu_malen(self, a: dict, nur: str) -> tuple[list[str], list[str], list[str]]:
        """Feste Seiten, alle Seiten, und welche davon jetzt neu gemalt werden."""
        if int(self.z.get("drehung") or 0) != self.gemalt_dreh:  # nie gedrehte und ungedrehte Seiten mischen
            nur = ""
        liste = self.wisch(a)
        if self.offen and self.offen["id"] in liste:
            self.offen = None
        seiten = [*liste, "menue"] + (["klingel"] if self.klingelt else [self.offen["id"]] if self.offen else [])
        alt = {e["id"] for e in self.seiten}
        return liste, seiten, [s for s in seiten if not nur or s == nur or s not in alt]

    def _braucht(self, a: dict, nur: str) -> list[tuple]:
        return [(s, self.arg_von(s), (self.klingelt or {}).get("id")) for s in self._zu_malen(a, nur)[2] if s in APPS.MALEN or (s == "uhr" and START.braucht(a, "timer", "akku"))]

    def hier(self, d: dict) -> dict:
        """Dieselben Daten mit dem Wetter von da, wo dieses Display ist. Fehlt es noch, lieber keins als das von einem anderen Ort."""
        return {**d, "wetter": (d.get("wetter_orte") or {}).get(self.id)} if self.g.get("ort") else d

    async def zeichnen(self, frisch: bool = False, nur: str = "", warten: bool = True):
        """Alle Seiten neu malen (nur = bloß diese eine). Die Uhr gleich auch für die nächste Minute, dann springt sie pünktlich um.
        Geholt wird vorher und ohne Schloss: Eine langsame Seite (Kamera, Musik, Kalender) hält so kein Tippen und keine Antwort auf."""
        d = self.hier(await daten(frisch, warten and not nur))
        geholt: dict[tuple, tuple[int, dict]] = {}
        while not await self._malen(d, nur, geholt):
            fehlt = [k for k in self._braucht(ansicht(), nur) if k not in geholt]
            self.daten_nr += 1
            nr = self.daten_nr
            for k, x in zip(fehlt, await asyncio.gather(*[self.seite_daten(k[0], k[1]) for k in fehlt])):
                geholt[k] = (nr, x)

    async def _malen(self, d: dict, nur: str, geholt: dict) -> bool:
        """Malen und übernehmen. False = inzwischen ist eine andere Seite dran, für die noch Daten fehlen."""
        async with self.schloss:
            a = ansicht()
            braucht = self._braucht(a, nur)
            if any(k not in geholt for k in braucht):
                return False
            t = jetzt()
            t0 = t.replace(second=0, microsecond=0)
            z, dreh = dict(self.z), int(self.z.get("drehung") or 0)
            if dreh != self.gemalt_dreh:
                nur = ""
            antwort = self.antwort if self.antwort and (time.time() - self.antwort["t"] < 180 or self.info.get("seite") == self.antwort["id"]) else None
            liste, seiten, malen_ = self._zu_malen(a, nur)
            alt = {e["id"]: e for e in self.seiten}
            extra = {}
            for k in braucht:
                s, (nr, x) = k[0], geholt[k]
                if s in alt and dreh == self.gemalt_dreh and nr < self.gemalt_nr.get(s, 0):
                    malen_.remove(s)  # inzwischen mit neueren Daten gemalt
                    continue
                self.gemalt_nr[s], extra[s] = nr, x

            def ziel(k: str) -> str:
                name, std = {"links": ("wisch_links", "seite"), "rechts": ("wisch_rechts", "vorige"), "hoch": ("wisch_hoch", "apps"), "runter": ("wisch_runter", "menue")}[k]
                w = a.get(name) or std
                if w in ("seite", "vorige"):
                    return liste[(1 if w == "seite" else -1) % len(liste)] if len(liste) > 1 else ""
                return w if w in liste or w == "menue" else self.befehl(w, liste)

            def eintrag(s):
                b = blatt(s, a, d, t0, z, extra.get(s), liste)
                bild = b.fertig()
                if s != "uhr" and s == self.info.get("seite") and a.get("pixel_schutz", True) and time.time() - self.beruehrt > 600:
                    bild = schieben(bild, t0)  # bleibt jetzt beliebig lange stehen: gegen Einbrennen etwas wandern lassen
                e = {"id": s, "v": packen(bild, dreh), "f": b.flaechen, "hoch": "uhr", "runter": "menue"}
                if b.live:
                    e["l"] = b.live
                if s in liste:
                    i = liste.index(s)
                    e["links"], e["rechts"] = liste[(i + 1) % len(liste)], liste[i - 1]
                ges = getattr(b, "gesten", None) or {}
                self.gesten[s] = ges
                if s == "uhr":
                    e.update({k: ziel(k) for k in ("links", "rechts", "hoch", "runter")})
                    n = t0 + dt.timedelta(minutes=1)
                    e["v2"], e["ab2"], e["bis"] = packen(blatt(s, a, d, n, z, extra.get(s), liste).fertig(), dreh), int(n.timestamp()), int(n.timestamp()) + 90
                elif s == "menue":
                    e.pop("runter")
                elif s not in liste and s != "klingel":
                    e["rechts"] = "uhr"
                if self.stufe() >= 2:
                    e.update({k: f"x:{g}:{s}" for g, k in (("v", "hoch"), ("r", "runter"), ("z", "rechts")) if g in ges})
                return e

            def alle():
                out = [eintrag(s) if s in malen_ else {**alt[s]} for s in seiten]
                if antwort and not self.klingelt:
                    if nur and antwort["id"] in alt:
                        out.append(alt[antwort["id"]])
                    else:
                        b = blatt(antwort["id"], a, d, t0, z, antwort)
                        out.append({"id": antwort["id"], "v": packen(b.fertig(), dreh), "f": b.flaechen, "hoch": "uhr", "links": "uhr", "rechts": "uhr", "runter": "menue"})
                return out
            neu = await asyncio.get_running_loop().run_in_executor(MALER, alle)
            if not nur:
                self.gemalt = time.time()
            if self.offen:
                self.offen["gemalt"] = time.time()
            if neu != self.seiten:
                self.seiten, self.gemalt_dreh = neu, dreh
                self.wecken()
            return True

    def nachmalen(self) -> None:
        """Alles neu malen, aber nebenbei. Kommt währenddessen noch etwas dazu, danach genau ein weiteres Mal."""
        self.nochmal = True
        if self.malt and not self.malt.done():
            return

        async def lauf():
            while self.nochmal:
                self.nochmal = False
                try:
                    await self.zeichnen(warten=False)
                except Exception as exc:  # noqa: BLE001
                    LOG(f"Rundes Display {self.name}: nicht gemalt ({exc})")
        self.malt = asyncio.create_task(lauf())

    def befehl(self, was: str, liste: list[str] | None = None) -> str:
        """Eingestellte Aktion als Text, den das Gerät ausführt."""
        liste = liste or self.wisch(ansicht())
        if was in ("seite", "vorige"):
            return "seite:" + liste[(1 if was == "seite" else -1) % len(liste)]
        return "seite:" + was if was in liste and len(was) < 10 else AKTIONEN.get(was, "")

    def arg_von(self, seite: str) -> str:
        return next((o["arg"] for o in (self.offen, self.fest) if o and o["id"] == seite), "")

    def arg_setzen(self, seite: str, arg: str) -> None:
        for o in (self.offen, self.fest):
            if o and o["id"] == seite:
                o["arg"] = arg

    async def oeffnen(self, seite: str, arg: str = "", zeigen: bool = True, von_selbst: bool = False) -> None:
        """Eine Seite malen und am Gerät zeigen."""
        if not von_selbst:
            self.meldung_ab()
            self.kurz = None
        if seite not in SEITEN and seite != "klingel":
            return
        if seite not in self.wisch(ansicht()) and seite not in ("menue", "klingel"):
            self.offen = o = {"id": seite, "arg": arg, "t": time.time(), "gemalt": 0.0}
            await self.zeichnen(nur=seite)
            if self.offen is not o:  # beim Laden schon etwas anderes geöffnet
                return
        elif seite in APPS.MALEN and seite != "klingel":  # liegt fest neben der Uhr: Blättern geht trotzdem
            self.fest = {"id": seite, "arg": arg, "t": time.time()} if arg else None
            await self.zeichnen(nur=seite)
        if zeigen:
            self.auftrag("zeige", seite=seite)

    # -- Neue Meldungen kommen von selbst ins Bild

    def neu_gemeldet(self, text: str) -> bool:
        """Merkt sich den Text. False = stand in den letzten zwei Minuten schon da (Ansage und Push derselben Meldung)."""
        n, k = time.time(), " ".join(str(text or "").split())[:120]
        war = k in self.gemeldet and n - self.gemeldet[k] < 120
        self.gemeldet = {**{t: w for t, w in self.gemeldet.items() if n - w < 120}, k: n}
        return not war

    def frei(self) -> bool:
        """Bedient gerade niemand das Display, und ist die letzte Antwort gelesen?"""
        n = time.time()
        return not (self.klingelt or n - self.beruehrt < 8 or (self.antwort and n - self.antwort["t"] < 15) or self.arbeitet())

    def arbeitet(self) -> bool:
        return any(not j["fertig"].is_set() for j in self.jobs.values())

    def spur(self, text: str, stand: str, grund: str = "") -> None:
        if SPUR and text:
            SPUR(self, text, stand, grund)

    async def einblenden(self, finden, text: str = "", ring: bool = False, ton: bool = True) -> None:
        """Eine neue Meldung groß zeigen, danach zurück zur Seite davor. finden() -> Kennung der Meldung ("" = gibt es nicht mehr).
        Geht es gerade nicht (aus, ohne WLAN, wird bedient, eine andere steht da), wartet sie und kommt danach."""
        self.wartet = [*self.wartet, {"finden": finden, "text": text, "ring": ring, "ton": ton, "t": time.time()}][-10:]
        if not self.online():
            self.spur(text, "wartet", "Display ist gerade nicht verbunden, sie kommt danach")
        elif not self.frei():
            self.spur(text, "wartet", "Display wird gerade benutzt, sie kommt gleich danach")
        elif not await self.meldung_weiter():
            self.spur(text, "wartet", "eine andere Meldung steht noch da")

    async def meldung_weiter(self) -> bool:
        """Die nächste wartende Meldung zeigen, wenn es gerade passt."""
        m, n = self.meldung, time.time()
        if not self.online() or not self.frei() or (m and not (m["da"] and n - m["da"] >= MELDUNG_KURZ)):
            return False
        while self.wartet:
            w = self.wartet.pop(0)
            kennung = w["finden"]()
            if not kennung:  # inzwischen ausgeblendet oder erledigt
                continue
            if n - w["t"] > MELDUNG_WARTET or self.z["dnd"]:
                self.spur(w["text"], "liste", "Nicht stören ist an" if self.z["dnd"] else "Display war zu lange weg")
                continue
            await self.seite_fragen()
            if not self.frei():  # beim Nachfragen hat jemand getippt oder gefragt: die Meldung wartet weiter
                self.wartet.insert(0, w)
                return False
            vor, self.kurz = self.gerade(), None  # erst fragen, wo das Display steht: dorthin geht es danach zurück
            # Die Anzeigezeit (bis) läuft erst, wenn das Bild am Gerät ist: bei schwachem WLAN war sie sonst vorbei, bevor etwas zu sehen war
            self.meldung = m = {**w, "id": kennung, "bis": None, "vor": vor, "da": 0.0, "empfangen": 0.0, "nr": 0, "seit": n}
            self.spur(w["text"], "wartet", "ist unterwegs zum Display")
            await self.oeffnen("meldungen", kennung, von_selbst=True)
            if self.meldung is not m:  # beim Malen kam jemand dazwischen
                return True
            m["nr"], m["seit"] = self.nr, time.time()
            if w["ring"]:
                self.auftrag("meldung")
            if w["ton"] and (art := ansicht().get("meldung_ton") or "aus") != "aus" and self.z["laut"]:
                self.auftrag("ton", id=self.ton_ablegen(APPS.klingelton(art)))
            return True
        return False

    def meldung_da(self) -> None:
        """Das Gerät hat das Bild der Meldung: ab jetzt zählt die Anzeigezeit."""
        m = self.meldung
        if m and not m["da"]:
            m["da"] = time.time()
            m["bis"] = m["da"] + (ansicht().get("meldung_dauer") or MELDUNG_SEK)
            self.spur(m["text"], "gezeigt")

    def bild_geholt(self, v: str) -> None:
        if self.meldung and any(e["id"] == "meldungen" and e["v"] == v for e in self.seiten):
            self.meldung_da()

    def meldung_ab(self) -> None:
        """Etwas anderes geht vor. War die Meldung noch gar nicht zu sehen, kommt sie danach noch einmal."""
        m, self.meldung = self.meldung, None
        if m and not m["da"]:
            self.wartet = [{"finden": m["finden"], "text": m["text"], "ring": False, "ton": False, "t": m["t"]}, *self.wartet]  # geleuchtet hat es schon

    async def meldung_zu(self) -> None:
        vor, self.meldung = self.meldung["vor"], None
        await self.oeffnen(*vor)

    # -- Timer und Wecker klingeln

    async def klingeln(self, was: dict):
        await self.seite_fragen()
        vor = self.gerade()
        self.meldung_ab()
        self.kurz = None
        self.klingelt = {**was, "vor": vor, "seit": time.time(), "ton": 0.0}
        await self.zeichnen(nur="klingel")
        self.auftrag("zeige", seite="klingel")
        self.klingel_ton()

    def klingel_ton(self):
        k = self.klingelt
        if k and self.online():
            k["ton"] = time.time()
            self.auftrag("ton", id=self.ton_ablegen(k.get("pcm") or APPS.klingelton(ansicht().get("klingelton") or "glocke")))

    async def klingel_aus(self, nr=None):
        if self.klingelt and (nr is None or self.klingelt["id"] == nr):
            vor, self.klingelt = self.klingelt["vor"], None
            self.auftraege = [x for x in self.auftraege if x["was"] != "ton"]
            await self.oeffnen(*vor)
            await self.zeichnen()

    async def puls(self):
        """Jede Sekunde: klingeln, Fokus-Runden, offene Seite auffrischen, nach etwas Kurzem zurück zur Seite davor."""
        a, n = ansicht(), time.time()
        if self.klingelt:
            if n - self.klingelt["seit"] > (300 if self.klingelt["kind"] == "alarm" else 120):
                await self.klingel_aus()
            elif n - self.klingelt["ton"] > (4.5 if not self.klingelt.get("pcm") else 20):
                self.klingel_ton()
            return
        f = self.app["fokus"]
        if f.get("bis") and n >= f["bis"]:
            APPS.fokus_weiter(self, a)
            if not self.z["dnd"]:
                self.auftrag("ton", id=self.ton_ablegen(APPS.klingelton("sanft")))
            await self.seite_fragen()
            self.kurz_zeigen("fokus", MELDUNG_SEK)
            await self.oeffnen("fokus", von_selbst=True)
            return
        if self.wartet and await self.meldung_weiter():
            return
        if m := self.meldung:
            if m["bis"] is not None:
                if n >= m["bis"]:
                    await self.meldung_zu()
            elif m["empfangen"] and n - m["empfangen"] > 12:  # Auftrag ist da, kein Bild geholt: das Gerät hatte es schon
                self.meldung_da()
            elif n - m["t"] > MELDUNG_WARTET:
                self.spur(m["text"], "liste", "Display hat sie nicht abgeholt")
                await self.meldung_zu()
            elif not m["empfangen"] and n - m["seit"] > 20:  # nichts gehört: noch einmal schicken
                m["seit"] = n
                self.auftrag("zeige", seite="meldungen")
                m["nr"] = self.nr
            self.nachfragen(self.meldung)
            return
        if k := self.kurz:
            if n >= k["bis"] and not self.arbeitet():
                self.kurz = None
                await self.oeffnen(*k["vor"])
            self.nachfragen(self.kurz)
            return
        if self.fest and self.info.get("seite") != self.fest["id"] and n - max(self.fest["t"], self.beruehrt) > 60:  # nicht mehr zu sehen: wieder auf Anfang
            war, self.fest = self.fest["id"], None
            await self.zeichnen(nur=war)
        o = self.offen
        if o:
            zeigt, ruhe = self.info.get("seite"), n - max(o["t"], self.beruehrt)
            if zeigt and zeigt != o["id"] and ruhe > 40:  # nicht mehr zu sehen
                self.offen = None
                await self.zeichnen(nur="uhr")
                return
            alle_s = APPS.LEBENDIG.get(o["id"], 0)
            if self.live() and o["id"] in APPS.LIVE_ZEIT:
                alle_s = 30
            if alle_s and n - o["gemalt"] >= (alle_s if ruhe < 900 else max(30, alle_s)):
                await self.zeichnen(nur=o["id"])

    def vorgaben(self) -> dict:
        a, t = ansicht(), jetzt()
        nacht = ist_nacht(a, t)
        ak = tagesfarbe(t) if a.get("tageszeit_farbe") else a.get("farbe") or STD_FARBE
        hell = self.z["hell"] * ((a.get("nacht_helligkeit") if nacht else a.get("helligkeit")) or 100) / 100

        def f(k, std):
            return a.get(k) or std
        liste = self.wisch(a)

        def tut(k, std):
            return self.befehl(a.get(k) or std, liste)
        return {"hell": max(2, round(hell)), "laut": self.z["laut"], "zurueck": 0, "drehung": self.gemalt_dreh,
                "mikro_aus": self.z["mikro_aus"], "wachwort": self.z["wachwort"] and not self.z["dnd"], "schutz": bool(a.get("pixel_schutz", True)),
                "rand": 0 if nacht and not a.get("nacht_rand") else RAND.index(a.get("rand") or "aus"), "rand_dicke": a.get("rand_dicke", 4),
                "rand_farbe": f("rand_farbe", ak),
                "sekunden_zeiger": bool(a.get("uhr") == "analog" and not a.get("eigen_an") and a.get("sekunden") and (not nacht or a.get("nacht_sekunden"))),
                "zeiger_farbe": f("sekunden_farbe", "#ff5a4f"), "tippen": tut("tippen", "sprechen"), "doppelt": tut("doppeltippen", "seite"),
                "lang": tut("lange_druecken", "menue"), "taste": tut("taste_kurz", "sprechen"), "taste_doppelt": tut("taste_doppelt", "apps"),
                "taste_lang": tut("taste_lang", "mikro"), "ein": tut("ein_kurz", "uhr"), "ein_lang": tut("ein_lang", "nichts"),
                "schuetteln": tut("schuetteln", "nichts"), "schuettel_kraft": {"leicht": 1, "mittel": 2, "fest": 3}.get(a.get("schuettel_kraft"), 2),
                "ring": {"an": bool(a.get("ring", True)), "ruhe": int(a.get("ring_ruhe") not in (None, "aus") and not nacht), "stil": RING_STILE.index(a.get("ring_stil") or "jarvis"),
                         "breite": a.get("ring_breite", 100), "hell": a.get("ring_hell", 100),
                         "tempo": a.get("ring_tempo", 100), "glanz": bool(a.get("ring_glanz", True)), "animation": bool(a.get("ring_animation", True)),
                         "ruhe_farbe": _hex(_mix((0, 0, 0), rgb(f("ring_farbe_ruhe", ak)), 0.5 if a.get("ring_ruhe") == "dezent" else 1)), "hoert": f("ring_farbe_hoert", ak), "denkt": f("ring_farbe_denkt", "#a78bfa"), "spricht": f("ring_farbe_spricht", ak),
                         "meldung": f("ring_farbe_meldung", "#ffc531"), "fehler": "#ef4444", "lautstaerke": f("ring_farbe_lautstaerke", ak), "laden": ak,
                         "mikro": f("ring_farbe_mikro", "#ff3b3b")}}

    async def takt(self, seit: int, ab_auftrag: int, info: dict, warten: bool = True) -> dict:
        war = self.online()
        self.gesehen = time.time()
        self.info = {**self.info, **info}
        if (m := self.meldung) and m["nr"] and ab_auftrag >= m["nr"] and not m["empfangen"]:
            m["empfangen"] = self.gesehen
        if getattr(self, "frisch", None):
            self.frisch.set()
        for x, s in ((self.meldung, "meldungen"), (self.kurz, (self.kurz or {}).get("seite"))):
            if x and self.info.get("seite") == s:
                x["sah"] = True
            elif x and x.get("sah"):  # weggewischt: nicht mehr zurückspringen
                self.meldung_ab()
                self.kurz = None
        if not war:
            self.g.update(version=info.get("fw") or "", ip=info.get("ip") or "", gesehen=int(self.gesehen))  # fürs Fenster, wenn es später aus ist
            sichern()
            GEAENDERT()
        if not self.seiten:
            await self.zeichnen()
        elif time.time() - self.gemalt > 70:
            self.nachmalen()
        if warten and seit == self.n and not any(x["nr"] > ab_auftrag for x in self.auftraege):
            self.neu.clear()
            self.horcht += 1
            try:
                await asyncio.wait_for(self.neu.wait(), TAKT_WARTE)
            except asyncio.TimeoutError:
                pass
            finally:
                self.horcht -= 1
        t = jetzt()
        aus: dict = {"w": 1, "n": self.n, "versatz": int(t.utcoffset().total_seconds()), "auftrag_ab": 0}
        self.gesehen = time.time()
        if seit != self.n:
            aus.update(vor=self.vorgaben(), seiten=self.seiten)
        frisch = [x for x in self.auftraege if x["nr"] > ab_auftrag and time.time() - x["t"] < 60]
        if ab_auftrag == 0:  # Gerät hat neu gestartet: Altes nicht wiederholen, nur ganz Frisches
            aus["auftrag_ab"] = max([x["nr"] for x in self.auftraege if time.time() - x["t"] >= 8 or x["was"] in ("neustart", "update")] or [0])
            frisch = [x for x in frisch if x["nr"] > aus["auftrag_ab"]]
        aus["auftraege"] = [{k: w for k, w in x.items() if k != "t"} for x in frisch]
        aus["zeit"] = round(time.time(), 3)
        return aus

    # -- Bedienung am Gerät

    async def tippen(self, was: str) -> bool:
        """Seiten öffnen, etwas auf einer Seite tun, klingelnde Timer, eigene Befehle. False = kennt es nicht."""
        art, _, rest = was.partition(":")
        teile = rest.split(":", 2) + ["", ""]
        if art == "auf":
            await self.oeffnen(teile[0], ":".join(t for t in teile[1:3] if t))
        elif art == "klingel" and self.klingelt:
            k = self.klingelt
            if str(k["id"]) == teile[1]:
                if TUN:
                    await TUN(self, "klingel", teile[0], str(k["id"]))
                await self.klingel_aus()
        elif art == "befehl":
            text = str(ansicht().get("befehl_" + teile[0]) or "").strip()
            if not text or not BEFEHL:
                await self.sagen("Für diese Bedienung ist noch kein Befehl eingetragen.")
                return True
            self.auftrag("meldung")
            r = await BEFEHL(text, self)
            if (r.get("text") or "").strip():
                await self.sagen(r.get("sag") or r["text"])
        elif art == "x":
            seite, tat, w = teile[0], teile[1], teile[2]
            if seite in ("v", "r", "z"):
                if (hin := self.gesten.get(tat, {}).get(seite)) is not None:
                    await self.oeffnen(tat, hin, zeigen=False)
                return True
            hin = ""
            try:
                if seite == "geraet" and tat in ("drehen", "wachwort", "stumm"):
                    if tat == "stumm":
                        vor = self.g.get("laut_vor") or 50
                        self.g["laut_vor"] = self.z["laut"] or vor
                        await self.einstellen({"laut": 0 if self.z["laut"] else vor})
                    else:
                        await self.einstellen({"drehung": (self.z["drehung"] + 90) % 360} if tat == "drehen" else {"wachwort": not self.z["wachwort"]})
                elif not APPS.lokal(self, ansicht(), seite, tat, w) and TUN:
                    hin = await TUN(self, seite, tat, w) or ""
            except Exception as exc:  # noqa: BLE001
                LOG(f"Rundes Display: {was} ging nicht ({exc})")
                hin = str(exc)[:200] or "Das hat nicht geklappt."
            if hin:
                await self.sagen(hin, zeigen=False)
            if seite == "timer" and tat == "neu" and self.offen:
                self.offen["arg"] = ""
            if seite == "meldungen" and tat in ("weg", "alle", "holen"):
                vergessen()  # die Meldung auf der Uhr auch
            if self.offen or seite in self.wisch(ansicht()):
                await self.zeichnen(nur=self.offen["id"] if self.offen else seite)
        elif art in ("tipp", "zahl", "lokal"):  # macht die Firmware ab Stufe 3 selbst, hier kommt es nur von einer älteren an
            await self.sagen("Dafür braucht das Display die neue Firmware. Öffne die Seite Gerät und tippe auf Firmware.")
        else:
            return False
        return True

    async def eingabe(self, ziel: str, text: str) -> None:
        """Am Gerät getippt: Frage an Jarvis oder etwas für eine Seite."""
        text = " ".join(text.split())
        if not text:
            return
        try:
            if ziel == "frage":
                self.auftrag("meldung")
                r = await BEFEHL(text, self) if BEFEHL else {}
                hin = r.get("sag") or r.get("text") or ""
            elif ziel == "zaehler":
                self.g["zaehler"] = max(-9999, min(99999, int(text)))
                self.merken()
                hin = ""
            elif ziel == "name":
                await self.einstellen({"name": text})
                hin = await TUN(self, "eingabe", ziel, text) if TUN else ""
            else:
                hin = await TUN(self, "eingabe", ziel, text) if TUN else ""
        except Exception as exc:  # noqa: BLE001
            LOG(f"Rundes Display: Eingabe für {ziel} ging nicht ({type(exc).__name__})")
            hin = "Das hat nicht geklappt." if isinstance(exc, (ValueError, KeyError)) else str(exc)[:200] or "Das hat nicht geklappt."
        if hin:
            await self.sagen(hin, zeigen=False)
        seite = {"name": "geraet"}.get(ziel, ziel)
        if seite in APPS.MALEN:
            await self.oeffnen(seite, zeigen=not hin)

    def annehmen(self, ev: str, was: str, wert: int, mehr: dict | None = None) -> None:
        """Ereignis nebenbei erledigen, das Display wartet nicht darauf. Auf derselben Seite (und beim selben HA-Gerät) bleibt die Reihenfolge."""
        if ev not in ("netze", "funk"):
            self.gesehen = self.beruehrt = time.time()
        t = was.split(":")
        k = f"{ev}:{secrets.token_hex(4)}"
        if ev == "tippen" and t[0] == "x" and len(t) > 2:
            k = "x:" + (t[2] if t[1] in ("v", "r", "z") else t[1])
        elif ev == "tippen" and t[0] == "ha":
            k = was
        elif ev in ("eingabe", "netze", "funk"):
            k = ev
        vor = self.reihe.get(k)

        async def lauf():
            if vor:
                await asyncio.wait([vor])
            try:
                await self.ereignis(ev, was, wert, mehr)
            except Exception as exc:  # noqa: BLE001
                LOG(f"Rundes Display {self.name}: {ev} {was[:40]} ging nicht ({type(exc).__name__} {exc})")
        neu = self.reihe[k] = asyncio.create_task(lauf())
        neu.add_done_callback(lambda f: self.reihe.pop(k, None) if self.reihe.get(k) is f else None)

    async def ereignis(self, ev: str, was: str, wert: int, mehr: dict | None = None):
        mehr = mehr or {}
        if ev == "netze":  # gemerkte WLANs, nur die Namen; das ist keine Berührung
            l = [str(n)[:32] for n in (mehr.get("netze") or [])[:8] if n]
            if (l, mehr.get("an")) != (self.g.get("netze"), self.g.get("wlan_an")):
                self.g["netze"], self.g["wlan_an"] = l, str(mehr.get("an") or "")[:32]
                sichern()
                GEAENDERT()
            return
        if ev == "funk":  # Router ringsum, nach jedem Verbinden: daraus der Ort, sonst gilt der Standard-Ort
            ort = await WLAN_ORT(str(mehr.get("text") or "")) if WLAN_ORT else None
            if ort != self.g.get("ort"):
                self.g["ort"] = ort
                sichern()
                GEAENDERT()
                vergessen()
                await self.zeichnen(True)
            return
        self.gesehen = self.beruehrt = time.time()
        if ev in ("tippen", "eingabe"):
            self.meldung_ab()  # wer hinfasst, bestimmt selbst, wie lange die Meldung bleibt
            self.kurz = None
        if self.offen:
            self.offen["t"] = self.beruehrt
        if ev in ("laut", "hell"):
            self.z[ev] = max(0 if ev == "laut" else 5, min(100, int(wert)))
        elif ev == "eingabe":
            await self.eingabe(was, str(mehr.get("text") or "")[:300])
            GEAENDERT()
            return
        elif ev == "mikro":
            self.z["mikro_aus"] = bool(wert)
        elif ev == "stopp":
            j = self.jobs.get(was)
            if j and j.get("task"):
                j["task"].cancel()
            return
        elif ev == "update":
            LOG(f"Rundes Display {self.name}: Update hat nicht geklappt")
            self.info["update"] = "Das letzte Update hat nicht geklappt. Das Display läuft mit der alten Firmware weiter."
            self.update_ab = 0
            GEAENDERT()
            return
        elif ev == "tippen":
            if was == "dnd":
                self.z["dnd"] = not self.z["dnd"]
            elif await self.tippen(was):
                GEAENDERT()
                return
            elif was.startswith("sag:"):
                d = self.hier(await daten())
                a, t = ansicht(), jetzt()
                await self.sagen(wetter_text(d, a) if was == "sag:wetter" else f"Es ist {t.hour} Uhr {t.minute or ''}".strip() + "." if was == "sag:zeit" else ueberblick_text(d, a, t), zeigen=False)
                return
            elif was.startswith("ha:") and HA_SCHALTEN:
                erlaubt = [*(ansicht().get("ha") or []), *START.entitaeten(ansicht())]
                eid = next((e for e in erlaubt if was[3:] in (e, APPS.kurz(e))), "")
                if eid and eid.split(".")[0] in SCHALTBAR:
                    schaltet, zeigt = asyncio.create_task(HA_SCHALTEN(eid)), "uhr" if eid in START.entitaeten(ansicht()) else "zuhause"
                    umdrehen(eid)  # gleich zeigen, was kommt; danach gilt, was HA sagt
                    await self.zeichnen(nur=zeigt)
                    try:
                        await schaltet
                    except Exception as exc:  # noqa: BLE001
                        LOG(f"Rundes Display: {eid} nicht geschaltet ({exc})")
                        self.auftrag("meldung")
                    await asyncio.sleep(0.6)  # HA braucht einen Moment, bis der neue Zustand da ist
                    await daten(True)
                    await self.zeichnen(nur=zeigt)
                    self.nachmalen()
                return
            else:
                return
        else:
            return
        self.merken()
        self.wecken()
        GEAENDERT()
        await self.zeichnen(nur="menue")
        self.nachmalen()

    async def einstellen(self, neu: dict):
        for k, v in neu.items():
            if k in ("laut", "hell"):
                self.z[k] = max(0 if k == "laut" else 5, min(100, int(v)))
            elif k in ("mikro_aus", "dnd", "wachwort"):
                self.z[k] = bool(v)
            elif k == "drehung" and int(v) in (0, 90, 180, 270):
                self.z[k] = int(v)
            elif k == "name" and str(v).strip():
                self.g["name"] = " ".join(str(v).split())[:30]
        self.merken()
        if self.z["drehung"] == self.gemalt_dreh:
            self.wecken()
        else:  # erst neu malen: Drehung und Bilder gehen zusammen ans Gerät, sonst passt Tippen kurz nicht zum Bild
            self.gemalt = 0.0
        GEAENDERT()
        if self.online():
            await self.zeichnen(warten=False)

    # -- Sprechen

    def ton_ablegen(self, pcm) -> str:
        """pcm = bytes oder eine Liste von Tasks, die je ein Stück liefern."""
        k = secrets.token_hex(6)
        self.toene[k] = pcm
        while len(self.toene) > 6:
            self.toene.popitem(last=False)
        return k

    def reden(self, text: str) -> str:
        """Stimme Satz für Satz bauen, in der Reihenfolge: Der erste ist fertig, lange bevor es der ganze Text wäre."""
        teile: list[asyncio.Task] = []

        async def bauen(vor, satz):
            if vor:
                await asyncio.wait([vor])
            return await STIMME(satz)
        for s in saetze(text):
            teile.append(asyncio.create_task(bauen(teile[-1] if teile else None, s)))
        return self.ton_ablegen(teile)

    async def ton(self, k: str, teil: int | None = None) -> bytes | None:
        """Ein Stück davon (teil) oder alles am Stück (ältere Firmware). None = zu Ende oder unbekannt."""
        p = self.toene.get(k)
        teile = p if isinstance(p, list) else [] if p is None else [p]
        if teil is not None:
            teile = teile[teil:teil + 1] if teil >= 0 else []
        aus = b""
        for t in teile:
            try:
                aus += t if isinstance(t, (bytes, bytearray)) else await asyncio.shield(t)
            except Exception as exc:  # noqa: BLE001
                LOG(f"Rundes Display: keine Stimme ({exc})")
        return aus if teile else None

    async def antwort_zeigen(self, frage: str, text: str) -> str:
        sid = "antwort" + str(int(time.time() * 10) % 100000)  # jede Antwort eine eigene Seite, nie kurz die alte zeigen
        self.antwort = {"id": sid, "frage": frage, "text": text, "t": time.time()}
        self.kurz_zeigen(sid, ANTWORT_SEK + len(text) / 12)  # so lange zum Vorlesen und Lesen, danach zurück zur Seite davor
        self.meldung_ab()
        self.info["seite"] = sid
        await self.zeichnen(nur=sid)
        return sid

    async def sagen(self, text: str, zeigen: bool = True) -> None:
        """Jarvis spricht von sich aus auf dem Display."""
        text = " ".join(str(text or "").split())[:900]
        if not text:
            return
        ton = "" if self.z["dnd"] and zeigen else self.reden(text)
        await self.seite_fragen()
        sid = await self.antwort_zeigen("", text)
        self.auftrag("zeige", seite=sid)
        if ton:
            self.auftrag("ton", id=ton)

    def sprich(self, pcm: bytes) -> str:
        k = secrets.token_hex(6)
        j = {"fertig": asyncio.Event(), "aus": {}, "task": None}
        self.jobs[k] = j
        while len(self.jobs) > 5:
            self.jobs.popitem(last=False)
        self.wecken()  # das Gerät sagt dabei, welche Seite gerade offen ist
        j["task"] = asyncio.create_task(self._runde(j, pcm))
        return k

    async def _runde(self, j: dict, pcm: bytes):
        aus = {"fertig": True, "weiter": False, "seite": "", "ton": ""}
        try:
            r = await FRAGE(pcm, self)
            text = (r.get("text") or "").strip()
            if text:
                sag = (r.get("sag") or text).strip()
                ton = self.reden(sag)
                aus["seite"] = await self.antwort_zeigen(r.get("frage") or "", text)
                aus["ton"] = ton
                aus["weiter"] = bool(r.get("weiter"))
        except asyncio.CancelledError:
            pass
        except Exception as exc:  # noqa: BLE001
            LOG(f"Rundes Display {self.name}: Sprachrunde fehlgeschlagen ({exc})")
            try:
                aus["seite"] = await self.antwort_zeigen("", "Das hat gerade nicht geklappt. Bitte noch einmal.")
            except Exception:  # noqa: BLE001
                pass
        j["aus"] = aus
        j["fertig"].set()

    async def job(self, k: str) -> dict:
        j = self.jobs.get(k)
        if not j:
            return {"fertig": True}
        try:
            await asyncio.wait_for(j["fertig"].wait(), TAKT_WARTE)
        except asyncio.TimeoutError:
            return {"fertig": False}
        return j["aus"]

    def bericht(self) -> dict:
        i = self.info
        return {"id": self.id, "name": self.name, "online": self.online(), "gesehen": int(self.gesehen or self.g.get("gesehen") or 0),
                "version": str(i.get("fw") or self.g.get("version") or "").strip('"'), "ip": i.get("ip") or self.g.get("ip") or "", "rssi": i.get("rssi"),
                "laeuft": i.get("an"), "sr": i.get("sr"), "mikro": i.get("mikro"), "codec": i.get("codec"), "heap": i.get("heap"), "psram": i.get("psram"),
                "seit": self.g.get("seit"), "zustand": self.z, "akku": i.get("akku"), "laedt": i.get("laedt"), "ms": i.get("ms"), "stufe": self.stufe(), "netze": self.g.get("netze") or [], "ort": str((self.g.get("ort") or {}).get("label") or ""), "wlan_an": self.g.get("wlan_an") or "", "update": i.get("update") or "",
                "aktualisiert": bool(self.update_ab and time.time() - self.update_ab < 240)}


def wetter_text(d: dict, a: dict) -> str:
    w = d.get("wetter") or {}
    if w.get("temp") is None:
        return "Ich habe gerade kein Wetter."
    s = f"Draußen sind es {grad(w['temp'], a)[:-1]} Grad"
    if w.get("desc"):
        s += f", {w['desc']}"
    if w.get("max") is not None and w.get("min") is not None:
        s += f". Heute zwischen {grad(w['min'], a)[:-1]} und {grad(w['max'], a)[:-1]} Grad"
    if w.get("rain") is not None:
        s += f", Regen {round(float(w['rain']))} Prozent"
    return s + "."


def ueberblick_text(d: dict, a: dict, t: dt.datetime) -> str:
    s = [f"Es ist {t.hour} Uhr {t.minute or ''}".strip() + "."]
    if (d.get("wetter") or {}).get("temp") is not None:
        s.append(wetter_text(d, a))
    heute = [e for e in d.get("termine") or [] if (_start(e, t) or t).date() <= t.date()]
    if heute:
        s.append(f"{'Ein Termin' if len(heute) == 1 else str(len(heute)) + ' Termine'} heute: " + ", ".join(
            ("" if e.get("allday") else f"{_start(e, t):%H:%M} Uhr " if _start(e, t) else "") + str(e.get("title") or "") for e in heute[:4]) + ".")
    else:
        s.append("Heute steht nichts im Kalender.")
    auf = d.get("aufgaben") or []
    if auf:
        s.append(f"{'Eine offene Aufgabe' if len(auf) == 1 else str(len(auf)) + ' offene Aufgaben'}, zuerst: {auf[0]}.")
    return " ".join(s)


# ---------------------------------------------------------------- Verwaltung


def laden():
    if not _geladen[0]:
        _geladen[0] = True
        for gid, g in (LADEN() if LADEN else {}).items():
            if isinstance(g, dict):
                GERAETE[gid] = Geraet(gid, g)


def sichern():
    if SPEICHERN:
        SPEICHERN({k: g.g for k, g in GERAETE.items()})


def _sha(t: str) -> str:
    return hashlib.sha256(t.encode()).hexdigest()


def anmelden(gid: str, name: str = "") -> str:
    """Neuer Schlüssel für ein Display, wird genau einmal zurückgegeben (gespeichert ist nur die Prüfsumme). Der alte gilt weiter,
    bis das Display den neuen zum ersten Mal benutzt: So sperrt ein abgebrochenes Einrichten kein laufendes Display aus."""
    laden()
    tok = secrets.token_urlsafe(32)
    alt = GERAETE.get(gid)
    g = alt.g if alt else {"seit": int(time.time())}
    g["token_neu"] = _sha(tok)
    if name.strip():
        g["name"] = " ".join(name.split())[:30]
    if not alt:
        GERAETE[gid] = Geraet(gid, g)
    sichern()
    GEAENDERT()
    return tok


def entfernen(gid: str) -> bool:
    laden()
    g = GERAETE.pop(gid, None)
    if g:
        g.wecken()
        sichern()
        GEAENDERT()
    return bool(g)


def pruefen(kopf: str, geraet: str) -> Geraet | None:
    """Zugang eines Displays: eigener Schlüssel, passend zum Gerät."""
    laden()
    gid = (geraet or "").removeprefix("rund-")
    g = GERAETE.get(gid)
    if not g or not kopf:
        return None
    h = _sha(kopf)
    if g.g.get("token_neu") and secrets.compare_digest(h, g.g["token_neu"]):
        g.g["token"] = g.g.pop("token_neu")
        sichern()
        return g
    return g if g.g.get("token") and secrets.compare_digest(h, g.g["token"]) else None


def umdrehen(eid: str) -> None:
    """HA-Wert in den gemerkten Daten schon umschalten, bevor HA es bestätigt."""
    d = _daten_cache["d"] or {}
    for x in [*(d.get("ha") or []), *(d.get("ha_eigen") or {}).values()]:
        if x.get("id") == eid and x.get("roh") in ("on", "off"):
            x["roh"], x["wert"] = ("off", "Aus") if x["roh"] == "on" else ("on", "An")


async def alle_zeichnen(frisch: bool = False):
    """Erst mit dem, was da ist (neues Aussehen sofort), dann mit frischen Daten."""
    laden()
    if frisch:
        vergessen()
    for g in list(GERAETE.values()):
        if g.online():
            g.wecken()
            try:
                await g.zeichnen(warten=False)
                if frisch:
                    await g.zeichnen()
            except Exception as exc:  # noqa: BLE001
                LOG(f"Rundes Display {g.name}: nicht gemalt ({exc})")


async def lebendig():
    """Der schnelle Takt für alles, was sich bewegt (gibt nur Arbeit, wenn ein Display verbunden ist)."""
    while True:
        await asyncio.sleep(1)
        for g in list(GERAETE.values()):
            if g.online():
                try:
                    await g.puls()
                except Exception as exc:  # noqa: BLE001
                    LOG(f"Rundes Display {g.name}: {type(exc).__name__} {exc}")
                    await asyncio.sleep(5)


async def minuten():
    """Kurz vor jeder vollen Minute neu malen (gibt nur Arbeit, wenn ein Display verbunden ist)."""
    while True:
        s = time.time() % 60
        await asyncio.sleep((3 - s) if s < 3 else 63 - s)
        for g in list(GERAETE.values()):
            if g.online():
                try:
                    await g.zeichnen()
                except Exception as exc:  # noqa: BLE001
                    LOG(f"Rundes Display {g.name}: nicht gemalt ({exc})")


APPS.anschliessen(globals())
START.anschliessen(globals())
