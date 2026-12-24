"""Firmware per USB-Kabel auf ein ThinkKira GAT (nRF52840) spielen: Nordic-DFU über den seriellen Anschluss.

Ohne Update-Laufwerk, denn das kann Home Assistant nicht einhängen. Ablauf wie im ThinkKira-Loader (dfu.js) und in
adafruit-nrfutil 0.5.3: Anschluss mit 1200 Baud öffnen und schließen, das Gerät geht in den Update-Modus, dort die
DFU-ZIP (manifest.json, .bin, .dat) in bestätigten Paketen senden. Alles hier blockiert und läuft im Executor.
"""

from __future__ import annotations

import io
import json
import time
import zipfile

SEITE_LOESCHEN = 0.0897  # Sekunden je 4 KB
SEITE_SCHREIBEN = 0.1024


class DfuFehler(Exception):
    """Meldung für den Benutzer."""


def crc16(data: bytes, crc: int = 0xFFFF) -> int:
    for b in data:
        crc = ((crc >> 8) & 0xFF) | ((crc << 8) & 0xFF00)
        crc ^= b
        crc ^= (crc & 0xFF) >> 4
        crc ^= (crc << 12) & 0xFFFF
        crc ^= (crc & 0xFF) << 5
    return crc & 0xFFFF


def paket_lesen(roh: bytes) -> tuple[bytes, bytes]:
    """DFU-ZIP prüfen: (Programm, Startdaten). Beschädigte Downloads fallen hier auf, bevor das Gerät angefasst wird."""
    try:
        with zipfile.ZipFile(io.BytesIO(roh)) as z:
            app = json.loads(z.read("manifest.json"))["manifest"]["application"]
            if max(z.getinfo(app["bin_file"]).file_size, z.getinfo(app["dat_file"]).file_size) > 1_000_000:
                raise DfuFehler("Die Firmware-Datei ist zu groß.")
            prog, dat = z.read(app["bin_file"]), z.read(app["dat_file"])
            soll = app["init_packet_data"]["firmware_crc16"]
    except DfuFehler:
        raise
    except Exception as err:  # noqa: BLE001
        raise DfuFehler("Die Firmware-Datei ist beschädigt. Bitte nochmal versuchen.") from err
    if not prog or crc16(prog) != soll:
        raise DfuFehler("Die Firmware-Datei ist beschädigt. Bitte nochmal versuchen.")
    return prog, dat


def slip(seq: int, daten: bytes) -> bytes:
    n = len(daten)
    k = [seq | (((seq + 1) % 8) << 3) | 0xC0, 14 | ((n & 0x0F) << 4), (n & 0x0FF0) >> 4]
    body = bytes([*k, (~sum(k) + 1) & 0xFF]) + daten
    body += crc16(body).to_bytes(2, "little")
    return b"\xc0" + body.replace(b"\xdb", b"\xdb\xdd").replace(b"\xc0", b"\xdb\xdc") + b"\xc0"


def antippen(port: str) -> None:
    """In den Update-Modus schicken. Das Gerät meldet sich dabei oft schon beim Öffnen ab, das ist richtig so."""
    import serial  # noqa: PLC0415

    try:
        s = serial.Serial(port, 1200, timeout=1, exclusive=True)
    except serial.SerialException as err:
        if "busy" in str(err).lower() or "lock" in str(err).lower():
            raise DfuFehler("Der USB-Anschluss ist gerade von einem anderen Programm in Home Assistant belegt.") from err
        return
    try:
        time.sleep(0.1)
        s.dtr = False
        s.rts = False
        time.sleep(0.1)
    except (OSError, serial.SerialException):
        pass
    finally:
        try:
            s.close()
        except (OSError, serial.SerialException):
            pass


def senden(port: str, prog: bytes, dat: bytes, stand=lambda _p: None) -> None:
    """Firmware an ein Gerät im Update-Modus senden. stand(0..100)"""
    import serial  # noqa: PLC0415

    seq = 0

    def bestaetigt(s, wert: int, sek: float) -> bool:
        ende, buf = time.monotonic() + sek, bytearray()
        while time.monotonic() < ende:
            buf += s.read(max(1, s.in_waiting))
            while (a := buf.find(b"\xc0")) >= 0 and (e := buf.find(b"\xc0", a + 1)) >= 0:
                if e == a + 1:
                    del buf[:e]  # leerer Rahmen: das zweite C0 ist der Anfang des nächsten
                    continue
                r = bytes(buf[a + 1:e]).replace(b"\xdb\xdc", b"\xc0").replace(b"\xdb\xdd", b"\xdb")
                del buf[:e + 1]
                if (r[0] >> 3) & 7 == wert:
                    return True
        return False

    def paket(s, daten: bytes, sek: float = 3) -> None:
        nonlocal seq
        seq = (seq + 1) % 8
        p = slip(seq, daten)
        for _ in range(4):  # gleiche Nummer: ein schon angekommenes Paket nimmt das Gerät nicht doppelt
            s.reset_input_buffer()
            s.write(p)
            if bestaetigt(s, (seq + 1) % 8, sek):
                return
        raise DfuFehler("Das Gerät hat ein Datenpaket nicht bestätigt. Bitte das Update nochmal starten.")

    def i32(*w: int) -> bytes:
        return b"".join(x.to_bytes(4, "little") for x in w)

    seiten, fertig = len(prog) // 4096 + 1, False
    try:
        with serial.Serial(port, 115200, timeout=0.1, write_timeout=10, exclusive=True) as s:
            time.sleep(0.1)
            paket(s, i32(3, 4, 0, 0, len(prog)), 5)  # Start: nur Anwendung
            time.sleep(max(0.5, seiten * SEITE_LOESCHEN))
            paket(s, i32(1) + dat + b"\0\0", 5)
            n = (len(prog) + 511) // 512
            for k in range(n):
                paket(s, i32(4) + prog[k * 512:(k + 1) * 512])
                if k % 8 == 0:
                    time.sleep(SEITE_SCHREIBEN)
                stand(round((k + 1) * 100 / n))
            time.sleep(SEITE_SCHREIBEN)
            paket(s, i32(5), 5)
            fertig = True
            ende = time.monotonic() + seiten * (SEITE_LOESCHEN + SEITE_SCHREIBEN)
            while time.monotonic() < ende:  # offen lassen, bis das Gerät fertig geschrieben hat und sich selbst abmeldet
                s.read(1)
    except (OSError, serial.SerialException) as err:
        if fertig:
            return
        raise DfuFehler("Die USB-Verbindung ist beim Update abgebrochen. Kabel prüfen und das Update nochmal starten.") from err
