# 2026-12-20 Agent 04 통합 현황

PJT 루트에는 명세서 9개만 있었고 Git 저장소와 기존 테스트는 없었다. 기존 Agent별 명세를 보존하고 CR-04-001을 추가했다.

```powershell
python3.12 -B -m unittest discover -s tests/integration -v
python3.12 -B -m simulator.scenario_runner
```

Python 3.12.16 Mock으로 NAV-I01~I18과 추가 10건 PASS. 최초 I16은 모드 불일치에서 접수 전 ABORTED가 되어 실패했다. 사전 검사로 수정한 뒤 재실행했다. 두 시나리오는 가상 센서와 중앙 검증 응답을 사용한다. I01은 수동 프레임 공급 전에 접수가 끝나는지, I18은 동시 요청 중 하나만 접수되는지 확인한다.

HARDWARE_NOT_TESTED. 정지 성능, 도킹 정확도, 팔 접촉 및 실제 모터·서보는 NOT_TESTED. Jetson Python 3.6 런타임, 실제 추론 중 STOP 지연, 네트워크 MQTT, ESP32 복구, 별도 저장소와의 호환성도 미검증이다. 실기 전 03 실측, 05 정지 피드백과 부호 검토, 01 중앙 회신 계약, 현장 승인 및 물리 전원 차단 수단이 필요하다.
