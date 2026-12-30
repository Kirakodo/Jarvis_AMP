// Mikrofone (ES7210), Lautsprecher (ES8311) und Wachwort „Jarvis“ (WakeNet, läuft ganz auf dem Gerät).
#include <ESP_I2S.h>
#include <Preferences.h>
#include <Wire.h>
#include "geraet.h"
extern "C" {
#include "esp_afe_sr_iface.h"
#include "esp_afe_sr_models.h"
#include "esp_wn_models.h"
#include "model_path.h"
}

TonStatus tonStatus = {false, false, false, ""};
volatile bool wachGehoert = false;
static I2SClass i2s;
static SemaphoreHandle_t spielSchloss;
constexpr int RATE = 16000;
constexpr uint8_t DAC = 0x18, ADC = 0x40;

static bool schreib(uint8_t adr, uint8_t reg, uint8_t wert) {
  Wire.beginTransmission(adr);
  Wire.write(reg);
  Wire.write(wert);
  return Wire.endTransmission() == 0;
}
static uint8_t lies(uint8_t adr, uint8_t reg) {
  Wire.beginTransmission(adr);
  Wire.write(reg);
  if (Wire.endTransmission(false) != 0 || Wire.requestFrom(adr, (uint8_t)1) != 1) return 0;
  return Wire.read();
}
static void bits(uint8_t adr, uint8_t reg, uint8_t maske, uint8_t wert) { schreib(adr, reg, (lies(adr, reg) & ~maske) | (wert & maske)); }

// Reihenfolge nach dem ES8311-Treiber von Espressif (16 kHz, MCLK = 256 × Rate, 16 Bit, Slave)
static bool dacStart() {
  if (!schreib(DAC, 0x00, 0x1F)) return false;
  delay(20);
  schreib(DAC, 0x00, 0x00);
  schreib(DAC, 0x00, 0x80);
  schreib(DAC, 0x01, 0x3F);
  bits(DAC, 0x06, 0x20, 0);
  bits(DAC, 0x02, 0xF8, 0);
  schreib(DAC, 0x03, 0x10);
  schreib(DAC, 0x04, 0x10);
  schreib(DAC, 0x05, 0x00);
  bits(DAC, 0x06, 0x1F, 0x03);
  bits(DAC, 0x07, 0x3F, 0x00);
  schreib(DAC, 0x08, 0xFF);
  bits(DAC, 0x00, 0x40, 0);
  schreib(DAC, 0x09, 0x0C);
  schreib(DAC, 0x0A, 0x0C);
  schreib(DAC, 0x0D, 0x01);
  schreib(DAC, 0x0E, 0x02);
  schreib(DAC, 0x12, 0x00);
  schreib(DAC, 0x13, 0x10);
  schreib(DAC, 0x1C, 0x6A);
  return schreib(DAC, 0x37, 0x08);
}

// Reihenfolge nach dem ES7210-Treiber von Espressif (Slave, I2S, Mikrofon 1 links, Mikrofon 2 rechts, 30 dB)
static void adcMikros() {
  for (int r = 0x43; r <= 0x46; r++) bits(ADC, r, 0x10, 0);
  schreib(ADC, 0x4B, 0xFF);
  schreib(ADC, 0x4C, 0xFF);
  bits(ADC, 0x01, 0x0B, 0);
  schreib(ADC, 0x4B, 0x00);
  bits(ADC, 0x43, 0x1F, 0x1A);
  bits(ADC, 0x44, 0x1F, 0x1A);
  schreib(ADC, 0x12, 0x00);
}
static bool adcStart() {
  if (!schreib(ADC, 0x00, 0xFF)) return false;
  schreib(ADC, 0x00, 0x41);
  schreib(ADC, 0x01, 0x3F);
  const uint8_t folge[][2] = {{0x09, 0x30}, {0x0A, 0x30}, {0x23, 0x2A}, {0x22, 0x0A}, {0x20, 0x0A}, {0x21, 0x2A}};
  for (auto &f : folge) schreib(ADC, f[0], f[1]);
  bits(ADC, 0x08, 0x01, 0);
  schreib(ADC, 0x40, 0x43);
  schreib(ADC, 0x41, 0x70);
  schreib(ADC, 0x42, 0x70);
  schreib(ADC, 0x07, 0x20);
  schreib(ADC, 0x02, 0xC1);
  adcMikros();
  schreib(ADC, 0x11, 0x60);
  uint8_t takt = lies(ADC, 0x01);
  schreib(ADC, 0x01, takt);
  schreib(ADC, 0x06, 0x00);
  schreib(ADC, 0x40, 0x43);
  for (int r = 0x47; r <= 0x4A; r++) schreib(ADC, r, 0x08);
  adcMikros();
  schreib(ADC, 0x40, 0x43);
  schreib(ADC, 0x00, 0x71);
  return schreib(ADC, 0x00, 0x41);
}

// ---------------------------------------------------------------- Aufnahme
constexpr size_t MAX_SAMPLES = RATE * 20;
static int16_t *rec;
static volatile size_t recN;
static volatile bool recAn, gesprochen;
static volatile uint32_t recStart, letzteStimme;
static float grund = 200;  // Grundrauschen

void aufnahmeStart() {
  recN = 0;
  gesprochen = false;
  recStart = letzteStimme = millis();
  recAn = true;
}
size_t aufnahmeEnde() { recAn = false; return recN; }
const int16_t *aufnahmePuffer() { return rec; }
bool aufnahmeAn() { return recAn; }
bool aufnahmeGesprochen() { return gesprochen; }
bool aufnahmeFertig(uint32_t stilleMs) {
  uint32_t t = millis();
  if (recN >= MAX_SAMPLES) return true;
  if (!gesprochen) return t - recStart > 6000;
  return t - letzteStimme > stilleMs;
}

static void mikroStueck(const int16_t *p, int n, int vad) {
  float summe = 0;
  for (int i = 0; i < n; i++) summe += (float)p[i] * p[i];
  float rms = sqrtf(summe / (n ? n : 1));
  grund += (rms - grund) * (rms < grund ? 0.1f : 0.002f);
  if (grund < 30) grund = 30;
  bool stimme = vad >= 0 ? vad && rms > grund * 1.3f : rms > grund * 3 && rms > 250;
  if (!recAn) return;
  if (stimme) { gesprochen = true; letzteStimme = millis(); }
  if (z.phase == HOERT) { float l = rms / 4000; z.laut = z.laut * 0.6f + (l > 1 ? 1 : l) * 0.4f; }
  size_t frei = MAX_SAMPLES - recN;
  size_t m = (size_t)n < frei ? n : frei;
  memcpy(rec + recN, p, m * 2);
  recN = recN + m;
}

// ---------------------------------------------------------------- Wachwort
static const esp_afe_sr_iface_t *afe = nullptr;
static esp_afe_sr_data_t *afeDaten = nullptr;

static void fetchTask(void *) {
  bool an = true;
  for (;;) {
    bool soll = z.vor.wachwort && !z.vor.mikroAus;
    if (soll != an) {
      if (soll) afe->enable_wakenet(afeDaten); else afe->disable_wakenet(afeDaten);
      an = soll;
    }
    afe_fetch_result_t *r = afe->fetch(afeDaten);
    if (!r || r->ret_value == ESP_FAIL) { vTaskDelay(20); continue; }
    if (r->wakeup_state == WAKENET_DETECTED && an && z.phase != SPRICHT) wachGehoert = true;
    if (r->data) mikroStueck(r->data, r->data_size / 2, r->vad_state == VAD_SPEECH);
  }
}

static void mikroTask(void *) {
  int stueck = afe ? afe->get_feed_chunksize(afeDaten) : 512;
  int16_t *b = (int16_t *)heap_caps_malloc(stueck * 4, MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT);
  for (;;) {
    size_t da = i2s.readBytes((char *)b, stueck * 4);
    if (da < (size_t)stueck * 4) { vTaskDelay(10); continue; }
    if (z.vor.mikroAus) memset(b, 0, stueck * 4);  // stumm heißt: es verlässt kein Ton das Gerät
    if (afe) {
      afe->feed(afeDaten, b);
    } else {
      for (int i = 0; i < stueck; i++) b[i] = (b[i * 2] + b[i * 2 + 1]) / 2;
      mikroStueck(b, stueck, -1);
    }
  }
}

static void wachwortStart() {
  // Stürzt das Gerät beim Laden des Wachworts ab, bleibt es beim dritten Start aus (Antippen geht weiter).
  Preferences p;
  p.begin("rund", false);
  int versuche = p.getInt("sr", 0);
  if (versuche >= 2) {
    tonStatus.wort = "aus (Start schlug fehl)";
    p.putInt("sr", versuche >= 12 ? 0 : versuche + 1);  // nach zehn Starts noch einmal versuchen
    p.end();
    return;
  }
  p.putInt("sr", versuche + 1);
  p.end();
  srmodel_list_t *m = esp_srmodel_init("model");
  char *name = m ? esp_srmodel_filter(m, ESP_WN_PREFIX, "jarvis") : nullptr;
  if (!name) {
    tonStatus.wort = "Modell fehlt";
  } else {
    afe_config_t *c = afe_config_init("MM", m, AFE_TYPE_SR, AFE_MODE_LOW_COST);
    c->wakenet_model_name = strdup(name);  // afe_config_free gibt den Namen frei
    c->wakenet_init = true;
    c->aec_init = false;
    c->vad_min_noise_ms = 300;  // Standard ist eine ganze Sekunde „spricht noch“ nach dem letzten Wort, die käme zur Pause dazu
    c->memory_alloc_mode = AFE_MEMORY_ALLOC_MORE_PSRAM;
    c->afe_perferred_core = 0;
    c->afe_perferred_priority = 5;
    afe = esp_afe_handle_from_config(c);
    afeDaten = afe ? afe->create_from_config(c) : nullptr;
    afe_config_free(c);
    if (!afeDaten) { afe = nullptr; tonStatus.wort = "Speicher zu klein"; }
    else { tonStatus.sr = true; tonStatus.wort = "Jarvis"; }
  }
}

static void srOkTask(void *) {  // eine Minute stabil: Zähler zurück
  vTaskDelay(pdMS_TO_TICKS(60000));
  Preferences p;
  p.begin("rund", false);
  if (tonStatus.sr) p.putInt("sr", 0);
  p.end();
  vTaskDelete(nullptr);
}

void tonStart() {
  spielSchloss = xSemaphoreCreateMutex();
  rec = (int16_t *)ps_malloc(MAX_SAMPLES * 2);
  pinMode(P_VERSTAERKER, OUTPUT);
  digitalWrite(P_VERSTAERKER, LOW);
  i2s.setPins(P_BCLK, P_WS, P_DOUT, P_DIN, P_MCLK);
  if (!rec || !i2s.begin(I2S_MODE_STD, RATE, I2S_DATA_BIT_WIDTH_16BIT, I2S_SLOT_MODE_STEREO, I2S_STD_SLOT_BOTH)) return;
  tonStatus.codec = dacStart();
  tonStatus.mikro = adcStart();
  tonLautstaerke(z.vor.laut);
  if (tonStatus.mikro) {
    wachwortStart();
    if (afe) xTaskCreatePinnedToCore(fetchTask, "sr", 8192, nullptr, 4, nullptr, 1);
    xTaskCreatePinnedToCore(mikroTask, "mikro", 4096, nullptr, 6, nullptr, 0);
    xTaskCreate(srOkTask, "srok", 3072, nullptr, 1, nullptr);
  }
}

void tonLautstaerke(int p) {
  p = constrain(p, 0, 100);
  // Kurve: 1..100 % sind etwa -32..0 dB (0,5 dB je Schritt, 0xBF = 0 dB)
  if (tonStatus.codec) schreib(DAC, 0x32, p ? 0xBF - (100 - p) * 64 / 100 : 0);
}

void tonSpielen(const int16_t *mono, size_t n) {
  if (!tonStatus.codec) return;
  xSemaphoreTake(spielSchloss, portMAX_DELAY);
  static int16_t st[512];
  while (n) {
    size_t m = n < 256 ? n : 256;
    for (size_t i = 0; i < m; i++) st[i * 2] = st[i * 2 + 1] = mono[i];
    i2s.write((uint8_t *)st, m * 4);
    mono += m;
    n -= m;
  }
  xSemaphoreGive(spielSchloss);
}

void tonPieps(int hz, int ms) {
  digitalWrite(P_VERSTAERKER, HIGH);
  int16_t b[160];
  int n = RATE * ms / 1000;
  for (int i = 0; i < n; i += 160) {
    for (int k = 0; k < 160; k++) {
      int j = i + k;
      float huelle = min(1.0f, min(j, n - j) / 160.0f);
      b[k] = j < n ? (int16_t)(6000 * huelle * sinf(6.2831853f * hz * j / RATE)) : 0;
    }
    tonSpielen(b, 160);
  }
}
