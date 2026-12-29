#include "malen.h"
#include <math.h>
#include <stdlib.h>
#include <string.h>

uint16_t farbe565(uint32_t c) { return ((c >> 8) & 0xF800) | ((c >> 5) & 0x07E0) | ((c >> 3) & 0x1F); }

void mischen(uint16_t &z, uint32_t c, int a) {
  if (a <= 0) return;
  if (a >= 255) { z = farbe565(c); return; }
  int r = (z >> 11) << 3, g = ((z >> 5) & 63) << 2, b = (z & 31) << 3;
  r += (((int)((c >> 16) & 255) - r) * a) >> 8;
  g += (((int)((c >> 8) & 255) - g) * a) >> 8;
  b += (((int)(c & 255) - b) * a) >> 8;
  z = ((r & 0xF8) << 8) | ((g & 0xFC) << 3) | (b >> 3);
}

void drehHin(int dreh, int &x, int &y) {
  int a = x, b = y;
  switch (dreh) {
    case 90: x = BREIT - 1 - b; y = a; break;
    case 180: x = BREIT - 1 - a; y = HOCH - 1 - b; break;
    case 270: x = b; y = HOCH - 1 - a; break;
  }
}
void drehWeg(int dreh, int &x, int &y) { drehHin(dreh ? 360 - dreh : 0, x, y); }

void bildStreifen(Streifen &s, const uint16_t *bild) {
  if (!s.dreh) { memcpy(s.px, bild + s.y0 * BREIT, BREIT * s.h * 2); return; }
  for (int j = 0; j < s.h; j++)
    for (int i = 0; i < BREIT; i++) {
      int a = i, b = s.y0 + j;
      drehWeg(s.dreh, a, b);
      s.px[j * BREIT + i] = bild[b * BREIT + a];
    }
}

static inline float grenze(float v, float a, float b) { return v < a ? a : v > b ? b : v; }

// Winkel in Umdrehungen ab 12 Uhr im Uhrzeigersinn, auf etwa 0,1 Grad genau (viel schneller als atan2f)
static inline float umdrehung(float dx, float dy) {
  float ax = fabsf(dx), ay = fabsf(dy), m = ax > ay ? ax : ay;
  if (m < 1e-6f) return 0;
  float q = (ax > ay ? ay : ax) / m, q2 = q * q;
  float w = ((-0.0464964749f * q2 + 0.15931422f) * q2 - 0.327622764f) * q2 * q + q;
  if (ax > ay) w = 1.57079637f - w;   // jetzt ab der y-Achse gemessen
  if (dy > 0) w = 3.14159274f - w;
  if (dx < 0) w = 6.28318548f - w;
  w *= 0.159154943f;
  return w >= 1 ? w - 1 : w;
}

// Alle Pixel eines Rings besuchen: f(px, abstand, winkel)
template <class F> static void ringPixel(Streifen &s, float innen, float aussen, F f) {
  for (int y = s.y0; y < s.y0 + s.h; y++) {
    float dy = y - MITTE, a2 = aussen * aussen - dy * dy;
    if (a2 <= 0) continue;
    int xa = (int)ceilf(MITTE - sqrtf(a2)), xe = BREIT - 1 - xa;
    float i2 = innen * innen - dy * dy;
    int xi = i2 > 0 ? (int)floorf(MITTE - sqrtf(i2)) : (int)MITTE;
    if (xa < 0) { xa = 0; xe = BREIT - 1; }
    uint16_t *z = s.px + (y - s.y0) * BREIT;
    for (int x = xa; x <= xi && x < BREIT; x++) {
      float dx = x - MITTE, r = sqrtf(dx * dx + dy * dy), w = umdrehung(dx, dy);
      f(z[x], r, w);
      int sp = BREIT - 1 - x;
      if (sp != x && sp <= xe) f(z[sp], r, w > 0 ? 1 - w : 0);
    }
  }
}

void bogen(Streifen &s, float r, float dicke, float von, float bis, uint32_t rgb, int alpha) {
  float h = dicke / 2, laenge = bis - von;
  if (laenge <= 0) return;
  bool ganz = laenge >= 0.9999f;
  float weich = 1.0f / (6.2831853f * r);  // ein Pixel in Umdrehungen
  von += s.dreh / 360.0f;
  von -= floorf(von);
  ringPixel(s, r - h - 1, r + h + 1, [&](uint16_t &z, float ab, float w) {
    float d = grenze(h + 0.5f - fabsf(ab - r), 0, 1);
    if (d <= 0) return;
    if (!ganz) {
      float e = w - von;
      e -= floorf(e);
      if (e > laenge) return;
      float rand = e < laenge - e ? e : laenge - e;
      d *= grenze(rand / weich, 0, 1);
    }
    mischen(z, rgb, (int)(alpha * d));
  });
}

void linie(Streifen &s, float x0, float y0, float x1, float y1, float dicke, uint32_t rgb, int alpha) {
  float vx = x1 - x0, vy = y1 - y0, l2 = vx * vx + vy * vy, h = dicke / 2;
  if (l2 <= 0) return;
  int ya = (int)floorf(fminf(y0, y1) - h - 1), ye = (int)ceilf(fmaxf(y0, y1) + h + 1);
  int xa = (int)floorf(fminf(x0, x1) - h - 1), xe = (int)ceilf(fmaxf(x0, x1) + h + 1);
  if (ya < s.y0) ya = s.y0;
  if (ye >= s.y0 + s.h) ye = s.y0 + s.h - 1;
  if (xa < 0) xa = 0;
  if (xe >= BREIT) xe = BREIT - 1;
  for (int y = ya; y <= ye; y++)
    for (int x = xa; x <= xe; x++) {
      float t = grenze(((x - x0) * vx + (y - y0) * vy) / l2, 0, 1);
      float dx = x - (x0 + t * vx), dy = y - (y0 + t * vy);
      float d = grenze(h + 0.5f - sqrtf(dx * dx + dy * dy), 0, 1);
      if (d > 0) mischen(s.px[(y - s.y0) * BREIT + x], rgb, (int)(alpha * d));
    }
}

void rechteck(Streifen &s, int x, int y, int w, int h, int rund, uint32_t rgb, int alpha) {
  if (s.dreh) {  // zwei Ecken drehen, daraus wieder ein gerades Rechteck
    int x1 = x + w - 1, y1 = y + h - 1;
    drehHin(s.dreh, x, y);
    drehHin(s.dreh, x1, y1);
    w = abs(x1 - x) + 1;
    h = abs(y1 - y) + 1;
    if (x1 < x) x = x1;
    if (y1 < y) y = y1;
  }
  if (rund > w / 2) rund = w / 2;
  if (rund > h / 2) rund = h / 2;
  for (int j = y < s.y0 ? s.y0 : y; j < y + h && j < s.y0 + s.h; j++) {
    int o = j - y < rund ? rund - (j - y) : j - y >= h - rund ? j - y - (h - rund - 1) : 0;
    int ein = o ? rund - (int)sqrtf((float)(rund * rund - o * o > 0 ? rund * rund - o * o : 0)) : 0;
    for (int i = x + ein < 0 ? 0 : x + ein; i < x + w - ein && i < BREIT; i++) mischen(s.px[(j - s.y0) * BREIT + i], rgb, alpha);
  }
}

static uint16_t utf8(const char *&t) {
  uint8_t c = *t++;
  if (c < 0x80) return c;
  int n = c >= 0xF0 ? 3 : c >= 0xE0 ? 2 : 1;
  uint32_t z = c & (0x3F >> n);
  while (n-- && (*t & 0xC0) == 0x80) z = (z << 6) | (*t++ & 0x3F);
  return z > 0xFFFF ? '?' : z;
}

static const Glyphe *suche(const Schrift &f, uint16_t z) {
  int a = 0, e = f.n - 1;
  while (a <= e) {
    int m = (a + e) / 2;
    if (f.g[m].z == z) return &f.g[m];
    if (f.g[m].z < z) a = m + 1; else e = m - 1;
  }
  return z == '?' ? nullptr : suche(f, '?');
}

int textBreite(const Schrift &f, const char *t) {
  int b = 0;
  while (*t) if (const Glyphe *g = suche(f, utf8(t))) b += g->vor;
  return b;
}

void text(Streifen &s, const Schrift &f, const char *t, int xm, int yg, uint32_t rgb, int alpha) {
  if (!s.dreh && (yg - f.auf > s.y0 + s.h || yg + f.ab < s.y0)) return;
  int x = xm - textBreite(f, t) / 2;
  while (*t) {
    const Glyphe *g = suche(f, utf8(t));
    if (!g) continue;
    if (s.dreh) {  // Zeichen liegt ganz außerhalb des Streifens
      int xa = x + g->x, ya = yg + g->y, xe = xa + g->w, ye = ya + g->h;
      drehHin(s.dreh, xa, ya);
      drehHin(s.dreh, xe, ye);
      if ((ya < s.y0 && ye < s.y0) || (ya >= s.y0 + s.h && ye >= s.y0 + s.h)) { x += g->vor; continue; }
    }
    for (int j = 0; j < g->h; j++) {
      if (!s.dreh && (yg + g->y + j < s.y0 || yg + g->y + j >= s.y0 + s.h)) continue;
      for (int i = 0; i < g->w; i++) {
        int px = x + g->x + i, y = yg + g->y + j, n = j * g->w + i;
        drehHin(s.dreh, px, y);
        if (px < 0 || px >= BREIT || y < s.y0 || y >= s.y0 + s.h) continue;
        int a = f.daten[g->ofs + n / 2];
        a = n & 1 ? a & 15 : a >> 4;
        if (a) mischen(s.px[(y - s.y0) * BREIT + px], rgb, a * 17 * alpha / 255);
      }
    }
    x += g->vor;
  }
}

// Helligkeit des Rings an einem Winkel (0..1)
static float ringForm(uint8_t stil, Phase p, float w, float t, float laut) {
  float puls = 0.5f + 0.5f * sinf(t * 3.2f);
  if (p == LAUTSTAERKE || p == LADEN) return w <= laut ? 1.0f : 0.14f;
  if (p == FEHLER) return 0.55f + 0.45f * puls;
  if (p == MELDUNG) return 0.25f + 0.75f * puls;
  float kraft = p == SPRICHT ? 0.35f + 0.65f * laut : p == HOERT ? 0.55f + 0.45f * laut : p == RUHE ? 0.45f : 0.9f;
  switch (stil) {
    case STIL_ALEXA: {  // ein heller Bogen läuft um, beim Zuhören ruhig unten
      if (p == RUHE) return 0.35f;
      float ziel = p == DENKT ? t * 0.8f : 0.5f, e = w - ziel;
      e -= floorf(e);
      if (e > 0.5f) e = 1 - e;
      if (p == DENKT) return 0.2f + 0.8f * grenze(1 - e * 5, 0, 1);
      return p == HOERT ? 0.3f + 0.7f * grenze(1.2f - e * (6 - 4 * laut), 0, 1) : kraft;
    }
    case STIL_SEGMENTE: {
      float n = w * 24, i = floorf(n), b = n - i;
      if (b < 0.12f || b > 0.88f) return 0;
      if (p == DENKT) { float l = (i + 1) / 24 - t * 0.7f; l -= floorf(l); return 0.12f + 0.88f * l * l; }
      if (p == SPRICHT || p == HOERT) {
        float e = fabsf(w - 0.5f) * 2;  // unten 0, oben 1
        return e < 0.12f + laut * 0.9f ? 1.0f : 0.18f;
      }
      return kraft;
    }
    case STIL_WELLE: {
      float v = 0.5f + 0.5f * sinf(w * 6.2831853f * 5 + t * (p == DENKT ? 7 : 3));
      return p == RUHE ? 0.25f + 0.25f * v : 0.15f + v * (p == DENKT ? 0.85f : 0.35f + 0.5f * laut);
    }
    case STIL_PUNKTE: {
      float n = w * 36, i = floorf(n), b = fabsf(n - i - 0.5f) * 2;
      if (b > 0.5f) return 0;
      if (p == DENKT) { float l = i / 36 - t * 0.6f; l -= floorf(l); return 0.15f + 0.85f * l * l * l; }
      return kraft * (0.7f + 0.3f * sinf(i * 1.7f + t * 4));
    }
    default: {  // Jarvis: drei laufende Bögen, beim Reden atmet der ganze Ring
      if (p == DENKT) { float l = w * 3 - t * 0.9f; l -= floorf(l); return 0.12f + 0.88f * l * l; }
      if (p == RUHE) { float l = w * 4 + 0.125f; l -= floorf(l); return l < 0.62f ? 0.45f : 0.12f; }
      float l = w * 3 + t * 0.12f;
      l -= floorf(l);
      return kraft * (l < 0.86f ? 1.0f : 0.25f);
    }
  }
}

void ringMalen(Streifen &s, const Ring &r, Phase p, float t, float laut, uint32_t rgb) {
  float dicke = 9 * r.breite, ra = 230 - dicke / 2, glanz = r.glanz ? 10 + 8 * r.breite : 0;
  if (!r.animation && (p == HOERT || p == SPRICHT || p == RUHE)) { t = 0; laut = 1; }
  t *= r.tempo;
  float dreh = s.dreh / 360.0f;
  ringPixel(s, ra - dicke / 2 - glanz - 1, ra + dicke / 2 + 1, [&](uint16_t &z, float ab, float w) {
    float d = grenze(dicke / 2 + 0.5f - fabsf(ab - ra), 0, 1);
    if (d < 1 && glanz > 0 && ab < ra) {
      float g = 1 - (ra - dicke / 2 - ab) / glanz;
      g = grenze(g, 0, 1);
      g *= g * 0.38f;
      if (g > d) d = g;
    }
    if (d <= 0) return;
    w -= dreh;
    if (w < 0) w += 1;
    float f = ringForm(r.stil, p, w, t, laut);
    if (f > 0) mischen(z, rgb, (int)(255 * d * f * r.hell));
  });
}
