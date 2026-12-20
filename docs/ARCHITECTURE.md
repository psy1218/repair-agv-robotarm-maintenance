# Agent 04 제어 구조

로컬 설정 → TaskExecutor → NavigationService 및 팔 포트. 각 포트의 worker가 센서 프레임을 원자적으로 교체한다. agv/main.py의 supervise는 외부에서 주입한 executor를 기본 최대 50ms 간격으로 감시한다. 종료 이벤트가 오면 abort를 요청한다. 시간 제한은 config.example.json의 navigation_timeout_sec, work_timeout_sec, verification_timeout_sec를 사용한다. 예제 시간은 실물 검증 전 운영 제안이다.

명령 진입점 dispatch, manual_move, tick, stop, abort, set_connected, verified는 같은 RLock을 공유한다. 소유권은 대기 → NAV → ARM → 대기 순이다. 수동 명령은 짧은 유효 기간 후 stop을 요청하고 정지 확인까지 NAV를 유지한다. submit은 즉시 반환하는 큐 삽입 함수이며 구동부도 자체 만료와 watchdog을 적용해야 한다. 모든 실제 구동 경로가 이 게이트를 거쳐야 한다. 프로세스 외부에서 모터를 직접 호출하면 이 잠금으로 막을 수 없다.

FAILED, ABORTED, UNRESOLVED에서는 두 포트에 중단을 요청하고 LOCKED를 유지한다. 중단 접수는 물리 정지 증거가 아니다. 현장 점검과 명시적인 재초기화 전에는 재시작하지 않는다. 자동 HOME은 없다. 메모리 내 중복 기록은 재부팅을 넘지 않으므로 실기 연결 전에 영속 기록과 장치별 watchdog을 별도로 검증한다.

[계약](INTERFACE_CONTRACT.md) · [MQTT 경계](MQTT_PROTOCOL.md)
