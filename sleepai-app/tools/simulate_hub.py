"""SmartThings 허브(Edge Driver)가 하는 일을 PC에서 흉내 내 보드 연동을 확인한다.

1) SSDP M-SEARCH로 보드 찾기  2) /info 확인  3) client=smartthings로 페어링
4) /events 순번 폴링  5) 상태를 바꿔 이벤트가 오는지, smartthings_connected가 켜지는지 확인

사용: python tools/simulate_hub.py [보드IP]
"""
import json
import socket
import sys
import time
import urllib.request

ST = "urn:sleepai:device:board:1"


def ssdp_search(timeout=3.0):
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
    s.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 2)
    s.settimeout(timeout)
    msg = ("M-SEARCH * HTTP/1.1\r\nHOST: 239.255.255.250:1900\r\n"
           'MAN: "ssdp:discover"\r\nMX: 2\r\n' f"ST: {ST}\r\n\r\n")
    s.sendto(msg.encode(), ("239.255.255.250", 1900))
    found = []
    end = time.time() + timeout
    while time.time() < end:
        try:
            data, addr = s.recvfrom(2048)
        except socket.timeout:
            break
        h = {}
        for line in data.decode().split("\r\n")[1:]:
            if ":" in line:
                k, v = line.split(":", 1)
                h[k.strip().upper()] = v.strip()
        if h.get("ST") == ST:
            found.append((addr[0], h.get("LOCATION"), h.get("SLEEPAI-ID")))
    return found


def call(base, method, path, token=None, body=None):
    req = urllib.request.Request(base + path, method=method)
    if token:
        req.add_header("Authorization", "Bearer " + token)
    data = None
    if body is not None:
        data = json.dumps(body).encode()
        req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, data, timeout=5) as r:
            raw = r.read()
            return r.status, json.loads(raw) if raw else None
    except urllib.error.HTTPError as e:
        return e.code, None


def main():
    found = ssdp_search()
    print("SSDP 응답:", found or "없음")
    if len(sys.argv) > 1:
        base = f"http://{sys.argv[1]}:8000"
    elif found:
        base = found[0][1].rsplit("/info", 1)[0]
    else:
        sys.exit("보드를 못 찾음. IP를 인자로 주세요.")

    print("/info:", call(base, "GET", "/info"))
    code, p = call(base, "POST", "/pair", body={"client": "smartthings"})
    print("pair(smartthings):", code)
    st_token = p["token"]
    code, p = call(base, "POST", "/pair", body={"client": "app"})
    app_token = p["token"]

    _, ev = call(base, "GET", "/events", st_token)
    seq = ev["latest_seq"]
    print("시작 순번:", seq)
    _, status = call(base, "GET", "/status", app_token)
    print("smartthings_connected:", status["smartthings_connected"], "state:", status["state"])

    # 상태 바꾸기 (시연용 API) → 허브 폴링에서 이벤트가 보이는지
    for target in ("IN_BED_AWAKE", "AWAY", "IN_BED_AWAKE", "ASLEEP"):
        call(base, "POST", "/dev/state", app_token, {"state": target})
    call(base, "POST", "/dev/alarm", app_token, {"reason": "goal_met"})

    _, ev = call(base, "GET", f"/events?after={seq}", st_token)
    for e in ev["events"]:
        print("  이벤트", e["seq"], e["type"], e["payload"])

    # 앱 토큰 폐기 테스트용 API가 허브 토큰은 남기는지
    call(base, "POST", "/dev/revoke-tokens", app_token)
    code, _ = call(base, "GET", f"/events?after={ev['latest_seq']}", st_token)
    print("앱 토큰 폐기 후 허브 토큰:", code)

    # 정리: 테스트 허브 토큰 해제 (실제 허브가 페어링할 자리를 비움)
    code, _ = call(base, "DELETE", "/pair", st_token)
    print("허브 토큰 해제:", code)


if __name__ == "__main__":
    main()
