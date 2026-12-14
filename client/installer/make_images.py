"""Bilder fuer jarvis-setup.exe im Jarvis-Look (Inno Setup, modern): grosses Seitenbild und kleines Logo oben rechts.

Aufruf (vor ISCC, im CI): python client/installer/make_images.py  -> client/installer/build/*.bmp
Quelle: assets/logo.png. Farben wie im HUD: Void #050B14, Deep Panel #0B2238, Reactor Cyan #22D3EE.
"""
from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[2]
OUT = Path(__file__).resolve().parent / "build"
VOID, PANEL, CYAN = (5, 11, 20), (11, 34, 56), (34, 211, 238)


def _gradient(w: int, h: int) -> Image.Image:
    img = Image.new("RGB", (w, h), VOID)
    d = ImageDraw.Draw(img)
    for y in range(h):
        t = y / max(1, h - 1)
        c = tuple(int(VOID[i] + (PANEL[i] - VOID[i]) * (1 - abs(0.45 - t) * 1.6 if abs(0.45 - t) < 0.625 else 0)) for i in range(3))
        d.line([(0, y), (w, y)], fill=c)
    return img


def _logo(size: int) -> Image.Image:
    return Image.open(ROOT / "assets" / "logo.png").convert("RGBA").resize((size, size), Image.LANCZOS)


def big(scale: int) -> Image.Image:
    w, h = 164 * scale, 314 * scale
    img = _gradient(w, h)
    d = ImageDraw.Draw(img)
    # feines HUD-Raster
    for x in range(0, w, 12 * scale):
        d.line([(x, 0), (x, h)], fill=(9, 22, 36))
    for y in range(0, h, 12 * scale):
        d.line([(0, y), (w, y)], fill=(9, 22, 36))
    lg = _logo(int(w * 0.86))
    img.paste(lg, ((w - lg.width) // 2, int(h * 0.30) - lg.height // 2), lg)
    # Leuchtlinien unten wie die HUD-Panels
    y = int(h * 0.72)
    d.line([(int(w * 0.12), y), (int(w * 0.88), y)], fill=CYAN, width=max(1, scale))
    d.line([(int(w * 0.25), y + 8 * scale), (int(w * 0.75), y + 8 * scale)], fill=(18, 110, 128), width=max(1, scale))
    d.line([(w - 2 * scale, 0), (w - 2 * scale, h)], fill=(18, 110, 128), width=max(1, scale))
    return img


def small(scale: int) -> Image.Image:
    s = 55 * scale
    img = Image.new("RGB", (s, s), VOID)
    lg = _logo(s)
    img.paste(lg, (0, 0), lg)
    return img


def main() -> None:
    OUT.mkdir(exist_ok=True)
    for sc in (1, 2):
        big(sc).save(OUT / f"wizard-{sc}x.bmp")
        small(sc).save(OUT / f"wizard-small-{sc}x.bmp")
    print("Bilder:", ", ".join(sorted(p.name for p in OUT.glob("*.bmp"))))


if __name__ == "__main__":
    main()
