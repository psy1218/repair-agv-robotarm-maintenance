# 병렬 개발 착수

루트 AGENTS.md, FILE_OWNERSHIP.md, 담당 Agent 파일, [공통 계약](../INTERFACE_CONTRACT.md), [MQTT](../MQTT_PROTOCOL.md)를 읽는다. git status -sb와 git branch --show-current로 작업 위치를 확인한다.

| 창 | 브랜치 | 수정 범위 및 시작점 |
|---|---|---|
| REPAIR | feature/integration | 04 공통 계약, 통합 실행기, simulator, tests/integration, 공통 문서와 루트 설정 |
| repair-central | feature/central | 01 central/, tests/central/. simulator/equipment.py와 tests/integration/test_wire.py의 예제로 구독·배정 검증 |
| repair-equipment | feature/equipment | 02 equipment/, tests/equipment/. 센서 상태 전이 기준 common/interfaces.py와 JSON 스키마 참조 |
| repair-arm | feature/arm | 03 FILE_OWNERSHIP의 팔 전용 경로만. [03 전달서](../interfaces/AGENT_03_ARM_INTERFACE_UPDATE.md) 및 common.interfaces.ArmController의 3개 메서드 구현 |

담당 디렉터리는 첫 구현 시 각자 만든다. 공통 파일 변경은 CR 번호, 사유, 전후 계약, 영향, 호환성, 테스트와 승인 기록을 04에 전달한다. 통합은 소유자 리뷰 후 04가 진행한다. 로컬 비밀 설정은 커밋하지 않는다. 원격 push와 실기 구동은 별도 승인 대상이다.

## 통합 경계

TaskExecutor(config, nav, arm, clock)는 연결 확인 set_connected(True) 이후 검증한 작업을 dispatch(task)로 접수하며 bool을 반환한다. tick()은 상태 문자열을 반환한다. manual_move(submit, duration)는 만료되는 비동기 제출 콜백을 받는다. stop(), abort(), set_connected(False)는 작업을 중단한다. verified(task_id, equipment_id, recovered)는 중앙 판정만 받는다. 인터페이스의 start와 abort는 팔 포트에 있고 HOME, 그리퍼와 개별 자세 제어는 03 내부에 둔다.

## 로컬 검증

Python 3.12 표준 라이브러리만 사용한다. broker 없이 SIMULATION으로 실행한다.

```powershell
python3.12 -B -m unittest discover -s tests/integration -v
python3.12 -B -m simulator.scenario_runner
```

기준은 NAV-I01~18, 부가 10건, MQTT·설비 4건이다. 실측 전 HARDWARE_NOT_TESTED를 유지한다.
