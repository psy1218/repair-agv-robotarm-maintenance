#pragma once
#include <Arduino.h>
#include <WiFi.h>
#include <Preferences.h>
#include <mqtt_client.h>
#include <esp_sntp.h>
#include <atomic>
#include "Logic.h"
#if __has_include("config.local.h")
#include "config.local.h"
#else
#include "defaults.h"
#endif

namespace repair {
inline bool inputPin(int pin) {
  return pin >= 0 && pin < SOC_GPIO_PIN_COUNT && digitalPinIsValid(pin);
}
inline bool setupDiagnostic() {
  if (cfg::diagnostic == -1) return !cfg::publishReal;
  if (!inputPin(cfg::diagnostic) || (cfg::healthyLevel != HIGH && cfg::healthyLevel != LOW))
    return false;
  pinMode(cfg::diagnostic, INPUT);
  return true;
}
inline bool healthy() {
  return cfg::diagnostic >= 0 && digitalRead(cfg::diagnostic) == cfg::healthyLevel;
}
static std::atomic<bool> connected(false), refresh(false), synced(false);
static void onEvent(void *, esp_event_base_t, int32_t kind, void *) {
  if (kind == MQTT_EVENT_CONNECTED) {
    refresh = true;
    connected = true;
  }
  if (kind == MQTT_EVENT_DISCONNECTED) connected = false;
}
static void onSync(timeval *) { synced = true; }

struct Device {
  const char *id;
  char boot[33], topic[64];
  Preferences store;
  Frames frames;
  esp_mqtt_client_handle_t mqtt = nullptr;
  uint32_t lastWifi = 0, lastSent = 0, lastSample = 0;
  State previous = Unknown;
  bool previousValid = false, active = false, dirty = true;

  explicit Device(const char *name) : id(name) {}

  void begin(Reading &r) {
    if (!cfg::publishReal) return;
    if (!*cfg::ssid || !*cfg::brokerUri || !*cfg::ntp || !cfg::heartbeatMs ||
        !store.begin(id, false)) return;
    // Missing storage requires explicit commissioning before E201 can report NORMAL.
    String saved = store.getString("state", "");
    if (saved == "" && id[4] == '1') {
      Serial.println("E201 needs local commissioning");
      if (!cfg::commissionNormal || !healthy() ||
          digitalRead(cfg::trip) == cfg::tripLevel ||
          digitalRead(cfg::reset) == cfg::resetLevel ||
          digitalRead(cfg::safe) != cfg::safeLevel ||
          !store.putString("state", "NORMAL")) return;
      saved = "NORMAL";
    }
    if (saved.length() && saved != "NORMAL") {
      if (!saved.startsWith(String(id) + "-") || saved.length() >= sizeof frames.event) return;
      saved.toCharArray(frames.event, sizeof frames.event);
      r.state = Fault;
    }
    WiFi.mode(WIFI_STA);
    WiFi.begin(cfg::ssid, cfg::password);
    lastWifi = millis();
    for (int i = 0; i < 4; ++i) snprintf(boot + i*8, 9, "%08x", (unsigned)esp_random());
    snprintf(topic, sizeof topic, "repair/equipment/%s/status", id);
    sntp_set_time_sync_notification_cb(onSync);
    configTime(0, 0, cfg::ntp);
    esp_mqtt_client_config_t options = {};
    options.broker.address.uri = cfg::brokerUri;
    options.credentials.client_id = id;
    mqtt = esp_mqtt_client_init(&options);
    active = mqtt && esp_mqtt_client_register_event(mqtt, MQTT_EVENT_ANY, onEvent, nullptr) == ESP_OK &&
             esp_mqtt_client_start(mqtt) == ESP_OK;
  }

  bool ready(uint32_t now) {
    if (active && WiFi.status() != WL_CONNECTED && now - lastWifi >= 10000) {
      lastWifi = now;
      WiFi.reconnect();
    }
    if (!cfg::sampleMs || now - lastSample < cfg::sampleMs) return false;
    lastSample = now;
    return true;
  }

  void report(uint32_t now, const Reading &r, const char *data) {
    Serial.printf("%lu,%s,%d,%s\n", (unsigned long)now, label(r.state), r.valid, data);
    if (!active) return;
    bool hadFault = frames.event[0];
    frames.observe(r.state, id, boot);
    if (hadFault != bool(frames.event[0]) &&
        !store.putString("state", frames.event[0] ? frames.event : "NORMAL")) {
      active = false;
      Serial.println("NVS failure");
      return;
    }
    if (refresh.exchange(false) || previous != r.state || previousValid != r.valid)
      dirty = true;
    previous = r.state;
    previousValid = r.valid;
    if (!connected || !synced || r.state == Unknown) return;
    time_t stamp = time(nullptr);
    tm utc;
    char iso[21], payload[640];
    if (!gmtime_r(&stamp, &utc) || !strftime(iso, sizeof iso, "%Y-%m-%dT%H:%M:%SZ", &utc)) return;
    auto send = [&](bool fault) {
      return frames.encode(payload, sizeof payload, fault, r, id, boot, iso, "REAL", data, cfg::priority) &&
        esp_mqtt_client_enqueue(mqtt, fault ? "repair/equipment/fault" : topic,
                                payload, 0, 1, !fault, true) >= 0;
    };
    if (dirty || now - lastSent >= cfg::heartbeatMs) {
      if (!send(false)) return;
      dirty = false;
      lastSent = now;
    }
    if (frames.due && r.valid && send(true)) frames.due = false;
  }
};
}
