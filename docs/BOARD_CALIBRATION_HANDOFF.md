# 이어서 할 일: 재실(침대 나감) 기준을 캘리브레이션에 넣기

> 경로 안내: 이 문서의 `2_board/…`와 `best/…`는 연구용 작업 폴더(`Documents/mokwontimesleep/SleepAI_v6_iwr_patch`, 이 저장소 밖) 기준이다. 같은 보드 코드는 이 저장소의 `sleepai-app/board/`에 있다(2026-12-14 기준 내용 동일). `overnight/…`, `3_sim/…`, `models/…` 경로도 그 작업 폴더 안이다.

2026-12-14 03:00 기준 상황 정리. 다른 채팅에서 이 파일과 `CLAUDE.md`, `overnight/STATUS.md`, `overnight/LOG.md`(12-14 항목)를 읽고 이어 간다. 작업 규칙은 `CLAUDE.md`의 "절대 규칙"과 "Pi에서 직접 재기"가 그대로 적용된다.

## 1. 하려는 것

침대에서 나와도 `AWAY`로 늦게 바뀐다. 재실 기준값이 모의실험의 빈 방을 근거로 고정돼 있어 이 방에 맞지 않는다. **설치 보정(캘리브레이션) 때 그 방의 빈 침대 신호를 재서 재실 기준을 정하도록 만든다.**

사용자 결정: "이거 캘리브레이션 기능에 넣자." 그리고 "기존 캘리는 미구현 상태"라고 했다.

## 2. 지금 돌아가는 것

- **Pi(`timesleep@172.30.1.92`, Raspberry Pi 3B + IWR6843ISK-ODS):** 사용자가 직접 띄운 서비스 `sleepai-board.service`(systemd 사용자 서비스)가 `~/sleepai/v6`에서 `~/sleepai_bench/venv/bin/python server.py --source iwr --cfg iwr_sleep_20hz_pad.cfg`로 돌고 있다. 포트 8000. 파일은 이 폴더의 `best/`와 md5가 전부 같다.
- **서비스가 센서 포트(`/dev/ttyUSB0`·`1`)를 잡고 있다.** 내 녹화 도구는 서비스가 멈춰 있을 때만 쓸 수 있다. 서비스는 사용자 것이라 내가 멈추거나 다시 띄우지 않는다. 멈추는 명령(사용자가 실행): `systemctl --user stop sleepai-board.service`
- **모델·판정:** `best/models/model_2026-12-13_iwr_20hz`. 30초마다 수면 확률, 기준 0.45, "잠"이 10분 이어지면 `ASLEEP`.
- **12-14에 고친 것:** Pi 3 USB의 프레임 빠짐(32% → 0~0.5%). `2_board/iwr_reader.py`의 `FrameParser._salvage` + 설정 파일 `iwr_sleep_20hz_pad.cfg`(`guiMonitor -1 0 1 1 1 0 0`). 실행할 때 `--cfg iwr_sleep_20hz_pad.cfg`를 줘야 효과가 난다.

## 3. 재실 판정이 지금 어떻게 되는가

`2_board/iwr_phase.py`:

- 매초, 최근 10초(`PRESENCE_SEC`) 프레임에서 거리 칸별 흔들림 `dyn = mean|z − 평균|`을 구한다.
- 찾는 범위 `SEARCH_M = (0.3, 1.5)`m 안에서 흔들림이 가장 큰 칸을 사람 칸으로 본다(`find_person_bin`).
- **재실 비율 = 사람 칸 흔들림 / 전체 칸 흔들림의 중앙값**(`presence`).
- 이력 규칙(`_update_presence`, 모드 `hyst`):
  - 들어옴: 비율 ≥ 10(`PRESENCE_RATIO`), 또는 ≥ 3.0(`PRESENCE_LOW_RATIO`)이 30초(`PRESENCE_LOW_SEC`) 이어짐
  - 나감: 비율 < 2.6(`PRESENCE_OFF_RATIO`)이 10초(`PRESENCE_OFF_HOLD`) 이어짐
  - 근거값: `PRESENCE_EMPTY_RATIO = 2.3` — 모의 빈 방의 비율(2.1~2.4). 들어옴 기준은 그 1.3배, 나감 기준은 1.13배.
- 그 위에 `2_board/realtime.py`의 `StateMachine`: 재실 5초(`PRESENCE_ON_SEC`) → `IN_BED_AWAKE`, 없음 20초(`PRESENCE_OFF_SEC`) → `AWAY`. 그래서 나감은 가장 빨라도 30초.

## 4. 실제로 본 것 (12-14)

| 상황 | 재실 비율 | 출처 |
| --- | --- | --- |
| 가만히 누움(1분 녹화, 0.44~0.52m) | 25~54 | `overnight/logs/rec_lying_1min_20261214.log` |
| 가만히 누움(5분 녹화, 더 가만히) | 6.5~19(중앙 9.8) | `overnight/logs/rec_lying_5min_20261214_board.log` |
| 침대에 없음, 사용자가 근처(1.0~2.2m)에 있음, 30초 × 2 | 1.4~2.8 | `overnight/cache/real/losstest_pad_salvage_1·2.npz` |
| 모의 빈 방 | 2.1~2.4 | 기준값의 근거 |
| 방에 아무도 없는 빈 침대 | **잰 적 없음** | — |

- 실제 서비스 기록(`~/sleepai/v6/sleepai.db`, 읽기 전용으로 봄): 02:43:15 들어옴(누운 지 5초) → 판정 18개 전부 `wake` → **02:52:18에야 나감.** 사용자가 실제로 침대를 나온 시각은 아직 못 들었다(02:49쯤이면 3분 넘게 지연).
- 추정 원인: 침대에 없을 때의 비율(1.4~2.8)이 나감 기준 2.6에 걸쳐 있다. 침대를 나와도 센서 1.5m 안에서 움직이면 2.6을 넘는 초가 섞여 "10초 연속" 세기가 계속 처음으로 돌아간다. **확인된 사실이 아니라 추정이다** — 서비스의 초별 비율은 기록이 안 남는다.
- 누워 가만히 있을 때의 비율(최저 6.5)과 침대에 없을 때(최고 2.8) 사이에는 간격이 있다. 기준을 그 사이에 방마다 잡을 여지가 있다.
- 서비스가 켜질 때 경고 한 번: `iwr_phase.py:106 RuntimeWarning: invalid value encountered in scalar divide` — 전체 칸 중앙값이 0일 때 0으로 나눔. 같이 고칠 것.

## 5. 기존 캘리브레이션 코드의 상태

`2_board/server.py`에 `Calibration` 클래스와 `/calibration` API가 있다(설계서 8장, 3단계).

- 단계(`CFG["CALIB_STEPS"]`): `empty_bed` 60초 → `presence` 60초 → `still` 120초.
- 지금 하는 일은 **통과·실패 판정과 결과 저장뿐**이다. 단계마다 추적기가 이미 낸 `present` 비율, 거리, 움직임 양, `breath_ok`를 모아 기준(`present_ratio ≤ 0.1` 등)을 확인하고 `calibration` 테이블에 넣는다.
- **재 온 값을 추적기 기준에 되먹이는 부분이 없다.** `empty_bed`의 재실 비율 자체를 저장하지 않고(`noise`는 움직임 양의 중앙값), 저장된 보정을 켤 때 읽어 `iwr_phase`의 기준을 바꾸는 코드도 없다. `active_profile()`은 `/status`에 "보정 있음"으로만 쓰인다.
- 모순: `empty_bed` 단계의 통과 조건이 "추적기가 '없음'으로 봄"인데, 그 판단 자체가 고정 기준(2.6)에 달려 있다. 기준이 안 맞는 방에서는 보정이 실패한다.
- 사용자는 "기존 캘리는 미구현"이라고 했다. 앱 쪽 구현 여부는 이 폴더 밖이라 확인하지 않았다.

## 6. 만들 것 (제안, 정해진 것 아님)

1. **추적기가 초별 재실 비율을 밖으로 내게 한다.** `IWRTracker.ratio`는 이미 있다. `server.py`가 이것을 `Calibration.on_second`에 넘기게 한다.
2. **`empty_bed` 단계에서 비율 분포를 잰다.** 그 방의 빈 침대 비율(예: 최대값 또는 95% 값)을 `PRESENCE_EMPTY_RATIO` 자리에 쓴다. 통과 조건은 "'없음'으로 봄" 대신 "비율이 안정적이고 누운 단계와 충분히 떨어져 있음"으로 바꾼다.
3. **`presence`·`still` 단계에서 누운 사람의 비율과 사람 칸(거리)을 잰다.** 빈 침대 값과 누운 값 사이에 들어옴·나감 기준을 잡는다. 간격이 좁으면 실패(센서 위치 조정 안내).
4. **찾는 범위를 좁힌다(검토).** 누운 단계에서 잡힌 거리 ± 여유로 `SEARCH_M`을 줄이면, 침대 밖(책상)에서의 움직임이 재실로 잡히는 일을 줄일 수 있다.
5. **저장하고 켤 때 적용한다.** `calibration.result`에 기준값을 넣고, 서비스가 켜질 때 활성 보정을 읽어 추적기에 넘긴다. 보정이 없으면 지금의 고정값.
6. **0으로 나눔 처리**(`presence()`에서 중앙값 0).

지켜야 할 것:

- 앱 ↔ 보드 API 형식과 상태 값은 바꾸지 않는다(절대 규칙 7). `/calibration` 응답의 기존 필드는 그대로 두고, 필요하면 필드를 더한다.
- 보정이 없을 때의 출력은 지금과 같아야 한다(기존 저장소·모의 결과가 달라지지 않게). 바꾼 뒤 `python 3_sim/sim_iwr_from_sleepbrl.py --selftest`, 엔진 = 일괄 확인(`overnight/scripts/check_engine_batch.py models/<모델>`), `overnight/scripts/test_server_main.py <fs>`를 다시 돌린다.
- 파일을 고치기 전 `overnight/backup/<시각>_<파일>`로 복사. git은 쓰지 않는다.
- 재실 기준이 바뀌면 "있음"으로 보는 초가 달라져 수면 판정 입력도 달라질 수 있다. 모의에서 영향이 없는지 본다.

## 7. 먼저 필요한 녹화

기준을 정하려면 이 방의 실제 값이 필요하다. 서비스를 사용자가 멈춘 뒤에 잰다.

1. 방에 아무도 없는 빈 침대 5~10분
2. 침대 옆 평소 자리(책상)에 앉아 있는 상태 몇 분
3. 누웠다가 나오는 동작을 시각과 함께 몇 번(나감 지연을 재기 위해)

녹화 도구(Pi `~/sleepai_bench/rec/`, PC 사본 `overnight/pi/`):

- `rec_raw.py --wait 10 --sec N --cfg ../latest_2026-12-14b/iwr_sleep_20hz_pad.cfg --out X.npz` — 환경변수 `REC_CODE=latest_2026-12-14b`를 줘야 고친 읽기 코드로 받는다. 받은 프레임과 번호를 그대로 저장.
- PC에서 `python overnight/scripts/rebuild_rec.py X.npz` → `X_board.npz`·`X_true.npz`, 이어서 `python overnight/scripts/check_recording.py X_board.npz --model models/model_2026-12-13_iwr_20hz --range-step 0.08745 [--empty]` — 재실 비율 분포(①)가 나온다.
- 서비스 기록 읽기(읽기 전용): `~/sleepai_bench/venv/bin/python ~/sleepai_bench/rec/read_live_db.py`

## 8. 같이 남아 있는 결정 (이 작업과 별개)

- 실험 32의 대응(원 맞춤 창 15초 + 자세 바뀜 조건 학습)을 최종에 반영할지 — 모의에서 그 조건 +0.021, 다른 조건 차이 없음. 반영 안 하면 `2_board/iwr_phase.py`의 실험용 `fit_sec` 옵션을 `overnight/backup/1318_iwr_phase_before_fit_sec.py` 기준으로 되돌린다(단, 그 뒤에 들어간 변경이 없는지 확인하고).
- 실제로 잠든 동안의 판정은 아직 한 번도 못 봤다. 서비스를 켠 채 자면 `sleepai.db`에 남는다.
- 그 밖의 항목은 `overnight/STATUS.md` 6번.

## 9. 표시용 빠른 나감 (2026-12-14 추가)

이 저장소의 `sleepai-app/board/`에 넣었고, 12-14 05:10에 Pi의 `~/sleepai/v6`에 올려 서비스를 다시 띄웠다(10번과 함께). 연구용 작업 폴더의 `2_board/`·`best/`에는 없다.

- 사용자 결정: 나감을 화면에는 빨리 띄우고, 수면 쪽은 확실히 나갔을 때만 반영한다. 빠른 쪽은 5초 + 5초, 확정 쪽은 지금 값(10초 + 20초) 유지.
- `iwr_phase.py`: `IWRTracker.present_fast` 추가. 나감 기준(2.6) 아래가 5초(`PRESENCE_FAST_OFF_HOLD`) 이어지면 False. `present`와 `push_second`의 반환값은 그대로다.
- `realtime.py`: `StateMachine.shown` 추가. 침대에 있는 상태에서 빠른 재실 신호가 5초(`PRESENCE_FAST_OFF_SEC`) 없으면 `shown`만 `AWAY`. 빠른 재실 신호가 5초(`PRESENCE_ON_SEC`) 이어지면 원래 상태로 돌아온다. `state`, 잠 구간, 이벤트는 건드리지 않는다.
- `server.py`: `/status`에 `display_state` 필드 추가([DATA_SCHEMA](DATA_SCHEMA.md#표시용-상태-프로토타입-초안-2026-12-14)). 기존 필드와 이벤트는 그대로다. 빠른 신호가 없는 입력(가짜 밤 등)은 `present`로 대신한다.
- 앱: 홈 화면의 상태 글자가 `display_state`를 쓴다(없으면 `state`).
- 확인한 것: `python test_fast_leave.py` 통과. 같은 입력(합성 IWR 프레임 370초, 가짜 밤 전체를 대본 판정과 모델 판정으로 각각)을 이전 코드와 새 코드에 넣었을 때 추적기 출력, 매초 `/status`의 기존 값, DB의 판정·이벤트·세션이 모두 같았다. 가짜 밤에서 `display_state`는 `state`보다 15초 먼저 `AWAY`가 됐다.
- 확인하지 못한 것: 실제 센서에서의 지연과 잘못 뜨는 횟수(7번의 녹화가 필요), 6번 "지켜야 할 것"의 모의 확인 스크립트 세 가지(이 PC에 작업 폴더가 없음), 아이폰 실기기 화면.
- 실제 센서에서 예상되는 시점: 나감 기준 아래가 이어지기 시작한 뒤 9초째에 `display_state`, 29초째에 `state`가 바뀐다. 3번의 기준값(2.6)은 그대로라, 침대 밖 비율이 기준에 걸치는 방에서는 빠른 쪽도 늦게 뜬다.

## 10. 새 설치 보정 (2026-12-14 추가)

5·6·7번을 대신한다. 결정과 실측 근거는 [ADR-0011](adr/0011-calibration-lying-only.md)에 있다. 이 저장소의 `sleepai-app/board/`에 있고, 12-14 05:10에 Pi의 `~/sleepai/v6`에 올려 서비스를 다시 띄웠다(이전 파일은 같은 폴더의 `*.bak-20261214-nofastleave`, `*.bak-20261214-nocalib`). 연구용 작업 폴더에는 없다. Pi에서 두 시험 파일은 통과했고, 서비스는 센서 포트를 잡고 돌고 있다. Pi에서 보정은 아직 하지 않았다.

- 6번의 제안 중 1·2·3·5·6번(비율 전달, 빈 침대·누운 값 측정, 저장·적용, 0 나눔)을 다른 형태로 구현했다. 4번(찾는 범위 좁히기)은 침대 칸만 보는 것으로 대신했다. 위상을 뽑는 칸 선택(`_pick`)은 여전히 0.3~1.5m 전체에서 고른다.
- 7번의 녹화 없이, Pi에 남아 있던 녹화 4개(`~/sleepai_bench/rec/`의 누움 1분·5분, `losstest_pad_salvage_1·2`)로 방식과 숫자를 정했다. 방에 아무도 없는 빈 침대는 여전히 잰 적이 없다.
- 다음 할 일: 앱에서 보정을 한 번 한 다음 `calibration.result`의 값(침대 칸, 누운 값, 빈 침대 값)이 위 녹화와 비슷한지 본다. 그 뒤 누웠다 나오며 `display_state`와 `state`가 바뀌는 시각을 잰다.

## 11. 빠른 재실 (2026-12-14 추가)

[ADR-0012](adr/0012-quick-presence-when-not-sleepy.md). 사용자 결정: 잠든 것 같지 않을 때는 반응 좋은 재실 센서처럼, 수면 쪽은 그대로, SmartThings에도 바로 반영하고 기록을 쌓아 본다.

- 보정이 있을 때만 돈다. 침대 칸 흔들림을 3초 창으로 한 번 더 재서(`present_quick`), 잠든 것 같지 않으면 `state`를 들어옴 1초·나감 8초 확인(약 10초)으로 바꾼다. 처음에는 나감 2초였는데 숨을 참으면 `AWAY`가 떠서 실제 기록을 보고 고쳤다.
- 잠든 것 같음 = 수면 중이거나 마지막 30초 구간이 잠으로 보임(고르기 전 판정 포함). 이때는 9절·10절의 길 그대로다.
- 매초 값은 보드의 `presence_log/presence_날짜.csv`에 남는다. 볼 것: `by=quick`인 나감 중 곧바로(수 초 안에) 다시 들어온 횟수, `sleepy`가 1인 시간의 비율, 잠든 동안의 `quick_score` 최저.
- 녹화 재생으로만 확인했다. 실제 센서에서의 시간과 하룻밤 기록은 아직 없다.
- 12-14 05:48부터 Pi에서 돌고 있다(이전 파일은 `*.bak-20261214-noquick`). 나감 8초 확인과 추세 빼기는 같은 날 두 번째로 올렸다(이전 파일은 `*.bak-20261214-quick2s`). Pi에는 같은 날 05:27에 앱으로 한 보정이 저장돼 있어 빠른 재실이 켜진 상태다. 빈 침대에서 기록 파일의 `score`·`quick_score`는 약 0.73~0.76(나감 기준 약 6.0)이었다.

## 12. 밤마다 침대 칸 다듬기 (2026-12-14 추가)

[ADR-0013](adr/0013-refine-bed-zone-nightly.md). 사용자 결정: 침대 쪽도 상시 자동 보정. 보정 없이 시작하는 것은 하지 않는다.

- 수면 중(`ASLEEP`)의 칸별 흔들림을 모았다가 침대를 나갈 때 침대 칸을 한 칸까지 옮긴다. 수동 보정의 칸에서 3칸 넘게는 안 가고, 밤의 봉우리가 그보다 멀면 `needs_recalibration`을 켠다.
- 첫 밤 뒤에 볼 것: 보드 로그의 "밤에 본 침대 칸" 줄, DB `calibration.result.profile.night`, `presence_log/bins_날짜.csv`에서 수면 중 가장 큰 칸이 수동 보정의 칸(Pi는 4~7번, 0.35~0.7m)과 같은지.
- 합성 값으로만 확인했다. 실제 밤의 값으로는 돌려 보지 않았다.

