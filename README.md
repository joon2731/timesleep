# 수면감지 시스템

수면감지 시스템. 팀원이 같은 실행 환경과 데이터 규격으로 개발하고, 개별 기능을 하나의 시스템으로 통합하기 위한 프로젝트다.

현재 문서는 기존 통합 계획서를 역할별로 이전한 기준이다. 하드웨어와 출력 방식은 확정되어 있으며, 개발 도구와 데이터 규격은 검증 후 고정할 초안이다. 구현 완료나 실험 성공을 의미하지 않는다.

## 문서 안내

| 문서 | 담당 내용 |
| --- | --- |
| [PROJECT](docs/PROJECT.md) | 목적, 범위, 핵심 기능, 현재 범위 밖의 항목 |
| [ARCHITECTURE](docs/ARCHITECTURE.md) | 시스템 흐름과 모듈 역할 초안 |
| [HARDWARE](docs/HARDWARE.md) | 센서·보드·부저 역할, 연결 확인 사항 |
| [DATA_SCHEMA](docs/DATA_SCHEMA.md) | 모듈 간 공통 데이터 형식 초안 |
| [EXPERIMENT](docs/EXPERIMENT.md) | 개발·검증 순서, 실험과 결과 기록 형식 |
| [ADR 목록](docs/adr/README.md) | 기술 선택의 상태, 근거, 변경 이력 |
| [앱 ↔ 보드 연결 계획](docs/APP_BOARD_CONNECTION_PLAN.md) | 앱과 보드 연결 구현 단계 (초안) |
| [sleepai-app](sleepai-app/README.md) | 앱 프로토타입(React + Capacitor), 가짜 보드 서버, SmartThings Edge Driver |
| [AI_CONTEXT](AI_CONTEXT.md) | 모든 AI 도구가 공유할 문서 탐색 컨텍스트 |
| [AGENTS](AGENTS.md) | AI 에이전트의 저장소 작업 규칙 |

## 개발환경과 시작하기

개발환경 제안과 확정 조건은 [ADR-0002](docs/adr/0002-development-environment.md)를 따른다. 개발 PC의 운영체제와 편집기는 자유롭게 선택하되, 통합 확인은 라즈베리파이에서 수행한다.

아직 검증된 설치 절차와 실행 진입점은 없다. 아래는 환경 구성 후 따를 순서이며, 지금 실행 가능한 설치 안내로 간주하지 않는다.

1. [장비 연결 확인 사항](docs/HARDWARE.md)에 따라 실물과 센서·부저 연결을 확인한다.
2. 라즈베리파이에서 센서 연결과 필수 라이브러리 실행을 검증하고 아래 버전 표에 기록한다. OS와 장치 드라이버 설정도 이곳에 기록한다.
3. 아래 공유 파일을 구성한 뒤 팀원은 저장소를 받아 `uv sync --locked`로 의존성을 맞춘다.
4. 실행은 `uv run`을 사용한다. 실제 진입 명령은 검증 후 이 문서에 하나로 정리한다.
5. 다른 팀원이 이 문서와 연결 안내만으로 환경을 구성하고 샘플 프로그램을 실행하는지 확인한다.

| 공통 실행 기준 | 검증된 값 |
| --- | --- |
| 라즈베리파이 OS 이미지 | TBD |
| Python 정확한 패치 버전 | TBD — 후보와 상태는 ADR-0002 참조 |
| uv 버전 | TBD |
| 필수 패키지와 잠금 버전 | TBD |
| OS·장치 드라이버 설정 및 설치 명령 | TBD |
| 실제 실행 진입 명령 | TBD |

| 구성할 공유 파일 | 관리 내용 |
| --- | --- |
| `.python-version` | 검증한 Python 정확한 버전 |
| `pyproject.toml` / `uv.lock` | 의존성 선언과 잠금 버전. 변경 시 함께 공유 |
| `.env.example` / `.gitignore` | 설정 항목 예시 제공. 실제 토큰, `.env`, `.venv` 및 개인 로그는 제외 |

`.gitignore`는 최초 GitHub 업로드 준비 시 추가했다. 나머지 설정 파일은 아직 생성하지 않았다. 각자 임의로 설치한 패키지에 실행을 의존하지 않는다.

## 팀 협업

기능별 브랜치에서 작업하고 PR로 통합하는 방식을 기본안으로 둔다. 패키지 추가·업데이트와 공통 데이터 형식 변경은 코드와 관련 문서를 함께 수정한다. 공유 샘플과 인증 정보 취급은 [실험 자료 원칙](docs/EXPERIMENT.md#자료와-검증-원칙)을 따른다.

에이전트에게 pull을 맡기면 [Pull 후 문서 확인과 상황 업데이트](AGENTS.md#pull-후-문서-확인과-상황-업데이트)까지 수행한다. 직접 pull한 뒤에는 에이전트에게 pull했음을 알려 같은 절차를 요청한다.

## AI 도구별 공통 규칙 연결

규칙 본문은 [AGENTS.md](AGENTS.md) 한 곳에서 관리한다. 아래 연결 파일도 저장소에 함께 공유한다.

| 도구 | 연결 방식 |
| --- | --- |
| Codex | 저장소 루트의 `AGENTS.md` 사용 |
| Claude Code | [CLAUDE.md](CLAUDE.md)의 `@AGENTS.md` import |
| Antigravity IDE | [.agents/rules/shared-project-rules.md](.agents/rules/shared-project-rules.md)에서 공통 규칙 참조, Always On 활성화 선언 |

팀원은 프로젝트 루트를 열고 새 세션에서 “공통 규칙을 읽고 pull 후 수행할 절차를 요약해줘. Git 명령은 실행하지 마.”라고 요청해 적용 여부를 확인한다. Claude Code에서는 `/context`의 Memory files에서 `CLAUDE.md`를 확인한다. Antigravity에서는 Customizations → Rules에서 `shared-project-rules`가 Always On인지 확인하고, 다르게 표시되면 Always On으로 설정한다. 이 안내 작성 시 각 팀원의 앱에서 실제 로드 여부까지 검증하지는 않았다.

연결 방식 참고: [Claude Code 공식 문서](https://code.claude.com/docs/en/memory#agentsmd), [Antigravity 공식 문서](https://antigravity.google/docs/rules-workflows). Git 인증과 명령 실행 권한은 각 팀원의 환경에서 설정한다.

## 문서 기준과 이전 산출물

상세 내용은 위 표의 담당 문서 한 곳에서 관리하고 다른 문서는 링크로 참조한다. `output/팀_개발환경_기본계획.docx`는 이전 계획서의 보관 산출물이며 현재 기준 문서는 아니다. 기존 생성 스크립트의 산출물을 현행 문서에 덮어쓰지 않는다.

문서화 방식만 [d-connect README](https://github.com/dongwandev/d-connect/blob/main/README.md)의 문서 입구와 역할별 링크, [ADR 예시](https://github.com/dongwandev/d-connect/blob/main/docs/adr/0001-tech-stack.md)의 상태·컨텍스트·결정·대안·결과 구성을 참고했다. 프로젝트 내용과 기술 선택의 근거는 기존 수면감지 시스템 계획서다.
