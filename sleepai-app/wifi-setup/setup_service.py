#!/usr/bin/env python3
"""sleep ai 처음 설치용 BLE Wi-Fi 설정 서비스 (ADR-0006, 연결 계획 6단계).

보드가 Wi-Fi에 연결돼 있지 않으면 BLE로 광고하고, 앱이 보낸 Wi-Fi 정보로 접속한다.
가짜 보드 서버(mock-board)와 따로 도는 프로세스라 실제 보드 소프트웨어로 그대로 옮길 수 있다.

  python setup_service.py                 라즈베리파이: Wi-Fi가 없을 때만 광고 (nmcli)
  python setup_service.py --mode always   Wi-Fi가 있어도 광고 (시연·개발)
  python setup_service.py --fake          Wi-Fi를 바꾸지 않는 가짜 구현 (Mac 개발용)
"""
from __future__ import annotations

import argparse
import asyncio
import hashlib
import logging
import logging.handlers
import os
import secrets
import socket
import time
from pathlib import Path

from protocol import Lockout, SetupSession
from wifi import FakeBackend, NmcliBackend

log = logging.getLogger("setup")

CHECK_INTERVAL_S = 10
KEEP_AFTER_CONNECT_S = 30  # 접속 결과를 앱이 받을 시간


def identity() -> dict:
    # 가짜 보드 서버(mock-board/server.py)와 같은 규칙이어야 앱이 같은 보드로 알아본다
    host = socket.gethostname()
    return {
        "device_id": os.environ.get("SLEEPAI_DEVICE_ID") or f"sleepai-{host}",
        "name": os.environ.get("SLEEPAI_NAME") or f"sleep ai ({host})",
        "port": int(os.environ.get("SLEEPAI_PORT", "8000")),
    }


def ble_name(device_id: str) -> str:
    # 광고 공간(31바이트)에 서비스 UUID(18바이트)와 함께 들어가도록 짧게
    return "sleepai-" + hashlib.sha1(device_id.encode()).hexdigest()[:4]


def load_code(path: Path) -> str:
    """보드 라벨에 인쇄할 페어링 코드. 없으면 6자리를 만들어 저장한다.
    연결 계획 2단계에서 /pair도 같은 파일을 읽게 한다."""
    if path.exists():
        code = path.read_text().strip()
        if code.isdigit() and len(code) == 6:
            return code
        log.warning("%s 형식이 이상해 새로 만든다", path)
    path.parent.mkdir(parents=True, exist_ok=True)
    code = f"{secrets.randbelow(10**6):06d}"
    path.write_text(code + "\n")
    path.chmod(0o600)
    log.info("페어링 코드를 새로 만들었다: %s (%s)", code, path)
    return code


async def run(args: argparse.Namespace) -> None:
    from ble import BleLink  # bless가 없는 환경에서도 --help와 시험은 되도록

    info = identity()
    backend = FakeBackend() if args.fake else NmcliBackend(args.ifname)
    code = load_code(Path(args.code_file))
    lock = Lockout()
    connected_at = [0.0]

    def make_session(send):
        s = SetupSession(backend, info, code, lock, send)
        s.on_connected = lambda: connected_at.__setitem__(0, time.monotonic())
        return s

    log.info("device_id=%s, BLE 이름=%s, 방식=%s", info["device_id"], ble_name(info["device_id"]),
             "fake" if args.fake else "nmcli")
    link: BleLink | None = None
    try:
        while True:
            st = await backend.status()
            recent = time.monotonic() - connected_at[0] < KEEP_AFTER_CONNECT_S
            want = args.mode == "always" or not st["connected"] or recent
            if want and link is None:
                link = BleLink(ble_name(info["device_id"]), make_session)
                await link.start()
            elif not want and link is not None and not link.session.busy:
                log.info("Wi-Fi 연결됨(%s, %s)", st["ssid"], st["ip"])
                await link.stop()
                link = None
            await asyncio.sleep(CHECK_INTERVAL_S)
    finally:
        if link:
            await link.stop()


def main() -> None:
    here = Path(__file__).parent
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--mode", choices=["auto", "always"], default="auto",
                   help="auto: Wi-Fi가 없을 때만 광고 (기본), always: 항상 광고")
    p.add_argument("--fake", action="store_true", help="Wi-Fi를 실제로 바꾸지 않는다 (비밀번호 sleepai123)")
    p.add_argument("--ifname", default=None, help="Wi-Fi 인터페이스 (기본: 첫 Wi-Fi 장치)")
    p.add_argument("--code-file", default=os.environ.get(
        "SLEEPAI_PAIRING_CODE_FILE", str(here / "data" / "pairing_code")))
    args = p.parse_args()
    fmt = "%(asctime)s %(name)s %(message)s"
    logging.basicConfig(level=logging.INFO, format=fmt)
    # 보드 journal은 재부팅하면 지워질 수 있어 파일에도 남긴다 (비밀번호는 기록하지 않는다)
    log_path = Path(args.code_file).parent / "setup.log"
    log_path.parent.mkdir(parents=True, exist_ok=True)
    fh = logging.handlers.RotatingFileHandler(log_path, maxBytes=200_000, backupCount=1, encoding="utf-8")
    fh.setFormatter(logging.Formatter(fmt))
    logging.getLogger().addHandler(fh)
    try:
        asyncio.run(run(args))
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
