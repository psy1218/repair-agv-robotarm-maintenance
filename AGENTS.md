# RE:PAIR — 공통 개발 지침

## 병렬 개발 기준 CR-04-002
루트의 명세서 9개를 유지한다. 아래 MQTT 초기 예시는 배경 자료이며 필수 필드와 ACK는 [MQTT 계약](docs/MQTT_PROTOCOL.md), [JSON Schema](common/messages.schema.json), common/mqtt.py를 함께 따른다. [착수 안내](docs/agents/START.md)에서 브랜치와 담당 경로를 먼저 확인한다. 기존 EXECUTION_ORDER의 Worktree 생성 예시는 이미 구성한 환경에서 재실행하지 않는다.

## 2026-12-20 추가 협의 CR-04-001
EQ-01·02 공통 도킹은 실측 전 설계 목표다. NavigationService는 비동기로 요청을 접수한다. Agent 04 TaskExecutor만 연속 정지·도킹 안정화(기본 1.0초)와 제어권 잠금을 확인하고 WORK_READY를 결정한다. 미보정 또는 정지 미검증 시 REAL 자동 작업 금지. 기존 제안과의 차이는 [변경 이력](docs/INTERFACE_CHANGELOG.md), 구현 규칙은 [공통 인터페이스](docs/INTERFACE_CONTRACT.md)를 참조한다.

## 목표와 확정 사항
SSAFY 16기 임베디드 관통 프로젝트, 마감 2026-12-23. 소윤은 중앙/ESP32/로봇팔/통합, 정인은 AI 주행/도킹 담당. E201=EQ-01 모형 설비 보호 정지 RESET, E202=EQ-02 검사창 오염 CLEAN(메인). 실제 안전 인터록이나 비상정지 우회 금지. Pi5 Mosquitto/Qt, ESP32 설비, Jetson Nano JETANK. 고장→배정→주행→도킹→작업→센서 복구 확인. 팬 교체는 제외.

## 작업 규칙
- 시작 시 git status, 현재 브랜치, 기존 코드와 문서 확인. 사용자 변경 보존. 담당 파일만 수정. 삭제/대규모 리팩터링/force push 금지. 비밀키 커밋 금지.
- Agent 04만 common 및 공통 계약을 수정한다. 변경 요청에는 이유, 기존/신규 스키마, 영향 파일, 호환성, 테스트를 적고 승인 전 기존 계약 유지. 각 담당자 리뷰 후 통합한다.
- 아래 계약은 초기 제안이며 기존 저장소에 확정 계약이 있으면 차이를 보고하고 Agent 04가 조정한다. 임의로 두 번째 규격을 만들지 않는다.
- 실제 장치 접근 없으면 mock 테스트만 수행하고 HARDWARE_NOT_TESTED로 표시. 시뮬레이션을 실물 성공으로 보고하지 않는다. 실제 구동은 현장 담당자 승인 및 물리 전원 차단 수단 확보 후 진행.
- Python 3.6 호환 AGV 코드(실제 버전 재확인), Pi5 Qt/PySide2 환경 검증. 장치 패키지 일괄 업그레이드 금지. 설정과 비밀정보 분리. 예제 설정만 커밋.
- 매 작업 종료 시 변경 파일, 실행 명령, 테스트 결과, 미검증 항목, 다음 담당자 의존성 보고. 실패도 기록. 최소 구현 우선.

## MQTT 초기 계약 v1
| Topic | 발행자 | QoS | retain |
|---|---|---|---|
| repair/equipment/{id}/status | ESP32 | 1 | true |
| repair/equipment/fault | ESP32 | 1 | false |
| repair/agv/AGV-01/command | 중앙 | 1 | false |
| repair/agv/AGV-01/status | AGV | 1 | true |
| repair/agv/AGV-01/result | AGV | 1 | false |
| repair/agv/AGV-01/telemetry | AGV | 0 | false |
| repair/agv/AGV-01/availability | AGV | 1 | true |

JSON UTF-8, UTC ISO8601 timestamp, event_id/task_id 고유값. 장치 시계 동기화 확인. QoS1 중복 수신 대비. 상태 retain은 현재 상태 표시용이며 새 작업 실행 근거가 아니다. LWT offline, 재연결 시 상태 재발행. 명령 만료 및 중복 처리 기록, 재부팅 후 불확실한 작업 자동 재실행 금지.

```json
{"event_id":"evt-001","equipment_id":"EQ-02","error_code":"E202","status":"FAULT","priority":2,"timestamp":"2026-12-20T07:00:00Z","sensor_data":{"contamination":35.2}}
```
```json
{"task_id":"task-001","event_id":"evt-001","agv_id":"AGV-01","equipment_id":"EQ-02","error_code":"E202","time":"2026-12-20T07:00:01Z","cmd_string":"CLEAN","arg_string":"EQ-02","is_finish":false,"execution_mode":"REAL"}
```
```json
{"task_id":"task-001","agv_id":"AGV-01","mode":"AUTO","state":"CLEANING","current_area":"EQ-02"}
```
```json
{"task_id":"task-001","agv_id":"AGV-01","equipment_id":"EQ-02","error_code":"E202","result":"SUCCESS","execution_mode":"REAL","message":"Cleaning motion completed"}
```
수치는 예시. Agent 04는 status에 장치 ID, timestamp, boot_id/sequence 및 센서 유효성, 명령 만료 필드, ACK 및 수동 명령 형식을 확정한다. 교육용 commandData/sensingData 형식과 매핑을 문서화한다. REAL/SIMULATION은 신뢰된 로컬 설정으로 결정하고 외부 명령만으로 전환하지 않는다. STOP은 우선 처리하며 오래된 이동 명령은 거부한다.

## 상태 및 안전 계약
설비 실제 상태 NORMAL/FAULT, 중앙 작업 QUEUED/DISPATCHED/NAVIGATING/DOCKING/WORK_READY/REPAIRING/VERIFYING/COMPLETED/FAILED/ABORTED. Navigation 내부 ARRIVED와 DOCKED 구분. WORK_READY는 목표 설비 일치 + 도킹 확인 + 베이스 정지 확인 + 팔 작업 가능 상태. 확인 불가 시 작업 금지. 팔 작업 중 베이스 이동 금지, 이동 전 팔 안전 자세 확인. 수동/자동 단일 제어권. STOP/연결 장애/카메라 실패/시간 초과 시 안전 중단. 모터 정지 명령과 실제 정지 검증 구분. SUCCESS 결과는 동작 완료일 뿐이며 중앙은 해당 작업 이후의 유효한 설비 센서 복구 상태까지 확인해야 COMPLETED. 실패 시 제한된 재시도 또는 사용자 확인. E201 우선순위 높게 설정하는 것은 제안이며 진행 중 작업을 선점하지 않는다.

## 교육 요구사항
PJT06~08 AGV/카메라/AI 예제 재사용, PJT09 웹/클라우드, PJT10~11 설계, PJT12 AI 기획, PJT13 수동 GUI/Threading/AI 주행, PJT14 HSV, PJT15 목적지 ID 및 이동, PJT16 Pi5 Mosquitto/paho MQTT/Qt 이식 및 센싱. 웹+임베디드+AI 최종 요구를 유지하고 정확한 평가 범위는 강사 확인. 선택 기능과 필수 기능 구분. 발표에 AI 활용 증빙, 실제 시연 및 기능별 영상, 측정 결과 포함.
