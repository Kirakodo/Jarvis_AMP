"""Google Kontakte, Routen, Orte, YouTube und Google Drive: Sprache, Werkzeuge, Kostenbremse, Losfahr-Hinweis, Lernen.
Google, Home Assistant und die KI sind nachgebaut, kein Netz nötig.
Aufruf: python tests/google_dienste_test.py
"""
import asyncio
import datetime as dt
import json
import os
import shutil
import sys
import tempfile
import time
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

ROOT = Path(__file__).resolve().parent.parent
tmp = Path(tempfile.mkdtemp(prefix="hud-gx-"))
shutil.copy2(ROOT / "server" / "hud" / "hud_server.py", tmp / "hud_server.py")
(tmp / "autoupdate.flag").write_text("0", encoding="ascii")
for k in [k for k in os.environ if k.startswith(("JARVIS_", "OPENJARVIS_"))]:
    os.environ.pop(k)
os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["JARVIS_HUD_PASSWORD"] = "geheimes-passwort-123"
os.chdir(tmp)
sys.path.insert(0, str(tmp))
import httpx  # noqa: E402
import hud_server as h  # noqa: E402

fehler: list[str] = []
st = {"modus": "ok", "maps": "ok", "rufe": [], "maps_n": 0, "dauer": 1800, "drossel": 0}
heute = dt.date.today()
geb = heute + dt.timedelta(days=3)
P = "people/"
kontakte = [
    {"resourceName": P + "c1", "etag": "e1", "names": [{"displayName": "Petra Müller"}], "phoneNumbers": [{"value": "030 111", "type": "home"}, {"value": "0170 2223334", "type": "mobile"}],
     "emailAddresses": [{"value": "petra@example.org"}], "birthdays": [{"date": {"year": 1960, "month": geb.month, "day": geb.day}}]},
    {"resourceName": P + "c2", "etag": "e2", "names": [{"displayName": "Thomas Maier"}], "nicknames": [{"value": "Tommi"}], "phoneNumbers": [{"value": "+49 151 555", "canonicalForm": "+49151555"}],
     "emailAddresses": [{"value": "thomas@example.org"}], "organizations": [{"name": "Beispiel GmbH"}], "addresses": [{"formattedValue": "Teststraße 5\n14467 Potsdam"}]},
    {"resourceName": P + "c3", "etag": "e3", "names": [{"displayName": "Anna Schmidt"}], "emailAddresses": [{"value": "a@example.org"}, {"value": "anna@example.org"}]},
    {"resourceName": P + "c4", "etag": "e4", "names": [{"displayName": "Jan Koch"}], "phoneNumbers": [{"value": "0151 1"}]},
    {"resourceName": P + "c5", "etag": "e5", "names": [{"displayName": "Jan Vogel"}], "phoneNumbers": [{"value": "0151 2"}]},
]
playlists = {"PL1": ["Musik", ["vid00000001"]]}
dateien = {"o1": {"id": "o1", "name": "Privat", "mimeType": "application/vnd.google-apps.folder"},
           "d1": {"id": "d1", "name": "Mietvertrag.txt", "mimeType": "text/plain", "text": "Die Kaltmiete beträgt 640 Euro."},
           "d2": {"id": "d2", "name": "Einkauf", "mimeType": "application/vnd.google-apps.document", "text": "Milch und Brot"},
           "d3": {"id": "d3", "name": "Urlaub.jpg", "mimeType": "image/jpeg", "text": "bild"},
           "d4": {"id": "d4", "name": "Geheim.txt", "mimeType": "text/plain", "text": "nicht lernen", "parents": ["o1"]}}
aenderungen: list[dict] = []


def check(ok, msg):
    print(("OK   " if ok else "FEHL ") + str(msg)[:600])
    if not ok:
        fehler.append(str(msg)[:300])


def fdatei(f):
    return {"size": str(len(f.get("text", ""))), "modifiedTime": "2026-12-01T10:00:00Z", "webViewLink": "https://drive.google.com/x/" + f["id"], "ownedByMe": True, **{k: v for k, v in f.items() if k != "text"}}


def google(q: httpx.Request) -> httpx.Response:
    J = lambda d, c=200: httpx.Response(c, json=d)  # noqa: E731
    host, pfad, p = q.url.host, q.url.path, dict(q.url.params)
    st["rufe"].append((q.method, host + pfad, p))
    b = json.loads(q.content) if q.content[:1] == b"{" else {}
    if host in ("routes.googleapis.com", "places.googleapis.com"):
        st["maps_n"] += 1
        assert q.headers["x-goog-api-key"] == "schluessel" and q.headers["x-goog-fieldmask"]
        if st["maps"] == "aus":
            return J({"error": {"message": "Routes API has not been used in project", "details": [{"reason": "SERVICE_DISABLED"}]}}, 403)
        if st["maps"] == "geld":
            return J({"error": {"message": "This API method requires billing to be enabled."}}, 403)
        st["body"] = b
        if host.startswith("routes"):
            return J({"routes": [{"duration": f"{st['dauer']}s", "staticDuration": f"{st['dauer'] - 300}s", "distanceMeters": 28400, "description": "A115"}]})
        return J({"places": [{"displayName": {"text": "Adler-Apotheke"}, "formattedAddress": "Markt 1, 14467 Potsdam", "location": {"latitude": 52.41, "longitude": 13.06}, "googleMapsUri": "https://maps.google.com/?cid=1",
                              "currentOpeningHours": {"openNow": True, "weekdayDescriptions": [f"{t}: 08:00–18:00 Uhr" for t in "Montag Dienstag Mittwoch Donnerstag Freitag Samstag Sonntag".split()]},
                              "nationalPhoneNumber": "0331 123"}]})
    assert q.headers["authorization"] == "Bearer tok"
    if st["drossel"]:
        st["drossel"] -= 1
        return J({"error": {"message": "Rate"}}, 429)
    if st["modus"] == "api":
        return J({"error": {"message": "has not been used in project 1", "details": [{"reason": "SERVICE_DISABLED"}]}}, 403)
    if st["modus"] == "scope":
        return J({"error": {"message": "Request had insufficient authentication scopes."}}, 403)
    if st["modus"] == "voll":
        return J({"error": {"errors": [{"reason": "quotaExceeded"}]}}, 403)
    if host == "people.googleapis.com":
        if pfad.endswith("connections"):
            a = int(p.get("pageToken") or 0)
            return J({"connections": kontakte[a:a + 3], **({"nextPageToken": str(a + 3)} if len(kontakte) > a + 3 else {})})
        if q.method == "POST":
            n = b["names"][0]
            kontakte.append({"resourceName": P + "neu", "etag": "n", **b, "names": [{"displayName": (n.get("givenName", "") + " " + n.get("familyName", "")).strip()}]})
            return J(kontakte[-1])
        k = next(k for k in kontakte if k["resourceName"] == pfad.removeprefix("/v1/").split(":")[0])
        if q.method == "PATCH":
            assert b.pop("etag") == k["etag"] and set(p["updatePersonFields"].split(",")) == set(b)
            k.update(b)
        return J(k)
    if "/youtube/v3/" in pfad:
        was = pfad.split("/v3/")[1]
        if was == "subscriptions":
            return J({"items": [{"snippet": {"title": t, "resourceId": {"channelId": c}}} for t, c in (("Technik Kanal", "UCtech"), ("Leerer Kanal", "UCleer"))]})
        if was == "playlists":
            if q.method == "POST":
                playlists["PLneu"] = [b["snippet"]["title"], []]
                return J({"id": "PLneu"})
            return J({"items": [{"id": k, "snippet": {"title": v[0]}, "contentDetails": {"itemCount": len(v[1])}} for k, v in playlists.items()]})
        if was == "search":
            return J({"items": [{"id": {"videoId": "suchvid0001"}, "snippet": {"title": "Lied &amp; Text", "channelTitle": "Band"}}]})
        if was == "playlistItems":
            if q.method == "POST":
                playlists[b["snippet"]["playlistId"]][1].append(b["snippet"]["resourceId"]["videoId"])
                return J({"id": "x"})
            if q.method == "DELETE":
                li, vid = p["id"].split(":")
                playlists[li][1].remove(vid)
                return httpx.Response(204)
            pid = p["playlistId"]
            if pid == "UUleer":
                return J({"error": {"code": 404, "message": "playlistNotFound"}}, 404)
            if pid == "UUtech":
                jetzt = dt.datetime.now(dt.timezone.utc)
                return J({"items": [{"id": "a", "snippet": {"title": t}, "contentDetails": {"videoId": v, "videoPublishedAt": (jetzt - dt.timedelta(days=d)).strftime("%Y-%m-%dT%H:%M:%SZ")}}
                                    for t, v, d in (("Neues Video", "neuvid00001", 0.5), ("Altes Video", "altvid00001", 40))]})
            return J({"items": [{"id": f"{pid}:{v}", "snippet": {"title": "Titel " + v}, "contentDetails": {"videoId": v}} for v in playlists[pid][1]]})
        return httpx.Response(204)
    was = pfad.split("/drive/v3/")[1]
    if was == "about":
        return J({"user": {}})
    if was == "changes/startPageToken":
        return J({"startPageToken": "1"})
    if was == "changes":
        c, aenderungen[:] = list(aenderungen), []
        return J({"changes": c, "newStartPageToken": str(int(p["pageToken"]) + 1)})
    if was == "files":
        treffer = [f for f in dateien.values() if "contains" not in p["q"] or p["q"].split("'")[1].lower() in f["name"].lower()]
        return J({"files": [fdatei(f) for f in treffer]})
    f = dateien.get(was.split("/")[1])
    if not f:
        return J({"error": {"code": 404}}, 404)
    if was.endswith("/export"):
        import io
        import zipfile
        z = io.BytesIO()
        with zipfile.ZipFile(z, "w") as a:
            a.writestr("word/document.xml", '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body><w:p><w:r><w:t>' + f["text"] + "</w:t></w:r></w:p></w:body></w:document>")
        return httpx.Response(200, content=z.getvalue())
    return httpx.Response(200, content=f["text"].encode()) if p.get("alt") == "media" else J(fdatei(f))


async def main():
    for f in ("_db_init", "_p3_init", "_notes_init", "_listen_init", "_meet_init", "_thoughts_init", "_as_init", "_agk_init", "_gd_init"):
        getattr(h, f)()
    h._nf_loop = asyncio.get_running_loop()
    normal = httpx.AsyncClient
    httpx.AsyncClient = lambda **kw: normal(transport=httpx.MockTransport(google), **{k: v for k, v in kw.items() if k != "transport"})
    schlaf = asyncio.sleep
    pushs, geoeffnet, termine = [], [], []

    async def token():
        return "tok"

    async def push(text, title="Jarvis", level="info", force=False, url="", kind="", actions=None):
        pushs.append((text, actions))
        return True, "ok"

    async def ha_states(force=False):
        return [{"entity_id": "zone.home", "attributes": {"latitude": 52.40, "longitude": 13.05}}]

    async def kalender(a, b):
        return [e for e in termine if a.isoformat() <= e["start"] <= b.isoformat()], []
    echt_emit = h.emit
    h.emit = lambda typ, data=None, *a, **k: geoeffnet.append(data) if typ == "open-url" else echt_emit(typ, data, *a, **k)
    h.push, h.ha_states, h._ha_ready, h.calendar_range = push, ha_states, lambda s=None: True, kalender
    vorher = []

    async def alt(text, dev):
        vorher.append(text)
        return None
    h._gx_prev_phase2 = alt

    async def sag(t, dev="handy-1"):
        return ((await h.phase2_intent(t, dev)) or {}).get("say") or ""

    async def tu(werkzeug, **a):
        return await h.TOOLS[werkzeug]["fn"](a, {"dev": "handy-1"})

    # ================= Noch nichts eingerichtet: jede Antwort sagt, was zu tun ist =================
    for t in ("Ruf Mama an", "Neue Videos von meinen Abos", "Wann muss ich los?"):
        r = await sag(t)
        check("1." in r and "Zugangsdaten" in r or "kein Termin" in r, f"nicht eingerichtet: {t} -> {r}")
    check("Zugangsdaten" in (await tu("orte_suchen", suche="Apotheke")).get("fehler", ""), "Orte ohne Schlüssel")
    for t in ("Wo ist die nächste Apotheke?", "Wie lange brauche ich nach Potsdam?", "Nummer von Thomas"):
        check(await sag(t) == "", f"ohne Zugang geht die Frage an die KI wie bisher: {t}")
    h._google_token = token
    h._secrets_save({**h._secrets_load(), "gcal_refresh_token": "r1"})
    for modus, wort in (("api", "Aktivieren"), ("scope", "Haken"), ("voll", "Tageslimit")):
        st["modus"] = modus
        h._gk["t"] = 0
        r = await sag("Ruf Mama an")
        check(wort in r, f"Google antwortet „{modus}“: {r}")
    st["modus"] = "ok"
    h._gtok.update(scope="https://www.googleapis.com/auth/calendar.events", token="tok", exp=time.time() + 999)
    s = await h.gx_stand(True)
    check(not s["kontakte"]["ok"] and "Haken" in s["youtube"]["text"] and "Schlüssel" in s["routen"]["text"], f"Stand mit alter Anmeldung: {s['kontakte']['text']}")
    h._gtok["scope"] = h.GOOGLE_SCOPE
    s = await h.gx_stand(True)
    check(all(s[k]["ok"] for k in h.GX), f"Stand nach neuer Anmeldung: {s}")

    # ================= Kontakte =================
    h.asyncio.sleep = lambda s, *a: schlaf(0)
    st["drossel"] = 2
    check(len(await h.gk_alle(True)) == 5, "alle Seiten gelesen, auch wenn Google bremst")
    h.asyncio.sleep = schlaf
    r = await sag("Ruf Mama an")
    check("Mama ist Petra" in r and not geoeffnet, f"unbekannt: fragt nach: {r}")
    r = await sag("Mama ist Petra Müller")
    check("Gemerkt" in r, r)
    r = await sag("Jarvis, ruf bitte Mama an")
    check(geoeffnet[-1:] == [{"dev": "handy-1", "url": "tel:01702223334", "why": "google"}] and "Petra Müller" in r, f"Handynummer zuerst: {r} {geoeffnet}")
    r = await sag("Ruf Thomas Meier an", "pc-1")
    check(pushs and pushs[-1][1] == [{"l": "Anrufen", "url": "tel:+49151555"}] and "Handy" in r, f"am PC aufs Handy, Meier/Maier: {r} {pushs}")
    r = await sag("Ruf Jan an")
    check("Jan Koch" in r and "Jan Vogel" in r, f"zwei passen: {r}")
    vorher.clear()
    nicht = ["Ruf mich an", "Ruf mich in 20 Minuten an", "Ruf die Daten an", "Erinnere mich morgen Mama anrufen", "Ich muss noch Mama anrufen", "Ruf mich an wenn die Waschmaschine fertig ist",
             "Setz Zahnarzt anrufen auf die Liste", "Wo ist mein Schlüssel?", "Wie lange dauert der Film?", "Wann ist der nächste Termin?", "Mein Mann ist krank", "Wie lange hat das Fenster offen gestanden?",
             "Wann hat die Bahn Verspätung?", "Zeig mir neue Mails", "Neue Folgen von meinen Serien", "Was steht in meinem OneDrive?", "Mach Musik an", "Wo ist der nächste Termin?"]
    for t in nicht:
        r = await sag(t)
        check(r == "" and vorher[-1:] == [t], f"bleibt beim bisherigen Weg: {t} {r}")
    r = await sag("Wie weit bist du?")   # keine Entfernung, sondern der eigene Stand: nicht an Google, und ohne laufende Arbeit eine ehrliche Antwort
    check(vorher[-1:] == ["Wie weit bist du?"] and "arbeite ich an nichts" in r, f"„Wie weit bist du?“ fragt nach Jarvis, nicht nach einer Strecke: {r}")
    check("0170 2223334" in await sag("Wie ist die Nummer von Mama?") and "thomas@" in await sag("Mailadresse von Tommi"), "Nummer und Mail nachschlagen")
    r = await sag("Wer hat bald Geburtstag?")
    check("Petra Müller" in r and f"{geb.year - 1960}" in r, f"Geburtstage: {r}")
    check("niemand" in await sag("Wer hat heute Geburtstag?") and geb.strftime("%d.%m.") in await sag("Wann hat Mama Geburtstag?"), "heute / bestimmte Person")
    check(await sag("Wann hat Mama Geburtstag?", "discord") == "", "über Discord keine Kontakte")
    r = await tu("kontakt_whatsapp", name="Mama", text="Bin gleich da & bringe Kuchen")
    check(geoeffnet[-1]["url"] == "https://wa.me/491702223334?text=Bin%20gleich%20da%20%26%20bringe%20Kuchen", f"WhatsApp: {geoeffnet[-1]}")
    r = await tu("kontakt_anlegen", name="Lisa Neu", telefon="0160 9", geburtstag="29.02.1992")
    check("Lisa Neu" in r["ergebnis"] and "gibt es schon" in (await tu("kontakt_anlegen", name="lisa neu")).get("fehler", ""), f"anlegen, nicht doppelt: {r}")
    await tu("kontakt_aendern", name="Mama", telefon="0171 5")
    check([x["value"] for x in kontakte[0]["phoneNumbers"]] == ["030 111", "0170 2223334", "0171 5"], "ergänzen: vorhandene Nummern bleiben")
    check("gibt es nicht" in (await tu("kontakt_aendern", name="Mama", geburtstag="31.02.1960")).get("fehler", ""), "falsches Datum")
    mails = []

    async def alt_run(name, args, ctx, confirmed=False):
        mails.append(args["an"])
        return {"ok": 1}
    echt_run, h._gx_prev_tool_run = h._gx_prev_tool_run, alt_run
    await h.tool_run("mail_senden", {"an": "Thomas, x@y.de", "betreff": "b"}, {"dev": "handy-1"})
    check(mails == ["thomas@example.org, x@y.de"], f"Mail an Thomas: Adresse steht schon vor der Rückfrage fest: {mails}")
    r = await h.tool_run("mail_senden", {"an": "Anna"}, {"dev": "handy-1"})
    r2 = await h.tool_run("mail_senden", {"an": "Unbekannt"}, {"dev": "handy-1"})
    check("mehrere" in r["fehler"] and "finde ich nicht" in r2["fehler"] and len(mails) == 1, f"mehrdeutig oder unbekannt: nichts geht raus: {r} {r2}")
    h._gx_prev_tool_run = echt_run
    h.gk_lernen(await h.gk_alle())
    h.gk_lernen(await h.gk_alle())
    wissen = [x["text"] for x in h._q("SELECT text FROM facts WHERE source='Google Kontakte'")]
    check(sum("Thomas Maier" in x for x in wissen) == 1 and not any("0170" in x or "@" in x or "Teststraße" in x for x in wissen), f"Gehirn: ohne Nummern, nicht doppelt: {wissen}")

    # ================= Routen und Orte =================
    h._secrets_save({**h._secrets_load(), "gm_key": "schluessel"})
    r = await sag("Wie lange brauche ich nach Potsdam?")
    check("30 Minuten" in r and "28,4" in r and "5 Minuten länger" in r and st["body"]["origin"]["location"]["latLng"]["latitude"] == 52.40, f"Route: {r}")
    r = await sag("Wie lange brauche ich mit dem Rad zu Thomas Maier?")
    check(st["body"]["travelMode"] == "BICYCLE" and "routingPreference" not in st["body"] and "Teststraße" in st["body"]["destination"]["address"], f"Kontakt als Ziel, Rad: {st['body']}")
    r = await sag("Wann muss ich los?")
    check("kein Termin" in r, f"kein Termin: {r}")
    jetzt = dt.datetime.now(h._tz())
    ev = lambda t, m, ort: {"title": t, "start": (jetzt + dt.timedelta(minutes=m)).isoformat(), "end": "", "location": ort, "allday": False}  # noqa: E731
    termine[:] = [ev("Teams", 30, "https://teams.microsoft.com/x"), ev("Zahnarzt", 180, "Markt 3, Potsdam"), ev("Werkstatt", 400, "Halle 1")]
    r = await sag("Wann muss ich los?")
    los = jetzt + dt.timedelta(minutes=180 - 40)
    check("Zahnarzt" in r and los.strftime("%H:%M") in r and st["body"].get("departureTime"), f"Onlinetermin zählt nicht, 30 Minuten Fahrt + 10 Reserve: {r}")
    check("Werkstatt" in await sag("Wann muss ich zur Werkstatt los?"), "bestimmter Termin")
    pushs.clear()
    n = st["maps_n"]
    await h._gm_los_einmal()
    await h._gm_los_einmal()
    check(not pushs and st["maps_n"] - n <= 2, "zu früh: keine Meldung, nicht ständig neu gefragt")
    termine[:] = [ev("Zahnarzt", 50, "Markt 3, Potsdam")]
    for _ in range(4):
        await h._gm_los_einmal()
    check(len(pushs) == 1 and "losfahren" in pushs[0][0] and "Zahnarzt" in pushs[0][0] and "google.com/maps" in pushs[0][1][0]["url"], f"genau eine Meldung zum Losfahren: {pushs}")
    h._secrets_save({**h._secrets_load(), "gm_los": "0"})
    termine[:] = [ev("Friseur", 45, "Markt 4")]
    await h._gm_los_einmal()
    check(len(pushs) == 1, "ausgeschaltet: keine Meldung")
    r = await sag("Wo ist die nächste offene Apotheke?")
    check("Adler-Apotheke" in r and "Jetzt offen" in r and "0331 123" in r and st["body"].get("openNow") and st["body"]["rankPreference"] == "DISTANCE", f"Apotheke: {r}")
    check("18:00" in await sag("Wie lange hat die Adler-Apotheke heute offen?"), "Öffnungszeit")
    check(not h._q("SELECT 1 FROM facts WHERE text LIKE '%Adler-Apotheke%'"), "Orte kommen nicht ins Gehirn")
    for modus, wort in (("aus", "Aktivieren"), ("geld", "Rechnungskonto")):
        st["maps"] = modus
        r = await sag("Wie lange brauche ich nach Berlin?")
        check(wort in r and not (await h.gx_stand())["routen"]["ok"], f"Maps {modus}: {r}")
    st["maps"] = "ok"
    h._kv_set("gm_zahl", {"monat": h._gm_monat(), "orte": 950, "routen": 1})
    n = st["maps_n"]
    r = await sag("Wo ist die nächste offene Apotheke?")
    check("nichts kostet" in r and st["maps_n"] == n, f"Kostenbremse: kein Aufruf mehr: {r}")
    check("30 Minuten" in await sag("Wie lange brauche ich nach Berlin?"), "Routen zählen getrennt")
    h._kv_set("gm_zahl", {"monat": "2020-01", "orte": 950})
    check("Adler" in await sag("Wo ist die nächste offene Apotheke?") and h._gm_zahl("orte") == 1, "neuer Monat zählt neu")

    # ================= YouTube =================
    r = await sag("Gibt es neue Videos von meinen Abos?")
    check("Neues Video" in r and "Altes" not in r and not any("youtube/v3/search" in x[1] for x in st["rufe"]), f"neue Videos ohne teure Suche, leerer Kanal stört nicht: {r}")
    check(len((await tu("yt_neu", kanal="Technik"))["videos"]) == 2, "ein Kanal")
    check("Musik (1)" in await sag("Zeig mir meine YouTube-Playlists"), "Playlists")
    r = await tu("yt_hinzufuegen", video="Band Lied", playlist="Musik")
    check(playlists["PL1"][1] == ["vid00000001", "suchvid0001"] and "Lied & Text" in r["ergebnis"], f"hinzufügen: {r}")
    r = await tu("yt_hinzufuegen", video="https://youtu.be/suchvid0001", playlist="Musik")
    check("schon in" in r["ergebnis"] and len(playlists["PL1"][1]) == 2, "nicht doppelt")
    check("nicht" in (await tu("yt_hinzufuegen", video="https://youtu.be/suchvid0001", playlist="Sport")).get("fehler", ""), "fehlende Playlist wird gesagt")
    await tu("yt_hinzufuegen", video="https://youtu.be/suchvid0001", playlist="Sport", neu="ja")
    check(playlists.get("PLneu") == ["Sport", ["suchvid0001"]], "neue Playlist")
    await tu("yt_entfernen", video="https://youtu.be/vid00000001", playlist="Musik")
    check(playlists["PL1"][1] == ["suchvid0001"] and h.TOOLS["yt_entfernen"]["risk"] == "kritisch", "entfernen")
    check(h._yt_id("Bohemian11x") == "Bohemian11x" and not h._yt_id("Weihnachten"), "Titel wird nicht für eine Video-ID gehalten")
    await h._gx_lernen()
    check(h._q("SELECT 1 FROM facts WHERE text LIKE '%Technik Kanal%'"), "Abos im Gehirn")

    # ================= Google Drive =================
    async def fertig(fid, limit=0):
        for _ in range(200):
            x = h._q("SELECT status FROM files WHERE id=?", (fid,), one=True)
            if not x or x["status"] != "verarbeite":
                return
            await schlaf(0.05)
    h._od_wait_file = fertig
    h._secrets_save({**h._secrets_load(), "gd_skip": "Privat"})
    r = await h.gd_sync()
    da = {x["name"]: x for x in h._q("SELECT name, origin, id FROM files WHERE origin='gdrive'")}
    check(set(da) == {"Mietvertrag.txt", "Einkauf.docx"}, f"Dokumente gelernt, Foto und ausgelassener Ordner nicht: {r} {set(da)} {h._gd_state}")
    check((await h.gd_sync()).get("gelernt") == 0, "zweiter Lauf lernt nichts doppelt")
    dateien["d1"]["text"] = "Die Kaltmiete beträgt 700 Euro."
    aenderungen.append({"fileId": "d1", "file": {**fdatei(dateien["d1"]), "modifiedTime": "2026-12-20T10:00:00Z"}})
    r = await h.gd_sync()
    n = h._q("SELECT id FROM files WHERE name='Mietvertrag.txt'")
    check(r["gelernt"] == 1 and len(n) == 1 and n[0]["id"] != da["Mietvertrag.txt"]["id"], f"geänderte Datei ersetzt die alte Fassung: {r} {n}")
    r = await tu("drive_suchen", suche="miet'")
    check("fehler" not in r, f"Apostroph in der Suche: {r}")
    r = await tu("drive_suchen", suche="mietvertrag")
    r2 = await tu("drive_lesen", id=r["treffer"][0]["id"])
    check(r["treffer"][0]["im_gedaechtnis"] and "700 Euro" in r2.get("text", ""), f"suchen und lesen: {r2}")
    check("nicht" in (await tu("drive_lesen", id="gibtsnicht"))["fehler"], "unbekannte Datei")
    check("2 Dokumente" in await sag("Wie ist der Stand von Google Drive?"), await sag("Wie ist der Stand von Google Drive?"))

    aenderungen.append({"fileId": "d2", "removed": True})
    await h.gd_sync()
    check(h._q("SELECT 1 FROM files WHERE name='Einkauf.docx'"), "in Drive gelöscht: Jarvis vergisst das Gelernte nicht")

    # ================= Werkzeuge und Oberfläche =================
    for b in ("kontakte", "wege", "ytube", "gdrive"):
        r = await h.TOOLS["werkzeuge_bereich"]["fn"]({"bereich": b}, {"dev": "handy-1"})
        check("fehler" not in r, f"Bereich {b}")
    html = (ROOT / "server" / "hud" / "index.html").read_text(encoding="utf-8")
    for f in ("gm_key", "gm_zuhause", "gm_puffer", "gm_los", "gm_bremse", "gx_kontakte_lernen", "gd_learn", "gd_skip"):
        check(f'data-f="{f}"' in html and (f in h.SECRET_FIELDS or f in h.PLAIN_FIELDS), f"Einstellung {f}")
    check(f'value="{h.GOOGLE_REDIRECT}"' in html, "Weiterleitungs-Adresse zum Kopieren stimmt")
    i, k = [next(n for n, x in enumerate(h.app.router.routes) if getattr(x, "path", "") == p) for p in ("/j/google/dienste", "/{path:path}")]
    check(i < k, "Adresse vor dem Auffang-Weg")

    print()
    print("FEHLER:" if fehler else "Alles OK", *fehler, sep="\n  ")
    sys.stdout.flush()
    os._exit(1 if fehler else 0)


asyncio.run(main())
