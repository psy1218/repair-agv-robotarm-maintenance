# RE:PAIR 중앙 관제 P0

기준 커밋 `680b694` · CR-04-002 · **SIMULATION 전용 / HARDWARE_NOT_TESTED**

[Raspberry Pi 5 배포 및 현장 검증](PI5.md)

[PC 연동 검토, Agent 04 변경 요청 및 시연 준비](INTEGRATION_REVIEW.md)

[E202 영상 오염 판정 및 Camera Module 3 시험 절차](vision/README.md) · PC에서는 OpenCV 설치 후 `central/.venv/Scripts/python.exe -B -m central.demo --vision mock`으로 시연한다. 영상 표시는 설비 상태 및 작업 판정과 분리되어 있다.

## PC 단독 시연

기존 가상환경에서 저장소 루트 기준으로 실행한다. 새 PC는 아래 가상환경 설치 2줄을 먼저 실행한다.

```powershell
central/.venv/Scripts/python.exe -B -m central.demo
```

브라우저에서 [관제 화면](http://127.0.0.1:8765/) 또는 [상태 JSON](http://127.0.0.1:8765/status.json)을 연다. HTTP는 같은 PC의 읽기 전용 조회만 제공한다. 웹 포트가 사용 중이면 `--web 8766`으로 바꾸거나 `--web 0`으로 끈다. 창을 닫으면 웹도 종료된다. 포트 오류는 Qt 로그에서 확인한다.

| 순서 | 시연 조작 | 확인할 내용 |
|---|---|---|
| 1 | E202 또는 E201 | ACK → 주행 → 도킹 → 작업 허가 → 수리 → 센서 검증 → IDLE |
| 2 | 동시 고장 | E201 먼저 배정, EQ-02 대기 후 자동 진행. 약 20초 소요 |
| 3 | 작업 중 MANUAL, 이후 STOP | 수동 전환 거부, STOP 후 HOLD. 실시간 IDLE 뒤 AUTO 선택 |
| 4 | 초기화 → MANUAL → 네 방향 버튼 | 누를 때 이동 로그, 놓을 때 STOP. 다음 모의 IDLE까지 약 1.2초 대기 |
| 5 | ACK 누락 / 복구 실패 | 각각 약 5초 / 18초 후 실패와 HOLD 확인 |
| 6 | 센서 무효 / 상태 만료 / RETAIN | 유효성 false, 약 11초 뒤 STALE, 저장된 FAULT만으로 배정하지 않는 동작 확인 |
| 7 | 연결 끊기 → 초기화 | 단절 및 새 모의 세션 확인 |

상단 시나리오 버튼은 각각 기존 모의 진행을 초기화한다. 실제 통신 장애 복구 시험은 별도다. PC 전용 시연은 simulator.equipment, 합성 AGV 메시지, 메모리 SQLite를 사용한다. 실제 MQTT와 TaskExecutor 및 장치에는 연결하지 않는다. WORK_READY는 화면 시연용 상태다. 모의 IDLE 복귀가 실제 LOCKED 해제를 의미하지 않는다. 웹은 2초 간격 갱신으로 짧은 단계가 생략될 수 있다.

## Windows PC MQTT 실행

저장소 루트에서 Python 3.12로 실행한다. 아래 설치 명령은 최초 1회만 사용한다.

```powershell
python3.12 -m venv central/.venv
central/.venv/Scripts/python.exe -m pip install "paho-mqtt>=2,<3" PySide6-Essentials
central/.venv/Scripts/python.exe -B -m central.main
```

기본 브로커는 127.0.0.1 포트 1883이다. 별도 주소는 central/config.example.json을 central/config.json으로 복사해 수정하고 `--config central/config.json`으로 지정한다. 로컬 파일은 커밋하지 않는다. REAL 설정은 시작 시 거부한다. Pi5 PySide2는 대체 import 경로만 제공한다.

브로커 → 중앙 → 모의 설비 → 모의 AGV 순으로 연결한다. 공통 simulator 모듈은 테스트용 객체이며 자체 MQTT 발행 기능은 없다. 브로커와 발행자가 없으면 UI는 연결 대기 상태다. 앱은 한 인스턴스만 실행한다.

## 운영 규칙

- MQTT 콜백은 Qt 신호로 전달한다. 중앙 상태와 SQLite는 Qt 스레드에서 관리한다. 토픽, QoS, retain과 송수신 검사는 common.mqtt를 사용한다.
- 배정에는 실시간 online과 같은 boot_id의 최신 AUTO IDLE이 필요하다. retain은 표시 전용이다. 재연결 시 AGV가 online과 status를 다시 발행해야 한다.
- priority가 작을수록 먼저 배정하고 동점은 FIFO다. 기본 E201 우선 설정을 비우면 발행자 priority를 사용한다. 진행 중인 작업은 선점하지 않는다. 대기 중 설비도 최신 유효 FAULT를 유지해야 한다. 배정 시 만료되거나 바뀐 고장은 중단한다.
- 기본 최신성은 10초, ACK 기한은 5초, 작업 기한은 ACK 후 120초다. 상태 갱신 중단이나 ACK 누락 시 STOP을 요청한다. HOLD 해제는 실시간 IDLE 확인 뒤 AUTO 또는 MANUAL을 선택한다. 버튼은 중앙 제어권만 선택한다. 이동은 2초 만료이며 버튼을 놓으면 STOP을 발행한다. STOP 전송은 물리 정지 확인을 의미하지 않는다.
- WORK_READY는 Agent 04만 결정한다. ACK 후 일치하는 SUCCESS를 받으면 10초간 새 센서 샘플을 기다린다. 같은 설비와 부팅 세대, 증가한 sequence, SUCCESS보다 뒤인 UTC 초, sensor_valid=true, NORMAL이 필요하다. 같은 초에 복구되면 다음 초에도 상태를 발행해야 한다. 성공과 시간 초과에 각각 VERIFY(true/false)를 보낸다. COMPLETED는 중앙 판정과 paho 발행 접수까지 의미한다. AGV 수신 확인은 별도이며 다음 배정에는 새 IDLE이 필요하다.
- central/events.sqlite에 이벤트와 작업 ID, 설비, 감지 시각, 처리 상태를 기록한다. 재시작 시 미완료 건은 ABORTED로 남기고 같은 이벤트를 재발행하지 않는다. 중복 및 동일 설비 경합으로 억제된 건은 운영자 확인이 필요하다.

## 검증

```powershell
central/.venv/Scripts/python.exe -B -m unittest discover -s tests/central -v
python3.12 -B -m unittest discover -s tests/integration
python3.12 -B -m simulator.scenario_runner
```

기본 테스트는 브로커 없이 Equipment, TaskExecutor, Navigation, Arm과 모의 publish를 사용한다. Qt 테스트는 offscreen에서 paho 콜백과 버튼을 확인한다. PySide 바인딩 또는 paho가 없으면 화면 테스트는 건너뛴다.

별도 TCP 테스트는 Python 3.12에서 127.0.0.1 포트 28883에 임시 aMQTT를 실행한다. 기본 테스트와 배포에는 aMQTT가 필요 없다. 새 PowerShell 창에서 실행한다.

```powershell
central/.venv/Scripts/python.exe -m pip install --target central/.venv/broker-test amqtt==0.12.2
$env:PYTHONPATH='.;central/.venv/broker-test'
central/.venv/Scripts/python.exe -B tests/central/loopback.py
```

첫 검증에서 센서 대기 중 모의 주행 상태가 0.5초 유효시간을 넘어 verified가 거절됐다. 테스트가 0.25초마다 주행 상태를 갱신하도록 수정했다. 공통 코드 변경은 없다.

Agent 02는 설비 상태의 주기적 재발행과 센서 유효성, Agent 04는 실시간 online, ACK, 상태 갱신, VERIFY 전달과 중단 후 IDLE 복귀를 브로커에서 대조해야 한다. MQTT 변경 요청은 없다. Mosquitto 왕복, Pi5, 실제 장치, 카메라 및 웹·클라우드는 미검증이다.
