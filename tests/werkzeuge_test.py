"""Werkzeuge in Bereichen: kürzerer Prompt, passende Bereiche ganz, Rest nachladbar, nichts umbenannt.
Aufruf: python tests/werkzeuge_test.py   Braucht: fastapi, httpx.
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
tmp = Path(tempfile.mkdtemp(prefix="hud-werkzeuge-"))
shutil.copy2(ROOT / "server" / "hud" / "hud_server.py", tmp / "hud_server.py")
(tmp / "autoupdate.flag").write_text("0", encoding="ascii")
for k in [k for k in os.environ if k.startswith(("JARVIS_", "OPENJARVIS_"))]:
    os.environ.pop(k)
os.environ["HF_HUB_OFFLINE"] = "1"
os.chdir(tmp)
sys.path.insert(0, str(tmp))
import hud_server as h  # noqa: E402
import httpx  # noqa: E402

fehler = []


def check(ok, msg):
    print(("OK   " if ok else "FEHL ") + str(msg)[:300])
    if not ok:
        fehler.append(str(msg)[:300])


async def main():
    h._db_init()
    alt = h._tool_lines(True)
    kurz = h._tool_lines(True, "Wie wird das Wetter morgen?")
    check(len(kurz) < len(alt) * 0.5, f"Prompt deutlich kürzer: {len(alt)} -> {len(kurz)} Zeichen")
    check("- wetter(" in kurz and "- gedaechtnis(" in kurz and "- home_assistant(" in kurz, "Kern-Werkzeuge immer ganz dabei")
    check("- amp_konsole(" not in kurz and "Bereich amp" in kurz and "amp_konsole" in kurz, "AMP nur als Bereichszeile mit Werkzeugnamen")
    # Jedes Werkzeug ist im kurzen Prompt mindestens mit Namen genannt
    fehlt = [n for n, t in h.TOOLS.items() if h._tb_visible(t, True) and n not in kurz]
    check(not fehlt, f"Alle Werkzeuge mit Namen genannt (fehlt: {fehlt[:5]})")

    for frage, bid, probe in [("Starte die Minecraft-Instanz in AMP neu", "amp", "- amp_steuern("),
                              ("Lies meine neuen Mails", "mail", "- mail_posteingang("),
                              ("Schalte die WLED im Wohnzimmer auf rot", "esp", "- geraet_steuern("),
                              ("Was läuft heute auf Netflix?", "film", "- film_empfehlen("),
                              ("Ist jemand zuhause?", "raum", "- raum_status("),
                              ("Installiere Firefox auf dem Linux-PC", "linux", "- linux_installieren("),
                              ("Flashe meinen Rabbit R1", "r1", "- r1_umflashen("),
                              ("Mach meinen Echo Spot zum Jarvis-Gerät statt Alexa", "spot", "- spot_umflashen("),
    ("Zeig auf dem Echo Spot die Uhr analog", "spot", "- spot_ansicht("),
                              ("Öffne Notepad am PC", "pc", "- pc_oeffnen("),
                              ("Such in OneDrive nach der Rechnung", "onedrive", "- onedrive_suchen("),
                              ("Wie voll ist der Akku vom Handy?", "jgeraete", "- geraet_werte("),
                              ("Lösch alle Gedächtnis-Einträge aus OneDrive", "gpflege", "- gedaechtnis_sammel(")]:
        txt = h._tool_lines(True, frage)
        check(bid in h._tb_match(frage) and probe in txt, f"„{frage}“ klappt Bereich {bid} aus")
    check(not h._tb_match("Hallo, wie geht's?"), "Smalltalk klappt nichts aus")

    # Systemprompt nimmt die Frage mit
    s1, s2 = h._agent2_system("", "x"), h._agent2_system("", "x", "Starte AMP neu")
    check(len(s1) > len(s2) and "- amp_steuern(" in s2, "Systemprompt: ohne Frage alles (wie früher), mit Frage gekürzt")

    # Nachladen
    r = await h.TOOLS["werkzeuge_bereich"]["fn"]({"bereich": "amp"}, {"dev": "x"})
    check("- amp_konsole(" in r.get("werkzeuge", "") and r.get("_intern"), "werkzeuge_bereich(amp) liefert alle AMP-Werkzeuge mit Argumenten")
    r = await h.TOOLS["werkzeuge_bereich"]["fn"]({"bereich": "E-Mail"}, {"dev": "x"})
    check(r.get("bereich") == "E-Mail", "Bereich auch per Name")
    r = await h.TOOLS["werkzeuge_bereich"]["fn"]({"bereich": "quatsch"}, {"dev": "x"})
    check(r.get("fehler"), "Unbekannter Bereich: Fehler mit Liste")

    # Aufruf eines eingeklappten Werkzeugs geht trotzdem (über tool_run, Name unverändert)
    t = await h._tool_lookup("amp_instanzen")
    check(t is not None and t["name"] == "amp_instanzen", "Werkzeuge behalten ihre Namen")

    # Einstellung aus: wieder alles
    c = httpx.AsyncClient(transport=httpx.ASGITransport(app=h.app), base_url="http://test")
    r = await c.put("/j/assist/settings", json={"bereiche": False})
    check(r.status_code == 200, f"Einstellung speichern: {r.status_code}")
    check(h._tool_lines(True, "Hallo") == alt, "Bereiche aus: alle Werkzeuge ganz wie früher")
    j = (await c.get("/j/assist")).json()
    check(j["settings"].get("bereiche") is False, "Einstellung kommt im HUD an")
    await c.put("/j/assist/settings", json={"bereiche": True})
    groups = {x["group"] for x in j["tools"]}
    check("E-Mail" in groups and "AMP-Panel" in groups or "AMP" in groups, f"Fenster KI-Werkzeuge nach Bereich sortiert: {sorted(groups)[:8]}")
    jar = [x["name"] for x in j["tools"] if x["group"] == "Jarvis"]
    check(len(jar) < 60, f"Nicht mehr alles unter „Jarvis“ ({len(jar)})")
    await c.aclose()


asyncio.run(main())
print("\n" + ("ALLES OK" if not fehler else f"{len(fehler)} FEHLER"))
sys.exit(1 if fehler else 0)
