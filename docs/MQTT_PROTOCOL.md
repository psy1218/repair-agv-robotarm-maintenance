# MQTT v1 연동 차이

## 병렬 개발 기준 CR-04-002

[JSON Schema](../common/messages.schema.json)의 $defs에서 아래 이름을 선택한다. common.mqtt.TOPICS가 토픽별 스키마, QoS, retain을 제공한다. decode(topic, payload, mode, retained=False, now=None)는 UTF-8 JSON을 검증해 dict를 반환한다. 모드는 로컬 설정에서 주입한다. 실패 시 ValueError를 기록하고 실행하지 않는다. [실행 예제](../tests/integration/test_wire.py) 참조.

| topic | 발행 | 스키마 | QoS | retain |
|---|---|---|---|---|
| repair/equipment/{id}/status | 02 | equipment_status | 1 | true |
| repair/equipment/fault | 02 | fault | 1 | false |
| repair/agv/AGV-01/command | 01 | command | 1 | false |
| repair/agv/AGV-01/status | 04 | agv_status | 1 | true |
| repair/agv/AGV-01/result | 04 | result | 1 | false |
| repair/agv/AGV-01/telemetry | 04 | telemetry | 0 | false |
| repair/agv/AGV-01/availability | 04 | availability | 1 | true |

- 시각은 UTC YYYY-MM-DDTHH:mm:ssZ다. commandData는 task_id, agv_id, time, cmd_string, is_finish=false, execution_mode를 사용한다. 자동 RESET/CLEAN에 event_id, equipment_id, error_code, arg_string=equipment_id를 추가한다. 수동 FORWARD/BACKWARD/LEFT/RIGHT는 장치가 지원하는 방향만 허용한다. time ≤ 수신시각 < expires_at을 적용한다. STOP/ABORT는 만료 검사 없이 최우선 처리한다. 이동 재전송은 task_id로 중복 제거하고 진행 중인 작업을 다시 실행하지 않는다.
- ACK는 status.ack={task_id,accepted,reason}이다. 현재 배정과 일치하는 실시간 응답만 인정한다. retain 재전달은 UI 전용이다. result.SUCCESS는 작업 동작 완료다. 01이 센서를 검증하고 같은 자동 명령 식별자에 cmd_string=VERIFY, recovered=bool과 새 time, expires_at을 넣어 회신한다. VERIFY는 신규 이동과 분리해 verified에 전달한다. (task_id, cmd_string) 기준으로 재전송을 처리한다.
- sensingData는 장치 ID, timestamp, boot_id, sequence, sensor_valid, sensor_data에 매핑한다. 부팅마다 boot_id를 바꾸고 sequence는 증가시킨다. 설비별 실제 상태 NORMAL ↔ FAULT. 유효하지 않은 센서는 마지막 확정 상태를 유지하고 복구 근거로 사용하지 않는다. 최초 유효 관측 전 상태를 꾸며내지 않는다. FAULT 진입에만 event_id를 생성하고 같은 고장은 재발행 시 유지한다. EQ-01/E201, EQ-02/E202만 허용한다. 연결 복구 시 현재 상태 재발행, LWT offline과 접속 online을 사용한다.
- 스키마 검사 외에 소비자가 최신성, 작업 연관성, 중복 기록, 센서 의미와 수동 권한을 검증한다. 01·02와 실제 브로커 바인딩 및 재시작 영속성 검증은 별도다.

AGENTS.md의 토픽, QoS, retain과 JSON 외부 규격은 유지한다. agv/mqtt_client.py의 central_state는 중앙 작업 표시용 변환이며 agv_status는 기존 AGV status 예제 필드만 구성한다. 실제 브로커 전송이나 구독은 포함하지 않는다.

| 내부 단계 | 중앙 표시 |
|---|---|
| DISPATCHED, ACCEPTED | DISPATCHED |
| NAVIGATING | NAVIGATING |
| ARRIVED, DOCKING, DOCKED, SETTLING | DOCKING |
| WORK_READY | WORK_READY |
| RESETTING, CLEANING | REPAIRING |
| VERIFYING, COMPLETED, FAILED, ABORTED | 동일 |
| UNRESOLVED | FAILED |
| IDLE | AGV 대기, 중앙 작업 없음 |

navigation_id, motion_epoch, updated_at은 내부 전용이다. 외부 UTC timestamp와 혼용하지 않는다. 내부 accepted는 이동 접수이며 중앙 작업 성공으로 해석하지 않는다. VERIFIED 처리는 중앙의 센서 검증 결정만 사용한다. 설비별 유효 NORMAL, 작업 시작 이후 측정, boot_id와 sequence, 시각과 센서 유효성을 중앙에서 대조한다. 오래된 retain 및 다른 작업 결과를 거부한다.

실제 연결 시 수신 계층이 명령 대상, 만료, 재전송, 재부팅 후 중복을 먼저 검사한다. STOP과 ABORT는 일반 큐보다 우선 처리하고 연결 상실은 on_disconnect로 전달한다. 중앙 검증 회신과 ACK는 위 기존 토픽을 사용한다.

### 수동 팔 명령 (CR-04-003)

| cmd_string | 관절 | 부호 |
|---|---|---|
| ARM_LEFT / ARM_RIGHT | base (ID 1) | + / - |
| ARM_UP / ARM_DOWN | shoulder (ID 2) | + / - |
| ARM_FORWARD / ARM_BACKWARD | elbow (ID 3) | + / - |
| GRIP_OPEN / GRIP_CLOSE | gripper (ID 4) | + / - |
| ARM_HOME | ID 1~4 | 모두 0도 |

- 형식은 수동 이동과 같다. 관제는 누를 때 한 번 보내고 놓으면 STOP을 보낸다. AGV는 STOP을 받거나 한 번에 최대 2초가 지나면 스스로 멈춘다. ARM_HOME은 0도에 도달하면 끝나며 STOP으로 중단한다.
- AGV는 IDLE이고 베이스 정지가 확인된 때만 실행한다. 팔이 움직이는 동안 status를 mode=MANUAL, state=REPAIRING, task_id=null로 보내고 베이스 이동을 거부한다. 끝나면 IDLE로 돌아간다.
- 0도는 공식 SDK의 중립값(원시 512)이다. 카메라 기울기(ID 5)는 움직이지 않는다. 실제 관절의 회전 부호, 안전 범위, 0도 복귀 경로는 HARDWARE_NOT_TESTED다.

### telemetry.sensor_data (CR-04-003)

| 필드 | 뜻 |
|---|---|
| x_cm, y_cm | HOME에 놓은 AGV 중심이 (0, 0). 출발할 때 앞이 +x, 왼쪽이 +y |
| heading_deg | 출발 방향 0, 왼쪽 회전 +, -180~180. 모르면 생략 |
| arm_deg | 선택. {base, shoulder, elbow, gripper} 각도 |

초당 2회 보낸다. 위치를 모르면 sensor_valid=false다. 화면 표시용이며 도착, 도킹, 정지의 근거로 쓰지 않는다.
