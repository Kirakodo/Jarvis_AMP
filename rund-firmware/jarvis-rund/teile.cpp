// Kleinteile auf dem Board: Stromregler AXP2101 (Akku, PWR-Taste) und Bewegungssensor QMI8658 (Schütteln).
// Beide hängen am selben I2C wie Finger und Ton. Fehlt ein Teil, bleibt nur seine Funktion weg.
#include <Wire.h>
#include "geraet.h"

constexpr uint8_t AXP = 0x34, QMI = 0x6B;
void (*teileTun)(const char *was) = nullptr;
static bool axpDa = false, qmiDa = false, qmiAn = false;

static bool lies(uint8_t adr, uint8_t reg, uint8_t *b, size_t n) {
  Wire.beginTransmission(adr);
  Wire.write(reg);
  if (Wire.endTransmission(false) != 0 || Wire.requestFrom(adr, (uint8_t)n) != n) return false;
  for (size_t i = 0; i < n; i++) b[i] = Wire.read();
  return true;
}
static bool schreib(uint8_t adr, uint8_t reg, uint8_t w) {
  Wire.beginTransmission(adr);
  Wire.write(reg);
  Wire.write(w);
  return Wire.endTransmission() == 0;
}

void teileStart() {
  uint8_t b;
  axpDa = i2cDa(AXP);
  if (axpDa && lies(AXP, 0x41, &b, 1)) {
    schreib(AXP, 0x41, b | 0x0C);  // PWR kurz (Bit 3) und lang (Bit 2) melden
    schreib(AXP, 0x49, 0x0C);      // alte Meldungen löschen
  }
  qmiDa = i2cDa(QMI) && lies(QMI, 0x00, &b, 1) && b == 0x05;
}

static void akkuLesen() {
  uint8_t s[2], p;
  if (!lies(AXP, 0x00, s, 2) || !(s[0] & 0x08) || !lies(AXP, 0xA4, &p, 1) || p > 100) { z.akku = -1; return; }
  z.akku = p;
  z.laedt = (s[1] >> 5 & 3) == 1;
}

static void einTaste() {
  uint8_t b;
  if (!lies(AXP, 0x49, &b, 1) || !(b & 0x0C)) return;
  schreib(AXP, 0x49, b & 0x0C);
  teileTun(b & 0x04 ? z.vor.einLang : z.vor.ein);
}

static void bewegung(uint32_t t) {
  static uint32_t erster = 0, ruhe = 0;
  static int stoesse = 0;
  static bool oben = false;
  bool soll = z.vor.schuetteln[0];
  if (soll != qmiAn) {
    qmiAn = soll;
    if (soll) { schreib(QMI, 0x02, 0x40); schreib(QMI, 0x03, 0x16); }  // Adresse zählt weiter, 4 g, 125 Hz
    schreib(QMI, 0x08, soll ? 1 : 0);
    ruhe = t + 1000;
    return;
  }
  if (!soll || (int32_t)(t - ruhe) < 0) return;
  uint8_t b[6];
  if (!lies(QMI, 0x35, b, 6)) return;
  float q = 0;
  for (int i = 0; i < 3; i++) { float g = (int16_t)(b[i * 2] | b[i * 2 + 1] << 8) / 8192.0f; q += g * g; }
  static const float KRAFT[4] = {1.0f, 0.7f, 1.2f, 1.9f};
  bool stoss = fabsf(sqrtf(q) - 1) > KRAFT[z.vor.schuettelKraft & 3];
  if (stoss && !oben) {
    if (!stoesse || t - erster > 1000) { stoesse = 0; erster = t; }
    if (++stoesse >= 4) { stoesse = 0; ruhe = t + 2500; teileTun(z.vor.schuetteln); }  // vier Stöße in einer Sekunde
  }
  oben = stoss;
}

void teileTakt() {
  static uint32_t akku = 0, ein = 0, weg = 0;
  uint32_t t = millis();
  if (!teileTun) return;
  if (axpDa && t - ein > 120) { ein = t; einTaste(); }
  if (axpDa && (!akku || t - akku > 30000)) { akku = t; akkuLesen(); }
  if (qmiDa && t - weg > 25) { weg = t; bewegung(t); }
}
