import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { board, useConn } from '../api';
import { dur, GOAL_MAX, GOAL_MIN } from '../dialMath';
import { Icon } from '../icons';
import { onPendingResult, usePending, withPending } from '../pendingSettings';
import { currentSettings, daysLabel, DAY_NAMES, freeDays, goalCheck, plannedAverage, plannedOf, saveSettingsPatch } from '../schedules';
import type { Settings } from '../types';
import { Loading, OfflineNote, Screen, Sheet } from '../ui';

const GOAL_STEP = 15;


/**
 * 수면 일정 (애플 건강 ‘전체 시간 지정’ 방식, ADR-0010).
 * 맨 위에 수면 목표 하나, 그 아래 요일별 일정(취침·기상·알람). 일정은 목표를 채우는지 보여 준다.
 * 어느 일정에도 없는 요일은 알람 없이 기록만 한다.
 */
export default function SleepSettings() {
  const conn = useConn();
  const pending = usePending();
  const [s, setS] = useState<Settings | null>(currentSettings);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [goalSheet, setGoalSheet] = useState<number | null>(null);
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<{ ok: boolean; text: string } | null>(null);

  useEffect(() => {
    board.settings().then((x) => setS(withPending(x))).catch((e) => setLoadError(e.message));
    return onPendingResult((r) => { if (r.kind === 'synced') setS(r.settings); });
  }, []);
  // 모아 둔 변경이 생기거나 사라지면 다시 얹는다
  useEffect(() => { const c = currentSettings(); if (c) setS(c); }, [pending]);

  if (!s) return <Screen title="수면 일정" back="/home"><OfflineNote /><Loading error={loadError} /></Screen>;

  const free = freeDays(s.schedules);
  const avg = plannedAverage(s.schedules);

  const saveGoal = async () => {
    if (goalSheet === null) return;
    setBusy(true);
    const r = await saveSettingsPatch({ goal_minutes: goalSheet }, conn.online);
    setBusy(false);
    setResult(r);
    if (r.ok) { setS(r.settings ?? { ...s, goal_minutes: goalSheet }); setGoalSheet(null); }
  };

  return (
    <Screen title="수면 일정" back="/home">
      <OfflineNote />
      {pending && (
        <div className="callout">
          <Icon name="info" />
          <span>보드에 아직 반영되지 않은 변경이 있어요. 연결되면 자동으로 반영돼요.</span>
        </div>
      )}

      <div className="list">
        <button className="li" onClick={() => { setGoalSheet(s.goal_minutes); setResult(null); }}>
          <span>수면 목표</span>
          <span className="v"><span className="num">{dur(s.goal_minutes)}</span><Icon name="chev" className="chev" /></span>
        </button>
      </div>
      {result && <p className={result.ok ? 'small ok' : 'small error'} role="status" style={{ marginTop: -10 }}>{result.text}</p>}
      {avg !== null && (
        <p className="small muted" style={{ marginTop: -10 }}>
          일정대로 자면 하루 평균 <span className="num">{dur(avg)}</span>, {goalCheck(avg, s.goal_minutes).text}.
          기록과 코칭은 수면 목표와 비교해요.
        </p>
      )}

      {s.schedules.map((x) => {
        const planned = plannedOf(x);
        const chk = goalCheck(planned, s.goal_minutes);
        return (
          <Link key={x.id} to={`/settings/${x.id}`} className="panel sched" aria-label={`${daysLabel(x.days)} 일정 편집`}>
            <div className="sched-head">
              <span className="sched-days">{daysLabel(x.days)}</span>
              <span className={chk.ok ? 'small muted' : 'small warn'}>{dur(planned)}{chk.ok ? '' : `, ${chk.text}`}</span>
              <Icon name="chev" className="chev" />
            </div>
            <div className="sched-times">
              <div>
                <span className="k"><Icon name="bed" />취침</span>
                <span className="num">{x.bed_time}</span>
              </div>
              <div className={x.alarm_enabled ? undefined : 'off'}>
                <span className="k"><Icon name="bell" />{x.alarm_enabled ? '기상' : '기상, 알람 없음'}</span>
                <span className="num">{x.wake_earliest}<small>–{x.wake_latest}</small></span>
              </div>
            </div>
          </Link>
        );
      })}

      {free.length > 0 && <Link to="/settings/new" className="btn">일정 추가</Link>}
      <p className="small muted">
        {free.length > 0 && <>일정이 없는 요일({free.map((d) => DAY_NAMES[d]).join('·')})은 알람 없이 수면만 기록해요. </>}
        요일은 일어나는 날 기준이에요. 토요일 일정은 금요일 밤에 자고 토요일 아침에 일어나는 일정이에요.
      </p>

      {goalSheet !== null && (
        <Sheet title="수면 목표" onClose={() => setGoalSheet(null)}>
          <p>하루에 자고 싶은 시간이에요. 기록과 코칭은 이 목표와 비교하고, 일정은 목표를 채우는지 알려 줘요.</p>
          <div className="stepper">
            <button className="round" aria-label="15분 줄이기" disabled={goalSheet <= GOAL_MIN}
              onClick={() => setGoalSheet(Math.max(GOAL_MIN, goalSheet - GOAL_STEP))}>−</button>
            <span className="num" aria-live="polite">{dur(goalSheet)}</span>
            <button className="round" aria-label="15분 늘리기" disabled={goalSheet >= GOAL_MAX}
              onClick={() => setGoalSheet(Math.min(GOAL_MAX, goalSheet + GOAL_STEP))}>+</button>
          </div>
          <button className="btn primary" disabled={busy || goalSheet === s.goal_minutes} onClick={saveGoal}>
            {busy ? '저장하는 중…' : conn.online ? '저장' : '연결되면 반영하기'}
          </button>
          <button className="btn quiet" onClick={() => setGoalSheet(null)}>닫기</button>
        </Sheet>
      )}
    </Screen>
  );
}
