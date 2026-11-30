#!/usr/bin/env python3
"""프로토콜과 nmcli 출력 해석 시험. BLE·Wi-Fi 없이 돈다: python test_protocol.py"""
from __future__ import annotations

import asyncio

import protocol
from protocol import Lockout, Reassembler, SetupSession, chunks, encode
from wifi import FakeBackend, classify_error, parse_scan, split_terse


class Clock:
    def __init__(self) -> None:
        self.t = 1000.0

    def __call__(self) -> float:
        return self.t


def make(clock=None):
    clock = clock or Clock()
    sent: list[dict] = []

    async def send(m):
        sent.append(m)

    s = SetupSession(FakeBackend(delay=0), {"device_id": "sleepai-t", "name": "t", "port": 8000},
                     "123456", Lockout(clock), send, clock)
    return s, sent, clock


def run(coro):
    return asyncio.run(coro)


def test_framing_roundtrip_with_split_utf8():
    msg = {"op": "connect", "ssid": "우리집 와이파이 " * 20, "password": "비밀번호123456"}
    data = encode(msg)
    r = Reassembler()
    out = []
    for part in chunks(data, 7):  # 한글 3바이트가 조각 사이에서 잘린다
        out += r.feed(part)
    assert out == [msg], out


def test_two_messages_in_one_chunk_and_bad_json():
    r = Reassembler()
    assert r.feed(b'{"op":"a"}\n{"op":"b"}\nnot json\n') == [{"op": "a"}, {"op": "b"}, {"op": None, "_bad": True}]


def test_oversize_message_dropped():
    r = Reassembler()
    assert r.feed(b"x" * (protocol.MAX_MESSAGE + 1)) == [{"op": None, "_bad": True}]
    assert r.feed(b'{"op":"ok"}\n') == [{"op": "ok"}]


def test_scan_and_connect_need_auth():
    s, sent, _ = make()
    run(s.handle({"op": "scan"}))
    run(s.handle({"op": "connect", "ssid": "Home-2.4G", "password": "sleepai123"}))
    assert [m.get("error") for m in sent] == ["auth_required", "auth_required"]


def test_hello_reports_identity_and_wifi():
    s, sent, _ = make()
    run(s.handle({"op": "hello"}))
    assert sent[0]["device_id"] == "sleepai-t" and sent[0]["proto"] == 1
    assert sent[0]["wifi"] == {"connected": False, "ssid": None, "ip": None}


def test_bad_code_then_lock_then_unlock():
    s, sent, clock = make()
    for _ in range(protocol.MAX_FAILS):
        run(s.handle({"op": "auth", "code": "000000"}))
    assert [m.get("remaining") for m in sent[:-1]] == [4, 3, 2, 1]
    assert sent[-1]["error"] == "locked" and sent[-1]["retry_after"] == protocol.LOCK_SECONDS
    run(s.handle({"op": "auth", "code": "123456"}))  # 잠긴 동안은 맞는 코드도 거부
    assert sent[-1]["error"] == "locked"
    clock.t += protocol.LOCK_SECONDS + 1
    run(s.handle({"op": "auth", "code": "123456"}))
    assert sent[-1] == {"op": "auth", "ok": True}


def test_auth_expires_when_idle_and_hello_resets():
    s, sent, clock = make()
    run(s.handle({"op": "auth", "code": "123456"}))
    clock.t += protocol.AUTH_IDLE_SECONDS + 1
    run(s.handle({"op": "scan"}))
    assert sent[-1]["error"] == "auth_required"
    run(s.handle({"op": "auth", "code": "123456"}))
    run(s.handle({"op": "hello"}))
    run(s.handle({"op": "scan"}))
    assert sent[-1]["error"] == "auth_required"


def test_connect_flow():
    s, sent, _ = make()
    hits = []
    s.on_connected = lambda: hits.append(1)
    run(s.handle({"op": "auth", "code": "123456"}))
    run(s.handle({"op": "scan"}))
    assert [n["ssid"] for n in sent[-1]["networks"]] == ["Home-2.4G", "Cafe Free WiFi", "Office:2F"]
    run(s.handle({"op": "connect", "ssid": "Home-2.4G", "password": "wrongpass"}))
    assert [m["status"] for m in sent[-2:]] == ["connecting", "failed"] and sent[-1]["error"] == "auth_failed"
    run(s.handle({"op": "connect", "ssid": "Home-2.4G", "password": "short"}))
    assert sent[-1]["error"] == "bad_password"
    run(s.handle({"op": "connect", "ssid": "Nope", "password": None}))
    assert sent[-1]["error"] == "not_found"
    run(s.handle({"op": "connect", "ssid": "Home-2.4G", "password": "sleepai123"}))
    last = sent[-1]
    assert last["status"] == "connected" and last["device_id"] == "sleepai-t" and last["port"] == 8000 and last["ip"]
    assert hits == [1]


def test_nmcli_parsing():
    assert split_terse(r"Office\:2F:40:WPA2:2412 MHz") == ["Office:2F", "40", "WPA2", "2412 MHz"]
    text = "\n".join([
        "Home:70:WPA2:2437 MHz",
        "Home:85:WPA2:2462 MHz",        # 같은 이름은 센 쪽
        "Home-5G:90:WPA2:5180 MHz",     # 5GHz는 뺀다
        ":60:WPA2:2412 MHz",            # 숨은 망
        r"Back\\slash:30::2412 MHz",    # 열린 망
        "Corp:50:WPA2 802.1X:2412 MHz",
    ])
    assert parse_scan(text) == [
        {"ssid": "Home", "signal": 85, "secure": True},
        {"ssid": "Corp", "signal": 50, "secure": True, "enterprise": True},
        {"ssid": "Back\\slash", "signal": 30, "secure": False},
    ]
    assert classify_error("Error: Connection activation failed: Secrets were required, but not provided.") == "auth_failed"
    assert classify_error("Error: No network with SSID 'x' found.") == "not_found"


if __name__ == "__main__":
    tests = [(n, f) for n, f in globals().items() if n.startswith("test_")]
    for name, f in tests:
        f()
        print("ok", name)
    print(f"{len(tests)} passed")
