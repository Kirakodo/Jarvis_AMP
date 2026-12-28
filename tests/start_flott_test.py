"""Startbild am Handy ganz kurz, gewählte Funktion sofort, Oberfläche gepackt + 304 (Sven 22.12.).

Aufruf: python tests/start_flott_test.py
"""
import os
import re
import shutil
import sys
import tempfile
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

ROOT = Path(__file__).resolve().parent.parent
tmp = Path(tempfile.mkdtemp(prefix="hud-start-"))
for n in ("hud_server.py", "index.html"):
    shutil.copy2(ROOT / "server" / "hud" / n, tmp / n)
(tmp / "autoupdate.flag").write_text("0", encoding="ascii")
for k in [k for k in os.environ if k.startswith(("JARVIS_", "OPENJARVIS_"))]:
    os.environ.pop(k)
os.environ["HF_HUB_OFFLINE"] = "1"
os.chdir(tmp)
sys.path.insert(0, str(tmp))
import hud_server as h  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

fehler = []


def ok(bed, text):
    print(("OK   " if bed else "FEHL ") + text)
    if not bed:
        fehler.append(text)


roh = (tmp / "index.html").read_bytes()
with TestClient(h.app) as c:
    r = c.get("/", headers={"Accept-Encoding": "gzip"})
    ok(r.status_code == 200 and r.content == roh, "Oberfläche kommt unverändert an")
    ok(r.headers.get("content-encoding") == "gzip" and int(r.headers["content-length"]) < len(roh) / 2, "gepackt übertragen")
    ok("no-cache" in r.headers["cache-control"], "Browser fragt jedes Mal nach (kein alter Stand)")
    tag = r.headers["etag"]
    r = c.get("/", headers={"If-None-Match": tag})
    ok(r.status_code == 304 and not r.content, "unverändert: 304 ohne Inhalt")
    r = c.get("/", headers={"Accept-Encoding": "identity"})
    ok(r.content == roh and "content-encoding" not in r.headers, "ohne gzip: ungepackt")
    (tmp / "index.html").write_bytes(roh + b"\n<!-- neu -->")
    r = c.get("/", headers={"If-None-Match": tag})
    ok(r.status_code == 200 and r.content.endswith(b"<!-- neu -->"), "nach Update sofort die neue Oberfläche")

s = roh.decode("utf-8")
m = re.search(r"setTimeout\(r, FN_START \? (\d+) : (\d+)\)", s)
ok(bool(m) and max(map(int, m.groups())) <= 400, "Startbild am Handy höchstens 0,4 s")
ok(s.count("startFn(") >= 3 and "setTimeout(() => SOLO.open(id)" not in s, "gewählte Funktion startet am Handy ohne feste Wartezeit")
ok("if (FLOTT.benutzt) return;" in s, "kein Neuladen mitten in der Benutzung")
ok(all(s.count(f"    {n}(c, out, t) {{") == 5 for n in ("hoch", "fertig", "kurz")) and all(f'<option value="{k}">' in s for k in ("reaktor", "holo", "anzug", "antrieb", "klassik")), "fünf Klangwelten, je mit PC-Tönen (hoch, fertig) und Handy-Ton (kurz)")
ok(re.search(r'<label for="opt-boot-ton">Startton</label>\s*<select', s) and 'bindSet("#opt-boot-ton", "bootTon"' in s, "Startton wählbar (Einstellung, damit auch per Sprache)")

# Eigene Startmelodie: liegt nur auf dem Server, falsche Dateien werden abgelehnt
ton = b"RIFF\x24\x00\x00\x00WAVEfmt " + bytes(60)
c = TestClient(h.app)
ok(c.get("/j/startton").json()["liste"] == [] and c.get("/j/startton/datei").status_code == 404, "ohne Melodie: leer")
ok(c.put("/j/startton?name=x.m4a", content=b"<html>kein Ton</html>").status_code == 400, "keine Tondatei: abgelehnt")
ok(c.put("/j/startton", content=b"ID3" + bytes(8_000_000)).status_code == 413, "zu groß: abgelehnt")
j = c.put("/j/startton?name=../../riff.wav", content=ton).json()
ok(j["liste"] == [{"v": j["v"], "name": "riff"}] and len(j["v"]) == 16, "Melodie gespeichert, Name ohne Pfad")
j2 = c.put("/j/startton?name=zwei.wav", content=ton + b"2").json()
ok([x["name"] for x in c.put("/j/startton?name=zwei.wav", content=ton + b"2").json()["liste"]] == ["riff", "zwei"], "mehrere Melodien, dieselbe nicht doppelt")
r = c.get("/j/startton/datei?v=" + j["v"])
ok(r.content == ton and r.headers["content-type"] == "audio/wav" and "immutable" in r.headers["cache-control"], "Melodie kommt unverändert zurück")
ok(c.get("/j/startton/datei?v=../hud_server.py").status_code == 404 and c.get("/j/startton/datei?v=liste.json").status_code == 404, "andere Dateien nicht abrufbar")
ok([c.put("/j/startton", content=ton + bytes([65 + i])).status_code for i in range(11)] == [200] * 10 + [409], "höchstens 12")
ok("riff" not in [x["name"] for x in c.delete("/j/startton?v=" + j["v"]).json()["liste"]] and c.get("/j/startton/datei?v=" + j["v"]).status_code == 404
   and c.get("/j/startton/datei?v=" + j2["v"]).status_code == 200, "nur die gewählte entfernt")
ton_dir = ROOT / "server" / "hud" / "assets" / "startton"
ok(all((ton_dir / f"{i}{z}.m4a").read_bytes()[4:8] == b"ftyp" and f'<option value="m{i}">' in s for i in range(1, 11) for z in ("", "-handy")), "10 Startmelodien wählbar, je PC- und Handy-Fassung")
ok(all((ton_dir / f"{i}-handy.m4a").stat().st_size < 40_000 for i in range(1, 11)), "Handy-Fassungen klein und kurz")
ok('bootTon: "m5"' in s and 'STD = "m5"' in s, "Melodie 5 ist Standard")
ok(h.ASSET_TYPES[".m4a"] == "audio/mp4", "Server liefert die Melodien aus")
ok('"Eigene: " + x.name' in s and 'window.EIGENTON?.still(' in s, "eigene Melodie wählbar, macht Platz für die Stimme")

if fehler:
    print("\nFEHLER:\n" + "\n".join(fehler))
    os._exit(1)
print("\nSTART FLOTT OK")
os._exit(0)
