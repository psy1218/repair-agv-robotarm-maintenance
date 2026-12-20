# RE:PAIR 중앙 관제 P0

기준 커밋 `680b694` · CR-04-002 · **SIMULATION 전용 / HARDWARE_NOT_TESTED**

[Raspberry Pi 5 배포 및 현장 검증](PI5.md)

## Windows PC 실행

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
