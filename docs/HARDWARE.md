# 하드웨어와 연결 확인

장비 선택의 결정 상태는 [ADR-0001](adr/0001-hardware-and-outputs.md), [ADR-0003](adr/0003-outputs-and-smartthings.md), [ADR-0007](adr/0007-sensor-iwr6843.md)에서 관리한다. 이 문서는 각 장비의 사양·역할과 실물 확인 결과를 관리한다.

| 장비 | 역할 | 사양과 확인 결과 |
| --- | --- | --- |
| Raspberry Pi Zero 2 W | 제어보드. 판정·세션·알람·코칭·저장 | 512MB RAM, 2.4GHz Wi-Fi만 지원, **RTC 없음**(NTP 동기화 전 알람 판단 보류). OS는 64비트 Raspberry Pi OS Lite. 처음 설치 Wi-Fi 설정에 BLE 사용 제안([ADR-0006](adr/0006-wifi-onboarding-ble.md)). sleep1(Debian 13 trixie, Python 3.13)에서 BLE 서버 광고·연결 확인(2026-12-01). 기본 상태에서 블루투스가 rfkill로 차단돼 있었다 |
| TI IWR6843ISK-ODS | **제품 센서** (2026-12-01부터, [ADR-0007](adr/0007-sensor-iwr6843.md)) | USB-UART(CP2105) 포트 2개: CLI 115200bps, 데이터 921600bps. 2026-11-30 기준 Pi 연결 테스트 시작 전, 이후 결과 미기록. 수집 항목은 펌웨어(데모)에 따라 미정(아래) |
| Seeed MR60BHA2 | 원래 제품 센서. **미도착, 현재 사용 안 함** | 재실 6m, 호흡·심박 1.5m, 5V/1A. 수집 항목: 재실, 거리, 호흡수, 심박수, 위상(움직임) |
| SmartThings 허브 | Edge Driver 실행 | 개발에 SmartThings v3 Hub 사용 — [드라이버 README](../sleepai-app/smartthings-driver/README.md) |

- 시제품은 2대이고 기기 1대당 1인 전용이다.
- 부저는 사용하지 않는다(부저 알람 요구사항 삭제, [ADR-0003](adr/0003-outputs-and-smartthings.md)).
- 조명·에어컨 등 외부 기기는 기기가 제어하지 않는다. 사용자가 SmartThings 루틴에서 정한다.

## 센서 연결 — IWR6843ISK-ODS

- USB-UART(CP2105)로 보드에 연결한다. 포트 2개: CLI(설정 명령) 115200bps, 데이터 921600bps.
- 확인할 것(결과 미기록): Pi Zero 2 W에서 두 포트가 잡히는지, 데이터 포트 921600bps를 놓치지 않고 받는지, USB 전원으로 충분한지.
- 수집 항목: 앱·판정이 기대하는 값(재실, 거리, 호흡수, 심박수, 움직임)을 IWR6843에서 어떻게 얻는지는 올릴 펌웨어(데모)와 출력 형식에 따라 정한다. 정해지면 실제 출력 항목·단위·갱신 주기를 이 절에 기록한다.

### MR60BHA2 연결 후보 — 보류 (미도착)

| 후보 | 방식 |
| --- | --- |
| (A) | XIAO ESP32C6 키트를 USB로 연결 |
| (B) | 센서 모듈 UART를 Raspberry Pi GPIO14(TXD)·GPIO15(RXD)에 직접 연결 |

설계서 2.1은 (B)로 적혀 있으나 결정사항 문서에서는 미결이었다. MR60BHA2를 쓰지 않는 동안 보류한다.

### 공통

- 측정되지 않은 값은 0이 아니라 null로 저장한다.
- 정상 프레임이 예상 주기의 3~5배 동안 없으면 '연결 이상'으로 표시한다.
- 아직 검증된 배선 절차는 없다. 실물 확인 후 이 절에 실제 연결 방법과 센서의 실제 출력 항목·단위·갱신 주기를 기록한다. OS·장치 드라이버 설정은 [README](../README.md)에서 관리한다.

## 설치 조건

설치 높이·거리·각도는 보정 시작 전에 입력하며, 기본값은 제조사 권장(약 1m 높이, 45°)이다. 이 값은 MR60BHA2 기준이며 IWR6843ISK-ODS에 맞는지는 확인 전이다. 보정 절차는 설계서 8장, 측정 절차의 확정은 [EXPERIMENT](EXPERIMENT.md)에서 관리한다.

## 추가 장비 검토

IWR6843ISK-ODS만으로 목표 달성이 어려우면 필요한 데이터와 추가 장비의 역할을 먼저 명시한 후 구매를 검토한다. MR60BHA2가 도착한 뒤의 사용 여부와 시제품 A/B 분리안은 [PROJECT](PROJECT.md#확인-필요)를 따른다.
