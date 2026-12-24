# Agent 05 전달서 · CR-04-001

## 2026-12-20 지도와 초기 자세 반영

[맵 후보와 현장 기록표](../agents/TRACK_AND_KIT.md) · [기구 실측](../agents/JETANK_MEASUREMENTS.md)

본체 길이 19 cm, 폭 19.2 cm다. 렌즈 중심은 바닥에서 10.5 cm, 본체 앞면보다 전방 3.9 cm다. 초기 자세에서 그리퍼 끝은 본체 앞면보다 13.5 cm 앞에 있어 뒤끝부터 끝단까지 수평 길이가 32.5 cm다. a3cf918의 jetank/configs/planning.json은 폭 20 cm, 길이 25 cm, 안전 여유 3 cm를 사용한다. 실제 주행 자세와 도구를 포함한 전후 돌출, 장애물 높이 및 회전 중심을 확인한다. 로봇팔 회전축과 차체 선회 중심은 구분한다.

같은 버전의 bev_calibration.json에는 좌우 ±7.5 cm 대응점과 좌우 ±30 cm 출력 범위가 있다. 대응점 간격 15 cm만으로 통로 폭이나 START_BLOCKED 원인을 확정할 수 없다. 주행 자세에서 320×240 영상으로 왜곡과 지면 대응점을 재확인하고, 시작 셀의 원본 분할·BEV 유효 범위·장애물 여유 적용 전후를 비교한다. 안전 여유를 임의로 줄이지 않는다.

초기 자세 사진과 정인 측 주행 자세가 같은지 확인한다. 팔 작업 후 시야 복원 여부도 검증한다. 색상 감지와 도킹을 분리하고 실제 정지 증거가 없으면 UNVERIFIED를 유지한다. 정지 명령 후 경과 시간으로 REAL 작업을 허가하지 않는다.

## CR-04-002 병렬 개발 인계

05가 카메라·AI·모터·Watchdog과 실제 정차 피드백을 소유한다. 04가 MQTT, task_id와 navigation_id 연결, 만료 검사, 정지 타이머, ARM 잠금, 최종 WORK_READY를 소유한다. 05는 04의 NavigationService 뒤에 연결하고 MQTT를 중복 구현하지 않는다. 양쪽 설비는 같은 진입 방향·전면·중심선·목표 거리·가능한 동일 높이와 정렬 알고리즘을 적용한다. 공통 보정 실패 시 shared_profile=false와 설비별 docking을 사용한다.

[공통 MQTT 계약](../MQTT_PROTOCOL.md)과 [스키마](../../common/messages.schema.json)가 기준이다. repair/agv/AGV-01/ 아래 command와 result는 QoS 1 비보존, status와 availability는 QoS 1 보존, telemetry는 QoS 0 비보존이다. 설비의 repair/equipment/{id}/status는 QoS 1 보존, repair/equipment/fault는 QoS 1 비보존이다. 중앙 명령 접수 ACK는 status.ack로 변환한다. 내부 updated_at과 navigation_id를 외부 timestamp와 task_id로 대체하지 않는다.

수동과 자동은 NAV 소유일 때만 구동한다. ARM 소유 중에는 새 이동을 실행하지 않고 04에 위반을 알린다. STOP/ABORT는 언제든 우선 처리하고 연결 장애·카메라 실패 시 모터를 중단한다. 잠금 해제는 중앙 검증 및 안전 자세 확인 후 04만 수행한다.

정인과 합의할 사항은 실제 정지 증거, 좌우·yaw 부호, 갱신 주기와 motion_epoch, 후진·제자리 회전 지원 여부, 카메라 틸트와 보정 고정, 기존 저장소 커밋 및 Adapter 연결 방식이다. 작업 거리·정차 오차·버튼과 창의 중심/접촉면·창 크기·HOME은 null이다. 실측 전에는 REAL 도킹을 금지한다. 아래 테스트는 공통 기준 커밋의 루트에서 실행한다. 실제 주행 저장소의 단독 테스트와 구분한다.

변경 요청 범위는 기존 주행 서비스 및 tests/navigation/이다. agv/navigation_adapter.py의 NavigationService에 맞춘다. 기존 initialize는 장치별 부팅 단계에서 유지 가능하다. [공통 계약](../INTERFACE_CONTRACT.md)의 좌표 부호와 오차 산식을 대조해 차이를 회신한다.

## 함수 계약

| 호출 | 반환 및 효과 |
|---|---|
| navigate_to(equipment_id) | EQ-01 또는 EQ-02 요청만 큐에 넣고 즉시 dict 반환. accepted bool, navigation_id 새 고유 문자열, target_area 요청 ID, reason=None. 거부 시 accepted=False, navigation_id=None, reason=BUSY 또는 UNKNOWN_TARGET 등. 도착 의미 없음 |
| stop() | 즉시 정지 요청 후 접수 bool. 추론 완료를 기다리지 않는다. STOPPING은 실제 정지 확인 전이다 |
| abort() | 취소와 정지 요청 후 접수 bool. 이전 ID, 목표, 도킹과 예약된 이동을 무효화한다. 자동 재개 금지 |
| is_stopped() | 최신 유효 정지 확인 bool. 미확인 또는 오래된 값은 False |
| is_docked() | 현재 요청과 목표가 일치하고 정렬된 경우만 True. 새 이동과 중단 시 초기화 |
| get_current_area() | 최신 HOME, EQ-01, EQ-02 또는 None |
| get_status() | lock으로 보호한 동일 시점 dict 사본. 호출 시 장치 I/O 금지 |

단일 04 게이트웨이만 이동을 요청한다. 작업 중 직접 수동·자동 이동 경로를 열지 않는다. 새 요청마다 ID를 재사용하지 않고 이전 worker 결과를 폐기한다. 거부는 정상 반환, 내부 장애는 상태 오류 또는 예외로 알린다. 예외 시 04는 잠금과 중단을 요청한다.

## 상태와 스냅샷

IDLE 대기 → NAVIGATING 이동 → ARRIVED 목표 영역 도착 → DOCKING 정렬 중 → DOCKED 작업 위치 정렬. STOPPING 정지 요청 중, STOPPED 정지 확인, FAILED 오류, ABORTED 취소. 도킹과 정지는 별도 증거다. WORK_READY는 04 전용이다.

예시 데이터는 가상 센서 프레임이다.

```json
{"navigation_id":"NAV-0001","state":"DOCKED","current_area":"EQ-02","target_area":"EQ-02","base_stopped":true,"docking_confirmed":true,"stop_confirmation_method":"SIMULATED","motion_command":"STOP","motion_epoch":4,"execution_mode":"SIMULATION","updated_at":120.25,"error":null}
```

- updated_at은 같은 호스트 monotonic 초로 실제 측정 시 갱신한다. 기본 TTL 0.5초, 0.1초 주기 권장. 오래된 값의 재발행 금지. 측정 무효 시 즉시 확인 플래그를 내린다.
- motion_epoch는 음이 아닌 정수다. 새 이동 명령, 움직임, 정지·도킹 조건 상실, 측정 공백 때마다 증가한다. 두 번의 조회 사이에 복구되어도 증가분을 유지한다. 정상 heartbeat는 그대로 둔다.
- motion_command는 STOP 또는 MOVE다. 실제 검증된 속도 피드백은 VELOCITY_SENSOR, 미검증은 UNVERIFIED다. SIMULATED는 시뮬레이션 전용이다. 센서가 없으면 REAL 허가 금지. 대체 방식은 별도 검증과 계약 변경이 필요하다.
- error는 정상 None 또는 {"code":"CAMERA_LOST","message":"frame timeout"} 형태다. DOCK_FAILED, WATCHDOG_TIMEOUT 등 원인을 보존한다.
- 공통 FRONT 프로필을 두 목적지에 사용한다. 목표 거리, 허용치, 높이, 좌우·접촉 오프셋, 창 크기와 HOME은 실측 대기다. 04가 현재 작업·요청·목표, 연속 정지 및 도킹 1초, 최신성, 오류, 팔 준비, 보정, 단일 제어권과 모드를 확인한다.

루트에서 python3.12 -B -m unittest discover -s tests/integration -v 및 python3.12 -B -m simulator.scenario_runner 실행. 05 자체 테스트에서 Mock 대신 비구동 worker를 연결해 I01~I18의 접수 지연, STOP 우선 처리와 폐기된 ID를 재검증한다. 실제 구동 승인은 별도다.
