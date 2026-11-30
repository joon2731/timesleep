import { useEffect, useState } from 'react';
import { board, cached, useConn } from '../api';
import { dateLabel, fmtMin } from '../format';
import type { SleepDebt } from '../types';
import { TIPS_TITLE, tipsFor } from '../sleepTips';
import { queueSettings } from '../pendingSettings';
import { ApiError } from '../api';
import { Card, Loading, NonMedical, OfflineNote, Screen } from '../ui';

// 설계서 9.2의 상황별 문구
const MESSAGE: Record<SleepDebt['status'], string> = {
  insufficient: '기록이 조금 더 필요해요',
  met: '목표만큼 잘 자고 있어요',
  temporary: '며칠 목표보다 적게 잔 날이 있어요',
  persistent: '목표보다 적게 잔 날이 이어졌어요',
};

export default function Coaching() {
  const conn = useConn();
  const [d, setD] = useState<SleepDebt | null>(() => cached<SleepDebt>('/sleep-debt'));
  const [error, setError] = useState<string | null>(null);
  const [showHow, setShowHow] = useState(false);
  const [answer, setAnswer] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [allTips, setAllTips] = useState(false);

  useEffect(() => {
    board.sleepDebt().then(setD).catch((e) => setError(e.message));
  }, []);

  if (!d) return <Screen title="코칭" tabs><OfflineNote /><Loading error={error} /></Screen>;

  // 목표는 사용자가 ‘늘리기’를 누른 때만 /settings로 바뀐다
  const accept = async () => {
    if (!d.suggestion) return;
    setBusy(true);
    const goal = d.suggestion.new_goal_minutes;
    const later = () => {
      queueSettings({ goal_minutes: goal });
      setAnswer(`보드와 연결되면 목표를 ${fmtMin(goal)}으로 바꿀게요.`);
    };
    try {
      if (!conn.online) { later(); return; }
      await board.saveSettings({ goal_minutes: goal });
      setAnswer(`목표를 ${fmtMin(goal)}으로 바꿨어요.`);
    } catch (e) {
      if (e instanceof ApiError && e.status === 0) later();
      else setAnswer(e instanceof Error ? e.message : '바꾸지 못했어요');
    } finally {
      setBusy(false);
    }
  };

  const evidence = d.evidence_dates.map(dateLabel).join(', ');

  return (
    <Screen title="코칭" tabs>
      <OfflineNote />
      <Card label="최근 7일 수면 부족">
        <div className="big-number">
          {d.debt_minutes === null ? '자료 부족' : fmtMin(d.debt_minutes)}
        </div>
        <div className="muted">{dateLabel(d.period.from)} ~ {dateLabel(d.period.to)}</div>
        <div>유효 {d.valid_days}일 / {d.total_days}일</div>
        <button className="link" onClick={() => setShowHow(!showHow)}>
          계산 방법 {showHow ? '접기' : '보기'} ›
        </button>
        {showHow && (
          <p className="muted small">
            유효한 날마다 ‘그날 목표 − 그날 수면 합계’를 구하고, 모자란 날의 값만 더해요.
            기록이 없는 날과 판정 없는 시간이 많은 날은 빼요. 유효한 날이 3일보다 적으면
            ‘자료 부족’으로 표시해요.
          </p>
        )}
      </Card>

      <Card>
        <div className="strong">{MESSAGE[d.status]}</div>
        {d.status === 'insufficient' && <div className="muted">근거: 유효 {d.valid_days}일</div>}
        {d.status === 'met' && (
          <div className="muted">근거: {dateLabel(d.period.from)} ~ {dateLabel(d.period.to)}</div>
        )}
        {evidence && <div className="muted">근거: {evidence} 목표 미달</div>}
      </Card>

      {d.suggestion && (
        <Card tone="tint">
          <div className="strong">다음 목표를 {fmtMin(d.suggestion.add_minutes)} 늘릴까요?</div>
          <div>
            {fmtMin(d.suggestion.new_goal_minutes - d.suggestion.add_minutes)} → {fmtMin(d.suggestion.new_goal_minutes)}
          </div>
          <div className="muted">
            늘린 목표를 채우려면 {d.suggestion.recommended_bedtime}쯤 눕는 걸 권장해요.
          </div>
          {answer ? <p className="ok">{answer}</p> : (
            <div className="btn-row">
              <button className="btn primary" disabled={busy} onClick={accept}>늘리기</button>
              <button className="btn" disabled={busy} onClick={() => setAnswer('목표를 그대로 뒀어요.')}>
                그대로 두기
              </button>
            </div>
          )}
        </Card>
      )}
      <Card label={TIPS_TITLE[d.status]}>
        {tipsFor(d.status).slice(0, allTips ? undefined : 3).map((t) => (
          <div key={t.id} className="tip">
            <div className="strong">{t.title}</div>
            <div className="muted small">{t.body}</div>
          </div>
        ))}
        <button className="link" onClick={() => setAllTips(!allTips)}>
          {allTips ? '접기' : '더 보기'} ›
        </button>
        <p className="muted small">
          일반적인 수면 습관 안내예요. 잠 문제가 오래 이어지면 전문가와 상담해 보세요.
        </p>
      </Card>
      <NonMedical />
    </Screen>
  );
}
