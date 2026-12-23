# RE:PAIR MQTT v1 최종 통신 규격

2026-12-22 · 대상: 중앙 관제, 설비, 주행, 로봇팔, 통합 담당

기존 v1에서 **토픽과 필드는 바꾸지 않았다.** 확정한 내용은 EQ-02 오염을 Pi 카메라로 감지한다는 것이다. 필드의 기준은 `common/messages.schema.json`이며, `docs/MQTT_PROTOCOL.md`의 발행자 표기는 통합 담당이 반영해야 한다.

## 1. 구조

```text
EQ-01 ESP32 ────────────────┐
  버튼 상태, E201            │
                            ▼
EQ-02 Pi 카메라 프로그램 ─▶ Mosquitto ◀──▶ AGV-01 (Jetson Nano)
  오염 판정, E202         (Raspberry Pi 5)     주행, 도킹, 로봇팔
                            ▲
                            ▼
                      중앙 관제 (Qt)
                배정, 복구 확인, 화면, 이력
```

- 카메라 프로그램과 중앙 관제는 같은 Pi에서 돌더라도 **서로 다른 MQTT 클라이언트**다. 관제는 설비 상태를 직접 발행하지 않는다.
- EQ-02는 카메라 프로그램만 발행한다. ESP32의 EQ-02 발행은 끈다.
- 이 카메라는 검사창용이다. AGV 주행 카메라와 별개다.

| 공통 항목 | 규격 |
|---|---|
| 브로커 | Mosquitto, 중앙 Raspberry Pi 5(`172.20.10.3`). 외부 장치는 포트 **1884**에 계정과 비밀번호로 접속. 1883은 Pi 안의 관제 전용 |
| 형식 | JSON, UTF-8 |
| 시각 | UTC, 초 단위. 예: `2026-12-22T06:00:00Z` |
| 정의되지 않은 필드 | 거절. 추가 센서 값은 `sensor_data` 안에만 넣음 |

## 2. ID

| 대상 | ID | 고장 | 작업 | 우선순위 | 색 구역 |
|---|---|---|---|---|---|
| 설비 1 | `EQ-01` | `E201` 보호 정지 | `RESET` | 1 | 파랑 |
| 설비 2 | `EQ-02` | `E202` 오염 | `CLEAN` | 2 | 주황 |
| 로봇 | `AGV-01` | | | | 출발 `HOME`: 빨강 |

실제 장비가 AGV2여도 통신 ID는 `AGV-01`이다. 보라, 초록, 노랑 구역은 지나간다.

## 3. 토픽

| 토픽 | 발행 | QoS | retain | 내용 |
|---|---|---|---|---|
| `repair/equipment/EQ-01/status` | ESP32 | 1 | O | 설비 1 상태 |
| `repair/equipment/EQ-02/status` | Pi 카메라 프로그램 | 1 | O | 설비 2 상태 |
| `repair/equipment/fault` | 각 설비 발행자 | 1 | X | 고장이 시작될 때 알림 |
| `repair/agv/AGV-01/command` | 중앙 | 1 | X | 작업, 검증, 수동, 정지 명령 |
| `repair/agv/AGV-01/status` | AGV | 1 | O | 진행 단계, 명령 수락 |
| `repair/agv/AGV-01/result` | AGV | 1 | X | 작업 결과 |
| `repair/agv/AGV-01/telemetry` | AGV | 0 | X | 현재 위치(`x_cm`, `y_cm`, `heading_deg`)와 선택으로 팔 각도(`arm_deg`). 구역 맵과 수동 제어에 표시 |
| `repair/agv/AGV-01/availability` | AGV | 1 | O | `online`, `offline` |

retain으로 저장된 값은 표시용이다. 그 값만으로 작업을 시작하지 않는다.

## 4. 작업 순서와 메시지

EQ-02 청소 예시다. ID와 수치는 예시다.

**① 오염 발생.** 카메라 프로그램이 `status`와 `fault`를 같은 `sequence`로 보낸다. `status`에는 `priority`를 넣지 않는다.

`repair/equipment/fault`
```json
{"event_id":"EQ-02-cam01-10","equipment_id":"EQ-02","error_code":"E202","status":"FAULT","priority":2,"timestamp":"2026-12-22T06:00:00Z","execution_mode":"SIMULATION","boot_id":"cam01","sequence":10,"sensor_valid":true,"sensor_data":{"contamination":20.5}}
```

`repair/equipment/EQ-02/status`
```json
{"event_id":"EQ-02-cam01-10","equipment_id":"EQ-02","error_code":"E202","status":"FAULT","timestamp":"2026-12-22T06:00:00Z","execution_mode":"SIMULATION","boot_id":"cam01","sequence":10,"sensor_valid":true,"sensor_data":{"contamination":20.5}}
```

**② 중앙이 출동 명령.** 5초 뒤 만료된다.

`repair/agv/AGV-01/command`
```json
{"task_id":"task-001","event_id":"EQ-02-cam01-10","agv_id":"AGV-01","equipment_id":"EQ-02","error_code":"E202","time":"2026-12-22T06:00:01Z","expires_at":"2026-12-22T06:00:06Z","cmd_string":"CLEAN","arg_string":"EQ-02","is_finish":false,"execution_mode":"SIMULATION"}
```

**③ AGV가 5초 안에 수락.**

`repair/agv/AGV-01/status`
```json
{"task_id":"task-001","agv_id":"AGV-01","mode":"AUTO","state":"DISPATCHED","current_area":"HOME","timestamp":"2026-12-22T06:00:02Z","execution_mode":"SIMULATION","boot_id":"agv01","sequence":21,"ack":{"task_id":"task-001","accepted":true,"reason":null}}
```

**④ 이동, 도킹, 작업.** `state`만 바꿔 계속 보낸다. 구역 사이에서는 `current_area`가 `null`이다.

`repair/agv/AGV-01/status`
```json
{"task_id":"task-001","agv_id":"AGV-01","mode":"AUTO","state":"NAVIGATING","current_area":null,"timestamp":"2026-12-22T06:00:04Z","execution_mode":"SIMULATION","boot_id":"agv01","sequence":22}
```

**⑤ 작업 동작 끝.** 로봇팔이 검사창에서 물러나 안전 자세가 된 뒤 보낸다.

`repair/agv/AGV-01/result`
```json
{"task_id":"task-001","agv_id":"AGV-01","equipment_id":"EQ-02","error_code":"E202","result":"SUCCESS","execution_mode":"SIMULATION","timestamp":"2026-12-22T06:00:08Z","message":"Cleaning motion completed"}
```

**⑥ 카메라가 깨끗해진 것을 확인.** ⑤보다 뒤에 촬영한 영상이어야 한다.

`repair/equipment/EQ-02/status`
```json
{"equipment_id":"EQ-02","status":"NORMAL","timestamp":"2026-12-22T06:00:10Z","execution_mode":"SIMULATION","boot_id":"cam01","sequence":15,"sensor_valid":true,"sensor_data":{"contamination":1.2}}
```

**⑦ 중앙이 복구를 확정.** 여기서 `COMPLETED`가 된다.

`repair/agv/AGV-01/command`
```json
{"task_id":"task-001","event_id":"EQ-02-cam01-10","agv_id":"AGV-01","equipment_id":"EQ-02","error_code":"E202","time":"2026-12-22T06:00:10Z","expires_at":"2026-12-22T06:00:15Z","cmd_string":"VERIFY","arg_string":"EQ-02","is_finish":false,"execution_mode":"SIMULATION","recovered":true}
```

**⑧ AGV가 5초 안에 대기로 복귀.** HOME으로 가지 않고 설비 앞에서 기다린다.

`repair/agv/AGV-01/status`
```json
{"task_id":null,"agv_id":"AGV-01","mode":"AUTO","state":"IDLE","current_area":"EQ-02","timestamp":"2026-12-22T06:00:11Z","execution_mode":"SIMULATION","boot_id":"agv01","sequence":30}
```

EQ-01도 순서가 같다. 고장은 `E201`, 작업은 `RESET`이고 `sensor_data`는 `{"trip":1,"reset":0,"safe":0,"healthy":1}`처럼 보낸다.

접속 직후 AGV가 보내는 메시지:

`repair/agv/AGV-01/availability`
```json
{"agv_id":"AGV-01","status":"online","boot_id":"agv01","timestamp":"2026-12-22T05:59:58Z","execution_mode":"SIMULATION"}
```

## 5. AGV 상태 값

| `state` | 뜻 |
|---|---|
| `IDLE` | 대기. `task_id`는 `null` |
| `DISPATCHED` | 명령 수락 |
| `NAVIGATING` | 이동 중. A*가 길을 다시 계산하는 동안에도 유지 |
| `DOCKING` | 구역 도착 후 정렬, 정지 확인 중 |
| `WORK_READY` | 목표 설비, 도킹, 정지, 팔 준비를 모두 확인 |
| `REPAIRING` | 로봇팔 작업 중 |
| `VERIFYING` | 작업 후 중앙의 확인을 기다림 |
| `COMPLETED` | 작업 종료 |
| `FAILED`, `ABORTED` | 실패, 중단. 관제가 일시 정지됨 |

- `QUEUED`는 관제 화면에만 있는 값이다. AGV가 보내면 거절된다.
- 설비까지의 주행은 Road Following과 A* 중 정인 님 확인이 필요하다. 어느 쪽이든 메시지는 같다.
- 도킹 거리와 오차, 팔 목표값은 AGV 안에서만 쓴다. MQTT에 새 필드를 넣지 않는다.
- `ARRIVED_NEAR`처럼 근처에 도착한 것은 도킹 완료가 아니다.

## 6. EQ-02 카메라 규칙

| 상황 | 보내는 값 |
|---|---|
| 아직 한 번도 판정하지 못함 | 보내지 않음 |
| 깨끗함이 확정됨 | `NORMAL`, `sensor_valid=true` |
| 오염이 확정됨 | `FAULT`, `sensor_valid=true`. 시작될 때 `fault`도 한 번 발행 |
| 로봇팔이 가림, 흔들림, 영상 끊김, 확정 전 | **마지막 상태 유지**, `sensor_valid=false`, `contamination`은 생략 |
| 기준 사이의 애매한 값 | 이미 확정한 상태가 있으면 유지 |

- `contamination`은 검사창에서 오염으로 판정한 면적의 비율(0~100)이다.
- 유효한 상태의 `timestamp`는 **촬영 시각**이다. 오래된 영상에 새 시각을 붙이지 않는다.
- 같은 오염이 이어지면 `event_id`를 유지한다. 프로그램을 다시 켜도 유지하도록 저장한다.
- 상태는 1~5초마다 보낸다. 10초 이상 끊기면 관제가 신호 끊김으로 처리한다.
- 기준값 12% 이상 오염, 3% 이하 정상, 3장 연속은 **합성 영상용 임시값**이다. 실제 카메라로 재서 정한다.
- 작업 성공 후 정상 판정이 나와야 완료된다. 제한 시간은 7장을 따른다. AGV는 창 앞에서 비킨 뒤 `SUCCESS`를 보낸다.

## 7. 시간 제한

| 항목 | 기준 | 넘으면 |
|---|---|---|
| 자동 명령, VERIFY 만료 | 5초 | AGV가 실행하지 않음 |
| 수동 이동 만료 | 2초 | AGV가 실행하지 않음 |
| 명령 수락 | 5초 | STOP 요청, 실패, 일시 정지 |
| 수락 후 작업 결과 | 실제 AGV 900초, 모의 AGV 300초 | STOP 요청, 실패, 일시 정지 |
| 성공 후 센서 정상 확인 | 실제 AGV: EQ-01 60초, EQ-02 1800초. 모의 AGV: 10초 | 실패, 일시 정지 |
| VERIFY 후 `IDLE` | 5초 | 일시 정지 |
| 설비, AGV 상태 공백 | 10초 | 작업 중이면 STOP 요청, 중단 |

현재 주행 코드의 도착 제한은 60초다. 미래 시각의 메시지도 거절되므로 모든 장치의 시계를 맞춘다.

## 8. 예외 처리

| 상황 | 약속 |
|---|---|
| 같은 고장이 다시 옴 | `event_id`로 한 번만 접수 |
| 같은 명령이 다시 옴 | `task_id`와 `cmd_string`이 같으면 다시 실행하지 않음 |
| 작업 중 다른 설비 고장 | 하던 작업을 끝낸 뒤 처리. 대기 작업끼리는 EQ-01 우선 |
| 장치 재시작 | `boot_id`를 새로 만들고 `sequence`를 다시 증가. 하던 작업은 자동 재실행하지 않음 |
| AGV 연결 끊김 | LWT로 `offline` 발행, AGV는 스스로 안전 정지 |
| 관제 재시작 | AGV가 `online`과 새 상태를 다시 보내야 배정 가능. `online`을 주기적으로 보내는 것을 권장 |
| `STOP`, `ABORT` | 만료 검사 없이 가장 먼저 처리 |
| 수동 이동 | `FORWARD`, `BACKWARD`, `LEFT`, `RIGHT`. 버튼을 떼면 `STOP` |
| 수동 팔 | `ARM_LEFT/RIGHT/UP/DOWN/FORWARD/BACKWARD`, `GRIP_OPEN/CLOSE`, `ARM_HOME`. 버튼을 떼면 `STOP`, 한 번에 최대 2초 |

STOP 명령은 물리 비상정지를 대신하지 않는다. 전원 차단 수단을 따로 둔다.

## 9. SIMULATION과 REAL

- 지금은 **모든 장치를 `SIMULATION`으로 맞춘다.** 하나라도 다르면 메시지가 거절된다.
- 모드는 각 장치의 로컬 설정으로만 정한다. MQTT 명령으로 바꾸지 않는다.
- `REAL`은 정지 확인, 도킹 오차 측정, 로봇팔 자세 측정, 카메라 기준값 측정, 전원 차단 수단, 현장 승인을 갖춘 뒤 전환한다.

## 10. 구현 상태와 할 일

| 담당 | 상태 | 할 일 |
|---|---|---|
| 중앙 | 모의 장치로 전체 순서 확인 | 실제 장치와 연결 시험 |
| EQ-02 카메라 | 판정 코드만 있음. **MQTT 발행 프로그램 없음** | 발행 프로그램 작성, 실제 카메라로 기준값 측정 |
| EQ-01 ESP32 | 펌웨어 있음, 핀 미설정, 모드가 `REAL`로 고정 | 모드를 설정으로 분리, 핀 입력, EQ-02 발행 끄기 |
| AGV | 주행 코드 있음, MQTT 연결 없음 | 위 순서대로 연결. `navigate_to` 반환값을 공통 계약(dict)에 맞춤 |
| 통합 | 결정 반영 대기 | 공통 문서의 EQ-02 발행자 변경, 기존 요청 CR-01-002와 CR-02-002 정리 |
| 브로커 | 1884 포트 열림. 계정 `eq01`, `agv01`과 권한 설정됨 | 실제 AGV 접속 시험 (`agv01`은 PC에서 접속 성공) |

실제 장치를 연결한 통신은 아직 시험하지 않았다(HARDWARE_NOT_TESTED).
