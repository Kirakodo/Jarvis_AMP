"""Eigene DNS-Filterlisten für AdGuard Home (Add-on), nur auf diesem Gerät abrufbar.

Baut die Listen einmal pro Woche aus gepflegten Quellen neu und liefert sie unter 127.0.0.1 mit einem geheimen
Schlüssel in der Adresse aus. AdGuard Home läuft als Add-on im selben Netz und kann sie dort holen, sonst niemand.
Aufgenommen wird nur, was in den Quellen steht. Klappt eine Quelle nicht, bleibt der letzte gute Stand.
"""

from __future__ import annotations

import asyncio
import logging
import re
import secrets
import time
from datetime import timedelta

import aiohttp
from aiohttp import web

from homeassistant.components import persistent_notification
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.event import async_track_time_interval
from homeassistant.helpers.storage import Store

_LOGGER = logging.getLogger(__name__)

PORT = 48653
WOCHE = 7 * 86400
MELDUNG = "jarvis_filterlisten"
GH = "https://raw.githubusercontent.com/"
QUELLEN = {
    "agdns": GH + "AdguardTeam/HostlistsRegistry/main/assets/filter_1.txt",
    "hagezi": GH + "hagezi/dns-blocklists/main/adblock/pro.txt",
    "adult": GH + "easylist/easylist/master/easylist_adult/adult_adservers.txt",
    "adult3": GH + "easylist/easylist/master/easylist_adult/adult_thirdparty.txt",
    "adultpop": GH + "easylist/easylist/master/easylist_adult/adult_adservers_popup.txt",
    "paywall": GH + "liamengland1/miscfilters/master/antipaywall.txt",
}
MIN_REGELN = {"agdns": 20000, "hagezi": 20000, "adult": 100, "adult3": 50, "adultpop": 20, "paywall": 30}
NAMEN = {"streaming": "Jarvis: Streaming-Werbung", "erwachsene": "Jarvis: Werbung auf Erwachsenen-Seiten", "paywalls": "Jarvis: Paywalls"}
# Frühere öffentliche Fassung: wird beim Umstieg aus AdGuard Home genommen, sonst stünde alles doppelt drin
ALT = [GH + f"Kirakodo/Jarvis_AMP/claude/project-thread-9951ui/adguard/{n}.txt" for n in ("streaming-werbung", "porno-werbung", "paywalls")]

_REGEL = re.compile(r"^\|\|([a-z0-9-]+(?:\.[a-z0-9-]+)+)\^(?:\$([a-z0-9,-]+))?\s*$")
_ARTEN = {"", "important", "third-party", "3p", "third-party,important", "popup", "popup,third-party"}

_VIDEO = """stickyadstv.com freewheel.tv freewheel.com spotxchange.com spotx.tv spotxcdn.com smartclip.net smartclip.com springserve.com
innovid.com tremorhub.com tremorvideo.com unrulymedia.com unruly.co teads.tv videoplaza.com streamrail.com streamrail.net adswizz.com
pbs.yahoo.com beachfront.com bfmio.com extremereach.io serving-sys.com yumenetworks.com servenobid.com aniview.com vidoomy.com
amazon-adsystem.com doubleclick.net 2mdn.net moatads.com""".split()
_DE = """waipu-ad.tv adalliance.io ad-alliance.de yieldlab.net theadex.com adition.com emsservice.de stroeerdigitalmedia.de
cdn.stroeerdigitalgroup.de ad.71i.de hybrid-prd.ad-prd.s.joyn.de commercial.daznservices.com thraso.zattoo.com""".split()
_TV = "samsungads.com samsungacr.com lgsmartad.com lgads.tv ad.lgappstv.com ads.roku.com ads.vizio.com".split()
_DIENST = """s3-iad-ww.cf.videorolls.row.aiv-cdn.net s3-dub-ww.cf.videorolls.row.aiv-cdn.net ads.netflix.com ads.hulu.com a.huluad.com
t2.hulu.com t-ak.hulu.com ads.plex.tv ad.plex.tv ads.youtube.com ads.twitch.tv edge.ads.twitch.tv dmads.dailymotion.com
dmxleo.dailymotion.com adlink.wurl.com ads.adrise.tv video-ads-module.ad-tech.nbcuni.com ad-tech.nbcuni.com ads-pd.nbcuni.com
mt.ssai.peacocktv.com beacons.ads.fubo.tv ads.spotify.com adeventtracker.spotify.com""".split()
# Ganze Domain fwmrm.net stört die Wiedergabe (AdGuard nimmt sie deshalb aus), nur einzelne Kunden sperren
_MUSTER = re.compile(r"\.v\.fwmrm\.net$|\.videoplaza\.tv$|service-ad.*\.pluto\.tv$|^(ads4?|ads-image|rainmaker4?)\..*\.tubi\.io$|^sas\..*\.peacocktv\.com$")
_NETZE = """exoclick.com exosrv.com trafficjunky.net juicyads.com trafficstars.com tsyndicate.com ero-advertising.com plugrush.com
realsrv.com exdynsrv.com magsrv.com pemsrv.com adtng.com contentabc.com""".split()
# Stehen in den Popup-Regeln, sind aber eigene Seiten und keine Werbeserver
_SEITEN = set("""datoporn.com eroge.com friendfinder.com indianfriendfinder.com jizzy.org playgirl.com quadrinhoseroticos.net cityofsin3d.com
xmatch.com freewebcams.com hornymatches.com socialsex.com socialsex.biz sexmotors.com xpeeps.com xxxmatch.com girls.xyz""".split())
_PAYWALL = """tinypass.com piano.io mediapass.com wallkit.net evolok.com evolok.net qiota.com poool.fr onecount.net pelcro.com mppapi.io
mppglobal.com sophi.io zephr.com mng-digisubs-prod.com mg2connext.com connext-cdn.ec.azureedge.net
prod-mng-proxy-connext.azurewebsites.net flip-pay.com meter-svc.nytimes.com smartwall.theglobeandmail.com
wall-ui-cdn.p.aws.economist.com engage-connext.ajc.com""".split()


def _regeln(text: str) -> dict[str, str]:
    r = {}
    for z in text.splitlines():
        if (m := _REGEL.match(z)) and (m[2] or "") in _ARTEN:
            r[m[1]] = m[2] or ""
    return r


def bauen(texte: dict[str, str]) -> dict[str, str]:
    """Quelltexte -> fertige Listen. Unvollständige Quellen (Fehlerseite, abgeschnitten) sind ein Fehler."""
    q = {k: _regeln(texte[k]) for k in QUELLEN}
    for k, n in MIN_REGELN.items():
        if len(q[k]) < n:
            raise ValueError(f"Quelle {k} unvollständig ({len(q[k])} Regeln)")
    dns = {d for k in ("agdns", "hagezi") for d, art in q[k].items() if art in ("", "important")}

    def belegt(d: str) -> bool:
        t = d.split(".")
        return any(".".join(t[i:]) in dns for i in range(len(t) - 1))

    def werbung(regeln: dict[str, str]) -> set[str]:
        # „Nur eingebettet sperren“ kann DNS nicht: dann nur, wenn eine DNS-Liste die Domain auch ganz sperrt
        return {d for d, art in regeln.items() if not art or belegt(d)}

    listen = {
        "streaming": {d for d in _VIDEO + _DE + _TV + _DIENST if belegt(d)} | {d for d in dns if _MUSTER.search(d)},
        "erwachsene": {d for d in _NETZE if belegt(d)} | werbung(q["adult"])
        | werbung({d: a for d, a in q["adult3"].items() if not a or d.count(".") > 1})
        | {d for d in q["adultpop"] if belegt(d) and d not in _SEITEN},
        "paywalls": {d for d in _PAYWALL if d in q["paywall"]},
    }
    fertig = {}
    for name, ds in listen.items():
        if not ds:
            raise ValueError(f"Liste {name} wäre leer")
        kurz = sorted(d for d in ds if not any(".".join(d.split(".")[i:]) in ds for i in range(1, d.count(".") + 1)))
        fertig[name] = "\n".join([f"! Title: {NAMEN[name]}", "! Expires: 1 day", *(f"||{d}^" for d in kurz)]) + "\n"
    return fertig


def anzahl(text: str) -> int:
    return sum(z.startswith("||") for z in text.splitlines())


class Filterlisten:
    def __init__(self, hass: HomeAssistant) -> None:
        self.hass = hass
        self._store: Store = Store(hass, 1, "jarvis_filterlisten", private=True)
        self.d: dict = {}
        self._runner: web.AppRunner | None = None
        self._takt = None
        self._sperre = asyncio.Lock()
        self._pause = 0.0  # nach einem Fehler nicht jede Stunde alles neu laden
        self._geholt: set[str] = set()

    def links(self) -> dict[str, str]:
        return {n: f"http://127.0.0.1:{PORT}/{self.d['schluessel']}/{n}.txt" for n in NAMEN} if self.d.get("schluessel") else {}

    async def start(self) -> None:
        self.d = await self._store.async_load() or {}
        if not self.d.get("schluessel"):
            self.d["schluessel"] = secrets.token_urlsafe(24)
            await self._store.async_save(self.d)
        app = web.Application()
        app.router.add_get("/{schluessel}/{name}.txt", self._liefern)
        self._runner = web.AppRunner(app, access_log=None)  # Adresse mit Schlüssel nie ins Protokoll
        await self._runner.setup()
        try:
            await web.TCPSite(self._runner, "127.0.0.1", PORT).start()
        except OSError as err:
            await self.stop()
            raise HomeAssistantError(f"Filterlisten: Anschluss {PORT} ist belegt ({err})") from err
        self._takt = async_track_time_interval(self.hass, self.pflegen, timedelta(hours=1))

    async def stop(self) -> None:
        if self._takt:
            self._takt()
            self._takt = None
        if self._runner:
            await self._runner.cleanup()
            self._runner = None

    async def _liefern(self, req: web.Request) -> web.Response:
        text = (self.d.get("listen") or {}).get(req.match_info["name"])
        if not secrets.compare_digest(req.match_info["schluessel"].encode(), self.d["schluessel"].encode()) or not text:
            return web.Response(status=404)
        self._geholt.add(req.match_info["name"])
        return web.Response(text=text, content_type="text/plain")

    async def pflegen(self, _jetzt=None) -> None:
        """Stündlich: Listen älter als eine Woche neu bauen, noch nicht Eingetragenes in AdGuard Home eintragen."""
        if self._sperre.locked():
            return
        async with self._sperre:
            neu = False
            if time.time() - self.d.get("zeit", 0) >= WOCHE and time.time() >= self._pause:
                neu = await self._auffrischen()
            if not self.d.get("listen"):
                return
            if not self.d.get("eingetragen"):
                await self._eintragen()
            elif neu:
                await self._adguard("refresh", {"force": True})

    async def _auffrischen(self) -> bool:
        try:
            texte = {k: await self._holen(u) for k, u in QUELLEN.items()}
            neu = await self.hass.async_add_executor_job(bauen, texte)
            alt = self.d.get("listen") or {}
            for n, t in neu.items():
                if n in alt and anzahl(t) < anzahl(alt[n]) / 2:
                    raise ValueError(f"Liste {n} wäre plötzlich nur halb so groß")
        except (aiohttp.ClientError, TimeoutError, ValueError) as err:
            self._pause = time.time() + 6 * 3600
            _LOGGER.warning("Filterlisten nicht aufgefrischt, der letzte Stand bleibt: %s", err)
            return False
        self.d.update(listen=neu, zeit=time.time())
        await self._store.async_save(self.d)
        return neu != alt

    async def _holen(self, url: str) -> str:
        async with async_get_clientsession(self.hass).get(url, timeout=aiohttp.ClientTimeout(total=120)) as r:
            r.raise_for_status()
            return await r.text(encoding="utf-8", errors="replace")

    async def _adguard(self, dienst: str, daten: dict) -> bool:
        if not self.hass.services.has_service("adguard", dienst):
            return False
        try:
            await self.hass.services.async_call("adguard", dienst, daten, blocking=True)
            return True
        except HomeAssistantError as err:
            _LOGGER.debug("AdGuard Home, %s: %s", dienst, type(err).__name__)  # Fehlertext enthält die geheime Adresse
            return False

    async def _eintragen(self) -> None:
        erledigt = set(self.d.get("teil") or []) | self._geholt  # schon abgeholt = von Hand eingetragen
        for n, url in self.links().items():
            if n not in erledigt and await self._adguard("add_url", {"name": NAMEN[n], "url": url}):
                erledigt.add(n)
        self.d["teil"] = sorted(erledigt)
        self.d["eingetragen"] = len(erledigt) == len(NAMEN)
        gemeldet, self.d["gemeldet"] = self.d.get("gemeldet"), sorted(erledigt)
        await self._store.async_save(self.d)
        if gemeldet == self.d["gemeldet"]:
            return
        if self.d["eingetragen"]:
            for url in ALT:
                await self._adguard("remove_url", {"url": url})
            text = "Die drei Filterlisten stehen jetzt in AdGuard Home und halten sich selbst aktuell."
        else:
            text = ("Jarvis konnte nicht alle Filterlisten selbst in AdGuard Home eintragen und versucht es stündlich weiter. "
                    "Von Hand: AdGuard Home → Filter → Blocklisten → Blockliste hinzufügen → Manuell hinzufügen.\n\n"
                    + "\n\n".join(f"{NAMEN[n]}: `{u}`" for n, u in self.links().items() if n not in erledigt))
        persistent_notification.async_create(self.hass, text, "Jarvis: Filterlisten", MELDUNG)

    async def abmelden(self) -> None:
        """Ausgeschaltet: eigene Einträge aus AdGuard Home nehmen, sonst sucht es dort ins Leere."""
        self.d = await self._store.async_load() or {}
        if not self.d.get("teil"):
            return
        rest = [n for n in self.d["teil"] if not await self._adguard("remove_url", {"url": self.links()[n]})]
        self.d.update(teil=rest, eingetragen=False, gemeldet=None)
        await self._store.async_save(self.d)
        persistent_notification.async_dismiss(self.hass, MELDUNG)
