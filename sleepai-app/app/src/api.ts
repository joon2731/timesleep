// 보드 서버와의 통신을 한곳에 모은다.
// 수면 추론도 보드에서 하므로(ADR-0005) 앱이 부르는 곳은 보드 하나다.
import { useSyncExternalStore } from 'react';
import type {
  BoardInfo, Calibration, DaySummary, EventsResponse, SessionDetail,
  Settings, SleepDebt, Status,
} from './types';

// 앱이 저장하는 것: 토큰, 마지막 연결 주소, 첫 실행 동의(설계서 3장) + 보드 값 사본(ADR-0009) + 반영 대기 설정(ADR-0008).
// 주소가 바뀌었을 때 같은 보드를 다시 찾으려고 device_id와 호스트 이름도 둔다 (연결 계획 1단계).
const K = {
  token: 'sleepai.token', addr: 'sleepai.addr', setup: 'sleepai.setup',
  deviceId: 'sleepai.deviceId', host: 'sleepai.host',
};
const read = (k: string) => { try { return localStorage.getItem(k); } catch { return null; } };
const write = (k: string, v: string | null) => {
  try { v === null ? localStorage.removeItem(k) : localStorage.setItem(k, v); } catch { /* 저장 불가 환경 */ }
};

export const store = {
  get token() { return read(K.token); },
  set token(v: string | null) { write(K.token, v); },
  get addr() { return read(K.addr); },
  set addr(v: string | null) { write(K.addr, v); },
  get deviceId() { return read(K.deviceId); },
  set deviceId(v: string | null) { write(K.deviceId, v); },
  get host() { return read(K.host); },
  set host(v: string | null) { write(K.host, v); },
  get setupDone() { return read(K.setup) === '1'; },
  set setupDone(v: boolean) { write(K.setup, v ? '1' : null); },
};

export const defaultAddr = () => `http://${location.hostname || 'localhost'}:8000`;

export function normalizeAddr(input: string): string {
  let a = input.trim().replace(/\/+$/, '');
  if (!/^https?:\/\//.test(a)) a = `http://${a}`;
  if (!/:\d+$/.test(a.replace(/^https?:\/\//, ''))) a += ':8000';
  return a;
}

// ---- 연결 상태: 마지막 요청이 성공했는지, 언제 성공했는지

type Conn = { online: boolean; lastOkAt: number | null };
const LAST_OK_KEY = 'sleepai.lastOkAt';
// 마지막으로 보드와 통신한 시각. 앱을 다시 켜도 '언제 받은 값인지' 보여 주려고 저장한다 (ADR-0009)
let conn: Conn = { online: true, lastOkAt: Number(read(LAST_OK_KEY)) || null };
const connListeners = new Set<() => void>();
function setConn(next: Conn) {
  if (next.online === conn.online && next.lastOkAt === conn.lastOkAt) return;
  if (next.lastOkAt && next.lastOkAt !== conn.lastOkAt) write(LAST_OK_KEY, String(next.lastOkAt));
  conn = next;
  connListeners.forEach((f) => f());
}
export function useConn(): Conn {
  return useSyncExternalStore(
    (cb) => { connListeners.add(cb); return () => connListeners.delete(cb); },
    () => conn,
  );
}

// ---- 보드에서 받은 값의 사본 (ADR-0009)
// 원본은 보드에 있다. 앱은 집 밖에서도 볼 수 있게 마지막으로 받은 값을 폰에 저장해 두고, 연결되면 최신화한다.
// 어느 보드의 값인지 device_id와 함께 저장하고, 연결 해제나 다른 보드 선택 시 지운다.

const CACHE_KEY = 'sleepai.cache';
type CacheFile = { device_id: string | null; entries: Record<string, unknown> };

const lastOk = new Map<string, unknown>(Object.entries((() => {
  try {
    const c = JSON.parse(read(CACHE_KEY) ?? 'null') as CacheFile | null;
    if (c && c.device_id === read(K.deviceId)) return c.entries;
  } catch { /* 깨진 사본은 버린다 */ }
  return {};
})()));

let saveTimer: ReturnType<typeof setTimeout> | undefined;
function persist() {
  clearTimeout(saveTimer);
  saveTimer = setTimeout(() => {
    write(CACHE_KEY, JSON.stringify({ device_id: store.deviceId, entries: Object.fromEntries(lastOk) }));
  }, 500);
}

export function cached<T>(path: string): T | null {
  return (lastOk.get(path) as T | undefined) ?? null;
}
export function setCached(path: string, data: unknown) { lastOk.set(path, data); persist(); }
export function deleteCached(path: string) { lastOk.delete(path); persist(); }
export function cachedPaths(): string[] { return [...lastOk.keys()]; }
/** 다른 보드로 바꾸거나 연결을 해제하면 지운다 */
export function clearCached() {
  clearTimeout(saveTimer);
  lastOk.clear();
  write(CACHE_KEY, null);
  write(LAST_OK_KEY, null);
}

// ---- 앱 전체가 반응해야 하는 응답: 401(페어링으로), 426(업데이트 안내)

type Signal = 'unauthorized' | 'upgrade';
const signalListeners = new Set<(s: Signal) => void>();
export function onSignal(f: (s: Signal) => void) {
  signalListeners.add(f);
  return () => { signalListeners.delete(f); };
}

export class ApiError extends Error {
  constructor(public status: number, message: string) { super(message); }
}

type Opts = { method?: string; body?: unknown; base?: string; auth?: boolean };

export async function api<T>(path: string, opts: Opts = {}): Promise<T> {
  const base = opts.base ?? store.addr ?? defaultAddr();
  const headers: Record<string, string> = {};
  if (opts.body !== undefined) headers['Content-Type'] = 'application/json';
  if (opts.auth !== false && store.token) headers.Authorization = `Bearer ${store.token}`;

  const ctrl = new AbortController();
  const timer = setTimeout(() => ctrl.abort(), 4000);
  let res: Response;
  try {
    res = await fetch(base + path, {
      method: opts.method ?? 'GET',
      headers,
      body: opts.body !== undefined ? JSON.stringify(opts.body) : undefined,
      signal: ctrl.signal,
    });
  } catch {
    if (!opts.base) setConn({ online: false, lastOkAt: conn.lastOkAt });
    throw new ApiError(0, '보드에 연결할 수 없어요');
  } finally {
    clearTimeout(timer);
  }

  if (!opts.base) setConn({ online: true, lastOkAt: Date.now() });
  if (res.status === 204) return undefined as T;
  if (res.ok) {
    const data = (await res.json()) as T;
    // 수 초마다 부르는 /events는 사본에 넣지 않는다
    if ((opts.method ?? 'GET') === 'GET' && !opts.base && !path.startsWith('/events')) setCached(path, data);
    return data;
  }

  let detail = `요청 실패 (${res.status})`;
  try { const j = await res.json(); if (typeof j.detail === 'string') detail = j.detail; } catch { /* 본문 없음 */ }
  if (res.status === 401 && opts.auth !== false) {
    store.token = null;
    signalListeners.forEach((f) => f('unauthorized'));
  }
  if (res.status === 426) signalListeners.forEach((f) => f('upgrade'));
  throw new ApiError(res.status, detail);
}

// ---- 설계서 2.2의 API

export const board = {
  info: (base?: string) => api<BoardInfo>('/info', { base, auth: false }),
  pair: () => api<{ token: string }>('/pair', { method: 'POST', body: {}, auth: false }),
  unpair: () => api<void>('/pair', { method: 'DELETE' }),
  /** 연결 해제 + 보드에 저장된 Wi-Fi 지우기. 보드는 응답 뒤 Wi-Fi를 지우고 BLE 설정 모드로 돌아간다 */
  resetNetwork: () => api<{ reset_in_sec: number; simulated: boolean }>('/network/reset', { method: 'POST', body: {} }),
  status: () => api<Status>('/status'),
  settings: () => api<Settings>('/settings'),
  saveSettings: (s: Partial<Settings>) => api<Settings>('/settings', { method: 'PUT', body: s }),
  sessions: (days: number) => api<{ days: DaySummary[] }>(`/sessions?days=${days}`),
  session: (id: string) => api<SessionDetail>(`/sessions/${id}`),
  endSession: () => api<{ sleep_minutes: number }>('/sessions/current/end', { method: 'POST' }),
  sleepDebt: () => api<SleepDebt>('/sleep-debt'),
  events: (after?: number) =>
    api<EventsResponse>(after === undefined ? '/events' : `/events?after=${after}`),
  calibration: () => api<Calibration>('/calibration'),
  /** 설치 조건(높이·거리·각도)은 판정에 쓰지 않아 보내지 않는다. 보드는 기본값으로 기록한다 */
  startCalibration: () => api<Calibration>('/calibration', { method: 'POST', body: {} }),
  cancelCalibration: () => api<Calibration>('/calibration', { method: 'DELETE' }),
};

// ---- 시연용 API. 보드 서버를 --dev로 켰을 때만 있다.

export const dev = {
  setState: (state: string) => api('/dev/state', { method: 'POST', body: { state } }),
  alarm: (reason: 'goal_met' | 'deadline') => api('/dev/alarm', { method: 'POST', body: { reason } }),
  flags: (f: { time_synced?: boolean; smartthings_connected?: boolean }) =>
    api('/dev/flags', { method: 'POST', body: f }),
  revokeTokens: () => api('/dev/revoke-tokens', { method: 'POST' }),
};
