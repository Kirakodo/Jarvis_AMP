"""Selbst gestaltete Startseite fürs runde Display (gehört zu jarvis_rund.py).

Sven (30.12.): „lass mich die Startseite beim AMOLED selbst designen, was ich dort sehen will“.
Die Startseite ist eine Liste von Elementen, jedes frei auf dem runden Bild (466 x 466) platziert:
  art = was es zeigt (ARTEN), x/y = Mitte, g = Größe in Prozent, f = Farbe ("" = wie das Aussehen),
  w = Wert (eigener Text, HA-Entität, Zeitzone, Form …), t = was Antippen tut (Schlüssel aus AKTIONEN, "" = wie sonst auf der Uhr)
Dazu ein eigenes Aussehen (LOOK: Hintergrund, Farben, Schrift, Uhr-Stil). Was dort fehlt, ist wie beim Zifferblatt.
Gemalt wird auf dem Server wie jede andere Seite. malen() schreibt für jedes Element seinen Kasten in b.kisten, daran zieht der Designer.
"""
from __future__ import annotations

import datetime as dt
import math
import re

N = 466
M = N / 2
HOECHSTENS = 20      # Elemente
MAX_TIPP = 14        # so viele Tippflächen je Bild kennt auch ältere Firmware
# art: (Name, Gruppe, Art des Werts, Antippen am Anfang)
ARTEN = {
    "uhr": ("Uhrzeit", "Zeit", "", ""), "analog": ("Zeigeruhr", "Zeit", "", ""), "datum": ("Datum", "Zeit", "", ""), "woche": ("Wochentage", "Zeit", "", ""),
    "stunde": ("Nur Stunde", "Zeit", "", ""), "minute": ("Nur Minute", "Zeit", "", ""), "wortuhr": ("Uhrzeit in Worten", "Zeit", "", ""), "binaer": ("Binäruhr", "Zeit", "", ""),
    "wochentag": ("Wochentag", "Zeit", "", ""), "monatstag": ("Tag im Monat", "Zeit", "", "kalender"), "monatsname": ("Monat", "Zeit", "", "kalender"), "kw": ("Kalenderwoche", "Zeit", "", "kalender"),
    "monat": ("Monatskalender", "Zeit", "", "kalender"), "zeitringe": ("Drei Zeitringe", "Zeit", "", ""), "minutenring": ("Minutenring", "Zeit", "", ""), "stundenring": ("Stundenring", "Zeit", "", ""),
    "tagesring": ("Tagesring", "Zeit", "", ""),
    "zone": ("Zweite Zeitzone", "Zeit", "zone", "welt"), "countdown": ("Countdown", "Zeit", "countdown", ""), "mond": ("Mondphase", "Zeit", "", "sonne"), "jahr": ("Jahresfortschritt", "Zeit", "", ""),
    "wetter": ("Wetter", "Wetter", "", "wetter"), "wettertext": ("Wetter in Worten", "Wetter", "", "wetter"), "minmax": ("Tiefst- und Höchstwert", "Wetter", "", "wetter"),
    "temperatur": ("Temperatur groß", "Wetter", "", "wetter"), "wettersymbol": ("Wettersymbol", "Wetter", "", "wetter"), "gefuehlt": ("Gefühlte Temperatur", "Wetter", "", "wetter"),
    "feuchte": ("Luftfeuchte", "Wetter", "", "wetter"),
    "regen": ("Regen", "Wetter", "", "wetter"), "wind": ("Wind", "Wetter", "", "wetter"),
    "termin": ("Nächster Termin", "Mein Tag", "", "heute"), "termine": ("Terminliste", "Mein Tag", "", "heute"), "aufgaben": ("Aufgaben", "Mein Tag", "", "aufgaben"),
    "timer": ("Laufender Timer", "Mein Tag", "", "timer"), "meldung": ("Letzte Meldung", "Mein Tag", "", "meldungen"),
    "ha": ("Gerät aus Home Assistant", "Zuhause", "ha", ""), "knopf": ("Knopf", "Bedienen", "", "licht"), "kreis": ("Jarvis-Kreis", "Bedienen", "", "sprechen"),
    "gruss": ("Begrüßung", "Text", "", ""), "text": ("Eigener Text", "Text", "text", ""), "akku": ("Akku", "Gerät", "", "geraet"),
    "flaeche": ("Fläche", "Formen", "form", ""), "strich": ("Linie", "Formen", "strich", ""), "kranz": ("Ring", "Formen", "", ""),
}
FORMEN = ("flaeche", "strich", "kranz", "zeitringe", "minutenring", "stundenring", "tagesring")   # liegen hinter allem anderen
WAHL = {"form": {"": "Breit", "quadrat": "Quadrat", "hoch": "Hoch", "rund": "Rund", "streifen": "Streifen"}, "strich": {"": "Waagerecht", "senkrecht": "Senkrecht", "schraeg": "Schräg"}}
# Aussehen, das zur eigenen Startseite gehört (Schlüssel wie beim Zifferblatt)
LOOK = {"hintergrund": "schwarz", "hintergrund_farbe": "#061018", "farbe": "", "text_farbe": "", "schrift": "standard", "schrift_dicke": "normal", "uhr_stil": "duenn", "uhr_verlauf": False,
        "analog_stil": "striche", "zeiger_stil": "normal", "analog_rahmen": False, "karten": "glas", "kreis_stil": "punkt"}
BEISPIEL = {"timer": "Kein Timer", "meldung": "Keine Meldung", "termin": "Kein Termin", "termine": "Keine Termine", "aufgaben": "Keine Aufgaben", "countdown": "Countdown", "akku": "Akku", "text": "Eigener Text",
            "ha": "Gerät wählen", "zone": "Ort wählen"}
KNOPF = {"sprechen": ("mic", "Sprechen"), "jarvis": ("mic", "Jarvis"), "menue": ("gear", "Menü"), "uhr": ("clock", "Uhr"), "mikro": ("mute", "Mikrofon"), "dnd": ("mond", "Ruhe"), "stumm": ("speaker", "Ton"),
         "lauter": ("plus", "Lauter"), "leiser": ("minus", "Leiser"), "heller": ("sun", "Heller"), "dunkler": ("mond", "Dunkler"), "wetter_sagen": ("chat", "Wetter"), "ueberblick_sagen": ("chat", "Überblick"),
         "zeit_sagen": ("chat", "Uhrzeit"), "musik_pause": ("play", "Musik"), "musik_weiter": ("next", "Weiter"), "licht_aus": ("bulb", "Licht aus"), "schreiben": ("note", "Schreiben"), "wlan": ("globe", "WLAN"),
         "naechste_vorlage": ("brush", "Vorlage"), "befehl_1": ("chat", "Befehl 1"), "befehl_2": ("chat", "Befehl 2"), "befehl_3": ("chat", "Befehl 3")}


def _e(art, x, y, g=100, **k):
    return {"art": art, "x": x, "y": y, "g": g, "f": "", "w": "", "t": ARTEN[art][3], **k}


def _l(hintergrund: str, farbe: str, **k) -> dict:
    return {**LOOK, "hintergrund": hintergrund, "farbe": farbe, **k}


def _k(tun: str, x, y, g=100, **k):
    return _e("knopf", x, y, g, **{"t": tun, **k})


# Schlüssel: (Name, Elemente, Aussehen, Gruppe). Ohne Aussehen ({}) gilt das vom Zifferblatt.
VORLAGEN = {
    "klassisch": ("Klassisch", [_e("datum", 233, 92), _e("uhr", 233, 178), _e("wetter", 233, 268, 120), _e("termin", 233, 326), _e("kreis", 233, 398)], {}, "Einfach"),
    "tag": ("Mein Tag", [_e("gruss", 233, 66), _e("uhr", 233, 138, 80), _e("datum", 233, 198, 85), _e("termine", 233, 276), _e("wetter", 150, 368), _e("aufgaben", 300, 368, 80)], {}, "Mein Tag"),
    "wetter": ("Wetter", [_e("uhr", 233, 92, 75), _e("wetter", 233, 200, 250), _e("wettertext", 233, 272), _e("minmax", 233, 318), _e("regen", 160, 372), _e("wind", 306, 372)], {}, "Wetter"),
    "knoepfe": ("Knöpfe", [_e("uhr", 233, 98, 90), _e("datum", 233, 158, 85), _k("licht", 103, 238), _k("musik", 190, 238), _k("timer", 277, 238), _k("kamera", 364, 238),
                           _k("szenen", 146, 354), _k("sprechen", 233, 354), _k("einkauf", 320, 354)], {}, "Bedienen"),
    "zeiger": ("Zeigeruhr", [_e("analog", 233, 233, 240), _e("datum", 233, 150, 80), _e("wetter", 233, 312, 90)], {}, "Zeiger"),
    "ruhig": ("Nur Uhr", [_e("uhr", 233, 222, 150), _e("datum", 233, 320, 100)], {}, "Einfach"),
    "leer": ("Leer", [], {}, "Einfach"),
    # Einfach
    "schlicht": ("Schlicht schwarz", [_e("uhr", 233, 233, 175)], _l("schwarz", "#e8f6ff"), "Einfach"),
    "strichfein": ("Feine Linie", [_e("uhr", 233, 180, 140), _e("strich", 233, 262, 180), _e("datum", 233, 302, 110)], _l("schwarz", "#7dd3fc", schrift_dicke="duenn"), "Einfach"),
    "buch": ("Buchseite", [_e("wochentag", 233, 96, 85), _e("uhr", 233, 200, 125), _e("strich", 233, 274, 110), _e("datum", 233, 318, 95)],
             _l("farbe", "#8a5a2b", hintergrund_farbe="#efe6d2", text_farbe="#2b2118", schrift="serif"), "Einfach"),
    "papier": ("Heller Tag", [_e("uhr", 233, 176, 145), _e("datum", 233, 262, 105), _e("wetter", 233, 332, 125)],
               _l("farbe", "#0f7cc4", hintergrund_farbe="#f3f6fa", text_farbe="#14202c", uhr_stil="fett"), "Einfach"),
    "worte": ("In Worten", [_e("wortuhr", 233, 210, 125), _e("datum", 233, 366, 95)], _l("schwarz", "#ffb347"), "Einfach"),
    "wortewetter": ("Worte und Wetter", [_e("wettersymbol", 233, 84, 100), _e("wortuhr", 233, 226, 105), _e("temperatur", 233, 374, 75)], _l("nebel", "#a78bfa"), "Einfach"),
    # Große Zahlen
    "plakat": ("Plakat", [_e("stunde", 233, 146, 122), _e("minute", 233, 320, 122)], _l("schwarz", "#ff5a4f", uhr_stil="fett"), "Große Zahlen"),
    "plakatzeile": ("Plakat mit Zeile", [_e("stunde", 233, 138, 115), _e("strich", 233, 228, 270), _e("minute", 233, 318, 115), _e("datum", 233, 412, 75)], _l("verlauf", "#22d3ee", uhr_stil="fett"), "Große Zahlen"),
    "nebeneinander": ("Geteilt", [_e("flaeche", 233, 233, 100, w="streifen", f="#1d4ed8"), _e("stunde", 132, 233, 92), _e("strich", 233, 233, 130, w="senkrecht", f="#ffffff"), _e("minute", 334, 233, 92),
                                  _e("wochentag", 233, 92, 80), _e("wetter", 233, 372, 110)], _l("schwarz", "#60a5fa", uhr_stil="fett"), "Große Zahlen"),
    "tagzahl": ("Abreißkalender", [_e("flaeche", 233, 244, 205, w="quadrat", f="#ffffff"), _e("flaeche", 233, 98, 100, f="#dc2626"), _e("monatsname", 233, 98, 115, f="#ffffff"), _e("monatstag", 233, 218, 165, f="#17191d"),
                                   _e("wochentag", 233, 318, 85, f="#17191d"), _e("uhr", 233, 408, 40)], _l("farbe", "#dc2626", hintergrund_farbe="#17191d", uhr_stil="fett", karten="voll"), "Große Zahlen"),
    "wecker": ("Radiowecker", [_e("uhr", 233, 218, 155), _e("wochentag", 233, 126, 65), _e("wetter", 158, 326, 95), _k("wecker", 318, 334, 70)], _l("schwarz", "#ff3b30", text_farbe="#ff3b30", uhr_stil="segment"), "Große Zahlen"),
    "digital80": ("Digital 80er", [_e("flaeche", 233, 222, 185), _e("wochentag", 160, 116, 60), _e("kw", 312, 116), _e("uhr", 233, 222, 128), _e("akku", 160, 330), _e("temperatur", 312, 330, 45)],
                  _l("farbe", "#1f2a1c", hintergrund_farbe="#9fb08a", text_farbe="#1f2a1c", uhr_stil="segment", schrift="mono"), "Große Zahlen"),
    # Mein Tag
    "kalender": ("Monatskalender", [_e("monatsname", 233, 66, 95), _e("monat", 233, 214, 115), _e("uhr", 233, 382, 58)], _l("schwarz", "#ff5a4f"), "Mein Tag"),
    "agenda": ("Agenda", [_e("flaeche", 233, 254, 172), _e("wochentag", 233, 72, 80), _e("uhr", 233, 128, 62), _e("termine", 233, 254, 115), _e("aufgaben", 233, 378, 80)], _l("verlauf", "#34d399"), "Mein Tag"),
    "woche": ("Wochenblick", [_e("woche", 233, 116, 115), _e("uhr", 233, 200, 105), _e("kw", 233, 268, 90), _e("termine", 233, 340, 90)], _l("punkte", "#38bdf8"), "Mein Tag"),
    "aufgabenliste": ("Aufgabenliste", [_e("uhr", 233, 82, 62), _e("strich", 233, 124, 160), _e("aufgaben", 233, 218, 125), _k("aufgaben", 170, 352, 85), _k("einkauf", 296, 352, 85)], _l("schwarz", "#facc15"), "Mein Tag"),
    "morgen": ("Guten Morgen", [_e("gruss", 233, 86, 125), _e("uhr", 233, 176, 120), _e("wetter", 233, 264, 125), _e("termin", 233, 316, 105), _k("ueberblick_sagen", 233, 378, 72)], _l("sonnenuntergang", "#ffb347", schrift="rund"), "Mein Tag"),
    "buero": ("Büro", [_e("minutenring", 233, 233, 226), _e("datum", 233, 84, 85), _e("uhr", 233, 154, 90), _e("termine", 233, 246, 95), _k("fokus", 160, 346, 78), _k("timer", 306, 346, 78)], _l("schwarz", "#60a5fa"), "Mein Tag"),
    "vorfreude": ("Vorfreude", [_e("kranz", 233, 233, 212), _e("uhr", 233, 158, 105), _e("strich", 233, 222, 90), _e("countdown", 233, 268, 108), _e("jahr", 233, 340, 105)], _l("sterne", "#f472b6"), "Mein Tag"),
    "meldungen": ("Neuigkeiten", [_e("uhr", 233, 100, 95), _e("flaeche", 233, 224, 150), _e("meldung", 233, 224, 105), _e("timer", 233, 318, 110), _k("meldungen", 170, 376, 65), _k("mikro", 296, 376, 65)], _l("nebel", "#ffc531"), "Mein Tag"),
    # Wetter
    "wettergross": ("Temperatur groß", [_e("wettersymbol", 233, 96, 120), _e("temperatur", 240, 214, 180), _e("wettertext", 233, 302, 110), _e("minmax", 233, 342), _e("uhr", 233, 400, 42)], _l("ozean", "#4dd0e1", uhr_stil="fett"), "Wetter"),
    "wetterkarten": ("Wetterkarten", [_e("uhr", 233, 78, 62), _e("flaeche", 162, 188, 108, w="quadrat"), _e("flaeche", 304, 188, 108, w="quadrat"), _e("wettersymbol", 162, 188, 115), _e("temperatur", 308, 188, 88),
                                      _e("flaeche", 162, 316, 100, w="quadrat"), _e("flaeche", 304, 316, 100, w="quadrat"), _e("regen", 162, 316, 105), _e("wind", 304, 316, 90), _e("gefuehlt", 233, 408, 85)], _l("verlauf", "#38bdf8"), "Wetter"),
    "himmel": ("Abendhimmel", [_e("uhr", 233, 128, 115), _e("datum", 233, 194, 90), _e("wettersymbol", 158, 288, 115), _e("temperatur", 292, 288, 95), _e("minmax", 233, 372, 95)], _l("sonnenuntergang", "#ffd166"), "Wetter"),
    "mondnacht": ("Mondnacht", [_e("mond", 233, 126, 380, f="#f5f0dc"), _e("uhr", 233, 298, 100), _e("wetter", 233, 372, 100)], _l("sterne", "#c7d2fe"), "Wetter"),
    "station": ("Wetterstation", [_e("tagesring", 233, 233, 222), _e("uhr", 233, 118, 70), _e("wettersymbol", 154, 212, 95), _e("temperatur", 288, 212, 95), _e("strich", 233, 266, 190), _e("regen", 160, 300, 95), _e("wind", 306, 300, 95),
                                  _e("feuchte", 233, 344, 90)], _l("schwarz", "#2dd4bf"), "Wetter"),
    # Zuhause und Bedienen
    "haus": ("Mein Zuhause", [_e("uhr", 233, 86, 72), _e("ha", 112, 204), _e("ha", 233, 204), _e("ha", 354, 204), _e("ha", 160, 330, 90), _e("ha", 306, 330, 90)], _l("verlauf", "#34d399"), "Zuhause"),
    "zentrale": ("Schaltzentrale", [_e("kranz", 233, 233, 78), _e("uhr", 233, 233, 48), _k("licht", 233, 78, 80), _k("szenen", 370, 150, 80), _k("kamera", 370, 296, 80), _k("musik", 233, 372, 80), _k("timer", 96, 296, 80),
                                    _k("zuhause", 96, 150, 80)], _l("schwarz", "#22d3ee"), "Zuhause"),
    "messwerte": ("Messwerte", [_e("strich", 233, 254, 230), _e("strich", 233, 258, 190, w="senkrecht"), _e("uhr", 233, 86, 70), _e("ha", 142, 184, 85), _e("ha", 324, 184, 95), _e("ha", 142, 316, 85), _e("ha", 324, 316, 95)],
                  _l("raster", "#facc15", schrift="mono"), "Zuhause"),
    "gutenacht": ("Gute Nacht", [_e("mond", 233, 86, 120), _e("uhr", 233, 200, 110), _k("licht_aus", 130, 318), _k("wecker", 233, 338), _k("dnd", 336, 318)], _l("sterne", "#818cf8"), "Zuhause"),
    "musikbox": ("Musik", [_e("uhr", 233, 104, 80), _k("leiser", 100, 244, 95), _k("musik_pause", 233, 244, 160), _k("musik_weiter", 366, 244, 95), _k("musik", 170, 368, 65), _k("lauter", 296, 368, 65)], _l("aurora", "#5cffb0"), "Bedienen"),
    "kueche": ("Küche", [_e("uhr", 233, 90, 80), _e("timer", 233, 152, 110), _k("timer", 150, 232, 120), _k("einkauf", 316, 232, 120), _k("zeit_sagen", 122, 362, 70), _k("sprechen", 233, 366, 75), _k("wetter", 344, 362, 70)], _l("schwarz", "#fb923c", karten="voll"), "Bedienen"),
    "sprechen": ("Sprich mit mir", [_e("uhr", 233, 74, 55), _e("kreis", 233, 226, 390), _e("text", 233, 382, 95, w="Tippen und sprechen")], _l("schwarz", "#22d3ee", kreis_stil="kern"), "Bedienen"),
    "befehle": ("Meine Befehle", [_e("flaeche", 233, 158, 128), _e("uhr", 233, 158, 78), _k("befehl_1", 110, 292, 105), _k("befehl_2", 233, 312, 105), _k("befehl_3", 356, 292, 105)], _l("waben", "#a78bfa", karten="umriss"), "Bedienen"),
    # Zeiger
    "zifferblatt": ("Bahnhofsuhr", [_e("analog", 233, 233, 250)], _l("farbe", "#e2001a", hintergrund_farbe="#f7f7f5", text_farbe="#111111", zeiger_stil="breit"), "Zeiger"),
    "roemisch": ("Römisch", [_e("analog", 233, 233, 240), _e("monatstag", 233, 322, 30)], _l("farbe", "#d4af37", hintergrund_farbe="#14110a", text_farbe="#e9d9a6", schrift="serif", analog_stil="roemisch", analog_rahmen=True, zeiger_stil="schmal"), "Zeiger"),
    "taucher": ("Tiefsee", [_e("analog", 233, 233, 240), _e("temperatur", 233, 320, 40)], _l("ozean", "#4dd0e1", analog_stil="punkte", zeiger_stil="breit"), "Zeiger"),
    "zwei": ("Zwei Uhren", [_e("analog", 233, 138, 105), _e("analog", 138, 306, 70), _e("temperatur", 326, 288, 70), _e("wettersymbol", 326, 340, 50), _e("datum", 233, 410, 72)], _l("schwarz", "#ffb347", analog_stil="viertel", analog_rahmen=True), "Zeiger"),
    "halbhalb": ("Zeiger und Zahlen", [_e("analog", 233, 162, 135), _e("uhr", 233, 338, 70), _e("wetter", 233, 398, 85)], _l("nebel", "#818cf8", analog_stil="zahlen"), "Zeiger"),
    # Ringe
    "ringe": ("Drei Ringe", [_e("zeitringe", 233, 233, 222), _e("uhr", 233, 214, 72), _e("datum", 233, 274, 72)], _l("schwarz", "#22d3ee"), "Ringe"),
    "minuten": ("Minutenkranz", [_e("minutenring", 233, 233, 224), _e("uhr", 233, 200, 130), _e("wetter", 233, 296, 125)], _l("schwarz", "#5cffb0"), "Ringe"),
    "tachometer": ("Cockpit", [_e("stundenring", 233, 233, 224), _e("minutenring", 233, 233, 196, f="#ffffff"), _e("uhr", 233, 204, 100), _e("akku", 160, 288), _e("temperatur", 306, 288, 45), _e("kw", 233, 346, 80)], _l("schwarz", "#ff5a4f", uhr_stil="fett"), "Ringe"),
    "ringkarten": ("Kleine Ringe", [_e("uhr", 233, 108, 100), _e("minutenring", 128, 258, 58), _e("stundenring", 233, 306, 58, f="#f472b6"), _e("tagesring", 338, 258, 58, f="#facc15"), _e("minute", 128, 258, 28), _e("stunde", 233, 306, 28, f="#f472b6"),
                                    _e("monatstag", 338, 258, 26), _e("wetter", 233, 408, 90)], _l("schwarz", "#22d3ee"), "Ringe"),
    # Stil
    "neon": ("Neon", [_e("uhr", 233, 200, 140), _e("wochentag", 233, 288, 85, f="#ff4fd8"), _e("wetter", 233, 350, 110), _e("strich", 233, 112, 120, f="#ff4fd8")], _l("raster", "#22e0ff", uhr_stil="neon"), "Stil"),
    "matrix": ("Matrix", [_e("uhr", 233, 176, 150), _e("text", 233, 252, 85, w="Wach auf …"), _e("binaer", 233, 344, 92)], _l("matrix", "#39ff6a", text_farbe="#b6ffc8", schrift="mono", uhr_stil="fett"), "Stil"),
    "binaer": ("Binär", [_e("binaer", 233, 206, 185), _e("uhr", 233, 386, 45)], _l("schwarz", "#a78bfa", schrift="mono"), "Stil"),
    "polarlicht": ("Polarlicht", [_e("uhr", 233, 258, 155), _e("datum", 233, 344, 95), _e("temperatur", 233, 404, 40)], _l("aurora", "#5cffb0", uhr_verlauf=True), "Stil"),
    "synthwave": ("Synthwave", [_e("flaeche", 233, 156, 150, w="rund", f="#c2410c"), _e("flaeche", 233, 300, 92, w="streifen", f="#4c1d95"), _e("uhr", 233, 158, 120, f="#ffffff"), _e("wochentag", 233, 300, 100, f="#ff8ae2"), _e("wetter", 233, 384, 100)],
                  _l("sonnenuntergang", "#ff4fd8", uhr_stil="zweifarbig", karten="voll"), "Stil"),
    "umriss": ("Umriss", [_e("uhr", 233, 190, 165), _e("datum", 233, 290, 100), _e("kreis", 233, 372, 120)], _l("kreuz", "#ffb347", uhr_stil="umriss", kreis_stil="ring"), "Stil"),
    "kapitaen": ("Logbuch", [_e("kranz", 233, 233, 216), _e("wochentag", 233, 84, 75), _e("strich", 233, 118, 120), _e("uhr", 233, 186, 105), _e("strich", 233, 246, 120), _e("wettertext", 233, 284, 95), _e("wind", 160, 330, 90), _e("minmax", 302, 330, 80),
                             _e("mond", 233, 378, 60)], _l("wellen", "#d4af37", text_farbe="#f1e6c8", schrift="serif"), "Stil"),
    "jarvis": ("Jarvis-Kern", [_e("stundenring", 233, 233, 224), _e("kranz", 233, 233, 190), _e("kreis", 233, 154, 190), _e("uhr", 233, 268, 80), _e("datum", 233, 328, 80), _e("ha", 233, 372, 60)],
               _l("ringe", "#22d3ee", kreis_stil="kern"), "Stil"),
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
        if (wert == "ha" and not ist_entitaet(w)) or (wert in WAHL and w not in WAHL[wert]) or not wert:
            w = ""
        aus.append({"art": art, "x": zahl("x", 10, N - 10, 233), "y": zahl("y", 10, N - 10, 233), "g": zahl("g", 25, 400, 100),
                    "f": f if re.fullmatch(r"#[0-9a-f]{6}", f) else "", "w": w if wert != "zone" else w[:60], "t": t if t in aktionen and t != "nichts" else ""})
    return aus


def fuellen(felder: list[dict], ha) -> list[dict]:
    """Vorlagen haben freie Plätze für Geräte. Dort hinein kommt, was schon fürs Zifferblatt gewählt ist."""
    frei = [w for w in ha or [] if ist_entitaet(w)]
    return [{**e, "w": frei.pop(0)} if e["art"] == "ha" and not e["w"] and frei else dict(e) for e in felder]


def finden(name: str, norm) -> str:
    """Schlüssel einer Vorlage nach Name, auch ungefähr („Nimm die Vorlage Mondnacht“)."""
    v = norm(name)
    return next((k for k, x in VORLAGEN.items() if v in (k, norm(x[0]))), "") or next((k for k, x in VORLAGEN.items() if len(v) > 3 and v in norm(x[0])), "")


BEISPIEL_HA = (("light.b1", "Wohnzimmer", "on", "An"), ("sensor.b2", "Bad", "21.5", "21,5 °C"), ("switch.b3", "Kaffee", "off", "Aus"), ("sensor.b4", "Strom", "412", "412 W"),
               ("light.b5", "Küche", "off", "Aus"), ("sensor.b6", "Außen", "3.4", "3,4 °C"), ("cover.b7", "Rollo", "closed", "Zu"), ("scene.b8", "Kino", "", ""))


def beispiel(felder: list[dict], d: dict, t: dt.datetime) -> tuple[list[dict], dict]:
    """Für die kleinen Vorschaubilder: Wo gerade nichts Echtes da ist, stehen Beispiele."""
    tag = lambda n, h: (t + dt.timedelta(days=n)).replace(hour=h, minute=30, second=0, microsecond=0).isoformat()  # noqa: E731
    d = {**d, "wetter": d.get("wetter") or {"temp": 7, "feel": 5, "desc": "Leicht bewölkt", "icon": "⛅", "min": 2, "max": 9, "rain": 20, "wind": 12, "hum": 71},
         "termine": d.get("termine") or [{"title": n, "start": w} for n, w in (("Zahnarzt", tag(0, 14)), ("Einkaufen", tag(0, 17)), ("Kino", tag(1, 20)), ("Essen bei Oma", tag(2, 12)))],
         "aufgaben": d.get("aufgaben") or ["Paket wegbringen", "Blumen gießen", "Müll rausstellen"], "meldung": d.get("meldung") or "Die Waschmaschine ist fertig",
         "ha_eigen": {**(d.get("ha_eigen") or {}), **{e: {"id": e, "name": n, "roh": r, "wert": w} for e, n, r, w in BEISPIEL_HA}}}
    felder = [{**e, "w": f"24.12.{t.year + (t.month == 12 and t.day > 24)} Weihnachten"} if e["art"] == "countdown" and not e["w"] else e for e in fuellen(felder, [x[0] for x in BEISPIEL_HA])]
    return felder, d


def entitaeten(a: dict) -> list[str]:
    """HA-Entitäten der eigenen Startseite, wenn sie an ist."""
    return list(dict.fromkeys(e["w"] for e in a.get("eigen") or [] if e.get("art") == "ha" and e.get("w"))) if a.get("eigen_an") else []


def braucht(a: dict, *arten) -> bool:
    return bool(a.get("eigen_an")) and any(e.get("art") in arten for e in a.get("eigen") or [])


# ---------------------------------------------------------------- Malen
R: dict = {}         # Hilfen aus jarvis_rund.py (Blatt, _digital …)


def anschliessen(g: dict):
    R.update({k: g[k] for k in ("sehne", "kuerzen", "umbruch", "rgb", "_mix", "grad", "wetter_symbol", "mond_phase", "datum_text", "gruss_text", "countdown_text", "termin_zeit", "ha_an",
                                "_digital", "_kreis", "_font", "wort_uhr", "TAGE", "MONATE", "AKTIONEN", "SEITEN_NAMEN", "SCHALTBAR", "APPS")})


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


def _bogen(b, x, y, r, dicke, von, bis, farbe, alpha=255):
    """Bogen um x/y, von und bis in Umdrehungen ab 12 Uhr."""
    b.d.arc(((x - r) * 2, (y - r) * 2, (x + r) * 2, (y + r) * 2), von * 360 - 90, max(bis, von + 0.003) * 360 - 90, fill=(*farbe[:3], alpha), width=max(1, round(dicke * 2)))


def _ring(b, e, g, f, art: str):
    """Fortschritt als Ring: Minuten, Stunden, ganzer Tag oder alle drei. Größe 100 = Radius 100."""
    x, y, t = e["x"], e["y"], b.jetzt
    r = max(24.0, min(100 * g, 229 - math.hypot(x - M, y - M)))
    mix, std, tag = R["_mix"], (t.hour % 12 + t.minute / 60) / 12, (t.hour * 60 + t.minute) / 1440
    d = max(4.0, r * 0.075)
    if art == "kranz":
        b.kreis(x, y, r, None, rand=f, dicke=max(1.5, r * 0.012))
        return 2 * r, 2 * r
    if art == "zeitringe":
        farben = (f, f, f) if b.nacht else (f, mix(f, (255, 80, 160), 0.55), mix(f, (255, 200, 60), 0.6))
        ringe = [(r - i * d * 1.45, v, c) for i, (v, c) in enumerate(zip((t.minute / 60, std, tag), farben))]
    elif art == "stundenring":
        for i in range(12):
            an = i < (t.hour % 12 or 12)
            _bogen(b, x, y, r, d if an else d * 0.45, i / 12 + 0.008, (i + 1) / 12 - 0.008, f, 240 if an else 80)
        return 2 * r, 2 * r
    else:
        ringe = [(r, t.minute / 60 if art == "minutenring" else tag, f)]
    for rr, v, c in ringe:
        _bogen(b, x, y, rr, d, 0, 1, c, 42)
        _bogen(b, x, y, rr, d, 0, v, c)
        for w in (0, v * 2 * math.pi):
            b.kreis(x + math.sin(w) * (rr - d / 2), y - math.cos(w) * (rr - d / 2), d / 2, c)
    if art == "tagesring":
        for h in range(0, 24, 6):
            w = math.radians(h * 15)
            b.schreib(x + math.sin(w) * (r - d * 2.3), y - math.cos(w) * (r - d * 2.3), str(h), max(13, r * 0.09), b.matt)
    return 2 * r, 2 * r


def _flaeche(b, e, g, f):
    w, h = {"quadrat": (120, 120), "hoch": (110, 200), "rund": (120, 120), "streifen": (466, 60)}.get(e["w"], (220, 84))
    w, h, x, y = min(466, w * g), h * g, e["x"], e["y"]
    if e["f"] and not b.nacht:  # eigene Farbe = voll gefüllt, sonst im Karten-Stil
        b.kasten(x - w / 2, y - h / 2, w, h, w / 2 if e["w"] == "rund" else 0 if e["w"] == "streifen" else min(w, h) * 0.13, f)
    elif e["w"] == "rund":
        b.rund(x, y, w / 2, f)
        if (b.a.get("karten") or "glas") == "glas":
            b.kreis(x, y, w / 2, f, 14)
    else:
        b.karte(x - w / 2, y - h / 2, w, h, 0 if e["w"] == "streifen" else 22, farbe=f)
    return w, h


def _strich(b, e, g, f):
    n, x, y, d = 60 * g, e["x"], e["y"], max(2, 2.5 * g)
    dx, dy = {"senkrecht": (0, n), "schraeg": (n * 0.5, -n * 0.8)}.get(e["w"], (n, 0))
    b.linie(x - dx, y - dy, x + dx, y + dy, d, f)
    return 2 * abs(dx) + d, 2 * abs(dy) + d


def _ziffern(b, e, g, f, txt: str, px: float):
    """Große Zahl, Ziffern genau in der Mitte. Folgt dem Uhr-Stil."""
    stil = b.a.get("uhr_stil") or "duenn"
    art = "segment" if stil == "segment" else b.a["schrift"] if b.a.get("schrift") in ("mono", "serif") else "fett" if stil in ("fett", "neon", "zweifarbig") else "duenn" if stil == "duenn" else "normal"
    px *= g * (0.72 if art == "segment" else 0.8 if art in ("mono", "serif") else 1)
    w = b.breite(txt, px, art)
    br = _platz(e["x"], e["y"], px * 0.62)
    if w > br:
        px, w = px * br / w, br
    k = b.d.textbbox((0, 0), "0", font=R["_font"](art, px * 2), anchor="ls")
    b.schreib(e["x"], e["y"] - (k[1] + k[3]) / 4, txt, px, f, art, "ms")
    return w, (k[3] - k[1]) / 2


def _wortuhr(b, e, g, f):
    """„Es ist / zwanzig nach / sechs“, das Wichtige hell."""
    w = R["wort_uhr"](b.jetzt).split(" ")
    zeilen = ["Es ist", " ".join(w[2:-1]), w[-1]] if len(w) > 3 else ["Es ist", " ".join(w[2:])]
    px = 52 * g
    h = px * 0.98
    y0, br = e["y"] - (len(zeilen) - 1) * h / 2, 0
    for i, z in enumerate(zeilen):
        z, p = _passt(b, z, px * (0.62 if i == 0 else 1), _platz(e["x"], y0 + i * h, px), b.art(i > 0))
        b.schreib(e["x"], y0 + i * h, z, p, b.matt if i == 0 else f if i == len(zeilen) - 1 else b.text, b.art(i > 0))
        br = max(br, b.breite(z, p, b.art(i > 0)))
    return br, len(zeilen) * h


def _binaer(b, e, g, f):
    t, s = b.jetzt, 34 * g
    for i, c in enumerate(f"{t.hour:02d}{t.minute:02d}"):
        x = e["x"] + (-1.95, -0.85, 0.85, 1.95)[i] * s * 1.05
        for j, w in enumerate((8, 4, 2, 1)):
            if (i == 0 and w > 2) or (i == 2 and w > 4):
                continue
            an, y = int(c) & w, e["y"] + (j - 1.5) * s
            if an:
                b.kreis(x, y, s * 0.44, f, 60)
            b.kreis(x, y, s * 0.34, f if an else R["_mix"]((0, 0, 0), f, 0.25))
    return s * 5, s * 4


def _monat(b, e, g, f):
    """Der ganze Monat, heute hervorgehoben."""
    import calendar  # noqa: PLC0415
    t, ab, h = b.jetzt, 38 * g, 29 * g
    wochen = calendar.monthcalendar(t.year, t.month)
    y0 = e["y"] - len(wochen) * h / 2
    for i, n in enumerate(("Mo", "Di", "Mi", "Do", "Fr", "Sa", "So")):
        b.schreib(e["x"] + (i - 3) * ab, y0, n, 18 * g, f, b.art(True))
    for z, woche in enumerate(wochen):
        for i, tag in enumerate(woche):
            if tag:
                x, y, an = e["x"] + (i - 3) * ab, y0 + (z + 1) * h, tag == t.day
                if an:
                    b.kreis(x, y, 15 * g, f)
                b.schreib(x, y, str(tag), 20 * g, (4, 12, 20) if an else b.matt if i > 4 else b.text, b.art(an))
    return ab * 7, (len(wochen) + 1) * h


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
    if art in ("zeitringe", "minutenring", "stundenring", "tagesring", "kranz"):
        return _ring(b, e, g, eigen or b.akzent, art)
    if art == "flaeche":
        return _flaeche(b, e, g, eigen or b.akzent)
    if art == "strich":
        return _strich(b, e, g, eigen or b.akzent)
    if art in ("stunde", "minute"):
        std = t.hour % 12 or 12 if a.get("uhr_12h") else t.hour
        return _ziffern(b, e, g, f if art == "stunde" else eigen or b.akzent, f"{std:02d}" if art == "stunde" else f"{t.minute:02d}", 190)
    if art == "monatstag":
        return _ziffern(b, e, g, f, str(t.day), 120)
    if art == "wortuhr":
        return _wortuhr(b, e, g, eigen or b.akzent)
    if art == "binaer":
        return _binaer(b, e, g, eigen or b.akzent)
    if art == "monat":
        return _monat(b, e, g, eigen or b.akzent)
    if art == "wochentag":
        return z(R["TAGE"][t.weekday()], 40, dick=True)
    if art == "monatsname":
        return z(R["MONATE"][t.month - 1], 32, b.akzent)
    if art == "kw":
        return z(f"KW {t.isocalendar()[1]}", 24, b.matt)
    if art == "temperatur":
        return _ziffern(b, e, g, f, R["grad"](w["temp"], a), 100) if w.get("temp") is not None else None
    if art == "wettersymbol":
        if not w.get("icon"):
            return None
        b.icon(R["wetter_symbol"](w["icon"]), e["x"], e["y"], 80 * g, eigen or b.akzent)
        return 80 * g, 80 * g
    if art == "gefuehlt":
        return z(f"gefühlt {R['grad'](w['feel'], a)}", 24, b.matt) if w.get("feel") is not None else None
    if art == "feuchte":
        return z(f"Feuchte {round(float(w['hum']))} %", 24, b.matt) if w.get("hum") is not None else None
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
        tx, p = _passt(b, name, 19 * max(0.8, min(1.4, g)), _platz(e["x"], e["y"] + r + 14, 20), b.art())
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
        felder = [e for e in felder if e["art"] in ("uhr", "analog", "wortuhr")][:1] or [_e("uhr", 233, 233)]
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
