import type { BoardState } from './types';

const DAYS = ['일', '월', '화', '수', '목', '금', '토'];

export function fmtMin(m: number): string {
  const h = Math.floor(m / 60);
  const r = Math.round(m % 60);
  if (h === 0) return `${r}분`;
  return r === 0 ? `${h}시간` : `${h}시간 ${r}분`;
}

/** UTC로 받은 시각을 현지 시각 HH:MM으로 */
export function hm(iso: string | number): string {
  const d = new Date(iso);
  return `${String(d.getHours()).padStart(2, '0')}:${String(d.getMinutes()).padStart(2, '0')}`;
}

/** "2026-11-15" → "11/15(일)" */
export function dateLabel(isoDate: string): string {
  const [y, m, d] = isoDate.split('-').map(Number);
  const dt = new Date(y, m - 1, d);
  return `${m}/${d}(${DAYS[dt.getDay()]})`;
}

export function dateLabelFromIso(iso: string): string {
  const d = new Date(iso);
  return `${d.getMonth() + 1}/${d.getDate()}(${DAYS[d.getDay()]})`;
}

// 설계서 2.4의 상태별 앱 표시 문구
export const STATE_TEXT: Record<BoardState, string> = {
  AWAY: '침대에 없음',
  IN_BED_AWAKE: '침대에 있음',
  ASLEEP: '수면 추정 중',
  SENSOR_ERROR: '센서 연결 확인',
};

/** 받침 유무에 맞는 조사: withJosa('침실 보드', '와', '과') → '침실 보드와' */
export function withJosa(word: string, noFinal: string, final: string): string {
  const c = word.charCodeAt(word.length - 1);
  const hasFinal = c >= 0xac00 && c <= 0xd7a3 ? (c - 0xac00) % 28 !== 0 : /[0-9LMNR]$/i.test(word);
  return word + (hasFinal ? final : noFinal);
}
