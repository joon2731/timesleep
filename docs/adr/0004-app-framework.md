# ADR-0004: 앱 프레임워크

- 상태: **Accepted**
- 결정일: 2026-11-16.
- 근거: [설계 결정사항](../DESIGN_DECISIONS.md) '확정' — 앱 프레임워크, [시스템 설계서](../SYSTEM_DESIGN.md) 3장.
- 관련 문서: [ARCHITECTURE](../ARCHITECTURE.md#앱), [앱 ↔ 보드 연결 계획](../APP_BOARD_CONNECTION_PLAN.md).

## 컨텍스트

앱은 Android와 iOS를 모두 지원하고, 같은 로컬 Wi-Fi에서 기기의 HTTP/JSON API로 통신한다. 명세서와 이전 설계서 3장은 "Android 앱", "Kotlin·Compose"로 적혀 있었다.

## 결정

- 웹(React + TypeScript + Vite)으로 화면을 한 번 만들고 Capacitor로 감싸 Android·iOS 앱으로 만든다.
- 웹으로 안 되는 기능만 네이티브로 붙인다: mDNS 기기 검색, 알람(정확한 시각 예약, 백그라운드 실행, 잠금 화면 위 울림), 토큰 암호화 저장.
- 보드 통신은 `api.ts` 한 곳에 모은다.

## 선택 이유와 대안

기록된 의도는 "화면을 웹으로 한 번 만들고 두 플랫폼에 쓴다"는 것이다. 대안(Kotlin·Compose 등)과의 구체적 비교 근거는 미기록이다.

## 결과와 후속 확인

- 명세서의 "Android 앱"과 설계서 3장 그림의 Kotlin·Compose 표기는 수정이 필요하다.
- Android는 보드의 일반 HTTP를 허용한다(`androidScheme: 'http'`, `cleartext: true`). iOS는 Info.plist에 `NSAllowsLocalNetworking`과 `NSLocalNetworkUsageDescription`을 넣는다.
- 프로토타입: [sleepai-app/app](../../sleepai-app/README.md). 2026-12-01 iOS 프로젝트를 만들어 아이폰 실기기에 설치했다. Android 프로젝트는 아직 없다.
- Android 최소 버전은 미결이다.
- 2026-12-01 Capacitor 7 → 8로 올렸다. BLE 플러그인의 Swift Package Manager 지원 때문이다([연결 계획 5단계](../APP_BOARD_CONNECTION_PLAN.md#5단계--ios-네이티브-mac)). iOS 프로젝트(`app/ios`)를 만들어 저장소에 넣었다.
