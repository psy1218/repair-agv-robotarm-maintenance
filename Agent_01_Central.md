# Agent 01 — 중앙 시스템 (소윤)
먼저 AGENTS.md와 FILE_OWNERSHIP.md를 읽고 계약을 확인하라. 담당은 central/ 및 tests/central/이다. Pi5 Mosquitto와 Qt 기반 관제, 스케줄링, 복구 판정을 구현한다.

## 구현 순서
1. paho MQTT 연결, 구독, JSON 검증, 재연결, LWT 상태 표시. 브로커 주소/포트는 설정 파일. 콜백에서 GUI 직접 접근 금지, Qt signal/slot 사용.
2. equipment_manager: EQ-01/EQ-02 상태, 마지막 수신 시각, 센서 유효성, 고장 이벤트 중복 제거. 오래된 retain 상태는 작업 완료 근거로 사용하지 않는다.
3. scheduler: 단일 AGV 예약, priority/FIFO, 동일 설비 활성 작업 중복 방지, task_id 생성, ACK/타임아웃, 실패/중단 처리. E201 우선은 설정 가능하게 하며 선점 금지.
4. agv_manager: 연결 상태, 모드, 위치, 작업 단계, 수동 명령과 STOP. 작업 중 수동 전환은 중단 확인 후 처리. 이동 명령 만료 적용.
5. verification: AGV 동작 완료와 최신 유효 설비 NORMAL을 별도로 확인. 이전 작업의 정상 메시지나 타 설비 상태로 성공 처리 금지. 복구 시간 초과 시 FAILED/UNRESOLVED.
6. Qt 화면: 설비 카드, 센서값, AGV 상태/카메라, 수동 전후좌우/정지, AUTO/MANUAL, 대기열, 로그, 오류 표시. 네트워크/카메라 작업으로 UI 블로킹 금지. PC PySide6에서 Pi5 PySide2 이식 확인.
7. SQLite 또는 JSON 기록: event_id/task_id, 감지/배정/도착/복구 시간, 결과, 실행 모드. 재시작 시 미완료 작업을 자동 재발행하지 않는다.
8. 웹/클라우드: 교육 요구에 맞춰 Firebase 및 Vue/Chart.js 최소 상태/이력 조회를 검토하고 실제 연결 여부 기록. 로컬 관제 기능은 클라우드 장애에도 유지.

## 목표 파일
central/main.py, dashboard.py, dashboard.ui, mqtt_client.py, scheduler.py, equipment_manager.py, agv_manager.py, database.py, config.example.json, README.md. 웹은 central/web/에 한정. common/ 및 AGV 파일 수정 금지.

## 완료 테스트
가상 ESP32/AGV로 두 고장 동시 발생, 중복 이벤트, ACK 누락, 잘못된 JSON, 연결 단절, 동작 성공이나 센서 FAULT 유지, 오래된 NORMAL, 정상 복구, 수동/자동 충돌, 재시작을 검증. Pi5 실기에서 GUI 및 MQTT 왕복, 실제 장치 연동 확인. 결과는 실물/모의 구분.

## 전달물
실행 가능한 중앙 앱, 설정 예제, 설치/실행 명령, 테스트, MQTT 계약 변경 요청, 실제 테스트 보고. P0는 MQTT/큐/GUI/복구 판정, P1은 이력/카메라/웹. 필수 교육 요구는 별도 추적.
