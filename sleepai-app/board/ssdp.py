"""SSDP 응답기. SmartThings 허브(Edge Driver)가 같은 Wi-Fi에서 보드를 찾게 한다.

허브가 239.255.255.250:1900으로 M-SEARCH를 보내면, 검색 대상(ST)이
SEARCH_TARGET 또는 ssdp:all일 때 보드 주소(LOCATION=/info)를 유니캐스트로 답한다.
표준 라이브러리만 쓰고, 별도 스레드 하나에서 돈다.
"""
from __future__ import annotations

import logging
import socket
import struct
import threading

log = logging.getLogger("sleepai.ssdp")

SSDP_ADDR = "239.255.255.250"
SSDP_PORT = 1900
SEARCH_TARGET = "urn:sleepai:device:board:1"


def _local_ip_for(peer_ip: str) -> str:
    """peer에게 닿는 경로의 내 IP (Wi-Fi 주소)."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect((peer_ip, 9))
        return s.getsockname()[0]
    finally:
        s.close()


def _parse(data: bytes) -> tuple[str, dict[str, str]]:
    lines = data.decode("utf-8", "replace").split("\r\n")
    headers: dict[str, str] = {}
    for line in lines[1:]:
        if ":" in line:
            k, v = line.split(":", 1)
            headers[k.strip().upper()] = v.strip()
    return lines[0].strip(), headers


class SSDPResponder:
    def __init__(self, device_id: str, http_port: int, name: str):
        self.device_id = device_id
        self.http_port = http_port
        self.name = name
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        self._thread = threading.Thread(target=self._run, name="ssdp", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    def _response(self, local_ip: str) -> bytes:
        return (
            "HTTP/1.1 200 OK\r\n"
            "CACHE-CONTROL: max-age=1800\r\n"
            "EXT:\r\n"
            f"LOCATION: http://{local_ip}:{self.http_port}/info\r\n"
            "SERVER: Linux/6 UPnP/1.1 sleepai/0.1\r\n"
            f"ST: {SEARCH_TARGET}\r\n"
            f"USN: uuid:{self.device_id}::{SEARCH_TARGET}\r\n"
            f"SLEEPAI-ID: {self.device_id}\r\n"
            "\r\n"
        ).encode()

    def _run(self) -> None:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            sock.bind(("", SSDP_PORT))
            mreq = struct.pack("4s4s", socket.inet_aton(SSDP_ADDR), socket.inet_aton("0.0.0.0"))
            sock.setsockopt(socket.IPPROTO_IP, socket.IP_ADD_MEMBERSHIP, mreq)
        except OSError as e:
            log.error("SSDP 시작 실패: %s", e)
            return
        sock.settimeout(1.0)
        log.info("SSDP 응답기 시작 (ST=%s, port=%d)", SEARCH_TARGET, self.http_port)
        while not self._stop.is_set():
            try:
                data, (ip, port) = sock.recvfrom(2048)
            except socket.timeout:
                continue
            except OSError:
                continue
            start, headers = _parse(data)
            if not start.upper().startswith("M-SEARCH"):
                continue
            st = headers.get("ST", "")
            if st not in (SEARCH_TARGET, "ssdp:all"):
                continue
            try:
                sock.sendto(self._response(_local_ip_for(ip)), (ip, port))
                log.info("SSDP 응답 → %s:%d", ip, port)
            except OSError as e:
                log.warning("SSDP 응답 실패 %s:%d: %s", ip, port, e)
        sock.close()
