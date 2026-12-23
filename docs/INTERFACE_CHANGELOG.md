# CR-04-003 · 2026-12-23 · 팔 수동 명령과 AGV 위치

- 이유: 관제 LCD에서 팔과 그리퍼를 수동으로 움직이고, AGV가 계산한 현재 위치를 맵에 표시한다.
- 기존: manual cmd_string은 FORWARD/BACKWARD/LEFT/RIGHT만 허용. telemetry.sensor_data는 내용이 정해지지 않은 객체.
- 신규: manual cmd_string에 ARM_LEFT/RIGHT/UP/DOWN/FORWARD/BACKWARD, GRIP_OPEN/CLOSE, ARM_HOME을 추가한다. telemetry.sensor_data의 선택 필드로 x_cm, y_cm, heading_deg, arm_deg를 정한다. 의미는 [MQTT 계약](MQTT_PROTOCOL.md)을 따른다.
- 영향: common/messages.schema.json, 중앙 scheduler·touch·mock_peer, AGV 수신부(미구현). 토픽, QoS, retain, 필수 필드는 그대로다.
- 호환성: 기존 메시지는 모두 유효하다. 구형 스키마를 쓰는 AGV는 새 명령을 거절하므로 팔이 움직이지 않는다.
- 승인: 2026-12-23 사용자 승인(팔 수동 명령). 위치 형식은 정인 님이 전달한 기준이다. 03·05 구현 리뷰는 대기.
- 시험: tests/integration/test_wire.py, tests/central/. 실제 팔은 HARDWARE_NOT_TESTED이며 REAL 구동 차단을 유지한다.

# CR-04-001 · 2026-12-20

## 후속 CR-04-002 · 병렬 개발 기준

사용자의 공통 기반 구축 요청으로 기존 7개 토픽은 유지하고 초기 예제에서 미정이던 필수 필드와 command 변형, status.ack, VERIFY를 정의했다. 구형 축약 예제는 그대로 전송할 수 없다. common/messages.schema.json 및 common/mqtt.py에 맞춰 01·02가 송수신을 구현하고 04가 브로커 연동 전에 리뷰한다. 03의 최소 실행 포트는 common/interfaces.py에 있다. tests/integration/test_wire.py와 test_navigation.py로 회귀 검증한다.

## 기존 CR-04-001 기록

- 이유는 도착, 정렬, 정지 및 작업 허가가 혼동되는 상황을 막고 이전 요청의 도킹 상태를 거부하기 위해서다.
- 기존 Agent 04·05 제안은 동기 여부, 시각, 반환값이 미정이고 STOPPING이 없었다. 03은 WORK_READY 확인 후 동작하는 구조였다.
- 사용자 협의로 공통 도킹 목표, 기본 1초 안정화, 비동기 접수, 04 단독 허가를 적용했다. 상세 스키마는 [계약](INTERFACE_CONTRACT.md)과 [03](interfaces/AGENT_03_ARM_INTERFACE_UPDATE.md), [05](interfaces/AGENT_05_NAVIGATION_INTERFACE_UPDATE.md) 전달서를 따른다.
- 영향은 common/, agv/의 04 소유 파일, simulator/, tests/integration/, docs/, AGENTS.md다. 03·05 구현 변경은 요청만 남겼다. 외부 MQTT v1은 유지한다. 기존 동기 반환이나 신선도·모드·세대가 없는 상태는 변환 없이 사용할 수 없다.
- 승인 기록은 2026-12-20 사용자 구현 지시다. 신규 세부 필드, 좌표 부호, 정지 증거와 구동부 호환성은 03·05 리뷰 대기다. 중앙 검증 연동은 01 검토가 필요하다.
- 회귀 검증은 NAV-I01~I18과 추가 경계 테스트를 사용한다. [검증 현황](agents/INTEGRATION_STATUS.md) 참조.
