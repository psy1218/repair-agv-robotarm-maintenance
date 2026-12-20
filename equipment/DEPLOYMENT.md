# Agent 02 · ESP32 현장 배포 및 인수 절차

**HARDWARE_NOT_TESTED**. EQ-01과 EQ-02는 각각 독립 보드다. 모형 설비만 대상으로 한다. 실물 작업은 현장 승인, 전원 차단 수단, 실제 인터록과의 분리 확인 후 진행한다. 검증 중 중앙 자동 배정과 AGV·팔 구동은 차단한다.

## 1. 준비물과 배선 기록

공통으로 설비당 ESP32 보드 1개, USB 데이터 케이블, 보드 사양에 맞는 전원, 테스트 배선과 단자, 전압계, 외부 바이어스 및 신호 조정 부품, 정상 여부를 디지털 신호로 출력하는 진단 회로가 필요하다. 보드 모델·회로·저항값은 미확정이다. 중앙 측에 Wi-Fi, MQTT 브로커와 접근 가능한 NTP 서버를 준비한다.

- EQ-01은 고장 버튼과 RESET 버튼 각 1개, 별도 복구 허가 입력, 경고 LED와 전류 제한 회로를 준비한다.
- EQ-02는 아크릴 또는 PET 검사창, 교체 필름, 일정한 광원과 구동 회로, 아날로그 광센서와 신호 변환 회로, 차광 구조, 오염 시료 및 청소 도구를 준비한다. 광원은 현재 펌웨어의 GPIO 제어 대상에서 제외된다.

전원을 끈 상태에서 배선도를 작성한다. 아래 칸에 실측 결과를 남긴다. 입력은 외부 바이어스가 있는 INPUT 방식이다. 실물 보드의 전원·신호 기준, 허용 입력 범위, 예약 핀, 부팅 조건, 출력 가능 여부를 보드 자료로 대조한다. 소프트웨어 핀 검사는 이 확인을 대체하지 않는다.

| 설비 | 연결 신호 → 설정 키 | GPIO | 전압 범위 | 활성값 |
|---|---|---|---|---|
| 각각 | 전원 및 신호 기준 GND | 해당 없음 | 미측정 | 해당 없음 |
| 각각 | 진단 정상 출력 → diagnostic, healthyLevel | 미정 | 미측정 | 미정 |
| EQ-01 | 고장 버튼 → trip, tripLevel | 미정 | 미측정 | 미정 |
| EQ-01 | 물리 RESET → reset, resetLevel | 미정 | 미측정 | 미정 |
| EQ-01 | 모형 복구 허가 → safe, safeLevel | 미정 | 미측정 | 미정 |
| EQ-01 | led, ledLevel → 경고 표시 회로 | 미정 | 미측정 | 미정 |
| EQ-02 | 광센서 아날로그 출력 → adc | 미정 | 미측정 | 방향 미정 |

각 보드의 진단 입력은 단선·전원 상실 시 정상으로 읽히지 않는지 확인한다. GPIO를 고정된 정상값에 연결하지 않는다. 해당 진단 회로가 없으면 원시 로그까지만 사용한다. EQ-02는 실제 보드에서 Wi-Fi와 함께 사용할 수 있는 ADC 채널인지 확인한다.

## 2. 배포 파일과 설정

빌드 PC에는 해당 설비의 equipment_e201 또는 equipment_e202 스케치 폴더, equipment/Repair 전체, equipment/config.example.h가 필요하다. ESP32에는 해당 스케치의 컴파일 결과만 기록한다. Python, Zig, common, 테스트 코드는 장치에 배포하지 않는다. 검증 환경은 Arduino-ESP32 3.3.2다. 실제 보드의 FQBN과 USB 포트를 별도로 확인한다.

저장소 루트 PowerShell에서 실행한다. 두 보드에 **서로 다른 로컬 설정**을 사용한다. 기존 로컬 설정을 덮어쓰지 않는다.

```powershell
$cli = "$env:LOCALAPPDATA\Programs\Arduino IDE\resources\app\lib\backend\resources\arduino-cli.exe"
& $cli core list
& $cli board list
if (!(Test-Path equipment/Repair/config.local.h)) {
  Copy-Item equipment/config.example.h equipment/Repair/config.local.h
}
git check-ignore equipment/Repair/config.local.h
```

1. 해당 보드 GPIO와 활성 레벨(0 또는 1)을 입력한다. 중복 핀 금지. sampleMs는 실제 입력의 최소 지속 시간을 구별할 수 있게 측정해 정한다. 배선 확인 후 wiringChecked만 켠다. publishReal과 commissionNormal은 끈다.
2. 처음에는 diagnostic=-1로 원시 로그를 수집할 수 있다. 이 경우 sensor_valid는 false다. 진단 회로 확인 후 diagnostic과 healthyLevel을 입력한다. EQ-01은 debounceMs=0에서도 원시 로그를 수집할 수 있다.
3. 아래 보정을 끝낸 뒤 ssid, password, brokerUri, ntp를 현장 값으로 채운다. brokerUri에는 브로커 URI와 포트를 넣는다. 별도 인증서 설정은 구현되지 않았다. 01과 heartbeatMs(기본 5000), priority(기본 2), 브로커 접근 조건을 확인한다. 자격 증명이 들어간 설정, 빌드 캐시, 바이너리를 공유하거나 커밋하지 않는다.
4. 실제 배포 승인 후에만 publishReal을 켠다. EQ-01의 빈 NVS는 현장에서 정상 상태, 두 버튼 해제, 허가와 진단 입력을 확인한 뒤 최초 한 번만 commissionNormal=true로 초기화한다. 초기화 후 즉시 false로 다시 빌드·배포한다. 저장된 고장을 지우기 위해 NVS를 초기화하지 않는다.

## 3. 빌드 및 현장 전용 명령

아래 블록은 한 보드씩 실행한다. 설정 변경 때마다 다시 빌드한다. 검증용 tests/equipment/build_check.py는 합성 설정으로도 컴파일하므로 그 결과를 장치에 쓰지 않는다.

```powershell
$model = Read-Host 'e201 또는 e202'
if ($model -notin 'e201','e202') { throw '설비 선택 오류' }
$fqbn = Read-Host '보드별 FQBN'
$port = Read-Host '확인한 COM 포트'
$sketch = "equipment/equipment_$model"
$out = Join-Path $env:TEMP ("repair-" + $model + "-" + [guid]::NewGuid())
& $cli compile --fqbn $fqbn --library equipment/Repair --output-dir $out $sketch
if ($LASTEXITCODE -ne 0) { throw '빌드 실패' }
```

다음 명령은 **이번 검증에서 실행하지 않았다**. 현장 담당자가 보드·설비·포트·설정·빌드 성공을 대조하고 승인받은 뒤 사용한다.

```powershell
& $cli upload --fqbn $fqbn --port $port --input-dir $out $sketch
if ($LASTEXITCODE -ne 0) { throw '업로드 실패' }
& $cli monitor --port $port --config baudrate=115200
```

## 4. 보정과 합격 기준

1. 직렬 로그는 경과 ms, 상태, 유효성, JSON 순서다. 앞의 쉼표 세 개만 구분자로 사용한다. [측정 양식](calibration/measurements.csv)에 조명, 위치, 시료, 시간과 값을 기록한다. 로컬 로그에는 UTC와 boot_id가 없으므로 동기화 전에는 해당 칸을 비워 둔다.
2. EQ-01은 반복 누름·해제에서 최대 바운스와 최소 의도 누름 시간을 측정한다. 그 사이에서 debounceMs를 정하고 실제 샘플 간격으로 재시험한다. 정상 중 RESET, 두 버튼 동시 입력, 허가 해제, 진단 실패, RESET 유지 상태에서 허가 재진입을 확인한다. 고장은 유지되고 허가·진단 정상과 버튼 해제가 안정된 뒤 새 물리 RESET만 복구해야 한다.
3. EQ-02는 암전, 청결, 단계별 오염, 청소 후, 주변광 변화와 패드 가림을 반복 측정한다. [계산식과 필드 순서](README.md#배선-및-보정)에 따라 calibration을 설정한다. low/high는 포화와 비정상 측정을 제외하는 경계다. clean과 dark의 차이에 direction을 곱한 값이 양수여야 한다. 빛이 증가할수록 ADC가 작아지면 direction=-1이다. 측정 분포가 겹치면 배치·차광부터 재검토한다.
4. 복구 감소율은 고장 감소율보다 작게 설정한다. alpha와 count는 노이즈와 반응 시간을 함께 측정해 정한다. 경계 진동, 포화, 진단 단선 및 정상 복귀를 시험한다. 단선 때 이전 상태 유지와 sensor_valid=false, 복귀 때 연속 count개 확인 전 유효 NORMAL 금지를 확인한다. 실측 전 임계값은 확정하지 않는다.
5. [Agent 03 전달표](calibration/AGENT_03.md)에 접촉 범위, 작동력, 센서 검출점과 사각지대를 기록한다. 사람의 물리 RESET 및 필름 청소로 단독 복구를 검증한다.

## 5. MQTT 인수 시험

승인된 격리 브로커에서 01과 함께 진행한다. 구독 예시는 아래와 같다.

```powershell
mosquitto_sub -h $brokerHost -p $brokerPort -q 1 -v -t 'repair/equipment/+/status' -t 'repair/equipment/fault'
```

- brokerHost와 brokerPort는 현장 주소와 포트다. UTC 동기화 및 첫 유효 관측 전에는 신규 정상 상태가 없어야 한다. 과거 retained 상태와 새 관측을 구분한다.
- 각 설비의 상태 heartbeat, UTC, boot_id, 증가하는 sequence를 확인한다. 고장마다 하나의 event_id를 확인한다. 재구독 시 status만 retained로 수신하고 fault 재전송은 동일 ID로 중복 제거한다.
- Wi-Fi 단절 중 고장 유지 및 복구를 각각 시험한다. 재접속 시 현재 상태를 확인한다. 재부팅 후 boot_id 변경, 미복구 event_id 유지와 새 고장 중복 생성 방지를 확인한다. 저장된 고장은 재부팅 후 status로 복원되며 fault 재발행은 보장되지 않는다.
- NTP 실패, 진단 무효, 오래된 retained 상태, NVS 오류 시 중앙에서 복구 판정을 하지 않는지 확인한다. 실제 작업 완료 판정은 01이 작업 이후의 유효한 NORMAL로 검증한다. 실패 시 REAL 배포를 중단하고 로그와 재현 조건을 남긴다.
