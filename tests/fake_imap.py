"""Kleiner IMAP-Server für die Tests (Teil von IMAP4rev1 + MOVE, UIDPLUS, SORT, SPECIAL-USE). Alles im Speicher, ohne TLS.

srv = imap_server({"anna@example.org": "pw"})
srv.box["anna@example.org"]["INBOX"].add(b"From: ...")   Ordner anlegen: srv.ordner(user, "Rechnungen", special="")
"""
import datetime
import email
import email.header
import email.utils
import re
import socketserver
import threading


class Ordner:
    _v = 1000

    def __init__(self, special=""):
        Ordner._v += 1
        self.v, self.next, self.special, self.mails = Ordner._v, 1, special, {}

    def add(self, roh: bytes, flags=()):
        uid, self.next = self.next, self.next + 1
        self.mails[uid] = [re.sub(rb"\r?\n", b"\r\n", roh), set(flags)]
        return uid


def _kopf(roh, name):
    v = email.message_from_bytes(roh).get(name)
    try:
        return str(email.header.make_header(email.header.decode_header(v or "")))
    except Exception:
        return str(v or "")


def _text(roh):
    out = []
    for p in email.message_from_bytes(roh).walk():
        if not p.is_multipart() and p.get_content_maintype() == "text":
            out.append((p.get_payload(decode=True) or b"").decode(p.get_content_charset() or "utf-8", "replace"))
    return "\n".join(out)


def _tokens(s: bytes) -> list:
    """Zerlegt eine Befehlszeile (Zeichenketten in "…", Klammern bleiben zusammen, Literale sind schon ersetzt)."""
    out, i = [], 0
    while i < len(s):
        c = s[i:i + 1]
        if c == b" ":
            i += 1
        elif c == b'"':
            j, buf = i + 1, b""
            while s[j:j + 1] != b'"':
                if s[j:j + 1] == b"\\":
                    j += 1
                buf += s[j:j + 1]
                j += 1
            out.append(buf)
            i = j + 1
        elif c == b"(":
            tiefe, j = 0, i
            while True:
                tiefe += {b"(": 1, b")": -1}.get(s[j:j + 1], 0)
                j += 1
                if not tiefe:
                    break
            out.append(s[i:j])
            i = j
        else:
            j = i
            while j < len(s) and s[j:j + 1] != b" ":
                j += 1
            out.append(s[i:j])
            i = j
    return out


class _Handler(socketserver.StreamRequestHandler):
    CAPS = b"IMAP4rev1 UIDPLUS MOVE SORT SPECIAL-USE"

    def w(self, b):
        self.wfile.write(b + b"\r\n")

    def satz(self, s):
        o, out = self.o, []
        alle = sorted(o.mails)
        for t in s.decode().split(","):
            a, _, b = t.partition(":")
            hi = max(alle or [0])
            x = hi if a == "*" else int(a)
            y = x if not b else hi if b == "*" else int(b)
            out += [u for u in alle if min(x, y) <= u <= max(x, y)]
        return sorted(set(out))

    def suche(self, t):
        ids, i = sorted(self.o.mails), 0
        while i < len(t):
            k = t[i].upper().decode()
            m = self.o.mails
            if k in ("UNSEEN", "SEEN", "FLAGGED", "ANSWERED", "DELETED"):
                f = {"UNSEEN": "\\Seen"}.get(k, "\\" + k.capitalize())
                ids = [u for u in ids if (f in m[u][1]) != (k == "UNSEEN")]
            elif k == "CHARSET":
                i += 1
            elif k in ("FROM", "TO", "SUBJECT", "TEXT"):
                i += 1
                q = t[i].decode("utf-8").lower()
                ids = [u for u in ids if q in ((" ".join(_kopf(m[u][0], h) for h in ("From", "To", "Subject")) + _text(m[u][0]))
                                               if k == "TEXT" else _kopf(m[u][0], k)).lower()]
            elif k == "SINCE":
                i += 1
                ab = datetime.datetime.strptime(t[i].decode(), "%d-%b-%Y").date()
                ids = [u for u in ids if email.utils.parsedate_to_datetime(_kopf(m[u][0], "Date")).date() >= ab]
            elif k == "HEADER":
                h, q = t[i + 1].decode(), t[i + 2].decode().lower()
                i += 2
                ids = [u for u in ids if q in _kopf(m[u][0], h).lower()]
            elif k != "ALL":
                raise ValueError(k)
            i += 1
        return ids

    def handle(self):
        srv, self.o, self.name = self.server, None, ""
        user = None
        srv.verbindungen += 1
        self.w(b"* OK fake")
        while True:
            z = self.rfile.readline()
            if not z:
                return
            z = z.rstrip(b"\r\n")
            while True:  # Literale einlesen
                mm = re.search(rb"\{(\d+)\}$", z)
                if not mm:
                    break
                self.w(b"+ weiter")
                lit = self.rfile.read(int(mm.group(1)))
                rest = self.rfile.readline().rstrip(b"\r\n")
                srv.lit.append(lit)
                z = z[:mm.start()] + b"~LIT%d~" % (len(srv.lit) - 1) + rest
            teile = z.split(b" ", 2)
            tag, bef = teile[0], teile[1].upper().decode()
            arg = [srv.lit[int(x[4:-1])] if re.fullmatch(rb"~LIT\d+~", x) else x for x in _tokens(teile[2] if len(teile) > 2 else b"")]
            uid = bef == "UID"
            if uid:
                bef = arg.pop(0).upper().decode()
            srv.log.append((bef, arg))
            with srv.sperre:
                try:
                    if bef == "CAPABILITY":
                        self.w(b"* CAPABILITY " + self.CAPS)
                    elif bef == "LOGIN":
                        u, p = arg[0].decode(), arg[1].decode()
                        if srv.users.get(u) != p:
                            self.w(tag + b" NO [AUTHENTICATIONFAILED] Anmeldung falsch")
                            continue
                        user = u
                    elif bef == "LOGOUT":
                        self.w(b"* BYE tschuess")
                        self.w(tag + b" OK")
                        return
                    elif bef not in ("NOOP", "SUBSCRIBE", "CHECK"):
                        fehler = self.befehl(srv.box[user], bef, arg, uid)
                        if fehler:
                            self.w(tag + b" NO " + fehler)
                            continue
                    self.w(tag + b" OK fertig")
                except (KeyError, ValueError, IndexError) as exc:
                    self.w(tag + b" BAD " + repr(exc).encode("ascii", "replace"))

    def befehl(self, box, bef, a, uid):
        if bef == "LIST":
            for n, o in box.items():
                self.w(b"* LIST (\\HasNoChildren" + (b" \\" + o.special.encode() if o.special else b"") + b') "/" "' + n.encode() + b'"')
        elif bef in ("SELECT", "EXAMINE"):
            n = a[0].decode()
            if n not in box:
                return b"[NONEXISTENT] gibt es nicht"
            self.o, self.name = box[n], n
            self.w(b"* %d EXISTS" % len(self.o.mails))
            self.w(b"* OK [UIDVALIDITY %d] gueltig" % self.o.v)
        elif bef == "STATUS":
            o = box[a[0].decode()]
            self.w(b'* STATUS "' + a[0] + b'" (MESSAGES %d UNSEEN %d)' % (len(o.mails), sum("\\Seen" not in x[1] for x in o.mails.values())))
        elif bef == "CREATE":
            if a[0].decode() in box:
                return b"[ALREADYEXISTS] exists"
            box[a[0].decode()] = Ordner()
        elif bef == "DELETE":
            del box[a[0].decode()]
        elif bef == "RENAME":
            box[a[1].decode()] = box.pop(a[0].decode())
        elif bef == "APPEND":
            fl = re.findall(r"\\\w+", a[1].decode()) if a[1].startswith(b"(") else []
            box[a[0].decode()].add(a[-1], fl)
        elif bef == "EXPUNGE":
            for u in self.satz(a[0]) if uid else sorted(self.o.mails):
                if "\\Deleted" in self.o.mails[u][1]:
                    del self.o.mails[u]
        elif bef == "SEARCH":
            self.w(b"* SEARCH " + b" ".join(b"%d" % u for u in self.suche(a)))
        elif bef == "SORT":
            ids = self.suche(a[2:])
            ids.sort(key=lambda u: email.utils.parsedate_to_datetime(_kopf(self.o.mails[u][0], "Date")).timestamp(), reverse=b"REVERSE" in a[0])
            self.w(b"* SORT " + b" ".join(b"%d" % u for u in ids))
        elif bef == "STORE":
            fl = set(re.findall(r"\\\w+", a[2].decode()))
            for u in self.satz(a[0]):
                self.o.mails[u][1] = self.o.mails[u][1] | fl if a[1].startswith(b"+") else self.o.mails[u][1] - fl
        elif bef in ("COPY", "MOVE"):
            ziel = box.get(a[1].decode())
            if ziel is None:
                return b"[TRYCREATE] gibt es nicht"
            for u in self.satz(a[0]):
                ziel.add(*self.o.mails[u])
                if bef == "MOVE":
                    del self.o.mails[u]
        elif bef == "FETCH":
            for i, u in enumerate(self.satz(a[0]), 1):
                roh, fl = self.o.mails[u]
                f = re.search(rb"HEADER\.FIELDS \(([^)]*)\)", a[1])
                if f:
                    namen = {x.lower() for x in f.group(1).split()}
                    kopf = roh.split(b"\r\n\r\n", 1)[0]
                    zeilen = re.split(rb"\r\n(?![ \t])", kopf)
                    daten = b"\r\n".join(x for x in zeilen if x.split(b":")[0].lower() in namen) + b"\r\n\r\n"
                    was = b"BODY[HEADER.FIELDS (" + f.group(1) + b")]"
                else:
                    daten, was = roh, b"BODY[]"
                self.w(b"* %d FETCH (UID %d RFC822.SIZE %d " % (i, u, len(roh)) + was + b" {%d}" % len(daten))
                self.wfile.write(daten)
                self.w(b" FLAGS (" + " ".join(sorted(fl)).encode() + b"))")  # FLAGS absichtlich erst hinter dem Literal
        else:
            raise ValueError(bef)
        return None


class _Server(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True

    def ordner(self, user, name, special=""):
        self.box[user][name] = Ordner(special)
        return self.box[user][name]


def imap_server(users: dict) -> _Server:
    s = _Server(("127.0.0.1", 0), _Handler)
    s.users, s.lit, s.log, s.verbindungen, s.sperre = users, [], [], 0, threading.RLock()
    s.box = {u: {"INBOX": Ordner()} for u in users}
    threading.Thread(target=s.serve_forever, daemon=True).start()
    return s
