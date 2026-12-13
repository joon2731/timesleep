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
    return float(dyn[person_bin] / np.median(dyn))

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
