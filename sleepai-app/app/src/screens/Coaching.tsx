import { useEffect, useState } from 'react';
import { ApiError, board, cached, useConn } from '../api';
import { dateLabel, fmtMin } from '../format';
import { Icon } from '../icons';
import GoalLines from '../components/GoalLines';
import type { DaySummary, SleepDebt } from '../types';
import { TIPS_TITLE, tipsFor } from '../sleepTips';
import { queueSettings } from '../pendingSettings';
import { Loading, NonMedical, OfflineNote, Screen, Sheet } from '../ui';

// 설계서 9.2의 상황별 문구
const MESSAGE: Record<SleepDebt['status'], string> = {
  insufficient: '기록이 조금 더 필요해요',
  met: '목표만큼 잘 자고 있어요',
  temporary: '며칠 목표보다 적게 잔 날이 있어요',
  persistent: '목표보다 적게 잔 날이 이어졌어요',
};

const DAYS = ['일', '월', '화', '수', '목', '금', '토'];

/** 짧은 차이 표기: 50분, 1:20 */
const short = (m: number) => (m < 60 ? `${m}분` : `${Math.floor(m / 60)}:${String(m % 60).padStart(2, '0')}`);

/**
 * 최근 7일 막대: 기록 화면처럼 그날 수면과 그날 목표(점선)를 함께 그린다.
 * 모자란 만큼은 막대 위 호박색 칸, 더 잔 만큼은 목표선 위 초록 부분. 날짜별 값은 /sessions?days=7에서 계산한다.
 */
function WeekBars({ days }: { days: DaySummary[] }) {
  const W = 330, H = 176, top = 24, base = 136, left = 6;
  const maxMin = Math.max(600, ...days.map((d) => Math.max(d.total_sleep_minutes ?? 0, d.goal_minutes)));
  const y = (m: number) => base - (m / maxMin) * (base - top);
  const slot = (W - left * 2) / days.length;
  const bw = Math.min(26, slot * 0.56);
  return (
    <section className="chartbox flex">
      <svg viewBox={`0 0 ${W} ${H}`} className="chart" role="img" aria-label="최근 7일 수면과 목표. 점선은 그날 목표, 호박색 칸은 모자란 만큼, 초록은 더 잔 만큼, 점선 칸은 기록이 없는 날">
        <line x1={left} x2={W - left} y1={base} y2={base} className="base" />
        {days.map((d, i) => {
          const cx = left + slot * i + slot / 2;
          const [yy, mm, dd] = d.date.split('-').map(Number);
          const dow = DAYS[new Date(yy, mm - 1, dd).getDay()];
          const t = d.total_sleep_minutes;
          const g = d.goal_minutes;
          const diff = t === null ? null : t - g;
          const x = cx - bw / 2;
          return (
            <g key={d.date}>
              <title>{`${mm}/${dd} ${t === null ? '기록 없음' : `${fmtMin(t)}, 목표 ${fmtMin(g)}`}`}</title>
              {t === null ? (
                <rect className="miss" x={x + 0.5} width={bw - 1} y={base - 32} height={31.5} rx="5" />
              ) : (
                <>
                  <rect className="bar" x={x} width={bw} y={y(Math.min(t, g))} height={base - y(Math.min(t, g))} rx="5" />
                  {t > g && <rect className="over" x={x} width={bw} y={y(t)} height={y(g) - y(t) + 5} rx="5" />}
                  {t < g && <rect className="gap" x={x} width={bw} y={y(g) + 2} height={Math.max(0, y(t) - y(g) - 4)} rx="4" />}
                </>
              )}
              {diff !== null && diff !== 0 && (
                <text x={cx} y={y(Math.max(t!, g)) - 7} textAnchor="middle" className={diff > 0 ? 'diff-over' : 'diff-short'}>
                  {diff > 0 ? `+${short(diff)}` : `−${short(-diff)}`}
                </text>
              )}
              <text x={cx} y={base + 17} textAnchor="middle" className="day-num">{dd}</text>
              <text x={cx} y={base + 32} textAnchor="middle">{dow}</text>
            </g>
          );
        })}
        <GoalLines goals={days.map((d) => d.goal_minutes)} left={left} slot={slot} y={y} />
      </svg>
      {/* 설명 문단 대신 범례 한 줄 (더 잔 날이 모자란 날을 채운다는 설명은 계산 방법 시트에 있다) */}
      <div className="chart-legend" aria-hidden>
        <span><i className="goal" />목표</span>
        <span><i className="gap" />모자람</span>
        <span><i className="over" />더 잠</span>
        <span><i className="miss" />기록 없음</span>
      </div>
    </section>
  );
}

export default function Coaching() {
  const conn = useConn();
  const [d, setD] = useState<SleepDebt | null>(() => cached<SleepDebt>('/sleep-debt'));
  const [week, setWeek] = useState<DaySummary[] | null>(() => cached<{ days: DaySummary[] }>('/sessions?days=7')?.days ?? null);
  const [error, setError] = useState<string | null>(null);
  const [showHow, setShowHow] = useState(false);
  const [answer, setAnswer] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [tipIdx, setTipIdx] = useState(0);

  useEffect(() => {
    board.sleepDebt().then(setD).catch((e) => setError(e.message));
    board.sessions(7).then((r) => setWeek(r.days)).catch(() => { /* 마지막 값 유지 */ });
  }, []);

  if (!d) return <Screen title="코칭" tabs><OfflineNote /><Loading error={error} /></Screen>;

  // 수면 목표(하나)는 사용자가 ‘늘리기’를 누른 때만 /settings로 바뀐다
  const accept = async () => {
    if (!d.suggestion) return;
    setBusy(true);
    const goal = d.suggestion.new_goal_minutes;
    const later = () => {
      queueSettings({ goal_minutes: goal });
      setAnswer(`보드와 연결되면 수면 목표를 ${fmtMin(goal)}으로 바꿀게요.`);
    };
    try {
      if (!conn.online) { later(); return; }
      await board.saveSettings({ goal_minutes: goal });
      setAnswer(`수면 목표를 ${fmtMin(goal)}으로 늘렸어요.`);
    } catch (e) {
      if (e instanceof ApiError && e.status === 0) later();
      else setAnswer(e instanceof Error ? e.message : '바꾸지 못했어요');
    } finally {
      setBusy(false);
    }
  };

  const tips = tipsFor(d.status);
  const tip = tips.length ? tips[tipIdx % tips.length] : null;
  const clock = (m: number) => `${Math.floor(m / 60)}:${String(m % 60).padStart(2, '0')}`;

  return (
    <Screen title="코칭" tabs>
      <OfflineNote />
      <section>
        {d.debt_minutes !== null && d.debt_minutes > 0 ? (
          <p className="debt">최근 7일 동안 목표보다<span className="num">{fmtMin(d.debt_minutes)}</span>덜 잤어요</p>
        ) : (
          <p className="debt">{d.debt_minutes === null ? '자료가 부족해요' : MESSAGE[d.status]}</p>
        )}
        <div className="period">
          <p className="small muted">
            {dateLabel(d.period.from)} – {dateLabel(d.period.to)}, 유효한 날 <span className="num">{d.valid_days}</span>일
            {d.status === 'insufficient' && '. 3일 이상이면 계산해요.'}
          </p>
          <button className="link" onClick={() => setShowHow(true)}>계산 방법</button>
        </div>
      </section>

      {week && week.length > 0 && <WeekBars days={week.slice(-7)} />}

      {d.suggestion && (
        <section className="suggest">
          <h2>{MESSAGE[d.status]}. 목표를 {fmtMin(d.suggestion.add_minutes)} 늘릴까요?</h2>
          <div className="change">
            <span className="num from">{clock(d.suggestion.new_goal_minutes - d.suggestion.add_minutes)}</span>
            <Icon name="arrow" />
            <span className="num">{clock(d.suggestion.new_goal_minutes)}</span>
          </div>
          <p className="small muted">
            늘린 목표를 채우려면 <span className="num">{d.suggestion.recommended_bedtime}</span>쯤 눕는 걸 권해요.
          </p>
          {answer ? <p className="small ok" style={{ marginTop: 10 }} role="status">{answer}</p> : (
            <div className="btns" style={{ marginTop: 10 }}>
              <button className="btn primary" disabled={busy} onClick={accept}>{fmtMin(d.suggestion.add_minutes)} 늘리기</button>
              <button className="btn" disabled={busy} onClick={() => setAnswer('목표를 그대로 뒀어요.')}>그대로 두기</button>
            </div>
          )}
        </section>
      )}
      {!d.suggestion && d.debt_minutes !== null && d.debt_minutes > 0 && (
        <p className="muted">{MESSAGE[d.status]}</p>
      )}

      {/* 습관 안내는 한 장씩 넘겨 본다 (목록을 펼치면 화면이 길어진다) */}
      {tip && (
        <section className="tipcard" aria-live="polite">
          <div className="tiphead">
            <h3>{TIPS_TITLE[d.status]} <span className="num">{tipIdx % tips.length + 1}/{tips.length}</span></h3>
            {tips.length > 1 && (
              <button className="link" onClick={() => setTipIdx(tipIdx + 1)}>다음</button>
            )}
          </div>
          <b>{tip.title}</b>
          <p>{tip.body}</p>
        </section>
      )}
      <p className="foot">일반적인 수면 습관 안내예요. 잠 문제가 오래 이어지면 전문가와 상담해 보세요.</p>
      <NonMedical />

      {showHow && (
        <Sheet title="계산 방법" onClose={() => setShowHow(false)}>
          <p>
            유효한 날의 ‘목표 − 그날 수면 합계’를 모두 더해요. 목표보다 더 잔 날은 모자란 날을
            채워 주고, 합이 0보다 작으면 0으로 봐요. 기록이 없는 날과 판정 없는 시간이 많은 날은 빼요. 유효한 날이 3일보다 적으면
            ‘자료 부족’으로 표시해요.
          </p>
          <p style={{ marginTop: 10 }}>
            그래프의 점선은 그날 목표예요. 호박색 칸은 모자란 만큼, 초록은 목표보다 더 잔 만큼이고, 점선 칸은 기록이 없는 날이에요.
          </p>
          <button className="btn" style={{ marginTop: 18 }} onClick={() => setShowHow(false)}>닫기</button>
        </Sheet>
      )}
    </Screen>
  );
}
