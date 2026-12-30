"""KI-Schlüssel über devsven.de prüfen und ersetzen (30.12.): Jarvis holt neue Schlüssel, testet alle eigenen KIs, meldet das Ergebnis ohne
Schlüssel und gibt die KIs an den Botserver weiter. Alle Werte sind erfunden, kein Netz nötig. Aufruf: python tests/ki_keys_test.py
"""
import asyncio
import hashlib
import json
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
tmp = Path(tempfile.mkdtemp(prefix="hud-kik-"))
shutil.copy2(ROOT / "server" / "hud" / "hud_server.py", tmp / "hud_server.py")
(tmp / "autoupdate.flag").write_text("0", encoding="ascii")
for k in [k for k in os.environ if k.startswith(("JARVIS_", "OPENJARVIS_"))]:
    os.environ.pop(k)
os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["JARVIS_HUD_PASSWORD"] = "geheimes-passwort-123"
sys.path.insert(0, str(tmp))
import hud_server as h  # noqa: E402

fehler = 0
ALT, NEU = "AIza" + "a" * 35, "AQ." + "b" * 40


def check(ok, name):
    global fehler
    print(("OK    " if ok else "FEHLT ") + name)
    fehler += 0 if ok else 1


async def warten():
    for _ in range(300):
        await asyncio.sleep(0.01)
        if not h._kik["laeuft"]:
            return


async def main():
    h._db_init()
    s = h._secrets_load()
    s.update(ai_gemini_key=ALT, ai_gemini_model="gemini-x")
    h._secrets_save(s)
    rufe, bot, seite = [], [], {"keys": {}}

    async def dsv(x, aktion, timeout=0, **kw):
        if seite.get("kaputt"):
            raise h.DsvError("HTTP 500")
        rufe.append(kw)
        return {"ok": True, "pruefen": 1, "keys": seite["keys"]}

    async def modelle(conf):
        return ["gemini-x"]

    async def anruf(conf, msgs, *a, **kw):
        if conf["key"] == NEU:
            return "Verbindung steht."
        h._ai_last_error[conf["provider"]] = "HTTP 400: API key not valid. Please pass a valid API key."
        return None

    async def dcs(method, path, body=None, **kw):
        bot.append((method, path, body))
        return {"ok": True}
    h._dsv_call, h._ai_models, h._ai_call, h._dcs_json = dsv, modelle, anruf, dcs
    h._dsv_sys, h._dc_extern = lambda: {"id": "1", "url": "https://dsv.example"}, lambda: True

    check(h.kik_anbieter() == ["gemini"], f"eigene KIs: {h.kik_anbieter()}")
    check(not h.kik_anstoss(None) and not h.kik_anstoss("x"), "alte Seite ohne Prüfzeit: nichts")
    check(h.kik_anstoss(100.5) and not h.kik_anstoss(100.5), "Anstoß nur einmal je Prüfzeit")
    await warten()
    st = rufe[-1]["stand"]
    check(rufe[-1]["zeit"] == 100.5 and rufe[-1]["wer"] == "jarvis" and st[0]["anbieter"] == "gemini", "Ergebnis mit Prüfzeit gemeldet")
    check(not st[0]["ok"] and "ungültig" in st[0]["text"], "toter Schlüssel erkannt: " + st[0]["text"])
    check(st[0]["fp"] == hashlib.sha256(ALT.encode()).hexdigest()[:12], "Kurzcode zum Vergleichen dabei")
    check(st[0]["ende"] == ALT[-3:], "letzte 3 Zeichen für die Anzeige dabei")
    check(h._mask("abcdefghijkl") == "••••••jkl" and h._mask("kurz") == "••••", "Anzeige überall mit den letzten 3 Zeichen")
    check(ALT not in json.dumps(rufe), "nie ein Schlüssel in der Meldung")
    check(bot and bot[-1][1] == "/api/ki" and bot[-1][2]["ki"][0]["key"] == ALT, "Botserver bekommt die KIs")

    r = await h.zg_alle_testen()
    check(any("Jarvis" in g and "ungültig" in g for g in r["gestoert"]) and "1 nicht" in r["msg"], "„Zugänge testen“ meldet ihn auch: " + r["msg"])

    n = len(bot)
    seite["keys"] = {"gemini": {"key": NEU, "t": 150.0}, "openai": {"key": "sk-" + "d" * 30, "t": 151.0}}
    h.kik_anstoss(200)
    await warten()
    s = h._secrets_load()
    check(s["ai_gemini_key"] == NEU and not s.get("ai_openai_key"), "neuer Schlüssel ersetzt nur vorhandene")
    check(rufe[-1]["stand"][0]["ok"] and rufe[-1]["habe"] == {"gemini": 150.0, "openai": 151.0}, "Gemini geht wieder, Quittung dabei")
    check(len(bot) > n and bot[-1][2]["ki"][0]["key"] == NEU, "Botserver zieht nach")
    n = len(bot)
    await h.kik_botserver()
    check(len(bot) == n, "Botserver nur bei Änderung")

    s["ai_gemini_key"] = ALT
    h._secrets_save(s)
    seite["kaputt"] = True
    h.kik_anstoss(300)
    await warten()
    seite["kaputt"] = False
    check(h.kik_anstoss(300), "nach einem Fehler noch einmal")
    await warten()
    check(h._secrets_load()["ai_gemini_key"] == ALT, "schon übernommener Schlüssel überschreibt keine spätere Änderung")
    check(h._CODE_SECRET_RE.search("x = " + NEU) and any(m.search(NEU) for m, _n, _f in h._ZG_MUSTER), "neue Google-Schlüssel (AQ.) werden erkannt")
    check(not h._CODE_SECRET_RE.search("FAQ." + "b" * 40), "kein Fehlalarm bei FAQ.…")


asyncio.run(main())
shutil.rmtree(tmp, ignore_errors=True)
print("Alles ok." if not fehler else f"{fehler} Fehler")
sys.exit(1 if fehler else 0)
