// PC-Test: malt Ring-Zustände und Notfall-Uhr mit demselben Code wie das Gerät und schreibt PPM-Bilder.
#include "../jarvis-rund/malen.h"
#include "../jarvis-rund/schrift.h"
#include "../jarvis-rund/tastatur.h"
#include <string.h>
#include <stdio.h>
#include <string>
#include <vector>
#include <algorithm>

static std::vector<uint16_t> bild(BREIT *HOCH);

template <class F> static void malen(F f, int dreh = 0) {
  for (int y = 0; y < HOCH; y += 16) {  // streifenweise wie auf dem Gerät
    Streifen s{bild.data() + y * BREIT, y, y + 16 > HOCH ? HOCH - y : 16, dreh};
    f(s);
  }
}

static void speichern(const std::string &pfad) {
  FILE *d = fopen(pfad.c_str(), "wb");
  fprintf(d, "P6 %d %d 255\n", BREIT, HOCH);
  for (uint16_t p : bild) { uint8_t c[3] = {(uint8_t)((p >> 11) << 3), (uint8_t)(((p >> 5) & 63) << 2), (uint8_t)((p & 31) << 3)}; fwrite(c, 1, 3, d); }
  fclose(d);
}

static int fehler = 0;
static void pruef(bool ok, const char *was) { printf("%s %s\n", ok ? "ok  " : "FEHL", was); fehler += !ok; }
static uint16_t an(int x, int y) { return bild[y * BREIT + x]; }

int main(int argc, char **argv) {
  std::string ordner = argc > 1 ? argv[1] : "";
  auto leer = [] { std::fill(bild.begin(), bild.end(), 0); };
  // Bogen von 12 bis 3 Uhr: rechts oben hell, links oben dunkel
  leer();
  malen([](Streifen &s) { bogen(s, 200, 10, 0, 0.25f, 0xFFFFFF, 255); });
  pruef(an(233 + 141, 233 - 141) != 0, "Bogen 0..90 Grad ist rechts oben");
  pruef(an(233 - 141, 233 - 141) == 0, "links oben leer");
  pruef(an(233 + 141, 233 + 141) == 0, "rechts unten leer");
  leer();
  malen([](Streifen &s) { bogen(s, 200, 10, 0.9f, 1.1f, 0xFFFFFF, 255); });
  pruef(an(233, 33) != 0 && an(233, 432) == 0, "Bogen über 12 Uhr hinweg");
  leer();
  malen([](Streifen &s) { ringMalen(s, Ring{}, LAUTSTAERKE, 0, 0.5f, 0x22D3EE); });
  pruef((an(460, 233) & 0x7E0) > (an(5, 233) & 0x7E0) * 2, "Lautstärke 50 %: rechte Hälfte hell");
  pruef(textBreite(KLEIN, "Grüße") > textBreite(KLEIN, "Gr"), "Umlaute vorhanden");
  for (int stil = 0; stil < 5; stil++)
    for (int p = 0; p < 8; p++) {
      leer();
      malen([&](Streifen &s) {
        Ring r;
        r.stil = stil;
        text(s, GROSS, "12:45", 233, 280, 0xE6F6FF, 255);
        text(s, KLEIN, "Ich suche Jarvis …", 233, 340, 0x7EA3B8, 255);
        ringMalen(s, r, (Phase)p, 0.4f, 0.6f, p == FEHLER ? 0xEF4444 : 0x22D3EE);
      });
      long hell = 0;
      for (int y = 0; y < HOCH; y++) for (int x = 0; x < 40; x++) hell += an(x, y) != 0;
      if (!hell) pruef(false, "Ring sichtbar");
      if (!ordner.empty()) speichern(ordner + "/ring_" + std::to_string(stil) + "_" + std::to_string(p) + ".ppm");
    }
  // Gedrehtes Display: Hinweis, Text, Bogen und Ring müssen genau so aussehen wie das ungedrehte Bild, nur gedreht
  auto szene = [](Streifen &s) {
    Ring r;
    r.stil = STIL_ALEXA;
    ringMalen(s, r, LAUTSTAERKE, 0, 0.3f, 0x22D3EE);
    bogen(s, 200, 7, 0, 0.2f, 0xF59E0B, 255);
    text(s, GROSS, "22:06", 233, 200, 0xE6F6FF, 255);
    int b = textBreite(KLEIN, "Mikrofon ist aus") + 44;
    rechteck(s, 233 - b / 2, 372, b, 46, 23, 0x0B1624, 235);
    text(s, KLEIN, "Mikrofon ist aus", 233, 404, 0xE6F6FF, 255);
  };
  leer();
  malen(szene);
  const std::vector<uint16_t> gerade = bild;
  for (int d : {0, 90, 180, 270}) {
    leer();
    malen(szene, d);
    int anders = 0, hin = 0;
    for (int y = 0; y < HOCH; y++) for (int x = 0; x < BREIT; x++) {
      int a = x, b = y;
      drehWeg(d, a, b);
      uint16_t p = an(x, y), q = gerade[b * BREIT + a];
      // glatte Ränder dürfen beim Rechnen um eine Stufe abweichen
      if (abs((p >> 11) - (q >> 11)) > 1 || abs(((p >> 5) & 63) - ((q >> 5) & 63)) > 2 || abs((p & 31) - (q & 31)) > 1) anders++;
      drehHin(d, a, b);
      hin += a != x || b != y;
    }
    pruef(anders < 40 && !hin, ("Drehung " + std::to_string(d) + ": alles dreht sich mit (" + std::to_string(anders) + " Pixel anders)").c_str());
    if (!ordner.empty()) speichern(ordner + "/dreh_" + std::to_string(d) + ".ppm");
  }
  int fx = 465, fy = 233;  // bei 90 Grad liegt unten am Bild links am Display, wie bei bild.rotate(-90) auf dem Server
  drehWeg(90, fx, fy);
  pruef(fx == 233 && fy == 0, "90 Grad: rechter Rand des Displays ist oben im Bild");
  // Tastatur gedreht: Bild wie am Gerät, und der Finger trifft die Taste, die man dort sieht
  for (int d : {0, 90, 180, 270}) {
    Tastatur t;
    t.start("Passwort", "", true, false, 63);
    leer();
    malen([&](Streifen &s) { t.malen(s); });
    const std::vector<uint16_t> tasten = bild;
    leer();
    malen([&](Streifen &s) { bildStreifen(s, tasten.data()); }, d);
    int anders = 0;
    for (int y = 0; y < HOCH; y++) for (int x = 0; x < BREIT; x++) {
      int a = x, b = y;
      drehHin(d, a, b);
      anders += an(a, b) != tasten[y * BREIT + x];
    }
    uint32_t ms = 1000;
    for (auto p : {std::pair<int, int>{50, 154}, {410, 217}, {233, 340}, {290, 403}}) {  // q, ö, Leertaste, OK
      int x = p.first, y = p.second;
      drehHin(d, x, y);  // dort liegt die Taste am Display
      drehWeg(d, x, y);  // das macht das Gerät mit dem Finger
      t.finger(x, y, true, ms);
      auto e = t.finger(x, y, false, ms += 60);
      ms += 100;
      if ((p.first == 290) != (e == Tastatur::FERTIG)) anders++;
    }
    pruef(!anders && !strcmp(t.text, "qö "), ("Tastatur bei " + std::to_string(d) + " Grad: Bild und Finger passen").c_str());
    if (!ordner.empty()) speichern(ordner + "/tasten_" + std::to_string(d) + ".ppm");
  }
  // Animationen schicken nur Stücke: Alles, was der Ring malt, muss darin liegen, sonst bleiben Reste stehen
  {
    int draussen = 0, krumm = 0;
    long gross = 0, bilder = 0;
    for (int stil = 0; stil < 5; stil++) for (int p = 0; p < 8; p++) for (int d : {0, 90, 180, 270}) for (float breite : {0.5f, 1.0f, 2.0f}) {
      Ring r;
      r.stil = stil;
      r.breite = breite;
      leer();
      malen([&](Streifen &s) { ringMalen(s, r, (Phase)p, 0.37f * p + stil, 1, 0xFFFFFF); }, d);
      bilder++;
      for (int y = 0; y < HOCH; y += 16) {
        int h = y + 16 > HOCH ? HOCH - y : 16;
        Spanne t[6];
        int n = ringSpannen(y, h, ringInnen(r), t, 0);
        for (int k = 0; k < n; k++) { krumm += (t[k].x0 & 1) || (t[k].x1 & 1) || t[k].x0 < 0 || t[k].x1 > BREIT || t[k].x0 >= t[k].x1; gross += (t[k].x1 - t[k].x0) * h; }
        for (int j = 0; j < h; j++) for (int x = 0; x < BREIT; x++) {
          bool drin = false;
          for (int k = 0; k < n; k++) drin |= x >= t[k].x0 && x < t[k].x1;
          draussen += !drin && an(x, y + j);
        }
      }
    }
    pruef(!draussen, ("Ring liegt ganz in seinen Stücken (" + std::to_string(draussen) + " Pixel daneben)").c_str());
    pruef(!krumm, "Stücke beginnen und enden gerade und liegen im Bild");
    printf("     im Schnitt %ld %% des Bildes\n", gross * 100 / bilder / (BREIT * HOCH));
    Spanne t[6];
    int n = spanneDazu(t, 0, 11, 21);
    n = spanneDazu(t, n, 101, 121);
    pruef(n == 2 && t[0].x0 <= 11 && t[0].x1 >= 21, "zwei getrennte Stücke");
    n = spanneDazu(t, n, 15, 110);
    int links = 999, rechts = 0;
    for (int k = 0; k < n; k++) { links = std::min(links, t[k].x0); rechts = std::max(rechts, t[k].x1); }
    pruef(n == 1 && links <= 11 && rechts >= 121, "überlappende Stücke werden eins");
    for (int i = 0; i < 12; i++) n = spanneDazu(t, n, 130 + i * 25, 134 + i * 25);
    pruef(n <= 6, "nie mehr als sechs Stücke");
  }
  // Tastatur: jede Taste im Kreis, tippen, umschalten, lange drücken, löschen
  Tastatur t;
  uint32_t ms = 1000;
  auto tipp = [&](int x, int y, int dauer = 60) {
    t.finger(x, y, true, ms);
    t.finger(x, y, true, ms += dauer);
    auto e = t.finger(x, y, false, ms += 20);
    ms += 100;
    return e;
  };
  auto ok = [&] { return tipp(290, 403); };
  for (bool zahl : {false, true}) {
    t.start("Passwort", "", !zahl, zahl, 63);
    leer();
    malen([&](Streifen &s) { t.malen(s); });
    int draussen = 0;
    for (int y = 0; y < HOCH; y++) for (int x = 0; x < BREIT; x++) if (an(x, y) && (x - 233) * (x - 233) + (y - 233) * (y - 233) > 232 * 232) draussen++;
    pruef(!draussen, zahl ? "Ziffern-Tastatur bleibt im Kreis" : "Tastatur bleibt im Kreis");
    if (!ordner.empty()) speichern(ordner + (zahl ? "/tasten_zahl.ppm" : "/tasten.ppm"));
  }
  t.start("Passwort", "", true, false, 63);
  tipp(50, 154);
  tipp(90, 154, 700);
  pruef(!strcmp(t.text, "q2"), "Tippen, lange drücken gibt die Ziffer");
  tipp(415, 279);
  pruef(!strcmp(t.text, "q"), "Löschen");
  tipp(410, 217);
  tipp(415, 279);
  pruef(!strcmp(t.text, "q"), "Umlaut wird ganz gelöscht");
  pruef(ok() == Tastatur::FERTIG, "OK");
  pruef(tipp(175, 403) == Tastatur::ABBRUCH, "Abbrechen");
  t.start("Zahl", "", false, false, 3);
  for (int i = 0; i < 6; i++) tipp(410, 217);
  pruef(strlen(t.text) <= 3, "Länge begrenzt, auch bei Umlauten");
  printf(fehler ? "%d Fehler\n" : "alles ok\n", fehler);
  return fehler;
}
