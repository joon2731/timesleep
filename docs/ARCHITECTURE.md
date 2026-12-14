# 시스템 구조와 데이터 흐름

## 상태

구조와 인터페이스는 [시스템 설계서](SYSTEM_DESIGN.md) 2·3·10·11장이 기준이다. 이 문서는 요약과 구현 상태만 관리한다.

| 구분 | 구현 상태 (2026-12-14) |
| --- | --- |
| 보드 서버 [`sleepai-app/board`](../sleepai-app/board/README.md) (센서 수집, 판정, 세션, 알람, SQLite) | 있음. 2026-12-14부터 Pi의 `sleepai-board` 서비스가 돌린다. 수면 모델 정확도는 실제 IWR 수면 정답으로 검증되지 않았다. 센서 없이 `--source fake`로 앱 개발용 가짜 밤을 돌릴 수 있다. 가짜 보드 서버(`mock-board`)는 2026-12-14 삭제했다 |
| 앱 [`sleepai-app/app`](../sleepai-app/app) | 웹 프로토타입 + 새 보드 설치 화면. iOS 앱(Capacitor 8) 있음, 아이폰 실기기 설치·sleep1 보드 연결 확인(2026-12-01). Android 프로젝트는 없음 |
| BLE Wi-Fi 설정 서비스 [`sleepai-app/wifi-setup`](../sleepai-app/wifi-setup/README.md) | 있음(2026-12-01). sleep1 Pi에 설치, 아이폰으로 Wi-Fi 설정 전체 흐름 확인(2026-12-01) ([ADR-0006](adr/0006-wifi-onboarding-ble.md) 제안) |
| SmartThings Edge Driver [`sleepai-app/smartthings-driver`](../sleepai-app/smartthings-driver/README.md) | 있음. 허브에 설치(2026-11-30), 가짜 보드(삭제됨)와 연동 확인. 보드 서버(`board/`)와의 연동 확인은 미기록 |

## 구조

```
[IWR6843ISK-ODS] --USB-UART--> [Pi Zero 2 W: 판정·세션·알람·코칭·SQLite] <--HTTP/JSON-- [앱 (React + Capacitor)]
                                     ^
                                     +--HTTP 폴링(수 초)-- [SmartThings Edge Driver (Lua, 허브)] → 루틴
```

센서는 MR60BHA2 미도착으로 IWR6843ISK-ODS를 USB-UART(CP2105, 포트 2개)로 연결한다([ADR-0007](adr/0007-sensor-iwr6843.md), [HARDWARE](HARDWARE.md)). 설계서는 MR60BHA2 UART 직결 기준이다.

## 인터페이스

| 구간 | 방식 | 상세 |
| --- | --- | --- |
| 센서 ↔ 보드 | USB-UART(CP2105): CLI 115200bps, 데이터 921600bps. 출력 형식은 펌웨어에 따라 미정 | [HARDWARE](HARDWARE.md#센서-연결--iwr6843isk-ods). 설계서 2.1은 MR60BHA2 기준 |
| 앱 ↔ 보드 | 같은 Wi-Fi의 HTTP/JSON, 포트 8000. mDNS 검색 또는 IP 입력, 페어링 토큰 | 설계서 2.2, 부록 A API 목록, [연결 구현 계획](APP_BOARD_CONNECTION_PLAN.md) |
| 앱 → 보드 (처음 설치) | BLE로 Wi-Fi 정보 전달 (제안) | [ADR-0006](adr/0006-wifi-onboarding-ble.md), [연결 계획 6단계](APP_BOARD_CONNECTION_PLAN.md#6단계--처음-설치-wi-fi-설정-ble-제안) |
| SmartThings ↔ 보드 | Edge Driver가 `/events?after={seq}`를 수 초마다 조회 | 설계서 2.3, [ADR-0003](adr/0003-outputs-and-smartthings.md) |

- 현재 상태는 AWAY / IN_BED_AWAKE / ASLEEP / SENSOR_ERROR, 이벤트는 state_changed / sleep_onset / wake / session_end / alarm이다([DATA_SCHEMA](DATA_SCHEMA.md)).
- 세션·알람·코칭은 모두 보드가 계산하고, 앱은 결과를 보여주기만 한다. 앱이 꺼져도 기록은 계속된다.
- 원시 측정값은 SmartThings로 보내지 않는다(SER-002).

## 보드 소프트웨어

- 수면 추론(30초 판정)은 보드에서 한다([ADR-0005](adr/0005-sleep-inference-location.md)). 알고리즘은 개발 중이라 비워 둔다.
- 모듈을 나누되 Python 프로세스 하나로 실행해 512MB 메모리 안에서 동작하게 한다.
- 센서 입력은 재생 입력으로 바꿔 끼울 수 있어야 한다. 센서 없이 판정·알람·연동을 개발하기 위함이다.
- 모든 원본 데이터는 보드 안 SQLite 파일 하나에 저장한다([DATA_SCHEMA](DATA_SCHEMA.md)).
- RTC가 없으므로 NTP로 시각을 맞추기 전에는 알람 판단을 보류한다.

아래 디렉터리는 실제 보드 코드의 **초안**이며 아직 만들어지지 않았다.

| 디렉터리 초안 | 기능 |
| --- | --- |
| `src/sensors/` | 센서 연결, 수신 데이터 해석, 누락 및 연결 상태 처리, 재생 입력 |
| `src/sleep/` | 30초 판정(알고리즘 개발 중), 세션 처리(입면·각성·종료), 시간 집계 |
| `src/alarm/` | 기상 일정과 알람 결정 |
| `src/api/` | 앱·Edge Driver용 HTTP API |
| `src/coaching/` | 수면 부족 지표와 제안 |
| `tools/` · `tests/` | 재생 도구, 검증 |

## 앱

- 웹(React + TypeScript + Vite)으로 한 번 만들고 Capacitor로 감싸 Android·iOS 앱으로 만든다([ADR-0004](adr/0004-app-framework.md)).
- 보드 통신은 `app/src/api.ts` 한 곳에, 보드 찾기는 `app/src/discovery.ts` 한 곳에 모은다. 보드 서버(`board/server.py`)가 `app/src/types.ts`와 같은 응답 형식을 주므로 화면 코드는 보드를 바꿔도 그대로 쓴다.
- 앱에 저장하는 것: 토큰, 마지막 연결 주소, 첫 실행 동의 여부(설계서 3장), 보드의 `device_id`와 호스트 이름(다시 찾기용, [연결 구현 계획](APP_BOARD_CONNECTION_PLAN.md)), 보드 값의 조회용 사본([ADR-0009](adr/0009-app-data-copy.md)), 보드에 아직 반영되지 않은 설정 변경([ADR-0008](adr/0008-offline-settings-edit.md)).
- 보드 값 사본: 현재 상태·설정·코칭·보정·보드 정보·최근 7/14일 기록과 세션 상세. 앱을 켤 때·다시 연결될 때·앱으로 돌아올 때·5분마다 한 번에 최신화한다(`app/src/sync.ts`). 연결이 끊기거나 집 밖에서는 사본과 받은 시각을 보여 준다. 연결 해제·다른 보드 선택 시 지운다. 원래 규칙(앱은 저장하지 않음)을 바꾼 것이다.
- 연결이 끊긴 동안에도 수면 설정과 코칭 목표를 바꿀 수 있고, 다음 연결 때 보드에 반영한다. 반영 전까지는 '대기 중'으로 표시한다([ADR-0008](adr/0008-offline-settings-edit.md)).
- 네이티브로 붙일 기능: mDNS 기기 검색, 알람(정확한 시각 예약, 백그라운드 실행, 잠금 화면 위 울림), 토큰 암호화 저장.
