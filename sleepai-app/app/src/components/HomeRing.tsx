import { useId } from 'react';
import { Link } from 'react-router-dom';
import { fmtMin, hm } from '../format';
import { Glyph } from '../icons';
import type { Schedule, SessionSummary, Status } from '../types';
import { parseHm } from '../dialMath';

/**
 * 홈 링 (design/home-ring-draft.html).
 * 안쪽 굵은 링: 오늘 밤 일정. 취침 → 기상 → 기상 구간. 자는 중에도 같다
 * (진행 상황은 홈 위쪽 상태 문구로). 일정이 없는 날은 그래프 없이 ‘일정 없음’.
 * 바깥 얇은 링: 지난밤 기록. 누운 시각 → 잠든 시각은 다른 색으로 조금 튀어나오고,
 * 잠든 시각과 기상 시각에 표시, 기상 구간이 시작된 뒤부터 기상까지는 노란색.
 * 0시가 위, 24시간 한 바퀴.
 */

const C = 150, R = 118, RY = 140;
/** 그래프 끝에서 아이콘 가운데까지(분). 둥근 끝 안쪽, 색칠된 호 위에 놓는다 */
const ICON_IN = 9;
const mod = (m: number) => ((m % 1440) + 1440) % 1440;
const mday = (t: number) => { const d = new Date(t); return d.getHours() * 60 + d.getMinutes() + d.getSeconds() / 60; };
const pt = (m: number, r: number): [number, number] => {
  const a = (m / 1440) * 2 * Math.PI - Math.PI / 2;
  return [C + r * Math.cos(a), C + r * Math.sin(a)];
};
const f = (n: number) => n.toFixed(2);
const at = (m: number) => { const [x, y] = pt(m, R); return { x, y }; };
/** a분 → b분 호. ccw면 반시계 방향(b가 a보다 앞) */
const arc = (a: number, b: number, r: number, ccw = false) => {
  const span = ccw ? mod(a - b) : mod(b - a);
  const [x1, y1] = pt(a, r), [x2, y2] = pt(b, r);
  return `M${f(x1)} ${f(y1)} A${r} ${r} 0 ${span > 720 ? 1 : 0} ${ccw ? 0 : 1} ${f(x2)} ${f(y2)}`;
};

// ── 색: SVG는 호를 따라가는 그라데이션이 없어 2분 조각마다 위치에 맞는 색을 섞는다 ──
type RGB = [number, number, number];
type Stop = [number, RGB];
const rgb = (c: string): RGB => {
  if (c.startsWith('rgb')) return c.match(/\d+/g)!.slice(0, 3).map(Number) as RGB;
  const s = c.replace('#', '');
  return [0, 2, 4].map((i) => parseInt(s.slice(i, i + 2), 16)) as RGB;
};
const mix = (a: RGB, b: RGB, k: number): RGB => a.map((v, i) => Math.round(v + (b[i] - v) * k)) as RGB;
const str = (c: RGB) => `rgb(${c.join(',')})`;
const colorAt = (stops: Stop[], k: number): RGB => {
  for (let i = 1; i < stops.length; i++) {
    if (k <= stops[i][0]) {
      const [p0, c0] = stops[i - 1], [p1, c1] = stops[i];
      return mix(c0, c1, p1 > p0 ? (k - p0) / (p1 - p0) : 1);
    }
  }
  return stops[stops.length - 1][1];
};
/** capStart·capEnd: 그래프 양 끝을 둥글게. 끝 조각에만 둥근 끝을 줘도 다음 조각이 위에 그려져 이음새는 가려진다 */
function Grad({ from, to, r, w, stops, capStart, capEnd }: { from: number; to: number; r: number; w: number; stops: Stop[]; capStart?: boolean; capEnd?: boolean }) {
  const span = mod(to - from);
  if (span < 0.5) return null;
  const n = Math.max(6, Math.ceil(span / 2));
  return (
    <g>
      {Array.from({ length: n }, (_, i) => (
        <path
          key={i}
          d={arc(from + (span * i) / n, from + (span * (i + 1)) / n + (i < n - 1 ? 0.4 : 0), r)}
          stroke={str(colorAt(stops, (i + 0.5) / n))}
          strokeWidth={w}
          strokeLinecap={(i === 0 && capStart) || (i === n - 1 && capEnd) ? 'round' : 'butt'}
          fill="none"
        />
      ))}
    </g>
  );
}

function palette() {
  const cs = getComputedStyle(document.documentElement);
  const c = (n: string) => rgb(cs.getPropertyValue(n).trim() || '#000000');
  const sleep = c('--sleep'), raise = c('--raise');
  return {
    // --awake(= --sleep 70% + --raise)와 같은 색. color-mix는 계산된 값으로 읽히지 않아 직접 섞는다
    awake: mix(sleep, raise, 0.3),
    deep: c('--g-deep'), night: c('--g-night'), violet: c('--g-violet'),
    rose: c('--g-rose'), peach: c('--g-peach'), sun: c('--g-sun'),
  };
}

export default function HomeRing({ st, last, schedules }: { st: Status; last: SessionSummary | null; schedules: Schedule[] | null }) {
  const uid = useId().replace(/:/g, '');
  const P = palette();
  const sun: Stop[] = [[0, P.peach], [0.3, P.sun], [1, P.sun]];
  // 오늘 밤 일정 (일어나는 날 기준). 자는 중에도 같은 링을 보여 준다(진행 상황은 위 상태 문구로)
  const tonight = st.tonight ?? null;
  const goal = st.goal_minutes;
  const alarmOn = tonight?.alarm_enabled ?? false;
  const e = tonight ? Date.parse(tonight.wake_earliest) : null;
  const l = tonight ? Date.parse(tonight.wake_latest) : null;

  const inner: JSX.Element[] = [];
  // 그래프 시작(침대)·끝(알람) 위치. 아이콘을 둥근 끝 안쪽 호 위에 흐리게 놓는다
  let ends: { start: number | null; end: number | null } = { start: null, end: null };
  let center: { k: string; v: string; s1: JSX.Element | string; s2: JSX.Element | string };

  if (tonight && e !== null && l !== null) {
    const bed = Date.parse(tonight.bed_time);
    const bM = mday(bed), eM = mday(e), lM = mday(l);
    inner.push(
      <Grad key="plan" from={bM} to={eM} r={R} w={22} capStart
        stops={[[0, P.deep], [0.62, P.night], [0.84, P.violet], [0.95, P.rose], [1, P.peach]]} />,
      <Grad key="win" from={eM} to={lM} r={R} w={22} stops={sun} capEnd />,
    );
    ends = { start: bM, end: alarmOn ? lM : null };
    const short = goal - tonight.planned_minutes;
    center = {
      k: alarmOn ? '다음 기상' : '기상, 알람 없음', v: hm(e),
      s1: alarmOn ? <>최종 <tspan className="dawn">{hm(l)}</tspan></> : <>{hm(e)}–{hm(l)} 기상 구간</>,
      s2: short > 0
        ? <><tspan className="dawn">{hm(bed)}</tspan> 취침, 목표보다 {fmtMin(short)} 짧아요</>
        : <><tspan className="dawn">{hm(bed)}</tspan>에 누우면 {fmtMin(tonight.planned_minutes)}</>,
    };
  } else {
    center = { k: '오늘 밤', v: '일정 없음', s1: `수면 목표 ${fmtMin(goal)}`, s2: '알람 없이 기록만 해요' };
  }

  // 지난밤 (바깥 얇은 링)
  const outer: JSX.Element[] = [];
  if (last) {
    const bed = mday(Date.parse(last.bed_in_at));
    const onset = mday(Date.parse(last.sleep_onset_at));
    const wake = mday(Date.parse(last.wake_at));
    // 지난밤 기상 구간: 그 밤이 일어난 요일의 지금 일정으로 정한다(세션 기록에는 구간이 없다). 일정이 없던 날은 노란 부분 없음
    const [yy, mm, dd] = last.date.split('-').map(Number);
    const sch = schedules?.find((x) => x.days.includes(new Date(yy, mm - 1, dd).getDay()));
    const winStart = sch ? parseHm(sch.wake_earliest) : null;
    const yellowFrom = winStart !== null && mod(winStart - onset) < mod(wake - onset) ? winStart : null;
    outer.push(
      <Grad key="bed" from={bed} to={onset} r={RY} w={5} stops={[[0, P.awake], [1, P.awake]]} capStart />,
      <Grad key="sleep" from={onset} to={yellowFrom ?? wake} r={RY} w={5} stops={[[0, P.night], [0.1, P.deep], [1, P.deep]]} capEnd={yellowFrom === null} />,
    );
    if (yellowFrom !== null) outer.push(<Grad key="win" from={yellowFrom} to={wake} r={RY} w={5} stops={[[0, P.peach], [0.3, P.sun], [1, P.sun]]} capEnd />);
    for (const [m, cls] of [[onset, 'onset'], [wake, 'wake']] as const) {
      const [x, y] = pt(m, RY);
      outer.push(<circle key={`m-${cls}`} className={`ymark ${cls}`} cx={x} cy={y} r={3.5} />);
    }
    // 글자는 링을 따라 휘게. 아래 반쪽은 거꾸로 보이지 않게 경로 방향을 뒤집는다
    const curved = (m: number, text: string, key: string, span = 60) => {
      const down = mod(m) > 360 && mod(m) < 1080;
      const d = down ? arc(m + span, m - span, RY + 14, true) : arc(m - span, m + span, RY + 6);
      const id = `${uid}-${key}`;
      return [
        <path key={`p-${key}`} id={id} d={d} fill="none" />,
        <text key={`t-${key}`} className={`ylab ${key}`}><textPath href={`#${id}`} startOffset="50%">{text}</textPath></text>,
      ];
    };
    const slept = mod(wake - onset);
    outer.push(...curved(onset, `잠듦 ${hm(last.sleep_onset_at)}`, 'onset'));
    outer.push(...curved(wake, `기상 ${hm(last.wake_at)}`, 'wake'));
    // 잔 시간 글자는 잠든·기상 글자와 겹치지 않을 만큼 길 때만
    if (slept >= 200) outer.push(...curved(onset + slept / 2, `${fmtMin(last.sleep_minutes)} 잠`, 'slept', 150));
  }

  const ticks = [];
  for (let h = 0; h < 24; h++) {
    const m = h * 60, major = h % 6 === 0;
    const [x1, y1] = pt(m, R - 21), [x2, y2] = pt(m, major ? R - 28 : R - 25);
    ticks.push(<line key={`k${h}`} className={major ? 'tick major' : 'tick'} x1={x1} y1={y1} x2={x2} y2={y2} />);
    if (h % 3 === 0) {
      const [tx, ty] = pt(m, R - 37);
      ticks.push(<text key={`h${h}`} className={major ? 'hr major' : 'hr'} x={tx} y={ty}>{h}</text>);
    }
  }

  const label = tonight && e && l
    ? `오늘 밤 일정, ${hm(tonight.bed_time)} 취침, 기상 구간 ${hm(e)}부터 ${hm(l)}까지${alarmOn ? '' : ', 알람 없음'}`
    : '오늘 밤은 일정이 없어 알람 없이 기록만';
  const lastLabel = last ? `. 지난밤 ${hm(last.sleep_onset_at)}에 잠들어 ${hm(last.wake_at)}에 기상, ${fmtMin(last.sleep_minutes)}` : '';

  return (
    <Link to="/settings" className="ringcard" aria-label={`${label}${lastLabel}. 수면 설정 열기`}>
      <svg className="hring" viewBox="-12 -12 324 324" aria-hidden>
        <circle className="track" cx={C} cy={C} r={R} />
        <circle className="face" cx={C} cy={C} r={R - 20} />
        {ticks}
        <g className="y">{outer}</g>
        {inner}
        {ends.start !== null && <Glyph name="bed" className="endicon bed" {...at(ends.start + ICON_IN)} size={15} />}
        {ends.end !== null && <Glyph name="bell" className="endicon bell" {...at(ends.end - ICON_IN)} size={14} />}
        <text className="ctr-k" x={150} y={122}>{center.k}</text>
        <text className="ctr-v" x={150} y={156}>{center.v}</text>
        <text className="ctr-s" x={150} y={178}>{center.s1}</text>
        <text className="ctr-s" x={150} y={198}>{center.s2}</text>
      </svg>
      <div className="ring-legend" aria-hidden>
        <span><i className="sw awake" />누워서 깸</span>
        <span><i className="sw asleep" />잠</span>
        <span><i className="sw window" />기상 구간</span>
        {last && <span><i className="sw thin" />바깥 얇은 선: 지난밤</span>}
      </div>
    </Link>
  );
}
