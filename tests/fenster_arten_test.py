"""Wiederhergestellte Fenster (SHOW.load beim Start) dürfen nicht leer bleiben, wenn ihre Art
(chlog „Was ist neu“, sim, fn, recap …) erst später per SHOW.addType dazukommt.
Fehlerbild (18.12.): nach Update „Was ist neu“-Fenster leer, Bild-Symbol statt Notiz-Symbol."""
import pathlib, re, sys

html = (pathlib.Path(__file__).resolve().parents[1] / "server/hud/index.html").read_text(encoding="utf-8")
fehler = []
m = re.search(r"addType\(name, fn, icon\) \{(.*?)\n    \},", html, re.S)
if not m:
    fehler.append("SHOW.addType nicht gefunden")
else:
    body = m.group(1)
    if "S.wins.forEach" not in body or "render(W)" not in body:
        fehler.append("addType zeichnet schon offene Fenster seiner Art nicht neu")
    if ".sw-head use" not in body:
        fehler.append("addType setzt das Symbol offener Fenster nicht")
r = re.search(r"  function render\(W\) \{(.*?)\n  \}", html, re.S)
if not r or "!R[d.type]" not in r.group(1):
    fehler.append("render: unbekannte Art fällt still auf leeren Text zurück")
if not re.search(r"function restore\(id\) \{[^\n]*W\.stale[^\n]*render\(W\)", html):
    fehler.append("restore: verkleinertes Fenster wird nach addType nicht neu gezeichnet")
load = html.find("SHOW.load(")
spaet = [a for a in re.findall(r'SHOW\.addType\("([^"]+)"', html[load:])] if load > 0 else []
if fehler:
    print("\n".join(fehler)); sys.exit(1)
print(f"OK: Fenster-Arten nach SHOW.load ({', '.join(spaet)}) werden nachgezeichnet")
