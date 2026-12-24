#include <Arduino.h>

// EQ-01 tabletop demonstration only. Two switch contacts, no supply pin.
constexpr int GREEN_PIN = 25, RED_PIN = 26, RESET_PIN = 27;
bool fault = false, armed = false;
int raw = HIGH, stable = -1;
uint32_t changedAt;

void showState(bool warning) {
  fault = warning;
  digitalWrite(GREEN_PIN, LOW);
  digitalWrite(RED_PIN, LOW);
  digitalWrite(warning ? RED_PIN : GREEN_PIN, HIGH);
  Serial.println(warning ? "FAULT - RED" : "NORMAL - GREEN");
}

void setup() {
  Serial.begin(115200);
  pinMode(GREEN_PIN, OUTPUT);
  pinMode(RED_PIN, OUTPUT);
  pinMode(RESET_PIN, INPUT_PULLUP);
  raw = digitalRead(RESET_PIN);
  changedAt = millis();
  showState(false);
  Serial.println("F = simulated fault, ? = status");
}

void loop() {
  int sample = digitalRead(RESET_PIN);
  uint32_t now = millis();
  if (sample != raw) {
    raw = sample;
    changedAt = now;
  }
  if (stable != raw && now - changedAt >= 35) {
    stable = raw;
    Serial.println(stable == LOW ? "PRESSED" : "RELEASED");
    if (stable == HIGH) armed = true;
    else {
      if (fault && armed) showState(false);
      armed = false;
    }
  }
  if (Serial.available()) {
    int c = Serial.read();
    if (c == 'F' || c == 'f') {
      armed = stable == HIGH && raw == HIGH;
      showState(true);
    } else if (c == '?') {
      Serial.println(fault ? "FAULT" : "NORMAL");
      Serial.println(raw == LOW ? "LOW" : "HIGH");
    }
  }
  delay(2);
}
