# 빠른 재실(ADR-0012) 확인 — 모델·센서 없이 돎:  python test_quick_presence.py
# 보는 것: ① 추적기의 present_quick 은 보정이 있을 때만 나오고, 사람이 나가면 present 보다 먼저 꺼짐
#          ② 잠든 것 같지 않으면 state 자체가 빠른 재실로 바뀜 (들어옴 1초, 나감 2초, 이벤트에 by=quick)
#          ③ 잠든 것 같으면(마지막 구간이 잠, 또는 수면 중) 빠른 재실로는 나가지 않고 느린 길의 시점·기록 시각이 예전과 같음
#          ④ 빠른 나감 직후 아직 True 인 느린 present 로 다시 들어오지 않음  ⑤ 빠른 재실이 없으면(None) 예전과 똑같이 돎
import os
import tempfile

from realtime import StateMachine
from test_calibration import Rig
import server

CFG = {"PRESENCE_ON_SEC": 5, "PRESENCE_OFF_SEC": 20, "PRESENCE_FAST_OFF_SEC": 5, "QUICK_ON_SEC": 1, "QUICK_OFF_SEC": 2,
       "ONSET_MIN": 10, "FAST_WAKE_SEC": 5}


def machine():
    events = []
    return StateMachine(lambda kind, t, data: events.append((kind, t, data["to"], data.get("by"))), CFG), events


def step(sm, t, present, quick, fast=None):
    sm.on_second(t, present, False, True, present if fast is None else fast, quick)


def test_tracker_quick():
    rig = Rig()
    rig.run(40, bed=0.0)
    assert rig.tr.present_quick is None and rig.tr.quick_score is None          # 보정 전에는 빠른 재실이 없음
    rig.calib.start({})
    rig.run(95, bed=1.0)
    assert rig.calib.status == "passed" and rig.tr.profile is not None
    rig.run(5, bed=1.0)
    assert rig.tr.present and rig.tr.present_quick is True
    first = {}
    for k in range(1, 20):
        rig.run(1, bed=0.0)
        if rig.tr.present_quick is False:
            first.setdefault("quick", k)
        if not rig.tr.present:
            first.setdefault("slow", k)
    assert 8 <= first["quick"] <= 12 and first["slow"] > first["quick"], first    # 3초 창이 비고 8초 확인. 느린 쪽은 10초 창 + 10초 확인
    for k in range(1, 6):
        rig.run(1, bed=1.0)
        if rig.tr.present_quick:
            break
    assert k <= 2, k                                                              # 다시 누우면 1~2초 안에


def test_breath_hold_and_drift():
    """숨을 6초 참아도 빠른 재실이 유지되고, 사람이 떠난 뒤 정지 반사가 서서히 가라앉아도 '없음'이 늦어지지 않음"""
    import numpy as np
    from test_calibration import BED
    rig = Rig(seed=5)
    rig.run(40, bed=0.0)
    rig.calib.start({})
    rig.run(100, bed=1.0)
    assert rig.tr.present_quick is True
    rig.run(6, bed=0.0)                              # 숨 참음: 6초 동안 침대 칸이 조용함
    assert rig.tr.present_quick is True and rig.tr.quick_low_run >= 3
    rig.run(10, bed=1.0)
    assert rig.tr.present_quick is True and rig.tr.quick_low_run == 0
    off = rig.tr.profile.off
    first = None
    for k in range(1, 25):                           # 나감: 침대 칸의 정지 반사가 15초 시간 상수로 가라앉음
        fr = rig.scene.second(0.0)
        tt = (k - 1) + np.arange(len(fr)) / len(fr)
        amp = 60 * off * np.exp(-tt / 15)            # 추세를 안 빼면 3초 창 값이 한동안 나감 기준을 넘는 크기
        fr[:, BED - 1:BED + 2, :] += amp[:, None, None]
        rig.tr.push_second(fr)
        if first is None and rig.tr.present_quick is False:
            first = k
    assert first is not None and first <= 12, first


def test_quick_in_and_out():
    sm, ev = machine()
    step(sm, 0, False, False)
    step(sm, 1, False, True)                         # 느린 present 는 아직 False 여도 빠른 재실 1초로 들어옴
    assert sm.state == "IN_BED_AWAKE" and ev[-1] == ("BED_IN", 1, "IN_BED_AWAKE", "quick")
    for t in range(2, 10):
        step(sm, t, True, True)
    step(sm, 10, True, False)
    assert sm.state == "IN_BED_AWAKE"
    step(sm, 11, True, False)                        # 빠른 재실 없음 2초 → 나감. 기록 시각은 2초 앞
    assert sm.state == "AWAY" and ev[-1] == ("BED_OUT", 9, "AWAY", "quick")
    for t in range(12, 22):                          # 느린 present 가 10초 더 True 여도 다시 들어오지 않음
        step(sm, t, True, False)
    assert sm.state == "AWAY" and len(ev) == 2


def test_sleepy_keeps_slow_path():
    for case in ("sleepy_raw", "sleepy_label", "asleep"):
        sm, ev = machine()
        step(sm, 0, True, True)
        if case == "sleepy_raw":
            sm.on_epoch(0, 0, 1)                     # 고르기 전 판정만 잠이어도
        elif case == "sleepy_label":
            sm.on_epoch(0, 1, 0)
        else:
            for k in range(sm.onset_epochs):
                sm.on_epoch(30 * k, 1, 1)
            assert sm.state == "ASLEEP"
        n = len(ev)
        t = 1000
        for k in range(19):                          # 빠른 재실이 꺼져도 19초 동안은 그대로
            step(sm, t + k, False, False)
            assert sm.state != "AWAY" and len(ev) == n, case
        step(sm, t + 19, False, False)               # 20초째: 예전과 같은 시점, 기록 시각은 20초 앞, by 없음
        assert sm.state == "AWAY" and ev[-1] == ("BED_OUT", t + 19 - 20, "AWAY", None), (case, ev[-1])
        assert sm.sleepy is False


def test_awake_epoch_reenables_quick():
    sm, ev = machine()
    step(sm, 0, True, True)
    sm.on_epoch(0, 0, 1)
    step(sm, 1, True, False); step(sm, 2, True, False); step(sm, 3, True, False)
    assert sm.state == "IN_BED_AWAKE"
    step(sm, 4, True, True)
    sm.on_epoch(30, 0, 0)                            # 깬 구간이 오면 다시 빠른 길
    step(sm, 5, True, False); step(sm, 6, True, False)
    assert sm.state == "AWAY" and ev[-1][3] == "quick"


def test_no_quick_is_old_logic():
    def run(with_arg):
        sm, ev = machine()
        seq = [False] * 3 + [True] * 30 + [False] * 25 + [True] * 8
        for t, p in enumerate(seq):
            if with_arg:
                sm.on_second(t, p, False, True, p, None)
            else:
                sm.on_second(t, p, False, True, p)
            if t == 20:
                sm.on_epoch(0, 0) if not with_arg else sm.on_epoch(0, 0, 0)
        return ev, sm.state
    a, b = run(False), run(True)
    assert a == b and [e[:3] for e in a[0]] == [("BED_IN", 7, "IN_BED_AWAKE"), ("BED_OUT", 32, "AWAY"), ("BED_IN", 62, "IN_BED_AWAKE")], a


def test_presence_log():
    d = tempfile.mkdtemp()
    log = server.PresenceLog(os.path.join(d, "plog"))

    class T: score = 12.5; quick_score = 0.8; ratio = 3.0; present = True; present_fast = True; present_quick = False; dyn = None; profile = None
    class B: last_p = None
    B.state, _ = machine()
    for k in range(60):
        log.add(1_797_000_000.0 + k, B, T)
    files = os.listdir(log.folder)
    assert len(files) == 1
    lines = open(os.path.join(log.folder, files[0]), encoding="utf-8").read().splitlines()
    assert lines[0] == server.PresenceLog.COLS and len(lines) == 61
    assert lines[1].split(",")[1:] == ["AWAY", "AWAY", "12.5", "0.8", "3", "1", "1", "0", "0", ""]


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_"):
            fn()
            print("통과", name)
