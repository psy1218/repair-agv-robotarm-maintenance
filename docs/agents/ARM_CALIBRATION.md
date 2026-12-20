# Agent 03 로봇팔 인계

**HARDWARE_NOT_TESTED** · 기준 680b694 · 실측 및 실기 시험 0회

## Jetson Nano 배포와 Pose 저장

현재 배포 대상은 읽기 전용 실측 도구와 SIMULATION이다. REAL 자동 구동은 BLOCKED다. 아래 명령은 커밋 이후 PC 저장소 루트에서 실행하는 패키징 예시다. 원격 전송은 현장 담당자가 대상 호스트를 확인한 뒤 수행한다.

```powershell
git archive --format=tar --output=repair-arm.tar HEAD hardware/arm_capture.py agv/drivers/arm agv/vendor/SCSCtrl/LICENSE agv/vendor/SCSCtrl/__init__.py agv/vendor/SCSCtrl/scservo_sdk
scp repair-arm.tar USER@JETSON:~/
```

최소 패키지는 TTLServo.py와 실행기를 제외한다. Mock 및 공통 테스트까지 실행하려면 위 git archive의 HEAD 뒤 경로 목록을 hardware/arm_capture.py agv common simulator tests/arm tests/integration 으로 교체한다. Jetson에서는 새 폴더에 풀고 일반 사용자로 확인한다.

```bash
mkdir ~/repair-arm-check && cd ~/repair-arm-check && tar -xf ~/repair-arm.tar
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
mkdir -p ~/repair-arm-measurements
python3 -B -m hardware.arm_capture --read-scs --port "${ARM_PORT:?}" \
  --ids "${BASE_ID:?}" "${SHOULDER_ID:?}" "${ELBOW_ID:?}" "${GRIPPER_ID:?}" \
  --label home-candidate-01 --output ~/repair-arm-measurements/home-01.json
python3 -m json.tool ~/repair-arm-measurements/home-01.json
```

4. UART에는 조회 요청만 보낸다. 100ms 간격을 두고 4축을 순차 조회해 3회 위치가 동일하고 속도가 모두 0일 때만 새 JSON을 저장한다. 통신 실패·장치 오류·변화 감지 시 재시도 전에 원인을 확인한다. 기존 파일을 덮어쓰지 않는다. 순차 표본만으로 실제 정지나 이동 안전을 인증할 수 없다.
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

## 실측 대기

| 기록 항목 | 현재 값 |
|---|---|
| 장치, 측정자, 일시, 자세 사진 | 미확정 |
| base, shoulder, elbow, gripper ID 및 원시 범위, 속도 상한, 개폐 폭 | null (ID 1~4 후보, 카메라 5 제외) |
| HOME, 이동 안전 자세, 경로별 충돌 여유 | null |
| 공통 FRONT 거리와 전후·좌우 허용치(cm), yaw 허용치(deg) | null |
| EQ-01 버튼 중심 높이·좌우 위치·돌출량(cm), 행정 및 작동 힘 | null |
| EQ-02 창 중심 높이·좌우 위치·돌출량·폭·높이(cm), 도구 치수 | null |
| 반복 시험, 실패, 공통 도킹 가능 여부 | NOT_TESTED |

[공통 좌표](../INTERFACE_CONTRACT.md)에 따라 본체 앞면부터 설비 전면까지 측정하고 목표 거리에서 AGV 쪽 돌출량을 빼 접촉 거리를 구한다. 좌측과 반시계 방향이 양수다. 두 설비에서 같은 거리와 오차 범위가 가능한지 각각 검증한 뒤 05에 전달한다. 불가능하면 04와 설비별 프로필을 검토한다. 현재 calibrated=false, home_pose=null을 유지한다.

현장 담당자 승인과 물리 전원 차단 수단 확보 후 정지 수단부터 검증한다. 단일 관절, 안전 자세, 공중 경로, 모형 버튼과 사전 장착 도구 접촉 순으로 확인한다. 설비별 반복 5회를 목표로 매회 정차 오차, 접촉 결과, 실패와 충돌 여유를 기록한다.
