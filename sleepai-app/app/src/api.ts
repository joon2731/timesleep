// 보드(또는 가짜 보드 서버)와의 통신을 한곳에 모은다.
// 수면 추론도 보드에서 하므로(ADR-0005) 앱이 부르는 곳은 보드 하나다.
import { useSyncExternalStore } from 'react';
import type {
  BoardInfo, Calibration, DaySummary, EventsResponse, SessionDetail,
  Settings, SleepDebt, Status,
} from './types';

// 앱이 저장하는 것은 토큰, 마지막 연결 주소, 첫 실행 동의다 (설계서 3장).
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
let conn: Conn = { online: true, lastOkAt: null };
const connListeners = new Set<() => void>();
function setConn(next: Conn) {
  if (next.online === conn.online && next.lastOkAt === conn.lastOkAt) return;
  conn = next;
  connListeners.forEach((f) => f());
}
export function useConn(): Conn {
  return useSyncExternalStore(
    (cb) => { connListeners.add(cb); return () => connListeners.delete(cb); },
    () => conn,
  );
}

// ---- 마지막으로 받은 값 (설계서 3장: 연결이 끊기면 마지막 값을 보여준다)
// 메모리에만 둔다. 앱을 끄면 사라진다. 앱은 기록을 저장하지 않는다(설계서 3장·10장).

const lastOk = new Map<string, unknown>();
export function cached<T>(path: string): T | null {
  return (lastOk.get(path) as T | undefined) ?? null;
}
export function setCached(path: string, data: unknown) { lastOk.set(path, data); }
/** 다른 보드로 바꾸거나 연결을 해제하면 지운다 */
export function clearCached() { lastOk.clear(); }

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
    if ((opts.method ?? 'GET') === 'GET' && !opts.base) lastOk.set(path, data);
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
  startCalibration: (install: { height_m: number; distance_m: number; angle_deg: number }) =>
    api<Calibration>('/calibration', { method: 'POST', body: install }),
  cancelCalibration: () => api<Calibration>('/calibration', { method: 'DELETE' }),
};

// ---- 시연용 API. 가짜 보드 서버에만 있고 실제 보드에는 없다.

export const dev = {
  setState: (state: string) => api('/dev/state', { method: 'POST', body: { state } }),
  alarm: (reason: 'goal_met' | 'deadline') => api('/dev/alarm', { method: 'POST', body: { reason } }),
  flags: (f: { time_synced?: boolean; smartthings_connected?: boolean }) =>
    api('/dev/flags', { method: 'POST', body: f }),
  revokeTokens: () => api('/dev/revoke-tokens', { method: 'POST' }),
};
