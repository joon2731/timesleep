# ADR-0001: 기본 하드웨어와 출력 방식

- 상태: **Accepted** — 기존 확정 사항 이관. "기본 알람: 부저"는 [ADR-0003](0003-outputs-and-smartthings.md)으로, "기본 센서: MR60BHA2"는 [ADR-0007](0007-sensor-iwr6843.md)으로 **Superseded**.
- 결정일: 원문에 미기록.
- 근거: 기존 `팀_개발환경_기본계획.md` §1의 확정 사항. 문서 역할 분리 시 이관했다.
- 관련 문서: [HARDWARE](../HARDWARE.md), [ARCHITECTURE](../ARCHITECTURE.md).

## 컨텍스트

수면감지 시스템의 팀 통합 개발 기준으로, 원문은 하드웨어와 출력 방식을 확정 사항으로 명시했다.

## 결정

- ~~기본 센서: MR60BHA2.~~ → MR60BHA2 미도착으로 IWR6843ISK-ODS 사용. [ADR-0007](0007-sensor-iwr6843.md) 참조.
- 기본 실행 보드: 라즈베리파이 Zero 2.
- ~~기본 알람: 부저.~~ → 삭제. [ADR-0003](0003-outputs-and-smartthings.md) 참조.
- 스마트홈: SmartThings와 연동.

장비의 정확한 모델·연결·규격 확인 사항은 [HARDWARE](../HARDWARE.md), 연동 세부 사항은 [ARCHITECTURE](../ARCHITECTURE.md)에서 관리한다. 이 ADR은 해당 세부 사항의 확정을 의미하지 않는다.

### 이후 구체화된 사항

[설계 결정사항](../DESIGN_DECISIONS.md)에서 보드는 Raspberry Pi Zero 2 W(64비트 Raspberry Pi OS Lite), 센서는 Seeed MR60BHA2로 구체화되었고, 연구 장비 TI IWR6843ISK-ODS는 제품 경로와 분리한다. 이후 MR60BHA2가 도착하지 않아 IWR6843ISK-ODS를 제품 센서로 쓴다([ADR-0007](0007-sensor-iwr6843.md), 2026-12-01). 사양은 [HARDWARE](../HARDWARE.md)에서 관리한다.

## 선택 이유와 대안

제품별 선택 이유와 비교 대안은 원문에 미기록이다. 성능·비용·호환성 등의 이유를 새로 추정하지 않았다. 기존 결정의 보존을 위한 기록이며 재선정이 아니다.

## 결과와 후속 확인

선정된 장비와 출력 방식을 기준으로 [장비 확인 및 통합 실험](../EXPERIMENT.md)을 진행한다. 추가 구매는 [추가 장비 검토 기준](../HARDWARE.md#추가-장비-검토)에 따른다.
