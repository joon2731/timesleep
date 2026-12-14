# 앱 ↔ 보드 연결 구현 계획

> 상태: **초안 (2026-12-01 갱신)**. 1단계(웹 기기 찾기) 구현, 아이폰 Safari 확인은 아직. 5단계(iOS 네이티브)는 프로젝트 생성·아이폰 설치까지 했고 mDNS·Keychain은 남았다. 6단계(처음 설치 Wi-Fi 설정, 설계서에 없는 절차라 [ADR-0006](adr/0006-wifi-onboarding-ble.md) 제안)는 sleep1 Pi와 아이폰으로 전체 흐름을 확인했다. 2·3·4·7단계는 구현 전이다.
> 기준: [시스템 설계서](SYSTEM_DESIGN.md)(2026-11-30 반영본) 2.2 앱 ↔ 제어보드, 3장 앱 구조, 부록 A API 목록.
> 설계서와 다른 선택을 하지 않는다. 설계서에 `[확인 필요]`로 남은 항목은 이 문서에서도 미결로 둔다.

## 1. 지금 상태

앱 프로토타입 코드는 [`sleepai-app/`](../sleepai-app/README.md)에 있다(`app/`, `board/`, `smartthings-driver/`, `tools/`). 아래 경로는 이 폴더 기준이다.

| 구분 | 상태 |
| --- | --- |
| 앱 | React + TypeScript + Vite 웹앱. 보드 통신은 `app/src/api.ts` 한 곳. 토큰 인증, 401 → 페어링 화면, 3초 간격 `/events` 조회, 연결 끊김 표시까지 구현됨 |
| Capacitor | Capacitor 8. `app/ios` 프로젝트 있음(5단계). `app/android`는 없음 |
| 보드 | 계획 작성 때는 라즈베리파이에서 가짜 보드 서버 `mock-board/server.py`(FastAPI, 8000번)가 보드 역할을 했다. 2026-12-14부터 실제 보드 서버 `board/server.py`가 돌고, 가짜 보드 서버는 삭제했다. SSH `sleepai` 명령은 보드 서버를 `--dev`로 켰을 때 쓴다 |
| SmartThings | Edge Driver가 SSDP로 보드를 찾아 `client=smartthings`로 페어링하고 `/events`를 조회함. 동작 확인됨 |

비어 있는 것:

- **기기 검색:** 1단계로 웹 검색(마지막 주소·기본 주소·`.local` 이름·`/24` 대역 훑기)을 붙였다. 보드는 SSDP(SmartThings용)만 응답하고 mDNS 서비스 광고는 없음.
- **페어링 코드:** `/pair`가 코드를 검사하지 않음. 누구나 토큰을 받을 수 있음 (SER-001 미충족).
- **토큰 저장:** 브라우저 저장소(localStorage)에 평문 저장.
- **처음 설치 Wi-Fi 설정:** 6단계 코드(BLE)는 있으나 실기기 확인 전이다. 지금 보드는 SD카드를 구울 때 넣은 Wi-Fi로 접속한다. 설계서는 보드가 이미 같은 Wi-Fi에 있다고 가정한다.
- **설계서 `[확인 필요]`:** 426 버전 확인(앱이 버전을 보내지 않음), 백그라운드에서 돌아올 때 오래된 알람 거르기.

## 2. 진행 방향

- **웹으로 먼저 개발한다.** 화면과 통신은 웹에서 완성하고, 네이티브는 웹으로 안 되는 기능(mDNS 검색, 토큰 암호화 저장, 알람)만 붙인다.
- **시연 기기는 아이폰이다.** 웹 단계에서는 아이폰 Safari로, 네이티브 단계에서는 Mac + Xcode로 무료 Apple ID 설치(7일마다 재설치)를 한다.
  - 무료 Apple ID(Personal Team)는 Hotspot, Access WiFi information, Push notifications, Time Sensitive Notifications 기능을 쓸 수 없다(2026-12-01 Apple 지원 기능 표 확인, [ADR-0006](adr/0006-wifi-onboarding-ble.md)). Background modes와 Bluetooth는 쓸 수 있다.
- Android는 시험할 기기가 생기면 진행한다.

## 3. 단계

### 1단계 — 웹: 기기 찾기

브라우저는 멀티캐스트(mDNS·SSDP)를 쓸 수 없으므로, 웹에서는 아래 후보를 차례로 확인한다. 후보마다 `GET /info`를 짧은 타임아웃으로 부른다.

1. 마지막 연결 주소, 기본 주소(같은 호스트의 8000번)
2. `<보드 호스트 이름>.local:8000` — 라즈베리파이 OS의 avahi가 이름을 알린다. iOS·macOS·Windows 브라우저는 풀 수 있고, Android 크롬은 못 푸는 경우가 많다.
3. 같은 대역 훑기 — 앱 주소(`location.hostname`) 또는 마지막 연결 주소에서 대역을 얻어 `/24`의 254개 주소를 동시에 수십 개씩 확인한다.
4. IP 직접 입력 (지금과 같음)

- 검색 로직은 `app/src/discovery.ts` 한 파일로 분리한다. 네이티브 단계에서 이 파일만 mDNS로 바꾼다.
- 앱이 `device_id`도 저장한다. 연결이 끊기면 같은 `device_id`를 다시 찾아 주소를 고친다(Edge Driver와 같은 방식).
- 확인: 아이폰 Safari에서 IP 입력 없이 보드가 목록에 뜬다.

**구현 결과 (2026-12-01)** — `app/src/discovery.ts`

- 후보 순서는 위와 같다. 1~2번은 한꺼번에, 3번은 동시에 48개씩 확인한다. 주소마다 타임아웃은 1.5초다. 같은 `device_id`는 먼저 찾은 주소 하나만 보여 준다.
- `.local` 이름: 보드 호스트 이름이 미정이라, 마지막으로 연결한 보드가 `/info`의 `hostname`으로 알려 준 이름과 빌드 설정 `VITE_BOARD_HOSTS`(쉼표 구분)를 쓴다. 가짜 보드 서버 `/info`에 `hostname`을 더했다.
- 대역은 앱 주소와 마지막 연결 주소가 사설 IPv4일 때만 얻는다. 앱을 `localhost`로 열었고 연결한 적이 없으면 대역 훑기를 건너뛰고 화면에 안내한다.
- 앱은 고른 보드의 `device_id`와 호스트 이름을 저장한다. 연결이 끊기면 5초 뒤, 이후 끊긴 동안 60초마다 같은 `device_id`를 다시 찾아 주소를 고친다.
- 확인한 것: Mac(같은 Wi-Fi)에서 Node로 `discovery.ts`를 돌려 기본 주소·`.local` 이름·대역 훑기로 보드를 찾았다. 끊긴 주소에서 같은 `device_id`를 다시 찾았다. `/24` 전체를 훑는 데 약 9초 걸렸다. 앱 내장 브라우저에서는 `localhost`로 검색 화면과 주소 복구(잘못된 주소 → 기본 주소로 고침 → 연결됨)를 확인했다.
- 아직 확인하지 않은 것: 아이폰 Safari와 Android 크롬에서의 검색. 브라우저마다 동시 연결 수 제한과 `.local` 처리가 달라 시간이 더 걸리거나 이름 검색이 안 될 수 있다.

### 2단계 — 페어링 코드 (SER-001)

- 보드: 기기마다 코드를 정해 파일로 고정한다(보드 라벨에 인쇄할 값). `/pair`에서 코드를 검사하고, 연속으로 틀리면 잠시 잠근다.
- 앱: Pairing 화면에 코드 입력칸을 넣는다. 프로토타입 안내 카드는 먼저 지웠다(2026-12-01).
- SmartThings: 드라이버는 기기 설정의 '페어링 코드'를 이미 보낸다. 같은 코드로 맞춘다.
- 확인: 틀린 코드는 거부, 맞는 코드는 토큰 발급, SmartThings 연동 유지.

### 3단계 — 연결 안정화

- 앱이 요청 헤더로 API 버전을 보내고, 보드는 맞지 않으면 426을 돌려준다. (설계서 2.2 `[확인 필요]`의 두 안 중 헤더 안. 다른 안으로 정하면 이 항목을 고친다.)
- 백그라운드에서 돌아와 밀린 이벤트를 받을 때, 오래된 알람은 울림 화면에 띄우지 않는다. 기준 시간은 미정이며, Edge Driver는 2분을 쓴다.
- 확인: 보드 버전을 바꾸면 업데이트 안내가 뜬다. 오래된 알람 이벤트로 울림 화면이 뜨지 않는다.

### 4단계 — 아이폰 웹 시연

- 보드(`server.py`)가 빌드된 앱 화면(`npm run build` 결과)을 함께 서비스한다. 예: `http://<보드 IP>:8000/app`.
  - 앱 화면과 API가 같은 호스트라 기본 주소 확인만으로 보드가 잡힌다. 시연에 PC가 필요 없다.
- `index.html`에 홈 화면 앱용 메타 태그를 넣어, Safari **홈 화면에 추가** 후 주소창 없이 연다.
- 웹 한계(시연 때 안내):
  - Safari가 백그라운드로 가거나 화면이 꺼지면 조회가 멈춘다 → 시연 중 자동 잠금 끔.
  - 알람은 화면 표시만 된다. 소리와 잠금 화면 위 울림은 안 된다.

### 5단계 — iOS 네이티브 (Mac)

1. Mac 준비: Xcode 26 이상, Node.js 22 이상(Capacitor 8 요구), Xcode에 Apple ID 추가.
2. iOS 프로젝트는 만들어 저장소에 넣었다(2026-12-01, `app/ios`, Swift Package Manager). 팀원은 `npm install` → `npm run cap:sync` → `npx cap open ios`.
   - Capacitor 7 → 8로 올렸다. BLE 플러그인(`@capacitor-community/bluetooth-le`)이 7.x에는 `Package.swift`가 없어 SPM 프로젝트에 들어가지 않고, 8.x부터 SPM을 지원한다. Capacitor CLI 7.6.10·7.6.11에는 `--packagemanager SPM`을 무시하고 CocoaPods를 요구하는 문제도 있었다.
3. `ios/App/App/Info.plist`: `NSAppTransportSecurity` → `NSAllowsLocalNetworking`, `NSLocalNetworkUsageDescription`, `NSBluetoothAlwaysUsageDescription`을 넣었다. mDNS를 붙이면 `NSBonjourServices`에 서비스 이름 추가.
4. Signing에서 Personal Team 선택(번들 ID가 겹치면 변경), 아이폰 개발자 모드 켜기, 설치 후 기기 관리에서 개발자 신뢰.
5. 이어서 붙일 것:
   - **mDNS 검색:** 보드가 mDNS 서비스를 광고하고(서비스 이름 미정, 예: `_sleepai._tcp`), 앱은 Capacitor 플러그인으로 찾는다. 플러그인은 Capacitor 8과 SPM 지원 여부를 확인해 고른다.
   - **토큰 암호화 저장:** iOS Keychain 플러그인으로 옮긴다.

- 아이폰 실기기 설치(2026-12-01, iPhone 15 Plus): 무료 Apple ID(Personal Team)로 서명해 설치했다. 첫 실행 전 '앱 확인'이 필요한데, AdGuard DNS 같은 DNS 차단이 켜져 있으면 Apple 확인 서버에 닿지 못해 실패했다(프로파일을 지운 뒤 성공). 로컬 네트워크 권한 창을 거부하면 보드에 접속할 수 없으니 허용해야 한다.
- 시뮬레이터 확인(2026-12-01, iPhone 17 Pro, iOS 26.5): 앱 실행 → 기기 찾기에서 Mac의 가짜 보드 서버(`localhost:8000`)를 찾음 → 페어링 → 홈 화면 표시. 새 보드 설치 화면에서 BLE 플러그인이 불리고, 시뮬레이터라 '블루투스를 쓸 수 없어요'가 뜬다(앱 종료 없음).
- 위험: iOS 앱 화면은 `capacitor://localhost`에서 열린다. 시뮬레이터에서 `http://localhost:8000` 요청은 됐지만, 실기기에서 `http://<보드 IP>`(같은 Wi-Fi의 사설 IP) 요청이 되는지는 **확인 전이다**. 막히면 CapacitorHttp로 요청을 네이티브로 보낸다. 이때 `api.ts`의 4초 타임아웃(AbortController)이 동작하는지 확인한다.

### 6단계 — 처음 설치: Wi-Fi 설정 (BLE, 제안)

[ADR-0006](adr/0006-wifi-onboarding-ble.md) 제안. 5단계 iOS 네이티브 앱 위에서 진행한다. 개발 중에는 SD카드를 구울 때 Wi-Fi를 넣는 방식을 함께 쓴다.

1. **먼저 검증:** Pi Zero 2 W에서 Python BLE GATT 서버(BlueZ)가 광고·연결·쓰기를 안정적으로 하는지, BLE와 Wi-Fi가 함께 동작하는지 확인한다. 안 되면 SoftAP 안으로 돌아간다.
2. **보드:** 저장된 Wi-Fi에 연결하지 못하면 BLE 광고(`sleepai-XXXX`)를 시작한다. 페어링 코드 확인 → 주변 Wi-Fi 검색 목록 전달(2.4GHz) → Wi-Fi 이름·비밀번호 받기 → `nmcli`로 접속 → 결과·IP 주소·`device_id` 회신. 연결되면 BLE 광고를 멈춘다.
3. **앱:** Setup 다음에 '새 기기 설치' 흐름을 둔다. `@capacitor-community/bluetooth-le` 8.x로 보드를 찾고, 코드 입력 → Wi-Fi 선택 → 비밀번호 입력 → 결과 표시. 받은 주소와 `device_id`를 저장하고 Pairing으로 넘어간다. 이미 Wi-Fi에 있는 보드는 지금처럼 기기 찾기로 간다.
4. **iOS 설정:** Info.plist에 `NSBluetoothAlwaysUsageDescription`. 시뮬레이터에서는 BLE가 안 되므로 실기기로만 시험한다. 첫 권한 요청을 거부하면 설정 앱으로 안내한다.

- 확인: 초기화한 보드를 아이폰 앱만으로 집 Wi-Fi에 붙이고 홈 화면까지 간다. 틀린 비밀번호, 5GHz 전용 망, 틀린 페어링 코드에서 이유를 알려 준다.

**구현 결과 (2026-12-01)** — 보드 [`wifi-setup/`](../sleepai-app/wifi-setup/README.md), 앱 `app/src/wifiSetup.ts`(프로토콜)·`wifiSetupBle.ts`(BLE)·`screens/WifiSetup.tsx`(`#/wifi-setup`, 기기 찾기 화면에서 진입)

- GATT 서비스 하나에 RX(쓰기)·TX(알림) 특성. JSON 한 줄을 180바이트 조각으로 주고받는다. 요청은 hello·auth·scan·connect.
- 페어링 코드는 보드의 `wifi-setup/data/pairing_code`(없으면 6자리 생성). 5번 틀리면 60초 잠금. 2단계 `/pair`도 이 파일을 쓰게 한다.
- 이미 Wi-Fi에 있는 보드는 그 주소로 바로 연결하거나 다른 Wi-Fi로 바꿀 수 있다. 접속 후 앱이 `/info`로 확인하고 Pairing으로 넘어간다.
- 확인한 것: 보드 프로토콜 시험 9개, 앱 프로토콜 코드를 Node에서 보드 프로토콜(표준 입출력 연결)에 붙인 시험, 앱 내장 브라우저에서 가짜 보드로 화면 전체 흐름(틀린 코드 → 목록 → 틀린 비밀번호 → 접속 → Pairing).
- 실기기 확인 (2026-12-01): sleep1 Pi에 root systemd 서비스로 설치(블루투스 rfkill 차단 해제 필요). 보드 Wi-Fi를 끊은 상태에서 아이폰 앱으로 BLE 연결 → 페어링 코드 → Wi-Fi 목록 → KT 공유기(WPA2) 접속 → `/info` 확인 → 페어링까지 성공. 1번 검증(Pi BLE 서버 동작)과 확인 항목 중 '초기화한 보드를 앱만으로 Wi-Fi에 붙이기'를 확인했다.
- 첫 시도는 `nmcli device wifi connect`가 실패해 앱에 '비밀번호가 맞지 않아요'로 보였다(같은 망의 기존 프로필과 충돌 추정, 원문 로그 없음). 전용 프로필(`sleepai-wifi`)에 key-mgmt를 직접 지정하는 방식으로 바꾼 뒤 성공했다. 실패 이유를 모를 때는 nmcli 원문 일부를 앱에 함께 보여 준다.
- 아직 확인하지 않은 것: 실제로 틀린 비밀번호·5GHz 전용 망·틀린 페어링 코드에서의 문구, 광고 패킷에 이름이 들어가는지, Android.
- 알려진 한계: BLE 구간 암호화 없음(Wi-Fi 비밀번호 평문), `nmcli` 인자에 비밀번호가 보임. [wifi-setup README](../sleepai-app/wifi-setup/README.md#알려진-한계-프로토타입).

### 7단계 — Android (기기 확보 후)

- JDK·Android Studio 설치, `npx cap add android`. 일반 HTTP 허용은 `capacitor.config.ts`에 이미 있다.
- mDNS·토큰 저장(Android Keystore)은 5단계, BLE Wi-Fi 설정은 6단계와 같은 플러그인으로 맞춘다.

## 4. 범위 밖

- **네이티브 알람**(정확한 시각 예약, 백그라운드 실행, 잠금 화면 울림): iOS 방식이 설계서 7.2에서 미결이므로 별도로 진행한다. 무료 Apple ID로는 푸시 알림과 Time Sensitive 알림을 쓸 수 없다는 점을 함께 고려한다.
- 실제 센서 입력과 수면 판정: 보드 쪽 작업. 이 계획은 지금의 API 형식(`app/src/types.ts` = `board/server.py`)만 맞춘다.

## 5. 정해야 할 것

| 항목 | 현재 안 | 상태 |
| --- | --- | --- |
| 페어링 코드 형식 | 6자리 숫자, 보드 파일에 고정 | 제안 |
| 시제품 2대의 호스트 이름 | `.local` 검색에 필요. 정해지면 `VITE_BOARD_HOSTS`에 넣는다 | 미정 |
| 대역 훑기의 서브넷 가정 | `/24` | 제안 — 넓은 망에서는 못 찾을 수 있음 |
| 오래된 알람 기준 시간 | 2분(Edge Driver와 같게) | 제안 |
| 409 범위, 426 방식 | 설계서 2.2 `[확인 필요]` | 미정 |
| 처음 설치 Wi-Fi 설정 방식 | BLE. 대안은 SoftAP | 제안 — [ADR-0006](adr/0006-wifi-onboarding-ble.md), Pi BLE 검증 후 확정 |
| BLE 서비스·특성 UUID, 메시지 형식 | Improv Wi-Fi를 참고한 자체 GATT 서비스 | 미정 |
| BLE 구간 인증·암호화 | 페어링 코드로 인증 | 미정 (SER-001) |
| 페어링 코드 입력 방식 | 지금은 6자리 직접 입력. 이후 보드 라벨의 QR을 앱 카메라로 찍어 넣는 방식으로 바꾼다(코드를 없애지는 않음) | 방향 결정(2026-12-01), 미구현. QR 내용·카메라 플러그인 미정 |
