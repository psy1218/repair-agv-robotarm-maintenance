# Agent 03 로봇팔 인계

**HARDWARE_NOT_TESTED** · 기준 680b694 · 실측 및 실기 시험 0회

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
