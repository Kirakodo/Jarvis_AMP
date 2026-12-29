// Jarvis auf dem runden AMOLED-Display (Waveshare ESP32-S3-Touch-AMOLED-1.75, auch „-B“ mit Gehäuse).
// Hier: Anzeige, Finger und Taste. Bilder und Vorgaben kommen vom Jarvis-Server (netz.cpp).
#include <Arduino_GFX_Library.h>
#include <TouchDrvCSTXXX.hpp>
#include <Wire.h>
#include <time.h>
#include "geraet.h"
#include "schrift.h"

extern "C" bool verifyRollbackLater() { return true; }  // neue Firmware erst behalten, wenn sie den Server erreicht (netz.cpp)

Zustand z;
static Arduino_DataBus *bus = new Arduino_ESP32QSPI(P_LCD_CS, P_LCD_CLK, P_LCD_D0, P_LCD_D1, P_LCD_D2, P_LCD_D3);
static Arduino_CO5300 *lcd = new Arduino_CO5300(bus, P_LCD_RST, 0, BREIT, HOCH, 6, 0, 0, 0);
static TouchDrvCST92xx finger;
static bool fingerDa = false;
static uint16_t *streifen;
constexpr int STREIFEN = 16;

void phaseSetzen(Phase p, float laut) {
  z.phase = p;
  z.laut = laut;
  z.phaseSeit = millis();
  z.neuMalen = 1;
}
void hinweis(const char *t, uint32_t ms) {
  Sperre s;
  strlcpy(z.hinweis, t, sizeof z.hinweis);
  z.hinweisBis = millis() + ms;
  z.neuMalen = 1;
}

// ---------------------------------------------------------------- Seiten
static char seite[16] = "uhr";
static uint32_t letzteBeruehrung = 0;
static Flaeche druck;                // kurz aufleuchten
static uint32_t druckBis = 0;

static int finde(const char *id) {   // unter Sperre
  for (int i = 0; i < z.nSeiten; i++) if (!strcmp(z.seiten[i].id, id)) return i;
  return -1;
}
static void geheZu(const char *id) {
  if (!id || !*id) return;
  Sperre s;
  if (finde(id) < 0) return;
  strlcpy(seite, id, sizeof seite);
  strlcpy(z.zeigt, seite, sizeof z.zeigt);
  z.neuMalen = 1;
}

// ---------------------------------------------------------------- Malen
static void notUhr(Streifen &s, const tm &t) {
  char b[8];
  uint32_t weiss = 0xE6F6FF, grau = 0x7EA3B8;
  if (z.zeitDa) {
    snprintf(b, sizeof b, "%02d:%02d", t.tm_hour, t.tm_min);
    text(s, GROSS, b, 233, 270, weiss, 255);
  } else {
    text(s, KLEIN, "J.A.R.V.I.S.", 233, 210, weiss, 255);
  }
  WlanNetz netze[MAX_NETZE];
  const char *w = !einr.token.length() ? "Bitte am PC in Jarvis einrichten"
                  : !netzeHolen(netze) ? "Noch kein WLAN"
                  : z.abgemeldet ? "Abgemeldet: am PC neu einrichten"
                  : !z.wlan ? wlanText()
                  : !z.online ? "Ich suche Jarvis …" : "Einen Moment …";
  text(s, KLEIN, w, 233, 330, grau, 255);
  if (!z.wlan && einr.token.length()) {
    char name[33];
    { Sperre g; strlcpy(name, z.wlanName, sizeof name); }
    text(s, KLEIN, name, 233, 366, grau, 200);
    text(s, KLEIN, z.wlanGrund == 201 ? "nur 2,4 GHz möglich" : "Tippen: WLAN wählen", 233, 402, grau, 200);  // 201 = nicht gefunden
  }
}

static bool ohneBild = false;  // nur die Notfall-Uhr: Tippen öffnet dann die WLAN-Liste
static bool lebt = false;  // auf der Seite läuft eine Zeit: öfter malen
static void liveMalen(Streifen &s, const Live &l, double jetzt) {
  if (l.art != 2 && l.bis > l.von) {
    float voll = (jetzt - l.von) / (double)(l.bis - l.von), teil = constrain(l.art == 1 ? 1 - voll : voll, 0.004f, 1.0f);
    bogen(s, 222, 7, 0, 1, l.farbe, 40);
    bogen(s, 222, 7, 0, teil, l.farbe, 255);
  }
  if (l.art == 3) return;
  long sek = l.art == 1 ? (long)ceil(l.bis - jetzt) : (long)(jetzt - l.von);
  if (sek < 0) sek = 0;
  char t[16];
  if (sek >= 3600) snprintf(t, sizeof t, "%ld:%02ld:%02ld", sek / 3600, sek / 60 % 60, sek % 60);
  else snprintf(t, sizeof t, "%ld:%02ld", sek / 60, sek % 60);
  text(s, MITTEL, t, 233, l.y + (MITTEL.auf - MITTEL.ab) / 2, 0xE8F6FF, 255);
}

static void hinweisMalen(Streifen &s, const char *t) {
  int b = min(textBreite(KLEIN, t) + 44, 420);
  rechteck(s, 233 - b / 2, 372, b, 46, 23, 0x0B1624, 235);
  text(s, KLEIN, t, 233, 404, 0xE6F6FF, 255);
}
static void drehen(int &x, int &y);
static void lokalZeigen(const uint16_t *bild) {  // WLAN-Liste oder Tastatur, schon fertig gemalt: nur noch drehen und ans Display
  char hin[64] = "";
  { Sperre g; if (z.hinweis[0] && (int32_t)(z.hinweisBis - millis()) > 0) strlcpy(hin, z.hinweis, sizeof hin); }
  for (int y = 0; y < HOCH; y += STREIFEN) {
    int h = min(STREIFEN, HOCH - y);
    if (!z.vor.drehung) memcpy(streifen, bild + y * BREIT, BREIT * h * 2);
    else
      for (int j = 0; j < h; j++)
        for (int i = 0; i < BREIT; i++) {
          int a = i, b = y + j;
          drehen(a, b);
          streifen[j * BREIT + i] = bild[b * BREIT + a];
        }
    Streifen s = {streifen, y, h};
    if (hin[0]) hinweisMalen(s, hin);
    lcd->draw16bitRGBBitmap(0, y, streifen, BREIT, h);
  }
}

static void malen() {
  if (const uint16_t *eigen = lokalBild()) { lokalZeigen(eigen); return; }
  static Vorgaben v;                 // Kopie, damit die Sperre nur kurz gilt
  static Flaeche d;
  const uint16_t *bild = nullptr;
  char hin[64] = "";
  bool uhr;
  Live live;
  time_t jetzt = time(nullptr);
  {
    Sperre s;
    v = z.vor;
    d = druck;
    int i = finde(seite);
    if (i < 0) { strlcpy(seite, "uhr", sizeof seite); strlcpy(z.zeigt, seite, sizeof z.zeigt); i = finde("uhr"); }
    if (i >= 0) {
      Seite &p = z.seiten[i];
      if (p.live) { live.art = p.live; live.von = p.liveVon; live.bis = p.liveBis; live.farbe = p.liveFarbe; live.y = p.liveY; }
      if (p.v2[0] && jetzt >= (time_t)p.ab2) bild = bildDa(p.v2);
      if (!bild && !(p.bis && jetzt > (time_t)p.bis)) bild = bildDa(p.v);
    }
    uhr = !strcmp(seite, "uhr");
    if (z.hinweis[0] && (int32_t)(z.hinweisBis - millis()) > 0) strlcpy(hin, z.hinweis, sizeof hin);
  }
  lebt = live.art != 0;
  ohneBild = !bild;
  time_t ort = jetzt + v.versatz;
  tm t;
  gmtime_r(&ort, &t);
  timeval tv;
  gettimeofday(&tv, nullptr);
  float sek = t.tm_sec + tv.tv_usec / 1e6f, sZeit = (millis() % 3600000) / 1000.0f;
  // Schutz gegen Einbrennen: das ganze Bild wandert jede Minute um ein paar Punkte
  static const int8_t WEG[8][2] = {{0, 0}, {2, 1}, {3, 3}, {1, 4}, {-1, 3}, {-3, 1}, {-3, -2}, {0, -3}};
  int vx = 0, vy = 0;
  if (v.schutz && uhr) { vx = WEG[(jetzt / 60) % 8][0]; vy = WEG[(jetzt / 60) % 8][1]; }
  Phase ph = z.phase;
  bool lautZeigen = (int32_t)(z.lautZeigen - millis()) > 0;

  for (int y = 0; y < HOCH; y += STREIFEN) {
    int h = min(STREIFEN, HOCH - y);
    Streifen s = {streifen, y, h};
    if (bild) {
      for (int j = 0; j < h; j++) {
        uint16_t *ziel = streifen + j * BREIT;
        int q = y + j - vy;
        if (q < 0 || q >= HOCH) { memset(ziel, 0, BREIT * 2); continue; }
        const uint16_t *z0 = bild + q * BREIT;
        if (vx >= 0) { memset(ziel, 0, vx * 2); memcpy(ziel + vx, z0, (BREIT - vx) * 2); }
        else { memcpy(ziel, z0 - vx, (BREIT + vx) * 2); memset(ziel + BREIT + vx, 0, -vx * 2); }
      }
    } else {
      memset(streifen, 0, BREIT * h * 2);
      notUhr(s, t);
    }
    if (bild && uhr) {
      float dreh = v.drehung / 360.0f;
      if (v.sekundenZeiger) {
        float w = (sek / 60 + dreh) * 6.2831853f, sx = sinf(w), sy = -cosf(w);
        linie(s, MITTE + vx - sx * 26, MITTE + vy - sy * 26, MITTE + vx + sx * 178, MITTE + vy + sy * 178, 3, v.zeigerFarbe, 255);
      }
      float r = 229 - v.randDicke / 2.0f;
      if (v.rand == 1) bogen(s, r, v.randDicke, dreh, dreh + max(0.002f, sek / 60), v.randFarbe, 230);
      else if (v.rand == 2) bogen(s, r, v.randDicke, dreh, dreh + max(0.004f, (t.tm_min + sek / 60) / 60), v.randFarbe, 230);
      else if (v.rand == 3) bogen(s, r, v.randDicke, dreh, dreh + max(0.004f, (t.tm_hour % 12 + t.tm_min / 60.0f) / 12), v.randFarbe, 230);
      else if (v.rand == 4) bogen(s, r, v.randDicke, 0, 1, v.randFarbe, 110);
    }
    if (bild && live.art) liveMalen(s, live, tv.tv_sec + tv.tv_usec / 1e6);
    if ((int32_t)(druckBis - millis()) > 0) rechteck(s, d.x, d.y, d.w, d.h, 22, 0xFFFFFF, 38);
    if (lautZeigen) ringMalen(s, v.ring, LAUTSTAERKE, 0, v.laut / 100.0f, v.farbe[LAUTSTAERKE]);
    else if (ph != RUHE && (v.ringAn || ph == LADEN)) ringMalen(s, v.ring, ph, sZeit, z.laut, v.farbe[ph]);
    else if (v.mikroAus && v.ringAn && uhr) bogen(s, 227, 3, 0, 1, v.farbeMikro, 200);
    else if (v.ringRuhe && uhr && !v.rand) ringMalen(s, v.ring, RUHE, 0, 1, v.farbe[RUHE]);
    if (hin[0]) hinweisMalen(s, hin);
    lcd->draw16bitRGBBitmap(0, y, streifen, BREIT, h);
  }
}

// ---------------------------------------------------------------- Bedienen
static void tun(const char *was) {   // Aktion aus Antippen, Wischen, Taste
  if (!*was || !strcmp(was, "nichts")) return;
  if (lokalOffen()) {  // Taste oder Schütteln, während WLAN-Liste oder Tastatur offen ist: nur schließen, sonst ginge Getipptes verloren
    if (was != z.vor.schuetteln) lokalZu();
    return;
  }
  if (!strcmp(was, "sprechen")) {
    if (arbeitLaeuft()) arbeitStopp(); else arbeitSprechen();
  } else if (!strcmp(was, "lokal:wlan")) {
    wlanOeffnen();
  } else if (!strncmp(was, "tipp:", 5) || !strncmp(was, "zahl:", 5)) {
    eingabeOeffnen(was + 5, was[0] == 'z');
  } else if (!strncmp(was, "seite:", 6)) {
    geheZu(was + 6);
  } else if (!strncmp(was, "laut:", 5) || !strncmp(was, "hell:", 5)) {  // sofort am Gerät, der Server zieht nach
    bool l = was[0] == 'l';
    int w;
    {
      Sperre s;
      int &x = l ? z.vor.laut : z.vor.hell;
      x = constrain(x + atoi(was + 5), l ? 0 : 5, 100);
      w = x;
    }
    if (l) { tonLautstaerke(w); z.lautZeigen = millis() + 1500; }
    arbeitMelden(l ? "laut" : "hell", "", w);
  } else if (!strcmp(was, "mikro")) {
    bool aus;
    { Sperre s; aus = z.vor.mikroAus = !z.vor.mikroAus; }
    if (aus && arbeitLaeuft()) arbeitStopp();
    hinweis(aus ? "Mikrofon aus" : "Mikrofon an", 2000);
    arbeitMelden("mikro", "", aus);
  } else {
    if (!strncmp(was, "klingel:", 8) && arbeitLaeuft()) arbeitStopp();  // sofort still
    arbeitMelden("tippen", was);
  }
  z.neuMalen = 1;
}

static void drehen(int &x, int &y) {  // Finger auf das (vom Server gedrehte) Bild umrechnen
  int a = x, b = y;
  switch (z.vor.drehung) {
    case 90: x = b; y = 465 - a; break;
    case 180: x = 465 - a; y = 465 - b; break;
    case 270: x = 465 - b; y = a; break;
  }
}

static uint32_t tippSeit = 0;
static void getippt(int x, int y) {
  Flaeche f;
  bool da = false;
  {
    Sperre s;
    int i = finde(seite);
    if (i >= 0)
      for (int k = 0; k < z.seiten[i].n && !da; k++) {
        f = z.seiten[i].f[k];
        da = x >= f.x && x < f.x + f.w && y >= f.y && y < f.y + f.h;
      }
    if (da && z.vor.drehung == 0) { druck = f; druckBis = millis() + 160; }
  }
  if (ohneBild && !z.wlan && einr.token.length()) { wlanOeffnen(); return; }
  if (da) { tun(f.id); return; }
  if (arbeitLaeuft()) { arbeitStopp(); return; }
  if (strcmp(seite, "uhr")) return;
  if (!z.vor.doppelt[0]) { tun(z.vor.tippen); return; }
  if (tippSeit) { tippSeit = 0; tun(z.vor.doppelt); }  // zweites Tippen
  else tippSeit = millis();                            // kurz warten, ob noch eins kommt (tippTakt)
}
static void tippTakt() {
  if (tippSeit && millis() - tippSeit > 330) { tippSeit = 0; tun(z.vor.tippen); }
}

static void fingerTakt() {
  static bool unten = false, langDa = false, warLokal = false;
  static int x0, y0, x1, y1;
  static uint32_t seit = 0, zuletzt = 0;
  static uint32_t nochmal = 0;
  if (!fingerDa || millis() < nochmal) return;
  nochmal = millis() + 12;
  int16_t x[5], y[5];
  bool da = finger.getPoint(x, y, 1) > 0;
  uint32_t t = millis();
  if (da) {
    int px = constrain(x[0], 0, 465), py = constrain(y[0], 0, 465);
    drehen(px, py);
    zuletzt = letzteBeruehrung = t;
    if (lokalOffen()) { if (unten) return; warLokal = true; x1 = px; y1 = py; lokalFinger(px, py, true); return; }  // unten: lag schon vor dem Öffnen
    if (warLokal) return;  // eben geschlossen, der Finger liegt noch
    x1 = px;
    y1 = py;
    if (!unten) { unten = true; langDa = false; x0 = px; y0 = py; seit = t; }
    if (!langDa && t - seit > 650 && abs(x1 - x0) < 25 && abs(y1 - y0) < 25) { langDa = true; if (ohneBild && !z.wlan && einr.token.length()) wlanOeffnen(); else tun(z.vor.lang); }
  } else if (warLokal && t - zuletzt > 45) {
    unten = false;
    warLokal = false;
    if (lokalOffen()) lokalFinger(x1, y1, false);
  } else if (unten && t - zuletzt > 45) {
    unten = false;
    int dx = x1 - x0, dy = y1 - y0;
    if (langDa || lokalOffen()) return;
    if (abs(dx) < 25 && abs(dy) < 25) { getippt(x0, y0); return; }
    if (abs(dx) < 55 && abs(dy) < 55) return;
    char ziel[24] = "";
    bool da2 = false;
    {
      Sperre s;
      int i = finde(seite);
      if (i >= 0) {
        Seite &p = z.seiten[i];
        strlcpy(ziel, abs(dx) > abs(dy) ? (dx < 0 ? p.links : p.rechts) : (dy < 0 ? p.hoch : p.runter), sizeof ziel);
        da2 = finde(ziel) >= 0;
      }
    }
    if (da2) geheZu(ziel); else tun(ziel);  // Seite oder Befehl
  }
}

static void tasteTakt() {  // BOOT-Taste: kurz, doppelt und lang sind in Jarvis einstellbar
  static uint32_t seit = 0, einmal = 0;
  static bool lang = false;
  bool unten = digitalRead(P_BOOT) == LOW;
  uint32_t t = millis();
  if (unten && !seit) { seit = t; lang = false; }
  else if (unten && !lang && t - seit > 900) { lang = true; einmal = 0; letzteBeruehrung = t; tun(z.vor.tasteLang); }
  else if (!unten && seit) {
    if (!lang && t - seit > 30) {
      letzteBeruehrung = t;
      if (!z.vor.tasteDoppelt[0]) tun(z.vor.taste);
      else if (einmal) { einmal = 0; tun(z.vor.tasteDoppelt); }
      else einmal = t;
    }
    seit = 0;
  }
  if (einmal && !seit && t - einmal > 330) { einmal = 0; tun(z.vor.taste); }
}

// ---------------------------------------------------------------- Start
void setup() {
  z.schloss = xSemaphoreCreateMutex();
  z.seiten = (Seite *)ps_calloc(MAX_SEITEN, sizeof(Seite));
  usbStart();
  pinMode(P_BOOT, INPUT_PULLUP);
  if (!z.seiten) {  // ohne großen Speicher ist es ein anderes Board
    for (;;) { Serial.println("JARVIS {\"zu\":\"start\",\"fehler\":\"kein PSRAM\"}"); delay(3000); }
  }
  einrLaden();
  streifen = (uint16_t *)heap_caps_malloc(BREIT * STREIFEN * 2, MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT);
  Wire.begin(P_SDA, P_SCL, 100000);
  lcd->begin();
  lcd->fillScreen(0);
  lcd->setBrightness(160);
  bilderStart();
  malen();
  finger.setPins(P_TP_RST, P_TP_INT);
  fingerDa = finger.begin(Wire, 0x5A, P_SDA, P_SCL);
  if (fingerDa) { finger.setMaxCoordinates(BREIT, HOCH); finger.setMirrorXY(true, true); }
  netzStart();   // vor dem Ton: startet das Wachwort nicht, bleibt das Gerät trotzdem erreichbar
  tonStart();
  bilderMehr();  // erst jetzt ist klar, wie viel Speicher das Wachwort braucht
  teileTun = tun;
  teileStart();
}

void loop() {
  static uint32_t gemalt = 0;
  static int hell = -1;
  static long minute = -1;
  usbTakt();
  fingerTakt();
  tippTakt();
  tasteTakt();
  teileTakt();
  lokalTakt();
  if (z.wlanZeigen) { z.wlanZeigen = false; if (!lokalOffen()) wlanOeffnen(); }
  if (wachGehoert) {
    wachGehoert = false;
    if (!arbeitLaeuft() && !lokalOffen()) arbeitSprechen();
  }
  uint32_t t = millis();
  if (z.zeige[0]) {  // Seite vom Server verlangt: erst zeigen, wenn ihr Bild da ist
    bool da;
    { Sperre s; int i = finde(z.zeige); da = i >= 0 && bildDa(z.seiten[i].v); }
    if (da) { char id[16]; { Sperre s; strlcpy(id, z.zeige, sizeof id); z.zeige[0] = 0; } if (!strcmp(id, "klingel") && lokalOffen()) lokalZu(); geheZu(id); letzteBeruehrung = t; }
  }
  if (arbeitLaeuft()) letzteBeruehrung = t;
  if (strcmp(seite, "uhr") && z.vor.zurueck > 0 && t - letzteBeruehrung > z.vor.zurueck * 1000UL) geheZu("uhr");
  if (z.phase == MELDUNG && !arbeitLaeuft() && t - z.phaseSeit > 6000) phaseSetzen(RUHE);
  if (z.phase == FEHLER && !arbeitLaeuft() && t - z.phaseSeit > 5000) phaseSetzen(RUHE);
  if (z.vor.hell != hell) { hell = z.vor.hell; lcd->setBrightness(4 + hell * 251 / 100); }

  bool uhr = !strcmp(seite, "uhr");
  static bool warDruck = false, warLaut = false, warHinweis = false;
  bool istDruck = (int32_t)(druckBis - t) > 0, istLaut = (int32_t)(z.lautZeigen - t) > 0;
  bool istHinweis = z.hinweis[0] && (int32_t)(z.hinweisBis - t) > 0;
  if (istDruck != warDruck || istLaut != warLaut || istHinweis != warHinweis) z.neuMalen = 1;
  warDruck = istDruck; warLaut = istLaut; warHinweis = istHinweis;
  if (time(nullptr) / 60 != minute) { minute = time(nullptr) / 60; z.neuMalen = 1; }
  uint32_t pause = z.phase != RUHE ? 40 : (uhr && z.vor.sekundenZeiger) || lebt ? 200 : uhr && z.vor.rand == 1 ? 500 : 10000;
  if (lokalNeu()) z.neuMalen = 1;
  if (z.neuMalen || t - gemalt >= pause) { z.neuMalen = 0; gemalt = t; malen(); }
  delay(4);
}
