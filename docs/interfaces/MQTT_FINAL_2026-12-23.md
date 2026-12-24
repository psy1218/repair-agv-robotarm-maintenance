# RE:PAIR MQTT 통신 규격 최종본

2026-12-23 · 보내는 사람: 소윤 (관제, 설비, 로봇팔) · 받는 사람: 정인 님 (AGV 주행, 도킹)

이 문서 하나만 보면 된다. 전에 받은 규격 문서와 변경 안내는 이 문서로 대체한다. 필드 검사 기준은 함께 보내는 `messages.schema.json`이다.

## 0. 먼저 볼 것

1. 접속: `<관제 Pi 주소>`, 포트 **1884**, 계정 `agv01`
2. 모든 메시지의 `execution_mode`는 **`SIMULATION`**. 실제 AGV도 똑같이 보낸다. `REAL`이면 관제가 거절한다.
3. AGV의 시계를 UTC로 맞춘다. 틀리면 상태가 거절되고, 받은 명령도 만료된 것으로 보인다.
4. 관제에서 모의 AGV를 끈 다음 접속한다. 접속하기 전에 소윤에게 알린다.
5. 설비 2는 청소가 끝나면 **창 앞에서 비킨 뒤** `SUCCESS`를 보낸다.

## 1. 접속

| 항목 | 값 |
|---|---|
| 브로커 | Mosquitto, 중앙 Raspberry Pi 5 |
| 주소, 포트 | `<관제 Pi 주소>`, `1884` (같은 핫스팟에 연결) |
| 계정 | `agv01`, 비밀번호는 소윤에게 따로 받는다 |
| 암호화(TLS) | 없음 |
| 형식 | JSON, UTF-8 |
| 시각 | UTC, 초 단위. 예: `2026-12-23T09:30:00Z` |
| AGV ID | 항상 `AGV-01` |

`agv01`은 아래 `command`만 받을 수 있고, 나머지 네 토픽에만 보낼 수 있다. 네트워크가 바뀌면 주소도 바뀔 수 있다.

## 2. AGV가 쓰는 토픽

| 토픽 | 방향 | QoS | retain | 언제 |
|---|---|---|---|---|
| `repair/agv/AGV-01/command` | 받기 | 1 | X | 관제가 명령할 때 |
| `repair/agv/AGV-01/availability` | 보내기 | 1 | **O** | 접속 직후 `online`, 끊기면 `offline` |
| `repair/agv/AGV-01/status` | 보내기 | 1 | **O** | 1~2초마다, 상태가 바뀔 때 바로 |
| `repair/agv/AGV-01/result` | 보내기 | 1 | X | 작업이 끝났을 때 한 번 |
| `repair/agv/AGV-01/telemetry` | 보내기 | 0 | X | 현재 위치, 1초에 2번 |

규격에 없는 필드를 넣으면 메시지 전체가 거절된다. 자유롭게 넣을 수 있는 곳은 `telemetry`의 `sensor_data` 안뿐이다.

### 공통 필드

| 필드 | 규칙 |
|---|---|
| `boot_id` | 프로그램을 켤 때마다 새로 만든다. `availability`, `status`, `telemetry`에 같은 값을 쓴다. `mock-`으로 시작하면 안 된다 |
| `sequence` | 보낼 때마다 커져야 한다. 같거나 작으면 무시된다 |
| `timestamp` | 보내는 시각. 관제 시계보다 앞서거나 10초 넘게 늦으면 안 된다 |

## 3. 자동 작업 순서

설비 2 청소 예시다. ID와 시각은 예시다.

**① 접속 직후.** 연결이 끊기면 같은 내용의 `offline`이 나가도록 LWT(QoS 1, retain)를 접속 전에 설정한다. 관제가 나중에 켜질 수 있으므로 `online`도 주기적으로 다시 보낸다.

`availability`
```json
{"agv_id":"AGV-01","status":"online","boot_id":"agv-a1","timestamp":"2026-12-23T09:30:00Z","execution_mode":"SIMULATION"}
```

**② 대기 상태를 계속 보낸다.** 이 상태여야 관제가 작업을 준다.

`status`
```json
{"agv_id":"AGV-01","task_id":null,"mode":"AUTO","state":"IDLE","current_area":"HOME","timestamp":"2026-12-23T09:30:00Z","execution_mode":"SIMULATION","boot_id":"agv-a1","sequence":1}
```

**③ 관제가 명령을 보낸다.** `expires_at`이 지난 명령은 실행하지 않는다.

`command`
```json
{"task_id":"task-001","event_id":"EQ-02-evt-10","agv_id":"AGV-01","equipment_id":"EQ-02","error_code":"E202","cmd_string":"CLEAN","arg_string":"EQ-02","time":"2026-12-23T09:30:00Z","expires_at":"2026-12-23T09:30:05Z","is_finish":false,"execution_mode":"SIMULATION"}
```

| 설비 | `error_code` | `cmd_string` | 작업 |
|---|---|---|---|
| `EQ-01` | `E201` | `RESET` | 버튼 누르기 |
| `EQ-02` | `E202` | `CLEAN` | 검사창 닦기 |

**④ 5초 안에 수락한다.** 받은 `task_id`를 `task_id`와 `ack` 두 곳에 넣는다.

`status`
```json
{"agv_id":"AGV-01","task_id":"task-001","mode":"AUTO","state":"DISPATCHED","current_area":"HOME","timestamp":"2026-12-23T09:30:01Z","execution_mode":"SIMULATION","boot_id":"agv-a1","sequence":2,"ack":{"task_id":"task-001","accepted":true,"reason":null}}
```

할 수 없으면 `accepted`를 `false`로 하고 `reason`에 이유를 적는다. 그 작업은 실패로 끝난다.

**⑤ 진행 단계를 알린다.** `NAVIGATING` → `DOCKING` → `WORK_READY` → `REPAIRING` 순서다. 같은 `task_id`를 계속 넣고, 구역 사이에서는 `current_area`를 `null`로 보낸다.

`status`
```json
{"agv_id":"AGV-01","task_id":"task-001","mode":"AUTO","state":"NAVIGATING","current_area":null,"timestamp":"2026-12-23T09:30:01Z","execution_mode":"SIMULATION","boot_id":"agv-a1","sequence":3}
```

**⑥ 작업이 끝나면 결과를 보낸다.** 설비 2는 AGV와 팔이 창을 가리지 않는 곳까지 비키고 멈춘 다음 보낸다. 가리고 있으면 카메라가 깨끗해진 것을 확인하지 못한다.

`result`
```json
{"agv_id":"AGV-01","task_id":"task-001","equipment_id":"EQ-02","error_code":"E202","result":"SUCCESS","message":"Cleaning finished","timestamp":"2026-12-23T09:30:01Z","execution_mode":"SIMULATION"}
```

작업에 실패하면 `result`를 `FAILED`로 보낸다. 결과를 보낸 뒤에도 ⑦이 올 때까지 `status`에 같은 `task_id`를 넣고 `state`는 `VERIFYING`으로 보낸다.

**⑦ 관제가 센서를 확인하고 알려준다.** `recovered`가 `true`면 복구 완료, `false`면 복구 실패다.

`command`
```json
{"task_id":"task-001","event_id":"EQ-02-evt-10","agv_id":"AGV-01","equipment_id":"EQ-02","error_code":"E202","cmd_string":"VERIFY","arg_string":"EQ-02","recovered":true,"time":"2026-12-23T09:30:00Z","expires_at":"2026-12-23T09:30:05Z","is_finish":false,"execution_mode":"SIMULATION"}
```

**⑧ 5초 안에 `IDLE`로 돌아간다.** `task_id`는 `null`로 보낸다. HOME으로 돌아간다면 먼저 `IDLE`을 한 번 보낸 뒤 이동하고, 이동 중에는 `task_id`가 `null`인 `NAVIGATING`, 도착하면 다시 `IDLE`을 보낸다.

## 4. 상태 값

| `state` | 뜻 |
|---|---|
| `IDLE` | 대기. `task_id`는 `null` |
| `DISPATCHED` | 명령 수락 |
| `NAVIGATING` | 이동 중 |
| `DOCKING` | 설비 앞에서 정렬하고 정지를 확인하는 중 |
| `WORK_READY` | 목표 설비, 도킹, 정지, 팔 준비를 모두 확인 |
| `REPAIRING` | 로봇팔 작업 중, 작업 후 비키는 중 |
| `VERIFYING` | 결과를 보내고 관제의 확인을 기다림 |
| `FAILED`, `ABORTED` | 실패, 중단. 관제가 일시 정지됨 |

- `mode`는 자동일 때 `AUTO`, 수동으로 움직이는 동안 `MANUAL`이다. 자동 작업 중에 `MANUAL`을 보내면 관제가 작업을 중단한다.
- `current_area`는 `HOME`, `EQ-01`, `EQ-02`, `null` 중 하나다.

## 5. 현재 위치

`telemetry`
```json
{"agv_id":"AGV-01","execution_mode":"SIMULATION","timestamp":"2026-12-23T09:30:01Z","boot_id":"agv-a1","sequence":15,"sensor_valid":true,"sensor_data":{"x_cm":70.0,"y_cm":-13.0,"heading_deg":-90}}
```

| 필드 | 뜻 |
|---|---|
| `x_cm` | HOME에 놓은 AGV 가운데가 0. 출발할 때 앞쪽이 + |
| `y_cm` | 왼쪽이 +, 오른쪽이 - |
| `heading_deg` | 출발 방향이 0, 왼쪽으로 돌면 +, 오른쪽이면 - (-180~180) |

- 위치를 모르면 `sensor_valid`를 `false`로 보낸다. 3초 동안 안 오면 맵에서 위치가 사라진다.
- `telemetry`의 `sequence`는 `status`와 따로 세어도 된다.
- 화면 표시용이다. 관제는 이 값으로 도착이나 도킹을 판단하지 않는다.

### 시나리오 1 좌표 (장애물 없음)

| | 앞면 | AGV가 서는 곳 | 그때 방향 |
|---|---|---|---|
| HOME | | (0, 0) | 0° |
| 설비 1 | (100, 40) | (73, 40) | 0° |
| 설비 2 | (70, -40) | (70, -13) | -90° |

방향은 좌표를 보고 계산한 값이라 확인이 필요하다.

## 6. 수동 명령

바퀴와 팔 모두 형식이 같다. 누를 때 한 번 오고, 버튼을 떼면 `STOP`이 온다. 자동 작업과 달리 `equipment_id` 등은 없다.

`command`
```json
{"agv_id":"AGV-01","task_id":"m-001","time":"2026-12-23T09:30:00Z","expires_at":"2026-12-23T09:30:02Z","execution_mode":"SIMULATION","cmd_string":"FORWARD","is_finish":false}
```

| `cmd_string` | 동작 |
|---|---|
| `FORWARD`, `BACKWARD`, `LEFT`, `RIGHT` | AGV 전진, 후진, 좌회전, 우회전 |
| `ARM_LEFT`, `ARM_RIGHT` | 팔 왼쪽, 오른쪽 (서보 1번) |
| `ARM_UP`, `ARM_DOWN` | 팔 위, 아래 (2번) |
| `ARM_FORWARD`, `ARM_BACKWARD` | 팔 앞으로, 뒤로 (3번) |
| `GRIP_OPEN`, `GRIP_CLOSE` | 그리퍼 열기, 닫기 (4번) |
| `ARM_HOME` | 서보 1~4번 모두 0° |

- `IDLE`일 때만 실행한다. 팔은 바퀴가 멈춘 것도 확인하고 움직인다.
- 팔이 움직이는 동안 바퀴를 움직이지 않는다. 이때 `status`는 `mode`를 `MANUAL`, `state`를 `REPAIRING`, `task_id`를 `null`로 보내고 끝나면 `IDLE`로 돌아간다.
- 팔 방향과 그리퍼는 `STOP`이 안 와도 최대 2초 뒤 멈춘다. `ARM_HOME`은 0°에 도달하면 끝난다.
- 1번 서보는 카메라 좌우 방향도 바꾼다. 팔을 움직인 뒤에는 `ARM_HOME`을 하고 주행한다. 5번(카메라 기울기)은 움직이지 않는다.
- **팔을 움직이는 코드가 준비되기 전에는 팔 명령을 무시하면 된다.** 바퀴 명령으로 잘못 처리되지 않게만 한다.

## 7. 정지

`command`
```json
{"agv_id":"AGV-01","task_id":"s-001","time":"2026-12-23T09:30:00Z","execution_mode":"SIMULATION","cmd_string":"STOP","is_finish":false}
```

- `STOP`과 `ABORT`는 만료 시각을 보지 않고 **가장 먼저** 처리한다. 바퀴와 팔을 모두 멈춘다.
- 자동 작업 중이었다면 그 작업을 버리고 이어서 하지 않는다. 멈춘 뒤 안전하면 `IDLE`을 보낸다.
- 브로커 연결이 끊기면 AGV 스스로 멈춘다.
- `STOP`은 비상정지가 아니다. 전원을 바로 끌 수 있게 준비한다.

## 8. 시간 제한 (실제 AGV)

| 항목 | 제한 | 넘으면 |
|---|---|---|
| 자동 명령, `VERIFY` 유효 시간 | 5초 | AGV가 실행하지 않음 |
| 수동 명령 유효 시간 | 2초 | AGV가 실행하지 않음 |
| 명령 수락 (④) | 5초 | STOP, 작업 실패, 일시 정지 |
| 수락부터 결과까지 (④~⑥) | **15분** | STOP, 작업 실패, 일시 정지 |
| 결과 후 설비 정상 확인 | 설비 1은 60초, 설비 2는 30분 | 작업 실패, 일시 정지 |
| `VERIFY` 후 `IDLE` (⑧) | 5초 | 일시 정지 |
| `status` 끊김 | 10초 | 작업 중이면 STOP, 중단 |

## 9. 예외 처리

| 상황 | AGV가 할 일 |
|---|---|
| 같은 `task_id`와 `cmd_string`이 다시 옴 | 다시 실행하지 않는다 |
| 작업 중에 다시 켜짐 | 새 `boot_id`를 쓰고, 하던 작업을 자동으로 다시 하지 않는다 |
| 작업 중 다른 설비가 고장 | 신경 쓰지 않아도 된다. 관제가 지금 작업이 끝난 뒤 보낸다 |
| 형식이 틀린 명령 | 실행하지 않는다 |

## 10. 연결 시험 순서

바퀴를 띄우거나 전원을 바로 끌 수 있는 상태에서 시작한다.

1. AGV 시계가 맞는지 확인한다 (`date -u`).
2. 소윤: 관제 `모의 시험` 탭에서 AGV를 **실물**로 바꾼다. 관제를 다시 켜면 모의로 돌아가므로 그때마다 다시 바꾼다.
3. 정인: 접속해서 `online`과 `IDLE`을 보낸다. 관제에 `대기 중`이 뜨는지 본다.
4. 위치를 보내고, 맵에서 AGV가 HOME에 있는지 본다. 손으로 앞으로 밀었을 때 맵에서도 앞으로 가는지 확인한다.
5. 바퀴를 움직이지 않고 ③~⑧ 메시지만 끝까지 주고받는다.
6. `STOP`이 되는지 확인한 뒤 실제로 주행한다.

실제 AGV로는 바꾼 뒤 카메라가 얼룩을 찾아도 자동으로 출동하지 않는다. 소윤이 관제에서 고장 버튼을 눌러야 명령이 간다.

## 11. 확인 부탁

1. 바닥 전체 크기. 지금 맵은 가로 150 × 세로 200 cm다.
2. 설비 2 앞에 설 때 방향이 -90°(오른쪽을 봄)가 맞는지.
3. 장애물이 있는 시나리오 2~4의 설비 좌표.
4. 작업이 끝난 뒤 HOME으로 돌아가는지, 설비 근처에서 기다리는지.

## 12. 시험 상태

| 항목 | 상태 |
|---|---|
| 관제와 모의 AGV로 전체 순서 | 확인 |
| `agv01` 계정으로 1884 접속 | PC에서 성공 |
| 실제 AGV 연결, 위치 표시, 도킹 | 시험 전 (HARDWARE_NOT_TESTED) |
| 실제 로봇팔 동작 | 시험 전 (HARDWARE_NOT_TESTED) |
