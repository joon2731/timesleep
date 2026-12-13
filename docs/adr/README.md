# 기술 결정 기록 (ADR)

현재 구조와 사양은 담당 문서가 관리하고, ADR은 중요한 선택의 상태·배경·이유와 변경 이력을 관리한다. 단순 작업 목록이나 모든 TBD에 대해 ADR을 만들지 않는다.

| 번호 | 주제 | 상태 |
| --- | --- | --- |
| [0001](0001-hardware-and-outputs.md) | 기본 하드웨어와 출력 방식 | Accepted — 기존 확정 사항 이관. 부저 알람은 0003, 기본 센서는 0007로 대체 |
| [0002](0002-development-environment.md) | 공통 개발환경 | Proposed — 기존 초안 이관, 검증 후 고정 |
| [0003](0003-outputs-and-smartthings.md) | 출력 방식 변경과 SmartThings 연동 | Accepted — 0001의 부저 알람 대체 |
| [0004](0004-app-framework.md) | 앱 프레임워크 (React + Capacitor) | Accepted — 2026-11-16 |
| [0005](0005-sleep-inference-location.md) | 수면 추론 위치 (보드) | Accepted — 2026-12-01. 알고리즘은 개발 중 |
| [0006](0006-wifi-onboarding-ble.md) | 보드 첫 Wi-Fi 연결 방식 (BLE) | Proposed — 2026-12-01. Pi BLE 검증 후 확정 |
| [0007](0007-sensor-iwr6843.md) | 센서: IWR6843ISK-ODS 사용 (MR60BHA2 미도착) | Accepted — 2026-12-01. 0001의 기본 센서 대체 |
| [0008](0008-offline-settings-edit.md) | 연결이 끊긴 동안 설정 변경 허용 (다음 연결 때 반영) | Accepted — 2026-12-01. 설계서 3장 규칙 변경 |
| [0009](0009-app-data-copy.md) | 앱에 보드 값 사본 저장 (집 밖 조회) | Accepted — 2026-12-01. 결정사항 '앱은 원본 저장 안 함'·설계서 3·10장 규칙 변경 |
| [0010](0010-sleep-schedules.md) | 요일별 수면 일정 (애플 건강 방식) | Accepted — 2026-12-08. `/settings` 형식 변경. 수면 목표 하나 + 요일별 일정, 코칭 부족은 7일 합 |
| [0011](0011-calibration-lying-only.md) | 설치 보정은 누운 상태만 재고, 재실은 침대 칸의 흔들림으로 판정 | Proposed — 2026-12-14 구현. 설계서 8장의 3단계를 한 단계로 변경. 실제 센서 검증 후 확정 |
| [0012](0012-quick-presence-when-not-sleepy.md) | 잠든 것 같지 않을 때는 재실을 3초 창으로 빠르게 판정 | Proposed — 2026-12-14 구현. 보정이 있을 때만. `state`·SmartThings도 빨라짐. 하룻밤 기록 후 확정 |
| [0013](0013-refine-bed-zone-nightly.md) | 침대 칸은 수동 보정을 기준점으로 두고 밤마다 다듬는다 | Proposed — 2026-12-14 구현. 실제 밤의 값으로는 미확인 |

## 작성 방식

`NNNN-short-title.md`로 기록한다. `Proposed`는 제안, `Accepted`는 확정, `Superseded`는 후속 결정으로 대체된 기록을 뜻한다. 기존 문서에 없는 결정일·선택 이유·대안 비교는 추정하지 않고 미기록으로 표시한다. 새 결정이나 기존 결정 변경 시 근거와 관련 문서 링크를 남긴다.

별도 템플릿 파일 대신 아래 공통 구성을 사용한다.

1. 제목, 상태, 결정일(모르면 미기록), 근거 문서.
2. 컨텍스트: 해결할 문제와 제약.
3. 결정 또는 제안: 결정 범위와 담당 사양 문서 링크.
4. 선택 이유와 대안: 실제 기록된 근거만 작성.
5. 결과와 후속 확인: 영향, 검증 필요 사항과 관련 기록 링크.

이 구성은 [d-connect ADR](https://github.com/dongwandev/d-connect/blob/main/docs/adr/0001-tech-stack.md)의 기록 형식만 참고했다.
