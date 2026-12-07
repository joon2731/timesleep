// 요일별 수면 일정 도우미 (ADR-0010, 애플 건강 방식).
// 수면 목표는 하나. 일정은 요일별 취침·기상이고, 요일은 일어나는 날 기준(0=일 … 6=토). 한 요일은 일정 하나에만.
// 어느 일정에도 없는 요일은 알람 없이 기록만 한다(목표와는 비교한다).
import { ApiError, board, cached, setCached } from './api';
import { queueSettings, withPending } from './pendingSettings';
import { dur, mod, parseHm } from './dialMath';
import type { Schedule, Settings } from './types';

export const DAY_NAMES = ['일', '월', '화', '수', '목', '금', '토'];
/** 화면에 늘어놓는 순서: 월요일부터 (애플 건강과 같음) */
export const WEEK = [1, 2, 3, 4, 5, 6, 0];

/** [1,2,3,4,5] → "월–금", [6,0] → "토·일", 7일 → "매일" */
export function daysLabel(days: number[]): string {
  const set = new Set(days);
  if (set.size === 7) return '매일';
  const order = WEEK.filter((d) => set.has(d));
  const runs: number[][] = [];
  for (const d of order) {
    const run = runs[runs.length - 1];
    const prev = run?.[run.length - 1];
    if (run && WEEK.indexOf(d) === WEEK.indexOf(prev!) + 1) run.push(d);
    else runs.push([d]);
  }
  return runs
    .map((r) => (r.length >= 3 ? `${DAY_NAMES[r[0]]}–${DAY_NAMES[r[r.length - 1]]}` : r.map((d) => DAY_NAMES[d]).join('·')))
    .join('·');
}

/** 일정의 계획 수면(분): 취침 → 가장 이른 기상 */
export const plannedOf = (x: Pick<Schedule, 'bed_time' | 'wake_earliest'>) => mod(parseHm(x.wake_earliest) - parseHm(x.bed_time));

/** 계획 수면이 목표를 채우는지: "수면 목표를 채워요" / "목표보다 1시간 짧아요" */
export function goalCheck(planned: number, goal: number): { ok: boolean; text: string } {
  const d = planned - goal;
  if (d >= 0) return { ok: true, text: d === 0 ? '수면 목표를 채워요' : `목표보다 ${dur(d)} 길어요` };
  return { ok: false, text: `목표보다 ${dur(-d)} 짧아요` };
}

/** 일정이 있는 요일들의 계획 수면 평균 (요일 수로 가중) */
export function plannedAverage(list: Schedule[]): number | null {
  const n = list.reduce((a, x) => a + x.days.length, 0);
  return n ? Math.round(list.reduce((a, x) => a + plannedOf(x) * x.days.length, 0) / n) : null;
}

/** 어느 일정에도 없는 요일 */
export const freeDays = (list: Schedule[]) => WEEK.filter((d) => !list.some((x) => x.days.includes(d)));

/** 일정 하나를 넣거나 바꾼다. 고른 요일은 다른 일정에서 빼고, 요일이 하나도 안 남은 일정은 없앤다 */
export function putSchedule(list: Schedule[], sch: Schedule): Schedule[] {
  const others = list
    .filter((x) => x.id !== sch.id)
    .map((x) => ({ ...x, days: x.days.filter((d) => !sch.days.includes(d)) }))
    .filter((x) => x.days.length > 0);
  const i = list.findIndex((x) => x.id === sch.id);
  const out = [...others];
  out.splice(i < 0 ? out.length : Math.min(i, out.length), 0, { ...sch, days: [...sch.days].sort() });
  return out;
}

export const removeSchedule = (list: Schedule[], id: string) => list.filter((x) => x.id !== id);

export const newId = () => `s${Date.now().toString(36)}`;

/** 지금 형식의 설정인지: 이전 형식(일정별 목표, 취침 시각 없음)으로 남은 캐시는 쓰지 않는다 */
const isCurrent = (c: Partial<Settings> | null): c is Settings =>
  !!c && typeof c.goal_minutes === 'number' && Array.isArray(c.schedules) &&
  c.schedules.every((x) => typeof x?.bed_time === 'string' && typeof x?.wake_earliest === 'string' && Array.isArray(x?.days));

/** 보드 설정 + 아직 보내지 않은 변경 */
export function currentSettings(): Settings | null {
  const c = cached<Settings>('/settings');
  if (!isCurrent(c)) return null;
  const s = withPending(c);
  return isCurrent(s) ? s : c;
}

/**
 * 바뀐 항목(수면 목표나 일정 목록)을 보드에 저장한다. 연결이 끊겼으면 모아 두고 다음 연결 때 보낸다 (ADR-0008).
 * 보드의 성공 응답을 받은 뒤에만 ‘저장됨’으로 본다.
 */
export async function saveSettingsPatch(next: Partial<Settings>, online: boolean): Promise<{ ok: boolean; later?: boolean; text: string; settings?: Settings }> {
  const later = () => {
    queueSettings(next);
    return { ok: true, later: true, text: '보드와 연결되면 반영할게요. 그 전까지 알람은 이전 설정으로 동작해요.' };
  };
  if (!online) return later();
  try {
    const s = await board.saveSettings(next);
    setCached('/settings', s);
    return { ok: true, text: '보드에 저장했어요.', settings: s };
  } catch (e) {
    if (e instanceof ApiError && e.status === 0) return later();
    return { ok: false, text: e instanceof Error ? e.message : '저장하지 못했어요' };
  }
}
