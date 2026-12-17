// K! Hacks 4.0 - ESP32 sensor node -> hardware/esp32_bridge.py
//
// STATUS: starter firmware. Written against the arduino-esp32 core and the
// "WebSockets" library by Markus Sattler (Library Manager: "WebSockets").
// It has NOT been compiled or flashed in this preparation (no ESP32 toolchain
// or board was available). Compile it once before the event.
//
// What it does
//   - joins Wi-Fi, opens ws://BRIDGE_HOST:8767/ingest
//   - every SEND_PERIOD_MS sends one JSON object with whatever sensors it has
//   - a sensor that is not fitted or has no valid reading sends null (never a made-up value)
//
// Sensors are stubs: replace read_*() with the driver for the parts Shreehan fits
// (e.g. MAX30102 for HR/SpO2, DS18B20 or MLX90614 for temperature).
// Leave a stub returning NAN if the sensor is absent.

#include <WiFi.h>
#include <WebSocketsClient.h>
#include <math.h>

// ---- edit these (do not commit real credentials) ----
const char* WIFI_SSID   = "CHANGE_ME";
const char* WIFI_PASS   = "CHANGE_ME";
const char* BRIDGE_HOST = "192.168.1.10";   // laptop's LAN IP (ipconfig)
const uint16_t BRIDGE_PORT = 8767;
const char* BRIDGE_TOKEN = "CHANGE_ME";     // same value as BRIDGE_TOKEN on the laptop
const char* DEVICE_ID   = "esp32-01";
const uint32_t SEND_PERIOD_MS = 200;        // 5 Hz; the bridge re-broadcasts at 10 Hz
// -----------------------------------------------------

WebSocketsClient ws;
bool connected = false;
uint32_t seq = 0;
uint32_t lastSend = 0;

float read_heart_rate() { return NAN; }   // TODO: driver; return bpm or NAN
float read_spo2()       { return NAN; }   // TODO: driver; return % or NAN
float read_temperature(){ return NAN; }   // TODO: driver; return degC or NAN
float read_resp_rate()  { return NAN; }   // TODO: driver; return breaths/min or NAN
bool  finger_present()  { return false; } // TODO: e.g. MAX30102 IR level above threshold

void onEvent(WStype_t type, uint8_t* payload, size_t length) {
  switch (type) {
    case WStype_CONNECTED:    connected = true;  Serial.println("[ws] connected"); break;
    case WStype_DISCONNECTED: connected = false; Serial.println("[ws] disconnected"); break;
    case WStype_TEXT:         Serial.printf("[ws] ack %.*s\n", (int)length, (const char*)payload); break;
    default: break;
  }
}

// append "key":value or "key":null
void addField(String& s, const char* key, float v, int decimals) {
  s += ",\""; s += key; s += "\":";
  if (isnan(v)) s += "null"; else s += String(v, decimals);
}

void setup() {
  Serial.begin(115200);
  WiFi.mode(WIFI_STA);
  WiFi.begin(WIFI_SSID, WIFI_PASS);
  Serial.print("Wi-Fi");
  while (WiFi.status() != WL_CONNECTED) { delay(300); Serial.print("."); }
  Serial.printf("\nIP %s\n", WiFi.localIP().toString().c_str());
  ws.begin(BRIDGE_HOST, BRIDGE_PORT, "/ingest");
  ws.onEvent(onEvent);
  ws.setReconnectInterval(2000);
}

void loop() {
  ws.loop();
  uint32_t now = millis();
  if (!connected || now - lastSend < SEND_PERIOD_MS) return;
  lastSend = now;
  String s = "{\"device_id\":\""; s += DEVICE_ID;
  s += "\",\"token\":\""; s += BRIDGE_TOKEN;
  s += "\",\"seq\":"; s += String(++seq);
  s += ",\"uptime_ms\":"; s += String(now);
  addField(s, "heart_rate",  read_heart_rate(), 0);
  addField(s, "spo2",        read_spo2(), 0);
  addField(s, "temperature", read_temperature(), 2);
  addField(s, "resp_rate",   read_resp_rate(), 0);
  s += ",\"sensor_flags\":{\"finger\":"; s += finger_present() ? "true" : "false"; s += "}}";
  ws.sendTXT(s);
}
