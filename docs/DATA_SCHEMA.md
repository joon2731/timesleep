# 공통 데이터 형식

## 상태와 매핑 원칙

저장 원칙과 상태 값은 [시스템 설계서](SYSTEM_DESIGN.md) 2.4·10장이 기준이다. API의 JSON 필드는 **프로토타입 초안**이며 `sleepai-app/app/src/types.ts`와 `sleepai-app/mock-board/server.py`가 같은 형식을 쓴다. 센서 원시 데이터의 형식은 실물 확인 전이다([HARDWARE](HARDWARE.md)).

센서가 제공하지 않는 값은 생성하거나 0으로 채우지 않는다. 미측정값은 `null`로 표현한다.

## 저장

- 모든 원본 데이터는 보드 안 SQLite 파일 하나에 저장한다. SmartThings는 저장하지 않는다. 앱은 집 밖 조회를 위해 최근 14일 기록 등의 **조회용 사본**을 폰에 저장하고 연결될 때 최신화한다([ADR-0009](adr/0009-app-data-copy.md), 2026-12-01 원래 규칙 변경). 설계서 ERD는 테이블 13개다(그림은 텍스트로 옮겨지지 않음).
- 시각은 UTC로 저장하고 화면에는 현지 시간으로 보여준다. API 시각은 ISO 8601(UTC)이다.
- 값이 비어 판정하지 못한 구간은 판정 행을 남기지 않는다.
- 쓰기는 트랜잭션 단위로 처리해 전원이 꺼져도 DB가 손상되지 않게 한다.
- 하루 한 번 보관 기간이 지난 행을 지우되, 열린 세션과 대기 중 일정은 남긴다. 보관 기간은 미정이다.

## 상태와 이벤트 (확정)

| 현재 상태 값 | 앱 표시 |
| --- | --- |
| `AWAY` | 침대에 없음 |
| `IN_BED_AWAKE` | 침대에 있음 |
| `ASLEEP` | 수면 추정 중 |
| `SENSOR_ERROR` | 센서 연결 확인 |

- 이벤트 종류: `state_changed`, `sleep_onset`, `wake`, `session_end`, `alarm`. 이벤트마다 순번(`seq`)이 있고 `/events?after={seq}`로 이후 것만 가져온다.
- 이전 초안의 수면 추정 상태(`absent` / `awake` / `asleep` / `unknown`)는 위 상태 값으로 대체했다.

### 표시용 상태 (프로토타입 초안, 2026-12-14)

- `/status`의 `display_state`는 앱 화면에 보여 주는 상태다. 값은 위 표와 같고, 침대에 있는 상태에서 나갈 때만 `state`보다 먼저 `AWAY`가 된다. 그 밖에는 `state`와 같다.
- 수면 판정, 세션 기록, 이벤트(`state_changed` 등), SmartThings 연동은 `state`만 쓴다(`state`가 바뀌는 시간은 아래 '빠른 재실' 참고). 잘못 본 나감이면 `display_state`만 원래 값으로 돌아간다.
- 실제 보드 서버(`sleepai-app/board`)만 이 값을 준다. 가짜 보드 서버는 주지 않으며, 앱은 값이 없으면 `state`를 보여 준다.
- 바뀌는 시간(빠른 나감 5초 + 5초, 확정 나감 10초 + 20초)은 실험 전 값이다. 실제 녹화로 확인하지 않았다 — [인수인계 문서](BOARD_CALIBRATION_HANDOFF.md#9-표시용-빠른-나감-2026-12-14-추가).

### 빠른 재실 (프로토타입 초안, 2026-12-14)

[ADR-0012](adr/0012-quick-presence-when-not-sleepy.md)에 따른다. 상태 값과 기존 필드는 그대로다.

- 설치 보정이 있고 잠든 것 같지 않을 때는 `state` 자체가 빠르게 바뀐다(들어옴 1초, 나감은 3초 창이 비고 8초 확인해 약 10초. 실험 전 값). 이때 `display_state`는 `state`와 같다.
- 수면 중이거나 마지막 30초 구간이 잠으로 보였으면 위 '표시용 상태'의 동작 그대로다.
- 빠른 길로 바뀐 `state_changed` 이벤트의 payload에는 `by: "quick"`이 더해진다. 이전 길로 바뀐 이벤트에는 이 칸이 없다.
- 보드는 매초 재실 값을 `presence_log/presence_YYYYMMDD.csv`에 적는다(14일 보관, API로는 주지 않음). 칸: `t, state, shown, score, quick_score, ratio, present, present_fast, present_quick, sleepy, p_sleep`. 형식은 미확정이다.
- 같은 폴더의 `bins_YYYYMMDD.csv`에는 거리 칸별 흔들림의 1분 중앙값을 적는다. 칸: `t, state, sleepy, zone_from, zone_to, b0…`.

### 설치 보정 (프로토타입 초안, 2026-12-14)

[ADR-0011](adr/0011-calibration-lying-only.md)에 따라 필드를 더했다. 기존 필드는 그대로다.

- `/status.calibration.stage`: 재실 기준의 단계. `provisional`(누운 값만 있음), `confirmed`(빈 침대 값까지 반영), `null`(보정이 없거나 재실 기준을 만들지 않는 입력).
- `/status.calibration.needs_recalibration`: 다시 보정해야 하면 `true`. 하루를 봐도 침대가 비어 보인 적이 없거나, 밤에 본 자리가 수동 보정의 자리에서 3칸(약 26cm) 넘게 벗어난 경우다([ADR-0013](adr/0013-refine-bed-zone-nightly.md)).
- `/calibration`: `steps`는 한 단계(`lying`). 진행 중에는 `seconds_left`, 실패하면 `reason`, 통과하면 `result`(`distance_m`: 누운 사람을 본 거리, `stage`).
- 보드 DB의 `calibration.result`에 침대 칸·누운 값·빈 침대 값·기준값을 JSON으로 저장한다. 침대 칸은 밤마다 다듬어지며(ADR-0013), 수동 보정 때의 칸(`anchor`)과 마지막 밤에 본 것(`night`)을 같이 저장한다. 값의 크기는 센서 설정에 따라 달라지므로 형식은 미확정이다.

## 30초 판정 (프로토타입 초안)

- 세션 상세의 판정 기록은 `sleep` / `wake` / `away` / `none`(판정 없음) 라벨과 수면 확률(0~1, 없으면 null)을 갖는다.
- `[확인 필요]` 판정 없음 행은 저장하지 않으므로, 30초보다 긴 빈틈을 앱이 채울지 API가 구간을 만들어 줄지 정해야 한다(설계서 4장 SessionDetail).

## TBD

- 센서의 실제 지원 항목과 각 단위·갱신 주기.
- 센서 원시 데이터의 저장·재생 형식과 순번 규칙.
- SQLite 테이블 13개의 필드 정의(ERD 원본 그림 필요).
- API JSON 필드의 확정.

실물 확인 전 예시 숫자나 고정 스키마를 확정된 계약처럼 사용하지 않는다. 형식 변경의 협업 절차는 [README](../README.md#팀-협업)를 따른다.
