// Bildschirm-Tastatur für runde Displays: Die Reihen folgen dem Kreis, der Buchstabe erscheint groß über dem Finger und zählt erst beim
// Loslassen (daneben getroffen = einfach weiterschieben). Kommt ohne Arduino aus, damit test/malen_test.cpp sie am PC prüfen kann.
#pragma once
#include "malen.h"

struct Tastatur {
  enum Ergebnis : uint8_t { NICHTS, NEU, FERTIG, ABBRUCH };
  static constexpr int MAX_TEXT = 200;
  char titel[40] = "", text[MAX_TEXT + 1] = "";
  uint32_t farbe = 0x22D3EE;

  void start(const char *titel, const char *vor, bool geheim, bool nurZahl, int hoechstens);
  void malen(Streifen &s) const;
  Ergebnis finger(int x, int y, bool unten, uint32_t ms);  // bei jeder Meldung des Fingers und solange er liegt

 private:
  enum Ebene : uint8_t { KLEINBUCHSTABEN, GROSSBUCHSTABEN, ZAHLEN, ZEICHEN, NUR_ZAHL };
  struct Feld { int x, y, w, h; const char *t; int n; };  // t zeigt in die Reihe, n Bytes
  Ebene ebene = KLEINBUCHSTABEN;
  bool geheim = false, offen = false, fest = false, liegt = false, erledigt = false;
  int hoechstens = MAX_TEXT, dran = -1;
  uint32_t seit = 0, wieder = 0;
  bool feld(int i, Feld &f) const;
  int treffer(int x, int y) const;
  void dazu(const char *t, int n);
  void weg();
};
