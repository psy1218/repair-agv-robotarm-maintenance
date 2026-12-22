#include <assert.h>
#include <stdio.h>
#include <string.h>
#include <stdint.h>
#include <time.h>
#ifdef _WIN32
static tm *gmtime_r(const time_t *stamp, tm *out) {
  return gmtime_s(out, stamp) == 0 ? out : nullptr;
}
#endif

// Host doubles for the ESP32 boundaries used by Repair.h.
#define SOC_GPIO_PIN_COUNT 40
#define HIGH 1
#define LOW 0
#define INPUT 0
#define WIFI_STA 1
#define WL_CONNECTED 3
#define ESP_OK 0
#define MQTT_EVENT_ANY -1
#define MQTT_EVENT_CONNECTED 1
#define MQTT_EVENT_DISCONNECTED 2
using esp_event_base_t = const char *;
using esp_mqtt_client_handle_t = void *;
bool digitalPinIsValid(int p) { return p != 30; }
int digitalRead(int) { return 0; }
void pinMode(int, int) {}
unsigned millis() { return 0; }
unsigned esp_random() { static unsigned n; return ++n; }
void sntp_set_time_sync_notification_cb(void (*)(timeval *)) {}
void configTime(int, int, const char *) {}
struct {
  void println(const char *) {}
  void printf(const char *, ...) {}
} Serial;
struct {
  int retries = 0;
  void mode(int) {}
  void begin(const char *, const char *) {}
  int status() { return 0; }
  void reconnect() { ++retries; }
} WiFi;
struct String {
  char text[96];
  String(const char *s) { strcpy(text,s); }
  String operator+(const char *s) const { String copy(text); strcat(copy.text,s); return copy; }
  bool operator==(const char *s) const { return !strcmp(text,s); }
  bool operator!=(const char *s) const { return strcmp(text,s); }
  bool startsWith(String prefix) { return !strncmp(text,prefix.text,prefix.length()); }
  size_t length() { return strlen(text); }
  void toCharArray(char *out, size_t n) { snprintf(out,n,"%s",text); }
};
char saved[96] = {};
bool writable = true;
struct Preferences {
  bool begin(const char *, bool) { return true; }
  String getString(const char *, const char *) { return saved; }
  bool putString(const char *, const char *value) {
    if (writable) strcpy(saved,value);
    return writable;
  }
};
struct esp_mqtt_client_config_t {
  struct { struct { const char *uri; } address; } broker;
  struct { const char *client_id; } credentials;
};
void *esp_mqtt_client_init(esp_mqtt_client_config_t *) { return saved; }
int esp_mqtt_client_register_event(void *, int, void (*)(void *,const char *,int,void *),void *) { return 0; }
int esp_mqtt_client_start(void *) { return 0; }
bool rejectFault = true;
int delivered = 0;
int esp_mqtt_client_enqueue(void *,const char *topic,const char *body,int,int qos,int retain,bool) {
  assert(qos == 1);
  assert(retain == (strcmp(topic,"repair/equipment/fault") != 0));
  if (!retain && rejectFault) return -1;
  printf("%s %s\n",topic,body);
  return ++delivered;
}

#include "Repair.h"
using namespace repair;
int main() {
  assert(!inputPin(-1) && !inputPin(30) && !inputPin(40));
  Reading r;
  Device uncommissioned("EQ-01");
  uncommissioned.begin(r);
  assert(!uncommissioned.active);
  Device d("EQ-02");
  d.begin(r);
  assert(d.active);
  d.ready(9999);
  assert(!WiFi.retries);
  d.ready(10000);
  assert(WiFi.retries == 1);
  r.state = Normal;
  r.valid = true;
  onEvent(nullptr,nullptr,MQTT_EVENT_CONNECTED,nullptr);
  d.report(1,r,"{}");
  assert(!delivered);
  onSync(nullptr);
  d.report(2,r,"{}");
  assert(delivered == 1);
  d.report(3,r,"{}");
  assert(delivered == 1);
  d.report(5002,r,"{}");
  assert(delivered == 2);
  onEvent(nullptr,nullptr,MQTT_EVENT_DISCONNECTED,nullptr);
  r.state = Fault;
  d.report(5003,r,"{}");
  assert(delivered == 2 && d.frames.due && saved[0]);
  onEvent(nullptr,nullptr,MQTT_EVENT_CONNECTED,nullptr);
  d.report(5004,r,"{}");
  assert(delivered == 3 && d.frames.due);
  rejectFault = false;
  d.report(5005,r,"{}");
  assert(delivered == 4 && !d.frames.due);
  d.report(5006,r,"{}");
  assert(delivered == 4);
  Device reboot("EQ-02");
  Reading restored;
  reboot.begin(restored);
  assert(restored.state == Fault && !restored.valid);
  assert(!strcmp(reboot.frames.event,d.frames.event) && strcmp(reboot.boot,d.boot));
  writable = false;
  r.state = Normal;
  reboot.report(5007,r,"{}");
  assert(!reboot.active && delivered == 4);
}
