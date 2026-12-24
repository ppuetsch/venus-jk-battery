// Einmal-Firmware für ein ESP32-S3-Board, auf dem sonst ESPAltherma läuft. Sie liest JK-BMS über
// Bluetooth LE und liefert die Rohdaten im WLAN:
//
//   GET  /geraete                               JK-BMS in Reichweite
//   GET  /mitschnitt?adresse=aa:bb:..&sekunden=10  Benachrichtigungen eines BMS
//   POST /zurueck                               ESPAltherma wieder starten
//
// Schon beim Start wird ESPAltherma wieder als Startsystem eingetragen. Jeder Absturz oder
// Stromausfall führt deshalb dorthin zurück, spätestens die Zeitgrenze. An das BMS gehen nur die
// beiden Leseabfragen aus LESEABFRAGEN.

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
constexpr uint32_t WLAN_WARTEZEIT_MS = 60UL * 1000UL;
constexpr uint32_t SUCHZEIT_MS = 8000;
constexpr uint32_t VERBINDUNGSZEIT_MS = 10000;
constexpr uint32_t ABBAUZEIT_MS = 3000;
constexpr uint32_t ABSTAND_DER_ABFRAGEN_MS = 1500;
constexpr int VERBINDUNGSVERSUCHE = 6;
constexpr int8_t SENDELEISTUNG_DBM = 9;
constexpr long MITSCHNITT_MAX_SEKUNDEN = 30;
constexpr size_t MITSCHNITT_MAX_BYTES = 60000;

constexpr const char* ESPALTHERMA_NVS_BEREICH = "espaltherma";
constexpr const char* ESPALTHERMA_NVS_SCHLUESSEL = "cfg";

constexpr uint16_t JK_DIENST = 0xFFE0;
constexpr uint16_t JK_MERKMAL = 0xFFE1;

using Abfrage = std::array<uint8_t, 20>;

struct Benachrichtigung {
  uint32_t zeit_ms;
  std::vector<uint8_t> daten;
};

WebServer webserver(80);
std::mutex mitschnitt_schutz;
std::vector<Benachrichtigung> mitschnitt;
size_t mitschnitt_bytes = 0;
String fehlerprotokoll;

Abfrage leseabfrage(uint8_t befehl) {
  Abfrage abfrage{0xAA, 0x55, 0x90, 0xEB, befehl};
  uint8_t summe = 0;
  for (size_t index = 0; index < abfrage.size() - 1; index++) {
    summe += abfrage[index];
  }
  abfrage.back() = summe;
  return abfrage;
}

const std::array<Abfrage, 2> LESEABFRAGEN = {leseabfrage(0x97), leseabfrage(0x96)};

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
bool abonnieren_und_abfragen(NimBLEClient& verbindung) {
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
  for (const Abfrage& abfrage : LESEABFRAGEN) {
    schreibbar->writeValue(abfrage.data(), abfrage.size(), !schreibbar->canWriteNoResponse());
    delay(ABSTAND_DER_ABFRAGEN_MS);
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

bool verbinden_und_abfragen(NimBLEClient& verbindung, const NimBLEAddress& adresse) {
  for (int versuch = 0; versuch < VERBINDUNGSVERSUCHE; versuch++) {
    if (!verbindung.connect(adresse)) {
      fehler_merken("verbinden", verbindung);
    } else if (abonnieren_und_abfragen(verbindung)) {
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

void mitschnitt_senden() {
  const NimBLEAddress adresse(webserver.arg("adresse").c_str(), webserver.arg("adresstyp").toInt());
  const long sekunden = constrain(webserver.arg("sekunden").toInt(), 1L, MITSCHNITT_MAX_SEKUNDEN);
  mitschnitt_leeren();
  fehlerprotokoll = "";

  NimBLEClient& verbindung = einzige_verbindung();
  if (!verbinden_und_abfragen(verbindung, adresse)) {
    webserver.send(502, "text/plain", fehlerprotokoll);
    return;
  }
  delay(sekunden * 1000);
  verbindung_abbauen(verbindung);
  mitschnitt_ausgeben();
}

void webserver_starten() {
  webserver.on("/geraete", HTTP_GET, geraete_senden);
  webserver.on("/mitschnitt", HTTP_GET, mitschnitt_senden);
  webserver.on("/zurueck", HTTP_POST, [] {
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
  if (millis() > LAUFZEIT_MAX_MS) {
    neu_starten();
  }
  delay(5);
}
