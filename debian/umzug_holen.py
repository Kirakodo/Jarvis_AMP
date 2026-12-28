"""Umzug von Jarvis, Seite des NEUEN Servers: holt alles vom alten Server. Nur Standardbibliothek.
Gegenseite: server/hud/assets/jarvis_umzug.py. Aufgerufen von debian/umzug.sh, läuft als Benutzer jarvis.

  python3 -I umzug_holen.py <schritt> <jarvis-ordner>     (Umzugscode in JARVIS_UMZUG_CODE)
    pruefen   Verbindung, Größe, Platz (schreibt nichts)
    env       Einstellungen des alten Servers im Format von /etc/jarvis/jarvis.env
    holen     erster Durchgang, der alte Jarvis läuft weiter (ohne Datenbanken)
    schluss   alter Jarvis hält an, Rest und Datenbanken holen, alles prüfen
    fertig    alter Server prüft den neuen und wird Rechenhelfer (Port in JARVIS_NEU_PORT)
    puls      sagt dem angehaltenen alten Jarvis, dass es noch weitergeht
    abbruch   alter Jarvis startet wieder normal
Abgebrochene Durchgänge machen dort weiter, wo sie waren: Was mit gleicher Größe und gleichem Datum da ist, wird übersprungen.
"""
from __future__ import annotations

import base64
import hashlib
import http.client
import ipaddress
import json
import os
import re
import secrets
import shutil
import sqlite3
import ssl
import sys
import time
import urllib.parse
from pathlib import Path

KLEIN = 512 << 10
_DB = re.compile(r"\.(?:db|sqlite3?)(?:-wal|-shm|-journal)?$", re.I)   # wie in jarvis_umzug.py
_WURZELN = ("data", "tts/voices", "weltblick/app/.env", "weltblick/app/.gev-cache")


class Fehler(RuntimeError):
    pass


def gb(b: float) -> str:
    return f"{b / 1e9:.1f} GB".replace(".", ",") if b >= 1e9 else f"{b / 1e6:.0f} MB"


def sag(t: str) -> None:
    print(t, flush=True)


class Alt:
    """Verbindung zum alten Server. Der Schlüssel geht nur raus, wenn das Zertifikat zum Umzugscode passt."""

    def __init__(self, code: str):
        try:
            c = re.sub(r"\s", "", code)
            d = json.loads(base64.urlsafe_b64decode(c + "=" * (-len(c) % 4)))
            self.host, self.port, self.key, self.fp = str(d["h"]), int(d["p"]), str(d["k"]), [str(x) for x in d["f"]]
        except (ValueError, KeyError, TypeError):
            raise Fehler("Der Umzugscode ist unvollständig. Bitte den ganzen Befehl aus dem Fenster Umzug kopieren.") from None
        self.ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        self.ctx.check_hostname, self.ctx.verify_mode = False, ssl.CERT_NONE   # geprüft wird der Fingerabdruck
        self.c: http.client.HTTPSConnection | None = None

    def _neu(self) -> http.client.HTTPSConnection:
        c = http.client.HTTPSConnection(self.host, self.port, timeout=180, context=self.ctx)
        c.connect()
        ist = hashlib.sha256(c.sock.getpeercert(True) or b"").hexdigest()
        if ist not in self.fp:
            c.close()
            raise Fehler("Das Zertifikat des alten Servers passt nicht zum Umzugscode. Bitte im Fenster Umzug einen neuen Code holen.")
        return c

    def frage(self, was: str, body=None, **p):
        """Offene Antwort (Status 200), sonst Fehler. Bricht die Verbindung ab, fliegt OSError/HTTPException."""
        url = "/j/umzug/holen/" + was + ("?" + urllib.parse.urlencode(p) if p else "")
        kopf = {"x-jarvis-umzug": self.key, "Accept": "application/json"}
        for versuch in (0, 1):
            c, self.c = self.c or self._neu(), None
            try:
                c.request("POST" if body is not None else "GET", url, json.dumps(body).encode() if body is not None else None, kopf)
                r = c.getresponse()
                break
            except (OSError, http.client.HTTPException):   # der Server hatte die alte Verbindung schon geschlossen
                c.close()
                if versuch:
                    raise
        r.verbindung = c
        return r

    def fertig(self, r) -> None:
        """Verbindung behalten, wenn die Antwort ganz gelesen ist."""
        if r.isclosed() and not r.will_close:
            self.c = r.verbindung
        else:
            r.verbindung.close()

    def json(self, was: str, body=None, **p) -> tuple[int, dict]:
        r = self.frage(was, body, **p)
        try:
            d = json.loads(r.read() or b"{}")
        except ValueError:
            d = {}
        self.fertig(r)
        return r.status, d if isinstance(d, dict) else {}

    def info(self) -> dict:
        st, d = self.json("info")
        if st != 200 or d.get("jarvis_umzug") != 1:
            raise Fehler("Der Umzugscode gilt nicht mehr (24 Stunden). Bitte im Fenster Umzug einen neuen holen." if st in (401, 403)
                         else "Der alte Server aktualisiert sich gerade." if d.get("jarvis_wartung")
                         else f"Unter {self.host}:{self.port} antwortet kein Jarvis mit Umzug (HTTP {st}). Bitte zuerst den alten Jarvis aktualisieren.")
        return d


def geduldig(tun, was: str, sek: float = 600):
    """Bei Netzfehlern neu versuchen."""
    t0, pause = time.time(), 2.0
    while True:
        try:
            return tun()
        except (OSError, http.client.HTTPException) as exc:
            if time.time() - t0 > sek:
                raise Fehler(f"{was}: keine Verbindung zum alten Server ({type(exc).__name__}: {exc})") from None
            sag(f"  Verbindung unterbrochen ({type(exc).__name__}), neuer Versuch in {pause:.0f} s ...")
            time.sleep(pause)
            pause = min(30, pause * 2)


class Ziel:
    def __init__(self, wurzel: str, alt: Alt):
        self.R, self.alt = Path(wurzel).resolve(), alt
        self.merk = self.R / "data" / "umzug_neu.json"
        self.stand = self.lesen()

    def lesen(self) -> dict:
        try:
            return json.loads(self.merk.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    def merken(self, **neu) -> None:
        self.stand.update(neu)
        self.merk.parent.mkdir(parents=True, exist_ok=True)
        t = self.merk.with_name(self.merk.name + ".neu")
        fd = os.open(t, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(self.stand, f, ensure_ascii=False)
        os.replace(t, self.merk)

    def pfad(self, rel: str) -> Path:
        if "\0" in rel or any(t in ("", ".", "..") for t in rel.split("/")) or not any(rel == w or rel.startswith(w + "/") for w in _WURZELN):
            raise Fehler(f"Der alte Server schickt einen unerlaubten Pfad: {rel[:120]}")
        p = self.R / rel
        for e in p.parents:   # nie durch einen Verweis hindurch schreiben
            if e == self.R:
                break
            if e.is_symlink():
                e.unlink()
        return p

    # ---- Liste ----
    def liste(self) -> tuple[list, list]:
        def tun():
            r = self.alt.frage("liste")
            if r.status != 200:
                r.verbindung.close()
                raise Fehler(f"Dateiliste nicht bekommen (HTTP {r.status}).")
            out, ende = [], None
            for z in r:
                d = json.loads(z)
                if isinstance(d, dict):
                    ende = d
                else:
                    out.append(d)
            r.verbindung.close()
            if not ende or ende.get("ende") != len(out):
                raise http.client.IncompleteRead(b"")
            return out, ende.get("unlesbar") or []
        return geduldig(tun, "Dateiliste")

    @staticmethod
    def gleich(p: Path, g: int, m: int) -> bool:
        try:
            st = os.lstat(p)
        except OSError:
            return False
        return (st.st_mode & 0o170000) == 0o100000 and st.st_size == g and st.st_mtime_ns == m

    def _platz_machen(self, p: Path) -> None:
        """Steht dort etwas anderer Art (Ordner statt Datei), weg damit. Nur auf dem neuen Server."""
        if p.is_dir() and not p.is_symlink():
            shutil.rmtree(p)

    def _ablegen(self, teil: Path, p: Path, m: int, rechte: int) -> None:
        self._platz_machen(p)
        os.chmod(teil, rechte | 0o600)
        os.utime(teil, ns=(m, m))
        os.replace(teil, p)

    # ---- ein Durchgang ----
    def durchgang(self, schluss: bool) -> dict:
        alt_r, neu_r = self.stand.get("alt_ordner") or "", str(self.R)
        liste, unlesbar = self.liste()
        self.alt_rest: list = []
        da = {e[0] for e in liste}
        ordner = [e for e in liste if e[1] == "d"]
        for rel, _, _, _, rechte, _ in ordner:
            p = self.pfad(rel)
            if p.is_symlink() or p.is_file():
                p.unlink()
            p.mkdir(parents=True, exist_ok=True)
            os.chmod(p, rechte | 0o700)
        for rel, art, _, _, _, ziel in liste:
            if art == "l":
                p = self.pfad(rel)
                if alt_r and (ziel == alt_r or ziel.startswith(alt_r + "/")):
                    ziel = neu_r + ziel[len(alt_r):]
                if p.is_symlink() and os.readlink(p) == ziel:
                    continue
                self._platz_machen(p)
                p.parent.mkdir(parents=True, exist_ok=True)
                p.unlink(missing_ok=True)
                os.symlink(ziel, p)
        dateien = [e for e in liste if e[1] == "f" and (schluss or not _DB.search(e[0]))]
        offen = [e for e in dateien if not self.gleich(self.pfad(e[0]), e[2], e[3])]
        self.gesamt, self.fertig_b, self.t0, self.t_sag = sum(e[2] for e in offen), 0, time.time(), time.time()
        sag(f"  {len(dateien)} Dateien, davon {len(offen)} zu holen ({gb(self.gesamt)})")
        if schluss:   # Reste eines früheren Versuchs: ein fremdes -wal neben der Datenbank würde sie beschädigen
            for e in dateien:
                if re.search(r"\.(?:db|sqlite3?)$", e[0], re.I):
                    for x in ("-wal", "-shm", "-journal"):
                        if e[0] + x not in da:
                            self.pfad(e[0] + x).unlink(missing_ok=True)
        geaendert: list = []
        for e in offen:
            self.pfad(e[0]).parent.mkdir(parents=True, exist_ok=True)
        klein = [e for e in offen if e[2] <= KLEIN]
        while klein:
            block, g = [], 0
            while klein and len(block) < 1000 and g < 32 << 20:
                block.append(klein.pop())
                g += block[-1][2]
            geaendert += geduldig(lambda b=block: self._paket(b), "Dateien holen")
        for e in offen:
            if e[2] > KLEIN and not geduldig(lambda x=e: self._gross(x), e[0]):
                geaendert.append(e)
        # Was seit dem letzten Durchgang auf dem alten Server gelöscht wurde, auch hier löschen. Nur Dateien, die von dort kamen.
        geloescht = 0
        for rel, (g, m) in (self.stand.get("geholt") or {}).items():
            if rel not in da and self.gleich(self.pfad(rel), g, m):
                self.pfad(rel).unlink()
                geloescht += 1
        weg = {e[0] for e in geaendert}
        self.merken(geholt={e[0]: [e[2], e[3]] for e in dateien if e[0] not in weg})
        return {"dateien": len(dateien), "geholt": len(offen) - len(geaendert), "geaendert": [e[0] for e in geaendert], "geloescht": geloescht,
                "unlesbar": unlesbar}

    def _anzeige(self, b: int) -> None:
        self.fertig_b += b
        if time.time() - self.t_sag >= 10:
            self.t_sag = time.time()
            tempo = self.fertig_b / max(1.0, self.t_sag - self.t0)
            rest = max(0, self.gesamt - self.fertig_b) / max(1.0, tempo)
            sag(f"  ... {gb(self.fertig_b)} von {gb(self.gesamt)} ({min(100, 100 * self.fertig_b // max(1, self.gesamt))} %), {gb(tempo)}/s, noch etwa {max(1, round(rest / 60))} Min")

    def _paket(self, block: list) -> list:
        """Viele kleine Dateien auf einmal. Gibt zurück, was sich inzwischen geändert hat."""
        rest = [e for e in block if not self.gleich(self.R / e[0], e[2], e[3])]
        if not rest:
            return []
        r = self.alt.frage("paket", [[e[0], e[2], e[3]] for e in rest])
        if r.status != 200:
            r.verbindung.close()
            raise Fehler(f"Dateien nicht bekommen (HTTP {r.status}).")
        weg = []
        for rel, _, g, m, rechte, _ in rest:
            kopf = json.loads(r.readline() or b"[]")
            if not kopf or kopf[0] != rel:
                raise http.client.IncompleteRead(b"")
            if kopf[1] < 0:
                weg.append([rel, "f", g, m, rechte, ""])
                continue
            daten = r.read(g) if g else b""
            if len(daten) != g:
                raise http.client.IncompleteRead(daten)
            p = self.R / rel
            teil = p.with_name(p.name[:200] + ".umzug-teil")
            teil.write_bytes(daten)
            self._ablegen(teil, p, m, rechte)
            self._anzeige(g)
        r.verbindung.close()
        return weg

    def _gross(self, e: list) -> bool:
        """Große Datei, macht nach einem Abbruch an derselben Stelle weiter. False = hat sich inzwischen geändert."""
        rel, _, g, m, rechte, _ = e
        p = self.R / rel
        teil, merk = p.with_name(p.name[:200] + ".umzug-teil"), p.with_name(p.name[:200] + ".umzug-stand")
        kennung = f"{g} {m}"
        try:
            ab = teil.stat().st_size if merk.read_text() == kennung else 0
        except OSError:
            ab = 0
        if not ab or ab > g:
            ab = 0
            teil.unlink(missing_ok=True)
            merk.write_text(kennung)
        if ab < g:
            r = self.alt.frage("datei", p=rel, s=g, m=m, ab=ab)
            if r.status != 200:
                r.verbindung.close()
                teil.unlink(missing_ok=True)
                merk.unlink(missing_ok=True)
                if r.status == 409:
                    return False
                raise Fehler(f"{rel}: HTTP {r.status}")
            with open(teil, "ab") as f:
                while b := r.read(1 << 20):
                    f.write(b)
                    ab += len(b)
                    self._anzeige(len(b))
            r.verbindung.close()
            if ab != g:
                raise http.client.IncompleteRead(b"")
        self._ablegen(teil, p, m, rechte)
        merk.unlink(missing_ok=True)
        return True


# ---------------- Schritte ----------------
def pruefen(z: Ziel) -> None:
    i = z.alt.info()
    st, d = z.alt.json("platz")
    if st == 200 and d.get("bytes"):
        sag("  Das zieht um:")
        for t in d["teile"]:
            sag(f"    {gb(t['bytes']):>9}  {t['name']}")
        sag(f"    {gb(d['bytes']):>9}  zusammen, {d['dateien']} Dateien")
        sag(f"    {gb(d['programme']):>9}  Programme, die hier neu installiert werden")
        schon = sum(g for g, _ in (z.stand.get("geholt") or {}).values())
        frei, noetig = shutil.disk_usage(z.R).free, max(0, d["bedarf"] - schon) + 10e9
        if frei < noetig:
            raise Fehler(f"Zu wenig Platz: Hier sind {gb(frei)} frei, gebraucht werden etwa {gb(noetig)} (mit 10 GB Reserve).")
        sag(f"  Platz reicht: {gb(frei)} frei.")
    z.merken(zeitzone=i.get("zeitzone") or "", alt_ordner=i["ordner"], alt_host=z.alt.host, alt_port=z.alt.port, alt_fp=z.alt.fp, ziele=i.get("ziele") or [])


def _wert(v: str) -> str:
    """In Anführungszeichen so, dass systemd (EnvironmentFile) und bash dasselbe lesen."""
    return '"' + re.sub(r'([\\"$`])', r"\\\1", v.replace("\0", "")) + '"'


def env(z: Ziel) -> None:
    e = dict(z.alt.info()["env"])
    namen = []
    for h in e.pop("JARVIS_PUBLIC_HOST", "").split(","):   # Namen ziehen mit um, die IP-Adresse des alten Servers nicht
        try:
            ipaddress.ip_address(h.strip().strip("[]"))
        except ValueError:
            namen += [h.strip()] if h.strip() else []
    if namen:
        e["JARVIS_PUBLIC_HOST"] = ",".join(namen)
    for k, v in e.items():
        if re.fullmatch(r"[A-Z][A-Z0-9_]*", k):
            print(f"{k}={_wert(str(v))}")


def _melden(d: dict) -> None:
    sag(f"  Fertig: {d['geholt']} geholt" + (f", {d['geloescht']} gelöscht" if d["geloescht"] else "")
        + (f", {len(d['geaendert'])} haben sich gerade geändert (kommen beim Schluss dran)" if d["geaendert"] else ""))
    if d["unlesbar"]:
        sag(f"  WARNUNG: {len(d['unlesbar'])} Dateien konnte der alte Jarvis selbst nicht lesen, sie fehlen hier:")
        for x in d["unlesbar"][:10]:
            sag(f"    {x}")


def holen(z: Ziel) -> None:
    for n in range(3):   # beim ersten Mal dauert es, danach nur noch, was sich in der Zeit geändert hat
        d = z.durchgang(False)
        _melden(d)
        if n and d["geholt"] < 200 or z.gesamt < 1e9:
            break


def _pythons(z: Ziel) -> None:
    """Python-Umgebungen in data/ zeigen auf die Python-Version des alten Servers. Hier heißt der Ordner evtl. anders (3.12.11 statt 3.12.9)."""
    d = z.R / "tools" / "python"
    vorhanden = sorted((x for x in d.glob("cpython-*") if x.is_dir() and not x.is_symlink()), key=lambda x: [int(n) for n in re.findall(r"\d+", x.name)[:3]])
    for wurzel, ordner, dateien in os.walk(z.R / "data"):
        for n in dateien:
            p = os.path.join(wurzel, n)
            if n.startswith("python") and os.path.islink(p) and not os.path.exists(p):
                m = re.search(r"/tools/python/((cpython-3\.\d+)[^/]*)/", os.readlink(p))
                passt = [x for x in vorhanden if m and re.match(re.escape(m[2]) + r"(\.|-)", x.name)]
                if passt and not (d / m[1]).exists():
                    os.symlink(passt[-1].name, d / m[1])


def schluss(z: Ziel) -> None:
    i = z.alt.info()
    if i["phase"] != "schluss":
        st, d = z.alt.json("schluss", {})
        if st != 200:
            raise Fehler(d.get("fehler") or d.get("detail") or f"Der alte Jarvis hält nicht an (HTTP {st}).")
        t0 = time.time()
        while True:
            time.sleep(2)
            try:
                if z.alt.info()["phase"] == "schluss":
                    break
            except (Fehler, OSError, http.client.HTTPException):   # zwischen HUD und Ersatz-Server ist der Port kurz zu
                pass
            if time.time() - t0 > 180:
                raise Fehler("Der alte Jarvis hat nicht angehalten.")
    sag("  Der alte Jarvis ist angehalten. App und PC zeigen „Jarvis zieht um“.")
    for _ in range(3):
        d = z.durchgang(True)
        if not d["geaendert"]:
            break
    else:
        raise Fehler("Dateien ändern sich noch, obwohl Jarvis angehalten ist: " + ", ".join(d["geaendert"][:5]))
    _melden(d)
    kaputt = []
    for rel in z.stand["geholt"]:
        p = z.R / rel
        if re.search(r"\.(?:db|sqlite3?)$", rel, re.I) and p.stat().st_size:
            try:
                with open(p, "rb") as f:
                    if f.read(15) != b"SQLite format 3":
                        continue
                c = sqlite3.connect(p, timeout=30)
                try:
                    if (erg := c.execute("PRAGMA quick_check(1)").fetchone()[0]) != "ok":
                        kaputt.append(f"{rel}: {erg}")
                finally:
                    c.close()
            except sqlite3.OperationalError as exc:
                if "no such module" not in str(exc) and "unable to open" not in str(exc):   # Erweiterung fehlt hier: nicht prüfbar
                    kaputt.append(f"{rel}: {exc}")
            except sqlite3.Error as exc:
                kaputt.append(f"{rel}: {exc}")
    if kaputt:   # war sie schon auf dem alten Server beschädigt, ist die Kopie genauso gut wie das Original
        sag("  WARNUNG: Diese Datenbanken melden Fehler (Kopie ist Byte für Byte vollständig):")
        for x in kaputt[:10]:
            sag("    " + x)
    _pythons(z)
    for wurzel, _, dateien in os.walk(z.R / "data"):   # Reste abgebrochener Übertragungen
        for n in dateien:
            if n.endswith((".umzug-teil", ".umzug-stand")):
                os.unlink(os.path.join(wurzel, n))
    z.merken(schluss=time.time())


def fertig(z: Ziel) -> None:
    port, key = int(os.environ["JARVIS_NEU_PORT"]), z.stand.get("schluessel") or secrets.token_urlsafe(32)
    z.merken(schluessel=key, port=port)
    t0, letzter = time.time(), ""
    while True:
        try:
            st, d = z.alt.json("fertig", {"host": os.environ.get("JARVIS_NEU_HOST", ""), "port": port, "schluessel": key})
        except Fehler:
            raise
        except (OSError, http.client.HTTPException):
            st, d = 0, {}
        if st == 200 and d.get("ok"):
            break
        if st in (401, 404, 503) and letzter == "weg":   # Antwort ging verloren, der alte Server leitet schon weiter
            break
        letzter = "weg" if st == 0 else ""
        grund = d.get("fehler") or "Der alte Server antwortet nicht."
        if time.time() - t0 > 900:
            raise Fehler(grund)
        sag(f"  {grund} Ist Port {port} (TCP) in der Firewall des neuen Servers offen? Ich versuche es weiter ...")
        time.sleep(15)
    z.merken(fertig=time.time(), geholt={})


def abbruch(z: Ziel) -> None:
    try:
        z.alt.json("abbruch", {})
    except (OSError, http.client.HTTPException, Fehler) as exc:
        sag(f"  Alter Server nicht erreicht ({exc}). Er startet nach 20 Minuten von selbst wieder normal.")


def main() -> int:
    schritte = {"pruefen": pruefen, "env": env, "holen": holen, "schluss": schluss, "fertig": fertig, "puls": lambda z: z.alt.info(), "abbruch": abbruch}
    if len(sys.argv) != 3 or sys.argv[1] not in schritte:
        print(__doc__)
        return 2
    os.umask(0o077)
    try:
        schritte[sys.argv[1]](Ziel(sys.argv[2], Alt(os.environ.get("JARVIS_UMZUG_CODE", ""))))
        return 0
    except Fehler as exc:
        print(f"FEHLER: {exc}", file=sys.stderr, flush=True)
    except (OSError, http.client.HTTPException) as exc:
        print(f"FEHLER: {type(exc).__name__}: {exc}", file=sys.stderr, flush=True)
    return 1


if __name__ == "__main__":
    sys.exit(main())
