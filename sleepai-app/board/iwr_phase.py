import sys
from collections import deque

import numpy as np

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass
import pandas as pd

import sleep_features as sf

RANGE_STEP = 0.0872
SEARCH_M = (0.3, 1.5)

PRESENCE_RATIO = 10.0
# 재실 판정 방식 (IWRTracker(presence=…) 로 바꿈)
#   "ratio"  원래 v6: 매초 '사람 칸 흔들림 / 전체 칸 중앙값 ≥ PRESENCE_RATIO' 만 봄
#   "hyst"   이력을 둠. 들어옴: 비율 ≥ PRESENCE_RATIO, 또는 비율 ≥ PRESENCE_LOW_RATIO 가 PRESENCE_LOW_SEC초 이어짐.
#            나감: 비율 < PRESENCE_OFF_RATIO 가 PRESENCE_OFF_HOLD초 이어질 때만.
#   이유(12-13): 실측 앉은 자세 60초에서 사람이 있는데도 비율이 3.2까지 내려가 10초 창의 22%가 '없음'이 됐고,
#   모의에서는 잡음 2배나 반사 0.5배만 돼도 비율이 9에서 멈춰 밤 내내 '없음'이 됨. 가만히 있는 사람은 덜 흔들릴 뿐 사라진 게 아님.
#   숫자의 근거: 빈 방(모의, 사람 반사 0)의 비율은 2.1~2.4(PRESENCE_EMPTY_RATIO). 들어옴 기준은 그 1.3배, 나감 기준은 1.13배.
#   실측 60초에서 사람이 있을 때의 최저는 3.2. 모의의 가장 약한 조건(호흡 2mm·잡음 2배·반사 0.5배)은 3.4~4.6.
#   기준 (4, 3)이면 그 조건의 73%만, (3, 2.6)이면 86%를 '있음'으로 봄 (overnight/LOG.md 실험 10).
#   ★ 실제 빈 침대에서 잰 값이 아님. 빈 침대를 10분 녹화해 `python iwr_phase.py <녹화.csv>` 가 찍는 비율 분포를 보고
#     PRESENCE_EMPTY_RATIO 를 그 최대값 근처로 고칠 것 (빈 방 비율이 2.6을 넘는 환경이면 빈 침대를 '있음'으로 볼 수 있음).
PRESENCE_MODE = "hyst"
PRESENCE_EMPTY_RATIO = 2.3
PRESENCE_LOW_RATIO = round(1.3 * PRESENCE_EMPTY_RATIO, 1)     # 3.0
PRESENCE_LOW_SEC = 30
PRESENCE_OFF_RATIO = round(1.13 * PRESENCE_EMPTY_RATIO, 1)    # 2.6
PRESENCE_OFF_HOLD = 10
# 표시용 빠른 나감: 나감 기준 아래가 이만큼 이어지면 present_fast 를 False 로 (present 는 위 PRESENCE_OFF_HOLD 그대로).
# 수면 판정·세션 기록은 present 만 쓰고, present_fast 는 앱에 '침대에 없음'을 일찍 보여 주는 데만 씀 (server.py의 display_state)
PRESENCE_FAST_OFF_HOLD = 5
# ---------------------------------------------------------------- 설치 보정으로 정하는 재실 기준 (ADR-0011)
# 위의 비율(사람 칸 / 전체 칸 중앙값)은 방마다 다르고, 침대 밖 1.5m 안에서 움직이는 사람도 '사람 칸'으로 잡는다.
# 보정을 하면 대신 '침대 칸의 흔들림'을 직접 본다 (12-14 실측: 누움 최저 약 55, 침대 밖·근처에 사람 있음 최고 약 1.4).
#   침대 칸: 누웠을 때 가장 크게 흔들린 칸과, 그 칸의 PROFILE_ZONE_FRAC 이상으로 흔들린 이어진 칸들
#   점수: 침대 칸들의 흔들림 중 최대 (최근 PRESENCE_SEC초 창. 위 비율과 같은 dyn)
#   나감 기준: 빈 침대 값을 알면 그 값 × PROFILE_FLOOR_MULT, 모르면 누운 최저 / PROFILE_OFF_DIV ('있음' 쪽으로 여유)
#   들어옴 기준: 나감 기준 × PROFILE_ON_MULT.  표시용 빠른 나감 기준: 나감 기준 × PROFILE_FAST_MULT
#   빈 침대 값: 보정 때 재지 않고, 평소에 칸마다 가장 조용했던 값을 기억해 둔 것 (FloorTracker)
#   기준을 누운 값이 아니라 빈 침대 값에 붙이는 이유: 누운 값은 그때 얼마나 가만히 있었는지에 따라 크게 달라짐
#   (12-14 같은 사람·같은 자리: 1분 녹화의 5% 값 484, 5분 녹화 첫 1분 112, 5분 전체 최저 64). 빈 침대 값은 0.7~1.4로 안정적
# ★ 숫자는 한 방·한 설치의 녹화 4개에서 나옴. 잠든 사람의 값, 아무도 없는 방, 다른 방에서는 확인하지 못함
PROFILE_ZONE_FRAC = 0.5
PROFILE_FLOOR_MULT = 8.0     # 실측: 침대 밖에서 사람이 근처에 있을 때 최고가 빈 침대 값(최저)의 약 2배 → 그 4배
PROFILE_OFF_DIV = 30.0       # 실측: 누운 값이 녹화마다 7.5배 차이 → 5% 값의 1/30 이면 가장 조용했던 녹화의 최저보다 4배 아래
PROFILE_ON_MULT = 2.0
PROFILE_FAST_MULT = 2.0
PROFILE_MIN_GAP = 30.0       # 누운 최저 / 빈 침대 값이 이 이상이어야 빈 침대 값으로 인정 (나감 기준이 누운 최저의 1/3.75 아래에 놓임)
FLOOR_BUCKET_SEC = 3600      # 빈 침대 값: 이 길이의 묶음마다 칸별 최저를 적고
FLOOR_BUCKETS = 24           # 최근 이만큼의 묶음에서 가장 낮은 값을 씀 (하루가 지나면 환경 변화를 따라감)
FLOOR_HOLD_SEC = 10          # 이 시간 내내 조용했던 값만 빈 침대 값 후보로 씀
# 빠른 재실 (ADR-0012): 보정이 있을 때만. 침대 칸의 흔들림을 최근 QUICK_SEC초 창으로 한 번 더 재서 present_quick 을 냄.
#   기준은 위와 같은 값(들어옴 on, 나감 off)을 그대로 씀. 12-14 실측, 3초 창: 깨어서 누움 최저 39 / 침대 밖 최고 1.3 / 나감 기준 약 7.5
#   이 신호를 언제 상태에 쓰는지는 realtime.StateMachine 이 정함 (잠든 것 같을 때는 쓰지 않음)
# ★ 잠든 사람의 3초 창 값은 재 보지 못함. 그래서 잠든 것 같은 동안에는 이 신호로 '나감'을 내지 않음
# 12-14 실제 센서 기록(presence_log)에서 고친 두 가지:
#   ① 숨을 참으면 3초 창 값이 1초 만에 정확히 0이 됨(센서 값이 정수라 가만히 있으면 프레임이 똑같음). 기록에서 1~6초 이어짐
#      → '없음'은 나감 기준 아래가 QUICK_OFF_HOLD초 이어질 때만. 기준 사이(off~on)의 값은 '없음'으로 세지 않음
#   ② 침대에서 나온 뒤 값이 19에서 6까지 14초에 걸쳐 서서히 내려옴(사람이 떠난 뒤 정지 반사가 천천히 가라앉는 것으로 봄)
#      → 창 안의 직선 추세를 빼고 잼. 녹화에서 누운 값 최저는 39 → 30 으로만 줄고, 합성한 가라앉음은 1~2로 줄어듦
#      (가라앉는 모양은 합성으로만 확인. 실제 프레임으로는 확인 못 함)
QUICK_SEC = 3
QUICK_OFF_HOLD = 8
# 밤마다 침대 칸 다듬기 (ADR-0013): 수동 보정의 침대 칸을 기준점으로 두고, 수면 중에 실제로 흔들린 칸을 보고 조금씩 옮김
#   배우는 구간: 상태가 '수면'인 동안만. 1분마다 칸별 흔들림의 중앙값을 모으고, ZONE_LEARN_MIN_MIN분 이상 모였을 때만 씀
#   옮기는 양: 침대 칸의 양 끝을 한 번에 ZONE_STEP칸까지. 기준점에서 ZONE_MAX_SHIFT칸 넘게는 안 감
#   밤에 본 봉우리가 기준점에서 그보다 멀면 옮기지 않고 '다시 보정 필요'(moved)로 표시
#   누운 값(lying_low)은 밤 값으로 바꾸지 않고 적어만 둠(night.low): 잠든 사람의 값을 아직 재 본 적이 없어, 낮은 값이 들어오면
#   '빈 침대 값 인정'(PROFILE_MIN_GAP) 판단이 흔들림
# ★ 숫자는 실험 전 값. 하룻밤 기록(presence_log 의 bins_*.csv)으로 확인할 것
ZONE_LEARN_MIN_MIN = 60
ZONE_STEP = 1
ZONE_MAX_SHIFT = 3
ZONE_MIN_PEAK_RATIO = 4.0    # 밤의 봉우리 칸 / 전체 칸 중앙값이 이 이상일 때만 배움 (server.CALIB_MIN_PEAK_RATIO 와 같은 값)
BREATH_REG_MIN = 0.15
BUF_SEC = 30
PRESENCE_SEC = 10
RESELECT_SEC = 30

def load_csv(path):
    d = pd.read_csv(path).sort_values(["frame", "bin", "ant"])
    nf, nb, na = d.frame.nunique(), d.bin.nunique(), d.ant.nunique()
    z = (d.re.values + 1j * d.im.values).reshape(nf, nb, na)
    t = d.groupby("frame").t_s.first().values
    fs = snap_fs(1 / np.median(np.diff(t)))
    return z, fs

def snap_fs(fs):
    """초당 프레임 수가 정수에서 계산 오차만큼만 어긋나 있으면(녹화의 시각 열에서 구한 9.999999999999858 등) 정수로 맞춤.
    안 맞추면 int(30 * fs)가 299가 되어 버퍼·재실 창이 한 프레임 짧아지고, 그 차이로 사람 칸이 다르게 골라짐(실측 60초에서 확인)"""
    fs = float(fs)
    return float(round(fs)) if abs(fs - round(fs)) < 1e-6 * max(1.0, fs) else fs

def find_person_bin(z):
    lo, hi = int(SEARCH_M[0] / RANGE_STEP), int(SEARCH_M[1] / RANGE_STEP)
    dyn = np.abs(z - z.mean(axis=0)).mean(axis=(0, 2))
    return lo + int(np.argmax(dyn[lo:hi])), dyn

def search_bins():
    return int(SEARCH_M[0] / RANGE_STEP), int(SEARCH_M[1] / RANGE_STEP)


class FloorTracker:
    """칸마다 가장 조용했던 흔들림(빈 침대 값 후보)을 기억. 매초 최근 10초 창의 칸별 흔들림을 받음.
    한두 초만 낮게 나온 값에 끌려가지 않도록, FLOOR_HOLD_SEC초 내내 그 아래였던 값(그 동안의 최대)만 최저 후보로 씀"""

    def __init__(self):
        self.recent = deque(maxlen=FLOOR_HOLD_SEC)
        self.cur = None                 # 지금 묶음의 칸별 최저
        self.cur_n = 0
        self.past = deque(maxlen=FLOOR_BUCKETS)

    def push(self, dyn):
        d = np.asarray(dyn, dtype=float)
        if self.recent and self.recent[-1].shape != d.shape:           # 설정 파일이 바뀌어 칸 수가 달라짐 → 처음부터
            self.recent.clear(); self.past.clear()
            self.cur, self.cur_n = None, 0
        self.recent.append(d)
        if len(self.recent) < FLOOR_HOLD_SEC:
            return
        quiet = np.max(self.recent, axis=0)
        self.cur = quiet if self.cur is None else np.minimum(self.cur, quiet)
        self.cur_n += 1
        if self.cur_n >= FLOOR_BUCKET_SEC:
            self.past.append(self.cur)
            self.cur, self.cur_n = None, 0

    @property
    def full_day(self):
        return len(self.past) >= FLOOR_BUCKETS

    def bins(self):
        """칸별 최저. 아직 본 시간이 짧으면 None"""
        rows = list(self.past) + ([self.cur] if self.cur is not None else [])
        return np.min(rows, axis=0) if rows else None


def zone_from(med):
    """칸별 흔들림(중앙값)에서 가장 큰 칸과, 그 PROFILE_ZONE_FRAC 이상으로 이어진 칸들 → (시작, 끝+1, 봉우리)"""
    lo, hi = search_bins()
    peak = lo + int(np.argmax(med[lo:hi]))
    need = PROFILE_ZONE_FRAC * med[peak]
    a = b = peak
    while a - 1 >= lo and med[a - 1] >= need:
        a -= 1
    while b + 1 < hi and med[b + 1] >= need:
        b += 1
    return a, b + 1, peak


class ZoneLearner:
    """수면 중의 칸별 흔들림을 1분 중앙값으로 모음 (밤마다 침대 칸 다듬기용)"""

    def __init__(self):
        self.reset()

    def reset(self):
        self.sec, self.rows = [], []

    def push(self, dyn):
        d = np.asarray(dyn, dtype=float)
        if (self.sec and self.sec[-1].shape != d.shape) or (self.rows and self.rows[-1].shape != d.shape):
            self.reset()
        self.sec.append(d)
        if len(self.sec) >= 60:
            self.rows.append(np.median(self.sec, axis=0))
            self.sec = []

    @property
    def minutes(self):
        return len(self.rows)

    def matrix(self):
        return np.array(self.rows)


class PresenceProfile:
    """설치 보정 결과: 침대 칸과 누운 최저 점수, (알게 되면) 빈 침대 값. 재실 기준은 여기서 계산"""

    def __init__(self, zone, lying_low, floor=None, n_bins=None):
        self.zone = (int(zone[0]), int(zone[1]))       # 칸 번호 [시작, 끝)
        self.lying_low = float(lying_low)
        self.floor = None if floor is None else float(floor)
        self.n_bins = n_bins                           # 보정 때의 거리 칸 수 (설정 파일이 바뀌면 이 보정을 쓰지 않음)
        self.stale = False                             # 하루를 봐도 침대 칸이 조용해진 적이 없음 → 다시 보정 필요
        self.anchor = self.zone                        # 수동 보정 때의 침대 칸 (밤마다 다듬기의 기준점)
        self.moved = False                             # 밤에 본 자리가 기준점에서 너무 멂 → 다시 보정 필요
        self.night = None                              # 마지막으로 밤에 배운 것 (기록용)

    @classmethod
    def from_lying(cls, D):
        """D: 누워 있는 동안의 (창, 칸) 흔들림. 침대 칸과 누운 최저 점수(5% 값)를 정함"""
        D = np.asarray(D, dtype=float)
        med = np.median(D, axis=0)
        a, b, peak = zone_from(med)
        score = D[:, a:b].max(axis=1)
        return cls((a, b), np.percentile(score, 5), n_bins=D.shape[1]), peak, med

    def learn_night(self, M, at=None):
        """M: 수면 중의 (분, 칸) 흔들림. 침대 칸을 밤에 본 자리 쪽으로 조금 옮김. 저장할 것이 바뀌면 True"""
        M = np.asarray(M, dtype=float)
        if M.ndim != 2 or len(M) < ZONE_LEARN_MIN_MIN or M.shape[1] < self.zone[1] or self.n_bins not in (None, M.shape[1]):
            return False
        med = np.median(M, axis=0)
        a, b, peak = zone_from(med)
        base = float(np.median(med))
        ratio = float(med[peak] / base) if base > 0 else 0.0
        low = float(np.percentile(M[:, a:b].max(axis=1), 5))
        self.night = {"at": at, "minutes": int(len(M)), "zone": [int(a), int(b)], "peak": int(peak),
                      "peak_ratio": float(f"{ratio:.4g}"), "low": float(f"{low:.6g}"), "applied": False}
        if ratio < ZONE_MIN_PEAK_RATIO:                                # 밤에 뚜렷한 자리가 없었음 → 그대로
            return True
        lo_ok, hi_ok = self.anchor[0] - ZONE_MAX_SHIFT, self.anchor[1] + ZONE_MAX_SHIFT
        if not lo_ok <= peak < hi_ok:                                  # 기준점에서 너무 멂 → 옮기지 않고 알림
            self.moved = True
            return True
        self.moved = False
        step = lambda cur, want: cur + int(np.clip(want - cur, -ZONE_STEP, ZONE_STEP))
        z0, z1 = max(step(self.zone[0], a), lo_ok), min(step(self.zone[1], b), hi_ok)
        if z1 > z0 and (z0, z1) != self.zone:
            self.zone = (z0, z1)
            self.floor = None                                          # 칸이 바뀌었으니 빈 침대 값은 다음 확인 때 새 칸으로 다시 구함
            self.night["applied"] = True
        return True

    @property
    def confirmed(self):
        return self.floor is not None

    @property
    def off(self):
        if self.floor is None:
            return self.lying_low / PROFILE_OFF_DIV
        return self.floor * PROFILE_FLOOR_MULT

    @property
    def on(self):
        return self.off * PROFILE_ON_MULT

    @property
    def fast_off(self):
        return self.off * PROFILE_FAST_MULT

    def score(self, dyn):
        return float(np.max(dyn[self.zone[0]:self.zone[1]]))

    def peak_bin(self, dyn):
        return self.zone[0] + int(np.argmax(dyn[self.zone[0]:self.zone[1]]))

    def update_floor(self, floor_bins, full_day=False):
        """평소에 본 칸별 최저로 빈 침대 값을 고침. 누운 값과 충분히 떨어져 있을 때만 인정. 값이 눈에 띄게 바뀌면 True"""
        if floor_bins is None or len(floor_bins) < self.zone[1]:
            return False
        seen = float(np.max(floor_bins[self.zone[0]:self.zone[1]]))
        if not full_day and self.floor is not None:
            seen = min(seen, self.floor)                       # 하루를 다 보기 전에는 더 낮은 값만 받아들임
        before = (self.floor, self.stale)
        if seen > 0 and self.lying_low / seen >= PROFILE_MIN_GAP:
            self.stale = False
            if self.floor is None or abs(seen - self.floor) > 0.1 * self.floor:
                self.floor = seen
        elif full_day:
            self.floor, self.stale = None, True
        return (self.floor, self.stale) != before

    def to_dict(self):
        r = lambda x: None if x is None else float(f"{x:.6g}")          # 유효 숫자 6자리 (값의 크기는 센서 설정에 따라 달라짐)
        return {"zone": list(self.zone), "zone_m": [round(self.zone[0] * RANGE_STEP, 2), round(self.zone[1] * RANGE_STEP, 2)],
                "lying_low": r(self.lying_low), "floor": r(self.floor), "n_bins": self.n_bins,
                "off": r(self.off), "on": r(self.on), "fast_off": r(self.fast_off),
                "stage": "confirmed" if self.confirmed else "provisional", "stale": self.stale,
                "anchor": list(self.anchor), "moved": self.moved, "night": self.night}

    @classmethod
    def from_dict(cls, d):
        p = cls(d["zone"], d["lying_low"], d.get("floor"), d.get("n_bins"))
        p.stale = bool(d.get("stale", False))
        p.anchor = tuple(int(x) for x in d.get("anchor") or p.zone)
        p.moved = bool(d.get("moved", False))
        p.night = d.get("night")
        return p


# ---------------------------------------------------------------- 정지 반사 빼기
# 히트맵 값 = 정지 반사(벽·침대·몸의 안 움직이는 부분) + 가슴 반사. 가슴이 움직이면 가슴 반사만 원을 그리며 돎.
# 정지 반사를 안 빼고 각도를 재면 원의 중심이 아니라 원점에서 본 각도라, 위상 폭이 줄고 모양이 찌그러짐
# (모의 프레임 시험: 13.4rad 호흡이 3.5rad로 읽힘 → 빼면 13.4rad). 그래서 원의 중심을 구해 뺀 뒤 각도를 잼.
#   "fit"  원 맞춤으로 중심을 구함 (호흡이 얕아 원의 일부만 그려도 됨). 맞춤이 이상하면 평균으로 대신함
#   "mean" 버퍼 평균을 중심으로 씀 (원을 한 바퀴 넘게 돌 때만 맞음)
#   None   빼지 않음 (원래 v6 동작)
STATIC_MODE = None           # server.py --static 으로 바꿈
FIT_MAX_RADIUS = 10.0        # 맞춘 반지름이 흔들림 크기의 이 배수를 넘으면(거의 직선) 맞춤을 버림

def static_center(zb, mode):
    """zb (프레임, 안테나) → 안테나별 원 중심 (복소수)"""
    if mode is None:
        return np.zeros(zb.shape[1], dtype=complex)
    m = zb.mean(axis=0)
    if mode == "mean":
        return m
    out = m.astype(complex).copy()
    spread = np.sqrt((np.abs(zb - m) ** 2).mean(axis=0))
    for a in range(zb.shape[1]):
        x, y = zb[:, a].real.astype(float), zb[:, a].imag.astype(float)
        A = np.column_stack([2 * x, 2 * y, np.ones(len(x))])
        sol = np.linalg.lstsq(A, x * x + y * y, rcond=None)[0]
        c = sol[0] + 1j * sol[1]
        r2 = sol[2] + abs(c) ** 2
        if np.isfinite(r2) and 0 < r2 < (FIT_MAX_RADIUS * spread[a]) ** 2:
            out[a] = c
    return out

def antenna_mean_phase(zb, mode=None):
    zc = zb - static_center(zb, mode)
    if mode is None:                                   # 원래 v6: 안테나별로 풀어서 평균
        ph = np.unwrap(np.angle(zc), axis=0)
        return (ph - ph[0]).mean(axis=1)
    step = np.angle((zc[1:] * np.conj(zc[:-1])).sum(axis=1))      # 안테나를 세기대로 합쳐 한 프레임 사이 위상 변화
    return np.concatenate([[0.0], np.cumsum(step)])

def to_phase(z, fs, person_bin, mode=None):
    best = None
    for b in range(max(person_bin - 1, 0), min(person_bin + 2, z.shape[1])):
        ph = antenna_mean_phase(z[:, b, :], mode)
        _, reg = sf.resp_spectrum(ph, fs)
        if best is None or (np.isfinite(reg) and reg > best[0]):
            best = (reg, b, ph)
    return best[2], best[1], None

def presence(dyn, person_bin):
    med = np.median(dyn)
    return float(dyn[person_bin] / med) if med > 0 else 0.0      # 전체 칸이 전혀 안 흔들리면(켠 직후 등) 0으로 나누지 않음

# ---------------------------------------------------------------- 학습 데이터와 같은 종류의 신호로 바꾸기
# 모델은 SLEEPBRL(3.6~4.0GHz 연속파)의 I/Q를 주성분 한 줄로 눌러 만든 신호로 학습됨 (1_train/extract_features.py의 iq_to_phase).
# IWR은 60GHz대라 같은 가슴 움직임이 위상으로 약 16배 크게 나오고, 여기서는 풀어낸 위상(변위에 비례)을 씀.
# → IWR 위상을 학습 주파수 비율로 줄여 '3.8GHz 레이더가 봤을 I/Q'를 만들고, 학습과 똑같이 평균 제거 + 주성분 처리.
# 주의: 판정 정확도가 좋아지는지는 아직 확인 못 함 (모델·정답이 있는 IWR 녹화로 --no-convert와 비교해야 함)
F_TRAIN_GHZ = 3.8        # SLEEPBRL 3.6~4.0GHz의 가운데
F_SENSOR_GHZ = 61.25     # IWR6843 60~64GHz. cfg(profileCfg)의 실제 가운데 주파수에 맞춰 고칠 것
PHASE_SCALE = F_TRAIN_GHZ / F_SENSOR_GHZ

def to_train_domain(phase):
    """30초 위상(rad) → 가상 3.8GHz I/Q → 평균 제거 → 주성분 한 줄 (길이 그대로)"""
    ph = np.asarray(phase, dtype=float)
    iq = np.exp(1j * PHASE_SCALE * (ph - ph[0]))
    X = np.vstack([iq.real - iq.real.mean(), iq.imag - iq.imag.mean()])
    _, vec = np.linalg.eigh(X @ X.T)
    return vec[:, -1] @ X

to_train_domain.scale = PHASE_SCALE     # 작은 움직임에서는 결과 ≈ 위상 × 이 값 (server.py가 1초 움직임 크기를 맞출 때 씀)

def _wrap(x):
    return (x + np.pi) % (2 * np.pi) - np.pi

class IWRTracker:
    # 최근 30초 프레임은 고정 크기 배열(ring)에 돌려 가며 적음. 예전에는 deque를 매초 여러 번 통째로 배열로 바꿨는데
    # (30초 × 128칸 × 8안테나), 실제로 쓰는 건 고른 칸 하나의 30초와 전체 칸의 최근 10초뿐이라 그 부분만 꺼냄. 결과는 예전과 같음

    def __init__(self, fs, static="default", presence="default"):
        self.fs = snap_fs(fs)
        self.static = STATIC_MODE if static == "default" else static      # 정지 반사 빼는 방식 (None / "mean" / "fit")
        self.presence_mode = PRESENCE_MODE if presence == "default" else presence
        self.present = False           # 지금 재실로 보고 있는지 ("hyst"에서 이력으로 씀)
        self.present_fast = None       # 표시용 재실: present 보다 먼저 False 가 됨 (PRESENCE_FAST_OFF_HOLD). 판정 전에는 None
        self.profile = None            # 설치 보정 결과 (PresenceProfile). 없으면 위의 비율 방식 그대로
        self.dyn = None                # 마지막 1초에 잰 칸별 흔들림 (최근 PRESENCE_SEC초 창)
        self.score = None              # 보정이 있을 때: 침대 칸 흔들림의 최대
        self.fast_low_run = 0          # 보정이 있을 때: 빠른 나감 기준 아래가 이어진 초
        self.quick_score = None        # 보정이 있을 때: 침대 칸 흔들림의 최대 (최근 QUICK_SEC초 창, 직선 추세를 뺌)
        self.quick_low_run = 0         # 보정이 있을 때: quick_score 가 나감 기준 아래로 이어진 초
        self.present_quick = None      # 보정이 있을 때: 빠른 재실 (확인 시간 없이 기준만 봄). 보정이 없으면 None
        self.floor = FloorTracker()    # 칸별로 가장 조용했던 값 (빈 침대 값 후보)
        self.ratio = None              # 마지막 1초의 '사람 칸 흔들림 / 전체 칸 중앙값'
        self.reg = None                # 마지막 1초에 잰 호흡 규칙성 (최근 30초 위상의 호흡 대역 봉우리 비율)
        self.low_run = 0               # 나감 기준 아래가 이어진 초
        self.mid_run = 0               # 낮은 들어옴 기준 위가 이어진 초
        self.prev_z = None
        self.cap = int(round(BUF_SEC * self.fs))
        self.ring = None
        self.count = 0
        self.head = 0
        self.sel = None
        self.person_bin = None
        self.prev = None
        self.acc = None
        self.base = 0.0
        self.last = 0.0
        self.since_pick = 0
        self.cum = 0.0

    def _extend(self, frames):
        if self.ring is None or self.ring.shape[1:] != frames.shape[1:] or self.ring.dtype != frames.dtype:
            self.ring = np.empty((self.cap,) + frames.shape[1:], dtype=frames.dtype)
            self.count = self.head = 0
        k = len(frames)
        if k >= self.cap:
            self.ring[:] = frames[-self.cap:]
            self.head, self.count = 0, self.cap
            return
        end = self.head + k
        if end <= self.cap:
            self.ring[self.head:end] = frames
        else:
            first = self.cap - self.head
            self.ring[self.head:] = frames[:first]
            self.ring[:end - self.cap] = frames[first:]
        self.head = end % self.cap
        self.count = min(self.cap, self.count + k)

    def _hist(self, bins=slice(None), last=None):
        """버퍼를 시간 순서대로 (프레임, 고른 칸…, 안테나). last를 주면 최근 그 개수만"""
        n = self.count if last is None else min(last, self.count)
        if self.count < self.cap:
            return self.ring[self.count - n:self.count, bins]
        idx = (self.head - n + np.arange(n)) % self.cap
        return self.ring[idx, bins]

    def _pick(self):
        lo, hi = int(SEARCH_M[0] / RANGE_STEP), int(SEARCH_M[1] / RANGE_STEP)
        z = self._hist(slice(lo, hi))                                  # 사람 칸은 찾는 범위 안에서만 고르므로 그 칸들만
        dyn = np.abs(z - z.mean(axis=0)).mean(axis=(0, 2))
        self.person_bin = lo + int(np.argmax(dyn))
        b0 = max(self.person_bin - 1, 0)
        zz = self._hist(slice(b0, min(self.person_bin + 2, self.ring.shape[1])))
        _, b, _ = to_phase(zz, self.fs, self.person_bin - b0, self.static)
        b += b0
        if b != self.sel:
            self.sel = b
            self.prev, self.acc, self.base = None, None, self.last
            self.prev_z, self.cum = None, 0.0
        self.since_pick = 0

    def set_profile(self, profile):
        """설치 보정 결과를 적용(None이면 비율 방식으로 되돌림). 지금의 재실 여부는 그대로 두고 다음 초부터 새 기준으로 봄"""
        self.profile = profile
        self.low_run = self.mid_run = self.fast_low_run = 0
        self.quick_score = self.present_quick = None
        self.quick_low_run = 0

    def _update_quick(self):
        """최근 QUICK_SEC초의 침대 칸 흔들림으로 빠른 재실을 정함.
        on 이상이면 바로 있음, off 미만이 QUICK_OFF_HOLD초 이어지면 없음, 그 밖에는 그대로"""
        p = self.profile
        z = self._hist(slice(p.zone[0], p.zone[1]), last=int(round(QUICK_SEC * self.fs)))
        r = z - z.mean(axis=0)
        if len(z) > 2:                                                 # 칸·안테나마다 직선 추세를 뺌 (서서히 가라앉는 정지 반사)
            t = np.arange(len(z)) - (len(z) - 1) / 2
            r = r - t[:, None, None] * ((t[:, None, None] * r).sum(axis=0) / (t ** 2).sum())
        self.quick_score = float(np.abs(r).mean(axis=(0, 2)).max())
        self.quick_low_run = self.quick_low_run + 1 if self.quick_score < p.off else 0
        if self.quick_score >= p.on:
            self.present_quick = True
        elif self.quick_low_run >= QUICK_OFF_HOLD or self.present_quick is None:
            self.present_quick = False

    def _profile_ok(self):
        p = self.profile
        return p is not None and self.dyn is not None and (p.n_bins in (None, len(self.dyn))) and p.zone[1] <= len(self.dyn)

    def _update_presence_profile(self, score):
        p = self.profile
        if self.present:
            self.low_run = self.low_run + 1 if score < p.off else 0
            self.fast_low_run = self.fast_low_run + 1 if score < p.fast_off else 0
            if self.low_run >= PRESENCE_OFF_HOLD:
                self.present = False
        elif score >= p.on:
            self.present, self.low_run, self.fast_low_run = True, 0, 0
        self.present_fast = bool(self.present and self.fast_low_run < PRESENCE_FAST_OFF_HOLD)
        return self.present

    def _update_presence(self, ratio):
        present = self._update_present(ratio)
        self.present_fast = bool(present and (self.presence_mode == "ratio" or self.low_run < PRESENCE_FAST_OFF_HOLD))
        return present

    def _update_present(self, ratio):
        if self.presence_mode == "ratio":
            self.present = bool(ratio >= PRESENCE_RATIO)
            return self.present
        if self.present:
            self.low_run = self.low_run + 1 if ratio < PRESENCE_OFF_RATIO else 0
            if self.low_run >= PRESENCE_OFF_HOLD:
                self.present, self.mid_run = False, 0
        else:
            self.mid_run = self.mid_run + 1 if ratio >= PRESENCE_LOW_RATIO else 0
            if ratio >= PRESENCE_RATIO or self.mid_run >= PRESENCE_LOW_SEC:
                self.present, self.low_run = True, 0
        return self.present

    def push_second(self, frames):
        frames = np.asarray(frames)
        self._extend(frames)
        self.since_pick += 1
        if self.count < PRESENCE_SEC * self.fs:
            return [], None, None, None
        if self.sel is None or self.since_pick >= RESELECT_SEC:
            self._pick()

        b = self.sel
        out = []
        zb = self._hist(b)                                             # 고른 칸의 최근 30초 (프레임, 안테나)
        if self.static is not None:
            # 중심은 최근 30초로 매초 다시 구하고, 직전 프레임도 같은 중심으로 다시 재서 중심이 바뀌어도 위상이 튀지 않게 함
            c = static_center(zb, self.static)
            zc = frames[:, b, :] - c
            if self.prev_z is None:
                self.cum = 0.0
                steps = np.concatenate([[0.0], np.angle((zc[1:] * np.conj(zc[:-1])).sum(axis=1))])
            else:
                zz = np.vstack([(self.prev_z - c)[None], zc])
                steps = np.angle((zz[1:] * np.conj(zz[:-1])).sum(axis=1))
            self.prev_z = frames[-1, b, :].copy()
            for st in steps:
                self.cum += float(st)
                self.last = self.base + self.cum
                out.append(self.last)
        for ang in (np.angle(frames[:, b, :]) if self.static is None else []):
            if self.prev is None:
                self.acc = np.zeros_like(ang)
            else:
                self.acc = self.acc + _wrap(ang - self.prev)
            self.prev = ang
            self.last = self.base + float(self.acc.mean())
            out.append(self.last)

        recent = self._hist(last=int(round(PRESENCE_SEC * self.fs)))
        pb, dyn = find_person_bin(recent)
        self.ratio = presence(dyn, pb)
        self.dyn = dyn
        self.floor.push(dyn)
        if self._profile_ok():                                         # 설치 보정이 있으면 침대 칸의 흔들림으로 판정
            self.score = self.profile.score(dyn)
            pb = self.profile.peak_bin(dyn)
            present = self._update_presence_profile(self.score)
            self._update_quick()
        else:
            self.score = self.quick_score = self.present_quick = None
            present = self._update_presence(self.ratio)
        distance = round(pb * RANGE_STEP, 3) if present else None
        if self.static is None:
            line = antenna_mean_phase(zb, None)
        else:                                                          # 위에서 구한 중심을 그대로 씀 (antenna_mean_phase와 같은 계산)
            zh = zb - c
            line = np.concatenate([[0.0], np.cumsum(np.angle((zh[1:] * np.conj(zh[:-1])).sum(axis=1)))])
        _, reg = sf.resp_spectrum(line, self.fs)
        self.reg = float(reg) if np.isfinite(reg) else None
        breath_ok = bool(present and np.isfinite(reg) and reg >= BREATH_REG_MIN)
        return out, bool(present), distance, breath_ok

if __name__ == "__main__":
    path = sys.argv[1] if len(sys.argv) > 1 else "phase_seated_60s_raw.csv"
    z, fs = load_csv(path)
    pb, dyn = find_person_bin(z)
    phase, b, _ = to_phase(z, fs, pb)
    print(f"프레임 {z.shape[0]}개 · 초당 {fs:.1f}개 · 거리 칸 {z.shape[1]} · 안테나 {z.shape[2]}")
    print(f"사람 위치: {pb}번 칸 약 {pb * RANGE_STEP:.2f} m (바닥 잡음의 {presence(dyn, pb):.1f}배)")
    print(f"고른 칸: {b}번 칸 (안테나 8개 평균)")
    w, step = int(round(PRESENCE_SEC * fs)), int(round(fs))
    rs = np.array([presence(d, p) for p, d in (find_person_bin(z[i:i + w]) for i in range(0, len(z) - w + 1, step))])
    if len(rs):
        print(f"재실 비율(10초 창, 1초마다 {len(rs)}개): 최소 {rs.min():.2f} · 5% {np.quantile(rs, .05):.2f} · 중앙 {np.median(rs):.2f} · 95% {np.quantile(rs, .95):.2f} · 최대 {rs.max():.2f}"
              f"  (기준: 들어옴 {PRESENCE_RATIO:g} 또는 {PRESENCE_LOW_RATIO:g}가 {PRESENCE_LOW_SEC}초, 나감 {PRESENCE_OFF_RATIO:g} 미만 {PRESENCE_OFF_HOLD}초)")
    print(f"60초 전체 호흡: 분당 {sf.resp_spectrum(phase, fs)[0]:.0f}회 (규칙성 {sf.resp_spectrum(phase, fs)[1]:.2f})")
    n = int(round(sf.EPOCH_SEC * fs))
    for e in range(len(phase) // n):
        seg = phase[e * n:(e + 1) * n]
        for name, x in [("위상 그대로", seg), ("3.8GHz 변환", to_train_domain(seg))]:
            feats, _ = sf.epoch_features(x, fs)
            print(f"{e * 30:>4}~{(e + 1) * 30}초 [{name}]:", {k: round(float(v), 4) for k, v in feats.items()})
