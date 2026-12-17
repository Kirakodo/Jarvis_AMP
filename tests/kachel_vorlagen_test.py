"""Jede feste Kachel in PANELS braucht ihre eigene <template id="tpl-...">,
deren erstes Element die passende Kachel ist. Fehlt eine Vorlage, bricht das
HUD-Skript beim Start ab (Handy-Ansicht und Verbindung fallen aus)."""
import pathlib, re, sys

html = (pathlib.Path(__file__).resolve().parents[1] / "server/hud/index.html").read_text(encoding="utf-8")
block = re.search(r"^const PANELS = \{(.*?)^\};", html, re.S | re.M).group(1)
ids = [m.group(1) for m in re.finditer(r"^\s*([a-z0-9_]+)\s*:\s*\{", block, re.M)
       if "custom: true" not in block[m.start():block.find("\n", m.start())]]
fehler = []
for pid in ids:
    t = re.search(r'<template id="tpl-%s">\s*<section[^>]*data-panel="([^"]+)"' % re.escape(pid), html)
    if not t:
        fehler.append(f"{pid}: keine Vorlage tpl-{pid}")
    elif t.group(1) != pid:
        fehler.append(f"{pid}: tpl-{pid} beginnt mit Kachel {t.group(1)}")
if fehler:
    print("\n".join(fehler)); sys.exit(1)
print(f"OK: {len(ids)} Kacheln mit eigener Vorlage")
