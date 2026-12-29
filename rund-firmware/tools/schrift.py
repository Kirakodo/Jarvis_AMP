#!/usr/bin/env python3
"""Backt die Schriften, die das Gerät selbst braucht (Hinweise, laufende Zeiten und Notfall-Uhr), in jarvis-rund/schrift.h.
Alles andere malt der Server. Aufruf: python3 rund-firmware/tools/schrift.py (braucht Pillow)."""
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

HIER = Path(__file__).resolve().parent
FONTS = HIER.parents[1] / "server" / "hud" / "assets" / "fonts"
KLEIN = "".join(chr(c) for c in range(32, 127)) + "ÄÖÜäöüß°·…–€§"
SCHRIFTEN = (("KLEIN", "rajdhani-600.woff2", 30, KLEIN), ("MITTEL", "rajdhani-500.woff2", 96, "0123456789:"), ("GROSS", "rajdhani-500.woff2", 170, "0123456789:"))


def backen(name, datei, groesse, zeichen):
    f = ImageFont.truetype(str(FONTS / datei), groesse)
    auf, ab = f.getmetrics()
    daten, glyphen = bytearray(), []
    for z in sorted(set(zeichen)):
        x0, y0, x1, y1 = f.getbbox(z, anchor="ls")
        w, h = max(0, x1 - x0), max(0, y1 - y0)
        ofs = len(daten)
        if w and h:
            b = Image.new("L", (w, h), 0)
            ImageDraw.Draw(b).text((-x0, -y0), z, font=f, fill=255, anchor="ls")
            px = [p >> 4 for p in b.tobytes()]
            if len(px) % 2:
                px.append(0)
            daten += bytes((px[i] << 4) | px[i + 1] for i in range(0, len(px), 2))
        glyphen.append((ord(z), ofs, w, h, x0, y0, round(f.getlength(z))))
    zeilen = [f"static const uint8_t {name}_D[] = {{"]
    zeilen += ["  " + ",".join(str(b) for b in daten[i:i + 32]) + "," for i in range(0, len(daten), 32)]
    zeilen += ["};", f"static const Glyphe {name}_G[] = {{"]
    zeilen += ["  {" + ",".join(map(str, g)) + "}," for g in glyphen]
    zeilen += ["};", f"static const Schrift {name} = {{{name}_D, {name}_G, {len(glyphen)}, {auf}, {ab}}};", ""]
    return "\n".join(zeilen)


kopf = "// Erzeugt von tools/schrift.py, nicht von Hand ändern. Schrift: Rajdhani (SIL OFL 1.1).\n#pragma once\n#include \"malen.h\"\n\n"
(HIER.parent / "jarvis-rund" / "schrift.h").write_text(kopf + "\n".join(backen(*s) for s in SCHRIFTEN), encoding="utf-8")
