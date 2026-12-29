#include "tastatur.h"
#include "schrift.h"
#include <math.h>
#include <string.h>

// Sondertasten stehen als Steuerzeichen in den Reihen
#define T_UM "\x01"
#define T_WEG "\x02"
#define T_123 "\x03"
#define T_SYM "\x04"
#define T_ABC "\x05"
#define T_LEER "\x06"
#define T_ZU "\x0e"
#define T_OK "\x0f"

static const char *const REIHEN[5][5] = {
    {"qwertzuiop", "asdfghjklöä", T_UM "yxcvbnmü" T_WEG, T_123 "," T_LEER ".ß", T_ZU T_OK},
    {"QWERTZUIOP", "ASDFGHJKLÖÄ", T_UM "YXCVBNMÜ" T_WEG, T_123 "," T_LEER ".ß", T_ZU T_OK},
    {"1234567890", "-/:;()&@\"'+", T_SYM ".,?!_=%" T_WEG, T_ABC "," T_LEER ".*", T_ZU T_OK},
    {"[]{}#%^*+=", "_\\|~<>$€`§°", T_123 ".,?!'\":" T_WEG, T_ABC "," T_LEER ".*", T_ZU T_OK},
    {"123", "456", "789", T_WEG "0" T_OK, T_ZU},
};
static const int16_t OBEN[2][5] = {{124, 186, 248, 310, 374}, {118, 186, 254, 322, 392}}, HOEHE[2][5] = {{60, 60, 60, 60, 58}, {64, 64, 64, 64, 50}};

static int bytes(const char *t) { uint8_t c = *t; return c < 0x80 ? 1 : c < 0xE0 ? 2 : c < 0xF0 ? 3 : 4; }
static float gewicht(char c) { return c == *T_LEER ? 4.2f : c == *T_123 || c == *T_SYM || c == *T_ABC ? 1.7f : c == *T_UM || c == *T_WEG ? 1.25f : 1; }
static int sehne(int y) { float d = y - MITTE, q = 229.0f * 229.0f - d * d; return q > 0 ? (int)(2 * sqrtf(q)) : 0; }
static bool sonder(const char *t) { return (uint8_t)*t < 32; }

void Tastatur::start(const char *t, const char *vor, bool g, bool nurZahl, int max) {
  strncpy(titel, t, sizeof titel - 1);
  titel[sizeof titel - 1] = 0;
  strncpy(text, vor ? vor : "", MAX_TEXT);
  text[MAX_TEXT] = 0;
  geheim = g;
  offen = fest = liegt = erledigt = false;
  dran = -1;
  hoechstens = max < MAX_TEXT ? max : MAX_TEXT;
  ebene = nurZahl ? NUR_ZAHL : g || *text ? KLEINBUCHSTABEN : GROSSBUCHSTABEN;  // Sätze fangen groß an, Passwörter nicht
}

bool Tastatur::feld(int i, Feld &f) const {
  bool zahl = ebene == NUR_ZAHL;
  for (int r = 0; r < 5; r++) {
    const char *reihe = REIHEN[ebene][r];
    int n = 0;
    float summe = 0;
    for (const char *p = reihe; *p; p += bytes(p)) { n++; summe += gewicht(*p); }
    if (i >= n) { i -= n; continue; }
    int o = OBEN[zahl][r], h = HOEHE[zahl][r], a = sehne(o), b = sehne(o + h), w = a < b ? a : b;
    int hoch = zahl ? (r == 4 ? 150 : 300) : r == 4 ? 236 : r == 3 ? 380 : 460;
    if (w > hoch) w = hoch;
    float x = MITTE - w / 2.0f, je = w / summe;
    for (const char *p = reihe; *p; p += bytes(p)) {
      float g = gewicht(*p) * je;
      if (!i--) { f = {(int)x, o, (int)(x + g) - (int)x, h, p, bytes(p)}; return true; }
      x += g;
    }
  }
  return false;
}

int Tastatur::treffer(int x, int y) const {  // die nächste Taste zählt, auch knapp daneben
  int best = -1, wie = 26;
  Feld f;
  for (int i = 0; feld(i, f); i++) {
    int dx = x < f.x ? f.x - x : x >= f.x + f.w ? x - f.x - f.w + 1 : 0, dy = y < f.y ? f.y - y : y >= f.y + f.h ? y - f.y - f.h + 1 : 0;
    if (dx + dy < wie) { wie = dx + dy; best = i; }
  }
  return best;
}

void Tastatur::dazu(const char *t, int n) {
  int da = strlen(text);
  if (da + n > hoechstens) return;
  memcpy(text + da, t, n);
  text[da + n] = 0;
  if (ebene == GROSSBUCHSTABEN && !fest) ebene = KLEINBUCHSTABEN;
}
void Tastatur::weg() {
  int n = strlen(text);
  while (n > 0 && ((uint8_t)text[--n] & 0xC0) == 0x80) {}
  text[n] = 0;
}

Tastatur::Ergebnis Tastatur::finger(int x, int y, bool unten, uint32_t ms) {
  Feld f;
  if (unten) {
    if (!liegt) { liegt = true; erledigt = false; seit = ms; wieder = 0; dran = -1; }
    if (erledigt) return NICHTS;
    int t = treffer(x, y);
    bool neu = t != dran;
    if (neu) { dran = t; seit = ms; }
    if (dran < 0 || !feld(dran, f)) return neu ? NEU : NICHTS;
    if (*f.t == *T_WEG && ms - seit > 500 && ms - wieder > 90) { wieder = ms; weg(); return NEU; }  // liegen lassen löscht weiter
    if (ms - seit > 550 && ebene <= GROSSBUCHSTABEN) {  // lange drücken: oberste Reihe = Ziffern, s = ß, Umschalten = feststellen
      if (dran < 10) { dazu(REIHEN[ZAHLEN][0] + dran, 1); erledigt = true; }
      else if (*f.t == 's') { dazu("ß", 2); erledigt = true; }
      else if (*f.t == *T_UM) { ebene = GROSSBUCHSTABEN; fest = erledigt = true; }
      if (erledigt) { dran = -1; return NEU; }
    }
    return neu ? NEU : NICHTS;
  }
  if (!liegt) return NICHTS;
  liegt = false;
  int t = dran;
  dran = -1;
  if (erledigt) return NEU;
  if (t < 0 || !feld(t, f)) {
    if (geheim && y > 56 && y < 122) offen = !offen;  // aufs Textfeld tippen: Passwort zeigen oder verstecken
    return NEU;
  }
  if (!sonder(f.t)) { dazu(f.t, f.n); return NEU; }
  char c = *f.t;
  if (c == *T_OK) return FERTIG;
  if (c == *T_ZU) return ABBRUCH;
  if (c == *T_WEG) { if (!wieder) weg(); }
  else if (c == *T_LEER) dazu(" ", 1);
  else if (c == *T_UM) { ebene = ebene == GROSSBUCHSTABEN ? KLEINBUCHSTABEN : GROSSBUCHSTABEN; fest = false; }
  else ebene = c == *T_123 ? ZAHLEN : c == *T_SYM ? ZEICHEN : KLEINBUCHSTABEN;
  return NEU;
}

void Tastatur::malen(Streifen &s) const {
  const uint32_t hell = 0xE8F6FF, matt = 0x7EA3B8, karte = 0x12303E;
  ::text(s, KLEIN, titel, 233, 48, farbe, 255);
  // Textfeld: das Ende bleibt sichtbar
  bool zahl = ebene == NUR_ZAHL;
  int fw = zahl ? 200 : 316, fx = 233 - fw / 2;
  rechteck(s, fx, 62, fw, 50, 25, 0x0F2430, 255);
  char b[MAX_TEXT + 2];
  int n = 0;
  if (geheim && !offen) {  // Sterne, nur das letzte Zeichen ist lesbar
    int letztes = strlen(text);
    while (letztes > 0 && ((uint8_t)text[--letztes] & 0xC0) == 0x80) {}
    for (int i = 0; i < letztes; i++) if (((uint8_t)text[i] & 0xC0) != 0x80) b[n++] = '*';
    strcpy(b + n, text + letztes);
  } else {
    strcpy(b, text);
  }
  int platz = fw - (geheim ? 78 : 40);
  const char *p = b;
  while (*p && textBreite(KLEIN, p) > platz) p += bytes(p);
  int breit = textBreite(KLEIN, p), mitte = 233 - (geheim ? 16 : 0);
  ::text(s, KLEIN, p, mitte, 97, hell, 255);
  rechteck(s, mitte + breit / 2 + 3, 73, 3, 28, 1, farbe, 255);
  if (geheim) {  // Auge
    int ax = fx + fw - 32;
    linie(s, ax - 13, 87, ax, 78, 3, offen ? farbe : matt, 255);
    linie(s, ax, 78, ax + 13, 87, 3, offen ? farbe : matt, 255);
    linie(s, ax - 13, 87, ax, 96, 3, offen ? farbe : matt, 255);
    linie(s, ax, 96, ax + 13, 87, 3, offen ? farbe : matt, 255);
    rechteck(s, ax - 4, 83, 8, 8, 4, offen ? farbe : matt, 255);
    if (!offen) linie(s, ax - 11, 98, ax + 11, 76, 3, matt, 255);
  }
  Feld f;
  for (int i = 0; feld(i, f); i++) {
    int cx = f.x + f.w / 2, cy = f.y + f.h / 2;
    char c = *f.t;
    bool ok = c == *T_OK, an = i == dran, um = c == *T_UM && ebene == GROSSBUCHSTABEN;
    rechteck(s, f.x + 2, f.y + 2, f.w - 4, f.h - 4, 14, ok || an || um ? farbe : karte, ok ? 230 : an ? 160 : um ? 120 : sonder(f.t) ? 255 : 190);
    uint32_t ton = ok ? 0x04101A : hell;
    char t[5] = "";
    if (!sonder(f.t)) { memcpy(t, f.t, f.n); t[f.n] = 0; ::text(s, KLEIN, t, cx, cy + 10, ton, 255); }
    else if (ok) ::text(s, KLEIN, "OK", cx, cy + 10, ton, 255);
    else if (c == *T_ZU) { linie(s, cx - 9, cy - 9, cx + 9, cy + 9, 3.5f, hell, 255); linie(s, cx - 9, cy + 9, cx + 9, cy - 9, 3.5f, hell, 255); }
    else if (c == *T_123) ::text(s, KLEIN, "123", cx, cy + 10, ton, 255);
    else if (c == *T_SYM) ::text(s, KLEIN, "#+=", cx, cy + 10, ton, 255);
    else if (c == *T_ABC) ::text(s, KLEIN, "abc", cx, cy + 10, ton, 255);
    else if (c == *T_LEER) { linie(s, cx - 34, cy + 7, cx + 34, cy + 7, 3, matt, 255); linie(s, cx - 34, cy + 7, cx - 34, cy, 3, matt, 255); linie(s, cx + 34, cy + 7, cx + 34, cy, 3, matt, 255); }
    else if (c == *T_UM) {
      linie(s, cx, cy - 11, cx - 11, cy + 1, 3, ton, 255); linie(s, cx, cy - 11, cx + 11, cy + 1, 3, ton, 255); linie(s, cx, cy - 9, cx, cy + 9, 3, ton, 255);
      if (fest) linie(s, cx - 9, cy + 14, cx + 9, cy + 14, 3, ton, 255);
    } else {
      linie(s, cx - 14, cy, cx - 5, cy - 9, 3, ton, 255); linie(s, cx - 14, cy, cx - 5, cy + 9, 3, ton, 255); linie(s, cx - 5, cy - 9, cx + 13, cy - 9, 3, ton, 255);
      linie(s, cx - 5, cy + 9, cx + 13, cy + 9, 3, ton, 255); linie(s, cx + 13, cy - 9, cx + 13, cy + 9, 3, ton, 255);
      linie(s, cx - 1, cy - 4, cx + 7, cy + 4, 2.5f, ton, 255); linie(s, cx - 1, cy + 4, cx + 7, cy - 4, 2.5f, ton, 255);
    }
  }
  if (dran >= 0 && feld(dran, f) && !sonder(f.t) && !zahl) {  // Blase über dem Finger
    char t[5];
    memcpy(t, f.t, f.n);
    t[f.n] = 0;
    int cx = f.x + f.w / 2, bx = cx - 34 < 40 ? 40 : cx + 34 > 426 ? 358 : cx - 34, by = f.y - 78;
    rechteck(s, bx, by, 68, 66, 20, farbe, 255);
    ::text(s, KLEIN, t, bx + 34, by + 43, 0x04101A, 255);
  }
}
