# ADR-0007: 센서 — IWR6843ISK-ODS 사용 (MR60BHA2 미도착)

- 상태: **Accepted** — [ADR-0001](0001-hardware-and-outputs.md)의 "기본 센서: MR60BHA2"를 대체한다.
- 결정일: 2026-12-01 (팀 전달. MR60BHA2를 받지 못해 IWR6843만 쓰고 있음).
- 근거: 팀 결정(2026-12-01, 저장소 작업 요청으로 전달).
- 관련 문서: [HARDWARE](../HARDWARE.md), [ARCHITECTURE](../ARCHITECTURE.md), [PROJECT](../PROJECT.md), [EXPERIMENT](../EXPERIMENT.md).

## 컨텍스트

설계 결정사항과 시스템 설계서는 제품 센서를 Seeed MR60BHA2로, TI IWR6843ISK-ODS는 제품 경로와 분리한 연구 장비로 두었다. 시제품을 A(MR60BHA2)와 B(IWR6843)로 나누는 안도 검토 중이었다. MR60BHA2가 도착하지 않아 팀은 IWR6843ISK-ODS만 쓰고 있다.

## 결정

- 수면감지 센서로 **TI IWR6843ISK-ODS**를 쓴다. 연구 장비가 아니라 제품 경로(보드 → 판정 → 세션 → 앱·SmartThings)의 센서다.
- MR60BHA2는 미도착이며 현재 쓰지 않는다. MR60BHA2의 연결 방식 후보(XIAO 키트 USB / UART 직결)는 보류한다.

## 선택 이유와 대안

MR60BHA2를 받지 못했기 때문이다. MR60BHA2가 이후 도착할지, 도착하면 다시 바꿀지는 미기록이다.

## 결과와 후속 확인

- 연결: IWR6843ISK-ODS는 USB-UART(CP2105) 포트 2개(CLI 115200bps, 데이터 921600bps)로 보드에 붙는다. Pi Zero 2 W와의 연결 결과는 아직 기록되지 않았다([HARDWARE](../HARDWARE.md)).
- 수집 항목: MR60BHA2 기준으로 적힌 항목(재실, 거리, 호흡수, 심박수, 위상)을 IWR6843에서 어떻게 얻는지는 미정이다. 올릴 펌웨어(데모)와 출력 형식, Pi Zero 2 W에서 처리할 수 있는 양을 확인해야 한다. 확인 전까지 앱 API의 값 형식은 그대로 두고, 얻지 못하는 값은 `null`로 둔다([DATA_SCHEMA](../DATA_SCHEMA.md)).
- 설치 조건 기본값(약 1m 높이, 45°)과 MR60BHA2 측정 범위(재실 6m, 호흡·심박 1.5m)는 IWR6843에 맞는지 확인해야 한다.
- 시제품 A/B 분리안은 MR60BHA2 없이는 성립하지 않는다. 시제품 2대를 모두 IWR6843으로 만들지, IWR6843이 몇 대인지는 미기록이다.
- 가짜 보드 서버의 `/info`는 아직 `sensor_firmware: "MR60BHA2 (테스트 값)"`을 돌려준다. 코드 수정 때 함께 고친다.
- 원문인 설계 결정사항과 시스템 설계서는 아직 MR60BHA2 기준이다. 원문 보관 규칙에 따라 직접 고치지 않고, 새 원문을 받을 때 반영 여부를 확인한다.
