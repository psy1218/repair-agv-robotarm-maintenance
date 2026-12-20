# Raspberry Pi 5 중앙 관제 배포 및 검증

**HARDWARE_NOT_TESTED** · Agent 01 · MQTT v1 CR-04-002

이 버전은 Pi에서 SIMULATION 메시지로 Qt와 MQTT를 검증하는 용도다. REAL 설정은 시작 시 거부한다. 실제 AGV와 설비를 테스트 브로커에 연결하지 않는다. 다음 명령은 현장에서 실행할 절차이며 PC 테스트와 구분한다.

## 1. 배포본 준비

Windows 저장소 루트에서 검토한 커밋으로 압축한다. 현장 담당자가 파일을 Pi 사용자 홈으로 옮긴다.

```powershell
git rev-parse HEAD
git archive --format=tar -o "$env:TEMP/repair-central.tar" HEAD central common
Get-FileHash "$env:TEMP/repair-central.tar" -Algorithm SHA256
```

실행에 필요한 파일은 central/{main,dashboard,mqtt_client,scheduler}.py, central/config.example.json, common/{mqtt,constants}.py, common/messages.schema.json이다. common은 동일 커밋의 사본을 그대로 사용한다. PC 가상환경, 로컬 설정, SQLite, simulator, AGV 코드는 배포하지 않는다. 기존 설치를 갱신할 때는 앱을 종료하고 기존 config.json과 events.sqlite를 백업해 유지한다. 실행 계정에 central 디렉터리 쓰기 권한이 필요하다. 동일 DB를 여는 앱은 한 개만 실행한다.

## 2. Pi OS 및 패키지 확인

Pi 데스크톱 사용자 터미널에서 해시를 대조하고 새 디렉터리에 푼다. 64비트 Raspberry Pi OS와 Python 3.11 이상을 검증 대상 환경으로 잡았다.

```bash
sha256sum ~/repair-central.tar
mkdir -p ~/repair-central
cd ~/repair-central
tar -xf ~/repair-central.tar
cat /etc/os-release
dpkg --print-architecture
python3 -V
echo "$DISPLAY $WAYLAND_DISPLAY"
timedatectl status
apt-cache policy python3-pyside2.qtwidgets python3-pyside6.qtwidgets mosquitto
```

arm64, GUI 세션, 시계 동기화와 설치 후보를 확인한다. 대상 OS에 맞춰 Qt 패키지 한 종류를 선택한다. [Debian Bookworm PySide2](https://packages.debian.org/bookworm/python3-pyside2.qtwidgets)와 [Trixie PySide6](https://packages.debian.org/trixie/python3-pyside6.qtwidgets)의 패키지 정보를 참고한다. 현장 저장소에 후보가 없으면 배포를 보류한다. 장치 패키지를 일괄 업그레이드하지 않는다.

```bash
sudo apt install python3-venv mosquitto mosquitto-clients
# 아래 둘 중 하나만 실행
sudo apt install python3-pyside2.qtwidgets
# sudo apt install python3-pyside6.qtwidgets

python3 -m venv --system-site-packages .venv
.venv/bin/python -m pip install 'paho-mqtt>=2,<3'
.venv/bin/python -m pip check
.venv/bin/python -B -c 'import sqlite3, common.mqtt, paho.mqtt.client as m; from central.dashboard import QtCore; print(QtCore.__name__, QtCore.qVersion(), m.CallbackAPIVersion.VERSION2)'
cp -n central/config.example.json central/config.json
```

Qt는 PySide6를 먼저 찾고 없으면 PySide2를 사용한다. PySide2 이식 확인 시 출력이 PySide2.QtCore인지 확인한다. paho 1.x는 콜백 API가 맞지 않는다. [Paho 클라이언트 API](https://eclipse.dev/paho/files/paho.mqtt.python/html/client.html)를 참조한다.

## 3. 설정과 측정 기록

| 항목 | 기본값 | 현장 확인 |
|---|---|---|
| host / port | 127.0.0.1 / 1883 | 같은 Pi의 격리된 브로커 주소와 포트 |
| execution_mode | SIMULATION | 모든 모의 발행자와 일치 |
| priority | E201 1 | 낮은 숫자 우선, 동점 FIFO. 빈 객체면 수신값 적용 |
| fresh_sec | 10 | 장치별 UTC 편차와 상태 발행 최대 간격 기록 |
| ack_sec | 5 | 배정부터 동일 task_id ACK까지 최대 지연 측정 |
| task_sec | 120 | ACK부터 동작 결과까지 실제 소요 시간 측정 |
| verify_sec | 10 | SUCCESS부터 다음 유효 NORMAL까지 지연 측정. 공통 AGV 검증 기본 15초 안에 회신 여유 확보 |

시간 설정은 양의 정수 초로 입력한다. 명령 만료는 자동 및 VERIFY 5초, 수동 이동 2초로 코드에 고정돼 있다. 시각은 UTC 초 단위이며 미래 메시지는 거절한다. 장치 ID와 작업 매핑은 공통 계약 고정값이다. 중앙에서 센서 임계값, 도킹 거리, 서보 각도를 설정하지 않는다. Agent 02의 센서 판정과 Agent 04의 WORK_READY 및 상태 발행을 사용한다.

## 4. 장비 구동 없는 현장 검증

1. 다른 장치가 접속하지 않는 전용 환경에서 서비스와 리스너를 확인한다. [Mosquitto 2 설정](https://mosquitto.org/documentation/migrating-to-2-0/)에 따라 별도 리스너가 없는 기본 로컬 환경을 사용한다. 외부 공개 리스너라면 중단한다. 현재 앱에는 인증과 TLS 설정이 없다.
   ```bash
   systemctl is-active mosquitto
   sudo ss -ltnp | grep ':1883'
   ```
   전용 로컬 설정이 확인됐으나 서비스가 꺼져 있으면 `sudo systemctl start mosquitto` 후 다시 확인한다.
2. 저장소 루트에서 `.venv/bin/python -B -m central.main --config central/config.json`을 실행한다. Qt 창, 한글 표시, MQTT 연결을 확인한다. 연결 표시는 7개 구독의 SUBACK과 요청 QoS가 일치해야 켜진다.
3. 두 번째 터미널에서 아래 모의 상태만 발행한다. fault와 이동 명령은 보내지 않는다. AGV boot_id와 HOME, EQ-02 NORMAL 및 수신 시각을 확인한다.
   ```bash
   t=$(date -u +%FT%TZ)
   base="\"timestamp\":\"$t\",\"execution_mode\":\"SIMULATION\""
   agv="$base,\"agv_id\":\"AGV-01\",\"boot_id\":\"pi-test\""
   mosquitto_pub -h 127.0.0.1 -q 1 -t repair/agv/AGV-01/availability -m "{$agv,\"status\":\"online\"}"
   mosquitto_pub -h 127.0.0.1 -q 1 -t repair/agv/AGV-01/status -m "{$agv,\"sequence\":1,\"task_id\":null,\"mode\":\"AUTO\",\"state\":\"IDLE\",\"current_area\":\"HOME\"}"
   mosquitto_pub -h 127.0.0.1 -q 1 -t repair/equipment/EQ-02/status -m "{$base,\"boot_id\":\"pi-esp\",\"sequence\":1,\"equipment_id\":\"EQ-02\",\"sensor_valid\":true,\"sensor_data\":{},\"status\":\"NORMAL\"}"
   ```
   재시험 시 sequence를 올린다. 10초가 지나 상태 갱신이 없으면 AGV LIVE 표시가 해제된다.
4. 별도 터미널에서 `mosquitto_sub -h 127.0.0.1 -q 1 -t repair/agv/AGV-01/command -C 1 -W 30 -v` 실행 후 30초 안에 화면 STOP을 누른다. SIMULATION STOP 수신과 HOLD를 확인한다. 이것은 메시지 왕복만 확인한다.
5. 전용 시험 브로커에서만 `sudo systemctl restart mosquitto` 후 연결 끊김과 재구독을 확인한다. 새 online 및 IDLE 전에는 배정할 수 없어야 한다. 연결이 끊기면 대기 작업은 ABORTED로 기록하며 자동 재발행하지 않는다. 재연결 후 직접 제어 모드를 선택한다.
6. 앱을 종료하고 재시작해 이력 유지 및 자동 재발행 부재를 확인한다. 실패 시 `journalctl -u mosquitto -n 50 --no-pager`, GUI 로그와 UTC 시각을 수집한다. Qt 플러그인 오류는 데스크톱 세션과 선택한 바인딩을 먼저 점검한다.

## 5. 통합 인계

커밋, OS, 아키텍처, Python/Qt/paho/Mosquitto 버전, UTC 편차, 발행 간격, 명령·ACK 지연, 복구 지연, 각 단계 결과와 로그를 남긴다. 현장 실행 전에는 HARDWARE_NOT_TESTED를 유지한다.

Agent 04는 재접속 후 실시간 online → 같은 boot_id의 IDLE, 현재 task_id의 ACK 및 상태 유지, SUCCESS → VERIFY 처리, 중단 뒤 IDLE 복귀를 확인한다. Agent 02는 동일 고장 event_id 유지와 SUCCESS 다음 UTC 초에도 유효 NORMAL을 재발행해야 한다. 중앙 COMPLETED는 VERIFY 발행 접수까지 의미한다. AGV 수신과 물리 정지 여부는 별도로 확인한다.

실제 장치망 인증, REAL 운용 검토, 현장 승인과 물리 차단 수단 확보는 별도 통합 단계다. 이 문서의 시험으로 실기 구동을 승인하지 않는다.
