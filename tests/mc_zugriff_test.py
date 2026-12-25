"""Neuer Minecraft-Server in AMP: Jarvis gibt devsven.de von selbst Zugriff, nur auf Minecraft und nur dem bekannten Benutzer. Sonst fragt er mit Knöpfen.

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
wer = ["Webseite"]


async def instances(force=False):
    return [{"id": i, "name": x["n"], "iname": x["n"].replace(" ", ""), "modul": x.get("m", "Minecraft"), "selbst": x.get("selbst", False),
             "instanz_an": x["an"], "laeuft": x["an"]} for i, x in inst.items()]


async def dsv(x, aktion, timeout=150.0, pfad="", **kw):
    gesendet.append((aktion, pfad, kw))
    return {"ok": True, "benutzer": wer[0], "server": [{"id": i, "titel": inst[i]["n"], **w} for i, w in web.items()]}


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


def alt(k, sek=700):
    """Merker eines Servers altern lassen"""
    d = h._mcz_stand()
    d[k.lower()] = {x: (v - sek if x in ("a", "t", "w") else v) for x, v in d[k.lower()].items()}
    h._kv_set(h._MCZ_KV, d)


async def main():
    # Von selbst
    n = await h._mcz_runde()
    check(n == 1 and "Skyblock 2" in pushes[0]["text"] and not pushes[0]["actions"], "Neuer Server: nur eine Info, keine Frage")
    check(mitglied == [("u1", "r0", True)] and rollen[0]["name"].startswith("Skyblock 2"), "Der Benutzer der Webseite bekommt Zugriff")
    check(stufen and all(s[1] == B and s[2] == "verwalten" for s in stufen), "Rechte nur für genau diese Instanz")
    check({x["id"] for x in gesendet[0][2]["gesehen"]} == {A, B, C}, "Die Webseite bekommt nur Minecraft-Instanzen genannt, nicht Jarvis selbst")
    check(await h._mcz_runde() == 0 and len(mitglied) == 1, "Kein zweites Mal, solange die Webseite es noch nicht gesehen hat")
    alt(B)
    check(await h._mcz_runde() == 1 and len(mitglied) == 1 and len(pushes[-1]["actions"]) == 2, "Kommt sie trotzdem nicht hinein: einmal nachfragen statt endlos Rechte setzen")
    check(await h._mcz_runde() == 0, "und nur einmal")
    r = await druecken(pushes[-1]["actions"][0], "discord")
    check(bool(r.get("fehler")) and len(mitglied) == 1, "Von Discord aus gibt es keinen Zugriff")
    web[B]["lage"] = "ok"
    check(await h._mcz_runde() == 0 and not h._mcz_stand(), "Danach ist Ruhe")

    web[C]["wartet"] = True
    stufen.clear()
    rollen.append({"id": "alt", "name": h._amp_quick_name({"name": "Giftflut 2"}, "verwalten")})
    check(await h._mcz_runde() == 1 and "Einrichtung" in pushes[-1]["text"], "Ausgeschalteter Server: sobald die Einrichtung auf ihn wartet")
    check(inst[C]["an"] and stufen == [(rollen[-1]["name"], C, "verwalten")], "Aus: Instanz geht an, auch eine schon vorhandene Rolle bekommt die Feinrechte")
    web[C] = {"lage": "ok"}

    # Klappt es nicht, fragt Jarvis nach dem dritten Versuch
    D = A.replace("1", "6")
    inst[D] = {"n": "Bauwelt", "an": True}
    vorher = len(mitglied)

    async def kaputt():
        raise h.AmpError("AMP sagt nein")
    h.amp_users = kaputt
    erg = [await h._mcz_runde() for _ in range(4)]
    check(erg == [0, 0, 1, 0] and [a["l"] for a in pushes[-1]["actions"]] == ["Zugriff geben", "Nein"], "Dreimal gescheitert: eine Frage mit Knöpfen")
    h.amp_users = users
    await druecken(pushes[-1]["actions"][1])
    check(await h._mcz_runde() == 0 and len(mitglied) == vorher, "„Nein“: keine Rechte, keine weitere Frage")
    web[D] = {"lage": "aus", "wartet": True}
    check(await h._mcz_runde() == 1 and len(mitglied) == vorher, "Nach „Nein“ fragt Jarvis, wenn Sven den Server selbst einrichten lässt, und gibt nichts von selbst")
    check(await h._mcz_runde() == 0, "und auch das nur einmal")
    await druecken(pushes[-1]["actions"][0])
    check(len(mitglied) == vorher + 1, "Der Knopf gibt den Zugriff")
    web[D] = {"lage": "ok"}
    await h._mcz_runde()

    # Fremder Benutzername aus der Antwort der Webseite, ausgeblendeter Server
    F, G = A.replace("1", "7"), A.replace("1", "8")
    inst[F] = {"n": "Test F", "an": True}
    wer[0] = "Fremder"
    vorher = len(mitglied)
    check(await h._mcz_runde() == 1 and len(pushes[-1]["actions"]) == 2 and len(mitglied) == vorher, "Anderer AMP-Benutzer als bisher: nur fragen, nichts geben")
    wer[0] = "Webseite"
    inst.pop(F)
    inst[G] = {"n": "Test G", "an": True}
    web[G] = {"lage": "fehlt", "weg": True}
    check(await h._mcz_runde() == 0 and len(mitglied) == vorher, "Auf der Webseite ausgeblendet: bleibt ohne Zugriff")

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
