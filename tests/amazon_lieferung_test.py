"""Amazon-Liefertermine: „Wann kommt mein Amazon-Paket?“ aus Amazons Mails (nachgebaut, erfundene Bestellungen), Termine und Zeitfenster lesen,
Teillieferung, Verspätung, Zustellung, Stornierung, gefälschte Absender und Spam, Ansagen, Briefing, Sprache. Kein Netz nötig.
Aufruf: python tests/amazon_lieferung_test.py
"""
import asyncio
import datetime as dt
import imaplib
import os
import shutil
import sys
import tempfile
import time
from email.message import EmailMessage
from email.utils import formatdate
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tests"))
from fake_imap import imap_server  # noqa: E402

tmp = Path(tempfile.mkdtemp(prefix="hud-amzl-"))
shutil.copy2(ROOT / "server" / "hud" / "hud_server.py", tmp / "hud_server.py")
(tmp / "autoupdate.flag").write_text("0", encoding="ascii")
for k in [k for k in os.environ if k.startswith(("JARVIS_", "OPENJARVIS_"))]:
    os.environ.pop(k)
os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["JARVIS_HUD_PASSWORD"] = "geheimes-passwort-123"
P, I = "privat@example.org", "info@example.org"
srv = imap_server({P: "pw", I: "pw"})
os.chdir(tmp)
sys.path.insert(0, str(tmp))
import hud_server as h  # noqa: E402

fehler, angesagt, pushes, ki = [], [], [], []


def check(ok, msg):
    print(("OK   " if ok else "FEHL ") + str(msg))
    if not ok:
        fehler.append(str(msg))


def imap_direkt(acc=None):
    a = h._mail_acc(acc)
    m = imaplib.IMAP4("127.0.0.1", srv.server_address[1], timeout=10)
    m.login(a["user"], a["password"])
    return m


def ts_von(j, mo, t, st=10):
    return dt.datetime(j, mo, t, st, tzinfo=h._tz()).timestamp()


def lies(betreff, text, ts, addr="bestellbestaetigung@amazon.de"):
    return h.amzl_lesen({"addr": addr, "subject": betreff, "text": text, "ts": ts})


def ablegen(betreff, text, von="Amazon.de <versandbestaetigung@amazon.de>", stunden=0.0, konto=P, ordner="INBOX", html=False):
    m = EmailMessage()
    m["From"], m["To"], m["Subject"] = von, konto, betreff
    m["Date"], m["Message-ID"] = formatdate(time.time() - stunden * 3600), f"<{abs(hash((betreff, text, stunden, ordner)))}@amazon.example>"
    if html:
        m.set_content(text, subtype="html")
    else:
        m.set_content(text)
    srv.box[konto][ordner].add(m.as_bytes())
    return m


async def sag(t):
    return await h.phase2_intent(t, "testgeraet") or {}


def tag(n):
    return h._amzl_heute() + dt.timedelta(days=n)


def lang(d):
    return f"{h._AMZL_TAGE_DE[d.weekday()]}, {d.day}. {h._AMZL_MONATE_DE[d.month - 1]}"


def frisch():
    with h._amzl_mx:
        d = h._amzl_db()
        d["t"] = 0
        h._kv_set("amazon_lieferungen", d)


def lesen():
    mo = ts_von(2026, 12, 28)  # ein Montag
    for text, soll in (("Ankunft morgen Bestellnr. 302-1111111-2222222", ("2026-12-29", "2026-12-29", "")),
                       ("Zustellung: Mittwoch, 30. Dezember", ("2026-12-30", "2026-12-30", "")),
                       ("Ankunft Freitag", ("2027-01-01", "2027-01-01", "")), ("Ankunft Montag", ("2027-01-04", "2027-01-04", "")),
                       ("Voraussichtliche Lieferung: 2. Januar - 5. Januar", ("2027-01-02", "2027-01-05", "")),
                       ("Ankunft 2. - 5. Januar", ("2027-01-02", "2027-01-05", "")),
                       ("Lieferung zwischen Mi., 30. Dez. und Sa., 2. Jan.", ("2026-12-30", "2027-01-02", "")),
                       ("Lieferdatum: 03.01.2027", ("2027-01-03", "2027-01-03", "")),
                       ("Kommt heute 14:15 - 17:15 Uhr", ("2026-12-28", "2026-12-28", "14:15–17:15")),
                       ("Zustellung heute bis 22 Uhr", ("2026-12-28", "2026-12-28", "bis 22:00")),
                       ("Ankunft übermorgen", ("2026-12-30", "2026-12-30", "")),
                       ("Arriving Friday, January 1", ("2027-01-01", "2027-01-01", "")),
                       ("Guten Morgen! Zustellung an Max Muster. Bestellt am 27. Dezember", ("", "", "")),
                       ("Kostenlose Rückgabe bis 31. Januar", ("", "", ""))):
        r = lies("Bestellt: „Kabel“", text, mo)[0]
        check((r["von"], r["bis"], r["zeit"]) == soll, f"„{text}“ -> {r['von']} {r['bis']} {r['zeit']}")
    for betreff, st, titel, mehr in (("Bestellt: „Muster USB-C Kabel, 2 m...“ und 2 weitere Artikel", "bestellt", "Muster USB-C Kabel, 2 m", 2),
                                     ('Versendet: "Wasserkocher"', "versendet", "Wasserkocher", 0), ("In Zustellung: „Lampe“", "in_zustellung", "Lampe", 0),
                                     ("Zugestellt: deine Amazon.de-Bestellung", "zugestellt", "", 0), ("Zugestellt: „Lampe“ und 1 weiterer Artikel", "zugestellt", "Lampe", 1),
                                     ("Deine Bestellung konnte nicht zugestellt werden", "problem", "", 0), ("Deine Zustellung verspätet sich", "problem", "", 0),
                                     ("Storniert: „Lampe“", "storniert", "Lampe", 0), ("Ihre Amazon.de-Bestellung von „Buch“ wurde versandt", "versendet", "", 0),
                                     ('Shipped: "Desk lamp" and 1 more item', "versendet", "Desk lamp", 1), ("Out for delivery: Desk lamp", "in_zustellung", "Desk lamp", 0)):
        r = (lies(betreff, "", mo) or [{}])[0]
        check((r.get("status"), r.get("titel"), r.get("mehr")) == (st, titel, mehr), f"{betreff} -> {r.get('status')} „{r.get('titel')}“ +{r.get('mehr')}")
    for b in ("Deine Rücksendung ist angekommen", "Wie war deine Lieferung?", "Angebote der Woche", "Deine Erstattung wurde versendet"):
        check(lies(b, "Ankunft morgen", mo) == [], f"keine Lieferung: {b}")
    for a in ("bestellung@amazon.de.betrug.example", "amazon@example.com", "info@xamazon.de"):
        check(lies("Versendet: „X“", "Ankunft morgen", mo, a) == [], f"falscher Absender zählt nicht: {a}")
    r = lies("Bestellt: „A-Teil“ und 1 weiterer Artikel", "Bestellnr. 302-1111111-1111111 Ankunft morgen A-Teil Bestellnr. 302-2222222-2222222 Ankunft 5. Januar B-Teil", mo)
    check([(x["nr"][-1], x["von"]) for x in r] == [("1", "2026-12-29"), ("2", "2027-01-05")], f"zwei Bestellnummern, Termin dahinter: {r}")
    r = lies("Bestellt: „A-Teil“ und 1 weiterer Artikel", "Ankunft morgen Bestellnr. 302-1111111-1111111 A-Teil Ankunft 5. Januar Bestellnr. 302-2222222-2222222 B-Teil", mo)
    check([(x["nr"][-1], x["von"]) for x in r] == [("1", "2026-12-29"), ("2", "2027-01-05")], f"zwei Bestellnummern, Termin davor: {r}")


async def main():
    h._db_init()
    h._p3_init()
    h._notes_init()
    h._listen_init()
    h._meet_init()
    h._thoughts_init()
    h._as_init()
    h._imap = imap_direkt

    async def push(text, title="Jarvis", *a, url="", kind="", **kw):
        pushes.append((text, url, kind))
        return True, ""

    async def ai(msgs, *a, **kw):
        ki.append(msgs)
        return {"text": '{"von": "%s", "bis": "%s"}' % (tag(4), tag(4)) if "Liefertermin" in msgs[0]["content"] else "{}"}
    h.push, h.ai_chat = push, ai
    h.announce = lambda text, *a, **kw: angesagt.append(text)

    lesen()

    r = await sag("Wann kommt mein Amazon-Paket?")
    check("Postfach eingerichtet" in r.get("say", ""), f"ohne Postfach: {r.get('say')}")
    s = h._secrets_load()
    s["mail_accounts"] = [{"id": "privat", "name": "Privat", "address": P, "password": "pw", "provider": "custom", "imap_host": "x", "smtp_host": "x", "default": True},
                          {"id": "info", "name": "Info", "address": I, "password": "pw", "provider": "custom", "imap_host": "x", "smtp_host": "x"}]
    h._secrets_save(s)
    for u in (P, I):
        for n, sp in (("Gesendet", "Sent"), ("Papierkorb", "Trash"), ("Spam", "Junk"), ("Archiv", "Archive"), ("Einkauf", "")):
            srv.ordner(u, n, sp)
    r = await sag("Wann kommt mein Amazon-Paket?")
    check("keine offene" in r.get("say", ""), f"nichts da: {r.get('say')}")

    A, B, C = "302-1000001-1000001", "302-2000002-2000002", "302-3000003-3000003"
    ablegen("Bestellt: „Muster USB-C Kabel, 2 m, schwarz...“ und 2 weitere Artikel", f"Ankunft {lang(tag(3))}\nBestellnr. {A}", stunden=30, ordner="Einkauf")
    # Mail von eben: „morgen“ zählt ab dem Mail-Datum, eine halbe Stunde früher wäre kurz nach Mitternacht noch gestern
    ablegen("Bestellt: „Wasserkocher Edelstahl“", f"<html><body><p>Ankunft</p><h2>morgen</h2><a href='x'>Bestellnr. {B}</a></body></html>", konto=I, html=True)
    ablegen("Versendet: „Gewinnspiel“", f"Ankunft heute Bestellnr. {C}", ordner="Spam")
    ablegen("Versendet: „Trick“", "Ankunft heute", von="Amazon.de <service@amazon.betrug.example>")
    frisch()
    r = await sag("Jarvis, wann kommen meine Amazon Bestellungen an?")
    d = tag(3)
    print("    ", r.get("say"))
    check("2 Lieferungen" in r["say"] and "Wasserkocher Edelstahl kommt morgen" in r["say"] and f"{d.day}. {h._AMZL_MONATE_DE[d.month - 1]}" in r["say"]
          and "Muster USB-C Kabel und 2 weitere Artikel kommen" in r["say"], "Termine aus zwei Postfächern und Ordnern")
    check("Gewinnspiel" not in r["say"] and "Trick" not in r["say"], "Spam und falsche Absender zählen nicht")
    check(f"orderID={B}" in r["display"], "Link zur Bestellung im Chat")
    check(not angesagt, "Nachfragen löst keine zusätzliche Ansage aus")
    check(not any("\\Seen" in x[1] for b in srv.box.values() for o in b.values() for x in o.mails.values()), "Mails bleiben ungelesen")
    r = await sag("Kommt heute ein Paket?")
    check("Heute kommt" in r["say"] and "nichts" in r["say"], r["say"])
    r = await sag("Was kommt morgen von Amazon?")
    check("Wasserkocher" in r["say"] and "Kabel" not in r["say"], r["say"])
    r = await sag("Wann kommt der Wasserkocher?")
    check("Wasserkocher Edelstahl kommt morgen" in r.get("say", ""), r.get("say"))
    r = await h.tool_run("amazon_lieferungen", {"wann": "morgen"}, {"dev": "t", "origin": "test"})
    check("Wasserkocher" in r.get("ergebnis", ""), f"Werkzeug: {r}")
    b = await h.briefing_data()
    check(any("Wasserkocher" in x for x in b.get("amazon_lieferungen", [])), f"Briefing: {b.get('amazon_lieferungen')}")
    check(any("Wasserkocher" in f["text"] for f in h._q("SELECT text FROM facts WHERE source='amazon'")), "steht im Gehirn")

    # Teillieferung, neue Mails über den Mail-Wächter
    acc = h._mail_acc("privat")

    async def waechter(m):
        x = h._mail_parse(m.as_bytes(), "9")
        return await h._mail_sort_one(acc, {**x, "folder": "INBOX", "ordner": "Posteingang", "src": "inbox"}, True, False)
    m = ablegen("In Zustellung: „Muster USB-C Kabel, 2 m...“", f"Zustellung heute 14:00 - 17:00 Uhr\nBestellnr. {A}\nDein Einmalpasswort lautet 123456")
    await waechter(m)
    await asyncio.sleep(0.05)
    print("    ", angesagt)
    check(len(angesagt) == 1 and "heute zwischen 14 und 17 Uhr" in angesagt[0] and "Einmalpasswort" in angesagt[0] and "123456" not in angesagt[0], "in Zustellung: Ansage mit Zeitfenster, Passwort bleibt geheim")
    check(pushes and pushes[-1][2] == "einkauf" and A in pushes[-1][1], "Push mit Link")
    await waechter(m)
    check(len(angesagt) == 1, "dieselbe Mail zählt nur einmal")
    r = await sag("Welche Pakete sind unterwegs?")
    check("3 Lieferungen" in r["say"] and "Rest einer Bestellung (2 Artikel)" in r["say"], f"Teillieferung: {r['say']}")
    await waechter(ablegen("Versendet: „Powerbank“", f"Ankunft übermorgen\nBestellnr. {A}"))
    L = h.amzl_offen()
    check(any(e["titel"] == "Powerbank" and e["von"] == tag(2).isoformat() for e in L) and any(e.get("rest") and e["mehr"] == 1 for e in L), "zweites Teilpaket, einer fehlt noch")
    check(len(angesagt) == 1, "Versandmail wird nicht extra angesagt")
    await waechter(ablegen("Zugestellt: „Muster USB-C Kabel, 2 m...“", f"Dein Paket wurde zugestellt. Bestellnr. {A}"))
    check(len(angesagt) == 2 and "wurde heute zugestellt" in angesagt[-1], angesagt[-1])
    await waechter(ablegen("Bestellt: „Muster USB-C Kabel, 2 m, schwarz...“", f"Ankunft morgen Bestellnr. {A}", stunden=20))
    check(not any("Kabel" in e["titel"] for e in h.amzl_offen()), "ältere Mail öffnet Zugestelltes nicht wieder")
    await waechter(ablegen("Deine Zustellung verspätet sich: „Wasserkocher Edelstahl“", f"Neuer Termin. Ankunft {lang(tag(6))} Bestellnr. {B}"))
    check("Termin wurde geändert" in angesagt[-1] and str(tag(6).day) in angesagt[-1], angesagt[-1])
    await waechter(ablegen("Storniert: „Wasserkocher Edelstahl“", f"Bestellnr. {B}"))
    check("storniert" in angesagt[-1] and not any("Wasserkocher" in e["titel"] for e in h.amzl_offen()), angesagt[-1])

    # kein Termin erkennbar: KI hilft, Ergebnis wird geprüft
    await waechter(ablegen("Bestellt: „Gartenschere“", "Dein Artikel ist in 4 Tagen bei dir. Bestellnr. 302-4000004-4000004"))
    await asyncio.sleep(0.1)
    check(any(e["titel"] == "Gartenschere" and e["von"] == tag(4).isoformat() for e in h.amzl_offen()), "Termin über die KI")

    # Morgen-Ansage
    await waechter(ablegen("Versendet: „Tischlampe“", "Ankunft heute Bestellnr. 302-5000005-5000005"))
    n, acht = len(angesagt), dt.datetime.now(h._tz()).replace(hour=8, minute=5)
    check(await h.amzl_morgens(acht.replace(hour=6)) == "", "vor der Uhrzeit still")
    t = await h.amzl_morgens(acht)
    check("Tischlampe kommt heute" in t and "Powerbank" not in t and len(angesagt) == n + 1, f"morgens: {t}")
    check(await h.amzl_morgens(acht) == "", "nur einmal am Tag")
    r = await sag("Sag mir Amazon-Pakete nicht mehr an")
    check("nicht mehr" in r.get("say", "") and not h._amzl_db()["an"], r.get("say"))
    n = len(angesagt)
    await waechter(ablegen("Zugestellt: „Tischlampe“", "Bestellnr. 302-5000005-5000005"))
    check(len(angesagt) == n, "ausgeschaltet: keine Ansage")
    r = await sag("Sag mir Amazon-Lieferungen um 7:30 Uhr an")
    check("07:30" in r.get("say", "") and h._amzl_db()["an"], r.get("say"))

    # ein kaputtes Postfach stört nicht
    s = h._secrets_load()
    s["mail_accounts"][1]["password"] = "falsch"
    h._secrets_save(s)
    frisch()
    r = await sag("Wo bleibt mein Paket?")
    check("Powerbank" in r["say"] and "nicht alles geprüft" in r["say"], r["say"])

    ja = ("Wann kommt mein Paket?", "Wann werden meine Amazon-Bestellungen geliefert?", "Wann treffen meine Amazon Bestellungen ein?", "Kannst du mir sagen, wann mein Paket ankommt?",
          "Was liefert Amazon heute?", "Ist mein Paket schon da?", "Bekomme ich heute ein Paket?", "Wann kommt Amazon?", "Kommt heute was von Amazon?", "Meine Amazon-Lieferungen")
    nein = ("Was kommt heute im Fernsehen?", "Wann kommt der Bus?", "Wann kommt Anna?", "Bestelle Batterien bei Amazon", "Meine Amazon-Bestellungen", "Kommt heute Regen?",
            "Was habe ich bei Amazon bestellt?", "Installiere das Paket htop", "Wann ist mein Termin?")
    for t in ja:
        check(h._R_AMZL.match(t), f"erkannt: {t}")
    for t in nein:
        check(not h._R_AMZL.match(t) and not (h._R_AMZL_AN.search(t) and h._R_AMZL_SAG.search(t)), f"nicht gemeint: {t}")


asyncio.run(main())
print()
print("ALLES OK" if not fehler else f"{len(fehler)} FEHLER: " + "; ".join(fehler))
os.chdir(ROOT)
shutil.rmtree(tmp, ignore_errors=True)
os._exit(1 if fehler else 0)
