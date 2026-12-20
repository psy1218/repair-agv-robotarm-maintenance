# Agent 02 — ESP32 설비 (소윤)
AGENTS.md를 먼저 읽어라. equipment/ 및 tests/equipment/만 수정. Arduino C++ 기반 두 설비 상태 및 실제 복구 감지 구현. 핀과 센서 종류는 실물 확인 전 확정 금지.

## E201 EQ-01
저전압 모형 보호 정지. 고장 유발 버튼과 RESET 버튼 구분, 디바운스, 상태 LED. FAULT 상태에서 안전 조건 충족 시 RESET 물리 입력으로 NORMAL 전환. 실제 안전장치 우회 금지. MQTT 명령만으로 물리 RESET 성공을 꾸미지 않는다. 고장 이벤트는 상태 전이 시 한 번 생성, 재전송은 동일 event_id 유지.

## E202 EQ-02
검사창 PET/아크릴, 교체 가능한 PET 필름, LED+광센서 우선 검토. 광학 배치 및 ADC 방향 실측. 깨끗한 기준 Iclean과 현재 Icurrent로 상대 광량 감소율 계산(ADC를 실제 광량 방향으로 변환한 후). 기준 0/포화/센서 단선은 invalid. 오염/복구 임계값 분리, 연속 샘플 및 히스테리시스 적용. 광센서가 전체 창 오염을 대표하지 않을 수 있으므로 검출 위치와 한계 기록. 임계값은 실측으로 결정. 버튼 기반 대체는 SIMULATION으로 명시.

## 구현 순서
1. 보드 모델, 핀맵, 전압, 센서, 전원 확인. ESP32 ADC 입력 허용 전압 및 Wi-Fi와 ADC 채널 제약 확인.
2. E201 버튼/LED 상태 머신 단독 테스트.
3. E202 원시 ADC 로그, 깨끗함/오염/청소 후 데이터 수집, 필터 및 임계값 설정.
4. Wi-Fi/MQTT 비차단 재연결, 상태 heartbeat, FAULT 이벤트, 센서 유효성, boot_id/sequence, timestamp. 재연결 시 현재 상태 재발행, 고장 이벤트 중복 정책 준수.
5. 중앙과 실제 MQTT 연동, 물리 RESET/청소 후 NORMAL 검증.

## 파일
 equipment/equipment_e201/equipment_e201.ino, equipment/equipment_e202/equipment_e202.ino, equipment/config.example.h, equipment/README.md, equipment/calibration/, tests/equipment/. 보드 하나로 두 논리 설비 구현 시 구조 변경을 Agent 04와 합의. Wi-Fi 비밀번호 커밋 금지.

## 테스트
버튼 바운스, 반복 RESET, 정상 중 RESET, 센서 포화/단선, 조명 변화, 임계값 근처 진동, 재부팅, Wi-Fi 단절, MQTT 중복, 실제 청소 전후. 원시값/필터값/상태/시간 기록. 센서 오류를 NORMAL로 처리 금지.

## 전달물
배선표, 실측 핀맵, 펌웨어, 보정 절차, 실제 측정 CSV, 실행 방법, 테스트 결과. Agent 03에 버튼 위치/작동 힘 및 검사창 작업 영역 전달.
