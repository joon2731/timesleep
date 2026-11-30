# ADR-0003: 출력 방식 변경과 SmartThings 연동

- 상태: **Accepted** — ADR-0001의 "기본 알람: 부저"를 대체한다.
- 결정일: 미기록. 설계 결정사항 문서의 '확정' 항목이며, 시스템 설계서에는 2026-11-30에 반영되었다.
- 근거: [설계 결정사항](../DESIGN_DECISIONS.md) '확정', [시스템 설계서](../SYSTEM_DESIGN.md) 1장·2.3.
- 관련 문서: [ARCHITECTURE](../ARCHITECTURE.md), [HARDWARE](../HARDWARE.md).

## 컨텍스트

ADR-0001은 기본 알람을 부저로, 스마트홈은 SmartThings와 연동한다고만 기록했다. 이후 설계 결정사항 문서가 출력 방식과 연동 방식을 바꾸었다.

## 결정

- 부저 알람과 알람 보호 요구사항은 삭제한다.
- 외부 기기 제어와 자동화는 SmartThings 루틴에서 수행한다. 기기는 상태와 이벤트만 전달하고 직접 제어하지 않는다. (개발계획서의 "기기가 스마트홈 제어"는 오류로 정정됨)
- 연동은 SmartThings Edge Driver(허브에서 실행, Lua)로 한다. 기기의 이벤트 조회 API를 순번 기준으로 가져오는 방식은 결정사항 문서에서 **제안**으로 적혀 있고, 설계서 2.3과 프로토타입은 이 방식을 따른다.
- 원시 측정값은 SmartThings로 보내지 않는다(SER-002).

## 선택 이유와 대안

결정사항 문서에 선택 이유와 비교 대안은 미기록이다.

## 결과와 후속 확인

- 알람은 보드가 이벤트로 만들고, 앱과 SmartThings가 받아 알림·루틴을 실행한다. 알람 출력 수단(앱 알림, SmartThings 루틴 등)은 **미결**이다. iOS의 목표 충족 알람은 설계서 7.2에서 확인 필요로 남아 있다.
- SmartThings 표준 capability(sleepSensor 등) 지원 여부는 미결이다.
- 프로토타입 드라이버: [sleepai-app/smartthings-driver](../../sleepai-app/smartthings-driver/README.md). 상태 매핑, 2분보다 오래된 알람은 버튼을 누르지 않는 규칙 등은 그 문서에 있다.
