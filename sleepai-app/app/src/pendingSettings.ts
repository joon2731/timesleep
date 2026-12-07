// 연결이 끊긴 동안 바꾼 설정을 모아 두었다가 다음에 보드와 연결되면 보낸다 (ADR-0008).
// 보드가 성공을 돌려주기 전까지는 '대기 중'으로만 보여 주고 '저장됨'으로 표시하지 않는다(설계서 2.2).
import { useSyncExternalStore } from 'react';
import { ApiError, board, cached, setCached, store } from './api';
import type { Settings } from './types';

const KEY = 'sleepai.pendingSettings';
type Pending = { device_id: string | null; patch: Partial<Settings>; at: number };
type Result = { kind: 'synced'; settings: Settings } | { kind: 'rejected'; message: string };

let current: Pending | null = (() => {
  try { return JSON.parse(localStorage.getItem(KEY) ?? 'null') as Pending | null; } catch { return null; }
})();
const listeners = new Set<() => void>();
const resultListeners = new Set<(r: Result) => void>();

function write(p: Pending | null) {
  current = p;
  try { p ? localStorage.setItem(KEY, JSON.stringify(p)) : localStorage.removeItem(KEY); } catch { /* 저장 불가 환경 */ }
  listeners.forEach((f) => f());
}

export function usePending(): Pending | null {
  return useSyncExternalStore((cb) => { listeners.add(cb); return () => listeners.delete(cb); }, () => current);
}

export function onPendingResult(f: (r: Result) => void) {
  resultListeners.add(f);
  return () => { resultListeners.delete(f); };
}

/** 보드에서 받은 설정 위에 아직 보내지 않은 변경을 얹어 화면에 보여 준다 */
export function withPending(s: Settings): Settings {
  return current ? { ...s, ...current.patch } : s;
}

/** 바뀐 항목만 모아 둔다. 같은 항목을 또 바꾸면 마지막 값만 남는다 */
export function queueSettings(patch: Partial<Settings>) {
  write({ device_id: store.deviceId, patch: { ...(current?.patch ?? {}), ...patch }, at: Date.now() });
}

export function clearPending() { write(null); }

/** 바뀐 항목만 골라낸다 */
export function diffSettings(before: Settings, after: Settings): Partial<Settings> {
  const out: Partial<Settings> = {};
  (Object.keys(after) as (keyof Settings)[]).forEach((k) => {
    // 일정 목록처럼 안에 든 값이 있는 항목도 내용으로 비교한다
    if (JSON.stringify(after[k]) !== JSON.stringify(before[k])) (out as Record<string, unknown>)[k] = after[k];
  });
  return out;
}

let flushing = false;

/** 모아 둔 변경을 보드에 보낸다. 연결이 안 되면 그대로 두고 다음에 다시 보낸다 */
export async function flushPending(): Promise<void> {
  const p = current;
  if (!p || flushing || !store.token) return;
  if (p.device_id && store.deviceId && p.device_id !== store.deviceId) { clearPending(); return; }
  flushing = true;
  try {
    const s = await board.saveSettings(p.patch);
    if (current === p) clearPending();       // 보내는 사이에 또 바뀌었으면 남겨 두고 다음에 보낸다
    setCached('/settings', s);
    resultListeners.forEach((f) => f({ kind: 'synced', settings: s }));
  } catch (e) {
    if (e instanceof ApiError && e.status >= 400 && e.status !== 401 && e.status !== 426) {
      // 보드가 값 자체를 거부했다(예: 기상 구간 순서). 다시 보내도 같으므로 버리고 알린다
      clearPending();
      const base = cached<Settings>('/settings');
      if (base) setCached('/settings', base);
      resultListeners.forEach((f) => f({ kind: 'rejected', message: e.message }));
    }
    // 연결 실패(0)·401·426은 남겨 두고 다음 연결 때 다시 보낸다
  } finally {
    flushing = false;
  }
}
