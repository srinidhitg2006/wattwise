/**
 * WattWise ESP32 DevKit V1 Firmware
 *
 * Sensors:
 *  - 2x INA219 (0x40 LED, 0x41 Fan) via I2C
 *  - HLK-LD2410C 24GHz mmWave Human Presence Sensor via UART2 (256000 baud)
 *  - DHT22 / AM2302 Temperature & Humidity Sensor
 * Actuators:
 *  - 12V LED Strip via MOSFET Driver (LEDC 5 kHz)
 *  - 12V 4-Wire PWM Fan (LEDC 25 kHz)
 *
 * Communication: HTTP/JSON over Wi-Fi to Laptop FastAPI Backend.
 * Required Arduino Libraries:
 *  - Adafruit INA219
 *  - DHT sensor library (Adafruit)
 *  - ld2410 (by ncmreynolds)
 *  - ArduinoJson (v7 or v6)
 */

#include <WiFi.h>
#include <HTTPClient.h>
#include <Wire.h>
#include <Adafruit_INA219.h>
#include <DHT.h>
#include <ld2410.h>
#include <ArduinoJson.h>
#include "config.h"

Adafruit_INA219 inaLed(INA219_LED_ADDR);
Adafruit_INA219 inaFan(INA219_FAN_ADDR);
DHT dht(PIN_DHT22, DHT_TYPE);
ld2410 radar;

bool inaLedReady = false;
bool inaFanReady = false;
bool radarReady = false;

// Confirmed applied states on ESP32 hardware
bool appliedLedOn = false;
int appliedLedBrightness = 0;
String appliedLedMode = "auto";

bool appliedFanOn = false;
int appliedFanSpeed = 0;
String appliedFanMode = "auto";

unsigned long lastTelemetryMs = 0;
unsigned long lastControlPollMs = 0;
unsigned long lastWifiAttemptMs = 0;

// Compatibility wrapper for Arduino-ESP32 v2.x and v3.x LEDC PWM
void setupPwmChannel(uint8_t pin, uint8_t channel, uint32_t freq, uint8_t resBits) {
#if ESP_ARDUINO_VERSION_MAJOR >= 3
  ledcAttach(pin, freq, resBits);
#else
  ledcSetup(channel, freq, resBits);
  ledcAttachPin(pin, channel);
#endif
}

void writePwmPct(uint8_t pin, uint8_t channel, int pct) {
  int clamped = constrain(pct, 0, 100);
  uint32_t duty = map(clamped, 0, 100, 0, 255);
#if ESP_ARDUINO_VERSION_MAJOR >= 3
  ledcWrite(pin, duty);
#else
  ledcWrite(channel, duty);
#endif
}

void applyActuators(bool ledOn, int ledPct, bool fanOn, int fanPct) {
  appliedLedOn = ledOn && (ledPct > 0);
  appliedLedBrightness = appliedLedOn ? constrain(ledPct, 0, 100) : 0;
  writePwmPct(PIN_LED_PWM, 0, appliedLedBrightness);

  appliedFanOn = fanOn && (fanPct > 0);
  appliedFanSpeed = appliedFanOn ? constrain(fanPct, 0, 100) : 0;
  writePwmPct(PIN_FAN_PWM, 1, appliedFanSpeed);
}

void ensureWiFiConnected() {
  if (WiFi.status() == WL_CONNECTED) return;
  unsigned long now = millis();
  if (now - lastWifiAttemptMs < WIFI_RECONNECT_MS) return;
  lastWifiAttemptMs = now;

  Serial.printf("[WiFi] Connecting to %s ...\n", WIFI_SSID);
  WiFi.mode(WIFI_STA);
  WiFi.begin(WIFI_SSID, WIFI_PASSWORD);
}

String buildUrl(const char* path) {
  return String("http://") + SERVER_LAN_IP + ":" + String(SERVER_PORT) + path;
}

void parseAndApplyCommands(JsonObject cmdObj) {
  if (cmdObj.isNull()) return;
  bool ledOn = cmdObj["led_on"] | appliedLedOn;
  int ledB = cmdObj["led_brightness"] | appliedLedBrightness;
  if (cmdObj["led_mode"].is<const char*>()) {
    appliedLedMode = cmdObj["led_mode"].as<String>();
  }

  bool fanOn = cmdObj["fan_on"] | appliedFanOn;
  int fanS = cmdObj["fan_speed"] | appliedFanSpeed;
  if (cmdObj["fan_mode"].is<const char*>()) {
    appliedFanMode = cmdObj["fan_mode"].as<String>();
  }

  applyActuators(ledOn, ledB, fanOn, fanS);
}

void pollControlStatus() {
  if (WiFi.status() != WL_CONNECTED) return;

  HTTPClient http;
  http.setTimeout(3000);
  http.begin(buildUrl("/control/status"));
  int code = http.GET();
  if (code == 200) {
    String body = http.getString();
    JsonDocument doc;
    if (deserializeJson(doc, body) == DeserializationError::Ok) {
      parseAndApplyCommands(doc["requested"].as<JsonObject>());
    }
  } else {
    Serial.printf("[HTTP] GET /control/status failed: %d\n", code);
  }
  http.end();
}

void sendTelemetry() {
  if (WiFi.status() != WL_CONNECTED) return;

  JsonDocument doc;
  doc["device_id"] = DEVICE_ID;
  doc["data_source"] = "hardware";
  doc["wifi_rssi"] = WiFi.RSSI();

  // Confirmed actual hardware states currently applied on GPIO PWM
  doc["led_on"] = appliedLedOn;
  doc["led_brightness"] = appliedLedBrightness;
  doc["fan_on"] = appliedFanOn;
  doc["fan_speed_cmd"] = appliedFanSpeed;
  doc["led_mode"] = appliedLedMode;
  doc["fan_mode"] = appliedFanMode;

  JsonObject statusObj = doc["sensor_status"].to<JsonObject>();

  // 1. INA219 LED (0x40)
  if (inaLedReady) {
    float v = inaLed.getBusVoltage_V();
    float i = max(0.0f, inaLed.getCurrent_mA() / 1000.0f);
    float p = max(0.0f, inaLed.getPower_mW() / 1000.0f);
    if (!isnan(v) && !isnan(i) && !isnan(p) && v >= 0.0f && v <= 28.0f) {
      doc["led_voltage"] = roundf(v * 1000.0f) / 1000.0f;
      doc["led_current"] = roundf(i * 10000.0f) / 10000.0f;
      doc["led_power"] = roundf(p * 1000.0f) / 1000.0f;
      statusObj["ina219_led"] = "OK";
    } else {
      doc["led_voltage"] = nullptr;
      doc["led_current"] = nullptr;
      doc["led_power"] = nullptr;
      statusObj["ina219_led"] = "ERROR";
    }
  } else {
    doc["led_voltage"] = nullptr;
    doc["led_current"] = nullptr;
    doc["led_power"] = nullptr;
    statusObj["ina219_led"] = "MISSING";
  }

  // 2. INA219 Fan (0x41)
  if (inaFanReady) {
    float v = inaFan.getBusVoltage_V();
    float i = max(0.0f, inaFan.getCurrent_mA() / 1000.0f);
    float p = max(0.0f, inaFan.getPower_mW() / 1000.0f);
    if (!isnan(v) && !isnan(i) && !isnan(p) && v >= 0.0f && v <= 28.0f) {
      doc["fan_voltage"] = roundf(v * 1000.0f) / 1000.0f;
      doc["fan_current"] = roundf(i * 10000.0f) / 10000.0f;
      doc["fan_power"] = roundf(p * 1000.0f) / 1000.0f;
      statusObj["ina219_fan"] = "OK";
    } else {
      doc["fan_voltage"] = nullptr;
      doc["fan_current"] = nullptr;
      doc["fan_power"] = nullptr;
      statusObj["ina219_fan"] = "ERROR";
    }
  } else {
    doc["fan_voltage"] = nullptr;
    doc["fan_current"] = nullptr;
    doc["fan_power"] = nullptr;
    statusObj["ina219_fan"] = "MISSING";
  }

  // 3. DHT22 / AM2302
  float temp = dht.readTemperature();
  float hum = dht.readHumidity();
  if (!isnan(temp) && !isnan(hum)) {
    doc["temperature"] = roundf(temp * 100.0f) / 100.0f;
    doc["humidity"] = roundf(hum * 100.0f) / 100.0f;
    statusObj["dht22"] = "OK";
  } else {
    doc["temperature"] = nullptr;
    doc["humidity"] = nullptr;
    statusObj["dht22"] = "ERROR";
  }

  // 4. HLK-LD2410C mmWave Radar
  if (radarReady && radar.isConnected()) {
    bool moving = radar.movingTargetDetected();
    bool stationary = radar.stationaryTargetDetected();
    bool occupied = radar.presenceDetected() || moving || stationary;
    int distCm = 0;
    if (moving) distCm = radar.movingTargetDistance();
    else if (stationary) distCm = radar.stationaryTargetDistance();

    doc["occupancy"] = occupied;
    doc["moving_target"] = moving;
    doc["stationary_target"] = stationary;
    doc["detection_distance_cm"] = distCm;
    statusObj["ld2410c"] = "OK";
  } else {
    // Do NOT report missing radar data as unoccupied (false) or 0
    doc["occupancy"] = nullptr;
    doc["moving_target"] = nullptr;
    doc["stationary_target"] = nullptr;
    doc["detection_distance_cm"] = nullptr;
    statusObj["ld2410c"] = "ERROR";
  }

  String payload;
  serializeJson(doc, payload);

  HTTPClient http;
  http.setTimeout(3500);
  http.begin(buildUrl("/readings"));
  http.addHeader("Content-Type", "application/json");
  int code = http.POST(payload);
  if (code == 200) {
    String resp = http.getString();
    JsonDocument respDoc;
    if (deserializeJson(respDoc, resp) == DeserializationError::Ok) {
      parseAndApplyCommands(respDoc["commands"].as<JsonObject>());
    }
  } else {
    Serial.printf("[HTTP] POST /readings failed: %d\n", code);
  }
  http.end();
}

void setup() {
  Serial.begin(115200);
  delay(300);
  Serial.println("\n[WattWise] Booting ESP32 DevKit V1...");

  setupPwmChannel(PIN_LED_PWM, 0, LED_PWM_FREQ_HZ, PWM_RES_BITS);
  setupPwmChannel(PIN_FAN_PWM, 1, FAN_PWM_FREQ_HZ, PWM_RES_BITS);
  applyActuators(false, 0, false, 0);

  Wire.begin(PIN_I2C_SDA, PIN_I2C_SCL);
  inaLedReady = inaLed.begin(&Wire);
  inaFanReady = inaFan.begin(&Wire);
  Serial.printf("[INA219] LED(0x40)=%s, Fan(0x41)=%s\n",
                inaLedReady ? "OK" : "MISSING",
                inaFanReady ? "OK" : "MISSING");

  dht.begin();
  pinMode(PIN_LD2410_OUT, INPUT);
  Serial2.begin(256000, SERIAL_8N1, PIN_LD2410_RX, PIN_LD2410_TX);
  radarReady = radar.begin(Serial2);
  Serial.printf("[LD2410C] Init=%s\n", radarReady ? "OK" : "NOT DETECTED");

  ensureWiFiConnected();
}

void loop() {
  ensureWiFiConnected();

  // Keep LD2410C UART stream drained continuously
  if (radarReady) {
    radar.read();
  }

  unsigned long now = millis();
  if (now - lastControlPollMs >= CONTROL_POLL_MS) {
    lastControlPollMs = now;
    pollControlStatus();
  }

  if (now - lastTelemetryMs >= TELEMETRY_INTERVAL_MS) {
    lastTelemetryMs = now;
    sendTelemetry();
  }
}
