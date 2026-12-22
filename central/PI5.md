# Raspberry Pi 5 중앙 관제 배포 및 검증

**중앙 Pi 5와 LCD는 SIMULATION으로 확인 · 설비, AGV, REAL은 HARDWARE_NOT_TESTED** · Agent 01 · MQTT v1 CR-04-002

## 2026-12-22 중앙 Pi 실기 결과

환경은 Debian 13.7 arm64, Python 3.13.5, labwc Wayland, DSI 800×480, PySide2 5.15, paho 2.1, Mosquitto 2.0.21이다. 배포본은 1222c다.

| 확인 | 결과 |
|---|---|
| LCD 전체 화면, 터치로 모의 동시 고장 | EQ-01, EQ-02 COMPLETED |
| 격리 Mosquitto 시험(pi_check.sh) | 인증, 잘못된 JSON, 우선순위, VERIFY, 재연결, HOLD 통과 |
| PC 모의 장치 → SSH 터널 → Pi Mosquitto → LCD 앱, 동시 고장 | RESET 후 CLEAN, 각 8초, COMPLETED |
| 같은 경로, SUCCESS 후 센서 미복구 | FAILED(sensor recovery timeout), HOLD |

장치망에서의 직접 접속, 자동 시작, 실물 설비와 AGV는 미검증이다. 1883은 로컬 전용이다.

재배포와 모의 장치 실행은 Windows 저장소 루트에서 한다. Release는 매번 새 이름을 쓴다. 모의 장치 창에서 both, clean, reset, failed, unresolved, noack, offline, normal을 입력한다. 종료 후 설비의 마지막 SIMULATION 상태가 retain으로 남는다.

```powershell
powershell -ExecutionPolicy Bypass -File central/deploy.ps1 -Release 1222d -Mode mqtt
central/.venv/Scripts/python.exe -B -m central.mock_peer --port 18886
```

이 버전은 Pi에서 SIMULATION 메시지로 Qt와 MQTT를 검증하는 용도다. REAL 설정은 시작 시 거부한다. 실제 AGV와 설비를 테스트 브로커에 연결하지 않는다. 다음 명령은 현장에서 실행할 절차이며 PC 테스트와 구분한다.

## EQ-02 카메라 화면과 자동 시작

설비2 Pi의 eq02_stream.py가 보낸 최신 영상 한 장씩을 받아 표시한다. 표시 전용이며 MQTT 상태, 작업 배정, VERIFY에는 쓰지 않는다. 주소는 config의 camera 또는 `--camera 주소:8770`, 끄려면 `--camera ""`이다. 설비 2의 카메라 설정은 설비2 Pi가 검사하고 저장한다. 암호화는 없고 설비2 Pi가 허용한 IP만 접속한다.

| 대상 | 배포 폴더에서 실행 | 해제 |
|---|---|---|
| 중앙 | `bash central/autostart.sh on sim` | `bash central/autostart.sh off` |
| 설비2 | `bash eq02_autostart.sh on 172.20.10.3` | `bash eq02_autostart.sh off` |

LCD 녹화(AVI, 10 FPS)와 청소 전후 사진은 중앙 Pi의 ~/repair-media에 저장한다. 남은 공간이 500 MB 미만이면 녹화를 멈춘다. 실제 AGV와 로봇팔이 창을 가리는 조건은 HARDWARE_NOT_TESTED다.

## 현장 준비 체크리스트

EQ-02 후면 카메라를 별도로 시험할 때는 [영상 시험 절차](vision/README.md)를 따른다. 기본 MQTT 앱에도 명령행 옵션을 제공하는 central/vision/panel.py가 필요하다. 영상 옵션을 사용하지 않으면 OpenCV와 Picamera2를 가져오지 않는다.

- Pi 5, [27W USB-C 전원](https://www.raspberrypi.com/products/27w-power-supply/), 64비트 Raspberry Pi OS Desktop을 설치한 microSD 또는 SSD, 모니터와 micro-HDMI 케이블, 키보드·마우스를 준비한다. 설치 권한과 패키지 다운로드 가능 여부를 확인한다.
- Pi 단독 시연에는 공유기 설정 변경이 필요 없다. 장치 통합에는 팀 전용 공유기, Pi 유선 LAN 연결, ESP32용 2.4 GHz SSID를 권장한다. Pi와 무선 단말이 같은 내부망에서 서로 통신할 수 있어야 한다. 학교 게스트망이나 휴대폰 핫스팟의 단말 간 격리 여부를 확인한다. 공용망 설정은 변경하지 않는다.
- [네트워크 확인](https://www.raspberrypi.com/documentation/computers/configuration.html)은 Pi에서 `nmcli device status`, `ip -br -4 addr`, `ip route`, `timedatectl status`로 진행한다. 실제 사용 인터페이스와 IPv4, 서브넷, 게이트웨이, 시간 동기화 여부를 기록한다. 가능하면 공유기에서 Pi 주소를 DHCP 예약한다. 인터넷 없는 현장은 공통 NTP 원천도 준비한다.
- 로컬 중앙 설정은 127.0.0.1을 유지할 수 있다. 외부 장치에서는 127.0.0.1이 자기 자신이므로 승인된 통합 단계에서 Pi의 예약 IPv4를 사용한다. 브로커 접근 권한·인증 협의 전에는 1883을 LAN에 노출하지 않는다. 포트 포워딩과 방화벽 전체 해제는 필요 없다. 비밀번호는 저장소나 인계 문서에 적지 않는다.

## 1. 배포본 준비

Windows 저장소 루트에서 검토한 커밋으로 압축한다. git archive HEAD는 미커밋 파일을 포함하지 않는다. 작업 트리 버전은 아래 별도 패키징 명령을 사용한다. 현장 담당자가 파일을 Pi 사용자 홈으로 옮긴다.

```powershell
git rev-parse HEAD
git archive --format=tar -o "$env:TEMP/repair-central.tar" HEAD central common
Get-FileHash "$env:TEMP/repair-central.tar" -Algorithm SHA256
```

실행에 필요한 파일은 central/{main,dashboard,mqtt_client,scheduler}.py, central/config.example.json, common/{mqtt,constants}.py, common/messages.schema.json이다. common은 동일 커밋의 사본을 그대로 사용한다. PC 가상환경, 로컬 설정, SQLite, simulator, AGV 코드는 배포하지 않는다. 기존 설치를 갱신할 때는 앱을 종료하고 기존 config.json과 events.sqlite를 백업해 유지한다. 실행 계정에 central 디렉터리 쓰기 권한이 필요하다. 동일 DB를 여는 앱은 한 개만 실행한다.

작업 트리의 MQTT 앱과 웹 조회만 묶을 때는 아래 명령을 사용한다. PC 전용 demo와 simulator는 제외한다. 기존 파일을 덮어쓰지 않도록 새 이름으로 만들고 Pi에서 해당 파일명으로 풀어야 한다.

```powershell
New-Item -ItemType Directory -Force central/build | Out-Null
tar -cf central/build/pi5-camera-preview.tar central/main.py central/dashboard.py central/mqtt_client.py central/scheduler.py central/web/viewer.py central/vision/analyzer.py central/vision/inputs.py central/vision/panel.py central/vision/collect.py central/vision/replay.py central/vision/example.json central/vision/README.md central/config.example.json central/PI5.md common/constants.py common/mqtt.py common/messages.schema.json
Get-FileHash central/build/pi5-camera-preview.tar -Algorithm SHA256
```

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
2. 저장소 루트에서 `.venv/bin/python -B -m central.main --config central/config.json`을 실행한다. Qt 창, 한글 표시, MQTT 연결을 확인한다. 연결 표시는 7개 구독의 SUBACK과 요청 QoS가 일치해야 켜진다. 웹 포함 배포본은 `--web 8765`를 추가하면 같은 Pi 브라우저에서 http://127.0.0.1:8765/ 로 상태를 조회할 수 있다.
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
