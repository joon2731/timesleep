// 코칭 화면의 수면 도움 정보. 일반적인 수면 위생 권고를 쉽게 옮긴 앱 고정 문구다.
// 진단·치료 정보가 아니며, 보드 API와 무관하게 앱이 직접 보여 준다.
import type { SleepDebt } from './types';

export type SleepTip = { id: string; title: string; body: string };

export const SLEEP_TIPS: SleepTip[] = [
  { id: 'schedule', title: '같은 시간에 자고 일어나기',
    body: '주말에도 일어나는 시각을 크게 바꾸지 않으면 몸의 리듬이 안정돼 잠들기 쉬워요.' },
  { id: 'time-in-bed', title: '목표만큼 누울 시간 만들기',
    body: '일어날 시각에서 목표 수면시간을 거꾸로 계산해, 그보다 조금 일찍 눕도록 해 보세요.' },
  { id: 'morning-light', title: '아침에 밝은 빛 보기',
    body: '일어나서 햇빛이나 밝은 빛을 보면 밤에 자연스럽게 졸음이 와요.' },
  { id: 'caffeine', title: '오후부터 카페인 줄이기',
    body: '커피·차·에너지 음료의 카페인은 몇 시간 동안 남아 잠드는 걸 방해할 수 있어요.' },
  { id: 'alcohol-meal', title: '자기 전 술과 과식 피하기',
    body: '술은 잠을 얕게 만들고 밤중에 깨기 쉽게 해요. 늦은 밤 많이 먹는 것도 피하세요.' },
  { id: 'bedroom', title: '침실은 어둡고 조용하고 서늘하게',
    body: '빛과 소음을 줄이고, 덥지 않은 온도로 맞추면 깊이 자는 데 도움이 돼요.' },
  { id: 'screens', title: '잠들기 전 화면 멀리하기',
    body: '휴대폰·TV의 밝은 빛과 알림은 잠드는 걸 늦출 수 있어요. 침대에서는 내려놓아 보세요.' },
  { id: 'exercise', title: '낮에 몸 움직이기',
    body: '규칙적인 운동은 잠에 도움이 돼요. 다만 잠들기 직전의 격한 운동은 피하세요.' },
  { id: 'cant-sleep', title: '잠이 안 오면 잠깐 일어나기',
    body: '한참 뒤척여도 잠이 안 오면 침대에서 나와 조용한 일을 하다가 졸릴 때 다시 누우세요.' },
];

/** 코칭 상황에 맞는 팁을 앞에 둔다 */
const FIRST: Record<SleepDebt['status'], string[]> = {
  persistent: ['time-in-bed', 'schedule', 'screens'],
  temporary: ['schedule', 'time-in-bed', 'caffeine'],
  met: ['schedule', 'morning-light', 'bedroom'],
  insufficient: ['schedule', 'bedroom', 'screens'],
};

export function tipsFor(status: SleepDebt['status']): SleepTip[] {
  const first = FIRST[status];
  const rank = (t: SleepTip) => (first.includes(t.id) ? first.indexOf(t.id) : first.length);
  return [...SLEEP_TIPS].sort((a, b) => rank(a) - rank(b));
}

export const TIPS_TITLE: Record<SleepDebt['status'], string> = {
  persistent: '수면 시간을 늘리는 데 도움이 되는 습관',
  temporary: '다시 목표만큼 자는 데 도움이 되는 습관',
  met: '지금처럼 잘 자는 데 도움이 되는 습관',
  insufficient: '잘 자는 데 도움이 되는 습관',
};
