# 설치 보정(ADR-0011) 확인 — 합성 프레임으로 돎 (모델·센서 없이):  python test_calibration.py
# 보는 것: ① 누운 상태만 재서 침대 칸·기준이 만들어짐  ② 눕기 전에 본 빈 침대 값이 있으면 바로 '확정', 없으면 '임시'였다가 나중에 확정
#          ③ 사람이 없으면 실패하고 이전 보정이 남음  ④ 침대 밖 근처에서 움직여도 '없음'  ⑤ 저장한 보정을 다시 읽어 적용
#          ⑥ 보정이 없으면 예전 비율 방식 그대로
# 못 막는 것: 침대에 눕지 않고 센서 1.5m 안의 다른 자리에 가만히 있으면 그 자리가 침대 칸이 된다 (실측에서 호흡 규칙성 값은
#            누운 사람과 근처에 앉은 사람을 가르지 못했다). 그래서 보정 결과의 거리(distance_m)를 앱에 보여 준다.
import os
import tempfile

import numpy as np

import iwr_phase
import server
from iwr_phase import IWRTracker, PresenceProfile

FS, NB, NA = 20, 64, 8
BED, DESK = 6, 14            # 침대(0.52m)와 침대 밖 책상(1.22m)의 거리 칸


class Scene:
    """합성 레이더 프레임. bed: 누운 사람의 호흡 세기, desk: 침대 밖에서 움직이는 사람의 세기"""

    def __init__(self, seed=0):
        self.rng = np.random.default_rng(seed)
        self.t = 0.0

    def second(self, bed=0.0, desk=0.0):
        tt = self.t + np.arange(FS) / FS
        self.t += 1
        z = self.rng.normal(0, 0.01, (FS, NB, NA)) + 1j * self.rng.normal(0, 0.01, (FS, NB, NA)) + (0.5 + 0.2j)
        if bed:
            ph = 6.0 * np.sin(2 * np.pi * 0.25 * tt)                          # 호흡 (분당 15회)
            for b, g in ((BED - 1, 0.6), (BED, 1.0), (BED + 1, 0.7)):
                z[:, b, :] += (bed * g * np.exp(1j * ph))[:, None]
        if desk:
            z[:, DESK, :] += (desk * np.exp(1j * self.rng.uniform(0, 2 * np.pi, FS)))[:, None]
        return z


class Rig:
    """추적기 + 보정 + 임시 DB (보드의 1초 처리 중 보정과 관계된 부분만)"""

    def __init__(self, db=None, seed=0):
        self.db = db or os.path.join(tempfile.mkdtemp(), "t.db")
        self.store = server.Store(self.db)
        self.tr = IWRTracker(FS)
        self.calib = server.Calibration(self.store, on_profile=self.tr.set_profile)
        self.tr.set_profile(self.calib.active_presence())
        self.scene = Scene(seed)
        self.t = 1_797_000_000.0
        self.log = []

    def run(self, sec, bed=0.0, desk=0.0):
        for _ in range(sec):
            _, present, dist, _ = self.tr.push_second(self.scene.second(bed, desk))
            self.t += 1
            sensor = None if self.tr.dyn is None else {
                "dyn": self.tr.dyn, "breath": self.tr.reg is not None and self.tr.reg >= iwr_phase.BREATH_REG_MIN,
                "floor": self.tr.floor.bins()}
            self.calib.on_second(self.t, present, sensor)
            p = self.tr.profile
            if p is not None and p.update_floor(self.tr.floor.bins(), self.tr.floor.full_day):
                self.calib.save_presence(p)
            self.log.append((present, self.tr.present_fast, dist))
        return self.log[-sec:]

    def calibrate(self, bed=1.0, desk=0.0):
        self.calib.start({"height_m": 1.0, "distance_m": 1.0, "angle_deg": 45})
        self.run(server.CFG["CALIB_STEPS"][0][1], bed, desk)
        return self.calib.status


def test_confirmed_when_empty_seen_first():
    r = Rig()
    r.run(40)                                    # 켜 둔 채 침대가 비어 있던 시간 → 빈 침대 값을 이미 앎
    assert r.calibrate() == "passed", r.calib.reason
    p = r.tr.profile
    assert p.zone[0] <= BED < p.zone[1] and p.zone[1] - p.zone[0] <= 3, p.zone
    assert p.confirmed and p.off == p.floor * iwr_phase.PROFILE_FLOOR_MULT
    assert p.off < p.lying_low / 3.75
    assert r.calib.result["distance_m"] == round(BED * iwr_phase.RANGE_STEP, 2)
    assert all(x[0] for x in r.run(60, bed=1.0))                        # 누워 있음 → 있음
    assert all(x[0] for x in r.run(60, bed=0.15))                       # 훨씬 얕은 호흡(깊은 잠 가정)도 있음
    out = r.run(40, desk=1.0)                                           # 침대를 나와 근처 책상에서 움직임
    first_fast = next(i for i, x in enumerate(out) if x[1] is False)
    first_off = next(i for i, x in enumerate(out) if x[0] is False)
    assert first_fast <= 14 and first_off <= 19, (first_fast, first_off)   # 10초 창이 비워지는 시간 + 5초 / 10초
    assert not any(x[0] for x in out[20:])
    back = r.run(15, bed=1.0)
    assert back[-1][0] and back[-1][2] is not None and abs(back[-1][2] - BED * iwr_phase.RANGE_STEP) < 0.1


def test_provisional_then_confirmed():
    r = Rig()
    r.run(12, bed=1.0)                           # 켰을 때부터 계속 누워 있었음 → 빈 침대 값을 모름
    assert r.calibrate() == "passed", r.calib.reason
    p = r.tr.profile
    assert not p.confirmed and p.off == p.lying_low / iwr_phase.PROFILE_OFF_DIV
    assert r.store.q("SELECT result FROM calibration WHERE active = 1", one=True)["result"].count('"provisional"') == 1
    r.run(30, bed=1.0)
    out = r.run(60)                              # 침대를 비움 → 임시 기준으로도 '없음', 그 사이 빈 침대 값이 들어와 확정
    assert not out[-1][0]
    assert p.confirmed and not p.stale
    saved = server.Calibration(r.store).active_presence()               # DB에도 반영됨
    assert saved.confirmed and abs(saved.floor - p.floor) < 1e-3


def test_fail_keeps_previous():
    r = Rig()
    r.run(40)
    assert r.calibrate() == "passed"
    before = r.calib.active_profile()["id"]
    zone = r.tr.profile.zone
    assert r.calibrate(bed=0.0) == "failed" and "감지되지" in r.calib.reason          # 아무도 안 누움
    assert r.calib.active_profile()["id"] == before and r.tr.profile.zone == zone
    assert "reason" in r.calib.view()


def test_reload_after_restart():
    r = Rig()
    r.run(40); r.calibrate(); r.run(20, bed=1.0)
    want = r.tr.profile.to_dict()
    r2 = Rig(db=r.db, seed=1)                    # 서비스 재시작: 같은 DB에서 다시 읽음
    got = r2.tr.profile.to_dict()                # 저장할 때 소수 셋째 자리까지만 남김
    assert got["zone"] == want["zone"] and got["stage"] == want["stage"] == "confirmed"
    assert all(abs(got[k] - want[k]) <= 0.01 * want[k] for k in ("lying_low", "floor", "off", "on"))
    assert all(x[0] for x in r2.run(30, bed=1.0)[12:])


def test_stale_after_a_day_never_quiet():
    p = PresenceProfile((5, 8), 100.0, floor=1.0, n_bins=NB)
    noisy = np.full(NB, 20.0)                    # 하루 내내 침대 칸이 조용해진 적이 없음 (선풍기 등)
    assert p.update_floor(noisy, full_day=False) is False and p.confirmed
    assert p.update_floor(noisy, full_day=True) is True
    assert p.stale and not p.confirmed and p.off == 100.0 / iwr_phase.PROFILE_OFF_DIV


def test_no_profile_is_old_logic():
    a, b = IWRTracker(FS), IWRTracker(FS)
    b.set_profile(None)
    sc = Scene(3)
    for k in range(60):
        fr = sc.second(bed=1.0 if k < 30 else 0.0)
        ra, rb = a.push_second(fr), b.push_second(fr)
        assert ra[1:] == rb[1:] and a.score is None


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_"):
            fn()
            print("통과", name)
