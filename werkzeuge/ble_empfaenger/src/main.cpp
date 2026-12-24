// Einmal-Firmware für ein ESP32-S3-Board, auf dem sonst ESPAltherma läuft. Sie liest JK-BMS über
// Bluetooth LE und liefert die Rohdaten im WLAN:
//
//   GET  /geraete                               JK-BMS in Reichweite
//   GET  /mitschnitt?adresse=aa:bb:..&sekunden=10  Benachrichtigungen eines BMS
//   POST /trennen?adresse=aa:bb:..              Laden und Entladen eines BMS ausschalten
//   POST /zuschalten?adresse=aa:bb:..           beides wieder einschalten
//   POST /hitzesperre?adresse=aa:bb:..          Ladesperre bei Hitze auf 55 °C, frei ab 50 °C
//   POST /zurueck                               ESPAltherma wieder starten
//
// Schon beim Start wird ESPAltherma wieder als Startsystem eingetragen. Jeder Absturz oder
// Stromausfall führt deshalb dorthin zurück, spätestens die Zeitgrenze. Geschrieben
// werden nur die Befehle aus TRENNEN, ZUSCHALTEN und HITZESPERRE, beliebige Register gehen nicht.
// Bleibt ein BMS getrennt, schaltet das Board es nach ZUSCHALTFRIST_MS von selbst wieder zu.

#include <Arduino.h>
#include <ArduinoJson.h>
#include <NimBLEDevice.h>
#include <Preferences.h>
#include <WebServer.h>
#include <WiFi.h>
#include <esp_ota_ops.h>

#include <array>
#include <mutex>
#include <vector>

namespace {

constexpr uint32_t LAUFZEIT_MAX_MS = 60UL * 60UL * 1000UL;
constexpr uint32_t ZUSCHALTFRIST_MS = 8UL * 60UL * 1000UL;
constexpr uint32_t ABSTAND_DER_ZUSCHALTVERSUCHE_MS = 15000;
constexpr uint32_t WLAN_WARTEZEIT_MS = 60UL * 1000UL;
constexpr uint32_t SUCHZEIT_MS = 8000;
constexpr uint32_t VERBINDUNGSZEIT_MS = 10000;
constexpr uint32_t ABBAUZEIT_MS = 3000;
constexpr uint32_t ABSTAND_DER_BEFEHLE_MS = 1500;
constexpr int VERBINDUNGSVERSUCHE = 6;
constexpr int8_t SENDELEISTUNG_DBM = 9;
constexpr long MITSCHNITT_MAX_SEKUNDEN = 30;
constexpr size_t MITSCHNITT_MAX_BYTES = 60000;

constexpr const char* ESPALTHERMA_NVS_BEREICH = "espaltherma";
constexpr const char* ESPALTHERMA_NVS_SCHLUESSEL = "cfg";

constexpr uint16_t JK_DIENST = 0xFFE0;
constexpr uint16_t JK_MERKMAL = 0xFFE1;

constexpr uint8_t REGISTER_LADEN = 0x1D;
constexpr uint8_t REGISTER_ENTLADEN = 0x1E;
constexpr uint8_t REGISTER_LADESPERRE_HITZE = 0x14;
constexpr uint8_t REGISTER_LADEFREIGABE_HITZE = 0x15;

using Befehl = std::array<uint8_t, 20>;
using Befehlsfolge = std::vector<Befehl>;

struct Benachrichtigung {
  uint32_t zeit_ms;
  std::vector<uint8_t> daten;
};

WebServer webserver(80);
std::mutex mitschnitt_schutz;
std::vector<Benachrichtigung> mitschnitt;
size_t mitschnitt_bytes = 0;
String fehlerprotokoll;
String getrenntes_bms;
uint32_t getrennt_seit_ms = 0;

Befehl befehl_bauen(uint8_t kennung, uint8_t laenge, uint32_t wert) {
  Befehl befehl{0xAA, 0x55, 0x90, 0xEB, kennung, laenge};
  for (size_t index = 0; index < sizeof(wert); index++) {
    befehl[6 + index] = wert >> (8 * index);
  }
  uint8_t summe = 0;
  for (size_t index = 0; index < befehl.size() - 1; index++) {
    summe += befehl[index];
  }
  befehl.back() = summe;
  return befehl;
}

Befehl leseabfrage(uint8_t kennung) { return befehl_bauen(kennung, 0, 0); }

Befehl schreibbefehl(uint8_t kennung, uint32_t wert) { return befehl_bauen(kennung, sizeof(wert), wert); }

const Befehl GERAETEINFO_LESEN = leseabfrage(0x97);
const Befehl EINSTELLUNGEN_LESEN = leseabfrage(0x96);

const Befehlsfolge MITSCHNEIDEN = {GERAETEINFO_LESEN, EINSTELLUNGEN_LESEN};
const Befehlsfolge TRENNEN = {GERAETEINFO_LESEN, EINSTELLUNGEN_LESEN, schreibbefehl(REGISTER_LADEN, 0),
                              schreibbefehl(REGISTER_ENTLADEN, 0), EINSTELLUNGEN_LESEN};
const Befehlsfolge ZUSCHALTEN = {GERAETEINFO_LESEN, EINSTELLUNGEN_LESEN, schreibbefehl(REGISTER_ENTLADEN, 1),
                                 schreibbefehl(REGISTER_LADEN, 1), EINSTELLUNGEN_LESEN};
const Befehlsfolge HITZESPERRE = {GERAETEINFO_LESEN, EINSTELLUNGEN_LESEN,
                                  schreibbefehl(REGISTER_LADEFREIGABE_HITZE, 500),
                                  schreibbefehl(REGISTER_LADESPERRE_HITZE, 550), EINSTELLUNGEN_LESEN};

bool espaltherma_als_startsystem_eintragen() {
  const esp_partition_t* laufend = esp_ota_get_running_partition();
  const esp_partition_t* andere = esp_ota_get_next_update_partition(laufend);
  return andere != nullptr && andere != laufend && esp_ota_set_boot_partition(andere) == ESP_OK;
}

void neu_starten() {
  delay(500);
  ESP.restart();
}

// Der WLAN-Zugang liegt schon auf dem Board. So steckt er weder in dieser Firmware noch im Quelltext.
bool wlan_verbinden() {
  Preferences einstellungen;
  einstellungen.begin(ESPALTHERMA_NVS_BEREICH, true);
  const String gespeichert = einstellungen.getString(ESPALTHERMA_NVS_SCHLUESSEL, "");
  einstellungen.end();

  JsonDocument konfiguration;
  if (deserializeJson(konfiguration, gespeichert) != DeserializationError::Ok) {
    return false;
  }
  WiFi.persistent(false);
  WiFi.mode(WIFI_STA);
  WiFi.begin(konfiguration["wifi"]["ssid"].as<const char*>(), konfiguration["wifi"]["pwd"].as<const char*>());
  return WiFi.waitForConnectResult(WLAN_WARTEZEIT_MS) == WL_CONNECTED;
}

String als_hex(const uint8_t* daten, size_t laenge) {
  String text;
  text.reserve(laenge * 2);
  char ziffern[3];
  for (size_t index = 0; index < laenge; index++) {
    snprintf(ziffern, sizeof(ziffern), "%02x", daten[index]);
    text += ziffern;
  }
  return text;
}

// Fremde Bluetooth-Geräte in der Umgebung werden nur gezählt, nicht genannt.
void geraete_senden() {
  NimBLEScan* suche = NimBLEDevice::getScan();
  suche->setActiveScan(true);
  const NimBLEScanResults funde = suche->getResults(SUCHZEIT_MS, false);

  JsonDocument antwort;
  antwort["andere_geraete"] = 0;
  const JsonArray gefundene_bms = antwort["bms"].to<JsonArray>();
  for (int index = 0; index < funde.getCount(); index++) {
    const NimBLEAdvertisedDevice* geraet = funde.getDevice(index);
    if (!geraet->isAdvertisingService(NimBLEUUID(JK_DIENST))) {
      antwort["andere_geraete"] = antwort["andere_geraete"].as<int>() + 1;
      continue;
    }
    const std::string hersteller = geraet->getManufacturerData();
    const JsonObject eintrag = gefundene_bms.add<JsonObject>();
    eintrag["adresse"] = geraet->getAddress().toString();
    eintrag["adresstyp"] = geraet->getAddressType();
    eintrag["name"] = geraet->getName();
    eintrag["rssi"] = geraet->getRSSI();
    eintrag["hersteller"] = als_hex(reinterpret_cast<const uint8_t*>(hersteller.data()), hersteller.size());
  }
  suche->clearResults();

  String text;
  serializeJson(antwort, text);
  webserver.send(200, "application/json", text);
}

void benachrichtigung_merken(NimBLERemoteCharacteristic*, uint8_t* daten, size_t laenge, bool) {
  const std::lock_guard<std::mutex> sperre(mitschnitt_schutz);
  if (mitschnitt_bytes + laenge <= MITSCHNITT_MAX_BYTES) {
    mitschnitt.push_back({millis(), std::vector<uint8_t>(daten, daten + laenge)});
    mitschnitt_bytes += laenge;
  }
}

void fehler_merken(const char* phase, const NimBLEClient& verbindung) {
  fehlerprotokoll += String(phase) + ": Fehler " + String(verbindung.getLastError()) + "\n";
}

// Manche BMS haben zwei Merkmale mit derselben Kennung, eines zum Schreiben und eines zum Melden.
bool abonnieren_und_senden(NimBLEClient& verbindung, const Befehlsfolge& befehle) {
  NimBLERemoteService* dienst = verbindung.getService(NimBLEUUID(JK_DIENST));
  if (dienst == nullptr) {
    fehler_merken("Dienst suchen", verbindung);
    return false;
  }
  NimBLERemoteCharacteristic* schreibbar = nullptr;
  bool abonniert = false;
  for (NimBLERemoteCharacteristic* merkmal : dienst->getCharacteristics(true)) {
    if (merkmal->getUUID() != NimBLEUUID(JK_MERKMAL)) {
      continue;
    }
    if (merkmal->canNotify()) {
      abonniert = merkmal->subscribe(true, benachrichtigung_merken) || abonniert;
    }
    if (merkmal->canWrite() || merkmal->canWriteNoResponse()) {
      schreibbar = merkmal;
    }
  }
  if (!abonniert || schreibbar == nullptr) {
    fehler_merken("abonnieren", verbindung);
    return false;
  }
  for (const Befehl& befehl : befehle) {
    if (!schreibbar->writeValue(befehl.data(), befehl.size(), !schreibbar->canWriteNoResponse())) {
      fehler_merken("senden", verbindung);
      return false;
    }
    delay(ABSTAND_DER_BEFEHLE_MS);
  }
  return true;
}

void mitschnitt_leeren() {
  const std::lock_guard<std::mutex> sperre(mitschnitt_schutz);
  mitschnitt.clear();
  mitschnitt_bytes = 0;
}

void mitschnitt_ausgeben() {
  const std::lock_guard<std::mutex> sperre(mitschnitt_schutz);
  webserver.setContentLength(CONTENT_LENGTH_UNKNOWN);
  webserver.send(200, "application/x-ndjson", "");
  for (const Benachrichtigung& eintrag : mitschnitt) {
    webserver.sendContent("{\"ms\":" + String(eintrag.zeit_ms) + ",\"daten\":\"" +
                          als_hex(eintrag.daten.data(), eintrag.daten.size()) + "\"}\n");
  }
  webserver.sendContent("");
}

// Eine zweite Verbindung würde scheitern, solange die vorige noch abgebaut wird.
void verbindung_abbauen(NimBLEClient& verbindung) {
  verbindung.disconnect();
  const uint32_t beginn = millis();
  while (verbindung.isConnected() && millis() - beginn < ABBAUZEIT_MS) {
    delay(20);
  }
}

bool verbinden_und_senden(NimBLEClient& verbindung, const NimBLEAddress& adresse, const Befehlsfolge& befehle) {
  for (int versuch = 0; versuch < VERBINDUNGSVERSUCHE; versuch++) {
    if (!verbindung.connect(adresse)) {
      fehler_merken("verbinden", verbindung);
    } else if (abonnieren_und_senden(verbindung, befehle)) {
      return true;
    }
    verbindung_abbauen(verbindung);
  }
  return false;
}

NimBLEClient& einzige_verbindung() {
  static NimBLEClient* verbindung = NimBLEDevice::createClient();
  verbindung->setConnectTimeout(VERBINDUNGSZEIT_MS);
  return *verbindung;
}

bool befehle_ausfuehren(const String& adresse, const Befehlsfolge& befehle, uint32_t nachlauf_ms) {
  mitschnitt_leeren();
  fehlerprotokoll = "";
  NimBLEClient& verbindung = einzige_verbindung();
  if (!verbinden_und_senden(verbindung, NimBLEAddress(adresse.c_str(), BLE_ADDR_PUBLIC), befehle)) {
    return false;
  }
  delay(nachlauf_ms);
  verbindung_abbauen(verbindung);
  return true;
}

void ergebnis_senden(bool erfolgreich) {
  if (erfolgreich) {
    mitschnitt_ausgeben();
  } else {
    webserver.send(502, "text/plain", fehlerprotokoll);
  }
}

void mitschnitt_senden() {
  const long sekunden = constrain(webserver.arg("sekunden").toInt(), 1L, MITSCHNITT_MAX_SEKUNDEN);
  ergebnis_senden(befehle_ausfuehren(webserver.arg("adresse"), MITSCHNEIDEN, sekunden * 1000));
}

// Die Frist beginnt vor dem Senden, denn auch ein abgebrochener Versuch kann schon getrennt haben.
void trennen() {
  if (!getrenntes_bms.isEmpty()) {
    webserver.send(409, "text/plain", "Es ist schon ein BMS getrennt\n");
    return;
  }
  getrenntes_bms = webserver.arg("adresse");
  getrennt_seit_ms = millis();
  ergebnis_senden(befehle_ausfuehren(getrenntes_bms, TRENNEN, 0));
}

void zuschalten() {
  const String adresse = webserver.arg("adresse");
  const bool erfolgreich = befehle_ausfuehren(adresse, ZUSCHALTEN, 0);
  if (erfolgreich && adresse == getrenntes_bms) {
    getrenntes_bms = "";
  }
  ergebnis_senden(erfolgreich);
}

void vergessenes_bms_zuschalten() {
  if (getrenntes_bms.isEmpty() || millis() - getrennt_seit_ms < ZUSCHALTFRIST_MS) {
    return;
  }
  if (befehle_ausfuehren(getrenntes_bms, ZUSCHALTEN, 0)) {
    getrenntes_bms = "";
  } else {
    delay(ABSTAND_DER_ZUSCHALTVERSUCHE_MS);
  }
}

void webserver_starten() {
  webserver.on("/geraete", HTTP_GET, geraete_senden);
  webserver.on("/mitschnitt", HTTP_GET, mitschnitt_senden);
  webserver.on("/trennen", HTTP_POST, trennen);
  webserver.on("/zuschalten", HTTP_POST, zuschalten);
  webserver.on("/hitzesperre", HTTP_POST,
               [] { ergebnis_senden(befehle_ausfuehren(webserver.arg("adresse"), HITZESPERRE, 0)); });
  webserver.on("/zurueck", HTTP_POST, [] {
    if (!getrenntes_bms.isEmpty()) {
      webserver.send(409, "text/plain", "Erst das getrennte BMS zuschalten\n");
      return;
    }
    webserver.send(200, "text/plain", "Starte ESPAltherma\n");
    neu_starten();
  });
  webserver.begin();
}

}  // namespace

void setup() {
  const bool rueckweg_gesichert = espaltherma_als_startsystem_eintragen();
  if (!rueckweg_gesichert || !wlan_verbinden()) {
    neu_starten();
  }
  NimBLEDevice::init("");
  NimBLEDevice::setPower(SENDELEISTUNG_DBM);
  webserver_starten();
}

void loop() {
  webserver.handleClient();
  vergessenes_bms_zuschalten();
  if (getrenntes_bms.isEmpty() && millis() > LAUFZEIT_MAX_MS) {
    neu_starten();
  }
  delay(5);
}
