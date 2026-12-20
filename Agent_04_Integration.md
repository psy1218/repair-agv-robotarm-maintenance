# Agent 04 — 공통 계약 및 통합 (소윤)
AGENTS.md를 읽고 가장 먼저 공통 계약을 확정하라. 다른 에이전트의 구현을 대신 수정하지 말고 변경 요청으로 조정한다.

## 1. 계약 동결
common/protocol.py, common/config.example.json, docs/INTERFACE_CONTRACT.md, docs/MQTT_PROTOCOL.md 작성. MQTT topic/QoS/retain, JSON 필수 필드, enum, timestamp/만료, ACK, 중복, 재연결, 오류 코드, 교육용 commandData/sensingData 매핑을 명시. 기존 계약이 있으면 호환성 우선. 예제 메시지 및 스키마 테스트 제공. Agent 01/02/03/05 리뷰 후 기준 커밋 공유.

## 2. AGV 통합
agv/main.py, mqtt_client.py, state_machine.py, task_executor.py, navigation_adapter.py 담당. MQTT 수신은 큐로 넘기고 STOP은 우선 처리. 작업 하나만 실행. task_id 중복 및 만료 검사. 명령 수신→ACK→navigate_to→목표 일치/도킹/정지 확인→WORK_READY→RESET/CLEAN→동작 결과→중앙 검증. 중앙과 AGV 상태 소유권 분리. 팔 안전 자세 확인 전 이동 금지. 실패/중단 시 모터와 팔 안전 처리, 불확실하면 자동 재시작 금지.

## 3. 인터페이스 초기 제안
NavigationService.initialize(), navigate_to(equipment_id), stop(), get_current_area(), is_stopped(), is_docked(), get_status(), abort(). ArmController.initialize(), home(), move_to_pose(), abort(), get_status(). TaskExecutor가 작업별 모듈 호출. 블로킹/비동기, 반환값, timeout, 취소, 오류, 스레드 안전성 명문화. Python 3.6 호환. 단일 카메라/모터/시리얼 소유권 합의. 실제 정지 확인 수단이 없으면 한계 기록 및 현장 확인 요구.

## 4. 통합 테스트
simulator/에 ESP32 및 AGV mock 작성. 실제 장치와 동시에 같은 ID 사용 금지. tests/integration/에 두 고장, 큐, 중복, 잘못된 목적지, 도킹 실패, STOP, 센서 미복구, 연결 단절, 재부팅, 수동/자동 충돌, 오래된 retain, 명령 만료, 팔 작업 중 이동 거부 테스트. 실제 장치 없이 CI에서 실행 가능하게 한다.

## 5. 실물 통합 순서
Pi5 broker→ESP32 상태→AGV MQTT→수동 정지 검증→팔 단독→주행 단독→도킹→E202 전체→E201 전체→동시 고장. 각 단계 실패 시 다음 단계 진행 금지. 모의/수동 대체는 명확히 표시. 실제 하드웨어 구동은 현장 승인 필요.

## 6. 저장소 관리
기존 자율주행 저장소의 Git 이력 보존 방식 합의 후 통합. feature 브랜치별 리뷰, 충돌 시 소유자에게 요청. 공통 변경은 버전 및 migration 기록. 비밀키/대형 엔진 파일 배포 방식 분리. 다른 브랜치 강제 덮어쓰기 금지.

## 전달물
공통 계약, AGV 실행기, adapter, mock, 통합 테스트, 실행 스크립트, README, 교육 요구사항 추적표, 테스트 보고서 및 시연 체크리스트. P0 계약/안전/실제 E202 및 E201 사이클, P1 이력/추가 시연. 실제 측정과 미검증 항목 구분.
