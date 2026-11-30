"""sleep ai 가짜 보드 서버 (프로토타입용).

설계서 2.2의 앱-제어보드 API를 흉내 낸다. 데이터는 메모리에만 두고,
서버를 다시 켜면 처음 상태로 돌아간다.

실행:  uvicorn server:app --host 0.0.0.0 --port 8000
"""
from __future__ import annotations

import json
import logging
import os
import random
import secrets
import socket
import time as _time
from contextlib import asynccontextmanager
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Optional

from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from ssdp import SSDPResponder

KST = timezone(timedelta(hours=9))
API_VERSION = "0.1"

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")

# 보드마다 달라야 하는 값. 시제품 2대를 구분하려고 호스트 이름을 쓴다.
DEVICE_ID = os.environ.get("SLEEPAI_DEVICE_ID") or f"sleepai-{socket.gethostname()}"
DEVICE_NAME = os.environ.get("SLEEPAI_NAME") or f"sleep ai ({socket.gethostname()})"
HTTP_PORT = int(os.environ.get("SLEEPAI_PORT", "8000"))
DATA_DIR = Path(os.environ.get("SLEEPAI_DATA_DIR", Path(__file__).parent / "data"))
ENABLE_SSDP = os.environ.get("SLEEPAI_SSDP", "1") != "0"

# SmartThings Edge Driver가 이 시간 안에 조회했으면 '연동됨'으로 본다.
SMARTTHINGS_SEEN_WINDOW_S = 30


@asynccontextmanager
async def lifespan(_app: FastAPI):
    responder = None
    if ENABLE_SSDP:
        responder = SSDPResponder(DEVICE_ID, HTTP_PORT, DEVICE_NAME)
        responder.start()
    yield
    if responder:
        responder.stop()


app = FastAPI(title="sleep ai mock board", version=API_VERSION, lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


def now() -> datetime:
    return datetime.now(timezone.utc)


def iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


# ---------------------------------------------------------------- 상태 저장소

# 토큰 → 발급받은 쪽("app" / "smartthings"). 서버를 다시 켜도 허브가 다시
# 페어링하지 않아도 되도록 파일에 남긴다. (실제 보드는 SQLite)
TOKENS_FILE = DATA_DIR / "tokens.json"
CLIENTS = ("app", "smartthings")


def _load_tokens() -> dict[str, str]:
    try:
        data = json.loads(TOKENS_FILE.read_text(encoding="utf-8"))
        return {t: c for t, c in data.items() if c in CLIENTS}
    except (FileNotFoundError, ValueError):
        return {}


def _save_tokens() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    tmp = TOKENS_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(TOKENS), encoding="utf-8")
    tmp.replace(TOKENS_FILE)


TOKENS: dict[str, str] = _load_tokens()
LAST_SEEN: dict[str, float] = {}  # client → 마지막으로 인증된 요청 시각

SETTINGS = {
    "goal_minutes": 420,
    "alarm_enabled": True,
    "wake_earliest": "06:30",
    "wake_latest": "07:00",
}

LIVE = {
    "state": "ASLEEP",  # AWAY / IN_BED_AWAKE / ASLEEP / SENSOR_ERROR
    "session_active": True,
    "bed_in_at": now() - timedelta(hours=3, minutes=40),
    "sleep_base_minutes": 192.0,  # 서버를 켠 시점의 누적 수면
    "sleep_since": now(),  # ASLEEP으로 바뀐 시각
    # None이면 실제 조회 기록으로 판단, True/False면 시연용으로 강제 (/dev/flags)
    "smartthings_override": None,
    "time_synced": True,
}


def smartthings_connected() -> bool:
    if LIVE["smartthings_override"] is not None:
        return LIVE["smartthings_override"]
    seen = LAST_SEEN.get("smartthings")
    return seen is not None and _time.time() - seen <= SMARTTHINGS_SEEN_WINDOW_S

EVENTS: list[dict] = []

CALIB = {
    "status": "idle",  # idle / running / passed / failed / cancelled
    "started_at": None,
    "active_profile": None,  # {"id", "completed_at", "install"}
    "install": None,
}
# 시연용으로 실제(1분·1분·2분)보다 짧게 잡은 단계별 시간(초)
CALIB_STEPS = [
    ("empty_bed", "침대를 비우고 주변에서 비켜서 주세요", 5),
    ("presence", "평소처럼 누워 주세요", 5),
    ("still", "가만히 누워 있어 주세요", 8),
]


def push_event(kind: str, payload: Optional[dict] = None) -> dict:
    ev = {
        "seq": len(EVENTS) + 1,
        "type": kind,  # state_changed / sleep_onset / wake / session_end / alarm
        "at": iso(now()),
        "payload": payload or {},
    }
    EVENTS.append(ev)
    return ev


def accumulated_sleep_minutes() -> int:
    total = LIVE["sleep_base_minutes"]
    if LIVE["session_active"] and LIVE["state"] == "ASLEEP":
        total += (now() - LIVE["sleep_since"]).total_seconds() / 60
    return int(total)


def set_state(new_state: str) -> None:
    old = LIVE["state"]
    if new_state == old:
        return
    # 누적 수면을 고정한 뒤 상태를 바꾼다
    LIVE["sleep_base_minutes"] = float(accumulated_sleep_minutes())
    LIVE["sleep_since"] = now()
    LIVE["state"] = new_state
    push_event("state_changed", {"from": old, "to": new_state})
    if new_state == "IN_BED_AWAKE" and old == "AWAY" and not LIVE["session_active"]:
        LIVE["session_active"] = True
        LIVE["bed_in_at"] = now()
        LIVE["sleep_base_minutes"] = 0.0
    if new_state == "ASLEEP":
        push_event("sleep_onset", {})
    if old == "ASLEEP" and new_state in ("IN_BED_AWAKE", "AWAY"):
        push_event("wake", {})


# ---------------------------------------------------------------- 지난 세션 만들기

def _build_session(sid: str, bed_in: datetime, total_sleep_min: int, goal: int,
                   nap: bool, rng: random.Random, alarm: Optional[dict]) -> dict:
    """구간(segment) 목록을 만들고 30초 판정으로 풀어 쓴다."""
    segs: list[tuple[str, int]] = []  # (label, 분)
    onset_delay = 5 if nap else rng.randint(10, 25)
    segs.append(("wake", onset_delay))
    if nap:
        segs.append(("sleep", total_sleep_min))
        segs.append(("wake", 4))
    else:
        a = int(total_sleep_min * 0.36)
        b = int(total_sleep_min * 0.30)
        c = total_sleep_min - a - b
        segs += [
            ("sleep", a),
            ("away", rng.randint(4, 7)),   # 화장실 등 짧은 이탈
            ("wake", rng.randint(5, 10)),
            ("sleep", b),
            ("none", 3),                   # 값이 비어 판정이 없는 구간
            ("sleep", c),
            ("wake", rng.randint(8, 14)),
        ]

    epochs = []
    t = bed_in
    for label, minutes in segs:
        for _ in range(minutes * 2):
            prob = None
            if label == "sleep":
                prob = round(rng.uniform(0.62, 0.97), 2)
            elif label == "wake":
                prob = round(rng.uniform(0.05, 0.42), 2)
            epochs.append({"t": iso(t), "label": label, "sleep_probability": prob})
            t += timedelta(seconds=30)
    end = t

    onset = bed_in + timedelta(minutes=onset_delay)
    wake_time = end - timedelta(minutes=segs[-1][1])
    since_onset = (end - onset).total_seconds() / 60
    away_min = sum(m for lab, m in segs if lab == "away")
    none_min = sum(m for lab, m in segs if lab == "none")
    wake_after_onset = sum(m for lab, m in segs[1:] if lab == "wake")
    mid_wake_min = 0 if nap else segs[2][1] + segs[3][1]
    return {
        "id": sid,
        "nap": nap,
        "date": end.astimezone(KST).date().isoformat(),  # 끝난 날짜에 귀속
        "bed_in_at": iso(bed_in),
        "sleep_onset_at": iso(onset),
        "wake_at": iso(wake_time),
        "end_at": iso(end),
        "end_reason": "away_timeout",
        "goal_minutes": goal,
        "sleep_minutes": total_sleep_min,
        "wake_minutes": wake_after_onset,
        "away_minutes": away_min,
        "none_minutes": none_min,
        "none_ratio": round(none_min / since_onset, 3) if since_onset else 0,
        "mid_wake_count": 0 if nap else 1,
        "mid_wake_minutes": mid_wake_min,
        "alarm": alarm,
        "epochs": epochs,
    }


def _make_history() -> dict[str, dict]:
    rng = random.Random(7)
    today = datetime.now(KST).date()
    # 오래된 날 → 어제. None은 기록 없는 날.
    plan = [432, 480, 366, None, 390, 348, 402]
    sessions: dict[str, dict] = {}
    for i, minutes in enumerate(plan):
        day = today - timedelta(days=len(plan) - i)
        if minutes is None:
            continue
        bed_local = datetime.combine(day - timedelta(days=1), datetime.min.time(), KST) \
            + timedelta(hours=23, minutes=rng.randint(20, 55))
        latest = datetime.combine(day, datetime.min.time(), KST) + timedelta(hours=7)
        met = minutes >= 420
        alarm = {
            "fired_at": iso(latest - timedelta(minutes=rng.randint(8, 25)) if met else latest),
            "reason": "goal_met" if met else "deadline",
            "accumulated_sleep_minutes": minutes if met else minutes - 2,
        }
        sid = f"s{day.strftime('%m%d')}"
        sessions[sid] = _build_session(sid, bed_local, minutes, 420, False, rng, alarm)
        if minutes == 348:  # 이날은 낮잠이 하나 더 있다
            nap_start = datetime.combine(day, datetime.min.time(), KST) + timedelta(hours=14, minutes=10)
            nid = sid + "n"
            sessions[nid] = _build_session(nid, nap_start, 42, 420, True, rng, None)
    return sessions


SESSIONS = _make_history()


def _summary(s: dict) -> dict:
    return {k: v for k, v in s.items() if k != "epochs"}


def _days(n: int) -> list[dict]:
    today = datetime.now(KST).date()
    out = []
    for i in range(n, 0, -1):
        d = (today - timedelta(days=i)).isoformat()
        day_sessions = sorted(
            (s for s in SESSIONS.values() if s["date"] == d), key=lambda s: s["bed_in_at"])
        out.append({
            "date": d,
            # 기록 없는 날은 0이 아니라 null
            "total_sleep_minutes": sum(s["sleep_minutes"] for s in day_sessions) if day_sessions else None,
            "nap_minutes": sum(s["sleep_minutes"] for s in day_sessions if s["nap"]),
            "goal_minutes": day_sessions[0]["goal_minutes"] if day_sessions else SETTINGS["goal_minutes"],
            "sessions": [_summary(s) for s in day_sessions],
        })
    return out


# ---------------------------------------------------------------- 인증

def auth(authorization: Optional[str] = Header(default=None)) -> str:
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(401, "토큰이 필요합니다")
    token = authorization[7:]
    client = TOKENS.get(token)
    if client is None:
        raise HTTPException(401, "폐기되었거나 알 수 없는 토큰입니다")
    LAST_SEEN[client] = _time.time()
    return token


LOOPBACK = ("127.0.0.1", "::1")


def dev_auth(request: Request, authorization: Optional[str] = Header(default=None)) -> str:
    """시연용 /dev/* 인증. 보드 자신(SSH로 접속해 sleepai 명령 실행)에서 부르면 토큰 없이 통과,
    밖(앱 테스트 영역)에서 부르면 일반 토큰이 필요하다."""
    if request.client and request.client.host in LOOPBACK:
        return "local"
    return auth(authorization)


# ---------------------------------------------------------------- API

@app.get("/info")
def info():
    """토큰 없이 부를 수 있는 유일한 API."""
    return {
        "device_id": DEVICE_ID,
        "name": DEVICE_NAME,
        "api_version": API_VERSION,
        "sensor_firmware": "MR60BHA2 (테스트 값)",
        "board": "Raspberry Pi Zero 2 W (테스트 값)",
        "timezone": "Asia/Seoul",
        "hostname": socket.gethostname(),
        "mock": True,
    }


class PairBody(BaseModel):
    code: Optional[str] = None  # 프로토타입에서는 코드 없이도 통과
    client: str = "app"  # app / smartthings (Edge Driver)


@app.post("/pair")
def pair(body: Optional[PairBody] = None):
    body = body or PairBody()
    if body.client not in CLIENTS:
        raise HTTPException(400, "client는 app 또는 smartthings 입니다")
    if body.client == "smartthings":
        # 허브는 한 대만 연동한다. 다시 페어링하면 이전 허브 토큰은 폐기한다.
        for t in [t for t, c in TOKENS.items() if c == "smartthings"]:
            del TOKENS[t]
    token = secrets.token_hex(16)
    TOKENS[token] = body.client
    _save_tokens()
    return {"token": token, "device_id": DEVICE_ID}


@app.delete("/pair", status_code=204)
def unpair(token: str = Depends(auth)):
    TOKENS.pop(token, None)
    _save_tokens()


def _next_alarm() -> Optional[dict]:
    if not SETTINGS["alarm_enabled"]:
        return None
    n = datetime.now(KST)
    eh, em = map(int, SETTINGS["wake_earliest"].split(":"))
    lh, lm = map(int, SETTINGS["wake_latest"].split(":"))
    latest = n.replace(hour=lh, minute=lm, second=0, microsecond=0)
    if latest <= n:
        latest += timedelta(days=1)
    earliest = latest.replace(hour=eh, minute=em)
    return {"earliest": iso(earliest), "latest": iso(latest), "status": "pending"}


@app.get("/status")
def status(_: str = Depends(auth)):
    st = LIVE["state"]
    wobble = random.uniform(-0.04, 0.04)
    prob = {"ASLEEP": 0.84, "IN_BED_AWAKE": 0.18, "AWAY": None, "SENSOR_ERROR": None}[st]
    move = {"ASLEEP": 0.08, "IN_BED_AWAKE": 0.55, "AWAY": 0.0, "SENSOR_ERROR": None}[st]
    sensor_ok = st != "SENSOR_ERROR"
    return {
        "state": st,
        "sleep_probability": None if prob is None else round(prob + wobble, 2),
        "recent_movement": None if move is None else round(max(0.0, move + wobble), 2),
        "sensor": {
            "ok": sensor_ok,
            "last_received_at": iso(now() if sensor_ok else now() - timedelta(minutes=2)),
        },
        "session_active": LIVE["session_active"],
        "accumulated_sleep_minutes": accumulated_sleep_minutes() if LIVE["session_active"] else 0,
        "goal_minutes": SETTINGS["goal_minutes"],
        "next_alarm": _next_alarm(),
        "time_synced": LIVE["time_synced"],
        "smartthings_connected": smartthings_connected(),
        "calibration": {
            "has_profile": CALIB["active_profile"] is not None,
            "completed_at": CALIB["active_profile"]["completed_at"] if CALIB["active_profile"] else None,
        },
    }


class SettingsBody(BaseModel):
    goal_minutes: Optional[int] = None
    alarm_enabled: Optional[bool] = None
    wake_earliest: Optional[str] = None
    wake_latest: Optional[str] = None


def _valid_hhmm(v: str) -> bool:
    try:
        h, m = v.split(":")
        return 0 <= int(h) < 24 and 0 <= int(m) < 60
    except Exception:
        return False


@app.get("/settings")
def get_settings(_: str = Depends(auth)):
    return SETTINGS


@app.put("/settings")
def put_settings(body: SettingsBody, _: str = Depends(auth)):
    new = dict(SETTINGS)
    for k, v in body.model_dump(exclude_none=True).items():
        new[k] = v
    if not 180 <= new["goal_minutes"] <= 720:
        raise HTTPException(400, "목표 수면시간은 3~12시간 사이여야 합니다")
    if not (_valid_hhmm(new["wake_earliest"]) and _valid_hhmm(new["wake_latest"])):
        raise HTTPException(400, "시각 형식은 HH:MM 입니다")
    if new["wake_earliest"] > new["wake_latest"]:
        raise HTTPException(400, "가장 이른 기상 시각이 최종 기상 시각보다 늦습니다")
    SETTINGS.update(new)
    return SETTINGS


@app.get("/sessions")
def sessions(days: int = 7, _: str = Depends(auth)):
    days = max(1, min(days, 90))
    return {"days": _days(days)}


@app.post("/sessions/current/end")
def end_current(_: str = Depends(auth)):
    if not LIVE["session_active"]:
        raise HTTPException(409, "진행 중인 세션이 없습니다")
    slept = accumulated_sleep_minutes()
    if LIVE["state"] == "ASLEEP":
        set_state("IN_BED_AWAKE")
    LIVE["session_active"] = False
    LIVE["sleep_base_minutes"] = 0.0
    push_event("session_end", {"reason": "user_end", "sleep_minutes": slept})
    return {"ended": True, "reason": "user_end", "sleep_minutes": slept}


@app.get("/sessions/{sid}")
def session_detail(sid: str, _: str = Depends(auth)):
    s = SESSIONS.get(sid)
    if not s:
        raise HTTPException(404, "세션이 없습니다")
    return s


@app.get("/sleep-debt")
def sleep_debt(_: str = Depends(auth)):
    days = _days(7)
    valid = [d for d in days if d["total_sleep_minutes"] is not None]
    shortfalls = [(d["date"], max(0, d["goal_minutes"] - d["total_sleep_minutes"])) for d in valid]
    debt = sum(m for _, m in shortfalls)
    period = {"from": days[0]["date"], "to": days[-1]["date"]}
    base = {"period": period, "valid_days": len(valid), "total_days": len(days)}

    if len(valid) < 3:
        return {**base, "status": "insufficient", "debt_minutes": None,
                "evidence_dates": [], "suggestion": None}

    # 최근 날짜부터 거꾸로 세어 목표 미달이 이어진 날
    streak = []
    for d in reversed(days):
        if d["total_sleep_minutes"] is not None and d["total_sleep_minutes"] < d["goal_minutes"]:
            streak.append(d["date"])
        else:
            break
    streak.reverse()

    if debt <= 30:
        st, evidence, suggestion = "met", [], None
    elif len(streak) >= 3:
        add = 30
        new_goal = SETTINGS["goal_minutes"] + add
        lh, lm = map(int, SETTINGS["wake_latest"].split(":"))
        bedtime = (datetime(2000, 1, 2, lh, lm) - timedelta(minutes=new_goal)).strftime("%H:%M")
        st, evidence = "persistent", streak
        suggestion = {"add_minutes": add, "new_goal_minutes": new_goal,
                      "recommended_bedtime": bedtime}
    else:
        st, evidence, suggestion = "temporary", [d for d, m in shortfalls if m > 0], None
    return {**base, "status": st, "debt_minutes": debt,
            "evidence_dates": evidence, "suggestion": suggestion}


@app.get("/events")
def events(after: Optional[int] = None, _: str = Depends(auth)):
    """after를 안 주면 지난 이벤트는 건너뛰고 최신 순번만 알려준다."""
    latest = len(EVENTS)
    if after is None:
        return {"events": [], "latest_seq": latest}
    return {"events": [e for e in EVENTS if e["seq"] > after], "latest_seq": latest}


# ---------------------------------------------------------------- 설치 보정

class CalibBody(BaseModel):
    height_m: float = 1.0
    distance_m: float = 1.0
    angle_deg: float = 45


def _calib_view() -> dict:
    view = {
        "status": CALIB["status"],
        "active_profile": CALIB["active_profile"],
        "steps": [{"key": k, "guide": g} for k, g, _ in CALIB_STEPS],
        "step_index": None,
        "progress": 0.0,
    }
    if CALIB["status"] != "running":
        if CALIB["status"] == "passed":
            view["progress"] = 1.0
        return view
    elapsed = _time.time() - CALIB["started_at"]
    total = sum(sec for _, _, sec in CALIB_STEPS)
    if elapsed >= total:  # 3단계를 모두 통과한 것으로 처리
        CALIB["status"] = "passed"
        CALIB["active_profile"] = {
            "id": f"cal-{int(_time.time())}",
            "completed_at": iso(now()),
            "install": CALIB["install"],
        }
        view.update(status="passed", progress=1.0, active_profile=CALIB["active_profile"])
        return view
    acc = 0
    for i, (_, _, sec) in enumerate(CALIB_STEPS):
        if elapsed < acc + sec:
            view["step_index"] = i
            break
        acc += sec
    view["progress"] = round(elapsed / total, 3)
    return view


@app.get("/calibration")
def calib_get(_: str = Depends(auth)):
    return _calib_view()


@app.post("/calibration")
def calib_start(body: CalibBody, _: str = Depends(auth)):
    if LIVE["state"] == "SENSOR_ERROR":
        raise HTTPException(503, "센서 이상으로 보정을 시작할 수 없습니다")
    CALIB["status"] = "running"
    CALIB["started_at"] = _time.time()
    CALIB["install"] = body.model_dump()
    return _calib_view()


@app.delete("/calibration")
def calib_cancel(_: str = Depends(auth)):
    if CALIB["status"] == "running":
        CALIB["status"] = "cancelled"  # 이전 활성 프로파일은 그대로 둔다
    return _calib_view()


# ---------------------------------------------------------------- 시연용 (실제 보드에는 없음)

class DevState(BaseModel):
    state: str


@app.post("/dev/state")
def dev_state(body: DevState, _: str = Depends(dev_auth)):
    if body.state not in ("AWAY", "IN_BED_AWAKE", "ASLEEP", "SENSOR_ERROR"):
        raise HTTPException(400, "알 수 없는 상태")
    set_state(body.state)
    return {"state": LIVE["state"]}


class DevAlarm(BaseModel):
    reason: str = "goal_met"  # goal_met / deadline


@app.post("/dev/alarm")
def dev_alarm(body: DevAlarm, _: str = Depends(dev_auth)):
    return push_event("alarm", {
        "reason": body.reason,
        "accumulated_sleep_minutes": accumulated_sleep_minutes(),
    })


class DevFlags(BaseModel):
    time_synced: Optional[bool] = None
    smartthings_connected: Optional[bool] = None


@app.post("/dev/flags")
def dev_flags(body: DevFlags, _: str = Depends(dev_auth)):
    if body.time_synced is not None:
        LIVE["time_synced"] = body.time_synced
    if body.smartthings_connected is not None:
        LIVE["smartthings_override"] = body.smartthings_connected
    return {"time_synced": LIVE["time_synced"],
            "smartthings_connected": smartthings_connected()}


@app.post("/dev/smartthings-auto")
def dev_smartthings_auto(_: str = Depends(dev_auth)):
    """/dev/flags로 강제한 SmartThings 표시를 풀고 실제 조회 기록으로 되돌린다."""
    LIVE["smartthings_override"] = None
    return {"smartthings_connected": smartthings_connected()}


@app.post("/dev/revoke-tokens")
def dev_revoke(_: str = Depends(dev_auth)):
    """앱 토큰을 모두 폐기해 앱이 401을 받도록 한다. SmartThings 허브 토큰은 남긴다."""
    for t in [t for t, c in TOKENS.items() if c == "app"]:
        del TOKENS[t]
    _save_tokens()
    return {"revoked": True}


@app.get("/dev/status")
def dev_status(_: str = Depends(dev_auth)):
    """sleepai status 명령용. /status와 같은 내용에 진행 중 세션 정보를 더한다."""
    out = status("local")
    out["bed_in_at"] = iso(LIVE["bed_in_at"]) if LIVE["session_active"] else None
    out["latest_seq"] = len(EVENTS)
    return out


@app.post("/dev/end")
def dev_end(_: str = Depends(dev_auth)):
    """sleepai end 명령용. /sessions/current/end와 같다."""
    return end_current("local")
