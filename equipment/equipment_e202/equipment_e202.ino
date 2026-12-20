#include <Repair.h>
repair::Device device("EQ-02");
repair::Window windowSensor;
bool enabled = false;

void setup() {
  Serial.begin(115200);
  enabled = cfg::wiringChecked && cfg::adc >= 0 && cfg::sampleMs;
  if (enabled) device.begin(windowSensor);
}

void loop() {
  uint32_t now = millis();
  if (!enabled || !device.ready(now)) return;
  int raw = analogRead(cfg::adc);
  windowSensor.sample(raw, cfg::healthy(), cfg::calibration);
  char data[144];
  if (isfinite(windowSensor.loss))
    snprintf(data, sizeof data, "{\"raw\":%d,\"filtered\":%.4f,\"contamination\":%.4f}",
             raw, windowSensor.filtered, windowSensor.loss);
  else snprintf(data, sizeof data, "{\"raw\":%d}", raw);
  device.report(now, windowSensor, data);
}
