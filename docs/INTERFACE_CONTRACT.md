# CR-04-001 · 도킹과 작업 허가

2026-12-20 Agent 04 구현 기준. [03 전달서](interfaces/AGENT_03_ARM_INTERFACE_UPDATE.md)와 [05 전달서](interfaces/AGENT_05_NAVIGATION_INTERFACE_UPDATE.md)를 함께 적용한다. 신규 세부 필드는 양측 리뷰 대기다.

## 도킹 및 실측

EQ-01 E201 RESET과 EQ-02 E202 CLEAN은 목적지는 다르지만 FRONT 진입, 전면 기준면, 중심선, 목표 거리, 정차 기준과 알고리즘을 공유한다. 중심 높이도 가능한 한 맞춘다. 공통 도킹은 설계 목표로 두고 팔 접촉 시험 후 확정한다. common/config.example.json의 docking.shared_profile=false이면 각 equipment[id].docking에 calibrated, approach_direction, target_distance_cm, tolerance 전체를 넣는다. 누락 시 REAL 자동 진입 금지. 안정화 시간은 공통이다.

거리 단위 cm, 각도 deg. 아래 부호는 05와 대조할 통합 기준안이다.

| 값 | 측정 기준 |
|---|---|
| target_distance_cm | AGV 본체 앞면에서 설비 전면 기준면까지 수평 거리 |
| target_height_cm | 바닥에서 RESET 버튼 중심 또는 검사창 중심까지 수직 거리 |
| target_lateral_offset_cm | 설비 중심선 기준, 진입하며 설비를 바라볼 때 왼쪽 양수 |
| contact_offset_cm | 기준면에서 실제 접촉면까지 AGV 쪽 돌출이 양수, 안쪽이 음수. 접촉 거리 = 목표 거리 − 돌출량 |
| longitudinal_cm | 실제 정차 거리 − 목표 거리. 멀면 양수 |
| lateral_cm | 목표 중심선 기준 AGV 중심선이 왼쪽이면 양수 |
| yaw_deg | 위에서 본 실제 방향 − 목표 방향. 반시계 양수, [-180,180) 정규화 |

05는 세 오차의 절댓값이 각각 양수 허용치 이내이고 목표 ID가 일치할 때만 도킹을 확인한다. 좌표 변환은 05 입력 경계에서 한 번 수행한다. 영상 픽셀의 오른쪽 증가 방향을 그대로 쓰지 않는다.

## 작업 허가

1. 단일 TaskExecutor가 연결된 상태에서 검증된 현재 명령만 받는다. task_id, equipment_id, error_code, cmd_string, execution_mode 필수. arg_string이 있으면 목표와 일치한다. 로컬 모드가 기준이다. REAL은 팔 HOME 4축, 보정 플래그, 목표별 실측값과 도킹 허용치가 모두 필요하다. 수치 존재 검사는 기구 한계 검증을 대신하지 않는다.
2. 이동 전 최신 arm_safe=true, busy=false, 베이스 정지 확인 후 NAV 소유권을 확보한다. 접수된 task_id와 새 navigation_id를 한 쌍으로 유지한다. 진행 중 재배정 금지.
3. 현재 요청과 목표가 일치하고 current_area도 일치해야 한다. DOCKED 또는 도킹을 유지한 STOPPED, docking_confirmed=true, base_stopped=true, motion_command=STOP, 모드별 유효 피드백이 모두 필요하다. 오류, 수동 주행, 연결 단절, 중단은 허가하지 않는다.
4. 04가 time.monotonic으로 최초 관측부터 최신 측정까지 settle_time_sec 이상 확인한다. 기본 1.0초. 같은 스냅샷 재조회는 시간을 늘리지 않는다. 이동 세대 변경이나 조건 이탈은 다시 측정한다. 오래된 신호, 갱신 공백, 역순 시각, 오류는 작업을 실패 처리한다.
5. 최신 팔 ready와 안전 자세를 확인하고 동일 lock 안에서 NAV에서 ARM으로 넘긴 후 WORK_READY를 발행 가능한 상태로 만든다. 다음 tick에서 재검사 후 start한다. 작업 중에는 arm_safe 대신 현재 작업 ID와 busy, 오류를 감시한다. 새 이동 요청은 거부하고 중단한다.
6. 팔 SUCCESS와 이동 안전 자세가 함께 확인되면 VERIFYING으로 간다. 중앙이 해당 작업 이후의 최신 유효 설비 NORMAL을 검증한 결과만 verified(task_id, equipment_id, recovered)에 전달한다. 성공 시 COMPLETED 후 IDLE로 해제한다. 복구 실패나 검증 기한 초과는 UNRESOLVED다.

[상태 매핑](MQTT_PROTOCOL.md) · [실행 구조](ARCHITECTURE.md) · [검증 현황](agents/INTEGRATION_STATUS.md)
