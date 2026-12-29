// Einrichtung über USB: der PC schickt Zeilen „JARVIS {json}“, das Gerät antwortet genauso.
#include <Preferences.h>
#include <WiFi.h>
#include <Wire.h>
#include <cJSON.h>
#include <esp_mac.h>
#include "geraet.h"

Einrichtung einr;
static Preferences prefs;

void einrLaden() {
  prefs.begin("rund", false);
  einr.ssid = prefs.getString("ssid", "");
  einr.pw = prefs.getString("pw", "");
  einr.url = prefs.getString("url", "");
  einr.fp = prefs.getString("fp", "");
  einr.token = prefs.getString("token", "");
  einr.name = prefs.getString("name", "");
  prefs.end();
}
void einrSpeichern() {
  prefs.begin("rund", false);
  prefs.putString("ssid", einr.ssid);
  prefs.putString("pw", einr.pw);
  prefs.putString("url", einr.url);
  prefs.putString("fp", einr.fp);
  prefs.putString("token", einr.token);
  prefs.putString("name", einr.name);
  prefs.end();
}
String geraeteId() {
  static String id;
  if (!id.length()) {
    uint8_t m[6];
    esp_read_mac(m, ESP_MAC_WIFI_STA);
    char b[13];
    snprintf(b, sizeof b, "%02x%02x%02x%02x%02x%02x", m[0], m[1], m[2], m[3], m[4], m[5]);
    id = b;
  }
  return id;
}
bool i2cDa(uint8_t a) { Wire.beginTransmission(a); return Wire.endTransmission() == 0; }

static void senden(cJSON *j) {
  char *t = cJSON_PrintUnformatted(j);
  Serial.print("\nJARVIS ");
  Serial.println(t);
  cJSON_free(t);
  cJSON_Delete(j);
}

static void status(const char *zu) {  // nie Passwort oder Schlüssel ausgeben
  cJSON *j = cJSON_CreateObject();
  cJSON_AddStringToObject(j, "zu", zu);
  cJSON_AddStringToObject(j, "geraet", "jarvis-rund");
  cJSON_AddStringToObject(j, "modell", RUND_MODELL);
  cJSON_AddStringToObject(j, "version", RUND_VERSION);
  cJSON_AddStringToObject(j, "id", geraeteId().c_str());
  cJSON_AddStringToObject(j, "name", einr.name.c_str());
  cJSON_AddStringToObject(j, "ssid", einr.ssid.c_str());
  cJSON_AddStringToObject(j, "url", einr.url.c_str());
  cJSON_AddBoolToObject(j, "eingerichtet", einr.ssid.length() && einr.url.length() && einr.token.length());
  cJSON_AddBoolToObject(j, "wlan", z.wlan);
  cJSON_AddNumberToObject(j, "wlan_status", WiFi.status());
  cJSON_AddNumberToObject(j, "wlan_grund", z.wlanGrund);
  cJSON_AddStringToObject(j, "ip", z.wlan ? WiFi.localIP().toString().c_str() : "");
  cJSON_AddNumberToObject(j, "rssi", z.wlan ? WiFi.RSSI() : 0);
  cJSON_AddBoolToObject(j, "server", z.online);
  cJSON_AddBoolToObject(j, "abgemeldet", z.abgemeldet);
  cJSON_AddNumberToObject(j, "flash_mb", ESP.getFlashChipSize() >> 20);
  cJSON_AddNumberToObject(j, "psram_mb", (ESP.getPsramSize() + 524288) >> 20);
  cJSON *t = cJSON_AddObjectToObject(j, "teile");
  cJSON_AddBoolToObject(t, "touch", i2cDa(0x5A));
  cJSON_AddBoolToObject(t, "lautsprecher", tonStatus.codec);
  cJSON_AddBoolToObject(t, "mikrofon", tonStatus.mikro);
  cJSON_AddBoolToObject(t, "wachwort", tonStatus.sr);
  cJSON_AddStringToObject(t, "wachwort_info", tonStatus.wort);
  senden(j);
}

static void wlanSuche() {
  // Ohne Verbindung versucht das Gerät es dauernd neu, und so lange lehnt der Chip jede Suche ab: Versuche kurz anhalten.
  bool halt = WiFi.status() != WL_CONNECTED;
  z.wlanSuche = 1;
  if (halt) { delay(700); WiFi.setAutoReconnect(false); WiFi.disconnect(); delay(200); }
  int n = WiFi.scanNetworks();
  if (n < 0) { delay(500); n = WiFi.scanNetworks(); }
  if (halt) WiFi.setAutoReconnect(true);
  z.wlanSuche = 2;
  cJSON *j = cJSON_CreateObject();
  cJSON_AddStringToObject(j, "zu", "wlan");
  cJSON_AddBoolToObject(j, "ok", n >= 0);
  cJSON *l = cJSON_AddArrayToObject(j, "netze");
  for (int i = 0; i < n && i < 20; i++) {
    cJSON *e = cJSON_CreateObject();
    cJSON_AddStringToObject(e, "ssid", WiFi.SSID(i).c_str());
    cJSON_AddNumberToObject(e, "rssi", WiFi.RSSI(i));
    cJSON_AddItemToArray(l, e);
  }
  WiFi.scanDelete();
  senden(j);
}

static void befehl(const char *t) {
  cJSON *j = cJSON_Parse(t);
  if (!j) return;
  auto s = [&](const char *k, String &ziel) {
    cJSON *v = cJSON_GetObjectItemCaseSensitive(j, k);
    if (cJSON_IsString(v) && strlen(v->valuestring) < 400) ziel = v->valuestring;
  };
  String was;
  s("was", was);
  if (was == "hallo" || was == "status") status(was.c_str());
  else if (was == "setzen") {
    s("ssid", einr.ssid);
    s("pw", einr.pw);
    s("url", einr.url);
    s("fp", einr.fp);
    s("token", einr.token);
    s("name", einr.name);
    einrSpeichern();
    status("setzen");
    Serial.flush();
    delay(300);
    ESP.restart();
  } else if (was == "wlan") wlanSuche();
  else if (was == "finden") { arbeitTon("finden"); status("finden"); }
  else if (was == "neustart") { status("neustart"); Serial.flush(); delay(300); ESP.restart(); }
  cJSON_Delete(j);
}

void usbStart() {
  Serial.setRxBufferSize(4096);
  Serial.setTxTimeoutMs(50);
  Serial.begin(115200);
}

void usbTakt() {
  static char b[2048];
  static int n = 0;
  while (Serial.available()) {
    int c = Serial.read();
    if (c == '\r') continue;
    if (c != '\n') { if (n < (int)sizeof b - 1) b[n++] = c; continue; }
    b[n] = 0;
    n = 0;
    if (!strncmp(b, "JARVIS {", 8)) befehl(b + 7);
  }
}
