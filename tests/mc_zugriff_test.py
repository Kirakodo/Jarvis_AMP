"""Neuer Minecraft-Server in AMP: Jarvis meldet ihn einmal, vergibt das Recht für devsven.de aber nur nach dem Knopf und nur für diesen Server.

Aufruf: python tests/mc_zugriff_test.py
"""
import asyncio
import os
import shutil
import sys
import tempfile
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

ROOT = Path(__file__).resolve().parent.parent
tmp = Path(tempfile.mkdtemp(prefix="hud-mcz-"))
shutil.copy2(ROOT / "server" / "hud" / "hud_server.py", tmp / "hud_server.py")
(tmp / "autoupdate.flag").write_text("0", encoding="ascii")
for k in [k for k in os.environ if k.startswith(("JARVIS_", "OPENJARVIS_"))]:
    os.environ.pop(k)
os.environ.update({"JARVIS_DATA_DIR": str(tmp / "data"), "HF_HUB_OFFLINE": "1", "JARVIS_MCN_NO_LOOP": "1"})
os.chdir(tmp)
sys.path.insert(0, str(tmp))
import hud_server as h  # noqa: E402

h._db_init()
fehler = []


def check(ok, msg):
    print(("ok   " if ok else "FEHL ") + msg)
    if not ok:
        fehler.append(msg)


A, B, C, V, J = (f"{n}{n}{n}{n}{n}{n}{n}{n}-2222-3333-4444-555555555555" for n in "12345")
inst = {A: {"n": "Hub", "an": True}, B: {"n": "Skyblock 2", "an": True}, C: {"n": "Giftflut 2", "an": False}, V: {"n": "Valheim", "an": True, "m": "Valheim"},
        J: {"n": "Jarvis Minecraft", "an": True, "selbst": True}}
web = {A: {"lage": "ok"}, B: {"lage": "fehlt"}, C: {"lage": "aus"}}
rollen, mitglied, stufen, calls, pushes, gesendet = [], [], [], [], [], []


async def instances(force=False):
    return [{"id": i, "name": x["n"], "iname": x["n"].replace(" ", ""), "modul": x.get("m", "Minecraft"), "selbst": x.get("selbst", False),
             "instanz_an": x["an"], "laeuft": x["an"]} for i, x in inst.items()]


async def dsv(x, aktion, timeout=150.0, pfad="", **kw):
    gesendet.append((aktion, pfad, kw))
    return {"ok": True, "benutzer": "Webseite", "server": [{"id": i, "titel": inst[i]["n"], **w} for i, w in web.items()]}


async def call(method, args=None, iid="", timeout=30.0):
    calls.append((method, args or {}, iid))
    if method == "ADSModule/StartInstance":
        next(x for x in inst.values() if x["n"].replace(" ", "") == args["InstanceName"])["an"] = True
    if method == "Core/CreateRole":
        rollen.append({"id": f"r{len(rollen)}", "name": args["Name"]})
        return {"Status": True, "Result": rollen[-1]["id"]}
    if method == "Core/SetAMPUserRoleMembership":
        mitglied.append((args["UserId"], args["RoleId"], args["IsMember"]))
    return {"Status": True}


async def users():
    return [{"id": "u1", "name": "Webseite", "rollen": []}, {"id": "u2", "name": "Jarvis", "rollen": []}]


async def roles():
    return [dict(r) for r in rollen]


async def level(r, instanz, stufe):
    stufen.append((r["name"], instanz, stufe))
    return {"ok": True}


async def wartet(i, secs=60):
    return True


h.amp_instances, h._dsv_call, h.amp_call, h.amp_users, h.amp_roles, h.amp_role_set_level, h._amp_wait_instance = instances, dsv, call, users, roles, level, wartet
h._dsv_sys = lambda sid="": {"id": "d", "url": "https://test.invalid", "type": "devsven"}
h._amp_conf = lambda: {"url": "http://amp.invalid", "user": "Jarvis"}
h.push_app = lambda text, title="", level="info", url="", kind="", quiet=False, actions=None: pushes.append({"text": text, "title": title, "actions": actions}) or (True, "")


async def druecken(a, dev="app-1"):
    return await h.TOOLS[a["tool"]]["fn"](a["args"], {"dev": dev})


async def main():
    n = await h._mcz_runde()
    check(n == 1 and "Skyblock 2" in pushes[0]["text"] and "Webseite" in pushes[0]["text"], "Genau der neue Server ohne Zugriff wird gemeldet, mit Name und Benutzer")
    check([a["l"] for a in pushes[0]["actions"]] == ["Zugriff geben", "Nein"], "Zwei Knöpfe")
    check({x["id"] for x in gesendet[0][2]["gesehen"]} == {A, B, C}, "Die Webseite bekommt nur Minecraft-Instanzen genannt, nicht Jarvis selbst")
    check(not mitglied and not rollen and not stufen, "Ohne Knopf werden keine Rechte vergeben")
    check(await h._mcz_runde() == 0, "Derselbe Server wird nicht noch einmal gemeldet")

    r = await druecken(pushes[0]["actions"][0], "discord")
    check(bool(r.get("fehler")) and not mitglied, "Von Discord aus gibt es keinen Zugriff")
    r = await druecken(pushes[0]["actions"][0])
    check("darf" in r.get("ergebnis", "") and mitglied == [("u1", "r0", True)] and rollen[0]["name"].startswith("Skyblock 2"), "Knopf gibt dem Benutzer der Webseite Zugriff")
    check(stufen and all(s[1] == B and s[2] == "verwalten" for s in stufen), "Rechte nur für genau diese Instanz")
    web[B]["lage"] = "ok"
    check(await h._mcz_runde() == 0 and not h._mcz_stand(), "Danach ist Ruhe")

    web[C]["wartet"] = True
    check(await h._mcz_runde() == 1 and "wartet" in pushes[-1]["text"], "Ausgeschalteter Server wird gemeldet, sobald die Einrichtung auf ihn wartet")
    stufen.clear()
    rollen.append({"id": "alt", "name": h._amp_quick_name({"name": "Giftflut 2"}, "verwalten")})
    await druecken(pushes[-1]["actions"][0])
    check(inst[C]["an"] and stufen == [(rollen[-1]["name"], C, "verwalten")], "Aus: Instanz geht an, auch eine schon vorhandene Rolle bekommt die Feinrechte")
    web[C] = {"lage": "ok"}

    D = A.replace("1", "6")
    inst[D] = {"n": "Bauwelt", "an": True}
    check(await h._mcz_runde() == 1, "Server, den AMP der Webseite gar nicht zeigt, wird gemeldet")
    vorher = len(mitglied)
    await druecken(pushes[-1]["actions"][1])
    check(await h._mcz_runde() == 0 and len(mitglied) == vorher, "„Nein“: keine Rechte, keine weitere Frage")
    web[D] = {"lage": "aus", "wartet": True}
    check(await h._mcz_runde() == 1, "Nach „Nein“ fragt Jarvis nur wieder, wenn Sven den Server selbst einrichten lässt")
    check(await h._mcz_runde() == 0, "und auch das nur einmal")

    r = await h.TOOLS["amp_webseite_zugriff"]["fn"]({"instanz": "Valheim"}, {"dev": "app-1"})
    check("kein Minecraft-Server" in r.get("fehler", ""), "Andere Spiele bekommt die Webseite nie")
    inst[J]["selbst"] = True
    r = await h.TOOLS["amp_webseite_zugriff"]["fn"]({"instanz": J}, {"dev": "app-1"})
    check(bool(r.get("fehler")), "Jarvis' eigene Instanz auch nicht")
    r = await h.TOOLS["amp_webseite_zugriff"]["fn"]({"instanz": B, "benutzer": "Jarvis"}, {"dev": "app-1"})
    check("denselben" in r.get("fehler", ""), "Gleicher Benutzer wie Jarvis: klare Meldung")
    check(h.TOOLS["amp_webseite_zugriff"]["risk"] == "kritisch", "Per Sprache immer mit Rückfrage")


asyncio.run(main())
print("FEHLER: " + "; ".join(fehler) if fehler else "Alles ok")
sys.exit(1 if fehler else 0)
