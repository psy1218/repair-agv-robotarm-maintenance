# Agent 03 — 로봇팔 (소윤)
AGENTS.md 및 공통 계약을 읽어라. JETANK 공식 https://github.com/waveshare/JETANK 의 SCSCtrl 코드 재사용. 실제 2지 그리퍼와 관절 한계를 기준으로 구현한다. 독립 손목 회전축이 있다고 가정하지 않는다.

## 하드웨어 우선 작업
1. 베이스/어깨/팔꿈치/그리퍼 ID 및 카메라 틸트 구분. 기존 코드 기준 ID1~4 팔, ID5 카메라. 실제 장치 확인.
2. 저속으로 안전 관절 범위, 그리퍼 개폐 폭, 작업 가능 거리/높이, 충돌 범위 실측. 설비 제작 전에 정인에게 도킹 거리 및 전후/좌우/각도 허용 오차 전달.
3. 검사창은 초기 60×60mm 후보(실측 후 확정), 수직 PET 표면, 마이크로파이버+탄성 스펀지, 실제 그리퍼에 맞춘 좁은 손잡이, 단순 U형 거치대. 먼저 사전 장착 도구로 청소 검증 후 자동 파지/반납.
4. RESET 버튼은 안전한 모형 설비에 설치. 누르는 방향/거리/힘 실측. 청소 도구 또는 별도 팁 사용은 충돌 검증 후 결정.

## 공식 API 주의
TTLServo.servoAngleCtrl, syncCtrl, infoSingleGet, xyInput, xyInputSmooth, servoStop 확인. xyInput은 ID2/3 평면 IK이며 손목 자세나 직선 궤적 보장 없음. 명령 발행과 동작 완료 구분. infoSingleGet 통신 오류 검사 보완. servoStop은 안전 인증 비상정지가 아님. TTLServo import 시 시리얼 열 수 있으므로 mock 테스트에서 하드웨어 import 분리. servoInt 초기화 루프 무작정 실행 금지.

## 구현
arm_controller.py: initialize, home, move_to_pose, open_gripper, close_gripper, abort, get_status. 실제 시그니처는 Agent 04 계약. pose_manager.py: 관절별 실측 포즈, 속도 제한, 범위 검증, 완료 타임아웃. drivers/arm/에 하드웨어/모의 드라이버 분리. vendor/SCSCtrl/ 원본과 라이선스 보존.
- E201 reset_task: WORK_READY 확인→접근→버튼 누름→후퇴→안전 자세→동작 결과. 센서 복구 최종 판정은 중앙.
- E202 cleaning_task: WORK_READY 확인→도구 준비/파지→접근→탄성 접촉→검증된 경로로 닦기→이탈→도구 반납(가능 시)→안전 자세→결과. 과도한 힘 금지, 충돌/파지 실패 시 중단. 센서 기반 힘 제어가 없으면 있다고 주장하지 않는다.
- 모든 단계에서 abort 확인. 실패 후 무조건 HOME 이동하지 말고 충돌 위험 판단. 베이스 이동 제어 금지. 작업 중 MQTT 직접 발행 금지.

## 파일
agv/arm_controller.py, agv/pose_manager.py, agv/drivers/arm/, agv/vendor/SCSCtrl/, agv/tasks/reset_task.py, agv/tasks/cleaning_task.py, hardware/, tests/arm/, docs/agents/ARM_CALIBRATION.md. 타 담당 파일 수정 금지.

## 검증
mock 순서/중단/잘못된 포즈/타임아웃/WORK_READY 거부, 실물 단일 관절→안전 포즈→공중 궤적→버튼→청소→반복. 실제 도킹 오차 범위에서 반복 가능 여부 확인. 5회 목표, 실패 포함 기록. 실물 테스트 없이 성공률 작성 금지.

## 전달물
실측 포즈 파일, 설비/도구 치수, 도킹 기준, 실행 코드, 테스트, 영상 및 한계. P0 실제 청소 및 RESET, P1 자동 도구 파지/반납. E202를 우선 확보.
