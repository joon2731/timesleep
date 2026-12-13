import { useEffect, useState } from 'react';
import { board, cached, useConn } from '../api';
import { hm } from '../format';
import type { Calibration as Calib } from '../types';
import { Loading, OfflineNote, Screen } from '../ui';

type Install = { height_m: number; distance_m: number; angle_deg: number };

const FIELDS: { key: keyof Install; label: string; step: number; min: number; max: number; unit: string }[] = [
  { key: 'height_m', label: '센서 높이', step: 0.1, min: 0.1, max: 3, unit: 'm' },
  { key: 'distance_m', label: '침대까지 거리', step: 0.1, min: 0.1, max: 3, unit: 'm' },
  { key: 'angle_deg', label: '각도', step: 5, min: 0, max: 90, unit: '°' },
];

const fmt = (key: keyof Install, v: number) => (key === 'angle_deg' ? `${v}°` : `${v.toFixed(1)} m`);

function dateTime(iso: string): string {
  const d = new Date(iso);
  return `${d.getMonth() + 1}/${d.getDate()} ${hm(iso)}`;
}

/** 옆모습 그림: 센서 높이·거리·각도가 무엇을 재는지 보여 준다 */
function Diagram({ v }: { v: Install }) {
  return (
    <div className="diagram">
      <svg viewBox="0 0 320 150" role="img"
        aria-label={`센서 높이 ${fmt('height_m', v.height_m)}, 침대까지 ${fmt('distance_m', v.distance_m)}, 각도 ${v.angle_deg}도`}>
        <line x1="10" y1="130" x2="310" y2="130" stroke="var(--line)" strokeWidth="1.5" />
        <rect x="150" y="100" width="150" height="22" rx="6" fill="var(--raise)" />
        <rect x="150" y="92" width="34" height="10" rx="4" fill="var(--raise)" />
        <line x1="150" y1="122" x2="150" y2="130" stroke="var(--raise)" strokeWidth="4" />
        <line x1="296" y1="122" x2="296" y2="130" stroke="var(--raise)" strokeWidth="4" />
        <rect x="34" y="34" width="14" height="22" rx="4" fill="var(--sleep)" />
        <path d="M48 45 L200 96" stroke="var(--sleep)" strokeDasharray="4 4" strokeWidth="1.5" />
        <path d="M48 45 L48 130" stroke="var(--muted)" strokeWidth="1" strokeDasharray="2 3" />
        <path d="M48 70 A 25 25 0 0 0 72 53" fill="none" stroke="var(--dawn)" strokeWidth="1.5" />
        <text x="40" y="92" textAnchor="end">{v.height_m.toFixed(1)}</text>
        <text className="lbl" x="40" y="106" textAnchor="end">m</text>
        <line x1="48" y1="140" x2="150" y2="140" stroke="var(--muted)" strokeWidth="1" />
        <text x="99" y="148" textAnchor="middle" style={{ fontSize: 11 }}>{fmt('distance_m', v.distance_m)}</text>
        <text x="80" y="74" style={{ fill: 'var(--dawn)' }}>{v.angle_deg}°</text>
        <text className="lbl" x="58" y="30">센서</text>
        <text className="lbl" x="225" y="88">침대</text>
      </svg>
    </div>
  );
}

export default function Calibration() {
  const conn = useConn();
  const [c, setC] = useState<Calib | null>(() => cached<Calib>('/calibration'));
  const [install, setInstall] = useState<Install>({ height_m: 1.0, distance_m: 1.0, angle_deg: 45 });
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
    try { setC(await board.startCalibration(install)); }
    catch (e) { setError(e instanceof Error ? e.message : '시작하지 못했어요'); }
  };
  const cancel = async () => {
    try { setC(await board.cancelCalibration()); } catch { /* 연결 끊김은 상단에 표시된다 */ }
  };
  const bump = (f: (typeof FIELDS)[number], dir: 1 | -1) => {
    const next = Math.round((install[f.key] + dir * f.step) * 10) / 10;
    setInstall({ ...install, [f.key]: Math.min(f.max, Math.max(f.min, next)) });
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
      <Diagram v={install} />
      <div className="list">
        {FIELDS.map((f) => (
          <div key={f.key} className="li">
            <span>{f.label}</span>
            <span className="mini-step">
              <button className="round" aria-label={`${f.label} 줄이기`} disabled={running || install[f.key] <= f.min}
                onClick={() => bump(f, -1)}>−</button>
              <span className="num" aria-live="polite">{fmt(f.key, install[f.key])}</span>
              <button className="round" aria-label={`${f.label} 늘리기`} disabled={running || install[f.key] >= f.max}
                onClick={() => bump(f, 1)}>+</button>
            </span>
          </div>
        ))}
      </div>
      {!running && <p className="small muted" style={{ marginTop: -12 }}>기본값은 제조사 권장 조건이에요.</p>}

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
