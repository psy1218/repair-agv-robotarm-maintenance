#pragma once
namespace cfg {
constexpr bool wiringChecked = false, publishReal = false, commissionNormal = false;
constexpr char ssid[] = "", password[] = "", brokerUri[] = "", ntp[] = "";
constexpr unsigned heartbeatMs = 5000, priority = 2, debounceMs = 0, sampleMs = 0;
constexpr int trip = -1, reset = -1, safe = -1, led = -1, adc = -1;
constexpr int tripLevel = -1, resetLevel = -1, safeLevel = -1, ledLevel = -1;
constexpr repair::Calibration calibration = {};
constexpr int diagnostic = -1, healthyLevel = -1;
}
