# IWR6843ISK-ODS 읽기: 설정 보내기 → 데이터 받기 → 프레임 자르기 → (거리 칸 × 안테나) 복소수
# TI 기본 데모(mmw demo)의 '방위 정적 히트맵' 출력을 읽음 (팀원 1분 데이터와 같은 형식)
#
# 보드는 USB 하나에 포트 2개 (CP2105)
#   설정용(Enhanced, 115200)  → .cfg 명령을 한 줄씩 보냄
#   데이터용(Standard, 921600) → 0.1초마다 프레임이 쏟아져 나옴
#
# 실행
#   연결 시험 (10초):  python iwr_reader.py --test
#   1분 녹화:          python iwr_reader.py --record iwr_test/my_60s.csv --sec 60
#   포트를 직접:       python iwr_reader.py --cli COM5 --data COM6 --test      (Windows)
#                      python3 iwr_reader.py --cli /dev/ttyUSB0 --data /dev/ttyUSB1 --test   (Pi·리눅스)
#   서버에서:          python server.py --source iwr   (이 파일의 IWRReader를 씀)
#
# 설치: pip install pyserial

import argparse
import struct
import sys
import threading
import time

import numpy as np

# Windows에서 결과를 파일로 저장(>)할 때 한글·기호가 깨지지 않게
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

MAGIC = bytes([2, 1, 4, 3, 6, 5, 8, 7])     # 프레임 시작 표시 (매직 워드)
HEADER_LEN = 40                              # 매직 8 + uint32 8개 (SDK 3.x)
TLV_AZIMUTH_STATIC_HEATMAP = 4               # 칸 × 가상 안테나 복소수 (int16 허수, int16 실수)
MAX_LOSS = 240                               # 잘린 프레임을 살려 볼 때 허용하는 빠진 바이트 수 (12/14 실측: 1~80바이트)
RANGE_STEP_DEFAULT = 0.0872


# ---------------------------------------------------------------- 설정 파일 읽기
def read_cfg(path):
    """cfg에서 명령 줄과 필요한 숫자(거리 칸 수, 초당 프레임, 안테나 수, 칸 간격)를 꺼냄"""
    lines, info = [], {}
    with open(path, encoding="utf-8") as f:
        for raw in f:
            line = raw.strip()
            if not line or line.startswith("%"):
                continue
            lines.append(line)
            p = line.split()
            if p[0] == "channelCfg":
                rx, tx = int(p[1]), int(p[2])
                info["n_rx"] = bin(rx).count("1")
                info["n_tx_azim"] = bin(tx & 0b101).count("1")     # TX0·TX2 = 방위(가로) 안테나
            elif p[0] == "profileCfg":
                slope, n_adc, rate = float(p[8]), int(p[10]), float(p[11])
                info["n_range"] = 1 << (n_adc - 1).bit_length()     # 2의 거듭제곱으로 올림
                bw = slope * 1e12 * n_adc / (rate * 1e3)            # Hz
                info["range_step"] = 3e8 / (2 * bw) * n_adc / info["n_range"]
            elif p[0] == "frameCfg":
                info["sfreq"] = 1000.0 / float(p[5])
    info["n_ant"] = info.get("n_rx", 4) * info.get("n_tx_azim", 2)
    return lines, info


# ---------------------------------------------------------------- 프레임 자르기
class FrameParser:
    """바이트를 계속 넣으면 완성된 프레임마다 (프레임 번호, 복소수 (칸, 안테나) 또는 None)을 돌려줌"""

    def __init__(self, n_range, n_ant):
        self.buf = bytearray()
        self.n_range, self.n_ant = n_range, n_ant
        self.bad = 0                       # 깨진 프레임 수
        self.cut = 0                       # 중간에 바이트가 빠져 버린 프레임 수
        self.saved = 0                     # 바이트가 빠졌지만 히트맵은 온전해서 살린 프레임 수
        self.hm_at = None                  # 온전한 프레임에서 본 히트맵 자리: (프레임 길이, 내용 시작, TLV 길이)

    def feed(self, data):
        self.buf += data
        out = []
        while True:
            i = self.buf.find(MAGIC)
            if i < 0:
                del self.buf[:-7]          # 매직 워드가 잘려 걸쳐 있을 수 있어 7바이트는 남김
                return out
            if i:
                del self.buf[:i]           # 매직 워드 앞 쓰레기 버림
            if len(self.buf) < HEADER_LEN:
                return out
            _ver, total, _plat, frame_no, _cyc, _nobj, n_tlv, _sub = struct.unpack_from("<8I", self.buf, 8)
            if total < HEADER_LEN or total > 1 << 20:
                self.bad += 1
                del self.buf[:8]
                continue
            if len(self.buf) < total + 8:      # 다음 프레임의 시작 표시까지 와야 이 프레임이 온전한지 확인 가능
                return out
            if self.buf[total:total + 8] != MAGIC:
                # 이 프레임 끝 바로 뒤가 다음 프레임 시작이 아님 = 길이가 안 맞는 프레임 (중간에 바이트가 빠지면서
                # 다음 프레임의 시작 표시까지 같이 잘린 경우 등). 이런 프레임은 값이 엉망이라 버리고 다음 시작 표시로 이동
                j = self.buf.find(MAGIC, 8)
                hm = self._salvage(j, total) if 0 < j < total else None
                if hm is not None:
                    self.saved += 1
                    out.append((frame_no, hm))
                else:
                    self.cut += 1
                if j < 0:
                    del self.buf[:-7]
                    return out
                del self.buf[:j]
                continue
            j = self.buf.find(MAGIC, 8, total)
            if j >= 0:                     # 다음 프레임 시작이 이 프레임 안에 있음 = 도중에 바이트가 빠진 프레임
                hm = self._salvage(j, total)   # (Pi 3 USB가 조각을 흘림 · 12/6 실측) → 히트맵이 온전하면 살리고, 아니면 버림
                if hm is not None:
                    self.saved += 1
                    out.append((frame_no, hm))
                else:
                    self.cut += 1
                del self.buf[:j]
                continue
            pkt = bytes(self.buf[:total])
            del self.buf[:total]
            out.append((frame_no, self._heatmap(pkt, n_tlv)))

    def _heatmap(self, pkt, n_tlv):
        pos = HEADER_LEN
        for _ in range(n_tlv):
            if pos + 8 > len(pkt):
                break
            t, length = struct.unpack_from("<2I", pkt, pos)
            pos += 8
            if t == TLV_AZIMUTH_STATIC_HEATMAP:
                n = self.n_range * self.n_ant
                if length < n * 4:
                    self.bad += 1
                    return None
                self.hm_at = (len(pkt), pos, length)
                v = np.frombuffer(pkt, dtype="<i2", count=n * 2, offset=pos).reshape(self.n_range, self.n_ant, 2)
                return v[:, :, 1].astype(np.float32) + 1j * v[:, :, 0].astype(np.float32)   # (실수, 허수) 순서로
            pos += length
        return None

    def _salvage(self, j, total):
        """바이트가 빠져 짧아진 프레임(실제 길이 j < 머리의 total)에서 히트맵만 살림. 못 살리면 None.

        Pi 3에서는 프레임마다 앞쪽 한 곳(12/14 실측: 160바이트째)에서 1~80바이트가 빠지는 일이 프레임 셋 중 하나꼴로 있다.
        빠진 자리가 히트맵보다 앞이면 히트맵은 온전하고, 빠진 만큼(m) 앞으로 당겨져 있을 뿐이다.
        당겨진 자리에 히트맵 TLV 머리(종류 4, 길이)가 정확히 있으면 그 뒤를 히트맵으로 읽는다(머리가 안 맞으면 히트맵 안에서 빠진 것 → 버림).
        히트맵이 프레임 맨 앞에 오는 설정(guiMonitor에서 히트맵만 켬)에서는 빠지는 자리가 히트맵 안이라 살릴 수 없다.
        거리 세기·잡음 출력을 같이 켜면(guiMonitor -1 0 1 1 1 0 0) 그 둘이 앞에 와서 빠지는 자리를 대신 맞는다."""
        if self.hm_at is None or self.hm_at[0] != total:
            return None
        m = total - j
        _, pos, length = self.hm_at
        q = pos - m
        n = self.n_range * self.n_ant
        if not (0 < m <= MAX_LOSS) or q - 8 < HEADER_LEN or q + n * 4 > j:
            return None
        if struct.unpack_from("<2I", self.buf, q - 8) != (TLV_AZIMUTH_STATIC_HEATMAP, length):
            return None
        v = np.frombuffer(bytes(self.buf[q:q + n * 4]), dtype="<i2").reshape(self.n_range, self.n_ant, 2)
        return v[:, :, 1].astype(np.float32) + 1j * v[:, :, 0].astype(np.float32)


# ---------------------------------------------------------------- 포트 찾기
def find_ports():
    """CP2105의 Enhanced = 설정용, Standard = 데이터용. 못 찾으면 리눅스 기본 이름"""
    try:
        from serial.tools import list_ports
        cli = data = None
        for p in list_ports.comports():
            d = f"{p.description} {p.interface or ''}"
            if "Enhanced" in d:
                cli = p.device
            elif "Standard" in d:
                data = p.device
        if cli and data:
            return cli, data
        usb = sorted(p.device for p in list_ports.comports() if "USB" in p.device or "ACM" in p.device)
        if len(usb) >= 2:
            return usb[0], usb[1]
    except Exception:
        pass
    return "/dev/ttyUSB0", "/dev/ttyUSB1"


# ---------------------------------------------------------------- 읽기 본체
class IWRReader:
    def __init__(self, cli=None, data=None, cfg="iwr_sleep_20hz.cfg", verbose=True):
        import serial
        self.lines, self.info = read_cfg(cfg)
        self.sfreq = self.info.get("sfreq", 10.0)
        self.n_range, self.n_ant = self.info.get("n_range", 128), self.info["n_ant"]
        self.range_step = self.info.get("range_step", RANGE_STEP_DEFAULT)
        if not (cli and data):
            auto_cli, auto_data = find_ports()
            cli, data = cli or auto_cli, data or auto_data
        self.verbose = verbose
        self.cli = serial.Serial(cli, 115200, timeout=0.3)
        self.data = serial.Serial(data, 921600, timeout=0.05)
        self.parser = FrameParser(self.n_range, self.n_ant)
        if verbose:
            print(f"포트: 설정 {cli} · 데이터 {data} · 거리 칸 {self.n_range} × 안테나 {self.n_ant} · "
                  f"칸 {self.range_step * 100:.1f}cm · 초당 {self.sfreq:g}프레임")
        self.errors = self.send_cfg()
        self._start_pump()

    # 받기는 따로 도는 스레드가 쉬지 않고 계속 하고, 해석은 꺼내 쓰는 쪽에서 함.
    # (Pi 3에서 읽기+해석을 한 반복문에서 하면 박자를 놓쳐 프레임의 약 30%를 잃었음 · 12/6 실측)
    def _start_pump(self):
        self._q = bytearray()
        self._lock = threading.Lock()
        self._ev = threading.Event()
        self._run = True
        self._pump_t = threading.Thread(target=self._pump, daemon=True)
        self._pump_t.start()

    def _pump(self):
        while self._run:
            try:
                b = self.data.read(8192)
            except Exception:
                break
            if b:
                with self._lock:
                    self._q += b
                self._ev.set()

    def read_bytes(self, timeout=0.2):
        """지금까지 받아 둔 바이트를 모두 꺼냄 (없으면 최대 timeout초 기다림)"""
        self._ev.wait(timeout)
        with self._lock:
            b = bytes(self._q)
            self._q.clear()
            self._ev.clear()
        return b

    def _say(self, line, wait=2.0):
        self.cli.reset_input_buffer()
        self.cli.write((line + "\n").encode())
        reply, t_end = "", time.time() + wait
        while time.time() < t_end:
            reply += self.cli.read(256).decode(errors="ignore")
            if "Done" in reply or "Error" in reply or "not recognized" in reply:
                break
        return reply

    def version(self):
        """보드 펌웨어 정보 (SDK 버전, 칩 이름)"""
        self._say("sensorStop", wait=1.0)
        return self._say("version", wait=2.0)

    def _missing_commands(self):
        """보드가 아는 명령(help) 중 우리 cfg에 없는 것 → 빠진 설정 후보"""
        reply = self._say("help", wait=3.0)
        t_end = time.time() + 2
        while time.time() < t_end:                     # help는 길어서 끝까지 더 받음
            more = self.cli.read(4096).decode(errors="ignore")
            if not more:
                break
            reply += more
        known = {ln.split()[0] for ln in self.lines}
        board = []
        for r in reply.replace("\r", "").split("\n"):
            w = r.strip().split()
            if w and w[0].endswith(":") and w[0][0].isalpha():
                name = w[0].rstrip(":")
                if name not in ("Help", "Command", "help", "Error"):
                    board.append(name)
        missing = [c for c in dict.fromkeys(board) if c not in known
                   and c not in ("version", "sensorStart", "sensorStop", "flushCfg", "queryDemoStatus")]
        print("\n보드가 아는 명령 중 우리 설정에 없는 것 (빠진 설정 후보):")
        print("        " + (", ".join(missing) if missing else "(없음)"))
        print("보드의 help 전체:")
        for r in reply.replace("\r", "").split("\n"):
            if r.strip():
                print(f"        {r.rstrip()}")

    def send_cfg(self):
        errors = []
        if self.verbose:
            print("보드 펌웨어:")
            for r in self.version().replace("\r", "").split("\n"):
                if r.strip() and r.strip() not in ("version", "sensorStop"):
                    print(f"        {r.strip()}")
        for line in self.lines:
            reply = self._say(line)
            ok = "Done" in reply or line.startswith("sensorStop") and "Error" not in reply
            if self.verbose:
                print(f"  {'OK ' if ok else '?? '} {line[:60]}")
                if not ok:                                   # 보드가 한 말을 줄이지 않고 그대로
                    for r in reply.replace("\r", "").split("\n"):
                        if r.strip() and r.strip() != line:
                            print(f"        보드: {r.strip()}")
            if not ok:
                errors.append((line, reply.strip()))
            time.sleep(0.02)
        if errors and self.verbose:
            self._missing_commands()
        self.data.reset_input_buffer()
        self.parser.buf.clear()
        return errors

    def frames(self):
        """(프레임 번호, (칸, 안테나) 복소수 또는 None) 를 계속 내놓음"""
        while True:
            for item in self.parser.feed(self.read_bytes()):
                yield item

    def seconds(self):
        """server.py용: 1초마다 (프레임 배열 (n, 칸, 안테나), 정상 여부)"""
        buf, t_end = [], time.time() + 1
        last_ok = time.time()
        prev, prev_no = None, None
        self.filled = 0
        while True:
            for no, hm in self.parser.feed(self.read_bytes()):
                if hm is None:
                    continue
                # 버린 프레임 자리(번호가 2~5칸 건너뜀)는 앞뒤 프레임 사이 값으로 채워 0.05초 간격을 유지
                if prev is not None and 1 < no - prev_no <= 5:
                    g = no - prev_no
                    for k in range(1, g):
                        buf.append(prev + (hm - prev) * (k / g))
                    self.filled += g - 1
                buf.append(hm)
                prev, prev_no = hm, no
                last_ok = time.time()
            if time.time() >= t_end:
                ok = time.time() - last_ok < 3
                yield (np.array(buf) if buf else np.empty((0, self.n_range, self.n_ant), complex)), ok
                buf, t_end = [], t_end + 1

    def stop(self):
        self._run = False
        if getattr(self, "_pump_t", None):
            self._pump_t.join(timeout=1)
        try:
            self._say("sensorStop", wait=1.0)
        finally:
            self.cli.close()
            self.data.close()


# ---------------------------------------------------------------- 녹화 (팀원 CSV와 같은 형식)
def write_csv(path, frames, range_step, period):
    import pandas as pd
    rows = []
    for k, hm in enumerate(frames):
        nb, na = hm.shape
        b, a = np.meshgrid(np.arange(nb), np.arange(na), indexing="ij")
        re, im = hm.real.ravel().astype(int), hm.imag.ravel().astype(int)
        rows.append(pd.DataFrame({
            "t_s": round(k * period, 3), "frame": k, "bin": b.ravel(), "range_m": np.round(b.ravel() * range_step, 4),
            "ant": a.ravel(), "re": re, "im": im, "mag": np.round(np.hypot(re, im), 1),
            "phase_rad": np.round(np.arctan2(im, re), 4)}))
    pd.concat(rows).to_csv(path, index=False)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--cli", help="설정용 포트 (Enhanced). 생략하면 자동으로 찾음")
    ap.add_argument("--data", help="데이터용 포트 (Standard). 생략하면 자동으로 찾음")
    ap.add_argument("--cfg", default="iwr_sleep_20hz.cfg", help="센서 설정 (기본: 초당 20프레임)")
    ap.add_argument("--test", action="store_true", help="10초 동안 받아서 상태 확인")
    ap.add_argument("--record", help="녹화해서 저장할 CSV 경로")
    ap.add_argument("--sec", type=float, default=60, help="녹화 길이(초)")
    a = ap.parse_args()

    r = IWRReader(a.cli, a.data, a.cfg)
    if r.errors:
        print(f"\n설정 중 {len(r.errors)}줄이 Done이 아니었어요. 위의 ?? 줄을 그대로 알려 주세요.")
    sec = 10 if a.test else a.sec
    got, nums, empty = [], [], 0
    t0 = time.time()
    print(f"\n{sec:g}초 동안 받는 중…")
    try:
        while time.time() - t0 < sec:              # 프레임이 안 와도 정해진 시간이 지나면 끝냄
            for no, hm in r.parser.feed(r.read_bytes()):
                nums.append(no)
                if hm is None:
                    empty += 1
                else:
                    got.append(hm)
    except KeyboardInterrupt:
        pass
    finally:
        r.stop()

    dt = time.time() - t0
    skipped = int(sum(max(0, d - 1) for d in np.diff(nums))) if len(nums) > 1 else 0
    print(f"\n받은 프레임 {len(nums)}개 ({len(nums) / dt:.1f}개/초) · 히트맵 없는 프레임 {empty}개 · "
          f"건너뛴 번호 {skipped}개 · 깨진 프레임 {r.parser.bad}개 · 바이트 빠져 버린 프레임 {r.parser.cut}개 · 살린 프레임 {r.parser.saved}개")
    if got:
        z = np.array(got)
        print(f"히트맵 모양 {z.shape[1:]} (칸 × 안테나)")
        if len(z) >= 20:
            dyn = np.abs(z - z.mean(0)).mean(axis=(0, 2))
            lo, hi = int(0.3 / r.range_step), int(2.5 / r.range_step)
            pb = lo + int(np.argmax(dyn[lo:hi]))
            print(f"움직이는 반사가 가장 센 곳: {pb}번 칸 약 {pb * r.range_step:.2f} m "
                  f"(바닥 잡음의 {dyn[pb] / np.median(dyn):.1f}배)")
    else:
        print("히트맵을 하나도 못 받았어요 → 설정(guiMonitor) 또는 펌웨어를 확인해야 해요")
    if a.record and got:
        write_csv(a.record, got, r.range_step, 1 / r.sfreq)
        print(f"저장: {a.record}  →  python iwr_phase.py {a.record}")


if __name__ == "__main__":
    sys.exit(main())
