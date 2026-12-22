# Agent 03 전달서 · CR-04-001

담당 변경 요청 범위는 agv/arm_controller.py, agv/tasks/, tests/arm/이다. 기존 initialize, home, move_to_pose, 그리퍼 API는 유지하고 아래 포트를 자체 어댑터로 제공한다. [공통 계약](../INTERFACE_CONTRACT.md)의 좌표와 허가 절차를 적용한다.

## 팔 포트

- get_status()는 하나의 최신 측정 사본을 즉시 반환한다. updated_at은 동일 호스트 monotonic 초, execution_mode는 로컬 REAL 또는 SIMULATION, error는 정상 시 None, 실패 시 {code, message}다. 기본 TTL 0.5초보다 자주 갱신한다. 조회 시각으로 대체하지 않는다.
- arm_safe는 검증된 이동 안전 자세와 동작 종료가 확인된 경우에만 True다. 통신 단절, 자세 미확인, 명령 발행 직후에는 False다. busy는 동작 중, ready는 초기화와 작업 시작 준비가 모두 확인된 상태다.
- start(task)는 04의 WORK_READY 재검사 직후 ARM 소유권 안에서만 호출된다. 즉시 bool로 접수 여부를 반환한다. task_id를 보관하고 EQ-01/E201/RESET 또는 EQ-02/E202/CLEAN만 허용한다. 접수 즉시 busy=True, ready=False, result=None으로 원자 갱신한다. 비동기 작업에서 실제 완료와 안전 자세 확인 후 같은 task_id, result=SUCCESS, busy=False, arm_safe=True를 함께 반환한다. 실패는 result=FAILED와 error를 남긴다.
- abort()는 반복 호출 가능하며 즉시 중단을 요청하고 bool 접수 결과를 준다. 모든 동작 단계에서 중단을 확인한다. 무조건 HOME으로 복귀하지 않는다. 중단 뒤 안전을 확인하기 전 arm_safe를 올리지 않는다. 포트 안에서 04의 lock이나 작업 완료를 기다리지 않는다.
- 03은 독자 허가, 베이스 구동, MQTT 발행을 하지 않는다. 04가 목표·정지·도킹·안정화·보정·모드·팔 준비를 확인한다. 작업 중 도킹 이탈, 이동 요청, 연결 장애, STOP/ABORT 시 중단하고 잠금을 유지한다.

## 실측 인계 양식

| 항목 | 기록값 |
|---|---|
| 장치, 측정자, 날짜, 실측 자세 사진 | 미확정 |
| HOME 자세 설명과 검증한 이동 안전 자세 | 미확정 |
| home_pose의 base, shoulder, elbow, gripper 원시 위치와 실제 ID 매핑 | 각각 null |
| 본체 앞면 작업 거리, 앞뒤·좌우 허용 오차(cm), yaw 허용 오차(deg) | 각각 null |
| EQ-01 버튼 중심 높이, 좌우 위치, 접촉면 돌출(cm), 작동 힘 | 각각 null |
| EQ-02 창 중심 높이, 좌우 위치, 접촉면 돌출, 폭, 높이(cm) | 각각 null |
| 반복 시험 횟수, 실패, 충돌 여유, 공통 도킹 가능 여부 | NOT_TESTED |

보정 전 arm.home_pose=null과 calibrated=false를 유지한다. 수치 0도 실제 측정한 경우만 기록한다. 반복 시험과 현장 검토 후 로컬 설정에 반영한다. Mock 검증은 루트에서 python3.12 -B -m unittest discover -s tests/integration -v 로 실행한다. 특히 I11, I12, I17, I18을 확인한다.
