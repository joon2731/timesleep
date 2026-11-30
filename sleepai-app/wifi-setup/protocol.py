"""BLE Wi-Fi 설정 프로토콜 (ADR-0006, 연결 계획 6단계). BLE와 무관한 부분만 둔다.

메시지는 UTF-8 JSON 한 줄 + '\\n'이다. BLE 한 번에 보낼 수 있는 크기가 작아서
보내는 쪽은 CHUNK 바이트씩 잘라 보내고 받는 쪽은 '\\n'까지 모아 해석한다.
앱 → 보드는 RX 특성 쓰기, 보드 → 앱은 TX 특성 알림이다.

  앱 → 보드                                    보드 → 앱
  {"op":"hello"}                               {"op":"hello","proto":1,"device_id","name","port","wifi":{...}}
  {"op":"auth","code":"123456"}                {"op":"auth","ok":true} | {"op":"auth","ok":false,"error":"bad_code","remaining":n}
                                               | {"op":"auth","ok":false,"error":"locked","retry_after":s}
  {"op":"scan"}                                {"op":"scan","networks":[{"ssid","signal","secure"}]}
  {"op":"connect","ssid","password"}           {"op":"connect","status":"connecting","ssid"}
                                               → {"op":"connect","status":"connected","ssid","ip","port","device_id"}
                                               | {"op":"connect","status":"failed","error":"auth_failed|not_found|timeout|bad_password|unsupported|unknown"}
  인증 전 scan·connect                          {"op":<op>,"error":"auth_required"}
"""
from __future__ import annotations

import json
import time
from typing import Awaitable, Callable, Protocol

PROTO = 1
CHUNK = 180          # 보드 → 앱 알림 한 조각. iPhone은 보통 MTU 185 이상을 협상한다 (Pi에서 확인 필요)
MAX_MESSAGE = 4096   # 이보다 긴 메시지는 버린다
MAX_FAILS = 5        # 페어링 코드를 연속으로 틀리면
LOCK_SECONDS = 60    # 이만큼 잠근다
AUTH_IDLE_SECONDS = 300  # 인증 후 이 시간 동안 아무 요청이 없으면 다시 코드를 받는다


def encode(msg: dict) -> bytes:
    return (json.dumps(msg, ensure_ascii=False, separators=(",", ":")) + "\n").encode()


def chunks(data: bytes, size: int = CHUNK) -> list[bytes]:
    return [data[i:i + size] for i in range(0, len(data), size)] or [b""]


class Reassembler:
    """조각을 바이트로 모았다가 '\\n'마다 JSON 하나로 돌려준다. UTF-8 글자가 조각 사이에서 잘려도 된다."""

    def __init__(self) -> None:
        self.buf = bytearray()

    def feed(self, data: bytes) -> list[dict]:
        self.buf += data
        out: list[dict] = []
        while (i := self.buf.find(b"\n")) >= 0:
            line, self.buf = bytes(self.buf[:i]), self.buf[i + 1:]
            try:
                msg = json.loads(line.decode())
                out.append(msg if isinstance(msg, dict) else {"op": None, "_bad": True})
            except (UnicodeDecodeError, json.JSONDecodeError):
                out.append({"op": None, "_bad": True})
        if len(self.buf) > MAX_MESSAGE:
            self.buf.clear()
            out.append({"op": None, "_bad": True})
        return out


class Lockout:
    """페어링 코드 실패 횟수. 연결과 상관없이 보드 하나에 하나만 둔다."""

    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self.clock = clock
        self.fails = 0
        self.until = 0.0

    def retry_after(self) -> int:
        return max(0, int(self.until - self.clock() + 0.999))

    def fail(self) -> int:
        """실패를 기록하고 남은 기회를 돌려준다. 0이면 잠긴 것이다."""
        self.fails += 1
        if self.fails >= MAX_FAILS:
            self.fails = 0
            self.until = self.clock() + LOCK_SECONDS
            return 0
        return MAX_FAILS - self.fails

    def ok(self) -> None:
        self.fails = 0


class WifiBackend(Protocol):
    async def status(self) -> dict: ...
    async def scan(self) -> list[dict]: ...
    async def connect(self, ssid: str, password: str | None) -> dict: ...


Send = Callable[[dict], Awaitable[None]]


class SetupSession:
    """연결 하나의 상태. 앱이 hello를 보내거나 BLE 연결이 끊기면 처음부터 다시 인증한다."""

    def __init__(self, backend: WifiBackend, info: dict, code: str, lock: Lockout, send: Send,
                 clock: Callable[[], float] = time.monotonic) -> None:
        self.backend = backend
        self.info = info          # device_id, name, port
        self.code = code
        self.lock = lock
        self.send = send
        self.clock = clock
        self.authed_at: float | None = None
        self.busy = False         # Wi-Fi 접속 중
        self.on_connected: Callable[[], None] | None = None

    def reset(self) -> None:
        self.authed_at = None

    def _authed(self) -> bool:
        if self.authed_at is None:
            return False
        if self.clock() - self.authed_at > AUTH_IDLE_SECONDS:
            self.authed_at = None
            return False
        self.authed_at = self.clock()
        return True

    async def handle(self, msg: dict) -> None:
        op = msg.get("op")
        if msg.get("_bad"):
            await self.send({"op": None, "error": "bad_message"})
        elif op == "hello":
            self.reset()
            await self.send({"op": "hello", "proto": PROTO, **self.info, "wifi": await self.backend.status()})
        elif op == "auth":
            await self._auth(msg)
        elif op in ("scan", "connect") and not self._authed():
            await self.send({"op": op, "error": "auth_required"})
        elif op == "scan":
            await self.send({"op": "scan", "networks": await self.backend.scan()})
        elif op == "connect":
            await self._connect(msg)
        else:
            await self.send({"op": op, "error": "unknown_op"})

    async def _auth(self, msg: dict) -> None:
        wait = self.lock.retry_after()
        if wait:
            await self.send({"op": "auth", "ok": False, "error": "locked", "retry_after": wait})
            return
        if str(msg.get("code", "")).strip() == self.code:
            self.lock.ok()
            self.authed_at = self.clock()
            await self.send({"op": "auth", "ok": True})
            return
        remaining = self.lock.fail()
        if remaining == 0:
            await self.send({"op": "auth", "ok": False, "error": "locked", "retry_after": self.lock.retry_after()})
        else:
            await self.send({"op": "auth", "ok": False, "error": "bad_code", "remaining": remaining})

    async def _connect(self, msg: dict) -> None:
        ssid = msg.get("ssid")
        password = msg.get("password") or None
        if not isinstance(ssid, str) or not 1 <= len(ssid.encode()) <= 32:
            await self.send({"op": "connect", "status": "failed", "error": "not_found"})
            return
        # WPA 비밀번호는 8~63자(또는 16진수 64자)
        if password is not None and (not isinstance(password, str) or not 8 <= len(password) <= 64):
            await self.send({"op": "connect", "status": "failed", "error": "bad_password", "ssid": ssid})
            return
        if self.busy:
            await self.send({"op": "connect", "status": "failed", "error": "busy", "ssid": ssid})
            return
        self.busy = True
        try:
            await self.send({"op": "connect", "status": "connecting", "ssid": ssid})
            r = await self.backend.connect(ssid, password)
        finally:
            self.busy = False
        if r.get("ok"):
            await self.send({"op": "connect", "status": "connected", "ssid": ssid, "ip": r.get("ip"),
                             "port": self.info["port"], "device_id": self.info["device_id"]})
            if self.on_connected:
                self.on_connected()
        else:
            msg = {"op": "connect", "status": "failed", "ssid": ssid, "error": r.get("error", "unknown")}
            if r.get("detail"):
                msg["detail"] = r["detail"]  # nmcli 원문 일부. 원인 파악용
            await self.send(msg)
