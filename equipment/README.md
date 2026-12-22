# RE:PAIR ESP32 P0

[H2S 제작안과 부품표](FABRICATION.md) · [현장 실측 체크리스트](BUILD_CHECKLIST.md) · [영상 연동 요청 CR-02-002](CR-02-002.md)

**제작 변경**　EQ-02는 Pi 5와 Camera Module V3를 사용할 예정이다. ESP32 B의 영상 수신은 승인 전이며 현재 구현은 ADC 전용이다. 아래 ADC 보정과 배포 문서의 광센서 절차는 기존 구현 참고용이다. [이전 350 mm 외함 도면](calibration/layout.pdf)의 상단 맞춤선은 H2S 309 mm 후보에 사용하지 않는다.

[현장 배포 가이드](DEPLOYMENT.md)에서 부품, 배선, 설정, 보드별 명령과 인수 시험 절차를 확인한다.

**HARDWARE_NOT_TESTED** · 설비별 독립 보드용 Arduino 스케치. 기본 빌드는 입력과 MQTT를 비활성화한다. 실제 장치 연결과 구동은 현장 승인 및 물리 전원 차단 수단 확보 후 진행한다. 저전압 모형 전용이며 실제 안전 회로에 연결하지 않는다.

## 배선 및 보정

| 대상 | 신호 | GPIO / 전압 / 극성 |
|---|---|---|
| EQ-01 | trip 고장 유발, reset 물리 복구, safe 복구 허가 | 모두 미확정 |
| EQ-01 | led 경고 표시 | 미확정 |
| EQ-02 | adc 광센서, 조명 전원, 단선 진단 | 모두 미확정 |

1. 보드 모델과 전원, GND, 입력 허용 전압, 외부 바이어스, 출력 구동 회로, Wi-Fi 동작 중 사용 가능한 ADC 채널 및 포화 범위를 실물과 해당 보드 자료로 확인한다. 입력은 INPUT 방식이다. 단선이 유효 범위에 들어오는 경우 별도 진단을 구현한다.
2. equipment 안에서 `Copy-Item config.example.h Repair/config.local.h`로 로컬 설정을 처음 한 번 만든다. 비밀값은 로컬 파일에만 둔다. GPIO, 활성 레벨, sampleMs와 배선 검증 후 wiringChecked를 켠다. publishReal은 끈 채 115200 baud로 경과 ms, 상태, 유효성, 센서 JSON을 수집한다. 이전 설정의 healthy() 함수는 제거하고 diagnostic과 healthyLevel을 추가한다. 진단 입력 미설정 시 원시 로그만 가능하다.
3. EQ-01은 실제 바운스와 최소 누름 시간을 측정해 debounceMs를 정한다. 안전 허가와 두 버튼 해제가 안정된 뒤 RESET을 새로 눌러야 한다. 경고 LED는 미확정·무효·고장 시 켜진다. 최초 REAL 설치 시 정상 상태를 현장에서 확인하고 commissionNormal을 한 번만 활성화한 후 해제한다. NVS가 비어 있으면 기본적으로 시작하지 않는다.
4. EQ-02는 보정 전에도 raw를 기록한다. 암전, 깨끗한 창, 오염, 청소 후, 조명 변화, 포화 및 단선 조건별로 [CSV](calibration/measurements.csv)에 기록한다. 현재 파일은 빈 양식이다. Calibration 순서는 하한·상한 ADC(경계 제외), 광량 증가 방향 ±1, 암전 ADC, 깨끗한 ADC, 복구율·고장률(% 광량 감소), EMA 계수 (0,1], 연속 횟수다. 광량 = 방향 × (ADC − 암전), 감소율 = 100 × (1 − 필터 광량 / 깨끗한 광량). 선형 관계와 분포 분리를 확인한 뒤 복구 기준을 고장 기준보다 낮게 정한다. 포화·단선은 필터와 연속 횟수를 초기화한다.
5. [Agent 03 실측표](calibration/AGENT_03.md)를 채우고 실제 버튼과 청소 후 복구를 검증한다. 현장 승인 후 로컬 Wi-Fi, brokerUri, ntp와 publishReal을 설정한다. 브로커 접속 및 UTC 동기화 전에는 발행하지 않는다.

## 빌드와 Mock

저장소 루트에서 실행한다. 아래 FQBN은 컴파일 확인용이다. 실물 모델은 미확정이다.

```powershell
python3.12 -B tests/equipment/build_check.py
arduino-cli compile --fqbn esp32:esp32:esp32 --library equipment/Repair equipment/equipment_e201
arduino-cli compile --fqbn esp32:esp32:esp32 --library equipment/Repair equipment/equipment_e202
$env:CXX='zig'
uv run --no-project --python 3.12 --with ziglang==0.14.1 python -B -m unittest discover -s tests/equipment -v
python3.12 -B -m unittest discover -s tests/integration
```

CXX 미설정 시 g++를 사용한다. Mock의 수치는 합성 입력이다. 실제 Wi-Fi, MQTT 브로커, NVS 전원 장애, ADC 및 팔 접촉은 별도 검증한다.

## 연동 경계

- status는 QoS 1 retain, fault는 QoS 1 비보존이다. 시뮬레이터처럼 같은 관측의 두 메시지는 sequence를 공유한다. 기본 heartbeat 5초와 양쪽 priority 2는 로컬 예시이며 Agent 01과 조율한다. 재접속 시 현재 상태를 다시 보낸다. MQTT 수신 명령으로 RESET하지 않는다.
- 고장 진입 시 event_id를 생성하고 NVS에 보존한다. 미연결 중 복구된 과거 고장은 새 작업으로 보내지 않는다. enqueue 성공 이후 재전송은 ESP-MQTT에 맡긴다. PUBACK 전 전원 손실 시 이벤트 전달은 보장되지 않는다. 중앙은 중복 ID와 오래된 메시지를 거르고 작업 이후 유효한 NORMAL을 확인한다.
- Agent 04 협의 필요. MQTT 문서의 online/offline 요구에 대해 현재 availability 스키마와 토픽은 AGV 전용이다. 설비 LWT는 계약 확정 전 보류한다. 공통 파일 변경 없음.
