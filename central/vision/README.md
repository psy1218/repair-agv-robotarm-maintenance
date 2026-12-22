# E202 · Camera Module 3 독립 관측 시험

**SIMULATION / HARDWARE_NOT_TESTED**. 기구안은 60 × 60 mm 교체식 투명 PET, 검정 지워지는 마커, 극세사 천, 후면 고정 카메라다. 실제 PET·도구·거리·조명·임계값은 미검증이다. JETANK 주행 카메라와 분리한다. 중앙의 영상 줄은 로컬 관측만 표시하며 ESP32 상태, 작업 배정, SUCCESS, VERIFY, 웹 또는 MQTT에 쓰지 않는다. CR-01-001은 계속 검토 대기다.

## Windows PC

저장소 루트에서 실행한다. 기존 가상환경에 라이브러리가 있으면 첫 줄을 생략한다.

```powershell
central/.venv/Scripts/python.exe -m pip install "opencv-python-headless>=4.9,<5" "numpy>=1.26,<3"
central/.venv/Scripts/python.exe -B -m central.demo --vision mock
central/.venv/Scripts/python.exe -B -m unittest discover -s tests/central -p test_vision.py -v
```

합성 영상은 깨끗함 → 검정 20% → 도구 가림 → 오염 유지 → 6.25% 잔존 → 깨끗함을 반복한다. 시연 버튼과는 독립이다. 체크박스는 영상 관측만 보류한다. 촬영이나 로봇팔을 정지시키지 않는다. 저장 영상은 아래 예시처럼 별도 폴더를 사용한다. Qt는 약 4 Hz로 표시하고 파일 끝은 INVALID로 표시한다. 일괄 분석은 각 파일의 결과를 JSON 한 줄로 출력한다.

```powershell
central/.venv/Scripts/python.exe -B -m central.demo --vision saved --vision-config central/vision/config.json --reference clean.png --frames samples
central/.venv/Scripts/python.exe -B -m central.vision.replay central/vision/config.json clean.png samples
```

PNG, JPG, JPEG, BMP 파일을 이름순으로 읽는다. 파일 이름을 0000.png, 0001.png처럼 맞춘다. 같은 사진을 복사해 연속 확인을 통과시키지 않는다. 오프라인 시간은 재생 시각이며 실제 촬영 지연은 collect의 timestamps.csv로 별도 검토한다.

## 분석 규칙 및 예제값

좌상단 원점 픽셀 단위다. `example.json`은 280 × 240 합성 입력에 맞춘 값이다. 설치 후 별도 config.json을 만들어 바꾼다. 보정 결과를 공통 설정에 쓰지 않는다.

| 설정 | 합성 예 | 의미 |
|---|---:|---|
| roi | [60,40,160,160] | x, y, 폭, 높이. 오염 유효 영역만 포함 |
| margin | 10 px | ROI 바깥 네 면의 고정된 무광 기준 띠 |
| pixel_drop | 45 | 8비트 회색조에서 검정 오염으로 보는 밝기 감소량 |
| max_light_shift | 30 | 기준 띠의 중앙값 밝기 이동 허용 한계 |
| max_border_change_pct | 8% | 보정 후 기준 띠 변화 비율 상한 |
| max_bright_pct / max_dark_pct | 8% / 45% | 큰 반사 또는 가림 의심 면적 |
| fault_pct / recover_pct | 12% / 3% | 고장 진입 이상 / 복구 이하 |
| confirm / ttl_sec | 3장 / 1초 | 연속 확인 수 / 프레임 최대 나이와 갱신 공백 기준 |

1. 고정 기준과 현재 프레임을 OpenCV 회색조로 변환한다. 기준 띠에서 현재 밝기와 기준 밝기의 차이 중앙값을 구해 균일 조도 변화를 보정한다. 어두운 기준 또는 과노출된 기준은 거절한다.
2. 보정 후 기준보다 pixel_drop 이상 어두운 ROI 픽셀의 백분율을 dark_pct로 계산한다. mean_change는 보정 후 절대 차이 평균, light_shift는 기준 띠 밝기 이동량이다. 면적은 영상 비율이며 실측 오염 질량이나 청소 효율이 아니다.
3. 연속 확인 전에는 INVALID, 경계 구간에서는 마지막 확정 상태를 유지한다. 시작 또는 오류 직후 경계 구간은 INVALID다. 이상 신호는 연속 횟수를 초기화한다. 과도한 변화는 실제 심한 오염일 수도 있어 수동 확인이 필요하다.
4. 프레임 시간 역전·중복, 직전 8개 관측 영역의 동일 픽셀 체크섬 재사용, 오래된 영상, 크기 불일치, 입력 오류는 무효다. 완전히 동일한 정지 장면도 보수적으로 무효가 될 수 있다. 체크섬은 정지 감지용이다. 카메라 읽기가 멈춰도 UI 타이머에서 만료를 표시한다. 입력 오류가 나면 장치를 확인하고 프로그램을 다시 시작한다.
5. 균일 조명 보정은 국소 그림자, 배경 이동, 초점 이탈, 투명 얼룩을 모두 구분하지 못한다. 작은 검은 도구는 오염으로 오인할 수 있다. 작업 전 체크박스를 켜고 도구와 그림자가 완전히 사라진 뒤 해제한다. 자동 연동에는 별도의 작업 구간 신호가 필요하다.

## 설치 전 준비

- [공식 카메라 사양](https://www.raspberrypi.com/documentation/accessories/camera.html)에서 표준형과 Wide를 확인한다. 최단 초점은 각각 약 10 cm, 5 cm다. Pi 5 쪽 22핀과 모듈 쪽 15핀을 연결하는 [카메라용 케이블](https://www.raspberrypi.com/products/camera-cable/)을 준비한다.
- 렌즈에서 PET까지 표준형 12·15·20 cm, Wide 8·12·15 cm는 **시험 후보**다. 초점 한계와 창 전체가 들어오는 거리는 다르다. 네 모서리와 외곽 띠를 포함하고 미세 선이 선명한 위치를 선택한다. 깊이 조절식 임시 브래킷으로 먼저 시험한다.
- 렌즈 축을 창 중앙에 수직으로 맞추고 PET는 평평하게 고정한다. 창 바깥 네 면에 중간 밝기 무광 띠를 둔다. 후면에서 투명창 너머로 보이는 전면 배경은 밝고 고정되어야 한다. 확산광과 차광판을 사용하며 로봇 경로에 배경판·케이블을 두지 않는다. 통행과 반사를 통제할 수 없으면 후면 배치를 재검토한다.
- JETANK 초기 돌출 13.5 cm와 끝 높이 25.5 cm를 렌즈 거리나 도킹 설정에 대입하지 않는다. 창이나 브래킷을 영구 가공하기 전 시야와 천의 접근 공간을 별도로 확인한다.

## Pi 5 실물 시험 · 현장 승인 후에만 실행

1. 전원을 끄고 분리한 뒤 카메라를 장착한다. 로봇팔과 주행 장치는 시험에 연결하지 않는다. Pi OS에서 아래 명령으로 장치와 패키지를 확인한다. [Picamera2 설치 안내](https://github.com/raspberrypi/picamera2) 및 [카메라 도구](https://www.raspberrypi.com/documentation/accessories/camera-software.html)를 참고한다.

```bash
rpicam-hello --list-cameras
sudo apt install python3-picamera2 python3-opencv python3-numpy
.venv/bin/python -c 'import cv2, numpy, picamera2'
cp -n central/vision/example.json central/vision/config.json
```

2. [Pi5 문서](../PI5.md)의 시스템 패키지를 공유하는 가상환경을 사용한다. 한 번에 한 프로세스만 카메라를 연다. 기본 1280 × 720에서 깨끗한 PET와 테두리를 촬영한다. 아래 수집·재생 명령은 브로커를 사용하지 않는다. 시험 결과는 저장소 밖의 새 폴더에 저장한다.

```bash
cfg=central/vision/config.json
trial="$HOME/e202-trial-01"
.venv/bin/python -B -m central.vision.collect --picamera2 "$cfg" "$trial/clean"
```

3. clean/0019.png를 원본 픽셀 크기로 열어 ROI 좌상단과 폭·높이, 외곽 띠 폭을 재고 config.json을 편집한다. 기준 프레임은 선명도·노출을 직접 확인한 것으로 선택한다. 자동 초점·노출·화이트밸런스 변동을 확인하고 필요 시 현장 검증한 Picamera2 controls 객체를 설정 JSON의 controls에 추가한다. 설정이나 거리, PET 위치를 바꿨다면 새 폴더에 기준부터 다시 촬영한다. 프로그램 재시작 사이에도 설정이 같아야 한다.
4. 검정 마커 오염, 일부 닦음, 천 가림, 완전 제거, 조명 변경을 각각 별도 폴더에 기록한다. 예시는 dirty 한 조건이다. 손으로 수행하고 모터는 구동하지 않는다.

```bash
.venv/bin/python -B -m central.vision.collect --picamera2 "$cfg" "$trial/dirty"
.venv/bin/python -B -m central.vision.replay "$cfg" "$trial/clean/0019.png" "$trial/dirty"
```

5. 각 조건에서 렌즈 거리, 초점, 노출, ROI와 띠, dark_pct 범위, 평균 변화, 무효 사유, 연속 판정 지연, 오탐·미탐을 기록한다. 깨끗한 경우의 상한과 오염 시 하한이 겹치면 조명·배경·기구부터 수정한다. 별도 반복 시험에서 복구 오판과 가림 중 NORMAL이 없는지 확인한 뒤 임계값을 제안한다.
6. 격리된 SIMULATION 브로커에 한해 중앙의 참고 표시를 확인한다. 아래 명령은 실제 카메라를 읽으므로 별도 승인 후에만 사용한다. 중앙의 기존 MQTT 스케줄러도 실행된다. 단독 영상 실험에는 위 collect와 replay만 사용한다.

```bash
.venv/bin/python -B -m central.main --vision picamera2 --vision-config "$cfg" --reference "$trial/clean/0019.png"
```

어댑터는 Picamera2의 동일 요청에서 프레임과 SensorTimestamp를 읽고 [libcamera의 CLOCK_BOOTTIME 기준](https://github.com/raspberrypi/libcamera/blob/main/src/libcamera/control_ids_core.yaml)을 적용한다. 해당 기준과 실제 Pi의 시각 일치, 프레임 간격과 종료 후 재접속은 실물에서 검증해야 한다.
