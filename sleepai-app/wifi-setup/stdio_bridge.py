#!/usr/bin/env python3
"""시험용: BLE 대신 표준 입출력으로 같은 프로토콜을 돌린다.

한 줄에 BLE 조각 하나를 16진수로 주고받는다. stdin = RX 쓰기, stdout = TX 알림.
앱 쪽 wifiSetup.ts를 Node에서 이 프로세스에 붙여 두 언어의 구현이 맞는지 확인한다.
Wi-Fi는 FakeBackend(비밀번호 sleepai123)를 쓰고, 페어링 코드는 SLEEPAI_TEST_CODE(기본 123456)다.
"""
from __future__ import annotations

import asyncio
import os
import sys

from protocol import Lockout, Reassembler, SetupSession, chunks, encode
from wifi import FakeBackend


async def main() -> None:
    info = {"device_id": "sleepai-test", "name": "sleep ai (test)", "port": 8000}

    async def send(msg: dict) -> None:
        for part in chunks(encode(msg)):
            sys.stdout.write(part.hex() + "\n")
        sys.stdout.flush()

    session = SetupSession(FakeBackend(delay=0.2), info, os.environ.get("SLEEPAI_TEST_CODE", "123456"),
                           Lockout(), send)
    rx = Reassembler()
    loop = asyncio.get_running_loop()
    reader = asyncio.StreamReader()
    await loop.connect_read_pipe(lambda: asyncio.StreamReaderProtocol(reader), sys.stdin)
    while line := await reader.readline():
        for msg in rx.feed(bytes.fromhex(line.decode().strip())):
            await session.handle(msg)


if __name__ == "__main__":
    asyncio.run(main())
