// 처음 설치: BLE로 보드에 Wi-Fi 정보를 보낸다 (ADR-0006, 연결 계획 6단계).
// 이 파일은 프로토콜만 다룬다. BLE 연결은 wifiSetupBle.ts, 보드 쪽 구현은 wifi-setup/protocol.py.
// 메시지는 UTF-8 JSON 한 줄 + '\n'을 CHUNK 바이트씩 나눠 주고받는다.

export const SERVICE_UUID = '6725aa1a-f7c8-4477-80c2-2f2295eae00f';
export const RX_UUID = '6725aa1b-f7c8-4477-80c2-2f2295eae00f'; // 앱 → 보드 (쓰기)
export const TX_UUID = '6725aa1c-f7c8-4477-80c2-2f2295eae00f'; // 보드 → 앱 (알림)
export const CHUNK = 180;

/** 조각을 주고받는 통로. BLE 또는 시험용 */
export interface Transport {
  write(data: Uint8Array): Promise<void>;
  onData(cb: (data: Uint8Array) => void): void;
  onClose(cb: () => void): void;
  close(): Promise<void>;
}

export type WifiStatus = { connected: boolean; ssid: string | null; ip: string | null };
export type Hello = { op: 'hello'; proto: number; device_id: string; name: string; port: number; wifi: WifiStatus };
export type Network = { ssid: string; signal: number; secure: boolean; enterprise?: boolean };
export type AuthResult =
  | { op: 'auth'; ok: true }
  | { op: 'auth'; ok: false; error: 'bad_code'; remaining: number }
  | { op: 'auth'; ok: false; error: 'locked'; retry_after: number };
export type ConnectResult =
  | { op: 'connect'; status: 'connected'; ssid: string; ip: string | null; port: number; device_id: string }
  | { op: 'connect'; status: 'failed'; ssid?: string; error: string; detail?: string };

type Msg = { op?: string | null; error?: string; status?: string; [k: string]: unknown };

export class SetupError extends Error {
  constructor(public code: string) { super(code); }
}

const enc = new TextEncoder();
const dec = new TextDecoder();

type Waiter = {
  op: string;
  accept: (m: Msg) => boolean;
  resolve: (m: Msg) => void;
  reject: (e: Error) => void;
  timer: ReturnType<typeof setTimeout>;
};

export class SetupLink {
  private buf = new Uint8Array(0);
  private waiters: Waiter[] = [];
  private closed = false;
  /** 보드가 접속을 시작했다고 알릴 때 (connecting) */
  onProgress: ((m: Msg) => void) | null = null;

  constructor(private t: Transport) {
    t.onData((d) => this.feed(d));
    t.onClose(() => this.fail(new SetupError('disconnected')));
  }

  /** 바이트로 모았다가 '\n'마다 해석한다. 한글이 조각 사이에서 잘려도 된다 */
  private feed(data: Uint8Array) {
    const next = new Uint8Array(this.buf.length + data.length);
    next.set(this.buf);
    next.set(data, this.buf.length);
    this.buf = next;
    let i: number;
    while ((i = this.buf.indexOf(10)) >= 0) {
      const line = this.buf.slice(0, i);
      this.buf = this.buf.slice(i + 1);
      try { this.dispatch(JSON.parse(dec.decode(line)) as Msg); } catch { /* 깨진 메시지는 버린다 */ }
    }
  }

  private dispatch(m: Msg) {
    if (m.op === 'connect' && m.status === 'connecting') { this.onProgress?.(m); return; }
    const w = this.waiters.find((x) => x.op === m.op && x.accept(m));
    if (!w) return;
    this.waiters = this.waiters.filter((x) => x !== w);
    clearTimeout(w.timer);
    w.resolve(m);
  }

  private fail(e: Error) {
    this.closed = true;
    const ws = this.waiters;
    this.waiters = [];
    ws.forEach((w) => { clearTimeout(w.timer); w.reject(e); });
  }

  private async send(msg: Msg) {
    const bytes = enc.encode(JSON.stringify(msg) + '\n');
    for (let i = 0; i < bytes.length; i += CHUNK) await this.t.write(bytes.slice(i, i + CHUNK));
  }

  private request(msg: Msg, timeoutMs: number, accept: (m: Msg) => boolean = () => true): Promise<Msg> {
    if (this.closed) return Promise.reject(new SetupError('disconnected'));
    const op = msg.op as string;
    const p = new Promise<Msg>((resolve, reject) => {
      const timer = setTimeout(() => {
        this.waiters = this.waiters.filter((x) => x.timer !== timer);
        reject(new SetupError('timeout'));
      }, timeoutMs);
      this.waiters.push({ op, accept, resolve, reject, timer });
    });
    this.send(msg).catch((e) => this.fail(e instanceof Error ? e : new SetupError('write_failed')));
    return p;
  }

  /** 응답에 error가 있으면(auth_required 등) 던진다 */
  private static check<T>(m: Msg): T {
    if (m.error) throw new SetupError(m.error);
    return m as unknown as T;
  }

  async hello(): Promise<Hello> {
    return SetupLink.check<Hello>(await this.request({ op: 'hello' }, 10_000));
  }

  async auth(code: string): Promise<AuthResult> {
    return (await this.request({ op: 'auth', code }, 10_000)) as unknown as AuthResult;
  }

  async scan(): Promise<Network[]> {
    return SetupLink.check<{ networks: Network[] }>(await this.request({ op: 'scan' }, 40_000)).networks;
  }

  /** 보드가 접속을 끝낼 때까지 기다린다 (보드 쪽 nmcli 대기 40초 + 여유) */
  async connect(ssid: string, password: string | null): Promise<ConnectResult> {
    const m = await this.request({ op: 'connect', ssid, password }, 60_000, (x) => x.status !== 'connecting');
    if (m.error && !m.status) throw new SetupError(m.error); // auth_required 등
    return m as unknown as ConnectResult;
  }

  async close() {
    this.fail(new SetupError('closed'));
    try { await this.t.close(); } catch { /* 이미 끊김 */ }
  }
}

/** 보드가 돌려준 실패 이유를 사용자 문구로 */
export function connectErrorText(code: string): string {
  switch (code) {
    case 'auth_failed': return 'Wi-Fi 비밀번호가 맞지 않아요.';
    case 'bad_password': return 'Wi-Fi 비밀번호는 8~64자예요.';
    case 'not_found': return '보드 근처에서 이 Wi-Fi를 찾지 못했어요. 2.4GHz 망인지 확인해 주세요.';
    case 'timeout': return '접속 시간이 지났어요. 보드를 공유기 가까이 두고 다시 시도해 주세요.';
    case 'unsupported': return '이 Wi-Fi 보안 방식은 지원하지 않아요.';
    case 'busy': return '보드가 이미 접속을 시도하고 있어요. 잠시 뒤 다시 시도해 주세요.';
    case 'disconnected': return '보드와 블루투스 연결이 끊겼어요. 보드 가까이에서 다시 시도해 주세요.';
    case 'auth_required': return '페어링 코드 확인이 풀렸어요. 처음부터 다시 해 주세요.';
    default: return `보드가 Wi-Fi에 접속하지 못했어요 (${code}).`;
  }
}
