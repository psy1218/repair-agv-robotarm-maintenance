# Agent 02 검증 기록 · 2026-12-20

시작 커밋 a61754f, 공통 기준 680b694. 수정 범위는 equipment와 tests/equipment다. 실행 환경은 Windows, Python 3.12, Zig 0.14.1, Arduino-ESP32 3.3.2다. [배포 절차](DEPLOYMENT.md)와 [실측 전달표](calibration/AGENT_03.md)를 함께 사용한다.

| 상태 | 검증 범위와 결과 |
|---|---|
| IMPLEMENTED | E201 물리 입력과 경고 LED, E202 EMA·히스테리시스, GPIO 검사, 진단 입력, MQTT 상태와 고장, NVS 고장 ID 저장 |
| SOFTWARE_TEST_FAIL | 수정 전 센서 무효 직후 한 번의 정상 샘플로 유효 판정 재현. 합성 설정의 배열 치환 오류, Zig 표준 헤더 누락과 Windows gmtime_r 부재도 확인 |
| SOFTWARE_TEST_PASS | 수정 후 test_mock과 test_device 2건 통과. 버튼 바운스·동시 입력·허가·진단·시간 순환, 양방향 광량, 단선·포화·경계 진동, 연속 유효 판정, MQTT JSON 검사 |
| SOFTWARE_TEST_PASS | 공통 통합 32건 통과. simulator.scenario_runner에서 두 설비 모두 COMPLETED 후 IDLE 확인 |
| SOFTWARE_TEST_PASS | esp32:esp32:esp32 기본 설정 두 건 및 합성 설정 두 건 컴파일 성공. 합성 E201 1,035,855 B, E202 1,042,035 B. 합성 설정은 실제 배포 금지 |
| HARDWARE_NOT_TESTED | 실제 보드, 포트, 전압, ADC와 Wi-Fi 동시 사용, 원시 측정, 물리 청소와 RESET, 실제 NVS와 전원 장애, 브로커·NTP·중앙 연동 |
| BLOCKED | 실물 배포는 보드별 배선과 진단 방식, 보정값, 현장 승인 대기. 설비 LWT는 04 계약 대기 |

## 테스트 해석

- [명령](README.md#빌드와-mock)은 루트에서 실행한다. build_check.py의 첫 인수로 CLI 경로를 넘길 수 있다. 두 번째 인수로 default 또는 synthetic을 지정할 수 있다. 기본 설정은 입력과 발행을 끈다. 합성 값은 빌드 및 호스트 테스트에서만 사용한다.
- test_mock은 C++ 로직과 SIMULATION JSON을 검사한다. test_device는 실제 Repair.h를 가짜 ESP32 API에 연결한다. REAL 필드의 JSON도 common.mqtt.decode로 검사하며 네트워크를 사용하지 않는다. 실제 PUBACK, 시간 동기화 품질, 플래시 내구성, 스레드 경쟁을 입증하지 않는다.
- 제품 코드에 TODO, FIXME나 Mock 의존성은 발견되지 않았다. 115200 baud, Wi-Fi 재시도 10초는 코드 상수다. heartbeat 5초와 priority 2는 예제 설정이다. 장치 ID와 E201/E202 매핑은 공통 계약에 고정돼 있다. 모형 외부 진단 출력이 없으면 현재 REAL 설정을 사용할 수 없다.

## Agent 04 통합 메모

- 현행 equipment_status와 fault 스키마를 유지한다. status와 fault가 한 샘플에서 나올 때 sequence를 공유하므로 서로 다른 토픽을 sequence 하나로 중복 제거하지 않는다. 01은 event_id 기준으로 배정 중복을 막고 상태 최신성 및 sensor_valid를 확인한다.
- 고장 중 재시작하면 NVS의 ID로 상태를 복원한다. ESP-MQTT 큐와 PUBACK 여부는 영속화하지 않는다. 전원 장애로 fault가 누락되면 retained 상태만으로 작업을 만들지 말고 중앙에서 대조 후 운영자가 확인한다.
- 설비용 availability 스키마·토픽은 공통 계약에 없다. AGV 전용 토픽을 재사용하지 않았다. 04가 설비 LWT 계약을 확정하기 전에는 heartbeat 공백을 별도로 감시해야 한다.
