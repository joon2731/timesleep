// 수면 설정 다이얼 계산 (APP_UI_REDESIGN_PLAN 4장). 화면과 무관한 순수 함수만 둔다.
// 시각은 모두 '하루 중 분'(0~1439). 다이얼은 0시가 위, 시계 방향.
//
// 보드 /settings와의 관계 (4.2)
//   goal_minutes  = 기상 − 취침
//   wake_earliest = 기상
//   wake_latest   = 기상 + 기상 구간
import type { Schedule } from './types';

export type DialValue = { bed: number; wake: number; ext: number };
export type HandleKey = 'bed' | 'wake' | 'late';

export const C = 150;          // 다이얼 중심 (viewBox 0 0 300 300)
export const R = 128;          // 호 반지름
export const STEP = 5;         // 손잡이 단위(분). 목표도 5분 단위 (결정 7-1 (가))
export const GOAL_MIN = 180;   // 목표 3~12시간
export const GOAL_MAX = 720;
export const EXT_MIN = 15;     // 기상 구간 최소 (결정 7-2: 앱에서만 막음)
export const LATE_MAX = 1435;  // 최종 기상은 23:55까지 (자정을 넘을 수 없음)
export const FULL_AT = 60;     // 기상 구간이 이 길이 이상이면 확대하지 않고 전체 다이얼에서 끝 손잡이로 돌린다

export const mod = (m: number) => ((m % 1440) + 1440) % 1440;
const pad = (n: number) => String(n).padStart(2, '0');
export const hm = (m: number) => { const v = mod(Math.round(m)); return `${pad(Math.floor(v / 60))}:${pad(v % 60)}`; };
export const parseHm = (s: string) => { const [h, m] = s.split(':').map(Number); return h * 60 + m; };
export const dur = (m: number) => {
  const h = Math.floor(m / 60), r = m % 60;
  return h && r ? `${h}시간 ${r}분` : h ? `${h}시간` : `${r}분`;
};
/** 한쪽으로 가장 가까운 차이 (−720 ~ 720) */
export const wrapDiff = (x: number) => ((x % 1440) + 2160) % 1440 - 720;

// ── 보드 설정 ↔ 다이얼 값 ──
type Times = Pick<Schedule, 'bed_time' | 'wake_earliest' | 'wake_latest'>;
/** 일정 ↔ 다이얼. 다이얼의 ‘목표’(취침 → 기상)는 그 일정의 계획 수면이다 */
export function fromSchedule(s: Times): DialValue {
  const wake = parseHm(s.wake_earliest);
  return { wake, bed: parseHm(s.bed_time), ext: Math.max(0, parseHm(s.wake_latest) - wake) };
}
export function toSchedule(v: DialValue): Times {
  return { bed_time: hm(v.bed), wake_earliest: hm(v.wake), wake_latest: hm(v.wake + v.ext) };
}
export const goalOf = (v: DialValue) => mod(v.wake - v.bed);

// ── 제약 (4.3) ──
/** 기상 구간 최대: 23:55를 넘지 않고, 취침 시각 5분 전까지 */
export const extMax = (v: Pick<DialValue, 'bed' | 'wake'>) => Math.min(LATE_MAX - v.wake, mod(v.bed - v.wake) - STEP);

const clamp = (x: number, lo: number, hi: number) => Math.min(hi, Math.max(lo, x));
const snap = (m: number) => mod(Math.round(m / STEP) * STEP);

/** 손잡이를 m(하루 중 분)으로 옮긴 결과. 한계에 닿으면 멈춘다 */
export function moveHandle(v: DialValue, key: HandleKey, m: number): DialValue {
  m = snap(m);
  if (key === 'bed') {
    // 취침만 움직인다. 목표 3~12시간, 기상 구간과 겹치지 않게
    const goal = clamp(mod(v.wake - m), GOAL_MIN, Math.min(GOAL_MAX, 1440 - v.ext - STEP));
    return { ...v, bed: mod(v.wake - goal) };
  }
  if (key === 'wake') {
    // 기상을 움직이면 취침은 그대로, 목표가 바뀐다. 최종 기상이 23:55를 넘지 않게
    const goal = clamp(mod(m - v.bed), GOAL_MIN, GOAL_MAX);
    let wake = mod(v.bed + goal);
    if (wake + v.ext > LATE_MAX) wake = LATE_MAX - v.ext;
    // 23:55 때문에 기상을 당겨 목표 범위를 벗어나면 움직이지 않는다
    const g = mod(wake - v.bed);
    if (g < GOAL_MIN || g > GOAL_MAX) return v;
    // 기상 구간이 취침 시각을 넘지 않게
    return { bed: v.bed, wake, ext: Math.min(v.ext, Math.max(EXT_MIN, extMax({ bed: v.bed, wake }))) };
  }
  // 최종 기상 손잡이: 기상 구간 길이만 바뀐다. 기상보다 앞으로 넘기면 최소로
  let e = mod(m - v.wake);
  if (e > 720) e = EXT_MIN;
  return { ...v, ext: clamp(e, EXT_MIN, Math.max(EXT_MIN, extMax(v))) };
}

export const valueOf = (v: DialValue, key: HandleKey) => (key === 'late' ? v.wake + v.ext : v[key]);

// ── 기하 ──
/** 분 → 다이얼 위 좌표 */
export function pt(m: number, r = R): [number, number] {
  const a = (m / 1440) * 2 * Math.PI - Math.PI / 2;
  return [C + r * Math.cos(a), C + r * Math.sin(a)];
}
/** a분에서 b분까지 시계 방향 호 */
export function arc(a: number, b: number): string {
  const span = mod(b - a);
  const [x1, y1] = pt(a), [x2, y2] = pt(b);
  return `M${x1.toFixed(2)} ${y1.toFixed(2)} A${R} ${R} 0 ${span > 720 ? 1 : 0} 1 ${x2.toFixed(2)} ${y2.toFixed(2)}`;
}
/** 다이얼 좌표 → 분 */
export const angleMin = (x: number, y: number) => mod(((Math.atan2(y - C, x - C) + Math.PI / 2) / (2 * Math.PI)) * 1440);
/** 호 위 1분의 길이 (다이얼 단위) */
export const MIN_LEN = (2 * Math.PI * R) / 1440;

// ── 확대 ──
const EDGE = 90, Z_MIN = 1.6;
const chordOf = (w: number) => 2 * R * Math.sin((Math.min(w, 719) / 1440) * Math.PI);
/** 기상 구간 길이에 맞는 확대 비율. 1시간보다 짧아도 1시간이 딱 들어가는 비율까지만 */
export const zoomFor = (ext: number) => Math.max(Z_MIN, (300 - EDGE) / chordOf(Math.max(ext, FULL_AT)));
export type View = [number, number, number, number];
export const FULL_VIEW: View = [0, 0, 300, 300];
/** 기상~최종 기상 구간이 가운데 오는 viewBox */
export function targetView(v: DialValue): View {
  const z = zoomFor(v.ext), sz = 300 / z;
  const [cx, cy] = pt(v.wake + v.ext / 2, R + 16 / z);  // 바깥 눈금 쪽으로 살짝 치우쳐 가운데
  return [cx - sz / 2, cy - sz / 2, sz, sz];
}

// ── 색: SVG는 호를 따라가는 그라데이션이 없어 조각마다 위치에 맞는 색을 섞는다 ──
export type Stop = [number, string];
const hex = (c: string) => { const s = c.replace('#', ''); return [0, 2, 4].map((i) => parseInt(s.slice(i, i + 2), 16)); };
const mix = (a: number[], b: number[], t: number) => `rgb(${a.map((v, i) => Math.round(v + (b[i] - v) * t)).join(',')})`;
export function colorAt(stops: Stop[], t: number): string {
  for (let i = 1; i < stops.length; i++) {
    if (t <= stops[i][0]) {
      const [p0, c0] = stops[i - 1], [p1, c1] = stops[i];
      return mix(hex(c0), hex(c1), p1 > p0 ? (t - p0) / (p1 - p0) : 1);
    }
  }
  const last = hex(stops[stops.length - 1][1]);
  return mix(last, last, 0);
}
/** 2분 조각으로 나눈 호. 이음새가 보이지 않게 조각을 조금씩 겹친다 */
export function gradPieces(from: number, to: number, stops: Stop[]): { d: string; color: string }[] {
  const span = mod(to - from);
  if (!span) return [];
  const n = Math.max(6, Math.ceil(span / 2));
  const out = [];
  for (let i = 0; i < n; i++) {
    const m0 = from + (span * i) / n, m1 = from + (span * (i + 1)) / n + (i < n - 1 ? 0.4 : 0);
    out.push({ d: arc(m0, m1), color: colorAt(stops, (i + 0.5) / n) });
  }
  return out;
}
