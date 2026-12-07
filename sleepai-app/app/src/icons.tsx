// 시안 ui-draft-v1.html의 SVG 아이콘 묶음 (24×24, 선 아이콘)
import type { ReactNode } from 'react';

const PATHS = {
  moon: <path d="M20 14.5A8 8 0 0 1 9.5 4a8 8 0 1 0 10.5 10.5Z" />,
  bars: <path d="M5 20V11M10 20V6M15 20v-7M20 20V9" />,
  sun: <><path d="M12 3v2M12 19v2M4.2 7.5l1.7 1M18.1 15.5l1.7 1M4.2 16.5l1.7-1M18.1 8.5l1.7-1" /><circle cx="12" cy="12" r="4" /></>,
  device: <><rect x="7" y="3" width="10" height="18" rx="3" /><path d="M10 7.5a3 3 0 0 1 4 0M9 5.5a5 5 0 0 1 6 0" /><circle cx="12" cy="16" r="1.2" /></>,
  back: <path d="M15 5l-7 7 7 7" />,
  chev: <path d="M9 5l7 7-7 7" />,
  arrow: <path d="M5 12h13M13 6l6 6-6 6" />,
  check: <path d="M5 12.5l4.5 4.5L19 7.5" />,
  bed: <><path d="M3 18V7M3 14h18v4M21 14v-2a3 3 0 0 0-3-3h-7v5" /><circle cx="7" cy="11" r="1.6" /></>,
  house: <><path d="M4 11l8-6.5 8 6.5V20H4z" /><path d="M10 20v-5h4v5" /></>,
  cloudoff: <path d="M3 3l18 18M8 7.5A6 6 0 0 1 17.6 10 4 4 0 0 1 20 17M16 18H7a4 4 0 0 1-1.5-7.7" />,
  lock: <><rect x="5" y="11" width="14" height="9" rx="2" /><path d="M8 11V8a4 4 0 0 1 8 0v3" /></>,
  bt: <path d="M7 7l10 10-5 4V3l5 4L7 17" />,
  sunrise: <><circle cx="12" cy="13" r="4" /><path d="M12 4v2M4.5 13h2M17.5 13h2M6.6 7.6l1.4 1.4M17.4 7.6L16 9M3 20h18" /></>,
  bell: <path d="M6 16V11a6 6 0 0 1 12 0v5l2 2H4zM10 21h4" />,
  link: <path d="M10 14a4 4 0 0 0 5.7 0l3-3a4 4 0 0 0-5.7-5.7l-1 1M14 10a4 4 0 0 0-5.7 0l-3 3a4 4 0 0 0 5.7 5.7l1-1" />,
  info: <><circle cx="12" cy="12" r="9" /><path d="M12 11v5M12 8h.01" /></>,
} satisfies Record<string, ReactNode>;

export type IconName = keyof typeof PATHS;

export function Icon(props: { name: IconName; className?: string; label?: string }) {
  return (
    <svg
      viewBox="0 0 24 24"
      className={props.className ? `i ${props.className}` : 'i'}
      aria-hidden={props.label ? undefined : true}
      role={props.label ? 'img' : undefined}
      aria-label={props.label}
    >
      {PATHS[props.name]}
    </svg>
  );
}

/** 다른 SVG 안에 그릴 때. (x, y)가 아이콘 가운데, size는 한 변 길이 */
export function Glyph(props: { name: IconName; x: number; y: number; size: number; className?: string }) {
  const k = props.size / 24;
  return (
    <g className={props.className} transform={`translate(${(props.x - props.size / 2).toFixed(2)} ${(props.y - props.size / 2).toFixed(2)}) scale(${k})`}>
      {PATHS[props.name]}
    </g>
  );
}

/** Wi-Fi 신호 막대 4칸 */
export function Signal({ level }: { level: number }) {
  const on = level >= 70 ? 4 : level >= 50 ? 3 : level >= 30 ? 2 : 1;
  return (
    <svg className="sig" viewBox="0 0 22 18" aria-label={`신호 ${on}/4`} role="img">
      {[0, 1, 2, 3].map((i) => (
        <rect key={i} className={i < on ? undefined : 'off'} x={i * 6} y={13 - i * 4.33}
          width="4" height={5 + i * 4.33} rx="1" fill="currentColor" />
      ))}
    </svg>
  );
}
