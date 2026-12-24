// EQ-01 tabletop model: protective stop, two lamps and a real RESET button, reported to the central Pi over MQTT.
// The fault is a demonstration, so messages carry SIMULATION. This is not a safety interlock.
#include <WiFi.h>
#include <Preferences.h>
#include <mqtt_client.h>
#include <esp_sntp.h>
#include <driver/gpio.h>
#include <sys/time.h>
#include <atomic>
#include <string>
#include <Logic.h>
#include "secrets.h"

constexpr int GREEN_PIN = 25, RED_PIN = 26, RESET_PIN = 27;
constexpr int FAULT_PIN = 0;  // BOOT button on the board. No extra wiring.
constexpr uint32_t DEBOUNCE_MS = 35, HEARTBEAT_MS = 2000;
constexpr char DEVICE[] = "EQ-01", STATUS_TOPIC[] = "repair/equipment/EQ-01/status", FAULT_TOPIC[] = "repair/equipment/fault";

repair::Buttons buttons;
repair::Frames frames;
Preferences store;
esp_mqtt_client_handle_t mqtt = nullptr;
std::atomic<bool> connected(false), refresh(false), synced(false), asked(false);
char boot[33];
repair::State shown = repair::Unknown;
uint32_t lastSent = 0, lastWifi = 0, injected = 0;
bool pressed = false, injecting = false, linked = false;

// The central display asks for a demonstration fault with a mock fault message for this equipment.
// Real boards never use a boot_id that starts with "mock-", so its own messages are ignored.
bool faultRequest(const esp_mqtt_event_t &event) {
  if (event.retain || event.data_len != event.total_data_len) return false;
  if (std::string(event.topic, event.topic_len) != FAULT_TOPIC) return false;
  std::string text(event.data, event.data_len);
  return text.find("\"EQ-01\"") != std::string::npos && text.find("\"mock-") != std::string::npos &&
         text.find("\"SIMULATION\"") != std::string::npos;
}

void onMqtt(void *, esp_event_base_t, int32_t kind, void *data) {
  if (kind == MQTT_EVENT_DATA) {
    if (faultRequest(*static_cast<esp_mqtt_event_handle_t>(data))) asked = true;
  } else if (kind == MQTT_EVENT_CONNECTED) {
    esp_mqtt_client_subscribe_single(mqtt, FAULT_TOPIC, 1);
    refresh = true;
    connected = true;
    Serial.println("MQTT CONNECTED");
  } else if (kind == MQTT_EVENT_DISCONNECTED) {
    if (connected.exchange(false)) Serial.println("MQTT LOST");
  } else if (kind == MQTT_EVENT_ERROR) {
    auto *error = static_cast<esp_mqtt_event_handle_t>(data)->error_handle;
    Serial.printf("MQTT ERROR type=%d refused=%d\n", error->error_type, error->connect_return_code);
  }
}

void showState() {
  bool fault = shown == repair::Fault;
  digitalWrite(fault ? GREEN_PIN : RED_PIN, LOW);
  digitalWrite(fault ? RED_PIN : GREEN_PIN, HIGH);
  Serial.println(fault ? "FAULT - RED" : "NORMAL - GREEN");
}

// A weak pull-up through a lamp settles near its forward voltage. Works only before Wi-Fi starts (ADC2).
void checkLamp(const char *name, int pin) {
  analogReadMilliVolts(pin);
  gpio_pulldown_dis((gpio_num_t)pin);
  gpio_pullup_en((gpio_num_t)pin);
  delay(20);
  int mv = 0;
  for (int i = 0; i < 16; ++i) mv += analogReadMilliVolts(pin);
  mv /= 16;
  pinMode(pin, OUTPUT);
  digitalWrite(pin, HIGH);
  delay(5);
  bool high = digitalRead(pin);
  digitalWrite(pin, LOW);
  Serial.printf("LAMP %s GPIO%d %d mV, drives %s: %s\n", name, pin, mv, high ? "HIGH" : "LOW",
                mv < 300 || !high ? "SHORT TO GND" : mv > 2900 ? "OPEN OR REVERSED" : "LED FOUND");
}

void lampTest() {
  Serial.println("LAMP TEST: green 1 s, red 1 s, both 1 s, off 1 s, five times");
  for (int i = 0; i < 20; ++i) {
    int step = i % 4;
    digitalWrite(GREEN_PIN, step == 0 || step == 2);
    digitalWrite(RED_PIN, step == 1 || step == 2);
    delay(1000);
  }
  showState();
}

bool publish(bool fault) {
  // Slightly in the past, because the central Pi rejects times ahead of its own clock.
  timeval now;
  gettimeofday(&now, nullptr);
  time_t stamp = now.tv_sec - (now.tv_usec < 300000);
  tm utc;
  char iso[21], data[48], payload[512];
  gmtime_r(&stamp, &utc);
  strftime(iso, sizeof iso, "%Y-%m-%dT%H:%M:%SZ", &utc);
  snprintf(data, sizeof data, "{\"trip\":%d,\"reset\":%d}", shown == repair::Fault, pressed);
  repair::Reading reading;
  reading.state = shown;
  reading.valid = true;
  return frames.encode(payload, sizeof payload, fault, reading, DEVICE, boot, iso, "SIMULATION", data, 1) &&
         esp_mqtt_client_enqueue(mqtt, fault ? FAULT_TOPIC : STATUS_TOPIC, payload, 0, 1, !fault, true) >= 0;
}

void setup() {
  Serial.begin(115200);
  checkLamp("GREEN", GREEN_PIN);
  checkLamp("RED", RED_PIN);
  pinMode(RESET_PIN, INPUT_PULLUP);
  pinMode(FAULT_PIN, INPUT_PULLUP);
  for (int i = 0; i < 4; ++i) snprintf(boot + i*8, 9, "%08x", (unsigned)esp_random());
  // A fault survives a power cut. Only the RESET button clears it.
  store.begin(DEVICE, false);
  String saved = store.getString("fault", "");
  if (saved.length() && saved.length() < sizeof frames.event) {
    saved.toCharArray(frames.event, sizeof frames.event);
    buttons.state = repair::Fault;
    frames.due = true;  // Same event_id, so the central Pi ignores it if it already has it.
  }
  WiFi.mode(WIFI_STA);
  WiFi.setSleep(false);
  WiFi.begin(WIFI_SSID, WIFI_PASSWORD);
  sntp_set_time_sync_notification_cb([](timeval *) { synced = true; });
  configTime(0, 0, "time.google.com", "pool.ntp.org");
  esp_mqtt_client_config_t options = {};
  options.broker.address.uri = BROKER_URI;
  options.credentials.client_id = "repair-eq01";
  options.credentials.username = MQTT_USER;
  options.credentials.authentication.password = MQTT_PASSWORD;
  options.session.keepalive = 10;
  options.network.reconnect_timeout_ms = 2000;
  mqtt = esp_mqtt_client_init(&options);
  esp_mqtt_client_register_event(mqtt, MQTT_EVENT_ANY, onMqtt, nullptr);
  esp_mqtt_client_start(mqtt);
  Serial.println("EQ-01 desk model. BOOT or F = fault, RESET = recover, L = lamp test, ? = status");
}

void loop() {
  uint32_t now = millis();
  if (Serial.available()) {
    int c = Serial.read();
    if (c == 'F' || c == 'f') {
      injected = now;
      injecting = true;
    } else if (c == 'L' || c == 'l') {
      lampTest();
      now = millis();
    } else if (c == '?') {
      Serial.printf("%s wifi=%d mqtt=%d clock=%d reset=%d\n", repair::label(buttons.state),
                    WiFi.status() == WL_CONNECTED, connected.load(), synced.load(), pressed);
    }
  }
  if (asked.exchange(false)) {
    Serial.println("FAULT REQUEST FROM CENTRAL");
    injected = now;
    injecting = true;
  }
  if (injecting && now - injected > 4*DEBOUNCE_MS) injecting = false;
  bool up = WiFi.status() == WL_CONNECTED;
  if (up != linked) {
    linked = up;
    Serial.println(up ? "WIFI " + WiFi.localIP().toString() : String("WIFI LOST"));
  }
  if (!up && now - lastWifi >= 10000) {
    lastWifi = now;
    WiFi.reconnect();
  }

  bool button = digitalRead(RESET_PIN) == LOW;
  bool moved = button != pressed;
  pressed = button;
  buttons.sample(now, injecting || digitalRead(FAULT_PIN) == LOW, button, true, true, DEBOUNCE_MS);
  bool changed = buttons.state != shown && buttons.state != repair::Unknown;
  if (changed) {
    shown = buttons.state;
    showState();
  }
  // The lamps and RESET work without the network. Only reporting waits.
  bool due = changed || moved || now - lastSent >= HEARTBEAT_MS;
  if (shown != repair::Unknown && (due || refresh)) {
    bool had = frames.event[0];
    frames.observe(shown, DEVICE, boot);
    if (had != bool(frames.event[0])) store.putString("fault", frames.event);
    lastSent = now;
    if (connected && synced) {
      refresh = false;
      bool sent = publish(false);
      if (sent && frames.due && publish(true)) frames.due = false;
    }
  }
  delay(2);
}
