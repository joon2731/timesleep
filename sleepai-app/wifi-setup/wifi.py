"""Wi-Fi 다루기. 라즈베리파이 OS(Bookworm 이후)의 NetworkManager(nmcli)와 개발용 가짜 구현."""
from __future__ import annotations

import asyncio
import logging
import socket

log = logging.getLogger("wifi")

CONNECT_TIMEOUT_S = 40


def split_terse(line: str) -> list[str]:
    """`nmcli -t` 한 줄을 나눈다. 값 안의 ':'는 '\\:', '\\'는 '\\\\'로 온다."""
    out, cur, esc = [], [], False
    for ch in line:
        if esc:
            cur.append(ch)
            esc = False
        elif ch == "\\":
            esc = True
        elif ch == ":":
            out.append("".join(cur))
            cur = []
        else:
            cur.append(ch)
    out.append("".join(cur))
    return out


def parse_scan(text: str) -> list[dict]:
    """`nmcli -t -f SSID,SIGNAL,SECURITY,FREQ device wifi list` 결과에서 2.4GHz 망만, 이름별로 가장 센 것 하나씩."""
    best: dict[str, dict] = {}
    for line in text.splitlines():
        parts = split_terse(line)
        if len(parts) < 4 or not parts[0]:
            continue
        ssid, signal, security, freq = parts[0], parts[1], parts[2].strip(), parts[3]
        try:
            mhz = int(freq.split()[0])
            sig = int(signal)
        except (ValueError, IndexError):
            continue
        if mhz >= 3000:  # Pi Zero 2 W는 2.4GHz만 쓴다
            continue
        net = {"ssid": ssid, "signal": sig, "secure": bool(security) and security != "--"}
        if "802.1X" in security:
            net["enterprise"] = True
        if ssid not in best or best[ssid]["signal"] < sig:
            best[ssid] = net
    return sorted(best.values(), key=lambda n: -n["signal"])


def classify_error(text: str) -> str:
    t = text.lower()
    if "secrets were required" in t or "802-11-wireless-security" in t or "psk" in t or "password" in t:
        return "auth_failed"
    if "no network with ssid" in t or "not found" in t:
        return "not_found"
    if "timeout" in t or "timed out" in t:
        return "timeout"
    return "unknown"


class NmcliBackend:
    def __init__(self, ifname: str | None = None) -> None:
        self.ifname = ifname

    async def _run(self, *args: str, timeout: float = 20) -> tuple[int, str, str]:
        proc = await asyncio.create_subprocess_exec(
            "nmcli", *args, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
        try:
            out, err = await asyncio.wait_for(proc.communicate(), timeout)
        except asyncio.TimeoutError:
            proc.kill()
            return 124, "", "timeout"
        return proc.returncode or 0, out.decode(errors="replace"), err.decode(errors="replace")

    async def _wifi_device(self) -> tuple[str | None, str | None]:
        """(인터페이스 이름, 상태)"""
        _, out, _ = await self._run("-t", "-f", "DEVICE,TYPE,STATE", "device")
        for line in out.splitlines():
            dev, typ, state = (split_terse(line) + ["", "", ""])[:3]
            if typ == "wifi" and (self.ifname is None or dev == self.ifname):
                return dev, state
        return None, None

    async def status(self) -> dict:
        dev, state = await self._wifi_device()
        if not dev or state != "connected":
            return {"connected": False, "ssid": None, "ip": None}
        _, out, _ = await self._run("-t", "-f", "ACTIVE,SSID", "device", "wifi", "list", "ifname", dev, "--rescan", "no")
        ssid = next((split_terse(l)[1] for l in out.splitlines() if l.startswith("yes:")), None)
        _, out, _ = await self._run("-g", "IP4.ADDRESS", "device", "show", dev)
        ip = out.strip().split("|")[0].strip().split("/")[0] or None
        return {"connected": True, "ssid": ssid, "ip": ip}

    async def scan(self) -> list[dict]:
        args = ["-t", "-f", "SSID,SIGNAL,SECURITY,FREQ", "device", "wifi", "list", "--rescan", "yes"]
        if self.ifname:
            args += ["ifname", self.ifname]
        _, out, err = await self._run(*args, timeout=30)
        if err.strip():
            log.warning("scan: %s", err.strip())
        return parse_scan(out)

    async def _profiles(self) -> set[str]:
        _, out, _ = await self._run("-t", "-f", "NAME", "connection", "show")
        return {split_terse(l)[0] for l in out.splitlines() if l}

    async def connect(self, ssid: str, password: str | None) -> dict:
        before = await self._profiles()
        # 비밀번호가 명령 인자로 넘어가 잠깐 프로세스 목록에 보인다. 프로토타입 한계 (README 참고)
        args = ["--wait", str(CONNECT_TIMEOUT_S), "device", "wifi", "connect", ssid]
        if password:
            args += ["password", password]
        if self.ifname:
            args += ["ifname", self.ifname]
        code, out, err = await self._run(*args, timeout=CONNECT_TIMEOUT_S + 10)
        if code == 0:
            st = await self.status()
            return {"ok": True, "ip": st.get("ip")}
        log.warning("connect %r failed (%s): %s", ssid, code, (err or out).strip())
        # 실패하면서 새로 생긴 프로필은 지운다. 틀린 비밀번호가 남지 않게
        if ssid not in before and ssid in await self._profiles():
            await self._run("connection", "delete", "id", ssid)
        return {"ok": False, "error": "timeout" if code == 124 else classify_error(err or out)}


def local_ip() -> str:
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("10.255.255.255", 1))
        return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        s.close()


class FakeBackend:
    """Wi-Fi를 실제로 바꾸지 않는 개발용 구현. 비밀번호가 FAKE_PASSWORD인 망에만 붙는다.
    연결되면 이 컴퓨터의 IP를 돌려주므로, 같은 컴퓨터의 가짜 보드 서버로 이어서 시험할 수 있다."""

    FAKE_PASSWORD = "sleepai123"
    NETWORKS = [
        {"ssid": "Home-2.4G", "signal": 82, "secure": True},
        {"ssid": "Cafe Free WiFi", "signal": 55, "secure": False},
        {"ssid": "Office:2F", "signal": 40, "secure": True},
    ]

    def __init__(self, delay: float = 2.0) -> None:
        self.delay = delay
        self.connected: str | None = None

    async def status(self) -> dict:
        if not self.connected:
            return {"connected": False, "ssid": None, "ip": None}
        return {"connected": True, "ssid": self.connected, "ip": local_ip()}

    async def scan(self) -> list[dict]:
        await asyncio.sleep(self.delay / 2)
        return list(self.NETWORKS)

    async def connect(self, ssid: str, password: str | None) -> dict:
        await asyncio.sleep(self.delay)
        net = next((n for n in self.NETWORKS if n["ssid"] == ssid), None)
        if net is None:
            return {"ok": False, "error": "not_found"}
        if net["secure"] and password != self.FAKE_PASSWORD:
            return {"ok": False, "error": "auth_failed"}
        self.connected = ssid
        return {"ok": True, "ip": local_ip()}
