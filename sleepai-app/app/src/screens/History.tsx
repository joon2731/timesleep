import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { board, cached } from '../api';
import { dateLabel, fmtMin } from '../format';
import type { DaySummary } from '../types';
import { Card, Loading, OfflineNote, Screen } from '../ui';

const PERIODS = [7, 14];

// 연결된 동안 목록에 있는 세션 상세를 미리 받아 둔다. 연결이 끊겨도 상세를 열 수 있게 (메모리에만 둔다)
async function prefetchDetails(days: DaySummary[]) {
  for (const day of days) {
    for (const s of day.sessions) {
      if (cached(`/sessions/${s.id}`)) continue;
      try { await board.session(s.id); } catch { return; } // 끊기면 멈춘다
    }
  }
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

  return (
    <Screen title="기록" tabs>
      <OfflineNote />
      <div className="segmented" role="group" aria-label="기간">
        {PERIODS.map((p) => (
          <button key={p} className={p === period ? 'on' : ''} onClick={() => setPeriod(p)}>
            {p}일
          </button>
        ))}
      </div>
      {!days ? <Loading error={error} /> : (
        <>
          <Card label="일별 수면 합계">
            <DayChart days={days} />
            <p className="muted small">연한 부분은 낮잠, ‘없음’(–)은 기록이 없는 날이에요.</p>
          </Card>
          <Card>
            {[...days].reverse().map((d) => <DayRow key={d.date} day={d} />)}
          </Card>
          <p className="muted small">날짜는 잠에서 깬 날(현지 시간) 기준이에요.</p>
        </>
      )}
    </Screen>
  );
}

function DayRow({ day }: { day: DaySummary }) {
  if (day.total_sleep_minutes === null) {
    return (
      <div className="day">
        <div className="strong">{dateLabel(day.date)} 기록 없음</div>
        <div className="muted">0시간 수면과 구분해 표시해요</div>
      </div>
    );
  }
  const diff = day.total_sleep_minutes - day.goal_minutes;
  return (
    <div className="day">
      <div className="strong">{dateLabel(day.date)} {fmtMin(day.total_sleep_minutes)}</div>
      <div className="muted">
        세션 {day.sessions.length}
        {day.nap_minutes > 0 && ' (낮잠 포함)'}
        {' · 목표 대비 '}
        {diff >= 0 ? `+${fmtMin(diff)}` : `−${fmtMin(-diff)}`}
      </div>
      <div className="session-links">
        {day.sessions.map((s) => (
          <Link key={s.id} to={`/session/${s.id}`}>
            {s.nap ? '낮잠' : '밤잠'} {fmtMin(s.sleep_minutes)} ›
          </Link>
        ))}
      </div>
    </div>
  );
}

function DayChart({ days }: { days: DaySummary[] }) {
  const W = 320, H = 150, top = 14, base = 122, left = 4;
  const maxMin = 600; // 10시간까지 그린다
  const y = (m: number) => base - (Math.min(m, maxMin) / maxMin) * (base - top);
  const slot = (W - left * 2) / days.length;
  const bw = Math.min(22, slot * 0.6);
  const goal = days[days.length - 1].goal_minutes;
  const labelEvery = days.length > 7 ? 2 : 1;
  return (
    <svg viewBox={`0 0 ${W} ${H}`} className="chart" role="img"
      aria-label={`최근 ${days.length}일 수면 합계 그래프`}>
      <line x1={left} x2={W - left} y1={y(goal)} y2={y(goal)} className="goal-line" />
      <text x={W - left} y={y(goal) - 4} textAnchor="end" className="chart-text">목표 {fmtMin(goal)}</text>
      <line x1={left} x2={W - left} y1={base} y2={base} className="axis" />
      {days.map((d, i) => {
        const cx = left + slot * i + slot / 2;
        const dayNum = Number(d.date.slice(8));
        return (
          <g key={d.date}>
            {d.total_sleep_minutes === null ? (
              <text x={cx} y={base - 6} textAnchor="middle" className="chart-text">
                {days.length > 7 ? '–' : '없음'}
              </text>
            ) : (
              <>
                <rect x={cx - bw / 2} width={bw} rx="3" className="bar"
                  y={y(d.total_sleep_minutes - d.nap_minutes)}
                  height={base - y(d.total_sleep_minutes - d.nap_minutes)} />
                {d.nap_minutes > 0 && (
                  <rect x={cx - bw / 2} width={bw} rx="3" className="bar nap"
                    y={y(d.total_sleep_minutes)}
                    height={y(d.total_sleep_minutes - d.nap_minutes) - y(d.total_sleep_minutes) - 1} />
                )}
              </>
            )}
            {i % labelEvery === 0 && (
              <text x={cx} y={base + 16} textAnchor="middle" className="chart-text">{dayNum}</text>
            )}
          </g>
        );
      })}
    </svg>
  );
}
