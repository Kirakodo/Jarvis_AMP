"""Selbst-Anpassung: Jarvis ändert sich selbst (Popups abbestellen, CSS, Aufheben, Code-Auftrag an Claude).

Nachgestellt: Sven schreibt im Chat, das HUD zeigt „Gesendet“, Sven sagt „gib mir nicht immer nachricht gesendet wenn ich was
schreibe“. KI und Claude werden nachgebaut (kein Netz, kein Schlüssel nötig). Aufruf: python tests/anpassen_test.py
"""
import asyncio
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
tmp = Path(tempfile.mkdtemp(prefix="hud-anpassen-"))
shutil.copy2(ROOT / "server" / "hud" / "hud_server.py", tmp / "hud_server.py")
(tmp / "autoupdate.flag").write_text("0", encoding="ascii")
for k in [k for k in os.environ if k.startswith(("JARVIS_", "OPENJARVIS_"))]:
    os.environ.pop(k)
os.environ["HF_HUB_OFFLINE"] = "1"
os.chdir(tmp)
sys.path.insert(0, str(tmp))
import hud_server as h  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

fehler = []


def check(ok, was):
    print(("OK   " if ok else "FEHL ") + was)
    if not ok:
        fehler.append(was)


async def fake_ai(messages, max_tokens=300, temperature=0.8, external=True, timeout=45.0, json_mode=False):
    return {"text": json.dumps({"anweisung": False}), "source": "test"}

h.ai_chat = fake_ai
auftraege = []


async def fake_claude(auftrag, repo="", titel="", dev=""):
    auftraege.append({"auftrag": auftrag, "repo": repo, "titel": titel})
    return {"titel": titel, "budget": 5.0}

h.claude_job_start = fake_claude


async def main():
    h._db_init()
    h._notes_init()
    h._listen_init()
    h._p3_init()
    dev = "handy"
    c = TestClient(h.app)
    hd = {"X-Jarvis-Device": dev}
    # Das HUD meldet das gezeigte Popup
    r = c.post("/j/ui/popups", json={"items": [{"text": "Gesendet", "art": "ok"}]}, headers=hd)
    check(r.status_code == 200, "Popup gemeldet")
    check([p["text"] for p in h.ui_popups_recent(dev)] == ["Gesendet"], "Server kennt das letzte Popup")
    check("„Gesendet“" in h.chat_system_prompt(), "KI sieht die letzten Popups")
    check("jarvis_anpassen" in h.chat_system_prompt() and "Entwickler" in h.chat_system_prompt(), "KI weiß, dass sie sich selbst ändert")

    # Svens Satz (wörtlich)
    r = await h.phase2_intent("Und gib mir nicht immer nachricht gesendet wenn ich was schreibe", dev)
    print("  Jarvis:", (r or {}).get("say"))
    check(bool(r and r.get("handled") and r.get("anpass")), "Satz direkt erledigt")
    items = c.get("/j/anpassungen").json()["items"]
    check([(x["art"], x["wert"]) for x in items] == [("popup_aus", "Gesendet")], f"Anpassung popup_aus Gesendet: {items}")
    check(any("Gesendet" in x["text"] for x in h.rules_all()), "auch als feste Anweisung gemerkt")
    f = h._q("SELECT text FROM facts WHERE ref LIKE 'anpass:%'", one=True)
    check(bool(f and "Gesendet" in f["text"]), "im Gehirn gespeichert")
    # zweimal sagen -> keine doppelte Anpassung
    await h.phase2_intent("Zeig mir nicht immer die Meldung „Gesendet“", dev)
    check(len(h.anpass_all()) == 1, "keine doppelte Anpassung")

    # Keine Fehlauslösung
    for satz in ["Hast du das gespeichert?", "Das ist nicht gespeichert, zeig mal die Notizen", "Schick mir keine Push mehr wenn es regnet",
                 "Erinnere mich nicht immer an den Termin"]:
        n = len(h.anpass_all())
        await h.phase2_intent(satz, dev)
        check(len(h.anpass_all()) == n, f"keine Anpassung bei: {satz}")

    # Werkzeug: CSS, Liste, Aufheben
    t = h.TOOLS["jarvis_anpassen"]["fn"]
    r = await t({"aktion": "neu", "art": "css", "wert": "#core { opacity: .5 }", "beschreibung": "Kreis halb durchsichtig"}, {"dev": dev})
    check(r.get("ok") and (r.get("_client") or {}).get("anpass"), f"CSS-Anpassung: {r}")
    r = await t({"aktion": "neu", "art": "ausblenden", "wert": "Aufträge öffnen", "beschreibung": "Knopf weg"}, {"dev": dev})
    check(r.get("ok"), "Ausblenden per Text")
    r = await t({"aktion": "liste"}, {"dev": dev})
    check(len(r["anpassungen"]) == 3, f"Liste: {r}")
    v1 = c.get("/j/anpassungen").json()["v"]
    r = await t({"aktion": "aufheben", "wert": "durchsichtig"}, {"dev": dev})
    check(r.get("ok") and r["aufgehoben"] == ["Kreis halb durchsichtig"], f"Aufheben: {r}")
    j = c.get("/j/anpassungen").json()
    check(j["v"] != v1 and len(j["items"]) == 2, "Version ändert sich, aufgehobene fehlt")
    check(len(c.get("/j/anpassungen?alle=1").json()["items"]) == 3, "aufgehobene bleibt im Verlauf")
    r = await t({"aktion": "neu", "art": "quatsch", "wert": "x"}, {"dev": dev})
    check("fehler" in r, "unbekannte Art -> Fehler")

    # Code-Änderung: Standard ist die Jarvis-Code-KI (tests/code_wer_test.py), Claude nur auf ausdrücklichen Wunsch
    h.code_cfg_set(wer="claude")
    r = await t({"aktion": "neu", "art": "code", "wert": "Nach dem Senden einer Chat-Nachricht erscheint ein Popup Gesendet, das soll nie kommen."}, {"dev": dev})
    check(r.get("ok") and auftraege and auftraege[-1]["repo"] == h.REPO, f"Code-Auftrag gestartet: {r}")
    check(auftraege and "Auto-Merge" in auftraege[-1]["auftrag"] and "„Gesendet“" in auftraege[-1]["auftrag"], "Auftrag nennt Merge + Popup")

    async def kaputt(*a, **k):
        raise h.ClaudeJobError("Kein Claude-API-Schlüssel")
    h.claude_job_start = kaputt
    r = await t({"aktion": "neu", "art": "code", "wert": "Irgendetwas ganz anderes soll sich ändern bitte."}, {"dev": dev})
    check("fehler" in r and "hinweis" in r, "ohne Schlüssel: klare Meldung")

    print()
    print("FEHLER:" if fehler else "Alles gut.", *fehler, sep="\n  ")
    return 1 if fehler else 0

sys.exit(asyncio.run(main()))
