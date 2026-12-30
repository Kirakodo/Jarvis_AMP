"""Seiten zum Öffnen auf dem runden Display: Timer, Musik, Licht, Kameras und mehr (gehört zu jarvis_rund.py).

Jede Seite ist eine Malfunktion f(b, x): b = Blatt (Leinwand), x = Daten der Seite. x["s"] ist die Seite beim Blättern, x["arg"] eine
Einzelansicht (z. B. eine Lampe), x["live"] sagt, ob das Gerät laufende Zeiten selbst malt (Firmware ab Stufe 2).

Was ein Tippen tut, steht als Text an der Fläche:
  auf:<seite>[:<arg>]      Seite öffnen oder blättern
  x:<seite>:<tat>[:<wert>] etwas tun, danach wird die Seite neu gemalt
  tipp:<ziel>:<Titel>      Tastatur am Gerät öffnen (zahl: nur Ziffern), das Getippte kommt als Ereignis „eingabe“ zurück (Firmware ab Stufe 3)
  lokal:wlan               WLAN-Liste am Gerät öffnen (ab Stufe 3)
  x:v|r|z:<seite>          vor, rück, zurück: Wischen auf einer offenen Seite, wohin steht in b.gesten
  klingel:<tat>:<id>       klingelnden Timer oder Wecker beenden bzw. verschieben

jarvis_rund.py ruft einmal anschliessen() auf und gibt so Leinwand und Hilfen herein. Ältere Firmware kennt höchstens MAX_TIPP Flächen je Bild.
"""
from __future__ import annotations

import calendar
import datetime as dt
import hashlib
import math
import random
import time
from array import array

N = 466
M = N / 2
MAX_TIPP = 14
SEITEN_NAMEN = {"apps": "Alle Funktionen", "timer": "Timer", "stoppuhr": "Stoppuhr", "wecker": "Wecker", "fokus": "Fokus-Timer", "musik": "Musik", "licht": "Licht",
                "szenen": "Szenen", "vorhersage": "Vorhersage", "sonne": "Sonne und Mond", "kalender": "Kalender", "einkauf": "Einkauf", "aufgaben": "Aufgaben",
                "notizen": "Notizen", "meldungen": "Meldungen", "kamera": "Kameras", "welt": "Weltuhr", "zaehler": "Zähler", "wuerfel": "Würfel", "lampe": "Lampe",
                "system": "Server", "cluster": "Cluster", "design": "Aussehen", "geraet": "Gerät"}
KURZ = {"vorhersage": "Vorhers.", "sonne": "Sonne", "fokus": "Fokus", "meldungen": "Meldung", "system": "Server", "wetter": "Wetter", "heute": "Heute", "zuhause": "Zuhause", "apps": "Alles"}
SYMBOL = {"apps": "apps", "timer": "timer", "stoppuhr": "stoppuhr", "wecker": "wecker", "fokus": "fokus", "musik": "musik", "licht": "bulb", "szenen": "szene",
          "vorhersage": "w_heiter", "sonne": "sonnenlauf", "kalender": "cal", "einkauf": "korb", "aufgaben": "aufgabe", "notizen": "note", "meldungen": "bell",
          "kamera": "cam", "welt": "globe", "zaehler": "zaehler", "wuerfel": "wuerfel", "lampe": "lampe", "system": "server", "cluster": "netz", "design": "brush", "geraet": "chip",
          "wetter": "cloud", "heute": "news", "zuhause": "home"}
# So oft (Sekunden) wird eine offene Seite von selbst frisch gemalt. Was hier fehlt, ändert sich nur durch Tippen oder die Minute.
LEBENDIG = {"musik": 5, "system": 5, "cluster": 5, "kamera": 6, "licht": 10, "timer": 5, "stoppuhr": 3, "fokus": 5, "einkauf": 30, "aufgaben": 30, "klingel": 5, "sonne": 60, "meldungen": 15}
LIVE_ZEIT = ("timer", "stoppuhr", "fokus")  # malt das Gerät die Zeit selbst, reicht hier seltener
FARBEN = ("#22d3ee", "#3b82f6", "#a78bfa", "#f472b6", "#ff5a4f", "#ffb347", "#facc15", "#5cffb0")
LAMPE = (("#ffffff", "Weiß"), ("#ffd9a0", "Warm"), ("#ff9a3c", "Kerze"), ("#ff2a1a", "Rot"), ("#2aff6a", "Grün"), ("#3a6bff", "Blau"), ("#c04bff", "Lila"))
ROT, GRUEN, GELB, BLAU = (255, 90, 79), (52, 211, 153), (255, 197, 49), (59, 130, 246)
DUNKEL = (4, 12, 20)
TIMER_MIN = (1, 3, 5, 10, 15, 20, 30, 45, 60)
MONATE = ("Januar", "Februar", "März", "April", "Mai", "Juni", "Juli", "August", "September", "Oktober", "November", "Dezember")
WOCHE = ("Mo", "Di", "Mi", "Do", "Fr", "Sa", "So")

Blatt = kuerzen = umbruch = sehne = rgb = _mix = _hex = grad = wetter_symbol = mond_phase = _hintergrund = jetzt = None


def anschliessen(g: dict):
    """Leinwand und Hilfen aus jarvis_rund.py übernehmen."""
    for k in ("Blatt", "kuerzen", "umbruch", "sehne", "rgb", "_mix", "_hex", "grad", "wetter_symbol", "mond_phase", "_hintergrund", "jetzt"):
        globals()[k] = g[k]


def kurz(t) -> str:
    """Kurzer, fester Name für etwas aus einer Liste (Entitäten und Texte sind für eine Tippfläche zu lang)."""
    return hashlib.sha1(str(t).encode()).hexdigest()[:8]


def dauer(sek: float) -> str:
    s = max(0, int(sek))
    return f"{s // 3600}:{s // 60 % 60:02d}:{s % 60:02d}" if s >= 3600 else f"{s // 60}:{s % 60:02d}"


# ---------------------------------------------------------------- Bauteile


def grund(b):
    """Hintergrund der Seiten, einstellbar."""
    art = b.a.get("seiten_hintergrund") or "verlauf"
    if art == "wie_uhr":
        b.wand()
    elif art != "schwarz":
        b.b.paste(_hintergrund("verlauf", b.akzent, (0, 0, 0)))


def kopf(b, titel: str, zurueck: str = "auf:apps"):
    grund(b)
    t = kuerzen(b, titel, 25, 220, b.art(True))
    w = b.breite(t, 25, b.art(True))
    b.icon("zurueck", M - w / 2 - 17, 44, 24, b.akzent)
    b.schreib(M + 6, 44, t, 25, b.akzent, b.art(True))
    b.tipp(93, 6, 280, 64, zurueck)


def fuss(b, seite: str, s: int, n: int, mitte: str = "", was: str = "", vor: str = ""):
    """Unten: ‹ Mitte ›. vor = Zusatz vor der Seitennummer (z. B. eine Einzelansicht)."""
    if n > 1:
        b.gesten = {"v": f"{vor}{(s + 1) % n}", **({"r": f"{vor}{s - 1}"} if s else {})}  # hoch wischen blättert weiter, runter zurück
        for dx, ic, z in ((-74, "zurueck", (s - 1) % n), (74, "vor", (s + 1) % n)):
            b.icon(ic, M + dx, 416, 30, b.text)
            b.tipp(M + dx - 34, 386, 68, 64, f"auf:{seite}:{vor}{z}")
    if mitte or n > 1:
        b.schreib(M, 416, mitte or f"{s + 1} / {n}", 22, b.akzent if was else b.matt, b.art(bool(was)))
    if was:
        b.tipp(M - 38 if n > 1 else M - 90, 390, 76 if n > 1 else 180, 60, was)


def knopf(b, x, y, r, ic, was, an=False, farbe=None, name="", px=None):
    f = farbe or b.akzent
    b.rund(x, y, r, f, an)
    b.icon(ic, x, y, px or r, DUNKEL if an else b.text)
    if name:
        b.schreib(x, y + r + 14, name, 19, b.matt)
    if was:
        b.tipp(x - r - 5, y - r - 5, 2 * r + 10, 2 * r + (28 if name else 10), was)


def taste(b, x, y, w, h, t, was, an=False, farbe=None, px=25):
    f = farbe or b.akzent
    if an:
        b.kasten(x - w / 2, y - h / 2, w, h, h / 2, f, 230)
    else:
        b.karte(x - w / 2, y - h / 2, w, h, h / 2, False, f)
    b.schreib(x, y, kuerzen(b, t, px, w - 16, b.art(True)), px, DUNKEL if an else b.text, b.art(True))
    b.tipp(x - w / 2 - 4, y - h / 2 - 5, w + 8, h + 10, was)


def leer(b, *zeilen):
    z = [s for t in zeilen for s in umbruch(b, t, 26, 340, b.art(), 4)]
    for i, s in enumerate(z):
        b.schreib(M, M + (i - (len(z) - 1) / 2) * 34, s, 26, b.text if i == 0 else b.matt)


def liste(b, zeilen: list[dict], s: int, seite: str, je: int = 5, **fuss_k) -> int:
    """Zeilen mit icon, text, rechts, was, an, mehr (= Tipp rechts). Gibt die wirklich gezeigte Seitennummer zurück."""
    n = max(1, math.ceil(len(zeilen) / je))
    s = max(0, min(s, n - 1))
    for i, z in enumerate(zeilen[s * je:s * je + je]):
        y = 104 + i * 62
        w = min(396, min(sehne(y - 24, 10), sehne(y + 24, 10)))
        x0, an = M - w / 2, bool(z.get("an"))
        b.karte(x0, y - 26, w, 52, 18, an)
        x = x0 + 20
        if z.get("icon"):
            b.icon(z["icon"], x + 12, y, 28, b.text if an or "an" not in z else b.matt)
            x += 38
        platz = x0 + w - 18 - x
        if z.get("mehr"):
            b.icon("vor", x0 + w - 24, y, 24, b.matt)
            platz -= 32
        if z.get("rechts"):
            r = kuerzen(b, z["rechts"], 21, platz * 0.5, b.art(True))
            b.schreib(x + platz, y, r, 21, b.text if an else b.matt if "an" in z else b.akzent, b.art(True), "rm")
            platz -= b.breite(r, 21, b.art(True)) + 12
        b.schreib(x, y, kuerzen(b, z.get("text") or "", 24, platz, b.art()), 24, anker="lm")
        if z.get("was"):
            b.tipp(x0, y - 29, w - (64 if z.get("mehr") else 0), 58, z["was"])
        if z.get("mehr"):
            b.tipp(x0 + w - 64, y - 29, 64, 58, z["mehr"])
    fuss(b, seite, s, n, **fuss_k)
    return s


def neu(x, ziel: str, titel: str) -> dict:
    """Knopf „+ Neu“ unter einer Liste, öffnet die Tastatur am Gerät. Ältere Firmware hat keine."""
    return {"mitte": "+ Neu", "was": f"tipp:{ziel}:{titel}"} if x.get("stufe", 3) >= 3 else {}


def neu_taste(b, x, ziel: str, titel: str):
    if x.get("stufe", 3) >= 3:
        taste(b, M, 366, 180, 56, "+ Neu", f"tipp:{ziel}:{titel}", an=True)


def bogen(b, r, dicke, von, bis, farbe, alpha=255):
    """von/bis in Umdrehungen ab 12 Uhr."""
    k = 2  # Leinwand in doppelter Größe
    b.d.arc(((M - r) * k, (M - r) * k, (M + r) * k, (M + r) * k), von * 360 - 90, bis * 360 - 90, fill=(*farbe[:3], alpha), width=int(dicke * k))


def zeit_gross(b, x, art: int, von: float, bis: float, y: float, stand: float):
    """Laufende Zeit. Kann das Gerät sie selbst malen, bleibt der Platz frei, sonst steht hier der Stand von jetzt."""
    if x.get("live"):
        b.live = [art, int(von), int(bis), int(y), _hex(b.akzent)]
        return
    if art == 1 and bis > von:
        bogen(b, 222, 8, 0, 1, b.akzent, 40)
        bogen(b, 222, 8, 0, max(0.004, min(1, (bis - time.time()) / (bis - von))), b.akzent)
    b.schreib(M, y, dauer(stand), 96, art=b.art())


# ---------------------------------------------------------------- Übersicht


def s_apps(b, x):
    alle = [s for s in x["apps"] if s in SYMBOL]
    n = max(1, math.ceil(len(alle) / 9))
    s = max(0, min(x["s"], n - 1))
    grund(b)
    b.schreib(M, 38, "Alle Funktionen", 25, b.akzent, b.art(True))
    b.tipp(133, 0, 200, 58, "seite:uhr")
    for i, k in enumerate(alle[s * 9:s * 9 + 9]):
        knopf(b, M + (i % 3 - 1) * 116, 104 + i // 3 * 110, 37, SYMBOL[k], "seite:" + k if k in x["wisch"] else "auf:" + k, name=KURZ.get(k, SEITEN_NAMEN.get(k, k)), px=38)
    fuss(b, "apps", s, n)


# ---------------------------------------------------------------- Zeit


def s_timer(b, x):
    lauf = [i for i in x.get("timer") or [] if i["kind"] == "timer"]
    if not lauf or x["arg"] == "neu":
        kopf(b, "Timer stellen", "auf:timer" if lauf else "auf:apps")
        for i, m in enumerate(TIMER_MIN):
            xx, y = M + (i % 3 - 1) * 112, 124 + i // 3 * 108
            b.rund(xx, y, 45, b.akzent, False)
            b.schreib(xx, y - 5, str(m), 42, art=b.art(True))
            b.schreib(xx, y + 24, "Min", 18, b.matt)
            b.tipp(xx - 52, y - 50, 104, 100, f"x:timer:neu:{m}")
        if x.get("stufe", 3) >= 3:
            taste(b, M, 422, 150, 42, "Andere Zeit", "zahl:timer:Minuten", px=21)
        return
    s = max(0, min(x["s"], len(lauf) - 1))
    t = lauf[s]
    kopf(b, t["text"] or "Timer")
    zeit_gross(b, x, 1, t["von"], t["due"], 176, t["due"] - time.time())
    b.schreib(M, 246, f"bis {dt.datetime.fromtimestamp(t['due'], b.jetzt.tzinfo):%H:%M} Uhr", 25, b.matt)
    taste(b, M - 82, 306, 148, 58, "+1 Min", f"x:timer:plus:{t['id']}")
    taste(b, M + 82, 306, 148, 58, "Stopp", f"x:timer:weg:{t['id']}", farbe=ROT)
    taste(b, M, 366, 170, 46, "Neuer Timer", "auf:timer:neu", px=22)
    fuss(b, "timer", s, len(lauf))


def s_stoppuhr(b, x):
    st = x["stoppuhr"]
    kopf(b, "Stoppuhr")
    laeuft = bool(st["ab"])
    stand = st["summe"] + (time.time() - st["ab"] if laeuft else 0)
    if laeuft:
        zeit_gross(b, x, 2, time.time() - stand, 0, 150, stand)
    else:
        b.schreib(M, 150, dauer(stand), 96)
    r = st["runden"]
    for i, v in enumerate(reversed(r[-2:])):
        b.schreib(M, 226 + i * 30, f"Runde {len(r) - i}:  {dauer(v)}", 23, b.matt)
    knopf(b, M - 92, 330, 40, "refresh" if not laeuft else "plus", "x:stoppuhr:null" if not laeuft else "x:stoppuhr:runde", name="Auf null" if not laeuft else "Runde")
    knopf(b, M + 40, 330, 52, "pause" if laeuft else "play", "x:stoppuhr:los", an=True, farbe=ROT if laeuft else GRUEN, name="Anhalten" if laeuft else "Start")


def s_wecker(b, x):
    kopf(b, "Wecker")
    h, m = x["stell"]
    for xx, v, k in ((M - 84, h, "h"), (M + 84, m, "m")):
        b.icon("plus", xx, 100, 34, b.akzent)
        b.schreib(xx, 172, f"{v:02d}", 104, art=b.art())
        b.icon("minus", xx, 244, 34, b.akzent)
        b.tipp(xx - 66, 72, 132, 76, f"x:wecker:{k}:1")
        b.tipp(xx - 66, 200, 132, 72, f"x:wecker:{k}:-1")
    b.schreib(M, 166, ":", 84)
    taste(b, M, 302, 230, 54, f"Um {h}:{m:02d} wecken", "x:wecker:neu", an=True)
    da = [i for i in x.get("timer") or [] if i["kind"] == "alarm"]
    for i, w in enumerate(da[:2]):
        y, z = 360 + i * 44, dt.datetime.fromtimestamp(w["due"], b.jetzt.tzinfo)
        t = f"{WOCHE[z.weekday()]} {z:%H:%M}" + (f"  {w['text']}" if w["text"] else "")
        t = kuerzen(b, t, 23, 190, b.art())
        b.icon("bell", M - 122, y, 24, b.akzent)
        b.schreib(M - 100, y, t, 23, anker="lm")
        b.icon("muell", M + 118, y, 25, b.matt)
        b.tipp(M + 84, y - 22, 66, 44, f"x:wecker:weg:{w['id']}")
    if not da:
        b.schreib(M, 362, "Kein Wecker gestellt", 23, b.matt)


def s_fokus(b, x):
    f, a = x["fokus"], b.a
    kopf(b, "Fokus-Timer")
    if not f.get("bis"):
        b.icon("fokus", M, 142, 100, b.akzent)
        b.schreib(M, 224, f"{a.get('fokus_min', 25)} Minuten arbeiten,", 27)
        b.schreib(M, 256, f"dann {a.get('fokus_pause', 5)} Minuten Pause", 25, b.matt)
        taste(b, M, 326, 190, 62, "Los", "x:fokus:los", an=True)
        return
    pause = f["art"] == "pause"
    b.schreib(M, 100, "Pause" if pause else f"Runde {f['runde']}", 27, GRUEN if pause else b.matt, b.art(True))
    zeit_gross(b, x, 1, f["von"], f["bis"], 184, f["bis"] - time.time())
    b.schreib(M, 254, "Aufstehen, kurz bewegen" if pause else "Nicht ablenken lassen", 24, b.matt)
    taste(b, M - 84, 326, 152, 60, "Weiter", "x:fokus:weiter")
    taste(b, M + 84, 326, 152, 60, "Beenden", "x:fokus:ende", farbe=ROT)


def s_welt(b, x):
    from zoneinfo import ZoneInfo  # noqa: PLC0415
    kopf(b, "Weltuhr")
    da, basis = [], b.jetzt if b.jetzt.tzinfo else b.jetzt.astimezone()
    for z in str(b.a.get("welt_zonen") or "").replace(";", ",").split(","):
        name, _, z = z.rpartition("=")  # „Oma=Europe/Rome“ oder nur die Zeitzone
        z = z.strip().replace(" ", "_")
        try:
            t = basis.astimezone(ZoneInfo(z)) if z else None
        except Exception:  # noqa: BLE001
            t = None
        if t:
            da.append((name.strip() or z.split("/")[-1].replace("_", " "), t))
    if not da:
        return leer(b, "Keine Orte gewählt.", "In Jarvis unter Aussehen, Seiten, Weltuhr eintragen.")
    zeilen = [{"icon": "mond" if t.hour < 6 or t.hour >= 20 else "sun", "text": n,
               "rechts": f"{t:%H:%M}" + ("" if t.date() == basis.date() else " +1" if t.date() > basis.date() else " -1")} for n, t in da]
    liste(b, zeilen, x["s"], "welt")
    return None


def s_kalender(b, x):
    m = max(-24, min(24, x["s0"]))
    j, mo = divmod(b.jetzt.year * 12 + b.jetzt.month - 1 + m, 12)
    mo += 1
    kopf(b, f"{MONATE[mo - 1]} {j}")
    da, wochen = set(x.get("tage") or ()), calendar.Calendar().monthdatescalendar(j, mo)
    dx, dy = 48, 46 if len(wochen) < 6 else 40
    for i, w in enumerate(WOCHE):
        b.schreib(M + (i - 3) * dx, 92, w, 20, b.matt, b.art(True))
    for r, w in enumerate(wochen):
        for i, t in enumerate(w):
            if t.month != mo:
                continue
            xx, y = M + (i - 3) * dx, 130 + r * dy
            heute = t == b.jetzt.date()
            if heute:
                b.kreis(xx, y, 19, b.akzent)
            b.schreib(xx, y, str(t.day), 25, DUNKEL if heute else b.matt if i > 4 else b.text, b.art(heute))
            if t.isoformat() in da:
                b.kreis(xx, y + 17, 3, DUNKEL if heute else b.akzent)
    for dx2, ic, z in ((-74, "zurueck", m - 1), (74, "vor", m + 1)):
        b.gesten = {**getattr(b, "gesten", {}), ("r" if ic == "zurueck" else "v"): str(z)}
        b.icon(ic, M + dx2, 416, 30)
        b.tipp(M + dx2 - 34, 386, 68, 64, f"auf:kalender:{z}")
    b.schreib(M, 416, "Heute", 22, b.akzent if m else b.matt, b.art(True))
    b.tipp(M - 38, 390, 76, 60, "auf:kalender:0" if m else "seite:heute" if "heute" in x["wisch"] else "auf:heute")


# ---------------------------------------------------------------- Zuhause


def s_musik(b, x):
    m = x.get("musik") or {}
    if m.get("bild") is not None:
        b.foto(m["bild"], 62)
        b.icon("zurueck", M, 34, 26)
        b.tipp(133, 0, 200, 62, "auf:apps")
    else:
        kopf(b, "Musik")
    if not m:
        return leer(b, "Hier läuft gerade nichts.", "Spotify in Jarvis verbinden oder in Home Assistant Musik starten.")
    if m.get("bild") is None:
        b.icon("musik", M, 124, 76, b.akzent)
    b.schreib(M, 190, kuerzen(b, m.get("titel") or "Nichts läuft", 34, 370, b.art(True)), 34, art=b.art(True))
    b.schreib(M, 226, kuerzen(b, m.get("wer") or m.get("geraet") or "", 25, 360, b.art()), 25, b.matt if m.get("bild") is None else _mix(b.text, DUNKEL, 0.2))
    if m.get("dauer"):
        teil = min(1.0, (m.get("pos") or 0) / m["dauer"])
        if x.get("live") and m.get("laeuft"):
            b.live = [3, int(time.time() - m["pos"]), int(time.time() - m["pos"] + m["dauer"]), 0, _hex(b.akzent)]
        else:
            bogen(b, 227, 6, 0, 1, b.akzent, 40)
            bogen(b, 227, 6, 0, max(0.004, teil), b.akzent)
    knopf(b, M - 104, 300, 38, "prev", "x:musik:prev")
    knopf(b, M, 300, 50, "pause" if m.get("laeuft") else "play", "x:musik:play", an=True)
    knopf(b, M + 104, 300, 38, "next", "x:musik:next")
    b.icon("minus", M - 84, 396, 32)
    b.icon("plus", M + 84, 396, 32)
    b.icon("speaker", M - 24, 396, 28, b.matt)
    b.schreib(M + 18, 396, f"{round(m['laut'])}" if m.get("laut") is not None else "–", 25, art=b.art(True))
    b.tipp(M - 124, 364, 80, 66, "x:musik:leiser")
    b.tipp(M + 44, 364, 80, 66, "x:musik:lauter")
    return None


def s_licht(b, x):
    alle = x.get("licht")
    if not alle:
        kopf(b, "Licht")
        return leer(b, "Keine Lampen gefunden.", "Home Assistant in Jarvis verbinden.")
    e = next((e for e in alle if kurz(e["id"]) == x["arg"]), None)
    if not e:
        kopf(b, "Licht")
        liste(b, [{"icon": "bulb", "text": e["name"], "rechts": f"{e['hell']} %" if e["an"] and e.get("hell") else "An" if e["an"] else "Aus", "an": e["an"],
                   "was": f"x:licht:um:{kurz(e['id'])}", "mehr": f"auf:licht:{kurz(e['id'])}" if e.get("dimmbar") else ""} for e in alle],
              x["s"], "licht", mitte="Alle aus" if any(e["an"] for e in alle) else "", was="x:licht:aus" if any(e["an"] for e in alle) else "")
        return None
    k = x["arg"]
    kopf(b, e["name"], "auf:licht")
    f = rgb(e["farbe"]) if e.get("farbe") else GELB
    knopf(b, M, 136, 52, "bulb", f"x:licht:um:{k}", an=e["an"], farbe=f, px=62)
    hell = e.get("hell") or 0
    b.karte(M - 170, 214, 340, 58, 29, False)
    if e["an"]:
        b.kasten(M - 170, 214, max(58, 340 * hell / 100), 58, 29, f, 110)
    b.schreib(M - 141, 241, "–", 40, art="fett")
    b.schreib(M + 141, 241, "+", 38, art="fett")
    b.schreib(M, 243, f"{hell} %" if e["an"] else "Aus", 28, art=b.art(True))
    b.tipp(M - 180, 208, 170, 70, f"x:licht:dunkler:{k}")
    b.tipp(M + 10, 208, 170, 70, f"x:licht:heller:{k}")
    if e.get("bunt"):
        for i, c in enumerate(("#ffd9a0", "#ffffff", "#ff3b30", "#ff9500", "#34d399", "#3b82f6", "#a855f7")):
            xx, y = (M + (i - 1.5) * 76, 322) if i < 4 else (M + (i - 5) * 76, 386)
            b.kreis(xx, y, 25, rgb(c))
            b.tipp(xx - 34, y - 31, 68, 62, f"x:licht:farbe:{k}:{c[1:]}")
    elif e.get("warm"):
        taste(b, M - 78, 330, 140, 56, "Warm", f"x:licht:farbe:{k}:warm")
        taste(b, M + 78, 330, 140, 56, "Kalt", f"x:licht:farbe:{k}:kalt")
    return None


def s_szenen(b, x):
    kopf(b, "Szenen")
    if not x.get("szenen"):
        return leer(b, "Keine Szenen gefunden.", "Szenen und Skripte aus Home Assistant stehen hier.")
    liste(b, [{"icon": "szene" if e["id"].startswith("scene.") else "play", "text": e["name"], "was": f"x:szenen:los:{kurz(e['id'])}"} for e in x["szenen"]], x["s"], "szenen")
    return None


def s_kamera(b, x):
    k = x.get("kamera")
    if not k:
        kopf(b, "Kameras")
        return leer(b, "Keine Kamera gefunden.", "Kameras in Jarvis hinzufügen.")
    if k.get("bild") is not None:
        b.foto(k["bild"], 0)
    else:
        grund(b)
        leer(b, "Kein Bild.", k.get("fehler") or "")
    b.d.rounded_rectangle((266, 12, 666, 96), 42, fill=(0, 0, 0, 130))
    b.icon("zurueck", 160, 27, 24)
    b.schreib(M + 8, 27, kuerzen(b, k["name"], 23, 140, b.art(True)), 23, art=b.art(True))
    b.tipp(93, 0, 280, 62, "auf:apps")
    if k["n"] > 1:
        b.d.rounded_rectangle((M * 2 - 230, 774, M * 2 + 230, 890), 58, fill=(0, 0, 0, 130))
        fuss(b, "kamera", k["i"], k["n"])
    return None


# ---------------------------------------------------------------- Wetter und Himmel


def s_vorhersage(b, x):
    kopf(b, x.get("ort") or "Vorhersage")
    v, a = x.get("vorhersage") or {}, b.a
    if not v.get("tage"):
        return leer(b, "Keine Vorhersage da.", "Ort in Jarvis einstellen.")
    for i, h in enumerate(v["stunden"][:5]):
        xx = M + (i - 2) * 76
        b.schreib(xx, 88, h["zeit"], 19, b.matt)
        b.icon(wetter_symbol(h["icon"]), xx, 120, 40, b.akzent)
        b.schreib(xx, 154, grad(h["temp"], a), 26, art=b.art(True))
        b.schreib(xx, 178, f"{h['regen']} %" if h.get("regen") else "", 17, b.akzent)
    b.linie(M - 170, 198, M + 170, 198, 1.2, b.matt, 90)
    werte = [t["min"] for t in v["tage"]] + [t["max"] for t in v["tage"]]
    lo, hi = min(werte), max(werte)
    for i, t in enumerate(v["tage"][:5]):
        y = 224 + i * 41
        w = min(360, sehne(y + 16, 16))
        x0, x1 = M - w / 2, M + w / 2
        b.schreib(x0, y, t["name"], 23, b.text, b.art(True), "lm")
        b.icon(wetter_symbol(t["icon"]), x0 + 80, y, 32, b.akzent)
        b.schreib(x0 + 124, y, grad(t["min"], a), 22, b.matt, anker="mm")
        b.schreib(x1, y, grad(t["max"], a), 23, art=b.art(True), anker="rm")
        l0, l1 = x0 + 146, x1 - 44
        k = (l1 - l0) / max(1, hi - lo)
        b.linie(l0, y, l1, y, 6, b.matt, 50)
        b.linie(l0 + (t["min"] - lo) * k, y, l0 + (t["max"] - lo) * k, y, 6, b.akzent)
    return None


def s_sonne(b, x):
    kopf(b, "Sonne und Mond")
    v = x.get("vorhersage") or {}
    auf, unter = v.get("auf"), v.get("unter")
    if auf and unter:
        t = b.jetzt.timestamp()
        p = (t - auf) / max(1, unter - auf)
        r, cy = 146, 236
        b.d.arc(((M - r) * 2, (cy - r) * 2, (M + r) * 2, (cy + r) * 2), 180, 360, fill=(*b.matt, 90), width=6)
        if 0 < p < 1:
            b.d.arc(((M - r) * 2, (cy - r) * 2, (M + r) * 2, (cy + r) * 2), 180, 180 + 180 * p, fill=(*b.akzent, 255), width=8)
        w = math.pi * (1 - max(0, min(1, p)))
        sx, sy = M + math.cos(w) * r, cy - math.sin(w) * r
        b.kreis(sx, sy, 24, GELB, 60)
        b.kreis(sx, sy, 13, GELB if 0 < p < 1 else b.matt)
        z = b.jetzt.tzinfo
        rest = auf - t if p < 0 else unter - t
        b.schreib(M, 172, "Sonnenuntergang in" if 0 < p < 1 else "Aufgang in" if p < 0 else "Die Sonne ist", 21, b.matt)
        b.schreib(M, 206, f"{int(rest // 3600)} Std {int(rest // 60 % 60)} Min" if p < 1 else "untergegangen", 31, art=b.art(True))
        for xx, n, s in ((M - r + 6, "Aufgang", auf), (M + r - 6, "Untergang", unter)):
            b.schreib(xx, 264, n, 20, b.matt)
            b.schreib(xx, 290, f"{dt.datetime.fromtimestamp(s, z):%H:%M}", 27, art=b.art(True))
        b.schreib(M, 290, f"{int((unter - auf) // 3600)} Std hell", 20, b.matt)
    else:
        b.schreib(M, 180, "Ort in Jarvis einstellen", 25, b.matt)
    ph, name = mond_phase(b.jetzt)
    b.mond(M - 58, 360, 32, ph)
    b.schreib(M - 12, 348, name[:1].upper() + name[1:], 24, art=b.art(True), anker="lm")
    b.schreib(M - 12, 374, f"{round((1 - math.cos(2 * math.pi * ph)) * 50)} % hell", 20, b.matt, anker="lm")


# ---------------------------------------------------------------- Listen


def s_einkauf(b, x):
    kopf(b, "Einkauf")
    e = x.get("einkauf")
    if not e:
        if e is not None:
            neu_taste(b, x, "einkauf", "Einkauf")
        return leer(b, "Die Einkaufsliste ist leer." if e is not None else "Keine Einkaufsliste.", "Sag: Hey Jarvis, setz Milch auf die Liste." if e is not None else "Eine Liste in Home Assistant anlegen.")
    liste(b, [{"icon": "offen", "text": t, "was": f"x:einkauf:ab:{kurz(t)}"} for t in e], x["s"], "einkauf", **neu(x, "einkauf", "Einkauf"))
    return None


def s_aufgaben(b, x):
    kopf(b, "Aufgaben")
    e = x.get("aufgaben")
    if not e:
        neu_taste(b, x, "aufgaben", "Neue Aufgabe")
        return leer(b, "Alles erledigt.", "Neue Aufgabe: einfach Jarvis sagen.")
    liste(b, [{"icon": "offen", "text": t["text"], "rechts": t.get("wann") or "", "was": f"x:aufgaben:ab:{t['id']}"} for t in e], x["s"], "aufgaben", **neu(x, "aufgaben", "Neue Aufgabe"))
    return None


def s_notizen(b, x):
    kopf(b, "Notizen")
    e = x.get("notizen")
    if not e:
        neu_taste(b, x, "notizen", "Neue Notiz")
        return leer(b, "Noch keine Notizen.", "Sag: Hey Jarvis, merk dir eine Notiz.")
    liste(b, [{"icon": "note", "text": t["text"], "was": f"x:notizen:lies:{t['id']}"} for t in e], x["s"], "notizen", **neu(x, "notizen", "Neue Notiz"))
    return None


MELD_SYMBOL = {"erinnerung": "wecker", "kamera": "cam", "mail": "mail", "system": "server", "github": "chip", "antwort": "chat", "einkauf": "korb", "update": "refresh", "play": "play"}


def s_meldungen(b, x):
    """Liste -> eine Meldung (hoch/runter wischen blättert durch alle) -> alle passenden Aktionen dazu."""
    e = x.get("meldungen") or []
    kennung, _, rest = x["arg"].partition(":")
    i = next((i for i, m in enumerate(e) if m["id"] == kennung), None)
    if i is None:
        kopf(b, "Meldungen")
        if not e:
            if x.get("versteckt"):
                taste(b, M, 366, 250, 52, "Ausgeblendete zeigen", "x:meldungen:holen", px=22)
            return leer(b, "Keine Meldungen.")
        liste(b, [{"icon": MELD_SYMBOL.get(m["art"], "bell"), "text": m["text"], "an": m["neu"],
                   "rechts": f"{dt.datetime.fromtimestamp(m['t'], b.jetzt.tzinfo):%H:%M}", "was": f"auf:meldungen:{m['id']}"} for m in e],
              x["s"], "meldungen", mitte="Alle weg", was="x:meldungen:alle")
        return None
    m, k, liste_s = e[i], e[i]["id"], i // 5
    if rest.startswith("a"):
        kopf(b, "Aktionen", f"auf:meldungen:{k}")
        s = rest.partition(":")[2]
        liste(b, m["aktionen"], int(s) if s.isdigit() else 0, "meldungen", vor=f"{k}:a:")
        b.gesten = {**getattr(b, "gesten", {}), "z": k}
        return None
    kopf(b, m["titel"] or "Jarvis", f"auf:meldungen:{liste_s}")
    z = umbruch(b, m["text"], 26, 372, b.art(), 60)
    seiten = [z[j:j + 5] for j in range(0, len(z), 5)] or [[]]
    s = int(rest[1:]) % len(seiten) if rest[:1] == "t" and rest[1:].isdigit() else 0
    t = f"{dt.datetime.fromtimestamp(m['t'], b.jetzt.tzinfo):%H:%M}" + (f"  ·  Text {s + 1} von {len(seiten)}" if len(seiten) > 1 else "")
    b.icon(MELD_SYMBOL.get(m["art"], "bell"), M - b.breite(t, 21, b.art()) / 2 - 18, 86, 24, ROT if m["art"] == "alarm" else b.akzent)
    b.schreib(M + 8, 86, t, 21, b.matt)
    for j, zeile in enumerate(seiten[s]):
        b.schreib(M, 124 + (5 - len(seiten[s])) * 14 + j * 33, zeile, 26)
    if len(seiten) > 1:
        b.tipp(40, 100, 386, 172, f"auf:meldungen:{k}:t{(s + 1) % len(seiten)}")
    erste = next((a for a in m["aktionen"] if a.get("haupt") and not a.get("rechts")), None)
    if erste:
        taste(b, M, 305, 310, 54, erste["text"], erste["was"], an=True)
    for xx, ic, was in ((M - 86, "speaker", f"x:meldungen:lies:{k}"), (M, "apps", f"auf:meldungen:{k}:a"), (M + 86, "haken", f"x:meldungen:weg:{k}")):
        knopf(b, xx, 365 if erste else 330, 27, ic, was, px=30)
    b.gesten = {"z": str(liste_s), "v": e[(i + 1) % len(e)]["id"], **({"r": e[i - 1]["id"]} if i else {})}
    if len(e) > 1:
        for dx, ic, j in ((-62, "zurueck", i - 1), (62, "vor", (i + 1) % len(e))):
            b.icon(ic, M + dx, 424, 28, b.text)
            b.tipp(M + dx - 30, 400, 60, 60, f"auf:meldungen:{e[j]['id']}")
    b.schreib(M, 424, f"{i + 1} / {len(e)}", 21, b.matt)
    return None


# ---------------------------------------------------------------- Kleines


def s_zaehler(b, x):
    kopf(b, "Zähler")
    n = str(x["zaehler"])
    b.schreib(M, 180, n, 150 if len(n) < 4 else 110, art=b.art())
    b.tipp(93, 84, 280, 190, "x:zaehler:plus")
    knopf(b, M - 96, 326, 42, "minus", "x:zaehler:minus")
    knopf(b, M + 96, 326, 42, "plus", "x:zaehler:plus", an=True)
    if x.get("stufe", 3) >= 3:
        taste(b, M - 60, 410, 112, 42, "Auf null", "x:zaehler:null", px=20)
        taste(b, M + 60, 410, 112, 42, "Eintippen", "zahl:zaehler:Zähler", px=20)
    else:
        taste(b, M, 408, 130, 44, "Auf null", "x:zaehler:null", px=21)


def s_wuerfel(b, x):
    kopf(b, "Würfel")
    w = x["wuerfel"]
    if w.get("art") == "wuerfel":
        r, y0 = 60, 168
        b.d.rounded_rectangle(((M - r) * 2, (y0 - r) * 2, (M + r) * 2, (y0 + r) * 2), 40, fill=(*b.akzent, 60), outline=(*b.akzent, 255), width=5)
        n = w["wert"]
        for px, py in ([(0, 0)] if n % 2 else []) + ([(-1, -1), (1, 1)] if n > 1 else []) + ([(1, -1), (-1, 1)] if n > 3 else []) + ([(-1, 0), (1, 0)] if n == 6 else []):
            b.kreis(M + px * 31, y0 + py * 31, 9.5, b.text)
    else:
        b.schreib(M, 166, w.get("wert") or "?", 62 if w.get("wert") else 120, b.text, b.art(True))
    for i, (k, n) in enumerate((("wuerfel", "Würfeln"), ("muenze", "Münze"), ("janein", "Ja oder Nein"))):
        taste(b, M + (-88 if i == 0 else 88 if i == 1 else 0), 282 if i < 2 else 350, 160 if i < 2 else 200, 56, n, f"x:wuerfel:{k}", an=w.get("art") == k)


def s_lampe(b, x):
    c, name = LAMPE[x["lampe"] % len(LAMPE)]
    b.b.paste(rgb(c), (0, 0, N * 2, N * 2))
    b.schreib(M, 416, f"{name}  ·  Tippen: andere Farbe", 21, (60, 60, 60))
    b.icon("zurueck", M, 40, 30, (60, 60, 60))
    b.tipp(133, 0, 200, 84, "auf:apps")
    b.tipp(0, 90, 466, 376, "x:lampe:weiter")


def anzeige(b, xx, y, v, name: str, r: int = 48):
    """Runde Auslastungs-Anzeige in Prozent, wird ab 75 gelb und ab 90 rot."""
    f, k = ROT if (v or 0) > 90 else GELB if (v or 0) > 75 else b.akzent, r / 48
    for t, c, al in ((1.0, b.matt, 50), (min(100, v or 0) / 100, f, 255)):
        if t > 0:
            b.d.arc(((xx - r) * 2, (y - r) * 2, (xx + r) * 2, (y + r) * 2), 135, 135 + 270 * t, fill=(*c, al), width=round(18 * k))
    b.schreib(xx, y - 2, f"{round(v)}" if v is not None else "–", round(34 * k), art=b.art(True))
    b.schreib(xx, y + 36 * k, name, 19, b.matt)


def zeile(b, y, name: str, wert: str, px: int):
    """Links wie es heißt, rechts der Wert."""
    w = min(330, sehne(y + 14, 26))
    b.schreib(M - w / 2, y, name, px, b.matt, anker="lm")
    b.schreib(M + w / 2, y, kuerzen(b, wert, px, w - 14 - b.breite(name, px, b.art()), b.art(True)), px, art=b.art(True), anker="rm")


def s_system(b, x):
    kopf(b, "Server")
    y = x.get("system") or {}
    for i, (n, k) in enumerate((("CPU", "cpu"), ("RAM", "ram"), ("Platte", "disk"))):
        anzeige(b, M + (i - 1) * 124, 152, y.get(k), n)
    z = [("Läuft seit", y.get("seit")), ("Temperatur", y.get("temp")), ("Geräte online", y.get("geraete")), ("Jarvis", y.get("version"))]
    for i, (n, v) in enumerate([p for p in z if p[1]]):
        zeile(b, 246 + i * 40, n, str(v), 23)


CLU_ARBEIT = {"ki": "schreibt für Jarvis", "ocr": "liest Text aus Bildern", "abschrift": "schreibt Sprache mit"}


def clu_stand(e: dict) -> tuple:
    """Was ein Gerät im Cluster gerade tut, in Worten, und die Farbe dazu (None = grau)."""
    if not e["online"]:
        return "nicht online", None
    if not e["an"]:
        return "rechnet nicht mit", None
    if e["zustand"] == "platz":
        return "macht Pause", GELB
    if e.get("arbeit"):
        return CLU_ARBEIT.get(e["arbeit"][0], "rechnet"), GRUEN
    return ("rechnet", GRUEN) if e["zustand"] == "rechnet" else ("bereit", BLAU)


def s_cluster(b, x):
    c = x.get("cluster")
    if not c:
        kopf(b, "Cluster")
        return leer(b, "Der Cluster ist gerade nicht erreichbar.")
    e = next((e for e in c["geraete"] if kurz(e["id"]) == x["arg"]), None)
    su = c["summe"]
    if not e:
        kopf(b, "Cluster")
        je = 4
        n = 1 + math.ceil(len(c["geraete"]) / je)
        s = min(x["s"], n - 1)
        if s:
            for i, g in enumerate(c["geraete"][(s - 1) * je:s * je]):
                y, (was, f) = 112 + i * 66, clu_stand({**g, "an": g["an"] and (c["an"] or g["id"] == "server")})
                w = min(396, sehne(y - 28, 12), sehne(y + 28, 12))
                x0, da = M - w / 2, g["online"]
                b.karte(x0, y - 28, w, 56, 18, f == GRUEN)
                b.kreis(x0 + 22, y, 7, f or b.matt)
                cpu = f"{round(g['cpu'])} %" if da and g["cpu"] is not None else "–"
                b.schreib(x0 + w - 18, y, cpu, 24, b.text if da else b.matt, b.art(True), "rm")
                platz = w - 70 - b.breite(cpu, 24, b.art(True))
                b.schreib(x0 + 40, y - 11, kuerzen(b, g["name"], 23, platz, b.art(True)), 23, b.text if da else b.matt, b.art(True), "lm")
                b.schreib(x0 + 40, y + 14, kuerzen(b, was, 18, platz, b.art()), 18, b.matt, anker="lm")
                b.tipp(x0, y - 31, w, 62, f"auf:cluster:{kurz(g['id'])}")
            return fuss(b, "cluster", s, n)
        # Übersicht wie die Seite „Server“ (Sven 30.12.: „so wie Server, nur Cluster halt“)
        for i, (t, k) in enumerate((("CPU", "cpu"), ("RAM", "ram"), ("Platte", "disk"))):
            anzeige(b, M + (i - 1) * 124, 142, su[k], t)
        grafik = f"{round(su['gpu'])} %" if su["gpu"] is not None else ""
        z = [("Rechnen mit", f"{su['geraete']} {'Gerät' if su['geraete'] == 1 else 'Geräte'}"), ("Kerne", su["kerne"]), ("Grafikkarte", grafik),
             ("Arbeitsspeicher", f"{round(su['ram_gb'])} GB"), ("Aufgaben erledigt", f"{su['erledigt']:,}".replace(",", "."))]
        for i, (t, v) in enumerate([p for p in z if p[1]][:4]):
            zeile(b, 224 + i * 34, t, str(v), 22)
        taste(b, M, 368, 210, 42, "Cluster an" if c["an"] else "Cluster aus", "x:cluster:alle", an=c["an"], px=22)
        return fuss(b, "cluster", s, n)
    kopf(b, e["name"], "auf:cluster")
    was, f = clu_stand({**e, "an": e["an"] and (c["an"] or e["id"] == "server")})
    b.schreib(M, 84, kuerzen(b, e["grund"] or was if e["zustand"] == "platz" and e["online"] else was, 21, 330, b.art()), 21, f or b.matt)
    voll = lambda a, g: 100 * (a or 0) / g if g else None  # noqa: E731
    werte = [("CPU", e["cpu"]), ("RAM", voll(e["ram_belegt_gb"], e["ram_gb"])), *([("Grafik", e["gpu"])] if e["gpus"] else [("Platte", voll(e["disk_belegt_gb"], e["disk_gb"]))])]
    for i, (n, v) in enumerate(werte):
        anzeige(b, M + (i - 1) * 124, 152, v if e["online"] else None, n)
    zahl = int((e.get("zahl") or {}).get("n") or 0)
    z = [("Kerne", e["kerne"]), ("Arbeitsspeicher", f"{round(e['ram_gb'])} GB" if e["ram_gb"] else ""), ("Grafikkarte", str((e["gpus"] or [{}])[0].get("name") or "").replace("NVIDIA ", "").replace("GeForce ", "")),
         ("Tempo", f"{round(e['tempo'])} Wörter/s" if e.get("tempo") else ""), ("Erledigt", zahl or "")]
    for i, (n, v) in enumerate([p for p in z if p[1]][:4 if e["id"] == "server" else 3]):
        zeile(b, 232 + i * 36, n, str(v), 21)
    if e["id"] != "server":
        k = kurz(e["id"])
        if e["an"]:  # wie viel Jarvis dort höchstens nimmt
            for dx, t, tat in ((-92, "–", "weniger"), (92, "+", "mehr")):
                taste(b, M + dx, 350, 64, 50, t, f"x:cluster:{tat}:{k}", px=32)
            b.schreib(M, 342, f"{e['anteil']} %", 25, art=b.art(True))
            b.schreib(M, 364, "höchstens", 16, b.matt)
        taste(b, M, 412, 216, 50, "Rechnet mit" if e["an"] else "Rechnet nicht mit", f"x:cluster:um:{k}", an=e["an"], px=22)
    return None


def s_design(b, x):
    kopf(b, "Aussehen")
    for i, c in enumerate(FARBEN):
        xx, y = M + (i % 4 - 1.5) * 78, 106 + i // 4 * 66
        b.kreis(xx, y, 26, rgb(c), rand=b.text if rgb(c) == b.akzent else None, dicke=3)
        b.tipp(xx - 37, y - 32, 74, 64, f"x:design:farbe:{c[1:]}")
    for i, (n, k) in enumerate((("Uhr", "uhr"), ("Hintergrund", "hintergrund"), ("Vorlage", "vorlage"))):
        y = 244 + i * 60
        w = min(372, sehne(y + 24, 14))
        b.karte(M - w / 2, y - 26, w, 52, 20, False)
        b.schreib(M - w / 2 + 20, y, n, 23, b.matt, anker="lm")
        b.schreib(M + w / 2 - 40, y, kuerzen(b, x["design"].get(k) or "", 23, w - 200, b.art(True)), 23, art=b.art(True), anker="rm")
        b.icon("vor", M + w / 2 - 22, y, 22, b.akzent)
        b.tipp(M - w / 2, y - 29, w, 58, f"x:design:{k}")


def s_geraet(b, x):
    kopf(b, "Gerät")
    i, z = x["info"], x["z"]
    akku = f"{i['akku']} %" + (" lädt" if i.get("laedt") else "") if i.get("akku") is not None else ""
    zeilen = [{"icon": "refresh", "text": "Drehen", "rechts": f"{z['drehung']}°", "was": "x:geraet:drehen"},
              {"icon": "mic", "text": "Hey Jarvis", "rechts": "An" if z["wachwort"] else "Aus", "an": z["wachwort"], "was": "x:geraet:wachwort"},
              {"icon": "chip", "text": "Firmware", "rechts": i.get("neu") and "Neu, laden" or i.get("fw") or "–", "was": "x:geraet:update"},
              *([{"icon": "akku", "text": "Akku", "rechts": akku}] if akku else []),
              {"icon": "globe", "text": "WLANs", "rechts": i.get("wlan") or "–", "was": "lokal:wlan"},
              {"icon": "note", "text": "Name", "rechts": i.get("name") or "", "was": "tipp:name:Name vom Display"},
              {"icon": "server", "text": "Adresse", "rechts": i.get("ip") or "–"},
              {"icon": "bell", "text": "Finden", "rechts": "Piepen", "was": "x:geraet:finden"},
              {"icon": "power", "text": "Neu starten", "was": "x:geraet:neustart"}]
    liste(b, zeilen, x["s"], "geraet")


def s_klingel(b, x):
    k = x["klingel"]
    b.b.paste(_hintergrund("verlauf", b.akzent, (0, 0, 0)))
    b.kreis(M, 112, 56, b.akzent, 60)
    b.icon({"alarm": "wecker", "reminder": "bell"}.get(k["kind"], "timer"), M, 112, 70)
    name = k["text"] or {"alarm": "Wecker", "reminder": "Erinnerung"}.get(k["kind"], "Timer")
    z = umbruch(b, name, 38, 360, b.art(True), 2)
    for i, s in enumerate(z):
        b.schreib(M, 206 + i * 42, s, 38, art=b.art(True))
    b.schreib(M, 206 + len(z) * 42, "Zeit ist um" if k["kind"] == "timer" else f"{b.jetzt:%H:%M} Uhr", 25, b.matt)
    taste(b, M, 330, 260, 66, "Stopp", f"klingel:stopp:{k['id']}", an=True, px=32)
    taste(b, M, 400, 190, 48, "Noch 5 Minuten", f"klingel:spaeter:{k['id']}", px=22)


MALEN = {k[2:]: f for k, f in list(globals().items()) if k.startswith("s_")}


def blatt(seite: str, a: dict, t: dt.datetime, x: dict):
    b = Blatt(a, t)
    arg = str(x.get("arg") or "")
    try:
        s0 = int(arg)
    except ValueError:
        s0 = 0
    x = {"wisch": ["uhr", "wetter", "heute"], **x, "arg": arg, "s0": s0, "s": max(0, s0)}
    MALEN[seite](b, x)
    del b.flaechen[MAX_TIPP:]
    return b


def beispiel(t: dt.datetime, a: dict) -> dict:
    """Daten für die Vorschau in Jarvis, wenn es (noch) nichts Echtes gibt."""
    n = time.time()
    return {"live": False, "timer": [{"id": 0, "kind": "timer", "text": "Nudeln", "von": n - 180, "due": n + 420}, {"id": 0, "kind": "alarm", "text": "", "von": n, "due": n + 30000}],
            "klingel": {"id": 0, "kind": "timer", "text": "Nudeln"},
            "info": {}, "stufe": 3}


# ---------------------------------------------------------------- Zustand am Gerät und was ein Tippen tut


def zustand(g) -> dict:
    """Kleine Dinge, die das Display selbst betreffen. Lebt am Geraet-Objekt, der Zähler wird gemerkt."""
    if not hasattr(g, "app"):
        g.app = {"stoppuhr": {"ab": 0.0, "summe": 0.0, "runden": [], "letzte": 0.0}, "stell": [7, 0], "fokus": {}, "wuerfel": {}, "lampe": 0, "klingel": None}
    return {**g.app, "zaehler": int(g.g.get("zaehler") or 0), "z": g.z}


def fokus_los(g, a: dict, art: str, runde: int):
    n = time.time()
    g.app["fokus"] = {"art": art, "runde": runde, "von": n, "bis": n + 60 * (a.get("fokus_pause", 5) if art == "pause" else a.get("fokus_min", 25))}


def fokus_weiter(g, a: dict):
    f = g.app["fokus"]
    fokus_los(g, a, "arbeit" if f["art"] == "pause" else "pause", f["runde"] + (f["art"] == "pause"))


def lokal(g, a: dict, seite: str, tat: str, wert: str) -> bool:
    """Aktionen, die nur das Display selbst angehen. True = erledigt."""
    zustand(g)
    p, n = g.app, time.time()
    if seite == "stoppuhr":
        s = p["stoppuhr"]
        stand = s["summe"] + (n - s["ab"] if s["ab"] else 0)
        if tat == "los":
            s.update(ab=0.0, summe=stand) if s["ab"] else s.update(ab=n)
        elif tat == "null":
            p["stoppuhr"] = {"ab": 0.0, "summe": 0.0, "runden": [], "letzte": 0.0}
        elif tat == "runde" and s["ab"]:
            s["runden"] = [*s["runden"], stand - s["letzte"]][-50:]
            s["letzte"] = stand
    elif seite == "wecker" and tat in ("h", "m"):
        d, (h, m) = -1 if wert == "-1" else 1, p["stell"]
        p["stell"] = [(h + d) % 24, m] if tat == "h" else [h, (m // 5 * 5 + 5 * d) % 60]
    elif seite == "fokus":
        if tat == "los":
            fokus_los(g, a, "arbeit", 1)
        elif tat == "weiter" and p["fokus"]:
            fokus_weiter(g, a)
        elif tat == "ende":
            p["fokus"] = {}
    elif seite == "zaehler":
        z = int(g.g.get("zaehler") or 0)
        g.g["zaehler"] = 0 if tat == "null" else max(-9999, min(99999, z + (1 if tat == "plus" else -1)))
        g.merken()
    elif seite == "wuerfel":
        p["wuerfel"] = {"art": tat, "wert": random.randint(1, 6) if tat == "wuerfel" else random.choice(("Kopf", "Zahl") if tat == "muenze" else ("Ja", "Nein"))}
    elif seite == "lampe":
        p["lampe"] = (p["lampe"] + 1) % len(LAMPE)
    else:
        return False
    return True


# ---------------------------------------------------------------- Klingelton: selbst gerechnet, 16 Bit, 16 kHz, mono
TOENE = {"glocke": ((880, 0.0), (1174.7, 0.22), (1396.9, 0.44), (1760, 0.66)), "sanft": ((523.3, 0.0), (659.3, 0.55), (784, 1.1), (1046.5, 1.65)),
         "digital": ((1046.5, 0.0), (1046.5, 0.18), (1046.5, 0.36), (1046.5, 0.54)), "tief": ((220, 0.0), (277.2, 0.3), (329.6, 0.6), (440, 0.9))}
_ton: dict = {}


def klingelton(art: str) -> bytes:
    art = art if art in TOENE else "glocke"
    if art not in _ton:
        n, sr = 16000 * 3, 16000
        p = [0.0] * n
        ende = 0.09 if art == "digital" else 1.2
        for wdh in ((0.0, 1.4) if art != "sanft" else (0.0,)):
            for hz, ab in TOENE[art]:
                i0 = int((wdh + ab) * sr)
                for i in range(min(n - i0, int(ende * sr * 1.4))):
                    t = i / sr
                    h = min(1.0, t * 200) * (math.exp(-t * (2.2 if art == "sanft" else 4.0)) if art != "digital" else 1.0 if t < ende else 0.0)
                    p[i0 + i] += h * (math.sin(2 * math.pi * hz * t) + 0.3 * math.sin(4 * math.pi * hz * t))
        spitze = max(1e-6, max(abs(v) for v in p))
        werte = array("h", (int(v / spitze * 26000) for v in p))
        _ton[art] = werte.tobytes()
    return _ton[art]
