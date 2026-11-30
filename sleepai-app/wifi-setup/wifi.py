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
    """nmcli 오류 문구를 앱에 보낼 이유로 바꾼다. 확실한 경우만 비밀번호 오류로 본다."""
    t = text.lower()
    if "secrets were required" in t or "no secrets" in t or "4-way handshake" in t:
        return "auth_failed"
    if "psk: property is invalid" in t:
        return "bad_password"
    if "no network with ssid" in t or "could not be found" in t or "not found" in t:
        return "not_found"
    if "timeout" in t or "timed out" in t:
        return "timeout"
    return "unknown"


PROFILE = "sleepai-wifi"  # 앱으로 설정한 Wi-Fi는 이 이름의 프로필 하나로 관리한다


def key_mgmt_for(security: str | None, password: str | None) -> str | None:
    """검색 결과의 SECURITY 값으로 key-mgmt를 정한다. 모르면(숨은 망) 비밀번호 유무로 판단."""
    sec = (security or "").upper()
    if "802.1X" in sec:
        raise ValueError("unsupported")
    if "WPA3" in sec and "WPA2" not in sec and "WPA1" not in sec:
        return "sae"
    if sec and sec != "--":
        return "wpa-psk"
    return "wpa-psk" if password else None


def add_profile_args(dev: str, ssid: str, password: str | None, key_mgmt: str | None, hidden: bool) -> list[str]:
    args = ["connection", "add", "type", "wifi", "ifname", dev, "con-name", PROFILE, "ssid", ssid,
            "connection.autoconnect", "yes", "connection.autoconnect-priority", "10"]
    if hidden:
        args += ["802-11-wireless.hidden", "yes"]
    if key_mgmt:
        args += ["wifi-sec.key-mgmt", key_mgmt, "wifi-sec.psk", password or ""]
    return args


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

    async def _security_of(self, ssid: str) -> str | None:
        """최근 검색 결과에서 이 망의 SECURITY 값. 목록에 없으면(숨은 망) None"""
        _, out, _ = await self._run("-t", "-f", "SSID,SECURITY", "device", "wifi", "list", "--rescan", "no")
        for line in out.splitlines():
            parts = split_terse(line)
            if len(parts) >= 2 and parts[0] == ssid:
                return parts[1]
        return None

    async def connect(self, ssid: str, password: str | None) -> dict:
        """전용 프로필(sleepai-wifi)을 새로 만들어 올린다. 이미 저장된 같은 망의 프로필과 섞이지 않게
        보안 방식을 직접 지정한다(nmcli device wifi connect의 key-mgmt 누락 오류 회피)."""
        dev, _ = await self._wifi_device()
        if not dev:
            return {"ok": False, "error": "unknown", "detail": "no wifi device"}
        security = await self._security_of(ssid)
        try:
            key_mgmt = key_mgmt_for(security, password)
        except ValueError:
            return {"ok": False, "error": "unsupported"}
        if key_mgmt and not password:
            return {"ok": False, "error": "auth_failed"}

        await self._run("connection", "delete", "id", PROFILE)  # 이전 설정이 있으면 지운다
        # 비밀번호가 명령 인자로 넘어가 잠깐 프로세스 목록에 보인다. 프로토타입 한계 (README 참고)
        code, out, err = await self._run(*add_profile_args(dev, ssid, password, key_mgmt, security is None))
        if code != 0:
            return self._fail("add", ssid, code, err or out)
        code, out, err = await self._run("--wait", str(CONNECT_TIMEOUT_S), "connection", "up", "id", PROFILE,
                                         timeout=CONNECT_TIMEOUT_S + 10)
        if code != 0:
            await self._run("connection", "delete", "id", PROFILE)  # 틀린 비밀번호가 남지 않게
            r = self._fail("up", ssid, code, err or out)
            return {**r, "error": "timeout"} if code == 124 else r
        st = await self.status()
        log.info("connect %r ok (key-mgmt=%s, ip=%s)", ssid, key_mgmt, st.get("ip"))
        return {"ok": True, "ip": st.get("ip")}

    @staticmethod
    def _fail(step: str, ssid: str, code: int, text: str) -> dict:
        msg = " ".join(text.split())[:300]
        log.warning("connect %r %s failed (%s): %s", ssid, step, code, msg)
        return {"ok": False, "error": classify_error(msg), "detail": msg[:120]}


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
