"""Fenster „Updates“ (Bausteine): prüfen, einzeln oder zusammen aktualisieren, Neustart überstehen, Sprache, HTTP, Menü.
Dazu (nur Linux) install.sh und start.sh mit einzelnen Bausteinen: nur das Gewählte wird angefasst, bei Fehlern bleibt die alte Version.

Ohne Internet, mit nachgebauten Quellen. Aufruf: python tests/bausteine_test.py
"""
import asyncio
import importlib.util as _iu
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

ROOT = Path(__file__).resolve().parent.parent
tmp = Path(tempfile.mkdtemp(prefix="hud-bst-"))
shutil.copy2(ROOT / "server" / "hud" / "hud_server.py", tmp / "hud_server.py")
(tmp / "assets").mkdir()
for f in ("jarvis_bausteine.py", "jarvis_clianything.py", "jarvis_cluster.py"):
    shutil.copy2(ROOT / "server" / "hud" / "assets" / f, tmp / "assets")
(tmp / "autoupdate.flag").write_text("0", encoding="ascii")
for k in [k for k in os.environ if k.startswith(("JARVIS_", "OPENJARVIS_"))]:
    os.environ.pop(k)
R = tmp / "jarvis"
(R / "data").mkdir(parents=True)
os.environ.update(HF_HUB_OFFLINE="1", JARVIS_DATA_DIR=str(R / "data"), JARVIS_SELFUPDATE="1", JARVIS_VERSION_FILE=str(R / "app" / "VERSION"))
os.chdir(tmp)
sys.path.insert(0, str(tmp))
import hud_server as h  # noqa: E402
import httpx  # noqa: E402

fehler = []


def check(ok, was):
    print(("OK   " if ok else "FEHL ") + was)
    if not ok:
        fehler.append(was)


m = h._bst()
ALT, NEU = "a" * 40, "b" * 40


def leg(p, text=""):
    f = R / p
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(text, encoding="utf-8")


def paket(venv, name, version):
    for d in (R / venv / "lib/python3.12/site-packages").glob(f"{name}-*.dist-info"):
        shutil.rmtree(d)
    leg(f"{venv}/lib/python3.12/site-packages/{name}-{version}.dist-info/METADATA")


# ---------------- 1. Versionen und Quellen ----------------
N = m.neuer
check(N("1.10.0", "1.9.3") and not N("1.9.3", "1.10.0") and not N("v2.0", "2.0.0"), "Versionen zählen als Zahlen, nicht als Text")
check(N("2.0.0", "2.0.0rc1") and not N("2.0.0rc1", "2.0.0") and N("b13800", "b13699"), "Vorabversionen und llama.cpp-Nummern")
check(N(NEU, ALT, "commit") and not N(ALT[:7], ALT, "commit") and not N("", "1") and not N("1", ""), "Stände (Commits) und fehlende Angaben")
WEB = {"https://github.com/ollama/ollama/releases/latest": ("https://github.com/ollama/ollama/releases/tag/v0.30.0", b""),
       "https://github.com/NationalSecurityAgency/ghidra/releases/latest": ("https://github.com/x/releases/tag/Ghidra_12.3_build", b""),
       "https://github.com/ggml-org/llama.cpp/releases/latest": ("https://github.com/x/releases/tag/b13800", b""),
       "https://nodejs.org/dist/index.json": ("", json.dumps([{"version": "v26.1.0"}, {"version": "v24.30.0"}, {"version": "v24.24.0"}]).encode()),
       "https://dl.google.com/android/repository/repository2-3.xml": ("", b"""<r xmlns:x="u"><channel id="channel-0">stable</channel>
         <remotePackage path="platform-tools"><revision><major>40</major><minor>0</minor><micro>0</micro><preview>1</preview></revision><channelRef ref="channel-2"/></remotePackage>
         <remotePackage path="platform-tools"><revision><major>37</major><minor>0</minor><micro>1</micro></revision><channelRef ref="channel-0"/></remotePackage></r>""")}
GEHOLT = []


def hole(url, method="GET", accept="", grenze=0):
    GEHOLT.append(url)
    if url in WEB:
        return WEB[url]
    if "pypi.org" in url:
        return url, json.dumps({"info": {"version": "9.9.9"}}).encode()
    if "registry.npmjs.org" in url:
        return url, b'{"version": "9.9.9"}'
    if "api.github.com" in url:
        return url, NEU.encode()
    raise OSError("nicht erreichbar")


m.hole = hole
q = {e["id"]: e["quelle"] for e in m.LISTE}
check(m.neueste(q["ollama"]) == "0.30.0" and m.neueste(q["ghidra"]) == "12.3" and m.neueste(q["llamacpp"]) == "b13800", "GitHub-Releases über die Weiterleitung")
check(m.neueste(q["node"]) == "24.30.0" and m.neueste(q["adb"]) == "37.0.1", "Node bleibt in der Reihe 24, ADB nur stabile Versionen")
WEB["https://api.anaconda.org/package/conda-forge/colmap"] = ("", json.dumps({"latest_version": "5.0.1", "versions": ["3.8", "4.10.0", "4.2.1", "5.0.1", "4.11.0rc1"]}).encode())
check(m.neueste(q["colmap"]) == "4.10.0", "COLMAP bleibt in der Reihe, die mit dem 3D-Scan geprüft ist")
del WEB["https://api.anaconda.org/package/conda-forge/colmap"]
aus = "Resolved 3 packages\n - numpy==2.0.0\n + numpy==2.1.0\n - pypdf==5.0\n + pypdf==6.0\n + segno==1.6\n - pillow-heif==1.0\n + pillow_heif==1.1\n"
check([(p["name"], p["neu"]) for p in m.uv_lesen(aus, ["pypdf", "pillow-heif", "segno"])] == [("pypdf", "6.0"), ("pillow_heif", "1.1")], "uv-Vorschau: nur genannte Pakete, nur wirklich neuere")

inst = (ROOT / "server/install.sh").read_text(encoding="utf-8")
check(f'"colmap>=4.2,<{q["colmap"]["unter"]}"' in inst, "install.sh verlangt dieselbe COLMAP-Reihe (sonst kommt neben OpenMVS wieder 3.8)")
# COLMAP 4 schreibt die Hilfe nach stderr: ohne sie fehlt der CPU-Schalter und der 3D-Scan stürzt ohne Bildschirm ab
sp = _iu.spec_from_file_location("run_photo", ROOT / "server/scan3d/run_photo.py")
rp = _iu.module_from_spec(sp)
sp.loader.exec_module(rp)
rp.subprocess = type("S", (), {"run": staticmethod(lambda *a, **k: subprocess.CompletedProcess(a, 0, "", "  --FeatureExtraction.use_gpu arg (=1)"))})
check(rp.gpu_off(rp.colmap_opts("colmap", "feature_extractor", {}), "FeatureExtraction", "SiftExtraction") == ["--FeatureExtraction.use_gpu", "0"], "3D-Scan: COLMAP 4 rechnet auf der CPU")
for p in [*m.ZUSATZ, *m.SCAN3D, "capstone>=6.0.0a5", "pocket-tts", "tokenizers<1", "piper-tts"]:
    if p not in inst:
        check(False, f"Paket {p} steht nicht (mehr) in install.sh")
for e in m.LISTE:
    if e["weg"] in ("live", "start") and f"will {e['id']}" not in inst:
        check(False, f"install.sh kennt den Baustein {e['id']} nicht")
    if e["weg"] == "fest" and not e.get("fest"):
        check(False, f"{e['id']}: Grund fehlt, warum die Version fest ist")
check("rea_status" in dir(h) and all(callable(e["installiert"]) for e in h._bst_eintraege()), "Registry und install.sh passen zusammen")

# ---------------- 2. Prüfen ----------------
leg("app/VERSION", ALT)
leg("tools/ollama/.jarvis-version", "v0.29.0\n")
leg("tools/node/version", "v24.24.0")
leg("tools/lego/version", "v4.35.2")
leg("tools/platform-tools/source.properties", "Pkg.UserSrc=false\nPkg.Revision=36.0.0\n")
leg("openjarvis/.jarvis-ref", NEU)
leg("scan3d/pgm/ready")
leg("scan3d/pgm/conda-meta/colmap-3.11.1-cpu_h1.json")
leg("slicer/ready")
paket("tts/.venv", "piper_tts", "1.9.0")
paket("openjarvis/.venv", "pypdf", "5.0")
h.VOICE_DIR = R / "tts" / "voices"
h._rea_obj[1] = type("R", (), {"status": lambda s: {"bereit": True, "version": "7.2.0", "ghidra": "12.2", "jadx": "1.5.6"}})()


async def latest(force=False):
    return ALT


async def keine_cli():
    return [], 0
h._latest_version = latest
h._bst_cli_alt = keine_cli
m.uv_neu = lambda uv, r, q: [{"name": "piper_tts", "alt": "1.9.0", "neu": "1.9.2"}] if q["py"] == m.TTS_PY and "piper-tts" in str(q) else []
ANSAGEN, PUSH, REQ = [], [], []
h.announce = lambda t, *a, **k: ANSAGEN.append(t)


async def push(t, *a, **k):
    PUSH.append(t)
h.push = push
zeilen = lambda s: {z["id"]: z for z in s["zeilen"]}  # noqa: E731


async def fertig(sek=20):
    t = time.time()
    while not h._bst_job.get("fertig") and time.time() - t < sek:
        await asyncio.sleep(0.05)
    return {p["id"]: p for p in h._bst_job["punkte"]}


async def lauf():
    for f in ("_db_init", "_p3_init", "_notes_init", "_listen_init", "_as_init", "_thoughts_init", "_agk_init"):
        if hasattr(h, f):
            getattr(h, f)()
    z = zeilen(h.bausteine_stand())
    check(z["ollama"]["status"] == "unbekannt" and z["strix"]["status"] == "fehlt", "Vor der ersten Prüfung behauptet Jarvis nicht „aktuell“")
    s = await h.bausteine_pruefen()
    z = zeilen(s)
    check((z["ollama"]["status"], z["ollama"]["installiert"], z["ollama"]["neu"]) == ("update", "0.29.0", "0.30.0") and z["ollama"]["neustart"], "Ollama: Update da, mit Neustart")
    check(z["openjarvis"]["status"] == "aktuell" and z["openjarvis"]["installiert"] == NEU[:7], "OpenJarvis ist aktuell")
    check(z["piper"]["status"] == "update" and z["piper"]["neu"] == "1.9.2", "Piper über die uv-Vorschau")
    check(z["lego"]["status"] == "fest" and not z["lego"]["knopf"] and "andere Befehle" in z["lego"]["fest"], "lego bleibt fest, mit Grund und ohne Knopf")
    check(z["mediapipe"]["installiert"] == h.MP_VER and z["mediapipe"]["neuer"] and z["mediapipe"]["status"] == "fest", "Fest, aber die neuere Version wird gezeigt")
    check(z["colmap"]["status"] == "fehler" and z["colmap"]["installiert"] == "3.11.1", "Quelle nicht erreichbar: ehrlich gesagt statt „aktuell“")
    check(z["jarvis"]["status"] == "aktuell" and z["omnivoice"]["status"] == "fehlt", "Jarvis selbst und nicht Installiertes")
    satz = h._bst_satz(s)
    check("Ollama" in satz and "MediaPipe" in satz and "COLMAP" in satz, "Ergebnis in Worten")

    # ---------------- 3. Läuft weiter: install.sh nur für einen Baustein ----------------
    gerufen = []

    async def inst_ok(ids):
        gerufen.append(ids)
        leg("tools/platform-tools/source.properties", "Pkg.Revision=37.0.1\n")
        return {}
    echt = h._bst_install
    h._bst_install = inst_ok
    r = await h.bausteine_aktualisieren(["adb"])
    check(r.get("laeuft") and not r["neustart"] and "läuft dabei weiter" in r["meldung"], "ADB einzeln, ohne Neustart")
    check("läuft schon" in (await h.bausteine_aktualisieren(["adb"])).get("fehler", ""), "Kein zweiter Lauf gleichzeitig")
    p = await fertig()
    check(gerufen == [["adb"]] and p["adb"]["status"] == "fertig" and p["adb"]["text"] == "36.0.0 → 37.0.1", "Fertig mit alter und neuer Version")
    check(PUSH and "ADB" in PUSH[-1] and "ADB" in ANSAGEN[-1], "Ansage und Push am Ende")
    leg("tools/platform-tools/source.properties", "Pkg.Revision=36.0.0\n")

    async def inst_nichts(ids):
        return {}
    h._bst_install = inst_nichts
    await h.bausteine_aktualisieren(["adb"])
    check((await fertig())["adb"]["status"] == "fehler", "Meldet install.sh Erfolg, die Version ist aber alt: „nicht geklappt“")

    # install.sh wird wirklich so aufgerufen, Fehler kommen aus data/bausteine.fehler
    if os.name != "nt":
        leg("app/server/install.sh", 'echo "[5/12] $JARVIS_NUR"; printf "adb\\tKein Netz\\n" > data/bausteine.fehler')
        check(await echt(["adb"]) == {"adb": "Kein Netz"}, "Aufruf von install.sh mit JARVIS_NUR, Fehlertext kommt an")
        leg("app/server/install.sh", "echo kaputt; exit 3")
        (R / "data/bausteine.fehler").unlink()
        check("kaputt" in (await echt(["adb"]))["adb"], "Abbruch von install.sh wird gemeldet")

    # ---------------- 4. Mit Neustart ----------------
    h._srv_upd["state"] = ""
    r = await h.bausteine_aktualisieren(["ollama", "piper", "node"])
    check(r["neustart"] and "startet dafür neu" in r["meldung"], "Hinweis auf den Neustart")
    for _ in range(100):
        if h.SELFUPDATE_REQ.exists():
            break
        await asyncio.sleep(0.05)
    zl = h.SELFUPDATE_REQ.read_text().splitlines()
    check(zl[0] == ALT and zl[2].split() == ["ollama", "piper", "node"], "Anfrage an start.sh: gleicher Stand + Bausteine")
    merk = h._kv_get("bausteine_lauf")
    check(all(x["status"] == "neustart" for x in merk["punkte"]), "Stand überlebt den Neustart")
    # „Neustart“: Speicher leer, Ollama ist neu, Piper nicht
    h._bst_job.clear()
    leg("tools/ollama/.jarvis-version", "v0.30.0")
    leg("tools/node/version", "v24.30.0")
    leg("data/bausteine.fehler", "piper\tKein Netz\n")
    check(await h._bst_nach_neustart(True) is True, "Nur Bausteine: keine zusätzliche Jarvis-Update-Meldung")
    p = {x["id"]: x for x in h._bst_job["punkte"]}
    check(p["ollama"]["status"] == "fertig" and p["piper"] ["status"] == "fehler" and "Kein Netz" in p["piper"]["text"], "Ergebnis je Baustein nach dem Neustart")
    check(await h._bst_nach_neustart(True) is False, "Wird nur einmal ausgewertet")
    (R / "data/bausteine.fehler").unlink()

    # Jarvis selbst mit dabei: normales Update auf den neuen Stand, Bausteine laufen mit
    h.SELFUPDATE_REQ.unlink()

    async def latest2(force=False):
        return NEU
    h._latest_version = latest2
    s = await h.bausteine_pruefen(["jarvis"])
    check(zeilen(s)["jarvis"]["status"] == "update", "Neuer Jarvis-Stand wird erkannt")
    await h.bausteine_aktualisieren(["jarvis", "piper"])
    for _ in range(100):
        if h.SELFUPDATE_REQ.exists():
            break
        await asyncio.sleep(0.05)
    zl = h.SELFUPDATE_REQ.read_text().splitlines()
    check(zl[0] == NEU and zl[2] == "piper", "Mit Jarvis zusammen: neuer Stand + Bausteine")
    h._bst_job.clear()
    check(await h._bst_nach_neustart(False) is False and h._bst_punkt("jarvis")["status"] == "fehler", "Rückfall auf den alten Stand wird gemeldet")

    # Sven 27.12.: „2.0.222 → 2.0.216, Update da“. Geprüft bei 2.0.215, danach hat sich der Server selbst aktualisiert
    h.SELFUPDATE_REQ.unlink()
    NEU3, vname = "c" * 40, h._vname
    NR = {ALT: "2.0.215", NEU: "2.0.216", NEU3: "2.0.222"}
    h._vname = lambda x: NR.get(x, x[:7])
    jarvis = lambda: zeilen(h.bausteine_stand())["jarvis"]  # noqa: E731
    await h.bausteine_pruefen(["jarvis"])
    check(jarvis()["status"] == "update" and jarvis()["neu"] == "2.0.216", "2.0.215 → 2.0.216 ist ein Update")
    leg("app/VERSION", NEU3)
    check(jarvis()["status"] == "aktuell" and not jarvis()["neu"] and not jarvis()["knopf"], "2.0.222 → 2.0.216 ist keins")
    h._vname = lambda x: x[:7]
    check(jarvis()["status"] == "aktuell", "Ohne Nummern zählt eine Prüfung von einem früheren Stand nicht")
    h._vname = lambda x: NR.get(x, x[:7])
    # Server-Schritt wartet noch, während er schon aktuell ist: kein Neustart, nichts Älteres
    for dazu in ([], ["piper"]):
        h._bst_job.clear()
        h._bst_job.update(t=int(time.time()), fertig=False, dev="", punkte=[{"id": i, "name": i, "status": "wartet", "text": "", "alt": "1", "neu": "2"} for i in ["jarvis", *dazu]])
        check("Bausteine" in h._srv_busy() and "Bausteine" in (await h._srv_update_now()).get("fehler", ""), "Kein Neustart durch das Selbst-Update, solange Bausteine laufen")
        await h._bst_lauf()
        check(h._bst_punkt("jarvis")["status"] == "fertig" and "2.0.222" in h._bst_punkt("jarvis")["text"], "Jarvis-Server: schon aktuell")
        check(h.SELFUPDATE_REQ.exists() == bool(dazu) and (not dazu or h.SELFUPDATE_REQ.read_text().splitlines()[0] == NEU3), "Neustart nur für Bausteine, nie zurück auf einen alten Stand")
    h.SELFUPDATE_REQ.unlink()
    h._bst_job.clear()
    check(not h._srv_baustein_laeuft(), "Danach darf sich der Server wieder selbst aktualisieren")
    h._vname = vname
    leg("app/VERSION", ALT)

    # Während ein Gerät geflasht wird, startet nichts neu
    h._r1_srv["job"] = {"titel": "R1 umflashen", "t": time.time()}
    check("R1 umflashen" in (await h.bausteine_aktualisieren(["piper"])).get("fehler", ""), "Kein Neustart, während ein Gerät beschrieben wird")
    h._r1_srv["job"] = None

    # ---------------- 5. Eigene Einrichtung und angemeldete Bausteine ----------------
    v = {"v": "1.0"}

    async def up():
        v["v"] = "9.9.9"
    h.BAUSTEINE_EXTRA.append({"id": "probeteil", "name": "Probeteil", "gruppe": "KI", "installiert": lambda: v["v"], "quelle": {"art": "npm", "paket": "x"}, "update": up, "fest": ""})
    h.BAUSTEINE_EXTRA.append({"id": "../böse", "name": "x", "installiert": lambda: "1"})
    h.BAUSTEINE_EXTRA.append({"id": "kaputt", "name": "Kaputt", "installiert": lambda: 1 / 0})
    z = zeilen(await h.bausteine_pruefen(["probeteil"]))
    check(z["probeteil"]["status"] == "update" and "../böse" not in z and z["kaputt"]["status"] == "fehlt", "Andere Module melden sich an, kaputte Einträge stören nicht")
    await h.bausteine_aktualisieren(["probeteil"])
    check((await fertig())["probeteil"]["text"] == "1.0 → 9.9.9", "Update über die eigene Funktion")

    # ---------------- 6. Sprache ----------------
    rufe = []

    async def merke(ids=None, dev=""):
        rufe.append(ids)
        return {"ok": True, "meldung": "ok"}
    akt, h.bausteine_aktualisieren = h.bausteine_aktualisieren, merke
    for satz, soll in (("Aktualisiere Ollama", ["ollama"]), ("Jarvis, aktualisiere bitte den PrusaSlicer.", ["slicer"]), ("Update COLMAP", ["colmap"]), ("Aktualisiere alle Bausteine", None),
                       ("Aktualisiere yt-dlp!", ["ytdlp"]), ("Aktualisiere Crucible", ["crucible"])):
        rufe.clear()
        await h.phase2_intent(satz, "handy")
        check(rufe == [soll], f"„{satz}“")
    vorher = []

    async def davor(t, d):
        vorher.append(t)
        return None
    alt_davor, h._bst_prev_phase2 = h._bst_prev_phase2, davor
    rufe.clear()
    for satz in ("Aktualisiere alles", "Aktualisiere dich", "Aktualisiere alle Modelle", "Aktualisiere die Einkaufsliste", "Gibt es Updates zum Spiel gestern?"):
        await h.phase2_intent(satz, "handy")
    check(not rufe and len(vorher) == 5, "Andere Sätze bleiben, wie sie waren")
    h._bst_prev_phase2 = alt_davor
    for satz in ("Prüf alles auf Updates", "Prüfe alle Bausteine auf Updates", "Gibt es Updates?", "Such nach Updates", "Welche Bausteine sind veraltet?"):
        r = await h.phase2_intent(satz, "handy")
        check(bool(r) and "Piper" in r["say"], f"„{satz}“")
    r = await h.phase2_intent("Öffne die Updates", "handy")
    check((r or {}).get("show", {}).get("url") == "/j/bausteine/fenster", "„Öffne die Updates“")
    t = h.TOOLS["bausteine"]["fn"] if "fn" in h.TOOLS["bausteine"] else h._t_bausteine
    check("kenne ich nicht" in (await t({"aktion": "aktualisieren", "name": "Quatsch"}, {}))["fehler"], "Werkzeug: unbekannter Name")
    check("Piper" in str((await t({"aktion": "stand"}, {}))["bausteine"]), "Werkzeug: Stand")
    h.bausteine_aktualisieren = akt
    check("absichtlich" in (await akt(["lego"]))["fehler"] and (await akt(["openjarvis"])).get("aktuell"), "Fest und schon aktuell: klare Antwort")

    # ---------------- 7. HTTP ----------------
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=h.app), base_url="http://127.0.0.1") as c:
        j = (await c.get("/j/bausteine")).json()
        check(len(j["zeilen"]) > 20 and "lauf" in j, "Endpunkt Stand")
        check((await c.post("/j/bausteine", json={"aktion": "aktualisieren", "ids": ["; rm -rf /"]})).status_code == 409, "Unbekannte Kennung wird abgelehnt")
        check((await c.post("/j/bausteine", json={"aktion": "aktualisieren", "ids": "adb"})).status_code == 400, "Falsche Eingabe wird abgelehnt")
        r = await c.get("/j/bausteine/fenster")
        check(r.status_code == 200 and "<title>Updates" in r.text, "Fenster")
    html = (ROOT / "server/hud/index.html").read_text(encoding="utf-8")
    check(bool(re.search(r'hub: \[[^\]]*"updates"', html)) and "/j/bausteine/fenster" in html and 'id="btn-bausteine"' in html, "Menü und Einstellungen")

asyncio.run(lauf())

# ---------------- 8. install.sh und start.sh (nur Linux) ----------------
if sys.platform == "linux":
    J = tmp / "inst"
    shutil.copytree(ROOT / "server", J / "app/server", ignore=shutil.ignore_patterns("hud"))

    def datei(p, text="", x=False):
        f = J / p
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(text, encoding="utf-8")
        if x:
            f.chmod(0o755)
    datei("tools/bin/uv", f'#!/bin/bash\necho "$*" >> "{J}/uv.log"\ncase "$1" in --version) echo "uv 1.0";; run) while [[ $1 != python ]]; do shift; done; shift; exec python3 "$@";; esac\n', True)
    # Jeder Download schlägt fehl und wird aufgeschrieben
    with open(J / "app/server/progress.sh", "a", encoding="utf-8") as f:
        f.write(f'\ndl() {{ echo "$1" >> "{J}/dl.log"; return 1; }}\n')
    datei("app/server/slicer_install.sh", 'rm -f "$1/slicer/ready"; exit 1\n')
    datei("app/VERSION", ALT)
    datei("scan3d/pgm/ready")
    datei("scan3d/pgm/bin/colmap", "alt", True)
    datei("scan3d/pgm/conda-meta/colmap-3.11.1-x.json")
    datei("slicer/ready")
    datei("slicer/root/usr/bin/prusa-slicer", "alt", True)
    datei("slicer/prusa-slicer", "#!/bin/sh\necho PrusaSlicer-2.8.0\n", True)
    datei("tools/platform-tools/adb", "#!/bin/sh\necho adb alt\n", True)
    datei("tools/ollama/bin/ollama", "#!/bin/sh\necho version is 0.29.0\n", True)
    r = subprocess.run(["bash", str(J / "app/server/install.sh")], env={**os.environ, "JARVIS_NUR": "colmap slicer adb"}, capture_output=True, text=True, timeout=120)
    f = (J / "data/bausteine.fehler").read_text() if (J / "data/bausteine.fehler").exists() else ""
    check(r.returncode == 0 and (J / "scan3d/pgm/ready").exists() and (J / "scan3d/pgm/bin/colmap").read_text() == "alt" and not (J / "scan3d/pgm.alt").exists(), "COLMAP: Download geht nicht, die alte Version bleibt")
    check((J / "slicer/ready").exists() and (J / "slicer/root/usr/bin/prusa-slicer").exists() and not (J / "slicer/root.alt").exists(), "PrusaSlicer: alte Version kommt zurück")
    check("adb alt" in subprocess.run([str(J / "tools/platform-tools/adb")], capture_output=True, text=True).stdout, "ADB: alte Version bleibt")
    adb = "adb\t" in f or os.uname().machine != "x86_64"
    check("colmap\t" in f and "slicer\t" in f and adb, "Fehler stehen je Baustein in data/bausteine.fehler")
    uv = (J / "uv.log").read_text()
    check("sync" not in uv and "pip install" not in uv and "[2/12]" not in r.stdout and "[4/12]" not in r.stdout and "[9/12]" in r.stdout, "Alles andere bleibt unberührt")
    check((J / "app/VERSION").read_text() == ALT, "Der Jarvis-Stand ändert sich nicht")
    if r.returncode or fehler:
        print(r.stdout[-3000:], r.stderr[-1500:])

    # self_update aus start.sh, mit Attrappen drumherum
    start = (ROOT / "server/start.sh").read_text(encoding="utf-8")
    fn = re.search(r"^self_update\(\) \{.*?^\}", start, re.S | re.M).group(0).replace("exec bash", "echo NEUSTART")
    kopf = f'R={J}; cd $R; HUD_PORT=1; mkdir -p data/logs; stop_services() {{ :; }}; _dur() {{ echo 1 s; }}\n' \
           'install_mit_schritten() { echo "INSTALL nur=[${JARVIS_NUR:-}] ern=[${JARVIS_ERNEUERN:-}]"; }\n' \
           'dl() { echo "DL $1"; mkdir -p p/x/server; echo > p/x/server/start.sh; tar -czf "$2" -C p x; }\n' + fn + "\nself_update\n"
    for sha, teile, soll, nicht in ((ALT, "ollama node", "nur=[ollama node] ern=[]", "DL "), (NEU, "adb", "nur=[] ern=[adb]", "nur=[adb]"), (NEU, "", "nur=[] ern=[]", "nur=[a"),
                                    (ALT, "x; touch boese", "nur=[] ern=[]", "touch")):
        datei("app/VERSION", ALT)
        datei("data/selfupdate.req", f"{sha}\nBausteine\n{teile}\n")
        r = subprocess.run(["bash", "-uc", kopf], capture_output=True, text=True, timeout=60)
        check(soll in r.stdout and nicht not in r.stdout and "NEUSTART" in r.stdout and (J / "data/selfupdate.done").read_text().startswith(f"ok {sha}"),
              f"start.sh: {'nur Bausteine' if sha == ALT and ';' not in teile else 'Jarvis'} ({teile or 'ohne'})" + ("" if soll in r.stdout else r.stdout[-600:] + r.stderr[-600:]))
    check(not (J / "boese").exists(), "start.sh nimmt nur einfache Kennungen an")

print(f"\n{'ALLES OK' if not fehler else str(len(fehler)) + ' FEHLER: ' + '; '.join(fehler)}")
os._exit(1 if fehler else 0)
