// Was das Display selbst malt, damit es auch ohne Jarvis-Server geht: WLAN-Liste und Tastatur.
// Alles hier läuft in der Hauptschleife (loop), nur die WLAN-Liste teilt es sich mit dem Netz-Task (Sperre).
#include <WiFi.h>
#include "geraet.h"
#include "schrift.h"
#include "tastatur.h"

enum Wo : uint8_t { ZU, LISTE, NETZ, TASTEN };
enum Wofuer : uint8_t { F_PASSWORT, F_NAME, F_SERVER };
static Wo wo = ZU;
static Wofuer wofuer;
static uint16_t *flaeche = nullptr;  // ganzes Bild im großen Speicher, nur solange etwas offen ist
static Tastatur tasten;
static char ziel[16], gewaehlt[33];
static bool sicher = false, frisch = false;
static uint32_t benutzt = 0, gemalt = 0;
static int blatt = 0;

struct Fund { char ssid[33]; int8_t rssi; bool offen; };
static Fund funde[20];
static int nFunde = 0;
static uint8_t suche = 0;  // 0 nichts, 1 Verbindungsversuche anhalten, 2 läuft
static uint32_t sucheSeit = 0;

struct Zeile { const char *t; char rechts[14]; uint8_t art; int i; };  // art: 0 gemerkt, 1 gefunden, 2 anderes, 3 neu suchen
static Zeile zeilen[MAX_NETZE + 22];
static WlanNetz netze[MAX_NETZE];
static int nNetze = 0, nZeilen = 0;

bool lokalOffen() { return wo != ZU; }

static bool auf(Wo w) {
  if (!flaeche) flaeche = (uint16_t *)ps_malloc(BREIT * HOCH * 2);
  if (!flaeche) { hinweis("Zu wenig Speicher"); return false; }
  wo = w;
  frisch = true;
  benutzt = millis();
  return true;
}
void lokalZu() {
  if (suche == 2) WiFi.scanDelete();
  if (suche) { WiFi.setAutoReconnect(true); z.wlanSuche = 2; suche = 0; }
  memset(tasten.text, 0, sizeof tasten.text);  // Passwort nicht liegen lassen
  free(flaeche);
  flaeche = nullptr;
  wo = ZU;
  z.neuMalen = 1;
}

static void sucheStart() {
  if (suche || z.wlanSuche) return;
  z.wlanSuche = 1;  // der Netz-Task verbindet so lange nicht neu, sonst lehnt der Chip die Suche ab
  suche = 1;
  sucheSeit = millis();
  if (WiFi.status() != WL_CONNECTED) { WiFi.setAutoReconnect(false); WiFi.disconnect(); }
  frisch = true;
}
static void sucheTakt() {
  if (!suche) return;
  if (suche == 1) {
    if (millis() - sucheSeit < 900) return;
    WiFi.scanNetworks(true);
    suche = 2;
    return;
  }
  int n = WiFi.scanComplete();
  if (n == WIFI_SCAN_RUNNING && millis() - sucheSeit < 15000) return;
  nFunde = 0;
  for (int i = 0; i < n && nFunde < 20; i++) {  // nach Stärke sortiert, jeder Name einmal
    String s = WiFi.SSID(i);
    bool da = !s.length() || s.length() > 32;
    for (int k = 0; k < nFunde && !da; k++) da = s == funde[k].ssid;
    if (da) continue;
    Fund &f = funde[nFunde++];
    strlcpy(f.ssid, s.c_str(), sizeof f.ssid);
    f.rssi = WiFi.RSSI(i);
    f.offen = WiFi.encryptionType(i) == WIFI_AUTH_OPEN;
  }
  WiFi.scanDelete();
  WiFi.setAutoReconnect(true);
  z.wlanSuche = 2;
  suche = 0;
  frisch = true;
}

void wlanOeffnen() {
  blatt = 0;
  if (auf(LISTE)) sucheStart();
}
static void tippen(Wofuer w, const char *titel, bool geheim, bool zahl, int max) {
  wofuer = w;
  tasten.farbe = z.vor.farbe[RUHE];
  tasten.start(titel, "", geheim, zahl, max);
  auf(TASTEN);
}
void eingabeOeffnen(const char *was, bool zahl) {  // "einkauf:Einkauf" = Ziel beim Server und Überschrift
  const char *d = strchr(was, ':');
  strlcpy(ziel, was, min(sizeof ziel, d ? (size_t)(d - was + 1) : sizeof ziel));
  if (!z.online) { hinweis("Keine Verbindung zu Jarvis"); return; }
  tippen(F_SERVER, d ? d + 1 : "Frage an Jarvis", false, zahl, zahl ? 4 : 200);
}

// ---------------------------------------------------------------- Malen
static void zeilenBauen() {
  nNetze = netzeHolen(netze);
  char an[33] = "";
  { Sperre s; if (z.wlan) strlcpy(an, z.wlanName, sizeof an); }
  nZeilen = 0;
  for (int i = 0; i < nNetze; i++) {
    Zeile &r = zeilen[nZeilen++] = {netze[i].ssid, "gemerkt", 0, i};
    if (!strcmp(netze[i].ssid, an)) strcpy(r.rechts, "verbunden");
  }
  for (int i = 0; i < nFunde; i++) {
    bool da = false;
    for (int k = 0; k < nNetze; k++) da |= !strcmp(netze[k].ssid, funde[i].ssid);
    if (da) continue;
    zeilen[nZeilen] = {funde[i].ssid, "", 1, i};
    strcpy(zeilen[nZeilen++].rechts, funde[i].rssi > -60 ? "stark" : funde[i].rssi > -75 ? "mittel" : "schwach");
  }
  zeilen[nZeilen++] = {"Anderes WLAN …", "", 2, 0};
  zeilen[nZeilen++] = {suche ? "Suche läuft …" : "Neu suchen", "", 3, 0};
}
static void kurzText(Streifen &s, const char *t, int xm, int y, int platz, uint32_t f) {
  char b[70];
  strlcpy(b, t, sizeof b);
  int n = strlen(b);
  if (textBreite(KLEIN, b) > platz) {
    while (n > 0) {
      while (n > 0 && ((uint8_t)b[--n] & 0xC0) == 0x80) {}
      strcpy(b + n, "…");
      if (textBreite(KLEIN, b) <= platz) break;
    }
  }
  text(s, KLEIN, b, xm, y, f, 255);
}
static void pfeil(Streifen &s, int x, int y, int r, uint32_t f) {  // r < 0 zeigt nach links
  linie(s, x - r / 2, y - abs(r), x + r / 2, y, 3.5f, f, 255);
  linie(s, x + r / 2, y, x - r / 2, y + abs(r), 3.5f, f, 255);
}
constexpr int JE = 4;
static int blaetter() { return max(1, (nZeilen + JE - 1) / JE); }
static void bild() {
  Streifen s = {flaeche, 0, HOCH};
  memset(flaeche, 0, BREIT * HOCH * 2);
  uint32_t ak = z.vor.farbe[RUHE], hell = 0xE8F6FF, matt = 0x7EA3B8, karte = 0x12303E;
  if (wo == TASTEN) { tasten.malen(s); return; }
  kurzText(s, wo == LISTE ? "WLAN" : gewaehlt, 236, 58, 220, ak);
  pfeil(s, wo == LISTE ? 180 : 106, 48, -10, ak);
  if (wo == LISTE) {
    zeilenBauen();
    blatt = constrain(blatt, 0, blaetter() - 1);
    text(s, KLEIN, z.wlan ? (z.online ? "Mit Jarvis verbunden" : "WLAN geht, Jarvis nicht") : nNetze ? wlanText() : "Noch kein WLAN", 233, 98, matt, 255);
    for (int i = 0; i < JE && blatt * JE + i < nZeilen; i++) {
      Zeile &r = zeilen[blatt * JE + i];
      int y = 116 + i * 66, w = i == 3 ? 380 : 410;
      bool an = !strcmp(r.rechts, "verbunden");
      rechteck(s, 233 - w / 2, y, w, 58, 20, an ? ak : karte, an ? 110 : 255);
      int rb = *r.rechts ? textBreite(KLEIN, r.rechts) + 14 : 0, platz = w - 44 - rb;
      int tb = min(textBreite(KLEIN, r.t), platz);
      kurzText(s, r.t, 233 - w / 2 + 22 + tb / 2, y + 39, platz, r.art >= 2 ? ak : hell);
      if (rb) text(s, KLEIN, r.rechts, 233 + w / 2 - 22 - (rb - 14) / 2, y + 39, an ? hell : matt, 255);
    }
    if (blaetter() > 1) {
      char t[12];
      snprintf(t, sizeof t, "%d / %d", blatt + 1, blaetter());
      text(s, KLEIN, t, 233, 425, matt, 255);
      pfeil(s, 156, 415, -11, hell);
      pfeil(s, 310, 415, 11, hell);
    }
  } else {
    const char *k[3] = {"Verbinden", "Passwort ändern", sicher ? "Wirklich vergessen?" : "Vergessen"};
    for (int i = 0; i < 3; i++) {
      rechteck(s, 73, 128 + i * 82, 320, 66, 30, i == 2 && sicher ? 0xEF4444 : i ? karte : ak, i ? 255 : 230);
      text(s, KLEIN, k[i], 233, 171 + i * 82, i ? hell : 0x04101A, 255);
    }
  }
}

const uint16_t *lokalBild() {
  if (wo == ZU) return nullptr;
  if (frisch || millis() - gemalt > 1000) { bild(); frisch = false; }
  gemalt = millis();
  return flaeche;
}
bool lokalNeu() { return frisch || (wo == LISTE && millis() - gemalt > 1000); }

// ---------------------------------------------------------------- Bedienen
static void verbinden(const char *ssid, const char *pw) {
  if (!netzMerken(ssid, pw, true)) { hinweis("Liste voll, erst eins vergessen", 4000); return; }
  char t[64];
  snprintf(t, sizeof t, "Verbinde mit %.24s …", ssid);
  hinweis(t, 4000);
  auf(LISTE);
}
static void fertig() {
  if (wofuer == F_PASSWORT) {
    if (strlen(tasten.text) < 8) { hinweis("Mindestens 8 Zeichen", 2500); return; }
    char pw[65];
    strlcpy(pw, tasten.text, sizeof pw);
    verbinden(gewaehlt, pw);
    memset(pw, 0, sizeof pw);
    memset(tasten.text, 0, sizeof tasten.text);
  } else if (wofuer == F_NAME) {
    if (!*tasten.text) return;
    strlcpy(gewaehlt, tasten.text, sizeof gewaehlt);
    tippen(F_PASSWORT, "Passwort", true, false, 63);
  } else {
    if (!*tasten.text) return;
    bool ok = arbeitEingabe(ziel, tasten.text);
    lokalZu();
    hinweis(ok ? "Gesendet" : "Gerade nicht möglich", 1500);
  }
}
static void getippt(int x, int y) {
  if (y < 76) { if (wo == LISTE) lokalZu(); else auf(LISTE); return; }
  if (wo == LISTE) {
    if (y > 382) {
      if (blaetter() > 1) { blatt = (blatt + (x < 233 ? blaetter() - 1 : 1)) % blaetter(); frisch = true; }
      return;
    }
    int i = (y - 112) / 66 + blatt * JE;
    if (y < 112 || i >= nZeilen) return;
    Zeile &r = zeilen[i];
    if (r.art == 0) { strlcpy(gewaehlt, r.t, sizeof gewaehlt); sicher = false; auf(NETZ); }
    else if (r.art == 1) {
      strlcpy(gewaehlt, r.t, sizeof gewaehlt);
      if (funde[r.i].offen) verbinden(gewaehlt, ""); else tippen(F_PASSWORT, "Passwort", true, false, 63);
    } else if (r.art == 2) tippen(F_NAME, "WLAN-Name", false, false, 32);
    else sucheStart();
    return;
  }
  int i = (y - 120) / 82;
  if (y < 120 || i > 2) return;
  if (i == 0) { netzWaehlen(gewaehlt); hinweis("Verbinde …", 3000); auf(LISTE); }
  else if (i == 1) tippen(F_PASSWORT, "Passwort", true, false, 63);
  else if (!sicher) { sicher = true; frisch = true; }
  else { netzVergessen(gewaehlt); auf(LISTE); }
}

void lokalFinger(int x, int y, bool unten) {
  static bool lag = false;
  static int x0, y0, x1, y1;
  benutzt = millis();
  if (wo == TASTEN) {
    lag = false;
    Tastatur::Ergebnis e = tasten.finger(x, y, unten, millis());
    if (e != Tastatur::NICHTS) frisch = true;
    if (e == Tastatur::FERTIG) fertig();
    else if (e == Tastatur::ABBRUCH) { if (wofuer == F_SERVER) lokalZu(); else auf(LISTE); }
    return;
  }
  if (unten) {
    if (!lag) { lag = true; x0 = x; y0 = y; }
    x1 = x;
    y1 = y;
    return;
  }
  if (!lag) return;
  lag = false;
  int dx = x1 - x0, dy = y1 - y0;
  if (abs(dx) < 25 && abs(dy) < 25) getippt(x0, y0);
  else if (abs(dx) > 55 || abs(dy) > 55) {
    if (wo == NETZ) { if (dx > 55) auf(LISTE); }
    else if (abs(dx) > abs(dy) && dx > 0 && blatt == 0) lokalZu();
    else { blatt = (blatt + ((abs(dx) > abs(dy) ? dx : dy) < 0 ? 1 : blaetter() - 1)) % blaetter(); frisch = true; }
  }
}

void lokalTakt() {
  sucheTakt();
  if (wo != ZU && millis() - benutzt > 180000) lokalZu();
}
