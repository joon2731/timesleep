import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { board, cached, store, useConn } from '../api';
import { dateLabelFromIso, fmtMin, hm, STATE_TEXT } from '../format';
import type { Status } from '../types';
import { usePending } from '../pendingSettings';
import { Card, Loading, NonMedical, OfflineNote, Screen } from '../ui';

export default function Home() {
  const conn = useConn();
  const [st, setSt] = useState<Status | null>(() => cached<Status>('/status'));
  const [msg, setMsg] = useState<string | null>(null);
  const [ending, setEnding] = useState(false);
  const pending = usePending();

  // 화면이 열려 있는 동안만 /status를 수 초마다 조회한다
  const load = async () => {
    try { setSt(await board.status()); } catch { /* 마지막 값을 유지한다 */ }
  };
  useEffect(() => {
    load();
    const id = setInterval(() => { if (!document.hidden) load(); }, 3000);
    return () => clearInterval(id);
  }, []);

  const endSession = async () => {
    setEnding(true);
    setMsg(null);
    try {
      const r = await board.endSession();
      setMsg(`수면을 종료했어요. 이번 수면 ${fmtMin(r.sleep_minutes)}`);
      await load();
    } catch (e) {
      setMsg(e instanceof Error ? e.message : '종료하지 못했어요');
    } finally {
      setEnding(false);
    }
  };

  const deviceId = store.addr?.replace(/^https?:\/\//, '') ?? '';

  return (
    <Screen title="홈" tabs>
      <p className={conn.online ? 'connline' : 'connline off'}>
        {deviceId} · {conn.online ? '연결됨' : '연결 끊김'}
      </p>
      <OfflineNote />
      {pending && (
        <Card tone="tint">
          보드에 아직 반영되지 않은 설정 변경이 있어요. 연결되면 자동으로 반영돼요.
          아래 알람은 보드의 현재 설정 기준이에요.
        </Card>
      )}
      {!st ? <Loading error={conn.online ? null : '보드에 연결할 수 없어요'} /> : (
        <>
          {!st.calibration.has_profile && (
            <Card tone="tint">
              아직 설치 보정을 하지 않았어요. <Link to="/calibration">설치 보정 하기 ›</Link>
            </Card>
          )}
          <Card label="현재 상태" tone={st.state === 'SENSOR_ERROR' ? 'warn' : 'plain'}>
            <div className="state">
              <span className={`dot ${st.state}`} aria-hidden />
              {STATE_TEXT[st.state]}
            </div>
            <div>
              {st.sleep_probability !== null
                ? `수면 확률 ${Math.round(st.sleep_probability * 100)}%`
                : '수면 확률 없음'}
              {' · '}
              {st.sensor.ok ? '센서 정상' : '센서 이상'}
            </div>
            <div className="muted">마지막 수신 {hm(st.sensor.last_received_at)}</div>
          </Card>

          <Card label="다음 알람">
            {st.next_alarm ? (
              <div className="strong">
                {dateLabelFromIso(st.next_alarm.latest)} {hm(st.next_alarm.earliest)} ~ {hm(st.next_alarm.latest)}
              </div>
            ) : (
              <div className="strong">알람 꺼짐</div>
            )}
            <div>
              목표 {fmtMin(st.goal_minutes)}
              {st.session_active && ` · 누적 ${fmtMin(st.accumulated_sleep_minutes)}`}
            </div>
            {!st.time_synced && <div className="warn-text">보드 시각 동기 중 · 알람 판단 대기</div>}
            <Link to="/settings">수면 설정 ›</Link>
          </Card>

          <Card>
            <div>{st.smartthings_connected ? 'SmartThings 연결됨' : 'SmartThings 연결 안 됨'}</div>
            <div>{st.time_synced ? '보드 시각 동기 완료' : '보드 시각 동기 중'}</div>
          </Card>

          {st.session_active && (
            <button className="btn big" disabled={ending || !conn.online} onClick={endSession}>
              {ending ? '종료하는 중…' : '지금 수면 종료'}
            </button>
          )}
          {msg && <p className="muted center">{msg}</p>}
          <NonMedical />
        </>
      )}
    </Screen>
  );
}
