// 보드 찾기 (연결 구현 계획 1단계).
// 브라우저는 멀티캐스트(mDNS·SSDP)를 못 쓰므로 후보 주소마다 GET /info를 짧은 타임아웃으로 부른다.
// 네이티브 단계에서는 이 파일만 mDNS 검색으로 바꾼다. 화면은 discover()/relocate()만 쓴다.
import { clearCached, defaultAddr, store } from './api';
import type { BoardInfo } from './types';

/** 어떤 후보에서 찾았는지. 앞쪽일수록 우선한다 */
export type Via = 'last' | 'default' | 'name' | 'scan';
export type Found = { addr: string; info: BoardInfo; via: Via };
export type Progress = { phase: 'quick' | 'scan' | 'done'; subnets: string[]; done: number; total: number };

const PORT = 8000;
const PROBE_TIMEOUT_MS = 1500;
const SCAN_CONCURRENCY = 48;

// 시제품 2대의 호스트 이름은 아직 미정이라 빌드 설정으로 받는다. 예: VITE_BOARD_HOSTS=sleepai-a,sleepai-b
const CONFIGURED_HOSTS = (import.meta.env.VITE_BOARD_HOSTS ?? '')
  .split(',').map((s) => s.trim()).filter(Boolean);

/** 주소 하나에 /info를 불러 sleep ai 보드인지 확인한다. 아니면 null */
export async function probe(addr: string, outer?: AbortSignal, timeoutMs = PROBE_TIMEOUT_MS): Promise<BoardInfo | null> {
  if (outer?.aborted) return null;
  const ctrl = new AbortController();
  const timer = setTimeout(() => ctrl.abort(), timeoutMs);
  const onAbort = () => ctrl.abort();
  outer?.addEventListener('abort', onAbort);
  try {
    const res = await fetch(`${addr}/info`, { signal: ctrl.signal, cache: 'no-store' });
    if (!res.ok) return null;
    const j = await res.json();
    return typeof j?.device_id === 'string' && typeof j?.api_version === 'string' ? (j as BoardInfo) : null;
  } catch {
    return null;
  } finally {
    clearTimeout(timer);
    outer?.removeEventListener('abort', onAbort);
  }
}

const hostOf = (addr: string) => {
  try { return new URL(addr).hostname; } catch { return ''; }
};

/** 사설 IPv4면 앞 세 자리(/24 대역)를, 아니면 null */
export function subnetOf(host: string): string | null {
  const m = /^(\d{1,3})\.(\d{1,3})\.(\d{1,3})\.(\d{1,3})$/.exec(host);
  if (!m) return null;
  const [a, b, c] = [Number(m[1]), Number(m[2]), Number(m[3])];
  const isPrivate = a === 10 || (a === 172 && b >= 16 && b <= 31) || (a === 192 && b === 168);
  return isPrivate ? `${a}.${b}.${c}` : null;
}

/** `.local` 이름 후보. 마지막 보드가 알려 준 호스트 이름과 빌드 설정의 이름 */
function nameCandidates(): string[] {
  const names = [store.host, ...CONFIGURED_HOSTS]
    .filter((h): h is string => !!h)
    .map((h) => h.split('.')[0])
    .filter(Boolean);
  return Array.from(new Set(names)).map((n) => `http://${n}.local:${PORT}`);
}

type Opts = {
  signal?: AbortSignal;
  onFound?: (f: Found) => void;
  onProgress?: (p: Progress) => void;
};

/**
 * 후보를 차례로 확인한다.
 * 1) 마지막 연결 주소, 기본 주소(같은 호스트의 8000번), `<호스트 이름>.local` — 한꺼번에
 * 2) 앱 주소 또는 마지막 연결 주소의 /24 대역 254개 — 동시에 SCAN_CONCURRENCY개씩
 * 같은 device_id는 먼저(우선순위가 높은 후보에서) 찾은 주소 하나만 낸다.
 */
export async function discover({ signal, onFound, onProgress }: Opts = {}): Promise<Found[]> {
  const found: Found[] = [];
  const seenIds = new Set<string>();
  const tried = new Set<string>();
  const emit = (f: Found) => {
    if (seenIds.has(f.info.device_id)) return;
    seenIds.add(f.info.device_id);
    found.push(f);
    onFound?.(f);
  };

  // 1) 빠른 후보
  const quick: { addr: string; via: Via }[] = [];
  const addQuick = (addr: string | null, via: Via) => {
    if (addr && !tried.has(addr)) { tried.add(addr); quick.push({ addr, via }); }
  };
  addQuick(store.addr, 'last');
  addQuick(defaultAddr(), 'default');
  nameCandidates().forEach((a) => addQuick(a, 'name'));

  const subnets = Array.from(new Set(
    [location.hostname, store.addr ? hostOf(store.addr) : '']
      .map(subnetOf).filter((s): s is string => !!s),
  ));

  onProgress?.({ phase: 'quick', subnets, done: 0, total: quick.length });
  const quickInfos = await Promise.all(quick.map((c) => probe(c.addr, signal)));
  quick.forEach((c, i) => { const info = quickInfos[i]; if (info) emit({ ...c, info }); });
  if (signal?.aborted) return found;

  // 2) 대역 훑기
  const queue: string[] = [];
  for (const net of subnets) {
    for (let i = 1; i <= 254; i++) {
      const addr = `http://${net}.${i}:${PORT}`;
      if (!tried.has(addr)) { tried.add(addr); queue.push(addr); }
    }
  }
  let done = 0;
  const total = queue.length;
  onProgress?.({ phase: 'scan', subnets, done, total });
  const worker = async () => {
    while (queue.length && !signal?.aborted) {
      const addr = queue.shift()!;
      const info = await probe(addr, signal);
      if (info && !signal?.aborted) emit({ addr, info, via: 'scan' });
      done++;
      onProgress?.({ phase: 'scan', subnets, done, total });
    }
  };
  await Promise.all(Array.from({ length: Math.min(SCAN_CONCURRENCY, total) }, worker));

  onProgress?.({ phase: 'done', subnets, done, total });
  return found;
}

/**
 * 연결이 끊겼을 때 같은 device_id의 보드를 다시 찾는다(Edge Driver와 같은 방식).
 * 찾으면 그 주소를, 못 찾으면 null을 돌려준다. 찾는 즉시 남은 검색을 멈춘다.
 */
export async function relocate(deviceId: string, signal?: AbortSignal): Promise<string | null> {
  const ctrl = new AbortController();
  const onAbort = () => ctrl.abort();
  signal?.addEventListener('abort', onAbort);
  let hit: string | null = null;
  try {
    await discover({
      signal: ctrl.signal,
      onFound: (f) => {
        if (!hit && f.info.device_id === deviceId) { hit = f.addr; ctrl.abort(); }
      },
    });
  } finally {
    signal?.removeEventListener('abort', onAbort);
  }
  return hit;
}

/** 고른 보드를 앱에 기억한다. 주소와 함께 다시 찾을 때 쓸 device_id·호스트 이름도 저장한다 */
export function remember(addr: string, info: BoardInfo) {
  if (store.deviceId && store.deviceId !== info.device_id) clearCached();
  store.addr = addr;
  store.deviceId = info.device_id;
  store.host = info.hostname ?? null;
}
