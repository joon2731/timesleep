# AI 공통 프로젝트 컨텍스트

GPT·Claude·Gemini·Codex가 같은 문서 기준으로 수면감지 시스템을 이해하기 위한 진입점이다. 도구별 프로젝트 설명을 별도로 복제하지 않는다.

## 현재 문서를 읽는 방법

현재 문서는 통합 계획서를 분리한 것이며 구현·실험 완료 보고서가 아니다. 확정·초안·TBD는 각 담당 문서의 표시를 따른다. 프로젝트의 구체적인 내용과 결정사항은 아래 원문 위치에서 읽는다.

| 확인할 질문 | 단일 기준 문서 |
| --- | --- |
| 무엇을 만들고 어디까지 구현하는가? | [PROJECT](docs/PROJECT.md) |
| 데이터가 어떻게 흐르고 어떤 모듈이 담당하는가? | [ARCHITECTURE](docs/ARCHITECTURE.md) |
| 어떤 장비를 연결하고 무엇을 확인해야 하는가? | [HARDWARE](docs/HARDWARE.md) |
| 모듈 간 데이터 계약은 무엇인가? | [DATA_SCHEMA](docs/DATA_SCHEMA.md) |
| 무엇을 실험하고 어떤 기준이 미결정인가? | [EXPERIMENT](docs/EXPERIMENT.md) |
| 어떤 선택이 확정되었고 왜 선택했는가? | [ADR](docs/adr/README.md) |
| 어떻게 환경을 맞추고 협업하는가? | [README](README.md) |

작업 전 [AGENTS](AGENTS.md)를 읽고, 해당 작업의 담당 문서와 관련 ADR을 확인한다. 이 파일은 탐색 컨텍스트만 유지하며 사양·임계값·설치 절차를 중복 보관하지 않는다.
