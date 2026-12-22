# PC 연동 검토 및 Agent 04 인계

중앙 4146dbe 이후 작업 트리 · 설비 9d3150d · 공통 및 AGV 680b694. SIMULATION 전용. HARDWARE_NOT_TESTED.

## 검증 범위

- 영상 추가 후 PC에서 중앙 48건(영상 13건 포함)과 공통 32건 통과. 초기 저장 영상 테스트 1건은 Windows monotonic의 15.625 ms 분해능으로 실패했고 재생 시계를 perf_counter로 바꾼 후 통과했다. 실제 카메라 시계 검증은 남아 있다. Qt offscreen 약 15초 시연에서 합성 0% NORMAL → 20% FAULT → TOOL INVALID → 20% FAULT → 6.25% FAULT → 0% NORMAL, DB 이벤트 0건을 확인했다. central/build/pi5-camera-preview.tar를 별도 폴더에서 풀고 PC로 합성 PNG 12장을 재생했다. 실물, 브로커 및 Pi 성능을 검증한 결과가 아니다.
- 영상 추가 전 기존 연동 보강과 PC Mock, 웹, Pi 배포 준비를 포함한 12개 파일에서 중앙 35건과 공통 32건이 통과했다. 18건과 30건도 이전 중앙 결과이며 합산하지 않는다.
- PC에서 Qt offscreen 버튼, 동시 고장, 센서 만료, ACK 누락, 복구 실패, 수동 이동과 STOP, 로컬 HTTP GET 및 POST 차단을 시험했다. 실제 Qt 타이머와 127.0.0.1:8765/status.json을 함께 사용해 EQ-01 NAVIGATING 및 EQ-02 대기를 확인했다. 웹 브라우저 렌더링 및 Pi 실기 검증은 남아 있다.
- central/build/pi5-preview.tar는 작업 트리에서 생성한 로컬 산출물이다. 별도 폴더에서 PC 가상환경으로 central.main --help, 웹 모듈 로딩과 구독 목록 7개를 확인했다. Git 추적 대상이 아니므로 다른 PC에서는 PI5.md의 명령으로 다시 만든다.

- 기존 기록을 활용했다. 중앙 18건, 공통 32건, EQ-01/02 시나리오, aMQTT와 paho의 TCP loopback이 통과했다. TCP 범위는 SUBACK → online/IDLE → E202 → CLEAN QoS 1까지다. 새 코드의 TCP 종단 간 검증과 Pi Mosquitto 시험은 포함하지 않는다.
- 이번에는 Agent 02의 깨끗한 worktree에서 tests/equipment/mock.cpp를 Zig 0.14.1로 빌드했다. 출력 10행을 줄바꿈만 LF로 맞춰 tests/central/equipment-9d3150d.jsonl에 보관했다. 외부 브랜치나 컴파일러 없이 중앙 테스트에서 재생한다. 실제 Repair.h는 publishReal=false일 때 MQTT 발행을 시작하지 않으며 활성화 시 REAL로 발행한다. 이 자료는 C++ 호스트 Mock이다.
- 초기 추가 테스트에서 이전 IDLE 재수신, result 선착, VERIFY 후 무응답 3건이 실패했고 상태 출처 조회 메서드가 없어 오류 1건이 발생했다. 수정 후 중앙 30건이 통과했다. 명령은 `central/.venv/Scripts/python.exe -B -m unittest discover -s tests/central -v`이다.

## 중앙 동작과 제약

| 경계 | 동작 |
|---|---|
| status와 fault | 같은 샘플의 두 토픽은 양쪽 순서 모두 처리한다. event_id는 SQLite로 중복 제거한다. retain 단독 수신으로 배정하지 않는다. |
| heartbeat | 설비 기본 5초, 중앙 fresh_sec 10초다. 만료 시 STALE을 표시하고 배정을 거부한다. 진행 중 대상 설비 만료 시 STOP을 요청하고 HOLD로 전환한다. 센서 무효 및 SUCCESS와 같은 초의 NORMAL은 복구 증거에서 제외한다. |
| ACK와 result | 일치하는 선착 result는 현재 작업에만 보관한다. ACK 승인 뒤 적용하고 거절 또는 만료 시 작업을 종료한다. 먼저 온 결과가 기한을 연장하지 않는다. |
| VERIFY | 중앙 COMPLETED는 센서 판정과 VERIFY 발행 접수까지다. 후속 실시간 IDLE을 기다리며 ack_sec(기본 5초) 안에 없으면 HOLD로 전환한다. 자동 재전송하지 않는다. 늦은 IDLE 후에도 운영자가 AUTO를 선택해야 한다. |
| 연결 및 중단 | 프로세스 안에서 부팅별 마지막 AGV sequence와 교체된 boot_id를 기억한다. 재연결 후 새 online과 증가한 실시간 IDLE이 필요하다. 중단 후 LOCKED는 AGV 내부 값이며 중앙에서 해제하지 않는다. |
| 잔여 제약 | IDLE에 task_id가 없고 시각은 초 단위다. 같은 초의 지연된 새 sequence나 프로세스 재시작 전 신호를 완전히 식별할 수 없다. IDLE은 VERIFY 처리 증명이 아니다. |

## CR-01-001 · Agent 04 검토 요청 · 승인 대기

- 이유. 중앙의 VERIFY 발행 성공 뒤 AGV가 명령을 처리했는지 구별해야 한다. 현행 TaskExecutor.verified는 성공 시 COMPLETED에서 즉시 IDLE로 넘어가므로 주기적 상태 발행만으로는 완료 순간을 놓칠 수 있다.
- 기존 및 제안 스키마. MQTT v1의 기존 agv_status, status.ack 및 VERIFY 필드를 유지한다. 기존 status.ack는 배정 ACK와 구분이 어려워 재사용하지 않는다. 04가 VERIFY 처리 시 원래 task_id를 보존한 COMPLETED 또는 FAILED 실시간 status를 한 번 명시적으로 발행하고, 정상 해제 뒤 task_id=null인 IDLE을 별도 발행하는 동작을 제안한다. 실패 및 중단으로 LOCKED인 경우 운영자 확인과 현장 안전 검증 후 복귀 절차를 04가 정의한다.
- 영향. agv/mqtt_client.py, AGV 실행기, docs/MQTT_PROTOCOL.md, tests/integration 및 중앙 표시와 테스트. 토픽·필드 추가 없이 구독자 호환을 유지한다. 승인 전에는 위 동작을 가정하지 않는다.
- 인수 시험. 정상 완료와 IDLE 순서, 완료 상태 유실, 중복 VERIFY, 실패 후 LOCKED, 재접속 retain, 동일 초 지연 IDLE을 대조한다. 중앙은 조작 권한을 임의로 복원하지 않는다.

## Agent 04 실제 MQTT 준비 · CR-01-001 검토 대기

- 격리 시험은 중앙과 AGV 모의 발행자가 모두 SIMULATION이어야 한다. ESP32 REAL을 중앙에 맞춰 바꾸거나 중앙 제한을 풀지 않는다. 04는 같은 브로커의 command 구독 및 만료·중복 검사, 연결 직후와 재구독 후 online 및 증가한 sequence 상태 재발행, LWT offline을 준비한다. 중앙 재시작 때 AGV가 계속 접속 중이면 retain만으로는 준비되지 않으므로 online 재발행 주기를 협의한다.
- 중앙은 status, result, availability, telemetry와 두 설비 status 및 fault의 SUBACK을 확인한다. AGV는 현재 task_id와 accepted가 있는 status.ack, 동일 ID의 단계 및 result를 발행하고 VERIFY를 verified에 전달한다. ACK와 결과 순서 역전, 응답 누락, 재접속, STOP과 LOCKED를 기록한다. 작업 중 상태 간격은 중앙 10초보다 짧아야 한다. AGV 내부 피드백 0.5초 TTL은 별도로 유지한다.
- 현장 IP, 포트, MQTT 인증·ACL·TLS 방안, UTC 원천, 클라이언트별 ID, 장치별 로그를 합의한 뒤 연결한다. 중앙 MQTT 어댑터는 현재 인증·TLS 미구현이다. 무인증 LAN 공개 금지.
- 2026-12-20 인계 문서 JETANK_MEASUREMENTS.md의 본체 19 × 19.2 × 9.5 cm, 초기 그리퍼 전방 13.5 cm 및 높이 25.5 cm는 참고 정보다. 이동 HOME, 작업 범위, 도킹 거리, 접촉면, IK 보정에 사용하지 않는다.

## CR-01-002 · E202 영상 관측과 설비 상태의 연결 · Agent 04 검토 요청

- 사유. 광센서 확보가 어려워 Pi 5의 Camera Module 3를 독립 관측 후보로 시험한다. JETANK 주행 영상과 별도다. 구현과 PC 시험 방법은 [영상 모듈](vision/README.md)에 있다. 기존 CR-01-001의 검토 상태는 변경하지 않는다.
- 현행 계약. ESP32만 EQ-02 status 및 fault를 발행한다. 중앙이 검증한 동일 설비의 작업 이후 유효 NORMAL만 복구 근거로 사용한다.
- 제안. 외부 MQTT v1 스키마, 토픽, 발행자와 QoS를 유지한다. Pi 관측을 ESP32에 전달할지와 전송 수단, 신뢰 경계는 04·02 검토 후 결정한다. 검토할 로컬 관측 항목은 촬영 원천·프레임 시각·부팅 세대·오염 면적·유효성·무효 사유·작업 가림 여부다. 현재 Observation은 내부 객체이며 전송 스키마가 아니다. 센서 무효 시 마지막 확정 설비 상태를 유지하고 sensor_valid=false로 처리하는 기존 규칙을 보존한다.
- 합의 필요. 04가 작업 전 가림 시작과 팔 철수 확인을 제공할 방법, 공백·역순·재접속·시계 변환, 교체된 기준 영상의 식별과 보정 승인 절차를 정한다. 02는 동일 event_id와 단일 상태 발행을 유지할 방안을 검토한다. ESP32가 없는 모드로 바꾸려면 별도 발행자 계약 승인이 필요하다.
- 영향과 호환성. 이번 구현은 central/vision 및 Qt 표시와 tests/central에 한정되며 기본 동작과 기존 wire 계약은 동일하다. 후속 변경 후보는 02 설비 입력, 04 작업 단계 전달 및 공통 문서다. 승인 전에는 전송·배정·VERIFY와 연결하지 않는다.
- 인수 시험. 실측 임계값 별도 검증, 조명·배경·부분 청소·도구 가림·영상 정지, 재부팅과 지연 후 무효 유지, 중복 fault 없음, SUCCESS와 작업 이후의 유효 NORMAL을 분리 검증한다. 새 MQTT 토픽이나 중앙의 설비 발행은 추가하지 않았다.

## 시연 및 교육 요구

- P0 화면은 설비별 상태·센서·수신 시각·LIVE/STALE/RETAIN/UNKNOWN, AGV 모드·위치·단계, 작업 ID 일부와 ACK, VERIFY 후 대기, 큐·로그·수동 버튼을 제공한다. 남은 시연 개선은 HOLD 원인과 복귀 조건의 고정 표시, 타임아웃 잔여 시간, 대기 우선순위와 마지막 작업 결과 표시다. Pi 해상도·한글·터치 조작은 현장 확인 대상이다.
- P1 카메라와 상세 이력은 미완성이다. central/web/viewer.py는 표준 라이브러리로 로컬 HTML과 JSON 조회를 제공한다. PJT09의 웹 조회 시연에 사용한다. 클라우드 연동과 Vue·Chart.js는 미구현이다. 필수 기술 범위를 강사에게 확인한 후, 승인된 환경에서 Firebase의 읽기 권한과 비동기 내보내기, 전송 실패·중복·오프라인 검증을 추가한다. 현재 외부 서비스 및 데이터 전송은 없다.
- REAL 전환 전에는 Pi Qt 및 Mosquitto 실기, 장치망 인증과 접근 제어, UTC 동기·지연·heartbeat 측정, ESP32 진단 및 센서 보정, 로봇팔 HOME·작업 자세 실측, 도킹 및 실제 정지 피드백, Agent 04의 안정화·제어권·중단 복구와 VERIFY 확인이 필요하다. 현장 담당자 승인과 물리 차단 수단을 확보한 뒤 별도 리뷰한다. 중앙 REAL 차단은 그대로 유지한다.
