// Gemeinsamer Zustand und Schnittstellen der Jarvis-Firmware für das runde Display.
#pragma once
#include <Arduino.h>
#include "malen.h"

#ifndef RUND_VERSION
#define RUND_VERSION "0.0.0-test"
#endif
#define RUND_MODELL "ESP32-S3-Touch-AMOLED-1.75"

// Anschlüsse laut Waveshare (pin_config.h des Boards)
constexpr int P_LCD_D0 = 4, P_LCD_D1 = 5, P_LCD_D2 = 6, P_LCD_D3 = 7, P_LCD_CLK = 38, P_LCD_CS = 12, P_LCD_RST = 39;
constexpr int P_SDA = 15, P_SCL = 14, P_TP_INT = 11, P_TP_RST = 40, P_BOOT = 0;
constexpr int P_MCLK = 42, P_BCLK = 9, P_WS = 45, P_DOUT = 8, P_DIN = 10, P_VERSTAERKER = 46;

// ---- Einrichtung (vom PC über USB, bleibt bei Updates erhalten)
struct Einrichtung { String ssid, pw, url, fp, token, name; };
extern Einrichtung einr;
void einrLaden();
void drehungMerken(int grad);
void einrSpeichern();
// ---- Gemerkte WLANs: das stärkste, das da ist, gewinnt. einr.ssid/pw = das zuletzt gewählte (auch für ältere Firmware).
constexpr int MAX_NETZE = 8;
struct WlanNetz { char ssid[33], pw[65]; };
int netzeHolen(WlanNetz *ziel);  // Kopie, gibt die Anzahl zurück
bool netzMerken(const char *ssid, const char *pw, bool gleich);  // neu oder geändertes Passwort; gleich = sofort dorthin wechseln
void netzVergessen(const char *ssid);
void netzWaehlen(const char *ssid);
String geraeteId();  // MAC, z. B. "a1b2c3d4e5f6"

// ---- Was der Server vorgibt
struct Flaeche { int16_t x, y, w, h; char id[48]; };
constexpr int STUFE = 4;  // was diese Firmware kann (der Server richtet sich danach): 2 = laufende Zeiten, Gesten und Tasten frei belegbar, 3 = Tastatur und WLAN-Liste, 4 = alles selbst Gemalte dreht sich mit
constexpr int MAX_FLAECHEN = 24, MAX_SEITEN = 16;
struct Seite {
  char id[16], v[20], v2[20];  // v = Bild jetzt, v2 = nächstes Bild ab Zeitpunkt ab2
  uint32_t ab2, bis;           // bis: danach ist das Bild veraltet (0 = nie)
  char links[24], rechts[24], hoch[24], runter[24];  // Seite oder Befehl
  uint8_t live;                // 0 nichts, 1 Countdown mit Ring, 2 Stoppuhr, 3 nur Ring (Musik)
  uint32_t liveVon, liveBis, liveFarbe;
  int16_t liveY;
  uint8_t n;
  Flaeche f[MAX_FLAECHEN];
};
struct Vorgaben {
  int hell = 80, laut = 50, zurueck = 30, versatz = 3600, drehung = 0, stille = 900;
  bool mikroAus = false, wachwort = true, schutz = true, ringAn = true, ringRuhe = false;
  Ring ring;
  uint32_t farbe[8] = {0x22D3EE, 0x22D3EE, 0xA78BFA, 0x34D399, 0xFBBF24, 0xEF4444, 0x22D3EE, 0x22D3EE};
  uint32_t farbeMikro = 0xEF4444, randFarbe = 0x22D3EE, zeigerFarbe = 0xEF4444;
  uint8_t rand = 0;  // 0 aus, 1 Sekunden, 2 Minuten, 3 Stunden, 4 leuchten
  uint8_t randDicke = 4;
  bool sekundenZeiger = false;
  char tippen[24] = "sprechen", doppelt[24] = "", lang[24] = "sprechen";
  char taste[24] = "sprechen", tasteDoppelt[24] = "", tasteLang[24] = "mikro";  // BOOT
  char ein[24] = "", einLang[24] = "";                                           // PWR (über den Stromregler)
  char schuetteln[24] = "";
  uint8_t schuettelKraft = 2;
};
struct Zustand {
  SemaphoreHandle_t schloss;
  Vorgaben vor;
  Seite *seiten;  // [MAX_SEITEN], PSRAM
  int nSeiten = 0;
  volatile Phase phase = RUHE;
  volatile float laut = 0;         // Stimme bzw. Fortschritt 0..1
  volatile uint32_t phaseSeit = 0, lautZeigen = 0;
  volatile bool online = false, wlan = false, zeitDa = false, abgemeldet = false;
  volatile uint32_t neuMalen = 1, letzterServer = 0;
  volatile uint8_t wlanGrund = 0;  // warum das WLAN nicht geht (wifi_err_reason_t), 0 = verbunden oder noch kein Versuch zu Ende
  volatile uint32_t wlanStand = 0; // zählt jede Änderung an der WLAN-Liste
  char wlanName[33] = "", wlanWunsch[33] = "";  // verbunden mit / als Nächstes dorthin
  volatile bool wlanZeigen = false;             // Jarvis möchte die WLAN-Liste öffnen
  volatile uint8_t wlanSuche = 0;  // 1 = jemand sucht gerade nach Netzen, 2 = Suche fertig, neu verbinden
  char zeigt[16] = "uhr";          // Seite, die gerade zu sehen ist
  volatile int8_t akku = -1;       // Prozent, -1 = kein Akku
  volatile bool laedt = false;
  char zeige[16] = "";             // Seite, die gezeigt werden soll ("" = nichts verlangt)
  char hinweis[64] = "";           // kurzer Text am Gerät (ohne Server)
  uint32_t hinweisBis = 0;
  volatile uint16_t msBild = 0, msTeil = 0, msNetz = 0;  // Dauer: ganzes Bild, Animation, Antwort des Servers (sieht man in Jarvis)
};
extern Zustand z;
struct Sperre { Sperre() { xSemaphoreTake(z.schloss, portMAX_DELAY); } ~Sperre() { xSemaphoreGive(z.schloss); } };
void phaseSetzen(Phase p, float laut = 0);
void hinweis(const char *t, uint32_t ms = 4000);

// ---- Bilder vom Server (PSRAM, die zuletzt benutzten bleiben)
const uint16_t *bildDa(const char *v);    // nullptr = noch nicht geladen
void bilderStart();
void bilderMehr();                        // nach dem Start: mehr Plätze, wenn noch Speicher frei ist
int bilderPlaetze();

// ---- Netz
void netzStart();
void netzMehr();            // nach dem Ton: eigene Verbindung für Ereignisse, wenn der Speicher reicht
const char *wlanText();     // eine Zeile fürs Display: was mit dem WLAN los ist
bool arbeitMelden(const char *ev, const char *id, int wert = 0);  // Ereignis an den Server
bool arbeitSprechen();      // zuhören, senden, Antwort abspielen
bool arbeitTon(const char *id);
bool arbeitText(const char *ev, const char *id, const char *text);  // Ereignis mit Text
bool arbeitEingabe(const char *ziel, const char *text);  // am Gerät getippter Text
void arbeitStopp();         // laufende Sprach-Runde beenden
bool arbeitLaeuft();
void netzWach();             // gleich kommt wohl ein Ereignis: Verbindung schon aufbauen

// ---- Ton
struct TonStatus { bool codec, mikro, sr; const char *wort; };
extern TonStatus tonStatus;
void tonStart();
void tonLautstaerke(int proz);
void tonSpielen(const int16_t *mono, size_t n);  // 16 kHz, wartet bis angenommen
void tonPieps(int hz, int ms);
void aufnahmeStart();
size_t aufnahmeEnde();                            // gibt Samples zurück
const int16_t *aufnahmePuffer();
bool aufnahmeAn();
bool aufnahmeFertig(uint32_t stilleMs);           // Ende erkannt (Pause nach dem Reden, nichts gesagt, voll)
bool aufnahmeGesprochen();
extern volatile bool wachGehoert;

// ---- USB
void usbStart();
void usbTakt();
bool i2cDa(uint8_t adr);

// ---- Eigene Seiten des Geräts: WLAN-Liste und Tastatur (lokal.cpp)
void wlanOeffnen();
void eingabeOeffnen(const char *was, bool zahl);
bool lokalOffen();
bool lokalNeu();
void lokalZu();
void lokalTakt();
void lokalFinger(int x, int y, bool unten);
const uint16_t *lokalBild();  // ganzes Bild, nullptr = nichts offen

// ---- Akku, PWR-Taste und Bewegung (teile.cpp)
void teileStart();
void teileTakt();
extern void (*teileTun)(const char *was);
