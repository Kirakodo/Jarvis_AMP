"""HUD-Fenster am Windows-PC: merkt sich Platz, Groesse, Bildschirm, maximiert und Vollbild und stellt beides beim
naechsten Oeffnen wieder her (Sven, 28.12.: "Jarvis soll sich merken, wie es zuletzt geoeffnet war").

Laeuft als kleiner Faden im HUD-Dienst (hud_server.py). Gemerkt wird je Bildschirm-Anordnung in hud/fenster.json:
haengt der zweite Bildschirm mal nicht dran, geht der Platz dafuer nicht verloren. Der Starter
(start-jarvis-remote.ps1) liest aus derselben Datei nur, ob Edge maximiert oder im Vollbild oeffnen soll.
"""
from __future__ import annotations

import json
import os
import threading
import time
from pathlib import Path

TITEL = "J.A.R.V.I.S"          # Titel von index.html; das Dokument-Fenster heisst anders und zaehlt nicht
KLASSE = "Chrome_WidgetWin_1"
NACHZIEHEN = 2.0               # Edge stellt beim Laden manchmal noch einmal um: danach ein zweites Mal pruefen
MERKEN_AB = 5.0                # vorher nichts merken, sonst landet die Startposition von Edge in der Datei


# ---------------- Rechnen (ohne Windows, ueberall testbar) ----------------
def schluessel(schirme: list[tuple]) -> str:
    return "|".join(",".join(str(v) for v in s) for s in sorted(schirme))


def sichtbar(p: dict, schirme: list[tuple]) -> bool:
    """Liegt die Titelleiste (Mitte oben) auf einem angeschlossenen Bildschirm?"""
    x, y = p["x"] + p["w"] // 2, p["y"] + 20
    return any(l <= x < r and o <= y < u for l, o, r, u in schirme)


def gueltig(p) -> bool:
    return isinstance(p, dict) and all(type(p.get(k)) is int for k in "xywh") and p["w"] >= 200 and p["h"] >= 150


def waehle(stand: dict, schirme: list[tuple]) -> dict | None:
    """Platz fuer die jetzige Bildschirm-Anordnung, sonst der letzte, wenn er noch zu sehen waere."""
    pl = stand.get("plaetze") if isinstance(stand.get("plaetze"), dict) else {}
    for k in (schluessel(schirme), stand.get("zuletzt")):
        p = pl.get(k) if isinstance(k, str) else None
        if gueltig(p) and sichtbar(p, schirme):
            return p
    return None


def normal_im_schirm(r: tuple, schirm: tuple) -> dict:
    """Normale Groesse eines maximierten Fensters, sicher auf dem Bildschirm, auf dem es maximiert ist."""
    l, o, re, u = schirm
    p = {"x": r[0], "y": r[1], "w": r[2] - r[0], "h": r[3] - r[1]}
    if gueltig(p) and sichtbar(p, [schirm]):
        return p
    b, h = re - l, u - o
    return {"x": l + b // 10, "y": o + h // 10, "w": b * 8 // 10, "h": h * 8 // 10}


def lies(datei: Path) -> dict:
    try:
        d = json.loads(datei.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


# ---------------- Windows ----------------
class Fenster:
    def __init__(self, profil: str):
        import ctypes
        from ctypes import wintypes as w
        self.c, self.w, self.profil = ctypes, w, profil.lower()
        self.pids: dict[int, bool] = {}
        u = self.u = ctypes.WinDLL("user32", use_last_error=True)   # eigene Instanz: argtypes stoeren niemanden
        H, I, B = w.HWND, ctypes.c_int, w.BOOL
        self.ENUM = ctypes.WINFUNCTYPE(B, H, w.LPARAM)
        self.MON = ctypes.WINFUNCTYPE(B, w.HMONITOR, w.HDC, ctypes.POINTER(w.RECT), w.LPARAM)

        class WP(ctypes.Structure):
            _fields_ = [("length", w.UINT), ("flags", w.UINT), ("showCmd", w.UINT), ("min", w.POINT), ("max", w.POINT), ("normal", w.RECT)]
        self.WP = WP
        for name, res, args in (
                ("EnumWindows", B, [self.ENUM, w.LPARAM]), ("EnumDisplayMonitors", B, [w.HDC, ctypes.c_void_p, self.MON, w.LPARAM]),
                ("IsWindow", B, [H]), ("IsWindowVisible", B, [H]), ("IsIconic", B, [H]), ("IsZoomed", B, [H]),
                ("GetClassNameW", I, [H, w.LPWSTR, I]), ("GetWindowTextW", I, [H, w.LPWSTR, I]),
                ("GetWindowThreadProcessId", w.DWORD, [H, ctypes.POINTER(w.DWORD)]), ("GetWindowRect", B, [H, ctypes.POINTER(w.RECT)]),
                ("GetWindowPlacement", B, [H, ctypes.POINTER(WP)]), ("ShowWindow", B, [H, I]), ("SetWindowPos", B, [H, H, I, I, I, I, w.UINT])):
            f = getattr(u, name)
            f.restype, f.argtypes = res, args

    def dpi(self) -> None:
        """Dieser Faden rechnet in echten Pixeln (Bildschirme mit verschiedener Skalierung). Ab Windows 10 1703."""
        try:
            f = self.u.SetThreadDpiAwarenessContext
            f.restype, f.argtypes = self.c.c_void_p, [self.c.c_void_p]
            f(self.c.c_void_p(-4)) or f(self.c.c_void_p(-3))
        except AttributeError:
            pass

    def _text(self, f, h) -> str:
        b = self.c.create_unicode_buffer(256)
        f(h, b, 256)
        return b.value

    def pid(self, h) -> int:
        p = self.w.DWORD()
        self.u.GetWindowThreadProcessId(h, self.c.byref(p))
        return p.value

    def _hud_prozess(self, pid: int) -> bool:
        if pid not in self.pids:
            import psutil
            try:
                self.pids[pid] = self.profil in " ".join(psutil.Process(pid).cmdline()).lower()
            except psutil.Error:
                return False
        return self.pids[pid]

    def lebt(self, h) -> bool:
        return bool(self.u.IsWindow(h))

    def finde(self) -> int:
        treffer: list[int] = []

        def cb(h, _):
            if self.u.IsWindowVisible(h) and self._text(self.u.GetWindowTextW, h) == TITEL and self._text(self.u.GetClassNameW, h) == KLASSE \
                    and self._hud_prozess(self.pid(h)):
                treffer.append(h)
            return True
        self.u.EnumWindows(self.ENUM(cb), 0)
        if not treffer:
            self.pids.clear()   # Prozessnummern werden wiederverwendet
        return treffer[0] if treffer else 0

    def schirme(self) -> list[tuple]:
        out: list[tuple] = []

        def cb(_m, _dc, r, _l):
            r = r.contents
            out.append((r.left, r.top, r.right, r.bottom))
            return True
        self.u.EnumDisplayMonitors(None, None, self.MON(cb), 0)
        return out

    def rechteck(self, h) -> tuple:
        r = self.w.RECT()
        self.u.GetWindowRect(h, self.c.byref(r))
        return r.left, r.top, r.right, r.bottom

    def lesen(self, h) -> dict | None:
        """Jetziger Platz. None = gerade nicht zu sehen (Mini-Modus) oder in der Taskleiste: dann gilt weiter der letzte."""
        if not self.u.IsWindowVisible(h) or self.u.IsIconic(h):
            return None
        r, schirme = self.rechteck(h), self.schirme()
        mx, my = (r[0] + r[2]) // 2, (r[1] + r[3]) // 2
        schirm = next((s for s in schirme if s[0] <= mx < s[2] and s[1] <= my < s[3]), None)
        if not schirm:
            return None
        if self.u.IsZoomed(h) and r != schirm:
            wp = self.WP(length=self.c.sizeof(self.WP))
            self.u.GetWindowPlacement(h, self.c.byref(wp))
            n = wp.normal
            return {**normal_im_schirm((n.left, n.top, n.right, n.bottom), schirm), "max": True, "voll": False}
        if r == schirm:
            return {**normal_im_schirm((0, 0, 0, 0), schirm), "max": True, "voll": True}
        return {"x": r[0], "y": r[1], "w": r[2] - r[0], "h": r[3] - r[1], "max": False, "voll": False}

    def setzen(self, h, p: dict) -> None:
        """Fenster an den gemerkten Platz. Sitzt es dort schon, passiert nichts (kein Flackern)."""
        if self.u.IsIconic(h):
            return
        ist = self.lesen(h)
        if not ist:
            return
        schirme = self.schirme()
        von = next((s for s in schirme if sichtbar(ist, [s])), None)
        nach = next((s for s in schirme if sichtbar(p, [s])), None)
        if not nach:
            return
        lage = 0x0014                                   # SWP_NOZORDER | SWP_NOACTIVATE
        if ist["voll"]:                                 # Vollbild bleibt Vollbild, nur auf den richtigen Bildschirm
            if von != nach:
                self.u.SetWindowPos(h, None, nach[0], nach[1], nach[2] - nach[0], nach[3] - nach[1], lage)
            return
        if p["max"] and ist["max"] and von == nach:
            return
        if not p["max"] and ist == {**p, "voll": False}:
            return
        if self.u.IsZoomed(h):
            self.u.ShowWindow(h, 4)                     # SW_SHOWNOACTIVATE: normale Groesse
        for _ in range(2):                              # zweimal: beim Wechsel auf andere Skalierung passt Edge die Groesse selbst an
            self.u.SetWindowPos(h, None, p["x"], p["y"], p["w"], p["h"], lage)
        if p["max"]:
            self.u.ShowWindow(h, 3)                     # SW_MAXIMIZE


class Merker:
    def __init__(self, ordner: Path, api, uhr=time.monotonic):
        self.datei, self.kiosk, self.api, self.uhr = ordner / "fenster.json", ordner / "kiosk.flag", api, uhr
        self.h, self.seit, self.nachgezogen, self.ziel = 0, 0.0, True, None
        self.ohne = False                                # schon einmal nachgesehen und kein Fenster da: das naechste ist frisch geoeffnet

    def _kiosk(self) -> bool:
        try:
            return self.kiosk.read_text(encoding="ascii").strip() == "1"
        except OSError:
            return False

    def _erster(self) -> dict | None:
        """Nichts Gemerktes: frisch geoeffnetes Fenster maximieren, auf --start-maximized allein ist bei Edge kein Verlass.
        Stand das Fenster schon vor dem HUD-Dienst da (Update), bleibt es, wie es ist."""
        p = self.api.lesen(self.h) if self.ohne and not self._kiosk() else None
        return {**p, "max": True} if p and not p["voll"] else None

    def schritt(self) -> None:
        if not self.h or not self.api.lebt(self.h):
            self.h = self.api.finde()
            if not self.h:
                self.ohne = True
                return
            stand, self.seit = lies(self.datei), self.uhr()
            # Nach einem Update startet nur der HUD-Dienst neu, das Fenster ist noch dasselbe: nicht anfassen
            bekannt = stand.get("fenster") == [int(self.h), self.api.pid(self.h)]
            self.ziel = None if bekannt else waehle(stand, self.api.schirme()) or self._erster()
            self.ohne = False
            self.nachgezogen = bekannt
            if self.ziel:
                self.api.setzen(self.h, self.ziel)
            return
        alter = self.uhr() - self.seit
        if not self.nachgezogen and alter >= NACHZIEHEN:
            self.nachgezogen = True
            if self.ziel:
                self.api.setzen(self.h, self.ziel)
        if alter >= MERKEN_AB:
            self.merken()

    def merken(self) -> None:
        p = self.api.lesen(self.h)
        if not p:
            return
        alt, k = lies(self.datei), schluessel(self.api.schirme())
        pl = dict(alt["plaetze"]) if isinstance(alt.get("plaetze"), dict) else {}
        if p["voll"]:
            hier = [s for s in self.api.schirme() if sichtbar(p, [s])]
            if gueltig(pl.get(k)) and sichtbar(pl[k], hier):
                p = pl[k]                               # normale Groesse von vor dem Vollbild behalten
            p = {**p, "voll": not self._kiosk()}        # "Immer im Vollbild starten" ist eine Einstellung, nicht von Hand
        pl.pop(k, None)
        pl[k] = p                                       # zuletzt benutzte Anordnung ans Ende, hoechstens 8 behalten
        neu = {"fenster": [int(self.h), self.api.pid(self.h)], "zuletzt": k, "max": p["max"], "voll": p["voll"],
               "plaetze": dict(list(pl.items())[-8:])}
        if neu == alt:
            return
        tmp = self.datei.with_suffix(".tmp")
        tmp.write_text(json.dumps(neu), encoding="utf-8")
        os.replace(tmp, self.datei)


def starten(ordner: Path) -> None:
    def lauf():
        api = Fenster(str(ordner / "edge-profile"))
        api.dpi()
        m, gemeldet = Merker(ordner, api), ""
        while True:
            try:
                m.schritt()
            except Exception as exc:  # noqa: BLE001 - Fensterplatz ist Komfort, darf den HUD-Dienst nie stoeren
                if str(exc) != gemeldet:
                    gemeldet = str(exc)
                    print(f"[fenster] {exc}", flush=True)
            time.sleep(1.0)
    threading.Thread(target=lauf, daemon=True, name="hud-fenster").start()
