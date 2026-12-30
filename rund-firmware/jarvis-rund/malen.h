// Malen ohne Bibliothek: Kreise, Bögen, Linien und Text mit glatten Rändern in einen Streifen (RGB565).
// Läuft gleich auf dem Gerät und am PC (test/malen_test.cpp).
#pragma once
#include <stddef.h>
#include <stdint.h>

constexpr int BREIT = 466, HOCH = 466;
constexpr float MITTE = 232.5f;

// Zeilen y0 .. y0+h-1, volle Breite. dreh = Drehung der Anzeige (0/90/180/270 Grad im Uhrzeigersinn, wie der Server seine Bilder dreht):
// Text, Rechteck, Bogen und Ring drehen sich mit, Koordinaten also immer so angeben, als wäre nichts gedreht. Nur linie() dreht nicht.
struct Streifen { uint16_t *px; int y0, h; int dreh = 0; };

struct Glyphe { uint16_t z; uint32_t ofs; uint8_t w, h; int16_t x, y; uint8_t vor; };
struct Schrift { const uint8_t *daten; const Glyphe *g; int n, auf, ab; };

enum Phase : uint8_t { RUHE, HOERT, DENKT, SPRICHT, MELDUNG, FEHLER, LAUTSTAERKE, LADEN };
enum RingStil : uint8_t { STIL_JARVIS, STIL_ALEXA, STIL_SEGMENTE, STIL_WELLE, STIL_PUNKTE };

struct Ring {
  uint8_t stil = STIL_JARVIS;
  float breite = 1.0f, hell = 1.0f, tempo = 1.0f;
  bool glanz = true, animation = true;
};

struct Live { uint8_t art = 0; uint32_t von, bis, farbe; int y; };  // laufende Zeit auf einer Seite (hier, weil Arduino Funktionen der .ino vorab bekannt macht)

uint16_t farbe565(uint32_t rgb);
void mischen(uint16_t &ziel, uint32_t rgb, int alpha);  // alpha 0..255

// Bogen am Mittelpunkt der Anzeige; von/bis in Umdrehungen ab 12 Uhr im Uhrzeigersinn (0..1)
void bogen(Streifen &s, float r, float dicke, float von, float bis, uint32_t rgb, int alpha);
void drehHin(int dreh, int &x, int &y);  // Punkt im ungedrehten Bild -> Punkt am Display
void drehWeg(int dreh, int &x, int &y);  // Punkt am Display (Finger) -> Punkt im ungedrehten Bild
void bildStreifen(Streifen &s, const uint16_t *bild);  // Stück eines fertigen, ungedrehten Bildes gedreht übernehmen
void linie(Streifen &s, float x0, float y0, float x1, float y1, float dicke, uint32_t rgb, int alpha);
void rechteck(Streifen &s, int x, int y, int w, int h, int rund, uint32_t rgb, int alpha);
int textBreite(const Schrift &f, const char *t);
void text(Streifen &s, const Schrift &f, const char *t, int xMitte, int yGrund, uint32_t rgb, int alpha);

// Teil einer Zeilengruppe, der neu ans Display muss: x0 (dabei) bis x1 (nicht mehr dabei), immer gerade (verlangt der Display-Chip)
struct Spanne { int x0, x1; };
int spanneDazu(Spanne *l, int n, int x0, int x1);              // aufnehmen, Überlappendes zusammenlegen; l hat Platz für 6, gibt die neue Anzahl zurück
int ringSpannen(int y0, int h, float innen, Spanne *l, int n);  // alles außerhalb des Radius „innen“
float ringInnen(const Ring &r);                                 // so weit nach innen reicht der Ring samt Glanz

// Lichtring am Rand. t = Sekunden, laut = 0..1 (Stimme bzw. Lautstärke/Fortschritt)
void ringMalen(Streifen &s, const Ring &r, Phase p, float t, float laut, uint32_t rgb);
