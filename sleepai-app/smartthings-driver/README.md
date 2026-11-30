# sleep ai SmartThings Edge Driver

설계서 2.3 구현. SmartThings 허브에서 돌면서 같은 Wi-Fi의 보드를 SSDP로 찾고,
`client=smartthings`로 페어링한 뒤 3초마다 `/events?after={seq}`를 가져와 SmartThings 상태로 바꾼다.

| 보드 | SmartThings |
|---|---|
| AWAY | 재실 센서 `not present`, 수면 센서 `not sleeping` |
| IN_BED_AWAKE | `present`, `not sleeping` |
| ASLEEP | `present`, `sleeping` |
| SENSOR_ERROR | 보내지 않음. 재실·수면 값은 그대로 두고 허브 로그에만 남김 (앱에서만 표시) |
| alarm 이벤트 | `기상 알람` 컴포넌트 버튼 `pushed`. 사유(목표 충족 / 최종 기상 시각)는 구분하지 않음 |
| 보드 응답 없음 3회 | 기기 오프라인 |

원시 측정값은 올리지 않는다(SER-002).

## 파일

```
config.yml                  드라이버 정보, LAN·검색 권한
profiles/sleepai-board.yml  기기 구성(capability)과 기기 설정(페어링 코드, 보드 주소, 조회 간격)
src/init.lua                상태 반영, 폴링, 생명주기
src/board.lua               보드 HTTP 클라이언트
src/discovery.lua           SSDP 검색 (보드는 mock-board/ssdp.py가 응답)
```

## 설치 (한 번)

PC에 SmartThings CLI를 설치하고 삼성 계정으로 로그인한다(처음 명령을 칠 때 브라우저가 열린다).

```powershell
npm install -g @smartthings/cli
```

`smartthings-driver` 폴더에서:

```powershell
smartthings edge:drivers:package .
smartthings edge:channels:create
smartthings edge:channels:assign
smartthings edge:channels:enroll
smartthings edge:drivers:install
```

- `package`: 드라이버를 올린다. 출력의 드라이버 ID를 기억해 둔다.
- `channels:create`: 개인 채널을 만든다 (이름 예: sleepai-dev).
- `channels:assign`: 드라이버를 채널에 넣는다.
- `channels:enroll`: 허브를 채널에 등록한다.
- `drivers:install`: 허브에 드라이버를 설치한다.

그다음 SmartThings 앱 → **기기 추가 → 주변 기기 검색**. `sleep ai (sleep1)` 기기가 생긴다.

## 지금 설치된 것 (2026-11-30)

| 항목 | ID |
|---|---|
| 드라이버 (sleep ai) | `776d0b0e-d8f1-4fa2-9e0b-f25fceb54028` |
| 채널 (sleepai-dev) | `6ff09c87-f7c8-4b96-88f7-94515e603f30` |
| 허브 (SmartThings v3 Hub) | `9da43f36-7147-472f-a5a4-cfd7e5875323` |

CLI 로그인은 브라우저 방식이 `'redirect_uri' could not be validated`로 막혀서 개인 토큰을 쓴다.
`tools/set-st-token.ps1`을 실행해 https://account.smartthings.com/tokens 에서 발급한 토큰을 넣는다.

## 코드를 고친 뒤

```powershell
smartthings edge:drivers:package . --channel 6ff09c87-f7c8-4b96-88f7-94515e603f30 --hub 9da43f36-7147-472f-a5a4-cfd7e5875323
```

(`--channel`과 `--hub`를 주면 올리기·채널 배정·허브 설치를 한 번에 한다.)

로그 보기 (허브와 PC가 같은 Wi-Fi일 때):

```powershell
smartthings edge:drivers:logcat
```

## 시연: SSH로 상태 바꾸기

센서·수면 분석 없이 보드 상태를 직접 바꿔 앱과 SmartThings를 함께 움직인다.
명령 원본은 `tools/sleepai`, 파이에는 `~/.local/bin/sleepai`로 설치돼 있다.

```powershell
ssh timesleep@172.30.1.92
```

```
sleepai status              현재 상태, 누적 수면, SmartThings 연결 여부
sleepai bed                 침대에 있음 (= sleepai state IN_BED_AWAKE)
sleepai sleep               수면 중
sleepai away                침대에 없음
sleepai error               센서 이상 (앱에만 표시, SmartThings에는 안 보냄)
sleepai alarm               기상 알람 → SmartThings '기상 알람' 눌림
sleepai end                 지금 수면 종료
sleepai sync on|off         보드 시각 동기 표시
sleepai demo [초]           하룻밤 자동 진행 (전체 시간, 기본 60초. 예: sleepai demo 120)
```

- `/dev/*`는 파이 자신에서 부를 때만 토큰 없이 통과한다. 밖에서 부르면 401이다.
- 세션은 `away` 다음에 `bed`를 해야 새로 시작된다. 세션이 없을 때 `end`를 하면 409가 난다.
- 서버를 다시 켜면 상태와 이벤트 순번이 처음으로 돌아간다. 드라이버는 순번이 줄어든 것을 보고 현재 상태로 다시 맞춘다.

## SmartThings 루틴 예시

- 조건 `수면 상태: 수면 중` → 조명 끄기
- 조건 `기상 알람: 눌림` → 조명 켜기, 스피커 알림
- 조건 `수면 상태: 없음(not present)` → 에어컨 끄기

## 확인할 것

- `sleepSensor`는 표준 capability지만 앱 화면·루틴에서 보이는지는 확인이 필요하다 (결정사항 문서의 미결 항목).
  `package` 단계에서 거부되거나 루틴에 안 나오면, 프로필에서 `sleepSensor`를 빼고 다른 표준 capability로 바꾸거나
  커스텀 capability를 만든다.
- 입면 이벤트는 보드가 입면을 확정한 시점(약 15분 뒤)에 오므로 루틴도 그만큼 늦게 동작한다(설계서 6.3).
- 허브·드라이버가 재시작돼 밀린 이벤트를 받을 때 2분보다 오래된 알람은 버튼을 누르지 않는다.
- 보드 IP가 바뀌면 자동으로 다시 검색한다. 안 되면 기기 설정의 `보드 주소`에 `172.30.1.92` 같은 IP를 넣는다.
- 허브 토큰은 보드에 한 개만 둔다. 다시 페어링하면 이전 허브 토큰은 폐기된다.
