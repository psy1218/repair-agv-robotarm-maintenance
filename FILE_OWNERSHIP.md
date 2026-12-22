# 파일 소유권 관리표
| 경로 | 단독 수정 담당 |
|---|---|
| AGENTS.md, common/, docs/INTERFACE_CONTRACT.md, docs/MQTT_PROTOCOL.md | 04 |
| central/, tests/central/ | 01 |
| equipment/, tests/equipment/ | 02 |
| agv/arm_controller.py, agv/pose_manager.py, agv/drivers/arm/, agv/vendor/SCSCtrl/, agv/tasks/, hardware/, tests/arm/ | 03 |
| agv/main.py, agv/mqtt_client.py, agv/state_machine.py, agv/task_executor.py, agv/navigation_adapter.py, simulator/, tests/integration/ | 04 |
| agv/autonomous_driving/, tests/navigation/, tools/calibrate_bev.py, tools/calibrate_hsv.py, tools/test_motor.py, tools/calibrate_docking.py, scripts/run_navigation.sh | 05 |
| docs/agents/ARM* | 03 |
| docs/agents/NAVIGATION*, docs/agents/DOCKING_GUIDE.md | 05 |
| 루트 README, CI, 공통 실행 스크립트 | 04 |

모든 담당자는 읽기 가능. 미지정 파일은 Agent 04에 소유권 요청. 담당 범위 중첩 시 구체적인 경로 우선. 공통 변경 요청은 CR 번호/이유/영향/호환성/테스트/승인 기록. 소유자 승인 없이 수정하지 않는다. 병합 충돌은 해당 소유자가 해결. 각 브랜치는 공통 계약 기준 커밋에서 시작하며 공통 변경을 정기적으로 반영한다.
