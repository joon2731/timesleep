import { useEffect, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { board, cached, clearCached, dev, store, useConn } from '../api';
import { clearPending } from '../pendingSettings';
import { hm, STATE_TEXT } from '../format';
import type { BoardInfo, BoardState, Status } from '../types';
import { Card, OfflineNote, Row, Screen } from '../ui';

const STATES: BoardState[] = ['AWAY', 'IN_BED_AWAKE', 'ASLEEP', 'SENSOR_ERROR'];

export default function DeviceInfo() {
  const nav = useNavigate();
  const conn = useConn();
  const [info, setInfo] = useState<BoardInfo | null>(() => cached<BoardInfo>('/info'));
  const [st, setSt] = useState<Status | null>(() => cached<Status>('/status'));
  const [note, setNote] = useState<string | null>(null);

  const load = async () => {
    try { setInfo(await board.info()); setSt(await board.status()); } catch { /* 마지막 값 유지 */ }
  };
  useEffect(() => { load(); }, []);

  const disconnect = async () => {
    try { await board.unpair(); } catch { /* 보드가 꺼져 있어도 앱 쪽 연결 정보는 지운다 */ }
    store.token = null;
    clearCached();
    clearPending();
    nav('/search', { replace: true });
  };

  const run = async (label: string, f: () => Promise<unknown>) => {
    try { await f(); setNote(`${label} 완료`); await load(); }
    catch (e) { setNote(e instanceof Error ? e.message : '실패'); }
  };

  return (
    <Screen title="기기" tabs>
      <OfflineNote />
      <Card label="보드 정보">
        <Row k="기기 ID" v={info?.device_id ?? '—'} />
        <Row k="주소" v={store.addr?.replace(/^https?:\/\//, '') ?? '—'} />
        <Row k="보드" v={info?.board ?? '—'} />
        <Row k="센서" v={info?.sensor_firmware ?? '—'} />
        <Row k="API 버전" v={info?.api_version ?? '—'} />
        <Row k="연결" v={conn.online ? '연결됨' : '연결 끊김'} />
      </Card>

      <Card label="설치 보정">
        <div>
          {st?.calibration.has_profile && st.calibration.completed_at
            ? `보정 완료 (${hm(st.calibration.completed_at)})`
            : '아직 보정하지 않음'}
        </div>
        <Link to="/calibration">설치 보정 하기 ›</Link>
      </Card>

      <Card label="연동">
        <Row k="SmartThings" v={st ? (st.smartthings_connected ? '연결됨' : '연결 안 됨') : '—'} />
        <Row k="보드 시각" v={st ? (st.time_synced ? '동기 완료' : '동기 중') : '—'} />
      </Card>

      <button className="btn big" onClick={disconnect}>연결 해제</button>

      <Card label="테스트 (프로토타입 전용)" tone="tint">
        <p className="muted small">
          가짜 보드 서버의 상태를 바꿔 화면 반응을 확인해요. 실제 앱에는 들어가지 않는 영역이에요.
        </p>
        <div className="test-label">현재 상태 바꾸기{st && ` · 지금: ${STATE_TEXT[st.state]}`}</div>
        <div className="chips">
          {STATES.map((s) => (
            <button key={s} className={st?.state === s ? 'chip on' : 'chip'}
              onClick={() => run('상태 변경', () => dev.setState(s))}>
              {STATE_TEXT[s]}
            </button>
          ))}
        </div>
        <div className="test-label">알람 울리기</div>
        <div className="chips">
          <button className="chip" onClick={() => run('알람 이벤트 발행', () => dev.alarm('goal_met'))}>목표 충족</button>
          <button className="chip" onClick={() => run('알람 이벤트 발행', () => dev.alarm('deadline'))}>최종 기상 시각</button>
        </div>
        <div className="test-label">연동 상태</div>
        <div className="chips">
          <button className="chip"
            onClick={() => run('시각 동기 변경', () => dev.flags({ time_synced: !st?.time_synced }))}>
            시각 동기 {st?.time_synced ? '끊기' : '맞추기'}
          </button>
          <button className="chip"
            onClick={() => run('SmartThings 변경', () => dev.flags({ smartthings_connected: !st?.smartthings_connected }))}>
            SmartThings {st?.smartthings_connected ? '끊기' : '연결'}
          </button>
          <button className="chip" onClick={() => run('토큰 폐기', async () => { await dev.revokeTokens(); await board.status(); })}>
            토큰 폐기 (401)
          </button>
        </div>
        {note && <p className="muted small" role="status">{note}</p>}
      </Card>
    </Screen>
  );
}
