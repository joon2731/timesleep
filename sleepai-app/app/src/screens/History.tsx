import { useEffect, useState } from 'react';
import GoalLines from '../components/GoalLines';
import { Link } from 'react-router-dom';
import { board, cached } from '../api';
import { fmtMin } from '../format';
import type { DaySummary } from '../types';
import { Loading, OfflineNote, Screen } from '../ui';

const PERIODS = [7, 14];
const DAYS = ['일', '월', '화', '수', '목', '금', '토'];

// 연결된 동안 목록에 있는 세션 상세를 미리 받아 둔다. 연결이 끊겨도 상세를 열 수 있게 (메모리에만 둔다)
async function prefetchDetails(days: DaySummary[]) {
  for (const day of days) {
    for (const s of day.sessions) {
      if (cached(`/sessions/${s.id}`)) continue;
      try { await board.session(s.id); } catch { return; } // 끊기면 멈춘다
    }
  }
}

function md(isoDate: string): { md: string; dow: string } {
  const [y, m, d] = isoDate.split('-').map(Number);
  return { md: `${m}/${d}`, dow: DAYS[new Date(y, m - 1, d).getDay()] };
}

export default function History() {
  const [period, setPeriod] = useState(7);
  const [days, setDays] = useState<DaySummary[] | null>(() => cached<{ days: DaySummary[] }>('/sessions?days=7')?.days ?? null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    setError(null);
    setDays(cached<{ days: DaySummary[] }>(`/sessions?days=${period}`)?.days ?? null);
    board.sessions(period)
      .then((r) => { setDays(r.days); prefetchDetails(r.days); })
      .catch((e) => setError(e.message));
  }, [period]);

  const recorded = days?.filter((d) => d.total_sleep_minutes !== null) ?? [];
  const avg = recorded.length
    ? Math.round(recorded.reduce((a, d) => a + (d.total_sleep_minutes ?? 0), 0) / recorded.length)
    : null;

  return (
    <Screen title="기록" tabs>
      <OfflineNote />
      <div className="seg-ctl" role="group" aria-label="기간">
        {PERIODS.map((p) => (
          <button key={p} className={p === period ? 'on' : ''} aria-pressed={p === period} onClick={() => setPeriod(p)}>
            {p}일
          </button>
        ))}
      </div>
      {!days ? <Loading error={error} /> : (
        <>
          <section className="chartbox">
            <div className="avg">
              {avg === null
                ? <span className="muted">이 기간에는 기록이 없어요</span>
                : <><span className="num">{fmtMin(avg)}</span><span className="small muted">하루 평균, 기록 있는 {recorded.length}일</span></>}
            </div>
            <DayChart days={days} />
          </section>
          {/* 기간·그래프는 고정하고 날짜 목록만 스크롤한다 */}
          <div className="scrollarea">
            <div className="list">
              {[...days].reverse().map((d) => <DayRow key={d.date} day={d} />)}
            </div>
            <p className="small muted">
              날짜는 잠에서 깬 날 기준이에요. 점선 칸은 기록이 없는 날로, 0시간과 구분해요. 연한 부분은 낮잠이에요.
            </p>
          </div>
        </>
      )}
    </Screen>
  );
}

function DayRow({ day }: { day: DaySummary }) {
  const { md: date, dow } = md(day.date);
  if (day.total_sleep_minutes === null) {
    return (
      <div className="dayrow">
        <span className="d"><b className="num">{date}</b>{dow}</span>
        <span className="t muted">기록 없음</span>
        <span className="diff">—</span>
      </div>
    );
  }
  const diff = day.total_sleep_minutes - day.goal_minutes;
  const nightNap = day.sessions.length > 1 || day.nap_minutes > 0;
  return (
    <div className="dayrow">
      <span className="d"><b className="num">{date}</b>{dow}</span>
      <span className="t">
        <span className="num">{fmtMin(day.total_sleep_minutes)}</span>
        {day.sessions.map((s) => (
          <Link key={s.id} to={`/session/${s.id}`}>
            {s.nap ? '낮잠' : '밤잠'} {nightNap ? fmtMin(s.sleep_minutes) : '상세'}
          </Link>
        ))}
      </span>
      <span className={diff >= 0 ? 'diff over' : 'diff short'} aria-label={`목표 대비 ${diff >= 0 ? '+' : '−'}${fmtMin(Math.abs(diff))}`}>
        {diff >= 0 ? `+${fmtMin(diff)}` : `−${fmtMin(-diff)}`}
      </span>
    </div>
  );
}

function DayChart({ days }: { days: DaySummary[] }) {
  const W = 330, H = 160, top = 16, base = 132, left = 6;
  const maxMin = 600; // 10시간까지 그린다
  const y = (m: number) => base - (Math.min(m, maxMin) / maxMin) * (base - top);
  const slot = (W - left * 2) / days.length;
  const bw = Math.min(24, slot * 0.55);
  const labelEvery = days.length > 7 ? 2 : 1;
  const last = days.length - 1;
  return (
    <svg viewBox={`0 0 ${W} ${H}`} className="chart" role="img"
      aria-label={`최근 ${days.length}일 수면 합계 그래프. 점선은 수면 목표`}>
      <line x1={left} x2={W - left} y1={base} y2={base} className="base" />
      {days.map((d, i) => {
        const cx = left + slot * i + slot / 2;
        const dayNum = Number(d.date.slice(8));
        const night = (d.total_sleep_minutes ?? 0) - d.nap_minutes;
        return (
          <g key={d.date}>
            {d.total_sleep_minutes === null ? (
              <rect className="miss" x={cx - bw / 2 + 0.5} width={bw - 1} y={base - 32} height={31.5} rx="5" />
            ) : (
              <>
                <rect x={cx - bw / 2} width={bw} rx="5" className="bar" y={y(night)} height={base - y(night)} />
                {d.nap_minutes > 0 && (
                  <rect x={cx - bw / 2} width={bw} rx="3" className="nap"
                    y={y(d.total_sleep_minutes)} height={Math.max(2, y(night) - y(d.total_sleep_minutes) - 1.5)} />
                )}
              </>
            )}
            {(i % labelEvery === 0 || i === last) && (
              <text x={cx} y={base + 18} textAnchor="middle" className={i === last ? 'today' : undefined}>{dayNum}</text>
            )}
          </g>
        );
      })}
      {/* 그날 기록의 수면 목표. 목표를 바꾼 날이 있으면 그 날부터 높이가 바뀐다 */}
      <GoalLines goals={days.map((d) => d.goal_minutes)} left={left} slot={slot} y={y} />
    </svg>
  );
}
