# 표시용 빠른 나감 확인 (모델·센서 없이 돎):  python test_fast_leave.py
# 보는 것: ① 추적기의 present_fast 는 present 보다 먼저 꺼짐  ② 상태 기계의 shown 만 먼저 'AWAY', state·이벤트·잠 구간은 그대로
#          ③ 잘못 본 나감이면 shown 만 원래 상태로 돌아옴  ④ 확정 나감의 시점과 기록 시각은 예전과 같음
import iwr_phase
from iwr_phase import IWRTracker
from realtime import StateMachine

CFG = {"PRESENCE_ON_SEC": 5, "PRESENCE_OFF_SEC": 20, "PRESENCE_FAST_OFF_SEC": 5, "ONSET_MIN": 10, "FAST_WAKE_SEC": 5}


def tracker_seq(ratios):
    tr = IWRTracker(20)
    out = []
    for r in ratios:
        p = tr._update_presence(r)
        out.append((p, tr.present_fast))
    return out


def machine():
    events = []
    return StateMachine(lambda kind, t, data: events.append((kind, t, data["from"], data["to"])), CFG), events


def asleep(sm):
    """누워서 잠든 상태까지 진행. 끝난 시각을 돌려줌"""
    t = 0
    for _ in range(10):
        sm.on_second(t, True, False, True, True); t += 1
    for k in range(sm.onset_epochs):
        sm.on_epoch(t + 30 * k, 1)
    assert sm.state == "ASLEEP"
    return t


def test_tracker():
    seq = tracker_seq([20] * 3 + [1.5] * 12)
    lows = seq[3:]
    assert all(p and f for p, f in seq[:3])
    assert [f for _, f in lows[:4]] == [True] * 4 and lows[4][1] is False      # 5번째 낮은 초에 빠른 신호가 꺼짐
    assert [p for p, _ in lows[:9]] == [True] * 9 and lows[9][0] is False      # present 는 예전대로 10번째에
    assert iwr_phase.PRESENCE_OFF_HOLD == 10
    seq = tracker_seq([20] * 3 + [1.5] * 6 + [5.0] + [1.5] * 3)                # 기준 위로 한 번 올라오면 빠른 신호도 다시 켜짐
    assert seq[8][1] is False and seq[9] == (True, True)


def test_fast_then_confirmed():
    sm, ev = machine()
    t = asleep(sm)
    n_ev = len(ev)
    shown_at = state_at = None
    low = 0
    for _ in range(40):                                  # 침대를 나옴: 비율이 계속 낮음
        low += 1
        present, fast = low < 10, low < 5                # 추적기: 빠른 신호 5초, present 10초
        sm.on_second(t, present, False, True, fast)
        if shown_at is None and sm.shown == "AWAY":
            shown_at = low
            assert sm.state == "ASLEEP" and sm.sleep_epochs and len(ev) == n_ev     # 표시만 바뀜
        if state_at is None and sm.state == "AWAY":
            state_at = low
            assert ev[-1][0] == "BED_OUT" and ev[-1][1] == t - 20                   # 기록 시각은 예전대로 20초 앞
        t += 1
    assert shown_at == 9, shown_at                       # 5초 + 5초 (5번째 낮은 초부터 5초)
    assert state_at == 29, state_at                      # 10초 + 20초 (예전과 같음)
    assert sm.shown == "AWAY" and not sm.leaving


def test_false_alarm_keeps_sleep():
    sm, ev = machine()
    t = asleep(sm)
    epochs, n_ev = list(sm.sleep_epochs), len(ev)
    for _ in range(8):                                   # 자는 중 비율이 잠깐 낮아짐 (present 는 그대로)
        sm.on_second(t, True, False, True, False); t += 1
    assert sm.shown == "AWAY" and sm.state == "ASLEEP"
    for k in range(5):                                   # 다시 재실: 5초 이어지면 표시가 돌아옴
        assert sm.shown == "AWAY"
        sm.on_second(t, True, False, True, True); t += 1
    assert sm.shown == "ASLEEP" and sm.state == "ASLEEP"
    assert sm.sleep_epochs == epochs and len(ev) == n_ev  # 잠 구간·이벤트는 건드리지 않음


def test_without_fast_signal():
    sm, _ = machine()                                    # 빠른 신호가 없는 입력(가짜 밤 등): present 로 대신
    t = asleep(sm)
    shown_at = state_at = None
    for k in range(1, 30):
        sm.on_second(t, False, False, True); t += 1
        shown_at = shown_at or (k if sm.shown == "AWAY" else None)
        state_at = state_at or (k if sm.state == "AWAY" else None)
    assert (shown_at, state_at) == (5, 20), (shown_at, state_at)


def test_sensor_error_clears():
    sm, _ = machine()
    t = asleep(sm)
    for _ in range(6):
        sm.on_second(t, True, False, True, False); t += 1
    assert sm.shown == "AWAY"
    sm.on_second(t, None, False, False, None)
    assert sm.shown == "SENSOR_ERROR" and not sm.leaving


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_"):
            fn()
            print("통과", name)
