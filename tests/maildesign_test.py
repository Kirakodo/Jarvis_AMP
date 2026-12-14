"""Versandkonto (z. B. STRATO) + Mail-Designer: alle Mails laufen über das Versandkonto, Absender-Regel (eigene Domain bleibt,
sonst Versandadresse + Antwort-an), 5 Design-Vorlagen als HTML-Mail (mit Text-Fassung), Design je Konto, eigene Designs,
Sprache ohne Fenster, Senden nur mit Versandkonto, Passwort nie im HUD.

Zwei nachgebaute SMTP-Server auf diesem Rechner, kein Netz nötig. Aufruf: python tests/maildesign_test.py
"""
import asyncio
import base64
import email
import email.policy
import os
import shutil
import socketserver
import sys
import tempfile
import threading
from contextlib import contextmanager
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

ROOT = Path(__file__).resolve().parent.parent
tmp = Path(tempfile.mkdtemp(prefix="hud-mdes-"))
shutil.copy2(ROOT / "server" / "hud" / "hud_server.py", tmp / "hud_server.py")
(tmp / "autoupdate.flag").write_text("0", encoding="ascii")
for k in [k for k in os.environ if k.startswith(("JARVIS_", "OPENJARVIS_"))]:
    os.environ.pop(k)
os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["JARVIS_HUD_PASSWORD"] = "geheimes-passwort-123"

V_USER, V_PW = "noreply@devsven.de", "Strato-Pässwort!1"


class FakeSMTP(socketserver.StreamRequestHandler):
    """Kleiner SMTP-Server: EHLO, AUTH PLAIN/LOGIN, MAIL, RCPT, DATA. Speichert jede Mail in server.box."""

    def w(self, s):
        self.wfile.write((s + "\r\n").encode())

    def handle(self):
        box, users = self.server.box, self.server.users
        self.w("220 fake ESMTP")
        user, mail_from, rcpt = None, None, []
        while True:
            line = self.rfile.readline()
            if not line:
                return
            cmd = line.decode("utf-8", "replace").strip()
            up = cmd.upper()
            if up.startswith(("EHLO", "HELO")):
                self.wfile.write(b"250-fake\r\n250-AUTH PLAIN LOGIN\r\n250 8BITMIME\r\n")
            elif up.startswith("AUTH PLAIN"):
                parts = cmd.split(" ", 2)
                raw = parts[2] if len(parts) > 2 else (self.w("334 ") or self.rfile.readline().decode().strip())
                _, u, p = base64.b64decode(raw).decode("utf-8").split("\0")
                if users.get(u) == p:
                    user = u
                    self.w("235 ok")
                else:
                    self.w("535 5.7.8 Authentication failed")
            elif up.startswith("AUTH LOGIN"):
                self.w("334 VXNlcm5hbWU6")
                u = base64.b64decode(self.rfile.readline().strip()).decode()
                self.w("334 UGFzc3dvcmQ6")
                p = base64.b64decode(self.rfile.readline().strip()).decode()
                if users.get(u) == p:
                    user = u
                    self.w("235 ok")
                else:
                    self.w("535 5.7.8 Authentication failed")
            elif up.startswith("MAIL FROM"):
                if not user:
                    self.w("530 auth required")
                    continue
                mail_from, rcpt = cmd.split(":", 1)[1].strip().split()[0].strip("<>"), []
                self.w("250 ok")
            elif up.startswith("RCPT TO"):
                rcpt.append(cmd.split(":", 1)[1].strip().split()[0].strip("<>"))
                self.w("250 ok")
            elif up == "DATA":
                self.w("354 go")
                data = b""
                while True:
                    ln = self.rfile.readline()
                    if ln in (b".\r\n", b".\n", b""):
                        break
                    data += ln[1:] if ln.startswith(b"..") else ln
                box.append({"user": user, "from": mail_from, "rcpt": rcpt, "msg": email.message_from_bytes(data, policy=email.policy.default)})
                self.w("250 queued")
            elif up in ("RSET", "NOOP"):
                self.w("250 ok")
            elif up == "QUIT":
                self.w("221 bye")
                return
            else:
                self.w("502 nope")


def smtp_server(users):
    s = socketserver.ThreadingTCPServer(("127.0.0.1", 0), FakeSMTP)
    s.daemon_threads = True
    s.box, s.users = [], users
    threading.Thread(target=s.serve_forever, daemon=True).start()
    return s


direkt = smtp_server({"sven@gmail.com": "gpw", "info@devsven.de": "ipw"})   # "Postfächer" (direkter Weg)
strato = smtp_server({V_USER: V_PW})                                         # Versandkonto

os.chdir(tmp)
sys.path.insert(0, str(tmp))
import httpx  # noqa: E402
import hud_server as h  # noqa: E402

fehler = []


def check(ok, msg):
    print(("OK   " if ok else "FEHL ") + str(msg))
    if not ok:
        fehler.append(str(msg))


@contextmanager
def fake_direkt(a):  # direkter Weg ohne TLS zum Test-Server
    import smtplib
    s = smtplib.SMTP("127.0.0.1", direkt.server_address[1], timeout=10)
    s.ehlo()
    s.login(a["user"], a["password"])
    try:
        yield s
    finally:
        s.quit()


def last(box):
    return box[-1] if box else {"msg": email.message_from_string(""), "from": "", "rcpt": [], "user": ""}


def html_of(m):
    p = m.get_body(("html",))
    return p.get_content() if p else ""


def text_of(m):
    p = m.get_body(("plain",))
    return p.get_content() if p else ""


async def main():
    h._db_init()
    h._p3_init()
    h._notes_init()
    h._listen_init()
    h._meet_init()
    h._thoughts_init()
    h._as_init()
    h._smtp_s_direkt = fake_direkt
    dev = "testgeraet"
    s = h._secrets_load()
    s["mail_accounts"] = [
        {"id": "gmail", "name": "Gmail", "address": "sven@gmail.com", "password": "gpw", "provider": "gmail", "save_sent": False, "default": True},
        {"id": "info", "name": "DevSven Info", "address": "info@devsven.de", "password": "ipw", "provider": "strato", "save_sent": False,
         "aliases": ["contact@devsven.de"], "sender_name": "DevSven"},
    ]
    h._secrets_save(s)

    # --- 1. Ohne Versandkonto, ohne Design: wie bisher direkt, reiner Text
    check(not h.md_state()["standard_gewaehlt"] and h._md_std_id() == "jarvis-nacht", "Standard ohne Wahl: Jarvis Nacht")
    h._mail_send_sync("anna@example.org", "Hallo", "Text eins", konto="gmail")
    m = last(direkt.box)
    check(m["user"] == "sven@gmail.com" and "#4fc3f7" in html_of(m["msg"]), f"ohne Versandkonto direkt, im Standard-Design: {m['user']}")
    h.md_choose("keins")
    h._mail_send_sync("anna@example.org", "Hallo", "Text eins", konto="gmail")
    check(last(direkt.box)["msg"].get_content_type() == "text/plain", "„keins“ -> reiner Text")

    # --- 2. Die 5 Vorschläge
    st = h.md_state()
    names = [d["name"] for d in st["designs"]]
    check(len(st["designs"]) == 5 and names == ["Jarvis Nacht", "Klar & Hell", "DevSven Banner", "Briefpapier", "Modern Akzent"], f"5 Vorlagen: {names}")
    evil = "Hallo <script>alert(1)</script> & **fett**\n\n- eins\n- zwei https://devsven.de/a?b=1&c=2\n\n> zitiert\n\nGruß\n-- \nSven\nsupport@devsven.de"
    for d in st["designs"]:
        x = h.md_render(d, evil, {"absender": "Sven <x>", "betreff": "Betreff \"1\""})
        ok = ("<script>" not in x and "&lt;script&gt;" in x and "<strong>fett</strong>" in x and "<ul" in x and "<blockquote" in x
              and 'href="https://devsven.de/a?b=1&amp;c=2"' in x and "mailto:support@devsven.de" in x and ("Sven &lt;x&gt;" in x or "{absender}" not in d["titel"] + d["untertitel"]) and "<x>" not in x)
        check(ok, f"Design {d['name']}: HTML sicher, Listen/Links/Zitat/Signatur ({len(x)} Zeichen)")
    check("Georgia" in h.md_render(h._md_find("Briefpapier"), "x"), "Briefpapier nutzt Serifenschrift")

    # --- 3. Versandkonto einrichten (über die Schnittstelle), Passwort nie zurück
    tr = httpx.ASGITransport(app=h.app, client=("127.0.0.1", 0))
    async with httpx.AsyncClient(transport=tr, base_url="http://127.0.0.1") as cl:
        hd = {"Authorization": "Basic " + base64.b64encode(b"jarvis:geheimes-passwort-123").decode()}
        r = await cl.post("/j/maildesign", json={"aktion": "versand_speichern", "versand": {"address": V_USER, "password": "falsch", "host": "127.0.0.1",
                                                                                            "port": strato.server_address[1], "sec": "keine", "sender_name": "DevSven"}}, headers=hd)
        j = r.json()
        check(r.status_code == 200 and j["versand"]["password_set"] and "password" not in j["versand"], f"Versandkonto gespeichert, Passwort nicht zurück: {r.status_code}")
        r = await cl.post("/j/maildesign", json={"aktion": "versand_testen"}, headers=hd)
        check(r.status_code == 400 and "abgelehnt" in r.json().get("fehler", ""), f"falsches Passwort -> klare Meldung: {r.json().get('fehler')}")
        r = await cl.post("/j/maildesign", json={"aktion": "versand_speichern", "versand": {"password": V_PW}}, headers=hd)
        r = await cl.post("/j/maildesign", json={"aktion": "versand_testen", "an": "sven@gmail.com"}, headers=hd)
        check(r.status_code == 200 and last(strato.box)["rcpt"] == ["sven@gmail.com"], f"Test-Mail übers Versandkonto: {r.json().get('meldung')}")
        r = await cl.get("/j/maildesign", headers=hd)
        check(r.status_code == 200 and V_PW not in r.text and r.json()["versand"]["bereit"], "GET zeigt kein Passwort, Versand bereit")
        r = await cl.post("/j/maildesign", json={"aktion": "versand_speichern", "versand": {"host": "smtp.strato.de", "sec": "keine"}}, headers=hd)
        r2 = await cl.post("/j/maildesign", json={"aktion": "versand_testen"}, headers=hd)
        check(r2.status_code == 400 and "localhost" in r2.json().get("fehler", ""), f"ohne Verschlüsselung nur lokal: {r2.json().get('fehler')}")
        await cl.post("/j/maildesign", json={"aktion": "versand_speichern", "versand": {"host": "127.0.0.1"}}, headers=hd)

        # Vorschau + eigenes Design über die Schnittstelle
        r = await cl.post("/j/maildesign", json={"aktion": "vorschau", "id": "modern-akzent", "design": {"farben": {"akzent": "#00ff00"}}}, headers=hd)
        check(r.status_code == 200 and "#00ff00" in r.json()["html"], "Vorschau mit geänderter Farbe (ohne Speichern)")
        r = await cl.post("/j/maildesign", json={"aktion": "speichern", "id": "neu", "von": "devsven-banner", "design": {"name": "Rechnung", "fuss": "Steuer-Nr. 123"}}, headers=hd)
        j = r.json()
        check(r.status_code == 200 and j["id"] == "rechnung" and j["design"]["layout"] == "banner" and j["design"]["fuss"] == "Steuer-Nr. 123",
              f"eigenes Design aus Vorlage: {j.get('id')}")
        r = await cl.post("/j/maildesign", json={"aktion": "speichern", "id": "rechnung", "design": {"logo": "javascript:alert(1)", "knopf_link": "javascript:x", "knopf_text": "Los"}}, headers=hd)
        check(r.json()["design"]["logo"] == "" and r.json()["design"]["knopf_link"] == "", "Logo/Knopf nur mit https-Link")
        r = await cl.post("/j/maildesign", json={"aktion": "loeschen", "id": "klar-hell"}, headers=hd)
        check(r.status_code == 400, "Vorlage löschen geht nicht (nur zurücksetzen)")

    # --- 4. Alle Mails über das Versandkonto, Absender-Regel
    n = len(direkt.box)
    h._mail_send_sync("anna@example.org", "Von Gmail", "Text zwei", konto="gmail")
    m = last(strato.box)
    check(len(direkt.box) == n and m["user"] == V_USER, "Gmail-Mail ging übers Versandkonto, nicht direkt")
    check(m["from"] == V_USER and V_USER in m["msg"]["From"] and "sven@gmail.com" in str(m["msg"]["Reply-To"]),
          f"fremde Domain: Absender = Versandadresse, Antwort-an = Gmail ({m['msg']['From']} / {m['msg']['Reply-To']})")
    h._mail_send_sync("kunde@example.org", "Von info", "Text drei", von="contact@devsven.de")
    m = last(strato.box)
    check(m["from"] == "contact@devsven.de" and "contact@devsven.de" in m["msg"]["From"] and not m["msg"]["Reply-To"],
          f"eigene Domain (Alias) bleibt Absender: {m['msg']['From']}")
    h.mv_save({"von": "versand"})
    h._mail_send_sync("kunde@example.org", "Immer", "Text", konto="info")
    check(last(strato.box)["from"] == V_USER, "Regel „immer Versandadresse“")
    h.mv_save({"von": "auto"})

    # --- 5. Design per Sprache wählen -> HTML-Mail mit Text-Fassung
    r = await h.phase2_intent("Nimm das Maildesign Briefpapier", dev)
    check(r and r.get("handled") and h._md_std_id() == "briefpapier", f"„Nimm das Maildesign Briefpapier“: {r and r.get('say')}")
    h._mail_send_sync("anna@example.org", "Mit Design", "Hallo Anna,\n\n**Wichtig:** alles gut.\n\nGruß Sven", konto="gmail")
    m = last(strato.box)["msg"]
    check(m.get_content_type() == "multipart/alternative" and "Georgia" in html_of(m) and "<strong>Wichtig:</strong>" in html_of(m)
          and "**Wichtig:**" in text_of(m), f"HTML im Design + Text-Fassung: {m.get_content_type()}")
    r = await h.phase2_intent("Maildesign 3 für info@devsven.de", dev)
    r2 = await h.tool_run("mail_design_waehlen", {"design": "3", "konto": "info@devsven.de"}, {"dev": dev, "origin": "test"})
    check(not r2.get("fehler") and h._md_for_konto("info")["id"] == "devsven-banner" and h._md_for_konto("gmail")["id"] == "briefpapier",
          f"Design je Konto (Nummer 3 = Banner): {r2.get('meldung')}")
    h._mail_send_sync("kunde@example.org", "Banner", "Hallo", konto="info")
    check("DevSven" in html_of(last(strato.box)["msg"]) and "#14213d" in html_of(last(strato.box)["msg"]), "info@ schickt im Banner mit Absender-Namen")
    r = await h.tool_run("mail_design_aendern", {"design": "Briefpapier", "farbe": "grün", "fusszeile": "Gesendet aus Berlin"}, {"dev": dev, "origin": "test"})
    d = h._md_find("Briefpapier")
    check(d["farben"]["akzent"] == "#2e7d32" and d["fuss"] == "Gesendet aus Berlin" and d["geaendert"], f"Design per Sprache ändern: {r.get('meldung')}")
    r = await h.tool_run("mail_design_aendern", {"design": "Briefpapier", "farbe": "quietschbunt"}, {"dev": dev, "origin": "test"})
    check("kenne ich nicht" in r.get("fehler", ""), "unbekannte Farbe -> Rückmeldung")
    h.md_delete("briefpapier")
    check(not h._md_find("Briefpapier")["geaendert"], "Vorlage zurückgesetzt")
    r = await h.tool_run("mail_design_waehlen", {"design": "keins", "konto": "gmail"}, {"dev": dev, "origin": "test"})
    h._mail_send_sync("anna@example.org", "Ohne", "Nur Text bitte", konto="gmail")
    check(last(strato.box)["msg"].get_content_type() == "text/plain", "Konto auf „nur Text“")
    h.mv_save({"nur_text": True})
    h._mail_send_sync("kunde@example.org", "Schalter", "Hallo", konto="info")
    check(last(strato.box)["msg"].get_content_type() == "text/plain", "Schalter „Nur reiner Text“ schaltet Designs ab")
    h.mv_save({"nur_text": False})
    r = await h.tool_run("mail_design_test", {"an": "sven@gmail.com", "design": "Jarvis Nacht"}, {"dev": dev, "origin": "test"})
    check(r.get("_needs_ok"), "Test-Mail per Sprache fragt vorher nach")
    r = await h.tool_run("mail_design_test", {"an": "sven@gmail.com", "design": "Jarvis Nacht"}, {"dev": dev, "origin": "test"}, confirmed=True)
    check("#4fc3f7" in html_of(last(strato.box)["msg"]), f"Test-Mail im gewünschten Design: {r.get('meldung')}")

    # Weiterleiten-Pfad (Mail mit Anhang) bleibt ohne Design, geht aber übers Versandkonto
    msg = h._mail_build(h._mail_acc("gmail"), "sven@gmail.com", ["x@example.org"], "WG: Test", "Notiz")
    msg.add_attachment(b"raw", maintype="application", subtype="octet-stream", filename="original.eml")
    with h._smtp_s(h._mail_acc("gmail")) as smtp:
        smtp.send_message(msg, from_addr="sender-wird-ersetzt@gmail.com", to_addrs=["x@example.org"])
    m = last(strato.box)
    check(m["user"] == V_USER and m["msg"].get_content_type() == "multipart/mixed", "Mail mit Anhang: übers Versandkonto, ohne Design")

    # --- 6. Sprache: Versandkonto, Designer öffnen
    r = await h.phase2_intent("Öffne den Mail-Designer", dev)
    check(r and r.get("maildesign", {}).get("tab") == "designs", f"„Öffne den Mail-Designer“ -> Fenster: {r}")
    r = await h.phase2_intent("Welche Maildesigns gibt es?", dev)
    check(r and "Modern Akzent" in r.get("say", ""), f"Designs per Sprache: {r and r.get('say')}")
    r = await h.phase2_intent("Versandkonto aus", dev)
    check(not h._mv_ready() and r and "aus" in r.get("say", ""), f"„Versandkonto aus“: {r and r.get('say')}")
    n = len(direkt.box)
    h._mail_send_sync("anna@example.org", "Wieder direkt", "Text", konto="gmail")
    check(len(direkt.box) == n + 1, "Versandkonto aus -> wieder direkt")
    r = await h.phase2_intent("Versandkonto an", dev)
    check(h._mv_ready(), f"„Versandkonto an“: {r and r.get('say')}")
    r = await h.phase2_intent("Ist das Versandkonto aktiv?", dev)
    check(r and V_USER in r.get("say", ""), f"Status: {r and r.get('say')}")

    # --- 7. Nur Versandkonto, kein Postfach: Senden geht trotzdem
    s = h._secrets_load()
    s["mail_accounts"] = []
    h._secrets_save(s)
    check(h._gmail_ready(), "ohne Postfach: Jarvis kann senden (Versandkonto)")
    r = h._mail_send_sync("anna@example.org", "Nur Versand", "Hallo")
    m = last(strato.box)
    check(r["von"] == V_USER and m["from"] == V_USER and "DevSven" in m["msg"]["From"], f"Senden nur mit Versandkonto: {m['msg']['From']}")
    log = h.md_state()["log"]
    check(log and log[0]["weg"] == "versand" and "an" in log[0] and "text" not in log[0], "Versand-Protokoll ohne Inhalt")

    direkt.shutdown()
    strato.shutdown()
    print()
    print("FEHLER:" if fehler else "Alles OK", *fehler, sep="\n  ")
    sys.exit(1 if fehler else 0)


asyncio.run(main())
