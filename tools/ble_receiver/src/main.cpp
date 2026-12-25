// One-off firmware for an ESP32-S3 board that normally runs ESPAltherma. It reads JK BMS via Bluetooth LE
// and provides the raw data over Wi-Fi:
//
//   GET  /devices                               JK BMS in range
//   GET  /recording?address=aa:bb:..&seconds=10 notifications of one BMS
//   POST /disconnect?address=aa:bb:..           switch off charging and discharging of a BMS
//   POST /reconnect?address=aa:bb:..            switch both on again
//   POST /heat_lockout?address=aa:bb:..         charge lockout in heat at 55 °C, released from 50 °C
//   POST /back                                  start ESPAltherma again
//
// Right at startup, ESPAltherma is set as the boot system again. Every crash or power failure therefore leads
// back there, the time limit at the latest. Only the commands in DISCONNECT, RECONNECT and HEAT_LOCKOUT are
// written, arbitrary registers are not possible. If a BMS stays disconnected, the board reconnects it by itself
// after RECONNECT_AFTER_MS.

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

constexpr uint32_t MAX_RUNTIME_MS = 60UL * 60UL * 1000UL;
constexpr uint32_t RECONNECT_AFTER_MS = 8UL * 60UL * 1000UL;
constexpr uint32_t RECONNECT_RETRY_INTERVAL_MS = 15000;
constexpr uint32_t WIFI_TIMEOUT_MS = 60UL * 1000UL;
constexpr uint32_t SCAN_TIME_MS = 8000;
constexpr uint32_t CONNECT_TIMEOUT_MS = 10000;
constexpr uint32_t DISCONNECT_TIMEOUT_MS = 3000;
constexpr uint32_t COMMAND_INTERVAL_MS = 1500;
constexpr int CONNECT_ATTEMPTS = 6;
constexpr int8_t TRANSMIT_POWER_DBM = 9;
constexpr long MAX_RECORDING_SECONDS = 30;
constexpr size_t MAX_RECORDING_BYTES = 60000;

constexpr const char* ESPALTHERMA_NVS_NAMESPACE = "espaltherma";
constexpr const char* ESPALTHERMA_NVS_KEY = "cfg";

constexpr uint16_t JK_SERVICE = 0xFFE0;
constexpr uint16_t JK_CHARACTERISTIC = 0xFFE1;

constexpr uint8_t REGISTER_CHARGE = 0x1D;
constexpr uint8_t REGISTER_DISCHARGE = 0x1E;
constexpr uint8_t REGISTER_HEAT_LOCKOUT = 0x14;
constexpr uint8_t REGISTER_HEAT_RELEASE = 0x15;

using Command = std::array<uint8_t, 20>;
using CommandSequence = std::vector<Command>;

struct Notification {
  uint32_t time_ms;
  std::vector<uint8_t> data;
};

WebServer web_server(80);
std::mutex recording_mutex;
std::vector<Notification> recording;
size_t recording_bytes = 0;
String error_log;
String disconnected_bms;
uint32_t disconnected_since_ms = 0;

Command build_command(uint8_t id, uint8_t length, uint32_t value) {
  Command command{0xAA, 0x55, 0x90, 0xEB, id, length};
  for (size_t index = 0; index < sizeof(value); index++) {
    command[6 + index] = value >> (8 * index);
  }
  uint8_t sum = 0;
  for (size_t index = 0; index < command.size() - 1; index++) {
    sum += command[index];
  }
  command.back() = sum;
  return command;
}

Command read_command(uint8_t id) { return build_command(id, 0, 0); }

Command write_command(uint8_t id, uint32_t value) { return build_command(id, sizeof(value), value); }

const Command READ_DEVICE_INFO = read_command(0x97);
const Command READ_SETTINGS = read_command(0x96);

const CommandSequence RECORD = {READ_DEVICE_INFO, READ_SETTINGS};
const CommandSequence DISCONNECT = {READ_DEVICE_INFO, READ_SETTINGS, write_command(REGISTER_CHARGE, 0),
                                    write_command(REGISTER_DISCHARGE, 0), READ_SETTINGS};
const CommandSequence RECONNECT = {READ_DEVICE_INFO, READ_SETTINGS, write_command(REGISTER_DISCHARGE, 1),
                                   write_command(REGISTER_CHARGE, 1), READ_SETTINGS};
const CommandSequence HEAT_LOCKOUT = {READ_DEVICE_INFO, READ_SETTINGS,
                                      write_command(REGISTER_HEAT_RELEASE, 500),
                                      write_command(REGISTER_HEAT_LOCKOUT, 550), READ_SETTINGS};

bool set_espaltherma_as_boot_system() {
  const esp_partition_t* running = esp_ota_get_running_partition();
  const esp_partition_t* other = esp_ota_get_next_update_partition(running);
  return other != nullptr && other != running && esp_ota_set_boot_partition(other) == ESP_OK;
}

void restart() {
  delay(500);
  ESP.restart();
}

// The Wi-Fi credentials are already on the board. That keeps them out of this firmware and its source.
bool connect_wifi() {
  Preferences preferences;
  preferences.begin(ESPALTHERMA_NVS_NAMESPACE, true);
  const String stored = preferences.getString(ESPALTHERMA_NVS_KEY, "");
  preferences.end();

  JsonDocument configuration;
  if (deserializeJson(configuration, stored) != DeserializationError::Ok) {
    return false;
  }
  WiFi.persistent(false);
  WiFi.mode(WIFI_STA);
  WiFi.begin(configuration["wifi"]["ssid"].as<const char*>(), configuration["wifi"]["pwd"].as<const char*>());
  return WiFi.waitForConnectResult(WIFI_TIMEOUT_MS) == WL_CONNECTED;
}

String to_hex(const uint8_t* data, size_t length) {
  String text;
  text.reserve(length * 2);
  char digits[3];
  for (size_t index = 0; index < length; index++) {
    snprintf(digits, sizeof(digits), "%02x", data[index]);
    text += digits;
  }
  return text;
}

// Other Bluetooth devices nearby are only counted, not named.
void send_devices() {
  NimBLEScan* scan = NimBLEDevice::getScan();
  scan->setActiveScan(true);
  const NimBLEScanResults results = scan->getResults(SCAN_TIME_MS, false);

  JsonDocument response;
  response["other_devices"] = 0;
  const JsonArray found_bms = response["bms"].to<JsonArray>();
  for (int index = 0; index < results.getCount(); index++) {
    const NimBLEAdvertisedDevice* device = results.getDevice(index);
    if (!device->isAdvertisingService(NimBLEUUID(JK_SERVICE))) {
      response["other_devices"] = response["other_devices"].as<int>() + 1;
      continue;
    }
    const std::string manufacturer = device->getManufacturerData();
    const JsonObject entry = found_bms.add<JsonObject>();
    entry["address"] = device->getAddress().toString();
    entry["address_type"] = device->getAddressType();
    entry["name"] = device->getName();
    entry["rssi"] = device->getRSSI();
    entry["manufacturer"] = to_hex(reinterpret_cast<const uint8_t*>(manufacturer.data()), manufacturer.size());
  }
  scan->clearResults();

  String text;
  serializeJson(response, text);
  web_server.send(200, "application/json", text);
}

void store_notification(NimBLERemoteCharacteristic*, uint8_t* data, size_t length, bool) {
  const std::lock_guard<std::mutex> lock(recording_mutex);
  if (recording_bytes + length <= MAX_RECORDING_BYTES) {
    recording.push_back({millis(), std::vector<uint8_t>(data, data + length)});
    recording_bytes += length;
  }
}

void log_error(const char* phase, const NimBLEClient& connection) {
  error_log += String(phase) + ": error " + String(connection.getLastError()) + "\n";
}

// Some BMS have two characteristics with the same UUID, one for writing and one for notifying.
bool subscribe_and_send(NimBLEClient& connection, const CommandSequence& commands) {
  NimBLERemoteService* service = connection.getService(NimBLEUUID(JK_SERVICE));
  if (service == nullptr) {
    log_error("find service", connection);
    return false;
  }
  NimBLERemoteCharacteristic* writable = nullptr;
  bool subscribed = false;
  for (NimBLERemoteCharacteristic* characteristic : service->getCharacteristics(true)) {
    if (characteristic->getUUID() != NimBLEUUID(JK_CHARACTERISTIC)) {
      continue;
    }
    if (characteristic->canNotify()) {
      subscribed = characteristic->subscribe(true, store_notification) || subscribed;
    }
    if (characteristic->canWrite() || characteristic->canWriteNoResponse()) {
      writable = characteristic;
    }
  }
  if (!subscribed || writable == nullptr) {
    log_error("subscribe", connection);
    return false;
  }
  for (const Command& command : commands) {
    if (!writable->writeValue(command.data(), command.size(), !writable->canWriteNoResponse())) {
      log_error("send", connection);
      return false;
    }
    delay(COMMAND_INTERVAL_MS);
  }
  return true;
}

void clear_recording() {
  const std::lock_guard<std::mutex> lock(recording_mutex);
  recording.clear();
  recording_bytes = 0;
}

void print_recording() {
  const std::lock_guard<std::mutex> lock(recording_mutex);
  web_server.setContentLength(CONTENT_LENGTH_UNKNOWN);
  web_server.send(200, "application/x-ndjson", "");
  for (const Notification& entry : recording) {
    web_server.sendContent("{\"ms\":" + String(entry.time_ms) + ",\"data\":\"" +
                           to_hex(entry.data.data(), entry.data.size()) + "\"}\n");
  }
  web_server.sendContent("");
}

// A second connection would fail while the previous one is still being closed.
void close_connection(NimBLEClient& connection) {
  connection.disconnect();
  const uint32_t start = millis();
  while (connection.isConnected() && millis() - start < DISCONNECT_TIMEOUT_MS) {
    delay(20);
  }
}

bool connect_and_send(NimBLEClient& connection, const NimBLEAddress& address, const CommandSequence& commands) {
  for (int attempt = 0; attempt < CONNECT_ATTEMPTS; attempt++) {
    if (!connection.connect(address)) {
      log_error("connect", connection);
    } else if (subscribe_and_send(connection, commands)) {
      return true;
    }
    close_connection(connection);
  }
  return false;
}

NimBLEClient& single_connection() {
  static NimBLEClient* connection = NimBLEDevice::createClient();
  connection->setConnectTimeout(CONNECT_TIMEOUT_MS);
  return *connection;
}

bool run_commands(const String& address, const CommandSequence& commands, uint32_t listen_ms) {
  clear_recording();
  error_log = "";
  NimBLEClient& connection = single_connection();
  if (!connect_and_send(connection, NimBLEAddress(address.c_str(), BLE_ADDR_PUBLIC), commands)) {
    return false;
  }
  delay(listen_ms);
  close_connection(connection);
  return true;
}

void send_result(bool successful) {
  if (successful) {
    print_recording();
  } else {
    web_server.send(502, "text/plain", error_log);
  }
}

void send_recording() {
  const long seconds = constrain(web_server.arg("seconds").toInt(), 1L, MAX_RECORDING_SECONDS);
  send_result(run_commands(web_server.arg("address"), RECORD, seconds * 1000));
}

// The deadline starts before sending, because even an aborted attempt may already have disconnected.
void disconnect_bms() {
  if (!disconnected_bms.isEmpty()) {
    web_server.send(409, "text/plain", "A BMS is already disconnected\n");
    return;
  }
  disconnected_bms = web_server.arg("address");
  disconnected_since_ms = millis();
  send_result(run_commands(disconnected_bms, DISCONNECT, 0));
}

void reconnect_bms() {
  const String address = web_server.arg("address");
  const bool successful = run_commands(address, RECONNECT, 0);
  if (successful && address == disconnected_bms) {
    disconnected_bms = "";
  }
  send_result(successful);
}

void reconnect_forgotten_bms() {
  if (disconnected_bms.isEmpty() || millis() - disconnected_since_ms < RECONNECT_AFTER_MS) {
    return;
  }
  if (run_commands(disconnected_bms, RECONNECT, 0)) {
    disconnected_bms = "";
  } else {
    delay(RECONNECT_RETRY_INTERVAL_MS);
  }
}

void start_web_server() {
  web_server.on("/devices", HTTP_GET, send_devices);
  web_server.on("/recording", HTTP_GET, send_recording);
  web_server.on("/disconnect", HTTP_POST, disconnect_bms);
  web_server.on("/reconnect", HTTP_POST, reconnect_bms);
  web_server.on("/heat_lockout", HTTP_POST,
                [] { send_result(run_commands(web_server.arg("address"), HEAT_LOCKOUT, 0)); });
  web_server.on("/back", HTTP_POST, [] {
    if (!disconnected_bms.isEmpty()) {
      web_server.send(409, "text/plain", "Reconnect the disconnected BMS first\n");
      return;
    }
    web_server.send(200, "text/plain", "Starting ESPAltherma\n");
    restart();
  });
  web_server.begin();
}

}  // namespace

void setup() {
  const bool way_back_secured = set_espaltherma_as_boot_system();
  if (!way_back_secured || !connect_wifi()) {
    restart();
  }
  NimBLEDevice::init("");
  NimBLEDevice::setPower(TRANSMIT_POWER_DBM);
  start_web_server();
}

void loop() {
  web_server.handleClient();
  reconnect_forgotten_bms();
  if (disconnected_bms.isEmpty() && millis() > MAX_RUNTIME_MS) {
    restart();
  }
  delay(5);
}
