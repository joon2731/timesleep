import json
import time
import warnings
from dataclasses import dataclass

import joblib
import numpy as np
import pandas as pd

import sleep_features as sf

@dataclass
class EpochResult:
    index: int
    p_sleep: float
    raw: int
    asleep: int
    valid_ratio: float
    calc_ms: float
    p_stage1: float = float("nan")     # 2단 판정을 쓰는 모델에서 1단(구간 하나만 본) 확률. p_sleep은 최종 확률

class SleepEngine:
    def __init__(self, model_prefix, sfreq=None, min_valid=0.5, transform=None):
        self.model = joblib.load(model_prefix + ".pkl")
        if getattr(self.model, "n_jobs", 1) != 1:
            self.model.n_jobs = 1       # 구간 하나씩 예측할 때는 스레드를 나누는 비용이 계산보다 큼 (확률은 같음, 차이 1e-15 이하)
        with open(model_prefix + ".json", encoding="utf-8") as f:
            self.meta = json.load(f)
        if self.meta["feature_version"] not in sf.FEATURE_VERSIONS:
            raise ValueError(f"특징 버전이 다름: 모델 {self.meta['feature_version']} / 코드 {sf.FEATURE_VERSIONS}")
        self.features = list(self.meta["features"])
        self.rel_prior = self.meta.get("rel_prior")          # q_ 특징의 밤 시작 값 (없으면 이 밤의 값만 씀)
        unknown = [c for c in self.features if c not in sf.ALL_FEATS]
        if unknown:
            raise ValueError(f"모델의 특징 중 sleep_features.py가 만들지 않는 것: {unknown[:5]}")
        self.stage2 = self.meta.get("stage2")              # 2단 판정(지금까지의 확률 흐름을 다시 봄). 없으면 1단 확률 그대로
        if self.stage2:
            self.s2_names = list(self.stage2["features"])
            if [c for c in self.s2_names if c not in sf.PROB_CTX_ALL]:
                raise ValueError("모델의 2단 판정 입력 중 sleep_features.prob_context가 만들지 않는 것이 있음")
            self.s2_coef = np.array(self.stage2["coef"], dtype=float)
            self.s2_bias = float(self.stage2["intercept"])
        self.sfreq = float(sfreq or self.meta.get("sfreq_sensor") or self.meta["sfreq_train"])
        if abs(self.sfreq - round(self.sfreq)) < 1e-6 * max(1.0, self.sfreq):      # 9.999999999999858 같은 계산 오차는 정수로 (int(1.6 * sfreq) 등이 한 칸 줄지 않게)
            self.sfreq = float(round(self.sfreq))
        if abs(self.sfreq - self.meta["sfreq_train"]) > 0.5:
            how = (f"models/ 에 초당 {self.sfreq:g}개로 학습한 IWR 모델(model_*_iwr_{self.sfreq:g}hz)을 두거나 python 1_train/train_iwr.py --fs {self.sfreq:g}"
                   if self.meta.get("tracker") else f"python extract_features.py {self.sfreq:g} 후 python train_v6.py {self.sfreq:g}")
            raise ValueError(f"센서 초당 {self.sfreq:g}개인데 모델은 초당 {self.meta['sfreq_train']:g}개로 학습됨 → {how}")
        self.epoch_len = int(round(sf.EPOCH_SEC * self.sfreq))
        self.threshold = self.meta["threshold"]
        self.smooth_n = self.meta["smooth_n"]
        self.mode = self.meta["normalization"]["mode"]
        self.min_valid = min_valid
        self.transform = transform      # 30초 신호를 학습 데이터와 같은 종류로 바꾸는 함수 (IWR: iwr_phase.to_train_domain)
        if self.meta.get("signal") == "iwr_phase":
            self.transform = None       # IWR 경로의 위상으로 학습한 모델은 위상을 그대로 받음 (3.8GHz 변환 안 함)
        self.reset()

    def reset(self):
        self.buf = []
        self.rows = []
        self.acts = []
        self.raws = []
        self.results = []
        self.pfill = []                 # 1단 확률 (판정 없는 구간은 직전 값으로 채움) — 2단 판정의 입력

    def feed(self, values):
        out = []
        for v in values:
            self.buf.append(np.nan if v is None else float(v))
            if len(self.buf) == self.epoch_len:
                out.append(self._close_epoch(np.array(self.buf)))
                self.buf = []
        return out

    def _close_epoch(self, seg):
        t0 = time.perf_counter()
        idx = len(self.results)
        valid = np.isfinite(seg)
        ratio = float(valid.mean())
        p1 = float("nan")
        if ratio < self.min_valid:
            raw, p = -1, float("nan")
            self.pfill.append(self.pfill[-1] if self.pfill else 0.5)
        else:
            if not valid.all():
                x = np.arange(len(seg))
                seg = np.interp(x, x[valid], seg[valid])
            if self.transform is not None:
                seg = self.transform(seg)
            with warnings.catch_warnings():
                warnings.simplefilter("ignore", RuntimeWarning)
                feats, act = sf.epoch_features(seg, self.sfreq)
            feats["breath_missing"] = int(np.isnan(feats["breath_cv"]))
            self.rows.append(feats)
            self.acts.append(act)
            night = pd.DataFrame(self.rows)
            X = sf.build_features(night, np.array(self.acts), self.mode, self.features, last_only=True, rel_prior=self.rel_prior)
            p = p1 = float(self.model.predict_proba(X.values[-1:])[0, 1])
            self.pfill.append(p1)
            if self.stage2:
                z = float(sf.prob_context(self.pfill[-sf.PROB_CTX_SPAN:], self.s2_names)[-1] @ self.s2_coef + self.s2_bias)
                p = float(1.0 / (1.0 + np.exp(-z)))
            raw = int(p >= self.threshold)
        self.raws.append(raw)
        asleep = self._smooth()
        res = EpochResult(idx, p, raw, asleep, ratio, (time.perf_counter() - t0) * 1000, p1)
        self.results.append(res)
        return res

    def move_ref(self):
        if not self.acts:
            return None
        return float(np.median([np.median(a) for a in self.acts]))

    def _smooth(self):
        if self.raws[-1] == -1:
            return -1
        recent = [r for r in self.raws[-self.smooth_n:] if r != -1]
        return int(sum(recent) * 2 > len(recent))

LABELS = {"AWAY": "침대에 없음", "IN_BED_AWAKE": "침대에 있음",
          "ASLEEP": "수면 추정 중", "SENSOR_ERROR": "센서 연결 확인"}

class StateMachine:
    def __init__(self, on_event, cfg):
        self.on_event = on_event
        self.cfg = cfg
        self.state = "AWAY"
        self.before_unknown = "AWAY"
        self.present_run = 0.0
        self.absent_run = 0.0
        self.big_run = 0
        # 표시용 빠른 나감 (수면 판정·세션에는 쓰지 않음): 침대에 있는 상태에서 빠른 재실 신호가 FAST_OFF_SEC초 없으면
        # shown 만 'AWAY'로 바꿈. state 는 그대로라, 잘못 본 것이면 shown 만 원래 상태로 돌아가고 쌓인 잠 구간은 남음
        self.leaving = False
        self.fast_on_run = 0
        self.fast_off_run = 0
        # 빠른 재실 (ADR-0012): 설치 보정이 있을 때 추적기가 주는 present_quick. 잠든 것 같지 않을 때만 이 신호로 state 를 바꿈
        #   들어옴: 항상 (QUICK_ON_SEC).  나감: 잠든 것 같지 않을 때만 (QUICK_OFF_SEC). 잠든 것 같으면 위의 느린 길 그대로
        self.quick_on_run = 0
        self.quick_off_run = 0
        self.sleepy = False             # 마지막 30초 구간이 잠으로 보였음 (판정 전 확률만 넘어도 True). 침대를 나가면 False
        self.sleep_epochs = []
        self.onset_epochs = int(self.cfg["ONSET_MIN"] * 60 / 30)

    def _go(self, new, t, **info):
        if new == self.state:
            return
        old, self.state = self.state, new
        kind = {("AWAY", "IN_BED_AWAKE"): "BED_IN", ("IN_BED_AWAKE", "AWAY"): "BED_OUT",
                ("IN_BED_AWAKE", "ASLEEP"): "SLEEP_ONSET", ("ASLEEP", "IN_BED_AWAKE"): "WAKE",
                ("ASLEEP", "AWAY"): "BED_OUT"}.get((old, new))
        if new == "SENSOR_ERROR":
            kind = "SENSOR_FAIL"
        elif old == "SENSOR_ERROR":
            kind = "SENSOR_OK"
        self.on_event(kind or "STATE", t, {"from": old, "to": new, **info})

    @property
    def shown(self):
        """앱에 보여 줄 상태. 빠른 나감이 떠 있으면 'AWAY', 아니면 state 와 같음"""
        return "AWAY" if self.leaving and self.state in ("IN_BED_AWAKE", "ASLEEP") else self.state

    def _update_leaving(self, present_fast):
        if present_fast:
            self.fast_on_run += 1; self.fast_off_run = 0
        elif present_fast is False:
            self.fast_off_run += 1; self.fast_on_run = 0
        if self.state not in ("IN_BED_AWAKE", "ASLEEP"):
            self.leaving = False
        elif not self.leaving and self.fast_off_run >= self.cfg["PRESENCE_FAST_OFF_SEC"]:
            self.leaving = True
        elif self.leaving and self.fast_on_run >= self.cfg["PRESENCE_ON_SEC"]:
            self.leaving = False

    def on_second(self, t, present, big_move, sensor_ok=True, present_fast=None, present_quick=None):
        """present_fast: 표시용 빠른 재실 신호 (IWRTracker.present_fast). 없으면 present 를 그대로 씀
        present_quick: 빠른 재실 (IWRTracker.present_quick). None 이면(보정 없음 등) 예전 그대로 present 만으로 state 를 정함"""
        if not sensor_ok:
            self.leaving = False
            if self.state != "SENSOR_ERROR":
                self.before_unknown = self.state
                self._go("SENSOR_ERROR", t)
            return
        if self.state == "SENSOR_ERROR":
            self.sleep_epochs, self.sleepy = [], False
            self._go("IN_BED_AWAKE" if present else "AWAY", t)

        if present:
            self.present_run += 1; self.absent_run = 0
        elif present is False:
            self.absent_run += 1; self.present_run = 0

        quick = present_quick is not None
        if present_quick:
            self.quick_on_run += 1; self.quick_off_run = 0
        elif quick:
            self.quick_off_run += 1; self.quick_on_run = 0
        else:
            self.quick_on_run = self.quick_off_run = 0

        if self.state == "AWAY":
            # 빠른 재실이 있으면 그것만 봄: 빠른 나감 직후에는 10초 창의 present 가 아직 True 라 그걸로 들어옴을 내면 안 됨
            if quick and self.quick_on_run >= self.cfg["QUICK_ON_SEC"]:
                self._go("IN_BED_AWAKE", t, by="quick")
            elif not quick and self.present_run >= self.cfg["PRESENCE_ON_SEC"]:
                self._go("IN_BED_AWAKE", t)
        elif self.state in ("IN_BED_AWAKE", "ASLEEP"):
            if self.absent_run >= self.cfg["PRESENCE_OFF_SEC"]:
                self.sleep_epochs, self.sleepy = [], False
                self._go("AWAY", t - self.cfg["PRESENCE_OFF_SEC"])
            elif (quick and self.state == "IN_BED_AWAKE" and not self.sleepy and not self.sleep_epochs
                  and self.quick_off_run >= self.cfg["QUICK_OFF_SEC"]):
                self._go("AWAY", t - self.cfg["QUICK_OFF_SEC"], by="quick")

        self.big_run = self.big_run + 1 if big_move else 0
        if self.state == "ASLEEP" and self.big_run >= self.cfg["FAST_WAKE_SEC"]:
            self.sleep_epochs = []
            self._go("IN_BED_AWAKE", t, reason="fast_path")
        self._update_leaving(present if present_fast is None else present_fast)

    def on_epoch(self, t_start, asleep, raw=None):
        """raw: 고르게 하기 전의 이 구간 판정 (1 = 잠). 주면 '잠든 것 같음'을 한 구간 먼저 알아챔"""
        if self.state in ("AWAY", "SENSOR_ERROR") or asleep == -1:
            return
        self.sleepy = bool(asleep == 1 or raw == 1)
        if asleep == 1:
            self.sleep_epochs.append(t_start)
            if self.state == "IN_BED_AWAKE" and len(self.sleep_epochs) >= self.onset_epochs:
                self._go("ASLEEP", t_start, onset_time=self.sleep_epochs[0])
        else:
            self.sleep_epochs = []
            if self.state == "ASLEEP":
                self._go("IN_BED_AWAKE", t_start, reason="epoch")
