"""Minecraft-Netzwerk auf AMP (Attrappe): Proxy (Velocity + Geyser) + Hub + 2 Spiele-Server anlegen, Schlüssel und
Serverliste, Start/Stop in richtiger Reihenfolge, Server nachinstallieren (frei und aus Vorlage), Vorlage speichern,
Server entfernen, Hub wechseln, Sprache, Konsole, Fenster-Schnittstelle. Zweiter Lauf: AMP kennt Velocity nicht
(eigene velocity.jar).

Aufruf: python tests/mc_netzwerk_test.py
"""
import asyncio
import json
import base64
import os
import re
import shutil
import sys
import tempfile
import uuid
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

ROOT = Path(__file__).resolve().parent.parent
tmp = Path(tempfile.mkdtemp(prefix="hud-mcnetz-"))
shutil.copy2(ROOT / "server" / "hud" / "hud_server.py", tmp / "hud_server.py")
(tmp / "autoupdate.flag").write_text("0", encoding="ascii")
for k in [k for k in os.environ if k.startswith(("JARVIS_", "OPENJARVIS_"))]:
    os.environ.pop(k)
os.environ.update({"JARVIS_DATA_DIR": str(tmp / "data"), "HF_HUB_OFFLINE": "1"})
os.chdir(tmp)
sys.path.insert(0, str(tmp))
import hud_server as h  # noqa: E402

h._db_init()
fehler = []
_real_amp_call = h.amp_call


def check(ok, msg):
    print(("ok   " if ok else "FEHL ") + msg)
    if not ok:
        fehler.append(msg)


# ---------------- AMP-Attrappe ----------------
class FakeAmp:
    def __init__(self, velocity=True):
        self.velocity = velocity
        self.target = str(uuid.uuid4())
        self.inst: dict[str, dict] = {}
        self.files: dict[str, dict[str, bytes]] = {}
        self.cfg: dict[str, dict[str, str]] = {}
        self.tpl: list[dict] = []
        self.calls: list[tuple] = []
        self.console: list[tuple] = []
        self.restarts: list[str] = []
        self.stale: set = set()        # Instanzen, deren Jarvis-Sitzung nach einem Neustart weg ist (echtes AMP: Session.Exists)
        self.stale_hits = 0
        self.eula_ok: list[str] = []
        # eine fremde Instanz, die schon Ports belegt
        self._add("Jarvis", "Jarvis01", "GenericModule", port=8081, ep=["0.0.0.0:8765"], running=True, app=20)

    def _add(self, fname, iname, module="Minecraft", port=8090, ep=None, running=False, app=0):
        iid = str(uuid.uuid4())
        self.inst[iid] = {"InstanceID": iid, "InstanceName": iname, "FriendlyName": fname, "Module": module, "Running": running,
                          "AppState": app, "Port": port, "ApplicationEndpoints": [{"DisplayName": "Application Address", "Endpoint": e} for e in ep or []],
                          "IsContainerInstance": True, "ContainerMemoryMB": 0, "UseHostModeNetwork": False, "Metrics": {}}
        self.files[iid], self.cfg[iid] = {}, {}
        return iid

    def spec(self, iid):
        types = {"0": "Vanilla", "5": "Paper", "6": "Purpur", "8": "Spigot"}
        if self.velocity:
            types["20"] = "Velocity"
        else:
            types["99"] = "Custom JAR"
        c = self.cfg[iid]
        S = lambda node, name, typ="text", ev=None, val="": {"Node": node, "Name": name, "InputType": typ, "EnumValues": ev,  # noqa: E731
                                                             "CurrentValue": c.get(node, val), "Category": "Minecraft:Server"}
        lst = [S("MinecraftModule.Minecraft.ServerType", "Server Type", "enum", types, "0"),
               S("MinecraftModule.Minecraft.PortNumber", "Server Port", "number", None, "25565"),
               S("MinecraftModule.Minecraft.RconPort", "RCON Port", "number", None, "25575"),
               S("MinecraftModule.Minecraft.QueryPort", "Query Port", "number", None, "25565"),
               S("MinecraftModule.Game.OnlineMode", "Online Mode", "checkbox", None, "true"),
               S("MinecraftModule.Java.MaxHeapSizeMB", "Max Java Heap", "number", None, "2048")]
        if not self.velocity:
            lst.append(S("MinecraftModule.Minecraft.CustomJar", "Custom Server JAR", "text", None, ""))
        return {"Minecraft:Server": lst}

    async def call(self, method, args=None, iid="", timeout=30.0):
        a = args or {}
        self.calls.append((method, iid, a))
        m = method
        if m == "ADSModule/GetInstances":
            return [{"InstanceId": self.target, "FriendlyName": "Local", "AvailableInstances": list(self.inst.values())}]
        if m == "Core/GetAPISpec":
            return {}
        if m == "ADSModule/CreateInstance":
            assert a["Module"] == "Minecraft" and a["TargetADSInstance"] == self.target
            assert re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]*", a["InstanceName"]), a["InstanceName"]
            self._add(a["FriendlyName"], a["InstanceName"], port=a["PortNumber"])
            return {"Status": True}
        if m == "ADSModule/DeployTemplate":
            t = next(x for x in self.tpl if x["Id"] == a["TemplateID"])
            nid = self._add(a["FriendlyName"], "Tpl" + str(len(self.inst)))
            src = t.get("TemplateInstance")
            if src in self.files:
                self.files[nid] = dict(self.files[src])
                self.cfg[nid] = dict(self.cfg[src])
            return {"Status": True, "Id": "task"}
        if m == "ADSModule/RestartInstance":
            i = next(x for x in self.inst.values() if x["InstanceName"] == a["InstanceName"])
            i["Running"] = True
            self.restarts.append(i["FriendlyName"])
            self.stale.add(i["InstanceID"])
            return {"Status": True}
        if m in ("ADSModule/StartInstance", "ADSModule/StopInstance"):
            i = next(x for x in self.inst.values() if x["InstanceName"] == a["InstanceName"])
            i["Running"] = m.endswith("StartInstance")
            return {"Status": True}
        if m == "ADSModule/DeleteInstance":
            iid2 = next(k for k, x in self.inst.items() if x["InstanceName"] == a["InstanceName"])
            del self.inst[iid2]
            return {"Status": True}
        if m == "ADSModule/GetInstance":
            return dict(self.inst[a["InstanceId"]])
        if m == "ADSModule/UpdateInstanceInfo":
            i = self.inst[a["InstanceId"]]
            i["UseHostModeNetwork"] = a.get("UseHostModeNetwork", i["UseHostModeNetwork"])
            i["ContainerMemoryMB"] = a.get("ContainerMemory", i["ContainerMemoryMB"])
            return {"Status": True}
        if m == "ADSModule/GetDeploymentTemplates":
            return [dict(t) for t in self.tpl]
        if m == "ADSModule/CreateDeploymentTemplate":
            self.tpl.append({"Id": len(self.tpl) + 1, "Name": a["Name"], "Description": "", "Module": None, "TemplateInstance": None,
                             "StartOnBoot": False, "SettingMappings": {}, "Tags": []})
            return {"Status": True}
        if m == "ADSModule/UpdateDeploymentTemplate":
            t = a["templateToUpdate"]
            for k, x in enumerate(self.tpl):
                if x["Id"] == t["Id"]:
                    self.tpl[k] = t
            return {"Status": True}
        # ---- Instanz-Aufrufe ----
        assert iid in self.inst, (method, iid)
        i = self.inst[iid]
        if not i["Running"]:
            raise h.AmpError("Instanz aus")
        if m == "Core/GetStatus":
            return {"State": i["AppState"], "Metrics": {}}
        if m == "Core/GetSettingsSpec":
            return self.spec(iid)
        if m == "Core/SetConfig":
            self.cfg[iid][a["node"]] = a["value"]
            return {"Status": True}
        if m == "Core/UpdateApplication":
            return {"Status": True}
        if m in ("Core/Start", "Core/Stop", "Core/Restart"):
            # wie echtes AMP: Minecraft-Server ohne angenommene EULA bleibt bei „wartet auf Eingabe“ (80) stehen
            need = not i["FriendlyName"].endswith("Proxy") and not i.get("eula")
            i["AppState"] = 0 if m == "Core/Stop" else 80 if need else 100 if i.get("kaputt") else 20
            self.console.append((i["FriendlyName"], m))
            return {"Status": True}
        if m == "MinecraftModule/AcceptEULA":  # geht nur, während AMP danach fragt
            if i["AppState"] == 80:
                i["eula"] = True
                self.eula_ok.append(i["FriendlyName"])
                return True
            return False
        if m == "MinecraftModule/GetFailureReason":
            return i.get("kaputt") or ""
        if m == "Core/GetUpdates":
            return {"ConsoleEntries": [], "Status": {"State": i["AppState"]}}
        if m == "Core/SendConsoleMessage":
            self.console.append((i["FriendlyName"], a["message"]))
            return {}
        if m == "FileManagerPlugin/CreateDirectory":
            return {"Status": True}
        if m == "FileManagerPlugin/GetDirectoryListing":
            d = (a.get("Dir") or "").strip("/")
            names = {k[len(d) + 1:].split("/")[0] for k in self.files[iid] if d and k.startswith(d + "/")}
            return [{"Filename": x, "IsDirectory": False, "SizeBytes": 1} for x in sorted(names)]
        if m == "FileManagerPlugin/TrashFile":
            self.files[iid].pop(a["Filename"], None)
            return {"Status": True}
        if m == "FileManagerPlugin/WriteFileChunk":
            if iid in self.stale:  # wie echtes AMP 2.8 nach Instanz-Neustart (einmal je Instanz)
                self.stale.discard(iid)
                self.stale_hits += 1
                raise h.AmpSessionError("AMP FileManagerPlugin/WriteFileChunk: You do not have permission to use this method "
                                        "(FileManagerPlugin.WriteFileChunk) at this time. This method requires the Session.Exists permission.")
            d = base64.b64decode(a["Data"])
            f = self.files[iid]
            f[a["Filename"]] = (f.get(a["Filename"], b"")[:a["Offset"]] if a["Offset"] else b"") + d
            return {"Status": True}
        if m == "FileManagerPlugin/GetFileChunk":
            if a["Filename"] not in self.files[iid]:
                return {"Status": False, "Reason": "Datei nicht gefunden"}
            return {"Base64Data": base64.b64encode(self.files[iid][a["Filename"]]).decode()}
        raise AssertionError("unerwartet " + method)

    def v(self, iid, node):
        return next(x["CurrentValue"] for lst in self.spec(iid).values() for x in lst if x["Node"] == node)

    def by_name(self, fname):
        return next(x for x in self.inst.values() if x["FriendlyName"] == fname)

    def f(self, fname, path):
        return self.files[self.by_name(fname)["InstanceID"]].get(path, b"").decode()


downloads = []


async def fake_download(url, max_mb=120):
    downloads.append(url)
    return b"JAR" + url.encode(), url.rsplit("/", 1)[-1]


VIA_VER = {"n": "5.6.0"}


async def fake_via_latest(proj):
    fn = f"{proj}-{VIA_VER['n']}.jar"
    return fn, "https://example.org/" + fn


async def fake_vel_url():
    return "https://fill-data.papermc.io/v1/objects/x/velocity-3.4.0.jar"


async def no_sleep(_s=0):
    await asyncio.sleep(0)


CUR: dict = {}


def _real_port(amp, x):
    ep = [e["Endpoint"] for e in x.get("ApplicationEndpoints") or [] if e.get("DisplayName") == "Application Address"]
    return int(ep[0].rsplit(":", 1)[1]) if ep else int(amp.cfg[x["InstanceID"]].get("MinecraftModule.Minecraft.PortNumber") or 25565)


async def fake_tcp_ok(port, secs=3.0):
    """Ein Port antwortet, wenn eine laufende Minecraft-Instanz wirklich darauf lauscht (Port laut AMP-Endpunkt)."""
    amp = CUR["amp"]
    return any(x["Module"] == "Minecraft" and x["Running"] and x["AppState"] == 20 and _real_port(amp, x) == int(port)
               and int(port) not in amp.dead_ports for x in amp.inst.values())


def setup(velocity=True):
    amp = FakeAmp(velocity)
    amp.dead_ports = set()
    CUR["amp"] = amp
    h.amp_call = amp.call
    h._amp_cache.update(t=0, list=[], ads=True)
    h._amp_res_raw.clear()
    h._kv_set("mc_netze", {})
    h._mcn_job.update(laeuft=False, titel="")
    return amp


h._secrets_load = lambda: {"amp_url": "https://panel.example.de:8080", "amp_user": "jarvis", "amp_pass": "x"}
h._mcn_download, h._mcn_velocity_url, h._mcn_via_latest = fake_download, fake_vel_url, fake_via_latest
h._mcn_sleep = no_sleep
h._mcn_tcp_ok = fake_tcp_ok
_real_wait = h._amp_wait_instance


async def fast_wait(i, secs=60):
    try:
        await h.amp_call("Core/GetStatus", {}, i["id"])
        return True
    except h.AmpError:
        return False
h._amp_wait_instance = fast_wait
h.event = lambda msg: None


async def wait_job(sec=30):
    for _ in range(sec * 20):
        if not h._mcn_job.get("laeuft"):
            return
        await asyncio.sleep(0.05)
    raise TimeoutError(h._mcn_job)


async def main():
    amp = setup(True)
    # ---------- Sprache: anlegen ----------
    r = await h.mcn_nl("Bau mir ein Minecraft-Netzwerk")
    check("läuft" in r, f"„Bau mir ein Minecraft-Netzwerk“ startet den Ablauf ({r[:80]})")
    await wait_job()
    check(not h._mcn_job["fehler"], f"Anlegen ohne Fehler ({h._mcn_job['fehler']})")
    names = sorted(x["FriendlyName"] for x in amp.inst.values() if x["Module"] == "Minecraft")
    check(names == ["Minecraft Hub", "Minecraft Proxy", "Minecraft Spiel 1", "Minecraft Spiel 2"], f"4 AMP-Instanzen angelegt ({names})")
    n = h._mcn_get("")
    pid, hid = n["proxy"]["id"], next(s["id"] for s in n["server"] if s["rolle"] == "hub")
    check(amp.v(pid, "MinecraftModule.Minecraft.ServerType") == "20", "Proxy: Server-Typ Velocity")
    check(all(amp.cfg[s["id"]]["MinecraftModule.Minecraft.ServerType"] == "5" for s in n["server"]), "Spiele-Server: Paper")
    check(amp.v(pid, "MinecraftModule.Minecraft.PortNumber") == "25565", "Proxy auf Port 25565")
    bports = [int(amp.cfg[s["id"]]["MinecraftModule.Minecraft.PortNumber"]) for s in n["server"]]
    check(len(set(bports)) == 3 and all(p >= 30066 for p in bports), f"Spiele-Server je eigener interner Port ({bports})")
    check(all(amp.cfg[s["id"]]["MinecraftModule.Game.OnlineMode"] == "false" for s in n["server"]), "Spiele-Server im Offline-Modus (Proxy prüft)")
    check(amp.v(pid, "MinecraftModule.Game.OnlineMode") != "false", "Proxy bleibt online")
    check(all(x["UseHostModeNetwork"] for x in amp.inst.values() if x["Module"] == "Minecraft"), "alle im Host-Netz")
    check(amp.by_name("Minecraft Proxy")["ContainerMemoryMB"] == 1024 and amp.by_name("Minecraft Spiel 1")["ContainerMemoryMB"] == 3072,
          "RAM: Proxy 1 GB, Spiel 3 GB")
    toml = amp.f("Minecraft Proxy", "velocity.toml")
    check('player-info-forwarding-mode = "modern"' in toml and 'online-mode = true' in toml, "velocity.toml: modern forwarding, online")
    check('hub = "127.0.0.1:' in toml and 'try = ["hub"]' in toml, "velocity.toml: Hub ist Startserver")
    check(toml.count('"127.0.0.1:') == 3, "velocity.toml: alle 3 Server eingetragen")
    sec = amp.f("Minecraft Proxy", "forwarding.secret")
    check(len(sec) >= 20 and sec == n["secret"], "forwarding.secret geschrieben")
    pg = amp.f("Minecraft Hub", "config/paper-global.yml")
    check("velocity:\n    enabled: true" in pg and f"secret: '{sec}'" in pg, "paper-global.yml: Velocity an, gleicher Schlüssel")
    check(all(f"plugins/{x}-5.6.0.jar" in amp.files[pid] for x in ("ViaVersion", "ViaBackwards", "ViaRewind")),
          "Proxy: ViaVersion/ViaBackwards/ViaRewind (jede Client-Version)")
    check("plugins/Geyser-Velocity.jar" in amp.files[pid] and "plugins/floodgate-velocity.jar" in amp.files[pid], "Geyser + Floodgate im Proxy")
    starts = [x[0] for x in amp.console if x[1] == "Core/Start"]
    check(starts and starts[-1] == "Minecraft Proxy" and len(set(starts)) == 4 and starts.count("Minecraft Proxy") == 1,
          f"Start: Server zuerst, Proxy zuletzt ({starts})")
    check(sorted(amp.eula_ok) == ["Minecraft Hub", "Minecraft Spiel 1", "Minecraft Spiel 2"]
          and all(amp.by_name(f"Minecraft {x}")["AppState"] == 20 for x in ("Proxy", "Hub", "Spiel 1", "Spiel 2")),
          f"EULA bei „wartet auf Eingabe“ selbst angenommen, alle laufen ({amp.eula_ok})")
    check("eula=true" in amp.f("Minecraft Hub", "eula.txt") and not amp.f("Minecraft Proxy", "eula.txt"), "eula.txt bei den Servern, nicht beim Proxy")
    check(len(amp.restarts) == 4, f"Instanzen nach Host-Netz/RAM neu gestartet ({amp.restarts})")
    check(amp.stale_hits >= 1 and not h._mcn_job["fehler"], f"Session.Exists nach Neustart: neu versucht statt abgebrochen ({amp.stale_hits})")
    check("panel.example.de:25565" in h._mcn_job["ergebnis"]["meldung"] and "19132" in h._mcn_job["ergebnis"]["meldung"],
          "Meldung nennt Java- und Bedrock-Adresse")

    # ---------- Status ----------
    st = await h.mcn_status()
    check(len(st["netze"]) == 1 and st["netze"][0]["adresse"] == "panel.example.de:25565", "Status mit Adresse")
    s = await h.mcn_nl("Wie läuft das Minecraft-Netzwerk?")
    check("4 von 4 laufen" in s, f"Status per Sprache ({s[:80]})")

    # ---------- doppelt anlegen ----------
    try:
        await h.mcn_create("Minecraft")
        check(False, "zweites Netzwerk gleichen Namens abgelehnt")
    except h.AmpError:
        check(True, "zweites Netzwerk gleichen Namens abgelehnt")

    # ---------- Stop/Start Reihenfolge ----------
    amp.console.clear()
    r = await h.mcn_nl("Stoppe das Minecraft-Netzwerk")
    await wait_job()
    stops = [x[0] for x in amp.console if x[1] == "Core/Stop"]
    check(stops and stops[0] == "Minecraft Proxy" and len(stops) == 4, f"Stop: Proxy zuerst ({stops})")
    amp.console.clear()
    await h.mcn_nl("Starte das Minecraft-Netzwerk")
    await wait_job()
    starts = [x[0] for x in amp.console if x[1] == "Core/Start"]
    check(starts and starts[-1] == "Minecraft Proxy", "Start per Sprache: Proxy zuletzt")

    # ---------- neue Via-Version (neue Minecraft-Version): beim Start ersetzt, Proxy neu gestartet ----------
    VIA_VER["n"] = "5.7.0"
    nn = h._mcn_get("")
    nn["proxy"]["plugins_t"] = 0
    h._mcn_store(nn)
    amp.console.clear()
    await h.mcn_nl("Starte das Minecraft-Netzwerk")
    await wait_job()
    pf = amp.files[pid]
    check("plugins/ViaVersion-5.7.0.jar" in pf and "plugins/ViaVersion-5.6.0.jar" not in pf and "plugins/ViaRewind-5.7.0.jar" in pf,
          f"Via-Plugins aktualisiert, alte weg ({sorted(k for k in pf if k.startswith('plugins/Via'))})")
    check(("Minecraft Proxy", "Core/Restart") in [tuple(x[:2]) for x in amp.console], "Proxy nach Plugin-Update neu gestartet")
    amp.console.clear()
    await h.mcn_nl("Starte das Minecraft-Netzwerk")
    await wait_job()
    check(("Minecraft Proxy", "Core/Restart") not in [tuple(x[:2]) for x in amp.console], "kein Neustart ohne neue Version (12-h-Takt)")

    # ---------- erlaubte Versionen (ViaVersion block-versions) ----------
    vc = amp.files[pid].get("plugins/viaversion/config.yml", "")
    vc = vc.decode() if isinstance(vc, bytes) else vc
    check("block-versions: ['<1.8']" in vc, f"Standard: ab 1.8 erlaubt ({vc[:120]!r})")
    amp.files[pid]["plugins/viaversion/config.yml"] = b"# ViaVersion\ncheck-for-updates: true\nblock-versions:\n  - 1.5\n  - 1.6\nblock-disconnect-msg: x\n"
    amp.console.clear()
    r = await h.mcn_do("versionen", {"min": "1.12", "max": "26.3"})
    vc = amp.files[pid]["plugins/viaversion/config.yml"]
    vc = vc.decode() if isinstance(vc, bytes) else vc
    check("block-versions: ['<1.12', '>26.3']" in vc and "check-for-updates: true" in vc and "- 1.5" not in vc,
          f"Versionen 1.12–26.3 gesetzt, Rest der config bleibt ({vc!r})")
    check(("Minecraft Proxy", "Core/Restart") in [tuple(x[:2]) for x in amp.console], "Proxy nach Versions-Änderung neu gestartet")
    st = await h.mcn_status()
    check(st["netze"][0]["versionen"] == {"min": "1.12", "max": "26.3"} and "26.3" in st["mc_versionen"], "Status zeigt erlaubte Versionen")
    r = await h.mcn_do("versionen", {"min": "", "max": ""})
    vc = amp.files[pid]["plugins/viaversion/config.yml"]
    vc = vc.decode() if isinstance(vc, bytes) else vc
    check("block-versions: []" in vc, "leer = alle Versionen")
    for bad in ({"min": "abc"}, {"min": "1.20", "max": "1.8"}):
        try:
            await h.mcn_do("versionen", bad)
            check(False, f"falsche Versionen abgelehnt ({bad})")
        except h.AmpError:
            check(True, f"falsche Versionen abgelehnt ({bad})")
    await h.mcn_do("versionen", {"min": "1.8", "max": ""})

    # ---------- Server startet nicht: Grund wird gemeldet ----------
    amp.by_name("Minecraft Spiel 2")["kaputt"] = "Unsupported Java version: Paper braucht Java 21"
    await h.mcn_nl("Starte das Minecraft-Netzwerk")
    await wait_job()
    m = (h._mcn_job.get("ergebnis") or {}).get("meldung", "")
    check("Spiel 2" in m and "Java 21" in m, f"Start-Problem mit Grund gemeldet ({m[:160]})")
    amp.by_name("Minecraft Spiel 2").pop("kaputt")

    # ---------- AMP startet die Server auf eigenen Ports (Port-Einstellung griff nicht): Proxy folgt ----------
    # Sven 21.12.: „Kein Verbindungsaufbau zu hub möglich“ – Proxy zeigte auf 30066, Hub lief auf 25567.
    for nm, pt in (("Hub", 25567), ("Spiel 1", 25568), ("Spiel 2", 25569)):
        amp.by_name(f"Minecraft {nm}")["ApplicationEndpoints"] = [{"DisplayName": "Application Address", "Endpoint": f"0.0.0.0:{pt}"}]
    amp.console.clear()
    await h.mcn_nl("Starte das Minecraft-Netzwerk")
    await wait_job()
    toml = amp.f("Minecraft Proxy", "velocity.toml")
    m = (h._mcn_job.get("ergebnis") or {}).get("meldung", "")
    check('hub = "127.0.0.1:25567"' in toml and '"127.0.0.1:25568"' in toml and '"127.0.0.1:25569"' in toml,
          f"velocity.toml zeigt auf die Ports, die AMP wirklich nutzt ({[ln for ln in toml.splitlines() if '127.0.0.1' in ln]})")
    check(sorted(s["port"] for s in h._mcn_get("")["server"]) == [25567, 25568, 25569], "Netz merkt sich die echten Ports")
    check("antwortet aber nicht" not in m, f"alle Server über ihren Port erreichbar ({m[:160]})")
    amp.dead_ports.add(25568)
    await h.mcn_nl("Starte das Minecraft-Netzwerk")
    await wait_job()
    m = (h._mcn_job.get("ergebnis") or {}).get("meldung", "")
    check("Spiel 1" in m and "25568" in m and "antwortet aber nicht" in m, f"nicht erreichbarer Server wird gemeldet ({m[:200]})")
    amp.dead_ports.clear()

    # ---------- einzelner Server (Kachel, Widget, Sprache) ----------
    amp.console.clear()
    r = await h.mcn_do("server_stop", {"server": "Minecraft Spiel 2"})
    check(r.get("ok") and [x[0] for x in amp.console if x[1] == "Core/Stop"] == ["Minecraft Spiel 2"], f"Einzelner Server gestoppt ({amp.console})")
    amp.console.clear()
    r = await h.mcn_nl("Starte den Server Minecraft Spiel 2 im Minecraft-Netzwerk")
    check([x[0] for x in amp.console if x[1] == "Core/Start"] == ["Minecraft Spiel 2"], f"Server per Sprache gestartet ({r})")
    amp.console.clear()
    await h.mcn_nl("Stoppe den Proxy im Minecraft-Netzwerk")
    check([x[0] for x in amp.console if x[1] == "Core/Stop"] == ["Minecraft Proxy"], "nur den Proxy gestoppt")
    await h.mcn_do("server_start", {"server": "proxy"})
    try:
        await h.mcn_server_power("", "Gibtsnicht", "start")
        check(False, "unbekannter Server abgelehnt")
    except h.AmpError as exc:
        check("gehört nicht" in str(exc), "unbekannter Server abgelehnt")

    # ---------- Handy-Widget und Kachel ----------
    out = {}
    await h._widget_more(out)
    w = (out.get("mc") or [{}])[0]
    check(w.get("name") == "Minecraft" and w.get("gesamt") == 4 and w["server"][0]["rolle"] == "proxy" and w["server"][1]["rolle"] == "hub",
          f"/j/widget: Netzwerk mit Proxy, dann Hub ({w})")
    check(w.get("adresse") == "panel.example.de:25565" and w.get("bedrock_adresse") == "panel.example.de:19132", "/j/widget: Adressen")
    j = json.loads((await h.amp_mcn_get(kachel=1)).body)
    check(j.get("conf") is True and j["netze"][0]["name"] == "Minecraft" and "vorlagen" not in j, "Kachel: GET ?kachel=1 ohne Vorlagen")
    amp.console.clear()
    j = await h.mcn_do("server_neustart", {"server": "Minecraft Hub"})
    check(j.get("ok") and ("Minecraft Hub", "Core/Restart") in [tuple(x[:2]) for x in amp.console], f"Kachel/Widget: server_neustart ({j})")

    # ---------- Vorlage speichern + daraus nachinstallieren ----------
    amp.files[amp.by_name("Minecraft Spiel 1")["InstanceID"]]["plugins/Survival.jar"] = b"plugin"
    r = await h.mcn_nl("Speichere den Server Minecraft Spiel 1 als Vorlage namens Survival")
    check("Vorlage „Survival“" in r, f"Vorlage per Sprache gespeichert ({r[:80]})")
    t = amp.tpl[0]
    check(t["TemplateInstance"] == amp.by_name("Minecraft Spiel 1")["InstanceID"] and t["Module"] == "Minecraft", "Vorlage kopiert die Instanz")
    r = await h.mcn_nl("Füge den Server Skyblock aus Vorlage Survival zum Minecraft-Netzwerk hinzu")
    check("läuft" in r, f"Server aus Vorlage per Sprache ({r[:80]})")
    await wait_job()
    check(not h._mcn_job["fehler"], f"ohne Fehler ({h._mcn_job['fehler']})")
    sk = amp.by_name("Minecraft Skyblock")
    check("plugins/Survival.jar" in amp.files[sk["InstanceID"]], "neuer Server hat die Dateien der Vorlage")
    toml = amp.f("Minecraft Proxy", "velocity.toml")
    check('skyblock = "127.0.0.1:' in toml and 'try = ["hub"]' in toml, "Proxy kennt Skyblock, Hub bleibt Start")
    check(any(c == ("Minecraft Proxy", "velocity reload") for c in amp.console), "Proxy lädt die Serverliste neu")
    skp = int(amp.cfg[sk["InstanceID"]]["MinecraftModule.Minecraft.PortNumber"])
    andere = [s["port"] for s in h._mcn_get("")["server"] if s["id"] != sk["InstanceID"]]
    check(skp not in andere and skp >= 30066, f"neuer freier Port ({skp}, andere {andere})")

    # ---------- frei nachinstallieren (Konsole) + eigene Änderung in velocity.toml bleibt ----------
    vid = amp.by_name("Minecraft Proxy")["InstanceID"]
    amp.files[vid]["velocity.toml"] = amp.files[vid]["velocity.toml"].replace(b'motd = "<#09add3>Minecraft"', b'motd = "Svens Welt"')
    r = await h.amp_console_cmd("netz plus Kreativ purpur")
    await wait_job()
    cr = amp.by_name("Minecraft Kreativ")
    check(amp.cfg[cr["InstanceID"]]["MinecraftModule.Minecraft.ServerType"] == "6", "Konsole „amp netz plus Kreativ purpur“: Purpur-Server")
    toml = amp.f("Minecraft Proxy", "velocity.toml")
    check('motd = "Svens Welt"' in toml and "kreativ = " in toml, "eigene Änderung in velocity.toml bleibt erhalten")

    # ---------- Hub wechseln, entfernen ----------
    r = await h.mcn_nl("Mach den Server Kreativ zum Hub")
    check('try = ["kreativ"]' in amp.f("Minecraft Proxy", "velocity.toml"), f"Hub gewechselt ({r[:60]})")
    try:
        await h.mcn_server_remove("", "Kreativ")
        check(False, "Hub kann nicht entfernt werden")
    except h.AmpError:
        check(True, "Hub kann nicht entfernt werden")
    r = await h.mcn_nl("Entferne den Server Skyblock aus dem Minecraft-Netzwerk")
    check("skyblock = " not in amp.f("Minecraft Proxy", "velocity.toml") and any(x["FriendlyName"] == "Minecraft Skyblock" for x in amp.inst.values()),
          "entfernt aus Proxy, AMP-Instanz bleibt")
    r = await h.TOOLS["amp_mc_loeschen"]["fn"]({"server": "Hub"}, {})
    check(r.get("ok") and not any(x["FriendlyName"] == "Minecraft Hub" for x in amp.inst.values()), "Löschen-Werkzeug löscht Instanz")
    check("aus dem Netzwerk nehmen" in h.TOOLS["amp_mc_loeschen"]["ask"]({"server": "Hub"}) and h.TOOLS["amp_mc_loeschen"]["risk"] == "kritisch",
          "Löschen fragt vorher")
    try:
        await h.mcn_server_remove("", "Spiel 2")
        check(False, "mindestens 2 Spiele-Server bleiben")
    except h.AmpError as exc:
        check("mindestens" in str(exc), "mindestens 2 Spiele-Server bleiben")

    # ---------- Werkzeug, Fenster-Schnittstelle ----------
    r = await h.TOOLS["amp_mc_netzwerk"]["fn"]({"aktion": "vorlagen"}, {})
    check("Survival" in r.get("text", ""), "Werkzeug: Vorlagen")
    from fastapi.testclient import TestClient
    with TestClient(h.app) as cl:
        j = cl.get("/j/amp/mcnetz").json()
        check(j["netze"][0]["name"] == "Minecraft" and j["vorlagen"][0]["name"] == "Survival", "GET /j/amp/mcnetz: Netz + Vorlagen")
        j = cl.post("/j/amp/mcnetz", json={"aktion": "hub", "server": "Spiel 1"}).json()
        check(j.get("ok"), f"POST /j/amp/mcnetz hub ({j})")
    o = await h.mcn_nl("Zeig mir das Minecraft-Netzwerk")
    check(isinstance(o, dict) and o["amp"]["tab"] == "mcn", "„Zeig mir das Minecraft-Netzwerk“ öffnet den Reiter")
    for q in ["Starte den Server Minecraft", "Wie viel RAM hat Minecraft Hub", "Mach das Licht an"]:
        check(await h.mcn_nl(q) is None, f"nicht verwechselt: „{q}“")

    # ---------- AMP ohne Velocity als Server-Typ ----------
    amp = setup(False)
    downloads.clear()
    await h.mcn_create("Test", 3, bedrock=False)
    await wait_job()
    check(not h._mcn_job["fehler"], f"ohne Velocity-Typ: kein Fehler ({h._mcn_job['fehler']})")
    p = amp.by_name("Test Proxy")["InstanceID"]
    check(amp.v(p, "MinecraftModule.Minecraft.ServerType") == "99" and amp.v(p, "MinecraftModule.Minecraft.CustomJar") == "velocity.jar",
          "eigene JAR eingestellt")
    check(amp.files[p].get("velocity.jar", b"").startswith(b"JAR") and any("velocity" in u for u in downloads), "velocity.jar von PaperMC geladen")
    check("plugins/Geyser-Velocity.jar" not in amp.files[p], "ohne Bedrock kein Geyser")
    check(len([x for x in amp.inst.values() if x["FriendlyName"].startswith("Test Spiel")]) == 3, "3 Spiele-Server auf Wunsch")

    # paper-global.yml: bestehende Datei wird nur ergänzt
    old = "_version: 29\nproxies:\n  bungee-cord:\n    online-mode: true\n  velocity:\n    enabled: false\n    online-mode: false\n    secret: ''\n  proxy-protocol: false\nmisc:\n  x: 1\n"
    new = h.mcn_paper_global(old, "abc")
    check("enabled: true" in new and "secret: 'abc'" in new and "misc:\n  x: 1" in new and "bungee-cord" in new and new.count("velocity:") == 1,
          "paper-global.yml: nur Velocity-Block geändert")

    # Sven 22.12.: Dateien gelten für Jarvis und die Webseite – Schlüssel/Namen übernehmen, fremde Einträge behalten
    nn = {"name": "X", "secret": "jarvis", "proxy": {"port": 25565}, "server": [
        {"name": "Hub", "kurz": "hub", "port": 25566, "rolle": "hub"}, {"name": "Spiel1", "kurz": "spiel1", "port": 25567, "rolle": "spiel"}]}
    web = 'bind = "0.0.0.0:25565"\n\n[servers]\n# Gepflegt von devsven.de\nlobby = "127.0.0.1:25566"\nspiel-1 = "127.0.0.1:25567"\nevent = "127.0.0.1:25570"\ntry = ["lobby"]\n\n[forced-hosts]\n'
    ch = h.mcn_uebernehmen(nn, web, "web-schluessel\n")
    check(nn["secret"] == "web-schluessel" and [x["kurz"] for x in nn["server"]] == ["lobby", "spiel-1"] and len(ch) == 3,
          f"Schlüssel und Namen aus den Dateien übernommen ({ch})")
    nn["server"][1]["port"] = 25568
    pt = h.mcn_patch_servers(web, nn)
    check('spiel-1 = "127.0.0.1:25568"' in pt and 'event = "127.0.0.1:25570"' in pt and 'try = ["lobby"]' in pt and pt.count("[servers]") == 1
          and "[forced-hosts]" in pt, "[servers]: nur Port korrigiert, fremder Eintrag und try bleiben")
    pt2 = h.mcn_patch_servers(web, nn, weg=("event",))
    check("event =" not in pt2, "entfernter Server fliegt raus")

    # ---------- Abbruch beim Anlegen, dann „Weitermachen (Reparieren)“ ----------
    amp = setup(True)
    orig = amp.call
    kaputt = {"an": True}

    async def call_kaputt(method, args=None, iid="", timeout=30.0):
        if kaputt["an"] and method == "FileManagerPlugin/WriteFileChunk" and (args or {}).get("Filename") == "velocity.toml":
            raise h.AmpSessionError("AMP FileManagerPlugin/WriteFileChunk: ... requires the Session.Exists permission.")
        return await orig(method, args, iid, timeout)
    h.amp_call = call_kaputt
    await h.mcn_create("Devsven", 3)
    await wait_job()
    check("Session.Exists" in (h._mcn_job["fehler"] or "") and h._mcn_all()["Devsven"]["fertig"] is False,
          f"dauerhaft keine Sitzung: abgebrochen, Netzwerk bleibt gespeichert ({h._mcn_job['fehler']})")
    kaputt["an"] = False
    amp.console.clear()
    r = await h.mcn_do("reparieren", {"netz": "Devsven"})
    await wait_job()
    n = h._mcn_all()["Devsven"]
    check(not h._mcn_job["fehler"] and n["fertig"] and "[servers]" in amp.f("Devsven Proxy", "velocity.toml"),
          f"Reparieren macht weiter und wird fertig ({h._mcn_job['fehler']})")
    check(len([x for x in amp.inst.values() if x["FriendlyName"].startswith("Devsven")]) == 5, "Reparieren legt keine neuen Instanzen an")

    # ---------- echtes amp_call: Sitzung an der Instanz weg (HTTP 200 + Session.Exists) ----------
    import httpx
    IID = "11111111-2222-3333-4444-555555555555"
    st = {"n": 0, "gueltig": set(), "logins": 0, "immer_weg": False}

    def panel(req: httpx.Request) -> httpx.Response:
        body = json.loads(req.content or b"{}")
        if req.url.path.endswith("/Core/Login"):
            st["n"] += 1
            st["logins"] += 1
            sid = f"sid{st['n']}"
            st["gueltig"].add(sid)
            return httpx.Response(200, json={"success": True, "sessionID": sid, "result": 10})
        if req.url.path.endswith("/FileManagerPlugin/WriteFileChunk"):
            if st["immer_weg"] or body.get("SESSIONID") not in st["gueltig"]:
                return httpx.Response(200, json={"Status": False, "Reason": "You do not have permission to use this method (FileManagerPlugin.WriteFileChunk) "
                                                 "at this time. This method requires the Session.Exists permission."})
            return httpx.Response(200, json={"Status": True})
        return httpx.Response(200, json={})
    _AC = httpx.AsyncClient

    class MockClient(_AC):
        def __init__(self, *a, **k):
            k.pop("verify", None)
            super().__init__(*a, transport=httpx.MockTransport(panel), **k)
    h.httpx.AsyncClient = MockClient
    h.amp_call = _real_amp_call
    try:
        h._amp_sess.clear()
        r = await h.amp_call("FileManagerPlugin/WriteFileChunk", {"Filename": "a"}, IID)
        check(r.get("Status") is True and st["logins"] == 1, "amp_call: erster Aufruf mit frischer Anmeldung")
        st["gueltig"].clear()  # Instanz neu gestartet: alle Sitzungen weg, Jarvis hat noch die alte
        r = await h.amp_call("FileManagerPlugin/WriteFileChunk", {"Filename": "a"}, IID)
        check(r.get("Status") is True and st["logins"] == 2, f"amp_call: Session.Exists -> neu angemeldet, klappt ({r}, {st['logins']} Anmeldungen)")
        st["immer_weg"] = True
        try:
            await h.amp_call("FileManagerPlugin/WriteFileChunk", {"Filename": "a"}, IID)
            check(False, "amp_call: dauerhaft keine Sitzung -> AmpSessionError")
        except h.AmpSessionError as exc:
            check("Session.Exists" in str(exc), "amp_call: dauerhaft keine Sitzung -> AmpSessionError")
    finally:
        h.httpx.AsyncClient = _AC


if __name__ == "__main__":
    asyncio.run(main())
    print("FERTIG" if not fehler else f"{len(fehler)} FEHLER")
    sys.exit(1 if fehler else 0)
