import { useEffect, useState } from 'react';
import { useParams } from 'react-router-dom';
import { board, cached } from '../api';
import { dateLabel, fmtMin, hm } from '../format';
import type { EpochLabel, SessionDetail as Detail } from '../types';
import { Card, Loading, OfflineNote, Row, Screen } from '../ui';

const LEGEND: { label: EpochLabel; text: string }[] = [
  { label: 'sleep', text: '수면' },
  { label: 'wake', text: '기상' },
  { label: 'away', text: '부재' },
  { label: 'none', text: '판정 없음' },
];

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
    <Screen title={`${dateLabel(s.date)} ${s.nap ? '낮잠' : '수면'}`} back="/history">
      <OfflineNote />
      <Card>
        <Row k="침대 진입" v={hm(s.bed_in_at)} />
        <Row k="입면 추정" v={hm(s.sleep_onset_at)} />
        <Row k="기상" v={hm(s.wake_at)} />
      </Card>

      <Card label="밤사이 상태 (30초 판정)">
        <Timeline s={s} />
        <div className="legend">
          {LEGEND.map((l) => (
            <span key={l.label}><i className={`sw ${l.label}`} aria-hidden />{l.text}</span>
          ))}
        </div>
      </Card>

      <Card label="수면 요약">
        <div className="strong">수면 {fmtMin(s.sleep_minutes)} / 목표 {fmtMin(s.goal_minutes)}</div>
        <div>중간 각성 {s.mid_wake_count}회 · {fmtMin(s.mid_wake_minutes)}</div>
        <div>판정 없음 {Math.round(s.none_ratio * 100)}% ({fmtMin(s.none_minutes)})</div>
        <p className="muted small">기상·부재·판정 없는 시간은 수면 시간에서 빠져요.</p>
      </Card>

      <Card label="알람 결과">
        {s.alarm ? (
          <>
            <div className="strong">
              {hm(s.alarm.fired_at)} 울림 · {s.alarm.reason === 'goal_met' ? '목표 충족' : '최종 기상 시각'}
            </div>
            <div className="muted">당시 누적 수면 {fmtMin(s.alarm.accumulated_sleep_minutes)}</div>
          </>
        ) : (
          <div className="muted">이 세션에는 알람이 없었어요.</div>
        )}
      </Card>
    </Screen>
  );
}

/** 30초 판정을 이어진 구간으로 묶어 띠로 그린다 */
function Timeline({ s }: { s: Detail }) {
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
  const mid = start + span / 2;
  return (
    <>
      <svg viewBox="0 0 1000 60" preserveAspectRatio="none" className="timeline" role="img"
        aria-label="밤사이 상태 타임라인">
        {segs.map((g) => (
          <rect key={g.from} className={`seg ${g.label}`} y="0" height="60"
            x={((g.from - start) / span) * 1000} width={((g.to - g.from) / span) * 1000} />
        ))}
      </svg>
      <div className="timeline-axis">
        <span>{hm(start)}</span><span>{hm(mid)}</span><span>{hm(end)}</span>
      </div>
    </>
  );
}
