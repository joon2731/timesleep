import { useEffect, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { board, cached, clearCached, dev, store, useConn } from '../api';
import { clearPending } from '../pendingSettings';
import { hm, STATE_TEXT } from '../format';
import { Icon } from '../icons';
import type { BoardInfo, BoardState, Status } from '../types';
import { OfflineNote, Row, Screen, Sheet } from '../ui';

const STATES: BoardState[] = ['AWAY', 'IN_BED_AWAKE', 'ASLEEP', 'SENSOR_ERROR'];

function calibLabel(iso: string): string {
  const d = new Date(iso);
  return `${d.getMonth() + 1}/${d.getDate()} ${hm(iso)} 완료`;
}

/** 보정 뒤 보드가 스스로 재는 빈 침대 값의 진행 단계 (ADR-0011). 단계를 주지 않는 보드면 null */
function calibStage(c: Status['calibration']): string | null {
  if (!c.has_profile) return null;
  if (c.needs_recalibration) return '다시 보정이 필요해요';
  if (c.stage === 'provisional') return '자동 보정 중 · 침대를 한 번 비우면 끝나요';
  if (c.stage === 'confirmed') return '자동 보정 완료';
  return null;
}

export default function DeviceInfo() {
  const nav = useNavigate();
  const conn = useConn();
  const [info, setInfo] = useState<BoardInfo | null>(() => cached<BoardInfo>('/info'));
  const [st, setSt] = useState<Status | null>(() => cached<Status>('/status'));
  const [note, setNote] = useState<string | null>(null);
  const [test, setTest] = useState(false);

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

  const addr = store.addr?.replace(/^https?:\/\//, '') ?? '—';

  return (
    <Screen title="기기" tabs>
      <OfflineNote />
      <div className="devhead">
        <span className="devicon"><Icon name="device" /></span>
        <div>
          <div className="name">{info?.name ?? '보드'}</div>
          <div className="conn">
            <i className={conn.online ? 'pip ok' : 'pip off'} />
            {conn.online ? '연결됨' : '연결 끊김'}, {addr}
          </div>
        </div>
      </div>

      <div className="list">
        <Row k="기기 ID" v={info?.device_id ?? '—'} />
        <Row k="보드" v={info?.board ?? '—'} />
        <Row k="센서 펌웨어" v={info?.sensor_firmware ?? '—'} />
        <Row k="API 버전" v={info?.api_version ?? '—'} />
      </div>

      <section className="sec">
        <h3>설치 보정</h3>
        <div className="list">
          <Link className="li" to="/calibration">
            <span>
              {st?.calibration.has_profile && st.calibration.completed_at
                ? calibLabel(st.calibration.completed_at)
                : '아직 보정하지 않았어요'}
              {st && calibStage(st.calibration) && (
                <span className="small muted" style={{ display: 'block' }}>{calibStage(st.calibration)}</span>
              )}
            </span>
            <span className="v">
              {st?.calibration.has_profile ? '다시 보정' : '보정하기'}
              <Icon name="chev" className="chev" />
            </span>
          </Link>
        </div>
      </section>

      <section className="sec">
        <h3>연동</h3>
        <div className="list">
          <Row k="SmartThings" v={st ? (st.smartthings_connected ? '연결됨' : '연결 안 됨') : '—'} />
          <Row k="보드 시각" v={st ? (st.time_synced ? '동기 완료' : '동기 중') : '—'} />
        </div>
      </section>

      <div className="devfoot">
        <button className="btn danger" onClick={disconnect}>연결 해제</button>
        {/* 보드 서버(--dev)의 상태를 바꿔 화면 반응을 확인한다. 실제 앱에는 들어가지 않는 영역이라 작은 버튼으로만 둔다 */}
        <button className="devtest-btn" onClick={() => setTest(true)}>테스트 도구</button>
      </div>

      {test && (
        <Sheet title="테스트 도구" onClose={() => setTest(false)}>
          <div className="devtest-body">
            <div className="tl">현재 상태{st && `, 지금: ${STATE_TEXT[st.state]}`}</div>
            <div className="chips">
              {STATES.map((s) => (
                <button key={s} className={st?.state === s ? 'chip on' : 'chip'}
                  onClick={() => run('상태 변경', () => dev.setState(s))}>
                  {STATE_TEXT[s]}
                </button>
              ))}
            </div>
            <div className="tl">알람 울리기</div>
            <div className="chips">
              <button className="chip" onClick={() => run('알람 이벤트 발행', () => dev.alarm('goal_met'))}>목표 충족</button>
              <button className="chip" onClick={() => run('알람 이벤트 발행', () => dev.alarm('deadline'))}>최종 기상 시각</button>
            </div>
            <div className="tl">연동</div>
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
            {note && <p className="tl" role="status">{note}</p>}
            <p className="tl">프로토타입 전용, 보드를 --dev로 켰을 때만 동작해요.</p>
          </div>
        </Sheet>
      )}
    </Screen>
  );
}
