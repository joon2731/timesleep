# 처음 설치용 BLE Wi-Fi 설정 서비스

보드가 Wi-Fi에 연결돼 있지 않으면 BLE로 광고하고, 앱이 보낸 Wi-Fi 정보로 접속한다.
[ADR-0006](../../docs/adr/0006-wifi-onboarding-ble.md)(Proposed)과 [연결 계획 6단계](../../docs/APP_BOARD_CONNECTION_PLAN.md)의 구현이다.
가짜 보드 서버(`mock-board`)와 따로 도는 프로세스라 실제 보드 소프트웨어로 그대로 옮길 수 있다.

> **상태 (2026-12-01):** 시제품 보드 sleep1(Pi Zero 2 W, Debian 13 trixie, Python 3.13)에 systemd 서비스로 설치하고, 보드의 Wi-Fi 연결을 끊은 상태에서 아이폰 앱으로 전체 흐름을 확인했다.
> hello → 페어링 코드 → Wi-Fi 목록(여러 조각 알림) → 접속(KT 공유기 WPA2, 약 1.4초) → 앱이 `/info` 확인 후 페어링으로 이동.
> 첫 시도는 `nmcli device wifi connect`가 실패했고 앱에는 '비밀번호가 맞지 않아요'로 보였다. 같은 망의 기존 프로필과 충돌했던 것으로 보이나, 로그가 재부팅으로 지워져 원문은 확인하지 못했다. 이후 전용 프로필(`sleepai-wifi`)에 보안 방식을 직접 지정하는 방식으로 바꿔 성공했다.
> Mac에서는 Claude Code 등 다른 앱이 띄운 터미널 프로세스가 블루투스 권한이 없어 macOS가 프로세스를 종료했다(SIGABRT).

| 파일 | 내용 |
| --- | --- |
| `setup_service.py` | 실행 진입점. Wi-Fi 상태를 10초마다 보고 BLE 광고를 켜고 끈다 |
| `protocol.py` | 메시지 형식, 조각 나누기·모으기, 페어링 코드 확인·잠금. BLE와 무관 |
| `ble.py` | bless로 GATT 서버를 연다 (라즈베리파이 BlueZ, Mac CoreBluetooth) |
| `wifi.py` | NetworkManager(`nmcli`) 구현과 개발용 가짜 구현 |
| `stdio_bridge.py` | 시험용. BLE 대신 표준 입출력으로 같은 프로토콜을 돌린다 |
| `test_protocol.py` | 프로토콜·`nmcli` 출력 해석 시험 |
| `sleepai-wifi-setup.service` | systemd 등록 예시 |
| `install-root.sh` | 블루투스 차단 해제 + systemd 등록 (root로 실행) |

## 라즈베리파이에서 실행

라즈베리파이 OS Bookworm 이후(NetworkManager 기본)를 가정한다. sleep1에서는 아래를 확인했다(2026-12-01).

- 블루투스가 rfkill로 차단돼 있었다(`hci0` DOWN). `rfkill unblock bluetooth`가 필요하다.
- 기본 사용자는 `bluetooth` 그룹이 아니고, NetworkManager 접속 변경(`network-control`)은 SSH 세션에서 인증을 요구한다. 그래서 서비스는 root로 돈다.

```bash
cd sleepai-app/wifi-setup
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
sudo ./install-root.sh always    # 처음 시험: Wi-Fi가 있어도 광고. 평소에는 인자 없이(auto)
journalctl -u sleepai-wifi-setup -f   # 로그 (adm 그룹이면 sudo 없이 볼 수 있다)
```

- 처음 실행하면 페어링 코드 6자리를 만들어 `data/pairing_code`에 저장하고 로그에 한 번 보여 준다. 보드 라벨에 인쇄할 값이다. 연결 계획 2단계에서 `/pair`도 이 파일을 쓰게 한다.
- `--mode auto`(기본)는 Wi-Fi에 연결돼 있지 않을 때만 광고한다. 접속에 성공하면 결과를 앱에 보낸 뒤 30초 후 광고를 멈춘다.
- `--mode always`로 SSH 접속 중에 다른 Wi-Fi로 접속시키면 SSH가 끊긴다. 시험은 같은 Wi-Fi를 다시 고르거나 `--fake`로 한다.
- 부팅 때 실행: `install-root.sh`가 이 폴더 경로로 서비스 파일을 만들어 등록한다.
- 앱이 접속 후 `/info`로 보드를 확인하므로 가짜 보드 서버(8000번)도 켜져 있어야 한다.

## 개발용 가짜 모드

`--fake`는 Wi-Fi를 실제로 바꾸지 않는다. 망 3개(Home-2.4G, Cafe Free WiFi, Office:2F)를 보여 주고 비밀번호 `sleepai123`에만 접속한 것으로 한다.
앱도 개발 서버에서 `#/wifi-setup?fake=1`로 열면 블루투스 없이 같은 가짜 보드(코드 `123456`)로 화면을 시험할 수 있다.

## 프로토콜

GATT 서비스 하나에 특성 두 개. UUID는 앱 `app/src/wifiSetup.ts`와 같다.

| 이름 | UUID | 방향 |
| --- | --- | --- |
| 서비스 | `6725aa1a-f7c8-4477-80c2-2f2295eae00f` | |
| RX | `6725aa1b-f7c8-4477-80c2-2f2295eae00f` | 앱 → 보드, 쓰기 |
| TX | `6725aa1c-f7c8-4477-80c2-2f2295eae00f` | 보드 → 앱, 알림 |

메시지는 UTF-8 JSON 한 줄 + `\n`을 180바이트씩 나눠 보낸다. 요청은 `hello`, `auth`(페어링 코드), `scan`, `connect`이고 형식은 `protocol.py` 맨 위 설명에 있다.
`scan`과 `connect`는 페어링 코드 확인 뒤에만 된다. 코드를 5번 틀리면 60초 잠근다. `hello`를 보내거나 BLE 연결이 끊기거나 5분 동안 요청이 없으면 다시 코드를 받는다.

## 시험

```bash
.venv/bin/python test_protocol.py
```

앱 쪽 구현(`wifiSetup.ts`)과 이 프로토콜이 맞는지는 `stdio_bridge.py`에 Node로 앱 코드를 붙여 확인했다(2026-12-01: hello, 틀린 코드, 인증 전 scan 거부, scan, 한글 비밀번호가 여러 조각으로 나뉜 connect, 접속 성공, 끊김 처리).

## 알려진 한계 (프로토타입)

- **BLE 구간은 암호화하지 않는다.** Wi-Fi 비밀번호가 평문으로 간다. 페어링 코드는 접근만 막는다. 인증·암호화 방식은 미정이다(SER-001, 연결 계획 5장).
- `nmcli`에 비밀번호를 명령 인자로 넘겨 접속하는 동안 프로세스 목록에 보인다.
- 아이폰이 서비스 UUID로 보드를 찾고 연결하는 것은 확인했다. 광고에 이름(`sleepai-XXXX`)이 함께 실리는지는 따로 확인하지 않았다.
- 조각 크기 180바이트(iPhone MTU 185 이상 가정)로 여러 조각인 Wi-Fi 목록까지 아이폰에서 받았다(2026-12-01). 다른 폰·Android는 확인하지 않았다.
- 앱으로 설정한 Wi-Fi는 `sleepai-wifi` 프로필(자동 연결 우선순위 10)로 저장된다. 이미 있던 프로필은 지우지 않는다.
- 로그는 journal과 함께 `data/setup.log`에도 남는다(재부팅해도 유지). 비밀번호는 기록하지 않는다.
- 회사용(802.1X) Wi-Fi와 5GHz 전용 망은 지원하지 않는다.
