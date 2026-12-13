import numpy as np
import pandas as pd
from scipy.signal import butter, filtfilt, find_peaks, detrend, sosfiltfilt

FEATURE_VERSION = "phase1d-v1"
FEATURE_VERSIONS = ("phase1d-v1", "phase1d-v2", "phase1d-v3")      # 이 코드가 만들 수 있는 특징 버전들 (모델의 feature_version이 여기 있어야 함). v3 = 모델 json의 rel_prior를 씀 → 그걸 모르는 예전 코드는 이 모델을 거부함
EPOCH_SEC = 30
BREATH_BAND = (0.1, 0.6)
HEART_BAND = (0.7, 2.0)          # 심박대(분당 42~120회). 호흡의 배수 성분도 섞여 들어옴
HEART_BPM = (45, 120)            # 자기상관에서 주기를 찾는 범위
BIG_MOVE_RATIO = 5.0
SHORT_MOVE = (1, 4)
LONG_MOVE_MIN = 5

BASE = ["move", "resp_rate", "resp_reg", "resp_rate_peaks",
        "breath_cv", "amp_cv", "act_max_rel", "move_secs"]
LOG_COLS = ["move", "act_max_rel"]

_filters = {}

def _bandpass(sfreq):
    if sfreq not in _filters:
        _filters[sfreq] = butter(2, BREATH_BAND, btype="band", fs=sfreq)
    return _filters[sfreq]

def activity_per_second(phase, sfreq):
    d = np.abs(np.diff(phase))
    d = np.append(d, d[-1] if len(d) else 0.0)
    sec = int(round(sfreq))
    n = len(d) // sec
    return d[: n * sec].reshape(n, sec).mean(axis=1)

def resp_spectrum(x, sfreq):
    x = x - x.mean()
    p = np.abs(np.fft.rfft(x * np.hanning(len(x)))) ** 2
    freqs = np.fft.rfftfreq(len(x), 1 / sfreq)
    band = (freqs >= BREATH_BAND[0]) & (freqs <= BREATH_BAND[1])
    bp = p[band]
    if bp.sum() <= 0:
        return np.nan, np.nan
    return freqs[band][bp.argmax()] * 60, bp.max() / bp.sum()

def breath_by_breath(x, sfreq):
    b, a = _bandpass(sfreq)
    xf = filtfilt(b, a, x)
    s = xf.std()
    if s == 0:
        return np.nan, np.nan, np.nan
    peaks, _ = find_peaks(xf, distance=int(1.6 * sfreq), prominence=0.3 * s)
    if len(peaks) < 3:
        return np.nan, np.nan, np.nan
    iv = np.diff(peaks) / sfreq
    amps = xf[peaks]
    rate = len(peaks) * 60 / (len(x) / sfreq)
    amp_cv = amps.std() / abs(amps.mean()) if amps.mean() != 0 else np.nan
    return rate, iv.std() / iv.mean(), amp_cv

_heart_sos = {}

def heart_band(phase, sfreq):
    """심박대 성분의 주기성 → (자기상관 봉우리 0~1, 그 주기의 분당 횟수, 심박대 성분의 표준편차)
    잠들면 심박대가 또렷한 주기를 보이고(자기상관 큼), 깨어 움직이면 흐트러짐 (SLEEPBRL 12명: 잠 중앙 0.70 / 깸 0.39)"""
    if sfreq not in _heart_sos:
        _heart_sos[sfreq] = butter(3, HEART_BAND, btype="band", fs=sfreq, output="sos")
    h = sosfiltfilt(_heart_sos[sfreq], phase)
    h = h - h.mean()
    e = float(h @ h)
    if e <= 0:
        return np.nan, np.nan, 0.0
    lo, hi = int(sfreq * 60 / HEART_BPM[1]), int(np.ceil(sfreq * 60 / HEART_BPM[0]))
    n = len(h)
    f = np.fft.rfft(h, 2 * n)
    ac = np.fft.irfft(f * np.conj(f))[: hi + 1] / e
    j = lo + int(np.argmax(ac[lo:hi + 1]))
    return float(ac[j]), 60.0 * sfreq / j, float(np.sqrt(e / n))

def extra_features(raw, phase, act, sfreq):
    """후보 특징의 재료 (x_ 로 시작. 모델 특징 목록 FEATS에 넣기 전까지는 판정에 쓰이지 않음)
    x_net   30초 동안 순수하게 옮겨 간 양 (자세가 바뀌면 큼)       x_rng  기울기를 뺀 뒤의 위아래 폭
    x_bamp  호흡대(0.1~0.6Hz) 성분의 표준편차 = 호흡 깊이           x_hf   1Hz 위 에너지 / 호흡대 에너지
    x_big   프레임 사이 변화가 π/2를 넘은 비율 (위상이 접힐 만큼 빠른 움직임. 위상(rad)일 때만 의미 있음)
    x_dp95  프레임 사이 변화 크기의 95% 값                          x_amax, x_amed  1초 움직임의 최대·중앙
    x_hac   심박대(0.7~2Hz) 자기상관 봉우리   x_hbpm  그 주기(분당)   x_hamp  심박대 성분의 표준편차"""
    d = np.abs(np.diff(raw))
    b, a = _bandpass(sfreq)
    x = phase - phase.mean()
    p = np.abs(np.fft.rfft(x * np.hanning(len(x)))) ** 2
    freqs = np.fft.rfftfreq(len(x), 1 / sfreq)
    band = p[(freqs >= BREATH_BAND[0]) & (freqs <= BREATH_BAND[1])].sum()
    hac, hbpm, hamp = heart_band(phase, sfreq)
    return {"x_hac": hac, "x_hbpm": hbpm, "x_hamp": hamp,
            "x_net": float(abs(raw[-1] - raw[0])), "x_rng": float(np.ptp(phase)),
            "x_bamp": float(filtfilt(b, a, phase).std()),
            "x_hf": float(p[freqs > 1.0].sum() / band) if band > 0 else np.nan,
            "x_big": float((d > np.pi / 2).mean()) if len(d) else 0.0,
            "x_dp95": float(np.quantile(d, 0.95)) if len(d) else 0.0,
            "x_amax": float(act.max()), "x_amed": float(np.median(act))}

def epoch_features(phase, sfreq):
    raw = np.asarray(phase, dtype=float)
    phase = detrend(raw)
    act = activity_per_second(phase, sfreq)
    rate_fft, reg = resp_spectrum(phase, sfreq)
    rate_pk, bcv, acv = breath_by_breath(phase, sfreq)
    feats = {"move": float(act.mean()), "resp_rate": rate_fft, "resp_reg": reg,
             "resp_rate_peaks": rate_pk, "breath_cv": bcv, "amp_cv": acv}
    feats.update(extra_features(raw, phase, act, sfreq))
    return feats, act

def move_counts(acts, ref):
    ref = np.asarray(ref, dtype=float)
    safe = np.where(ref > 0, ref, np.nan)
    move_secs = (acts > (safe * BIG_MOVE_RATIO)[:, None]).sum(axis=1)
    act_max_rel = acts.max(axis=1) / safe
    return move_secs, act_max_rel

def move_reference(acts, mode):
    epoch_med = np.median(acts, axis=1)
    if mode == "night":
        return np.full(len(acts), np.median(acts))
    return pd.Series(epoch_med).expanding(min_periods=1).median().values

def to_log(df):
    df = df.copy()
    for c in LOG_COLS:
        df[c] = np.log(df[c].astype(float) + 1e-9)
    return df

def normalize_night(df, mode):
    x = to_log(df[BASE])
    if mode == "night":
        mu, sd = x.mean(), x.std()
    elif mode == "expanding":
        mu = x.expanding(min_periods=1).mean()
        sd = x.expanding(min_periods=2).std()
    else:
        raise ValueError(mode)
    z = (x - mu) / sd.replace(0, np.nan)
    return z.fillna(0.0)

def add_context(z, raw_move_secs, epoch_sec=EPOCH_SEC):
    out = z.copy()
    for w in [5, 11]:
        for c in ["resp_reg", "breath_cv", "amp_cv", "resp_rate_peaks", "breath_missing"]:
            out[f"{c}_p{w}"] = out[c].rolling(w, min_periods=1).mean()
    out["move_std11"] = out["move"].rolling(11, min_periods=2).std().fillna(0.0)
    for w in [21, 31]:
        out[f"move_p{w}"] = out["move"].rolling(w, min_periods=1).mean()
    ms = pd.Series(raw_move_secs, index=z.index)
    short = ms.between(*SHORT_MOVE).astype(int)
    long_ = (ms >= LONG_MOVE_MIN).astype(int)
    out["short_moves21"] = short.rolling(21, min_periods=1).sum()
    out["long_moves21"] = long_.rolling(21, min_periods=1).sum()
    since, c = [], 0
    for v in long_.values:
        c = 0 if v else c + 1
        since.append(c * epoch_sec / 60)
    out["since_long_move"] = since
    return out

FEATS = (BASE + ["breath_missing"]
         + [f"{c}_p{w}" for w in [5, 11] for c in ["resp_reg", "breath_cv", "amp_cv", "resp_rate_peaks", "breath_missing"]]
         + ["move_std11", "move_p21", "move_p31", "short_moves21", "long_moves21", "since_long_move"])

# ---------------------------------------------------------------- 2단 판정의 입력
# 1단 모델이 낸 구간별 수면 확률을 '지금까지의 흐름'으로 다시 봄 (미래 구간은 안 씀).
PROB_CTX = (["l0", "l1", "l2", "l3"] + [f"m{w}" for w in (3, 5, 11, 21)]
            + [f"{k}{w}" for w in (3, 7) for k in ("mn", "mx")] + ["sd7"])
PROB_CTX_LONG = PROB_CTX + ["m41", "m81"]     # 긴 흐름(20·40분 평균)까지 보는 2단 (실험 16b). 모델 json의 stage2.features가 어느 쪽인지 정함
PROB_CTX_ALL = PROB_CTX_LONG
PROB_CTX_SPAN = 85          # 마지막 줄을 계산하는 데 필요한 최근 구간 수 (가장 긴 창 81 + 여유)

def prob_context(p, names=None):
    """p: 한 밤의 1단 확률(판정 없는 구간은 NaN, 직전 값으로 메움) → (구간 수, len(names)) 배열. names 생략 = PROB_CTX
    l0~l3 지금·앞 세 구간의 로그 오즈 · m 굴림 평균 · mn/mx 굴림 최소·최대 · sd7 최근 7구간의 변동"""
    s = pd.Series(np.asarray(p, dtype=float)).ffill().fillna(0.5).clip(1e-3, 1 - 1e-3)
    lg = np.log(s / (1 - s))
    f = {"l0": lg}
    for k in (1, 2, 3):
        f[f"l{k}"] = lg.shift(k).fillna(lg.iloc[0]) if len(lg) else lg       # 밤 맨 앞은 첫 값으로 채움 (뒤 구간 값은 안 씀)
    for w in (3, 5, 11, 21, 41, 81):
        f[f"m{w}"] = lg.rolling(w, min_periods=1).mean()
    for w in (3, 7):
        f[f"mn{w}"] = lg.rolling(w, min_periods=1).min()
        f[f"mx{w}"] = lg.rolling(w, min_periods=1).max()
    f["sd7"] = lg.rolling(7, min_periods=2).std().fillna(0.0)
    return pd.DataFrame(f)[list(names) if names is not None else PROB_CTX].values

# ---------------------------------------------------------------- v2 특징 (IWR 위상용으로 더한 것)
# 팀 25개는 '밤 평소 대비'로 본 값인데, 60GHz 위상에서는 뒤척임이 위상을 접어 움직임 크기 특징이 뜻을 잃는다(실험 02).
# 그래서 크기와 무관한 값(호흡 깊이 대비 비율·규칙성), 그 앞 구간 평균과 변동, 위상이 접힐 만큼 빠른 움직임의 비율,
# 심박대(0.7~2Hz) 주기성을 더했다. 밤 보정이 필요 없어 밤 초반에도 바로 뜻이 있다. (실험 05·11·13)
_RAW_CTX = ["r_resp_reg", "r_breath_cv", "l_rough", "l_rng", "l_net", "l_hf", "l_amax"]
_RAW_VAR = ["l_rough", "l_rng", "l_hf", "r_breath_cv", "r_amp_cv", "r_resp_rate", "r_resp_reg"]
_HEART_VAR = ["r_hac", "r_hbpm", "l_hb"]
EXTRA_SPAN = 32              # v2 특징의 마지막 줄을 계산하는 데 필요한 최근 구간 수 (가장 긴 창 21 + 여유)
MISSING = -9.0               # 값을 못 구한 구간(호흡 봉우리 부족 등)에 넣는 값

FEATS_RAW = ["r_resp_rate", "r_resp_reg", "r_rate_pk", "r_breath_cv", "r_amp_cv", "l_rough", "l_rng", "l_net", "l_hf", "l_amax", "l_dp95"]
FEATS_RAW_CTX = [f"{c}_p{w}" for c in _RAW_CTX for w in (5, 11)]
FEATS_BIG = ["x_big", "x_big_p5", "x_big_p11", "x_big_p21"]
FEATS_VAR = [f"{c}_sd{w}" for c in _RAW_VAR for w in (5, 11)]
FEATS_HEART = (["r_hac", "r_hbpm", "l_hb"] + [f"{c}_p{w}" for c in ("r_hac", "l_hb") for w in (5, 11)]
               + [f"{c}_sd{w}" for c in _HEART_VAR for w in (5, 11)])
FEATS_EXTRA = FEATS_RAW + FEATS_RAW_CTX + FEATS_BIG + FEATS_VAR + FEATS_HEART

def _logv(x):
    return np.log(np.asarray(x, dtype=float) + 1e-9)

def _raw_levels(df):
    """크기와 무관한 값들 (FEATS_RAW 순서). 못 구한 구간은 NaN"""
    e = pd.DataFrame(index=df.index)
    bamp = df["x_bamp"].where(df["x_bamp"] > 0)
    e["r_resp_rate"] = df["resp_rate"]
    e["r_resp_reg"] = df["resp_reg"]
    e["r_rate_pk"] = df["resp_rate_peaks"]
    e["r_breath_cv"] = df["breath_cv"]
    e["r_amp_cv"] = df["amp_cv"]
    e["l_rough"] = _logv(df["move"] / bamp)                 # 프레임 사이 변화 / 호흡 깊이
    e["l_rng"] = _logv(df["x_rng"] / bamp)                  # 30초 위아래 폭 / 호흡 깊이
    e["l_net"] = _logv(df["x_net"] / bamp)                  # 30초 동안 옮겨 간 양 / 호흡 깊이
    e["l_hf"] = _logv(df["x_hf"])                           # 1Hz 위 / 호흡대
    e["l_amax"] = _logv(df["x_amax"] / df["x_amed"].where(df["x_amed"] > 0))     # 1초 움직임 최대 / 중앙
    e["l_dp95"] = _logv(df["x_dp95"] / bamp)
    return e

def extra_block(df):
    """epoch_features가 낸 줄들(df) → v2 특징 (FEATS_EXTRA 순서). 과거 구간만 씀"""
    e = _raw_levels(df)
    bamp = df["x_bamp"].where(df["x_bamp"] > 0)
    out = {}
    for c in _RAW_CTX:                                      # 앞 구간 평균 (못 구한 구간은 빼고 평균)
        for w in (5, 11):
            out[f"{c}_p{w}"] = e[c].rolling(w, min_periods=1).mean()
    e = e.fillna(MISSING)
    out = pd.DataFrame(out, index=df.index).fillna(MISSING)
    out["x_big"] = df["x_big"].values                       # 프레임 사이 변화가 π/2를 넘은 비율
    for w in (5, 11, 21):
        out[f"x_big_p{w}"] = df["x_big"].rolling(w, min_periods=1).mean()
    for c in _RAW_VAR:                                      # 앞 구간 변동 (깸은 값이 출렁이는 것으로 드러남)
        for w in (5, 11):
            out[f"{c}_sd{w}"] = e[c].rolling(w, min_periods=2).std().fillna(0.0)
    h = pd.DataFrame(index=df.index)
    h["r_hac"] = df["x_hac"].fillna(0.0)                    # 심박대 자기상관 봉우리
    h["r_hbpm"] = df["x_hbpm"].fillna(0.0)                  # 그 주기 (분당)
    h["l_hb"] = pd.Series(_logv(df["x_hamp"] / bamp), index=df.index).fillna(MISSING)      # 심박대 크기 / 호흡 깊이
    for c in ("r_hac", "l_hb"):
        for w in (5, 11):
            h[f"{c}_p{w}"] = h[c].rolling(w, min_periods=1).mean()
    for c in _HEART_VAR:
        for w in (5, 11):
            h[f"{c}_sd{w}"] = h[c].rolling(w, min_periods=2).std().fillna(0.0)
    return pd.concat([e, out, h], axis=1)[FEATS_EXTRA]

# ---- '이 밤의 지금까지 중앙값 대비'로 본 값 (실험 15·17)
# 프레임 사이 변화·고주파에 기대는 값은 수준 자체가 센서·환경(모의에서는 변위 저역 통과 가정)에 따라 크게 달라진다.
# 수준 그대로 쓰면 학습 때 본 수준에서만 맞는다. 그래서 수준 대신 '이 밤의 평소(지금까지의 중앙값)보다 얼마나 큰가'를 쓴다.
_REL = {"l_rough": (5, 11), "l_net": (5, 11), "l_hf": (5, 11), "l_amax": (5, 11), "l_dp95": (), "x_big": (5, 11, 21),
        "l_rng": (5, 11), "r_breath_cv": (5, 11)}
FEATS_REL = [n for f, ws in _REL.items() for n in ["q_" + f] + [f"q_{f}_p{w}" for w in ws]]

def rel_levels(df):
    """epoch_features가 낸 줄들 → FEATS_REL의 바탕이 되는 수준 값들 (열 = _REL의 이름)"""
    e = _raw_levels(df)
    e["x_big"] = df["x_big"].values
    return e[list(_REL)]


def rel_prior_fit(levels_list, k):
    """학습 밤들의 수준 값(rel_levels) → 밤을 시작할 때 '평소'로 삼을 값. 모델 설정의 rel_prior로 저장.
    k = 그 값을 구간 몇 개만큼의 무게로 넣을지 (실험 21)"""
    m0 = {}
    for f in _REL:
        v = np.concatenate([lv[f].values[(lv[f].notna() & (lv[f] > MISSING + 0.1)).values] for lv in levels_list])
        m0[f] = round(float(np.median(v)), 6) if len(v) else 0.0
    return {"k": int(k), "m0": m0}


def rel_block(df, last_only=False, prior=None, levels=None):
    """epoch_features가 낸 줄들(밤 전체) → FEATS_REL. 과거 구간만 씀. 값을 못 구했거나 0에 가까운(로그 -8.9 미만) 구간은 0(= 평소와 같음).
    last_only면 최근 EXTRA_SPAN 줄만 돌려줌 (중앙값은 밤 전체로 계산하므로 전체 계산과 같은 값)
    prior = {"k": 개수, "m0": {이름: 값}}: 밤이 시작될 때 학습 데이터의 보통 값 k개를 이미 본 것으로 치고 중앙값을 냄
      → 밤 초반에는 '보통 밤 대비', 밤이 지나면 '이 밤 대비'. 없으면 이 밤의 값만 씀(밤 초반의 값은 0에 가까움)
    levels: rel_levels(df)를 미리 구해 둔 것 (학습 스크립트용)"""
    e = rel_levels(df) if levels is None else levels
    k = int(prior["k"]) if prior else 0
    out = {}
    for f, ws in _REL.items():
        v = e[f]
        ok = v.notna() & (v > MISSING + 0.1)
        if k:
            ext = pd.Series(np.concatenate([np.full(k, float(prior["m0"][f])), v.where(ok).values.astype(float)]))
            med = pd.Series(ext.expanding(min_periods=1).median().values[k:], index=v.index)
        else:
            med = v.where(ok).expanding(min_periods=1).median().ffill().fillna(0.0)
        r = (v - med).where(ok, 0.0)
        if last_only:
            r = r.iloc[-EXTRA_SPAN:]
        out["q_" + f] = r
        for w in ws:
            out[f"q_{f}_p{w}"] = r.rolling(w, min_periods=1).mean()
    return pd.DataFrame(out)[FEATS_REL]

FEATS_V1 = list(FEATS)                 # 팀 v6의 25개 (4GHz 학습 모델이 쓰는 목록)
ALL_FEATS = FEATS_V1 + FEATS_EXTRA + FEATS_REL     # build_features가 만들 수 있는 모든 특징 (모델은 이 중 자기 목록만 골라 씀)
_REL_SRC = [n for f, ws in _REL.items() for n in [f] + [f"{f}_p{w}" for w in ws]]     # FEATS_REL이 대신하는 수준 값들
FEATURE_SETS = {                       # 학습 스크립트(1_train/train_iwr.py --feats)가 고르는 묶음
    "v1": FEATS_V1,
    "v2rel": FEATS_V1 + [c for c in FEATS_RAW + FEATS_RAW_CTX + FEATS_BIG if c not in _REL_SRC] + FEATS_VAR + FEATS_REL,
    "v2var": FEATS_V1 + FEATS_RAW + FEATS_RAW_CTX + FEATS_BIG + FEATS_VAR,
    "v2heart": FEATS_V1 + FEATS_RAW + FEATS_RAW_CTX + FEATS_BIG + FEATS_HEART,
    "v2hv": ALL_FEATS,
}

def build_features(night_df, acts, mode, feats=None, last_only=False, rel_prior=None):
    """feats: 돌려줄 특징 이름 목록 (모델 설정의 features). 생략하면 FEATS.
    rel_prior: 모델 설정의 rel_prior (rel_block 참고). q_ 특징에만 쓰임
    last_only: 마지막 구간 한 줄만 돌려줌 (실시간용 — v2 특징은 최근 EXTRA_SPAN 구간만으로 계산. 결과는 전체 계산의 마지막 줄과 같음)"""
    feats = FEATS if feats is None else list(feats)
    df = night_df.copy()
    ms, amr = move_counts(acts, move_reference(acts, mode))
    df["move_secs"], df["act_max_rel"] = ms, amr
    z = normalize_night(df, mode)
    z["breath_missing"] = df["breath_missing"].values
    out = add_context(z, ms)
    if any(c in FEATS_EXTRA for c in feats):
        ex = extra_block(night_df.iloc[-EXTRA_SPAN:] if last_only else night_df)
        out = pd.concat([out.loc[ex.index], ex], axis=1)
    if any(c in FEATS_REL for c in feats):
        rb = rel_block(night_df, last_only, rel_prior)
        out = pd.concat([out.loc[rb.index], rb], axis=1)
    return (out.iloc[-1:] if last_only else out)[feats]
