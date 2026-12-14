# board — 실제 보드 서버 (Raspberry Pi 3B + IWR6843ISK-ODS)

앱 API(`app/src/types.ts`)를 실제 레이더와 수면 모델로 제공한다. 2026-12-14부터 Pi의 `sleepai-board` 서비스가 이 코드를 돌린다.

- 출처: `SleepAI_v6_iwr_patch/best/` (모델 `model_2026-12-13_iwr_20hz`, 기준선 0.45). 정확도는 모의실험 숫자이며 실제 IWR 수면 정답으로 검증되지 않았다.
- `iwr_sleep_20hz_pad.cfg`: Pi 3 USB 프레임 빠짐 대응 설정(`iwr_reader.py`의 프레임 살리기와 같이 씀).
- 앱의 `sleep_probability`는 엔진의 최종(2단) 수면 확률이며, 침대에 사람이 있을 때만 나온다.
- `/status`의 `display_state`는 화면 표시용 상태다. 침대를 나오면 `state`보다 먼저 `AWAY`가 되고, 수면 판정·세션·이벤트·SmartThings는 `state`만 쓴다([DATA_SCHEMA](../../docs/DATA_SCHEMA.md#표시용-상태-프로토타입-초안-2026-12-14)). 확인: `python test_fast_leave.py`.
- 설치 보정이 있고 잠든 것 같지 않을 때는 `state` 자체가 3초 창으로 빠르게 바뀐다([ADR-0012](../../docs/adr/0012-quick-presence-when-not-sleepy.md)). 수면 중이거나 마지막 구간이 잠으로 보이면 이전 길 그대로다. 매초 재실 값은 DB 옆 `presence_log/`에 적는다(`--presence-log off`로 끔). 확인: `python test_quick_presence.py`.
- 침대 칸은 수동 보정을 기준점으로 밤마다 한 칸씩 다듬는다([ADR-0013](../../docs/adr/0013-refine-bed-zone-nightly.md)). 수면이 60분 넘게 쌓인 밤만 쓰고, 거리 칸별 값은 `presence_log/bins_*.csv`에 1분마다 적는다. 확인: `python test_zone_learning.py`.
- 설치 보정([ADR-0011](../../docs/adr/0011-calibration-lying-only.md)): 누운 상태 90초만 재서 침대 칸을 정하고, 빈 침대 값은 평소에 스스로 잰다. 보정이 있으면 재실을 침대 칸의 흔들림으로 판정하고, 없으면 이전 비율 방식 그대로다. 실제 센서에서 보정 전체를 해 본 적은 없다. 확인: `python test_calibration.py`.
- 네트워크 초기화(`POST /network/reset`, 프로토타입 초안): 앱의 연결 해제에서 '보드 Wi-Fi도 초기화'를 고르면 이 앱의 토큰을 폐기하고, 응답 2초 뒤 `nmcli`로 저장된 Wi-Fi 프로필을 모두 지운다. Wi-Fi가 끊기면 `wifi-setup` 서비스(`--mode auto`)가 BLE 광고를 시작한다. 지우기 전에 `nmcli general permissions`로 권한을 보고, 없으면 409로 이유를 돌려준다. 실제 센서 입력(`iwr`·`mr60`)일 때만 실제로 지우고, `fake`·재생은 흉내만 낸다. 사용자 서비스는 기본으로 이 권한이 없어서(`settings.modify.system: auth`, sleep1 2026-12-15 확인) [`deploy/50-sleepai-wifi-reset.rules`](deploy/50-sleepai-wifi-reset.rules)를 `/etc/polkit-1/rules.d/`에 설치해야 한다. sleep1(2026-12-15)에서 규칙 설치 뒤 앱으로 초기화하자 보드가 Wi-Fi에서 끊겼고(SSH 접속 안 됨), 앱의 BLE 설정으로 다시 Wi-Fi에 붙는 것까지 사용자가 확인했다. netplan으로 만든 프로필(`netplan-wlan0-…`)이 지운 뒤 다시 생기는지는 따로 보지 않았다.
- 설정은 요일별 일정 형식(ADR-0010: `goal_minutes` + `schedules`, `/status`의 `tonight`·`bed_in_at`). 시연용 `/dev/*`는 기본 꺼짐(`--dev`).

## Pi에 배포

```
~/sleepai/v6/        ← 이 폴더 내용 (models/ 포함)
~/.config/systemd/user/sleepai-board.service   ← deploy/sleepai-board.service
/etc/polkit-1/rules.d/50-sleepai-wifi-reset.rules ← deploy/50-sleepai-wifi-reset.rules (네트워크 초기화용, sudo로 설치)
```

파이썬 패키지: numpy, scipy, scikit-learn **1.10.0**(모델 저장 버전), joblib, pandas, pyserial. 지금은 `~/sleepai_bench/venv`를 쓴다.

```
systemctl --user daemon-reload && systemctl --user restart sleepai-board
systemctl --user status sleepai-board -n 50     # 켤 때 찍힌 모델 이름 확인
```
