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
# PrusaSlicer: Docker-Abbilder ohne Paketlisten (stand bei Sven auf „unbekannt“): eigene Listen laden, danach ist alles wieder weg
apt, ordner = [], []


def apt_lauf(befehl, **kw):
    apt.append(befehl)
    ordner.extend(x.split("=", 1)[1] for x in befehl if x.startswith("Dir::State=") and Path(x.split("=", 1)[1]).is_dir())
    policy = "prusa-slicer:\n  Installed: (none)\n  Candidate: 2.9.2+dfsg-1\n" if befehl[0] == "apt-cache" and len(befehl) > 3 else ""
    return subprocess.CompletedProcess(befehl, apt_rc[0] if befehl[0] == "apt-get" else 0, policy if not apt_rc[0] else "", "E: kein Netz")
apt_rc, echt_run = [0], m.subprocess.run
m.subprocess.run = apt_lauf
check(m.neueste(q["slicer"]) == "2.9.2" and [b[0] for b in apt] == ["apt-cache", "apt-get", "apt-cache"] and ordner and not Path(ordner[0]).exists(), f"PrusaSlicer ohne Paketlisten: Version trotzdem da ({apt})")
apt_rc[0] = 100
try:
    m.neueste(q["slicer"])
    check(False, "Paketlisten nicht ladbar: Fehler")
except RuntimeError as exc:
    check("Paketlisten" in str(exc), "Paketlisten nicht ladbar: ehrlich gesagt")
m.subprocess.run = echt_run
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
    if e["weg"] in ("live", "start") and e.get("probe") and not e.get("umbau"):
        check(False, f"{e['id']}: Wo wird umgebaut, wenn eine neue Version nicht passt?")
    if e["weg"] == "fest" and not e.get("fest"):
        check(False, f"{e['id']}: Grund fehlt, warum die Version fest ist")
check(re.findall(r'"([\w-]+)"', re.search(r"const WERKZEUGE = \[(.*?)\]", (ROOT / "server/ruflo_probe.mjs").read_text(encoding="utf-8"), re.S)[1]) == list(h._RF_ERLAUBT),
      "Ruflo-Probe prüft genau die Werkzeuge, die Jarvis benutzt")
_hud = (ROOT / "server/hud/hud_server.py").read_text(encoding="utf-8")
_wp = (ROOT / "server/whisper_probe.py").read_text(encoding="utf-8")
check(all(f'"{x}"' in _wp for x in re.findall(r"(\w+)=", re.search(r"_stt_get\(\)\)\.transcribe\((.*?)\n        \)", _hud, re.S)[1].replace("vad_parameters=_stt_vad(sens)", "vad_parameters="))),
      "Whisper-Probe kennt alle Angaben, die Jarvis macht")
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
_sp = _iu.spec_from_file_location("jarvis_rea", ROOT / "server/hud/assets/jarvis_rea.py")
RM = h._rea_obj[0] = _iu.module_from_spec(_sp)
sys.modules["jarvis_rea"] = RM
_sp.loader.exec_module(RM)


class Rea(RM.Rea):
    def status(self):
        return {"bereit": True, "version": self._ver("rea"), "ghidra": self._ver("ghidra"), "jadx": self._ver("jadx")}


h._rea_obj[1] = Rea(R / "tools/rea", ROOT / "server/hud/assets/rea")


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
    check(not [e["id"] for e in h._bst_eintraege() if e["weg"] == "fest" and not e["id"].startswith("freefall")], "Kein mitgelieferter Baustein ist mehr fest")
    check(all(e.get("probe") and e.get("umbau") for e in h._bst_eintraege() if e["id"] in ("firebreak", "llamacpp", "ruflo", "whisper", "rea", "ghidra", "jadx")), "Früher feste Bausteine: Probe steht im Fenster, Umbau ist möglich")
    check(z["firebreak"]["status"] == "update" and z["firebreak"]["knopf"] == "Aktualisieren" and z["llamacpp"]["installiert"] == h._clu_modul().LL_VER, "firebreak und llama.cpp haben jetzt den Knopf")
    check(z["mediapipe"]["installiert"] == h.MP_VER and z["mediapipe"]["status"] == "update" and z["mediapipe"]["knopf"] == "Aktualisieren", "MediaPipe geht jetzt selbst")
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
    h._bst_job.clear()
    r = await h.bausteine_aktualisieren(["piper"])
    check(r.get("spaeter") and "R1 umflashen" in r["meldung"] and not h._bst_job and not h.SELFUPDATE_REQ.exists(), f"Kein Neustart, während ein Gerät beschrieben wird ({r})")
    check(not await h._bst_nachholen() and "piper" in h._kv_get("bausteine_spaeter"), "Solange das Gerät beschrieben wird, bleibt das Update vorgemerkt")
    h._r1_srv["job"] = None
    r = await h._bst_nachholen()
    for _ in range(100):
        if h.SELFUPDATE_REQ.exists():
            break
        await asyncio.sleep(0.05)
    check(r.get("laeuft") and h.SELFUPDATE_REQ.read_text().splitlines()[2] == "piper" and not h._kv_get("bausteine_spaeter"), "Danach holt Jarvis es von selbst nach")
    h.SELFUPDATE_REQ.unlink()
    h._bst_job.clear()
    h._kv_set("bausteine_lauf", None)
    # Mitten in der Arbeit beendet: den Rest nachholen, aber nicht endlos
    for mal in (0, 3):
        h._kv_set("bausteine_spaeter", {})
        h._bst_unterbrochen({"t": time.time(), "punkte": [{"id": "adb", "name": "ADB", "status": "läuft", "mal": mal}, {"id": "node", "name": "Node", "status": "fertig"}]})
        p, d = h._kv_get("bausteine_lauf"), h._kv_get("bausteine_spaeter")
        check(p["fertig"] and p["punkte"][1]["status"] == "fertig" and (p["punkte"][0]["status"], bool(d)) == (("spaeter", True) if not mal else ("fehler", False)),
              "Unterbrochenes wird nachgeholt" if not mal else "Nach drei Unterbrechungen ist Schluss")
    h._kv_set("bausteine_spaeter", {"ollama": {"t": time.time(), "text": "x", "mal": 0}})
    check(not await h._bst_nachholen() and not h._kv_get("bausteine_spaeter"), "Schon aktuell: nichts nachzuholen")
    h._kv_set("bausteine_lauf", None)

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
    komplett = []

    async def ku(von=""):
        komplett.append(von)
        return {"ok": True, "meldung": "Los."}
    alt_ku, h.ku_start = h.ku_start, ku
    for satz in ("Aktualisiere alles", "Aktualisiere dich", "Aktualisiere alle Modelle", "Aktualisiere die Einkaufsliste", "Gibt es Updates zum Spiel gestern?"):
        await h.phase2_intent(satz, "handy")
    h.ku_start = alt_ku
    check(not rufe and len(vorher) == 3 and len(komplett) == 2, "Andere Sätze bleiben, wie sie waren („Aktualisiere alles“ startet das Komplett-Update)")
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
    h.BAUSTEINE_EXTRA.append({"id": "festteil", "name": "Festteil", "gruppe": "KI", "installiert": lambda: "1.0", "quelle": {}, "fest": "Mit Absicht."})
    check("absichtlich" in (await akt(["festteil"]))["fehler"] and (await akt(["openjarvis"])).get("aktuell"), "Fest und schon aktuell: klare Antwort")

    # ---------------- 6b. Neue Version passt nicht: Jarvis baut sich um ----------------
    AUF, PRS = [], []
    h._code_auftraege = lambda: AUF
    kv0 = h._kv_get
    h._kv_get = lambda k, d=None: PRS if k == "code_prs" else kv0(k, d)

    async def selbst(ziel, repo, titel, schluessel="", merge=True):
        AUF.append({"id": f"c{len(AUF)}", "status": "laeuft", "schluessel": schluessel, "ziel": ziel, "merge": merge, "auto": {"merge": merge}, "wunsch": ziel, "projekt": "jarvis", "schritte": [1]})
        return {"id": AUF[-1]["id"], "projekt": "jarvis"}
    los0, h._code_selbst_los = h._code_selbst_los, selbst
    h._code_projekte = lambda: {"jarvis": {"repo": h.REPO, "pfad": str(R / "repo")}}
    (R / "repo/.git").mkdir(parents=True, exist_ok=True)
    geheim = {}
    h._secrets_load = lambda: geheim
    WEB["https://github.com/go-acme/lego/releases/latest"] = ("https://github.com/x/releases/tag/v6.0.0", b"")

    async def inst_neu(ids):
        leg("data/bausteine.fehler", "lego\tlego v6.0.0 hat andere Befehle.\tv6.0.0\n")
        return h._bst_fehler()
    h._bst_install = inst_neu
    await h.bausteine_pruefen(["lego"])
    check((await akt(["lego"])).get("ok") and (await fertig())["lego"]["status"] == "fehler" and not AUF, "Ohne GitHub-Zugang startet kein Umbau von selbst")
    z = zeilen(h.bausteine_stand())["lego"]
    check(z["status"] == "passt" and z["anpassen"] and not z["knopf"] and "andere Befehle" in z["grund"], "„Passt noch nicht“ mit Grund und Knopf zum Anpassen")
    check("andere Befehle" in (await akt(["lego"]))["fehler"], "Dieselbe Version wird nicht nochmal versucht")
    geheim["github_token"] = "x"
    await h._bst_selbst_anpassen(["lego"])
    await h._bst_selbst_anpassen(["lego"])
    check(len(AUF) == 1 and AUF[0]["merge"] is False and "acme.sh" in AUF[0]["ziel"] and "6.0.0" in AUF[0]["ziel"], "Umbau startet von selbst, nur einmal, und wird nie ohne Ja gemergt")
    z = zeilen(h.bausteine_stand())["lego"]
    check(z["umbau"]["stand"] == "laeuft" and not z["anpassen"], "Fenster zeigt den laufenden Umbau")
    AUF[0].update(status="fertig", pr={"nummer": 7, "branch": "jarvis/lego", "url": "https://github.com/x/pull/7"})
    PRS.append({"nummer": 7, "branch": "jarvis/lego", "status": "offen", "repo": h.REPO})
    z = zeilen(h.bausteine_stand())["lego"]
    check(z["umbau"]["stand"] == "wartet" and "#7" in z["umbau"]["text"], "Danach wartet der Pull Request auf ein Ja")
    PRS[0]["status"] = "gemergt"
    leg("app/VERSION", "c" * 40)
    h._ver_cache = {}
    if h._current_version() == "c" * 40:
        check(zeilen(h.bausteine_stand())["lego"]["status"] == "update", "Nach dem Jarvis-Update darf die neue Version es wieder versuchen")
    leg("app/VERSION", ALT)
    h._bst_passt_nicht("firebreak", "9.9.9", "firebreak 9.9.9 ist eine neue Hauptversion.")
    h._bst_passt_nicht("llamacpp", "b13800", "llama.cpp b13800 kennt --kv-unified nicht mehr.")
    r = await h.bausteine_anpassen("firebreak")
    check(r.get("ok") and len(AUF) == 2 and AUF[1]["merge"] is False and "nur das ausgewählte Gerät" in AUF[1]["ziel"], "Neue Hauptversion: Umbau auf Wunsch, eigener Auftrag statt „gibt es schon“")
    check("nichts anzupassen" in (await h.bausteine_anpassen("ollama"))["fehler"], "Ohne neue Version kein Umbau")
    r = await h.phase2_intent("Passe Jarvis an llama.cpp an", "pc")
    check(len(AUF) == 3 and "llama.cpp" in AUF[2]["ziel"] and "arbeitet" in r["say"], f"Sprache: „Passe Jarvis an llama.cpp an“ ({r and r.get('say')})")

    async def inst_gut(ids):
        leg("tools/lego/version", "v6.0.0")
        return {}
    h._bst_install = inst_gut
    h._kv_set("bausteine_passt", {})
    await akt(["lego"])
    await fertig()
    z = zeilen(h.bausteine_stand())["lego"]
    check(z["status"] == "aktuell" and z["neues"]["alt"] == "4.35.2" and z["neues"]["seite"].startswith("https://github.com/go-acme/lego"), "Nach dem Update: „Was ist neu?“ und „Neues einbauen“")
    r = await h.phase2_intent("Bau das Neue aus lego ein", "pc")
    check(len(AUF) == 4 and "höchstens zwei" in AUF[3]["ziel"] and AUF[3]["merge"] is False, "Neues einbauen: eigener Auftrag, wartet auf ein Ja")

    # MediaPipe: Prüfsumme, Aufbau, Weg zurück
    import base64
    import hashlib
    import io
    import tarfile

    def paketdatei(namen, dateien=("vision_bundle.mjs", "wasm/vision_wasm_internal.js", "wasm/vision_wasm_internal.wasm")):
        b = io.BytesIO()
        with tarfile.open(fileobj=b, mode="w:gz") as tf:
            for d in dateien:
                i = tarfile.TarInfo("package/" + d)
                i.size = len(inhalt := " ".join(namen).encode())
                tf.addfile(i, io.BytesIO(inhalt))
        return b.getvalue()
    NETZ = {}

    class Kunde:
        def __init__(self, **k):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        async def get(self, url):
            if url.endswith("/latest"):
                return httpx.Response(200, json={"version": "9.9.9", "dist": {"integrity": NETZ["summe"]}}, request=httpx.Request("GET", url))
            return httpx.Response(200, content=NETZ["tgz"], request=httpx.Request("GET", url))
    echt_c, h.httpx.AsyncClient = httpx.AsyncClient, Kunde
    sha = lambda b: "sha512-" + base64.b64encode(hashlib.sha512(b).digest()).decode()  # noqa: E731

    async def mp(tgz, summe=""):
        NETZ.update(tgz=tgz, summe=summe or sha(tgz))
        try:
            await h.mp_aktualisieren()
            return ""
        except Exception as exc:  # noqa: BLE001
            return f"{type(exc).__name__}: {exc}"
    gut = paketdatei(h.MP_NAMEN)
    check("Prüfsumme" in await mp(gut, sha(b"anders")) and h._mp_ver() == h.MP_VER, "MediaPipe: falsche Prüfsumme wird abgelehnt")
    check("BausteinPasstNicht" in await mp(paketdatei(h.MP_NAMEN[:3])) and "BausteinPasstNicht" in await mp(paketdatei(h.MP_NAMEN, ("vision_bundle.mjs",))) and h._mp_ver() == h.MP_VER,
          "MediaPipe: anders aufgebaut, die alte Version bleibt")
    check(await mp(gut) == "" and h._mp_ver() == "9.9.9" and zeilen(h.bausteine_stand())["mediapipe"]["zurueck"] == h.MP_VER, "MediaPipe: neue Version gilt, Weg zurück ist da")
    h.httpx.AsyncClient = echt_c
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=h.app), base_url="http://127.0.0.1") as c:
        r = await c.get("/vision/mp/vision_bundle.mjs")
        r2 = await c.get("/vision/mp/vision_bundle.mjs", headers={"if-none-match": r.headers["etag"]})
        check(r.status_code == 200 and "9.9.9" in r.headers["etag"] and r2.status_code == 304, "Browser bekommt die neue Version und lädt sie nur einmal")
        check((await c.post("/j/bausteine", json={"aktion": "zurueck", "id": "mediapipe"})).status_code == 200 and h._mp_ver() == h.MP_VER, "Zurück zur mitgelieferten Version")
        check((await c.post("/j/bausteine", json={"aktion": "selbst", "an": False})).status_code == 200 and h.bausteine_stand()["selbst"] is False, "Schalter „von selbst umbauen“")
    WEB["https://hub.docker.com/v2/repositories/ruvnet/wifi-densepose/tags?page_size=100"] = ("", json.dumps({"results": [
        {"name": "latest", "digest": "sha256:1"}, {"name": "sha-aaaa", "digest": "sha256:1"}, {"name": "v0.9.6-beta.2", "digest": "sha256:1"}, {"name": "v2.0.0-pip", "digest": "sha256:2"}]}).encode())
    check(m.neueste({"art": "docker", "repo": "ruvnet/wifi-densepose"}) == "v0.9.6-beta.2" and N("v0.9.6-beta.2", "v0.9.6-beta.1") and not N("v0.9.6-beta.1", "v0.9.6-beta.1"), "RuView: Version hinter „latest“")
    h._kv_get, h._code_selbst_los = kv0, los0

    # ---------------- 6c. Früher feste Bausteine: Knopf, Probe, Weg zurück ----------------
    h._kv_set("bausteine_passt", {})
    zt = lambda i: zeilen(h.bausteine_stand())[i]  # noqa: E731

    async def lade(i):
        h._bst_job.clear()
        await h.bausteine_pruefen([i])
        r = await h.bausteine_aktualisieren([i])
        return (await fertig())[i] if r.get("laeuft") else r
    fb_v = "9.9.9"
    alt_neueste, m.neueste = m.neueste, lambda q: fb_v if q.get("paket") == "firebreak" else alt_neueste(q)
    ein, alt_ein = [], h._spot_fb_einrichten
    h._spot_fb_einrichten = ein.append
    p = await lade("firebreak")
    check(p["status"] == "fehler" and "Hauptversion" in p["text"] and not ein and zt("firebreak")["status"] == "passt", f"firebreak: neue Hauptversion wird nicht einfach genommen ({p['text']})")
    fb_v = "2.7.1"
    p = await lade("firebreak")
    check(p["status"] == "fertig" and ein == ["2.7.1"] and h._spot_fb_soll() == "2.7.1" and zt("firebreak")["zurueck"] == h.SPOT_FB_VER, f"firebreak: neuere Version nach der Probe ({p})")
    r = await h._bst_zurueck("firebreak")
    check(r.get("ok") and h._spot_fb_soll() == h.SPOT_FB_VER and zt("firebreak")["status"] == "passt" and not zt("firebreak")["zurueck"], "firebreak: zurück, dieselbe Version wird nicht nochmal angeboten")
    check("keinen Weg" in (await h._bst_zurueck("firebreak"))["fehler"], "Zweimal zurück geht nicht")
    weg = []

    async def merke_weg(bid, dev=""):
        weg.append(bid)
        return {"ok": True, "meldung": "ok"}
    alt_weg, h._bst_zurueck = h._bst_zurueck, merke_weg
    for satz in ("Nimm wieder die alte Version von Ghidra", "Jarvis, setz Ruflo auf die vorige Version zurück!", "Stell llama.cpp wieder auf die alte Version", "Geh bei jadx auf die letzte Version zurück"):
        await h.phase2_intent(satz, "pc")
    await h._t_bausteine({"aktion": "zurueck", "name": "REA"}, {})
    check(weg == ["ghidra", "ruflo", "llamacpp", "jadx", "rea"], f"Weg zurück per Sprache und als Werkzeug ({weg})")
    h._bst_zurueck = alt_weg
    h._spot_fb_einrichten, m.neueste = alt_ein, alt_neueste

    C, api = h._clu_modul(), "https://api.github.com/repos/ggml-org/llama.cpp/releases/latest"
    namen = [f"llama-b13800-bin-{s}-{w}-x64.{e}" for s, e in (("win", "zip"), ("ubuntu", "tar.gz")) for w in ("cuda-13.5", "cuda-12.4", "vulkan")]
    namen += [f"cudart-llama-bin-win-cuda-{v}-x64.zip" for v in ("13.5", "12.4")] + [f"cudart-llama-b13800-bin-ubuntu-cuda-{v}-x64.tar.gz" for v in ("13.5", "12.4")]
    liste = lambda n: ("", json.dumps({"tag_name": "b13800", "assets": [{"name": x, "digest": "sha256:" + "a" * 64} for x in n]}).encode())  # noqa: E731
    probe, alt_probe = {"g": ""}, h._bst_llama_probe
    h._bst_llama_probe = lambda *a: probe["g"]
    WEB[api] = liste(namen[1:])
    p = await lade("llamacpp")
    check(p["status"] == "fehler" and "win cuda13" in p["text"] and not h._bst_eigen("llamacpp"), f"llama.cpp: fehlt eine Fassung, bleibt alles ({p['text']})")
    h._kv_set("bausteine_passt", {})
    WEB[api], probe["g"] = liste(namen), "llama.cpp b13800 kennt --kv-unified nicht mehr."
    if sys.platform == "linux" and os.uname().machine == "x86_64":
        p = await lade("llamacpp")
        check(p["status"] == "fehler" and zt("llamacpp")["status"] == "passt" and not h._bst_eigen("llamacpp"), "llama.cpp: fällt schon auf dem Server durch")
        h._kv_set("bausteine_passt", {})
    probe["g"] = ""
    p = await lade("llamacpp")
    check(p["status"] == "fertig" and C.llama_gueltig(h._bst_eigen("llamacpp"))["version"] == "b13800" and zt("llamacpp")["zurueck"] == C.LL_VER, f"llama.cpp: gilt für alle Geräte ({p})")
    h._bst_eigen_weg("llamacpp", "PC Werkstatt: startet nicht")
    check(zt("llamacpp")["installiert"] == C.LL_VER and "Werkstatt" in zt("llamacpp")["grund"], "llama.cpp: geht es auf einem PC nicht, gilt überall wieder die alte, mit Grund")
    h._bst_llama_probe = alt_probe

    rea, holen = h._rea_obj[1], {"passt": True}

    def rea_neu(was, fs):
        fs("Probiere aus", 80)
        if not holen["passt"]:
            raise RM.ReaPasstNicht("12.3", "Ghidra 12.3 braucht Java 29.")
        rea.basis.mkdir(parents=True, exist_ok=True)
        rea._merke_wunsch(was, {"version": "12.3"})
        return "12.3"
    rea.aktualisieren = rea_neu
    holen["passt"] = False
    p = await lade("ghidra")
    check(p["status"] == "fehler" and "Java 29" in p["text"] and zt("ghidra")["status"] == "passt" and h._rea_jobs["einrichten"]["status"] == "fertig", "Ghidra: passt nicht, alte bleibt, RE-Labor ist wieder frei")
    h._kv_set("bausteine_passt", {})
    holen["passt"] = True
    p = await lade("ghidra")
    check(p["status"] == "fertig" and zt("ghidra")["installiert"] == "12.3" and zt("ghidra")["zurueck"] == RM.GHIDRA_VERSION, f"Ghidra: neue Version gilt ({p})")
    gerufen = []

    async def einrichten(neu=False):
        gerufen.append(1)
        return {"meldung": "ok"}
    alt_e, h.rea_einrichten = h.rea_einrichten, einrichten
    check((await h._bst_zurueck("ghidra")).get("ok") and gerufen and rea._ver("ghidra") == RM.GHIDRA_VERSION and not zt("ghidra")["zurueck"], "Ghidra: Weg zurück lädt die gelieferte Version")
    h.rea_einrichten = alt_e

    # RE-Labor arbeitet gerade: kein Fehler, kommt danach von selbst
    h._kv_set("bausteine_passt", {})
    h._rea_jobs["x1"] = {"status": "läuft"}
    h._rea_jobs["einrichten"] = {"status": "fertig"}
    ANSAGEN.clear()
    p = await lade("ghidra")
    check(p["status"] == "spaeter" and "RE-Labor" in p["text"] and "von selbst nach" in p["text"] and "Nicht geklappt" not in ANSAGEN[-1] and "Hole ich nach" in ANSAGEN[-1], f"RE-Labor belegt: wird nachgeholt ({p}, {ANSAGEN})")
    check(not await h._bst_nachholen(), "Noch belegt: weiter warten")
    h._rea_jobs["x1"]["status"] = "fertig"
    await h._bst_nachholen()
    p = (await fertig())["ghidra"]
    check(p["status"] == "fertig" and not h._kv_get("bausteine_spaeter"), f"RE-Labor frei: Ghidra kommt von selbst ({p})")
    # Ruflo mitten in einem Programmier-Auftrag (Sven 01.01.: „Gerade läuft ein Programmier-Auftrag, danach geht es.“, kam aber nie)
    leg("ruflo/ready")
    leg("ruflo/version", "3.88.1")
    await h.bausteine_pruefen(["ruflo"])

    async def inst_neu_ruflo(ids):
        leg("ruflo/version", "9.9.9")
        return {}
    halt, alt_inst, folge = h.RUFLO.stop, h._bst_install, []

    async def stopp():
        folge.append(h.RUFLO.busy)
    h._bst_install, h.RUFLO.stop, h.RUFLO.busy = inst_neu_ruflo, stopp, 1
    h._code_runs["cx"] = {"stop": False}
    asyncio.get_running_loop().call_later(0.5, lambda: setattr(h.RUFLO, "busy", 0))
    p = await lade("ruflo")
    check(p["status"] == "fertig" and p["text"] == "3.88.1 → 9.9.9" and folge == [0], f"Ruflo geht auch während eines Programmier-Auftrags, eine laufende Frage wird noch beantwortet ({p}, {folge})")
    h._code_runs.pop("cx")
    h._bst_install, h.RUFLO.stop = alt_inst, halt
    # Stand des Umbaus: ehrlich statt „0 Schritte“, und überflüssig, wenn die Version mit Jarvis kam
    a = {"id": "cu", "schluessel": "baustein:umbau:ruflo:9.9.9", "status": "laeuft", "start": time.time() - 300, "schritte": []}
    AUF.append(a)
    check("liest sich" in h._bst_umbau("ruflo", "9.9.9")["text"] and "5 Min" in h._bst_umbau("ruflo", "9.9.9")["text"], "Umbau ohne Schritte: Jarvis liest sich ein")
    check(h._bst_umbau_erledigt(a["schluessel"]) and not h._bst_umbau_erledigt("baustein:umbau:ruflo:10.0.0") and not h._bst_umbau_erledigt("baustein:neues:ruflo:9.9.9") and not h._bst_umbau_erledigt(""), "Umbau überflüssig, wenn die Version schon da ist")
    AUF.remove(a)
    # Das Komplett-Update meldet am Ende alles zusammen
    ANSAGEN.clear()
    PUSH.clear()
    h._kv_set("komplett_update", {"t": time.time(), "fertig": False, "neustart": 0, "schritte": [{"id": "server", "name": "Server", "status": "läuft", "text": ""}]})
    h._bst_job.clear()
    h._bst_job.update(t=int(time.time()), fertig=False, punkte=[{"id": "adb", "name": "ADB", "status": "fehler", "text": "kaputt", "alt": "1", "neu": "2"}])
    r = await h._bst_ende()
    check(not ANSAGEN and not PUSH and "kaputt" in r["fehler"], "Im Komplett-Update kommt dieselbe Meldung nicht doppelt")
    h._kv_set("komplett_update", None)
    await h._bst_ende()
    check(len(ANSAGEN) == len(PUSH) == 1, "Einzeln gestartet: eine Meldung")

    leg("ruflo/ready")
    leg("ruflo/version", "3.99.0")
    leg("ruflo/eigene", "3.99.0")
    leg("app/server/ruflo/package.json", '{"dependencies": {"@claude-flow/cli": "3.88.1"}}')
    check(zt("ruflo")["zurueck"] == "3.88.1", "Ruflo: Weg zurück zur gelieferten Version")

    async def inst_ruflo(ids):
        check(ids == ["ruflo"] and (R / "data/ruflo.zurueck").exists(), "Ruflo: Zettel für install.sh liegt bereit")
        leg("ruflo/version", "3.88.1")
        (R / "ruflo/eigene").unlink()
        return {}
    h._bst_install = inst_ruflo
    h._bst_job.clear()
    r = await h._bst_zurueck("ruflo")
    p = (await fertig())["ruflo"]
    check(r.get("ok") and p["text"] == "3.99.0 → 3.88.1" and not zt("ruflo")["zurueck"], f"Ruflo: zurück ({r}, {p})")
    leg("tools/whisper.alt", "ctranslate2==4.0\nfaster-whisper==1.1.1\n")
    paket("openjarvis/.venv", "faster_whisper", "1.2.1")
    h._bst_job.clear()
    r = await h._bst_zurueck("whisper")
    check(r.get("ok") and "startet" in r["meldung"], f"faster-whisper: zurück mit Neustart ({r})")
    h._bst_job.update(fertig=True)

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

    # lego und scrcpy: mindestens der getestete Stand, neue erst nach einer Probe, die vorherige bleibt
    p_inst = J / "app/server/install.sh"
    text = p_inst.read_text(encoding="utf-8")
    LEGO4 = '#!/bin/bash\n[[ "$*" == *--version* ]] && echo "lego version 4.35.2" || echo "--accept-tos --path --domains --email --key-type --dns --tls.port --no-random-sleep"\n'
    LEGO5 = '#!/bin/bash\n[[ "$*" == *--version* ]] && echo "lego version 5.10.3" || echo "--accept-tos --path --domains --email --key-type --dns --tls.address --no-random-sleep --renew-force"\n'
    datei("neu/v5.10.3/lego", LEGO5, True)
    datei("neu/v6.0.0/lego", LEGO5.replace("5.10.3", "6.0.0").replace("--accept-tos", "--tos"), True)
    with __import__("zipfile").ZipFile(J / "neu/jar", "w") as zf:
        zf.writestr("classes.dex", "x")
    dl = f"""dl() {{ case "$1" in *lego*) v="${{1%/*}}"; tar -czf "$2" -C "{J}/neu/${{v##*/}}" lego;; *scrcpy*) cp "{J}/neu/jar" "$2";; *) return 1;; esac; }}
summe_ok() {{ [[ "$SUMME" != falsch ]]; }}
gh_latest() {{ [[ "$1" == *lego ]] && echo "$LNEU" || echo "$SNEU"; }}
"""
    p_inst.write_text(text.replace("\nif will lego; then\n", "\n" + dl + "if will lego; then\n", 1), encoding="utf-8")
    datei("tools/lego/lego", LEGO4, True)
    datei("tools/lego/version", "v4.35.2")
    datei("tools/scrcpy-server-v3.3.4", "alt")
    datei("tools/scrcpy-server-v3.3.1", "uralt")

    def baue(nur, **env):
        r = subprocess.run(["bash", str(p_inst)], env={**os.environ, "JARVIS_NUR": nur, "SUMME": "", "LNEU": "", "SNEU": "", **env}, capture_output=True, text=True, timeout=120)
        f = J / "data/bausteine.fehler"
        return r.returncode, f.read_text() if f.exists() else ""
    lv = lambda o="lego": (J / f"tools/{o}/version").read_text().strip() if (J / f"tools/{o}/version").exists() else ""  # noqa: E731
    jars = lambda: sorted(x.name[15:] for x in (J / "tools").glob("scrcpy-server-v*"))  # noqa: E731
    rc, f = baue("lego scrcpy")
    check(rc == 0 and "lego\t" in f and lv() == "v4.35.2" and "3.3.4" in str(jars()), "Neueste Version nicht abrufbar: alles bleibt")
    rc, f = baue("lego scrcpy", LNEU="v5.10.3", SNEU="v5.2", SUMME="falsch")
    check(rc == 0 and "lego\t" in f and "scrcpy\t" in f and lv() == "v4.35.2" and not any("5.2" in x for x in jars()), "Falsche Prüfsumme: alles bleibt")
    rc, f = baue("lego scrcpy", LNEU="v5.10.3", SNEU="v5.2")
    check(rc == 0 and not f and lv() == "v5.10.3" and lv("lego.alt") == "v4.35.2" and [x.strip("v-") for x in jars()] == ["3.3.4", "5.2"], f"lego 5 und scrcpy 5.2 da, je eine Version davor bleibt ({jars()} {f})")
    rc, f = baue("lego", LNEU="v6.0.0")
    check(rc == 0 and f.strip().endswith("\tv6.0.0") and lv() == "v5.10.3", "Unbekannte lego-Befehle: abgelehnt und als „passt nicht“ gemeldet")
    # Ruflo und faster-whisper: eigene Skripte, Rückgabe 3 = passt nicht. Der Zettel data/<id>.zurueck heißt: vorige Version
    p_inst.write_text(text.replace("\nwill ruflo && echo", "\nnode_install() { return 0; }\nwill ruflo && echo", 1), encoding="utf-8")
    datei("tools/uv-cache/x")
    for name, ordner in (("ruflo_install", "ruflo/"), ("whisper_update", "tools/whisper.")):
        datei(f"app/server/{name}.sh", f'echo "{name} $2" >> "{J}/rufe.log"\nmkdir -p "$1/ruflo"; [[ "$2" == neu ]] || exit 0\nprintf "9.9.9\\tpasst hier nicht.\\n" > "$1/{ordner}passt_nicht"\nexit 3\n')
    rc, f = baue("ruflo whisper")
    check(rc == 0 and "ruflo\tpasst hier nicht.\t9.9.9" in f and "whisper\tpasst hier nicht.\t9.9.9" in f, f"Ruflo und faster-whisper: durchgefallene Version wird gemeldet ({rc}, {f!r})")
    datei("data/ruflo.zurueck")
    datei("data/whisper.zurueck")
    rc, f = baue("ruflo whisper")
    rufe = (J / "rufe.log").read_text().split("\n")
    check(rc == 0 and not f and rufe[:4] == ["whisper_update neu", "ruflo_install neu", "whisper_update zurueck", "ruflo_install zurueck"] and not list((J / "data").glob("*.zurueck")), f"Weg zurück über install.sh ({rufe})")
    p_inst.write_text(text, encoding="utf-8")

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
