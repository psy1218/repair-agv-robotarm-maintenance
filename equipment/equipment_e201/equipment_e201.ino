#include <Repair.h>
using namespace cfg;
repair::Device device("EQ-01");
repair::Buttons buttons;
bool enabled = false;

void setup() {
  Serial.begin(115200);
  if (!wiringChecked || !sampleMs || !debounceMs) return;
  int pins[] = {trip, reset, safe, led};
  for (int i = 0; i < 4; ++i) {
    if (pins[i] < 0) return;
    for (int j = 0; j < i; ++j) if (pins[i] == pins[j]) return;
  }
  for (int level : {tripLevel, resetLevel, safeLevel, ledLevel})
    if (level != HIGH && level != LOW) return;
  pinMode(trip, INPUT);
  pinMode(reset, INPUT);
  pinMode(safe, INPUT);
  pinMode(led, OUTPUT);
  digitalWrite(led, ledLevel);
  device.begin(buttons);
  enabled = !publishReal || device.active;
}

void loop() {
  uint32_t now = millis();
  if (!enabled || !device.ready(now)) return;
  bool stop = digitalRead(trip) == tripLevel;
  bool pressed = digitalRead(reset) == resetLevel;
  bool allowed = digitalRead(safe) == safeLevel;
  buttons.sample(now, stop, pressed, allowed, healthy(), debounceMs);
  char data[96];
  snprintf(data, sizeof data, "{\"trip\":%d,\"reset\":%d,\"safe\":%d}", stop, pressed, allowed);
  device.report(now, buttons, data);
  bool warning = !buttons.valid || buttons.state != repair::Normal || (publishReal && !device.active);
  digitalWrite(led, warning ? ledLevel : !ledLevel);
}
