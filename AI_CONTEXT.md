# AI 공통 프로젝트 컨텍스트

GPT·Claude·Gemini·Codex가 같은 문서 기준으로 수면감지 시스템을 이해하기 위한 진입점이다. 도구별 프로젝트 설명을 별도로 복제하지 않는다.

## 현재 문서를 읽는 방법

현재 문서는 요구사항 명세서 v1.3, 설계 결정사항, 시스템 설계서를 역할별로 요약한 것이며 구현·실험 완료 보고서가 아니다. 서로 다르면 명세서 → 설계 결정사항 → 시스템 설계서 순으로 우선한다. 확정·초안·TBD는 각 담당 문서의 표시를 따른다. 프로젝트의 구체적인 내용과 결정사항은 아래 원문 위치에서 읽는다.

| 확인할 질문 | 단일 기준 문서 |
| --- | --- |
| 무엇을 만들고 어디까지 구현하는가? | [PROJECT](docs/PROJECT.md) |
| 데이터가 어떻게 흐르고 어떤 모듈이 담당하는가? | [ARCHITECTURE](docs/ARCHITECTURE.md) |
| 전달받은 sleep ai 시스템 설계서 원문은 어디에 있는가? | [시스템 설계서](docs/SYSTEM_DESIGN.md) · 2026-11-30 반영본. 그림은 `[그림]` 자리표시만 포함. `[확인 필요]`는 문서끼리 다른 부분 |
| 개발계획서 이후 무엇이 바뀌었고 무엇이 미결인가? | [설계 결정사항](docs/DESIGN_DECISIONS.md) |
| 앱과 보드를 어떻게 연결하는가? | [앱 ↔ 보드 연결 계획](docs/APP_BOARD_CONNECTION_PLAN.md) |
| 앱·가짜 보드·SmartThings 드라이버 코드는 어디에 있는가? | [sleepai-app](sleepai-app/README.md) |
| 어떤 장비를 연결하고 무엇을 확인해야 하는가? | [HARDWARE](docs/HARDWARE.md) |
| 모듈 간 데이터 계약은 무엇인가? | [DATA_SCHEMA](docs/DATA_SCHEMA.md) |
| 무엇을 실험하고 어떤 기준이 미결정인가? | [EXPERIMENT](docs/EXPERIMENT.md) |
| 어떤 선택이 확정되었고 왜 선택했는가? | [ADR](docs/adr/README.md) |
| 어떻게 환경을 맞추고 협업하는가? | [README](README.md) |

작업 전 [AGENTS](AGENTS.md)를 읽고, 해당 작업의 담당 문서와 관련 ADR을 확인한다. 이 파일은 탐색 컨텍스트만 유지하며 사양·임계값·설치 절차를 중복 보관하지 않는다.
