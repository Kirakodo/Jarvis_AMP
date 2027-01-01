// WLAN und Gespräch mit dem Jarvis-Server. Der Server malt alle Seiten, das Gerät holt sie als Bild.
#include <NetworkClientSecure.h>
#include <Update.h>
#include <WiFi.h>
#include <cJSON.h>
#include <esp_ota_ops.h>
#include <esp_wifi.h>
#include <mbedtls/platform.h>
#include <mbedtls/sha256.h>
#include <miniz.h>
#include <sys/time.h>
#include "geraet.h"

extern const uint8_t bundleStart[] asm("_binary_x509_crt_bundle_start");
extern const uint8_t bundleEnde[] asm("_binary_x509_crt_bundle_end");

// ---------------------------------------------------------------- eine Verbindung zum Server
class Leitung {
 public:
  int laenge = 0;  // Bytes, die von der Antwort noch kommen
  bool (*abbruch)() = nullptr;  // sagt sie ja, endet jedes Warten sofort

  bool oeffnen() {
    if (c && c->connected() && laenge == 0) return true;
    zu();
    String host;
    int port;
    bool tls;
    if (!adresse(host, port, tls)) return false;
    if (tls) {
      if (einr.fp.length()) sicher.setInsecure();  // Prüfung gleich danach über den Fingerabdruck
      else sicher.setCACertBundle(bundleStart, bundleEnde - bundleStart);
      sicher.setHandshakeTimeout(12);
      if (!sicher.connect(host.c_str(), port, 8000)) return false;
      if (einr.fp.length() && !sicher.verify(einr.fp.c_str(), nullptr)) {  // vor dem ersten gesendeten Byte
        sicher.stop();
        hinweis("Falsches Zertifikat", 8000);
        return false;
      }
      c = &sicher;
    } else {
      if (!offen.connect(host.c_str(), port, 8000)) return false;
      c = &offen;
    }
    c->setNoDelay(true);
    return true;
  }

  // Gibt den HTTP-Status zurück (0 = keine Verbindung). Danach laenge/lesen/alles.
  int anfrage(const char *art, const String &pfad, const uint8_t *daten = nullptr, size_t n = 0, const char *typ = "application/json",
              uint32_t warteMs = 20000) {
    for (int versuch = 0; versuch < 2; versuch++) {
      bool alt = c && c->connected() && laenge == 0;
      if (!oeffnen()) return 0;
      String host;
      int port;
      bool tls;
      adresse(host, port, tls);
      String k = String(art) + " " + pfad + " HTTP/1.1\r\nHost: " + host + ":" + port + "\r\nX-Jarvis-Rund: " + einr.token +
                 "\r\nX-Jarvis-Device: rund-" + geraeteId() + "\r\nConnection: keep-alive\r\n";
      if (daten || !strcmp(art, "POST")) k += String("Content-Type: ") + typ + "\r\nContent-Length: " + n + "\r\n";
      k += "\r\n";
      bool ok = c->write((const uint8_t *)k.c_str(), k.length()) == k.length();
      for (size_t i = 0; ok && i < n;) {
        size_t m = n - i > 4096 ? 4096 : n - i;
        size_t w = c->write(daten + i, m);
        if (!w) ok = false;
        i += w;
      }
      int status = ok ? kopf(warteMs) : 0;
      if (status) return status;
      zu();
      if (!alt || aus()) return 0;  // nur bei einer alten, inzwischen geschlossenen Verbindung noch einmal
    }
    return 0;
  }

  int lesen(uint8_t *b, int n, uint32_t warteMs = 10000) {
    if (n > laenge) n = laenge;
    int da = 0;
    uint32_t t = millis();
    while (da < n) {
      int m = c->available() ? c->read(b + da, n - da) : 0;
      if (m > 0) { da += m; t = millis(); continue; }
      if (aus() || (!c->available() && (!c->connected() || WiFi.status() != WL_CONNECTED))) break;
      if (millis() - t > warteMs) break;
      vTaskDelay(1);
    }
    laenge -= da;
    if (da < n) zu();
    return da;
  }

  char *alles(int hoechstens = 65536) {  // mit free() freigeben
    if (laenge > hoechstens) { zu(); return nullptr; }
    int n = laenge;
    char *b = (char *)ps_malloc(n + 1);
    if (!b) { zu(); return nullptr; }
    int m = lesen((uint8_t *)b, n);
    if (m < n) { free(b); return nullptr; }
    b[n] = 0;
    return b;
  }

  void leeren() { uint8_t b[256]; while (laenge > 0 && lesen(b, sizeof b) > 0) {} }
  void zu() { if (c) c->stop(); c = nullptr; laenge = 0; }

 private:
  bool aus() { return abbruch && abbruch(); }
  NetworkClientSecure sicher;
  NetworkClient offen;
  NetworkClient *c = nullptr;

  static bool adresse(String &host, int &port, bool &tls) {
    String u = einr.url;
    if (u.startsWith("https://")) { tls = true; port = 443; u = u.substring(8); }
    else if (u.startsWith("http://")) { tls = false; port = 80; u = u.substring(7); }
    else return false;
    int s = u.indexOf('/');
    if (s >= 0) u = u.substring(0, s);
    int d = u.lastIndexOf(':');
    if (d > 0) { port = u.substring(d + 1).toInt(); u = u.substring(0, d); }
    host = u;
    return host.length() > 0;
  }

  bool zeile(char *b, int max, uint32_t ende) {
    int n = 0;
    while ((int32_t)(ende - millis()) > 0) {
      if (!c->available()) {
        if (aus() || !c->connected() || WiFi.status() != WL_CONNECTED) return false;  // WLAN weg: nicht den Rest der 45 s warten
        vTaskDelay(2);
        continue;
      }
      int z = c->read();
      if (z < 0) continue;
      if (z == '\n') { b[n && b[n - 1] == '\r' ? n - 1 : n] = 0; return true; }
      if (n < max - 1) b[n++] = z;
    }
    return false;
  }

  int kopf(uint32_t warteMs) {
    char b[256];
    uint32_t ende = millis() + warteMs;
    if (!zeile(b, sizeof b, ende) || strncmp(b, "HTTP/1.", 7)) return 0;
    int status = atoi(b + 9);
    laenge = -1;
    while (true) {
      if (!zeile(b, sizeof b, ende)) return 0;
      if (!b[0]) break;
      if (!strncasecmp(b, "content-length:", 15)) laenge = atoi(b + 15);
    }
    if (status == 204) laenge = 0;
    if (laenge < 0) return 0;  // ohne Länge (chunked) schickt Jarvis hier nichts
    z.letzterServer = millis();
    return status;
  }
};

static Leitung takt, arbeit, melde;

// ---------------------------------------------------------------- Bilder
struct Platz { char v[20]; uint16_t *px; uint32_t zuletzt; };
constexpr int PLAETZE = 14, PLAETZE_START = 9;
static Platz plaetze[PLAETZE];

void bilderStart() {
  for (int i = 0; i < PLAETZE; i++) {
    plaetze[i].v[0] = 0;
    plaetze[i].zuletzt = 0;
    plaetze[i].px = i < PLAETZE_START ? (uint16_t *)ps_malloc(BREIT * HOCH * 2) : nullptr;
  }
}
void bilderMehr() {  // 1,6 MB bleiben frei: für gepackte Bilder, TLS und das Wachwort
  for (int i = PLAETZE_START; i < PLAETZE && ESP.getFreePsram() > BREIT * HOCH * 2 + 1600000; i++) {
    uint16_t *p = (uint16_t *)ps_malloc(BREIT * HOCH * 2);
    Sperre s;
    plaetze[i].px = p;
  }
}
int bilderPlaetze() {
  int n = 0;
  for (auto &p : plaetze) n += p.px != nullptr;
  return n;
}
const uint16_t *bildDa(const char *v) {  // nur unter Sperre aufrufen
  if (!v || !*v) return nullptr;
  for (auto &p : plaetze)
    if (p.px && !strcmp(p.v, v)) { p.zuletzt = millis(); return p.px; }
  return nullptr;
}
static bool bildLiegt(const char *v) {  // wie bildDa, zählt aber nicht als „gerade gezeigt“
  for (auto &p : plaetze) if (p.px && *v && !strcmp(p.v, v)) return true;
  return false;
}
static bool bildFehlt = false;  // Verbindung weg beim Laden: Seiten noch einmal schicken lassen
static Seite *neueSeiten = nullptr;  // Liste, die gerade geladen wird
static bool inListe(const Seite *l, const char *v) {
  for (int i = 0; l && i < MAX_SEITEN; i++) if (!strcmp(l[i].v, v) || !strcmp(l[i].v2, v)) return true;
  return false;
}
static bool bildHolen(const char *v) {
  {
    Sperre s;
    for (auto &p : plaetze) if (p.px && !strcmp(p.v, v)) return true;
  }
  uint32_t beginn = millis();
  int st = takt.anfrage("GET", String("/j/rund/bild?v=") + v);
  if (st != 200) { bildFehlt |= !st; takt.leeren(); return false; }
  int n = takt.laenge;
  uint8_t *roh = (uint8_t *)takt.alles(BREIT * HOCH * 2 + 1024);
  if (!roh) { bildFehlt = true; return false; }
  Platz *ziel = nullptr;
  {
    Sperre s;  // zuerst freie Plätze, dann Bilder, die keine Seite mehr braucht, dann solche nur aus der alten Liste, sonst das am längsten nicht gezeigte
    int bester = -1;
    const Seite *da = nullptr;
    for (int i = 0; i < z.nSeiten; i++) if (!strcmp(z.seiten[i].id, z.zeigt)) da = &z.seiten[i];
    for (auto &p : plaetze) {
      if (!p.px || (p.v[0] && (millis() - p.zuletzt < 1500 || (da && (!strcmp(p.v, da->v) || !strcmp(p.v, da->v2)))))) continue;  // gerade zu sehen
      int rang = !p.v[0] ? 3 : inListe(neueSeiten, p.v) ? 0 : inListe(z.seiten, p.v) ? 1 : 2;
      if (rang > bester || (rang == bester && p.zuletzt < ziel->zuletzt)) { bester = rang; ziel = &p; }
    }
    if (ziel) ziel->v[0] = 0;
  }
  bool ok = false;
  if (ziel) {
    tinfl_decompressor *d = (tinfl_decompressor *)ps_malloc(sizeof(tinfl_decompressor));
    if (d) {
      tinfl_init(d);
      size_t ein = n, aus = BREIT * HOCH * 2;
      tinfl_status r = tinfl_decompress(d, roh, &ein, (uint8_t *)ziel->px, (uint8_t *)ziel->px, &aus,
                                        TINFL_FLAG_PARSE_ZLIB_HEADER | TINFL_FLAG_USING_NON_WRAPPING_OUTPUT_BUF);
      ok = r == TINFL_STATUS_DONE && aus == BREIT * HOCH * 2;
      free(d);
    }
    if (ok) { Sperre s; strlcpy(ziel->v, v, sizeof ziel->v); ziel->zuletzt = millis(); }
  }
  free(roh);
  z.msNetz = millis() - beginn;
  return ok;
}

// ---------------------------------------------------------------- Takt: Zustand vom Server übernehmen
static const char *txt(cJSON *o, const char *k, const char *std = "") {
  cJSON *v = cJSON_GetObjectItemCaseSensitive(o, k);
  return cJSON_IsString(v) ? v->valuestring : std;
}
static double zahl(cJSON *o, const char *k, double std) {
  cJSON *v = cJSON_GetObjectItemCaseSensitive(o, k);
  return cJSON_IsNumber(v) ? v->valuedouble : cJSON_IsBool(v) ? cJSON_IsTrue(v) : std;
}
static uint32_t farbe(cJSON *o, const char *k, uint32_t std) {
  const char *s = txt(o, k);
  return s[0] == '#' && strlen(s) == 7 ? strtoul(s + 1, nullptr, 16) : std;
}
template <size_t N> static void kopie(char (&ziel)[N], const char *q) { strlcpy(ziel, q, N); }

static uint32_t stand = 0, auftragNr = 0;

static void vorgaben(cJSON *c) {
  Vorgaben v = z.vor;
  v.hell = zahl(c, "hell", v.hell);
  v.laut = zahl(c, "laut", v.laut);
  v.zurueck = zahl(c, "zurueck", v.zurueck);
  v.stille = zahl(c, "stille", v.stille);
  v.mikroAus = zahl(c, "mikro_aus", v.mikroAus);
  v.wachwort = zahl(c, "wachwort", v.wachwort);
  v.schutz = zahl(c, "schutz", v.schutz);
  v.rand = zahl(c, "rand", v.rand);
  v.randDicke = zahl(c, "rand_dicke", v.randDicke);
  v.randFarbe = farbe(c, "rand_farbe", v.randFarbe);
  v.sekundenZeiger = zahl(c, "sekunden_zeiger", v.sekundenZeiger);
  v.zeigerFarbe = farbe(c, "zeiger_farbe", v.zeigerFarbe);
  kopie(v.tippen, txt(c, "tippen", v.tippen));
  kopie(v.doppelt, txt(c, "doppelt", v.doppelt));
  kopie(v.lang, txt(c, "lang", v.lang));
  kopie(v.taste, txt(c, "taste", v.taste));
  kopie(v.tasteDoppelt, txt(c, "taste_doppelt", v.tasteDoppelt));
  kopie(v.tasteLang, txt(c, "taste_lang", v.tasteLang));
  kopie(v.ein, txt(c, "ein", v.ein));
  kopie(v.einLang, txt(c, "ein_lang", v.einLang));
  kopie(v.schuetteln, txt(c, "schuetteln", v.schuetteln));
  v.schuettelKraft = zahl(c, "schuettel_kraft", v.schuettelKraft);
  if (cJSON *r = cJSON_GetObjectItemCaseSensitive(c, "ring")) {
    v.ringAn = zahl(r, "an", 1);
    v.ringRuhe = zahl(r, "ruhe", 0);
    v.ring.stil = zahl(r, "stil", 0);
    v.ring.breite = zahl(r, "breite", 100) / 100;
    v.ring.hell = zahl(r, "hell", 100) / 100;
    v.ring.tempo = zahl(r, "tempo", 100) / 100;
    v.ring.glanz = zahl(r, "glanz", 1);
    v.ring.animation = zahl(r, "animation", 1);
    static const char *const N[8] = {"ruhe_farbe", "hoert", "denkt", "spricht", "meldung", "fehler", "lautstaerke", "laden"};
    for (int i = 0; i < 8; i++) v.farbe[i] = farbe(r, N[i], v.farbe[i]);
    v.farbeMikro = farbe(r, "mikro", v.farbeMikro);
  }
  bool ton = v.laut != z.vor.laut;
  { Sperre s; z.vor = v; }
  if (ton) tonLautstaerke(v.laut);
}

// Erst die Seite holen, die man sieht oder gleich sehen soll, und sofort umschalten. Der Rest folgt nebenbei (restHolen); bis sein Bild da ist,
// bleibt eine Seite, wie sie war. So ist nie eine Seite ohne Bild dran und niemand wartet auf Seiten, die er gar nicht sieht.
static Seite *neu = nullptr;
static int nNeu = 0;
static uint32_t offen = 0;  // je Seite zwei Bits: v und v2 noch zu holen
static bool neuerServer = false;  // kann kurze Takte und Sprache in Teilen

static void uebernehmen(int i) {  // unter Sperre
  if (i < z.nSeiten) z.seiten[i] = neu[i];
}
static bool restHolen() {  // ein Bild; false = nichts mehr offen
  if (!offen) return false;
  int nimm = -1, rang = -1;
  char v[20];
  {
    Sperre s;
    for (int k = 0; k < nNeu * 2; k++) {
      if (!(offen >> k & 1)) continue;
      const char *id = neu[k / 2].id;
      int r = !strcmp(id, z.zeige) ? 3 : !strcmp(id, z.zeigt) ? 2 : k & 1 ? 0 : 1;
      if (r > rang) { rang = r; nimm = k; }
    }
    if (nimm < 0) { offen = 0; return false; }
    kopie(v, nimm & 1 ? neu[nimm / 2].v2 : neu[nimm / 2].v);
  }
  offen &= ~(1u << nimm);
  if (bildHolen(v) && !(nimm & 1)) {
    Sperre s;
    uebernehmen(nimm / 2);
    if (!strcmp(neu[nimm / 2].id, z.zeigt)) z.neuMalen = 1;
  }
  return true;
}

static void seitenLesen(cJSON *liste, int drehung, const char *gleich) {  // gleich = Seite, die der Server gerade zeigen will
  static Seite *misch = (Seite *)ps_calloc(MAX_SEITEN, sizeof(Seite));
  if (!neu) neu = (Seite *)ps_calloc(MAX_SEITEN, sizeof(Seite));
  if (!neu || !misch) return;
  int n = 0;
  memset(neu, 0, sizeof(Seite) * MAX_SEITEN);
  cJSON *e;
  cJSON_ArrayForEach(e, liste) {
    if (n >= MAX_SEITEN) break;
    Seite &s = neu[n++];
    kopie(s.id, txt(e, "id"));
    kopie(s.v, txt(e, "v"));
    kopie(s.v2, txt(e, "v2"));
    s.ab2 = zahl(e, "ab2", 0);
    s.bis = zahl(e, "bis", 0);
    kopie(s.links, txt(e, "links"));
    kopie(s.rechts, txt(e, "rechts"));
    kopie(s.hoch, txt(e, "hoch"));
    kopie(s.runter, txt(e, "runter"));
    cJSON *l = cJSON_GetObjectItemCaseSensitive(e, "l");
    if (cJSON_GetArraySize(l) >= 5) {
      s.live = cJSON_GetArrayItem(l, 0)->valuedouble;
      s.liveVon = cJSON_GetArrayItem(l, 1)->valuedouble;
      s.liveBis = cJSON_GetArrayItem(l, 2)->valuedouble;
      s.liveY = cJSON_GetArrayItem(l, 3)->valuedouble;
      cJSON *c = cJSON_GetArrayItem(l, 4);
      s.liveFarbe = cJSON_IsString(c) && c->valuestring[0] == '#' ? strtoul(c->valuestring + 1, nullptr, 16) : 0x22D3EE;
    }
    cJSON *f;
    cJSON_ArrayForEach(f, cJSON_GetObjectItemCaseSensitive(e, "f")) {
      if (s.n >= MAX_FLAECHEN || cJSON_GetArraySize(f) < 5) break;
      Flaeche &g = s.f[s.n++];
      g.x = cJSON_GetArrayItem(f, 0)->valueint;
      g.y = cJSON_GetArrayItem(f, 1)->valueint;
      g.w = cJSON_GetArrayItem(f, 2)->valueint;
      g.h = cJSON_GetArrayItem(f, 3)->valueint;
      cJSON *id = cJSON_GetArrayItem(f, 4);
      kopie(g.id, cJSON_IsString(id) ? id->valuestring : "");
    }
  }
  neueSeiten = neu;
  nNeu = n;
  offen = 0;
  for (int i = 0; i < n; i++) offen |= (neu[i].v[0] ? 1u : 0) << i * 2 | (neu[i].v2[0] ? 2u : 0) << i * 2;
  bool anders = drehung != z.vor.drehung;
  char da[16], will[16];
  { Sperre s; kopie(da, z.zeigt); kopie(will, *gleich ? gleich : z.zeige); }
  for (int lauf = 0; lauf < 2; lauf++)
    for (int i = 0; i < n; i++) {
      if (!anders && strcmp(neu[i].id, lauf ? da : will)) continue;  // andere Drehung: alles auf einmal, sonst stünde manches quer
      for (int k = 0; k < 2; k++) {
        if (!(offen >> (i * 2 + k) & 1) || (k && !anders)) continue;
        bildHolen(k ? neu[i].v2 : neu[i].v);
        offen &= ~(1u << (i * 2 + k));
      }
    }
  {
    Sperre s;
    for (int i = 0; i < n; i++) {
      misch[i] = neu[i];
      if (anders || !neu[i].v[0] || bildLiegt(neu[i].v)) continue;
      for (int k = 0; k < z.nSeiten; k++) if (!strcmp(z.seiten[k].id, neu[i].id) && bildLiegt(z.seiten[k].v)) { misch[i] = z.seiten[k]; break; }
    }
    memcpy(z.seiten, misch, sizeof(Seite) * MAX_SEITEN);
    z.nSeiten = n;
    z.vor.drehung = drehung;  // zusammen mit den neuen Bildern, sonst passen Tippen und Ringe kurz nicht zum alten Bild
  }
  if (anders) drehungMerken(drehung);
}

static void aktualisieren(cJSON *a) {
  const char *soll = txt(a, "sha");
  int n = zahl(a, "laenge", 0);
  hinweis("Neue Firmware …", 120000);
  phaseSetzen(LADEN, 0);
  bool ok = false;
  if (takt.anfrage("GET", "/j/rund/firmware", nullptr, 0, "", 60000) == 200 && takt.laenge == n && n > 0 && Update.begin(n)) {
    mbedtls_sha256_context h;
    mbedtls_sha256_init(&h);
    mbedtls_sha256_starts(&h, 0);
    uint8_t *b = (uint8_t *)malloc(4096);
    int da = 0;
    while (b && da < n) {
      int m = takt.lesen(b, 4096, 20000);
      if (m <= 0 || Update.write(b, m) != (size_t)m) break;
      mbedtls_sha256_update(&h, b, m);
      da += m;
      z.laut = (float)da / n;
      z.letzterServer = millis();
    }
    free(b);
    uint8_t ist[32];
    char hex[65];
    mbedtls_sha256_finish(&h, ist);
    for (int i = 0; i < 32; i++) sprintf(hex + i * 2, "%02x", ist[i]);
    ok = da == n && !strcasecmp(hex, soll);
    if (ok) ok = Update.end(); else Update.abort();
  }
  if (ok) {
    hinweis("Fertig, Neustart", 5000);
    delay(800);
    ESP.restart();
  }
  takt.zu();
  phaseSetzen(FEHLER);
  hinweis("Update nicht geklappt", 6000);
  arbeitMelden("update", "fehler");
}

static void auftraege(cJSON *liste) {
  cJSON *a;
  cJSON_ArrayForEach(a, liste) {
    uint32_t nr = zahl(a, "nr", 0);
    if (nr <= auftragNr) continue;
    auftragNr = nr;
    String was = txt(a, "was");
    if (was == "zeige") { Sperre s; kopie(z.zeige, txt(a, "seite")); z.neuMalen = 1; }
    else if (was == "ton") arbeitTon(txt(a, "id"));
    else if (was == "hoeren") arbeitSprechen();
    else if (was == "meldung") phaseSetzen(MELDUNG);
    else if (was == "finden") arbeitTon("finden");
    else if (was == "wlan_neu") { if (!netzMerken(txt(a, "ssid"), txt(a, "pw"), false)) hinweis("WLAN-Liste ist voll"); }
    else if (was == "wlan_weg") { WlanNetz k[MAX_NETZE]; if (netzeHolen(k) > 1) netzVergessen(txt(a, "ssid")); }  // das letzte nie aus der Ferne
    else if (was == "wlan_zeigen") z.wlanZeigen = true;
    else if (was == "neustart") { delay(300); ESP.restart(); }
    else if (was == "update") { aktualisieren(a); return; }
  }
}

static bool taktEinmal() {
  // Fehlende Bilder holen, dazwischen alle 300 ms kurz nach Neuem fragen, damit ein Tippen nicht dahinter warten muss
  for (uint32_t t = millis(); restHolen() && !(neuerServer && millis() - t > 300);) {}
  if (bildFehlt) { bildFehlt = false; stand = 0; }
  char pfad[400], akku[32] = "", da[16];
  { Sperre s; kopie(da, z.zeigt); }
  if (z.akku >= 0) snprintf(akku, sizeof akku, "&akku=%d&laedt=%d", z.akku, z.laedt);
  snprintf(pfad, sizeof pfad, "/j/rund/takt?n=%lu&a=%lu&fw=%s&rssi=%d&ip=%s&heap=%lu&psram=%lu&sr=%d&mikro=%d&codec=%d&an=%lu&k=%d&pl=%d&seite=%s%s&ms=%u,%u,%u%s",
           (unsigned long)stand, (unsigned long)auftragNr, RUND_VERSION, WiFi.RSSI(), WiFi.localIP().toString().c_str(),
           (unsigned long)ESP.getFreeHeap(), (unsigned long)ESP.getFreePsram(), tonStatus.sr, tonStatus.mikro, tonStatus.codec,
           (unsigned long)(millis() / 1000), STUFE, bilderPlaetze(), da, akku, z.msBild, z.msTeil, z.msNetz, offen ? "&w=0" : "");
  int st = takt.anfrage("GET", pfad, nullptr, 0, "", 45000);
  if (st == 401 || st == 403) {
    takt.leeren();
    z.abgemeldet = true;
    return false;
  }
  if (st != 200) { takt.leeren(); return false; }
  char *b = takt.alles();
  if (!b) return false;
  cJSON *j = cJSON_Parse(b);
  free(b);
  if (!j) return false;
  z.abgemeldet = false;
  double t = zahl(j, "zeit", 0);
  if (t > 1.7e9) {
    timeval tv = {(time_t)t, (suseconds_t)((t - (time_t)t) * 1e6)};
    timeval ist;
    gettimeofday(&ist, nullptr);
    if (!z.zeitDa || fabs(ist.tv_sec + ist.tv_usec / 1e6 - t) > 0.3) settimeofday(&tv, nullptr);  // sonst springt der Sekundenzeiger bei jedem Takt
    z.zeitDa = true;
  }
  { Sperre s; z.vor.versatz = zahl(j, "versatz", z.vor.versatz); }
  if (!auftragNr) auftragNr = zahl(j, "auftrag_ab", 0);  // nach einem Neustart nichts Altes wiederholen
  cJSON *c = cJSON_GetObjectItemCaseSensitive(j, "vor");
  neuerServer = zahl(j, "w", 0);
  if (c) vorgaben(c);
  const char *gleich = "";
  cJSON *au = cJSON_GetObjectItemCaseSensitive(j, "auftraege"), *x;
  cJSON_ArrayForEach(x, au) if (zahl(x, "nr", 0) > auftragNr && !strcmp(txt(x, "was"), "zeige")) gleich = txt(x, "seite");
  cJSON *s = cJSON_GetObjectItemCaseSensitive(j, "seiten");
  if (s) seitenLesen(s, c ? (int)zahl(c, "drehung", z.vor.drehung) : z.vor.drehung, gleich);
  stand = zahl(j, "n", stand);
  if (!z.online) {
    z.online = true;
    z.neuMalen = 1;
    esp_ota_mark_app_valid_cancel_rollback();  // neue Firmware hat WLAN und Server gefunden: behalten
  }
  if (s || c) z.neuMalen = 1;
  auftraege(au);
  cJSON_Delete(j);
  return true;
}

// Der Chip nennt bei jedem Fehlversuch einen Grund. Den merken: fürs Display und für die Prüfung am PC.
static void wlanEreignis(arduino_event_id_t ev, arduino_event_info_t info) {
  if (ev == ARDUINO_EVENT_WIFI_STA_GOT_IP) { z.wlanGrund = 0; return; }
  uint8_t g = info.wifi_sta_disconnected.reason;
  if (ev != ARDUINO_EVENT_WIFI_STA_DISCONNECTED || g == WIFI_REASON_ASSOC_LEAVE || g == z.wlanGrund) return;  // LEAVE = selbst getrennt
  z.wlanGrund = g;
  z.neuMalen = 1;
}
const char *wlanText() {
  switch (z.wlanGrund) {
    case 0: return "Ich suche das WLAN …";
    case WIFI_REASON_NO_AP_FOUND: return "WLAN nicht gefunden";
    case WIFI_REASON_4WAY_HANDSHAKE_TIMEOUT:
    case WIFI_REASON_HANDSHAKE_TIMEOUT:
    case WIFI_REASON_MIC_FAILURE:
    case WIFI_REASON_AUTH_FAIL: return "WLAN-Passwort falsch?";
    case WIFI_REASON_NO_AP_FOUND_W_COMPATIBLE_SECURITY:
    case WIFI_REASON_NO_AP_FOUND_IN_AUTHMODE_THRESHOLD: return "WLAN-Sicherheit passt nicht";
  }
  static char t[40];
  snprintf(t, sizeof t, "WLAN geht nicht (Grund %d)", z.wlanGrund);
  return t;
}

// WLAN neu verbinden. ganz = Funkteil aus und wieder an: hilft, wenn sich der Chip nach einem Router-Neustart festgefahren hat.
static void wlanNeu(bool ganz, const WlanNetz &n) {
  takt.zu();
  WiFi.disconnect();
  if (ganz) {
    WiFi.mode(WIFI_OFF);
    vTaskDelay(500);
    WiFi.mode(WIFI_STA);
    WiFi.setAutoReconnect(true);
    WiFi.setSleep(false);
  }
  WiFi.begin(n.ssid, *n.pw ? n.pw : nullptr);
}

// Welches gemerkte WLAN als Nächstes? Erst der Wunsch vom Display, sonst das stärkste in Reichweite; was gerade nicht ging, kommt nach hinten.
static bool wlanWaehlen(WlanNetz &ziel, const char *zuletzt) {
  WlanNetz k[MAX_NETZE];
  int n = netzeHolen(k);
  if (!n) return false;
  char wunsch[33];
  { Sperre s; kopie(wunsch, z.wlanWunsch); z.wlanWunsch[0] = 0; }
  int nimm = -1, war = -1;
  for (int i = 0; i < n; i++) {
    if (*wunsch && !strcmp(k[i].ssid, wunsch)) nimm = i;
    if (!strcmp(k[i].ssid, zuletzt)) war = i;
  }
  if (nimm < 0 && n == 1) nimm = 0;
  if (nimm < 0) {
    int best = -999, da = 0;
    if (!z.wlanSuche) {  // nicht, während das Display selbst sucht
      WiFi.setAutoReconnect(false);  // während eines Verbindungsversuchs lehnt der Chip die Suche ab
      WiFi.disconnect();
      delay(100);
      da = WiFi.scanNetworks();
      WiFi.setAutoReconnect(true);
    }
    for (int f = 0; f < da; f++)
      for (int i = 0; i < n; i++)
        if (WiFi.SSID(f) == k[i].ssid) {
          int g = WiFi.RSSI(f) - (i == war ? 200 : 0);
          if (g > best) { best = g; nimm = i; }
        }
    if (!z.wlanSuche) WiFi.scanDelete();
    if (nimm < 0) nimm = (war + 1) % n;  // keins zu sehen (oder versteckt): reihum
  }
  ziel = k[nimm];
  return true;
}

// Dem Server die Router ringsum nennen, daraus bestimmt er den Ort (Wetter). Einmal nach jedem Verbinden.
static bool funkSenden() {
  if (z.wlanSuche || arbeitLaeuft()) return false;
  int n = WiFi.scanNetworks(false, false, false, 120);
  if (n < 0) return false;
  String s;
  for (int i = 0; i < n && i < 20; i++) {
    const uint8_t *b = WiFi.BSSID(i);
    if (!b || WiFi.SSID(i).endsWith("_nomap")) continue;  // der Besitzer will nicht für Ortung benutzt werden
    char x[32];
    snprintf(x, sizeof x, "%s%02x%02x%02x%02x%02x%02x,%d,%d", s.length() ? ";" : "", b[0], b[1], b[2], b[3], b[4], b[5], (int)WiFi.RSSI(i), (int)WiFi.channel(i));
    s += x;
  }
  if (!z.wlanSuche) WiFi.scanDelete();
  return arbeitText("funk", "", s.c_str());
}

static bool netzeMelden = true;  // dem Server sagen, welche WLANs das Gerät kennt (nur die Namen)
static void netzTask(void *) {
  uint32_t warte = 1000, wlanSeit = 0, start = millis();
  uint32_t ohneServer = 0, serverPause = 180000;  // verbunden, aber der Server antwortet nicht: seit wann, und wann neu verbinden
  int versuche = 0, funk = 0;  // funk: so viele Versuche noch, die Router ringsum zu melden
  uint32_t funkAb = 0;
  bool verbunden = false;
  uint32_t liste = 0;
  static WlanNetz jetzt, k[MAX_NETZE];
  jetzt.ssid[0] = 0;
  for (;;) {
    if (!netzeHolen(k) || !einr.url.length()) { z.wlan = z.online = false; vTaskDelay(500); continue; }
    if (z.wlanSuche == 1) { vTaskDelay(100); continue; }  // während eines Verbindungsversuchs kann der Chip nicht suchen
    if (z.wlanSuche == 2) { z.wlanSuche = 0; if (WiFi.status() != WL_CONNECTED) verbunden = false; }
    if (liste != z.wlanStand) {  // Liste geändert: nur wechseln, wenn es das jetzige Netz trifft oder gewünscht ist
      liste = z.wlanStand;
      bool bleibt = false;
      int n = netzeHolen(k);
      for (int i = 0; i < n; i++) bleibt |= !strcmp(k[i].ssid, jetzt.ssid) && !strcmp(k[i].pw, jetzt.pw);
      Sperre s;
      if (!bleibt || (*z.wlanWunsch && strcmp(z.wlanWunsch, jetzt.ssid)) || WiFi.status() != WL_CONNECTED) verbunden = false;
      else z.wlanWunsch[0] = 0;
      netzeMelden = true;
    }
    if (!verbunden) {
      WlanNetz neu;
      if (!wlanWaehlen(neu, jetzt.ssid)) continue;
      jetzt = neu;
      { Sperre s; kopie(z.wlanName, jetzt.ssid); }
      versuche++;
      wlanNeu(versuche % 3 == 0, jetzt);  // jeder dritte Versuch mit Funkteil-Neustart
      verbunden = true;
      wlanSeit = millis();
      stand = 0;
    }
    if (WiFi.status() != WL_CONNECTED) {
      if (z.wlan) { z.neuMalen = 1; wlanSeit = millis(); }  // erst 20 s von selbst verbinden lassen
      z.wlan = z.online = false;
      ohneServer = 0;
      if (millis() - wlanSeit > 20000 && WiFi.scanComplete() != WIFI_SCAN_RUNNING) verbunden = false;  // ganz neu verbinden
      vTaskDelay(300);
    } else {
      if (!z.wlan) { z.wlan = true; z.neuMalen = 1; funk = 5; funkAb = millis(); }
      versuche = 0;
      if (taktEinmal()) {
        if (netzeMelden) netzeMelden = !arbeitMelden("netze", "");
        if (funk && millis() - funkAb > 15000) funk = funkSenden() ? 0 : funk - 1;  // erst die Seiten laden, die Suche stört das Funkteil kurz
        warte = 1000;
        ohneServer = 0;
        serverPause = 180000;
      } else {
        if (z.online && millis() - z.letzterServer > 40000) { z.online = false; z.neuMalen = 1; }
        stand = 0;
        if (z.abgemeldet) ohneServer = 0;  // der Server hat geantwortet, das WLAN ist in Ordnung
        else if (!ohneServer) ohneServer = millis();
        else if (millis() - ohneServer > serverPause) {  // „verbunden“, aber es kommt nichts durch
          versuche = 2;
          verbunden = false;
          ohneServer = 0;
          serverPause = min<uint32_t>(serverPause * 2, 1800000);
        }
        vTaskDelay(z.abgemeldet ? 15000 : warte);
        warte = min<uint32_t>(warte * 2, 15000);
      }
    }
    // Neue Firmware, die nach 5 Minuten nie einen Server sah: zurück zur alten
    if (!z.online && millis() - start > 300000) {
      esp_ota_img_states_t st;
      if (esp_ota_get_state_partition(esp_ota_get_running_partition(), &st) == ESP_OK && st == ESP_OTA_IMG_PENDING_VERIFY)
        esp_ota_mark_app_invalid_rollback_and_reboot();
    }
  }
}

// ---------------------------------------------------------------- Arbeit: Ereignisse, Sprechen, Töne (eigene Verbindung)
enum ArbeitArt : uint8_t { A_EREIGNIS, A_SPRECHEN, A_TON };  // text: am Gerät getippt, gehört dem Auftrag (free)
struct Auftrag { ArbeitArt art; char ev[12]; char id[48]; int wert; char *text; uint32_t nr; };
static QueueHandle_t arbeitQ, meldeQ = nullptr;  // Ereignisse gehen über eine eigene Verbindung, sonst müsste jedes Tippen warten, bis Jarvis ausgeredet hat
static volatile bool laeuft = false, sprechWartet = false;
static volatile uint32_t stoppNr = 0, dranNr = 0;  // jedes Stopp zählt hoch: gilt für alles, was davor beauftragt war
static bool stopp() { return dranNr != stoppNr; }
static bool ereignis(const Auftrag &a) { return xQueueSend(meldeQ ? meldeQ : arbeitQ, &a, 0) == pdTRUE; }

bool arbeitMelden(const char *ev, const char *id, int wert) {
  Auftrag a = {A_EREIGNIS, "", "", wert, nullptr, 0};
  kopie(a.ev, ev);
  kopie(a.id, id);
  return ereignis(a);
}
bool arbeitText(const char *ev, const char *id, const char *text) {
  Auftrag a = {A_EREIGNIS, "", "", 0, strdup(text), 0};
  kopie(a.ev, ev);
  kopie(a.id, id);
  if (a.text && ereignis(a)) return true;
  free(a.text);
  return false;
}
bool arbeitEingabe(const char *wohin, const char *text) { return arbeitText("eingabe", wohin, text); }
bool arbeitSprechen() {
  if (arbeitLaeuft()) return false;
  Auftrag a = {A_SPRECHEN, "", "", 0, nullptr, stoppNr};
  sprechWartet = true;
  if (!z.vor.mikroAus && tonStatus.mikro && z.online) { aufnahmeStart(); phaseSetzen(HOERT); }  // sofort, nicht erst, wenn der Task drankommt
  if (xQueueSend(arbeitQ, &a, 0) == pdTRUE) return true;
  aufnahmeEnde();
  sprechWartet = false;
  phaseSetzen(RUHE);
  return false;
}
bool arbeitTon(const char *id) {
  Auftrag a = {A_TON, "", "", 0, nullptr, stoppNr};
  kopie(a.id, id);
  return xQueueSend(arbeitQ, &a, 0) == pdTRUE;
}
void arbeitStopp() {
  stoppNr = stoppNr + 1;
  if (sprechWartet && !laeuft) { aufnahmeEnde(); phaseSetzen(RUHE); }
}
bool arbeitLaeuft() { return laeuft || sprechWartet; }

static void spielen(const char *id) {
  constexpr int N = 1024;
  static int16_t b[N];
  bool an = false;
  for (int teil = 0; !stopp(); teil++) {  // Satz für Satz: Der erste ist da, lange bevor die ganze Antwort gesprochen ist
    String pfad = String("/j/rund/ton?id=") + id;
    if (neuerServer) pfad += String("&teil=") + teil;
    int st = arbeit.anfrage("GET", pfad, nullptr, 0, "", 30000);
    if (st != 200) { arbeit.leeren(); break; }
    if (arbeit.laenge > 1 && !an) { an = true; phaseSetzen(SPRICHT); digitalWrite(P_VERSTAERKER, HIGH); }
    while (arbeit.laenge > 1 && !stopp()) {
      int m = arbeit.lesen((uint8_t *)b, sizeof b) / 2;
      if (m <= 0) break;
      float s = 0;
      for (int i = 0; i < m; i += 4) s += (float)b[i] * b[i];
      float l = sqrtf(s / (m / 4 + 1)) / 6000;
      z.laut = z.laut * 0.5f + (l > 1 ? 1 : l) * 0.5f;
      tonSpielen(b, m);
    }
    if (arbeit.laenge > 0) arbeit.zu();  // abgebrochen
    if (!neuerServer) break;
  }
  if (!an) return;
  static const int16_t still[1600] = {0};
  tonSpielen(still, 1600);
  delay(60);
  digitalWrite(P_VERSTAERKER, LOW);
}

static bool runde() {  // eine Frage und ihre Antwort; true = Jarvis wartet auf eine Antwort, gleich weiter zuhören
  if (z.vor.mikroAus) { hinweis("Mikrofon ist aus"); return false; }
  if (!tonStatus.mikro) { hinweis("Mikrofon nicht gefunden"); return false; }
  if (!aufnahmeAn()) { phaseSetzen(HOERT); aufnahmeStart(); }  // die erste Aufnahme läuft schon seit dem Antippen
  arbeit.oeffnen();  // schon beim Zuhören verbinden, dann geht das Senden sofort
  while (!stopp() && !aufnahmeFertig(z.vor.stille)) vTaskDelay(20);
  size_t n = aufnahmeEnde();
  if (stopp() || !aufnahmeGesprochen()) return false;
  phaseSetzen(DENKT);
  String id;
  bool weiter = false, klappt = false;
  if (arbeit.anfrage("POST", "/j/rund/sprich", (const uint8_t *)aufnahmePuffer(), n * 2, "audio/l16", 30000) == 200) {
    char *b = arbeit.alles();
    cJSON *j = b ? cJSON_Parse(b) : nullptr;
    if (j) id = txt(j, "id");
    cJSON_Delete(j);
    free(b);
  } else {
    arbeit.leeren();
  }
  uint32_t t0 = millis();
  while (id.length() && !stopp() && millis() - t0 < 180000) {
    if (arbeit.anfrage("GET", "/j/rund/antwort?id=" + id, nullptr, 0, "", 40000) != 200) { arbeit.leeren(); break; }
    char *b = arbeit.alles();
    cJSON *j = b ? cJSON_Parse(b) : nullptr;
    free(b);
    if (!j) break;
    bool fertig = zahl(j, "fertig", 0);
    if (fertig) {
      klappt = true;
      weiter = zahl(j, "weiter", 0);
      const char *seite = txt(j, "seite");
      if (*seite) { Sperre s; kopie(z.zeige, seite); z.neuMalen = 1; }
      String ton = txt(j, "ton");
      cJSON_Delete(j);
      if (ton.length() && !stopp()) spielen(ton.c_str());
      break;
    }
    cJSON_Delete(j);
  }
  if (stopp()) {
    arbeit.zu();
    if (id.length()) arbeitMelden("stopp", id.c_str());
  } else if (!klappt) {
    phaseSetzen(FEHLER);
    hinweis("Jarvis antwortet nicht");
    delay(1500);
  }
  return weiter && !stopp();
}

static void finden() {
  phaseSetzen(MELDUNG);
  hinweis("Hier bin ich!", 9000);
  tonLautstaerke(90);
  for (int i = 0; i < 6 && !stopp(); i++) { tonPieps(880, 180); tonPieps(1320, 220); delay(700); }
  digitalWrite(P_VERSTAERKER, LOW);
  tonLautstaerke(z.vor.laut);
}

static void senden(Leitung &l, Auftrag &a) {
  cJSON *j = cJSON_CreateObject();
  cJSON_AddStringToObject(j, "ev", a.ev);
  cJSON_AddStringToObject(j, "id", a.id);
  cJSON_AddNumberToObject(j, "wert", a.wert);
  if (a.text) { cJSON_AddStringToObject(j, "text", a.text); free(a.text); }
  if (!strcmp(a.ev, "netze")) {
    static WlanNetz k[MAX_NETZE];
    int n = netzeHolen(k);
    cJSON *liste = cJSON_AddArrayToObject(j, "netze");
    for (int i = 0; i < n; i++) cJSON_AddItemToArray(liste, cJSON_CreateString(k[i].ssid));
    char an[33];
    { Sperre s; kopie(an, z.wlanName); }
    cJSON_AddStringToObject(j, "an", an);
  }
  char *t = cJSON_PrintUnformatted(j);
  if (z.wlan) { l.anfrage("POST", "/j/rund/ereignis", (const uint8_t *)t, strlen(t)); l.leeren(); }
  cJSON_free(t);
  cJSON_Delete(j);
}

static void arbeitTask(void *) {
  Auftrag a;
  for (;;) {
    if (xQueueReceive(arbeitQ, &a, portMAX_DELAY) != pdTRUE) continue;
    if (a.art == A_EREIGNIS) { senden(arbeit, a); continue; }
    dranNr = a.nr;
    laeuft = true;
    if (a.art == A_SPRECHEN) sprechWartet = false;
    arbeit.abbruch = stopp;
    if (stopp()) {}  // inzwischen abgebrochen
    else if (a.art == A_TON) { if (!strcmp(a.id, "finden")) finden(); else spielen(a.id); }
    else if (!z.online) hinweis("Keine Verbindung zu Jarvis");
    else for (int i = 0; i < 8 && runde(); i++) {}
    arbeit.abbruch = nullptr;
    aufnahmeEnde();
    wachGehoert = false;
    laeuft = false;
    if (!sprechWartet) phaseSetzen(RUHE);  // sonst hört es gleich zu: runde() beginnt eine neue Aufnahme
  }
}

// Ereignisse (Tippen, Lautstärke …). Die Verbindung bleibt offen: Neu aufbauen kostet mit Verschlüsselung bis zu einer Sekunde.
static void meldeTask(void *) {
  Auftrag a;
  uint32_t zuletzt = 0;
  for (;;) {
    bool da = xQueueReceive(meldeQ, &a, pdMS_TO_TICKS(10000)) == pdTRUE;
    if (da && strcmp(a.ev, "wach")) senden(melde, a);
    else if (!z.online) continue;
    else if (da) { melde.oeffnen(); continue; }
    else if (millis() - zuletzt < 40000) continue;  // der Server schließt nach 75 s ohne Anfrage
    else { melde.anfrage("GET", "/j/rund/antwort?id=0"); melde.leeren(); }
    zuletzt = millis();
  }
}
void netzWach() {
  if (!meldeQ || uxQueueMessagesWaiting(meldeQ)) return;
  Auftrag a = {A_EREIGNIS, "wach", "", 0, nullptr, 0};
  xQueueSend(meldeQ, &a, 0);
}
void netzMehr() {
  if (heap_caps_get_largest_free_block(MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT) < 30000) return;  // dann wie früher alles über eine Verbindung
  QueueHandle_t q = xQueueCreate(12, sizeof(Auftrag));
  if (!q) return;
  meldeQ = q;
  if (xTaskCreatePinnedToCore(meldeTask, "melde", 12288, nullptr, 3, nullptr, 0) == pdPASS) return;
  meldeQ = nullptr;
  vQueueDelete(q);
}

static void *psCalloc(size_t n, size_t g) {  // TLS-Puffer in den großen Speicher, sonst reicht der kleine nicht für zwei Verbindungen
  void *p = heap_caps_calloc(n, g, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT);
  return p ? p : heap_caps_calloc(n, g, MALLOC_CAP_8BIT);
}

void netzStart() {
  mbedtls_platform_set_calloc_free(psCalloc, heap_caps_free);
  arbeitQ = xQueueCreate(12, sizeof(Auftrag));
  WiFi.persistent(false);
  WiFi.onEvent(wlanEreignis, ARDUINO_EVENT_WIFI_STA_DISCONNECTED);
  WiFi.onEvent(wlanEreignis, ARDUINO_EVENT_WIFI_STA_GOT_IP);
  WiFi.mode(WIFI_STA);
  WiFi.setHostname((String("jarvis-rund-") + geraeteId().substring(8)).c_str());
  WiFi.setAutoReconnect(true);
  WiFi.setSleep(false);
  xTaskCreatePinnedToCore(netzTask, "netz", 12288, nullptr, 3, nullptr, 0);
  xTaskCreatePinnedToCore(arbeitTask, "arbeit", 12288, nullptr, 3, nullptr, 0);
}
