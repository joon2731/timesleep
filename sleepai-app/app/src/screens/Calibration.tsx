import { useEffect, useState } from 'react';
import { board, cached, useConn } from '../api';
import { hm } from '../format';
import type { Calibration as Calib } from '../types';
import { Card, Loading, OfflineNote, Screen } from '../ui';

export default function Calibration() {
  const conn = useConn();
  const [c, setC] = useState<Calib | null>(() => cached<Calib>('/calibration'));
  const [install, setInstall] = useState({ height_m: 1.0, distance_m: 1.0, angle_deg: 45 });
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
  const num = (key: keyof typeof install) => (e: React.ChangeEvent<HTMLInputElement>) =>
    setInstall({ ...install, [key]: Number(e.target.value) });

  const step = c.step_index !== null ? c.steps[c.step_index] : null;

  return (
    <Screen title="설치 보정" back="/device">
      <OfflineNote />
      <Card label="설치 조건">
        <label className="time-row"><span>센서 높이 (m)</span>
          <input type="number" step="0.1" min="0" value={install.height_m} disabled={running} onChange={num('height_m')} />
        </label>
        <label className="time-row"><span>침대까지 거리 (m)</span>
          <input type="number" step="0.1" min="0" value={install.distance_m} disabled={running} onChange={num('distance_m')} />
        </label>
        <label className="time-row"><span>각도 (°)</span>
          <input type="number" step="5" min="0" max="90" value={install.angle_deg} disabled={running} onChange={num('angle_deg')} />
        </label>
        <p className="muted small">기본값은 제조사 권장 조건이에요.</p>
      </Card>

      {running && (
        <Card label="보정 진행 중" tone="tint">
          <div className="strong">
            {c.step_index !== null && `${c.step_index + 1} / ${c.steps.length}단계`}
          </div>
          <div>{step?.guide ?? '안내 문구에 따라 진행해 주세요'}</div>
          <div className="progress" role="progressbar" aria-valuenow={Math.round(c.progress * 100)}
            aria-valuemin={0} aria-valuemax={100}>
            <div style={{ width: `${c.progress * 100}%` }} />
          </div>
          <p className="muted small">테스트용이라 단계 시간을 짧게 줄였어요. 실제 측정 절차는 확정 후 반영해요.</p>
        </Card>
      )}

      {c.status === 'passed' && (
        <Card label="결과" tone="tint">
          <div className="strong">통과</div>
          <div className="muted">보정값을 보드에 저장했어요.</div>
        </Card>
      )}
      {c.status === 'failed' && (
        <Card label="결과" tone="warn">
          <div className="strong">실패</div>
          <div className="muted">센서 위치와 각도를 확인한 뒤 다시 시도해 주세요. 이전 보정은 그대로 유지돼요.</div>
        </Card>
      )}
      {c.status === 'cancelled' && (
        <Card label="결과"><div>보정을 취소했어요. 이전 보정은 그대로 유지돼요.</div></Card>
      )}

      <Card label="현재 적용 중인 보정">
        {c.active_profile
          ? <div>{new Date(c.active_profile.completed_at).toLocaleDateString('ko-KR')} {hm(c.active_profile.completed_at)} 완료</div>
          : <div className="muted">아직 보정한 적이 없어요.</div>}
      </Card>

      {error && <p className="error">{error}</p>}
      {running
        ? <button className="btn big" onClick={cancel}>보정 취소</button>
        : <button className="btn primary big" disabled={!conn.online} onClick={start}>
            {c.active_profile ? '다시 보정하기' : '보정 시작'}
          </button>}
    </Screen>
  );
}
