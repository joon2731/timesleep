# 밤마다 침대 칸 다듬기(ADR-0013) 확인 — 모델 파일만 있으면 돎 (센서 없이):  python test_zone_learning.py
# 보는 것: ① 밤에 본 자리 쪽으로 침대 칸의 양 끝이 한 번에 한 칸씩만 옮겨감  ② 기준점(수동 보정)에서 3칸 넘게는 안 감
#          ③ 밤의 봉우리가 기준점에서 멀면 옮기지 않고 '다시 보정 필요'  ④ 한 시간 미만이거나 뚜렷한 자리가 없으면 그대로
#          ⑤ 저장·다시 읽기, 예전 형식(기준점 없음) 읽기  ⑥ 보드: 수면 중에만 모으고, 침대를 나가면 반영·저장
import os
import tempfile

import numpy as np

import iwr_phase
import server
from iwr_phase import PresenceProfile, ZoneLearner

NB = 64


def night(peak, minutes=90, width=1, level=80.0, seed=0):
    """수면 중의 (분, 칸) 흔들림: peak 칸을 중심으로 width칸씩 양옆이 0.7배"""
    rng = np.random.default_rng(seed)
    M = rng.uniform(0.6, 0.9, (minutes, NB))
    for k in range(-width, width + 1):
        M[:, peak + k] += level * (1.0 if k == 0 else 0.7)
    return M


def profile(zone=(5, 8)):
    return PresenceProfile(zone, 120.0, floor=0.75, n_bins=NB)


def test_moves_one_bin_per_night():
    p = profile()
    assert p.learn_night(night(8)) and p.zone == (6, 9) and p.night["applied"] and p.floor is None and not p.moved
    p.floor = 0.75
    assert p.learn_night(night(8)) and p.zone == (7, 10)
    assert p.learn_night(night(8)) and p.zone == (7, 10) and not p.night["applied"]      # 밤에 본 칸 (7, 10) 에 도착
    assert p.anchor == (5, 8)


def test_limited_to_anchor_range():
    p = profile()
    for _ in range(8):
        p.learn_night(night(10))                     # 밤에 본 칸은 (9, 12). 끝은 기준점 (5, 8) + 3칸인 11에서 멈춤
    assert p.zone == (9, 11), p.zone


def test_far_peak_flags_recalibration():
    p = profile()
    assert p.learn_night(night(14)) and p.zone == (5, 8) and p.moved
    assert p.learn_night(night(6)) and not p.moved                       # 다음 밤에 제자리면 알림이 꺼짐


def test_ignored_when_short_or_unclear():
    p = profile()
    assert not p.learn_night(night(8, minutes=30)) and p.zone == (5, 8) and p.night is None
    flat = np.random.default_rng(1).uniform(0.6, 0.9, (90, NB))
    assert p.learn_night(flat) and p.zone == (5, 8) and not p.moved and not p.night["applied"]
    q = PresenceProfile((5, 8), 120.0, floor=0.75, n_bins=128)
    assert not q.learn_night(night(8))                                   # 칸 수가 다른 설정


def test_roundtrip_and_old_format():
    p = profile()
    p.learn_night(night(8), at="2026-12-14T22:00:00Z")
    q = PresenceProfile.from_dict(p.to_dict())
    assert (q.zone, q.anchor, q.moved, q.night) == (p.zone, p.anchor, p.moved, p.night)
    d = p.to_dict()
    for k in ("anchor", "moved", "night"):
        d.pop(k)
    old = PresenceProfile.from_dict(d)
    assert old.anchor == old.zone and old.moved is False and old.night is None


def test_board_learns_only_while_asleep():
    saved, old_min = [], iwr_phase.ZONE_LEARN_MIN_MIN
    iwr_phase.ZONE_LEARN_MIN_MIN = 2
    try:
        store = server.Store(os.path.join(tempfile.mkdtemp(), "t.db"))
        board = server.Board(store, server.default_model("iwr", sfreq=20), 20.0)

        class Tr:                                                        # 추적기 대신: 칸별 흔들림만 내놓음
            profile = profile(); dyn = None; low_run = fast_low_run = quick_low_run = 0
            class floor: full_day = False; bins = staticmethod(lambda: None)
        tr = Tr()
        board.tracker, board.zone_learner = tr, ZoneLearner()
        board.calib.save_presence = lambda prof: saved.append(prof.to_dict())
        rows = night(8, minutes=4)
        t = 1_797_000_000.0
        def run(state, sec, row):
            nonlocal t
            board.state.state = state
            for _ in range(sec):
                t += 1; tr.dyn = row; board._learn_zone(t, True)
        run("IN_BED_AWAKE", 120, night(14, 1)[0])                         # 깨어 있을 때 다른 자리가 흔들려도 모으지 않음
        assert board.zone_learner.minutes == 0
        run("ASLEEP", 60, rows[0]); run("IN_BED_AWAKE", 30, rows[0])      # 한 시간(여기서는 2분)이 안 돼서
        run("AWAY", 2, rows[0])                                           # 나가도 반영하지 않고 버림
        assert tr.profile.zone == (5, 8) and not saved and board.zone_learner.minutes == 0
        run("ASLEEP", 180, rows[1]); run("IN_BED_AWAKE", 10, rows[1])
        assert tr.profile.zone == (5, 8)                                  # 침대에 있는 동안에는 바꾸지 않음
        run("AWAY", 2, rows[1])
        assert tr.profile.zone == (6, 9) and saved and saved[-1]["night"]["minutes"] == 3 and board.zone_learner.minutes == 0
    finally:
        iwr_phase.ZONE_LEARN_MIN_MIN = old_min


def test_bins_log():
    log = server.PresenceLog(os.path.join(tempfile.mkdtemp(), "plog"))
    from realtime import StateMachine

    class T: score = 12.5; quick_score = 0.8; ratio = 3.0; present = True; present_fast = True; present_quick = False
    T.dyn, T.profile = np.arange(NB, dtype=float), profile()
    class B: last_p = None
    B.state = StateMachine(lambda *a: None, {"ONSET_MIN": 10})
    for k in range(120):
        log.add(1_797_000_000.0 + k, B, T)
    f = [x for x in os.listdir(log.folder) if x.startswith("bins_")]
    lines = open(os.path.join(log.folder, f[0]), encoding="utf-8").read().splitlines()
    assert len(f) == 1 and len(lines) == 3 and lines[0].split(",")[:6] == ["t", "state", "sleepy", "zone_from", "zone_to", "b0"]
    assert len(lines[0].split(",")) == 5 + NB and lines[1].split(",")[1:8] == ["AWAY", "0", "5", "8", "0", "1", "2"]


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_"):
            fn()
            print("통과", name)
