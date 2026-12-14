# SleepAI 보드 서버
# 센서 → 30초 판단 → 현재 상태 → 세션·알람·코칭 → SQLite 저장 → 앱·SmartThings용 HTTP API
#
# API 형식은 앱 저장소(timesleep)의 sleepai-app/app/src/types.ts와 같다 (설계서 부록 A).
#
# 실행
#   파이(IWR 센서):    python3 server.py --source iwr            ← iwr_reader.py 완성 후
#   IWR 녹화 재생:     python3 server.py --source iwr-file --file iwr_test/phase_seated_60s_raw.csv
#   센서 없이(가짜 밤): python3 server.py --source fake --speed 60      ← 앱 개발용, 60배 빨리 감기
#   공개 데이터 재생:   python3 server.py --source replay --file replay_sbj05_10hz.npz --speed 240
#   (예전 MR60 센서:   python3 server.py --source mr60)
#
# 구역: 1 설정 · 2 저장(SQLite) · 3 설치 보정 · 4 세션·알람·코칭 · 5 입력 · 6 보드 · 7 API · 8 실행

import argparse
import glob
import hashlib
import json
import math
import os
import random
import secrets
import socket
import sqlite3
import subprocess
import threading
import time
from datetime import date, datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse
from zoneinfo import ZoneInfo

import numpy as np

from realtime import LABELS, SleepEngine, StateMachine


def default_model(source, folder="models", sfreq=None):
    """models/ 에서 쓸 모델을 고름. IWR 레이더 입력이면 IWR 위상으로 학습한 모델(model_*_iwr_*)을, 다른 입력이면 4GHz 신호로 학습한 모델을 먼저.
    (개발용 사람만으로 학습한 평가용 모델 *_dev 는 고르지 않음)
    sfreq(센서의 초당 프레임 수)를 주면 그 속도로 학습한 모델을 먼저 고름 — 20Hz·10Hz 모델이 같이 있을 때 설정 파일의 속도에 맞는 쪽"""
    cands = [c for c in sorted(glob.glob(os.path.join(folder, "model_*.pkl"))) if not c.endswith("_dev.pkl")]
    iwr = [c for c in cands if "_iwr_" in os.path.basename(c)]
    rest = [c for c in cands if c not in iwr]
    pick = (iwr or rest) if source in ("iwr", "iwr-file") else (rest or iwr)
    if sfreq:
        same = []
        for c in pick:
            try:
                with open(c[:-4] + ".json", encoding="utf-8") as f:
                    if abs(float(json.load(f)["sfreq_train"]) - float(sfreq)) <= 0.5:
                        same.append(c)
            except (OSError, KeyError, ValueError):
                pass
        pick = same or pick
    return pick[-1][:-4]

# ====================================================================== 1. 설정
HOST = socket.gethostname()
CFG = {
    "DEVICE_ID": os.environ.get("SLEEPAI_DEVICE_ID") or f"sleepai-{HOST}",   # wifi-setup/setup_service.py와 같은 규칙
    "NAME": os.environ.get("SLEEPAI_NAME") or f"sleep ai ({HOST})",
    "API_VERSION": "0.1",                 # 앱 types.ts와 같은 값
    "PORT": 8000,                         # 앱 기본 포트 (설계서 2.2)
    "TIMEZONE": "Asia/Seoul",
    "SENSOR_NAME": "IWR6843ISK-ODS",
    "DB_PATH": "sleepai.db",
    "PAIR_CODE_FILE": "pair_code.txt",   # 보드 라벨에 적을 6자리 코드 (없으면 처음 실행 때 만듦)
    # 페어링 코드 검사. 앱에 코드 입력칸이 생기면(연결 계획 2단계) True로 바꾼다.
    # False여도 코드를 보내면 검사한다 (SmartThings 드라이버는 설정된 코드를 보냄)
    "REQUIRE_PAIR_CODE": False,           # 지금 앱은 코드를 보내지 않으므로 False 유지
    "PAIR_MAX_FAIL": 5,                   # 연속으로 틀리면
    "PAIR_LOCK_SEC": 60,                  # 이만큼 잠금
    "SMARTTHINGS_SEEN_SEC": 30,           # 허브가 이 시간 안에 조회했으면 '연동됨' (가짜 서버와 같음)
    # 현재 상태
    "PRESENCE_ON_SEC": 5,     # 재실이 이만큼 이어져야 '침대에 있음'
    "PRESENCE_OFF_SEC": 20,   # 재실 없음이 이만큼 이어져야 '침대에 없음'
    "PRESENCE_FAST_OFF_SEC": 5,   # 표시용 빠른 나감: 빠른 재실 신호가 이만큼 없으면 /status 의 display_state 만 먼저 'AWAY' (state·세션·이벤트는 그대로)
    # 빠른 재실 (ADR-0012): 설치 보정이 있을 때만. 잠든 것 같지 않으면 state 자체를 이 시간으로 바꿈 (SmartThings·이벤트도 같이 빨라짐)
    "QUICK_ON_SEC": 1,        # 빠른 재실이 이만큼 이어지면 '침대에 있음'
    "QUICK_OFF_SEC": 1,       # 빠른 재실 없음이 이만큼 이어지면 '침대에 없음'. 확인 시간은 추적기가 이미 둠 (iwr_phase.QUICK_OFF_HOLD 8초)
                              # (잠든 것 같을 때는 위의 PRESENCE_OFF_SEC 길 그대로)
    "PRESENCE_LOG_DAYS": 14,  # 재실 기록 파일(--presence-log)을 이만큼 보관
    "ONSET_MIN": 10,          # 잠 판단이 이만큼 이어지면 입면 확정 (설계 범위 10~20분, 실험 후 결정)
    "FAST_WAKE_SEC": 5,       # 빠른 길: 큰 움직임이 이만큼 이어지면 바로 깸
    "SENSOR_GAP_SEC": 3,      # 프레임이 이만큼 없으면 판단 불가
    "NEW_NIGHT_HOURS": 3,     # 이만큼 침대를 비웠다가 들어오면 새 밤 (보정을 처음부터)
    "BIG_MOVE_RATIO": 5.0,    # 평소 1초 움직임의 몇 배면 '크게 움직임' (학습과 같은 값)
    # 세션 (설계서 6장 '설정값 3개' 중 실험 전 제안값)
    "SESSION_AWAY_END_MIN": 20,   # 침대를 이만큼 비우면 세션 종료 (화장실 등 짧은 이탈은 이어짐)
    "NAP_HOURS": (10, 19),        # 입면 시각(현지)이 이 사이면 낮잠으로 표시
    # 알람 (설계서 7장)
    "ALARM_LATE_GRACE_MIN": 30,   # 최종 기상 시각이 이만큼 지난 뒤 켜졌으면 울리지 않음 (재시작 대비)
    # 코칭 (설계서 9장, 프로토타입 값)
    "VALID_DAY_MAX_NONE": 0.25,   # 판정 없음 비율이 이 이하인 날만 유효일 (20~30%, 실험 후 결정)
    "DEBT_MET_MIN": 30,
    "DEBT_STREAK_DAYS": 3,
    "DEBT_ADD_MIN": 30,
    # 시연용 /dev/* API (앱의 '테스트' 카드·sleepai 명령이 씀). 설계서상 실제 보드에는 없으므로 --dev 로만 켬
    "DEV_API": False,
    # 앱의 '연결 해제 + 네트워크 초기화'(POST /network/reset)가 보드의 저장된 Wi-Fi를 실제로 지울지.
    # 실제 센서 입력(iwr·mr60)일 때만 켠다. 가짜 밤·재생으로 개발 PC에서 돌릴 때 PC의 Wi-Fi를 지우지 않게
    "WIFI_RESET": False,
    "WIFI_RESET_DELAY_SEC": 2,       # 응답을 보낸 뒤 이만큼 기다렸다 지운다 (지우는 순간 연결이 끊기므로)
    # 저장
    "KEEP_DAYS": 90,
    # 설치 보정 (ADR-0011): 누운 상태 한 번만 잼. 빈 침대 값은 평소에 스스로 잼 (iwr_phase.FloorTracker)
    "CALIB_STEPS": [("lying", 90, "평소 자는 자리에 평소 자세로 누워, 끝날 때까지 가만히 있어 주세요")],
    "CALIB_SETTLE_SEC": 30,         # 눕는 동안의 큰 움직임은 버림 (단계의 앞 이만큼)
    "CALIB_MIN_SAMPLES": 40,        # 그 뒤 센서 값이 이만큼은 들어와야 함
    "CALIB_MIN_PEAK_RATIO": 4.0,    # 침대 칸 흔들림 / 전체 칸 중앙값이 이 이상이어야 '사람이 누워 있음' (실측: 누움 11~36, 침대 밖 1.6)
    "CALIB_MIN_BREATH_RATIO": 0.8,  # 호흡이 확인된 초의 비율
    "CALIB_FLOOR_CHECK_SEC": 60,    # 평소에 이 간격으로 빈 침대 값을 다시 보고, 바뀌면 저장
}
TZ = ZoneInfo(CFG["TIMEZONE"])
# 수면 설정 (ADR-0010 형식·기본값).
# goal_minutes: 수면 목표 하나. 기록·코칭은 이 값과 비교한다.
# schedules: 요일별 일정. days는 일어나는 날 기준(0=일 … 6=토), 한 요일은 일정 하나에만.
#   일정마다 취침 시각·기상 구간·알람. 알람은 그날 계획 수면(취침 → 이른 기상)을 채우면 구간 안에서 깨운다.
#   어느 일정에도 없는 요일은 알람 없이 기록만 한다.
DEFAULT_SETTINGS = {
    "goal_minutes": 420,
    "schedules": [
        {"id": "weekday", "days": [1, 2, 3, 4, 5], "bed_time": "23:30",
         "wake_earliest": "06:30", "wake_latest": "07:00", "alarm_enabled": True},
        {"id": "sat", "days": [6], "bed_time": "00:30",
         "wake_earliest": "08:30", "wake_latest": "09:30", "alarm_enabled": False},
    ],
}
EPOCH = 30


def iso(t):
    """초(유닉스 시각) → API 시각 문자열 (UTC, 가짜 서버와 같은 형식)"""
    if t is None:
        return None
    return datetime.fromtimestamp(t, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_iso(s):
    return datetime.strptime(s, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc).timestamp()


def local(t):
    return datetime.fromtimestamp(t, TZ)


def time_synced():
    """파이: NTP 동기 여부 / 그 밖: 연도로 대략 판단"""
    try:
        out = subprocess.run(["timedatectl", "show", "-p", "NTPSynchronized", "--value"],
                             capture_output=True, text=True, timeout=2).stdout.strip()
        if out in ("yes", "no"):
            return out == "yes"
    except Exception:
        pass
    return datetime.now().year >= 2025


def board_model():
    try:
        with open("/proc/device-tree/model") as f:
            return f.read().strip("\x00\n ")
    except OSError:
        return f"{os.name} ({HOST})"


class ApiError(Exception):
    """앱이 detail 문구를 그대로 보여 준다 (가짜 서버의 HTTPException과 같은 모양)"""

    def __init__(self, code, detail):
        super().__init__(detail)
        self.code, self.detail = code, detail


# ====================================================================== 2. 저장 (SQLite)
class Store:
    VERSION = 2
    SCHEMA = """
    CREATE TABLE IF NOT EXISTS setting (key TEXT PRIMARY KEY, value TEXT);
    CREATE TABLE IF NOT EXISTS token (hash TEXT PRIMARY KEY, client TEXT, created TEXT, revoked TEXT);
    CREATE TABLE IF NOT EXISTS session (
        id TEXT PRIMARY KEY, bed_in_at TEXT, sleep_onset_at TEXT, end_at TEXT, end_reason TEXT,
        goal_minutes INTEGER, alarm TEXT, open INTEGER);
    CREATE TABLE IF NOT EXISTS epoch (
        id INTEGER PRIMARY KEY AUTOINCREMENT, session_id TEXT, t TEXT, label TEXT, p_sleep REAL, model TEXT);
    CREATE INDEX IF NOT EXISTS epoch_s ON epoch(session_id, t);
    CREATE TABLE IF NOT EXISTS event (
        seq INTEGER PRIMARY KEY AUTOINCREMENT, at TEXT, type TEXT, payload TEXT);
    CREATE TABLE IF NOT EXISTS alarm_schedule (
        id TEXT PRIMARY KEY, earliest TEXT, latest TEXT, status TEXT, fired_at TEXT, reason TEXT);   -- id = 최종 기상 시각
    CREATE TABLE IF NOT EXISTS calibration (
        id TEXT PRIMARY KEY, completed_at TEXT, status TEXT, install TEXT, result TEXT, active INTEGER);
    """

    def __init__(self, path):
        if os.path.exists(path):                        # 예전 형식 DB는 지우지 않고 이름만 바꿔 둠
            old = sqlite3.connect(path)
            ver = old.execute("PRAGMA user_version").fetchone()[0]
            has_tables = old.execute("SELECT COUNT(*) FROM sqlite_master WHERE type='table'").fetchone()[0]
            old.close()
            if has_tables and ver != self.VERSION:
                backup = f"{path}.old-{int(time.time())}"
                os.replace(path, backup)
                for ext in ("-wal", "-shm"):
                    if os.path.exists(path + ext):
                        os.replace(path + ext, backup + ext)
                print(f"예전 형식 DB → {backup} 로 옮기고 새로 만듦")
        self.lock = threading.RLock()
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA journal_mode=WAL")      # 쓰는 중에도 읽기 가능, 전원 대비
        self.db.executescript(self.SCHEMA)
        self.db.execute(f"PRAGMA user_version={self.VERSION}")
        self.db.commit()

    def q(self, sql, args=(), one=False):
        with self.lock:
            cur = self.db.execute(sql, args)
            self.db.commit()
            rows = [dict(r) for r in cur.fetchall()]
            return (rows[0] if rows else None) if one else rows

    def tx(self, statements):
        """여러 쓰기를 한 트랜잭션으로 (알람: 일정 상태 + 이벤트를 함께, 설계서 7.1)"""
        with self.lock:
            with self.db:
                return [self.db.execute(sql, args).lastrowid for sql, args in statements]

    def add_event(self, t, kind, payload=None):
        return self.tx([event_sql(t, kind, payload)])[0]

    # ---- 설정
    def settings(self):
        row = self.q("SELECT value FROM setting WHERE key = 'user'", one=True)
        s = json.loads(row["value"]) if row else {}
        if "schedules" not in s and "wake_latest" in s:          # 예전 형식(일정 하나, 매일) → 매일 일정 하나로
            plan = s.get("goal_minutes", DEFAULT_SETTINGS["goal_minutes"])
            bed = (datetime(2000, 1, 2, *map(int, s["wake_earliest"].split(":"))) - timedelta(minutes=plan)).strftime("%H:%M")
            s = {"goal_minutes": plan,
                 "schedules": [{"id": "everyday", "days": list(range(7)), "bed_time": bed,
                                "wake_earliest": s["wake_earliest"], "wake_latest": s["wake_latest"],
                                "alarm_enabled": bool(s.get("alarm_enabled", True))}]}
        return {"goal_minutes": s.get("goal_minutes", DEFAULT_SETTINGS["goal_minutes"]),
                "schedules": s.get("schedules", [dict(x) for x in DEFAULT_SETTINGS["schedules"]])}

    def save_settings(self, s):
        self.q("INSERT OR REPLACE INTO setting (key, value) VALUES ('user', ?)", (json.dumps(s),))

    def cleanup(self, now):
        cut = iso(now - CFG["KEEP_DAYS"] * 86400)
        old = [r["id"] for r in self.q("SELECT id FROM session WHERE open = 0 AND end_at < ?", (cut,))]
        for sid in old:
            self.q("DELETE FROM epoch WHERE session_id = ?", (sid,))
            self.q("DELETE FROM session WHERE id = ?", (sid,))
        self.q("DELETE FROM event WHERE at < ?", (cut,))
        self.q("DELETE FROM alarm_schedule WHERE latest < ? AND status != 'pending'", (cut,))


def event_sql(t, kind, payload=None):
    return ("INSERT INTO event (at, type, payload) VALUES (?,?,?)",
            (iso(t), kind, json.dumps(payload or {}, ensure_ascii=False)))


class PresenceLog:
    """매초의 재실 값을 하루 한 파일(CSV)로 적음. 빠른 재실(ADR-0012)의 기준과 시간을 실제 밤 기록으로 다듬기 위한 것.
    1분마다 모아서 쓰고, PRESENCE_LOG_DAYS 가 지난 파일은 지움. 쓰기에 실패해도 서버는 계속 돎"""
    COLS = "t,state,shown,score,quick_score,ratio,present,present_fast,present_quick,sleepy,p_sleep"

    def __init__(self, folder):
        self.folder, self.buf, self.failed = folder, [], False
        self.dyn, self.bins = [], []                # 칸별 흔들림: 1분 중앙값을 bins_날짜.csv 에 (밤에 호흡이 어느 칸에서 잡히는지 보려고)
        os.makedirs(folder, exist_ok=True)

    @staticmethod
    def _f(x):
        if x is None:
            return ""
        return str(int(x)) if isinstance(x, (bool, np.bool_)) else f"{x:.4g}"

    def add(self, t, board, tracker):
        sm = board.state
        self.buf.append((t, ",".join([iso(t), sm.state, sm.shown, self._f(tracker.score), self._f(tracker.quick_score),
                                      self._f(tracker.ratio), self._f(tracker.present), self._f(tracker.present_fast),
                                      self._f(tracker.present_quick), self._f(sm.sleepy), self._f(board.last_p)])))
        if tracker.dyn is not None:
            self.dyn.append(np.asarray(tracker.dyn, dtype=float))
        if len(self.buf) >= 60:
            if self.dyn and len({d.shape for d in self.dyn}) == 1:
                med = np.median(self.dyn, axis=0)
                zone = tracker.profile.zone if tracker.profile is not None else ("", "")
                self.bins.append((t, ",".join([iso(t), sm.state, self._f(sm.sleepy), str(zone[0]), str(zone[1])]
                                              + [f"{v:.3g}" for v in med])))
            self.dyn = []
            self.flush()

    def flush(self):
        rows, self.buf = self.buf, []
        bins, self.bins = self.bins, []
        try:
            for kind, items in (("presence", rows), ("bins", bins)):
                by_day = {}
                for t, line in items:
                    by_day.setdefault(datetime.fromtimestamp(t, TZ).strftime("%Y%m%d"), []).append(line)
                for day, lines in by_day.items():
                    path = os.path.join(self.folder, f"{kind}_{day}.csv")
                    new = not os.path.exists(path)
                    head = self.COLS if kind == "presence" else "t,state,sleepy,zone_from,zone_to," + ",".join(
                        f"b{i}" for i in range(lines[0].count(",") - 4))
                    with open(path, "a", encoding="utf-8") as f:
                        f.write((head + "\n" if new else "") + "\n".join(lines) + "\n")
                    if new:
                        old = sorted(glob.glob(os.path.join(self.folder, f"{kind}_*.csv")))[:-CFG["PRESENCE_LOG_DAYS"]]
                        for o in old:
                            os.remove(o)
        except OSError as e:
            if not self.failed:
                print(f"재실 기록을 쓰지 못함 (서버는 계속 돎): {e}")
            self.failed = True


# ====================================================================== 3. 설치 보정
class Calibration:
    """설치 보정 (ADR-0011). 누운 상태를 한 번 재서 침대 칸과 누운 값을 정하고, 빈 침대 값은 평소에 스스로 잰다.
    통과한 보정만 저장하고, 실패·취소하면 이전 보정을 그대로 둔다.
    센서 값(칸별 흔들림)이 없는 입력(가짜 밤·재생)에서는 재실 여부만 보고 통과시키며 재실 기준은 만들지 않는다."""

    def __init__(self, store, on_profile=None):
        self.store = store
        self.on_profile = on_profile    # 보정이 통과해 재실 기준이 생기면 부름 (보드가 추적기에 적용)
        self.status = "idle"            # idle / running / passed / failed / cancelled
        self.reason = None
        self.step = 0
        self.elapsed = 0
        self.install = None
        self.result = None

    def start(self, install):
        self.status, self.reason, self.install, self.result = "running", None, install, None
        self.step, self.elapsed = 0, 0
        self.data = {"present": [], "dyn": [], "breath": []}

    def cancel(self):
        if self.status == "running":
            self.status = "cancelled"

    def active_row(self):
        return self.store.q("SELECT id, completed_at, result FROM calibration WHERE active = 1 "
                            "ORDER BY completed_at DESC LIMIT 1", one=True)

    def active_profile(self):
        row = self.active_row()
        return {"id": row["id"], "completed_at": row["completed_at"]} if row else None

    def active_presence(self):
        """저장된 보정의 재실 기준 (iwr_phase.PresenceProfile). 없거나 예전 형식이면 None"""
        row = self.active_row()
        try:
            d = json.loads(row["result"])["profile"] if row else None
        except (KeyError, TypeError, ValueError):
            d = None
        if not d:
            return None
        from iwr_phase import PresenceProfile
        return PresenceProfile.from_dict(d)

    def save_presence(self, profile):
        """평소에 빈 침대 값이 바뀌었거나 밤에 침대 칸을 다듬었을 때 저장된 보정을 고침"""
        row = self.active_row()
        if not row:
            return
        res = json.loads(row["result"])
        res["profile"] = profile.to_dict()
        self.store.tx([("UPDATE calibration SET result = ? WHERE id = ?", (json.dumps(res, ensure_ascii=False), row["id"]))])

    def view(self):
        """앱 types.ts Calibration 형식"""
        steps = CFG["CALIB_STEPS"]
        total = sum(sec for _, sec, _ in steps)
        done = sum(sec for _, sec, _ in steps[:self.step]) + self.elapsed
        out = {"status": self.status, "active_profile": self.active_profile(),
               "steps": [{"key": k, "guide": g} for k, _, g in steps],
               "step_index": self.step if self.status == "running" else None,
               "progress": 1.0 if self.status == "passed" else
                           (round(done / total, 3) if self.status == "running" else 0.0),
               "seconds_left": max(total - done, 0) if self.status == "running" else None}
        if self.reason:
            out["reason"] = self.reason     # 실패 이유
        if self.status == "passed" and self.result:
            prof = self.result.get("profile")
            out["result"] = {"distance_m": self.result.get("distance_m"),          # 누운 사람을 본 거리 (사용자가 맞는지 확인)
                             "stage": prof["stage"] if prof else None}
        return out

    def on_second(self, t, present, sensor=None):
        """sensor: IWR 입력일 때 {"dyn": 칸별 흔들림, "breath": 호흡이 보였는지, "floor": 평소 칸별 최저}"""
        if self.status != "running":
            return
        self.elapsed += 1
        if self.elapsed > CFG["CALIB_SETTLE_SEC"]:
            self.data["present"].append(present)
            if sensor and sensor.get("dyn") is not None:
                self.data["dyn"].append(np.array(sensor["dyn"], dtype=float))
                self.data["breath"].append(bool(sensor.get("breath")))
        if self.elapsed < CFG["CALIB_STEPS"][self.step][1]:
            return
        ok, result, profile = self._finish(sensor)
        self.result = result
        if not ok:
            self.status, self.reason = "failed", result["reason"]
            return
        self.status = "passed"
        self.store.tx([("UPDATE calibration SET active = 0", ()),
                       ("INSERT INTO calibration (id, completed_at, status, install, result, active) "
                        "VALUES (?,?,?,?,?,1)", (f"cal-{int(t)}", iso(t), "passed", json.dumps(self.install),
                                                 json.dumps(result, ensure_ascii=False)))])
        if self.on_profile:
            self.on_profile(profile)

    def _finish(self, sensor):
        if not self.data["dyn"]:                                    # 칸별 흔들림이 없는 입력: 재실 여부만 확인
            pres = [p for p in self.data["present"] if p is not None]
            ratio = sum(pres) / len(pres) if pres else 0
            ok = ratio >= 0.9
            return ok, {"mode": "simple", "present_ratio": round(ratio, 2),
                        "reason": None if ok else "사람이 감지되지 않았어요. 평소 자는 자리에 누워 다시 시도해 주세요"}, None
        from iwr_phase import RANGE_STEP, PresenceProfile
        if len(self.data["dyn"]) < CFG["CALIB_MIN_SAMPLES"]:
            return False, {"mode": "zone", "reason": "센서 값이 자주 끊겼어요. 센서 연결을 확인한 뒤 다시 시도해 주세요"}, None
        D = np.array(self.data["dyn"])
        profile, peak, med = PresenceProfile.from_lying(D)
        peak_ratio = float(med[peak] / np.median(med)) if np.median(med) > 0 else 0.0
        breath = sum(self.data["breath"]) / len(self.data["breath"])
        info = {"mode": "zone", "distance_m": round(peak * RANGE_STEP, 2), "peak_ratio": round(peak_ratio, 1),
                "breath_ratio": round(breath, 2), "samples": len(D), "reason": None}
        if peak_ratio < CFG["CALIB_MIN_PEAK_RATIO"]:
            info["reason"] = "누운 사람이 잘 감지되지 않았어요. 센서가 몸통을 향하는지, 너무 멀지 않은지 확인해 주세요"
        elif breath < CFG["CALIB_MIN_BREATH_RATIO"]:
            info["reason"] = "호흡이 충분히 측정되지 않았어요. 가만히 누워 다시 시도해 주세요 (이불·장애물, 주변의 움직이는 물건 확인)"
        if info["reason"]:
            return False, info, None
        profile.update_floor(sensor.get("floor") if sensor else None)     # 눕기 전에 이미 본 빈 침대 값이 있으면 바로 씀
        info["profile"] = profile.to_dict()
        return True, info, profile


# ====================================================================== 4. 세션 · 알람 · 코칭
class Sessions:
    """설계서 6장. 침대에 들어오면 세션을 열고, 입면을 확정하고, 오래 비우거나 사용자가 끝내면 닫는다.
    입면이 확정되지 않은 세션은 저장하지 않는다. 시간은 30초 판정의 시작·끝 시각 차이로 더하고,
    30초보다 긴 빈틈은 '판정 없음'으로 센다."""

    def __init__(self, store):
        self.store = store
        row = store.q("SELECT * FROM session WHERE open = 1 ORDER BY bed_in_at DESC LIMIT 1", one=True)
        self.open = row                     # 재시작해도 열린 세션을 이어 감
        self.away_since = None
        self.last_end = None

    # ---- 열고 닫기
    def start(self, t):
        if self.open:
            return
        sid = local(t).strftime("s%Y%m%d-%H%M%S")
        goal = self.store.settings()["goal_minutes"]
        self.store.q("INSERT INTO session (id, bed_in_at, goal_minutes, open) VALUES (?,?,?,1)", (sid, iso(t), goal))
        self.open = self.store.q("SELECT * FROM session WHERE id = ?", (sid,), one=True)

    def onset(self, onset_t):
        if self.open and not self.open["sleep_onset_at"]:
            self.store.q("UPDATE session SET sleep_onset_at = ? WHERE id = ?", (iso(onset_t), self.open["id"]))
            self.open["sleep_onset_at"] = iso(onset_t)

    def add_epoch(self, t_start, label, p_sleep, model):
        if self.open:
            self.store.q("INSERT INTO epoch (session_id, t, label, p_sleep, model) VALUES (?,?,?,?,?)",
                         (self.open["id"], iso(t_start), label,
                          None if p_sleep is None or np.isnan(p_sleep) else round(float(p_sleep), 4), model))

    def end(self, t_end, reason, now):
        """세션 닫기 → (session_end 이벤트 내용) 또는 None(입면 전이라 저장 안 함)"""
        if not self.open:
            return None
        sid = self.open["id"]
        self.last_end = t_end
        if not self.open["sleep_onset_at"]:
            self.store.tx([("DELETE FROM epoch WHERE session_id = ?", (sid,)),
                           ("DELETE FROM session WHERE id = ?", (sid,))])
            self.open = None
            return None
        self.store.tx([("DELETE FROM epoch WHERE session_id = ? AND t >= ?", (sid, iso(t_end))),
                       ("UPDATE session SET end_at = ?, end_reason = ?, open = 0 WHERE id = ?",
                        (iso(t_end), reason, sid))])
        self.open = None
        s = self.summary(sid)
        return {"reason": reason, "sleep_minutes": s["sleep_minutes"], "session_id": sid}

    # ---- 집계
    def _epochs(self, sid):
        return self.store.q("SELECT t, label, p_sleep FROM epoch WHERE session_id = ? ORDER BY t", (sid,))

    def summary(self, sid, now=None, with_epochs=False):
        """앱 types.ts SessionSummary / SessionDetail 형식"""
        s = self.store.q("SELECT * FROM session WHERE id = ?", (sid,), one=True)
        if not s:
            return None
        eps = self._epochs(sid)
        onset = parse_iso(s["sleep_onset_at"]) if s["sleep_onset_at"] else None
        end = parse_iso(s["end_at"]) if s["end_at"] else (now or time.time())
        mins = {"sleep": 0.0, "wake": 0.0, "away": 0.0}
        runs = []                                      # 입면 뒤 (라벨, 시작, 끝)
        last_sleep_end = None
        for e in eps:
            a = parse_iso(e["t"])
            b = min(a + EPOCH, end)
            if onset is None or b <= onset:
                continue
            a = max(a, onset)
            mins[e["label"]] += (b - a) / 60
            if e["label"] == "sleep":
                last_sleep_end = b
            if runs and runs[-1][0] == e["label"] and a - runs[-1][2] <= 1:
                runs[-1][2] = b
            else:
                runs.append([e["label"], a, b])
        span = (end - onset) / 60 if onset else 0.0
        none_min = max(0.0, span - sum(mins.values()))
        # 중간 각성: 입면 뒤 처음과 마지막 수면 사이의 깸·부재 묶음 (판정 없음은 세지 않음)
        sleep_idx = [i for i, r in enumerate(runs) if r[0] == "sleep"]
        mid = [r for r in runs[sleep_idx[0]:sleep_idx[-1]] if r[0] != "sleep"] if sleep_idx else []
        mid_count, prev = 0, None
        for r in mid:
            if prev is None or r[1] - prev > 1:
                mid_count += 1
            prev = r[2]
        on_h = local(onset).hour if onset else None
        alarm = json.loads(s["alarm"]) if s["alarm"] else None
        out = {
            "id": sid,
            "nap": bool(on_h is not None and CFG["NAP_HOURS"][0] <= on_h < CFG["NAP_HOURS"][1]),
            "date": local(end).date().isoformat(),          # 끝난 날짜(현지)에 귀속
            "bed_in_at": s["bed_in_at"],
            "sleep_onset_at": s["sleep_onset_at"],
            "wake_at": iso(last_sleep_end) if last_sleep_end else None,
            "end_at": s["end_at"],
            "end_reason": s["end_reason"],
            "goal_minutes": s["goal_minutes"],
            "sleep_minutes": round(mins["sleep"]),
            "wake_minutes": round(mins["wake"]),
            "away_minutes": round(mins["away"]),
            "none_minutes": round(none_min),
            "none_ratio": round(none_min / span, 3) if span else 0,
            "mid_wake_count": mid_count,
            "mid_wake_minutes": round(sum(r[2] - r[1] for r in mid) / 60),
            "alarm": alarm,
        }
        if with_epochs:
            out["epochs"] = self._fill_gaps(eps, parse_iso(s["bed_in_at"]), end)
        return out

    @staticmethod
    def _fill_gaps(eps, start, end):
        """저장하지 않은 '판정 없음' 구간을 30초 칸으로 채워서 내려 줌 (설계서 4장 SessionDetail [확인 필요]의 'API가 만들어 주기' 안)"""
        out, cur = [], start
        for e in eps:
            a = parse_iso(e["t"])
            if a >= end:
                break
            while a - cur >= EPOCH:
                out.append({"t": iso(cur), "label": "none", "sleep_probability": None})
                cur += EPOCH
            out.append({"t": e["t"], "label": e["label"], "sleep_probability": e["p_sleep"]})
            cur = a + EPOCH
        while end - cur >= EPOCH:
            out.append({"t": iso(cur), "label": "none", "sleep_probability": None})
            cur += EPOCH
        return out

    def accumulated(self, now):
        if not self.open or not self.open["sleep_onset_at"]:
            return 0
        return self.summary(self.open["id"], now)["sleep_minutes"]

    def days(self, n, now, include_today=True):
        """앱 types.ts DaySummary 목록 (오래된 날 → 최근)"""
        today = local(now).date()
        last = today if include_today else today - timedelta(days=1)
        first = last - timedelta(days=n - 1)
        lo = iso(datetime.combine(first, datetime.min.time(), TZ).timestamp())
        rows = self.store.q("SELECT id FROM session WHERE open = 0 AND end_at >= ? ORDER BY bed_in_at", (lo,))
        sums = [self.summary(r["id"]) for r in rows]
        goal = self.store.settings()["goal_minutes"]
        out = []
        for i in range(n):
            d = (first + timedelta(days=i)).isoformat()
            ss = [s for s in sums if s["date"] == d]
            out.append({
                "date": d,
                "total_sleep_minutes": sum(s["sleep_minutes"] for s in ss) if ss else None,   # 기록 없는 날은 null
                "nap_minutes": sum(s["sleep_minutes"] for s in ss if s["nap"]),
                "goal_minutes": ss[0]["goal_minutes"] if ss else goal,
                "sessions": ss,
            })
        return out

    def sleep_debt(self, now):
        """설계서 9장. 최근 7개 완료 일자(오늘 제외) 중 유효일의 부족분 합"""
        days = self.days(7, now, include_today=False)
        settings = self.store.settings()
        valid = []
        for d in days:
            if d["total_sleep_minutes"] is None:
                continue
            span = sum(s["sleep_minutes"] + s["wake_minutes"] + s["away_minutes"] + s["none_minutes"] for s in d["sessions"])
            none = sum(s["none_minutes"] for s in d["sessions"])
            if span and none / span <= CFG["VALID_DAY_MAX_NONE"]:
                valid.append(d)
        base = {"period": {"from": days[0]["date"], "to": days[-1]["date"]},
                "valid_days": len(valid), "total_days": len(days)}
        if len(valid) < 3:
            return dict(base, status="insufficient", debt_minutes=None, evidence_dates=[], suggestion=None)
        short = [(d["date"], max(0, d["goal_minutes"] - d["total_sleep_minutes"])) for d in valid]
        debt = sum(m for _, m in short)
        valid_dates = {d["date"] for d in valid}
        streak = []
        for d in reversed(days):                       # 최근 날부터 목표 미달이 이어진 날
            if d["date"] in valid_dates and d["total_sleep_minutes"] < d["goal_minutes"]:
                streak.append(d["date"])
            else:
                break
        streak.reverse()
        if debt <= CFG["DEBT_MET_MIN"]:
            return dict(base, status="met", debt_minutes=debt, evidence_dates=[], suggestion=None)
        if len(streak) >= CFG["DEBT_STREAK_DAYS"]:
            new_goal = min(720, settings["goal_minutes"] + CFG["DEBT_ADD_MIN"])
            # 권하는 취침 시각: 오늘 밤 일정(없으면 첫 일정, 그것도 없으면 07:00 기상)의 이른 기상 기준 (가짜 서버와 같음)
            base_sch = (schedule_for(settings, wake_day(settings, now))
                        or (settings["schedules"][0] if settings["schedules"] else {"wake_earliest": "07:00"}))
            eh, em = map(int, base_sch["wake_earliest"].split(":"))
            bedtime = (datetime(2000, 1, 2, eh, em) - timedelta(minutes=new_goal)).strftime("%H:%M")
            return dict(base, status="persistent", debt_minutes=debt, evidence_dates=streak,
                        suggestion={"add_minutes": CFG["DEBT_ADD_MIN"], "new_goal_minutes": new_goal,
                                    "recommended_bedtime": bedtime})
        return dict(base, status="temporary", debt_minutes=debt,
                    evidence_dates=[d for d, m in short if m > 0], suggestion=None)


def planned_minutes(sch):
    """일정의 계획 수면: 취침 → 가장 이른 기상 (분)"""
    def m(hhmm):
        h, mm = map(int, hhmm.split(":"))
        return h * 60 + mm
    return (m(sch["wake_earliest"]) - m(sch["bed_time"])) % 1440


def _dow(d):
    """0=일 … 6=토 (앱의 Date.getDay와 같은 번호)"""
    return (d.weekday() + 1) % 7


def schedule_for(settings, d):
    """d(현지 날짜)에 일어나는 날의 일정. 없으면 None"""
    return next((x for x in settings["schedules"] if _dow(d) in x["days"]), None)


def _at(d, hhmm):
    """현지 날짜 d의 HH:MM → 초(유닉스 시각)"""
    h, m = map(int, hhmm.split(":"))
    return (datetime.combine(d, datetime.min.time(), TZ) + timedelta(hours=h, minutes=m)).timestamp()


def wake_day(settings, t):
    """t에 잠들면 일어나는 날. 오늘 일정의 최종 기상 전이면 오늘,
    오늘 일정이 없으면 정오 전까지는 오늘, 그 밖에는 내일 (가짜 서버와 같은 규칙)"""
    today = local(t).date()
    sch = schedule_for(settings, today)
    cutoff = _at(today, sch["wake_latest"] if sch else "12:00")
    return today if t < cutoff else today + timedelta(days=1)


def tonight(settings, t):
    """t에 자는(잘) 밤의 일정 (앱 types.ts Tonight). 일정이 없는 날은 None"""
    d = wake_day(settings, t)
    sch = schedule_for(settings, d)
    if not sch:
        return None
    plan = planned_minutes(sch)
    return {"date": d.isoformat(), "schedule_id": sch["id"],
            "bed_time": iso(_at(d, sch["wake_earliest"]) - plan * 60), "planned_minutes": plan,
            "wake_earliest": iso(_at(d, sch["wake_earliest"])), "wake_latest": iso(_at(d, sch["wake_latest"])),
            "alarm_enabled": sch["alarm_enabled"]}


def alarm_window(settings, now):
    """알람이 켜진 일정 중 다음 기상 구간 (최종 기상 + 유예가 아직 안 지난 가장 가까운 날).
    (일정 키, 가장 이른, 최종, 일정) 또는 None. 일정 키 = 최종 기상 시각 → 설정을 바꿔 구간이 달라지면 새 일정으로 봄"""
    grace = CFG["ALARM_LATE_GRACE_MIN"] * 60
    today = local(now).date()
    for i in range(8):
        d = today + timedelta(days=i)
        sch = schedule_for(settings, d)
        if sch and sch["alarm_enabled"]:
            latest = _at(d, sch["wake_latest"])
            if latest + grace > now:
                return iso(latest), _at(d, sch["wake_earliest"]), latest, sch
    return None


# ====================================================================== 5. 입력
# 모든 입력은 1초마다 (위상값들, 재실, 거리, 호흡 측정됨, 센서 정상, 대본상 잠) 을 내보냄
class SerialSource:
    """예전 MR60 센서 (mr60_reader.py는 ar/ 폴더로 옮김)"""

    def __init__(self, port="/dev/serial0", baud=115200):
        import serial
        from ar.mr60_reader import FrameParser, decode
        self.ser = serial.Serial(port, baud, timeout=0.1)
        self.parser, self.decode = FrameParser(), decode
        self.sfreq = None                     # 처음 몇 초 동안 위상 프레임 수로 확인
        self.last_rx = time.time()

    def seconds(self):
        present = distance = breath = None
        while True:
            t_end = time.time() + 1
            phase = []
            while time.time() < t_end:
                for b in self.ser.read(256):
                    for ftype, payload in self.parser.feed(b):
                        v = self.decode(ftype, payload)
                        self.last_rx = time.time()
                        if "phase_total" in v:
                            phase.append(v["phase_total"])
                        if "present" in v:
                            present = v["present"]
                        if "distance" in v:
                            distance = v["distance"]
                        if "breath_rate" in v:
                            breath = v["breath_rate"] is not None
            ok = time.time() - self.last_rx < CFG["SENSOR_GAP_SEC"]
            yield phase, present, distance, breath, ok, None


class IWRFileSource:
    """IWR 녹화 파일(팀원 CSV 형식)을 1초씩 흘려보냄 → 실시간과 같은 IWRTracker를 거침"""

    def __init__(self, path):
        from iwr_phase import IWRTracker, load_csv
        self.z, self.sfreq = load_csv(path)
        self.tracker = IWRTracker(self.sfreq)

    def seconds(self):
        n = int(round(self.sfreq))
        for i in range(0, len(self.z) - n + 1, n):
            phase, present, distance, breath_ok = self.tracker.push_second(self.z[i:i + n])
            yield phase, present, distance, breath_ok, True, None


class IWRSource:
    """IWR 센서에서 바로 읽기. iwr_reader.py가 1초마다 (프레임 수, 128, 8) 복소수를 주면 됨"""

    def __init__(self, cli=None, data=None, cfg="iwr_sleep_20hz.cfg"):
        from iwr_phase import IWRTracker
        from iwr_reader import IWRReader
        self.reader = IWRReader(cli, data, cfg)
        if self.reader.errors:
            print(f"주의: 설정 중 {len(self.reader.errors)}줄이 Done이 아니었어요 (python iwr_reader.py --test 로 확인)")
        self.sfreq = self.reader.sfreq
        self.tracker = IWRTracker(self.sfreq)

    def seconds(self):
        for frames, ok in self.reader.seconds():          # ok: 이번 1초에 프레임이 제대로 왔는지
            if not ok or len(frames) == 0:
                yield [], None, None, None, False, None
                continue
            phase, present, distance, breath_ok = self.tracker.push_second(frames)
            yield phase, present, distance, breath_ok, True, None


class ReplaySource:
    """replay_test.py --save 로 만든 파일 (공개 데이터 한 사람의 위상 한 줄)"""

    def __init__(self, path):
        z = np.load(path)
        self.phase, self.sfreq = z["phase"], float(z["sfreq"])
        self.truth = z["truth"] if "truth" in z else None

    def seconds(self):
        sec = int(self.sfreq)
        for i in range(0, len(self.phase) - sec + 1, sec):
            truth = None if self.truth is None else int(self.truth[i // int(30 * self.sfreq)])
            yield list(self.phase[i:i + sec]), True, 0.8, True, True, truth


class FakeSource:
    """가짜 밤 (앱 개발용). 대본: 부재 → 누움 → 잠 → 뒤척임 → 잠 → 화장실 → 잠 → 기상 → 이탈"""
    SCRIPT = [("away", 2), ("awake", 12), ("sleep", 40), ("toss", 0.15), ("sleep", 20),
              ("away", 3), ("awake", 4), ("sleep", 30), ("awake", 6), ("away", 5)]

    def __init__(self, sfreq=50.0, seed=0):
        self.sfreq = sfreq
        self.rng = random.Random(seed)

    def seconds(self):
        n = int(self.sfreq)
        t = 0.0
        for kind, minutes in self.SCRIPT:
            for _ in range(int(minutes * 60)):
                vals = []
                rate = 0.25 if kind == "sleep" else 0.28 + 0.03 * self.rng.uniform(-1, 1)
                big = kind == "toss" or (kind == "awake" and self.rng.random() < 0.15)
                for k in range(n):
                    x = t + k / self.sfreq
                    v = 0.0 if kind == "away" else 0.4 * math.sin(2 * math.pi * rate * x)
                    v += self.rng.gauss(0, 0.02) + (self.rng.gauss(0, 0.6) if big else 0)
                    vals.append(v)
                t += 1
                yield (vals, kind != "away", None if kind == "away" else 0.8,
                       kind != "away" and not big, True, int(kind == "sleep"))


# ====================================================================== 6. 보드
class Board:
    """1초마다 센서 값을 받아 현재 상태·30초 판정·세션·알람·보정을 진행"""

    def __init__(self, store, model_prefix, sfreq, scripted=False, transform=None):
        self.store, self.scripted = store, scripted
        self.engine = SleepEngine(model_prefix, sfreq=sfreq, transform=transform)
        self.act_scale = getattr(self.engine.transform, "scale", 1.0)   # 엔진이 변환된 신호를 쓰면 1초 움직임도 같은 크기로 맞춤 (IWR 위상으로 학습한 모델은 엔진이 변환을 끔)
        self.model_name = os.path.basename(model_prefix)
        self.state = StateMachine(self._on_state, CFG)
        self.calib = Calibration(store, on_profile=self._apply_profile)
        self.tracker = None                   # IWR 입력일 때의 IWRTracker (attach_tracker)
        self._floor_checked = 0
        self.zone_learner = None              # 밤마다 침대 칸 다듬기 (ADR-0013). 추적기가 있을 때만
        self.sessions = Sessions(store)
        self.settings = store.settings()
        self.lock = threading.RLock()
        self.now = time.time()                # 가상 시계 (재생·가짜 밤은 빨리 흐름)
        self.last_rx = None
        self.sensor_ok = True
        self.last_p = None
        self.acc = self.sessions.accumulated(self.now)
        self.big_seconds = []
        self.truth_buf = []
        self.away_acc = 0
        self.synced, self._synced_at = time_synced(), 0
        self.away_since = None
        self.dev_hold = False                 # /dev/state로 상태를 정하면 센서로 바꾸지 않음 (시연용)
        self.dev_synced = None                # /dev/flags로 시각 동기 표시를 강제

    # ---------------------------------------------- 설치 보정의 재실 기준 (ADR-0011)
    def attach_tracker(self, tracker):
        """IWR 입력의 추적기를 연결하고, 저장된 보정이 있으면 그 재실 기준을 적용"""
        self.tracker = tracker
        if tracker is not None:
            from iwr_phase import ZoneLearner
            self.zone_learner = ZoneLearner()
            tracker.set_profile(self.calib.active_presence())

    def _apply_profile(self, profile):
        if self.tracker is not None:
            self.tracker.set_profile(profile)

    def _calib_sensor(self):
        tr = self.tracker
        if tr is None or tr.dyn is None:
            return None
        from iwr_phase import BREATH_REG_MIN
        return {"dyn": tr.dyn, "breath": tr.reg is not None and tr.reg >= BREATH_REG_MIN, "floor": tr.floor.bins()}

    def _check_floor(self, t):
        """평소에 본 빈 침대 값으로 재실 기준을 다듬고, 바뀌면 저장"""
        tr = self.tracker
        if tr is None or tr.profile is None or t - self._floor_checked < CFG["CALIB_FLOOR_CHECK_SEC"]:
            return
        self._floor_checked = t
        if tr.profile.update_floor(tr.floor.bins(), tr.floor.full_day):
            self.calib.save_presence(tr.profile)

    def _learn_zone(self, t, present):
        """수면 중의 칸별 흔들림을 모았다가, 침대를 나가면 그 밤의 자리로 침대 칸을 조금 옮김 (ADR-0013)"""
        tr, zl = self.tracker, self.zone_learner
        if tr is None or zl is None or tr.profile is None or tr.dyn is None:
            return
        st = self.state.state
        if st == "ASLEEP":
            if present:
                zl.push(tr.dyn)
        elif st == "AWAY" and (zl.minutes or zl.sec):
            from iwr_phase import ZONE_LEARN_MIN_MIN
            if zl.minutes >= ZONE_LEARN_MIN_MIN and tr.profile.learn_night(zl.matrix(), iso(t)):
                tr.low_run = tr.fast_low_run = tr.quick_low_run = 0
                self._floor_checked = 0                     # 칸이 바뀌었으면 빈 침대 값을 바로 다시 구함
                self._check_floor(t)
                self.calib.save_presence(tr.profile)
                print(f"밤에 본 침대 칸: {tr.profile.night} → 지금 침대 칸 {list(tr.profile.zone)}")
            zl.reset()

    # ---------------------------------------------- 상태 바뀜 → 세션·이벤트
    def _on_state(self, kind, t, data):
        old, new = data["from"], data["to"]
        # by: "quick" = 빠른 재실로 바뀜 (ADR-0012). 느린 길로 바뀐 것에는 이 칸이 없음
        stmts = [event_sql(t, "state_changed", {"from": old, "to": new, **({"by": data["by"]} if data.get("by") else {})})]
        if new == "IN_BED_AWAKE" and old in ("AWAY", "SENSOR_ERROR") and not self.sessions.open:
            last = self.sessions.last_end
            if last is None or t - last > CFG["NEW_NIGHT_HOURS"] * 3600:
                self.engine.reset()                     # 새 밤 → '평소 대비' 보정을 처음부터
            self.sessions.start(t)
        if kind == "SLEEP_ONSET" or (new == "ASLEEP" and "onset_time" in data):
            onset_t = data.get("onset_time", t)
            if not self.sessions.open:                  # '지금 수면 종료' 뒤 다시 잠든 경우
                self.sessions.start(onset_t)
            if not self.sessions.open["sleep_onset_at"]:    # 입면 확정은 세션마다 한 번 (중간에 깼다 다시 잠들면 state_changed만)
                self.sessions.onset(onset_t)
                stmts.append(event_sql(t, "sleep_onset", {"onset_at": iso(onset_t),
                                                          "session_id": self.sessions.open["id"]}))
            self.acc = self.sessions.accumulated(t)
        if old == "ASLEEP" and new in ("IN_BED_AWAKE", "AWAY"):
            stmts.append(event_sql(t, "wake", {"reason": data.get("reason")}))
        self.away_since = t if new == "AWAY" else None
        self.store.tx(stmts)

    def _end_session(self, t_end, reason, now):
        payload = self.sessions.end(t_end, reason, now)
        self.acc = 0
        if payload:
            self.store.add_event(now, "session_end", payload)
        return payload

    # ---------------------------------------------- 1초마다
    def second(self, t, phase, present, distance, breath_ok, sensor_ok, truth=None, present_fast=None, present_quick=None):
        with self.lock:
            self.now = t
            self.sensor_ok = sensor_ok
            if sensor_ok:
                self.last_rx = t
            arr = np.asarray(phase, dtype=float)
            act = float(np.nanmean(np.abs(np.diff(arr)))) if len(arr) > 1 else None
            ref = self.engine.move_ref()
            big = bool(act is not None and ref and act * self.act_scale > ref * CFG["BIG_MOVE_RATIO"])
            self.big_seconds = (self.big_seconds + [int(big)])[-60:]
            if not self.dev_hold:
                self.state.on_second(t, present, big, sensor_ok, present_fast, present_quick)
            self.calib.on_second(t, present if sensor_ok else None, self._calib_sensor() if sensor_ok else None)
            if sensor_ok:
                self._check_floor(t)
                self._learn_zone(t, present)

            if truth is not None:
                self.truth_buf = (self.truth_buf + [truth])[-60:]
            if sensor_ok and present is not False:
                for r in self.engine.feed(phase):
                    asleep = r.asleep
                    if self.scripted and self.truth_buf:     # 가짜 밤: 대본대로 판단 (모델 대신)
                        asleep = int(sum(self.truth_buf[-30:]) * 2 > len(self.truth_buf[-30:]))
                    t_start = t + 1 - EPOCH
                    if not self.dev_hold:
                        self.state.on_epoch(t_start, asleep, None if self.scripted else r.raw)
                    self.last_p = None if np.isnan(r.p_sleep) else float(r.p_sleep)
                    if asleep != -1 and self.state.state != "SENSOR_ERROR":   # 판정 없음은 저장하지 않음
                        self.sessions.add_epoch(t_start, "sleep" if asleep == 1 else "wake",
                                                r.p_sleep, self.model_name)
                        self.acc = self.sessions.accumulated(t)

            # 세션 중 침대를 비우면 30초마다 '부재' 칸, 오래 비우면 세션 종료
            if self.sessions.open and self.state.state == "AWAY":
                self.away_acc += 1
                if self.away_acc >= EPOCH:
                    self.sessions.add_epoch(t + 1 - EPOCH, "away", None, self.model_name)
                    self.away_acc = 0
                if self.away_since and t - self.away_since >= CFG["SESSION_AWAY_END_MIN"] * 60:
                    self._end_session(self.away_since, "away_timeout", t)
            else:
                self.away_acc = 0

            if t - self._synced_at > 60:
                self.synced, self._synced_at = time_synced(), t
            if self.dev_synced is not None:
                self.synced = self.dev_synced
            self._check_alarm(t)

    # ---------------------------------------------- 알람 (설계서 7.1)
    def _check_alarm(self, t):
        if not self.synced:                                     # 시각 동기 전에는 판단 보류
            return
        s_open = self.sessions.open
        if not s_open or not s_open["sleep_onset_at"]:
            return
        win = alarm_window(self.settings, t)
        if not win:                                              # 알람 켠 일정이 없음
            return
        day, earliest, latest, sch = win
        if t < earliest:
            return
        row = self.store.q("SELECT status FROM alarm_schedule WHERE id = ?", (day,), one=True)
        if row and row["status"] != "pending":
            return
        if self.acc >= planned_minutes(sch) and t < latest:    # 그날 계획 수면을 채움 (ADR-0010)
            reason = "goal_met"
        elif t >= latest:
            reason = "deadline"
        else:
            return
        alarm = {"fired_at": iso(t), "reason": reason, "accumulated_sleep_minutes": self.acc}
        self.store.tx([
            ("INSERT OR REPLACE INTO alarm_schedule (id, earliest, latest, status, fired_at, reason) "
             "VALUES (?,?,?,?,?,?)", (day, iso(earliest), iso(latest), "fired", iso(t), reason)),
            ("UPDATE session SET alarm = ? WHERE id = ?", (json.dumps(alarm), s_open["id"])),
            event_sql(t, "alarm", {"reason": reason, "accumulated_sleep_minutes": self.acc}),
        ])

    def next_alarm(self):
        win = alarm_window(self.settings, self.now)
        if not win:
            return None
        day, earliest, latest, _ = win
        row = self.store.q("SELECT status FROM alarm_schedule WHERE id = ?", (day,), one=True)
        return {"earliest": iso(earliest), "latest": iso(latest), "status": row["status"] if row else "pending"}

    # ---------------------------------------------- API용
    def _bed_in(self):
        """열린 세션의 누운 시각(초). 세션이 없으면 None"""
        s_open = self.sessions.open
        return datetime.fromisoformat(s_open["bed_in_at"].replace("Z", "+00:00")).timestamp() if s_open else None

    def status(self, smartthings_connected):
        with self.lock:
            st = self.state.state
            in_bed = st in ("IN_BED_AWAKE", "ASLEEP")
            prof = self.calib.active_profile()
            pres = self.tracker.profile if self.tracker is not None else None
            return {
                "state": st,
                "display_state": self.state.shown,      # 표시용: 침대를 나오면 state 보다 먼저 'AWAY'. 그 밖에는 state 와 같음
                "sleep_probability": round(self.last_p, 2) if in_bed and self.last_p is not None else None,
                "recent_movement": (round(sum(self.big_seconds) / max(len(self.big_seconds), 1), 2) if in_bed
                                    else (0.0 if st == "AWAY" else None)),     # 최근 1분 중 크게 움직인 비율
                "sensor": {"ok": st != "SENSOR_ERROR" and self.sensor_ok, "last_received_at": iso(self.last_rx)},
                "session_active": bool(self.sessions.open),
                "bed_in_at": self.sessions.open["bed_in_at"] if self.sessions.open else None,
                "accumulated_sleep_minutes": self.acc if self.sessions.open else 0,
                "goal_minutes": self.settings["goal_minutes"],
                "tonight": tonight(self.settings, self._bed_in() or self.now),
                "next_alarm": self.next_alarm(),
                "time_synced": self.synced,
                "smartthings_connected": smartthings_connected,
                # stage: 재실 기준의 단계. provisional = 누운 값만 있음(빈 침대 값을 아직 못 봄), confirmed = 빈 침대 값까지 반영,
                #        null = 보정이 없거나 재실 기준을 만들지 않는 입력.  needs_recalibration: 하루를 봐도 침대 칸이 조용해진 적이 없음
                "calibration": {"has_profile": prof is not None,
                                "completed_at": prof["completed_at"] if prof else None,
                                "stage": ("confirmed" if pres.confirmed else "provisional") if pres is not None else None,
                                "needs_recalibration": bool(pres is not None and (pres.stale or pres.moved))},
            }

    # ---------------------------------------------- 시연용 (--dev)
    def dev_state(self, new):
        with self.lock:
            if new not in LABELS:
                raise ApiError(400, "알 수 없는 상태")
            self.dev_hold = True
            self.state.leaving = False
            if new == self.state.state:
                return
            self.state.sleep_epochs, self.state.sleepy = [], False
            self.state._go(new, self.now, **({"onset_time": self.now} if new == "ASLEEP" else {}))

    def dev_alarm(self, reason):
        with self.lock:
            if reason not in ("goal_met", "deadline"):
                raise ApiError(400, "reason은 goal_met 또는 deadline 입니다")
            payload = {"reason": reason, "accumulated_sleep_minutes": self.acc}
            seq = self.store.add_event(self.now, "alarm", payload)
            return {"seq": seq, "type": "alarm", "at": iso(self.now), "payload": payload}

    def end_now(self):
        with self.lock:
            if not self.sessions.open:
                raise ApiError(409, "진행 중인 세션이 없습니다")
            t = self.now
            if self.state.state == "ASLEEP":                 # 사용자가 깼다고 알려 줌
                self.state.sleep_epochs = []
                self.state._go("IN_BED_AWAKE", t, reason="user_end")
            payload = self._end_session(t, "user_end", t)
            return {"ended": True, "reason": "user_end", "sleep_minutes": payload["sleep_minutes"] if payload else 0}


# ====================================================================== 7. API
def _hhmm(v):
    try:
        h, m = v.split(":")
        return len(m) == 2 and 0 <= int(h) < 24 and 0 <= int(m) < 60
    except (AttributeError, ValueError):
        return False


def _nmcli(*args, timeout=15):
    return subprocess.run(["nmcli", *args], capture_output=True, text=True, timeout=timeout)


def wifi_reset_check():
    """보드의 저장된 Wi-Fi를 지울 수 있는지 미리 본다. 못 지우면 이유 문자열, 지울 수 있으면 None.
    지우면 앱과의 연결이 끊겨 결과를 알릴 수 없으므로, 응답하기 전에 권한까지 확인한다."""
    if not CFG["WIFI_RESET"]:
        return None                                  # 가짜 밤·재생: 지우는 흉내만 낸다
    try:
        r = _nmcli("-t", "-f", "PERMISSION,VALUE", "general", "permissions")
    except (OSError, subprocess.TimeoutExpired):
        return "이 보드에는 NetworkManager(nmcli)가 없어요"
    for line in r.stdout.splitlines():
        perm, _, value = line.rpartition(":")
        if perm == "org.freedesktop.NetworkManager.settings.modify.system":
            return None if value == "yes" else "보드 서버에 Wi-Fi 설정을 바꿀 권한이 없어요"
    return "보드의 Wi-Fi 설정 권한을 확인하지 못했어요"


def wifi_reset_later():
    """응답을 보낸 뒤 보드에 저장된 Wi-Fi 프로필을 모두 지운다.
    Wi-Fi가 끊기면 wifi-setup 서비스(--mode auto)가 BLE 광고를 시작해, 앱의 '새 보드 설치'로 다른 망에 붙일 수 있다."""
    def run():
        time.sleep(CFG["WIFI_RESET_DELAY_SEC"])
        if not CFG["WIFI_RESET"]:
            print("[network] 가짜 입력이라 Wi-Fi는 지우지 않음 (초기화 요청만 받음)")
            return
        try:
            out = _nmcli("-t", "-f", "UUID,TYPE", "connection", "show").stdout
            uuids = [u for u, _, t in (l.partition(":") for l in out.splitlines()) if t == "802-11-wireless"]
            for u in uuids:
                r = _nmcli("connection", "delete", "uuid", u)
                print(f"[network] Wi-Fi 프로필 {u} 삭제: {'성공' if r.returncode == 0 else r.stderr.strip()}")
        except (OSError, subprocess.TimeoutExpired) as e:
            print(f"[network] Wi-Fi 초기화 실패: {e}")
    threading.Thread(target=run, daemon=True).start()


def make_handler(board, store, info):
    seen = {}                       # client → 마지막으로 인증된 요청 시각 (SmartThings 연동 표시용)
    fails = {"n": 0, "until": 0.0}  # 페어링 코드 연속 실패

    def token_hash(tok):
        return hashlib.sha256(tok.encode()).hexdigest()

    st_override = {"v": None}       # /dev/flags로 SmartThings 표시를 강제 (시연용)

    def st_connected():
        if st_override["v"] is not None:
            return st_override["v"]
        return time.time() - seen.get("smartthings", 0) <= CFG["SMARTTHINGS_SEEN_SEC"]

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *a):        # 요청마다 화면에 찍지 않음
            pass

        # ---------------- 공통
        def _cors(self):
            self.send_header("Access-Control-Allow-Origin", "*")            # 앱이 다른 주소(웹·Capacitor)에서 부름
            self.send_header("Access-Control-Allow-Methods", "GET, POST, PUT, DELETE, OPTIONS")
            self.send_header("Access-Control-Allow-Headers", "Authorization, Content-Type, X-API-Version")

        def _send(self, code, body=None):
            data = b"" if body is None else json.dumps(body, ensure_ascii=False).encode("utf-8")
            self.send_response(code)
            self._cors()
            if body is not None:
                self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def _body(self):
            n = int(self.headers.get("Content-Length") or 0)
            if not n:
                return {}
            try:
                b = json.loads(self.rfile.read(n))
            except ValueError:
                raise ApiError(400, "JSON 형식이 아닙니다")
            if not isinstance(b, dict):
                raise ApiError(400, "JSON 객체가 필요합니다")
            return b

        def _auth(self):
            h = self.headers.get("Authorization", "")
            if not h.startswith("Bearer "):
                raise ApiError(401, "토큰이 필요합니다")
            row = store.q("SELECT client FROM token WHERE hash = ? AND revoked IS NULL", (token_hash(h[7:]),), one=True)
            if not row:
                raise ApiError(401, "폐기되었거나 알 수 없는 토큰입니다")
            seen[row["client"]] = time.time()
            return h[7:], row["client"]

        def _version(self):
            v = self.headers.get("X-API-Version")
            if v and v.split(".")[0] != info["api_version"].split(".")[0]:
                raise ApiError(426, f"앱과 보드의 API 버전이 다릅니다 (보드 {info['api_version']})")

        def _dispatch(self, method):
            try:
                self._version()
                u = urlparse(self.path)
                qs = {k: v[0] for k, v in parse_qs(u.query).items()}
                code, body = self._route(method, u.path.rstrip("/") or "/", qs)
                self._send(code, body)
            except ApiError as e:
                self._send(e.code, {"detail": e.detail})
            except Exception as e:                                  # 서버는 멈추지 않게
                self._send(500, {"detail": f"보드 내부 오류: {type(e).__name__}"})

        def do_GET(self):
            self._dispatch("GET")

        def do_POST(self):
            self._dispatch("POST")

        def do_PUT(self):
            self._dispatch("PUT")

        def do_DELETE(self):
            self._dispatch("DELETE")

        def do_OPTIONS(self):                                       # 브라우저 사전 요청 (CORS)
            self._send(204)

        # ---------------- 경로
        def _route(self, m, path, qs):
            if (m, path) == ("GET", "/info"):                      # 토큰 없이 부를 수 있는 유일한 API
                return 200, {k: v for k, v in info.items() if not k.startswith("_")}
            if (m, path) == ("POST", "/pair"):
                return 200, self._pair(self._body())
            if path.startswith("/dev/"):
                return self._dev(m, path)

            tok, client = self._auth()
            if (m, path) == ("DELETE", "/pair"):
                store.q("UPDATE token SET revoked = ? WHERE hash = ?", (iso(time.time()), token_hash(tok)))
                return 204, None
            if (m, path) == ("POST", "/network/reset"):
                # 연결 해제 + 보드 Wi-Fi 초기화. 이 앱의 토큰을 폐기하고, 응답 뒤 저장된 Wi-Fi를 지운다
                reason = wifi_reset_check()
                if reason:
                    raise ApiError(409, reason)
                store.q("UPDATE token SET revoked = ? WHERE hash = ?", (iso(time.time()), token_hash(tok)))
                wifi_reset_later()
                return 202, {"reset_in_sec": CFG["WIFI_RESET_DELAY_SEC"], "simulated": not CFG["WIFI_RESET"]}
            if (m, path) == ("GET", "/status"):
                return 200, board.status(st_connected())
            if path == "/settings":
                if m == "GET":
                    return 200, board.settings
                if m == "PUT":
                    return 200, self._settings(self._body())
            if (m, path) == ("GET", "/sessions"):
                try:
                    days = max(1, min(int(qs.get("days", 7)), 90))
                except ValueError:
                    raise ApiError(400, "days는 숫자입니다")
                return 200, {"days": board.sessions.days(days, board.now)}
            if (m, path) == ("POST", "/sessions/current/end"):
                return 200, board.end_now()
            if m == "GET" and path.startswith("/sessions/"):
                s = board.sessions.summary(path.split("/")[2], board.now, with_epochs=True)
                if not s or not s["sleep_onset_at"]:
                    raise ApiError(404, "세션이 없습니다")
                return 200, s
            if (m, path) == ("GET", "/sleep-debt"):
                return 200, board.sessions.sleep_debt(board.now)
            if (m, path) == ("GET", "/events"):
                return 200, self._events(qs)
            if path == "/calibration":
                with board.lock:
                    if m == "POST":
                        if board.state.state == "SENSOR_ERROR":
                            raise ApiError(503, "센서 이상으로 보정을 시작할 수 없습니다")
                        b = self._body()
                        install = {k: float(b.get(k, d)) for k, d in
                                   (("height_m", 1.0), ("distance_m", 1.0), ("angle_deg", 45))}
                        board.calib.start(install)
                    elif m == "DELETE":
                        board.calib.cancel()
                    elif m != "GET":
                        raise ApiError(404, "없는 경로입니다")
                    return 200, board.calib.view()
            raise ApiError(404, "없는 경로입니다")

        def _dev(self, m, path):
            """시연용 API. --dev 로 켰을 때만.
            보드 자신(SSH로 접속해 sleepai 명령)에서 부르면 토큰 없이, 밖에서는 토큰 필요"""
            if not CFG["DEV_API"]:
                raise ApiError(404, "없는 경로입니다 (시연용 API는 --dev 로 켜야 해요)")
            if self.client_address[0] not in ("127.0.0.1", "::1"):
                self._auth()
            if (m, path) == ("POST", "/dev/state"):
                board.dev_state(self._body().get("state"))
                return 200, {"state": board.state.state}
            if (m, path) == ("POST", "/dev/alarm"):
                return 200, board.dev_alarm(self._body().get("reason", "goal_met"))
            if (m, path) == ("POST", "/dev/flags"):
                b = self._body()
                if b.get("time_synced") is not None:
                    board.dev_synced = bool(b["time_synced"])
                    board.synced = board.dev_synced
                if b.get("smartthings_connected") is not None:
                    st_override["v"] = bool(b["smartthings_connected"])
                return 200, {"time_synced": board.synced, "smartthings_connected": st_connected()}
            if (m, path) == ("POST", "/dev/smartthings-auto"):
                st_override["v"] = None
                return 200, {"smartthings_connected": st_connected()}
            if (m, path) == ("POST", "/dev/revoke-tokens"):    # 앱 토큰만 폐기, SmartThings 허브 토큰은 남김
                store.q("UPDATE token SET revoked = ? WHERE client = 'app' AND revoked IS NULL", (iso(time.time()),))
                return 200, {"revoked": True}
            if (m, path) == ("GET", "/dev/status"):
                out = board.status(st_connected())
                out["bed_in_at"] = board.sessions.open["bed_in_at"] if board.sessions.open else None
                out["latest_seq"] = store.q("SELECT COALESCE(MAX(seq), 0) AS n FROM event", one=True)["n"]
                return 200, out
            if (m, path) == ("POST", "/dev/end"):
                return 200, board.end_now()
            raise ApiError(404, "없는 경로입니다")

        def _pair(self, body):
            client = body.get("client", "app")
            if client not in ("app", "smartthings"):
                raise ApiError(400, "client는 app 또는 smartthings 입니다")
            code = body.get("code")
            if CFG["REQUIRE_PAIR_CODE"] or code not in (None, ""):
                now = time.time()
                if now < fails["until"]:
                    raise ApiError(401, f"코드를 여러 번 틀렸어요. {int(fails['until'] - now) + 1}초 뒤에 다시 해 주세요")
                if str(code) != info["_pair_code"]:
                    fails["n"] += 1
                    if fails["n"] >= CFG["PAIR_MAX_FAIL"]:
                        fails["n"], fails["until"] = 0, now + CFG["PAIR_LOCK_SEC"]
                    raise ApiError(401, "페어링 코드가 맞지 않아요")
                fails["n"] = 0
            stmts = []
            if client == "smartthings":       # 허브는 한 대만. 다시 페어링하면 이전 허브 토큰은 폐기
                stmts.append(("UPDATE token SET revoked = ? WHERE client = 'smartthings' AND revoked IS NULL",
                              (iso(time.time()),)))
            tok = secrets.token_hex(16)
            stmts.append(("INSERT INTO token (hash, client, created) VALUES (?,?,?)",
                          (token_hash(tok), client, iso(time.time()))))
            store.tx(stmts)
            return {"token": tok, "device_id": info["device_id"]}

        def _settings(self, body):
            """보낸 항목만 바꾼다. schedules는 목록을 통째로 바꾼다 (가짜 서버와 같은 검사·문구)"""
            new = dict(board.settings)
            goal = body.get("goal_minutes")
            if goal is not None:
                if not isinstance(goal, int) or isinstance(goal, bool) or not 180 <= goal <= 720:
                    raise ApiError(400, "수면 목표는 3~12시간 사이여야 합니다")
                new["goal_minutes"] = goal
            if body.get("schedules") is not None:
                if not isinstance(body["schedules"], list):
                    raise ApiError(400, "schedules는 목록입니다")
                seen, out = set(), []
                for x in body["schedules"]:
                    if not isinstance(x, dict) or not isinstance(x.get("id"), str) or not x["id"]:
                        raise ApiError(400, "일정마다 id가 필요합니다")
                    days = x.get("days")
                    if not isinstance(days, list) or not days or \
                            any(not isinstance(d, int) or isinstance(d, bool) or d not in range(7) for d in days):
                        raise ApiError(400, "요일은 0(일)~6(토) 중 하나 이상이어야 합니다")
                    if seen & set(days):
                        raise ApiError(400, "한 요일은 일정 하나에만 들어갈 수 있습니다")
                    seen |= set(days)
                    if not all(_hhmm(x.get(k)) for k in ("bed_time", "wake_earliest", "wake_latest")):
                        raise ApiError(400, "시각 형식은 HH:MM 입니다")
                    sch = {"id": x["id"], "days": sorted(set(days)),
                           **{k: x[k].zfill(5) for k in ("bed_time", "wake_earliest", "wake_latest")},
                           "alarm_enabled": x.get("alarm_enabled", True)}
                    if not isinstance(sch["alarm_enabled"], bool):
                        raise ApiError(400, "alarm_enabled는 true/false 입니다")
                    if sch["wake_earliest"] > sch["wake_latest"]:
                        raise ApiError(400, "가장 이른 기상 시각이 최종 기상 시각보다 늦습니다")
                    if not 180 <= planned_minutes(sch) <= 720:
                        raise ApiError(400, "취침부터 기상까지는 3~12시간 사이여야 합니다")
                    out.append(sch)
                new["schedules"] = out
            with board.lock:
                store.save_settings(new)
                board.settings = new
            return new

        def _events(self, qs):
            latest = store.q("SELECT COALESCE(MAX(seq), 0) AS n FROM event", one=True)["n"]
            if "after" not in qs:                 # after 없이 부르면 지난 이벤트는 건너뛰고 최신 순번만
                return {"events": [], "latest_seq": latest}
            try:
                after = int(qs["after"])
            except ValueError:
                raise ApiError(400, "after는 숫자입니다")
            rows = store.q("SELECT seq, type, at, payload FROM event WHERE seq > ? ORDER BY seq LIMIT 500", (after,))
            for r in rows:
                r["payload"] = json.loads(r["payload"])
            return {"events": rows, "latest_seq": rows[-1]["seq"] if len(rows) == 500 else latest}

    return Handler


# ====================================================================== 8. 실행
def pair_code():
    try:
        return open(CFG["PAIR_CODE_FILE"]).read().strip()
    except FileNotFoundError:
        code = f"{secrets.randbelow(10 ** 6):06d}"
        open(CFG["PAIR_CODE_FILE"], "w").write(code)
        return code


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", choices=["iwr", "iwr-file", "mr60", "replay", "fake"], default="iwr")
    ap.add_argument("--file", help="replay(.npz) 또는 iwr-file(.csv) 입력 파일")
    ap.add_argument("--speed", type=float, default=1.0, help="빨리 감기 배수 (replay·fake·iwr-file)")
    ap.add_argument("--model", help="모델 경로 앞부분 (기본: models/ 중 최신. IWR 입력이면 IWR 위상으로 학습한 model_*_iwr_* 를 먼저 고름)")
    ap.add_argument("--use-model", action="store_true", help="fake에서도 대본 대신 모델로 판단")
    ap.add_argument("--port", type=int, default=CFG["PORT"])
    ap.add_argument("--db", default=CFG["DB_PATH"])
    ap.add_argument("--no-ssdp", action="store_true", help="SmartThings 허브용 기기 알림(SSDP) 끄기")
    ap.add_argument("--start", help="재생 시작 시각 (예: 2026-12-01T23:00, 현지) · 재생·가짜 밤 시험용")
    ap.add_argument("--away-end-min", type=float, help="세션 종료까지 침대 비운 시간(분) 바꾸기 · 시험용")
    ap.add_argument("--cli", help="IWR 설정용 포트 (생략하면 자동으로 찾음)")
    ap.add_argument("--data-port", help="IWR 데이터용 포트 (생략하면 자동으로 찾음)")
    ap.add_argument("--cfg", default="iwr_sleep_20hz.cfg", help="IWR 설정 파일 (모델과 같은 속도여야 함: 20hz 모델 ↔ iwr_sleep_20hz.cfg)")
    ap.add_argument("--static", choices=["fit", "mean", "off"], default="fit",
                    help="IWR 정지 반사 빼는 방식 (fit: 원 맞춤 · mean: 평균 · off: 원래 v6처럼 안 뺌)")
    ap.add_argument("--no-convert", action="store_true", help="IWR 위상을 학습 데이터(3.8GHz)와 같은 종류로 바꾸지 않음 (비교용)")
    ap.add_argument("--presence-log", default="auto",
                    help="매초 재실 값을 적을 폴더. auto = 센서 입력(iwr)일 때만 DB 옆 presence_log/ · off = 적지 않음")
    ap.add_argument("--dev", action="store_true", help="시연용 /dev/* API 켜기 (앱 '테스트' 카드, sleepai 명령)")
    args = ap.parse_args()
    CFG["DEV_API"] = args.dev
    CFG["WIFI_RESET"] = args.source in ("iwr", "mr60")
    if args.away_end_min is not None:
        CFG["SESSION_AWAY_END_MIN"] = args.away_end_min

    model = args.model or default_model(args.source)
    if args.source in ("iwr", "iwr-file"):
        import iwr_phase
        iwr_phase.STATIC_MODE = None if args.static == "off" else args.static     # IWRTracker를 만들기 전에 정함
    if args.source == "iwr":
        src = IWRSource(args.cli, args.data_port, args.cfg)
    elif args.source == "iwr-file":
        src = IWRFileSource(args.file)
    elif args.source == "mr60":
        src = SerialSource()
    elif args.source == "replay":
        src = ReplaySource(args.file)
    else:
        with open(model + ".json", encoding="utf-8") as f:   # 가짜 밤도 모델과 같은 속도로
            src = FakeSource(sfreq=float(json.load(f)["sfreq_train"]))
    sfreq = getattr(src, "sfreq", None)
    if not args.model and sfreq and args.source in ("iwr", "iwr-file"):
        model = default_model(args.source, sfreq=sfreq)      # 센서 속도(설정 파일·녹화)와 같은 속도로 학습한 모델을 먼저

    store = Store(args.db)
    transform = None
    if args.source in ("iwr", "iwr-file") and not args.no_convert:
        from iwr_phase import to_train_domain as transform
    board = Board(store, model, sfreq, scripted=(args.source == "fake" and not args.use_model), transform=transform)
    board.attach_tracker(getattr(src, "tracker", None))      # 저장된 설치 보정이 있으면 재실 기준을 적용
    if board.tracker is not None and board.tracker.profile is not None:
        print(f"설치 보정의 재실 기준 적용: {board.tracker.profile.to_dict()}")
    want = (board.engine.meta.get("tracker") or {}).get("static", "") if args.source in ("iwr", "iwr-file") else ""
    if want and want != args.static:                    # 모델이 학습 때 본 위상과 다른 방식으로 위상을 만들면 정확도가 크게 떨어짐
        print(f"주의: 모델 {os.path.basename(model)}은 --static {want} 로 만든 위상으로 학습됐는데 지금은 --static {args.static} 입니다.")
    code = pair_code()
    info = {"device_id": CFG["DEVICE_ID"], "name": CFG["NAME"], "api_version": CFG["API_VERSION"],
            "sensor_firmware": CFG["SENSOR_NAME"] if args.source in ("iwr", "iwr-file") else f"{args.source} 입력",
            "board": board_model(), "timezone": CFG["TIMEZONE"], "mock": False,
            "model": board.model_name, "_pair_code": code}
    httpd = ThreadingHTTPServer(("0.0.0.0", args.port), make_handler(board, store, info))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    if not args.no_ssdp:
        try:
            from ssdp import SSDPResponder
            SSDPResponder(CFG["DEVICE_ID"], args.port, CFG["NAME"]).start()
        except Exception as e:
            print(f"SSDP 시작 안 됨 (SmartThings 자동 검색 불가): {e}")
    print(f"SleepAI 서버 시작 · 포트 {args.port} · 입력 {args.source} · 모델 {board.model_name} · 페어링 코드 {code}")

    live = args.source in ("iwr", "mr60")
    plog = None
    if board.tracker is not None and args.presence_log != "off" and (args.presence_log != "auto" or args.source == "iwr"):
        plog = PresenceLog(os.path.join(os.path.dirname(os.path.abspath(args.db)), "presence_log")
                           if args.presence_log == "auto" else args.presence_log)
        print(f"재실 기록: {plog.folder}")
    t = (datetime.fromisoformat(args.start).replace(tzinfo=TZ).timestamp() if args.start and not live
         else time.time())                            # 가상 시계 (빨리 감기면 실제보다 빨리 흐름)
    last_clean = 0
    for phase, present, distance, breath_ok, ok, truth in src.seconds():
        if live:
            t = time.time()
        else:
            t += 1
            if args.speed > 0:
                time.sleep(1 / args.speed)
        tracker = getattr(src, "tracker", None)              # IWR 입력만 빠른 재실 신호가 있음. 없으면 present 를 그대로 씀
        seen = tracker is not None and present is not None
        board.second(t, phase, present, distance, breath_ok, ok, truth,
                     present_fast=tracker.present_fast if seen else None,
                     present_quick=tracker.present_quick if seen else None)
        if plog is not None and seen:
            plog.add(t, board, tracker)
        if t - last_clean > 86400:
            store.cleanup(t)
            last_clean = t
    print("입력이 끝났습니다. 서버는 계속 응답합니다 (Ctrl+C로 종료).")
    while True:
        time.sleep(3600)


if __name__ == "__main__":
    main()
