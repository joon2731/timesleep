# sleep ai 앱 프로토타입

설계서 4장의 화면 10개를 웹(React)으로 만들고, 보드 서버([`board/`](board/README.md))와 실제 HTTP로 통신한다.
같은 코드를 Capacitor로 감싸 Android·iOS 앱으로 만든다.

```
sleepai-app/
  board/        보드 서버 (Python). 실제 센서 없이 가짜 밤으로도 돌릴 수 있다 — board/README.md
  wifi-setup/   처음 설치용 BLE Wi-Fi 설정 서비스 (Python, bless) — wifi-setup/README.md
  app/          앱 (React + Vite + TypeScript, Capacitor 설정 포함)
```

## 실행

터미널 두 개가 필요하다.

**1. 보드 서버 (센서 없이 가짜 밤)**

파이썬 패키지는 [board/README.md](board/README.md#pi에-배포)의 목록을 설치한다(scikit-learn은 모델 저장 버전과 같아야 한다).

```bash
cd board
python3 server.py --source fake --speed 60 --dev --db ~/sleepai-dev.db
```

`--speed 60`은 밤을 60배 빨리 감고, `--dev`는 앱의 테스트 도구와 `tools/sleepai` 명령이 쓰는 `/dev/*` API를 켠다.
`--db`를 주지 않으면 `board/sleepai.db`에 저장된다(저장소에서 무시되지 않는 파일). 모델을 불러오느라 켜지는 데 1분쯤 걸릴 수 있다.

**2. 앱**

```bash
cd app
npm install
npm run dev
```

브라우저에서 http://localhost:5173 을 연다. 크롬 개발자 도구의 기기 모드로 보면 폰 화면과 같다.

**폰에서 보기**: 폰과 PC를 같은 Wi-Fi에 두고 폰 브라우저에서 `http://<PC IP>:5173` 을 연다.
기기 찾기 화면에 PC의 서버가 자동으로 잡힌다.

## 화면

| 화면 | 경로 | 부르는 API |
| --- | --- | --- |
| Setup | `#/setup` | 없음 |
| DeviceSearch | `#/search` | /info |
| WifiSetup (새 보드 설치) | `#/wifi-setup` | BLE (wifi-setup), 접속 후 /info |
| Pairing | `#/pair` | /info, /pair |
| Home | `#/home` | /status, /events, /sessions/current/end |
| SleepSettings | `#/settings` | /settings. 수면 목표와 요일별 수면 일정 목록(ADR-0010). 연결이 끊기면 변경을 모아 두었다가 다음 연결 때 보낸다(ADR-0008) |
| ScheduleEdit | `#/settings/:id` | /settings. 일정 하나의 요일·다이얼·알람 편집과 목표 충족 표시, `new`는 새 일정 |
| History | `#/history` | /sessions |
| SessionDetail | `#/session/:id` | /sessions/{id} |
| Coaching | `#/coaching` | /sleep-debt, /settings. 수면 도움 정보는 앱 고정 문구(`app/src/sleepTips.ts`) |
| Calibration | `#/calibration` | /calibration |
| DeviceInfo | `#/device` | /info, /status, /pair |

알람 울림 화면은 /events로 알람 이벤트를 받으면 어느 화면에서든 전체 화면으로 뜬다.

화면 디자인은 [시안](design/ui-draft-v1.html)과 [앱 UI 개편 계획](../docs/APP_UI_REDESIGN_PLAN.md)을 따른다.
글꼴(Fraunces, IBM Plex Sans KR, 둘 다 OFL)은 인터넷 없이도 보이도록 `app/public/fonts/`에 넣어 두었다.
글자 범위를 바꾸려면 `tools/subset_fonts.py`로 다시 만든다(`pip install fonttools brotli` 필요).

## 프로토타입에서 실제와 다른 점

- **페어링**: 코드 입력 없이 바로 토큰을 받는다. 화면의 '코드 입력 생략' 안내 카드는 시연을 위해 지웠다(2026-12-01). 코드 검사는 연결 계획 2단계에서 붙인다.
- **기기 찾기**: 웹에서는 mDNS 검색이 안 돼서 마지막 주소, 기본 주소(같은 호스트의 8000번), `<호스트 이름>.local`, 같은 `/24` 대역 훑기, IP 직접 입력 순으로 찾는다(`app/src/discovery.ts`). 보드 호스트 이름 후보는 `VITE_BOARD_HOSTS=이름1,이름2 npm run dev`처럼 넣을 수 있다. 연결이 끊기면 같은 `device_id`의 보드를 다시 찾아 주소를 고친다.
- **알람**: 울림 화면만 있다. 백그라운드 실행, 소리, 잠금 화면 표시는 없다.
- **설치 보정**: 누운 상태 한 단계([ADR-0011](../docs/adr/0011-calibration-lying-only.md))를 보드 서버가 잰다. 가짜 밤(`--source fake`)에서 보정 화면을 끝까지 해 본 결과는 기록되지 않았다.
- **새 보드 설치(BLE)**: 블루투스로 보드에 Wi-Fi를 알려 준다(ADR-0006, 제안). 아이폰 Safari는 Web Bluetooth가 없어 앱에서만 되고, 크롬은 웹에서도 된다.
  개발 서버에서 `#/wifi-setup?fake=1`로 열면 블루투스 없이 가짜 보드(코드 `123456`, 비밀번호 `sleepai123`)로 화면을 시험할 수 있다. 실제 보드와 BLE로는 아직 시험하지 않았다.
- **연결 해제**: '앱에서만 해제'(토큰만 폐기, 보드 Wi-Fi 유지)와 '보드 Wi-Fi도 초기화'(`POST /network/reset`, 보드가 Wi-Fi를 지우고 BLE 설정 모드가 됨 → 앱은 새 보드 설치 화면으로) 중에서 고른다. sleep1에서 초기화 → BLE로 다시 Wi-Fi 설정까지 확인했다(2026-12-15, Pi에 [polkit 규칙](board/deploy/50-sleepai-wifi-reset.rules) 필요).
- **테스트 영역**: DeviceInfo 화면 맨 아래 작은 "테스트 도구" 버튼을 누르면 열리는 시트에서 현재 상태 변경, 알람 발행,
  시각 동기·SmartThings 상태 변경, 토큰 폐기(401)를 눌러볼 수 있다. 서버의 `/dev/*` API를 쓰므로 보드 서버를 `--dev`로 켜야 한다.
- **데이터**: 보드 서버가 SQLite(`--db`)에 쌓은 세션만 보인다. 예시 세션은 만들지 않으므로 처음에는 기록이 비어 있다.

## API 응답 형식

설계서 2.2에는 API별 "주는 정보"만 있어서, JSON 필드는 프로토타입용 초안으로 잡았다.
`app/src/types.ts`와 `board/server.py`가 같은 형식을 쓴다. 전체 목록은 [시스템 설계서 부록 A](../docs/SYSTEM_DESIGN.md#부록-a-api-목록-반영)에 있다.

수면 추론은 보드에서 한다([ADR-0005](../docs/adr/0005-sleep-inference-location.md)). 앱은 `app/src/api.ts` 한 곳으로만 통신하므로,
실제 보드가 같은 주소와 응답 형식을 주면 화면 코드는 그대로 쓴다.

## Android·iOS 앱으로 만들기 (Capacitor)

Capacitor 8을 쓴다(2026-12-01, BLE 플러그인이 8.x에서만 Swift Package Manager를 지원해서 7에서 올림).
iOS는 Xcode 26 이상이 있는 Mac, Android는 Android Studio가 필요하다.

iOS 프로젝트(`app/ios`)는 저장소에 들어 있다(Info.plist 권한 설정 포함). 의존성은 Swift Package Manager로 받으므로 CocoaPods는 필요 없다.

```bash
cd app
npm install
npm run cap:sync         # 웹 빌드 후 ios에 복사. 웹 코드를 바꿀 때마다
npx cap open ios         # Xcode에서 열기
npx cap add android      # Android는 아직 프로젝트가 없다. 처음 한 번
```

명령줄로 시뮬레이터용 빌드만 확인하려면:

```bash
xcodebuild -project ios/App/App.xcodeproj -scheme App -configuration Debug \
  -destination 'platform=iOS Simulator,name=iPhone 17 Pro' build
```

- 폰 앱에서 `localhost`는 폰 자신이다. 기기 찾기 화면에서 PC의 IP를 직접 넣는다.
- Android는 `capacitor.config.ts`의 `androidScheme: 'http'`, `cleartext: true`로 보드의 일반 HTTP 요청을 허용했다.
- iOS `ios/App/App/Info.plist`에는 로컬 네트워크 HTTP 허용(`NSAppTransportSecurity` → `NSAllowsLocalNetworking`),
  로컬 네트워크 사용 설명(`NSLocalNetworkUsageDescription`), 블루투스 사용 설명(`NSBluetoothAlwaysUsageDescription`)을 넣어 두었다.
  블루투스 설명이 없으면 새 보드 설치 화면에서 앱이 종료된다. iOS 시뮬레이터에서는 블루투스가 안 되므로 실기기로 시험한다.
- iOS 시뮬레이터에서 `localhost`는 Mac이다. Mac에서 보드 서버를 가짜 밤(`--source fake`)으로 켜 두면 기본 주소로 바로 잡힌다.

## 네이티브로 붙여야 하는 것

- mDNS 기기 검색 (DeviceSearch)
- 알람: 정확한 시각 예약, 백그라운드 실행, 잠금 화면 위 울림 (Android와 iOS 각각)
- 토큰 암호화 저장 (지금은 브라우저 저장소)
