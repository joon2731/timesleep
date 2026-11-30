"""bless로 BLE GATT 서버를 연다. 라즈베리파이는 BlueZ, Mac은 CoreBluetooth를 쓴다.

서비스 하나에 특성 두 개: RX(앱 → 보드 쓰기), TX(보드 → 앱 알림). 메시지 형식은 protocol.py.
UUID는 앱 app/src/wifiSetup.ts와 같아야 한다.
"""
from __future__ import annotations

import asyncio
import logging
from typing import Callable

from bless import (  # type: ignore
    BlessGATTCharacteristic,
    BlessServer,
    GATTAttributePermissions,
    GATTCharacteristicProperties,
)

from protocol import Reassembler, SetupSession, Send, chunks, encode

SERVICE_UUID = "6725aa1a-f7c8-4477-80c2-2f2295eae00f"
RX_UUID = "6725aa1b-f7c8-4477-80c2-2f2295eae00f"
TX_UUID = "6725aa1c-f7c8-4477-80c2-2f2295eae00f"

log = logging.getLogger("ble")


class BleLink:
    def __init__(self, name: str, make_session: Callable[[Send], SetupSession]) -> None:
        self.name = name
        self.session = make_session(self.send)
        self.rx = Reassembler()
        self.queue: asyncio.Queue[bytes] = asyncio.Queue()
        self.server: BlessServer | None = None
        self.tasks: list[asyncio.Task] = []

    async def start(self) -> None:
        loop = asyncio.get_running_loop()
        self.loop = loop
        server = BlessServer(name=self.name, loop=loop)
        server.read_request_func = self._on_read
        server.write_request_func = self._on_write
        await server.add_new_service(SERVICE_UUID)
        await server.add_new_characteristic(
            SERVICE_UUID, RX_UUID,
            GATTCharacteristicProperties.write | GATTCharacteristicProperties.write_without_response,
            None, GATTAttributePermissions.writeable)
        await server.add_new_characteristic(
            SERVICE_UUID, TX_UUID,
            GATTCharacteristicProperties.notify | GATTCharacteristicProperties.read,
            bytearray(), GATTAttributePermissions.readable)
        # Mac에서는 광고 공간이 좁아 이름보다 서비스 UUID를 먼저 넣는다. 앱이 UUID로 찾기 때문
        await server.start(prioritize_local_name=False)
        self.server = server
        self.tasks = [loop.create_task(self._pump()), loop.create_task(self._watch_connection())]
        log.info("광고 시작: %s (service %s)", self.name, SERVICE_UUID)

    async def stop(self) -> None:
        for t in self.tasks:
            t.cancel()
        if self.server:
            await self.server.stop()
            self.server = None
        log.info("광고 중지")

    def _on_read(self, characteristic: BlessGATTCharacteristic, **_kw) -> bytearray:
        return characteristic.value or bytearray()

    def _on_write(self, characteristic: BlessGATTCharacteristic, value, **_kw) -> None:
        if str(characteristic.uuid).lower() != RX_UUID:
            return
        # BlueZ는 이벤트 루프 안에서, CoreBluetooth는 다른 스레드에서 부를 수 있다
        self.loop.call_soon_threadsafe(self.queue.put_nowait, bytes(value))

    async def _pump(self) -> None:
        while True:
            data = await self.queue.get()
            for msg in self.rx.feed(data):
                log.info("받음: op=%s", msg.get("op"))  # 비밀번호가 있으므로 내용은 남기지 않는다
                try:
                    await self.session.handle(msg)
                except Exception:  # 한 요청의 실패로 서버가 멈추지 않게
                    log.exception("요청 처리 실패")
                    await self.send({"op": msg.get("op"), "error": "internal"})

    async def _watch_connection(self) -> None:
        """연결이 끊기면 인증과 받던 조각을 버린다."""
        was = False
        while True:
            await asyncio.sleep(2)
            try:
                now = await self.server.is_connected() if self.server else False
            except Exception:
                continue
            if was and not now:
                log.info("앱 연결 끊김")
                self.session.reset()
                self.rx = Reassembler()
            was = now

    async def send(self, msg: dict) -> None:
        if not self.server:
            return
        log.info("보냄: op=%s %s", msg.get("op"), msg.get("status") or msg.get("error") or "")
        for part in chunks(encode(msg)):
            ch = self.server.get_characteristic(TX_UUID)
            ch.value = bytearray(part)
            # 보내기 큐가 차면 False가 온다(CoreBluetooth). 잠깐 쉬고 다시 보낸다
            for _ in range(50):
                if self.server.update_value(SERVICE_UUID, TX_UUID) is not False:
                    break
                await asyncio.sleep(0.02)
            await asyncio.sleep(0.01)
