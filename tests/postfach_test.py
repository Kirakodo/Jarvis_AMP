"""Fenster „Postfach“ (Gruppe Kommunikation), Server-Teil: Konten, Ordner mit Zählern, gemeinsamer Posteingang, Suche mit Umlauten, Lesen mit
HTML/Bildern/Anhängen, verschieben + Rückgängig, Papierkorb, endgültig löschen nur mit Ja, Ordner verwalten, Schreiben mit Anhängen, Entwürfe,
Sprache. Nachgebauter IMAP- und SMTP-Server auf diesem Rechner, kein Netz nötig. Aufruf: python tests/postfach_test.py

Mit POSTFACH_IMAP=host:port läuft derselbe Test gegen einen echten IMAP-Server mit den leeren Konten privat@example.org und info@example.org (Passwort pw).
"""
import asyncio
import base64
import imaplib
import os
import shutil
import sys
import tempfile
import time
from contextlib import contextmanager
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

tmp = Path(tempfile.mkdtemp(prefix="hud-pf-"))
shutil.copy2(ROOT / "server" / "hud" / "hud_server.py", tmp / "hud_server.py")
(tmp / "autoupdate.flag").write_text("0", encoding="ascii")
for k in [k for k in os.environ if k.startswith(("JARVIS_", "OPENJARVIS_"))]:
    os.environ.pop(k)
os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["JARVIS_HUD_PASSWORD"] = "geheimes-passwort-123"

P, I = "privat@example.org", "info@example.org"
ECHT = os.environ.get("POSTFACH_IMAP", "")
if ECHT:
    HOST, PORT = ECHT.split(":")[0], int(ECHT.split(":")[1])
    srv = None
else:
    srv = imap_server({P: "pw", I: "pw"})
    HOST, PORT = "127.0.0.1", srv.server_address[1]

os.chdir(tmp)
sys.path.insert(0, str(tmp))
import httpx  # noqa: E402
import hud_server as h  # noqa: E402

fehler, box = [], []
PNG = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==")


def check(ok, msg):
    print(("OK   " if ok else "FEHL ") + str(msg))
    if not ok:
        fehler.append(str(msg))


def imap_direkt(acc=None):  # ohne TLS zum Test-Server
    a = h._mail_acc(acc)
    m = imaplib.IMAP4(HOST, PORT, timeout=10)
    m.login(a["user"], a["password"])
    return m


@contextmanager
def smtp_direkt(a):
    class S:
        def send_message(self, msg, from_addr=None, to_addrs=None, **_):
            box.append({"von": from_addr, "an": to_addrs, "msg": msg, "roh": msg.as_bytes()})
    yield S()


def mail(betreff, von="Anna Beispiel <anna@example.com>", an=P, text="Hallo", tage=0.0, mid="", **kopf):
    m = EmailMessage()
    m["From"], m["To"], m["Subject"] = von, an, betreff
    m["Date"] = formatdate(time.time() - tage * 86400)
    m["Message-ID"] = mid or f"<{abs(hash(betreff))}@example.com>"
    for k, v in kopf.items():
        m[k.replace("_", "-")] = v
    m.set_content(text)
    return m


def ablegen(konto, ordner, m, flags=""):
    c = imap_direkt(konto)
    typ, d = c.append('"' + ordner + '"', flags or None, None, m.as_bytes())
    assert typ == "OK", d
    c.logout()


async def main():
    h._db_init()
    h._p3_init()
    h._notes_init()
    h._listen_init()
    h._meet_init()
    h._thoughts_init()
    h._as_init()
    h._imap = imap_direkt
    h._smtp_s_direkt = smtp_direkt
    s = h._secrets_load()
    s["mail_accounts"] = [
        {"id": "privat", "name": "Privat", "address": P, "password": "pw", "provider": "custom", "imap_host": HOST, "smtp_host": "x", "default": True, "signature": "Max Muster"},
        {"id": "info", "name": "Firma Info", "address": I, "password": "pw", "provider": "custom", "imap_host": HOST, "smtp_host": "x", "aliases": ["shop@example.org"]},
        {"id": "alt", "name": "Alt", "address": "alt@example.org", "password": "pw", "provider": "custom", "imap_host": HOST, "on": False}]
    h._secrets_save(s)
    if srv:
        for u in (P, I):
            for n, sp in (("Gesendet", "Sent"), ("Entw&APw-rfe", "Drafts"), ("Papierkorb", "Trash"), ("Spam", "Junk")):
                srv.ordner(u, n, sp)
        srv.ordner(P, "Projekte")
        srv.ordner(P, "Projekte/Haus")
    else:
        for k in ("privat", "info"):
            c = imap_direkt(k)
            for n in ("Gesendet", "Entw&APw-rfe", "Papierkorb", "Spam") + (("Projekte", "Projekte/Haus") if k == "privat" else ()):
                c.create('"' + n + '"')
            c.logout()

    bunt = mail("Prüfbericht Küche", text="Der Bericht aus Köln liegt bei.", tage=1, mid="<bunt@example.com>", Reply_To="Team <team@example.com>",
                List_Unsubscribe="<https://example.com/weg?x=1>, <mailto:weg@example.com?subject=Tschuess>")
    bunt.add_alternative('<html><body><p>Der <b>Bericht</b></p><img src="cid:logo1"><script>alert(1)</script><img src="https://tracker.example/x.gif"></body></html>', subtype="html")
    bunt.get_payload()[1].add_related(PNG, "image", "png", cid="<logo1>")
    bunt.add_attachment(b"%PDF-1.4 test", maintype="application", subtype="pdf", filename="Prüfbericht Ä.pdf")
    bunt.add_attachment(mail("Innere Mail"), filename=None)
    ablegen("privat", "INBOX", bunt)
    ablegen("privat", "INBOX", mail("Rechnung 42", von='"Muster, Max" <max@example.com>', tage=3), "(\\Seen)")
    ablegen("privat", "INBOX", mail("Alt aber später abgelegt", tage=30), "(\\Seen \\Flagged)")
    for i in range(60):
        ablegen("info", "INBOX", mail(f"Bestellung {i:02d}", an=f"shop@example.org, {I}", tage=2 + i / 100, mid=f"<b{i}@example.com>"), "(\\Seen)" if i % 2 else "")

    vorher = srv.verbindungen if srv else 0
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=h.app), base_url="http://hud", auth=("jarvis", "geheimes-passwort-123"), timeout=60) as c:
        async def g(p, **kw):
            r = await c.get("/j/postfach/" + p, params=kw)
            return r.json() if "json" in r.headers.get("content-type", "") else r

        async def po(p, **kw):
            r = await c.post("/j/postfach/" + p, json=kw)
            return r.json()

        # --- 1. Konten, Ordner, Zähler
        k = await g("konten")
        check([x["id"] for x in k["konten"]] == ["privat", "info"] and k["aus"] == ["alt@example.org"] and "pw" not in str(k).replace("pw", "", 0).split("password") and "password" not in str(k),
              "Konten ohne Passwort, ausgeschaltetes Konto genannt")
        z = await g("zaehler")
        check(z["neu"] == {"privat": 1, "info": 30} and not z["probleme"], f"Zähler je Konto: {z}")
        o = (await g("ordner", konto="privat"))["ordner"]
        check([x["art"] for x in o[:5]] == ["inbox", "drafts", "sent", "junk", "trash"] and o[1]["name"] == "Entwürfe", f"Ordner sortiert, Umlaute: {[x['kurz'] for x in o]}")
        haus = next(x for x in o if x["kurz"] == "Haus")
        check(o[0]["neu"] == 1 and o[0]["gesamt"] == 3 and haus["tiefe"] == 1, "Ordner mit Zählern und Tiefe")

        # --- 2. Listen
        li = await g("liste", konto="privat")
        check([x["subject"] for x in li["list"]] == ["Prüfbericht Küche", "Rechnung 42", "Alt aber später abgelegt"], f"nach Datum sortiert: {[x['subject'] for x in li['list']]}")
        a, b, alt = li["list"]
        check(a["clip"] and a["unread"] and not b["unread"] and not b["clip"] and alt["flagged"], "Anhang, ungelesen, markiert erkannt")
        check(b["from"] == "Muster, Max" and b["addr"] == "max@example.com", f"Name mit Komma: {b['from']}")
        al = await g("liste", konto="alle")
        check(al["total"] == 63 and len(al["list"]) == 50 and al["mehr"] and al["list"][0]["konto"] == "privat" and al["list"][1]["konto"] == "info", "Alle Konten gemischt")
        al2 = await g("liste", konto="alle", seite=1)
        ids = {(x["konto"], x["uid"]) for x in al["list"]} | {(x["konto"], x["uid"]) for x in al2["list"]}
        check(len(al2["list"]) == 13 and not al2["mehr"] and len(ids) == 63, "Seite 2 ohne Doppelte")
        check((await g("liste", konto="info", filter="ungelesen"))["total"] == 30, "Filter ungelesen")
        check((await g("liste", konto="privat", filter="markiert"))["total"] == 1, "Filter markiert")
        check([x["uid"] for x in (await g("liste", konto="privat", filter="anhang"))["list"]] == [a["uid"]], "Filter Anhang")
        for q, n in (("köln", 1), ("von:max", 1), ('betreff:"rechnung 42"', 1), ("küche köln", 1), ("küche gibtsnicht", 0), ("prüfbericht bericht", 1)):
            t = (await g("liste", konto="privat", q=q))["total"]
            check(t == n, f"Suche {q}: {t}")
        check((await g("liste", konto="alle", ordner="*", q="Bestellung 07"))["list"][0]["ordner"] == "Posteingang", "überall suchen")
        check("nicht" in (await g("liste", konto="privat", ordner="Gibtsnicht")).get("msg", ""), "unbekannter Ordner: verständliche Meldung")

        # --- 3. Lesen
        def ref(x):
            return {"konto": x["konto"], "uid": x["uid"], "ordner": x["raw"], "v": x["v"], "message_id": x["message_id"]}
        m = await g("mail", **ref(a))
        check("Köln" in m["text"] and "data:image/png;base64," in m["html"] and "cid:" not in m["html"], "Text und HTML mit eingebettetem Bild")
        check([x["name"] for x in m["anhaenge"]] == ["Prüfbericht Ä.pdf", "Innere Mail.eml"], f"Anhänge: {[x['name'] for x in m['anhaenge']]}")
        check(m["antwort_an"] == [{"name": "Team", "addr": "team@example.com"}] and m["abmelden"] == {"web": "https://example.com/weg?x=1", "mail": {"an": "weg@example.com", "betreff": "Tschuess", "text": "unsubscribe"}},
              "Antwort-an und Abbestellen")
        check((await g("liste", konto="privat"))["list"][0]["unread"], "Lesen allein ändert nichts im Postfach")
        r = await g("anhang", **ref(a), nr=m["anhaenge"][0]["nr"], inline=1)
        check(r.content == b"%PDF-1.4 test" and r.headers["content-type"] == "application/pdf" and r.headers["x-content-type-options"] == "nosniff", "PDF anzeigen")
        r = await g("anhang", **ref(a), nr=0, inline=1)
        check(r.headers["content-type"] == "application/octet-stream" and "attachment" in r.headers["content-disposition"], "Text/HTML wird nie als Seite ausgeliefert")
        r = await g("anhang", **ref(a), nr=-1)
        check(b"<bunt@example.com>" in r.content and ".eml" in r.headers["content-disposition"], "ganze Mail als .eml")

        # --- 4. Aktionen
        async def akt(aktion, xs, **kw):
            return await po("aktion", aktion=aktion, mails=xs, **kw)
        r = await akt("gelesen", [a])
        check(r["ok"] and not (await g("liste", konto="privat"))["list"][0]["unread"], f"gelesen: {r['msg']}")
        await akt("ungelesen", [a])
        await akt("entmarkieren", [alt])
        li = await g("liste", konto="privat")
        check(li["list"][0]["unread"] and not li["list"][2]["flagged"], "ungelesen, Markierung weg")
        i5 = (await g("liste", konto="info"))["list"][:5]
        r = await akt("papierkorb", [b, *i5])
        check(r["anzahl"] == 6 and len(r["zurueck"]) == 6 and (await g("liste", konto="alle"))["total"] == 57, f"6 Mails aus 2 Konten: {r['msg']}")
        check((await g("liste", konto="alle", ordner="@trash"))["total"] == 6, "gemeinsamer Papierkorb")
        r = await po("aktion", aktion="verschieben", mails=r["zurueck"])
        check(r["anzahl"] == 6 and (await g("liste", konto="alle"))["total"] == 63, f"Rückgängig: {r['msg']}")
        r = await akt("gelesen", [{**b, "v": "1"}])
        check(r["ok"], "alte UID: über die Message-ID gefunden")
        r = await akt("gelesen", [{**b, "v": "1", "message_id": ""}])
        check(not r["ok"] and "neu laden" in r["msg"], "alte UID ohne Message-ID: nichts anfassen")
        r = await akt("verschieben", [alt], ziel=haus["raw"])
        check(r["ok"] and (await g("liste", konto="privat", ordner=haus["raw"]))["total"] == 1, r["msg"])
        r = await akt("verschieben", (await g("liste", konto="privat", ordner=haus["raw"]))["list"], ziel="INBOX", ziel_konto="info")
        check(r["ok"] and (await g("liste", konto="info", q="später"))["total"] == 1 and (await g("liste", konto="privat", ordner="@trash"))["total"] == 1, f"in anderes Konto: {r['msg']}")
        r = await akt("archivieren", (await g("liste", konto="info", q="später"))["list"])
        check(r["ok"] and "Archiv" in r["msg"], f"Archiv wird angelegt: {r['msg']}")

        # --- 5. Endgültig löschen nur mit Ja und nur aus Papierkorb/Spam/Entwürfen
        pk = (await g("liste", konto="privat", ordner="@trash"))["list"]
        check("Ja" in (await akt("endgueltig", pk))["msg"], "ohne Ja wird nichts gelöscht")
        r = await akt("endgueltig", [a], bestaetigt=True)
        check(not r["ok"] and (await g("liste", konto="privat"))["total"] == 2, f"Posteingang geschützt: {r['msg']}")
        r = await akt("endgueltig", pk, bestaetigt=True)
        check(r["ok"] and (await g("liste", konto="privat", ordner="@trash"))["total"] == 0, r["msg"])

        # --- 6. Ordner verwalten
        r = await po("ordner", konto="privat", aktion="neu", name="Verträge")
        neu = r["raw"]
        check(r["ok"] and "Verträge" in r["msg"], r["msg"])
        check(not (await po("ordner", konto="privat", aktion="neu", name="verträge"))["ok"], "gleicher Name abgelehnt")
        r = await po("ordner", konto="privat", aktion="neu", name="Miete", unter=neu)
        check(r["ok"], r["msg"])
        check("Unterordner" in (await po("ordner", konto="privat", aktion="loeschen", ordner=neu, bestaetigt=True))["msg"], "Ordner mit Unterordnern bleibt")
        r = await po("ordner", konto="privat", aktion="umbenennen", ordner=r["raw"], name="Büro")
        check(r["ok"] and "Verträge/Büro" in r["msg"].replace(".", "/"), r["msg"])
        buero = r["raw"]
        await akt("verschieben", (await g("liste", konto="privat", q="Rechnung"))["list"], ziel=buero)
        check(not (await po("ordner", konto="privat", aktion="loeschen", ordner=buero))["ok"], "Ordner löschen nur mit Ja")
        r = await po("ordner", konto="privat", aktion="loeschen", ordner=buero, bestaetigt=True)
        check(r["ok"] and (await g("liste", konto="privat", ordner="@trash"))["total"] == 1, r["msg"])
        check("fester" in (await po("ordner", konto="privat", aktion="loeschen", ordner="@sent", bestaetigt=True))["msg"], "Gesendet lässt sich nicht löschen")
        r = await po("ordner", konto="privat", aktion="leeren", ordner="@trash", bestaetigt=True)
        check(r["ok"] and "1 Mail endgültig" in r["msg"], r["msg"])
        r = await po("ordner", konto="info", aktion="gelesen", ordner="INBOX")
        check(r["ok"] and (await g("zaehler"))["neu"]["info"] == 0, r["msg"])

        # --- 7. Entwurf mit Anhang, bearbeiten, senden
        att = {"name": "Foto Ü.png", "typ": "image/png", "daten": base64.b64encode(PNG).decode()}
        r = await po("entwurf", konto="privat", von=P, an="bob@example.com", bcc="geheim@example.com", betreff="Entwurf 1", text="Teil 1", anhaenge=[att])
        en = (await g("liste", konto="privat", ordner="@drafts"))["list"]
        check(r["ok"] and len(en) == 1 and en[0]["clip"], r["msg"])
        e = await g("mail", **ref(en[0]))
        check(e["bcc"][0]["addr"] == "geheim@example.com" and e["text"] == "Teil 1" and e["anhaenge"][0]["name"] == "Foto Ü.png", f"Entwurf vollständig, keine doppelte Signatur: {e['text']!r}")
        q = {**ref(en[0]), "raw": en[0]["raw"]}
        r = await po("entwurf", konto="privat", von=P, an="bob@example.com", betreff="Entwurf 2", text="Teil 2", entwurf=q, anhaenge_von={**q, "nrs": [e["anhaenge"][0]["nr"]]})
        en = (await g("liste", konto="privat", ordner="@drafts"))["list"]
        check([x["subject"] for x in en] == ["Entwurf 2"], "alter Entwurf ersetzt")
        e = await g("mail", **ref(en[0]))
        q = {**ref(en[0]), "raw": en[0]["raw"]}
        r = await po("senden", konto="privat", von=P, an="Bob <bob@example.com>", cc="c@example.com", bcc="geheim@example.com", betreff="Fertig", text="Grüße\n\nMax Muster",
                     entwurf=q, anhaenge_von={**q, "nrs": [e["anhaenge"][0]["nr"]]})
        check(r["ok"] and box[-1]["an"] == ["bob@example.com", "c@example.com", "geheim@example.com"], f"gesendet: {r['msg']}")
        ms = box[-1]["msg"]
        check([x.get_filename() for x in ms.iter_attachments()] == ["Foto Ü.png"] and ms.get_body(("html",)) is not None and "Grüße" in ms.get_body(("plain",)).get_content(),
              "Anhang + Mail-Design zusammen")
        check((await g("liste", konto="privat", ordner="@drafts"))["total"] == 0 and (await g("liste", konto="privat", ordner="@sent"))["total"] == 1, "Entwurf weg, Kopie in Gesendet")

        # --- 8. Antworten (beantwortet auch außerhalb des Posteingangs) und weiterleiten
        await akt("verschieben", [a], ziel=haus["raw"])
        x = (await g("liste", konto="privat", ordner=haus["raw"]))["list"][0]
        r = await po("senden", konto="info", von="shop@example.org", an="team@example.com", betreff="Re: Prüfbericht\r\nBcc: boese@example.com", text="Danke", in_reply_to=x["message_id"],
                     original={"konto": "privat", "raw": haus["raw"]})
        ms = box[-1]["msg"]
        check(r["ok"] and ms["From"].endswith("shop@example.org") and ms["In-Reply-To"] == "<bunt@example.com>" and box[-1]["an"] == ["team@example.com"], f"Antwort über Alias, Kopfzeilen sicher: {r}")
        check((await g("liste", konto="privat", ordner=haus["raw"]))["list"][0]["answered"], "Original im anderen Ordner als beantwortet markiert")
        r = await po("senden", konto="privat", von=P, an="bob@example.com", betreff="WG: x", text="", anhaenge_von={**ref(x), "raw": x["raw"], "nrs": [m["anhaenge"][0]["nr"]], "original": True})
        check(r["ok"] and [y.get_filename() for y in box[-1]["msg"].iter_attachments()] == ["Prüfbericht Ä.pdf", "Originalmail.eml"], "weitergeleitet mit Anhängen")
        n = len(box)
        r = await po("senden", konto="privat", von=P, an="keine-adresse", betreff="x", text="x")
        check(not r["ok"] and len(box) == n, f"falsche Adresse: {r['msg']}")
        r = await po("senden", konto="privat", von=P, an="b@example.com", betreff="x", text="x", anhaenge=[{"name": "gross", "daten": base64.b64encode(b"x" * (26 * 1024 * 1024)).decode()}])
        check(not r["ok"] and "25 MB" in r["msg"] and len(box) == n, "zu große Anhänge abgelehnt")
        h._mail_send_sync("bob@example.com", "Alt", "Text", konto="privat")
        check("Max Muster" in box[-1]["msg"].get_body(("plain",)).get_content(), "andere Wege hängen die Signatur weiter an")

        # --- 9. Kontakte, Regel, falsches Passwort
        h._mail_meta_put(h._mail_acc("privat"), {"message_id": "<k1>", "addr": "anna@example.com", "from": "Anna Beispiel"})
        check((await g("kontakte", q="ann"))["list"] == [{"addr": "anna@example.com", "name": "Anna Beispiel"}], "Vorschläge")
        r = await po("regel", aktion="neu", absender="anna@example.com", ziel="Projekte")
        check(r["ok"] and "Projekte" in r["msg"], r["msg"])
        ablegen("privat", "INBOX", mail("Neu da"))
        s = h._secrets_load()
        s["mail_accounts"][1]["password"] = "falsch"
        h._secrets_save(s)
        al = await g("liste", konto="alle")
        check(al["list"] and al["probleme"] and al["probleme"][0]["konto"] == "info", f"ein kaputtes Konto stört die anderen nicht: {al['probleme']}")
        s["mail_accounts"][1]["password"] = "pw"
        h._secrets_save(s)
        check((await c.get("http://hud/j/postfach/konten", auth=("x", "y"))).status_code == 401, "ohne Passwort kein Zugriff")

    # --- 10. Sprache
    async def sag(t):
        return await h.phase2_intent(t, "testgeraet") or {}
    for t, soll in (("Öffne das Postfach", {"ordner": ""}), ("Jarvis, öffne bitte mein Mailpostfach", {"ordner": ""}), ("Zeig mir das Postfach Firma Info", {"ordner": "", "konto": "info"}),
                    ("Öffne das Postfach von info@example.org", {"ordner": "", "konto": "info"}), ("Zeig die gesendeten Mails", {"ordner": "@sent"}),
                    ("Öffne den Papierkorb vom Postfach Privat", {"ordner": "@trash", "konto": "privat"}), ("Neue Mail", None), ("Öffne eine neue Mail", {"neu": True})):
        r = await sag(t)
        check(r.get("postfach") == soll, f"„{t}“ -> {r.get('postfach')} {r.get('say', '')}")
    for t in ("Zeig den Papierkorb", "Lies meine Mails", "Wie ist das Wetter"):
        check("postfach" not in await sag(t), f"„{t}“ öffnet kein Postfach")
    r = await sag("Leg einen Mailordner Urlaub an")
    check("Urlaub" in r.get("say", "") and "angelegt" in r.get("say", ""), f"Ordner per Sprache: {r.get('say')}")
    r = await sag("Leere den Papierkorb im Postfach Privat")
    check("?" in r.get("say", "") and "Privat".lower() in r.get("say", "").lower() or "privat@example.org" in r.get("say", ""), f"fragt vorher: {r.get('say')}")
    r = await h.tool_run("mail_postfach_zeigen", {"konto": "info", "suche": "Rechnung"}, {"dev": "t", "origin": "test"})
    check(r.get("_client", {}).get("postfach", {}).get("suche") == "Rechnung", f"Werkzeug öffnet das Fenster: {r}")
    if srv:
        n = srv.verbindungen - vorher
        check(n < 25, f"Verbindungen werden wiederverwendet: {n}")


asyncio.run(main())
h._pf_pool_raeumen(True)
print()
print("ALLES OK" if not fehler else f"{len(fehler)} FEHLER: " + "; ".join(fehler))
os.chdir(ROOT)
shutil.rmtree(tmp, ignore_errors=True)
os._exit(1 if fehler else 0)
