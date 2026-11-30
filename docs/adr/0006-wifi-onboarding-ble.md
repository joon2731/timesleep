# ADR-0006: 보드 첫 Wi-Fi 연결 방식 (BLE)

- 상태: **Proposed** — 아이폰 시연 앱 기준 제안. Pi Zero 2 W에서 BLE 서버 동작을 확인한 뒤 확정한다.
- 제안일: 2026-12-01.
- 근거: [앱 ↔ 보드 연결 계획](../APP_BOARD_CONNECTION_PLAN.md) 2장 진행 방향(시연 기기는 아이폰, 무료 Apple ID 설치), [ADR-0004](0004-app-framework.md). 아래 '조사 자료'의 외부 문서.
- 관련 문서: [연결 계획 6단계](../APP_BOARD_CONNECTION_PLAN.md#6단계--처음-설치-wi-fi-설정-ble-제안), [ARCHITECTURE](../ARCHITECTURE.md#인터페이스), [HARDWARE](../HARDWARE.md).

## 컨텍스트

설계서와 결정사항은 앱과 보드가 **이미 같은 Wi-Fi에 있다**고 가정한다. 새로 설치한 보드가 집 Wi-Fi 정보를 받는 절차는 어느 문서에도 없다. 지금 시제품은 SD카드를 구울 때 Wi-Fi 정보를 미리 넣는 방식으로 Wi-Fi에 붙어 있는 것으로 보인다(문서 기록 없음). 이 방식은 Wi-Fi가 바뀌면 다시 굽거나 SSH로 고쳐야 한다.

시연 앱은 Mac + Xcode에서 무료 Apple ID(Personal Team)로 설치한다. Apple의 [지원 기능 표](https://developer.apple.com/help/account/reference/supported-capabilities-ios/)에서 무료 계정(Apple Developer 열)은 다음을 쓸 수 없다(2026-12-01 확인).

| 기능 | 무료 계정 | 영향 |
| --- | --- | --- |
| Hotspot (NEHotspotConfiguration) | 불가 | 앱이 보드 핫스팟에 자동으로 붙을 수 없다 |
| Access WiFi information | 불가 | 폰이 연결된 Wi-Fi 이름을 앱이 읽을 수 없다 |
| Push notifications, Time Sensitive Notifications | 불가 | 알람 방식(설계서 7.2 미결)에도 영향 |
| Background modes | 가능 | |

Bluetooth(Core Bluetooth)는 이 표의 별도 기능 항목이 아니며, Info.plist 사용 설명(`NSBluetoothAlwaysUsageDescription`)만 필요하다.

## 제안

보드가 Wi-Fi에 연결되지 않은 상태에서는 **BLE로 Wi-Fi 정보를 받는다.**

1. 보드는 저장된 Wi-Fi에 연결하지 못하면 BLE 광고를 시작한다(이름 예: `sleepai-XXXX`).
2. 앱은 BLE로 보드를 찾고, 사용자가 보드 라벨의 페어링 코드를 넣는다. 코드가 맞아야 Wi-Fi 정보를 받는다([연결 계획 2단계](../APP_BOARD_CONNECTION_PLAN.md#2단계--페어링-코드-ser-001)와 같은 코드).
3. 보드가 주변 Wi-Fi를 검색해 목록을 보낸다(iOS 앱은 현재 Wi-Fi 이름을 읽을 수 없으므로 보드가 검색한다). 2.4GHz만 보인다.
4. 사용자가 Wi-Fi를 고르고 비밀번호를 넣으면 보드가 접속하고, 결과와 IP 주소·`device_id`를 BLE로 돌려준다.
5. 앱은 받은 주소로 HTTP 연결을 이어 간다. 이후 주소가 바뀌면 [1단계 재탐색](../APP_BOARD_CONNECTION_PLAN.md#1단계--웹-기기-찾기)으로 찾는다.

개발 중에는 SD카드를 구울 때 Wi-Fi를 넣는 방식을 함께 쓴다.

## 선택 이유와 대안

| 방식 | 사용 예 | 무료 계정 아이폰 시연 앱에서 |
| --- | --- | --- |
| **BLE** (제안) | Matter 기기 commissioning, Withings Sleep Analyzer, ESPHome Improv | 막히는 권한 없음. 앱 안에서 설치가 끝난다 |
| SoftAP (보드 핫스팟) | 일부 Wi-Fi 기기, Matter의 보조 방식 | Hotspot 권한이 없어 사용자가 설정 앱에서 직접 핫스팟에 붙었다가 돌아와야 한다. 네이티브 없이 웹 단계에서도 된다는 장점은 있다 |
| SD카드에 미리 넣기 | 개발용 | 사용자 설치 흐름이 아니다. Wi-Fi가 바뀌면 다시 굽거나 SSH 필요 |
| Wireless Accessory Configuration | Apple MFi 액세서리 | MFi 인증이 필요해 해당 없음 |

프로토콜은 공개 표준인 Improv Wi-Fi를 참고하되, Pi에서 돌릴 Python 장치 쪽 구현을 찾지 못해 작은 자체 GATT 서비스로 제안한다. 서비스·특성 UUID와 메시지 형식은 미정이다.

## 결과와 후속 확인

- 앱: [`@capacitor-community/bluetooth-le`](https://github.com/capacitor-community/bluetooth-le) 8.x(Capacitor 8용, SPM 지원). 7.x는 SPM을 지원하지 않아 앱을 Capacitor 8로 올렸다(2026-12-01). iOS 시뮬레이터에서는 BLE가 동작하지 않아 실기기로만 시험한다. 사용자가 첫 권한 요청을 거부하면 앱 안에서 다시 요청할 수 없고 설정 앱으로 안내해야 한다.
- 보드: BlueZ 위의 Python GATT 서버(bless)와 `nmcli` Wi-Fi 접속. Pi Zero 2 W(sleep1)에서 BLE 서버 동작과 실제 Wi-Fi 접속을 확인했다(2026-12-01). root 실행과 블루투스 rfkill 차단 해제가 필요했다. `nmcli device wifi connect` 대신 전용 프로필에 보안 방식을 지정해 접속한다. 장시간 안정성은 아직 확인하지 않았다.
- 페어링 코드 입력: 지금은 직접 입력한다. 이후 보드 라벨 QR을 앱으로 찍는 방식으로 바꾸기로 했다(2026-12-01, 미구현). 코드 확인 자체를 없애는 안은 BLE가 닿는 범위의 누구나 보드 Wi-Fi를 바꿀 수 있어 택하지 않았다.
- 보안: BLE로 Wi-Fi 비밀번호가 오간다. 페어링 코드로 세션을 인증하는 범위와 암호화 방식은 미정이다(SER-001).
- 구현(2026-12-01): 보드 [`sleepai-app/wifi-setup`](../../sleepai-app/wifi-setup/README.md), 앱 `#/wifi-setup`. 프로토콜과 화면을 시험했고, sleep1 Pi와 아이폰 실기기에서 Wi-Fi가 끊긴 보드를 앱만으로 공유기에 붙이는 전체 흐름을 확인했다. 확정 조건(Pi BLE 동작 확인)은 충족했고, 상태를 Accepted로 바꿀지는 팀이 정한다 — [연결 계획 6단계](../APP_BOARD_CONNECTION_PLAN.md#6단계--처음-설치-wi-fi-설정-ble-제안).
- 원문인 설계서·결정사항에는 이 절차가 없다. 확정되면 새 원문을 받을 때 반영 여부를 확인한다.

## 조사 자료

- Matter commissioning: [Silicon Labs](https://docs.silabs.com/matter/2.7.0/matter-overview-guides/matter-commissioning), [Google Home Developers](https://developers.home.google.com/matter/primer/commissioning), [Nordic](https://nrfconnectdocs.nordicsemi.com/addons/ncs-matter/latest/matter/overview/commissioning.html)
- Withings Sleep Analyzer 설치: [설치 문제 안내](https://support.withings.com/hc/en-us/articles/4411175347345-Sleep-U-S-I-m-having-issues-installing-my-device-What-should-I-do), [제품 가이드](https://media.withings.com/kits/guides/2023/sleep-analyzer/AW_PRODUCT_GUIDE_WSM02_INT_A.pdf)
- Improv Wi-Fi: [ESPHome](https://esphome.io/components/esp32_improv/)
- Apple 무료 계정 기능: [Supported capabilities (iOS)](https://developer.apple.com/help/account/reference/supported-capabilities-ios/)
