// PC-Test: malt Ring-Zustände und Notfall-Uhr mit demselben Code wie das Gerät und schreibt PPM-Bilder.
#include "../jarvis-rund/malen.h"
#include "../jarvis-rund/schrift.h"
#include <stdio.h>
#include <string>
#include <vector>

static std::vector<uint16_t> bild(BREIT *HOCH);

template <class F> static void malen(F f) {
  for (int y = 0; y < HOCH; y += 16) {  // streifenweise wie auf dem Gerät
    Streifen s{bild.data() + y * BREIT, y, y + 16 > HOCH ? HOCH - y : 16};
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
  printf(fehler ? "%d Fehler\n" : "alles ok\n", fehler);
  return fehler;
}
