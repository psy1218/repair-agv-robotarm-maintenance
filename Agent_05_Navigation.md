# Agent 05 — AI 자율주행 및 도킹 (정인)
AGENTS.md를 읽어라. 기존 https://github.com/Ha-coding-user/RE-PAIR---AGV-Autonomous-Driving-PJT 를 인수하고 https://github.com/waveshare/JETANK 및 SSAFY PJT13~16을 참고한다. 처음부터 재작성 금지. 기준 커밋과 실제 테스트 여부 기록.

## N0 환경/기존 코드
README, run.py, jetank/README.md, autonomous_app.py, motor_controller.py, 모델/설정/테스트 분석. 기존 Python 3.6.9/JetPack4.5/TensorRT7.1.3은 이전 분석 기준이며 재확인. 엔진 파일 별도 확보, PC 의존성 일괄 설치 금지. API 키 발견 시 노출 없이 교체 요청. PC 테스트 14개 통과 이력은 실물 주행 증거 아님.

## N1~N3 AI 및 주행 검증
Camera→Floor Segmentation→BEV→Costmap→A*→Pure Pursuit→Motor, 기존 VO/Global Map 유지 검토. 실제 카메라 추론, 조명/색상/장애물 확인. 기존 START_BLOCKED 문제 재현 후 카메라 높이/기울기/기준점/실제 거리/AGV 폭/Inflation 재보정. 안전 여유를 경로 생성 목적으로 임의 축소 금지. run.py --help, --check, --live는 실제 인자 확인 후 dry run. 종료 코드 0을 ARRIVED로 해석 금지. 실제 구동 전 트랙을 띄워 방향/정지/Watchdog 확인, 현장 승인 및 물리 전원 차단 확보. 기존 모터 코드 후진/제자리 회전 제약 확인. 실제 주행은 제한된 안전 공간에서 검증.

## N4~N6 목적지
HSV Working Area HOME/EQ-01/EQ-02. 색상은 초록/빨강/파랑 후보, 실제 조명 및 AI 바닥 인식 충돌 확인 후 확정. ROI, contour, 면적, 연속 프레임, 중복 억제, 빨강 hue wrap. 캘리브레이션 도구 및 설정 저장. 지정 목적지와 일치할 때만 정차, 중간 영역 무시. 실제 맵의 목표 좌표와 경로 설정. 픽셀/BEV/grid/local/global 좌표 및 단위 문서화. VO 불안정 시 고정 맵 기반 단순화 검토, AI 주행 유지.

## N7 도킹
ARRIVED≠DOCKED≠WORK_READY. 소윤에게 팔 작업 거리/높이/좌우/전후/각도 허용 오차 요청. 고정 접근 방향, 저속, 정차 마커, 물리 가이드 우선. 필요 시 영상 중심 보정 또는 ArUco(카메라 보정 필요). 실제 정차 오차 반복 측정. 도킹 실패/불확실 시 작업 금지. 수동 도킹은 명시적 대체 수단.

## N8 인터페이스
NavigationService.initialize(), navigate_to(equipment_id), stop(), get_current_area(), is_stopped(), is_docked(), get_status(), abort() 초기 제안. Agent 04 계약 우선. 내부 상태 IDLE/NAVIGATING/ARRIVED/DOCKING/DOCKED/STOPPED/FAILED/ABORTED. 목표/현재 영역, base_stopped, docking_confirmed, error 반환. STOP 및 취소 비동기 대응. Agent 04가 navigation_adapter.py와 WORK_READY 소유. MQTT 중복 구현 금지. 카메라 단일 입력 공유, AI 추론 중 STOP 처리, 모델 사전 로딩, 오래된 프레임 폐기. 수동 FORWARD/BACKWARD/LEFT/RIGHT/STOP 지원 여부 실측 및 명령 만료. 팔 작업 중 이동 금지.

## 파일
agv/autonomous_driving/ (기존 코드, navigation_service.py, working_area.py, destination_manager.py, docking.py, motor_safety.py, camera_service.py, config 예제), tools/calibrate_bev.py, tools/calibrate_hsv.py, tools/test_motor.py, tools/calibrate_docking.py, tests/navigation/, scripts/run_navigation.sh, docs/agents/NAVIGATION*.md, DOCKING_GUIDE.md. 기존 구조 우선, 불필요한 이동 금지. 타 담당 파일 수정 금지.

## 테스트 및 완료
환경/카메라/AI/BEV/경로/모터/Watchdog/실제 AI 주행/HSV 3종/중간 영역 무시/목적지/도킹 반복/STOP/잘못된 ID/WORK_READY 연동/수동자동/전체 두 목적지. 추론 시간과 전체 루프 시간 구분, 도킹 오차 및 성공률 실측(5회 목표). 실제 주행 불가 시 수동 대체는 통합용이며 AI 요구 충족으로 보고 금지. PJT13 Road Following 요구와 기존 segmentation 방식 적합성 확인. 선택 F1504 온디바이스 AI 목적지 결정은 중앙 결정론적 배정과 구분.

## 일정
20일 환경/AI/BEV/모터, 21일 실제 AI 주행/HSV/목적지, 22일 도킹/통합, 23일 검증/제출. P0 실제 주행 및 도킹, P1 HOME 복귀/영상 공유, P2 고급 경로 재계획. 실측과 기존 코드 검증은 공통 계약 확정 전 병렬 진행 가능.
