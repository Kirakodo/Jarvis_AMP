"""Filterlisten für AdGuard Home in der HA-Integration (custom_components/jarvis/filterlisten.py): bauen nur aus Quellen,
geheime Adresse nur auf diesem Gerät, letzter guter Stand bei Fehlern, eintragen/austragen. Aufruf: python tests/ha_filterlisten_test.py
"""
import asyncio
import importlib.util
import json
import sys
import time
import types
from pathlib import Path

import aiohttp

ROOT = Path(__file__).resolve().parent.parent
gespeichert: dict = {}
meldungen: list = []


class Store:
    def __init__(self, _hass, _v, key, **_k):
        self.key = key

    async def async_load(self):
        return json.loads(gespeichert[self.key]) if self.key in gespeichert else None

    async def async_save(self, d):
        gespeichert[self.key] = json.dumps(d)


def modul(name, **w):
    m = sys.modules[name] = types.ModuleType(name)
    m.__dict__.update(w)
    return m


class HomeAssistantError(Exception):
    pass


modul("homeassistant")
pn = modul("homeassistant.components.persistent_notification", async_create=lambda _h, t, *_a: meldungen.append(t), async_dismiss=lambda *_a: None)
modul("homeassistant.components", persistent_notification=pn)
modul("homeassistant.core", HomeAssistant=object)
modul("homeassistant.exceptions", HomeAssistantError=HomeAssistantError)
modul("homeassistant.helpers")
modul("homeassistant.helpers.aiohttp_client", async_get_clientsession=lambda _h: None)
modul("homeassistant.helpers.event", async_track_time_interval=lambda *_a: lambda: None)
modul("homeassistant.helpers.storage", Store=Store)
spec = importlib.util.spec_from_file_location("filterlisten", ROOT / "custom_components" / "jarvis" / "filterlisten.py")
f = importlib.util.module_from_spec(spec)
spec.loader.exec_module(f)

fehler = []


def check(ok, msg):
    print(("ok   " if ok else "FEHL ") + msg, flush=True)
    if not ok:
        fehler.append(msg)


def viele(n, art="", vor="x"):
    return "".join(f"||{vor}{i}.example^{art}\n" for i in range(n))


GUT = {
    "agdns": viele(20000, vor="dns") + "||doubleclick.net^\n||exoclick.com^\n||trafficstars.com^\n||popwerber.example^\n||datoporn.com^\n||cam-werber.example^\n",
    "hagezi": viele(20000, vor="hz") + "||1f2e7.v.fwmrm.net^\n",
    "adult": viele(120, vor="ad") + "||a.ad1.example^\n||cam-werber.example^$third-party\n||nur-eingebettet.example^$third-party\n",
    "adult3": viele(60, vor="ban") + "||banner.seite.example^\n||seite.example/ads/\n",
    "adultpop": viele(30, "$popup", "pp") + "||popwerber.example^$popup\n||datoporn.com^$popup\n",
    "paywall": viele(40, "$third-party", "pw") + "||piano.io^$third-party\n||nytimes.com/svc/\n",
}


class Dienste:
    def __init__(self):
        self.da, self.aufrufe, self.kaputt = True, [], False

    def has_service(self, _d, _s):
        return self.da

    async def async_call(self, _d, s, daten, blocking=False):
        if self.kaputt:
            raise HomeAssistantError("geht nicht")
        self.aufrufe.append((s, daten))


class Hass:
    def __init__(self):
        self.services = Dienste()

    async def async_add_executor_job(self, fn, *a):
        return fn(*a)


async def main():
    q = f.bauen(GUT)
    e = q["erwachsene"]
    check("||doubleclick.net^" in q["streaming"] and "||1f2e7.v.fwmrm.net^" in q["streaming"] and "||teads.tv^" not in q["streaming"], "Streaming: nur Belegtes")
    check("||exoclick.com^" in e and "||cam-werber.example^" in e and "||nur-eingebettet.example^" not in e, "„nur eingebettet“ braucht einen DNS-Beleg")
    check("||popwerber.example^" in e and "datoporn.com" not in e, "echte Seiten bleiben frei")
    check("||ad1.example^" in e and "a.ad1.example" not in e and "/ads/" not in e, "keine doppelten Unterdomains, keine Pfade")
    check(f.anzahl(q["paywalls"]) == 1 and "||piano.io^" in q["paywalls"], "Paywalls nur, was in der Quelle steht")
    try:
        f.bauen({**GUT, "hagezi": "<html>Fehler</html>"})
        check(False, "Fehlerseite statt Quelle erkannt")
    except ValueError:
        check(True, "Fehlerseite statt Quelle erkannt")

    texte = dict(GUT)
    hass = Hass()

    async def neu():
        x = f.Filterlisten(hass)

        async def holen(url):
            t = texte[next(k for k, u in f.QUELLEN.items() if u == url)]
            if t is None:
                raise aiohttp.ClientError("weg")
            return t
        x._holen = holen
        await x.start()
        return x

    x = await neu()
    links = x.links()
    check(all(u.startswith("http://127.0.0.1:") and len(u.split("/")[3]) >= 32 for u in links.values()), "Adresse nur auf diesem Gerät, langer Schlüssel")
    hass.services.kaputt = True
    await x.pflegen()
    await x.pflegen()
    check(len(meldungen) == 1 and links["paywalls"] in meldungen[0], "geht das Eintragen nicht: Links einmal melden, nicht stündlich")
    hass.services.kaputt = False
    await x.pflegen()
    await x.pflegen()
    check([a[1]["url"] for a in hass.services.aufrufe if a[0] == "add_url"] == list(links.values()), "jede Liste genau einmal eingetragen")
    check([a[1]["url"] for a in hass.services.aufrufe if a[0] == "remove_url"] == f.ALT, "alte Links erst nach dem Eintragen entfernt")
    hass.services.aufrufe.clear()
    async with aiohttp.ClientSession() as s:
        async with s.get(links["erwachsene"]) as r:
            t = await r.text()
            check(r.status == 200 and r.content_type == "text/plain" and "||exoclick.com^" in t, "Liste ohne Anmeldung abrufbar")
        for falsch in (links["erwachsene"].replace(x.d["schluessel"], "falsch"), links["erwachsene"].replace("erwachsene", "x"), f"http://127.0.0.1:{f.PORT}/"):
            async with s.get(falsch) as r:
                check(r.status == 404, "ohne richtigen Schlüssel oder Namen: 404")

        # Eine Woche später: Quelle weg -> letzter Stand bleibt, danach wieder da -> neu + AdGuard Bescheid geben
        x.d["zeit"] = time.time() - f.WOCHE - 1
        texte["adult"] = None
        await x.pflegen()
        async with s.get(links["erwachsene"]) as r:
            check(await r.text() == t, "Quelle weg: letzter guter Stand bleibt")
        texte["adult"] = GUT["adult"] + "||neuer-werber.example^\n"
        await x.pflegen()
        check("neuer-werber" not in x.d["listen"]["erwachsene"], "nach einem Fehler nicht sofort wieder alles laden")
        x._pause = 0
        await x.pflegen()
        async with s.get(links["erwachsene"]) as r:
            check("||neuer-werber.example^" in await r.text(), "wöchentlich aufgefrischt")
        check(hass.services.aufrufe[-1][0] == "refresh", "AdGuard Home holt die neue Fassung")

    await x.stop()
    x = await neu()
    check(x.links() == links and x.d["listen"], "Neustart: gleiche Links, Listen sofort da")
    await x.stop()
    y = f.Filterlisten(hass)
    await y.abmelden()
    await y.abmelden()
    check(sorted(a[1]["url"] for a in hass.services.aufrufe if a[0] == "remove_url") == sorted(links.values()), "ausgeschaltet: Einträge einmal entfernt")


asyncio.run(main())
print("ALLES OK" if not fehler else f"{len(fehler)} FEHLER")
sys.exit(bool(fehler))
