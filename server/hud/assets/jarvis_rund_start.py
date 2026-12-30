"""Selbst gestaltete Startseite fürs runde Display (gehört zu jarvis_rund.py).

Sven (30.12.): „lass mich die Startseite beim AMOLED selbst designen, was ich dort sehen will“.
Die Startseite ist eine Liste von Elementen, jedes frei auf dem runden Bild (466 x 466) platziert:
  art = was es zeigt (ARTEN), x/y = Mitte, g = Größe in Prozent, f = Farbe ("" = wie das Aussehen),
  w = Wert (eigener Text, HA-Entität, Zeitzone …), t = was Antippen tut (Schlüssel aus AKTIONEN, "" = wie sonst auf der Uhr)
Gemalt wird auf dem Server wie jede andere Seite. malen() schreibt für jedes Element seinen Kasten in b.kisten, daran zieht der Designer.
"""
from __future__ import annotations

import datetime as dt
import math
import re

N = 466
M = N / 2
HOECHSTENS = 16      # Elemente
MAX_TIPP = 14        # so viele Tippflächen je Bild kennt auch ältere Firmware
# art: (Name, Gruppe, Art des Werts, Antippen am Anfang)
ARTEN = {
    "uhr": ("Uhrzeit", "Zeit", "", ""), "analog": ("Zeigeruhr", "Zeit", "", ""), "datum": ("Datum", "Zeit", "", ""), "woche": ("Wochentage", "Zeit", "", ""),
    "zone": ("Zweite Zeitzone", "Zeit", "zone", "welt"), "countdown": ("Countdown", "Zeit", "countdown", ""), "mond": ("Mondphase", "Zeit", "", "sonne"), "jahr": ("Jahresfortschritt", "Zeit", "", ""),
    "wetter": ("Wetter", "Wetter", "", "wetter"), "wettertext": ("Wetter in Worten", "Wetter", "", "wetter"), "minmax": ("Tiefst- und Höchstwert", "Wetter", "", "wetter"),
    "regen": ("Regen", "Wetter", "", "wetter"), "wind": ("Wind", "Wetter", "", "wetter"),
    "termin": ("Nächster Termin", "Mein Tag", "", "heute"), "termine": ("Terminliste", "Mein Tag", "", "heute"), "aufgaben": ("Aufgaben", "Mein Tag", "", "aufgaben"),
    "timer": ("Laufender Timer", "Mein Tag", "", "timer"), "meldung": ("Letzte Meldung", "Mein Tag", "", "meldungen"),
    "ha": ("Gerät aus Home Assistant", "Zuhause", "ha", ""), "knopf": ("Knopf", "Bedienen", "", "licht"), "kreis": ("Jarvis-Kreis", "Bedienen", "", "sprechen"),
    "gruss": ("Begrüßung", "Text", "", ""), "text": ("Eigener Text", "Text", "text", ""), "akku": ("Akku", "Gerät", "", "geraet"),
}
BEISPIEL = {"timer": "Kein Timer", "meldung": "Keine Meldung", "termin": "Kein Termin", "termine": "Keine Termine", "aufgaben": "Keine Aufgaben", "countdown": "Countdown", "akku": "Akku", "text": "Eigener Text",
            "ha": "Gerät wählen", "zone": "Ort wählen"}
KNOPF = {"sprechen": ("mic", "Sprechen"), "jarvis": ("mic", "Jarvis"), "menue": ("gear", "Menü"), "uhr": ("clock", "Uhr"), "mikro": ("mute", "Mikrofon"), "dnd": ("mond", "Ruhe"), "stumm": ("speaker", "Ton"),
         "lauter": ("plus", "Lauter"), "leiser": ("minus", "Leiser"), "heller": ("sun", "Heller"), "dunkler": ("mond", "Dunkler"), "wetter_sagen": ("chat", "Wetter"), "ueberblick_sagen": ("chat", "Überblick"),
         "zeit_sagen": ("chat", "Uhrzeit"), "musik_pause": ("play", "Musik"), "musik_weiter": ("next", "Weiter"), "licht_aus": ("bulb", "Licht aus"), "schreiben": ("note", "Schreiben"), "wlan": ("globe", "WLAN"),
         "naechste_vorlage": ("brush", "Vorlage"), "befehl_1": ("chat", "Befehl 1"), "befehl_2": ("chat", "Befehl 2"), "befehl_3": ("chat", "Befehl 3")}


def _e(art, x, y, g=100, **k):
    return {"art": art, "x": x, "y": y, "g": g, "f": "", "w": "", "t": ARTEN[art][3], **k}


VORLAGEN = {
    "klassisch": ("Klassisch", [_e("datum", 233, 92), _e("uhr", 233, 178), _e("wetter", 233, 268, 120), _e("termin", 233, 326), _e("kreis", 233, 398)]),
    "tag": ("Mein Tag", [_e("gruss", 233, 66), _e("uhr", 233, 138, 80), _e("datum", 233, 198, 85), _e("termine", 233, 276), _e("wetter", 150, 368), _e("aufgaben", 300, 368, 80)]),
    "wetter": ("Wetter", [_e("uhr", 233, 92, 75), _e("wetter", 233, 200, 250), _e("wettertext", 233, 272), _e("minmax", 233, 318), _e("regen", 160, 372), _e("wind", 306, 372)]),
    "knoepfe": ("Knöpfe", [_e("uhr", 233, 98, 90), _e("datum", 233, 158, 85), *(_e("knopf", x, y, 100, t=t) for x, y, t in ((103, 238, "licht"), (190, 238, "musik"), (277, 238, "timer"), (364, 238, "kamera"),
                                                                                                                            (146, 354, "szenen"), (233, 354, "sprechen"), (320, 354, "einkauf")))]),
    "zeiger": ("Zeigeruhr", [_e("analog", 233, 233, 240), _e("datum", 233, 150, 80), _e("wetter", 233, 312, 90)]),
    "ruhig": ("Nur Uhr", [_e("uhr", 233, 222, 150), _e("datum", 233, 320, 100)]),
    "leer": ("Leer", []),
}


def ist_entitaet(w) -> bool:
    return bool(re.fullmatch(r"[a-z_]+\.[a-z0-9_]{1,120}", str(w or "")))


def sauber(liste, aktionen) -> list[dict]:
    """Nur bekannte Elemente mit gültigen Werten, höchstens HOECHSTENS."""
    aus = []
    for e in liste if isinstance(liste, list) else []:
        if not isinstance(e, dict) or e.get("art") not in ARTEN or len(aus) >= HOECHSTENS:
            continue

        def zahl(k, lo, hi, std):
            try:
                return max(lo, min(hi, round(float(e.get(k, std)))))
            except (TypeError, ValueError, OverflowError):
                return std
        art, w, f, t = e["art"], " ".join(str(e.get("w") or "").split())[:120], str(e.get("f") or "").lower(), str(e.get("t") or "")
        wert = ARTEN[art][2]
        if (wert == "ha" and not ist_entitaet(w)) or not wert:
            w = ""
        aus.append({"art": art, "x": zahl("x", 10, N - 10, 233), "y": zahl("y", 10, N - 10, 233), "g": zahl("g", 40, 300, 100),
                    "f": f if re.fullmatch(r"#[0-9a-f]{6}", f) else "", "w": w if wert != "zone" else w[:60], "t": t if t in aktionen and t != "nichts" else ""})
    return aus


def entitaeten(a: dict) -> list[str]:
    """HA-Entitäten der eigenen Startseite, wenn sie an ist."""
    return list(dict.fromkeys(e["w"] for e in a.get("eigen") or [] if e.get("art") == "ha" and e.get("w"))) if a.get("eigen_an") else []


def braucht(a: dict, *arten) -> bool:
    return bool(a.get("eigen_an")) and any(e.get("art") in arten for e in a.get("eigen") or [])


# ---------------------------------------------------------------- Malen
R: dict = {}         # Hilfen aus jarvis_rund.py (Blatt, _digital …)


def anschliessen(g: dict):
    R.update({k: g[k] for k in ("sehne", "kuerzen", "umbruch", "rgb", "_mix", "grad", "wetter_symbol", "mond_phase", "datum_text", "gruss_text", "countdown_text", "termin_zeit", "ha_an",
                                "_digital", "_kreis", "AKTIONEN", "SEITEN_NAMEN", "SCHALTBAR", "APPS")})


def _platz(x: float, y: float, h: float) -> float:
    """So breit darf etwas mit Mitte x auf Höhe y sein, ohne über den runden Rand zu laufen."""
    halb = min(R["sehne"](y - h / 2, 10), R["sehne"](y + h / 2, 10)) / 2
    return max(70.0, 2 * (halb - abs(x - M)))


def _passt(b, t: str, px: float, br: float, art: str) -> tuple[str, float]:
    """Text erst etwas kleiner machen, dann kürzen."""
    w = b.breite(t, px, art)
    if w > br:
        px = max(px * 0.68, px * br / w)
    return R["kuerzen"](b, t, px, br, art), px


def _zeile(b, x, y, t, px, f, art=None, icon="", fi=None):
    """Eine Zeile Text, wahlweise mit Symbol davor. Gibt (Breite, Höhe) zurück."""
    art, sym = art or b.art(), px * 1.35 if icon else 0
    br = _platz(x, y, px) - (sym + 8 if icon else 0)
    t, p = _passt(b, t, px, br, art)
    w = b.breite(t, p, art) + (sym + 8 if icon else 0)
    if icon:
        b.icon(icon, x - w / 2 + sym / 2, y, sym, fi or b.akzent)
        b.schreib(x - w / 2 + sym + 8, y, t, p, f, art, "lm")
    else:
        b.schreib(x, y, t, p, f, art)
    return w, max(px * 1.2, sym)


def _aktion(b, t: str, seiten) -> str:
    if t in seiten or t in ("uhr", "menue"):
        return "seite:" + t
    if t in ("seite", "vorige"):
        return "seite:" + seiten[(1 if t == "seite" else -1) % len(seiten)]
    return R["AKTIONEN"].get(t, "")


def _uhr(b, e, g, f):
    a = b.a
    if e["f"] and not b.nacht:
        b.a = {**a, "uhr_farbe": e["f"], "uhr_verlauf": False}
    px = 128 * g
    w, px = R["_digital"](b, e["y"], px, _platz(e["x"], e["y"], px * 0.6), e["x"])
    b.a = a
    return w, px * 0.72


def _analog(b, e, g, f):
    a, t, x, y = b.a, b.jetzt, e["x"], e["y"]
    r = max(34.0, min(90 * g, 226 - math.hypot(x - M, y - M)))

    def pol(w, rr):
        return x + math.sin(math.radians(w)) * rr, y - math.cos(math.radians(w)) * rr
    stil, k = a.get("analog_stil") or "striche", r / 214
    for i in range(12):
        if stil in ("zahlen", "roemisch", "viertel") and (stil != "viertel" or i % 3 == 0):
            b.schreib(*pol(i * 30, r * 0.87), ("XII", "I", "II", "III", "IV", "V", "VI", "VII", "VIII", "IX", "X", "XI")[i] if stil == "roemisch" else str(i or 12), max(13, 40 * k), f, b.art(True))
        elif stil == "punkte":
            b.kreis(*pol(i * 30, r * 0.94), max(1.8, (8 if i % 3 == 0 else 5) * k), f)
        elif stil != "minimal":
            b.linie(*pol(i * 30, r * (0.86 if i % 3 == 0 else 0.91)), *pol(i * 30, r * 0.98), max(1.8, 4.5 * k), f if i % 3 == 0 else b.matt)
    if a.get("analog_rahmen"):
        b.kreis(x, y, r, None, rand=b.matt, dicke=1.5)
    z = R["rgb"](a["zeiger_farbe"]) if a.get("zeiger_farbe") and not b.nacht and not e["f"] else f
    d = {"schmal": 0.6, "breit": 1.7}.get(a.get("zeiger_stil"), 1.0)
    b.linie(*pol((t.hour % 12) * 30 + t.minute / 2 + 180, r * 0.07), *pol((t.hour % 12) * 30 + t.minute / 2, r * 0.52), max(3.5, 11 * k) * d, z)
    b.linie(*pol(t.minute * 6 + 180, r * 0.07), *pol(t.minute * 6, r * 0.79), max(2.5, 7 * k) * d, z)
    b.kreis(x, y, max(3.5, 10 * k), z)
    b.kreis(x, y, max(1.5, 4 * k), b.akzent)
    return r * 2, r * 2


def _woche(b, e, g, f):
    ab, x, y, t = 36 * g, e["x"], e["y"], b.jetzt
    ab = min(ab, _platz(x, y, 30 * g) / 7)
    for i, n in enumerate(("Mo", "Di", "Mi", "Do", "Fr", "Sa", "So")):
        an = i == t.weekday()
        if an:
            b.kreis(x + (i - 3) * ab, y, ab * 0.44, f, 70)
        b.schreib(x + (i - 3) * ab, y, n, ab * 0.54, f if an else b.matt, b.art(an))
    return ab * 7, ab


def _liste(b, e, zeilen, px, malen):
    """Mehrere Zeilen untereinander. malen(zeile, y) -> Breite."""
    h = px * 1.32
    y0 = e["y"] - (len(zeilen) - 1) * h / 2
    return max(malen(z, y0 + i * h) for i, z in enumerate(zeilen)), len(zeilen) * h


def _termine(b, e, g, f, d, n):
    px, x, a = 25 * g * b.skala, e["x"], b.a
    ev = [z for z in d.get("termine") or [] if a.get("termine_ganztags", True) or not z.get("allday")][:n]
    if not ev:
        return None

    def eine(z, y):
        wann = R["termin_zeit"](z, b.jetzt, a)
        br, zb = _platz(x, y, px), b.breite(wann + "  ", px, b.art(True))
        titel = R["kuerzen"](b, z.get("title"), px, max(30, br - zb), b.art())
        w = zb + b.breite(titel, px, b.art())
        b.schreib(x - w / 2, y, wann, px, b.akzent, b.art(True), "lm")
        b.schreib(x - w / 2 + zb, y, titel, px, f, anker="lm")
        return w
    return _liste(b, e, ev, px, eine)


def _ha(b, e, g, f, d):
    """Schaltbares als runder Knopf (an = gefüllt), Messwerte als Zahl mit Namen."""
    x, y = e["x"], e["y"]
    h = (d.get("ha_eigen") or {}).get(e["w"])
    if not h:
        return _zeile(b, x, y, (e["w"].split(".")[-1].replace("_", " ") + " –"), 22 * g, b.matt) if e["w"] else None
    dom, an = e["w"].split(".")[0], R["ha_an"](h)
    if dom in R["SCHALTBAR"]:
        r = 38 * g
        b.rund(x, y, r, f if e["f"] else b.akzent, an)
        b.icon({"light": "bulb", "switch": "plug", "media_player": "speaker", "scene": "szene", "script": "play", "cover": "home", "fan": "w_wind"}.get(dom, "power"), x, y, r, (4, 12, 20) if an else b.text)
        t, p = _passt(b, str(h.get("name") or ""), 19 * max(0.8, min(1.4, g)), r * 2 + 34, b.art())
        b.schreib(x, y + r + p * 0.75, t, p, b.matt)
        return max(r * 2 + 8, b.breite(t, p, b.art())), (r, r + p * 1.4)
    wert, p = _passt(b, str(h.get("wert") or "–"), 38 * g, _platz(x, y, 38 * g), b.art(True))
    b.schreib(x, y, wert, p, f, b.art(True))
    n, q = _passt(b, str(h.get("name") or ""), 20 * max(0.8, g), _platz(x, y + p * 0.8, 20), b.art())
    if b.a.get("ha_namen", True):
        b.schreib(x, y + p * 0.82, n, q, b.matt)
    return max(b.breite(wert, p, b.art(True)), b.breite(n, q, b.art())), (p * 0.55, p * 0.82 + q * 0.6 if b.a.get("ha_namen", True) else p * 0.55)


def _countdown(e, a, t: dt.datetime) -> str:
    """Eigener Wert „24.12.2027 Weihnachten“, sonst der Countdown aus dem Aussehen."""
    m = re.match(r"(\d{1,2})\.(\d{1,2})\.(\d{4})\s*(.*)", e["w"])
    if m:
        try:
            a = {"countdown_datum": dt.date(int(m[3]), int(m[2]), int(m[1])).isoformat(), "countdown_name": m[4]}
        except ValueError:
            return ""
    return R["countdown_text"](a, t)


def _zone(e, a, t: dt.datetime) -> str:
    """„America/New_York“ oder „Oma=Europe/Rome“, sonst die Zeitzone aus dem Aussehen."""
    name, _, z = e["w"].rpartition("=") if e["w"] else (a.get("zone_name") or "", "", a.get("zone") or "")
    try:
        from zoneinfo import ZoneInfo  # noqa: PLC0415
        return f"{name.strip() or z.split('/')[-1].replace('_', ' ')} {(t if t.tzinfo else t.astimezone()).astimezone(ZoneInfo(z.strip())):%H:%M}" if z.strip() else ""
    except Exception:  # noqa: BLE001
        return ""


def _element(b, e, d, x, seiten):
    """Ein Element malen. Gibt (Breite, Höhe) zurück, Höhe auch als (über, unter der Mitte). None = gerade nichts zu zeigen."""
    a, t, art = b.a, b.jetzt, e["art"]
    g, sk = e["g"] / 100, b.skala
    eigen = R["rgb"](e["f"]) if e["f"] and not b.nacht else None
    f = eigen or b.text
    w = d.get("wetter") or {}

    def z(txt, px, farbe=None, icon="", dick=False):
        return _zeile(b, e["x"], e["y"], txt, px * g * sk, eigen or farbe or b.text, b.art(True) if dick else None, icon, eigen or b.akzent) if txt else None
    if art == "uhr":
        return _uhr(b, e, g, f)
    if art == "analog":
        return _analog(b, e, g, f)
    if art == "woche":
        return _woche(b, e, g, eigen or b.akzent)
    if art == "datum":
        return z(R["datum_text"](a, t), 28, b.matt)
    if art == "gruss":
        return z(R["gruss_text"](a, t), 27, b.akzent)
    if art == "text":
        zeilen = R["umbruch"](b, e["w"], 26 * g * sk, _platz(e["x"], e["y"], 26 * g * 2), b.art(), 3) if e["w"] else []
        return _liste(b, e, zeilen, 26 * g * sk, lambda s, y: b.schreib(e["x"], y, s, 26 * g * sk, f) or b.breite(s, 26 * g * sk, b.art())) if zeilen else None
    if art == "zone":
        return z(_zone(e, a, t), 25, b.matt)
    if art == "countdown":
        return z(_countdown(e, a, t), 25, b.akzent)
    if art == "mond":
        ph, name = R["mond_phase"](t)
        r = 20 * g
        b.mond(e["x"], e["y"], r, ph, f)
        tx, p = _passt(b, name, 19 * max(0.8, g), _platz(e["x"], e["y"] + r + 14, 20), b.art())
        b.schreib(e["x"], e["y"] + r + p * 0.8, tx, p, b.matt)
        return max(2 * r, b.breite(tx, p, b.art())), (r, r + p * 1.4)
    if art == "jahr":
        tag, ganz = t.timetuple().tm_yday, 366 if (t.year % 4 == 0 and t.year % 100) or t.year % 400 == 0 else 365
        br, px = min(190 * g, _platz(e["x"], e["y"], 40 * g)), 20 * g
        b.schreib(e["x"], e["y"] - 9 * g, f"Tag {tag} von {ganz}", px, b.matt)
        b.kasten(e["x"] - br / 2, e["y"] + 9 * g, br, 5 * g, 2.5 * g, b.matt, 60)
        b.kasten(e["x"] - br / 2, e["y"] + 9 * g, max(5 * g, br * tag / ganz), 5 * g, 2.5 * g, eigen or b.akzent)
        return br, 40 * g
    if art == "wetter":
        return z(R["grad"](w["temp"], a), 34, None, R["wetter_symbol"](w.get("icon"))) if w.get("temp") is not None else None
    if art == "wettertext":
        return z(str(w.get("desc") or ""), 25)
    if art == "minmax":
        return z(f"{R['grad'](w['min'], a)} bis {R['grad'](w['max'], a)}", 24, b.matt) if w.get("min") is not None and w.get("max") is not None else None
    if art == "regen":
        return z(f"{round(float(w['rain']))} %", 24, None, "w_regen") if w.get("rain") is not None else None
    if art == "wind":
        return z(f"{round(float(w['wind']))} km/h", 24, None, "w_wind") if w.get("wind") is not None else None
    if art in ("termin", "termine"):
        return _termine(b, e, g, f, d, 1 if art == "termin" else max(2, min(6, a.get("termine_anzahl") or 3)))
    if art == "aufgaben":
        px, l = 24 * g * sk, [str(s) for s in d.get("aufgaben") or []][:max(1, min(6, a.get("aufgaben_anzahl") or 3))]
        return _liste(b, e, l, px, lambda s, y: _zeile(b, e["x"], y, "·  " + s, px, f)[0]) if l else None
    if art == "timer":
        l = [i for i in x.get("timer") or [] if i.get("due")]
        if not l:
            return None
        rest = max(0, min(i["due"] for i in l) - t.timestamp())
        return z(f"{math.ceil(rest / 60)} Min" if rest < 5400 else f"{int(rest // 3600)} Std {int(rest % 3600 // 60)} Min", 27, None, "timer", True)
    if art == "meldung":
        return z(str(d.get("meldung") or ""), 23, b.akzent) if a.get("popups", True) else None
    if art == "akku":
        ak = x.get("akku")
        return z(f"{ak} %" + (" lädt" if x.get("laedt") else ""), 24, None, "akku") if ak is not None else None
    if art == "ha":
        return _ha(b, e, g, f, d)
    if art == "knopf":
        r = 38 * g
        apps = R["APPS"]
        ic, name = KNOPF.get(e["t"]) or (apps.SYMBOL.get(e["t"], "apps"), apps.KURZ.get(e["t"], R["SEITEN_NAMEN"].get(e["t"], "Knopf")))
        b.rund(e["x"], e["y"], r, eigen or b.akzent)
        b.icon(ic, e["x"], e["y"], r, b.text)
        p = 19 * max(0.8, min(1.4, g))
        b.schreib(e["x"], e["y"] + r + p * 0.75, name, p, b.matt)
        return max(2 * r + 8, b.breite(name, p, b.art())), (r, r + p * 1.4)
    if art == "kreis":
        r = 28 * g
        alt = b.a
        if e["f"]:
            b.a = {**a, "kreis_farbe": e["f"]}
        n = len(b.flaechen)
        R["_kreis"](b, e["x"], e["y"], r)
        del b.flaechen[n:]  # Antippen regelt das Element selbst
        b.a = alt
        return 2 * r, 2 * r
    return None


def malen(b, d: dict, x: dict | None = None, seiten=("uhr",), probe: bool = False):
    """Alle Elemente malen. probe = im Designer: Leeres bekommt einen Platzhalter, damit man es sieht und schieben kann."""
    a, x = b.a, x or {}
    felder = list(a.get("eigen") or [])
    if b.nacht and a.get("nacht_nur_uhr", True):
        felder = [e for e in felder if e["art"] in ("uhr", "analog")][:1] or [_e("uhr", 233, 233)]
    b.kisten, tipps = [], []
    for i, e in enumerate(felder):
        if b.nacht and e["art"] in ("uhr", "analog"):
            e = {**e, "g": e["g"] * (a.get("nacht_uhr_groesse") or 100) / 100}
        g = _element(b, e, d, x, seiten)
        if not g:
            if not probe:
                continue
            g = _zeile(b, e["x"], e["y"], BEISPIEL.get(e["art"], ARTEN[e["art"]][0]), 24 * e["g"] / 100, b.matt)
        w, h = g
        oben, unten = h if isinstance(h, tuple) else (h / 2, h / 2)
        k = [i, round(e["x"] - w / 2), round(e["y"] - oben), round(w), round(oben + unten)]
        b.kisten.append(k)
        was = _aktion(b, e["t"], seiten)
        if e["art"] == "ha" and not was and e["w"].split(".")[0] in R["SCHALTBAR"]:
            was = "ha:" + (e["w"] if len(e["w"]) <= 44 else R["APPS"].kurz(e["w"]))
        elif e["art"] == "meldung" and e["t"] == "meldungen" and d.get("meldung_id"):
            was = f"auf:meldungen:{d['meldung_id']}"
        if was:
            dx, dy = max(0, 60 - k[3]) / 2, max(0, 52 - k[4]) / 2  # mit dem Finger treffbar
            tipps.append((k[1] - dx - 4, k[2] - dy - 4, k[3] + 2 * dx + 8, k[4] + 2 * dy + 8, was))
    for t in tipps[::-1][:MAX_TIPP]:  # das oberste zuerst
        b.tipp(*t)


def freier_platz(kisten: list[list], hoehe: float = 50) -> tuple[int, int]:
    """Die Mitte der größten Lücke von oben nach unten (für „füg das Wetter hinzu“)."""
    belegt = sorted((k[2] - 4, k[2] + k[4] + 4) for k in kisten)
    luecken, y = [], 34.0
    for o, u in belegt:
        if o > y:
            luecken.append((o - y, (y + o) / 2))
        y = max(y, u)
    luecken.append((432 - y, (y + 432) / 2))
    passend = [l for l in luecken if l[0] >= hoehe]
    l = min(passend, key=lambda l: abs(l[1] - 250)) if passend else max(luecken)
    return 233, int(max(50, min(416, l[1])))
