// Einrichtung über USB: der PC schickt Zeilen „JARVIS {json}“, das Gerät antwortet genauso.
#include <Preferences.h>
#include <WiFi.h>
#include <Wire.h>
#include <cJSON.h>
#include <esp_mac.h>
#include "geraet.h"

Einrichtung einr;
static Preferences prefs;
static WlanNetz netze[MAX_NETZE];  // unter Sperre
static int nNetze = 0;

static void netzeSpeichern() {
  WlanNetz k[MAX_NETZE];
  int n = netzeHolen(k);
  Preferences p;
  p.begin("rund", false);
  p.putUChar("nn", n);
  for (int i = 0; i < MAX_NETZE; i++) {
    char s[4] = {'n', (char)('0' + i)}, w[4] = {'p', (char)('0' + i)};
    if (i < n) { p.putString(s, k[i].ssid); p.putString(w, k[i].pw); }
    else if (p.isKey(s)) { p.remove(s); p.remove(w); }
  }
  p.putString("ssid", n ? k[0].ssid : "");  // auch leer, sonst käme ein vergessenes WLAN beim nächsten Start zurück
  p.putString("pw", n ? k[0].pw : "");
  p.end();
}
int netzeHolen(WlanNetz *ziel) {
  Sperre s;
  memcpy(ziel, netze, sizeof netze);
  return nNetze;
}
static bool vorn(const char *ssid, const char *pw) {  // an die erste Stelle, unter Sperre; pw = nullptr: Passwort behalten
  int i = 0;
  while (i < nNetze && strcmp(netze[i].ssid, ssid)) i++;
  if (i == nNetze && (!pw || nNetze == MAX_NETZE)) return false;
  WlanNetz n;
  if (i < nNetze) n = netze[i]; else nNetze++;
  strlcpy(n.ssid, ssid, sizeof n.ssid);
  if (pw) strlcpy(n.pw, pw, sizeof n.pw);
  memmove(netze + 1, netze, sizeof(WlanNetz) * i);
  netze[0] = n;
  return true;
}
bool netzMerken(const char *ssid, const char *pw, bool gleich) {
  if (!*ssid || strlen(ssid) > 32 || strlen(pw) > 64) return false;
  {
    Sperre s;
    if (!vorn(ssid, pw)) return false;
    if (gleich) strlcpy(z.wlanWunsch, ssid, sizeof z.wlanWunsch);
    z.wlanStand++;
  }
  netzeSpeichern();
  return true;
}
void netzWaehlen(const char *ssid) {
  {
    Sperre s;
    if (!vorn(ssid, nullptr)) return;
    strlcpy(z.wlanWunsch, ssid, sizeof z.wlanWunsch);
    z.wlanStand++;
  }
  netzeSpeichern();
}
void netzVergessen(const char *ssid) {
  {
    Sperre s;
    int i = 0;
    while (i < nNetze && strcmp(netze[i].ssid, ssid)) i++;
    if (i == nNetze) return;
    memmove(netze + i, netze + i + 1, sizeof(WlanNetz) * (--nNetze - i));
    memset(netze + nNetze, 0, sizeof(WlanNetz));
    z.wlanStand++;
  }
  netzeSpeichern();
}

void einrLaden() {
  prefs.begin("rund", false);
  einr.ssid = prefs.getString("ssid", "");
  einr.pw = prefs.getString("pw", "");
  einr.url = prefs.getString("url", "");
  einr.fp = prefs.getString("fp", "");
  einr.token = prefs.getString("token", "");
  einr.name = prefs.getString("name", "");
  z.vor.drehung = prefs.getUShort("dreh", 0);  // gilt schon vor der ersten Verbindung (WLAN-Liste, Tastatur)
  nNetze = min<int>(prefs.getUChar("nn", 0), MAX_NETZE);
  for (int i = 0; i < nNetze; i++) {
    char s[4] = {'n', (char)('0' + i)}, w[4] = {'p', (char)('0' + i)};
    strlcpy(netze[i].ssid, prefs.getString(s, "").c_str(), sizeof netze[i].ssid);
    strlcpy(netze[i].pw, prefs.getString(w, "").c_str(), sizeof netze[i].pw);
  }
  prefs.end();
  // am PC eingetragen oder noch von einer älteren Firmware: gehört in die Liste
  if (einr.ssid.length() && einr.ssid.length() < 33 && (!nNetze || einr.ssid != netze[0].ssid || einr.pw != netze[0].pw)) {
    if (nNetze == MAX_NETZE) nNetze--;  // das älteste macht Platz
    vorn(einr.ssid.c_str(), einr.pw.c_str());
    netzeSpeichern();
  }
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
void drehungMerken(int grad) {
  Preferences p;
  p.begin("rund", false);
  p.putUShort("dreh", grad);
  p.end();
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
  WlanNetz k[MAX_NETZE];
  int n = netzeHolen(k);
  char an[33];
  { Sperre s; strlcpy(an, z.wlanName, sizeof an); }
  cJSON_AddStringToObject(j, "ssid", z.wlan ? an : n ? k[0].ssid : "");
  cJSON *l = cJSON_AddArrayToObject(j, "netze");
  for (int i = 0; i < n; i++) cJSON_AddItemToArray(l, cJSON_CreateString(k[i].ssid));
  cJSON_AddStringToObject(j, "url", einr.url.c_str());
  cJSON_AddBoolToObject(j, "eingerichtet", n && einr.url.length() && einr.token.length());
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
  if (lokalOffen()) lokalZu();  // sucht vielleicht selbst gerade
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
    WlanNetz k[MAX_NETZE];
    if (netzeHolen(k)) { einr.ssid = k[0].ssid; einr.pw = k[0].pw; }  // am Display zuletzt gewählt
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
