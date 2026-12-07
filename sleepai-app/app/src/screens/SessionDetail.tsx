import { useEffect, useState } from 'react';
import { useParams } from 'react-router-dom';
import { board, cached } from '../api';
import { dateLabel, fmtMin, hm } from '../format';
import type { EpochLabel, SessionDetail as Detail } from '../types';
import { Loading, OfflineNote, Screen } from '../ui';

const LEGEND: { label: EpochLabel; text: string }[] = [
  { label: 'sleep', text: '수면' },
  { label: 'wake', text: '깸' },
  { label: 'away', text: '부재' },
  { label: 'none', text: '판정 없음' },
];

/** "6:10" 형식 (요약 칸이 좁아서) */
const clock = (m: number) => `${Math.floor(m / 60)}:${String(Math.round(m % 60)).padStart(2, '0')}`;

export default function SessionDetail() {
  const { id } = useParams();
  const [s, setS] = useState<Detail | null>(() => (id ? cached<Detail>(`/sessions/${id}`) : null));
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    // 다른 세션으로 옮기면 그 세션의 마지막 값으로 바꾼다 (같은 화면이 재사용된다)
    setS(id ? cached<Detail>(`/sessions/${id}`) : null);
    setError(null);
    if (id) board.session(id).then(setS).catch((e) => setError(e.message));
  }, [id]);

  if (!s) {
    return <Screen title="세션 상세" back="/history"><OfflineNote /><Loading error={error} /></Screen>;
  }

  return (
    <Screen title={`${dateLabel(s.date)} ${s.nap ? '낮잠' : '밤잠'}`} back="/history">
      <OfflineNote />
      <div className="seq">
        <div><span className="num">{hm(s.bed_in_at)}</span><span className="k">침대 진입</span></div>
        <div><span className="num">{hm(s.sleep_onset_at)}</span><span className="k">입면 추정</span></div>
        <div><span className="num">{hm(s.wake_at)}</span><span className="k">기상</span></div>
      </div>

      <section className="sec">
        <h3>밤사이 상태 (30초 판정)</h3>
        <Band s={s} />
        <div className="legend">
          {LEGEND.map((l) => (
            <span key={l.label}><i className={`sw ${l.label}`} aria-hidden />{l.text}</span>
          ))}
        </div>
      </section>

      <div className="stats">
        <div className="stat">
          <div className="k">수면</div>
          <span className="num">{clock(s.sleep_minutes)}</span>
          <span className="s">목표 {clock(s.goal_minutes)}</span>
        </div>
        <div className="stat">
          <div className="k">중간 각성</div>
          <span className="num">{s.mid_wake_count}회</span>
          <span className="s">{fmtMin(s.mid_wake_minutes)}</span>
        </div>
        <div className="stat">
          <div className="k">판정 없음</div>
          <span className="num">{Math.round(s.none_ratio * 100)}%</span>
          <span className="s">{fmtMin(s.none_minutes)}</span>
        </div>
      </div>

      <section className="sec">
        <h3>알람</h3>
        <p className="note">
          {s.alarm ? (
            <>
              <span className="num">{hm(s.alarm.fired_at)}</span>에 울렸어요.{' '}
              {s.alarm.reason === 'goal_met'
                ? '목표 수면시간을 채워서 깨웠고, '
                : '최종 기상 시각이라 목표 전에 깨웠고, '}
              그때까지 <span className="num">{fmtMin(s.alarm.accumulated_sleep_minutes)}</span> 잤어요.
            </>
          ) : '이 수면에는 알람이 없었어요.'}
        </p>
      </section>
      <p className="small muted">깬 시간, 부재, 판정 없는 시간은 수면 시간에서 빠져요.</p>
    </Screen>
  );
}

/** 30초 판정을 이어진 구간으로 묶어 띠로 그린다. 잠든 구간은 아래, 깬 구간은 위 */
function Band({ s }: { s: Detail }) {
  const start = Date.parse(s.bed_in_at);
  const end = Date.parse(s.end_at);
  const span = end - start || 1;
  const segs: { label: EpochLabel; from: number; to: number }[] = [];
  for (const e of s.epochs) {
    const t = Date.parse(e.t);
    const last = segs[segs.length - 1];
    if (last && last.label === e.label) last.to = t + 30000;
    else segs.push({ label: e.label, from: t, to: t + 30000 });
  }
  const pct = (t: number) => `${((t - start) / span) * 100}%`;
  return (
    <>
      <div className="band" role="img" aria-label={`밤사이 상태: ${hm(start)}부터 ${hm(end)}까지`}>
        {segs.map((g) => (
          <span key={g.from} className={`seg ${g.label}`}
            style={{ left: pct(g.from), width: `${((g.to - g.from) / span) * 100}%` }} />
        ))}
      </div>
      <div className="band-ax">
        <span className="num">{hm(start)}</span>
        <span className="num">{hm(start + span / 2)}</span>
        <span className="num">{hm(end)}</span>
      </div>
    </>
  );
}
