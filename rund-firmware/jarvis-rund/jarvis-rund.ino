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
  int i = finde(id);
  if (i < 0) return;
  if (strcmp(id, "uhr") && !bildDa(z.seiten[i].v)) { strlcpy(z.zeige, id, sizeof z.zeige); return; }  // lädt noch: kommt, sobald das Bild da ist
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
// Ans Display geht nur, was sich geändert hat: ganze Bilder streifenweise mit Prüfsumme, Animationen nur mit dem Stück, das sich bewegt.
static uint32_t summen[(HOCH + STREIFEN - 1) / STREIFEN];  // was in jedem Streifen gerade zu sehen ist, 0 = unbekannt
static void streifenRaus(int y, int h) {
  const uint32_t *w = (const uint32_t *)streifen;
  uint32_t p = 2166136261u;
  for (int n = BREIT * h / 2; n > 0; n--) { p = (p ^ *w++) * 16777619u; p ^= p >> 15; }
  p |= 1;
  uint32_t &war = summen[y / STREIFEN];
  if (war == p) return;
  war = p;
  lcd->draw16bitRGBBitmap(0, y, streifen, BREIT, h);
}
static void stueckRaus(int y, int h, int x0, int x1) {
  static uint16_t paket[1024];  // so viel schickt die Bibliothek auf einmal
  int w = x1 - x0, n = 0;
  summen[y / STREIFEN] = 0;
  lcd->startWrite();
  lcd->writeAddrWindow(x0, y, w, h);
  for (int j = 0; j < h; j++) {
    if (n + w > 1024) { bus->writePixels(paket, n); n = 0; }
    memcpy(paket + n, streifen + j * BREIT + x0, w * 2);
    n += w;
  }
  bus->writePixels(paket, n);
  lcd->endWrite();
}
// Zeile q des Bildes, um vx verschoben, Spalten x0..x1-1; außerhalb des Bildes schwarz
static void grundZeile(uint16_t *ziel, const uint16_t *bild, int q, int vx, int x0, int x1) {
  int a = max(x0, vx), e = min(x1, BREIT + vx);
  if (q < 0 || q >= HOCH || a >= e) { memset(ziel + x0, 0, (x1 - x0) * 2); return; }
  if (a > x0) memset(ziel + x0, 0, (a - x0) * 2);
  memcpy(ziel + a, bild + q * BREIT + a - vx, (e - a) * 2);
  if (x1 > e) memset(ziel + e, 0, (x1 - e) * 2);
}

static void lokalZeigen(const uint16_t *bild) {  // WLAN-Liste oder Tastatur, schon fertig gemalt: nur noch drehen und ans Display
  char hin[64] = "";
  int dreh;
  { Sperre g; dreh = z.vor.drehung; if (z.hinweis[0] && (int32_t)(z.hinweisBis - millis()) > 0) strlcpy(hin, z.hinweis, sizeof hin); }
  for (int y = 0; y < HOCH; y += STREIFEN) {
    int h = min(STREIFEN, HOCH - y);
    Streifen s = {streifen, y, h, dreh};
    bildStreifen(s, bild);
    if (hin[0]) hinweisMalen(s, hin);
    streifenRaus(y, h);
  }
}

// Was beim letzten Bild zu sehen war: Ist es noch dasselbe, reicht es, das Bewegte neu zu malen.
struct Zuletzt { const uint16_t *bild; int vx, vy; Phase ph; bool laut, zeiger; uint8_t live; int liveY; float x0, y0, x1, y1; };
static Zuletzt vorher = {};
static bool vorherGilt = false;

static void malen(bool ganz) {
  uint32_t beginn = micros();
  if (const uint16_t *eigen = lokalBild()) { vorherGilt = false; lokalZeigen(eigen); return; }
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
  bool lautZeigen = (int32_t)(z.lautZeigen - millis()) > 0, istDruck = (int32_t)(druckBis - millis()) > 0;

  Zuletzt neu = {bild, vx, vy, ph, lautZeigen, bild && uhr && v.sekundenZeiger, bild ? live.art : (uint8_t)0, live.art ? live.y : 0, 0, 0, 0, 0};
  if (neu.zeiger) {
    float w = (sek / 60 + v.drehung / 360.0f) * 6.2831853f, sx = sinf(w), sy = -cosf(w);
    neu.x0 = MITTE + vx - sx * 26;
    neu.y0 = MITTE + vy - sy * 26;
    neu.x1 = MITTE + vx + sx * 178;
    neu.y1 = MITTE + vy + sy * 178;
  }
  if (!vorherGilt || !bild || neu.bild != vorher.bild || vx != vorher.vx || vy != vorher.vy || ph != vorher.ph || lautZeigen != vorher.laut ||
      neu.zeiger != vorher.zeiger || neu.live != vorher.live || neu.liveY != vorher.liveY) ganz = true;
  float innen = 999;  // alles weiter außen bewegt sich
  if (!ganz) {
    if (lautZeigen || (ph != RUHE && (v.ringAn || ph == LADEN))) innen = ringInnen(v.ring);
    if (uhr && v.rand) innen = min(innen, 228.0f - v.randDicke);
    if (neu.live) innen = min(innen, 217.0f);
  }

  for (int y = 0; y < HOCH; y += STREIFEN) {
    int h = min(STREIFEN, HOCH - y), n = 0;
    Spanne teile[6];
    if (ganz) {
      teile[n++] = {0, BREIT};
    } else {
      if (innen < 233) n = ringSpannen(y, h, innen, teile, n);
      if (neu.live && neu.live != 3) {  // laufende Zeit in der Mitte, Platz für 0:00:00
        int hb = textBreite(MITTEL, "00:00:00") / 2 + 6, hh = (MITTEL.auf + MITTEL.ab) / 2 + 6;
        int xa = 233 - hb, ya = live.y - hh, xe = 233 + hb, ye = live.y + hh;
        drehHin(v.drehung, xa, ya);
        drehHin(v.drehung, xe, ye);
        if (max(ya, ye) >= y && min(ya, ye) < y + h) n = spanneDazu(teile, n, min(xa, xe), max(xa, xe) + 1);
      }
      if (neu.zeiger)
        for (const Zuletzt *k : {(const Zuletzt *)&vorher, (const Zuletzt *)&neu}) {  // wo der Zeiger war und wo er jetzt ist
          float yo = min(k->y0, k->y1), yu = max(k->y0, k->y1), a = max(yo, y - 3.0f), b = min(yu, y + h + 3.0f);
          if (a > b) continue;
          float m = yu - yo > 0.01f ? (k->x1 - k->x0) / (k->y1 - k->y0) : 0;
          float xa = yu - yo > 6 ? k->x0 + (a - k->y0) * m : k->x0, xb = yu - yo > 6 ? k->x0 + (b - k->y0) * m : k->x1;
          n = spanneDazu(teile, n, (int)min(xa, xb) - 4, (int)max(xa, xb) + 6);
        }
      if (!n) continue;
    }
    Streifen s = {streifen, y, h, v.drehung};
    if (bild) {
      for (int k = 0; k < n; k++)
        for (int j = 0; j < h; j++) grundZeile(streifen + j * BREIT, bild, y + j - vy, vx, teile[k].x0, teile[k].x1);
    } else {
      memset(streifen, 0, BREIT * h * 2);
      notUhr(s, t);
    }
    if (bild && uhr) {
      if (neu.zeiger) linie(s, neu.x0, neu.y0, neu.x1, neu.y1, 3, v.zeigerFarbe, 255);
      float r = 229 - v.randDicke / 2.0f;
      if (v.rand == 1) bogen(s, r, v.randDicke, 0, max(0.002f, sek / 60), v.randFarbe, 230);
      else if (v.rand == 2) bogen(s, r, v.randDicke, 0, max(0.004f, (t.tm_min + sek / 60) / 60), v.randFarbe, 230);
      else if (v.rand == 3) bogen(s, r, v.randDicke, 0, max(0.004f, (t.tm_hour % 12 + t.tm_min / 60.0f) / 12), v.randFarbe, 230);
      else if (v.rand == 4) bogen(s, r, v.randDicke, 0, 1, v.randFarbe, 110);
    }
    if (bild && live.art) liveMalen(s, live, tv.tv_sec + tv.tv_usec / 1e6);
    if (istDruck) rechteck(s, d.x, d.y, d.w, d.h, 22, 0xFFFFFF, 38);
    if (lautZeigen) ringMalen(s, v.ring, LAUTSTAERKE, 0, v.laut / 100.0f, v.farbe[LAUTSTAERKE]);
    else if (ph != RUHE && (v.ringAn || ph == LADEN)) ringMalen(s, v.ring, ph, sZeit, z.laut, v.farbe[ph]);
    else if (v.mikroAus && v.ringAn && uhr) bogen(s, 227, 3, 0, 1, v.farbeMikro, 200);
    else if (v.ringRuhe && uhr && !v.rand) ringMalen(s, v.ring, RUHE, 0, 1, v.farbe[RUHE]);
    if (hin[0]) hinweisMalen(s, hin);
    if (ganz) streifenRaus(y, h);
    else for (int k = 0; k < n; k++) stueckRaus(y, h, teile[k].x0, teile[k].x1);
  }
  vorher = neu;
  vorherGilt = true;
  uint32_t dauer = (micros() - beginn) / 1000;
  if (ganz) z.msBild = dauer; else z.msTeil = dauer;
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

// „Sprechen“ wartet nicht, ob noch ein zweites Tippen kommt: Zuhören beginnt sofort, kommt eins, wird es still verworfen.
static bool sofort(const char *was) { return !strcmp(was, "sprechen") && !z.vor.mikroAus && tonStatus.mikro && z.online && !lokalOffen(); }
constexpr uint32_t DOPPELT_MS = 330;

static bool aufFlaeche(int x, int y, Flaeche &f) {
  Sperre s;
  int i = finde(seite);
  if (i >= 0)
    for (int k = 0; k < z.seiten[i].n; k++) {
      f = z.seiten[i].f[k];
      if (x >= f.x && x < f.x + f.w && y >= f.y && y < f.y + f.h) return true;
    }
  return false;
}
static uint32_t tippSeit = 0;
static bool tippGetan = false;
static void getippt(int x, int y) {
  Flaeche f;
  bool da = aufFlaeche(x, y, f);
  uint32_t t = millis();
  if (da) { Sperre s; druck = f; druckBis = t + 120; }
  if (ohneBild && !z.wlan && einr.token.length()) { wlanOeffnen(); return; }
  if (da) { tippSeit = 0; tun(f.id); return; }
  if (tippSeit) {  // zweites Tippen
    bool getan = tippGetan;
    tippSeit = 0;
    if (getan) arbeitStopp();
    tun(z.vor.doppelt);
    return;
  }
  if (arbeitLaeuft()) { arbeitStopp(); return; }
  if (strcmp(seite, "uhr")) return;
  if (!z.vor.doppelt[0]) { tun(z.vor.tippen); return; }
  tippGetan = sofort(z.vor.tippen);
  if (tippGetan) tun(z.vor.tippen);
  tippSeit = t ? t : 1;  // kurz warten, ob noch eins kommt (tippTakt)
}
static void tippTakt() {
  if (tippSeit && millis() - tippSeit > DOPPELT_MS) { tippSeit = 0; if (!tippGetan) tun(z.vor.tippen); }
}

// Der Finger wird in einem eigenen Task alle 10 ms gelesen, auch während gemalt wird. So geht kein kurzes Tippen verloren.
struct Probe { int16_t x, y; bool da; uint32_t t; };
static QueueHandle_t proben;
static void fingerTask(void *) {
  bool liegt = false;
  uint32_t zuletzt = 0;
  for (;;) {
    vTaskDelay(pdMS_TO_TICKS(10));
    int16_t x[5], y[5];
    bool da = finger.getPoint(x, y, 1) > 0;
    uint32_t t = millis();
    if (da) {
      Probe p = {(int16_t)constrain(x[0], 0, 465), (int16_t)constrain(y[0], 0, 465), true, t};
      if (!liegt) netzWach();
      liegt = true;
      zuletzt = t;
      if (uxQueueSpacesAvailable(proben) > 2) xQueueSend(proben, &p, 0);  // Platz fürs Loslassen bleibt frei
    } else if (liegt && t - zuletzt > 45) {
      Probe p = {0, 0, false, t};
      if (xQueueSend(proben, &p, 0) == pdTRUE) liegt = false;
    }
  }
}

static void wisch(int dx, int dy) {
  char ziel[24] = "";
  bool da = false;
  {
    Sperre s;
    int i = finde(seite);
    if (i >= 0) {
      Seite &p = z.seiten[i];
      strlcpy(ziel, abs(dx) > abs(dy) ? (dx < 0 ? p.links : p.rechts) : (dy < 0 ? p.hoch : p.runter), sizeof ziel);
      da = finde(ziel) >= 0;
    }
  }
  if (da) geheZu(ziel); else tun(ziel);  // Seite oder Befehl
}

static void fingerProbe(bool da, int px, int py, uint32_t t) {
  static bool unten = false, erledigt = false, warLokal = false;  // erledigt: lang gedrückt oder schon gewischt
  static int x0, y0, x1, y1;
  static uint32_t seit = 0;
  if (da) {
    drehWeg(z.vor.drehung, px, py);
    letzteBeruehrung = millis();
    if (lokalOffen()) { if (unten) return; warLokal = true; x1 = px; y1 = py; lokalFinger(px, py, true); return; }  // unten: lag schon vor dem Öffnen
    if (warLokal) return;  // eben geschlossen, der Finger liegt noch
    x1 = px;
    y1 = py;
    if (!unten) {
      unten = true; erledigt = false; x0 = px; y0 = py; seit = t;
      Flaeche f;
      if (aufFlaeche(px, py, f)) { Sperre s; druck = f; druckBis = millis() + 700; }  // leuchtet schon beim Berühren
    }
    if (erledigt) return;
    int dx = x1 - x0, dy = y1 - y0;
    if (abs(dx) >= 25 || abs(dy) >= 25) druckBis = millis();
    if (abs(dx) >= 55 || abs(dy) >= 55) { erledigt = true; wisch(dx, dy); }  // schon beim Wischen, nicht erst beim Loslassen
    else if (t - seit > 650 && abs(dx) < 25 && abs(dy) < 25) {
      erledigt = true;
      druckBis = millis();
      if (ohneBild && !z.wlan && einr.token.length()) wlanOeffnen(); else tun(z.vor.lang);
    }
  } else if (warLokal) {
    unten = warLokal = false;
    if (lokalOffen()) lokalFinger(x1, y1, false);
  } else if (unten) {
    unten = false;
    if (!erledigt && !lokalOffen() && abs(x1 - x0) < 25 && abs(y1 - y0) < 25) getippt(x0, y0);
  }
}
static void fingerTakt() {
  Probe p;
  while (proben && xQueueReceive(proben, &p, 0) == pdTRUE) fingerProbe(p.da, p.x, p.y, p.t);
}

static void tasteTakt() {  // BOOT-Taste: kurz, doppelt und lang sind in Jarvis einstellbar
  static uint32_t seit = 0, einmal = 0;
  static bool lang = false, getan = false;
  bool unten = digitalRead(P_BOOT) == LOW;
  uint32_t t = millis();
  if (unten && !seit) { seit = t; lang = false; }
  else if (unten && !lang && t - seit > 900) { lang = true; einmal = 0; letzteBeruehrung = t; tun(z.vor.tasteLang); }
  else if (!unten && seit) {
    if (!lang && t - seit > 30) {
      letzteBeruehrung = t;
      if (!z.vor.tasteDoppelt[0]) tun(z.vor.taste);
      else if (einmal) { einmal = 0; if (getan) arbeitStopp(); tun(z.vor.tasteDoppelt); }
      else { einmal = t; getan = !arbeitLaeuft() && sofort(z.vor.taste); if (getan) tun(z.vor.taste); }
    }
    seit = 0;
  }
  if (einmal && !seit && t - einmal > DOPPELT_MS) { einmal = 0; if (!getan) tun(z.vor.taste); }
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
  malen(true);
  finger.setPins(P_TP_RST, P_TP_INT);
  fingerDa = finger.begin(Wire, 0x5A, P_SDA, P_SCL);
  if (fingerDa) {
    finger.setMaxCoordinates(BREIT, HOCH);
    finger.setMirrorXY(true, true);
    proben = xQueueCreate(48, sizeof(Probe));
  }
  Wire.setClock(400000);  // alle Teile am I2C können 400 kHz; mit 100 kHz kostet jedes Lesen des Fingers 4 ms
  netzStart();   // vor dem Ton: startet das Wachwort nicht, bleibt das Gerät trotzdem erreichbar
  tonStart();
  netzMehr();
  bilderMehr();  // erst jetzt ist klar, wie viel Speicher das Wachwort braucht
  teileTun = tun;
  teileStart();
  if (proben) xTaskCreatePinnedToCore(fingerTask, "finger", 4096, nullptr, 2, nullptr, 1);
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
  uint32_t pause = z.phase != RUHE ? 33 : uhr && z.vor.sekundenZeiger ? 100 : lebt || (uhr && z.vor.rand == 1) ? 200 : 10000;
  if (lokalNeu()) z.neuMalen = 1;
  if (z.neuMalen || t - gemalt >= pause) {
    bool ganz = z.neuMalen;
    z.neuMalen = 0;
    gemalt = t;
    malen(ganz);
  }
  delay(2);
}
