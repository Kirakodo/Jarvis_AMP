"""RE-Labor mit REA, Ghidra und jadx (nachgebaut, ohne Netz): Baustein (Einrichten mit Prüfsumme, nur erlaubte statische Befehle, leere Umgebung,
sicheres Entpacken, ESP32-Image als ELF, asar, JavaScript umbrechen, .NET-Erkennung), Analyse, Quellcode erzeugen/anhalten/weitermachen, suchen, benennen,
erklären, ZIP, Dateien aus Paketen, Programme vom PC holen, Sprache, Regeln.
Aufruf: python tests/rea_test.py (kein Netz, kein REA nötig).
"""
import asyncio
import base64
import hashlib
import io
import json
import os
import shutil
import struct
import sys
import tempfile
import time
import zipfile
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

ROOT = Path(__file__).resolve().parent.parent
tmp = Path(tempfile.mkdtemp(prefix="hud-rea-"))
shutil.copy2(ROOT / "server" / "hud" / "hud_server.py", tmp / "hud_server.py")
(tmp / "autoupdate.flag").write_text("0", encoding="ascii")
for k in [k for k in os.environ if k.startswith(("JARVIS_", "OPENJARVIS_"))]:
    os.environ.pop(k)
os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["GEHEIM_TOKEN"] = "darf-nicht-raus"
os.chdir(tmp)
sys.path.insert(0, str(tmp))
import hud_server as h  # noqa: E402
import httpx  # noqa: E402

fehler = []


def check(ok, msg):
    print(("OK   " if ok else "FEHL ") + str(msg)[:300])
    if not ok:
        fehler.append(str(msg)[:300])


def wirft(fn, *a, **k):
    try:
        fn(*a, **k)
    except (RuntimeError, ValueError) as exc:
        return str(exc) or "?"
    return ""


# ---------- ohne Baustein: kein Absturz ----------
st = h.rea_status()
check(not st["bereit"] and "fehlt" in st["fehler"], f"Baustein fehlt: Stand statt Absturz ({st.get('fehler')})")
(tmp / "assets").mkdir()
shutil.copy2(ROOT / "server/hud/assets/jarvis_rea.py", tmp / "assets/jarvis_rea.py")
shutil.copytree(ROOT / "server/hud/assets/rea", tmp / "assets/rea")
M = h._rea_mod()

# ---------- Baustein ----------
lock = json.loads((tmp / "assets/rea/package-lock.json").read_text("utf-8"))
fremd = [k for k, p in lock["packages"].items() if k and (not p.get("integrity") or not p.get("resolved", "").startswith("https://registry.npmjs.org/"))]
check(not fremd and lock["packages"]["node_modules/rea-agents"]["version"] == M.REA_VERSION, f"Alle npm-Pakete fest mit Prüfsumme {fremd[:3]}")
check(all(len(s) == 64 and u.startswith("https://") for p in M.PAKETE.values() for u, s in p.values()), "Node, Java, Ghidra und jadx mit fester SHA-256")
check({o for ops in M.OPS.values() for o in ops} <= M.ERLAUBT and not any(w in b for b in M.ERLAUBT for w in ("launch", "capture", "nvs", "attach", "execute")), "Nur statische Befehle erlaubt")
R = M.Rea(tmp / "rea", tmp / "assets/rea")
check("nicht erlaubt" in wirft(R.rufen, "launch-application", "x"), "Anderer REA-Befehl wird abgelehnt")
env = R._umgebung()
check("GEHEIM_TOKEN" not in env and env["HTTPS_PROXY"].endswith(":9") and str(tmp.resolve()) in env["HOME"], "REA bekommt keine Schlüssel, kein Netz, eigenes Zuhause")
boese = io.BytesIO()
with zipfile.ZipFile(boese, "w") as z:
    z.writestr("a/../../raus.txt", "x")
(tmp / "b.zip").write_bytes(boese.getvalue())
(tmp / "z").mkdir()
wirft(M.Rea._zip, tmp / "b.zip", tmp / "z")
check(not (tmp / "raus.txt").exists() and not (tmp.parent / "raus.txt").exists(), "ZIP kann nicht aus dem Ordner ausbrechen")
if R.plattform in M.PAKETE["node"]:
    class Netz:
        def open(self, req, timeout=0):
            r = io.BytesIO(b"falscher Inhalt")
            r.headers = {}
            return r
    alt_op, alt_sl = M.urllib.request.build_opener, M.time.sleep
    M.urllib.request.build_opener, M.time.sleep = (lambda *a: Netz()), (lambda s: None)
    t = wirft(R._laden, "node", tmp / "n.bin", lambda a, b: None, 0, 1)
    M.urllib.request.build_opener, M.time.sleep = alt_op, alt_sl
    check("Prüfsumme" in t and not (tmp / "n.bin").exists(), f"Falsche Prüfsumme wird verworfen: {t}")
check(M.node_passt("v24.24.0") and M.node_passt("v26.12.1") and not M.node_passt("v20.1.0") and not M.node_passt(""), "Node-Version geprüft")
code = "function a(){for(var i=0;i<3;i++){x('a;b{')}}"
u = M.js_umbrechen(code)
check("for(var i=0;i<3;i++)" in u and "'a;b{'" in u and u.count("\n") >= 4, "JavaScript lesbar umgebrochen, Texte unverändert")


def asar(dateien: dict) -> bytes:
    baum, daten = {"files": {}}, b""
    for n, b in dateien.items():
        d = baum
        *o, blatt = n.split("/")
        for x in o:
            d = d["files"].setdefault(x, {"files": {}})
        d["files"][blatt] = {"size": len(b), "offset": str(len(daten))}
        daten += b
    j = json.dumps(baum).encode()
    j4 = j + b"\0" * (-len(j) % 4)
    return struct.pack("<IIII", 4, len(j4) + 8, len(j4) + 4, len(j)) + j4 + daten


(tmp / "app.asar").write_bytes(asar({"node_modules/x/i.js": b"lib()", "main.js": b"fetch('https://api.example.com/v1')", "bild.png": b"\0"}))
js = list(M.js_dateien(tmp / "app.asar", "asar"))
check([n for n, _ in js] == ["main.js", "node_modules/x/i.js"] and b"api.example.com" in js[0][1], f"asar gelesen, eigener Code zuerst {[n for n, _ in js]}")
check("asar" in wirft(M.asar_dateien, tmp / "b.zip"), "Falsches asar wird erkannt")


def pe(net: bool) -> bytes:
    b = bytearray(0x400)
    b[:2] = b"MZ"
    struct.pack_into("<I", b, 0x3C, 0x80)
    b[0x80:0x84] = b"PE\0\0"
    struct.pack_into("<HH", b, 0x84, 0x8664, 0)
    struct.pack_into("<H", b, 0x94, 240)
    struct.pack_into("<H", b, 0x98, 0x20B)
    struct.pack_into("<I", b, 0x98 + 108, 16)
    if net:
        struct.pack_into("<II", b, 0x98 + 112 + 14 * 8, 0x2008, 72)
    return bytes(b)


check(M.ist_net(pe(True)) and not M.ist_net(pe(False)) and not M.ist_net(b"MZ"), ".NET erkannt")
irom = bytearray(0x100)
irom[0x20:0x26] = bytes([0x36, 0x41, 0x00, 0x1D, 0xF0, 0x00])          # entry a1, 32 / retw.n
seg = [{"va": 0x3C000020, "size": 16, "off": 0, "code": False}, {"va": 0x42000020, "size": 0x100, "off": 16, "code": True}]
elf, n = M.esp_elf(b"Hallo, ESP32-S3\0" + bytes(irom), "ESP32-S3", 0x42000040, seg)
check(elf[:4] == b"\x7fELF" and struct.unpack_from("<H", elf, 18)[0] == 94 and struct.unpack_from("<I", elf, 24)[0] == 0x42000040 and n >= 1 and b"Hallo, ESP32-S3" in elf,
      f"ESP32-Image als ELF verpackt, {n} Funktion(en)")
(tmp / "prog").mkdir()
for f, g in (("uninstall.exe", 9), ("Mein Tool.exe", 5), ("hilfe.dll", 50), ("lies.txt", 3)):
    (tmp / "prog" / f).write_bytes(b"MZ" + b"x" * g)
(tmp / "prog/resources").mkdir()
check([d["name"] for d in M.programm_dateien(str(tmp / "prog"), "Mein Tool")][0] == "Mein Tool.exe" and all("txt" not in d["name"] for d in M.programm_dateien(str(tmp / "prog"), "Mein Tool")),
      "Programmordner: Hauptprogramm zuerst, nur Zerlegbares")
shutil.copy2(tmp / "app.asar", tmp / "prog/resources/app.asar")
check(M.programm_dateien(str(tmp / "prog"))[0]["name"].endswith("app.asar"), "Electron-Programm: app.asar zuerst")
(tmp / "geheim.txt").write_text("x")
check(all(wirft(M.stueck, str(p), 0, 9) for p in (tmp / "geheim.txt", "app.asar", tmp / "gibtsnicht.exe")), "PC gibt nur Programmdateien heraus, keine Dokumente")

# ---------- Neuere Versionen: Prüfsumme, Probe, Weg zurück ----------
U = M.Rea(tmp / "reaup", tmp / "assets/rea", ghidra=True)
for n, st in (("pkg", "version"), ("ghidra", "ghidra.stand"), ("jadx", "jadx.stand"), ("java", "java.stand")):
    (U.basis / n).mkdir(parents=True)
    (U.basis / n / "alt").write_text("alt")
    (U.basis / st).write_text({"pkg": M.REA_VERSION, "ghidra": M.GHIDRA_VERSION, "jadx": M.JADX_VERSION, "java": M.JAVA_VERSION}[n])
U.bereit, U.java = lambda: True, lambda: "java"
netz = {}
U._netz = lambda url: netz[url.split("/")[-1 if "npmjs" in url else -3]]
b = io.BytesIO()
with zipfile.ZipFile(b, "w") as z:
    z.writestr("bin/jadx", "neu")
(tmp / "neu.zip").write_bytes(b.getvalue())
summe = "sha256:" + hashlib.sha256(b.getvalue()).hexdigest()
gh = lambda repo, name, digest=summe, basis="https://github.com/": {"assets": [{"name": name, "digest": digest, "browser_download_url": f"{basis}{repo}/releases/download/v/{name}"}]}  # noqa: E731
netz["jadx"] = gh("skylot/jadx", "jadx-99.1.0.zip")
netz["latest"] = {"version": "99.0.0"}
check(U.neueste("jadx")["version"] == "99.1.0" and U.neueste("rea") == {"version": "99.0.0"}, "Neueste Versionen aus der offiziellen Quelle")
for schlecht in (gh("skylot/jadx", "jadx-99.1.0.zip", None), gh("skylot/jadx", "jadx-99.1.0.zip", basis="https://boese.example/")):
    netz["jadx"] = schlecht
    check("Prüfsumme" in wirft(U.neueste, "jadx"), "Ohne Prüfsumme oder von fremder Adresse: nichts geladen")
netz["jadx"] = gh("skylot/jadx", "jadx-99.1.0.zip")
urteil = {"t": "übersetzt nichts."}


def lade(was, ziel, *a, **k):
    w = U._wunsch(was)
    check(w["sha256"] == summe[7:], f"{was}: geladen wird mit der neuen Prüfsumme")
    shutil.copyfile(tmp / "neu.zip", ziel)
    return ziel


U._laden, U._probe = lade, lambda was, vorher: urteil["t"]
try:
    U.aktualisieren("jadx")
    check(False, "Probe schlägt fehl")
except M.ReaPasstNicht as exc:
    check(exc.version == "99.1.0" and (U.basis / "jadx/alt").exists() and not U._wunsch("jadx") and U._ver("jadx") == M.JADX_VERSION and not (U.basis / "jadx.alt").exists(),
          f"Probe schlägt fehl: die alte Version steht wieder da ({exc})")
urteil["t"] = ""
check(U.aktualisieren("jadx") == "99.1.0" and (U.basis / "jadx/bin/jadx").exists() and U._ver("jadx") == "99.1.0" and U._lese("jadx.stand") == "99.1.0", "Probe gut: neue Version gilt")
check(M.Rea(U.basis, tmp / "assets/rea")._ver("jadx") == "99.1.0", "und bleibt es nach einem Neustart")
check(U.zurueck("jadx") == "99.1.0" and U._ver("jadx") == M.JADX_VERSION and U._lese("jadx.stand") != U._ver("jadx"), "Weg zurück: einrichten() holt danach die gelieferte Version")
netz["ghidra"] = gh("NationalSecurityAgency/ghidra", "ghidra_99.0_PUBLIC_20270101.zip")
U._archiv_auspacken = lambda was, a, z: ((z / "Ghidra").mkdir(parents=True), (z / "Ghidra/application.properties").write_text("application.java.min=99\n"))
check("braucht Java 99" in wirft(U.aktualisieren, "ghidra") and (U.basis / "ghidra/alt").exists(), "Ghidra mit zu neuem Java wird nicht benutzt")

# ---------- im HUD, REA nachgebaut ----------
ANALYSE = {"version": "7.2.0", "t": time.time(), "dauer": 1.0, "art": "pe", "name": "x", "fakten": [["Sprache", "C++"]], "befunde": ["Schutz an: ASLR.", "Nicht digital signiert."],
           "tabellen": [{"id": "rea_imp", "titel": "Importe", "spalten": ["Bibliothek", "Funktion"], "zeilen": [["ws2_32.dll", "connect"]], "mehr": 0, "hinweis": ""}],
           "schritte": [{"name": "Schutz", "ok": True, "text": ""}]}
FUNK = {"0x401000": ("FUN_00401000", "void FUN_00401000(void) {\n  FUN_00401100(\"api.example.com\", 443);\n}"), "0x401100": ("FUN_00401100", "int FUN_00401100(char *h, int p) { return connect(h, p); }")}
lauf = {"halt": False, "args": [], "n": 0}


class Attrappe(M.Rea):
    da = {"rea": False}

    def bereit(self): return self.da["rea"]
    def ghidra_bereit(self): return self.da["rea"]
    def aktuell(self): return self.da["rea"]
    def jadx(self): return "jadx" if self.da["rea"] else ""

    def einrichten(self, fs=None, neu=False):
        (fs or (lambda t, p: None))("Lade REA", 50)
        time.sleep(0.1)
        if self.da.get("kaputt"):
            raise M.ReaFehler("Zu wenig Platz: 3.5 GB nötig, 1.0 GB frei.")
        self.da["rea"] = True
        return self.status()

    def analyse(self, datei, art, name="", fortschritt=None):
        return json.loads(json.dumps({**ANALYSE, "name": name, "art": art}))

    def dekompilieren(self, datei, ziel, args=(), fortschritt=None, abbruch=None, timeout=0, speicher_mb=0, limit=0):
        lauf["args"] = [str(datei), *args]
        lauf["n"] += 1
        q = M._Schreiber(ziel)
        fk = list(FUNK.items())
        hin = ""
        if lauf["halt"]:
            t0 = time.time()
            while not abbruch() and time.time() - t0 < 10:
                time.sleep(0.05)
            fk, hin = fk[:1], "Abgebrochen."
        for a, (nm, c) in fk:
            q.dazu(a, nm, c)
        return {"funktionen": q.fertig(), "offen": 0, "fehler": hin, "fehlgeschlagen": 0, "dauer": 1}


h._rea_obj[1] = Attrappe(tmp / "rea2", tmp / "assets/rea")
h._rea_obj[1].mit_ghidra = True
h._rea_speicher_mb = lambda: 1024
KI = {"text": "NAME: verbinde_server\nVerbindet sich mit einem Server (Beleg: connect).", "zuletzt": ""}


async def ki(msgs, **k):
    KI["zuletzt"] = msgs[-1]["content"]
    return {"text": KI["text"]}
h.ai_chat = ki
PC = {"an": True, "datei": pe(False) + b"Hallo PC " * 400000}


async def pc(dev, action, args, timeout, target=""):
    assert action == "rea" and target == "pc1"
    op = args["op"]
    if op == "stueck":
        return {"groesse": len(PC["datei"]), "b64": base64.b64encode(PC["datei"][args["offset"]:args["offset"] + args["n"]]).decode()}
    if op == "programme":
        return {"programme": [{"name": "Mein Tool", "version": "1.2", "hersteller": "Ich", "ordner": r"C:\Tools", "datei": ""}, {"name": "Mein Tool Plus", "version": "", "hersteller": "", "ordner": "x", "datei": ""}]}
    if op == "dateien":
        return {"dateien": [{"pfad": r"C:\Tools\meintool.exe", "name": "meintool.exe", "groesse": 5}]}
    if op == "signatur":
        return {"stand": "gültig", "inhaber": "Ich"}
    if op == "analyse":
        return {"job": "1"}
    if op == "stand":
        return {"status": "fertig", "ergebnis": {**ANALYSE, "pfad": "x"}}
    if op == "status":
        return {"bereit": True, "version": "7.2.0", "job": {}}
    raise ValueError("Unbekannte REA-Aktion")
h._esp_pc_only = pc
h._pc_target_real = lambda dev: "pc1" if PC["an"] else ""


def gehirn(ref: str) -> str:
    with h._db_lock, h._db() as con:
        return " ".join(x[0] for x in con.execute("SELECT text FROM facts WHERE ref=?", (ref,)))


async def main():
    for f in (h._db_init, h._p3_init, h._notes_init, h._listen_init, h._as_init, h._thoughts_init):
        f()
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=h.app), base_url="http://127.0.0.1", timeout=60) as c:
        async def P(**k):
            return (await c.post("/j/re-rea", json=k)).json()

        async def G(i="", **k):
            return (await c.get("/j/re-rea", params={"id": i, **k})).json()

        async def bis(f, s=20):
            t0 = time.time()
            while time.time() - t0 < s:
                x = await f()
                if x:
                    return x
                await asyncio.sleep(0.05)
            return None

        async def lade(name, raw):
            return (await c.post("/j/re/upload", files={"file": (name, raw)})).json()["datei"]["id"]

        # Einrichten
        rid = await lade("tool.exe", pe(False) + b"api.example.com connect failed\0" * 5)
        r = await P(aktion="analyse", id=rid)
        check("Richte REA ein" in r.get("fehler", ""), f"Ohne REA: klarer Hinweis ({r})")
        Attrappe.da["kaputt"] = True
        await P(aktion="einrichten")
        f = await bis(lambda: jo(G, "fehler"))
        check(f and "Zu wenig Platz" in f["text"], f"Fehler beim Einrichten steht im Fenster: {f}")
        Attrappe.da.pop("kaputt")
        r = await P(aktion="einrichten")
        check("Hintergrund" in r.get("meldung", ""), r)
        check(await bis(lambda: jo(G, "fertig")), "Einrichten fertig")
        check("aktuell" in (await P(aktion="einrichten"))["meldung"], "Zweites Mal: nichts zu tun")

        # Analyse
        r = await P(aktion="analyse", id=rid)
        check(r["analyse"]["befunde"][0].startswith("Schutz an"), "Analyse da")
        d = (await G(rid))["datei"]
        check(d["pruefbar"] and d["code_art"] == "c" and d["analyse"]["tabellen"] and d["quellcode"] == 0, "Stand der Datei")
        check("Schutz an" in gehirn(f"re:{rid}:rea"), "Gehirn kennt die Prüfung")

        # Quellcode: anhalten, weitermachen, suchen, benennen, erklären
        check("noch keinen Quellcode" in (await P(aktion="funktion", id=rid, a="0x401000")).get("fehler", ""), "Ohne Quellcode: klarer Hinweis")
        lauf["halt"] = True
        r = await P(aktion="quellcode", id=rid)
        check(r.get("status") == "läuft", r)
        check("läuft schon" in (await P(aktion="quellcode", id=rid)).get("fehler", ""), "Nicht doppelt starten")
        await asyncio.sleep(0.3)
        await P(aktion="stopp", id=rid)
        check(await bis(lambda: fertig(G, rid)), "Angehalten")
        d = (await G(rid))["datei"]
        check(d["quellcode"] == 1 and d["offen"], f"Fertige Funktionen bleiben, Rest offen ({d['quellcode']}, {d['offen']})")
        lauf["halt"] = False
        await P(aktion="quellcode", id=rid)
        await bis(lambda: fertig(G, rid))
        d = (await G(rid))["datei"]
        check(d["quellcode"] == 2 and not d["offen"], "Weitergemacht bis zum Ende")
        n = lauf["n"]
        check("schon da" in (await P(aktion="quellcode", id=rid))["meldung"] and lauf["n"] == n, "Vorhandener Quellcode wird nicht neu gerechnet")
        r = await P(aktion="funktionen", id=rid, suche="api.example")
        check(len(r["funktionen"]) == 1 and "api.example.com" in r["funktionen"][0]["z"], "Suche im Code")
        r = await P(aktion="erklaeren", id=rid, a="0x401100")
        check(r.get("name") == "verbinde_server" and "NAME:" not in r["antwort"], f"Erklärt und benannt: {r}")
        r = await P(aktion="funktion", id=rid, a="0x401000")
        check("verbinde_server(" in r["code"] and "FUN_00401100" not in r["code"], "Neuer Name steht auch in den Aufrufern")
        check((await P(aktion="funktion", id=rid, a="0x401003")).get("a") == "0x401000", "Adresse mitten in der Funktion")
        check("connect" in gehirn(f"re:{rid}:fn:0x401100"), "Gehirn kennt die Erklärung")
        r = await P(aktion="erklaeren", id=rid, a="0x401100", frage="Wie umgehe ich hier die Lizenzprüfung?")
        check(r.get("verweigert"), "Umgehen der Lizenz wird abgelehnt")
        await P(aktion="benennen", id=rid, a="0x401100", name="mein name!")
        check((await P(aktion="funktion", id=rid, a="mein_name_"))["a"] == "0x401100", "Eigener Name, darüber auffindbar")
        z = zipfile.ZipFile(io.BytesIO((await c.get(f"/j/re-rea/{rid}/quellcode.zip")).content))
        check("mein_name_" in z.read("quellcode.c").decode() and "0x401100;mein_name_" in z.read("funktionen.csv").decode(), f"ZIP {z.namelist()}")
        check((await c.get("/j/re-rea/gibtsnicht/quellcode.zip")).status_code == 404, "ZIP ohne Datei: 404")
        a = await h.re_ask(rid, "Was macht verbinde FUN_00401000 mit api.example.com?")
        check("Schutz an: ASLR" in KI["zuletzt"] and "443" in KI["zuletzt"] and a["antwort"], "KI-Frage bekommt REA-Befunde und passenden Quellcode")
        r = await h.re_auto(rid, "")
        check({"REA-Prüfung", "Quellcode"} <= {s["schritt"] for s in r["schritte"]}, f"Selbst untersuchen nutzt beides: {[s['schritt'] for s in r['schritte']]}")

        # .NET und JavaScript wählen den richtigen Weg
        check((await G(await lade("net.dll", pe(True))))["datei"]["code_art"] == "net", ".NET -> Klassen")
        aid = await lade("app.asar", (tmp / "app.asar").read_bytes())
        check((await G(aid))["datei"]["code_art"] == "js", "asar -> JavaScript")
        await P(aktion="quellcode", id=aid)
        await bis(lambda: fertig(G, aid))
        check((await P(aktion="funktionen", id=aid, suche="api.example.com"))["funktionen"][0]["n"] == "main.js", "JavaScript durchsuchbar")

        # Datei aus dem Paket
        b = io.BytesIO()
        with zipfile.ZipFile(b, "w") as z:
            z.writestr("lib/arm64-v8a/libx.so", b"\x7fELF" + b"\0" * 200)
            z.writestr("a.txt", "x")
        zid = await lade("paket.zip", b.getvalue())
        t = (await G(zid))["datei"]["teile"]
        check([x["pfad"] for x in t] == ["lib/arm64-v8a/libx.so"], f"Teile: {t}")
        r = await P(aktion="auspacken", id=zid, pfad="lib/arm64-v8a/libx.so")
        check(r.get("ok") and r["datei"]["name"].startswith("libx"), "Einzeln zerlegt")
        check("steckt nicht" in (await P(aktion="auspacken", id=zid, pfad="../x"))["fehler"], "Fremder Pfad geht nicht")

        # PC
        check((await G(pc=1))["pc"]["bereit"], "Stand vom PC")
        p = await h.rea_pc_programm("d", "mein tool")
        check(p["wahl"].endswith("meintool.exe") and p["name"] == "Mein Tool", "Programm am PC gefunden")
        r = await P(aktion="pc_holen", pfad=p["wahl"], name="Mein Tool")
        check("Hintergrund" in r.get("meldung", ""), r)
        j = await bis(lambda: pcfertig(G))
        check(j and j["status"] == "fertig" and j.get("re_id"), f"Vom PC geholt: {j}")
        check((h._re_dir(j["re_id"]) / "datei.bin").read_bytes() == PC["datei"], "In mehreren Stücken unverändert übertragen")
        check((await G(j["re_id"]))["datei"]["analyse"]["signatur_pc"]["stand"] == "gültig", "Signatur laut Windows dabei")
        check((await P(aktion="pc_ansehen", pfad="x.exe"))["analyse"]["befunde"], "Nur am PC ansehen")
        PC["an"] = False
        check("PC offen" in (await P(aktion="pc_programme"))["fehler"], "PC aus: klarer Hinweis")
        PC["an"] = True

        # Sprache
        async def nl(t):
            r = await h.re_nl(t, "d")
            return ((r or {}).get("tool") or ("", {}))
        for t, w, a in (("Richte REA ein", "re_rea_einrichten", {"wo": "server"}), ("Installiere REA auf dem PC", "re_rea_einrichten", {"wo": "pc"}), ("Ist Ghidra fertig?", "re_rea_status", {}),
                        ("Wie weit ist der Quellcode?", "re_rea_status", {}), ("Zeig mir den Quellcode von tool.exe", "re_quellcode", {"datei": "tool.exe"}), ("Dekompiliere tool.exe", "re_quellcode", {"datei": "tool.exe"}),
                        ("Suche im Quellcode von tool.exe nach connect", "re_quellcode", {"datei": "tool.exe", "suche": "connect"}), ("Suche im Quellcode nach mqtt", "re_quellcode", {"datei": "", "suche": "mqtt"}),
                        ("Was macht die Funktion 0x401000 in tool.exe?", "re_funktion_erklaeren", {"funktion": "0x401000", "datei": "tool.exe"}),
                        ("Zerlege Mein Tool vom PC", "re_pc_programm", {"name": "Mein Tool"}), ("Hol Notepad++ vom PC ins RE-Labor", "re_pc_programm", {"name": "Notepad++"})):
            x = await nl(t)
            check(x[0] == w and x[1] == a, f"„{t}“ -> {x}")
        for t in ("Was macht die Funktion Rasen mähen?", "Hol die Datei vom PC", "Zeig mir den Quellcode von gibtsnicht.exe", "Analysiere den Fehler am PC", "Wie ist das Wetter?"):
            x = await nl(t)
            check(x[0] not in ("re_quellcode", "re_funktion_erklaeren", "re_pc_programm", "re_rea_einrichten"), f"„{t}“ bleibt frei -> {x}")
        for n in ("re_rea_status", "re_rea_einrichten", "re_rea_analyse", "re_quellcode", "re_funktion_erklaeren", "re_pc_programm"):
            check(n in h.TOOLS, f"Werkzeug {n}")
        r = await h._t_re_quellcode({"datei": "tool.exe", "funktion": "0x401000"}, {"dev": "d"})
        check("443" in r["code"] and r["_client"]["re"]["tab"] == "quellcode", "Werkzeug liest eine Funktion")

        # PC-Seite selbst
        check("fehler" in h._pc_do("rea", {"op": "stueck", "pfad": str(tmp / "geheim.txt")}), "PC-Aktion gibt keine Dokumente heraus")
        check(h._pc_do("rea", {"op": "status"}).get("bereit"), "PC-Aktion Stand")


async def jo(G, was):
    j = (await G())["server"]["job"]
    return j if j.get("status") == was else None


async def fertig(G, i):
    return ((await G(i))["datei"]["job"] or {}).get("status") in ("fertig", "fehler")


async def pcfertig(G):
    j = (await G())["pc_job"]
    return j if j.get("status") in ("fertig", "fehler") else None

asyncio.run(main())
os.chdir(ROOT)
shutil.rmtree(tmp, ignore_errors=True)
print(f"\n{len(fehler)} Fehler" if fehler else "\nAlles in Ordnung")
sys.exit(1 if fehler else 0)
