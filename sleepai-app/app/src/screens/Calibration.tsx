import { useEffect, useState } from 'react';
import { board, cached, useConn } from '../api';
import { hm } from '../format';
import type { Calibration as Calib } from '../types';
import { Loading, OfflineNote, Screen } from '../ui';

function dateTime(iso: string): string {
  const d = new Date(iso);
  return `${d.getMonth() + 1}/${d.getDate()} ${hm(iso)}`;
}

export default function Calibration() {
  const conn = useConn();
  const [c, setC] = useState<Calib | null>(() => cached<Calib>('/calibration'));
  const [error, setError] = useState<string | null>(null);

  const load = () => board.calibration().then(setC).catch((e) => setError(e.message));
  useEffect(() => { load(); }, []);

  // 보정이 진행되는 동안만 1초마다 진행 상태를 조회한다
  const running = c?.status === 'running';
  useEffect(() => {
    if (!running) return;
    const id = setInterval(load, 1000);
    return () => clearInterval(id);
  }, [running]);

  if (!c) return <Screen title="설치 보정" back="/device"><OfflineNote /><Loading error={error} /></Screen>;

  const start = async () => {
    setError(null);
    try { setC(await board.startCalibration()); }
    catch (e) { setError(e instanceof Error ? e.message : '시작하지 못했어요'); }
  };
  const cancel = async () => {
    try { setC(await board.cancelCalibration()); } catch { /* 연결 끊김은 상단에 표시된다 */ }
  };

  const n = c.steps.length;
  const idx = c.step_index ?? 0;
  const step = c.step_index !== null ? c.steps[c.step_index] : null;
  // 지금 단계 안에서 얼마나 왔는지 (전체 진행률을 단계 수로 나눠 근사)
  const within = Math.min(1, Math.max(0, c.progress * n - idx));
  const prev = c.active_profile ? dateTime(c.active_profile.completed_at) : null;

  return (
    <Screen title="설치 보정" back="/device">
      <OfflineNote />
      {!running && c.status !== 'passed' && (
        <section className="note">
          <b>시작하기 전에</b>
          <ul className="tips">
            <li>방에 다른 사람이나 반려동물이 없게 해 주세요.</li>
            <li>선풍기·커튼처럼 움직이는 것은 침대 근처에서 치워 주세요.</li>
            <li>시작을 누른 뒤 평소 자는 자리에 평소 자세로 누워 주세요. 1분 30초쯤 걸려요.</li>
          </ul>
        </section>
      )}

      {running && (
        <section className="progress" aria-live="polite">
          <div className="dots" role="progressbar" aria-valuenow={Math.round(c.progress * 100)}
            aria-valuemin={0} aria-valuemax={100} aria-label="보정 진행">
            {c.steps.map((s, i) => (
              <i key={s.key} className={i < idx ? 'done' : undefined}
                style={i === idx ? { background: `linear-gradient(90deg, var(--sleep) ${within * 100}%, var(--raise) ${within * 100}%)` } : undefined} />
            ))}
          </div>
          {n > 1 && <div className="step"><span className="num">{idx + 1} / {n}</span>단계</div>}
          <div className="guide">{step?.guide ?? '안내에 따라 진행해 주세요'}</div>
          <p className="small muted">
            {typeof c.seconds_left === 'number' ? <><span className="num">{Math.ceil(c.seconds_left)}</span>초 남았어요. </> : ''}
            {prev ? `이전 보정(${prev})은 통과할 때까지 그대로 쓰여요.` : ''}
          </p>
        </section>
      )}

      {c.status === 'passed' && (
        <section className="progress">
          <p className="result ok">보정을 통과했어요</p>
          {typeof c.result?.distance_m === 'number' && (
            <p className="small">
              센서에서 <b className="num">{c.result.distance_m.toFixed(1)} m</b> 거리에서 누운 자리를 찾았어요.
              평소 눕는 자리와 다르면 다시 보정해 주세요.
            </p>
          )}
          <p className="small muted">
            {c.result?.stage === 'provisional'
              ? '보정값을 저장했어요. 침대를 한 번 비우면 빈 침대 상태를 스스로 재서 기준을 더 정확하게 맞춰요.'
              : '보정값을 보드에 저장했어요.'}
          </p>
        </section>
      )}
      {c.status === 'failed' && (
        <section className="progress">
          <p className="result warn-text">보정하지 못했어요</p>
          <p className="small muted">
            {c.reason ?? '센서 위치와 각도를 확인한 뒤 다시 시도해 주세요.'} 이전 보정은 그대로 유지돼요.
          </p>
        </section>
      )}
      {c.status === 'cancelled' && (
        <p className="note">보정을 취소했어요. 이전 보정은 그대로 유지돼요.</p>
      )}

      {!running && (
        <p className="small muted">{prev ? `지금 쓰는 보정: ${prev}` : '아직 보정한 적이 없어요.'}</p>
      )}

      <div className="dock">
        {running
          ? <button className="btn ghost" onClick={cancel}>보정 취소</button>
          : <button className="btn primary" disabled={!conn.online} onClick={start}>
              {c.active_profile ? '다시 보정하기' : '보정 시작'}
            </button>}
        {error && <p className="hint error">{error}</p>}
      </div>
    </Screen>
  );
}
