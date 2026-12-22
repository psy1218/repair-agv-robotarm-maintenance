# 실행 및 통합 순서
## 1. 준비
통합 저장소에서 git status 확인. 기존 작업 보존. 이 패키지의 AGENTS.md를 루트에, 나머지 문서는 docs/agents/에 배치(기존 파일은 비교 후 병합). Agent 04에게 공통 계약 확정 요청. 기존 자율주행 저장소 인수 방식은 정인과 합의.

## 2. 병렬 작업 환경
아래는 깨끗한 통합 저장소에서 브랜치가 아직 없을 때의 예시. 실제 경로와 브랜치 확인 후 실행.
```bash
git worktree add -b feature/integration ../repair-integration HEAD
# Agent 04가 계약을 커밋한 뒤 통합 저장소에서 실행
git worktree add -b feature/central ../repair-central feature/integration
git worktree add -b feature/equipment ../repair-equipment feature/integration
git worktree add -b feature/arm ../repair-arm feature/integration
git worktree add -b feature/navigation ../repair-navigation feature/integration
```
각 에이전트에 AGENTS.md, FILE_OWNERSHIP.md, 해당 Agent 파일, 확정 계약을 전달. 정인이 다른 PC를 사용하면 worktree 대신 공유 원격 브랜치를 push/clone하여 작업. 공통 계약 동결 전에도 센서/팔 실측 및 기존 주행 코드 검증 가능.

## 3. 날짜별 목표 (KST)
| 날짜 | 소윤 | 정인 | 통합 게이트 |
|---|---|---|---|
| 12/20 | 계약, MQTT 왕복, 팔 실측, ESP32 센서/버튼 | 환경/AI/BEV/모터 검증 | 공통 계약 및 도킹 기준 |
| 12/21 | Qt/큐, E202 청소, E201 RESET | 실제 AI 주행, HSV, 목적지 | 각 모듈 단독 테스트 |
| 12/22 | 복구 판정, 전체 통합 | 도킹 및 통합 | E202 우선 실제 사이클, E201 및 동시 고장 |
| 12/23 | 영상/PPT/제출 | 최종 검증/영상 | 기능 동결, 실패 및 한계 명시 |

## 4. 병합 및 실행
계약→Agent 01/02/03/05 단위 테스트→소유자 리뷰→Agent 04 통합 브랜치에 순차 병합→mock 통합 테스트→실물. 실제 실행 명령은 각 담당 README에 기록하고 Agent 04가 검증된 명령만 루트 실행 가이드에 반영한다. 브로커→중앙→설비→AGV 순서로 연결 확인. STOP 및 물리 차단 검증 후 실제 구동. E202 단독→E201 단독→동시 고장→장애/중단 테스트. 최종 main 병합은 검증 후 사용자 승인.

## 5. 마감 대응
자동 도구 파지 실패 시 사전 장착, 도킹 실패 시 사용자 확인 수동 정렬, AI 주행 실패 시 수동 이동으로 유지보수 통합만 검증. 실제 자동 기능 완료로 보고하지 않는다. 교육 필수 요구 미충족은 별도 표시. 22일 전체 사이클 확보를 목표로 하고 23일 신규 기능 추가 최소화.
