import { useEffect, useState } from 'react';
import { ApiError, board, cached, useConn } from '../api';
import { diffSettings, onPendingResult, queueSettings, usePending, withPending } from '../pendingSettings';
import { fmtMin } from '../format';
import type { Settings } from '../types';
import { Card, Loading, OfflineNote, Screen } from '../ui';

export default function SleepSettings() {
  const conn = useConn();
  const pending = usePending();
  const initial = () => { const c = cached<Settings>('/settings'); return c ? withPending(c) : null; };
  const [saved, setSaved] = useState<Settings | null>(initial);
  const [form, setForm] = useState<Settings | null>(initial);
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<{ ok: boolean; text: string } | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);

  useEffect(() => {
    board.settings()
      .then((s) => { const v = withPending(s); setSaved(v); setForm(v); })
      .catch((e) => setLoadError(e.message));
    // 대기 중이던 변경이 보드에 반영되면 보드 값으로 맞춘다
    return onPendingResult((r) => {
      if (r.kind === 'synced') { setSaved(r.settings); setForm(r.settings); }
    });
  }, []);

  if (!form || !saved) {
    return <Screen title="수면 설정" back="/home"><OfflineNote /><Loading error={loadError} /></Screen>;
  }

  const set = (patch: Partial<Settings>) => { setForm({ ...form, ...patch }); setResult(null); };
  const dirty = JSON.stringify(form) !== JSON.stringify(saved);
  const windowInvalid = form.wake_earliest > form.wake_latest;

  // 보드의 성공 응답을 받은 뒤에만 저장 완료로 표시한다
  // 연결이 끊겼으면 바뀐 항목을 모아 두고, 다음에 보드와 연결되면 보낸다 (ADR-0008)
  const keepForLater = () => {
    queueSettings(diffSettings(saved, form));
    setSaved(form);
    setResult({ ok: true, text: '보드와 연결되면 반영할게요. 그 전까지 알람은 이전 설정으로 동작해요.' });
  };

  const save = async () => {
    setBusy(true);
    setResult(null);
    try {
      if (!conn.online) { keepForLater(); return; }
      const s = await board.saveSettings(form);
      setSaved(s);
      setForm(s);
      setResult({ ok: true, text: '보드에 저장했어요.' });
    } catch (e) {
      if (e instanceof ApiError && e.status === 0) keepForLater();
      else setResult({ ok: false, text: e instanceof Error ? e.message : '저장하지 못했어요' });
    } finally {
      setBusy(false);
    }
  };

  return (
    <Screen title="수면 설정" back="/home">
      <OfflineNote />
      <Card label="목표 수면시간">
        <div className="stepper">
          <button
            className="btn round"
            aria-label="15분 줄이기"
            disabled={form.goal_minutes <= 180}
            onClick={() => set({ goal_minutes: form.goal_minutes - 15 })}
          >−</button>
          <span className="stepper-value">{fmtMin(form.goal_minutes)}</span>
          <button
            className="btn round"
            aria-label="15분 늘리기"
            disabled={form.goal_minutes >= 720}
            onClick={() => set({ goal_minutes: form.goal_minutes + 15 })}
          >+</button>
        </div>
      </Card>

      <Card label="알람">
        <label className="switch-row">
          <span>알람 사용</span>
          <input
            type="checkbox"
            role="switch"
            checked={form.alarm_enabled}
            onChange={(e) => set({ alarm_enabled: e.target.checked })}
          />
        </label>
      </Card>

      <Card label="기상 허용 구간">
        <label className="time-row">
          <span>가장 이른 기상 시각</span>
          <input type="time" value={form.wake_earliest} disabled={!form.alarm_enabled}
            onChange={(e) => set({ wake_earliest: e.target.value })} />
        </label>
        <label className="time-row">
          <span>최종 기상 시각</span>
          <input type="time" value={form.wake_latest} disabled={!form.alarm_enabled}
            onChange={(e) => set({ wake_latest: e.target.value })} />
        </label>
        {windowInvalid && <p className="error">가장 이른 기상 시각이 최종 기상 시각보다 늦어요.</p>}
        <p className="muted small">
          이 구간 안에서 목표만큼 자면 알람이 울리고, 못 채워도 최종 기상 시각에는 울려요.
        </p>
      </Card>

      <button
        className="btn primary big"
        disabled={!dirty || busy || windowInvalid}
        onClick={save}
      >
        {busy ? '저장하는 중…' : conn.online ? '저장' : '연결되면 반영하기'}
      </button>
      {pending && !result && (
        <p className="muted center">보드에 아직 반영되지 않은 변경이 있어요. 연결되면 자동으로 반영돼요.</p>
      )}
      {result && <p className={result.ok ? 'ok center' : 'error center'}>{result.text}</p>}
    </Screen>
  );
}
