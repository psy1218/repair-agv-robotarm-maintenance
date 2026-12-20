# Agent 03 로봇팔 인계

공통 기준 680b694 · 팔 도구 12865e1 · 초기 자세 치수 실측 완료 · ID 1~4 UART 피드백 HARDWARE_TEST_PASS · 안정 자세 저장 HARDWARE_TEST_FAIL · 구동 HARDWARE_NOT_TESTED · REAL BLOCKED

## 2026-12-21 최초 UART 피드백

소윤이 JupyterLab Docker Terminal에서 승인된 READ 조회를 실행했다. 장치 시계는 2018-01-28 UTC를 표시하므로 정확한 측정 시각은 미확인이다. 본체 `sudo fuser -v /dev/ttyTHS1`과 컨테이너 /proc 파일 디스크립터 조회에서 점유 프로세스는 표시되지 않았다. 실행 중인 Jupyter 커널은 보존했다. 배포 패키지 SHA256은 `fff1e5e40e71212c2e7a9d5a7fd5f0486f632a44fbfc6c3178212949e75c9b05`로 일치했다.

| 표본 | ID 1 위치/속도 | ID 2 위치/속도 | ID 3 위치/속도 | ID 4 위치/속도 |
|---|---|---|---|---|
| 0 | 514 / 0 | 518 / 0 | 506 / 0 | 513 / 0 |
| 1 | 515 / 0 | 518 / 0 | 506 / 0 | 513 / 0 |
| 2 | 514 / -50 | 518 / 0 | 506 / 0 | 513 / 0 |

12건 모두 통신 결과 0, 장치 오류 0이다. 위치는 원시값이다. 카메라 ID 5는 조회하지 않았다. `arm_capture.py` 첫 실행은 `nonzero speed feedback`, 두 번째는 `position changed during capture`로 안전 검사가 중단했다. JSON 자세 파일은 저장되지 않았다. 소윤은 조회 중 팔의 눈에 보이는 움직임이 없었다고 확인했다. ID 1의 1카운트 차이와 속도 -50의 원인은 미확인이다. 이를 HOME, 정지 확인, 보정 완료의 근거로 사용하지 않는다.

실제 구동 준비에서 소윤은 차체의 Power switch가 Jetson Nano를 끈다고 확인했다. [Waveshare JETANK 확장보드 회로도](https://files.waveshare.com/upload/d/da/JETANK_Schematic.pdf)에는 S1이 12VCC 공급 경로에 있고 Jetson용 5V와 서보용 7V 변환기 모두 12VCC를 입력으로 사용한다. 따라서 공식 보드에서는 측면 스위치가 두 전원에 공통으로 작용하는 것으로 해석된다. 실제 장치의 보드 개조·별도 급전 여부와 스위치 OFF 시 서보 전원 차단은 현장에서 미확인이다. 실제 단일 관절 및 그리퍼 구동은 별도 사용자 승인 전까지 BLOCKED다. 소프트웨어 `servoStop`은 현재 위치를 다시 명령하며 피드백 오류 뒤에도 쓰기 경로가 있어 비상 차단 수단으로 사용하지 않는다.

수동 단일 관절 시험용 `hardware/arm_single_joint_trial.py`는 로컬 Mock 검증만 완료했다. 기본 실행 경로와 Agent 04 ArmController에는 연결되지 않는다. 명시적인 실행 플래그, ID 1~4, 현재 피드백 3회 안정, 한 번에 최대 원시 5카운트, 속도 1~50, 속도·목표 쓰기 응답 검사, 연속 3회 목표·정지 피드백 확인을 요구한다. 짧은 이동이 확인된 경우에만 같은 경로로 최초 원시 위치를 명령하고 연속 3회 복귀 피드백을 확인한다. 이동 확인 실패나 쓰기 응답 불명확 시 자동 복귀·재전송하지 않는다. 복귀 위치 피드백은 주행 카메라 영상 보정 유효성까지 증명하지 않는다. 원시 5카운트와 속도 50은 단일 시험의 상한이며 실측 안전 관절 범위나 HOME 값을 뜻하지 않는다. 통신 장애 때 소프트웨어만으로 물리 정지를 보장하지 않는다. 별도 사용자 승인, 주변 간섭 확인, 베이스 고정, 실제 전원 차단 경로 확인 전에는 실행하지 않는다. **HARDWARE_NOT_TESTED**.

[Waveshare 공식 서보 튜토리얼](https://github.com/waveshare/JETANK/blob/main/JETANK_1_servos/JETANK_1_servos_en.ipynb)은 아래 ID를 명시한다. 실제 장치에서 ID 1~4의 응답은 확인했으며, 개별 관절을 움직여 대응을 검증하는 시험은 아직 하지 않았다.

| ID | 공식 역할 | 이번 피드백 |
|---|---|---|
| 1 | 팔 수평 회전, 카메라 팬 | 514~515, 속도 0 또는 -50 |
| 2 | 팔 뿌리 피치 | 518, 속도 0 |
| 3 | 팔 중간 관절 피치 | 506, 속도 0 |
| 4 | 그리퍼 | 513, 속도 0 |
| 5 | 카메라 틸트 | 조회하지 않음 |

## 2026-12-20 초기 자세 기록

소윤 제공, 통합 작업트리 `../REPAIR/docs/agents/JETANK_MEASUREMENTS.md` 기준. 전원 ON, 초기화 설정 적용 후의 단일 자세다. 단위는 cm다.

| 기준 | 실측 및 계산 |
|---|---|
| 본체 길이 × 폭 × 높이 | 19 × 19.2 × 9.5 |
| 전체 높이 / 회전 중심~끝단 직선 | 28.3 / 약 24 |
| 회전축 | 본체 앞면 뒤 5.4, 바닥 위 9.5, 양쪽 궤도 외측까지 각각 9.6. 본체 중심보다 전방 4.1, 좌우 0으로 계산 |
| 카메라 렌즈 중심 | 바닥 위 10.5, 앞면보다 전방 3.9, 본체 중심보다 전방 13.4로 계산 |
| 그리퍼 끝 | 앞면보다 전방 13.5, 바닥 위 25.5. 그리퍼 각도·도구에 따라 달라짐 |
| 그리퍼 | 안쪽 4.2, 한쪽 끝단 폭 1.1, 외경 6.8, 손가락 길이 5.8 |
| 링크 | 어깨축~팔꿈치축 9.3, 팔꿈치축~장착 경계 7.4, 경계~끝단 10 |

안쪽과 양쪽 끝단 폭의 대칭 합은 6.4로 외경보다 0.4 작다. 같은 단면의 양쪽 폭, 안쪽 간격, 외경을 다시 잰다. 4.2는 초기 간격이며 최대 개방 폭은 null이다.

### 공식 평면 역기구학과 대조

로컬 TTLServo.py의 xyInput과 xyInputSmooth는 A=90, B=160을 사용한다. mm로 해석한 비교에서 어깨~팔꿈치 93 mm는 A보다 3 mm 길다. 팔꿈치부터 두 구간의 길이 합 74+100=174 mm는 B보다 수치상 14 mm 크다. 이 합은 두 구간을 따라 잰 길이이며 IK 기준점까지의 직선거리와 동일하다고 볼 근거가 없다. 회전 중심~끝단 약 24 cm도 다른 기준이다. 설치본 상수와 관절 중심·공구 접촉점의 좌표를 대조하기 전에는 어느 값도 IK에 대입하지 않는다.

### 최초 조회 전 확인 순서

1. **JupyterLab Docker Terminal**에서 아래 한 줄로 설치본을 읽는다. 소윤이 확인한 Python 3.6용 SCSCtrl 0.0.0 경로는 /workspace/JETANK/SCSCtrl이며 포트 /dev/ttyTHS1, baud 1000000, servoInit 5축 512, servoInputRange 850, servoAngleRange 180은 로컬과 일치한다.

```bash
grep -nE '^[[:space:]]*(protocol_end|ADDR_SCS_PRESENT_POSITION|linkageLenA|linkageLenB)[[:space:]]*=' /workspace/JETANK/SCSCtrl/TTLServo.py
```

2. 실제 서보 모델과 제어표에서 SCS 바이트 순서, 위치·속도 주소 및 부호를 확인한다. Jupyter Running 목록과 본체 SSH 및 Docker 양쪽에서 아래 권한·점유 검사를 수행한다. 컨테이너에서 본체 프로세스가 안 보일 수 있다. 명령 부재·권한 부족·점유 불명 시 중단한다. 기존 커널이나 컨테이너를 종료하지 않는다.
3. 배선 표시와 기존 코드에서 관절별 ID 대응을 대조한다. 숫자 응답만으로 물리 관절을 식별할 수 없다. ID 5는 SDK의 단일 ID 읽기로 별도 기록할 수 있는 구조지만 실제 모델과 ID는 미확인이다. 05와 협의 및 별도 조회 승인 전에는 제외한다. 4축 계약을 유지한다.
4. 05의 주행 기준은 ID 1~4 각 0°, ID 5 25°의 각도 명령과 320×240 영상이다. 원시값과 별도로 현재 장착 상태와 기존 화면을 보존한다. 512는 코드 초기 기준값이다. 초기 자세, HOME 후보, 복귀 경로와 이동 간섭을 검증한 안전 자세를 각각 구분한다. 자동 복원하지 않는다.

## Jetson Nano 배포와 Pose 저장

준비한 최소 패키지의 SHA256은 `fff1e5e40e71212c2e7a9d5a7fd5f0486f632a44fbfc6c3178212949e75c9b05`이다. 전송 전 OLED 주소와 SSH 호스트를 확인한다. 아래는 실행 환경과 위치 합의 후 Windows PowerShell 저장소 루트에서 사용할 예시다. mkdir 실패 시 전송하지 않는다.

```powershell
ssh jetbot@192.168.35.195 "mkdir /home/jetbot/repair_arm"
if ($LASTEXITCODE -eq 0) { scp hardware/build/repair-arm-12865e1.tar jetbot@192.168.35.195:/home/jetbot/repair_arm/ }
```

**JupyterLab Docker Terminal**에서 본체 /home/jetbot에 대응하는 /workspace를 사용한다. 최소 패키지는 TTLServo.py와 실행기를 제외하고 자체 SDK를 사용한다. 원본 설치 경로는 건드리지 않는다. 첫 두 줄 실행 후 SHA256이 위와 일치할 때만 압축을 푼다.

```bash
cd /workspace/repair_arm
sha256sum repair-arm-12865e1.tar
tar -xf repair-arm-12865e1.tar
uname -m
python3 --version
python3 -B -m hardware.arm_capture --help
python3 -B -c 'import serial; print(serial.VERSION, serial.Serial); from agv.vendor.SCSCtrl import scservo_sdk as sdk; print(sdk.PacketHandler(1))'
id
ls -l /dev/ttyTHS1
fuser /dev/ttyTHS1
```

Python 3.6 이상을 대상으로 작성했다. Jetson의 실제 버전과 UART 경로·권한·점유 여부를 확인한다. serial이 없으면 장치 패키지를 일괄 변경하지 않고 별도 가상환경에서 아래 명령을 사용한 후 import 검사를 반복한다.

```bash
python3 -m venv ~/repair-arm-env
. ~/repair-arm-env/bin/activate
python3 -m pip install pyserial==3.5
```

### 현장 단계

1. 전원을 차단한 상태에서 현장 담당자와 장치 모델, 배선, 전원 차단 수단, 팔 낙하·충돌 위험과 작업 공간을 확인한다. 정지 수단이 없거나 장치 사양을 모르면 중단한다. 승인 없이 전원을 인가하지 않는다.
2. 실제 모델이 공식 JETANK SCS 설정과 일치하는지 대조한다. 이 도구는 1,000,000 baud, protocol_end=1, 주소 56부터 4바이트, 속도 부호 비트 15를 사용한다. SDK의 사용자 정의 baud TODO와 프로토콜 자료형 FIXME는 원본에 유지했다. STS/SMS나 다른 레지스터 맵에는 사용하지 않는다.
3. 다른 프로세스가 UART를 사용하지 않고 베이스가 움직이지 않는 상태에서 실제 ID를 확인한다. ID 1~4를 한 번씩만 입력한다. 카메라 5는 제외한다. 아래 환경변수에 실제 포트 및 관절별 ID를 지정한다. 이미 정지한 자세만 읽는다. 토크가 걸린 팔을 손으로 밀지 않는다.

```bash
mkdir -p /workspace/repair_arm/measurements
python3 -B -m hardware.arm_capture --read-scs --port "${ARM_PORT:?}" \
  --ids "${BASE_ID:?}" "${SHOULDER_ID:?}" "${ELBOW_ID:?}" "${GRIPPER_ID:?}" \
  --label initial-01 --output /workspace/repair_arm/measurements/initial-01.json
python3 -m json.tool /workspace/repair_arm/measurements/initial-01.json
```

4. 위 조회는 **사용자 조회 승인과 물리 차단 수단 확보 후에만** 실행한다. 포트를 열고 수신 버퍼를 비우므로 다른 사용자와 공유하지 않는다. 100ms 간격을 두고 4축을 3회 순차 조회한다. 정상 시 READ 요청 12건이며 이동·토크 명령은 없다. 위치가 동일하고 속도가 모두 0일 때만 새 JSON을 저장한다. 각 관절에 대해 ids와 positions의 같은 키를 짝지어 기록한다. 부분 실패 시 결과 파일이 없으므로 미확인 축은 null로 두고 오류와 시각을 기록한다. 기존 파일은 덮어쓰지 않는다. 순차 표본이나 정지 명령 후 1초 경과만으로 베이스 정지나 이동 안전을 인증할 수 없다.
5. JSON의 positions는 원시 위치 후보이며 ids, captured_at, label과 사진·측정자·도구 장착 상태를 함께 보관한다. 후보마다 파일명을 바꾼다. 저장 결과는 calibrated=false이며 자동 로드하지 않는다. 팔의 기구 한계와 경로 검증 후에만 04가 검토한 로컬 설정의 arm.home_pose에 네 관절 위치를 반영한다. 후보 파일은 저장소 밖에 둔다.
6. **이후 구동 단계는 현재 차단됨.** 별도 승인된 제어기와 물리 차단 수단, 통신 장애 시 정지 및 정지 피드백 검증이 준비되면 현장 책임자와 단일 축 저속 시험부터 진행한다. 각 축의 원시 최소·최대·속도 상한과 방향, 그리퍼 폭을 기록한다. 65535는 데이터 표현 상한이며 실제 허용값으로 사용하지 않는다. 오류 시 다음 명령과 자동 HOME을 금지한다.
7. 이동 안전 자세와 공중 경로를 먼저 확인한다. 이후 E202 사전 장착 도구와 E201 모형 버튼의 접근·접촉·이탈을 각각 검증한다. 손상·간섭·통신 오류·도킹 이탈 시 중단하고 실패도 기록한다. 실측 양식은 아래 표를 사용한다.

## 실행 범위

루트에서 Python 3.12 표준 라이브러리로 검증한다.

```powershell
python3.12 -B -m unittest discover -s tests/arm -v
python3.12 -B -m unittest discover -s tests/integration -v
```

04는 로컬 SIMULATION 설정으로 agv.arm_controller.ArmController(config)를 생성하고 initialize()가 True인 경우에만 TaskExecutor에 주입한다. 종료 시 close()를 호출한다. start(task)는 04가 ARM 소유권 안에서 WORK_READY를 재검사한 뒤 호출한다. 포트에는 별도 허가 토큰이 없다. 중단과 오류는 잠금 상태로 남으며 자동 재시작하지 않는다. 현장 확인 후 새 인스턴스로 초기화한다. 중복 ID 기록은 인스턴스 수명 동안만 유지된다.

Mock은 20ms 간격으로 기호 자세를 관측하며 work_timeout_sec를 전체 동작 기한으로 적용한다. HOME은 시뮬레이션의 이동 안전 상태 이름이다. CLEAN은 도구 사전 장착을 가정한다. 자동 파지·반납, 힘 제어, 실제 충돌 감지, 센서 복구 판정은 구현 범위 밖이다. HOME과 그리퍼 조작은 내부 PoseManager에 둔다.

## 공식 코드 검토

[Waveshare JETANK SCSCtrl](https://github.com/waveshare/JETANK/tree/90d8b966fe3bcec7b7122b71542debe17d19743c/SCSCtrl)의 Python 소스와 루트 MIT LICENSE를 agv/vendor/SCSCtrl에 보존했다. TTLServo는 import 중 /dev/ttyTHS1을 열고 통신 속도를 설정한다. 직접 실행 및 초기화 루프를 피한다.

- servoAngleCtrl은 각도를 원시 목표로 바꾸고 syncCtrl에 전달한다. syncCtrl은 속도를 개별 기록하고 위치를 그룹 전송한다. 쓰기 오류와 도달 여부가 호출자에게 보장되지 않는다.
- infoSingleGet은 오류 검사가 주석 처리되어 있다. HardwareDriver.read_joints는 명시적으로 주입된 SDK의 read4ByteTxRx 결과에서 통신과 장치 오류를 먼저 검사하고 위치와 부호 있는 속도를 분리한다. 실제 모델의 속도 부호 규약은 대조가 필요하다.
- xyInput과 xyInputSmooth는 ID 2·3의 평면 역기구학을 사용한다. 독립 손목, 표면 평행 유지, 직선 접촉 궤적을 가정하지 않는다.
- servoStop은 읽은 현재 위치를 다시 명령한다. 읽기 실패 시에도 쓰기가 가능하며 물리적 정지를 보증하지 않는다. 쓰기·정지 응답, 측정 허용 범위와 연속 정지 피드백 검증 전 REAL은 초기화와 명령을 모두 거부한다.

## 설비 제작 전 작업 범위 시험안 · 02/04/05 인계

현재 단계에서는 이동식 표적과 도구 모형만 설계한다. 영구 가공과 실제 구동은 보류한다.

1. **좌표와 표적** — 본체 앞면에서 표적 전면까지 수평 거리 D, 바닥에서 표적 중심까지 높이 H, 중심선에서 왼쪽 양수로 좌우 위치 Y를 잰다. 접촉면 돌출량을 별도로 기록한다. 25.5 cm는 이동식 표적의 첫 높이 후보이며 13.5 cm는 현재 끝단 돌출량이다. 초기에는 표적과 도구가 접촉하지 않도록 충분히 떨어뜨린다.
2. **사전 장착 도구 후보** — 가볍고 짧은 탈착식 홀더에 회전을 막는 턱과 부드러운 미끄럼 방지 안감을 두고, 앞면에는 교체식 마이크로파이버와 탄성 스펀지를 사용한다. 단단한 모서리와 체결부가 PET에 닿지 않게 한다. 손잡이 폭은 같은 단면의 그리퍼 재측정과 고정 시험 후 결정한다. 패드 폭은 창 테두리를 피할 수 있게 정한다. 장착 전후 끝단 돌출, 패드 압축량, 미끄러짐, 카메라 가림을 기록한다. 힘 제어는 미검증이다.
3. **EQ-02 CLEAN** — 높이와 거리를 조절하는 수직 PET 모형에 6 × 6 cm 후보 창과 중심선을 표시한다. 별도 구동 승인 후 공중 궤적부터 확인하고, 패드의 면 접촉, 닦임 범위, 프레임 간섭, 이탈과 실제 센서 복구를 구분해 기록한다. 평면 IK만으로 패드 각도가 유지된다고 가정하지 않는다.
4. **EQ-01 RESET** — 모형용 버튼의 중심과 전면을 조절 가능하게 한다. 작동 방향·행정·힘·복귀를 먼저 별도 측정하고, 부드러운 팁으로 접근·누름·후퇴가 가능한지 본다. 청소 도구와 공용 가능한지는 미확정이다. 실제 안전 인터록은 대상에서 제외한다.
5. **공통 범위** — 승인된 시험에서 D, H, Y를 한 번에 하나씩 바꾸며 양쪽 경계와 조합을 다시 확인한다. 각 점에서 접근부터 이탈·안전 자세 복귀까지 확인하고, 그리퍼 각도와 공구 상태를 고정해 비교한다. 렌즈·본체·궤도·전선과의 최소 간격, 주행 마커 시야도 기록한다. 두 작업의 성공 영역이 겹치는 안쪽에서만 공통 후보를 고른다. 경계와 복합 오차에서 반복 검증 후 05와 정차 오차를 대조한다. 겹치지 않으면 04에 개별 프로필을 요청한다.

| 회차/작업 | 자세 파일·도구 | D/H/Y 및 돌출(cm) | 전후·좌우(cm)/yaw(deg) | 접근·접촉·이탈·복귀 | 간섭·시야·실패 사유 |
|---|---|---|---|---|---|
| NOT_TESTED | null | null | null | NOT_TESTED | null |

## 실측 대기

| 기록 항목 | 현재 값 |
|---|---|
| 장치, 측정자, 기록일, 자세 사진 | JETANK, 소윤, 2026-12-20, 사진 미확인 |
| base, shoulder, elbow, gripper ID 및 원시 범위, 속도 상한, 개폐 폭 | 공식 역할 1, 2, 3, 4 및 응답 확인. 실제 구동 대응·안전 범위·속도 상한·개폐 폭 미검증. 카메라 5 제외 |
| HOME, 이동 안전 자세, 경로별 충돌 여유 | null |
| 공통 FRONT 거리와 전후·좌우 허용치(cm), yaw 허용치(deg) | null |
| EQ-01 버튼 중심 높이·좌우 위치·돌출량(cm), 행정 및 작동 힘 | null |
| EQ-02 창 중심 높이·좌우 위치·돌출량·폭·높이(cm), 도구 치수 | null |
| 반복 시험, 실패, 공통 도킹 가능 여부 | NOT_TESTED |

[공통 좌표](../INTERFACE_CONTRACT.md)에 따라 본체 앞면부터 설비 전면까지 측정하고 목표 거리에서 AGV 쪽 돌출량을 빼 접촉 거리를 구한다. 좌측과 반시계 방향이 양수다. 두 설비에서 같은 거리와 오차 범위가 가능한지 각각 검증한 뒤 05에 전달한다. 불가능하면 04와 설비별 프로필을 검토한다. 현재 calibrated=false, home_pose=null을 유지한다.

현장 담당자 승인과 물리 전원 차단 수단 확보 후 정지 수단부터 검증한다. 단일 관절, 안전 자세, 공중 경로, 모형 버튼과 사전 장착 도구 접촉 순으로 확인한다. 설비별 반복 5회를 목표로 매회 정차 오차, 접촉 결과, 실패와 충돌 여유를 기록한다.
