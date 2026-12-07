import { useEffect, useMemo, useState } from 'react';
import { useNavigate, useParams } from 'react-router-dom';
import { board, useConn } from '../api';
import SleepDial from '../components/SleepDial';
import { fromSchedule, toSchedule, type DialValue } from '../dialMath';
import { withPending } from '../pendingSettings';
import { currentSettings, DAY_NAMES, daysLabel, freeDays, goalCheck, newId, plannedOf, putSchedule, removeSchedule, saveSettingsPatch, WEEK } from '../schedules';
import type { Schedule, Settings } from '../types';
import { Icon } from '../icons';
import { dur, hm, mod } from '../dialMath';
import { Loading, OfflineNote, Screen, Sheet } from '../ui';

/** 새 일정 기본값: 비어 있는 요일 전부, 시각은 첫 일정을 따르고 없으면 목표만큼 자는 07:00 기상(최종 07:30) */
function blank(s: Settings): Schedule {
  const base = s.schedules[0];
  return {
    id: newId(),
    days: freeDays(s.schedules),
    bed_time: base?.bed_time ?? hm(mod(7 * 60 - s.goal_minutes)),
    wake_earliest: base?.wake_earliest ?? '07:00',
    wake_latest: base?.wake_latest ?? '07:30',
    alarm_enabled: true,
  };
}

/** 일정 하나 편집: 요일 칩, 다이얼, 알람 (애플 건강 ‘시간 지정 편집’과 같은 구성) */
export default function ScheduleEdit() {
  const { id } = useParams();
  const nav = useNavigate();
  const conn = useConn();
  const isNew = id === 'new';
  const [s, setS] = useState<Settings | null>(currentSettings);
  const [form, setForm] = useState<Schedule | null>(null);
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<{ ok: boolean; text: string } | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [askDelete, setAskDelete] = useState(false);

  useEffect(() => {
    board.settings().then((x) => setS(withPending(x))).catch((e) => setLoadError(e.message));
  }, []);
  // 설정을 처음 받았을 때 한 번만 폼을 채운다
  useEffect(() => {
    if (!s || form) return;
    const found = s.schedules.find((x) => x.id === id);
    if (found) setForm(found);
    else if (isNew) setForm(blank(s));
    else setLoadError('이 일정을 찾을 수 없어요');
  }, [s, form, id, isNew]);

  const dial = useMemo(() => (form ? fromSchedule(form) : null), [form]);
  if (!s || !form || !dial) return <Screen title={isNew ? '새 일정' : '일정 편집'} back="/settings"><OfflineNote /><Loading error={loadError} /></Screen>;

  const original = s.schedules.find((x) => x.id === form.id);
  const dirty = !original || JSON.stringify(original) !== JSON.stringify(form);
  const owner = (d: number) => s.schedules.find((x) => x.id !== form.id && x.days.includes(d));
  const moved = form.days.filter((d) => owner(d));

  const set = (patch: Partial<Schedule>) => { setForm({ ...form, ...patch }); setResult(null); };
  const toggle = (d: number) => set({ days: form.days.includes(d) ? form.days.filter((x) => x !== d) : [...form.days, d] });
  const onDial = (v: DialValue) => set(toSchedule(v));
  const chk = goalCheck(plannedOf(form), s.goal_minutes);

  const commit = async (next: Pick<Settings, 'schedules'>) => {
    setBusy(true);
    setResult(null);
    const r = await saveSettingsPatch(next, conn.online);
    setBusy(false);
    if (r.ok) nav('/settings', { replace: true });
    else setResult(r);
  };
  const save = () => commit({ schedules: putSchedule(s.schedules, form) });
  const remove = () => { setAskDelete(false); commit({ schedules: removeSchedule(s.schedules, form.id) }); };

  return (
    <Screen title={isNew ? '새 일정' : '일정 편집'} back="/settings">
      <OfflineNote />
      <section className="sec">
        <h3>요일</h3>
        <div className="daychips" role="group" aria-label="일어나는 요일">
          {WEEK.map((d) => {
            const on = form.days.includes(d);
            const other = owner(d);
            return (
              <button
                key={d}
                className={on ? 'daychip on' : 'daychip'}
                aria-pressed={on}
                aria-label={`${DAY_NAMES[d]}요일${other ? `, 지금 ${daysLabel(other.days)} 일정` : ''}`}
                onClick={() => toggle(d)}
              >
                {DAY_NAMES[d]}
                {other && <i className="dot" aria-hidden />}
              </button>
            );
          })}
        </div>
        <p className="small muted" style={{ marginTop: 8 }}>
          {moved.length > 0
            ? <>{moved.map((d) => DAY_NAMES[d]).join('·')}요일은 다른 일정에서 이 일정으로 옮겨와요.</>
            : <>점이 있는 요일은 다른 일정에 들어 있어요. 고르면 이 일정으로 옮겨와요.</>}
        </p>
      </section>

      <SleepDial value={dial} onChange={onDial} />
      {/* 애플 건강처럼 이 시각이 수면 목표를 채우는지 알려 준다 */}
      <p className={chk.ok ? 'goalcheck ok' : 'goalcheck warn'} role="status" style={{ marginTop: -10 }}>
        <Icon name={chk.ok ? 'check' : 'info'} />
        <span>{chk.ok ? <>이렇게 자면 수면 목표 <span className="num">{dur(s.goal_minutes)}</span>을 채워요.</> : <>{chk.text}. 수면 목표는 <span className="num">{dur(s.goal_minutes)}</span>이에요.</>}</span>
      </p>

      <div className="list">
        <label className="li">
          <span>알람</span>
          <input className="switch" type="checkbox" role="switch" checked={form.alarm_enabled}
            onChange={(e) => set({ alarm_enabled: e.target.checked })} />
        </label>
      </div>
      <p className="small muted" style={{ marginTop: -10 }}>
        {form.alarm_enabled
          ? '기상 구간 안에서 목표만큼 자면 깨우고, 못 채워도 최종 기상 시각에는 깨워요.'
          : '알람 없이 목표만 기록과 코칭에 써요.'}
      </p>
      {!isNew && (
        <button className="btn quiet danger" disabled={busy} onClick={() => setAskDelete(true)}>일정 삭제</button>
      )}

      <div className="dock">
        <button className="btn primary" disabled={!dirty || busy || form.days.length === 0} onClick={save}>
          {busy ? '저장하는 중…' : conn.online ? '저장' : '연결되면 반영하기'}
        </button>
        {result
          ? <p className={result.ok ? 'hint ok' : 'hint error'} role="status">{result.text}</p>
          : form.days.length === 0
            ? <p className="hint">요일을 하나 이상 골라 주세요.</p>
            : !conn.online && dirty && <p className="hint">그 전까지 알람은 이전 일정으로 동작해요.</p>}
      </div>

      {askDelete && (
        <Sheet title="이 일정을 지울까요?" onClose={() => setAskDelete(false)}>
          <p>{daysLabel(form.days)}에는 목표와 알람 없이 수면만 기록해요.</p>
          <button className="btn primary" disabled={busy} onClick={remove}>일정 삭제</button>
          <button className="btn quiet" onClick={() => setAskDelete(false)}>그대로 두기</button>
        </Sheet>
      )}
    </Screen>
  );
}
