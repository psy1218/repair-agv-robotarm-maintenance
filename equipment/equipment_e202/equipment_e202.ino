#include <Repair.h>
repair::Device device("EQ-02");
repair::Window windowSensor;
bool enabled = false;

void setup() {
  Serial.begin(115200);
  if (!cfg::wiringChecked || !cfg::sampleMs || !repair::inputPin(cfg::adc) ||
      cfg::adc == cfg::diagnostic || digitalPinToAnalogChannel(cfg::adc) < 0 ||
      !repair::setupDiagnostic()) return;
  device.begin(windowSensor);
  enabled = !cfg::publishReal || device.active;
}

void loop() {
  uint32_t now = millis();
  if (!enabled || !device.ready(now)) return;
  int raw = analogRead(cfg::adc);
  bool ok = repair::healthy();
  windowSensor.sample(raw, ok, cfg::calibration);
  char data[144];
  if (isfinite(windowSensor.loss))
    snprintf(data, sizeof data, "{\"raw\":%d,\"filtered\":%.4f,\"contamination\":%.4f}",
             raw, windowSensor.filtered, windowSensor.loss);
  else snprintf(data, sizeof data, "{\"raw\":%d,\"healthy\":%d}", raw, ok);
  device.report(now, windowSensor, data);
}
