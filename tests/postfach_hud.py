"""Startet das HUD mit zwei nachgebauten Postfächern voller Beispiel-Mails (für tests/postfach_fenster_test.js). Aufruf: py postfach_hud.py HUD-Ordner Port"""
import base64
import imaplib
import os
import sys
import time
from contextlib import contextmanager
from email.message import EmailMessage
from email.utils import formatdate
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fake_imap import imap_server  # noqa: E402

os.chdir(sys.argv[1])
sys.path.insert(0, sys.argv[1])
import hud_server as h  # noqa: E402
import uvicorn  # noqa: E402

P, I = "max@example.org", "info@example.com"
srv = imap_server({P: "pw", I: "pw"})
box = []
PNG = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==")


def imap_direkt(acc=None):
    a = h._mail_acc(acc)
    m = imaplib.IMAP4("127.0.0.1", srv.server_address[1], timeout=10)
    m.login(a["user"], a["password"])
    return m


@contextmanager
def smtp_direkt(a):
    class S:
        def send_message(self, msg, from_addr=None, to_addrs=None, **_):
            box.append({"von": from_addr, "an": to_addrs, "betreff": str(msg["Subject"]), "text": msg.get_body(("plain",)).get_content(),
                        "anhaenge": [x.get_filename() for x in msg.iter_attachments()], "bezug": str(msg["In-Reply-To"] or "")})
    yield S()


def mail(user, ordner, betreff, von, text, stunden=0.0, flags=(), html="", an="", anh=(), **kopf):
    m = EmailMessage()
    m["From"], m["To"], m["Subject"] = von, an or user, betreff
    m["Date"] = formatdate(time.time() - stunden * 3600)
    m["Message-ID"] = f"<{abs(hash((user, betreff, stunden)))}@example.net>"
    for k, v in kopf.items():
        m[k.replace("_", "-")] = v
    m.set_content(text)
    if html:
        m.add_alternative(html, subtype="html")
    for name, typ, daten in anh:
        m.add_attachment(daten, maintype=typ.split("/")[0], subtype=typ.split("/")[1], filename=name)
    srv.box[user][ordner].add(m.as_bytes(), flags)


for u in (P, I):
    for n, sp in (("Gesendet", "Sent"), ("Entw&APw-rfe", "Drafts"), ("Papierkorb", "Trash"), ("Spam", "Junk"), ("Archiv", "Archive")):
        srv.ordner(u, n, sp)
for n in ("Rechnungen", "Projekte", "Projekte/Garten", "Reisen"):
    srv.ordner(P, n)
srv.ordner(I, "Kunden")
S = ("\\Seen",)
mail(P, "INBOX", "Treffen am Donnerstag?", "Anna Beispiel <anna@example.net>",
     "Hallo Max,\n\nhast du am Donnerstag um 18 Uhr Zeit? Der Plan liegt hier: https://example.net/plan\n\nLiebe Grüße\nAnna\n\n> Am Montag schrieb Max:\n> Wann passt es dir?", 0.4, an=f"{P}, Ben Muster <ben@example.net>")
mail(P, "INBOX", "Angebot für das Gartenhaus", "Holzbau Muster <angebot@example.net>", "Guten Tag,\n\nanbei das Angebot.", 3,
     html='<html><head><style>.k{background:#f4efe6;padding:18px;font-family:Georgia,serif}h1{color:#7a4a12;font-size:22px}</style></head><body><div class="k"><h1>Ihr Angebot</h1><p>Guten Tag,</p>'
          '<p>anbei das Angebot für Ihr <b>Gartenhaus</b>. Alle Preise gelten bis Ende Januar.</p><table width="100%" cellpadding="6"><tr bgcolor="#e9dfcb"><td>Gartenhaus 3 x 4 m</td><td align="right">2.480 €</td></tr>'
          '<tr><td>Aufbau</td><td align="right">390 €</td></tr></table><p><a href="https://boese.example/klick">www.example.net</a></p><img src="https://bilder.example.net/logo.png" width="60" height="20" alt="">'
          '<script>document.title="HACK";parent.HACK=1</script><img src="x" onerror="parent.HACK=2"></div></body></html>',
     anh=(("Angebot 2041.pdf", "application/pdf", b"%PDF-1.4 " + b"x" * 184000), ("Skizze.png", "image/png", PNG)))
mail(I, "INBOX", "Frage zu meiner Bestellung", "Chris Kundig <chris@example.net>", "Hallo,\n\nwann kommt mein Paket an?\n\nDanke\nChris", 5, ("\\Flagged",))
mail(I, "INBOX", "Neuigkeiten im Dezember", "Newsletter <news@example.net>", "Unsere Themen in diesem Monat.", 9, S, List_Unsubscribe="<https://example.net/abmelden>")
mail(P, "INBOX", "Deine Stromrechnung", "Stadtwerke <service@example.net>", "Deine Rechnung ist da.", 26, S, anh=(("Rechnung.pdf", "application/pdf", b"%PDF-1.4"),))
mail(P, "INBOX", "Fotos vom Wochenende <b>neu</b>", "Ben Muster <ben@example.net>", "Schau mal rein!", 30, (*S, "\\Answered"))
for i in range(70):
    mail(I, "INBOX", f"Bestellung {4100 - i} eingegangen", "Shop <shop@example.net>", f"Neue Bestellung {4100 - i}.", 48 + i * 5, S)
mail(P, "Entw&APw-rfe", "Reiseplan", P, "Hallo Ben,\n\nhier der Plan", 20, S, an="Ben Muster <ben@example.net>")
mail(P, "Gesendet", "Re: Termin", P, "Passt.", 50, S, an="Anna Beispiel <anna@example.net>")
mail(P, "Papierkorb", "Alte Werbung", "Werbung <w@example.net>", "Kauf mich", 90, S)

h._imap, h._smtp_s_direkt = imap_direkt, smtp_direkt
s = h._secrets_load()
s["mail_accounts"] = [
    {"id": "privat", "name": "Privat", "address": P, "password": "pw", "provider": "custom", "imap_host": "x", "smtp_host": "x", "default": True, "signature": "Max Muster", "color": "#4fc3f7", "watch": False},
    {"id": "firma", "name": "Firma", "address": I, "password": "pw", "provider": "custom", "imap_host": "x", "smtp_host": "x", "color": "#ffb74d", "signature": "Firma Muster\nTel. 0123", "watch": False}]
h._secrets_save(s)


@h.app.get("/j/test-gesendet")
async def gesendet():
    return h.JSONResponse(box)


for r in [r for r in h.app.router.routes if getattr(r, "path", "") == "/j/test-gesendet"]:
    h.app.router.routes.remove(r)
    h.app.router.routes.insert(0, r)
uvicorn.run(h.app, host="127.0.0.1", port=int(sys.argv[2]), log_level="warning")
