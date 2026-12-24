# RE:PAIR

**스마트팩토리 관제·자율주행 로봇팔 기반 설비 복구 시스템**

고장을 알리는 데서 끝나지 않고, 로봇이 설비를 찾아가 고친 뒤 **정말 정상으로 돌아왔는지 센서로 확인**합니다.

SSAFY 16기 서울 20반 임베디드 관통 프로젝트 · 2026년 11월 ~ 12월

**[▶ 시연 영상 보기](https://youtu.be/NOznszkJdnY)**

![설비 1과 설비 2, 장애물, 로봇을 놓은 시연 공간](docs/images/layout1.jpg)

## 무엇을 하나요

고장 감지 → 작업 배정 → 자율주행 → 도킹 → 로봇팔 작업 → 센서로 복구 확인

| 설비 | 고장 | 로봇이 하는 일 | 복구 확인 |
|---|---|---|---|
| 설비 1 (EQ-01) | E201 보호 정지 | RESET 버튼 누르기 | ESP32의 설비 상태 신호 |
| 설비 2 (EQ-02) | E202 검사창 오염 | 스펀지로 창 닦기 | 카메라로 창을 다시 검사 |

| 설비 1 | 설비 2 |
|---|---|
| <img src="docs/images/eq01_reset.jpg" width="360" alt="RESET 버튼이 있는 설비 1"> | <img src="docs/images/eq02_window.jpg" width="360" alt="검사창과 스펀지 거치대가 있는 설비 2"> |

설비는 직접 모델링해 3D 프린터로 만든 모형입니다.

## 시스템 구조

```mermaid
flowchart LR
    E1["설비 1<br/>ESP32 · 버튼 · LED"] <-->|MQTT| C["중앙 관제<br/>Raspberry Pi 5 · 터치 LCD"]
    E2["설비 2<br/>Raspberry Pi · 카메라"] -->|HTTP 영상 · 오염도| C
    C <-->|MQTT 명령 · 상태 · 결과| A["AGV<br/>Jetson Nano JETANK · 로봇팔"]
    A -.->|버튼 누르기| E1
    A -.->|창 닦기| E2
```

| 부분 | 기술 |
|---|---|
| 중앙 관제 | Python, PySide2 / PySide6(Qt), Mosquitto, SQLite |
| 설비 1 | ESP32, C++(Arduino) |
| 설비 2 | Pi Camera Module 3, OpenCV |
| 자율주행 | LR-ASPP + MobileNetV3 바닥 인식, TensorRT, 카메라 기반 위치 추정, A* |
| 통신 | MQTT, HTTP, JSON Schema |
| 제작 | Bambu Studio, Bambu Lab H2S |

## 주요 기능

### 공장 관제

![두 설비가 동시에 고장 나 로봇이 설비 1에 도킹하는 관제 화면](docs/images/dashboard.jpg)

- 공장 지도, 설비 상태, 로봇의 작업 단계를 한 화면에서 봅니다.
- 두 설비가 동시에 고장 나면 설비 1을 먼저 처리하고 설비 2는 대기시킵니다.
- 응답이 없거나 신호가 끊기면 멈춤을 요청하고, 사람이 확인할 때까지 다음 작업을 배정하지 않습니다.
- **로봇이 성공을 보고해도 바로 완료로 처리하지 않습니다.** 그 뒤에 설비가 보낸 새 정상 신호가 있어야 완료입니다.

### 카메라 오염 판정

![창을 닦아 오염도가 22.4%에서 0.0%로 바뀐 관제 화면](docs/images/clean_before_after.jpg)

- 깨끗한 창 사진과 지금 화면을 비교해 오염된 면적을 계산합니다. 1% 이상이면 고장, 0.5% 이하이면 정상입니다.
- 설비가 흔들려 화면이 밀려도 배경의 특징점으로 위치를 맞춘 뒤 비교합니다.

> 화면의 `SIMULATION`은 통신 규격의 실행 모드 표시입니다. 위 두 화면은 실제 설비와 AGV를 연결했을 때 찍었습니다.

### 자율주행과 도킹

- 바닥에 선을 그리지 않고 카메라로 바닥을 인식해 이동합니다.
- 설비 배치가 바뀌면 좌표만 바꿔 다시 주행합니다.

## 결과

### 실물 시험

설비와 장애물의 배치를 세 가지로 바꿔 **배치마다 한 번씩** 시험했습니다. 도킹은 6번 모두 성공했습니다.

| 배치 | 결과 |
|---|---|
| 1 | 두 설비를 복구하고 출발 위치로 복귀 |
| 2 | 두 설비를 복구. 출발 위치로 복귀한 기록은 없음 |
| 3 | 도킹과 닦기까지 진행. 얼룩 14.6%가 남았고 돌아오는 길에 멈춤 |

| 배치 2 | 배치 3 |
|---|---|
| <img src="docs/images/layout2.jpg" width="360" alt="설비를 한쪽 벽에 나란히 놓은 배치 2"> | <img src="docs/images/layout3.jpg" width="360" alt="설비를 서로 떨어뜨리고 가운데에 장애물을 놓은 배치 3"> |

### 측정값

| 항목 | 값 | 조건 |
|---|---|---|
| 도킹 좌우 오차 | 평균 0.6cm | 실물 도킹 6번, 로봇 카메라로 측정 |
| 바닥 인식 정확도(IoU) | 58.6% → 97.4% | 카펫 사진으로 재학습하기 전후. 학습에 안 쓴 사진 40장, 자동 라벨 기준 |
| 설비 1 고장이 화면에 표시되는 시간 | 약 1초 | 실제 ESP32, 모의 AGV |
| 깨끗한 창을 오염으로 잘못 본 면적 | 2.66% → 0.15% | 실제 카메라 사진 1장씩 비교 |
| 화면이 밀렸을 때 오염 판정 | 180번 모두 맞음 | 실제 사진을 밀고 기울인 PC 시험 |

### 한계

- 같은 배치를 여러 번 반복하는 시험은 하지 못했습니다.
- AGV가 창 앞에 멈춰 있을 때 얼룩으로 잘못 볼 수 있습니다. 개선한 방법은 PC에서만 한 번 확인했고 장치에는 적용하지 못했습니다.
- 관제의 STOP은 통신으로 보내는 정지 요청입니다. 실제 비상정지 장치를 대신하지 않습니다.
- 모형 설비로 만든 교육용 프로젝트이며, 산업용 안전 인증을 받은 시스템이 아닙니다.

## 팀

| 이름 | 담당 |
|---|---|
| 박소윤 (팀장) · [@psy1218](https://github.com/psy1218) | 중앙 관제, 설비 제작(3D 모델링, ESP32, 카메라 판정), 통신 규격과 통합 |
| 손정인 · [@jeong-inn](https://github.com/jeong-inn) | 자율주행, 도킹, 로봇팔 동작 |
| 하준우 · [@Ha-coding-user](https://github.com/Ha-coding-user) | 바닥 인식 기본 모델, A* 주행 초기 버전 |

코드 작성에는 AI 도구(Claude Code)를 활용했습니다.

## PC에서 실행하기

로봇이나 설비 없이 모의 장치로 관제 화면을 볼 수 있습니다. Python 3.12 기준이며, 저장소 루트에서 실행합니다.

```powershell
git clone https://github.com/psy1218/repair-agv-robotarm-maintenance.git
cd repair-agv-robotarm-maintenance
python -m venv central/.venv
central/.venv/Scripts/python.exe -m pip install "paho-mqtt>=2,<3" PySide6-Essentials opencv-python numpy jsonschema
central/.venv/Scripts/python.exe -m central.demo
```

자동 시험:

```powershell
central/.venv/Scripts/python.exe -m unittest discover -s tests/central
central/.venv/Scripts/python.exe -m unittest discover -s tests/integration
```

실제 장치 설정은 [관제 Pi 배포](central/PI5.md)와 [설비 안내](equipment/README.md)를 참고하세요.

## 저장소 구성

| 폴더 | 내용 |
|---|---|
| [central](central) | 중앙 관제 화면, 작업 배정, 이력 |
| [equipment](equipment) | 설비 1 펌웨어, 설비 2 카메라 판정 |
| [agv](agv) | AGV 작업 실행과 로봇팔 제어의 초기 코드 |
| [agv-autonomous-driving](agv-autonomous-driving) | 바닥 인식과 자율주행. 12월 20일 버전 |
| [common](common) | 공통 통신 형식과 검사 코드 |
| [simulator](simulator), [tests](tests) | 모의 장치와 자동 시험 |
| [docs](docs) | 구조, 통신 규격, 치수, 3D 모델 |

> 시연에 쓴 최종 자율주행, 도킹, 로봇팔 코드는 아직 이 저장소에 없습니다.

**더 보기:** [MQTT 통신 규격](docs/interfaces/MQTT_FINAL_2026-12-23.md) · [3D 모델](docs/agents/H2S) · [로봇 치수](docs/agents/JETANK_MEASUREMENTS.md) · [협업 규칙](CONTRIBUTING.md)
